# Owner: A
"""Learner memory contracts (API_CONTRACTS §4.6, D-011)."""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from app.contracts.common import ContractModel

SourceType = Literal["attempt", "assessment"]
ObservationOutcome = Literal["confirmed", "unverified", "skipped", "duplicate"]


class MisconceptionStat(ContractModel):
    misconception_id: str
    concept_id: str
    count: int
    first_seen: datetime
    last_seen: datetime
