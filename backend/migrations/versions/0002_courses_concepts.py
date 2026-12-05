"""courses_concepts: courses, concepts and the prerequisite graph

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-05
Owner: B (DATABASE_SCHEMA §2.1, §6)

Taxonomy rows come only from the reviewed YAML files through scripts/load_taxonomy.py
(not from this migration). Acyclicity is checked by the loader (a DB constraint can't
express it); a self-edge is blocked here. RLS is enabled so the tables can't be written
through the Supabase REST API (DATABASE_SCHEMA §4).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: Union[str, None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLES = ("courses", "concepts", "concept_prerequisites")


def upgrade() -> None:
    op.create_table(
        "courses",
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("id ~ '^[a-z][a-z0-9_]*$'", name="ck_courses_id_format"),
    )
    op.create_table(
        "concepts",
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column("course_id", sa.Text(), sa.ForeignKey("courses.id"), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False, server_default=sa.text("'active'")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("status in ('active','deprecated')", name="ck_concepts_status"),
        sa.CheckConstraint("id LIKE course_id || '.%'", name="ck_concepts_id_in_course"),
    )
    op.create_index("ix_concepts_course_id", "concepts", ["course_id"])
    op.create_table(
        "concept_prerequisites",
        sa.Column("concept_id", sa.Text(), sa.ForeignKey("concepts.id"), primary_key=True),
        sa.Column("prerequisite_id", sa.Text(), sa.ForeignKey("concepts.id"), primary_key=True),
        sa.CheckConstraint("concept_id <> prerequisite_id", name="ck_concept_prerequisites_no_self"),
    )
    op.create_index("ix_concept_prerequisites_prerequisite_id", "concept_prerequisites", ["prerequisite_id"])
    for t in TABLES:
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_index("ix_concept_prerequisites_prerequisite_id", table_name="concept_prerequisites")
    op.drop_table("concept_prerequisites")
    op.drop_index("ix_concepts_course_id", table_name="concepts")
    op.drop_table("concepts")
    op.drop_table("courses")
