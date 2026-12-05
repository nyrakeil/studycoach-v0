# backend/tests/core/test_errors_cors.py
"""A-018 error envelope + request IDs; A-013 CORS allowlist."""
import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel
from sqlalchemy.exc import OperationalError

from app.contracts.common import LLMError
from app.core.cors import add_cors
from app.core.errors import APIError, not_found, register_error_handlers
from app.core.request_id import RequestIDMiddleware
from tests.conftest import set_env

SECRET = "SECRET-INTERNAL password=hunter2"


class Body(BaseModel):
    question: str
    n: int


def make_app():
    app = FastAPI()
    register_error_handlers(app)
    add_cors(app)
    app.add_middleware(RequestIDMiddleware)
    v1 = APIRouter(prefix="/api/v1")

    @v1.get("/missing")
    def missing():
        raise not_found("Document")

    @v1.get("/llm/{kind}")
    def llm(kind: str):
        raise LLMError(kind, SECRET)

    @v1.get("/db")
    def db():
        raise OperationalError("SELECT secret", {}, Exception(SECRET))

    @v1.get("/boom")
    def boom():
        raise RuntimeError(SECRET)

    @v1.post("/validate")
    def validate(body: Body):
        return {}

    @v1.get("/conflict")
    def conflict():
        raise APIError(409, "idempotency_conflict", "Idempotency key reused with a different answer")

    v0 = APIRouter(prefix="/legacy")

    @v0.get("/boom")
    def v0boom():
        raise RuntimeError(SECRET)

    app.include_router(v1)
    app.include_router(v0)
    return app


@pytest.fixture
def client():
    return TestClient(make_app(), raise_server_exceptions=False)


def _err(r):
    assert SECRET not in r.text and "Traceback" not in r.text
    body = r.json()["error"]
    assert set(body) == {"code", "message", "request_id", "details"}
    assert body["request_id"] == r.headers["X-Request-ID"]
    return body


@pytest.mark.parametrize("path,status,code", [
    ("/api/v1/missing", 404, "not_found"),
    ("/api/v1/llm/unavailable", 503, "llm_unavailable"),
    ("/api/v1/llm/rate_limited", 429, "rate_limited"),
    ("/api/v1/llm/refusal", 502, "llm_output_invalid"),
    ("/api/v1/llm/truncated", 502, "llm_output_invalid"),
    ("/api/v1/llm/invalid_output", 502, "llm_output_invalid"),
    ("/api/v1/db", 503, "dependency_unavailable"),
    ("/api/v1/boom", 500, "internal_error"),
    ("/api/v1/conflict", 409, "idempotency_conflict"),
    ("/api/v1/no-such-route", 404, "not_found"),
])
def test_envelope(client, path, status, code):
    r = client.get(path)
    assert r.status_code == status
    assert _err(r)["code"] == code


def test_rate_limited_has_retry_after(client):
    assert client.get("/api/v1/llm/rate_limited").headers["Retry-After"]


def test_validation_error_does_not_echo_input(client):
    r = client.post("/api/v1/validate", json={"question": SECRET, "n": "not-a-number"})
    assert r.status_code == 422
    body = _err(r)
    assert body["code"] == "validation_error"
    assert body["details"]["errors"][0]["loc"] == ["body", "n"]


def test_v0_paths_keep_detail_shape(client):
    r = client.get("/legacy/boom")
    assert r.status_code == 500 and r.json() == {"detail": "Internal server error"}


def test_request_id_echo_and_generation(client):
    assert client.get("/api/v1/missing", headers={"X-Request-ID": "abc-123"}).headers["X-Request-ID"] == "abc-123"
    generated = client.get("/api/v1/missing", headers={"X-Request-ID": "bad id <script>"}).headers["X-Request-ID"]
    assert generated != "bad id <script>" and len(generated) == 36


# ---- CORS (A-013) -------------------------------------------------------

def _preflight(client, origin):
    return client.options("/api/v1/missing", headers={
        "Origin": origin, "Access-Control-Request-Method": "GET",
        "Access-Control-Request-Headers": "authorization"})


def test_cors_default_allows_localhost_only(client):
    ok = _preflight(client, "http://localhost:3000")
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:3000"
    assert "access-control-allow-credentials" not in ok.headers
    bad = client.get("/api/v1/missing", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in bad.headers
    assert "access-control-allow-origin" not in _preflight(client, "https://evil.example").headers


def test_cors_configured_origins_and_regex():
    set_env(CORS_ALLOWED_ORIGINS="https://studycoach.example/, https://app.example",
            CORS_ALLOWED_ORIGIN_REGEX=r"https://studycoach-v0-[a-z0-9]+-team\.vercel\.app")
    try:
        c = TestClient(make_app())
        assert _preflight(c, "https://studycoach.example").headers["access-control-allow-origin"] == \
            "https://studycoach.example"
        assert _preflight(c, "https://studycoach-v0-abc123-team.vercel.app").headers.get("access-control-allow-origin")
        assert "access-control-allow-origin" not in _preflight(c, "https://studycoach-v0-x-team.vercel.app.evil.com").headers
        assert "access-control-allow-origin" not in _preflight(c, "http://localhost:3000").headers
    finally:
        set_env(CORS_ALLOWED_ORIGINS=None, CORS_ALLOWED_ORIGIN_REGEX=None)


def test_main_app_cors_is_not_wildcard():
    from main import app
    r = TestClient(app).get("/health", headers={"Origin": "https://evil.example"})
    assert r.headers.get("access-control-allow-origin") not in ("*", "https://evil.example")
    assert r.headers["X-Request-ID"]
