"""assessment_mastery: assessments (private rubric), graded submissions, BKT mastery

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-06
Owner: B (DATABASE_SCHEMA §2.4, §6)

Pending until A's 0003 is merged (migrations/pending/README.md, D-031 #1):
assessments.target_misconception_id references A's `misconceptions` table.

Idempotency and integrity live in constraints: UNIQUE (user_id, idempotency_key) and
UNIQUE (assessment_id) on submissions, UNIQUE (submission_id) on mastery_events.
expected_answer and rubric are private: never serialized before grading (app code).
mastery state is derived, not stored (insufficient_evidence | learning | mastered).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005"
down_revision: Union[str, None] = "0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UUID = postgresql.UUID(as_uuid=True)
NOW = sa.text("now()")
TABLES = ("assessments", "assessment_submissions", "mastery_states", "mastery_events")


def upgrade() -> None:
    op.create_table(
        "assessments",
        sa.Column("id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("user_id", UUID, nullable=False),
        sa.Column("course_id", sa.Text(), nullable=False),
        sa.Column("concept_id", sa.Text(), sa.ForeignKey("concepts.id"), nullable=False),
        sa.Column("target_misconception_id", sa.Text(), sa.ForeignKey("misconceptions.id"), nullable=True),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("options", postgresql.JSONB(), nullable=True),
        sa.Column("expected_answer", sa.Text(), nullable=False),
        sa.Column("rubric", postgresql.JSONB(), nullable=False),
        sa.Column("source_chunk_ids", postgresql.ARRAY(UUID), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("origin_trace_id", UUID, nullable=True),
        sa.Column("status", sa.Text(), nullable=False, server_default=sa.text("'open'")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.CheckConstraint("kind in ('short_answer','mcq')", name="ck_assessments_kind"),
        sa.CheckConstraint("status in ('open','graded')", name="ck_assessments_status"),
    )
    op.create_index("ix_assessments_user_concept_created", "assessments",
                    ["user_id", "concept_id", sa.text("created_at DESC")])

    op.create_table(
        "assessment_submissions",
        sa.Column("id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("assessment_id", UUID, sa.ForeignKey("assessments.id"), nullable=False),
        sa.Column("user_id", UUID, nullable=False),
        sa.Column("idempotency_key", UUID, nullable=False),
        sa.Column("answer", sa.Text(), nullable=False),
        sa.Column("answer_sha256", sa.CHAR(64), nullable=False),
        sa.Column("verdict", sa.Text(), nullable=False),
        sa.Column("score", sa.REAL(), nullable=False),
        sa.Column("feedback", sa.Text(), nullable=False),
        sa.Column("criteria_met", postgresql.JSONB(), nullable=False),
        sa.Column("grader_model", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.CheckConstraint("verdict in ('correct','partially_correct','incorrect')", name="ck_submissions_verdict"),
        sa.UniqueConstraint("user_id", "idempotency_key", name="uq_submissions_user_key"),
        sa.UniqueConstraint("assessment_id", name="uq_submissions_assessment"),
    )

    op.create_table(
        "mastery_states",
        sa.Column("user_id", UUID, primary_key=True),
        sa.Column("concept_id", sa.Text(), sa.ForeignKey("concepts.id"), primary_key=True),
        sa.Column("course_id", sa.Text(), nullable=False),
        sa.Column("p_mastery", sa.REAL(), nullable=False),
        sa.Column("n_observations", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("n_correct", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("distinct_items", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("params", postgresql.JSONB(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.CheckConstraint("p_mastery between 0 and 1", name="ck_mastery_states_p"),
    )

    op.create_table(
        "mastery_events",
        sa.Column("id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("user_id", UUID, nullable=False),
        sa.Column("concept_id", sa.Text(), nullable=False),
        sa.Column("submission_id", UUID, sa.ForeignKey("assessment_submissions.id"), nullable=False),
        sa.Column("correct", sa.Boolean(), nullable=False),
        sa.Column("p_before", sa.REAL(), nullable=False),
        sa.Column("p_after", sa.REAL(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.UniqueConstraint("submission_id", name="uq_mastery_events_submission"),
    )
    op.create_index("ix_mastery_events_user_concept_created", "mastery_events", ["user_id", "concept_id", "created_at"])

    for t in TABLES:
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_index("ix_mastery_events_user_concept_created", table_name="mastery_events")
    op.drop_table("mastery_events")
    op.drop_table("mastery_states")
    op.drop_table("assessment_submissions")
    op.drop_index("ix_assessments_user_concept_created", table_name="assessments")
    op.drop_table("assessments")
