# backend/tests/test_schema_consistency.py
"""
ORM models vs the schema Alembic actually creates (review H3, INTEGRATION_PLAN §3).

Runs the real migration chain (never create_all) on a disposable Postgres and compares
A's ORM tables with the migrated tables: column names, nullability, generic types,
primary keys and unique constraints. Then checks upgrade -> downgrade -> upgrade.

Chain location:
- after the merge: migrations/versions/ (0001 ... 0006);
- before the merge: set PENDING_CHAIN_DIR to a directory holding 0001-0006 assembled
  from both branches (see docs/INTEGRATION_PLAN.md §3.1). Read-only for both branches.
Skipped unless TEST_DATABASE_URL is set and the chain contains revision 0003.
"""
import os
import pathlib

import pytest

TEST_DB = os.environ.get("TEST_DATABASE_URL")
BACKEND = pathlib.Path(__file__).resolve().parents[1]
CHAIN_DIR = pathlib.Path(os.environ.get("PENDING_CHAIN_DIR") or BACKEND / "migrations" / "versions")
HAS_0003 = any(CHAIN_DIR.glob("0003_*.py"))

pytestmark = pytest.mark.skipif(not (TEST_DB and HAS_0003),
                                reason="needs TEST_DATABASE_URL and a migration chain containing 0003")
if TEST_DB:
    from tests.db_safety import require_disposable_db
    require_disposable_db(TEST_DB)

A_TABLES = ("misconceptions", "misconception_observations", "learner_misconception_stats",
            "unverified_observations", "agent_traces", "agent_trace_steps")
HAS_0006 = any(CHAIN_DIR.glob("0006_*.py"))


def _generic(t) -> str:
    name = type(t).__name__.upper()
    for key, val in (("UUID", "uuid"), ("JSON", "json"), ("TEXT", "text"), ("VARCHAR", "text"), ("STRING", "text"),
                     ("REAL", "float"), ("FLOAT", "float"), ("DOUBLE", "float"), ("INTEGER", "int"),
                     ("TIMESTAMP", "datetime"), ("DATETIME", "datetime"), ("BOOLEAN", "bool")):
        if key in name:
            return val
    return name.lower()


@pytest.fixture(scope="module")
def migrated():
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, text

    from app.database import sqlalchemy_url

    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", TEST_DB)
    cfg.set_main_option("version_locations", str(CHAIN_DIR))
    cfg.attributes["configure_logger"] = False
    eng = create_engine(sqlalchemy_url(TEST_DB))
    with eng.begin() as c:  # clean slate (disposable DB only: guarded above)
        c.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    command.upgrade(cfg, "head")
    yield cfg, eng
    command.downgrade(cfg, "base")
    eng.dispose()


def _orm_tables():
    from app.database import Base
    import app.db.models_memory  # noqa: F401
    import app.db.models_trace  # noqa: F401
    import app.models  # noqa: F401
    return {t.name: t for t in Base.metadata.sorted_tables}


@pytest.mark.parametrize("table", A_TABLES)
def test_orm_matches_migrated_table(migrated, table):
    from sqlalchemy import inspect
    if table.startswith("agent_") and not HAS_0006:
        pytest.skip("0006 not in chain")
    _, eng = migrated
    orm = _orm_tables()[table]
    insp = inspect(eng)
    db_cols = {c["name"]: c for c in insp.get_columns(table)}
    orm_cols = {c.name: c for c in orm.columns}
    assert set(orm_cols) == set(db_cols), f"{table}: columns differ"
    for name, col in orm_cols.items():
        assert _generic(col.type) == _generic(db_cols[name]["type"]), f"{table}.{name}: type"
        orm_nullable = col.nullable and not col.primary_key
        assert orm_nullable == db_cols[name]["nullable"], f"{table}.{name}: nullable"
    assert {c.name for c in orm.primary_key.columns} == set(insp.get_pk_constraint(table)["constrained_columns"])
    from sqlalchemy import UniqueConstraint
    orm_uniques = {tuple(c.name for c in u.columns) for u in orm.constraints if isinstance(u, UniqueConstraint)}
    db_uniques = {tuple(u["column_names"]) for u in insp.get_unique_constraints(table)}
    assert orm_uniques <= db_uniques, f"{table}: ORM unique constraints missing in DB"


def test_v0_orm_columns_exist_in_migrated_attempts(migrated):
    from sqlalchemy import inspect
    _, eng = migrated
    db_cols = {c["name"] for c in inspect(eng).get_columns("attempts")}
    assert {c.name for c in _orm_tables()["attempts"].columns} <= db_cols
    assert {"course_id", "status", "idempotency_key", "request_hash", "response", "claimed_at"} <= db_cols


def test_rls_enabled_on_new_tables(migrated):
    from sqlalchemy import text
    _, eng = migrated
    with eng.connect() as c:
        rows = dict(c.execute(text("SELECT relname, relrowsecurity FROM pg_class WHERE relname = ANY(:t)"),
                              {"t": list(A_TABLES)}).all())
    for t in A_TABLES:
        if t in rows:
            assert rows[t] is True, t


def test_idempotency_key_unique_per_user(migrated):
    import uuid
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError
    _, eng = migrated
    u, key = uuid.uuid4(), uuid.uuid4()
    ins = text("INSERT INTO attempts (user_id, question_text, idempotency_key, status) VALUES (:u, 'q', :k, 'in_progress')")
    with eng.begin() as c:
        c.execute(ins, {"u": u, "k": key})
        c.execute(ins, {"u": uuid.uuid4(), "k": key})          # same key, other user: allowed
        c.execute(text("INSERT INTO attempts (user_id, question_text) VALUES (:u, 'legacy')"), {"u": u})
    with pytest.raises(IntegrityError):
        with eng.begin() as c:
            c.execute(ins, {"u": u, "k": key})                 # same user, same key: refused


def test_up_down_up(migrated):
    from alembic import command
    cfg, _ = migrated
    command.downgrade(cfg, "0002")
    command.upgrade(cfg, "head")


def test_upgrade_0003_on_v0_data_and_status_default(migrated):
    """S-004: existing v0 attempts become 'legacy' with empty v1 columns; later v0 inserts default to 'legacy'."""
    import uuid
    from alembic import command
    from sqlalchemy import text
    cfg, eng = migrated
    command.downgrade(cfg, "0002")
    u = uuid.uuid4()
    with eng.begin() as c:
        c.execute(text("INSERT INTO attempts (user_id, question_text, user_answer) VALUES (:u, 'old q', 'old a')"), {"u": u})
    command.upgrade(cfg, "head")
    with eng.begin() as c:
        row = c.execute(text("SELECT status, course_id, idempotency_key, response, attempt_count FROM attempts "
                             "WHERE user_id = :u"), {"u": u}).one()
        assert tuple(row) == ("legacy", None, None, None, None)
        c.execute(text("INSERT INTO attempts (user_id, question_text) VALUES (:u, 'v0 after 0003')"), {"u": u})
        assert c.execute(text("SELECT count(*) FROM attempts WHERE user_id = :u AND status = 'legacy'"),
                         {"u": u}).scalar() == 2


def test_misconception_id_prefix_is_exact(migrated):
    """S-004: '_' in a concept ID is not a wildcard (the old LIKE check accepted 'llm.aXb.m' under 'llm.a_b')."""
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError
    _, eng = migrated
    with eng.begin() as c:
        c.execute(text("INSERT INTO courses (id, title) VALUES ('zz', 'Z') ON CONFLICT DO NOTHING"))
        c.execute(text("INSERT INTO concepts (id, course_id, name) VALUES ('zz.a_b', 'zz', 'A') ON CONFLICT DO NOTHING"))
        c.execute(text("INSERT INTO misconceptions (id, course_id, concept_id, name, description, correct) "
                       "VALUES ('zz.a_b.ok', 'zz', 'zz.a_b', 'n', 'd', 'c')"))
    with pytest.raises(IntegrityError):
        with eng.begin() as c:
            c.execute(text("INSERT INTO misconceptions (id, course_id, concept_id, name, description, correct) "
                           "VALUES ('zz.aXb.m', 'zz', 'zz.a_b', 'n', 'd', 'c')"))
