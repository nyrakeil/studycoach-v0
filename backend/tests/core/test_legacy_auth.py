# backend/tests/core/test_legacy_auth.py
"""C1 (D-040): every v0 route needs a verified token; identity never comes from the request."""
import uuid
from unittest import mock

import pytest
from fastapi.testclient import TestClient

from app import routes_coach, routes_orchestrate
from app.core.auth import CurrentUser, get_current_user
from app.core.ratelimit import limiter
from app.database import get_db
from main import app
from tests.conftest import set_env

ME = uuid.uuid4()
OTHER = str(uuid.uuid4())

V0_ROUTES = [
    ("get", "/attempts/test", {}),
    ("get", "/attempts/", dict(params={})),
    ("post", "/attempts/", dict(json={"question_text": "q"})),
    ("get", "/me/patterns", dict(params={})),
    ("post", "/coach/diagnose", dict(json={"question_text": "q", "user_answer": "a"})),
    ("post", "/orchestrate/diagnose", dict(json={"question_text": "q", "user_answer": "a"})),
    ("post", "/orchestrate/drill", dict(json={"pattern_key": "x"})),
]


@pytest.fixture
def db():
    session = mock.MagicMock()
    app.dependency_overrides[get_db] = lambda: session
    limiter.reset()
    yield session
    app.dependency_overrides.clear()
    limiter.reset()


def authed():
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(user_id=ME, role="authenticated")
    return TestClient(app, raise_server_exceptions=False)


@pytest.mark.parametrize("method,path,kw", V0_ROUTES)
def test_no_token_is_401_and_touches_nothing(db, method, path, kw):
    set_env(SUPABASE_URL="https://example.supabase.co")
    try:
        r = getattr(TestClient(app, raise_server_exceptions=False), method)(path, **kw)
    finally:
        set_env(SUPABASE_URL=None)
    assert r.status_code == 401 and r.json() == {"detail": "Authentication required"}
    assert r.headers.get("www-authenticate") == "Bearer"
    db.query.assert_not_called(); db.add.assert_not_called()


@pytest.mark.parametrize("method,path,kw", [
    ("get", "/attempts/", dict(params={"user_id": OTHER})),
    ("post", "/attempts/", dict(json={"user_id": OTHER, "question_text": "q"})),
    ("get", "/me/patterns", dict(params={"user_id": OTHER})),
    ("post", "/coach/diagnose", dict(json={"user_id": OTHER, "question_text": "q", "user_answer": "a"})),
    ("post", "/orchestrate/diagnose", dict(json={"user_id": OTHER, "question_text": "q", "user_answer": "a"})),
    ("post", "/orchestrate/drill", dict(json={"user_id": OTHER, "pattern_key": "x"})),
])
def test_other_users_id_is_403_and_touches_nothing(db, method, path, kw):
    r = getattr(authed(), method)(path, **kw)
    assert r.status_code == 403
    db.query.assert_not_called(); db.add.assert_not_called()


def test_identity_comes_from_token_when_user_id_omitted(db):
    with mock.patch.object(routes_orchestrate, "fetch_memory_unit", return_value=None) as f:
        r = authed().post("/orchestrate/drill", json={"pattern_key": "x"})
    assert r.status_code == 404 and f.call_args.kwargs["user_id"] == ME


def test_attempts_list_filters_by_token_user(db):
    authed().get("/attempts/")
    filt = db.query.return_value.filter.call_args.args[0]
    assert str(filt.right.value) == str(ME)


def test_attempts_test_counts_only_own_rows(db):
    db.query.return_value.filter.return_value.count.return_value = 3
    r = authed().get("/attempts/test")
    assert r.json() == {"status": "connected", "attempts_count": 3}
    assert str(db.query.return_value.filter.call_args.args[0].right.value) == str(ME)


@pytest.mark.parametrize("path,body", [
    ("/coach/diagnose", {"question_text": "q", "user_answer": "a"}),
    ("/orchestrate/diagnose", {"question_text": "q", "user_answer": "a"}),
    ("/orchestrate/drill", {"pattern_key": "x"}),
])
def test_llm_routes_are_rate_limited(db, path, body):
    set_env(RATE_LIMIT_LEARN_PER_10MIN="2")
    try:
        c = authed()
        with mock.patch.object(routes_coach, "diagnose_with_claude", side_effect=RuntimeError("x")), \
             mock.patch.object(routes_orchestrate, "orchestrate_diagnose", side_effect=RuntimeError("x")), \
             mock.patch.object(routes_orchestrate, "fetch_memory_unit", return_value=None):
            codes = [c.post(path, json=body).status_code for _ in range(3)]
    finally:
        set_env(RATE_LIMIT_LEARN_PER_10MIN=None)
    assert codes[:2] != [429, 429] and codes[2] == 429


def test_llm_budget_shared_across_v0_routes(db):
    set_env(RATE_LIMIT_LEARN_PER_10MIN="1")
    try:
        c = authed()
        with mock.patch.object(routes_orchestrate, "fetch_memory_unit", return_value=None):
            assert c.post("/orchestrate/drill", json={"pattern_key": "x"}).status_code == 404
            r = c.post("/coach/diagnose", json={"question_text": "q", "user_answer": "a"})
    finally:
        set_env(RATE_LIMIT_LEARN_PER_10MIN=None)
    assert r.status_code == 429 and "retry-after" in r.headers and r.json()["detail"]


def test_demo_route_removed(db):
    assert TestClient(app).get("/demo/user").status_code == 404


def test_only_public_routes_skip_auth():
    """Every route outside this allowlist must depend on get_current_user."""
    public = {"/", "/health", "/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"}
    from fastapi.routing import APIRoute

    def deps(dep):
        for d in dep.dependencies:
            yield d.call
            yield from deps(d)

    unprotected = []
    for r in app.routes:
        if isinstance(r, APIRoute) and r.path not in public:
            calls = set(deps(r.dependant))
            if get_current_user not in calls:
                unprotected.append(r.path)
    assert unprotected == []
