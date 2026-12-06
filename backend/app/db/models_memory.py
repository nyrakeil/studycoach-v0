# Owner: A
"""
Learner memory tables (DATABASE_SCHEMA §2.2, migration 0003, D-011).

Foreign keys to B's `courses`/`concepts` and to `misconceptions` are declared in
the migration, not here, so these models load before B's models exist.
misconception_observations is APPEND-ONLY: application code never updates or
deletes rows (only the guarded demo reset script, A-035).
"""
import uuid

from sqlalchemy import Column, DateTime, Integer, REAL as Real, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.sql import func

from app.database import Base


class Misconception(Base):
    __tablename__ = "misconceptions"

    id = Column(Text, primary_key=True)
    course_id = Column(Text, nullable=False)
    concept_id = Column(Text, nullable=False, index=True)
    name = Column(Text, nullable=False)
    description = Column(Text, nullable=False)
    correct = Column(Text, nullable=False)
    status = Column(Text, nullable=False, server_default="active")
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class MisconceptionObservation(Base):
    __tablename__ = "misconception_observations"
    __table_args__ = (UniqueConstraint("source_type", "source_id", "misconception_id",
                                       name="uq_observation_source"),)

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), nullable=False)
    course_id = Column(Text, nullable=False)
    misconception_id = Column(Text, nullable=False)
    concept_id = Column(Text, nullable=False)
    source_type = Column(Text, nullable=False)
    source_id = Column(UUID(as_uuid=True), nullable=False)
    confidence = Column(Real, nullable=False)
    model = Column(Text, nullable=True)
    evidence = Column(JSONB, nullable=False, default=dict)
    observed_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class LearnerMisconceptionStat(Base):
    __tablename__ = "learner_misconception_stats"

    user_id = Column(UUID(as_uuid=True), primary_key=True)
    misconception_id = Column(Text, primary_key=True)
    course_id = Column(Text, nullable=False)
    concept_id = Column(Text, nullable=False)
    count = Column(Integer, nullable=False)
    first_seen = Column(DateTime(timezone=True), nullable=False)
    last_seen = Column(DateTime(timezone=True), nullable=False)


class UnverifiedObservation(Base):
    __tablename__ = "unverified_observations"
    __table_args__ = (UniqueConstraint("source_type", "source_id", name="uq_unverified_source"),)

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), nullable=False)
    course_id = Column(Text, nullable=False)
    source_type = Column(Text, nullable=False)
    source_id = Column(UUID(as_uuid=True), nullable=False)
    diagnosis_status = Column(Text, nullable=False)
    proposed_concept_id = Column(Text, nullable=True)
    proposed_misconception_id = Column(Text, nullable=True)
    proposed_label = Column(Text, nullable=True)
    confidence = Column(Real, nullable=True)
    rationale = Column(Text, nullable=True)
    observed_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
