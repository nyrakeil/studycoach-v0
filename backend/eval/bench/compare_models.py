# Owner: B
"""
Quality sanity check for the B-003 variants (NOT a retrieval evaluation): cosine similarity of the
B-003 related / unrelated query-passage pairs under each model, plus agreement of int8 BGE with
fp BGE on the same texts. Run inside the bench image (models cached, offline):

    docker run --rm -v "$PWD/eval/results:/app/eval/results" studycoach-app-bench python -m eval.bench.compare_models
"""
from __future__ import annotations

import json
from pathlib import Path

from eval.bench.bench_embeddings import PAIRS
from eval.bench.variants import BGE, BGE_INT8, MINILM, register_custom_models

PREFIX = "Represent this sentence for searching relevant passages: "


def main() -> None:
    import os

    from fastembed import TextEmbedding

    register_custom_models()
    cache = os.environ.get("EMBEDDING_CACHE_DIR") or None
    out: dict = {"benchmark": "b003_model_similarity", "n_pairs": len(PAIRS), "models": {}}
    vecs: dict = {}
    for model in (BGE, BGE_INT8, MINILM):
        m = TextEmbedding(model_name=model, cache_dir=cache, threads=1)
        prefix = PREFIX if "bge" in model.lower() else ""  # MiniLM has no query instruction
        rows, texts = [], []
        for q, rel, unrel in PAIRS:
            qv, rv, uv = list(m.embed([prefix + q, rel, unrel]))
            rows.append({"related": round(float(qv @ rv), 4), "unrelated": round(float(qv @ uv), 4)})
            texts += [qv, rv, uv]
        vecs[model] = texts
        out["models"][model] = {"pairs": rows, "min_related": min(r["related"] for r in rows),
                                "max_unrelated": max(r["unrelated"] for r in rows),
                                "separated": min(r["related"] for r in rows) > max(r["unrelated"] for r in rows)}
    out["bge_int8_vs_bge_cosine"] = [round(float(a @ b), 4) for a, b in zip(vecs[BGE], vecs[BGE_INT8])]
    path = Path(__file__).resolve().parents[1] / "results" / "b003_model_similarity.json"
    path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps({m: {k: v for k, v in d.items() if k != "pairs"} for m, d in out["models"].items()}, indent=1))
    print("int8 vs fp cosine:", out["bge_int8_vs_bge_cosine"])


if __name__ == "__main__":
    main()
