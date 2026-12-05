# Owner: B (P), A (S)
"""
Load a course taxonomy from the reviewed YAML into the database (B-010).

    python scripts/load_taxonomy.py --course llm            # dev DB from backend/.env
    python scripts/load_taxonomy.py --course llm --dry-run  # validate + show changes, roll back

Idempotent: re-running with an unchanged file reports "no changes". Validation (IDs,
course scoping, acyclic prerequisites, misconception references) runs before any write,
and a single transaction is committed at the end. The database URL is never printed.

Production: refuses when ENVIRONMENT=production unless --confirm-production is given.
Seeding production is a production DB change and needs explicit human approval.
"""
from __future__ import annotations

import argparse
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))


def main(argv: list[str] | None = None, session_factory=None) -> int:
    ap = argparse.ArgumentParser(description="Load a course taxonomy (concepts + misconceptions) into the DB.")
    ap.add_argument("--course", required=True)
    ap.add_argument("--dry-run", action="store_true", help="validate and report, then roll back")
    ap.add_argument("--no-misconceptions", action="store_true", help="load concepts only")
    ap.add_argument("--confirm-production", action="store_true")
    args = ap.parse_args(argv)

    from app.config import get_settings
    from app.knowledge import concepts
    from app.knowledge.taxonomy_loader import sync_taxonomy

    if get_settings().environment.lower() == "production" and not args.confirm_production:
        print("Refusing to seed a production database without --confirm-production (needs approval).")
        return 2
    try:
        tax = concepts.load_concepts(args.course)
        mis = None
        mis_path = concepts.taxonomy_path(args.course, "misconceptions")
        if not args.no_misconceptions and mis_path.exists():
            mis = concepts.read_yaml(mis_path)
    except (ValueError, OSError) as e:
        print(f"invalid taxonomy for {args.course!r}: {e}")
        return 1

    if session_factory is None:
        from app.database import SessionLocal as session_factory
    db = session_factory()
    try:
        report = sync_taxonomy(db, tax, mis)
        if args.dry_run:
            db.rollback()
            print("[dry run, rolled back] " + report.summary())
        else:
            db.commit()
            print(report.summary())
        return 0
    except ValueError as e:
        db.rollback()
        print(f"load failed, nothing written: {e}")
        return 1
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
