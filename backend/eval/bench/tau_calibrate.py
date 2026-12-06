# Owner: B
"""
Calibrate the retrieval sufficiency thresholds tau1/tau2 (BLUEPRINT §8.5, D-033) for the configured
embedding model on the DEV splits only (retrieval.yaml dev: all in scope; qa.yaml dev: in and out of
scope). Never reads the test splits. No LLM calls.

Rule being calibrated (app.knowledge.grounding.assess_sufficiency): sufficient when the top score
>= tau1 and at least `min_chunks` (2) of the top-k scores >= tau2.

Choice: tau1 midway between the lowest in-scope top score and the highest out-of-scope top score;
tau2 midway between the highest out-of-scope 2nd score and the lowest in-scope 2nd score, capped at
tau1. Rounded to 0.01. If the classes overlap, the script says so and picks the split with the fewest
errors (out-of-scope accepted counts double: answering from irrelevant material is the worse error).

    BENCH_ENABLE=1 DATABASE_URL=postgresql://postgres:<pw>@127.0.0.1:55433/postgres \
        python -m eval.bench.tau_calibrate --pdf-dir ... --retrieval ... --qa ... --out ...

Same safety rules as eval.bench.retrieval_compare (local throwaway DB, no .env in the cwd).
Results are labelled "draft, not human-verified" (Claude-drafted datasets).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import statistics
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

from eval.bench.retrieval_compare import DRAFT_LABEL, NS, git_commit, guard, ingest_all

MIN_CHUNKS = 2


def dev_questions(retrieval_ds, qa_ds) -> list[dict]:
    qs = [{"id": i["id"], "question": i["question"], "in_scope": True} for i in retrieval_ds.split("dev")]
    qs += [{"id": i["id"], "question": i["question"], "in_scope": bool(i["in_scope"])} for i in qa_ds.split("dev")]
    return qs


def sufficient(scores: list[float], t1: float, t2: float) -> bool:
    return bool(scores) and scores[0] >= t1 and sum(1 for s in scores if s >= t2) >= MIN_CHUNKS


def errors(rows: list[dict], t1: float, t2: float) -> dict:
    fn = [r["id"] for r in rows if r["in_scope"] and not sufficient(r["scores"], t1, t2)]
    fp = [r["id"] for r in rows if not r["in_scope"] and sufficient(r["scores"], t1, t2)]
    return {"in_scope_not_grounded": fn, "out_of_scope_grounded": fp, "cost": len(fn) + 2 * len(fp)}


def choose(rows: list[dict]) -> dict:
    ins = [r for r in rows if r["in_scope"]]
    outs = [r for r in rows if not r["in_scope"]]
    nth = lambda r, n: r["scores"][n] if len(r["scores"]) > n else 0.0  # noqa: E731
    in_top, out_top = min(nth(r, 0) for r in ins), max(nth(r, 0) for r in outs)
    in_2nd, out_2nd = min(nth(r, 1) for r in ins), max(nth(r, 1) for r in outs)
    if in_top > out_top:
        t1 = round((in_top + out_top) / 2, 2)
        t2 = round(min(t1, (in_2nd + out_2nd) / 2) if in_2nd > out_2nd else min(t1, in_2nd), 2)
        sep = True
    else:  # overlap: grid search on 0.01 steps
        grid = [x / 100 for x in range(30, 91)]
        t1, t2 = min(((a, b) for a in grid for b in grid if b <= a), key=lambda p: (errors(rows, *p)["cost"], -p[0]))
        sep = False
    return {"tau1": t1, "tau2": t2, "separable_on_top_score": sep,
            "margins": {"in_scope_min_top": round(in_top, 4), "out_of_scope_max_top": round(out_top, 4),
                        "in_scope_min_2nd": round(in_2nd, 4), "out_of_scope_max_2nd": round(out_2nd, 4)},
            **errors(rows, t1, t2)}


def dist(values: list[float]) -> dict:
    v = sorted(values)
    return {"n": len(v), "min": round(v[0], 4), "median": round(statistics.median(v), 4), "max": round(v[-1], 4)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf-dir", required=True)
    ap.add_argument("--retrieval", required=True)
    ap.add_argument("--qa", required=True)
    ap.add_argument("--k", type=int, default=5)
    ap.add_argument("--current", default=None, help="current tau1,tau2 to evaluate as well (default: settings)")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    guard(os.environ.get("DATABASE_URL", ""))
    os.environ.setdefault("EMBEDDING_THREADS", "4")

    from app.config import get_settings
    from app.database import SessionLocal
    from app.knowledge.embeddings import get_embedder
    from app.knowledge.retrieval import retrieve
    from eval.datasets import load

    rds, qds = load(a.retrieval), load(a.qa)
    pdfs = {}
    for d in rds.documents:
        p = Path(a.pdf_dir) / d["filename"]
        if hashlib.sha256(p.read_bytes()).hexdigest() != d["sha256"]:
            raise SystemExit(f"{p.name}: SHA-256 differs from the dataset manifest")
        pdfs[d["doc_key"]] = p
    s = get_settings()
    cur = tuple(float(x) for x in a.current.split(",")) if a.current else (s.retrieval_tau1, s.retrieval_tau2)
    emb = get_embedder()
    user = uuid.uuid5(NS, f"tau-{emb.model_id}")
    db = SessionLocal()
    try:
        ing = ingest_all(db, rds, pdfs, user, emb)
        rows = []
        for q in dev_questions(rds, qds):
            res = retrieve(db, user_id=user, course_id=rds.course_id, query=q["question"], k=a.k)
            rows.append({**q, "scores": [round(c.score, 4) for c in res.chunks]})
    finally:
        db.close()
    ins = [r for r in rows if r["in_scope"]]
    outs = [r for r in rows if not r["in_scope"]]
    out = {"benchmark": "tau_calibrate", "verification": DRAFT_LABEL, "splits": "dev only", "model": emb.model_id,
           "k": a.k, "min_chunks": MIN_CHUNKS, "git_commit": git_commit(),
           "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "datasets": {Path(rds.path).name: rds.sha256, Path(qds.path).name: qds.sha256},
           "n": {"in_scope": len(ins), "out_of_scope": len(outs)}, "chunks": ing["chunks"],
           "distributions": {"in_scope_top": dist([r["scores"][0] for r in ins]),
                             "in_scope_2nd": dist([r["scores"][1] for r in ins]),
                             "out_of_scope_top": dist([r["scores"][0] for r in outs]),
                             "out_of_scope_2nd": dist([r["scores"][1] for r in outs])},
           "current": {"tau1": cur[0], "tau2": cur[1], **errors(rows, *cur)},
           "chosen": choose(rows), "rows": rows}
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps({k: out[k] for k in ("model", "n", "distributions", "current", "chosen")}, indent=1))
    print(f"-> {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
