# Owner: B. Transcribed by A from API_CONTRACTS §3.2/§3.4/§4.4 for S-003; reviewed by B (S-003). Changes need A's 👍.
"""Documents and concept-graph contracts."""
from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional
from uuid import UUID

from app.contracts.common import ConceptRef, ContractModel


class DocumentOut(ContractModel):
    document_id: UUID
    course_id: str
    filename: str
    status: Literal["processing", "ready", "failed"]
    error_code: Optional[str] = None
    page_count: Optional[int] = None
    chunk_count: int = 0
    flagged_chunk_count: int = 0
    created_at: datetime


class ConceptOut(ContractModel):
    concept_id: str
    name: str
    description: Optional[str] = None
    prerequisite_ids: list[str] = []


class GraphCycleError(ValueError):
    """Raised by validate_acyclic with the offending cycle."""

    def __init__(self, cycle: list[str]):
        super().__init__("prerequisite cycle: " + " -> ".join(cycle))
        self.cycle = cycle


__all__ = ["ConceptOut", "ConceptRef", "DocumentOut", "GraphCycleError"]
