# Owner: B
"""
Whole-app benchmark entry point (B-003 rerun): the real FastAPI app from backend/main.py with
  - a bench-only auth override (A's v1 auth is not merged; B's endpoints fail closed otherwise),
    gated by BENCH_ENABLE=1 and a shared secret header X-Bench-Token (BENCH_TOKEN),
  - /bench/mem and /bench/reset for memory readings from inside the process,
  - an embedding variant (eval/bench/variants.py) selected by BENCH_VARIANT.

NEVER deploy this to production: it refuses to start when ENVIRONMENT=production. Use it only
locally (run_app_bench.sh) or on a throwaway free Render service with its own throwaway DB.

    uvicorn eval.bench.app_bench:app --host 0.0.0.0 --port 8000 --workers 1
"""
from __future__ import annotations

import hmac
import os
import threading
import time
import uuid
from pathlib import Path

if os.environ.get("ENVIRONMENT", "").lower() == "production":
    raise SystemExit("app_bench refuses to run with ENVIRONMENT=production")
if os.environ.get("BENCH_ENABLE") != "1":
    raise SystemExit("app_bench needs BENCH_ENABLE=1 (throwaway benchmark deployments only)")
TOKEN = os.environ.get("BENCH_TOKEN", "")
if len(TOKEN) < 16:
    raise SystemExit("app_bench needs BENCH_TOKEN (>= 16 random characters)")

from eval.bench import variants  # noqa: E402

VARIANT_NAME = os.environ.get("BENCH_VARIANT", "baseline")
VARIANT = variants.configure(VARIANT_NAME)  # env first: settings are read lazily by the app

# --- memory sampling (started before the app import so idle RSS includes everything) --------


def _status_kb(field: str) -> int | None:
    try:
        for line in Path("/proc/self/status").read_text(encoding="utf-8").splitlines():
            if line.startswith(field + ":"):
                return int(line.split()[1])
    except OSError:
        return None
    return None


def _read_int(path: str) -> int | None:
    try:
        raw = Path(path).read_text(encoding="utf-8").strip()
        return None if raw == "max" else int(raw)
    except (OSError, ValueError):
        return None


def cgroup() -> dict:
    v2 = _read_int("/sys/fs/cgroup/memory.current")
    if v2 is not None:
        return {"version": 2, "current_mb": round(v2 / 2**20, 1),
                "peak_mb": (lambda p: None if p is None else round(p / 2**20, 1))(_read_int("/sys/fs/cgroup/memory.peak")),
                "limit_mb": (lambda p: None if p is None else round(p / 2**20, 1))(_read_int("/sys/fs/cgroup/memory.max"))}
    v1 = _read_int("/sys/fs/cgroup/memory/memory.usage_in_bytes")
    if v1 is not None:
        peak = _read_int("/sys/fs/cgroup/memory/memory.max_usage_in_bytes")
        lim = _read_int("/sys/fs/cgroup/memory/memory.limit_in_bytes")
        return {"version": 1, "current_mb": round(v1 / 2**20, 1), "peak_mb": peak and round(peak / 2**20, 1),
                "limit_mb": lim and round(lim / 2**20, 1)}
    return {"version": None}


class Sampler:
    """Max VmRSS since the last reset, sampled every 50 ms (independent of clear_refs support)."""

    def __init__(self, interval: float = 0.05):
        self.interval, self.max_kb, self._lock = interval, 0, threading.Lock()
        threading.Thread(target=self._run, daemon=True, name="rss-sampler").start()

    def _run(self) -> None:
        while True:
            kb = _status_kb("VmRSS") or 0
            with self._lock:
                self.max_kb = max(self.max_kb, kb)
            time.sleep(self.interval)

    def reset(self) -> None:
        with self._lock:
            self.max_kb = _status_kb("VmRSS") or 0


SAMPLER = Sampler()
T0 = time.time()

import main  # noqa: E402  the real app, all routers

from fastapi import Depends, Header, HTTPException  # noqa: E402

from app.learning import http  # noqa: E402

variants.patch_embedder(VARIANT["session"])
BENCH_USER_ID = uuid.UUID(os.environ["BENCH_USER_ID"]) if os.environ.get("BENCH_USER_ID") else uuid.uuid4()


def _check(x_bench_token: str = Header(default="")) -> None:
    if not hmac.compare_digest(x_bench_token.encode(), TOKEN.encode()):
        raise HTTPException(status_code=401, detail={"code": "unauthenticated", "message": "bench token required"})


def bench_user(_: None = Depends(_check)) -> dict:
    return {"user_id": BENCH_USER_ID}


app = main.app
app.dependency_overrides[http.get_current_user] = bench_user


@app.get("/bench/mem", dependencies=[Depends(_check)], include_in_schema=False)
def bench_mem() -> dict:
    return {"variant": VARIANT_NAME, "model": VARIANT["model"], "session_options": VARIANT["session"],
            "uptime_s": round(time.time() - T0, 1),
            "rss_mb": round((_status_kb("VmRSS") or 0) / 1024, 1),
            "hwm_mb": round((_status_kb("VmHWM") or 0) / 1024, 1),
            "sampled_max_mb": round(SAMPLER.max_kb / 1024, 1), "cgroup": cgroup(),
            "cpu_count": os.cpu_count()}


@app.post("/bench/reset", dependencies=[Depends(_check)], include_in_schema=False)
def bench_reset() -> dict:
    """Reset the peak trackers: VmHWM via clear_refs (Linux >= 4.0) and the sampler."""
    ok = True
    try:
        Path("/proc/self/clear_refs").write_text("5", encoding="utf-8")
    except OSError:
        ok = False
    SAMPLER.reset()
    return {"hwm_reset": ok}
