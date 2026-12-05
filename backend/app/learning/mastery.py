# Owner: B
"""
Mastery service (B-022; API_CONTRACTS §4.7). Deterministic BKT over graded submissions.

- get_mastery(): unseen concepts return the prior (p = P(L0), n = 0, insufficient_evidence).
- apply_evidence(): idempotent on submission_id (UNIQUE on mastery_events). The state row is
  locked (SELECT ... FOR UPDATE) so concurrent submissions on one concept serialise.
  Never commits: the caller (grading.submit) owns the transaction, so the submission, the
  mastery event and the state change are written together or not at all.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.contracts.mastery import MasteryEstimate, mastery_state
from app.db.models_knowledge import Concept
from app.db.models_learning import AssessmentSubmission, MasteryEvent, MasteryState
from app.learning import bkt


def _estimate(concept_id: str, p: float, n: int, items: int) -> MasteryEstimate:
    return MasteryEstimate(concept_id=concept_id, p_mastery=round(float(p), 6), n_observations=n,
                           distinct_items=items, state=mastery_state(p, n, items))


def prior(concept_id: str) -> MasteryEstimate:
    return _estimate(concept_id, bkt.DEFAULT_PARAMS.p_l0, 0, 0)


def get_mastery(db: Session, *, user_id: UUID, concept_ids: list[str]) -> dict[str, MasteryEstimate]:
    """Unseen concepts return the prior (p=P(L0), n=0)."""
    if not concept_ids:
        return {}
    rows = db.scalars(select(MasteryState).where(MasteryState.user_id == user_id,
                                                 MasteryState.concept_id.in_(concept_ids))).all()
    found = {r.concept_id: _estimate(r.concept_id, r.p_mastery, r.n_observations, r.distinct_items) for r in rows}
    return {c: found.get(c) or prior(c) for c in concept_ids}


def course_mastery(db: Session, *, user_id: UUID, course_id: str) -> list[MasteryEstimate]:
    """Every concept of the course the user has evidence for (profile / practice)."""
    rows = db.scalars(select(MasteryState).where(MasteryState.user_id == user_id,
                                                 MasteryState.course_id == course_id)
                      .order_by(MasteryState.concept_id)).all()
    return [_estimate(r.concept_id, r.p_mastery, r.n_observations, r.distinct_items) for r in rows]


def _replayed(db: Session, user_id: UUID, ev: MasteryEvent) -> tuple[MasteryEstimate, MasteryEstimate]:
    """Reconstruct (before, after) for an already applied submission."""
    upto = db.execute(
        select(func.count(), func.count(func.distinct(AssessmentSubmission.assessment_id)))
        .select_from(MasteryEvent).join(AssessmentSubmission, AssessmentSubmission.id == MasteryEvent.submission_id)
        .where(MasteryEvent.user_id == user_id, MasteryEvent.concept_id == ev.concept_id,
               (MasteryEvent.created_at < ev.created_at)
               | ((MasteryEvent.created_at == ev.created_at) & (MasteryEvent.id <= ev.id)))).one()
    n_after, items_after = int(upto[0]), int(upto[1])
    return (_estimate(ev.concept_id, ev.p_before, n_after - 1, max(0, items_after - 1)),
            _estimate(ev.concept_id, ev.p_after, n_after, items_after))


def apply_evidence(db: Session, *, user_id: UUID, concept_id: str, assessment_id: UUID,
                   submission_id: UUID, correct: bool, kind: str) -> tuple[MasteryEstimate, MasteryEstimate]:
    """Deterministic BKT. Idempotent on submission_id. Returns (before, after). Caller commits.
    The submission row (submission_id) must already exist in this transaction."""
    existing = db.scalar(select(MasteryEvent).where(MasteryEvent.submission_id == submission_id,
                                                    MasteryEvent.user_id == user_id))
    if existing is not None:
        return _replayed(db, user_id, existing)

    course_id = db.scalar(select(Concept.course_id).where(Concept.id == concept_id))
    if course_id is None:
        raise ValueError(f"unknown concept {concept_id!r}")
    params = bkt.DEFAULT_PARAMS
    db.execute(pg_insert(MasteryState).values(
        user_id=user_id, concept_id=concept_id, course_id=course_id, p_mastery=params.p_l0,
        n_observations=0, n_correct=0, distinct_items=0, params=params.as_dict(),
    ).on_conflict_do_nothing(index_elements=["user_id", "concept_id"]))
    state = db.scalar(select(MasteryState).where(MasteryState.user_id == user_id,
                                                 MasteryState.concept_id == concept_id).with_for_update())
    before = _estimate(concept_id, state.p_mastery, state.n_observations, state.distinct_items)

    p_after = bkt.update(float(state.p_mastery), correct, kind, params)
    # created_at set here (not now(), which is the transaction start) so events stay ordered
    # even when several are written in one transaction.
    db.add(MasteryEvent(user_id=user_id, concept_id=concept_id, submission_id=submission_id, correct=correct,
                        p_before=float(state.p_mastery), p_after=p_after, created_at=datetime.now(timezone.utc)))
    db.flush()  # UNIQUE (submission_id) guards against a concurrent duplicate
    items = db.scalar(
        select(func.count(func.distinct(AssessmentSubmission.assessment_id)))
        .select_from(MasteryEvent).join(AssessmentSubmission, AssessmentSubmission.id == MasteryEvent.submission_id)
        .where(MasteryEvent.user_id == user_id, MasteryEvent.concept_id == concept_id)) or 0
    state.p_mastery = p_after
    state.n_observations += 1
    state.n_correct += 1 if correct else 0
    state.distinct_items = int(items)
    state.params = params.as_dict()
    state.updated_at = func.now()
    db.flush()
    return before, _estimate(concept_id, p_after, state.n_observations, state.distinct_items)


def consecutive_incorrect(db: Session, *, user_id: UUID, concept_id: str, limit: int = 10) -> int:
    """Number of most recent consecutive incorrect results on a concept (remediation loop, D-024 #8)."""
    rows = db.scalars(select(MasteryEvent.correct).where(MasteryEvent.user_id == user_id,
                                                         MasteryEvent.concept_id == concept_id)
                      .order_by(MasteryEvent.created_at.desc(), MasteryEvent.id.desc()).limit(limit)).all()
    n = 0
    for correct in rows:
        if correct:
            break
        n += 1
    return n


def concept_course(db: Session, concept_id: str) -> Optional[str]:
    return db.scalar(select(Concept.course_id).where(Concept.id == concept_id))
