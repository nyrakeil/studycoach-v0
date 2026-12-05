from typing import List, Optional, Dict, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from sqlalchemy import desc

from app.core.auth import CurrentUser, get_current_user
from app.core.legacy import legacy_user_id
from app.database import get_db
from app.models import MemoryUnit
from app.services.memory_service import exclude_fallback_rows


router = APIRouter(prefix="/me", tags=["me"])


@router.get("/patterns")
def get_my_patterns(user_id: Optional[str] = None, limit: int = Query(default=20, ge=1, le=100),
                    user: CurrentUser = Depends(get_current_user),
                    db: Session = Depends(get_db)) -> List[Dict[str, Any]]:
    user_uuid = legacy_user_id(user_id, user)

    # Fallback rows written before A-002 are hidden, not deleted (A-004).
    rows = (
        exclude_fallback_rows(db.query(MemoryUnit).filter(MemoryUnit.user_id == user_uuid))
        .order_by(desc(MemoryUnit.frequency), desc(MemoryUnit.last_seen))
        .limit(limit)
        .all()
    )

    out: List[Dict[str, Any]] = []
    for r in rows:
        out.append({
            "memory_unit_id": str(r.id),
            "pattern_key": r.pattern_key,
            "summary": r.summary,
            "frequency": int(r.frequency or 1),
            "last_seen": r.last_seen.isoformat() if r.last_seen else None,
            "metadata": r.metadata_json or {},
        })

    return out
