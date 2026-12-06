# backend/tests/conftest.py
"""
Offline test setup. No network, no real credentials, no database.

- Placeholder env vars are set BEFORE the app is imported, so a developer's
  real backend/.env (API key, production DATABASE_URL) is never used.
- Settings are told not to read .env at all during tests.
- The real anthropic SDK is used, with an httpx MockTransport, so request
  serialization and response parsing are exercised without any API call.
"""
import json
import os
import sys

import pytest

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

PLACEHOLDER_KEY = "sk-ant-offline-placeholder"

os.environ["DATABASE_URL"] = "postgresql://placeholder:placeholder@127.0.0.1:1/placeholder"
os.environ["ANTHROPIC_API_KEY"] = PLACEHOLDER_KEY
os.environ["ANTHROPIC_MODEL"] = ""  # empty -> default model; overrides any value in .env
os.environ["ANTHROPIC_BASE_URL"] = "http://127.0.0.1:9"  # safety net: never reach the real API

import httpx  # noqa: E402
import anthropic  # noqa: E402
from app import config  # noqa: E402

# Never read backend/.env during tests.
config.Settings.model_config["env_file"] = None
config.get_settings.cache_clear()


def set_env(**kw):
    """Set/unset env vars and rebuild cached settings."""
    for k, v in kw.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    config.get_settings.cache_clear()


def message_body(*, text=None, stop_reason="end_turn", blocks=None, stop_details=None, model="claude-sonnet-5-5"):
    content = blocks if blocks is not None else ([{"type": "text", "text": text}] if text is not None else [])
    body = {
        "id": "msg_offline",
        "type": "message",
        "role": "assistant",
        "model": model,
        "content": content,
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {"input_tokens": 100, "output_tokens": 50},
    }
    if stop_details is not None:
        body["stop_details"] = stop_details
    return body


class MockAnthropicAPI:
    """Captures requests and returns a configurable Messages API response."""

    def __init__(self):
        self.requests = []
        self.next_body = message_body(text="{}")
        self.queue = []  # optional list of (status, body) served before next_body
        self.raise_exc = None

    def respond(self, **kw):
        self.next_body = message_body(**kw)

    def handler(self, request: httpx.Request) -> httpx.Response:
        if self.raise_exc is not None:
            raise self.raise_exc
        self.requests.append({"headers": dict(request.headers), "body": json.loads(request.content)})
        if self.queue:
            status, body = self.queue.pop(0)
            return httpx.Response(status, json=body)
        return httpx.Response(200, json=self.next_body)

    @property
    def last(self):
        return self.requests[-1]["body"]


@pytest.fixture
def mock_api(monkeypatch):
    api = MockAnthropicAPI()
    real = anthropic.Anthropic

    def factory(**kw):
        kw.pop("max_retries", None)
        kw.pop("timeout", None)
        return real(**kw, http_client=httpx.Client(transport=httpx.MockTransport(api.handler)), max_retries=0)

    monkeypatch.setattr(anthropic, "Anthropic", factory)
    yield api


@pytest.fixture(autouse=True)
def _reset_env():
    set_env(ANTHROPIC_MODEL="", ANTHROPIC_API_KEY=PLACEHOLDER_KEY)
    yield
    set_env(ANTHROPIC_MODEL="", ANTHROPIC_API_KEY=PLACEHOLDER_KEY)

# ---- B section (B may add fixtures below; TEAM_WORKSPACE §2) ---------------------------
# DB-backed tests for B's engine. They need TEST_DATABASE_URL pointing at a DISPOSABLE
# Postgres with pgvector (CI service container or local Docker) and are skipped otherwise.
# Each test runs inside one outer transaction that is rolled back, so no rows persist;
# code under test may call session.commit() (it commits a SAVEPOINT only).

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")


@pytest.fixture(scope="session")
def pg_engine():
    if not TEST_DATABASE_URL:
        pytest.skip("TEST_DATABASE_URL not set (needs a disposable Postgres)")
    from tests.db_safety import require_disposable_db

    # D-045: refuse anything but a local throwaway DB before any upgrade/downgrade/DROP below.
    require_disposable_db(TEST_DATABASE_URL)
    from sqlalchemy import create_engine

    from app.database import sqlalchemy_url

    engine = create_engine(sqlalchemy_url(TEST_DATABASE_URL), hide_parameters=True)
    yield engine
    engine.dispose()


@pytest.fixture(scope="module")
def b_migrated(pg_engine):
    """`alembic upgrade head` (migrations/versions) once per test module. A's DB modules
    (test_idempotency, test_schema_consistency, test_migrations, ...) drop the public schema and
    downgrade to base when they finish, so a once-per-session upgrade is not enough after the merge.
    A no-op when the schema is already at head."""
    from alembic import command
    from alembic.config import Config

    cfg = Config(os.path.join(BACKEND_DIR, "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", TEST_DATABASE_URL)
    cfg.attributes["configure_logger"] = False
    command.upgrade(cfg, "head")
    return pg_engine


@pytest.fixture
def db_session(pg_engine, b_migrated):
    from sqlalchemy.orm import Session

    conn = pg_engine.connect()
    outer = conn.begin()
    session = Session(bind=conn, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        outer.rollback()
        conn.close()


def _pending_revisions():
    """Revisions in migrations/pending that are not (yet) in Alembic's chain (D-031 #1): B's 0004/0005 and,
    since the merge of A's PR #2, A's 0003/0006. Returned in file order (0003 -> 0006), which is chain order."""
    import importlib.util
    import pathlib

    from alembic.config import Config
    from alembic.script import ScriptDirectory

    cfg = Config(os.path.join(BACKEND_DIR, "alembic.ini"))
    known = {r.revision for r in ScriptDirectory.from_config(cfg).walk_revisions()}
    mods = []
    for path in sorted(pathlib.Path(BACKEND_DIR, "migrations", "pending").glob("0*.py")):
        spec = importlib.util.spec_from_file_location(f"pending_{path.stem}", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        if mod.revision not in known:
            mods.append(mod)
    return mods


@pytest.fixture(scope="module")
def b_pending_schema(pg_engine, b_migrated):
    """Apply pending B migrations (their real upgrade()) on the disposable test DB for one test module,
    then downgrade them, so A's migration tests always see a clean chain. A's real 0003 is used when it is
    pending too; only if 0003 is neither pending nor applied is a minimal stand-in `misconceptions(id)`
    table created for 0005's foreign key (and dropped afterwards)."""
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import text

    mods = _pending_revisions()
    stand_in = False
    with pg_engine.begin() as conn:
        has_0003 = any(m.revision == "0003" for m in mods)
        if mods and not has_0003 and conn.execute(text("select to_regclass('misconceptions')")).scalar() is None:
            conn.execute(text("CREATE TABLE misconceptions (id text PRIMARY KEY)"))  # test-only stand-in
            stand_in = True
        with Operations.context(MigrationContext.configure(conn)):
            for mod in mods:
                mod.upgrade()
    try:
        yield [m.revision for m in mods]
    finally:
        with pg_engine.begin() as conn:
            with Operations.context(MigrationContext.configure(conn)):
                for mod in reversed(mods):
                    mod.downgrade()
            if stand_in:
                conn.execute(text("DROP TABLE misconceptions"))


@pytest.fixture
def llm_db(db_session):
    """db_session with the llm concept taxonomy loaded (inside the rolled-back test transaction)."""
    from app.knowledge.concepts import load_concepts
    from app.knowledge.taxonomy_loader import sync_taxonomy

    sync_taxonomy(db_session, load_concepts("llm"))
    db_session.flush()
    return db_session


def seed_misconception(db, mis_id: str, concept_id: str = "llm.sdpa") -> None:
    """Make `mis_id` exist for FKs from B's tables. With A's real 0003 table (NOT NULL columns) a full test
    row is inserted; with the pre-merge stand-in `misconceptions(id)` only the id. Inside the rolled-back
    test transaction, so nothing persists."""
    from sqlalchemy import inspect, text

    cols = {c["name"] for c in inspect(db.connection()).get_columns("misconceptions")}
    if "course_id" in cols:
        db.execute(text("INSERT INTO misconceptions (id, course_id, concept_id, name, description, correct) "
                        "VALUES (:id, 'llm', :c, 'test misconception', 'test only', 'test only') "
                        "ON CONFLICT DO NOTHING"), {"id": mis_id, "c": concept_id})
    else:
        db.execute(text("INSERT INTO misconceptions (id) VALUES (:id) ON CONFLICT DO NOTHING"), {"id": mis_id})


def make_graded_submission(db, *, user_id, concept_id="llm.sdpa", verdict="correct", kind="short_answer",
                           course_id="llm"):
    """Test helper: an assessment plus its submission row (what grading.submit writes before BKT)."""
    import hashlib
    import uuid as _uuid

    from app.db.models_learning import Assessment, AssessmentSubmission

    a = Assessment(user_id=user_id, course_id=course_id, concept_id=concept_id, kind=kind, question="q",
                   expected_answer="e", rubric=["c"], status="graded")
    db.add(a)
    db.flush()
    s = AssessmentSubmission(assessment_id=a.id, user_id=user_id, idempotency_key=_uuid.uuid4(), answer="a",
                             answer_sha256=hashlib.sha256(b"a").hexdigest(), verdict=verdict,
                             score=1.0 if verdict == "correct" else 0.0, feedback="f", criteria_met=[])
    db.add(s)
    db.flush()
    return a, s

