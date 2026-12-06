"""agent_traces: execution traces for learn / submit / ingest

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-06
Owner: A (DATABASE_SCHEMA §2.5, §6; D-030)

PENDING: moves to versions/ after B's 0004/0005 (INTEGRATION_PLAN §3).
`request_id` is the X-Request-ID string (≤ 64 chars, validated by the middleware),
so it is TEXT, not UUID (DATABASE_SCHEMA §2.5 updated). Step `data` holds IDs,
scores and decisions only (sanitised by TraceRecorder); never prompts or student text.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006"
down_revision: Union[str, None] = "0005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UUID = postgresql.UUID(as_uuid=True)


def upgrade() -> None:
    op.create_table(
        "agent_traces",
        sa.Column("id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("user_id", UUID, nullable=False),
        sa.Column("workflow", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("request_id", sa.Text(), nullable=True),
        sa.Column("model", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("error_code", sa.Text(), nullable=True),
        sa.CheckConstraint("workflow in ('learn','submit','ingest')", name="ck_traces_workflow"),
        sa.CheckConstraint("status in ('completed','ungrounded','clarify','failed')", name="ck_traces_status"),
        sa.CheckConstraint("request_id is null or length(request_id) <= 64", name="ck_traces_request_id_len"),
    )
    op.create_index("ix_agent_traces_user_started", "agent_traces", ["user_id", sa.text("started_at DESC")])
    op.create_table(
        "agent_trace_steps",
        sa.Column("trace_id", UUID, sa.ForeignKey("agent_traces.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("seq", sa.Integer(), primary_key=True),
        sa.Column("step", sa.Text(), nullable=False),
        sa.Column("decision", sa.Text(), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("data", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
    )
    for t in ("agent_traces", "agent_trace_steps"):
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_table("agent_trace_steps")
    op.drop_index("ix_agent_traces_user_started", table_name="agent_traces")
    op.drop_table("agent_traces")
