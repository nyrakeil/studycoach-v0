# Owner: B
"""
Retrieval quality per embedding model on the draft retrieval set (all items, both splits), plus the
cosine between full bge-small and int8 bge-small vectors of the same chunks. No LLM calls.

Each variant ingests the course PDFs with B's real ingestion code into a THROWAWAY database, as its
own eval user (retrieval filters on user and embedding_model, so variants never mix), then runs the
harness's retrieval runner (hit@1/3/5, MRR) over every item. The default model and D-049 are not
changed: the model is set only in this process's environment.

    BENCH_ENABLE=1 DATABASE_URL=postgresql://postgres:<pw>@127.0.0.1:55433/postgres \
        python -m eval.bench.retrieval_compare --pdf-dir <backend>/eval/private/pdfs \
        --dataset <backend>/eval/datasets/retrieval.yaml --out <file.json>

Run it from a directory without a .env (app settings read ./.env). The database must be a local
throwaway one prepared with eval.bench.setup_db; ports 54322 and 54332 are refused.
Results are labelled "draft, not human-verified" because the gold pages are Claude-drafted.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import statistics
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

DRAFT_LABEL = "draft, not human-verified"
NS = uuid.UUID("5f0c1d2e-7a41-4c3b-9e55-1b2a3c4d5e6f")  # eval users: uuid5(NS, variant)
REFUSED_PORTS = {54322, 54332}  # another project's DB / the dev DB: never benchmark there


def guard(url: str) -> None:
    if os.environ.get("BENCH_ENABLE") != "1":
        raise SystemExit("refusing: set BENCH_ENABLE=1 (throwaway databases only)")
    if os.environ.get("ENVIRONMENT", "").lower() == "production":
        raise SystemExit("refusing: ENVIRONMENT=production")
    u = urlparse(url)
    if u.hostname not in ("127.0.0.1", "localhost") or u.port in REFUSED_PORTS:
        raise SystemExit(f"refusing: DATABASE_URL must be a local throwaway DB (port {u.port} not allowed)")
    if Path(".env").exists():
        raise SystemExit("refusing: run from a directory without a .env")


def git_commit() -> str:
    try:
        return subprocess.run(["git", "-C", str(Path(__file__).resolve().parent), "rev-parse", "--short", "HEAD"],
                              capture_output=True, text=True, timeout=10).stdout.strip()
    except OSError:
        return "unknown"


def use_variant(name: str):
    from app import config
    from app.knowledge import embeddings
    from eval.bench import variants

    variants.configure(name)
    config.get_settings.cache_clear()
    embeddings.get_embedder.cache_clear()
    return embeddings.get_embedder()


def ingest_all(db, ds, pdfs: dict[str, Path], user_id: uuid.UUID, embedder) -> dict:
    from app.knowledge import ingestion

    docs, t_total = [], 0.0
    for d in ds.documents:
        data = pdfs[d["doc_key"]].read_bytes()
        acc = ingestion.accept_upload(db, user_id=user_id, course_id=ds.course_id, filename=d["filename"], data=data)
        t = time.perf_counter()
        status = (ingestion.ingest_document(db, document_id=acc.document.id, user_id=user_id, data=data,
                                            embedder=embedder) if acc.created else acc.document.status)
        dt = time.perf_counter() - t
        t_total += dt if acc.created else 0.0
        doc = ingestion.get_document(db, user_id=user_id, document_id=acc.document.id)
        docs.append({"doc_key": d["doc_key"], "status": status, "chunks": doc.chunk_count,
                     "flagged": doc.flagged_chunk_count, "seconds": round(dt, 2), "reused": not acc.created})
        if status != "ready":
            raise SystemExit(f"{d['doc_key']} not ready ({status}, {doc.error_code})")
    return {"documents": docs, "ingest_s_local": round(t_total, 1), "chunks": sum(x["chunks"] for x in docs)}


def retrieval_metrics(db, ds, user_id: uuid.UUID, k: int) -> dict:
    from eval import runners
    from eval.configs import parse_configs

    out = runners.run_retrieval(ds, ds.items, parse_configs("C1")[0],
                                runners.RunContext(db=db, user_id=user_id, k=k))
    m = out["metrics"]
    summary = {key: m[key]["value"] for key in ("hit@1", "hit@3", "hit@5", "mrr")}
    summary["ci95"] = {key: m[key]["ci95"] for key in ("hit@1", "hit@3", "hit@5", "mrr")}
    summary["latency_p50_s_local"] = m["latency"]["p50_s"]
    summary["failure_rate"] = m["failure_rate"]
    by_split = {}
    for split in ("dev", "test"):
        ranks = [r["rank"] for r, it in zip(out["records"], ds.items) if it["split"] == split]
        by_split[split] = {"n": len(ranks), "hit@5": round(sum(1 for r in ranks if r and r <= 5) / len(ranks), 4),
                           "mrr": round(sum(1 / r for r in ranks if r) / len(ranks), 4)}
    return {"summary": summary, "by_split": by_split,
            "ranks": {r["id"]: r["rank"] for r in out["records"]}}


def cosine_full_vs_int8(db, user_full: uuid.UUID, user_int8: uuid.UUID) -> dict:
    from sqlalchemy import text

    rows = db.execute(text(
        "SELECT 1 - (a.embedding <=> b.embedding), a.content = b.content FROM document_chunks a "
        "JOIN documents da ON da.id = a.document_id "
        "JOIN documents db_ ON db_.sha256 = da.sha256 AND db_.user_id = :u2 "
        "JOIN document_chunks b ON b.document_id = db_.id AND b.chunk_index = a.chunk_index "
        "WHERE a.user_id = :u1"), {"u1": user_full, "u2": user_int8}).all()
    cos = sorted(float(r[0]) for r in rows)
    if not cos:
        return {"n": 0}
    return {"n": len(cos), "same_text": all(r[1] for r in rows), "mean": round(statistics.fmean(cos), 4),
            "min": round(cos[0], 4), "p05": round(cos[int(0.05 * (len(cos) - 1))], 4),
            "median": round(statistics.median(cos), 4)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf-dir", required=True)
    ap.add_argument("--dataset", required=True)
    ap.add_argument("--variants", default="baseline,bge_int8,minilm")
    ap.add_argument("--k", type=int, default=5)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    guard(os.environ.get("DATABASE_URL", ""))
    os.environ.setdefault("EMBEDDING_THREADS", "4")  # speed only; the vectors do not depend on it

    from app.database import SessionLocal
    from app.knowledge import embeddings
    from eval.bench import variants
    from eval.datasets import load

    ds = load(a.dataset)
    pdfs = {}
    for d in ds.documents:  # same files as the manifest, or stop
        p = Path(a.pdf_dir) / d["filename"]
        if hashlib.sha256(p.read_bytes()).hexdigest() != d["sha256"]:
            raise SystemExit(f"{p.name}: SHA-256 differs from the dataset manifest")
        pdfs[d["doc_key"]] = p
    variants.patch_embedder({})  # registers the int8 export with fastembed on first load

    res = {"benchmark": "retrieval_compare", "verification": DRAFT_LABEL,
           "dataset_verification": ds.verification or DRAFT_LABEL, "dataset": Path(ds.path).name,
           "dataset_sha256": ds.sha256, "n_items": len(ds.items), "k": a.k, "git_commit": git_commit(),
           "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "variants": {},
           "notes": ["gold pages are Claude-drafted, not human-verified",
                     "ingest_s_local / latency are on the developer machine, not the 0.1 CPU instance",
                     "the app prepends the BGE query prefix for every model; minilm_no_prefix shows MiniLM without it"]}
    db = SessionLocal()
    users = {}
    try:
        for v in a.variants.split(","):
            emb = use_variant(v)
            users[v] = uuid.uuid5(NS, v)
            print(f"== {v}: {emb.model_id}", flush=True)
            ing = ingest_all(db, ds, pdfs, users[v], emb)
            res["variants"][v] = {"model": emb.model_id, **ing, **retrieval_metrics(db, ds, users[v], a.k)}
            print(json.dumps({v: res["variants"][v]["summary"]}), flush=True)
            if v == "minilm":
                prefix = embeddings.BGE_QUERY_PREFIX
                embeddings.BGE_QUERY_PREFIX = ""
                try:
                    res["variants"]["minilm_no_prefix"] = {"model": emb.model_id, "query_prefix": False,
                                                           **retrieval_metrics(db, ds, users[v], a.k)}
                finally:
                    embeddings.BGE_QUERY_PREFIX = prefix
                print(json.dumps({"minilm_no_prefix": res["variants"]["minilm_no_prefix"]["summary"]}), flush=True)
        if "baseline" in users and "bge_int8" in users:
            res["cosine_full_vs_int8"] = cosine_full_vs_int8(db, users["baseline"], users["bge_int8"])
            print(json.dumps({"cosine_full_vs_int8": res["cosine_full_vs_int8"]}), flush=True)
    finally:
        db.close()
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(res, indent=2), encoding="utf-8")
    print(f"-> {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
