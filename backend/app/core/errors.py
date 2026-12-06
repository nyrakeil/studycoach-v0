# Owner: A
"""
Error handling (A-018, API_CONTRACTS §1.1).

/api/v1 responses use the envelope
    {"error": {"code", "message", "request_id", "details"}}
v0 routes keep FastAPI's {"detail": ...} shape (D-021) until the cutover.
No response ever contains exception text, SQL, stack traces or model output.
"""
from __future__ import annotations

import logging
import re
from typing import Any, Optional

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.requests import Request as StarletteRequest

from app.contracts.common import LLMError
from app.core.request_id import HEADER, request_id_from

logger = logging.getLogger("studycoach.errors")

V1_PREFIX = "/api/v1"

_STATUS_CODES = {
    400: "bad_request", 401: "unauthenticated", 403: "forbidden", 404: "not_found",
    405: "method_not_allowed", 409: "idempotency_conflict", 413: "payload_too_large",
    415: "unsupported_media_type", 422: "validation_error", 429: "rate_limited",
    500: "internal_error", 502: "llm_output_invalid", 503: "dependency_unavailable",
}

# Codes a route may put in HTTPException(detail={"code", "message"}) (B's interim shape, D-028(B)).
# A code is kept only if it is a contract code for that HTTP status (API_CONTRACTS §1.1).
_CODES_BY_STATUS: dict[int, set[str]] = {
    400: {"bad_request"}, 401: {"unauthenticated"}, 403: {"forbidden"}, 404: {"not_found"},
    409: {"idempotency_conflict", "request_in_progress"}, 413: {"payload_too_large"},
    415: {"unsupported_media_type"}, 422: {"validation_error"}, 429: {"rate_limited"},
    502: {"llm_output_invalid"}, 503: {"llm_unavailable", "dependency_unavailable"},
}
# Safe user-facing text: printable, no markup/braces, bounded. Anything else is replaced.
_SAFE_MESSAGE = re.compile(r"^[^\x00-\x1f<>{}\\]{1,300}$")
_SAFE_DETAIL_KEY = re.compile(r"^[a-z_]{1,40}$")

_LLM_ERRORS = {
    "unavailable": (503, "llm_unavailable", "The language model is unavailable. Please retry."),
    "rate_limited": (429, "rate_limited", "The language model is busy. Please retry shortly."),
    "refusal": (502, "llm_output_invalid", "The language model declined to answer this request."),
    "truncated": (502, "llm_output_invalid", "The language model returned an incomplete answer."),
    "invalid_output": (502, "llm_output_invalid", "The language model returned an invalid answer."),
}


class APIError(Exception):
    """Raise from v1 code for an enveloped error. `message` must be safe to show users."""

    def __init__(self, status: int, code: str, message: str, *, details: Optional[dict] = None,
                 headers: Optional[dict[str, str]] = None):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message
        self.details = details or {}
        self.headers = headers or {}


def not_found(what: str = "Resource") -> APIError:
    """Missing OR owned by another user: identical response (no existence oracle)."""
    return APIError(404, "not_found", f"{what} not found")


def unauthenticated(message: str = "Authentication required") -> APIError:
    return APIError(401, "unauthenticated", message, headers={"WWW-Authenticate": "Bearer"})


def llm_api_error(exc: LLMError, *, details: Optional[dict] = None) -> APIError:
    """Enveloped error for an LLM failure inside a v1 workflow (keeps e.g. trace_id in details)."""
    status, code, message = _LLM_ERRORS.get(exc.kind, _LLM_ERRORS["unavailable"])
    headers = {"Retry-After": "30"} if status == 429 else None
    return APIError(status, code, message, details={"kind": exc.kind, **(details or {})}, headers=headers)


def _safe_details(raw: Any) -> dict:
    """Only flat, short, scalar details survive (e.g. {"bucket": "learn", "limit": 20})."""
    if not isinstance(raw, dict):
        return {}
    out: dict[str, Any] = {}
    for k, v in list(raw.items())[:10]:
        if isinstance(k, str) and _SAFE_DETAIL_KEY.match(k) and (
                isinstance(v, (bool, int, float)) or v is None
                or (isinstance(v, str) and _SAFE_MESSAGE.match(v) and len(v) <= 120)):
            out[k] = v
    return out


def http_error_parts(status: int, detail: Any) -> tuple[str, str, dict]:
    """(code, message, details) for an HTTPException on a v1 path (M6, D-042).

    - detail={"code", "message"[, "details"]}: kept when the code is a contract code for this
      status and the message is safe text; otherwise the status default is used.
    - detail="text": kept for 4xx only (5xx text could carry internals).
    """
    default_code = _STATUS_CODES.get(status, "error")
    default_msg = default_code.replace("_", " ").capitalize()
    if isinstance(detail, dict):
        code, msg = detail.get("code"), detail.get("message")
        if code in _CODES_BY_STATUS.get(status, set()) and isinstance(msg, str) and _SAFE_MESSAGE.match(msg):
            return code, msg, _safe_details(detail.get("details"))
        return default_code, default_msg, {}
    if isinstance(detail, str) and status < 500 and _SAFE_MESSAGE.match(detail):
        return default_code, detail, {}
    return default_code, default_msg, {}


def _is_v1(request: Request) -> bool:
    return request.url.path.startswith(V1_PREFIX)


def envelope(request: Request, status: int, code: str, message: str, *,
             details: Optional[dict] = None, headers: Optional[dict[str, str]] = None) -> JSONResponse:
    rid = request_id_from(request)
    hdrs = dict(headers or {})
    if rid:
        hdrs[HEADER] = rid  # also set here: the 500 handler runs outside the middleware
    return JSONResponse(status_code=status, headers=hdrs, content={
        "error": {"code": code, "message": message, "request_id": rid or None, "details": details or {}},
    })


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(APIError)
    async def _api_error(request: Request, exc: APIError):
        if not _is_v1(request):  # v0 routes keep {"detail"} (D-021), e.g. 401/429 from auth and rate limits
            return JSONResponse(status_code=exc.status, content={"detail": exc.message}, headers=exc.headers or None)
        return envelope(request, exc.status, exc.code, exc.message, details=exc.details, headers=exc.headers)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request, exc: StarletteHTTPException):
        if not _is_v1(request):
            return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail},
                                headers=getattr(exc, "headers", None))
        code, message, details = http_error_parts(exc.status_code, exc.detail)
        return envelope(request, exc.status_code, code, message, details=details,
                        headers=getattr(exc, "headers", None))

    @app.exception_handler(RequestValidationError)
    async def _validation_error(request: Request, exc: RequestValidationError):
        # loc/msg/type only: never echo the submitted values back.
        errors = [{"loc": list(e.get("loc", ())), "msg": e.get("msg", ""), "type": e.get("type", "")}
                  for e in exc.errors()]
        if not _is_v1(request):
            return JSONResponse(status_code=422, content={"detail": errors})
        return envelope(request, 422, "validation_error", "Request validation failed", details={"errors": errors})

    @app.exception_handler(LLMError)
    async def _llm_error(request: Request, exc: LLMError):
        status, code, message = _LLM_ERRORS.get(exc.kind, _LLM_ERRORS["unavailable"])
        logger.warning("LLMError kind=%s on %s %s", exc.kind, request.method, request.url.path)
        if not _is_v1(request):
            return JSONResponse(status_code=status, content={"detail": message})
        headers = {"Retry-After": "30"} if status == 429 else None
        return envelope(request, status, code, message, details={"kind": exc.kind}, headers=headers)

    @app.exception_handler(SQLAlchemyError)
    async def _db_error(request: Request, exc: SQLAlchemyError):
        logger.error("database error on %s %s: %s", request.method, request.url.path, type(exc).__name__)
        if not _is_v1(request):
            return JSONResponse(status_code=503, content={"detail": "Database unavailable"})
        return envelope(request, 503, "dependency_unavailable", "Database unavailable. Please retry.")

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception):
        return internal_error_response(request)

    # Innermost user middleware (added before CORS): unexpected exceptions become a 500
    # *inside* CORSMiddleware, so the browser sees the real 500 with CORS headers (M7, D-042).
    app.add_middleware(CatchAllMiddleware)


def internal_error_response(request: Request) -> JSONResponse:
    logger.exception("unhandled error on %s %s", request.method, request.url.path)
    if not _is_v1(request):
        return JSONResponse(status_code=500, content={"detail": "Internal server error"})
    return envelope(request, 500, "internal_error", "Internal server error")


class CatchAllMiddleware:
    """Pure ASGI. Converts an exception into the 500 response if nothing was sent yet."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        started = False

        async def tracking_send(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, receive, tracking_send)
        except Exception:
            if started:
                raise
            response = internal_error_response(StarletteRequest(scope))
            await response(scope, receive, send)
