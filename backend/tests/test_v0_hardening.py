# backend/tests/test_v0_hardening.py
"""
A-002 (no persistence of fallback diagnoses) and A-003 (error handling,
no sensitive error text in responses) for the v0 routes. Offline: the
Anthropic HTTP layer is mocked (conftest.mock_api) and the DB is a MagicMock.
"""
import json
import uuid
from unittest import mock

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import OperationalError

from app import routes_coach, routes_orchestrate
from app.core.auth import CurrentUser, get_current_user
from app.core.ratelimit import limiter
from app.database import get_db
from app.models import MemoryUnit
from app.services import drill_service, memory_service, orchestrator_service
from main import app
from tests.conftest import set_env

USER = "00000000-0000-0000-0000-000000000001"
SECRET = "SECRET-INTERNAL-DETAIL password=hunter2"
GOOD_DIAG = {
    "mistake_type": "algebra_error",
    "root_cause": "sign flip",
    "corrected_reasoning": "x=13",
    "one_example": "x-3=10 -> 13",
    "memory_unit": {"pattern_key": "k", "summary": "s", "metadata": {}},
}


@pytest.fixture
def db():
    session = mock.MagicMock()
    app.dependency_overrides[get_db] = lambda: session
    yield session
    app.dependency_overrides.clear()


@pytest.fixture
def client():
    # v0 routes require a verified token since C1 (D-040); tests authenticate as USER.
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(user_id=uuid.UUID(USER), role="authenticated")
    limiter.reset()
    # raise_server_exceptions=False: exercise the real 500 handler instead of re-raising.
    yield TestClient(app, raise_server_exceptions=False)
    app.dependency_overrides.pop(get_current_user, None)
    limiter.reset()


def _assert_no_leak(r):
    assert SECRET not in r.text
    assert "Traceback" not in r.text


# ---- A-002: fallback diagnoses are never persisted -------------------------

FALLBACK_CASES = [
    ("refusal", dict(text="", stop_reason="refusal")),
    ("max_tokens", dict(text='{"mistake_type": "x"', stop_reason="max_tokens")),
    ("empty_response", dict(text="   ")),
    ("invalid_json", dict(text="not json")),
    ("invalid_schema", dict(text='{"mistake_type": "x"}')),
    ("invalid_schema", dict(text=json.dumps({**GOOD_DIAG, "root_cause": 42}))),
]


def _run_orchestrate(db, include_drill=True):
    with mock.patch.object(orchestrator_service, "get_recent_memories", return_value=[]), \
         mock.patch.object(orchestrator_service, "upsert_memory_unit") as upsert, \
         mock.patch.object(orchestrator_service, "build_drill_from_pattern") as drill:
        res, attempt, row = orchestrator_service.orchestrate_diagnose(
            db, user_id=uuid.uuid4(), question_text="q", user_answer="a", correct_answer="c",
            language_pref="english", lite_mode=False, include_drill=include_drill)
    return res, attempt, row, upsert, drill


@pytest.mark.parametrize("reason,kw", FALLBACK_CASES)
def test_orchestrate_fallback_persists_nothing(mock_api, reason, kw):
    db = mock.MagicMock()
    mock_api.respond(**kw)
    res, attempt, row, upsert, drill = _run_orchestrate(db)
    assert res["llm_fallback"] is True and res["fallback_reason"] == reason
    assert attempt is None and row is None
    assert res["attempt_id"] is None and res["memory_unit_id"] is None
    assert res["pattern_frequency"] == 0 and res["drill"] is None
    db.add.assert_not_called()
    db.commit.assert_not_called()
    upsert.assert_not_called()
    drill.assert_not_called()
    # Only the diagnosis call reached the API: no tutor call on top of a fallback.
    assert len(mock_api.requests) == 1
    assert any(s["step"] == "persistence_skipped" for s in res["audit"])


def test_orchestrate_network_error_persists_nothing(mock_api):
    db = mock.MagicMock()
    mock_api.raise_exc = httpx.ConnectError("offline")
    res, attempt, _, upsert, _ = _run_orchestrate(db)
    assert res["llm_fallback"] is True and res["fallback_reason"].startswith("llm_error:")
    assert attempt is None
    db.add.assert_not_called()
    upsert.assert_not_called()


def test_orchestrate_no_key_persists_nothing(mock_api):
    set_env(ANTHROPIC_API_KEY="")
    db = mock.MagicMock()
    res, attempt, _, upsert, _ = _run_orchestrate(db)
    assert res["fallback_reason"] == "api_key_missing" and attempt is None
    db.add.assert_not_called()
    upsert.assert_not_called()
    assert mock_api.requests == []


def test_orchestrate_success_still_persists(mock_api):
    db = mock.MagicMock()
    mock_api.respond(text=json.dumps({**GOOD_DIAG, "minimal_fix": "f", "checklist": ["c"]}))
    with mock.patch.object(orchestrator_service, "get_recent_memories", return_value=[]), \
         mock.patch.object(orchestrator_service, "upsert_memory_unit",
                           return_value=mock.MagicMock(frequency=2, id="mu-1")) as upsert:
        res, attempt, _ = orchestrator_service.orchestrate_diagnose(
            db, user_id=uuid.uuid4(), question_text="q", user_answer="a", correct_answer="c",
            language_pref="english", lite_mode=False, include_drill=False)
    assert res["llm_fallback"] is False and attempt is not None
    db.add.assert_called_once()
    upsert.assert_called_once()
    assert res["pattern_frequency"] == 2 and res["memory_unit_id"] == "mu-1"


def test_orchestrate_route_fallback_response(mock_api, db, client):
    mock_api.respond(text="", stop_reason="refusal")
    with mock.patch.object(orchestrator_service, "get_recent_memories", return_value=[]):
        r = client.post("/orchestrate/diagnose", json={
            "user_id": USER, "question_text": "q", "user_answer": "a", "correct_answer": "c"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["llm_fallback"] is True and body["fallback_reason"] == "refusal"
    assert body["attempt_id"] is None and body["memory_unit_id"] is None
    assert body["pattern_callout"] is None and body["drill"] is None
    db.add.assert_not_called()


# ---- A-003: error handling without leaks ----------------------------------

def test_orchestrate_route_db_error_is_generic_503(mock_api, db, client):
    err = OperationalError("SELECT ...", {}, Exception(SECRET))
    with mock.patch.object(orchestrator_service, "get_recent_memories", side_effect=err):
        r = client.post("/orchestrate/diagnose", json={"user_id": USER, "question_text": "q", "user_answer": "a"})
    assert r.status_code == 503 and r.json() == {"detail": "Database unavailable"}
    _assert_no_leak(r)


def test_orchestrate_route_unexpected_error_is_generic_500(mock_api, db, client):
    with mock.patch.object(routes_orchestrate, "orchestrate_diagnose", side_effect=RuntimeError(SECRET)):
        r = client.post("/orchestrate/diagnose", json={"user_id": USER, "question_text": "q", "user_answer": "a"})
    assert r.status_code == 500 and r.json() == {"detail": "Internal server error"}
    _assert_no_leak(r)


def _coach(client, mock_api, **respond_kw):
    with mock.patch.object(routes_coach, "get_recent_memories", return_value=[]), \
         mock.patch.object(routes_coach, "upsert_memory_unit",
                           return_value=mock.MagicMock(frequency=1, id=uuid.uuid4())) as upsert:
        if respond_kw:
            mock_api.respond(**respond_kw)
        r = client.post("/coach/diagnose", json={"user_id": USER, "question_text": "q", "user_answer": "a"})
    return r, upsert


def test_coach_no_key_503_no_write(mock_api, db, client):
    set_env(ANTHROPIC_API_KEY="")
    r, upsert = _coach(client, mock_api)
    assert r.status_code == 503 and r.json()["detail"] == "LLM unavailable: api_key_missing"
    db.add.assert_not_called()
    upsert.assert_not_called()


def test_coach_network_error_503_no_leak(mock_api, db, client):
    mock_api.raise_exc = httpx.ConnectError(SECRET)
    r, upsert = _coach(client, mock_api)
    assert r.status_code == 503 and r.json()["detail"] == "LLM unavailable"
    _assert_no_leak(r)
    db.add.assert_not_called()
    upsert.assert_not_called()


@pytest.mark.parametrize("payload", [
    {"mistake_type": "x"},
    {**GOOD_DIAG, "corrected_reasoning": ["not", "a", "string"]},
    {**GOOD_DIAG, "memory_unit": "nope"},
])
def test_coach_invalid_schema_502_no_write(mock_api, db, client, payload):
    r, upsert = _coach(client, mock_api, text=json.dumps(payload))
    assert r.status_code == 502 and r.json()["detail"] == "LLM response unusable: invalid_schema"
    db.add.assert_not_called()
    upsert.assert_not_called()


def test_coach_invalid_json_does_not_leak_model_text(mock_api, db, client):
    r, _ = _coach(client, mock_api, text=f"no json here {SECRET}")
    assert r.status_code == 502 and r.json()["detail"] == "LLM response unusable: invalid_json"
    _assert_no_leak(r)


def test_coach_success_persists(mock_api, db, client):
    r, upsert = _coach(client, mock_api, text=json.dumps(GOOD_DIAG))
    assert r.status_code == 200, r.text
    db.add.assert_called_once()
    upsert.assert_called_once()


def test_tutor_and_drill_survive_network_errors(mock_api):
    mock_api.raise_exc = httpx.ConnectError("offline")
    t = orchestrator_service.tutor_agent(question_text="q", corrected_reasoning="r", mistake_type="m",
                                         language_pref=None, lite_mode=False, exam_context="none")
    assert t == orchestrator_service.TUTOR_FALLBACK
    d = drill_service.build_drill_from_pattern(pattern_key="algebra_error", pattern_summary="s")
    assert d["drill"]["q1"]["expected_answer"] == "B"


def test_tutor_wrong_types_fall_back(mock_api):
    mock_api.respond(text=json.dumps({"minimal_fix": 5, "checklist": "x"}))
    t = orchestrator_service.tutor_agent(question_text="q", corrected_reasoning="r", mistake_type="m",
                                         language_pref=None, lite_mode=False, exam_context="none")
    assert t == orchestrator_service.TUTOR_FALLBACK


def test_drill_route_not_found_404(db, client):
    with mock.patch.object(routes_orchestrate, "fetch_memory_unit", return_value=None):
        r = client.post("/orchestrate/drill", json={"user_id": USER, "pattern_key": "x"})
    assert r.status_code == 404


def test_drill_route_db_error_503(db, client):
    err = OperationalError("SELECT ...", {}, Exception(SECRET))
    with mock.patch.object(routes_orchestrate, "fetch_memory_unit", side_effect=err):
        r = client.post("/orchestrate/drill", json={"user_id": USER, "pattern_key": "x"})
    assert r.status_code == 503
    _assert_no_leak(r)


def test_drill_route_network_error_returns_fallback_drill(mock_api, db, client):
    mock_api.raise_exc = httpx.ConnectError("offline")
    row = mock.MagicMock(pattern_key="algebra_error", summary="s")
    with mock.patch.object(routes_orchestrate, "fetch_memory_unit", return_value=row):
        r = client.post("/orchestrate/drill", json={"user_id": USER, "pattern_key": "algebra_error"})
    assert r.status_code == 200 and r.json()["drill"]["q1"]["expected_answer"] == "B"


@pytest.mark.parametrize("method,path,kw", [
    ("get", "/attempts/", dict(params={"user_id": "not-a-uuid"})),
    ("post", "/attempts/", dict(json={"user_id": "not-a-uuid", "question_text": "q"})),
    ("get", "/me/patterns", dict(params={"user_id": "not-a-uuid"})),
    ("post", "/orchestrate/diagnose", dict(json={"user_id": "nope", "question_text": "q", "user_answer": "a"})),
    ("post", "/orchestrate/drill", dict(json={"user_id": "nope"})),
    ("post", "/coach/diagnose", dict(json={"user_id": "nope", "question_text": "q", "user_answer": "a"})),
])
def test_bad_uuid_is_400(db, client, method, path, kw):
    r = getattr(client, method)(path, **kw)
    assert r.status_code == 400 and r.json()["detail"] == "user_id must be a valid UUID"
    db.add.assert_not_called()


@pytest.mark.parametrize("path", ["/attempts/", "/me/patterns"])
@pytest.mark.parametrize("limit", [0, 101, -1])
def test_limit_bounds_422(db, client, path, limit):
    r = client.get(path, params={"user_id": USER, "limit": limit})
    assert r.status_code == 422


def test_attempts_test_db_error_is_generic(db, client):
    db.query.side_effect = OperationalError("SELECT count(*)", {}, Exception(SECRET))
    r = client.get("/attempts/test")
    assert r.status_code == 503 and r.json() == {"detail": "Database unavailable"}
    _assert_no_leak(r)


# ---- read-side filter for pre-A-002 fallback rows -------------------------

def test_exclude_fallback_rows_sql():
    from sqlalchemy.orm import Query
    q = memory_service.exclude_fallback_rows(Query(MemoryUnit))
    sql = str(q.statement.compile(dialect=postgresql.dialect()))
    assert "pattern_key NOT IN" in sql
    assert "metadata_json @>" in sql and "metadata_json IS NULL" in sql


def test_fallback_keys_cover_all_known_fallback_writers():
    from app.services.patterns import derive_pattern_key
    for mt in ("fallback_mode", "fallback_mode_no_ca"):
        assert derive_pattern_key(mt) in memory_service.FALLBACK_PATTERN_KEYS
