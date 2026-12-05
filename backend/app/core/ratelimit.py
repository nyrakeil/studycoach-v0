# Owner: A
"""
The one per-user rate limiter for both engines (A-019, D-018, D-043).

Buckets (per user, sliding window):
    learn        RATE_LIMIT_LEARN_PER_10MIN        /api/v1/learn and the v0 LLM routes (shared budget)
    submissions  RATE_LIMIT_SUBMISSIONS_PER_10MIN  B: POST /api/v1/assessments/{id}/submissions
    practice     RATE_LIMIT_PRACTICE_PER_10MIN     B: GET /api/v1/practice/next (may generate an item)
    uploads      RATE_LIMIT_UPLOADS_PER_DAY        B: POST /api/v1/documents

Usage (identity always from the verified token, never the request):

    user: CurrentUser = Depends(rate_limited("learn"))          # A style
    user_id: UUID = Depends(rate_limited_user_id("uploads"))    # B style (replaces learning.http.limited)

LIMITATIONS (documented, accepted for the assignment):
- State is in process memory. It is correct only while Render runs ONE instance
  and ONE worker process (D-024). With N workers each one counts separately, so
  the effective limit becomes N x the configured value.
- Counts reset when the process restarts or the free instance spins down after
  inactivity, so a user can get a fresh budget after a cold start.
- A request is counted when it is admitted, before the handler runs: failed and
  rejected-as-invalid requests still use budget (conservative for LLM cost).
- Move to Postgres or Redis before scaling out.
"""
from __future__ import annotations

import math
import threading
import time
from collections import deque
from typing import Callable, Literal
from uuid import UUID

from fastapi import Depends

from app.config import get_settings
from app.core.auth import CurrentUser, get_current_user
from app.core.errors import APIError

Bucket = Literal["learn", "submissions", "practice", "uploads"]
SWEEP_EVERY_S = 60.0


def bucket_limits() -> dict[str, tuple[int, float]]:
    s = get_settings()
    return {
        "learn": (s.rate_limit_learn_per_10min, 600.0),
        "submissions": (s.rate_limit_submissions_per_10min, 600.0),
        "practice": (s.rate_limit_practice_per_10min, 600.0),
        "uploads": (s.rate_limit_uploads_per_day, 86400.0),
    }


class SlidingWindowLimiter:
    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._events: dict[tuple[str, str], deque[float]] = {}
        self._windows: dict[tuple[str, str], float] = {}
        self._lock = threading.Lock()
        self._clock = clock
        self._last_sweep = clock()

    def reset(self) -> None:
        with self._lock:
            self._events.clear()
            self._windows.clear()

    def __len__(self) -> int:
        return len(self._events)

    def _sweep(self, now: float) -> None:
        """Drop keys with no event inside their window. Runs at most once per SWEEP_EVERY_S."""
        if now - self._last_sweep < SWEEP_EVERY_S:
            return
        self._last_sweep = now
        for k in [k for k, q in self._events.items() if not q or q[-1] <= now - self._windows[k]]:
            del self._events[k]
            del self._windows[k]

    def hit(self, bucket: str, key: str, limit: int, window_s: float) -> float:
        """Record one request. Returns 0 if allowed, else seconds until a slot frees up."""
        now = self._clock()
        with self._lock:
            self._sweep(now)
            k = (bucket, key)
            q = self._events.setdefault(k, deque())
            self._windows[k] = window_s
            while q and q[0] <= now - window_s:
                q.popleft()
            if len(q) >= limit:
                return max(q[0] + window_s - now, 0.001)
            q.append(now)
            return 0.0


limiter = SlidingWindowLimiter()


def _check(bucket: Bucket, user_id: UUID) -> None:
    limit, window = bucket_limits()[bucket]
    wait = limiter.hit(bucket, str(user_id), limit, window)
    if wait:
        raise APIError(429, "rate_limited", "Too many requests. Please wait before retrying.",
                       details={"bucket": bucket, "limit": limit, "window_s": int(window)},
                       headers={"Retry-After": str(math.ceil(wait))})


def rate_limited(bucket: Bucket):
    """Dependency factory: authenticates, then counts the request against `bucket`."""
    if bucket not in bucket_limits():
        raise ValueError(f"unknown rate-limit bucket {bucket!r}")

    def dependency(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        _check(bucket, user.user_id)
        return user

    return dependency


def rate_limited_user_id(bucket: Bucket):
    """Same as rate_limited, but yields the user's UUID (the shape B's routes use)."""
    if bucket not in bucket_limits():
        raise ValueError(f"unknown rate-limit bucket {bucket!r}")

    def dependency(user: CurrentUser = Depends(get_current_user)) -> UUID:
        _check(bucket, user.user_id)
        return user.user_id

    return dependency
