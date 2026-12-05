"""baseline_v0: the v0 tables `attempts` and `memory_units`

Revision ID: 0001
Revises:
Create Date: 2026-12-05
Owner: A (DATABASE_SCHEMA §6)

Mirrors backend/app/models.py. On PRODUCTION this revision is never run:
use `alembic stamp 0001` (the tables already exist there). Column-level
equality with production is not verified yet (needs a schema-only dump, S-002).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "attempts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("question_text", sa.Text(), nullable=False),
        sa.Column("user_answer", sa.Text(), nullable=True),
        sa.Column("correct_answer", sa.Text(), nullable=True),
        sa.Column("diagnosis", sa.Text(), nullable=True),
        sa.Column("mistake_type", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
    )
    op.create_index("ix_attempts_user_id_created_at", "attempts", ["user_id", sa.text("created_at DESC")])

    op.create_table(
        "memory_units",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("pattern_key", sa.String(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("frequency", sa.Integer(), server_default=sa.text("1")),
        sa.Column("first_seen", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        sa.Column("last_seen", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        sa.Column("metadata_json", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb")),
    )
    op.create_index("ix_memory_units_user_id_pattern_key", "memory_units", ["user_id", "pattern_key"])

    # Not reachable through the Supabase REST API with the anon key (DATABASE_SCHEMA §4).
    op.execute("ALTER TABLE attempts ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE memory_units ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_index("ix_memory_units_user_id_pattern_key", table_name="memory_units")
    op.drop_table("memory_units")
    op.drop_index("ix_attempts_user_id_created_at", table_name="attempts")
    op.drop_table("attempts")
