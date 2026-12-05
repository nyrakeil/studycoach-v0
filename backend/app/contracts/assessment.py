# Owner: B. Transcribed by A from API_CONTRACTS §3.6 for S-003; reviewed by B (S-003). Changes need A's 👍.
"""Assessment contracts. The public view never carries expected_answer or rubric."""
from __future__ import annotations

from typing import Literal, Optional
from uuid import UUID

from pydantic import Field

from app.contracts.common import MAX_ANSWER_CHARS, ContractModel
from app.contracts.mastery import MasteryState


class SourceRef(ContractModel):
    chunk_id: UUID
    filename: str
    page_start: int
    page_end: int


class AssessmentPublic(ContractModel):
    """Safe to send to the frontend. Must never gain expected_answer/rubric fields."""

    assessment_id: UUID
    concept_id: str
    target_misconception_id: Optional[str] = None
    kind: Literal["short_answer", "mcq"]
    question: str
    options: Optional[list[str]] = None
    source_refs: list[SourceRef] = []
    status: Literal["open", "graded"] = "open"


class SubmissionRequest(ContractModel):
    answer: str = Field(min_length=1, max_length=MAX_ANSWER_CHARS)
    idempotency_key: UUID


class MasteryChange(ContractModel):
    concept_id: str
    p_before: float
    p_after: float
    n_observations: int
    state: MasteryState


class Recommendation(ContractModel):
    type: Literal["remediate", "practice_more", "advance"]
    target_concept_id: Optional[str] = None
    reason: str


class SubmissionResult(ContractModel):
    submission_id: UUID
    verdict: Literal["correct", "partially_correct", "incorrect"]
    score: float = Field(ge=0.0, le=1.0)
    feedback: str
    criteria_met: list[str] = []
    mastery: MasteryChange
    recommendation: Recommendation


# ---- failure types of learning.assessment / learning.grading (API_CONTRACTS §4.8) ----
# Shared so callers (orchestrator, API) can handle them without importing B internals.

class AssessmentNotFound(LookupError):
    """Unknown assessment, or one owned by another user (the API maps both to 404)."""


class IdempotencyConflict(ValueError):
    """Same idempotency key reused with a different answer (the API maps it to 409)."""
