# backend/tests/core/test_envelope_prod_config.py
"""M6 (B's dict details lifted safely), M7 (CORS headers on 500, production config checks). D-042."""
from types import SimpleNamespace

import pytest
from fastapi import APIRouter, FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.config import Settings
from app.core.config_check import check_production_config, production_problems
from app.core.cors import add_cors
from app.core.errors import http_error_parts, register_error_handlers
from app.core.request_id import RequestIDMiddleware

SECRET = "SECRET password=hunter2"


def make_app():
    app = FastAPI()
    register_error_handlers(app)
    add_cors(app)
    app.add_middleware(RequestIDMiddleware)
    v1 = APIRouter(prefix="/api/v1")

    @v1.get("/b/{case}")
    def b(case: str):
        details = {
            "ok": ({"code": "llm_unavailable", "message": "The language model is unavailable; nothing was saved"}, 503),
            "conflict": ({"code": "idempotency_conflict", "message": "Key reused", "details": {"bucket": "x", "n": 2}}, 409),
            "wrong_status": ({"code": "not_found", "message": "Nope"}, 503),
            "unknown_code": ({"code": "sql_error", "message": "x"}, 400),
            "unsafe_msg": ({"code": "bad_request", "message": "<script>" + SECRET}, 400),
            "nested": ({"code": "rate_limited", "message": "Slow down", "details": {"sql": {"q": SECRET}, "Bad Key": 1}}, 429),
            "str5xx": (SECRET, 503),
        }
        d, status = details[case]
        raise HTTPException(status_code=status, detail=d)

    @v1.get("/boom")
    def boom():
        raise RuntimeError(SECRET)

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


@pytest.mark.parametrize("case,status,code,message", [
    ("ok", 503, "llm_unavailable", "The language model is unavailable; nothing was saved"),
    ("conflict", 409, "idempotency_conflict", "Key reused"),
    ("wrong_status", 503, "dependency_unavailable", "Dependency unavailable"),
    ("unknown_code", 400, "bad_request", "Bad request"),
    ("unsafe_msg", 400, "bad_request", "Bad request"),
    ("nested", 429, "rate_limited", "Slow down"),
    ("str5xx", 503, "dependency_unavailable", "Dependency unavailable"),
])
def test_b_detail_dicts_are_lifted_only_when_safe(client, case, status, code, message):
    r = client.get(f"/api/v1/b/{case}")
    body = r.json()["error"]
    assert r.status_code == status and body["code"] == code and body["message"] == message
    assert SECRET not in r.text


def test_safe_details_kept_unsafe_dropped(client):
    assert client.get("/api/v1/b/conflict").json()["error"]["details"] == {"bucket": "x", "n": 2}
    assert client.get("/api/v1/b/nested").json()["error"]["details"] == {}


def test_http_error_parts_string_4xx_kept():
    assert http_error_parts(404, "Document not found") == ("not_found", "Document not found", {})


@pytest.mark.parametrize("path,shape", [("/api/v1/boom", "envelope"), ("/legacy/boom", "detail")])
def test_500_carries_cors_and_request_id(client, path, shape):
    r = client.get(path, headers={"Origin": "http://localhost:3000"})
    assert r.status_code == 500 and SECRET not in r.text
    assert r.headers.get("access-control-allow-origin") == "http://localhost:3000"
    assert r.headers.get("x-request-id")
    body = r.json()
    assert (body["error"]["code"] == "internal_error") if shape == "envelope" else (body == {"detail": "Internal server error"})


# ---- production configuration -------------------------------------------------

def settings(**over):
    base = dict(DATABASE_URL="postgresql://u:p@db.example:5432/x", ENVIRONMENT="production",
                SUPABASE_URL="https://abcd1234.supabase.co", ANTHROPIC_API_KEY="k",
                CORS_ALLOWED_ORIGINS="https://studycoach-v0.vercel.app", CORS_ALLOWED_ORIGIN_REGEX=None)
    base.update(over)
    return Settings(_env_file=None, **{k: v for k, v in base.items() if v is not None})


def test_good_production_config_passes():
    s = settings(CORS_ALLOWED_ORIGIN_REGEX=r"^https://studycoach-v0-[a-z0-9]+-nyra-keils-projects\.vercel\.app$")
    assert production_problems(s) == []
    check_production_config(s)


@pytest.mark.parametrize("over,fragment", [
    (dict(SUPABASE_URL=None), "SUPABASE_URL"),
    (dict(SUPABASE_URL="http://abcd.supabase.co"), "SUPABASE_URL"),
    (dict(CORS_ALLOWED_ORIGINS="http://localhost:3000,http://127.0.0.1:3000"), "CORS_ALLOWED_ORIGINS"),
    (dict(CORS_ALLOWED_ORIGINS="*"), "CORS_ALLOWED_ORIGINS"),
    (dict(CORS_ALLOWED_ORIGINS=""), "CORS_ALLOWED_ORIGINS"),
    (dict(CORS_ALLOWED_ORIGIN_REGEX=r"https://.*\.vercel\.app"), "anchored"),
    (dict(CORS_ALLOWED_ORIGIN_REGEX=r"^https://.*\.vercel\.app$"), "foreign"),
    (dict(CORS_ALLOWED_ORIGIN_REGEX=r"^https://(unclosed$"), "valid regular expression"),
    (dict(ANTHROPIC_API_KEY=""), "ANTHROPIC_API_KEY"),
    (dict(DATABASE_URL="postgresql://placeholder:placeholder@127.0.0.1:1/placeholder"), "DATABASE_URL"),
])
def test_bad_production_config_refuses_to_start(over, fragment):
    s = settings(**over)
    with pytest.raises(RuntimeError) as e:
        check_production_config(s)
    assert fragment in str(e.value)
    assert "hunter2" not in str(e.value) and "u:p@" not in str(e.value)  # names, never values


def test_development_is_not_checked():
    check_production_config(settings(ENVIRONMENT="development", SUPABASE_URL=None, CORS_ALLOWED_ORIGINS="*"))
