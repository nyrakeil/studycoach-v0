# Owner: A
"""
Learner memory v1 (A-017, API_CONTRACTS §4.6, D-011).

- confirmed      -> one append-only observation + stats update (same transaction)
- low_confidence / unclassified -> unverified_observations only (never stats)
- no_error       -> skipped
- Idempotent per source: a repeat returns "duplicate" and changes nothing.
- A confirmed diagnosis is re-validated against the course taxonomy here as
  well; an invalid one is refused (never stored as confirmed).
- The caller owns the transaction (no commit here). Callers must not call this
  for failed or fallback runs: there is no diagnosis to record then.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.contracts.diagnosis import DiagnosisResult
from app.contracts.memory import MisconceptionStat, ObservationOutcome, SourceType
from app.db.models_memory import LearnerMisconceptionStat, MisconceptionObservation, UnverifiedObservation
from app.intelligence import taxonomy


class InvalidDiagnosisError(ValueError):
    """A 'confirmed' diagnosis whose IDs are not in the course taxonomy."""


def record_observation(db: Session, *, user_id: UUID, course_id: str, source_type: SourceType,
                       source_id: UUID, diagnosis: DiagnosisResult) -> ObservationOutcome:
    if diagnosis.status == "no_error":
        return "skipped"

    if diagnosis.status in ("low_confidence", "unclassified"):
        stmt = insert(UnverifiedObservation).values(
            user_id=user_id, course_id=course_id, source_type=source_type, source_id=source_id,
            diagnosis_status=diagnosis.status, proposed_concept_id=diagnosis.concept_id,
            proposed_misconception_id=diagnosis.misconception_id, confidence=diagnosis.confidence,
            rationale=diagnosis.rationale[:2000],
        ).on_conflict_do_nothing(index_elements=["source_type", "source_id"]).returning(UnverifiedObservation.id)
        return "unverified" if db.execute(stmt).first() else "duplicate"

    mid, cid = diagnosis.misconception_id, diagnosis.concept_id
    if not (mid and cid and mid.startswith(course_id + ".")
            and taxonomy.validate(db, concept_id=cid, misconception_id=mid)):
        raise InvalidDiagnosisError("confirmed diagnosis does not match the course taxonomy")

    now = datetime.now(timezone.utc)
    inserted = db.execute(
        insert(MisconceptionObservation).values(
            user_id=user_id, course_id=course_id, misconception_id=mid, concept_id=cid,
            source_type=source_type, source_id=source_id, confidence=diagnosis.confidence,
            evidence={"chunk_ids": [str(c) for c in diagnosis.evidence_chunk_ids]}, observed_at=now,
        ).on_conflict_do_nothing(index_elements=["source_type", "source_id", "misconception_id"])
        .returning(MisconceptionObservation.id)
    ).first()
    if not inserted:
        return "duplicate"

    stats = insert(LearnerMisconceptionStat).values(
        user_id=user_id, misconception_id=mid, course_id=course_id, concept_id=cid,
        count=1, first_seen=now, last_seen=now)
    db.execute(stats.on_conflict_do_update(
        index_elements=["user_id", "misconception_id"],
        set_={"count": LearnerMisconceptionStat.count + 1, "last_seen": stats.excluded.last_seen}))
    return "confirmed"


def learner_misconceptions(db: Session, *, user_id: UUID, course_id: str) -> list[MisconceptionStat]:
    rows = db.execute(
        select(LearnerMisconceptionStat)
        .where(LearnerMisconceptionStat.user_id == user_id, LearnerMisconceptionStat.course_id == course_id)
        .order_by(LearnerMisconceptionStat.count.desc(), LearnerMisconceptionStat.last_seen.desc())
    ).scalars().all()
    return [MisconceptionStat(misconception_id=r.misconception_id, concept_id=r.concept_id, count=r.count,
                              first_seen=r.first_seen, last_seen=r.last_seen) for r in rows]


def observation_history(db: Session, *, user_id: UUID, misconception_id: str) -> list[dict[str, Any]]:
    rows = db.execute(
        select(MisconceptionObservation)
        .where(MisconceptionObservation.user_id == user_id,
               MisconceptionObservation.misconception_id == misconception_id)
        .order_by(MisconceptionObservation.observed_at)
    ).scalars().all()
    return [{"observed_at": r.observed_at, "source_type": r.source_type, "source_id": r.source_id,
             "confidence": r.confidence} for r in rows]


def unverified_count(db: Session, *, user_id: UUID, course_id: str) -> int:
    from sqlalchemy import func
    return db.execute(select(func.count()).select_from(UnverifiedObservation).where(
        UnverifiedObservation.user_id == user_id, UnverifiedObservation.course_id == course_id)).scalar_one()


StatusLiteral = Literal["confirmed", "unverified", "skipped", "duplicate"]
