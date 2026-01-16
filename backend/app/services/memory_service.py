import uuid
from datetime import datetime
from typing import Any, Dict, List

from sqlalchemy.orm import Session
from sqlalchemy import desc
from app.models import MemoryUnit


def get_recent_memories(db: Session, user_id: uuid.UUID, limit: int = 10) -> List[Dict[str, Any]]:
    rows = (
        db.query(MemoryUnit)
        .filter(MemoryUnit.user_id == user_id)
        .order_by(desc(MemoryUnit.last_seen))
        .limit(limit)
        .all()
    )

    out: List[Dict[str, Any]] = []
    for r in rows:
        out.append({
            "id": str(r.id),
            "pattern_key": r.pattern_key,
            "summary": r.summary,
            "frequency": r.frequency,
            "last_seen": r.last_seen.isoformat() if r.last_seen else None,
            "metadata": r.metadata_json or {},
        })
    return out


def upsert_memory_unit(
    db: Session,
    user_id: uuid.UUID,
    pattern_key: str,
    summary: str,
    metadata: Dict[str, Any],
) -> MemoryUnit:
    existing = (
        db.query(MemoryUnit)
        .filter(MemoryUnit.user_id == user_id, MemoryUnit.pattern_key == pattern_key)
        .first()
    )

    now = datetime.utcnow()

    if existing:
        existing.frequency = (existing.frequency or 0) + 1
        existing.summary = summary
        existing.last_seen = now
        existing.metadata_json = metadata or {}
        db.add(existing)
        db.commit()
        db.refresh(existing)
        return existing

    created = MemoryUnit(
        user_id=user_id,
        pattern_key=pattern_key,
        summary=summary,
        frequency=1,
        metadata_json=metadata or {},
        last_seen=now,
    )
    db.add(created)
    db.commit()
    db.refresh(created)
    return created
