# Owner: B
"""B-017/B-023/B-025: B's /api/v1 endpoints through FastAPI (needs TEST_DATABASE_URL).
Auth is overridden with a test user (TEAM_WORKSPACE testing seam); the LLM port is faked;
embeddings use the offline hash embedder. Fixture PDFs are generated, never course material."""
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.contracts.common import LLMError
from app.core import ratelimit
from app.core.auth import CurrentUser
from app.database import get_db
from app.db.models_learning import Assessment
from app.knowledge import ingestion, retrieval
from app.knowledge.embeddings import HashEmbedder
from app.learning import http, ports
from eval.synthetic_pdf import make_pdf_from_pages
from tests.conftest import seed_misconception

MIS = "llm.sdpa.scaling_for_efficiency"
SDPA = ("Scaled dot-product attention divides the dot products of queries and keys by the square root of the key "
        "dimension d_k so that the softmax does not saturate. Attention weights come from a softmax over scores. ")
EMB = HashEmbedder()


def User():
    """The shape A's get_current_user returns (verified token -> CurrentUser)."""
    return CurrentUser(user_id=uuid.uuid4(), role="authenticated")


@pytest.fixture
def env(llm_db, b_pending_schema, monkeypatch):
    import main

    seed_misconception(llm_db, MIS)
    state = {"user": User()}
    main.app.dependency_overrides[get_db] = lambda: llm_db
    main.app.dependency_overrides[http.get_current_user] = lambda: state["user"]
    from app import config
    # the offline hash embedder scores lower than bge-small: thresholds for this fixture only
    monkeypatch.setenv("RETRIEVAL_TAU1", "0.05")
    monkeypatch.setenv("RETRIEVAL_TAU2", "0.05")
    config.get_settings.cache_clear()
    monkeypatch.setattr(retrieval, "get_embedder", lambda: EMB)
    def run_now(doc_id, user_id, data, reservation=None):  # the real task's cleanup, inline ingest
        try:
            ingestion.ingest_document(llm_db, document_id=doc_id, user_id=user_id, data=data, embedder=EMB)
        finally:
            data.discard()
            if reservation is not None:
                reservation.release()
    monkeypatch.setattr(ingestion, "run_ingestion_task", run_now)
    ingestion.INGEST_QUEUE.reset()
    ratelimit.limiter.reset()  # A's shared limiter (D-043); B's own was removed at the merge
    llm_replies = []

    def fake_llm(*, task, system, blocks, output_model, max_tokens):
        r = llm_replies.pop(0)
        if isinstance(r, Exception):
            raise r
        if r == "AUTO_ITEM":
            chunk = next(b.label.split(":", 1)[1] for b in blocks if b.kind == "course_material")
            r = {"kind": "short_answer", "question": "Why divide QK^T by sqrt(d_k)?",
                 "expected_answer": "SECRET-EXPECTED", "rubric": ["SECRET-RUBRIC softmax saturation"],
                 "source_chunk_ids": [chunk]}
        return output_model.model_validate(r)

    monkeypatch.setattr(ports, "call_structured", fake_llm)
    monkeypatch.setattr(ports, "record_observation", lambda db, **kw: None)
    with TestClient(main.app) as client:
        yield client, state, llm_replies
    main.app.dependency_overrides.clear()
    monkeypatch.undo()
    config.get_settings.cache_clear()


def pdf():
    return make_pdf_from_pages([SDPA * 8, SDPA * 8, "Course logistics and grading policy. " * 40])


def upload(client, data=None, course="llm", name="lec.pdf"):
    return client.post("/api/v1/documents", data={"course_id": course},
                       files={"file": (name, data if data is not None else pdf(), "application/pdf")})


# ---- auth -------------------------------------------------------------------------------

def test_endpoints_fail_closed_without_auth(llm_db, b_pending_schema):
    import main

    main.app.dependency_overrides[get_db] = lambda: llm_db
    try:
        with TestClient(main.app) as client:
            for method, path in [("get", "/api/v1/documents"), ("get", "/api/v1/courses/llm/concepts"),
                                 ("get", "/api/v1/practice/next?course_id=llm"),
                                 ("get", f"/api/v1/assessments/{uuid.uuid4()}")]:
                r = getattr(client, method)(path)
                assert r.status_code == 401 and r.json()["error"]["code"] == "unauthenticated"
    finally:
        main.app.dependency_overrides.clear()


def test_user_id_is_never_accepted_from_the_request(env):
    client, _, _ = env
    r = client.post("/api/v1/retrieval/search", json={"course_id": "llm", "query": "x", "user_id": str(uuid.uuid4())})
    assert r.status_code == 422


# ---- documents + retrieval ---------------------------------------------------------------

def test_upload_ingest_list_get_search_delete(env):
    client, state, _ = env
    r = upload(client)
    assert r.status_code == 202 and r.json()["status"] == "processing"
    doc_id = r.json()["document_id"]
    got = client.get(f"/api/v1/documents/{doc_id}").json()
    assert got["status"] == "ready" and got["chunk_count"] >= 2 and got["page_count"] == 3
    assert upload(client).status_code == 200  # duplicate -> existing document
    assert [d["document_id"] for d in client.get("/api/v1/documents?course_id=llm").json()] == [doc_id]

    s = client.post("/api/v1/retrieval/search", json={"course_id": "llm", "query": "why divide by sqrt d_k", "k": 3})
    assert s.status_code == 200 and s.json()["chunks"][0]["document_id"] == doc_id
    assert client.post("/api/v1/retrieval/search", json={"course_id": "nope", "query": "x"}).status_code == 404

    state["user"] = User()  # another user sees nothing and gets 404s
    assert client.get("/api/v1/documents").json() == []
    assert client.get(f"/api/v1/documents/{doc_id}").status_code == 404
    assert client.delete(f"/api/v1/documents/{doc_id}").status_code == 404
    assert client.post("/api/v1/retrieval/search", json={"course_id": "llm", "query": "sqrt d_k"}).json()["chunks"] == []


def test_upload_rejections_use_error_codes(env):
    client, _, _ = env
    r = upload(client, data=b"not a pdf at all")
    assert r.status_code == 415 and r.json()["error"]["code"] == "unsupported_media_type"
    assert upload(client, course="nope").status_code == 404


def test_upload_rate_limit(env, monkeypatch):
    client, _, _ = env
    monkeypatch.setenv("RATE_LIMIT_UPLOADS_PER_DAY", "1")
    from app import config
    config.get_settings.cache_clear()
    assert upload(client).status_code == 202
    r = upload(client)
    assert r.status_code == 429 and "Retry-After" in r.headers
    assert r.json()["error"]["code"] == "rate_limited" and r.json()["error"]["details"]["bucket"] == "uploads"


def test_retrieval_unavailable_is_503(env, monkeypatch):
    client, _, _ = env

    def boom():
        from app.knowledge.embeddings import EmbeddingUnavailable
        raise EmbeddingUnavailable("down")
    monkeypatch.setattr(retrieval, "get_embedder", boom)
    r = client.post("/api/v1/retrieval/search", json={"course_id": "llm", "query": "x"})
    assert r.status_code == 503 and r.json()["error"]["code"] == "dependency_unavailable"


# ---- concepts ----------------------------------------------------------------------------

def test_concepts(env):
    client, _, _ = env
    cs = client.get("/api/v1/courses/llm/concepts").json()
    assert len(cs) == 23 and cs[0]["prerequisite_ids"] == []
    d = client.get("/api/v1/concepts/llm.sdpa").json()
    assert {p["concept_id"] for p in d["prerequisites"]} == {"llm.attention", "llm.probability_softmax"}
    assert any(m["misconception_id"] == MIS for m in d["misconceptions"])
    assert client.get("/api/v1/concepts/llm.nope").status_code == 404
    assert client.get("/api/v1/courses/nope/concepts").status_code == 404


# ---- practice + assessments --------------------------------------------------------------

def test_practice_without_material_returns_no_item_and_no_llm_call(env):
    client, _, llm = env
    r = client.get("/api/v1/practice/next?course_id=llm").json()
    assert r["assessment"] is None and "upload course material" in r["recommendation"]["reason"]
    assert client.get("/api/v1/practice/next?course_id=nope").status_code == 404


def test_practice_generate_get_submit_replay_conflict(env, monkeypatch):
    client, state, llm = env
    upload(client)
    from app.learning import practice
    from app.learning.practice import Target
    monkeypatch.setattr(practice, "choose_target",
                        lambda db, **kw: Target("practice_more", "llm.sdpa", None, "test target"))
    llm.append("AUTO_ITEM")
    r = client.get("/api/v1/practice/next?course_id=llm")
    assert r.status_code == 200 and "SECRET" not in r.text  # no expected_answer / rubric before grading
    item = r.json()["assessment"]
    assert item["concept_id"] == "llm.sdpa" and item["source_refs"]
    again = client.get("/api/v1/practice/next?course_id=llm").json()  # resumes the open item: no LLM call
    assert again["assessment"]["assessment_id"] == item["assessment_id"] and llm == []
    got = client.get(f"/api/v1/assessments/{item['assessment_id']}")
    assert got.status_code == 200 and "SECRET" not in got.text

    key = str(uuid.uuid4())
    llm.append({"verdict": "correct", "score": 1.0, "criteria_met": ["SECRET-RUBRIC softmax saturation"],
                "feedback": "Good."})
    url = f"/api/v1/assessments/{item['assessment_id']}/submissions"
    first = client.post(url, json={"answer": "it keeps softmax from saturating", "idempotency_key": key})
    assert first.status_code == 200 and first.json()["mastery"]["n_observations"] == 1
    replay = client.post(url, json={"answer": "it keeps softmax from saturating", "idempotency_key": key})
    assert replay.json() == first.json()
    conflict = client.post(url, json={"answer": "something else", "idempotency_key": key})
    assert conflict.status_code == 409 and conflict.json()["error"]["code"] == "idempotency_conflict"

    state["user"] = User()
    assert client.get(f"/api/v1/assessments/{item['assessment_id']}").status_code == 404
    assert client.post(url, json={"answer": "x", "idempotency_key": str(uuid.uuid4())}).status_code == 404


@pytest.mark.parametrize("kind,status,code", [("unavailable", 503, "llm_unavailable"),
                                              ("invalid_output", 502, "llm_output_invalid"),
                                              ("rate_limited", 429, "rate_limited")])
def test_llm_failures_map_to_errors_and_store_nothing(env, llm_db, monkeypatch, kind, status, code):
    client, state, llm = env
    upload(client)
    from app.learning import practice
    from app.learning.practice import Target
    monkeypatch.setattr(practice, "choose_target",
                        lambda db, **kw: Target("practice_more", "llm.sdpa", None, "t"))
    llm.append(LLMError(kind))
    r = client.get("/api/v1/practice/next?course_id=llm")
    assert r.status_code == status and r.json()["error"]["code"] == code
    assert llm_db.query(Assessment).filter_by(user_id=state["user"].user_id).count() == 0

    llm.append("AUTO_ITEM")
    item = client.get("/api/v1/practice/next?course_id=llm").json()["assessment"]
    llm.append(LLMError(kind))
    url = f"/api/v1/assessments/{item['assessment_id']}/submissions"
    r = client.post(url, json={"answer": "x", "idempotency_key": str(uuid.uuid4())})
    assert r.status_code == status
    assert client.get(f"/api/v1/assessments/{item['assessment_id']}").json()["status"] == "open"


def test_submission_validation(env):
    client, _, _ = env
    url = f"/api/v1/assessments/{uuid.uuid4()}/submissions"
    assert client.post(url, json={"answer": "", "idempotency_key": str(uuid.uuid4())}).status_code == 422
    assert client.post(url, json={"answer": "x" * 4001, "idempotency_key": str(uuid.uuid4())}).status_code == 422
    assert client.post(url, json={"answer": "x", "idempotency_key": "nope"}).status_code == 422


# ---- ingestion queue cap + spooling (D-038 amendment) --------------------------------------

def test_upload_429_when_ingestion_queue_is_full_and_no_row_is_created(env, llm_db):
    client, state, _ = env
    held = [ingestion.INGEST_QUEUE.reserve() for _ in range(3)]  # 1 running + 2 waiting
    try:
        r = upload(client)
        assert r.status_code == 429 and r.headers["Retry-After"] == "120"
        assert r.json()["error"]["code"] == "rate_limited"
        assert client.get("/api/v1/documents").json() == []
    finally:
        for h in held:
            h.release()
    assert upload(client).status_code == 202


def test_upload_frees_its_queue_place_on_rejection_duplicate_and_success(env):
    client, _, _ = env
    assert upload(client, data=b"not a pdf").status_code == 415
    assert upload(client).status_code == 202
    assert upload(client).status_code == 200  # duplicate: nothing queued
    assert len(ingestion.INGEST_QUEUE) == 0


def test_upload_503_and_failed_document_when_spooling_fails(env, monkeypatch):
    client, _, _ = env

    def no_disk(data):
        raise OSError("disk full")
    monkeypatch.setattr(ingestion.PdfPayload, "spool", staticmethod(no_disk))
    r = upload(client)
    assert r.status_code == 503 and r.json()["error"]["code"] == "dependency_unavailable"
    docs = client.get("/api/v1/documents").json()
    assert [(d["status"], d["error_code"]) for d in docs] == [("failed", "storage_failed")]
    assert len(ingestion.INGEST_QUEUE) == 0
