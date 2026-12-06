#!/usr/bin/env bash
# Owner: B. Whole-app memory benchmark (B-003 rerun) under emulated Render free-tier limits.
# Run from the repo root or backend/:  bash backend/eval/bench/run_app_bench.sh
# VARIANTS="baseline arena_off" to choose; results -> backend/eval/results/b003_app_<variant>_<label>.json
#
# Uses its own throwaway pgvector container on a private Docker network (no published DB port);
# never touches the dev DB (54332), the PromptRank DB (54322) or production.
set -euo pipefail
cd "$(dirname "$0")/../.."          # backend/

PY="${PY:-.venv/Scripts/python}"; [ -x "$PY" ] || PY=".venv/bin/python"
IMG=studycoach-app-bench; NET=studycoach-bench-net; DB=studycoach-bench-db; APP=studycoach-app-bench-run
PORT="${BENCH_PORT:-18000}"; LABEL="${LABEL:-local_512m_0.1cpu}"
VARIANTS="${VARIANTS:-baseline arena_off bge_int8 minilm}"
export BENCH_TOKEN="$("$PY" -c 'import secrets; print(secrets.token_urlsafe(24))')"
DB_URL="postgresql://postgres:bench@${DB}:5432/postgres"

cleanup() { docker rm -f "$APP" "$DB" >/dev/null 2>&1 || true; docker network rm "$NET" >/dev/null 2>&1 || true; }
trap cleanup EXIT

DOCKER_BUILDKIT=1 docker build -q -f eval/bench/app.Dockerfile -t "$IMG" . >/dev/null
docker network create "$NET" >/dev/null 2>&1 || true
docker rm -f "$DB" >/dev/null 2>&1 || true
docker run -d --name "$DB" --network "$NET" -e POSTGRES_PASSWORD=bench pgvector/pgvector:pg17 >/dev/null
for _ in $(seq 1 60); do docker exec "$DB" pg_isready -U postgres -q && break; sleep 1; done
sleep 3
# schema + taxonomy once, in an unconstrained container (keeps setup out of the measured process)
docker run --rm --network "$NET" -e BENCH_ENABLE=1 -e ENVIRONMENT=bench -e DATABASE_URL="$DB_URL" \
  -e ANTHROPIC_API_KEY= "$IMG" python -m eval.bench.setup_db

for V in $VARIANTS; do
  echo "=== $V"
  docker rm -f "$APP" >/dev/null 2>&1 || true
  docker run -d --name "$APP" --network "$NET" --memory=512m --memory-swap=512m --cpus=0.1 \
    -p "127.0.0.1:${PORT}:8000" -e BENCH_ENABLE=1 -e BENCH_TOKEN -e BENCH_VARIANT="$V" -e ENVIRONMENT=bench \
    -e DATABASE_URL="$DB_URL" -e ANTHROPIC_API_KEY= "$IMG" >/dev/null
  "$PY" -m eval.bench.app_bench_driver --base "http://127.0.0.1:${PORT}" --variant "$V" --label "$LABEL" || true
  echo "oom_killed=$(docker inspect -f '{{.State.OOMKilled}}' "$APP") exit=$(docker inspect -f '{{.State.ExitCode}}' "$APP") running=$(docker inspect -f '{{.State.Running}}' "$APP")"
  docker logs --tail 5 "$APP" 2>&1 | sed 's/^/  log: /'
done
