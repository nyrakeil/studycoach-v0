# Owner: B
"""
HTTP helpers shared by B's routers (knowledge/api.py, learning/api.py).

Auth: A's `app.core.auth.get_current_user` (A-012, D-041) is the one implementation; the interim
fail-closed fallback was removed at the merge (INTEGRATION_PLAN §3). Tests override it via
app.dependency_overrides. Identity always comes from the verified token; no request carries user_id.

Errors use the v1 envelope codes (API_CONTRACTS §1.1) in `detail`; A's error handler (A, core/
errors.py) can lift them into the top-level envelope without changing B's routes.

Rate limiting: B's routes use A's `app.core.ratelimit.rate_limited_user_id(bucket)` directly
(buckets "uploads", "submissions", "practice"; D-043). B's interim limiter was deleted at the merge.
"""
from __future__ import annotations

from typing import Any, NoReturn
from uuid import UUID

from fastapi import Depends, HTTPException

from app.contracts.common import LLMError

from app.core.auth import get_current_user  # noqa: F401  (re-exported: B's routes and test overrides)


def _user_id_of(user: Any) -> UUID:
    for attr in ("user_id", "id", "sub"):
        v = user.get(attr) if isinstance(user, dict) else getattr(user, attr, None)
        if v:
            return v if isinstance(v, UUID) else UUID(str(v))
    raise HTTPException(status_code=401, detail={"code": "unauthenticated", "message": "Authentication required"})


def current_user_id(user: Any = Depends(get_current_user)) -> UUID:
    return _user_id_of(user)


def api_error(status_code: int, code: str, message: str, headers: dict | None = None) -> NoReturn:
    raise HTTPException(status_code=status_code, detail={"code": code, "message": message}, headers=headers)


def not_found(what: str = "Resource") -> NoReturn:
    api_error(404, "not_found", f"{what} not found")


def raise_llm_error(e: LLMError) -> NoReturn:
    if e.kind == "rate_limited":
        api_error(429, "rate_limited", "The language model is busy; try again shortly", {"Retry-After": "30"})
    if e.kind == "unavailable":
        api_error(503, "llm_unavailable", "The language model is unavailable; nothing was saved")
    api_error(502, "llm_output_invalid", "The language model returned an unusable answer; nothing was saved")


def dependency_unavailable(what: str) -> NoReturn:
    api_error(503, "dependency_unavailable", f"{what} is unavailable; try again later")
