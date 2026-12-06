"""documents_vectors: user documents, page-aware chunks and pgvector embeddings

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-06
Owner: B (DATABASE_SCHEMA §2.3, §6)

Pending until A's 0003 is merged (migrations/pending/README.md, D-031 #1).

pgvector: created in the `extensions` schema when it exists (Supabase), otherwise in the
default schema (local Docker, CI); a no-op when already installed (D-031 #2). The `vector`
type and the `<=>` operator are resolved through search_path. The extension is NOT dropped
on downgrade (other objects may use it).
Dimension 384 = BAAI/bge-small-en-v1.5 (D-007). Changing model or dimension needs a new
revision (column type) and a re-embedding job; queries always filter on embedding_model.
No ANN index at assignment scale (exact filtered scan, D-008).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

revision: str = "0004"
down_revision: Union[str, None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

EMBEDDING_DIM = 384


def upgrade() -> None:
    bind = op.get_bind()
    if not bind.execute(sa.text("select 1 from pg_extension where extname = 'vector'")).scalar():
        has_ext_schema = bind.execute(sa.text("select 1 from pg_namespace where nspname = 'extensions'")).scalar()
        op.execute("CREATE EXTENSION IF NOT EXISTS vector" + (" WITH SCHEMA extensions" if has_ext_schema else ""))

    op.create_table(
        "documents",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("course_id", sa.Text(), sa.ForeignKey("courses.id"), nullable=False),
        sa.Column("filename", sa.Text(), nullable=False),
        sa.Column("sha256", sa.CHAR(64), nullable=False),
        sa.Column("byte_size", sa.Integer(), nullable=False),
        sa.Column("page_count", sa.Integer(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("error_code", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("status in ('processing','ready','failed')", name="ck_documents_status"),
        sa.UniqueConstraint("user_id", "sha256", name="uq_documents_user_sha256"),
    )
    op.create_index("ix_documents_user_course", "documents", ["user_id", "course_id"])

    op.create_table(
        "document_chunks",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("document_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("course_id", sa.Text(), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("page_start", sa.Integer(), nullable=False),
        sa.Column("page_end", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("token_count", sa.Integer(), nullable=True),
        sa.Column("embedding", Vector(EMBEDDING_DIM), nullable=True),
        sa.Column("embedding_model", sa.Text(), nullable=False),
        sa.Column("embedding_dim", sa.Integer(), nullable=False),
        sa.Column("quarantined", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("screening_flags", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.UniqueConstraint("document_id", "chunk_index", name="uq_document_chunks_doc_index"),
        sa.CheckConstraint("page_start >= 1 AND page_end >= page_start", name="ck_document_chunks_pages"),
    )
    op.create_index("ix_document_chunks_user_course", "document_chunks", ["user_id", "course_id"],
                    postgresql_where=sa.text("NOT quarantined"))

    for t in ("documents", "document_chunks"):
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_index("ix_document_chunks_user_course", table_name="document_chunks")
    op.drop_table("document_chunks")
    op.drop_index("ix_documents_user_course", table_name="documents")
    op.drop_table("documents")
