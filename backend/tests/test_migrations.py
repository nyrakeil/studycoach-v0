# backend/tests/test_migrations.py
"""
A-009: Alembic chain on a real Postgres. Skipped unless TEST_DATABASE_URL points
at a disposable database (CI service container or local Docker). NEVER point it
at a shared or production database: the test drops and recreates the schema.
"""
import os
import pathlib
import uuid

import pytest

TEST_DB = os.environ.get("TEST_DATABASE_URL")
if TEST_DB:  # D-045: never run destructive DDL against a shared or production database
    from tests.db_safety import require_disposable_db
    require_disposable_db(TEST_DB)
pytestmark = pytest.mark.skipif(not TEST_DB, reason="TEST_DATABASE_URL not set (needs a disposable Postgres)")

BACKEND = pathlib.Path(__file__).resolve().parents[1]


@pytest.fixture
def alembic_cfg():
    from alembic.config import Config

    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", TEST_DB)
    cfg.attributes["configure_logger"] = False
    return cfg


@pytest.fixture
def engine():
    from sqlalchemy import create_engine
    from app.database import sqlalchemy_url

    eng = create_engine(sqlalchemy_url(TEST_DB))
    yield eng
    eng.dispose()


def _tables(engine):
    from sqlalchemy import inspect
    return set(inspect(engine).get_table_names())


def test_upgrade_downgrade_upgrade(alembic_cfg, engine):
    from alembic import command

    command.downgrade(alembic_cfg, "base")
    assert not {"attempts", "memory_units"} & _tables(engine)
    command.upgrade(alembic_cfg, "head")
    assert {"attempts", "memory_units"} <= _tables(engine)
    command.downgrade(alembic_cfg, "base")
    command.upgrade(alembic_cfg, "head")
    with engine.connect() as c:
        from sqlalchemy import text
        rls = dict(c.execute(text(
            "select relname, relrowsecurity from pg_class where relname in ('attempts','memory_units')")).all())
    assert rls == {"attempts": True, "memory_units": True}


def test_single_linear_head(alembic_cfg):
    from alembic.script import ScriptDirectory
    assert len(ScriptDirectory.from_config(alembic_cfg).get_heads()) == 1


def test_v0_models_and_fallback_filter_on_real_db(alembic_cfg, engine):
    """v0 ORM models work on the migrated schema; the JSONB fallback filter runs."""
    from alembic import command
    from sqlalchemy.orm import Session

    from app.models import Attempt, MemoryUnit
    from app.services import memory_service

    command.upgrade(alembic_cfg, "head")
    user = uuid.uuid4()
    with Session(engine) as db:
        db.add(Attempt(user_id=user, question_text="q", user_answer="a"))
        memory_service.upsert_memory_unit(db, user, "algebra_error", "s", {"k": 1})
        memory_service.upsert_memory_unit(db, user, "algebra_error", "s2", {"k": 2})
        memory_service.upsert_memory_unit(db, user, "fallback_mode", "x", {"fallback": True})
        memory_service.upsert_memory_unit(db, user, "unknown", "x", {"fallback": True})
        db.add(MemoryUnit(user_id=user, pattern_key="legacy_null_meta", summary="s", metadata_json=None))
        db.commit()
        recent = memory_service.get_recent_memories(db, user)
        assert sorted(m["pattern_key"] for m in recent) == ["algebra_error", "legacy_null_meta"]
        assert next(m for m in recent if m["pattern_key"] == "algebra_error")["frequency"] == 2
        assert memory_service.get_recent_memories(db, uuid.uuid4()) == []  # user isolation
        db.query(MemoryUnit).filter(MemoryUnit.user_id == user).delete()
        db.query(Attempt).filter(Attempt.user_id == user).delete()
        db.commit()
