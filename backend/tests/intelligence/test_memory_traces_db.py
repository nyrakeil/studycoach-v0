# backend/tests/intelligence/test_memory_traces_db.py
"""
A-017 memory and A-022 traces on a real Postgres (ON CONFLICT semantics need it).
Skipped without TEST_DATABASE_URL. Runs on the migrated schema (0003/0006 are active);
everything is rolled back at the end.
"""
import os
import uuid

import pytest

from app.contracts.diagnosis import DiagnosisResult
from app.intelligence import memory, traces

TEST_DB = os.environ.get("TEST_DATABASE_URL")
if TEST_DB:  # D-045: never run destructive DDL against a shared or production database
    from tests.db_safety import require_disposable_db
    require_disposable_db(TEST_DB)
pytestmark = pytest.mark.skipif(not TEST_DB, reason="TEST_DATABASE_URL not set (needs a disposable Postgres)")

SDPA = "llm.sdpa.scaling_for_efficiency"
TEMP = "llm.sampling_temperature.increases_accuracy"


@pytest.fixture
def db(pg_engine, b_migrated):
    """The migrated schema (alembic head), one outer transaction rolled back at the end. The
    session's commit/rollback act on savepoints, so the tests keep their commit semantics."""
    from sqlalchemy.orm import Session

    from app.knowledge.concepts import load_concepts, read_yaml, taxonomy_path
    from app.knowledge.taxonomy_loader import sync_taxonomy

    conn = pg_engine.connect()
    outer = conn.begin()
    with Session(bind=conn, join_transaction_mode="create_savepoint") as seed:  # FK targets of observations
        sync_taxonomy(seed, load_concepts("llm"), read_yaml(taxonomy_path("llm", "misconceptions")))
        seed.commit()
    s = Session(bind=conn, join_transaction_mode="create_savepoint")
    try:
        yield s
    finally:
        s.close()
        outer.rollback()
        conn.close()


def confirmed(mid=SDPA, concept="llm.sdpa"):
    return DiagnosisResult(status="confirmed", concept_id=concept, misconception_id=mid, confidence=0.9,
                           rationale="r", evidence_chunk_ids=[uuid.uuid4()])


def rec(db, user, diag, source=None, course="llm"):
    return memory.record_observation(db, user_id=user, course_id=course, source_type="attempt",
                                     source_id=source or uuid.uuid4(), diagnosis=diag)


def test_confirmed_idempotent_and_counted(db):
    user, src = uuid.uuid4(), uuid.uuid4()
    assert rec(db, user, confirmed(), src) == "confirmed"
    assert rec(db, user, confirmed(), src) == "duplicate"
    db.commit()
    stats = memory.learner_misconceptions(db, user_id=user, course_id="llm")
    assert [(s.misconception_id, s.count) for s in stats] == [(SDPA, 1)]
    assert rec(db, user, confirmed()) == "confirmed"
    assert rec(db, user, confirmed(TEMP, "llm.sampling_temperature")) == "confirmed"
    db.commit()
    stats = memory.learner_misconceptions(db, user_id=user, course_id="llm")
    assert [(s.misconception_id, s.count) for s in stats] == [(SDPA, 2), (TEMP, 1)]
    assert stats[0].last_seen >= stats[0].first_seen
    assert len(memory.observation_history(db, user_id=user, misconception_id=SDPA)) == 2


def test_user_and_course_isolation(db):
    a, b = uuid.uuid4(), uuid.uuid4()
    rec(db, a, confirmed())
    db.commit()
    assert memory.learner_misconceptions(db, user_id=b, course_id="llm") == []
    assert memory.learner_misconceptions(db, user_id=a, course_id="other") == []
    assert memory.observation_history(db, user_id=b, misconception_id=SDPA) == []


@pytest.mark.parametrize("diag", [
    confirmed("llm.sdpa.made_up"),                                 # not in taxonomy
    confirmed("llm.rag.eliminates_hallucination", "llm.rag"),       # valid IDs, wrong course passed below
])
def test_invalid_confirmed_refused(db, diag):
    user = uuid.uuid4()
    with pytest.raises(memory.InvalidDiagnosisError):
        rec(db, user, diag, course="bio" if diag.misconception_id.startswith("llm.rag") else "llm")
    db.rollback()
    assert memory.learner_misconceptions(db, user_id=user, course_id="llm") == []


def test_unverified_never_feeds_stats(db):
    user, src = uuid.uuid4(), uuid.uuid4()
    low = DiagnosisResult(status="low_confidence", concept_id="llm.sdpa", misconception_id=SDPA, confidence=0.5,
                          rationale="r")
    assert rec(db, user, low, src) == "unverified"
    assert rec(db, user, low, src) == "duplicate"
    assert rec(db, user, DiagnosisResult(status="unclassified", confidence=0.8, rationale="novel")) == "unverified"
    assert rec(db, user, DiagnosisResult(status="no_error", confidence=1, rationale="ok")) == "skipped"
    db.commit()
    assert memory.learner_misconceptions(db, user_id=user, course_id="llm") == []
    assert memory.unverified_count(db, user_id=user, course_id="llm") == 2


def test_rollback_leaves_nothing(db):
    user = uuid.uuid4()
    rec(db, user, confirmed())
    db.rollback()
    assert memory.learner_misconceptions(db, user_id=user, course_id="llm") == []


def test_trace_persisted_after_rollback_and_owner_only(db):
    user = uuid.uuid4()
    t = traces.TraceRecorder(db, user_id=user, workflow="learn")
    t.step("retrieve", decision="ok", data={"chunk_count": 3, "question": "x" * 500})
    rec(db, user, confirmed())
    db.rollback()                                   # learning writes undone...
    t.step("explain", decision="failed", data={"error": "unavailable"})
    t.finish("failed")
    db.commit()                                     # ...trace still recorded
    assert memory.learner_misconceptions(db, user_id=user, course_id="llm") == []
    detail = traces.get_trace(db, user_id=user, trace_id=t.trace_id)
    assert detail.status == "failed" and [s.step for s in detail.steps] == ["retrieve", "explain"]
    assert len(detail.steps[0].data["question"]) <= traces.MAX_STR + 1
    assert traces.get_trace(db, user_id=uuid.uuid4(), trace_id=t.trace_id) is None
    assert [s.trace_id for s in traces.list_traces(db, user_id=user)] == [t.trace_id]
    assert traces.list_traces(db, user_id=uuid.uuid4()) == []
