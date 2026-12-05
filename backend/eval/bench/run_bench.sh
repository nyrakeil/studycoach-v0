#!/usr/bin/env bash
# Owner: B. B-003: build the benchmark image and run it under Render-free-tier limits.
# Usage (from the repo root):  bash backend/eval/bench/run_bench.sh [label]
# Writes backend/eval/results/b003_embeddings_<config>.json. Needs Docker; no secrets, no network at runtime.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"     # backend/
IMG=studycoach-bench-emb
OUT="$ROOT/eval/results"
mkdir -p "$OUT"

docker build -q -f "$ROOT/eval/bench/Dockerfile" -t "$IMG" "$ROOT/eval" >/dev/null

run() {  # name, docker resource flags..., -- bench args...
  local name="$1"; shift
  local flags=() args=()
  while [[ $# -gt 0 && "$1" != "--" ]]; do flags+=("$1"); shift; done
  [[ "${1:-}" == "--" ]] && shift
  args=("$@")
  local start end
  start=$(date +%s%N)
  docker run --rm --network=none "${flags[@]}" "$IMG" --label "$name" "${args[@]}" > "$OUT/b003_embeddings_${name}.json"
  end=$(date +%s%N)
  echo "$name: wall (docker run incl. container start) $(( (end - start) / 1000000 )) ms -> $OUT/b003_embeddings_${name}.json"
}

# Render free tier: 512 MB RAM (no swap), 0.1 CPU.
run render_free_512m_0.1cpu --memory=512m --memory-swap=512m --cpus=0.1 -- --batch-size 8
# Same memory, one full CPU: shows how much of the time is CPU throttling.
run baseline_512m_1cpu --memory=512m --memory-swap=512m --cpus=1 -- --batch-size 8
# Memory-lean ingestion: one chunk per ONNX call (lower activation peak, same CPU work).
run render_free_512m_0.1cpu_batch1 --memory=512m --memory-swap=512m --cpus=0.1 -- --batch-size 1
