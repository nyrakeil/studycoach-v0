# Owner: B
"""
Learning-engine HTTP API (B-023, B-025; API_CONTRACTS §3.6-§3.7).

expected_answer and rubric are never serialized: responses are built only from
contracts.assessment.AssessmentPublic / SubmissionResult.
"""
from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.contracts.assessment import (
    AssessmentNotFound, AssessmentPublic, IdempotencyConflict, Recommendation, SubmissionRequest, SubmissionResult,
)
from app.contracts.common import LLMError
from app.contracts.retrieval import RetrievalUnavailable
from app.database import get_db
from app.db.models_knowledge import Course
from app.knowledge import retrieval
from app.learning import assessment, grading, practice
from app.core.ratelimit import rate_limited_user_id
from app.learning.http import (
    api_error, current_user_id, dependency_unavailable, not_found,
    raise_llm_error,
)

router = APIRouter(prefix="/api/v1", tags=["learning"])


@router.get("/assessments/{assessment_id}", response_model=AssessmentPublic)
def get_assessment(assessment_id: UUID, user_id: UUID = Depends(current_user_id), db: Session = Depends(get_db)):
    try:
        return assessment.get_public(db, user_id=user_id, assessment_id=assessment_id)
    except AssessmentNotFound:
        not_found("Assessment")


@router.post("/assessments/{assessment_id}/submissions", response_model=SubmissionResult)
def submit(assessment_id: UUID, req: SubmissionRequest, user_id: UUID = Depends(rate_limited_user_id("submissions")),
           db: Session = Depends(get_db)):
    try:
        return grading.submit(db, user_id=user_id, assessment_id=assessment_id, answer=req.answer,
                              idempotency_key=req.idempotency_key)
    except AssessmentNotFound:
        not_found("Assessment")
    except IdempotencyConflict as e:
        api_error(409, "idempotency_conflict", str(e))
    except LLMError as e:
        raise_llm_error(e)


@router.get("/practice/next", response_model=practice.PracticeNext)
def practice_next(course_id: str = Query(min_length=1, max_length=64), user_id: UUID = Depends(rate_limited_user_id("practice")),
                  db: Session = Depends(get_db)):
    if db.get(Course, course_id) is None:
        not_found("Course")
    current = assessment.open_assessment(db, user_id=user_id, course_id=course_id)
    if current is not None:
        pub = assessment.get_public(db, user_id=user_id, assessment_id=current.id)
        return practice.PracticeNext(recommendation=Recommendation(
            type="practice_more", target_concept_id=current.concept_id,
            reason="finish the open item first"), assessment=pub)

    t = practice.choose_target(db, user_id=user_id, course_id=course_id)
    rec = Recommendation(type=t.type, target_concept_id=t.concept_id, reason=t.reason)
    if t.concept_id is None:
        return practice.PracticeNext(recommendation=rec)
    try:
        ret = retrieval.retrieve(db, user_id=user_id, course_id=course_id, query=practice.concept_query(db, t.concept_id))
    except RetrievalUnavailable:
        dependency_unavailable("Retrieval")
    if not ret.sufficient:  # no item from ungrounded content (MVP): say why, no LLM call
        return practice.PracticeNext(recommendation=Recommendation(
            type=t.type, target_concept_id=t.concept_id,
            reason=f"{t.reason}; upload course material covering this concept to get a practice item "
                   f"(retrieval: {ret.reason})"))
    try:
        pub = _generate(db, user_id, course_id, t.concept_id, t.misconception_id, ret)
    except ValueError:  # target misconception not in the reviewed taxonomy (checked before any LLM call)
        pub = _generate(db, user_id, course_id, t.concept_id, None, ret)
    return practice.PracticeNext(recommendation=rec, assessment=pub)


def _generate(db: Session, user_id: UUID, course_id: str, concept_id: str, misconception_id, ret) -> AssessmentPublic:
    try:
        pub = assessment.generate(db, user_id=user_id, course_id=course_id, concept_id=concept_id,
                                  target_misconception_id=misconception_id, retrieval=ret)
        db.commit()
        return pub
    except LLMError as e:
        db.rollback()
        raise_llm_error(e)
    except Exception:
        db.rollback()
        raise
