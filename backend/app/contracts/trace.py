# Owner: A
"""Execution trace contracts (API_CONTRACTS §3.9, §4.9). No raw prompts or student text in `data`."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Optional
from uuid import UUID

from app.contracts.common import ContractModel

Workflow = Literal["learn", "submit", "ingest"]
TraceStatus = Literal["completed", "ungrounded", "clarify", "failed"]


class TraceSummary(ContractModel):
    trace_id: UUID
    workflow: Workflow
    status: Optional[TraceStatus] = None  # None while running
    started_at: datetime
    duration_ms: Optional[int] = None


class TraceStep(ContractModel):
    seq: int
    step: str
    decision: Optional[str] = None
    duration_ms: Optional[int] = None
    data: dict[str, Any] = {}


class TraceDetail(ContractModel):
    trace_id: UUID
    workflow: Workflow
    status: Optional[TraceStatus] = None
    steps: list[TraceStep]
