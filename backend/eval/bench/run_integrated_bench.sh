#!/usr/bin/env bash
# Owner: B. Integrated memory benchmark (INTEGRATION_PLAN §8.1), LOCAL DOCKER ONLY.
# A's bench/Dockerfile (built from `git archive HEAD:backend`: tracked files only, so no .env,
# venv or local course PDFs enter the image) + eval/bench/integrated.Dockerfile (models cached).
# Runs at --memory=512m --memory-swap=512m --cpus=0.1 against a throwaway pgvector container on a
# private Docker network (no published DB port). Never touches the dev DB, other local DBs or production.
#   bash backend/eval/bench/run_integrated_bench.sh          # VARIANTS="baseline" by default
#   VARIANTS="arena_off bge_int8 minilm" bash backend/eval/bench/run_integrated_bench.sh
set -euo pipefail
cd "$(dirname "$0")/../.."          # backend/

PY="${PY:-.venv/Scripts/python}"; [ -x "$PY" ] || PY=".venv/bin/python"
BASE_IMG=studycoach-bench; IMG=studycoach-integrated-bench
NET=studycoach-intbench-net; DB=studycoach-intbench-db; APP=studycoach-intbench-run
PORT="${BENCH_PORT:-18010}"; LABEL="${LABEL:-local_512m_0.1cpu}"; VARIANTS="${VARIANTS:-baseline}"
export BENCH_TOKEN="$("$PY" -c 'import secrets; print(secrets.token_urlsafe(24))')"
DB_URL="postgresql://postgres:bench@${DB}:5432/postgres"

cleanup() { docker rm -f "$APP" "$DB" >/dev/null 2>&1 || true; docker network rm "$NET" >/dev/null 2>&1 || true; }
trap cleanup EXIT

CTX="$(mktemp -d)"; trap 'cleanup; rm -rf "$CTX"' EXIT
git -C "$(git rev-parse --show-toplevel)" archive --format=tar HEAD:backend | tar -x -C "$CTX"   # tracked files only (run from the repo root: in a subdir git archive keeps only that subtree)
docker build -q -f "$CTX/bench/Dockerfile" -t "$BASE_IMG" "$CTX" >/dev/null
docker build -q -f eval/bench/integrated.Dockerfile --build-arg BASE="$BASE_IMG" -t "$IMG" eval/bench >/dev/null
echo "image: $(docker image inspect -f '{{.Id}}' "$IMG" | cut -c1-19) from HEAD $(git rev-parse --short HEAD)"

docker network create "$NET" >/dev/null 2>&1 || true
docker rm -f "$DB" >/dev/null 2>&1 || true
docker run -d --name "$DB" --network "$NET" -e POSTGRES_PASSWORD=bench pgvector/pgvector:pg17 >/dev/null
for _ in $(seq 1 60); do docker exec "$DB" pg_isready -U postgres -q && break; sleep 1; done
sleep 3
# schema 0001-0006 + taxonomy, in an unconstrained container (setup is not part of the measurement)
docker run --rm --network "$NET" -e BENCH_ENABLE=1 -e ENVIRONMENT=bench -e DATABASE_URL="$DB_URL" \
  -e ANTHROPIC_API_KEY= "$IMG" python -m eval.bench.setup_db

for V in $VARIANTS; do
  echo "=== $V"
  docker rm -f "$APP" >/dev/null 2>&1 || true
  docker exec "$DB" psql -U postgres -q -c "TRUNCATE documents CASCADE; TRUNCATE assessments CASCADE; \
    TRUNCATE misconception_observations, learner_misconception_stats, unverified_observations, agent_traces CASCADE;" >/dev/null
  docker run -d --name "$APP" --network "$NET" --memory=512m --memory-swap=512m --cpus=0.1 \
    -p "127.0.0.1:${PORT}:8000" -e BENCH_ENABLE=1 -e BENCH_TOKEN -e BENCH_VARIANT="$V" -e ENVIRONMENT=bench \
    -e DATABASE_URL="$DB_URL" -e ANTHROPIC_API_KEY= "$IMG" >/dev/null
  rc=0; "$PY" -m eval.bench.integrated_driver --base "http://127.0.0.1:${PORT}" --variant "$V" --label "$LABEL" || rc=$?
  OOM=$(docker inspect -f '{{.State.OOMKilled}}' "$APP"); RUN=$(docker inspect -f '{{.State.Running}}' "$APP")
  EXIT=$(docker inspect -f '{{.State.ExitCode}}' "$APP")
  echo "oom_killed=$OOM running=$RUN exit=$EXIT driver_rc=$rc"
  "$PY" - "$V" "$LABEL" "$OOM" "$RUN" "$EXIT" <<'PY'
import json, sys, pathlib
v, label, oom, running, code = sys.argv[1:]
p = pathlib.Path("eval/results") / f"integrated_{v}_{label}.json"
d = json.loads(p.read_text(encoding="utf-8"))
d["container"] = {"oom_killed": oom == "true", "running_at_end": running == "true", "exit_code": int(code)}
d["within_budget"] = bool(d.get("within_budget")) and oom != "true" and running == "true"
p.write_text(json.dumps(d, indent=2), encoding="utf-8")
PY
  docker logs --tail 5 "$APP" 2>&1 | sed 's/^/  log: /'
done
