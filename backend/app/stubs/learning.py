# Owner: B
"""
Stand-ins for B's learning interfaces (API_CONTRACTS §4.7, §4.8):
mastery.get_mastery/apply_evidence, assessment.generate, grading.submit.

Same signatures and semantics as the real modules; no database, no LLM.
State is in-memory and per process: call reset() between tests.

  - BKT uses the real update equations and the provisional parameters of
    BLUEPRINT §8.8 (uncalibrated prototype assumptions).
  - generate() keeps the private item (expected answer, rubric) inside the stub
    and returns only AssessmentPublic. fail_next_generate() raises LLMError.
  - submit() grades with set_next_verdict() (default "correct"), is idempotent on
    (user_id, idempotency_key), raises IdempotencyConflict for a reused key with a
    different answer and AssessmentNotFound for unknown or foreign items.
    fail_next_submit() raises LLMError and writes nothing (retry allowed).
"""
from __future__ import annotations

import hashlib
import uuid
from typing import Any, Literal, Optional
from uuid import UUID

from app.contracts.assessment import (
    AssessmentNotFound, AssessmentPublic, IdempotencyConflict, MasteryChange, Recommendation,
    SourceRef, SubmissionResult,
)
from app.contracts.common import LLMError, LLMErrorKind
from app.contracts.mastery import MasteryEstimate, mastery_state
from app.contracts.retrieval import RetrievalResult

P_L0, P_T, P_S = 0.20, 0.10, 0.10
P_G = {"short_answer": 0.20, "mcq": 0.25}

Verdict = Literal["correct", "partially_correct", "incorrect"]

# ---- mastery (§4.7) ---------------------------------------------------------------

_mastery: dict[tuple[UUID, str], dict[str, Any]] = {}
_applied: dict[UUID, tuple[MasteryEstimate, MasteryEstimate]] = {}


def _estimate(concept_id: str, row: Optional[dict[str, Any]]) -> MasteryEstimate:
    if row is None:
        return MasteryEstimate(concept_id=concept_id, p_mastery=P_L0, n_observations=0,
                               distinct_items=0, state="insufficient_evidence")
    n, items = row["n"], len(row["items"])
    return MasteryEstimate(concept_id=concept_id, p_mastery=row["p"], n_observations=n,
                           distinct_items=items, state=mastery_state(row["p"], n, items))


def set_mastery(user_id: UUID, concept_id: str, p_mastery: float, n_observations: int,
                distinct_items: Optional[int] = None) -> None:
    """Test helper: put a learner in a given mastery state."""
    items = n_observations if distinct_items is None else distinct_items
    _mastery[(user_id, concept_id)] = {"p": p_mastery, "n": n_observations,
                                       "items": {uuid.uuid4() for _ in range(items)}}


def get_mastery(db: Any, *, user_id: UUID, concept_ids: list[str]) -> dict[str, MasteryEstimate]:
    """Unseen concepts return the prior (p=P(L0), n=0)."""
    return {c: _estimate(c, _mastery.get((user_id, c))) for c in concept_ids}


def bkt_update(p: float, correct: bool, guess: float, slip: float = P_S, learn: float = P_T) -> float:
    if correct:
        post = p * (1 - slip) / (p * (1 - slip) + (1 - p) * guess)
    else:
        post = p * slip / (p * slip + (1 - p) * (1 - guess))
    return post + (1 - post) * learn


def apply_evidence(db: Any, *, user_id: UUID, concept_id: str, assessment_id: UUID,
                   submission_id: UUID, correct: bool, kind: str) -> tuple[MasteryEstimate, MasteryEstimate]:
    """Deterministic BKT. Idempotent on submission_id. Returns (before, after)."""
    if submission_id in _applied:
        return _applied[submission_id]
    key = (user_id, concept_id)
    before = _estimate(concept_id, _mastery.get(key))
    row = _mastery.setdefault(key, {"p": P_L0, "n": 0, "items": set()})
    row["p"] = bkt_update(row["p"], correct, P_G.get(kind, P_G["short_answer"]))
    row["n"] += 1
    row["items"].add(assessment_id)
    result = (before, _estimate(concept_id, row))
    _applied[submission_id] = result
    return result


# ---- assessment (§4.8) ------------------------------------------------------------

_items: dict[UUID, dict[str, Any]] = {}
_generate_failure: Optional[LLMErrorKind] = None


def fail_next_generate(kind: LLMErrorKind = "unavailable") -> None:
    global _generate_failure
    _generate_failure = kind


def generate(db: Any, *, user_id: UUID, course_id: str, concept_id: str,
             target_misconception_id: Optional[str], retrieval: RetrievalResult) -> AssessmentPublic:
    """Stores the private item (expected_answer, rubric, source_chunk_ids). Raises LLMError."""
    global _generate_failure
    if _generate_failure is not None:
        kind, _generate_failure = _generate_failure, None
        raise LLMError(kind, "stub generate failure")
    aid = uuid.uuid4()
    refs = [SourceRef(chunk_id=c.chunk_id, filename=c.filename, page_start=c.page_start,
                      page_end=c.page_end) for c in retrieval.chunks[:2]]
    _items[aid] = {
        "user_id": user_id, "course_id": course_id, "concept_id": concept_id,
        "target_misconception_id": target_misconception_id, "kind": "short_answer",
        "expected_answer": "stub expected answer", "rubric": ["mentions the key idea"],
        "status": "open",
    }
    return AssessmentPublic(assessment_id=aid, concept_id=concept_id,
                            target_misconception_id=target_misconception_id, kind="short_answer",
                            question=f"[stub] Explain the key idea of {concept_id} in your own words.",
                            source_refs=refs, status="open")


# ---- grading (§4.8) ---------------------------------------------------------------

_submissions: dict[tuple[UUID, UUID], dict[str, Any]] = {}
_next_verdict: Verdict = "correct"
_submit_failure: Optional[LLMErrorKind] = None


def set_next_verdict(verdict: Verdict) -> None:
    global _next_verdict
    _next_verdict = verdict


def fail_next_submit(kind: LLMErrorKind = "unavailable") -> None:
    global _submit_failure
    _submit_failure = kind


def _recommend(verdict: Verdict, after: MasteryEstimate) -> Recommendation:
    if verdict != "correct":
        return Recommendation(type="remediate", target_concept_id=after.concept_id,
                              reason="answer not fully correct")
    if after.state == "mastered":
        return Recommendation(type="advance", target_concept_id=None, reason="concept mastered")
    return Recommendation(type="practice_more", target_concept_id=after.concept_id,
                          reason="correct, mastery not yet established")


def submit(db: Any, *, user_id: UUID, assessment_id: UUID, answer: str,
           idempotency_key: UUID) -> SubmissionResult:
    """Owns its transaction: grade -> submission + apply_evidence (+ observation) -> commit."""
    global _submit_failure
    answer_hash = hashlib.sha256(answer.encode("utf-8")).hexdigest()
    prior = _submissions.get((user_id, idempotency_key))
    if prior is not None:
        if prior["answer_sha256"] != answer_hash or prior["assessment_id"] != assessment_id:
            raise IdempotencyConflict("idempotency key reused with a different request")
        return prior["result"]
    item = _items.get(assessment_id)
    if item is None or item["user_id"] != user_id:
        raise AssessmentNotFound(str(assessment_id))
    if item["status"] == "graded":
        raise IdempotencyConflict("assessment already graded")
    if _submit_failure is not None:  # grading failed: nothing stored, retry allowed
        kind, _submit_failure = _submit_failure, None
        raise LLMError(kind, "stub grading failure")
    verdict = _next_verdict
    submission_id = uuid.uuid4()
    before, after = apply_evidence(db, user_id=user_id, concept_id=item["concept_id"],
                                   assessment_id=assessment_id, submission_id=submission_id,
                                   correct=verdict == "correct", kind=item["kind"])
    score = {"correct": 1.0, "partially_correct": 0.5, "incorrect": 0.0}[verdict]
    result = SubmissionResult(
        submission_id=submission_id, verdict=verdict, score=score, feedback=f"[stub] {verdict}",
        criteria_met=list(item["rubric"]) if verdict == "correct" else [],
        mastery=MasteryChange(concept_id=item["concept_id"], p_before=before.p_mastery,
                              p_after=after.p_mastery, n_observations=after.n_observations,
                              state=after.state),
        recommendation=_recommend(verdict, after),
    )
    item["status"] = "graded"
    _submissions[(user_id, idempotency_key)] = {"answer_sha256": answer_hash,
                                                "assessment_id": assessment_id, "result": result}
    return result


def reset() -> None:
    global _next_verdict, _generate_failure, _submit_failure
    _mastery.clear()
    _applied.clear()
    _items.clear()
    _submissions.clear()
    _next_verdict = "correct"
    _generate_failure = None
    _submit_failure = None
