# Owner: A
"""
GET /api/v1/profile?course_id=                                   (API_CONTRACTS §3.8, A-024)
GET /api/v1/profile/misconceptions/{misconception_id}/observations

Identity comes only from the verified token; every query filters by user_id.
A course or misconception outside the reviewed taxonomy is 404.
"""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.contracts.common import COURSE_ID_RE, TAXONOMY_ID_RE, course_of
from app.contracts.profile import ObservationOut, ProfileMisconception, ProfileOut
from app.core.auth import CurrentUser, get_current_user
from app.core.errors import not_found
from app.database import get_db
from app.intelligence import memory, providers, taxonomy

router = APIRouter(prefix="/api/v1", tags=["v1: profile"])


def _known_course(course_id: str) -> bool:
    return bool(taxonomy.course_misconceptions(course_id))


@router.get("/profile", response_model=ProfileOut)
def get_profile(course_id: str = Query(pattern=COURSE_ID_RE.pattern, max_length=64),
                user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    if not _known_course(course_id):
        raise not_found("Course")
    names = {m.misconception_id: m.name for m in taxonomy.course_misconceptions(course_id)}
    stats = memory.learner_misconceptions(db, user_id=user.user_id, course_id=course_id)
    mastery = providers.course_mastery(db, user_id=user.user_id, course_id=course_id)
    return ProfileOut(
        course_id=course_id,
        # A stat whose ID left the reviewed taxonomy (deprecated) is not shown as a live misconception.
        misconceptions=[ProfileMisconception(**s.model_dump(), name=names[s.misconception_id])
                        for s in stats if s.misconception_id in names],
        mastery_available=mastery is not None,
        mastery=mastery or [],
        unverified_count=memory.unverified_count(db, user_id=user.user_id, course_id=course_id),
        recent_attempts=[],
    )


@router.get("/profile/misconceptions/{misconception_id}/observations", response_model=list[ObservationOut])
def get_observations(misconception_id: str, user: CurrentUser = Depends(get_current_user),
                     db: Session = Depends(get_db)):
    if not TAXONOMY_ID_RE.match(misconception_id) or not any(
            m.misconception_id == misconception_id
            for m in taxonomy.course_misconceptions(course_of(misconception_id))):
        raise not_found("Misconception")
    rows = memory.observation_history(db, user_id=user.user_id, misconception_id=misconception_id)
    return [ObservationOut(
        observed_at=r["observed_at"], source_type=r["source_type"], confidence=r["confidence"],
        attempt_id=r["source_id"] if r["source_type"] == "attempt" else None,
        submission_id=r["source_id"] if r["source_type"] == "assessment" else None,
    ) for r in rows]
