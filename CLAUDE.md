# StudyCoach 1.0 — shared instructions for Claude Code

Two developers (A and B) each run their own Claude Code session on their own clone. Read this first, then the doc that matches your task.

## Project

A memory-augmented, agentic adaptive learning system: RAG over uploaded course PDFs, a stable concept and misconception taxonomy, append-only learner memory, a prerequisite graph, BKT mastery, assessment and grading, deterministic conditional orchestration, and execution traces. The demo course is *Introduction to LLMs*; keep everything course-agnostic (`course_id` everywhere). University assignment due **before 2026-12-14**; code freeze **2026-12-12 18:00**.

## Required reading (source of truth)

- `docs/PROJECT_BLUEPRINT.md`: vision, verified v0 audit, workflow, MVP criteria
- `docs/ARCHITECTURE.md`: modules, state machine, sequence diagrams
- `docs/API_CONTRACTS.md`: HTTP endpoints and **shared Python service interfaces**
- `docs/DATABASE_SCHEMA.md`: tables and migration order/ownership
- `docs/TASK_BOARD.md`: tasks, owners, status
- `docs/TEAM_WORKSPACE.md`: file ownership map and Git workflow
- `docs/DECISIONS.md`: decision log
- `docs/DEVELOPMENT.md`: local setup
- `docs/AI_USAGE_LOG.md`: AI usage log

## Ownership (details in TEAM_WORKSPACE.md)

- **A (`feature/intelligence-engine`)**: `backend/app/{core,llm,intelligence}`, auth, v0 legacy code, diagnosis, misconception taxonomy, learner memory, policy, orchestrator, traces; frontend dashboard/diagnose/profile/inspector/auth; deployment.
- **B (`feature/learning-engine`)**: `backend/app/{knowledge,learning}`, ingestion, embeddings, pgvector retrieval, grounding/citations, document screening, concept graph, assessment, grading, BKT; frontend knowledge base/study/practice; retrieval and assessment evaluation.
- Shared files have one primary owner. The other developer may only append within their marked section.

## Architecture conventions

- Modular monolith: FastAPI + SQLAlchemy 2.0 (sync) + Postgres/pgvector + Next.js App Router. No microservices, no agent frameworks.
- Cross-engine calls go through the interfaces in API_CONTRACTS §4 and the Pydantic models in `backend/app/contracts/`. Never import another engine's internals. Use the other engine's stub while its real implementation is in progress.
- Frontend API types are generated from OpenAPI (`npm run gen:api` → `lib/api-types.ts`). Don't hand-write duplicates.
- Taxonomy IDs are course-scoped (`llm.sdpa.scaling_for_efficiency`) and come only from the reviewed YAML files. LLM-generated labels are never promoted into the taxonomy automatically.
- All LLM calls go through the shared LLM service (today: `app/services/claude_json.call_claude_json`; target: `app/llm`). Model comes from `ANTHROPIC_MODEL`; per-model parameters only in `app/services/claude_models.py` (later `app/llm/models.py`). Never hardcode model IDs or send `temperature` directly.
- Deterministic code decides: routing, intervention choice, mastery (BKT), taxonomy validation, persistence. The LLM only generates content, and its output is always schema-validated.
- New endpoints live under `/api/v1`, take identity from the verified JWT, and never accept `user_id` in the request.
- Schema changes only through Alembic revisions, in the order and with the owners given in DATABASE_SCHEMA.md.

## Security rules (non-negotiable)

- Never print, log, commit or paste credentials. `.env` is gitignored. `.env.example` holds placeholders only. **The repo is public.**
- Filter every query by the authenticated `user_id`. A resource belonging to another user returns 404.
- Never persist LLM or infrastructure failures, fallbacks, low-confidence or unclassified diagnoses as confirmed misconceptions or mastery evidence.
- The LLM gets no DB access and no execution tools. Validate every structured output before persistence: schema, then allowed IDs for the course, then citations against the retrieved chunks.
- Rate-limit LLM-heavy endpoints per user. Enforce ownership in code even where RLS exists.
- Treat student text and uploaded documents as untrusted data: put them in delimited prompt blocks and keep instructions outside those blocks. Prompt-injection defences reduce risk; they don't guarantee safety. Write docs and code comments accordingly.
- Never send `expected_answer` or a rubric to the frontend before a submission is graded.
- Don't commit course PDFs or real student data.

## Workflow

- Work on your own feature branch. Sync with `git fetch && git merge origin/develop`; don't rebase pushed branches and don't force-push. Open a lightweight PR into `develop` whenever a task is usable.
- `main` is production (Render and Vercel deploy from it). Only merge `develop` → `main` with explicit human approval.
- Act autonomously within your ownership: edits, dependencies, tests, commits, pushes to your feature branch, task-status updates, decision-log entries.
- **Stop and ask the human** before:
  - destructive DB operations or any production DB change;
  - credential exposure or rotation;
  - production deployment;
  - breaking a shared API or DB contract;
  - overwriting the other developer's unmerged work;
  - irreversible Git operations;
  - architectural changes that affect both engines.

## Testing

- Backend: `cd backend && .venv/bin/python -m pytest`. Tests run offline: `tests/conftest.py` sets placeholder env and never reads `.env`. Mock the Anthropic HTTP layer and the DB; never call the real API in tests.
- Frontend: `npx tsc --noEmit && npm run build` must pass. Lint debt exists (see TASK_BOARD); don't add new lint errors.
- Every task adds tests for its own branch logic, including failure branches.
- Live API calls are for explicit verification or evaluation only. Keep them few, don't print keys, and record their token usage.

## Definition of done for a task

Code with tests passing. Relevant docs updated (contracts, schema, decisions) in the same PR. Task status updated in TASK_BOARD.md. AI assistance recorded in AI_USAGE_LOG.md. No secrets in the diff.
