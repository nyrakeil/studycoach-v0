import uuid
from datetime import datetime
from typing import Any, Dict, List

from sqlalchemy.orm import Session, Query
from sqlalchemy import desc, or_
from app.models import MemoryUnit

# Pattern keys written by deterministic fallbacks before A-002 (not real diagnoses).
FALLBACK_PATTERN_KEYS = ("fallback_mode", "fallback_mode_no_ca", "setup_missing_anthropic_key")


def exclude_fallback_rows(q: Query) -> Query:
    """
    Hide memory rows that came from LLM fallbacks (A-002/A-004).

    Production still holds such rows; they are filtered on read rather than
    deleted (deletion needs approval, TASK_BOARD A-004). A row is treated as a
    fallback if its pattern_key is a known fallback key or its metadata has
    "fallback": true.
    """
    return q.filter(
        MemoryUnit.pattern_key.notin_(FALLBACK_PATTERN_KEYS),
        or_(MemoryUnit.metadata_json.is_(None), ~MemoryUnit.metadata_json.contains({"fallback": True})),
    )


def get_recent_memories(db: Session, user_id: uuid.UUID, limit: int = 10) -> List[Dict[str, Any]]:
    rows = (
        exclude_fallback_rows(db.query(MemoryUnit).filter(MemoryUnit.user_id == user_id))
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
