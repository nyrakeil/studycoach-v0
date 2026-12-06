# Development environment

Applies to both developers. Never commit `.env` files, and never paste real keys into docs, issues or chats with AI tools. **The repository is public.**

## 1. Prerequisites

- Python **3.12** (Render runs 3.12.8 per `backend/runtime.txt`; 3.13 also works locally).
- Node.js 20+ and npm.
- Git, plus the GitHub CLI (`gh`) if you want to open PRs from the terminal.
- For the dev database, one of:
  - Docker, for local Postgres with pgvector (recommended);
  - a separate **free** Supabase project. Don't create paid resources.

## 2. Backend

```bash
cd backend
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt       # app deps + pytest
cp .env.example .env                      # then fill in values locally
python -m pytest                          # offline tests, no key or DB needed
uvicorn main:app --reload --port 8000     # http://127.0.0.1:8000/docs
```

`app/config.py` reads `.env` from the current directory, so start uvicorn from `backend/`.

### Backend environment variables (`backend/.env`)

| Variable | Required | Status | Notes |
|---|---|---|---|
| `DATABASE_URL` | yes | existing | **Dev database**, not production. `postgresql://…` is rewritten to `postgresql+psycopg://` |
| `ANTHROPIC_API_KEY` | for LLM features | existing | Without it, v0 returns deterministic fallbacks |
| `ANTHROPIC_MODEL` | no | existing on `develop` | Default `claude-sonnet-5-5`. Empty means the default. Unknown models get minimal parameters |
| `ENVIRONMENT` | no | existing | `development` / `production` |
| `DEMO_USER_ID` | no | existing | v0 demo helper. In v1, the Supabase user ID of the demo account (used by the reset script) |
| `SUPABASE_URL` | v1 auth | **implemented (A-012)** | `https://<project-ref>.supabase.co`, used for `iss` and the JWKS. Unset → v1 endpoints return 503 |
| `SUPABASE_JWT_AUDIENCE` | no | implemented | Default `authenticated` |
| ~~`SUPABASE_JWT_ALGORITHMS`, `SUPABASE_JWT_SECRET`~~ | — | dropped (D-027) | The project uses ES256 via JWKS; HS256 is never accepted, so no secret is configured |
| `CORS_ALLOWED_ORIGINS` | yes in production | **implemented (A-013)** | Comma-separated exact origins. Default `http://localhost:3000,http://127.0.0.1:3000`. **Render must list the production frontend origin before the next deploy** (A-006) |
| `CORS_ALLOWED_ORIGIN_REGEX` | no | implemented | Full-match regex for preview origins, e.g. one Vercel project's preview URLs |
| `LEGACY_V0_ROUTES_ENABLED` | no | planned (A-034) | `true` until cutover |
| `RATE_LIMIT_LEARN_PER_10MIN`, `RATE_LIMIT_SUBMISSIONS_PER_10MIN`, `RATE_LIMIT_UPLOADS_PER_DAY` | no | **implemented (A-019)** | Defaults 20 / 20 / 10 per user |
| `EMBEDDING_PROVIDER`, `EMBEDDING_MODEL` | v1 RAG | planned (B-013) | e.g. `fastembed` / `Xenova/bge-small-en-v1.5-int8` (default, D-049); download at build with `python -m app.knowledge.fetch_model` |

## 3. Frontend

```bash
cd studycoach-frontend
npm ci
cp .env.example .env.local                # then fill in values locally
npm run dev                               # http://localhost:3000
npx tsc --noEmit && npm run build         # must pass before a PR
```

| Variable | Notes |
|---|---|
| `NEXT_PUBLIC_API_BASE_URL` | `http://127.0.0.1:8000` locally |
| `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY` | The anon key is public by design. **Never** put the service-role key in a `NEXT_PUBLIC_*` variable |
| `NEXT_PUBLIC_DEMO_MODE`, `NEXT_PUBLIC_DEMO_USER_ID` | v0 only; removed with the password demo account (A-014) |

API types (S-006): after changing any backend route or response model, run

```bash
cd backend && .venv/bin/python scripts/export_openapi.py   # writes backend/openapi.json (offline, no .env)
cd ../studycoach-frontend && npm run gen:api               # regenerates lib/api-types.ts
```

and commit both files. CI fails if either is stale. Import types from `lib/api-types.ts` (`components["schemas"]["..."]`); don't hand-write duplicates.

Sign-in (A-014): password demo account or magic link via Supabase Auth. `lib/api.ts` sends `Authorization: Bearer <access token>` whenever a session exists; a 401 from `/api/v1/*` redirects to `/login`. The old random-UUID demo mode is gone.

Known lint debt: `npm run lint` fails on v0 pages (11 × `no-explicit-any`, X-007). Don't add new errors.

## 4. Development database

Use a **separate development database** for migrations and experiments. Never run migrations or test data against production.

### Option A — local Postgres with pgvector (recommended)

```bash
# Port 55432: 54322 is the Supabase CLI's local DB port (`supabase start`), so we avoid it.
docker run -d --name studycoach-db -p 55432:5432 \
  -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=studycoach pgvector/pgvector:pg17
# backend/.env:
# DATABASE_URL=postgresql://postgres:postgres@127.0.0.1:55432/studycoach
```

Auth still comes from the Supabase project. Tokens are verified against its JWKS, and user IDs are just UUIDs in the local DB.

### Option B — free Supabase dev project

Create a second free Supabase project (the user does this; don't create paid resources) and enable `vector` under Database → Extensions. Then use its connection string and its Auth.

## 5. Migrations (A-009)

```bash
cd backend
alembic upgrade head          # dev DB only (DATABASE_URL from backend/.env)
alembic downgrade base        # verify reversibility
alembic upgrade head
alembic upgrade head --sql    # render SQL without connecting
```

- Config: `backend/alembic.ini`, `backend/migrations/`. The URL comes from `DATABASE_URL` through the app settings; it is never stored in `alembic.ini` or printed.
- New revision: `alembic revision -m "<name>" --rev-id 000N` with the pre-assigned ID and `down_revision` from [DATABASE_SCHEMA §6](DATABASE_SCHEMA.md#6-migration-ordering-and-ownership). Fill in the `Owner:` line.
- **Production guard:** with `ENVIRONMENT=production`, `env.py` refuses everything except `alembic stamp` unless `ALEMBIC_CONFIRM_PRODUCTION=yes` is set. Production steps (backup, `stamp 0001`, `upgrade head`) need explicit approval (S-047).

## 5a. Memory benchmark in the Render envelope (A-036, D-025)

```bash
cd backend && bash bench/measure_rss.sh
```

Builds `bench/Dockerfile` (benchmark only, never deployed) and runs the backend with `--memory=512m --memory-swap=512m --cpus=0.1`, the Render free instance's limits (D-024). Prints cold start, `VmHWM`/`VmRSS` of the server process and the cgroup peak. B-003 extends it with embedding and ingestion workloads. Budget: whole-backend peak ≤ **358 MB**. Never benchmark on the production service.

## 6. Seed data (after B-010)

```bash
python scripts/load_taxonomy.py --course llm      # idempotent; validates IDs and acyclic prerequisites
```

Course PDFs for demos and evaluation are kept **outside the repository** (D-016). Record their filenames and SHA-256 hashes in `eval/datasets/README.md`.

## 7. Tests

| Command | What it covers |
|---|---|
| `cd backend && python -m pytest` | Offline backend tests (LLM HTTP mocked, DB mocked). `tests/conftest.py` sets placeholder env and **never reads `.env`** |
| `TEST_DATABASE_URL=postgresql://postgres:postgres@127.0.0.1:55432/studycoach_test python -m pytest` | Migration chain, memory/trace services and (after the merge) B's DB tests on a real Postgres. **Disposable database only**: the tests drop and downgrade schema. `tests/db_safety.py` refuses to run unless the host is local (or CI's `postgres` service), the database name contains `test` or `ci`, and the URL names no hosted provider (D-045). Skipped when the variable is unset |
| `cd studycoach-frontend && npx tsc --noEmit && npm run build` | Frontend type check + build |
| CI (`.github/workflows/ci.yml`, A-008) | Backend pytest (with a pgvector Postgres service, so the migration tests run) and frontend `tsc` + build, on PRs to `develop`/`main` and pushes to `develop` and `feature/**`. Lint is not a gate yet (X-007) |

To create the disposable test DB in the Option A container: `docker exec studycoach-db createdb -U postgres studycoach_test`.

Live API checks (real Anthropic calls) run only for explicit verification or evaluation. Keep them few, and record the token usage in TASK_BOARD or the evaluation results.

## 8. Daily sync commands

```bash
git fetch origin
git switch feature/<your-branch>
git merge origin/develop          # no rebase, no force-push
cd backend && python -m pytest
```

## 9. Local demo (StudyCoach 1.0)

Local only: local Postgres (§4 Option A), Supabase **Auth** for sign-in, your own `ANTHROPIC_API_KEY`. No production data or deployment involved.

1. **Database**: start the §4 Option A container. In `backend/.env`, set `DATABASE_URL=postgresql://postgres:postgres@127.0.0.1:55432/studycoach` plus `SUPABASE_URL`, `ANTHROPIC_API_KEY` and `ANTHROPIC_MODEL`. Leave `ENVIRONMENT` unset.
2. **Frontend**: in `studycoach-frontend/.env.local`, set `NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8000` and the project's `NEXT_PUBLIC_SUPABASE_URL` / `NEXT_PUBLIC_SUPABASE_ANON_KEY`.
3. **Run both**: `cd backend && uvicorn main:app --port 8000`, then `cd studycoach-frontend && npm run dev`. Open http://localhost:3000 and sign in. Your user id is under Supabase → Authentication → Users.
4. **Course material**: put the course PDFs in `backend/eval/private/pdfs/` (gitignored; files listed in `eval/datasets/retrieval.yaml`, e.g. `attention.pdf` = arXiv 1706.03762v7). Then run:
   ```bash
   cd backend && python scripts/demo_setup.py --user-id <your-user-id>
   ```
   This runs migrations, loads the `llm` taxonomy and ingests the PDFs through the real pipeline. It is idempotent and refuses any non-local `DATABASE_URL` or `ENVIRONMENT=production`. Alternatively, upload PDFs on the **Knowledge** page.
5. **Central demo** (on the **Learn** page): use a **fresh demo account** so the first and second occurrences really are the first and second. Ask *"Why are the attention scores QK^T divided by sqrt(d_k)?"* and answer *"It is only there to make attention faster to compute."*
   - **1st** (first occurrence): confirmed misconception "Scaling by √dₖ is for speed" with cited sources, recorded occurrences 1, intervention **Explain and check**. Don't answer the check question yet: a wrong check answer is itself a recorded occurrence.
   - Click **Answer again** (same text, new request). **2nd** (recurrence, read from persisted memory): occurrences 2, intervention **Targeted contrast**.
   - Then answer the check question: verdict, feedback and the mastery update. With fewer than 3 graded answers on the concept (`insufficient_evidence`, `MIN_OBSERVATIONS = 3`) the page says "Not enough evidence yet" and shows the BKT value only as a provisional internal number. From 3 graded answers on, the state is `learning`; `mastered` additionally needs p ≥ 0.85 and answers on at least 2 different questions.
   - **Profile**: misconception with its occurrences (Learn answers and wrong check answers), mastery, recent attempts with trace links. **Inspector** (header, or "How the coach decided") shows every step with the technical IDs.
6. **CLI backup** (no browser): `python scripts/demo_setup.py --user-id <id> --skip-ingest --run-recurrence-demo` runs the same two requests through the real learn path, with live LLM calls. These attempts are **seeded demo history**: the IDs are printed and saved to `eval/private/demo_seed.json`, and the traces carry `request_id=demo-seed`. To start from a clean history, use a fresh demo account or a fresh local DB.

Verified 2026-12-06 on a scratch local DB with `attention.pdf` and fastembed BGE-small: run 1 → `explain_and_check` (count 1), run 2 → `targeted_contrast` (count 2). That took 6 LLM calls, 37,296 input and 2,654 output tokens, and about 43 s including ingestion.

**Embedding model (D-049, since PR #5):** the default is `Xenova/bge-small-en-v1.5-int8`. Retrieval only reads chunks whose `embedding_model` matches the configured model, so documents ingested before PR #5 (with `BAAI/bge-small-en-v1.5`) look like "no course evidence" until they are re-embedded or re-ingested. Either delete and re-upload them on the Knowledge page, or set `EMBEDDING_MODEL=BAAI/bge-small-en-v1.5` in `backend/.env` to keep the old vectors. Take a `pg_dump` before changing local data.

Nothing in the demo is hardcoded: diagnosis and explanation come from the model, while routing, memory and mastery come from the deterministic code. A low-confidence or ungrounded diagnosis is deliberately **not** recorded, so with other wording the first run may not confirm.
