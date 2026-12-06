# Owner: B
"""
B-003: reproducible FastEmbed benchmark for D-007 (embedding model and runtime).

Measures, in ONE fresh process (so "cold start" is real):
  - import time of fastembed (numpy, onnxruntime, tokenizers)
  - model load from a local cache (build-time download; no network needed)
  - first query embedding  -> cold_start_s = import + load + first query
  - single-query embedding latency over N distinct queries (p50 / p95 / max)
  - ingestion of a synthetic 50-page PDF: pypdf text extraction, chunking,
    batch embedding of all chunks
  - peak RSS (getrusage ru_maxrss) after every phase, plus the cgroup's memory.peak
  - cosine similarity of related vs unrelated query/passage pairs (input for the
    retrieval sufficiency thresholds, D-031 #4)

Run it in the container built from eval/bench/Dockerfile (see run_bench.sh), e.g.
  docker run --rm --memory=512m --memory-swap=512m --cpus=0.1 --network=none IMAGE
to mimic the Render free tier (512 MB, 0.1 CPU). Prints one JSON document.
No course material is used: the PDF is generated (eval/synthetic_pdf.py).
"""
import time

T0 = time.perf_counter()

import argparse  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import platform  # noqa: E402
import resource  # noqa: E402
import statistics  # noqa: E402
import sys  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # eval/ for synthetic_pdf

MODEL = "BAAI/bge-small-en-v1.5"
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "  # BGE v1.5 retrieval instruction

QUERIES = [
    "Why is the dot product divided by the square root of d_k?",
    "What does a higher sampling temperature do to the output distribution?",
    "How does retrieval-augmented generation reduce hallucination?",
    "What is the difference between pretraining and instruction tuning?",
    "Why do transformers need positional encodings?",
    "What does perplexity measure?",
    "How does multi-head attention differ from single-head attention?",
    "What is a context window?",
    "Does fine-tuning reliably add new factual knowledge?",
    "What is a reward model in RLHF?",
]

# (query, related passage, unrelated passage): hand-written for threshold calibration hints only.
PAIRS = [
    ("Why scale attention scores by 1/sqrt(d_k)?",
     "Dividing the dot products by the square root of the key dimension keeps their variance near one, so "
     "the softmax does not saturate and gradients remain useful.",
     "The cafeteria opens at eight and serves breakfast until half past ten on weekdays."),
    ("What does temperature do when sampling from a language model?",
     "Temperature rescales the logits before the softmax: higher values flatten the distribution and make "
     "sampled text more random, lower values make it more deterministic.",
     "Photosynthesis converts light energy into chemical energy stored in glucose."),
    ("How is a reward model trained in RLHF?",
     "Human annotators compare pairs of model responses, and a reward model is trained to predict which "
     "response they prefer.",
     "Positional encodings add information about token order to the input embeddings."),
    ("What is the context window of a transformer?",
     "The context window is the maximum number of tokens the model can attend to in a single forward pass.",
     "Gradient descent updates parameters in the direction that reduces the loss."),
]


def rss_peak_mb() -> float:
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0  # Linux: KiB


def rss_now_mb() -> float:
    try:
        with open("/proc/self/status", encoding="utf-8") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) / 1024.0
    except OSError:
        pass
    return float("nan")


def read_cgroup(name: str):
    for path in (f"/sys/fs/cgroup/{name}",):
        try:
            with open(path, encoding="utf-8") as f:
                return f.read().strip()
        except OSError:
            continue
    return None


def pct(values, q):
    s = sorted(values)
    k = max(0, min(len(s) - 1, round(q * (len(s) - 1))))
    return s[k]


def chunk_words(pages: list[str], words: int, overlap: int) -> list[str]:
    """Page-sequential word windows (same shape as the real chunker: ~words per chunk, overlap)."""
    tokens = " ".join(pages).split()
    step = max(1, words - overlap)
    return [" ".join(tokens[i:i + words]) for i in range(0, max(1, len(tokens) - overlap), step)]


def cosine(a, b) -> float:
    import numpy as np
    return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b)))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache-dir", default=os.environ.get("FASTEMBED_CACHE_PATH", "/opt/models"))
    ap.add_argument("--pages", type=int, default=50)
    ap.add_argument("--words-per-page", type=int, default=450)
    ap.add_argument("--chunk-words", type=int, default=350, help="~460 tokens: below bge-small's 512-token limit")
    ap.add_argument("--overlap-words", type=int, default=75)
    ap.add_argument("--batch-size", type=int, default=8)
    ap.add_argument("--threads", type=int, default=1)
    ap.add_argument("--query-runs", type=int, default=30)
    ap.add_argument("--label", default="")
    args = ap.parse_args()

    out: dict = {"label": args.label, "model": MODEL, "params": vars(args), "phases": {}}
    ph = out["phases"]

    t = time.perf_counter()
    from fastembed import TextEmbedding
    import fastembed
    import onnxruntime
    ph["import"] = {"s": time.perf_counter() - t, "rss_peak_mb": rss_peak_mb()}

    t = time.perf_counter()
    kwargs = dict(model_name=MODEL, cache_dir=args.cache_dir, threads=args.threads)
    try:
        model = TextEmbedding(**kwargs, local_files_only=True)  # never download at runtime
    except TypeError:  # older fastembed without local_files_only
        model = TextEmbedding(**kwargs)
    ph["load"] = {"s": time.perf_counter() - t, "rss_peak_mb": rss_peak_mb(), "rss_now_mb": rss_now_mb()}

    t = time.perf_counter()
    first = next(iter(model.embed([QUERY_PREFIX + QUERIES[0]])))
    ph["first_query"] = {"s": time.perf_counter() - t, "rss_peak_mb": rss_peak_mb()}
    out["dim"] = int(len(first))
    out["cold_start_s"] = ph["import"]["s"] + ph["load"]["s"] + ph["first_query"]["s"]
    out["process_start_to_ready_s"] = time.perf_counter() - T0

    lat = []
    for i in range(args.query_runs):
        q = QUERY_PREFIX + QUERIES[i % len(QUERIES)] + ("" if i < len(QUERIES) else f" (variant {i})")
        t = time.perf_counter()
        next(iter(model.embed([q])))
        lat.append(time.perf_counter() - t)
    ph["query"] = {"n": len(lat), "p50_s": statistics.median(lat), "p95_s": pct(lat, 0.95),
                   "max_s": max(lat), "mean_s": statistics.fmean(lat), "rss_peak_mb": rss_peak_mb()}

    from synthetic_pdf import make_pdf
    import pypdf

    pdf = make_pdf(pages=args.pages, words_per_page=args.words_per_page)
    t = time.perf_counter()
    reader = pypdf.PdfReader(io.BytesIO(pdf))
    pages = [p.extract_text() or "" for p in reader.pages]
    t_parse = time.perf_counter() - t
    t = time.perf_counter()
    chunks = chunk_words(pages, args.chunk_words, args.overlap_words)
    t_chunk = time.perf_counter() - t
    t = time.perf_counter()
    n_vec = sum(1 for _ in model.embed(chunks, batch_size=args.batch_size))
    t_embed = time.perf_counter() - t
    ph["ingest"] = {"pdf_bytes": len(pdf), "pages": len(pages), "words": sum(len(p.split()) for p in pages),
                    "chunks": len(chunks), "vectors": n_vec, "parse_s": t_parse, "chunk_s": t_chunk,
                    "embed_s": t_embed, "total_s": t_parse + t_chunk + t_embed,
                    "chunks_per_s": n_vec / t_embed if t_embed else None, "rss_peak_mb": rss_peak_mb()}

    sims = []
    for q, rel, unrel in PAIRS:
        qv = next(iter(model.embed([QUERY_PREFIX + q])))
        rv, uv = list(model.embed([rel, unrel]))
        sims.append({"related": round(cosine(qv, rv), 4), "unrelated": round(cosine(qv, uv), 4)})
    out["similarity_calibration"] = {
        "pairs": sims,
        "related_min": min(s["related"] for s in sims), "unrelated_max": max(s["unrelated"] for s in sims),
    }

    out["rss_peak_mb"] = rss_peak_mb()
    peak = read_cgroup("memory.peak")
    out["cgroup"] = {"memory.max": read_cgroup("memory.max"), "cpu.max": read_cgroup("cpu.max"),
                     "memory.peak_mb": int(peak) / 2**20 if peak and peak.isdigit() else None}
    out["env"] = {"python": platform.python_version(), "machine": platform.machine(),
                  "fastembed": getattr(fastembed, "__version__", "?"), "onnxruntime": onnxruntime.__version__,
                  "pypdf": pypdf.__version__, "cpu_count": os.cpu_count()}
    out["total_runtime_s"] = time.perf_counter() - T0
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
