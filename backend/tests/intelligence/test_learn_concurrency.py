# backend/tests/intelligence/test_learn_concurrency.py
"""Mandatory acceptance test for /api/v1/learn (D-047 amendment): request-claim ownership.

Two workers, real committed transactions on a migrated Postgres. Worker 1 is slow; its lease
expires and worker 2 reclaims the attempt and finishes. Worker 1 must then lose its fenced
final write: no second observation, no overwritten response, and (failure variant) it must
not mark the winner's attempt failed. Real A persistence (attempts, memory, traces) and B's
real mastery/graph reads; retrieval, LLM steps and assessment are fakes."""
import uuid

import pytest
from sqlalchemy import text

from app.api.v1.learn import build_services
from app.contracts.common import LLMError
from app.contracts.diagnosis import DiagnosisResult
from app.contracts.orchestration import ExplanationOut, LearnRequest
from app.contracts.retrieval import RetrievalResult, RetrievedChunk
from app.core.errors import APIError
from app.intelligence import idempotency as idem
from app.intelligence.orchestrator import LostClaim, run_learn

MIS = "llm.sdpa.scaling_for_efficiency"
CHUNK = uuid.uuid4()
RET = RetrievalResult(chunks=[RetrievedChunk(chunk_id=CHUNK, document_id=uuid.uuid4(), filename="l.pdf",
                                             page_start=1, page_end=1, text="t", score=0.9)],
                      sufficient=True, reason="ok", top_score=0.9)
DIAG = DiagnosisResult(status="confirmed", concept_id="llm.sdpa", misconception_id=MIS, confidence=0.9,
                       rationale="r", evidence_chunk_ids=[CHUNK])
REQ = LearnRequest(course_id="llm", question="Why scale by sqrt(d_k)?", student_answer="speed")
H = idem.request_hash(REQ.model_dump(mode="json"))


@pytest.fixture
def sf(pg_engine, b_migrated):
    from sqlalchemy.orm import sessionmaker

    from app.knowledge.concepts import load_concepts
    from app.knowledge.taxonomy_loader import sync_taxonomy
    make = sessionmaker(bind=pg_engine, expire_on_commit=False)
    from app.knowledge.concepts import read_yaml, taxonomy_path
    with make() as db:  # concepts + reviewed misconceptions (FK target of observations)
        had_course = db.execute(text("SELECT 1 FROM courses WHERE id = 'llm'")).first() is not None
        sync_taxonomy(db, load_concepts("llm"), read_yaml(taxonomy_path("llm", "misconceptions")))
        db.commit()
    user = uuid.uuid4()
    yield make, user
    with make() as db:  # remove this test's learner rows (taxonomy rows are idempotent and shared)
        for t in ("misconception_observations", "learner_misconception_stats", "unverified_observations",
                  "attempts"):
            db.execute(text(f"DELETE FROM {t} WHERE user_id = :u"), {"u": user})
        db.execute(text("DELETE FROM agent_trace_steps WHERE trace_id IN (SELECT id FROM agent_traces WHERE user_id = :u)"),
                   {"u": user})
        db.execute(text("DELETE FROM agent_traces WHERE user_id = :u"), {"u": user})
        if not had_course:  # leave the DB as other modules expect it (they roll back their own taxonomy)
            db.execute(text("DELETE FROM misconceptions WHERE course_id = 'llm'"))
            db.execute(text("DELETE FROM concept_prerequisites WHERE concept_id LIKE 'llm.%'"))
            db.execute(text("DELETE FROM concepts WHERE course_id = 'llm'"))
            db.execute(text("DELETE FROM courses WHERE id = 'llm'"))
        db.commit()


def services(db, attempt_id, token, *, on_diagnose=None, explain_error=None):
    svc = build_services(db, attempt_id=attempt_id, token=token, request_id=None)
    svc.retrieve = lambda db, **kw: RET

    def diagnose(db, **kw):
        if on_diagnose:
            on_diagnose()
        return DIAG

    def explain(**kw):
        if explain_error:
            raise explain_error
        return ExplanationOut(text="because", citations=[]), "grounded"

    svc.diagnose, svc.explain = diagnose, explain
    svc.generate_assessment = lambda db, **kw: None
    return svc


def _row(make, user, key):
    with make() as db:
        return db.execute(text("SELECT id, status, attempt_count, response->>'trace_id' FROM attempts "
                               "WHERE user_id = :u AND idempotency_key = :k"), {"u": user, "k": key}).one()


def _observations(make, user):
    with make() as db:
        return db.execute(text("SELECT count(*) FROM misconception_observations WHERE user_id = :u"),
                          {"u": user}).scalar()


def _takeover(make, user, attempt_id, result):
    """Worker 2: the lease of worker 1 has expired; reclaim and complete the attempt."""
    with make() as db:
        db.execute(text("UPDATE attempts SET claimed_at = now() - interval '1 hour' WHERE id = :i"), {"i": attempt_id})
        db.commit()
        token = idem.reclaim(db, attempt_id=attempt_id, user_id=user, req_hash=H)
        assert token == 2
        result["w2"] = run_learn(db, user_id=user, req=REQ, svc=services(db, attempt_id, token))


@pytest.mark.parametrize("worker1_fails", [False, True])
def test_reclaimed_worker_cannot_overwrite_or_fail_the_winner(sf, worker1_fails):
    make, user = sf
    key = uuid.uuid4()
    with make() as db:
        aid = idem.claim(db, user_id=user, key=key, req_hash=H, course_id="llm", question=REQ.question,
                         answer=REQ.student_answer)
    result: dict = {}
    with make() as db1:
        svc1 = services(db1, aid, 1, on_diagnose=lambda: _takeover(make, user, aid, result),
                        explain_error=LLMError("unavailable") if worker1_fails else None)
        expected = APIError if worker1_fails else LostClaim
        with pytest.raises(expected):
            run_learn(db1, user_id=user, req=REQ, svc=svc1)
    row = _row(make, user, key)
    assert row.status == "completed" and row.attempt_count == 2           # the winner's terminal state
    assert row[3] == str(result["w2"].trace_id)                            # the winner's stored response
    assert _observations(make, user) == 1                                  # exactly one observation
    with make() as db:
        stats = db.execute(text("SELECT count FROM learner_misconception_stats WHERE user_id = :u"),
                           {"u": user}).scalar()
    assert stats == 1                                                      # no double count


def test_single_worker_completes_and_replay_needs_no_work(sf):
    make, user = sf
    key = uuid.uuid4()
    with make() as db:
        aid = idem.claim(db, user_id=user, key=key, req_hash=H, course_id="llm", question=REQ.question,
                         answer=REQ.student_answer)
        out = run_learn(db, user_id=user, req=REQ, svc=services(db, aid, 1))
    assert out.status == "completed" and _row(make, user, key).status == "completed"
    with make() as db:  # a late duplicate fenced write (token 1 again) is refused: already completed
        assert idem.finish(db, attempt_id=aid, user_id=user, token=1, status="failed") is False
        db.rollback()
