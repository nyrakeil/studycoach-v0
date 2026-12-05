#!/usr/bin/env bash
# backend/bench/measure_rss.sh (A-036, D-025)
# Builds the benchmark image, runs it inside the Render free-tier envelope
# (512 MB RAM, no swap, 0.1 CPU), drives a few requests and prints the container's
# peak memory and the uvicorn process's VmHWM/VmRSS. B extends it for embeddings (B-003).
# Usage: bash bench/measure_rss.sh   (from backend/)
set -euo pipefail
IMG=studycoach-bench NAME=studycoach-bench PORT=18000
docker build -q -f bench/Dockerfile -t "$IMG" . >/dev/null
docker rm -f "$NAME" >/dev/null 2>&1 || true
start=$(date +%s)
docker run -d --name "$NAME" --memory=512m --memory-swap=512m --cpus=0.1 -p 127.0.0.1:$PORT:8000 "$IMG" >/dev/null
until curl -sf "http://127.0.0.1:$PORT/health" >/dev/null; do sleep 0.5; done
echo "cold_start_s=$(( $(date +%s) - start ))"
for i in $(seq 1 20); do
  curl -s -o /dev/null "http://127.0.0.1:$PORT/health"
  curl -s -o /dev/null "http://127.0.0.1:$PORT/openapi.json"
  curl -s -o /dev/null -H "Authorization: Bearer x.y.z" "http://127.0.0.1:$PORT/api/v1/me"
done
docker exec "$NAME" sh -c 'grep -E "VmHWM|VmRSS" /proc/1/status'
docker exec "$NAME" sh -c 'cat /sys/fs/cgroup/memory.peak 2>/dev/null | awk "{printf \"cgroup_memory_peak_mb=%.1f\n\", \$1/1048576}"' || true
docker rm -f "$NAME" >/dev/null
