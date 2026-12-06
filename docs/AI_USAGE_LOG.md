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

Earlier StudyCoach v0 work (before 2026-12-05): **not recorded here**. Developer A adds entries if AI tools were used, marked "reconstructed".

## Developer B (`maheedhar100`)

| Date | Tool / model | Purpose | Affected components | AI output used | Human verification | Commit(s) |
|---|---|---|---|---|---|---|
| 2026-12-05 | Claude Code (Claude Opus 5.5) | Local dev environment setup (venv, Docker pgvector DB, env files); diagnose Python 3.13/3.14 incompatibilities | Local machine only (no repo files) | Commands and analysis | Developer B confirmed the environment notes (port, PYTHONUTF8, Python 3.11) | — |
| 2026-12-05 | Claude Code (Claude Opus 5.5) | S-003 (B part): review B contract files; write `stubs/knowledge.py`, `stubs/learning.py` and their tests | `app/contracts/{assessment,retrieval,knowledge,mastery}.py`, `app/stubs/{knowledge,learning}.py`, `tests/knowledge/`, `tests/learning/`, docs | Code and tests (AI-written) | Offline pytest run by the AI (181 passed incl. migration tests). Human review of the diff: **pending** | S-003 B commit |
| 2026-12-05 | Claude Code (Claude Opus 5.5) | B-001 review (D-031, D-032); B-002 concept graph and validator | `docs/DECISIONS.md`, `data/taxonomy/llm/concepts.yaml`, `app/knowledge/concepts.py`, `scripts/check_taxonomy.py`, `tests/knowledge/test_concepts.py` | Review findings, code, tests and **taxonomy content** (AI-written: concept descriptions and prerequisite edges) | Offline pytest by the AI. **Taxonomy content and review items: pending human review** (file marked `review_status: draft`) | B-001, B-002 commits |
| 2026-12-06 | Claude Code (Claude Opus 5.5) | B-003 embedding benchmark (Docker, emulated free-tier limits) and D-033 | `backend/eval/bench/`, `backend/eval/results/`, `docs/DECISIONS.md` | Benchmark code, measurements, decision draft; web search for free-tier API pricing | Benchmark run locally by the AI (n=1 per config). **Render confirmation and human review: pending** | B-003 commit |
| 2026-12-06 | Claude Code (Claude Opus 5.5) | B-011..B-016, B-018, B-020..B-024: schema (pending 0003), ingestion, embeddings, retrieval, screening, citations, graph, BKT mastery, assessment generation, grading | `backend/app/{knowledge,learning,db}/`, `backend/migrations/pending/`, `backend/tests/{knowledge,learning}/`, docs | Code, prompts and tests (AI-written) | Offline pytest + Postgres test DB by the AI (315 passed); LLM mocked, no live calls. Human review of the diff: **pending** | B commits on feature/learning-engine |
| 2026-12-06 | Claude Code (Claude Opus 5.5) | B-017, B-023 endpoint, B-025: B's /api/v1 routers, practice selection, interim auth/rate-limit seams | `backend/app/{knowledge,learning}/api.py`, `app/learning/{http,practice}.py`, `backend/main.py` (B block), `tests/test_b_api.py`, `tests/learning/test_practice.py`, docs | Code and tests (AI-written) | Offline pytest + Postgres test DB by the AI (335 passed); LLM faked. Human review: **pending** | B-017/B-025 commit |
| 2026-12-06 | Claude Code (Claude Opus 5.5) | B-030..B-032 frontend pages (knowledge base, study, practice), generated API types | `studycoach-frontend/app/{knowledge,study,practice}/`, `components/{knowledge,practice}/`, `components/Shell.tsx` (B nav block), `lib/api-types.ts` (generated) | UI code (AI-written) | `tsc --noEmit`, ESLint on B files and `npm run build` by the AI. Not run against a live backend yet (auth pending). Human review: **pending** | B-030..B-032 commit |
| 2026-12-06 | Claude Code (Claude Opus 5.5) | S-040 evaluation harness (configs, metrics, dataset validation, runners, κ script) and S-042 templates | `backend/eval/*.py`, `backend/eval/datasets/*.template.yaml`, `backend/tests/eval/test_harness.py`, docs | Code, prompts (QA answer/judge) and tests (AI-written) | Offline pytest by the AI (354 passed); no live LLM run, no results produced. Human review: **pending** | S-040 commit |

Developer B's technical audit (11 findings) and refinements were given to Developer A's Claude Code session as input on 2026-12-05. Developer B records whether AI tools were used to produce them.
