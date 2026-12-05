# Owner: A
"""agent_traces / agent_trace_steps (DATABASE_SCHEMA §2.5, migration 0006)."""
import uuid

from sqlalchemy import Column, DateTime, ForeignKey, Integer, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.database import Base


class AgentTrace(Base):
    __tablename__ = "agent_traces"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), nullable=False, index=True)
    workflow = Column(Text, nullable=False)
    status = Column(Text, nullable=False)
    request_id = Column(Text, nullable=True)  # X-Request-ID string (<= 64 chars), not a UUID
    model = Column(Text, nullable=True)
    started_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    finished_at = Column(DateTime(timezone=True), nullable=True)
    duration_ms = Column(Integer, nullable=True)
    error_code = Column(Text, nullable=True)

    steps = relationship("AgentTraceStep", order_by="AgentTraceStep.seq", cascade="all, delete-orphan",
                         passive_deletes=True)


class AgentTraceStep(Base):
    __tablename__ = "agent_trace_steps"

    trace_id = Column(UUID(as_uuid=True), ForeignKey("agent_traces.id", ondelete="CASCADE"), primary_key=True)
    seq = Column(Integer, primary_key=True)
    step = Column(Text, nullable=False)
    decision = Column(Text, nullable=True)
    duration_ms = Column(Integer, nullable=True)
    data = Column(JSONB, nullable=False, default=dict)
