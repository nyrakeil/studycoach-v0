# Owner: B
"""
Integrated benchmark driver (INTEGRATION_PLAN §8.1): the merged backend (both engines) in the Render
free-tier envelope, measured while
  (a) a 50-page ingest runs,
  (b) retrieval queries and stubbed /learn requests (bench route, LLM stubbed) arrive during it,
  (c) two more uploads are queued behind it (one ingestion at a time per process, D-038).

Peaks are NOT reset: VmHWM is the server process's lifetime peak and cgroup memory.peak the
container's, both including model load. Pass = both <= 358 MB, every document ready, no OOM
(the OOM flag is read from `docker inspect` by run_integrated_bench.sh and merged into the file).

    BENCH_TOKEN=... python -m eval.bench.integrated_driver --base http://127.0.0.1:18000 \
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

from eval.synthetic_pdf import make_pdf, make_pdf_from_pages

RESULTS = Path(__file__).resolve().parents[1] / "results"
BUDGET_MB = 358
SEED_TEXT = ("Scaled dot-product attention divides the dot products of queries and keys by the square root of the "
             "key dimension d_k so that the softmax does not saturate and gradients stay useful. ")
QUERIES = ["why is attention scaled by the square root of the key dimension",
           "what does sampling temperature change", "how are tokens turned into embeddings"]
LEARN = {"course_id": "llm", "question": "Why is QK^T divided by sqrt(d_k) in attention?",
         "student_answer": "To make attention faster to compute."}


class Client:
    def __init__(self, base: str, token: str, timeout: float):
        self.c = httpx.Client(base_url=base.rstrip("/"), headers={"X-Bench-Token": token}, timeout=timeout,
                              limits=httpx.Limits(max_keepalive_connections=0))

    def get(self, path: str, attempts: int = 5) -> dict:
        for i in range(attempts):
            try:
                return self.c.get(path).raise_for_status().json()
            except httpx.TransportError:
                if i == attempts - 1:
                    raise
                time.sleep(2 * (i + 1))
        raise AssertionError("unreachable")

    def upload(self, name: str, pdf: bytes) -> dict:
        r = self.c.post("/api/v1/documents", data={"course_id": "llm"},
                        files={"file": (name, pdf, "application/pdf")})
        r.raise_for_status()
        return r.json()

    def timed_post(self, path: str, body: dict) -> dict:
        t = time.perf_counter()
        r = self.c.post(path, json=body)
        out = {"status_code": r.status_code, "latency_s": round(time.perf_counter() - t, 3)}
        if path == "/bench/learn" and r.status_code == 200:
            out["result"] = r.json()
        elif r.status_code != 200:
            out["error"] = (r.json().get("error") or {}).get("code") if r.headers.get("content-type", "").startswith(
                "application/json") else r.text[:120]
        return out


def peak_of(m: dict) -> float:
    return max(m["hwm_mb"], m["sampled_max_mb"])


def wait_ready(c: Client, timeout: float) -> float:
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            if c.c.get("/health").status_code == 200 and c.get("/bench/mem", attempts=1):
                return time.time() - t0
        except httpx.HTTPError:
            pass
        time.sleep(2)
    raise TimeoutError("app did not become ready")


def wait_docs(c: Client, ids: list[str], timeout: float, samples: list, on_tick=None) -> dict[str, dict]:
    t0, docs = time.time(), {}
    while time.time() - t0 < timeout:
        m = c.get("/bench/mem")
        samples.append({"t": round(time.time() - t0, 1), "rss_mb": m["rss_mb"],
                        "cgroup_current_mb": m["cgroup"].get("current_mb")})
        docs = {i: c.get(f"/api/v1/documents/{i}") for i in ids}
        if on_tick:
            on_tick(time.time() - t0, docs)
        if all(d["status"] != "processing" for d in docs.values()):
            return docs
        time.sleep(5)
    return docs


def run(args, out: dict) -> dict:
    c = Client(args.base, os.environ["BENCH_TOKEN"], args.timeout)
    out |= {"benchmark": "integrated_backend_8.1", "variant": args.variant, "label": args.label,
            "budget_mb": BUDGET_MB, "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "driver_host": platform.platform(), "notes": [
                "LLM stubbed (no network); /bench/learn runs A's run_learn over B's real services",
                "attempt row not written by /bench/learn (POST /api/v1/learn not wired yet)",
                "peaks not reset: process-lifetime VmHWM and container-lifetime cgroup memory.peak"]}
    out["ready_after_s"] = round(wait_ready(c, args.ready_timeout), 1)
    time.sleep(args.settle)
    m = c.get("/bench/mem")
    out["server"] = {k: m[k] for k in ("variant", "model", "session_options", "cpu_count")}
    out["idle"] = {"rss_mb": m["rss_mb"], "hwm_mb": m["hwm_mb"], "cgroup": m["cgroup"]}

    # seed material for retrieval and /learn (also loads the model)
    t0 = time.time()
    seed = c.upload("seed-4p.pdf", make_pdf_from_pages([SEED_TEXT * 12] * 4))
    samples: list = []
    sd = wait_docs(c, [seed["document_id"]], args.ingest_timeout, samples)[seed["document_id"]]
    m = c.get("/bench/mem")
    out["seed"] = {"status": sd["status"], "seconds": round(time.time() - t0, 1), "chunks": sd.get("chunk_count"),
                   "hwm_mb": m["hwm_mb"], "cgroup": m["cgroup"]}

    # (a) 50-page ingest, (c) two queued uploads behind it
    n = args.pages
    pdfs = [(f"ingest-{n}p.pdf", make_pdf(pages=n, words_per_page=450, seed=7)),
            (f"queued-1-{n}p.pdf", make_pdf(pages=n, words_per_page=450, seed=8)),
            (f"queued-2-{n}p.pdf", make_pdf(pages=n, words_per_page=450, seed=9))]
    t_up = time.time()
    docs = [c.upload(n, p) for n, p in pdfs]
    ids = [d["document_id"] for d in docs]
    out["uploads"] = {"files": [{"name": n, "bytes": len(p)} for n, p in pdfs],
                      "accepted_status": [d["status"] for d in docs], "upload_s": round(time.time() - t_up, 1)}

    # (b) retrieval + stubbed /learn while ingest #1 is running
    concurrent: dict = {"search": [], "learn": []}
    fired = {"done": False}
    finished_at: dict[str, float] = {}

    def on_tick(t: float, ds: dict) -> None:
        for i, d in ds.items():
            if d["status"] != "processing" and i not in finished_at:
                finished_at[i] = round(t, 1)
        if not fired["done"] and t >= args.concurrent_after and ds[ids[0]]["status"] == "processing":
            fired["done"] = True
            concurrent["fired_at_s"] = round(t, 1)
            concurrent["queue_status_at_fire"] = [ds[i]["status"] for i in ids]
            for q in QUERIES:
                concurrent["search"].append(c.timed_post("/api/v1/retrieval/search",
                                                         {"course_id": "llm", "query": q, "k": 6}))
            for _ in range(2):
                concurrent["learn"].append(c.timed_post("/bench/learn", LEARN))
            concurrent["ingest_1_status_after"] = c.get(f"/api/v1/documents/{ids[0]}")["status"]

    final = wait_docs(c, ids, args.ingest_timeout, samples, on_tick)
    m = c.get("/bench/mem")
    out["concurrent"] = concurrent
    out["documents"] = [{"name": pdfs[k][0], "status": final[i]["status"], "error_code": final[i].get("error_code"),
                         "chunks": final[i].get("chunk_count"), "finished_after_s": finished_at.get(i)}
                        for k, i in enumerate(ids)]
    out["total_ingest_s"] = round(time.time() - t_up, 1)
    out["final"] = {"rss_mb": m["rss_mb"], "hwm_mb": m["hwm_mb"], "sampled_max_mb": m["sampled_max_mb"],
                    "cgroup": m["cgroup"]}
    out["rss_samples"] = {"n": len(samples), "max_mb": max(s["rss_mb"] for s in samples),
                          "cgroup_current_max_mb": max((s["cgroup_current_mb"] or 0) for s in samples)}
    if concurrent["search"]:
        out["concurrent_summary"] = {
            "search_p50_s": statistics.median(x["latency_s"] for x in concurrent["search"]),
            "search_max_s": max(x["latency_s"] for x in concurrent["search"]),
            "learn_latency_s": [x["latency_s"] for x in concurrent["learn"]],
            "all_200": all(x["status_code"] == 200 for x in concurrent["search"] + concurrent["learn"])}
    out["peak_vmhwm_mb"] = peak_of(m)
    out["cgroup_peak_mb"] = m["cgroup"].get("peak_mb")
    all_ready = all(d["status"] == "ready" for d in out["documents"]) and sd["status"] == "ready"
    out["within_budget"] = (all_ready and out["peak_vmhwm_mb"] <= BUDGET_MB
                            and (out["cgroup_peak_mb"] or 0) <= BUDGET_MB)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--variant", required=True)
    ap.add_argument("--label", required=True)
    ap.add_argument("--timeout", type=float, default=900)
    ap.add_argument("--ready-timeout", type=float, default=900)
    ap.add_argument("--ingest-timeout", type=float, default=5400)
    ap.add_argument("--settle", type=float, default=15)
    ap.add_argument("--concurrent-after", type=float, default=20, help="seconds into ingest #1 to fire (b)")
    ap.add_argument("--pages", type=int, default=50, help="pages per PDF (50 = the §8.1 protocol)")
    ap.add_argument("--out-dir", default=str(RESULTS))
    args = ap.parse_args(argv)
    res: dict = {}
    try:
        run(args, res)
    except Exception as e:  # keep what was measured: an OOM kill shows up as a connection error
        res |= {"benchmark": "integrated_backend_8.1", "variant": args.variant, "label": args.label,
                "error": f"{type(e).__name__}: {e}", "within_budget": False}
    path = Path(args.out_dir) / f"integrated_{args.variant}_{args.label}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(res, indent=2), encoding="utf-8")
    print(json.dumps({k: res.get(k) for k in ("variant", "peak_vmhwm_mb", "cgroup_peak_mb", "within_budget",
                                               "error")}))
    print(f"-> {path}")
    return 0 if "error" not in res else 1


if __name__ == "__main__":
    sys.exit(main())
