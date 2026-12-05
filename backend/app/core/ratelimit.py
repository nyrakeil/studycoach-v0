# Owner: A
"""
Per-user sliding-window rate limits for LLM-heavy endpoints (A-019, D-018).

In-process memory is correct only because Render runs ONE instance (D-024).
Limits reset when the process restarts or the free instance spins down; that is
acceptable for the assignment. Move to Postgres/Redis if the service scales out.

Usage (identity always from the verified token, never the request body):

    @router.post("/learn")
    def learn(..., user: CurrentUser = Depends(rate_limited("learn"))): ...
"""
from __future__ import annotations

import math
import threading
import time
from collections import deque
from typing import Callable, Literal

from fastapi import Depends

from app.config import get_settings
from app.core.auth import CurrentUser, get_current_user
from app.core.errors import APIError

Bucket = Literal["learn", "submissions", "uploads"]


def bucket_limits() -> dict[str, tuple[int, float]]:
    s = get_settings()
    return {
        "learn": (s.rate_limit_learn_per_10min, 600.0),
        "submissions": (s.rate_limit_submissions_per_10min, 600.0),
        "uploads": (s.rate_limit_uploads_per_day, 86400.0),
    }


class SlidingWindowLimiter:
    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._events: dict[tuple[str, str], deque[float]] = {}
        self._lock = threading.Lock()
        self._clock = clock

    def reset(self) -> None:
        with self._lock:
            self._events.clear()

    def hit(self, bucket: str, key: str, limit: int, window_s: float) -> float:
        """Record one request. Returns 0 if allowed, else seconds until a slot frees up."""
        now = self._clock()
        with self._lock:
            q = self._events.setdefault((bucket, key), deque())
            while q and q[0] <= now - window_s:
                q.popleft()
            if len(q) >= limit:
                return max(q[0] + window_s - now, 0.001)
            q.append(now)
            # keep memory bounded: drop idle keys opportunistically
            if len(self._events) > 10_000:
                for k in [k for k, v in self._events.items() if not v or v[-1] <= now - 86400]:
                    del self._events[k]
            return 0.0


limiter = SlidingWindowLimiter()


def rate_limited(bucket: Bucket):
    """Dependency factory: authenticates, then counts the request against `bucket`."""

    def dependency(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        limit, window = bucket_limits()[bucket]
        wait = limiter.hit(bucket, str(user.user_id), limit, window)
        if wait:
            raise APIError(429, "rate_limited", "Too many requests. Please wait before retrying.",
                           details={"bucket": bucket, "limit": limit, "window_s": int(window)},
                           headers={"Retry-After": str(math.ceil(wait))})
        return user

    return dependency
