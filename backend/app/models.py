import uuid
from sqlalchemy import Column, Text, String, DateTime, Integer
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
