# Owner: B
"""
Drives a running app_bench over HTTP (local Docker or a throwaway Render service) and writes
backend/eval/results/b003_app_<variant>_<label>.json. Phases (peaks are reset between phases):

  idle         RSS after startup, before any request touches the embedder
  first_search one search: includes the lazy model load (the cold-boot case)
  warm_search  10 searches on an empty library
  ingest       upload a synthetic 50-page PDF, poll until ready (background task in-process)
  search_after 10 searches over the ingested chunks

    BENCH_TOKEN=... python -m eval.bench.app_bench_driver --base http://127.0.0.1:18000 \
        --variant baseline --label local_512m_0.1cpu
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

from eval.synthetic_pdf import make_pdf

RESULTS = Path(__file__).resolve().parents[1] / "results"
BUDGET_MB = 358
QUERIES = ["why is attention scaled by the square root of the key dimension",
           "what does sampling temperature change", "how does retrieval augmented generation reduce hallucination",
           "what is a context window", "how are tokens turned into embeddings"]


class Bench:
    def __init__(self, base: str, token: str, timeout: float):
        # no keep-alive reuse: uvicorn closes idle connections after 5 s, which races with 5 s polling
        self.c = httpx.Client(base_url=base.rstrip("/"), headers={"X-Bench-Token": token}, timeout=timeout,
                              limits=httpx.Limits(max_keepalive_connections=0))

    def get(self, path: str, attempts: int = 4) -> dict:
        """Idempotent GET with retries on transport errors (a slow 0.1-CPU server, not a crash)."""
        for i in range(attempts):
            try:
                return self.c.get(path).raise_for_status().json()
            except httpx.TransportError:
                if i == attempts - 1:
                    raise
                time.sleep(2 * (i + 1))
        raise AssertionError("unreachable")

    def mem(self) -> dict:
        return self.get("/bench/mem")

    def reset(self) -> dict:
        return self.c.post("/bench/reset").raise_for_status().json()

    def search(self, q: str) -> float:
        t = time.perf_counter()
        r = self.c.post("/api/v1/retrieval/search", json={"course_id": "llm", "query": q, "k": 6})
        r.raise_for_status()
        return time.perf_counter() - t


def peak(m: dict) -> float:
    return max(m["sampled_max_mb"], m["hwm_mb"])


def wait_ready(b: Bench, timeout: float) -> float:
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            if b.c.get("/health").status_code == 200 and b.mem():
                return time.time() - t0
        except httpx.HTTPError:
            pass
        time.sleep(2)
    raise TimeoutError("app did not become ready")


def run(args, out: dict) -> dict:
    b = Bench(args.base, os.environ["BENCH_TOKEN"], args.timeout)
    out |= {"benchmark": "b003_whole_app", "variant": args.variant, "label": args.label, "budget_mb": BUDGET_MB,
                 "base_url_kind": "local" if "127.0.0.1" in args.base or "localhost" in args.base else "remote",
                 "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                 "driver_host": platform.platform(), "phases": {}, "notes": []}
    out["ready_after_s"] = round(wait_ready(b, args.ready_timeout), 1)
    time.sleep(args.settle)
    m = b.mem()
    out["server"] = {k: m[k] for k in ("variant", "model", "session_options", "cpu_count")}
    out["phases"]["idle"] = {"rss_mb": m["rss_mb"], "peak_mb": peak(m), "cgroup": m["cgroup"]}
    if not b.reset()["hwm_reset"]:
        out["notes"].append("VmHWM reset unsupported: per-phase peaks use the 50 ms RSS sampler")

    lat = b.search(QUERIES[0])
    m = b.mem()
    out["phases"]["first_search"] = {"latency_s": round(lat, 3), "rss_after_mb": m["rss_mb"], "peak_mb": peak(m),
                                     "cgroup": m["cgroup"]}
    b.reset()
    lats = [b.search(QUERIES[i % len(QUERIES)]) for i in range(10)]
    m = b.mem()
    out["phases"]["warm_search"] = {"p50_s": round(statistics.median(lats), 3), "max_s": round(max(lats), 3),
                                    "rss_after_mb": m["rss_mb"], "peak_mb": peak(m), "cgroup": m["cgroup"]}

    b.reset()
    pdf = make_pdf(pages=50, words_per_page=450, seed=7)
    t0 = time.time()
    r = b.c.post("/api/v1/documents", data={"course_id": "llm"},
                 files={"file": ("synthetic-50p.pdf", pdf, "application/pdf")})
    r.raise_for_status()
    doc = r.json()
    status, samples, d = doc["status"], [], doc
    while status == "processing" and time.time() - t0 < args.ingest_timeout:
        time.sleep(5)
        samples.append(b.mem()["rss_mb"])
        d = b.get(f"/api/v1/documents/{doc['document_id']}")
        status = d["status"]
    m = b.mem()
    out["phases"]["ingest"] = {"status": status, "seconds": round(time.time() - t0, 1),
                               "chunks": d.get("chunk_count") if status != "processing" else None,
                               "error_code": d.get("error_code"), "rss_after_mb": m["rss_mb"], "peak_mb": peak(m),
                               "rss_samples_max_mb": max(samples) if samples else None, "cgroup": m["cgroup"],
                               "pdf_bytes": len(pdf)}
    b.reset()
    lats = [b.search(QUERIES[i % len(QUERIES)]) for i in range(10)]
    m = b.mem()
    out["phases"]["search_after"] = {"p50_s": round(statistics.median(lats), 3), "max_s": round(max(lats), 3),
                                     "rss_after_mb": m["rss_mb"], "peak_mb": peak(m), "cgroup": m["cgroup"]}
    worst = max(p["peak_mb"] for p in out["phases"].values())
    out["peak_rss_mb"] = worst
    out["cgroup_peak_since_start_mb"] = m["cgroup"].get("peak_mb")
    out["within_budget"] = worst <= BUDGET_MB and status == "ready"
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--variant", required=True)
    ap.add_argument("--label", required=True)
    ap.add_argument("--timeout", type=float, default=600)
    ap.add_argument("--ready-timeout", type=float, default=900)
    ap.add_argument("--ingest-timeout", type=float, default=2400)
    ap.add_argument("--settle", type=float, default=15)
    ap.add_argument("--out-dir", default=str(RESULTS))
    args = ap.parse_args(argv)
    res: dict = {}
    try:
        run(args, res)
    except Exception as e:  # keep the phases measured so far: OOM kills show up as connection errors
        res |= {"benchmark": "b003_whole_app", "variant": args.variant, "label": args.label,
                "error": f"{type(e).__name__}: {e}", "within_budget": False}
    path = Path(args.out_dir) / f"b003_app_{args.variant}_{args.label}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(res, indent=2), encoding="utf-8")
    print(json.dumps({k: res.get(k) for k in ("variant", "peak_rss_mb", "within_budget", "error")}))
    print(f"-> {path}")
    return 0 if "error" not in res else 1


if __name__ == "__main__":
    sys.exit(main())
