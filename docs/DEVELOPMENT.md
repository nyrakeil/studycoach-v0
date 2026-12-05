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
| `SUPABASE_URL` | v1 auth | planned (A-012) | `https://<project-ref>.supabase.co`, used for `iss` and JWKS |
| `SUPABASE_JWT_AUDIENCE` | no | planned | Default `authenticated` |
| `SUPABASE_JWT_ALGORITHMS` | v1 auth | planned | e.g. `ES256` or `RS256`; `HS256` only for a legacy secret project (S-002) |
| `SUPABASE_JWT_SECRET` | only if HS256 | planned | Legacy shared secret. Leave unset with JWKS |
| `CORS_ALLOWED_ORIGINS` | v1 | planned (A-013) | Comma-separated, e.g. `http://localhost:3000,https://studycoach-v0-p294.vercel.app` |
| `LEGACY_V0_ROUTES_ENABLED` | no | planned (A-034) | `true` until cutover |
| `RATE_LIMIT_LEARN_PER_10MIN`, `RATE_LIMIT_UPLOADS_PER_DAY` | no | planned (A-019) | Defaults 20 / 10 |
| `EMBEDDING_PROVIDER`, `EMBEDDING_MODEL` | v1 RAG | planned (B-013) | e.g. `fastembed` / `BAAI/bge-small-en-v1.5` (D-007) |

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

API types (planned, S-006): `npm run gen:api` regenerates `lib/api-types.ts` from `http://127.0.0.1:8000/openapi.json`.

Known lint debt: `npm run lint` fails on v0 pages (12 × `no-explicit-any`, X-007). Don't add new errors.

## 4. Development database

Use a **separate development database** for migrations and experiments. Never run migrations or test data against production.

### Option A — local Postgres with pgvector (recommended)

```bash
docker run -d --name studycoach-db -p 54322:5432 \
  -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=studycoach pgvector/pgvector:pg16
# backend/.env:
# DATABASE_URL=postgresql://postgres:postgres@127.0.0.1:54322/studycoach
```

Auth still comes from the Supabase project. Tokens are verified against its JWKS, and user IDs are just UUIDs in the local DB.

### Option B — free Supabase dev project

Create a second free Supabase project (the user does this; don't create paid resources) and enable `vector` under Database → Extensions. Then use its connection string and its Auth.

## 5. Migrations (after A-009)

```bash
cd backend
alembic upgrade head          # dev DB only
alembic downgrade 0001        # verify reversibility
alembic upgrade head
```

Revision order and owners: [DATABASE_SCHEMA §6](DATABASE_SCHEMA.md#6-migration-ordering-and-ownership). Production steps (backup, `stamp 0001`, `upgrade head`) need explicit approval (S-047).

## 6. Seed data (after B-010)

```bash
python scripts/load_taxonomy.py --course llm      # idempotent; validates IDs and acyclic prerequisites
```

Course PDFs for demos and evaluation are kept **outside the repository** (D-016). Record their filenames and SHA-256 hashes in `eval/datasets/README.md`.

## 7. Tests

| Command | What it covers |
|---|---|
| `cd backend && python -m pytest` | Offline backend tests (LLM HTTP mocked, DB mocked). `tests/conftest.py` sets placeholder env and **never reads `.env`** |
| `cd studycoach-frontend && npx tsc --noEmit && npm run build` | Frontend type check + build |
| CI (A-008) | Both of the above on every PR to `develop` and `main` |

Live API checks (real Anthropic calls) run only for explicit verification or evaluation. Keep them few, and record the token usage in TASK_BOARD or the evaluation results.

## 8. Daily sync commands

```bash
git fetch origin
git switch feature/<your-branch>
git merge origin/develop          # no rebase, no force-push
cd backend && python -m pytest
```
