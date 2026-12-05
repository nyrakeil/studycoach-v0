# Owner: A
"""Taxonomy and diagnosis contracts (API_CONTRACTS §4.5)."""
from __future__ import annotations

from typing import Optional
from uuid import UUID

from pydantic import Field, model_validator

from app.contracts.common import ContractModel, DiagnosisStatus, is_child_id


class MisconceptionRef(ContractModel):
    misconception_id: str
    concept_id: str
    name: str
    description: str


class DiagnosisResult(ContractModel):
    status: DiagnosisStatus
    concept_id: Optional[str] = None
    misconception_id: Optional[str] = None
    confidence: float = Field(ge=0.0, le=1.0)
    rationale: str
    evidence_chunk_ids: list[UUID] = []

    @model_validator(mode="after")
    def _ids_consistent(self) -> "DiagnosisResult":
        # A confirmed diagnosis always names a misconception namespaced under its concept.
        # Membership in the course taxonomy is checked separately (taxonomy.validate).
        if self.status == "confirmed":
            if not (self.concept_id and self.misconception_id):
                raise ValueError("confirmed diagnosis needs concept_id and misconception_id")
            if not is_child_id(self.misconception_id, self.concept_id):
                raise ValueError("misconception_id must be namespaced under concept_id")
        if self.status == "no_error" and self.misconception_id is not None:
            raise ValueError("no_error diagnosis cannot carry a misconception_id")
        return self
