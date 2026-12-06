# backend/tests/intelligence/test_learn_api.py
"""POST /api/v1/learn end to end on a migrated Postgres (A-021): real retrieval (offline hash
embedder over a generated PDF), real taxonomy, memory, mastery, assessment and traces; only the
LLM is faked. Covers replay, conflict, recurrence, assessment -> BKT -> profile, isolation."""
import re
import uuid

import pytest

from app.api.v1 import learn as learn_api
from app.contracts.common import LLMError
from app.llm import client as llm_client
from tests.test_b_api import MIS, User, env, upload  # noqa: F401  (B's API fixture: upload + hash embedder)

WRONG = "Dividing by sqrt(d_k) is just to make attention faster to compute."
UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


@pytest.fixture
def learn_env(env, llm_db, monkeypatch):
    """B's env + learn session override + a fake for A's LLM tasks (diagnosis, explanation)."""
    import main
    client, state, b_llm = env
    main.app.dependency_overrides[learn_api._session] = lambda: llm_db
    calls: list[str] = []
    replies: dict[str, object] = {}

    def fake(*, task, system, blocks, output_model, max_tokens=None, **kw):
        if task not in ("diagnosis", "explanation"):  # B's assessment/grading go through B's fake
            raise AssertionError(f"unexpected task {task}")
        calls.append(task)
        chunks = [b.label.split(":", 1)[1] for b in blocks if b.kind == "course_material"]
        r = replies[task]
        if isinstance(r, Exception):
            raise r
        if task == "diagnosis":
            r = {**r, "evidence_chunk_ids": chunks[:1]}
        else:
            r = {"text": "Scaling keeps the softmax out of saturation [1].",
                 "citations": [{"chunk_id": chunks[0], "quote": None}]}
        return output_model.model_validate(r)

    monkeypatch.setattr(llm_client, "call_structured", fake)
    replies["diagnosis"] = {"verdict": "misconception", "concept_id": "llm.sdpa", "misconception_id": MIS,
                            "confidence": 0.92, "rationale": "Treats scaling as a speed trick."}
    replies["explanation"] = "auto"
    upload(client)
    yield client, state, b_llm, calls, replies


def learn(client, answer=WRONG, key=None, question="Why is QK^T divided by sqrt(d_k)?", course="llm"):
    return client.post("/api/v1/learn", headers={"Idempotency-Key": key or str(uuid.uuid4())},
                       json={"course_id": course, "question": question, "student_answer": answer})


def test_full_flow_recurrence_assessment_mastery_profile_trace(learn_env, llm_db):
    client, state, b_llm, calls, _ = learn_env
    b_llm.append("AUTO_ITEM")
    r1 = learn(client)
    assert r1.status_code == 200, r1.text
    body = r1.json()
    assert body["status"] == "completed" and body["grounding"]["status"] == "grounded"
    assert body["diagnosis"]["status"] == "confirmed" and body["diagnosis"]["misconception_id"] == MIS
    assert body["intervention"]["type"] == "explain_and_check"
    assert body["learner_context"]["misconception_count"] == 1
    assert body["explanation"]["citations"] and body["assessment"]["concept_id"] == "llm.sdpa"
    assert "SECRET" not in r1.text                                 # no expected_answer / rubric
    # The same wrong answer again: recorded recurrence -> different, targeted intervention
    b_llm.append("AUTO_ITEM")
    r2 = learn(client).json()
    assert r2["learner_context"]["misconception_count"] == 2
    assert r2["intervention"]["type"] == "targeted_contrast"
    # Answer the generated assessment -> BKT update (B) -> profile (A) shows real mastery evidence
    b_llm.append({"verdict": "correct", "score": 1.0, "criteria_met": ["x"], "feedback": "Good."})
    sub = client.post(f"/api/v1/assessments/{r2['assessment']['assessment_id']}/submissions",
                      json={"answer": "variance grows with d_k; softmax saturates", "idempotency_key": str(uuid.uuid4())})
    assert sub.status_code == 200 and sub.json()["mastery"]["n_observations"] == 1
    prof = client.get("/api/v1/profile?course_id=llm").json()
    assert next(m for m in prof["misconceptions"] if m["misconception_id"] == MIS)["count"] == 2
    assert any(m["concept_id"] == "llm.sdpa" and m["n_observations"] == 1 for m in prof["mastery"])
    assert len(prof["recent_attempts"]) >= 2
    # The trace is real and owner-only
    tr = client.get(f"/api/v1/traces/{r2['trace_id']}")
    assert tr.status_code == 200
    steps = [s["step"] for s in tr.json()["steps"]]
    assert steps[:3] == ["retrieve", "diagnose", "learner_state"] and "record_observation" in steps
    state["user"] = User()
    assert client.get(f"/api/v1/traces/{r2['trace_id']}").status_code == 404
    assert next((m for m in client.get("/api/v1/profile?course_id=llm").json()["misconceptions"]), None) is None


def test_replay_and_conflict(learn_env):
    client, _, b_llm, calls, _ = learn_env
    b_llm.append("AUTO_ITEM")
    key = str(uuid.uuid4())
    first = learn(client, key=key)
    n_calls = len(calls)
    again = learn(client, key=key)
    assert again.status_code == 200 and again.json() == first.json() and len(calls) == n_calls  # no LLM call
    other = learn(client, key=key, answer="something else entirely")
    assert other.status_code == 409 and other.json()["error"]["code"] == "idempotency_conflict"


def test_key_is_per_user(learn_env):
    client, state, b_llm, _, _ = learn_env
    key = str(uuid.uuid4())
    b_llm.append("AUTO_ITEM")
    mine = learn(client, key=key).json()
    state["user"] = User()
    theirs = learn(client, key=key)  # other user, same key, no material: their own (ungrounded) result
    assert theirs.status_code == 200 and theirs.json()["trace_id"] != mine["trace_id"]
    assert theirs.json()["status"] == "ungrounded"


def test_validation_unknown_course_and_missing_key(learn_env):
    client, *_ = learn_env
    r = client.post("/api/v1/learn", json={"course_id": "llm", "question": "q"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "validation_error"
    assert learn(client, course="nosuchcourse").status_code == 404


def test_llm_failure_stores_no_observation_and_retry_with_same_key_recovers(learn_env, llm_db):
    from sqlalchemy import text
    client, _, b_llm, _, replies = learn_env
    key = str(uuid.uuid4())
    good = replies["diagnosis"]
    replies["diagnosis"] = LLMError("unavailable")
    r = learn(client, key=key)
    assert r.status_code == 503 and r.json()["error"]["code"] == "llm_unavailable"
    assert llm_db.execute(text("SELECT count(*) FROM misconception_observations")).scalar() == 0
    assert llm_db.execute(text("SELECT status FROM attempts WHERE idempotency_key = :k"), {"k": key}).scalar() == "failed"
    replies["diagnosis"] = good
    b_llm.append("AUTO_ITEM")
    ok = learn(client, key=key)  # failed attempts are reclaimed with the same key
    assert ok.status_code == 200 and ok.json()["diagnosis"]["status"] == "confirmed"
    assert llm_db.execute(text("SELECT attempt_count FROM attempts WHERE idempotency_key = :k"), {"k": key}).scalar() == 2


def test_no_material_is_ungrounded_without_llm(learn_env):
    client, state, _, calls, _ = learn_env
    state["user"] = User()  # this user uploaded nothing
    r = learn(client).json()
    assert r["status"] == "ungrounded" and r["intervention"]["type"] == "ungrounded" and calls == []
