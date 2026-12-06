# Owner: A
"""
Learn workflow (A-021): the explicit state machine of ARCHITECTURE §5.

Deterministic code routes every step; the LLM only produces the diagnosis
proposal, the explanation and the assessment item. Every dependency is injected
through `LearnServices`, so B's engine and A's persistence can be real or stubs.

Transaction boundaries (D-047): no database transaction is open while an LLM is
called. Reads end with `db.commit()` (releases the connection), the LLM steps run
without one, and ALL learning writes happen in one final transaction:
  assessment row (flushed by generate) + fenced attempt update + observation + trace.
`record_attempt` is the fenced write: it raises `LostClaim` when another request
has taken over this attempt; the whole final transaction is then rolled back and
the caller replays the winner's response.

Writes per terminal path (ARCHITECTURE §5):
  completed / clarify -> attempt + observation (confirmed or unverified) + trace
  ungrounded          -> attempt + trace (no observation)
  failed              -> attempt (status=failed, no diagnosis) + trace; NO observation
"""
from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from app.contracts.common import LLMError
from app.contracts.diagnosis import DiagnosisResult
from app.contracts.orchestration import (
    DiagnosisOut, ExplanationOut, GroundingInfo, Intervention, LearnerContext, LearnRequest, LearnResponse,
    PolicySignals,
)
import httpx
from sqlalchemy.exc import SQLAlchemyError

from app.contracts.retrieval import RetrievalResult
from app.core.errors import APIError, llm_api_error
from app.intelligence import diagnosis as diagnosis_mod
from app.intelligence import explain as explain_mod
from app.intelligence import policy

from app.contracts.retrieval import RetrievalUnavailable  # infrastructure failure, NOT "insufficient" (D-044)

logger = logging.getLogger(__name__)

# Errors that mean "a dependency is down" -> 503. Anything else is a bug -> 500 (review L4, D-044).
DEPENDENCY_ERRORS: tuple[type[BaseException], ...] = (
    RetrievalUnavailable, SQLAlchemyError, httpx.HTTPError, ConnectionError, TimeoutError, OSError,
)

ASSESSED_INTERVENTIONS = {"explain_and_check", "targeted_contrast", "prerequisite_remediation"}

UNGROUNDED_TEXT = ("Your uploaded course materials don't seem to cover this question, so I won't answer it "
                   "as if they did. Upload the relevant lecture notes or rephrase the question.")
CLARIFY_TEXT = ("I'm not sure what led to your answer. Could you explain your reasoning step by step? "
                "That will help me pinpoint the issue.")
ADVANCE_TEXT = "Correct, and you have mastered this concept. You're ready to move on."


@dataclass
class LearnServices:
    # B's engine (API_CONTRACTS §4.3, 4.4, 4.7, 4.8)
    retrieve: Callable[..., RetrievalResult]
    validate_citations: Callable[..., Any]
    get_mastery: Callable[..., dict]
    weak_prerequisites: Callable[..., list]
    generate_assessment: Callable[..., Any]
    # A's persistence (A-017 memory, A-022 traces, attempts from migration 0003)
    record_attempt: Callable[..., uuid.UUID]
    record_observation: Callable[..., str]
    learner_misconceptions: Callable[..., list]
    new_trace: Callable[..., Any]
    # A's LLM steps (replaceable in tests)
    diagnose: Callable[..., DiagnosisResult] = field(default=diagnosis_mod.diagnose)
    explain: Callable[..., tuple[ExplanationOut, str]] = field(default=explain_mod.explain)


def _diag_out(d: Optional[DiagnosisResult]) -> DiagnosisOut:
    if d is None:
        return DiagnosisOut()
    return DiagnosisOut(status=d.status, concept_id=d.concept_id, misconception_id=d.misconception_id,
                        confidence=d.confidence, rationale=d.rationale)


class LostClaim(RuntimeError):
    """The attempt was reclaimed by another request (fence failed): this request's result is discarded."""


def _release(db: Any) -> None:
    """End the current read transaction so no connection is held during the next (slow) step."""
    db.commit()


def run_learn(db: Any, *, user_id: uuid.UUID, req: LearnRequest, svc: LearnServices) -> LearnResponse:
    trace = svc.new_trace(db, user_id=user_id, workflow="learn")
    course = req.course_id

    def fail(step: str, exc: Exception) -> APIError:
        """Discard pending writes; keep only the failed attempt (fenced) + trace (never an observation)."""
        db.rollback()
        if isinstance(exc, LLMError):
            kind = exc.kind
        elif isinstance(exc, DEPENDENCY_ERRORS):
            kind = "dependency"
        else:
            kind = "internal"
            logger.exception("learn: unexpected error in step %s", step)
        trace.step(step, decision="failed", data={"error": kind})
        try:
            svc.record_attempt(db, user_id=user_id, course_id=course, request=req, status="failed",
                               diagnosis=None, trace_id=trace.trace_id, response=None)
        except LostClaim:  # a newer request owns the attempt: never mark the winner failed
            db.rollback()
        except Exception:  # never mask the original failure
            logger.exception("learn: could not persist the failed attempt")
            db.rollback()
        try:
            trace.finish("failed")
            db.commit()
        except Exception:
            logger.exception("learn: could not persist the failed trace")
            db.rollback()
        details = {"trace_id": str(trace.trace_id)}
        if isinstance(exc, LLMError):
            return llm_api_error(exc, details=details)
        if kind == "dependency":
            return APIError(503, "dependency_unavailable", "A required service is unavailable. Please retry.",
                            details=details)
        return APIError(500, "internal_error", "Internal server error", details=details)

    def finalize(status: str, diag: Optional[DiagnosisResult], response: LearnResponse) -> LearnResponse:
        """One transaction: fenced attempt update, observation, trace. LostClaim -> rollback, re-raise."""
        try:
            attempt_id = svc.record_attempt(db, user_id=user_id, course_id=course, request=req, status=status,
                                            diagnosis=diag, trace_id=trace.trace_id,
                                            response=response.model_dump(mode="json"))
            if diag is not None:
                outcome = svc.record_observation(db, user_id=user_id, course_id=course, source_type="attempt",
                                                 source_id=attempt_id, diagnosis=diag)
                trace.step("record_observation", decision=outcome)
            trace.finish(status)
            db.commit()
        except LostClaim:
            db.rollback()
            raise
        except Exception as exc:
            raise fail("persist", exc)
        return response

    # 1) Retrieve + grounding check (DB read + query embedding), then release the connection
    try:
        retrieval = svc.retrieve(db, user_id=user_id, course_id=course, query=req.question, k=6)
        _release(db)
    except Exception as exc:
        raise fail("retrieve", exc)
    trace.step("retrieve", decision=retrieval.reason,
               data={"chunk_count": len(retrieval.chunks), "top_score": retrieval.top_score,
                     "sufficient": retrieval.sufficient})

    if not retrieval.sufficient:
        intervention = policy.select(PolicySignals(failure=False, grounding_sufficient=False))
        trace.step("select_intervention", decision=intervention.type)
        resp = LearnResponse(
            status="ungrounded",
            grounding=GroundingInfo(status="ungrounded", top_score=retrieval.top_score,
                                    chunk_count=len(retrieval.chunks)),
            diagnosis=DiagnosisOut(), intervention=intervention,
            explanation=ExplanationOut(text=UNGROUNDED_TEXT, citations=[]),
            assessment=None, learner_context=LearnerContext(), trace_id=trace.trace_id)
        return finalize("ungrounded", None, resp)

    # 2) Diagnose (LLM proposal, validated against the course taxonomy; no DB transaction open)
    diag: Optional[DiagnosisResult] = None
    if req.student_answer and req.student_answer.strip():
        try:
            diag = svc.diagnose(db, course_id=course, question=req.question, student_answer=req.student_answer,
                                retrieval=retrieval)
        except Exception as exc:
            raise fail("diagnose", exc)
        trace.step("diagnose", decision=diag.status,
                   data={"concept_id": diag.concept_id, "misconception_id": diag.misconception_id,
                         "confidence": diag.confidence, "evidence_chunks": len(diag.evidence_chunk_ids)})

    # 3) Learner state (reads only): prior occurrences, mastery, weak prerequisites
    try:
        misconception_count = 0
        if diag is not None and diag.status == "confirmed":
            stats = svc.learner_misconceptions(db, user_id=user_id, course_id=course)
            prior = next((s.count for s in stats if s.misconception_id == diag.misconception_id), 0)
            misconception_count = prior + 1  # occurrences including this one (written in finalize)
        concept = diag.concept_id if diag else None
        mastery = None
        weak: list = []
        if concept:
            mastery = svc.get_mastery(db, user_id=user_id, concept_ids=[concept]).get(concept)
            weak = svc.weak_prerequisites(db, user_id=user_id, concept_id=concept)
        _release(db)
        trace.step("learner_state", data={"misconception_count": misconception_count,
                                          "mastery_state": mastery.state if mastery else None,
                                          "mastery_p": mastery.p_mastery if mastery else None,
                                          "weak_prerequisites": [w.concept_id for w in weak]})
    except Exception as exc:
        raise fail("learner_state", exc)

    # 4) Deterministic intervention choice
    signals = PolicySignals(failure=False, grounding_sufficient=True, diagnosis=diag,
                            misconception_count=misconception_count, concept_mastery=mastery,
                            weak_prerequisites=weak,
                            answer_correct=(diag.status == "no_error") if diag else None)
    intervention: Intervention = policy.select(signals)
    trace.step("select_intervention", decision=intervention.type, data={"reason": intervention.reason})

    grounding_status = "grounded"
    explanation: Optional[ExplanationOut]
    status = "completed"
    if intervention.type == "clarify":
        explanation, status = ExplanationOut(text=CLARIFY_TEXT, citations=[]), "clarify"
    elif intervention.type == "advance":
        explanation = ExplanationOut(text=ADVANCE_TEXT, citations=[])
    else:
        # 5) Grounded explanation + citation validation against the retrieved chunks
        try:
            explanation, grounding_status = svc.explain(
                question=req.question, student_answer=req.student_answer, intervention=intervention,
                diagnosis=diag, retrieval=retrieval, validate_citations=svc.validate_citations)
        except Exception as exc:
            raise fail("explain", exc)
        trace.step("validate_citations", decision=grounding_status,
                   data={"valid_citations": len(explanation.citations)})

    # 6) Targeted assessment (degrades to none on failure; never from ungrounded content).
    # generate() flushes its row only after the LLM call; on failure nothing else is pending
    # (all reads were released), so a rollback discards exactly the failed item.
    assessment = None
    target = intervention.target_concept_id
    if (intervention.type in ASSESSED_INTERVENTIONS and target
            and grounding_status in ("grounded", "partially_grounded")):
        try:
            assessment = svc.generate_assessment(
                db, user_id=user_id, course_id=course, concept_id=target,
                target_misconception_id=diag.misconception_id if diag and target == diag.concept_id else None,
                retrieval=retrieval)
            trace.step("generate_assessment", decision="created")
        except Exception as exc:
            db.rollback()
            logger.warning("learn: assessment generation failed (%s)", type(exc).__name__)
            trace.step("generate_assessment", decision="failed",
                       data={"error": exc.kind if isinstance(exc, LLMError) else "error"})
    else:
        trace.step("generate_assessment", decision="skipped")

    resp = LearnResponse(
        status=status,
        grounding=GroundingInfo(status=grounding_status, top_score=retrieval.top_score,
                                chunk_count=len(retrieval.chunks)),
        diagnosis=_diag_out(diag), intervention=intervention, explanation=explanation, assessment=assessment,
        learner_context=LearnerContext(misconception_count=misconception_count,
                                       concept_mastery=mastery.p_mastery if mastery else None,
                                       mastery_state=mastery.state if mastery else None,
                                       weak_prerequisites=[w.concept_id for w in weak]),
        trace_id=trace.trace_id)
    # 7) One final transaction (fenced)
    return finalize(status, diag, resp)
