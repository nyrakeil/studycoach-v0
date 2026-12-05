# Owner: B
"""
v1 ORM models for B's knowledge tables (DATABASE_SCHEMA §2.1, §2.3).

The migrations are the source of truth for the schema; these models mirror them for
queries. Every user-owned table has user_id and every query filters on it.
"""
from __future__ import annotations

from sqlalchemy import CheckConstraint, Column, DateTime, ForeignKey, Text
from sqlalchemy.sql import func

from app.database import Base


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
