# Owner: A
"""
Execution traces (A-022, API_CONTRACTS §4.9, BLUEPRINT §8.9).

Steps are buffered in memory and written by finish(), so a trace survives a
rollback of the learning writes (finish after rollback, then commit). Step data
is restricted to IDs, scores, counts, booleans and short codes: strings longer
than MAX_STR are cut, nested structures are limited, so raw prompts or student
text cannot end up in a trace by accident. The caller commits.
"""
from __future__ import annotations

import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Literal, Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.contracts.trace import TraceDetail, TraceStep, TraceSummary
from app.db.models_trace import AgentTrace, AgentTraceStep

MAX_STR = 120
MAX_ITEMS = 20


def sanitize(value: Any, depth: int = 0) -> Any:
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, (UUID, datetime)):
        return str(value)
    if isinstance(value, str):
        return value if len(value) <= MAX_STR else value[:MAX_STR] + "…"
    if depth >= 2:
        return "<omitted>"
    if isinstance(value, dict):
        return {str(k)[:40]: sanitize(v, depth + 1) for k, v in list(value.items())[:MAX_ITEMS]}
    if isinstance(value, (list, tuple, set)):
        return [sanitize(v, depth + 1) for v in list(value)[:MAX_ITEMS]]
    return type(value).__name__


class TraceRecorder:
    def __init__(self, db: Session, *, user_id: UUID, workflow: Literal["learn", "submit", "ingest"],
                 request_id: Optional[str] = None, model: Optional[str] = None):
        self.db = db
        self.user_id = user_id
        self.workflow = workflow
        self.request_id = request_id[:64] if request_id else None
        self.model = model
        self.trace_id = uuid.uuid4()
        self.started_at = datetime.now(timezone.utc)
        self._t0 = self._last = time.perf_counter()
        self.steps: list[TraceStep] = []

    def step(self, name: str, *, decision: Optional[str] = None, data: Optional[dict] = None) -> None:
        now = time.perf_counter()
        self.steps.append(TraceStep(seq=len(self.steps) + 1, step=name[:60],
                                    decision=decision[:MAX_STR] if decision else None,
                                    duration_ms=int((now - self._last) * 1000), data=sanitize(data or {})))
        self._last = now

    def finish(self, status: Literal["completed", "ungrounded", "clarify", "failed"]) -> UUID:
        duration = int((time.perf_counter() - self._t0) * 1000)
        error = next((s.data.get("error") for s in reversed(self.steps) if s.decision == "failed"), None)
        trace = AgentTrace(id=self.trace_id, user_id=self.user_id, workflow=self.workflow, status=status,
                           request_id=self.request_id, model=self.model, started_at=self.started_at,
                           finished_at=self.started_at + timedelta(milliseconds=duration), duration_ms=duration,
                           error_code=str(error)[:60] if error else None)
        trace.steps = [AgentTraceStep(seq=s.seq, step=s.step, decision=s.decision, duration_ms=s.duration_ms,
                                      data=s.data) for s in self.steps]
        self.db.add(trace)
        return self.trace_id


def list_traces(db: Session, *, user_id: UUID, limit: int = 20) -> list[TraceSummary]:
    rows = db.execute(select(AgentTrace).where(AgentTrace.user_id == user_id)
                      .order_by(AgentTrace.started_at.desc()).limit(limit)).scalars().all()
    return [TraceSummary(trace_id=r.id, workflow=r.workflow, status=r.status, started_at=r.started_at,
                         duration_ms=r.duration_ms) for r in rows]


def get_trace(db: Session, *, user_id: UUID, trace_id: UUID) -> Optional[TraceDetail]:
    """None if missing OR owned by another user (callers return the same 404 for both)."""
    r = db.execute(select(AgentTrace).where(AgentTrace.id == trace_id, AgentTrace.user_id == user_id)).scalar_one_or_none()
    if r is None:
        return None
    return TraceDetail(trace_id=r.id, workflow=r.workflow, status=r.status,
                       steps=[TraceStep(seq=s.seq, step=s.step, decision=s.decision, duration_ms=s.duration_ms,
                                        data=s.data or {}) for s in r.steps])
