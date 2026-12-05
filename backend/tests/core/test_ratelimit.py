# backend/tests/core/test_ratelimit.py
"""A-019: per-user sliding-window limits."""
import uuid

from fastapi import APIRouter, Depends, FastAPI
from fastapi.testclient import TestClient

from app.core import ratelimit
from app.core.auth import CurrentUser, get_current_user
from app.core.errors import register_error_handlers
from app.core.request_id import RequestIDMiddleware


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def test_sliding_window_and_retry_after():
    clock = Clock()
    lim = ratelimit.SlidingWindowLimiter(clock)
    for _ in range(3):
        assert lim.hit("learn", "u1", 3, 600) == 0
    assert lim.hit("learn", "u1", 3, 600) == 600
    assert lim.hit("learn", "u2", 3, 600) == 0          # per user
    assert lim.hit("uploads", "u1", 3, 600) == 0        # per bucket
    clock.t += 300
    assert lim.hit("learn", "u1", 3, 600) == 300        # oldest expires at +600
    clock.t += 300.001
    assert lim.hit("learn", "u1", 3, 600) == 0          # window slid


def _app(user_holder):
    app = FastAPI()
    register_error_handlers(app)
    app.add_middleware(RequestIDMiddleware)
    r = APIRouter(prefix="/api/v1")

    @r.post("/learn")
    def learn(user: CurrentUser = Depends(ratelimit.rate_limited("learn"))):
        return {"user": str(user.user_id)}

    app.include_router(r)
    app.dependency_overrides[get_current_user] = lambda: user_holder["user"]
    return app


def test_21st_learn_request_is_429():
    ratelimit.limiter.reset()
    holder = {"user": CurrentUser(user_id=uuid.uuid4(), role="authenticated")}
    c = TestClient(_app(holder))
    for _ in range(20):
        assert c.post("/api/v1/learn").status_code == 200
    r = c.post("/api/v1/learn")
    assert r.status_code == 429
    assert int(r.headers["Retry-After"]) >= 1
    assert r.json()["error"]["code"] == "rate_limited"
    holder["user"] = CurrentUser(user_id=uuid.uuid4(), role="authenticated")
    assert c.post("/api/v1/learn").status_code == 200   # other users unaffected
    ratelimit.limiter.reset()


def test_unauthenticated_requests_are_not_counted():
    ratelimit.limiter.reset()
    app = FastAPI()
    register_error_handlers(app)

    @app.post("/api/v1/learn")
    def learn(user: CurrentUser = Depends(ratelimit.rate_limited("learn"))):
        return {}

    r = TestClient(app).post("/api/v1/learn")
    assert r.status_code in (401, 503)
    assert ratelimit.limiter._events == {}


# ---- D-043: one limiter for both engines ------------------------------------

def test_idle_keys_are_swept_periodically():
    clock = Clock()
    lim = ratelimit.SlidingWindowLimiter(clock)
    for i in range(50):
        lim.hit("learn", f"u{i}", 5, 600)
    lim.hit("uploads", "long", 5, 86400)
    assert len(lim) == 51
    clock.t += 601 + ratelimit.SWEEP_EVERY_S
    lim.hit("learn", "fresh", 5, 600)
    assert len(lim) == 2  # the 50 learn keys expired; the 1-day upload key and the fresh key remain


def test_sweep_is_rate_limited():
    clock = Clock()
    lim = ratelimit.SlidingWindowLimiter(clock)
    lim.hit("learn", "a", 5, 1)
    clock.t += 2
    lim.hit("learn", "b", 5, 1)  # first sweep only after SWEEP_EVERY_S
    assert len(lim) == 2


def test_b_style_dependency_and_buckets():
    import pytest
    from tests.conftest import set_env
    ratelimit.limiter.reset()
    set_env(RATE_LIMIT_PRACTICE_PER_10MIN="1")
    uid = uuid.uuid4()
    app = FastAPI()
    register_error_handlers(app)

    @app.get("/api/v1/practice/next")
    def practice(user_id: uuid.UUID = Depends(ratelimit.rate_limited_user_id("practice"))):
        return {"user": str(user_id)}

    app.dependency_overrides[get_current_user] = lambda: CurrentUser(user_id=uid, role="authenticated")
    try:
        c = TestClient(app)
        assert c.get("/api/v1/practice/next").json() == {"user": str(uid)}
        r = c.get("/api/v1/practice/next")
        assert r.status_code == 429 and r.json()["error"]["details"]["bucket"] == "practice"
    finally:
        set_env(RATE_LIMIT_PRACTICE_PER_10MIN=None)
        ratelimit.limiter.reset()
    with pytest.raises(ValueError):
        ratelimit.rate_limited("bogus")
