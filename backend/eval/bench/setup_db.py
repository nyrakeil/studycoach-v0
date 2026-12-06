# Owner: B
"""
Prepare a THROWAWAY benchmark database: the full chain 0001-0006 (migrations/versions plus
migrations/pending, which holds A's 0003/0006 and B's 0004/0005 until the S-004 migration PR)
and the llm taxonomy (concepts + misconceptions). Idempotent. Refuses ENVIRONMENT=production
and needs BENCH_ENABLE=1. Never point it at a shared or production database.

    BENCH_ENABLE=1 DATABASE_URL=... python -m eval.bench.setup_db
"""
from __future__ import annotations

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

    from app.database import SessionLocal
    from app.knowledge import concepts
    from app.knowledge.taxonomy_loader import sync_taxonomy

    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("version_locations", f"{BACKEND / 'migrations' / 'versions'} {BACKEND / 'migrations' / 'pending'}")
    command.upgrade(cfg, "head")
    db = SessionLocal()
    try:
        mis_path = concepts.taxonomy_path("llm", "misconceptions")
        report = sync_taxonomy(db, concepts.load_concepts("llm"), concepts.read_yaml(mis_path))
        db.commit()
        print(f"taxonomy: {report.summary()}")
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
