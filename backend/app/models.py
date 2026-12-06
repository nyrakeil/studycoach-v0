import uuid
from sqlalchemy import Column, Text, String, DateTime, Integer, REAL, text
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.sql import func
from app.database import Base

class Attempt(Base):
    __tablename__ = "attempts"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), nullable=False)

    question_text = Column(Text, nullable=False)
    user_answer = Column(Text, nullable=True)
    correct_answer = Column(Text, nullable=True)

    diagnosis = Column(Text, nullable=True)
    mistake_type = Column(String, nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())

    # v1 learn columns (migration 0003; all nullable, v0 rows are status='legacy')
    course_id = Column(Text, nullable=True)
    status = Column(Text, nullable=True, server_default=text("'legacy'"))
    concept_id = Column(Text, nullable=True)
    misconception_id = Column(Text, nullable=True)
    diagnosis_status = Column(Text, nullable=True)
    confidence = Column(REAL, nullable=True)
    trace_id = Column(UUID(as_uuid=True), nullable=True)
    idempotency_key = Column(UUID(as_uuid=True), nullable=True)
    request_hash = Column(Text, nullable=True)
    response = Column(JSONB, nullable=True)
    claimed_at = Column(DateTime(timezone=True), nullable=True)
    attempt_count = Column(Integer, nullable=True)

class MemoryUnit(Base):
    __tablename__ = "memory_units"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), nullable=False)

    pattern_key = Column(String, nullable=False)
    summary = Column(Text, nullable=True)

    frequency = Column(Integer, default=1)
    first_seen = Column(DateTime(timezone=True), server_default=func.now())
    last_seen = Column(DateTime(timezone=True), server_default=func.now())

    metadata_json = Column(JSONB, default=dict)
