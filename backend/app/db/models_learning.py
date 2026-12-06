# Owner: B
"""
v1 ORM models for B's learning tables (DATABASE_SCHEMA §2.4; migration 0005, pending until A's 0003).

`Assessment.expected_answer` and `Assessment.rubric` are PRIVATE: they are never put into a
response model before the submission is graded (contracts.assessment.AssessmentPublic has no
such fields, and the API builds responses only through learning.assessment.to_public).
"""
from __future__ import annotations

import uuid

from sqlalchemy import (
    REAL, Boolean, CheckConstraint, Column, DateTime, ForeignKey, Integer, Text, UniqueConstraint, text,
)
from sqlalchemy.dialects.postgresql import ARRAY, CHAR, JSONB, UUID
from sqlalchemy.sql import func

from app.database import Base


class Assessment(Base):
    __tablename__ = "assessments"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), nullable=False)
    course_id = Column(Text, nullable=False)
    concept_id = Column(Text, ForeignKey("concepts.id"), nullable=False)
    target_misconception_id = Column(Text, nullable=True)  # FK misconceptions (A's table) in the migration
    kind = Column(Text, nullable=False)
    question = Column(Text, nullable=False)
    options = Column(JSONB, nullable=True)
    expected_answer = Column(Text, nullable=False)      # PRIVATE
    rubric = Column(JSONB, nullable=False)              # PRIVATE: list of criteria strings
    source_chunk_ids = Column(ARRAY(UUID(as_uuid=True)), nullable=False, server_default=text("'{}'"))
    origin_trace_id = Column(UUID(as_uuid=True), nullable=True)
    status = Column(Text, nullable=False, server_default="open")
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    __table_args__ = (
        CheckConstraint("kind in ('short_answer','mcq')", name="ck_assessments_kind"),
        CheckConstraint("status in ('open','graded')", name="ck_assessments_status"),
    )


class AssessmentSubmission(Base):
    __tablename__ = "assessment_submissions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    assessment_id = Column(UUID(as_uuid=True), ForeignKey("assessments.id"), nullable=False)
    user_id = Column(UUID(as_uuid=True), nullable=False)
    idempotency_key = Column(UUID(as_uuid=True), nullable=False)
    answer = Column(Text, nullable=False)
    answer_sha256 = Column(CHAR(64), nullable=False)
    verdict = Column(Text, nullable=False)
    score = Column(REAL, nullable=False)
    feedback = Column(Text, nullable=False)
    criteria_met = Column(JSONB, nullable=False)
    grader_model = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    __table_args__ = (
        UniqueConstraint("user_id", "idempotency_key", name="uq_submissions_user_key"),
        UniqueConstraint("assessment_id", name="uq_submissions_assessment"),
    )


class MasteryState(Base):
    __tablename__ = "mastery_states"

    user_id = Column(UUID(as_uuid=True), primary_key=True)
    concept_id = Column(Text, ForeignKey("concepts.id"), primary_key=True)
    course_id = Column(Text, nullable=False)
    p_mastery = Column(REAL, nullable=False)
    n_observations = Column(Integer, nullable=False, server_default="0")
    n_correct = Column(Integer, nullable=False, server_default="0")
    distinct_items = Column(Integer, nullable=False, server_default="0")
    params = Column(JSONB, nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class MasteryEvent(Base):
    __tablename__ = "mastery_events"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), nullable=False)
    concept_id = Column(Text, nullable=False)
    submission_id = Column(UUID(as_uuid=True), ForeignKey("assessment_submissions.id"), nullable=False)
    correct = Column(Boolean, nullable=False)
    p_before = Column(REAL, nullable=False)
    p_after = Column(REAL, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    __table_args__ = (UniqueConstraint("submission_id", name="uq_mastery_events_submission"),)
