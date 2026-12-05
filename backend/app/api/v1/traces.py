# Owner: A
"""GET /api/v1/traces, /api/v1/traces/{trace_id} (API_CONTRACTS §3.9). Owner-only; others get 404."""
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.contracts.trace import TraceDetail, TraceSummary
from app.core.auth import CurrentUser, get_current_user
from app.core.errors import not_found
from app.database import get_db
from app.intelligence import traces

router = APIRouter(prefix="/api/v1", tags=["v1: traces"])


@router.get("/traces", response_model=list[TraceSummary])
def list_my_traces(limit: int = Query(default=20, ge=1, le=100), user: CurrentUser = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    return traces.list_traces(db, user_id=user.user_id, limit=limit)


@router.get("/traces/{trace_id}", response_model=TraceDetail)
def get_my_trace(trace_id: UUID, user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    t = traces.get_trace(db, user_id=user.user_id, trace_id=trace_id)
    if t is None:
        raise not_found("Trace")
    return t
