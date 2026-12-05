# backend/tests/core/test_migration_guard.py
"""Alembic refuses production-looking targets unless explicitly confirmed (migration safety)."""
import pathlib

import pytest

from app.core.config_check import migration_guard_problem

HOSTED = "postgresql://u:p@db.abcdefghijklmnop.supabase.co:5432/postgres"
POOLER = "postgresql://u:p@aws-0-eu-west-1.pooler.supabase.com:6543/postgres"
LOCAL = "postgresql://postgres:devpass@127.0.0.1:55432/studycoach"


@pytest.mark.parametrize("env,url,cmd,confirmed,refused", [
    ("development", LOCAL, "upgrade", False, False),
    ("production", LOCAL, "upgrade", False, True),
    ("prod", LOCAL, "upgrade", False, True),            # same set as the startup gate
    (" Production ", LOCAL, "downgrade", False, True),
    ("development", HOSTED, "upgrade", False, True),    # stale prod URL in a dev .env
    ("development", POOLER, "downgrade", False, True),
    ("production", HOSTED, "stamp", False, False),      # step one of the approved path
    ("production", HOSTED, "upgrade", True, False),     # explicit confirmation
])
def test_migration_guard(env, url, cmd, confirmed, refused):
    problem = migration_guard_problem(environment=env, url=url, command=cmd, confirmed=confirmed)
    assert (problem is not None) == refused
    if problem:
        assert "supabase" not in problem and "p@" not in problem  # never echoes the URL


def test_alembic_upgrade_stops_before_connecting_to_hosted_db(monkeypatch):
    from alembic import command
    from alembic.config import Config
    import sqlalchemy

    import app.database  # noqa: F401  (builds the app's own engine at import; not what we test)

    monkeypatch.delenv("ALEMBIC_CONFIRM_PRODUCTION", raising=False)
    monkeypatch.setattr(sqlalchemy, "create_engine", lambda *a, **k: pytest.fail("must not connect"))
    backend = pathlib.Path(__file__).resolve().parents[2]
    cfg = Config(str(backend / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", HOSTED)
    cfg.attributes["configure_logger"] = False
    with pytest.raises(SystemExit, match="hosted database"):
        command.upgrade(cfg, "head")
