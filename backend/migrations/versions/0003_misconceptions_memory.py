"""misconceptions_memory: misconception taxonomy, learner memory, attempts v1 columns

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-06
Owner: A (DATABASE_SCHEMA §2.2, §6; D-030, D-047)

PENDING: lives in migrations/pending/ until B's 0002 is on the same branch (Alembic
cannot load a revision whose parent is missing). Moves to versions/ unchanged at merge,
together with B's 0004/0005 and A's 0006 (INTEGRATION_PLAN §3).

- New tables are additive and RLS-enabled (not reachable through the Supabase REST API).
- `attempts` (v0) only gains NULLABLE columns; existing rows are untouched except the
  backfill `status = 'legacy'`. Nothing is dropped or renamed on upgrade.
- Learn idempotency (D-047): unique (user_id, idempotency_key) where the key is set.
- misconception rows come from the reviewed YAML via B's loader (scripts/load_taxonomy.py),
  never from this migration.
- downgrade() drops the new tables and columns: dev/test only. Never run it on production.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003"
down_revision: Union[str, None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UUID = postgresql.UUID(as_uuid=True)
NEW_TABLES = ("misconceptions", "misconception_observations", "learner_misconception_stats",
              "unverified_observations")
ATTEMPT_COLUMNS = ("course_id", "status", "concept_id", "misconception_id", "diagnosis_status", "confidence",
                   "trace_id", "idempotency_key", "request_hash", "response", "claimed_at", "attempt_count")


def upgrade() -> None:
    op.create_table(
        "misconceptions",
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column("course_id", sa.Text(), sa.ForeignKey("courses.id"), nullable=False),
        sa.Column("concept_id", sa.Text(), sa.ForeignKey("concepts.id"), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("correct", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False, server_default=sa.text("'active'")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("status in ('active','deprecated')", name="ck_misconceptions_status"),
        # Exact prefix (S-004): LIKE would treat "_" in IDs as a wildcard.
        sa.CheckConstraint("left(id, length(concept_id) + 1) = concept_id || '.'", name="ck_misconceptions_id_in_concept"),
        sa.CheckConstraint("left(concept_id, length(course_id) + 1) = course_id || '.'",
                           name="ck_misconceptions_concept_in_course"),
    )
    op.create_index("ix_misconceptions_concept_id", "misconceptions", ["concept_id"])

    # ---- attempts (v0): additive, nullable --------------------------------------------
    op.add_column("attempts", sa.Column("course_id", sa.Text(), nullable=True))
    # Default 'legacy' (S-004): v0 inserts that do not set status stay consistent with backfilled rows.
    op.add_column("attempts", sa.Column("status", sa.Text(), nullable=True, server_default=sa.text("'legacy'")))
    op.add_column("attempts", sa.Column("concept_id", sa.Text(), nullable=True))
    op.add_column("attempts", sa.Column("misconception_id", sa.Text(), nullable=True))
    op.add_column("attempts", sa.Column("diagnosis_status", sa.Text(), nullable=True))
    op.add_column("attempts", sa.Column("confidence", sa.REAL(), nullable=True))
    op.add_column("attempts", sa.Column("trace_id", UUID, nullable=True))
    op.add_column("attempts", sa.Column("idempotency_key", UUID, nullable=True))
    op.add_column("attempts", sa.Column("request_hash", sa.Text(), nullable=True))
    op.add_column("attempts", sa.Column("response", postgresql.JSONB(), nullable=True))
    op.add_column("attempts", sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("attempts", sa.Column("attempt_count", sa.Integer(), nullable=True))
    op.create_check_constraint(
        "ck_attempts_status", "attempts",
        "status is null or status in ('in_progress','completed','ungrounded','clarify','failed','legacy')")
    op.create_check_constraint(
        "ck_attempts_diagnosis_status", "attempts",
        "diagnosis_status is null or diagnosis_status in ('confirmed','low_confidence','unclassified','no_error')")
    op.create_check_constraint("ck_attempts_confidence", "attempts",
                               "confidence is null or (confidence >= 0 and confidence <= 1)")
    op.create_index("uq_attempts_user_idempotency_key", "attempts", ["user_id", "idempotency_key"], unique=True,
                    postgresql_where=sa.text("idempotency_key IS NOT NULL"))
    op.execute("UPDATE attempts SET status = 'legacy' WHERE status IS NULL")

    # ---- learner memory ------------------------------------------------------------------
    op.create_table(
        "misconception_observations",  # APPEND-ONLY: no UPDATE/DELETE in application code
        sa.Column("id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("user_id", UUID, nullable=False),
        sa.Column("course_id", sa.Text(), sa.ForeignKey("courses.id"), nullable=False),
        sa.Column("misconception_id", sa.Text(), sa.ForeignKey("misconceptions.id"), nullable=False),
        sa.Column("concept_id", sa.Text(), sa.ForeignKey("concepts.id"), nullable=False),
        sa.Column("source_type", sa.Text(), nullable=False),
        sa.Column("source_id", UUID, nullable=False),
        sa.Column("confidence", sa.REAL(), nullable=False),
        sa.Column("model", sa.Text(), nullable=True),
        sa.Column("evidence", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("source_type in ('attempt','assessment')", name="ck_observations_source_type"),
        sa.CheckConstraint("confidence >= 0 and confidence <= 1", name="ck_observations_confidence"),
        sa.UniqueConstraint("source_type", "source_id", "misconception_id", name="uq_observation_source"),
    )
    op.create_index("ix_observations_user_misconception_time", "misconception_observations",
                    ["user_id", "misconception_id", "observed_at"])

    op.create_table(
        "learner_misconception_stats",  # derived aggregate; rebuildable from observations
        sa.Column("user_id", UUID, primary_key=True),
        sa.Column("misconception_id", sa.Text(), sa.ForeignKey("misconceptions.id"), primary_key=True),
        sa.Column("course_id", sa.Text(), nullable=False),
        sa.Column("concept_id", sa.Text(), nullable=False),
        sa.Column("count", sa.Integer(), nullable=False),
        sa.Column("first_seen", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("count >= 1", name="ck_stats_count_positive"),
    )
    op.create_index("ix_stats_user_course", "learner_misconception_stats", ["user_id", "course_id"])

    op.create_table(
        "unverified_observations",  # low_confidence / unclassified; never feeds stats
        sa.Column("id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("user_id", UUID, nullable=False),
        sa.Column("course_id", sa.Text(), nullable=False),
        sa.Column("source_type", sa.Text(), nullable=False),
        sa.Column("source_id", UUID, nullable=False),
        sa.Column("diagnosis_status", sa.Text(), nullable=False),
        sa.Column("proposed_concept_id", sa.Text(), nullable=True),
        sa.Column("proposed_misconception_id", sa.Text(), nullable=True),
        sa.Column("proposed_label", sa.Text(), nullable=True),
        sa.Column("confidence", sa.REAL(), nullable=True),
        sa.Column("rationale", sa.Text(), nullable=True),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("source_type in ('attempt','assessment')", name="ck_unverified_source_type"),
        sa.CheckConstraint("diagnosis_status in ('low_confidence','unclassified')", name="ck_unverified_status"),
        sa.UniqueConstraint("source_type", "source_id", name="uq_unverified_source"),
    )
    op.create_index("ix_unverified_user_time", "unverified_observations", ["user_id", sa.text("observed_at DESC")])

    for t in NEW_TABLES:
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    # Dev/test only (drops learner memory). Production rollbacks restore from backup instead.
    op.drop_table("unverified_observations")
    op.drop_table("learner_misconception_stats")
    op.drop_table("misconception_observations")
    op.drop_index("uq_attempts_user_idempotency_key", table_name="attempts")
    for ck in ("ck_attempts_confidence", "ck_attempts_diagnosis_status", "ck_attempts_status"):
        op.drop_constraint(ck, "attempts", type_="check")
    for c in reversed(ATTEMPT_COLUMNS):
        op.drop_column("attempts", c)
    op.drop_index("ix_misconceptions_concept_id", table_name="misconceptions")
    op.drop_table("misconceptions")
