# backend/tests/intelligence/test_idempotency.py
"""M3 (D-047): idempotency decisions (offline) and claim/reclaim SQL incl. concurrency (Postgres + 0003)."""
import os
import pathlib
import threading
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from app.intelligence import idempotency as idem

NOW = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
H = idem.request_hash({"course_id": "llm", "question": "q", "student_answer": "a"})


def test_hash_is_canonical():
    assert idem.request_hash({"b": 1, "a": "x"}) == idem.request_hash({"a": "x", "b": 1})
    assert idem.request_hash({"a": "x"}) != idem.request_hash({"a": "y"})


@pytest.mark.parametrize("status,hash_,claimed,expected", [
    ("completed", H, NOW, "replay"),
    ("ungrounded", H, NOW, "replay"),
    ("clarify", H, NOW, "replay"),
    ("completed", "other", NOW, "conflict"),          # same key, different request
    ("in_progress", "other", NOW, "conflict"),
    ("in_progress", H, NOW - timedelta(seconds=5), "in_progress"),
    ("in_progress", H, NOW - timedelta(seconds=idem.LEASE_S), "reclaim"),   # abandoned (crash)
    ("in_progress", H, None, "reclaim"),
    ("failed", H, NOW, "reclaim"),
    ("legacy", H, NOW, "conflict"),
    (None, H, NOW, "conflict"),
])
def test_decide(status, hash_, claimed, expected):
    assert idem.decide(existing_status=status, existing_hash=hash_, new_hash=H, claimed_at=claimed, now=NOW) == expected


def test_retry_after():
    assert idem.retry_after_s(NOW - timedelta(seconds=10), NOW) == idem.LEASE_S - 10 + 1
    assert idem.retry_after_s(None, NOW) == 1


# ---- SQL on a migrated database (needs 0003 in the chain) ---------------------------

TEST_DB = os.environ.get("TEST_DATABASE_URL")
BACKEND = pathlib.Path(__file__).resolve().parents[2]
CHAIN_DIR = pathlib.Path(os.environ.get("PENDING_CHAIN_DIR") or BACKEND / "migrations" / "versions")
needs_db = pytest.mark.skipif(not (TEST_DB and any(CHAIN_DIR.glob("0003_*.py"))),
                              reason="needs TEST_DATABASE_URL and migration 0003")


@pytest.fixture(scope="module")
def session_factory():
    from tests.db_safety import require_disposable_db
    require_disposable_db(TEST_DB)
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import sessionmaker

    from app.database import sqlalchemy_url

    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", TEST_DB)
    cfg.set_main_option("version_locations", str(CHAIN_DIR))
    cfg.attributes["configure_logger"] = False
    eng = create_engine(sqlalchemy_url(TEST_DB), pool_size=10)
    with eng.begin() as c:
        c.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    command.upgrade(cfg, "0003")
    yield sessionmaker(bind=eng)
    command.downgrade(cfg, "base")
    eng.dispose()


def _claim(sf, user, key, h=H):
    with sf() as db:
        return idem.claim(db, user_id=user, key=key, req_hash=h, course_id="llm", question="q", answer="a")


@needs_db
def test_claim_once_then_read(session_factory):
    user, key = uuid.uuid4(), uuid.uuid4()
    first = _claim(session_factory, user, key)
    assert first is not None and _claim(session_factory, user, key) is None
    with session_factory() as db:
        row = idem.read(db, user_id=user, key=key)
    assert row["id"] == first and row["status"] == "in_progress" and row["request_hash"] == H
    assert _claim(session_factory, uuid.uuid4(), key) is not None  # keys are per user


@needs_db
def test_concurrent_claims_have_exactly_one_winner(session_factory):
    user, key = uuid.uuid4(), uuid.uuid4()
    results, barrier = [], threading.Barrier(8)

    def worker():
        barrier.wait()
        results.append(_claim(session_factory, user, key))

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sum(r is not None for r in results) == 1


@needs_db
def test_reclaim_failed_once_and_not_fresh_in_progress(session_factory):
    from sqlalchemy import text
    user, key = uuid.uuid4(), uuid.uuid4()
    aid = _claim(session_factory, user, key)
    with session_factory() as db:
        assert idem.reclaim(db, attempt_id=aid, user_id=user, req_hash=H) is None   # fresh in_progress
        db.execute(text("UPDATE attempts SET status='failed' WHERE id=:i"), {"i": aid}); db.commit()
    results, barrier = [], threading.Barrier(5)

    def worker():
        barrier.wait()
        with session_factory() as db:
            results.append(idem.reclaim(db, attempt_id=aid, user_id=user, req_hash=H))

    threads = [threading.Thread(target=worker) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert [r for r in results if r is not None] == [2]
    with session_factory() as db:
        row = db.execute(text("SELECT status, attempt_count FROM attempts WHERE id=:i"), {"i": aid}).first()
        assert tuple(row) == ("in_progress", 2)
        assert idem.reclaim(db, attempt_id=aid, user_id=uuid.uuid4(), req_hash=H) is None  # other user


@needs_db
def test_reclaim_abandoned_after_lease(session_factory):
    from sqlalchemy import text
    user, key = uuid.uuid4(), uuid.uuid4()
    aid = _claim(session_factory, user, key)
    with session_factory() as db:
        db.execute(text("UPDATE attempts SET claimed_at = now() - interval '10 minutes' WHERE id=:i"), {"i": aid})
        db.commit()
        assert idem.reclaim(db, attempt_id=aid, user_id=user, req_hash=H) == 2
        assert idem.reclaim(db, attempt_id=aid, user_id=user, req_hash="different") is None
