# backend/tests/intelligence/test_traces_api.py
"""A-022: trace API (auth, ownership 404) and step sanitising, without a DB."""
import uuid
from datetime import datetime, timezone
from unittest import mock

from fastapi.testclient import TestClient

from app.api.v1 import traces as traces_api
from app.contracts.trace import TraceDetail
from app.core.auth import CurrentUser, get_current_user
from app.database import get_db
from app.intelligence import traces
from main import app

USER = uuid.uuid4()


def client():
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(user_id=USER, role="authenticated")
    app.dependency_overrides[get_db] = lambda: mock.MagicMock()
    return TestClient(app, raise_server_exceptions=False)


def teardown_function():
    app.dependency_overrides.clear()


def test_other_users_trace_is_404():
    with mock.patch.object(traces_api.traces, "get_trace", return_value=None) as get:
        r = client().get(f"/api/v1/traces/{uuid.uuid4()}")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
    assert get.call_args.kwargs["user_id"] == USER  # identity from the token only


def test_own_trace_and_list():
    tid = uuid.uuid4()
    detail = TraceDetail(trace_id=tid, workflow="learn", status="completed", steps=[])
    with mock.patch.object(traces_api.traces, "get_trace", return_value=detail), \
         mock.patch.object(traces_api.traces, "list_traces", return_value=[]) as lst:
        c = client()
        assert c.get(f"/api/v1/traces/{tid}").json()["trace_id"] == str(tid)
        assert c.get("/api/v1/traces?limit=5").json() == []
    assert lst.call_args.kwargs == {"user_id": USER, "limit": 5}


def test_requires_auth():
    app.dependency_overrides.clear()
    r = TestClient(app, raise_server_exceptions=False).get("/api/v1/traces")
    assert r.status_code in (401, 503)


def test_sanitize_limits_text():
    out = traces.sanitize({"answer": "s" * 1000, "ids": list(range(50)), "nested": {"a": {"b": {"c": 1}}},
                           "when": datetime.now(timezone.utc), "obj": object()})
    assert len(out["answer"]) == traces.MAX_STR + 1
    assert len(out["ids"]) == traces.MAX_ITEMS
    assert out["nested"] == {"a": "<omitted>"}  # two levels of nesting max
    assert isinstance(out["when"], str) and out["obj"] == "object"
