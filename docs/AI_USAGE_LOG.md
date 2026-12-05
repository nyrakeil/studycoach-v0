# AI usage log

The assignment requires accurate disclosure of AI assistance. Each developer records **their own** usage in their own section, at the time of use. Don't backfill from memory without marking the entry as reconstructed, and **never invent entries**.

## How to record an entry

| Field | What to write |
|---|---|
| Date | YYYY-MM-DD |
| Tool / model | e.g. Claude Code (Claude Opus 5.5), claude.ai, Copilot |
| Purpose | What you asked the AI to do |
| Affected components | Files, modules, docs, datasets |
| AI output used | Code / text / design / tests / analysis, and roughly how much |
| Human verification | What *you* checked: read the diff, ran tests (which), compared against docs, manual test. Write "pending" if not yet done |
| Commit(s) | Hash or PR |

Rules:

- Evaluation labels used as gold data must be produced by humans. If an AI suggested labels, say so, and say how they were reviewed.
- Product features that call Claude at runtime (diagnosis, grading, etc.) are part of the system, not "assistance". Document them in the BLUEPRINT, not here.
- Write "pending" in Human verification until you have actually reviewed the work.

## Developer A (`nyrakeil`)

| Date | Tool / model | Purpose | Affected components | AI output used | Human verification | Commit(s) |
|---|---|---|---|---|---|---|
| 2026-12-05 | Claude Code (Claude Opus 5.5) | Diagnose the production 404 (retired model); migrate to `claude-sonnet-5-5` with `ANTHROPIC_MODEL`, per-model parameters and `stop_reason` handling; write offline tests | `backend/app/config.py`, `routes_coach.py`, `routes_orchestrate.py`, `services/claude_*.py`, `drill_service.py`, `orchestrator_service.py`, `backend/tests/` | Code and tests (AI-written); model and parameter facts checked against Anthropic docs by the AI | Developer A asked for the migration to be included in the shared foundation. Line-by-line human review of the diff: **pending**. Live API check run by the AI at the developer's request: passed (TASK_BOARD A-005) | `6b5a290` |
| 2026-12-05 | Claude Code (Claude Opus 5.5) | Inspect the repository; verify the audit findings; write the workspace documentation (blueprint, architecture, contracts, schema, task board, decisions, development guide, CLAUDE.md); set up branches and tags | `CLAUDE.md`, `docs/*`, `.env.example` files, Git branches and tags | Documentation drafts (AI-written) incorporating Developer B's audit and refinements | **Pending** human review by A and B (B-001, S-004) | workspace docs commit on `develop` |
| 2026-12-05 | Claude Code (Claude Opus 5.5) | A-002/A-003: stop persisting fallback diagnoses; hide old fallback rows on read; v0 error handling without leaks | `orchestrator_service.py`, `memory_service.py`, `drill_service.py`, `routes_*.py`, `main.py`, `database.py`, `tests/test_v0_hardening.py`, docs | Code, tests and doc updates (AI-written) | Offline pytest run by the AI (88 passed). Human review of the diff: **pending** | A-002/A-003 commit on `feature/intelligence-engine` |
| 2026-12-05 | Claude Code (Claude Opus 5.5) | S-002 public-endpoint platform checks (JWKS, anon-key RLS count probe, Vercel deployments); S-003 contracts and A stubs; A-020 intervention policy | `docs/DECISIONS.md` D-022, `app/contracts/*`, `app/stubs/*`, `app/intelligence/policy.py`, tests | Findings, code and tests (AI-written). B's contract files transcribed from API_CONTRACTS §4 | Offline pytest by the AI (136 passed). Human review: **pending**; B to review B contract files (S-003) | S-002, S-003/A-020 commits |
| 2026-12-05 | Claude Code (Claude Opus 5.5) | A-008 CI workflow; A-009 Alembic + `0001_baseline_v0` + DB-backed migration tests; A-010 misconception taxonomy draft (40 entries) and validator | `.github/workflows/ci.yml`, `backend/alembic.ini`, `backend/migrations/`, `tests/test_migrations.py`, `data/taxonomy/llm/misconceptions.yaml`, `app/intelligence/taxonomy.py` | Code, tests and **taxonomy content** (AI-written: misconception descriptions and corrections) | CI green (run 47542173779); migrations run by the AI on a local Docker Postgres. **Taxonomy content: pending human review** (file marked `review_status: draft`). Code review: pending | A-008, A-009, A-010 commits |
| 2026-12-05 | Claude Code (Claude Opus 5.5) | Record the dashboard checks Developer A performed (Render, Supabase, CI) in S-002 docs; embedding benchmark protocol for 512 MB / 0.1 CPU | `docs/DECISIONS.md` D-024/D-025, `DATABASE_SCHEMA.md`, `TASK_BOARD.md`, `PROJECT_BLUEPRINT.md` | Documentation text (AI-written) from facts the developer verified by hand | Facts: **verified by Developer A** in the dashboards. Wording review: pending | S-002 docs commit |
| 2026-12-05 | Claude Code (Claude Opus 5.5) | A-011 structured LLM service (`call_structured`, schema sanitising, error kinds, repair retry, delimited prompt blocks) | `app/llm/*`, `services/claude_models.py`, `services/claude_json.py`, `tests/llm/`, `tests/conftest.py` | Code and tests (AI-written); structured-output limits taken from the Claude API skill reference | Offline pytest by the AI. Human review: **pending** | A-011 commit |
| 2026-12-05 | Claude Code (Claude Opus 5.5) | A-012 Supabase ES256 auth + `GET /api/v1/me`; A-013 CORS allowlist; A-018 error envelope and request IDs | `app/core/*`, `app/api/v1/me.py`, `main.py`, `config.py`, `requirements.txt` (PyJWT, cryptography), `tests/core/` | Code and tests (AI-written) | Offline pytest by the AI (generated P-256 keys, mocked JWKS). No live token tested yet. Human review: **pending** | A-012/A-013/A-018 commit |
| 2026-12-05 | Claude Code (Claude Opus 5.5) | A-019 per-user sliding-window rate limiter | `app/core/ratelimit.py`, `config.py`, `tests/core/test_ratelimit.py` | Code and tests (AI-written) | Offline pytest by the AI. Human review: **pending** | A-019 commit |
| 2026-12-05 | Claude Code (Claude Opus 5.5) | A-016 diagnosis v1 (prompt, deterministic status mapping, taxonomy interface) | `app/intelligence/diagnosis.py`, `taxonomy.py`, `tests/intelligence/test_diagnosis.py` | Code, prompt text and tests (AI-written) | Offline pytest with the LLM stub; no live call yet. Human review: **pending** | A-016 commit |
| 2026-12-05 | Claude Code (Claude Opus 5.5) | A-036 constrained-container memory baseline for the embedding decision | `backend/bench/`, `backend/.dockerignore`, D-025 | Script, Dockerfile and measurements (run by the AI locally in Docker) | Numbers measured by the AI; re-check by B in B-003. Human review: **pending** | A-036 commit |
| 2026-12-05 | Claude Code (Claude Opus 5.5) | A-021 learn state machine with injected services; A-023 grounded explanation with citation validation | `app/intelligence/orchestrator.py`, `explain.py`, `taxonomy.py`, `core/errors.py`, `tests/intelligence/test_orchestrator.py` | Code, prompt text and tests (AI-written) | Offline pytest with fake services and the LLM stub; no live call yet. Human review: **pending** | A-021/A-023 commit |
| 2026-12-05 | Claude Code (Claude Opus 5.5) | A-017 memory service + ORM; A-022 trace recorder, ORM and trace API | `app/db/*`, `app/intelligence/memory.py`, `traces.py`, `app/api/v1/traces.py`, tests | Code and tests (AI-written) | pytest run by the AI offline and against a local Docker Postgres (265 passed). Human review: **pending** | A-017/A-022 commit |
| 2026-12-05 | Claude Code (Claude Opus 5.5) | A-014 frontend auth (password sign-in, Bearer token, demo mode removed); A-007 fallback banner; S-006 OpenAPI export and generated TS types with CI drift check | `studycoach-frontend/lib/{auth,api,env,supabaseClient}.ts`, `app/{login,diagnose,drill,patterns}/page.tsx`, `components/Shell.tsx`, `package.json`, `lib/api-types.ts` (generated), `backend/scripts/export_openapi.py`, `backend/openapi.json`, `.github/workflows/ci.yml`, docs | Code, config and docs (AI-written); `api-types.ts` is tool-generated | `tsc --noEmit` and `npm run build` pass, no new lint errors (run by the AI). No live sign-in tested yet (demo account not created). Human review: **pending** | A-014/A-007/S-006 commit |
| 2026-12-05 | Claude Code (Claude Opus 5.5) | A-033 execution inspector UI | `studycoach-frontend/app/inspector/page.tsx`, `components/Shell.tsx`, TASK_BOARD | Code (AI-written) using generated API types | `tsc`, lint and `npm run build` pass (run by the AI). Not viewed against real traces yet. Human review: **pending** | A-033 commit |
| 2026-12-05 | Claude Code (Claude Opus 5.5) | A-024 profile API and lazy seam to B's mastery/graph interfaces; taxonomy cache no longer stores unknown courses | `app/api/v1/profile.py`, `app/contracts/profile.py`, `app/intelligence/providers.py`, `taxonomy.py`, `main.py`, `tests/intelligence/test_profile_api.py`, `openapi.json`, `lib/api-types.ts`, API_CONTRACTS §3.8 | Code, tests and docs (AI-written) | Offline pytest by the AI (271 passed, 10 DB tests skipped). Human review: **pending** | A-024 commit |
| 2026-12-05 | Claude Code (Claude Opus 5.5) | A-032 cognitive profile UI | `studycoach-frontend/app/profile/page.tsx`, `components/Shell.tsx`, TASK_BOARD | Code and UI text (AI-written) | `tsc`, lint and build pass (run by the AI). Not viewed with real data yet. Human review: **pending** | A-032 commit |

Earlier StudyCoach v0 work (before 2026-12-05): **not recorded here**. Developer A adds entries if AI tools were used, marked "reconstructed".

## Developer B (`maheedhar100`)

| Date | Tool / model | Purpose | Affected components | AI output used | Human verification | Commit(s) |
|---|---|---|---|---|---|---|
| | | | | | | |

Developer B's technical audit (11 findings) and refinements were given to Developer A's Claude Code session as input on 2026-12-05. Developer B records whether AI tools were used to produce them.
