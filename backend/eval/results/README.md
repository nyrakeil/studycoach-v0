# Results

Every results file is committed together with the code that produced it (BLUEPRINT §11). Nothing here is
hand-edited.

## B-003 embedding benchmark (`b003_embeddings_*.json`)

Produced by `bash backend/eval/bench/run_bench.sh` (image `backend/eval/bench/Dockerfile`: Python 3.12.8,
fastembed 0.9.1, onnxruntime 1.32.0, model cached at build time, `--network=none` at runtime) on a developer
machine running Docker Desktop (Linux VM, cgroup v2). It **emulates** the Render free tier with
`--memory=512m --memory-swap=512m --cpus=0.1`. It is not a measurement on Render itself; confirming on a
throwaway free Render service is pending (B-003). One run per configuration (n=1), so treat timings as
indicative. The 50-page PDF is synthetic (450 words/page, 83 chunks of ~350 words).

| Config | Cold start | RSS after load | Query p50 / p95 (n=30) | 50-page ingest (embed) | Peak RSS (ru_maxrss) | cgroup memory.peak |
|---|---|---|---|---|---|---|
| 512 MB, 0.1 CPU, batch 8 | 11.7 s | 264 MB | 0.195 / 0.292 s | 314.8 s | **493 MB** | 450 MB |
| 512 MB, 0.1 CPU, **batch 1** | 10.8 s | 252 MB | 0.103 / 0.197 s | **244.4 s** | **277 MB** | 235 MB |
| 512 MB, 1 CPU, batch 8 | 1.3 s | 252 MB | 0.016 / 0.018 s | 27.2 s | 464 MB | 422 MB |

Similarity check (4 hand-written pairs, BGE query prefix): related 0.61–0.73, unrelated 0.31–0.57.
Retrieval thresholds of 0.55 would accept unrelated text; see D-031 #4 and D-033.
