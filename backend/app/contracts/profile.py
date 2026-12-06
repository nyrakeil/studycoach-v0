# Owner: A
"""Profile API contracts (API_CONTRACTS §3.8, A-024)."""
from __future__ import annotations

from datetime import datetime
from typing import Optional
from uuid import UUID

from app.contracts.common import ContractModel
from app.contracts.mastery import MasteryEstimate
from app.contracts.memory import MisconceptionStat, SourceType


class ProfileMisconception(MisconceptionStat):
    name: str  # from the reviewed taxonomy, for display


class RecentAttempt(ContractModel):
    attempt_id: UUID
    created_at: datetime
    concept_id: Optional[str] = None
    diagnosis_status: Optional[str] = None
    status: Optional[str] = None            # completed | ungrounded | clarify | failed
    misconception_id: Optional[str] = None  # only when the diagnosis was confirmed
    trace_id: Optional[UUID] = None         # links to the execution inspector


class ProfileOut(ContractModel):
    course_id: str
    misconceptions: list[ProfileMisconception]
    # False while B's mastery engine is not deployed: the UI must then say
    # "mastery not available", never show a number (A-032).
    mastery_available: bool
    mastery: list[MasteryEstimate]
    unverified_count: int
    # Empty until A-015 adds attempts.course_id (v0 attempts have no course).
    recent_attempts: list[RecentAttempt]


class ObservationOut(ContractModel):
    observed_at: datetime
    source_type: SourceType
    confidence: float
    attempt_id: Optional[UUID] = None
    submission_id: Optional[UUID] = None
