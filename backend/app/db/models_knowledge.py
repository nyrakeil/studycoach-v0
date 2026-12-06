# Owner: B
"""
v1 ORM models for B's knowledge tables (DATABASE_SCHEMA §2.1, §2.3).

The migrations are the source of truth for the schema; these models mirror them for
queries. Every user-owned table has user_id and every query filters on it.
"""
from __future__ import annotations

import uuid

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Boolean, CheckConstraint, Column, DateTime, ForeignKey, Integer, Text, UniqueConstraint, text,
)
from sqlalchemy.dialects.postgresql import CHAR, JSONB, UUID
from sqlalchemy.sql import func

from app.database import Base

EMBEDDING_DIM = 384  # D-007/D-049: bge-small-en-v1.5 (int8 export by default)


# ---- taxonomy (migration 0002) -------------------------------------------------------------

class Course(Base):
    __tablename__ = "courses"

    id = Column(Text, primary_key=True)
    title = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class Concept(Base):
    __tablename__ = "concepts"

    id = Column(Text, primary_key=True)
    course_id = Column(Text, ForeignKey("courses.id"), nullable=False, index=True)
    name = Column(Text, nullable=False)
    description = Column(Text, nullable=True)
    status = Column(Text, nullable=False, server_default="active")
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    __table_args__ = (
        CheckConstraint("status in ('active','deprecated')", name="ck_concepts_status"),
        CheckConstraint("id LIKE course_id || '.%'", name="ck_concepts_id_in_course"),
    )


class ConceptPrerequisite(Base):
    __tablename__ = "concept_prerequisites"

    concept_id = Column(Text, ForeignKey("concepts.id"), primary_key=True)
    prerequisite_id = Column(Text, ForeignKey("concepts.id"), primary_key=True, index=True)

    __table_args__ = (CheckConstraint("concept_id <> prerequisite_id", name="ck_concept_prerequisites_no_self"),)


# ---- documents and chunks (migration 0004; pending until A's 0003 merges, D-031 #1) ------------

class Document(Base):
    __tablename__ = "documents"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), nullable=False)
    course_id = Column(Text, ForeignKey("courses.id"), nullable=False)
    filename = Column(Text, nullable=False)
    sha256 = Column(CHAR(64), nullable=False)
    byte_size = Column(Integer, nullable=False)
    page_count = Column(Integer, nullable=True)
    status = Column(Text, nullable=False)          # processing | ready | failed
    error_code = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    __table_args__ = (UniqueConstraint("user_id", "sha256", name="uq_documents_user_sha256"),)


class DocumentChunk(Base):
    __tablename__ = "document_chunks"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id = Column(UUID(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False)
    user_id = Column(UUID(as_uuid=True), nullable=False)
    course_id = Column(Text, nullable=False)
    chunk_index = Column(Integer, nullable=False)
    page_start = Column(Integer, nullable=False)
    page_end = Column(Integer, nullable=False)
    content = Column(Text, nullable=False)
    token_count = Column(Integer, nullable=True)
    embedding = Column(Vector(EMBEDDING_DIM), nullable=True)
    embedding_model = Column(Text, nullable=False)
    embedding_dim = Column(Integer, nullable=False)
    quarantined = Column(Boolean, nullable=False, server_default=text("false"))
    screening_flags = Column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))

    __table_args__ = (UniqueConstraint("document_id", "chunk_index", name="uq_document_chunks_doc_index"),)
