# Owner: B
"""
Prepare a THROWAWAY benchmark database: alembic upgrade head (0001, 0002), B's pending 0004
(documents/document_chunks, until A's 0003 lands; migrations/pending/README.md) and the llm
taxonomy. Idempotent. Refuses ENVIRONMENT=production and needs BENCH_ENABLE=1.

    BENCH_ENABLE=1 DATABASE_URL=... python -m eval.bench.setup_db
"""
from __future__ import annotations

import importlib.util
import os
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]


def main() -> int:
    if os.environ.get("ENVIRONMENT", "").lower() == "production":
        raise SystemExit("refusing: ENVIRONMENT=production")
    if os.environ.get("BENCH_ENABLE") != "1":
        raise SystemExit("refusing: set BENCH_ENABLE=1 (throwaway benchmark databases only)")

    from alembic import command
    from alembic.config import Config
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import inspect

    from app.database import SessionLocal, engine
    from app.knowledge.concepts import load_concepts
    from app.knowledge.taxonomy_loader import sync_taxonomy

    command.upgrade(Config(str(BACKEND / "alembic.ini")), "head")
    with engine.begin() as conn:
        if "documents" not in inspect(conn).get_table_names():
            spec = importlib.util.spec_from_file_location(
                "pending_0004", BACKEND / "migrations" / "pending" / "0004_documents_vectors.py")
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            with Operations.context(MigrationContext.configure(conn)):
                mod.upgrade()
            print("applied pending 0004_documents_vectors")
    db = SessionLocal()
    try:
        report = sync_taxonomy(db, load_concepts("llm"))
        db.commit()
        print(f"taxonomy: {report}")
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
