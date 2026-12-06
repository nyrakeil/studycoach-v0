# Owner: B
"""
HTTP helpers shared by B's routers (knowledge/api.py, learning/api.py).

Auth seam (D-031 #11): uses A's `app.core.auth.get_current_user` (A-012) when it exists.
Until then `get_current_user` below is FAIL-CLOSED (always 401), so B's v1 endpoints cannot be
used without authentication by accident; tests override it via app.dependency_overrides.
Identity always comes from the dependency; no request ever carries user_id.

Errors use the v1 envelope codes (API_CONTRACTS §1.1) in `detail`; A's error handler (A, core/
errors.py) can lift them into the top-level envelope without changing B's routes.

Rate limiting: A's `app.core.ratelimit` when it exists; until then a small in-process
per-user sliding window (single Render instance; resets on restart; documented limitation).
"""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from typing import Any, NoReturn
from uuid import UUID

from fastapi import Depends, HTTPException, status

from app.contracts.common import LLMError

try:  # A-012
    from app.core.auth import get_current_user  # type: ignore
except ImportError:  # until A's auth merges: fail closed
    def get_current_user() -> Any:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED,
                            detail={"code": "unauthenticated", "message": "Authentication required"},
                            headers={"WWW-Authenticate": "Bearer"})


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


class SlidingWindowLimiter:
    def __init__(self, limit: int, window_s: float):
        self.limit, self.window_s = limit, window_s
        self._hits: dict[Any, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: Any, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        with self._lock:
            q = self._hits[key]
            while q and now - q[0] >= self.window_s:
                q.popleft()
            if len(q) >= self.limit:
                retry = max(1, int(self.window_s - (now - q[0])) + 1)
                api_error(429, "rate_limited", "Too many requests; try again later", {"Retry-After": str(retry)})
            q.append(now)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


# API_CONTRACTS §1.1: learn and submissions 20 per 10 min, uploads 10 per day
SUBMIT_LIMIT = SlidingWindowLimiter(20, 600)
GENERATE_LIMIT = SlidingWindowLimiter(20, 600)
UPLOAD_LIMIT = SlidingWindowLimiter(10, 86400)


def limited(limiter: SlidingWindowLimiter):
    def dep(user_id: UUID = Depends(current_user_id)) -> UUID:
        limiter.check(user_id)
        return user_id
    return dep
