# Owner: B. Transcribed by A from API_CONTRACTS §4.7 for S-003; reviewed by B (S-003). Changes need A's 👍.
"""BKT mastery contract (API_CONTRACTS §4.7, D-010)."""
from __future__ import annotations

from typing import Literal

from pydantic import Field

from app.contracts.common import ContractModel

MasteryState = Literal["insufficient_evidence", "learning", "mastered"]

MASTERY_THRESHOLD = 0.85
MIN_OBSERVATIONS = 3
MIN_DISTINCT_ITEMS = 2


def mastery_state(p_mastery: float, n_observations: int, distinct_items: int) -> MasteryState:
    """D-010: insufficient_evidence below 3 valid graded observations."""
    if n_observations < MIN_OBSERVATIONS:
        return "insufficient_evidence"
    if p_mastery >= MASTERY_THRESHOLD and distinct_items >= MIN_DISTINCT_ITEMS:
        return "mastered"
    return "learning"


class MasteryEstimate(ContractModel):
    concept_id: str
    p_mastery: float = Field(ge=0.0, le=1.0)
    n_observations: int = Field(ge=0)  # valid graded observations
    distinct_items: int = Field(ge=0)
    state: MasteryState
    # BKT params are uncalibrated prototype assumptions (BLUEPRINT §8.8)
