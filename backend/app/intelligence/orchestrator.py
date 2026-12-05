# Owner: A
"""
Learn workflow (A-021): the explicit state machine of ARCHITECTURE §5.

Deterministic code routes every step; the LLM only produces the diagnosis
proposal and the explanation text. Every dependency is injected through
`LearnServices`, so B's engine (retrieval, graph, mastery, assessment) and A's
persistence (attempts, memory, traces) can be real implementations or stubs.

Writes per terminal path (ARCHITECTURE §5):
  completed / clarify -> attempt + observation (confirmed or unverified) + trace
  ungrounded          -> attempt + trace (no observation)
  failed              -> attempt (status=failed, no diagnosis) + trace; NO observation

This function owns the transaction: it commits on success and rolls back the
learning writes on failure before recording the failed attempt and trace.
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

try:  # B's additive contract (provisionally approved, D-044): infrastructure failure, NOT "insufficient"
    from app.contracts.retrieval import RetrievalUnavailable
except ImportError:  # until feature/learning-engine is merged
    class RetrievalUnavailable(RuntimeError):  # type: ignore[no-redef]
        """Placeholder with the same meaning as B's class; replaced by the import after the merge."""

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


def run_learn(db: Any, *, user_id: uuid.UUID, req: LearnRequest, svc: LearnServices) -> LearnResponse:
    trace = svc.new_trace(db, user_id=user_id, workflow="learn")
    course = req.course_id

    def fail(step: str, exc: Exception) -> APIError:
        """Roll back learning writes; keep only the failed attempt + trace (never an observation)."""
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
                               diagnosis=None, trace_id=trace.trace_id)
            trace.finish("failed")
            db.commit()
        except Exception:  # never mask the original failure
            logger.exception("learn: could not persist the failed attempt/trace")
            db.rollback()
        details = {"trace_id": str(trace.trace_id)}
        if isinstance(exc, LLMError):
            return llm_api_error(exc, details=details)
        if kind == "dependency":
            return APIError(503, "dependency_unavailable", "A required service is unavailable. Please retry.",
                            details=details)
        return APIError(500, "internal_error", "Internal server error", details=details)

    # 1) Retrieve + grounding check
    try:
        retrieval = svc.retrieve(db, user_id=user_id, course_id=course, query=req.question, k=6)
    except Exception as exc:
        raise fail("retrieve", exc)
    trace.step("retrieve", decision=retrieval.reason,
               data={"chunk_count": len(retrieval.chunks), "top_score": retrieval.top_score,
                     "sufficient": retrieval.sufficient})

    if not retrieval.sufficient:
        intervention = policy.select(PolicySignals(failure=False, grounding_sufficient=False))
        trace.step("select_intervention", decision=intervention.type)
        svc.record_attempt(db, user_id=user_id, course_id=course, request=req, status="ungrounded",
                           diagnosis=None, trace_id=trace.trace_id)
        trace.finish("ungrounded")
        db.commit()
        return LearnResponse(
            status="ungrounded",
            grounding=GroundingInfo(status="ungrounded", top_score=retrieval.top_score,
                                    chunk_count=len(retrieval.chunks)),
            diagnosis=DiagnosisOut(), intervention=intervention,
            explanation=ExplanationOut(text=UNGROUNDED_TEXT, citations=[]),
            assessment=None, learner_context=LearnerContext(), trace_id=trace.trace_id)

    # 2) Diagnose (LLM proposal, validated against the course taxonomy)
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

    try:
        # 3) Persist the attempt and the memory observation (same transaction)
        attempt_id = svc.record_attempt(db, user_id=user_id, course_id=course, request=req, status="completed",
                                        diagnosis=diag, trace_id=trace.trace_id)
        misconception_count = 0
        if diag is not None:
            outcome = svc.record_observation(db, user_id=user_id, course_id=course, source_type="attempt",
                                             source_id=attempt_id, diagnosis=diag)
            trace.step("record_observation", decision=outcome)
            if diag.status == "confirmed":
                stats = svc.learner_misconceptions(db, user_id=user_id, course_id=course)
                misconception_count = next((s.count for s in stats if s.misconception_id == diag.misconception_id), 1)

        # 4) Learner state: mastery + weak prerequisites of the diagnosed concept
        concept = diag.concept_id if diag else None
        mastery = None
        weak: list = []
        if concept:
            mastery = svc.get_mastery(db, user_id=user_id, concept_ids=[concept]).get(concept)
            weak = svc.weak_prerequisites(db, user_id=user_id, concept_id=concept)
        trace.step("learner_state", data={"misconception_count": misconception_count,
                                          "mastery_state": mastery.state if mastery else None,
                                          "weak_prerequisites": [w.concept_id for w in weak]})
    except Exception as exc:
        raise fail("persist_or_learner_state", exc)

    # 5) Deterministic intervention choice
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
        # 6) Grounded explanation + citation validation
        try:
            explanation, grounding_status = svc.explain(
                question=req.question, student_answer=req.student_answer, intervention=intervention,
                diagnosis=diag, retrieval=retrieval, validate_citations=svc.validate_citations)
        except Exception as exc:
            raise fail("explain", exc)
        trace.step("validate_citations", decision=grounding_status,
                   data={"valid_citations": len(explanation.citations)})

    # 7) Targeted assessment (degrades to none on failure; never generated from ungrounded content)
    assessment = None
    target = intervention.target_concept_id
    if (intervention.type in ASSESSED_INTERVENTIONS and target
            and grounding_status in ("grounded", "partially_grounded")):
        try:
            # SAVEPOINT: a failed generation (incl. a DB error inside B's code) is rolled back
            # on its own and cannot poison the transaction holding the attempt and observation.
            with db.begin_nested():
                assessment = svc.generate_assessment(
                    db, user_id=user_id, course_id=course, concept_id=target,
                    target_misconception_id=diag.misconception_id if diag and target == diag.concept_id else None,
                    retrieval=retrieval)
            trace.step("generate_assessment", decision="created")
        except Exception as exc:
            logger.warning("learn: assessment generation failed (%s)", type(exc).__name__)
            trace.step("generate_assessment", decision="failed",
                       data={"error": exc.kind if isinstance(exc, LLMError) else "error"})
    else:
        trace.step("generate_assessment", decision="skipped")

    trace.finish(status)
    db.commit()
    return LearnResponse(
        status=status,
        grounding=GroundingInfo(status=grounding_status, top_score=retrieval.top_score,
                                chunk_count=len(retrieval.chunks)),
        diagnosis=_diag_out(diag), intervention=intervention, explanation=explanation, assessment=assessment,
        learner_context=LearnerContext(misconception_count=misconception_count,
                                       concept_mastery=mastery.p_mastery if mastery else None,
                                       weak_prerequisites=[w.concept_id for w in weak]),
        trace_id=trace.trace_id)
