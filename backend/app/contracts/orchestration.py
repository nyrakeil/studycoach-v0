# Owner: A
"""Policy, learn endpoint and profile contracts (API_CONTRACTS §3.5, §3.8, §4.9)."""
from __future__ import annotations

from typing import Literal, Optional
from uuid import UUID

from pydantic import Field

from app.contracts.assessment import AssessmentPublic
from app.contracts.common import MAX_ANSWER_CHARS, MAX_QUESTION_CHARS, ConceptRef, ContractModel
from app.contracts.diagnosis import DiagnosisResult
from app.contracts.mastery import MasteryEstimate
from app.contracts.memory import MisconceptionStat

InterventionType = Literal[
    "explain_and_check", "targeted_contrast", "prerequisite_remediation", "advance",
    "clarify", "general_feedback", "ungrounded", "error",
]


class PolicySignals(ContractModel):
    failure: bool
    grounding_sufficient: bool
    diagnosis: Optional[DiagnosisResult] = None
    misconception_count: int = 0  # occurrences including the current one
    concept_mastery: Optional[MasteryEstimate] = None
    weak_prerequisites: list[ConceptRef] = []
    answer_correct: Optional[bool] = None


class Intervention(ContractModel):
    type: InterventionType
    reason: str
    target_concept_id: Optional[str] = None


# ---- POST /api/v1/learn ----------------------------------------------------

class LearnRequest(ContractModel):
    course_id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    question: str = Field(min_length=1, max_length=MAX_QUESTION_CHARS)
    student_answer: Optional[str] = Field(default=None, max_length=MAX_ANSWER_CHARS)
    # Idempotency is the Idempotency-Key header (D-047), not a body field: the body is hashed.


class GroundingInfo(ContractModel):
    status: Literal["grounded", "partially_grounded", "ungrounded"]
    top_score: Optional[float] = None
    chunk_count: int = 0


class DiagnosisOut(ContractModel):
    status: Optional[Literal["confirmed", "low_confidence", "unclassified", "no_error"]] = None
    concept_id: Optional[str] = None
    misconception_id: Optional[str] = None
    confidence: Optional[float] = None
    rationale: Optional[str] = None


class CitationOut(ContractModel):
    chunk_id: UUID
    document_id: UUID
    filename: str
    page_start: int
    page_end: int
    quote: Optional[str] = None


class ExplanationOut(ContractModel):
    text: str
    citations: list[CitationOut] = []


class LearnerContext(ContractModel):
    misconception_count: int = 0
    # Raw BKT probability (uncalibrated). Only an established estimate when mastery_state is
    # "learning" or "mastered"; with "insufficient_evidence" it is provisional (additive field, 2026-12-06).
    concept_mastery: Optional[float] = None
    mastery_state: Optional[Literal["insufficient_evidence", "learning", "mastered"]] = None
    weak_prerequisites: list[str] = []


class LearnResponse(ContractModel):
    """200 body. status=failed is never a 200: it is a 502/503 error envelope."""

    status: Literal["completed", "ungrounded", "clarify"]
    grounding: GroundingInfo
    diagnosis: DiagnosisOut
    intervention: Intervention
    explanation: Optional[ExplanationOut] = None
    assessment: Optional[AssessmentPublic] = None
    learner_context: LearnerContext
    trace_id: UUID


# ---- GET /api/v1/profile ---------------------------------------------------

class RecentAttempt(ContractModel):
    attempt_id: UUID
    question: str
    status: str
    misconception_id: Optional[str] = None
    created_at: str


class ProfileOut(ContractModel):
    misconceptions: list[MisconceptionStat]
    mastery: list[MasteryEstimate]
    unverified_count: int
    recent_attempts: list[RecentAttempt] = []
