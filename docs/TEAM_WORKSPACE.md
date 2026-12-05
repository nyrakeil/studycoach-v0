# Team workspace

Two developers, two Claude Code sessions, one repository (`github.com/nyrakeil/studycoach-v0`).

| | Developer A | Developer B |
|---|---|---|
| GitHub | `nyrakeil` (repo owner) | `maheedhar100` (collaborator) |
| Role | Intelligence engine and integration | Knowledge and adaptive learning engine |
| Branch | `feature/intelligence-engine` | `feature/learning-engine` |

## 1. Responsibilities

**A: intelligence engine and integration**

- Restore v0 (model migration: done on `develop`). Fix fallback-memory contamination.
- Anthropic model configuration. Structured LLM service, Pydantic validation, error handling, retry policy.
- Supabase JWT authentication, authorization, CORS.
- Cognitive diagnosis, misconception taxonomy and classification.
- Learner memory: append-only observations and aggregates.
- Intervention policy, conditional orchestration, execution traces.
- Frontend: auth, dashboard, diagnosis, cognitive profile, execution inspector.
- Cross-module integration and production deployment.

**B: knowledge and adaptive learning engine**

- PDF ingestion, parsing, page-aware chunking, document prompt-injection screening.
- Embedding generation, pgvector storage, user-filtered semantic retrieval.
- Retrieval sufficiency checks, grounding and citation validation.
- Concept prerequisite graph and traversal.
- Assessment generation, grading, BKT mastery updates.
- Frontend: knowledge base, study workspace, practice interface.
- Retrieval and assessment evaluation.

**Shared**

DB schema coordination, API contracts, shared Pydantic models, migration ordering, end-to-end integration, automated tests and CI, evaluation harness, documentation, presentation, AI-usage disclosure.

## 2. File and module ownership

**P** = primary owner (may change anything). **S** = secondary (may append only inside a section marked with their letter, or through a PR the primary reviews). Paths marked *(new)* don't exist yet. The structure is defined in [ARCHITECTURE §2](ARCHITECTURE.md#2-backend-module-organization).

### Backend

| Path | Owner | Notes |
|---|---|---|
| `backend/main.py` | A (P), B (S) | B may add `include_router` lines for B routers in the `# --- learning engine routers (B) ---` block |
| `backend/app/config.py` | A (P), B (S) | B adds settings in a `# --- B settings ---` block |
| `backend/app/database.py` | A | |
| `backend/app/models.py` (v0 `attempts`, `memory_units`) | A | Legacy; v1 models live in `app/db/` |
| `backend/app/routes_*.py`, `backend/app/services/*` (v0) | A | Legacy v0. Kept working until the cutover (A-034) |
| `backend/app/services/claude_models.py`, `claude_json.py` | A | Shared LLM entry point today. B calls it, never edits it |
| `backend/app/core/` *(new)*: `auth.py`, `errors.py`, `cors.py`, `deps.py` | A | `get_current_user`, error envelope |
| `backend/app/llm/` *(new)*: `client.py`, `models.py`, `prompts.py` | A | Structured LLM service used by both engines |
| `backend/app/intelligence/` *(new)*: `diagnosis.py`, `taxonomy.py`, `memory.py`, `policy.py`, `orchestrator.py`, `traces.py` | A | |
| `backend/app/knowledge/` *(new)*: `ingestion.py`, `chunking.py`, `screening.py`, `embeddings.py`, `retrieval.py`, `grounding.py`, `graph.py` | B | |
| `backend/app/learning/` *(new)*: `assessment.py`, `grading.py`, `bkt.py`, `mastery.py` | B | |
| `backend/app/contracts/` *(new)*: `common.py` | A (P), B (S) | Shared Pydantic types |
| `backend/app/contracts/llm.py`, `memory.py`, `diagnosis.py`, `orchestration.py`, `trace.py` | A | |
| `backend/app/contracts/retrieval.py`, `knowledge.py`, `assessment.py`, `mastery.py` | B | |
| `backend/app/stubs/llm.py`, `stubs/intelligence.py` | A | Stand-ins for A's §4 interfaces (S-003). Tests and local integration only; production code never imports `app.stubs` (test-enforced) |
| `backend/app/stubs/knowledge.py`, `stubs/learning.py` *(new)* | B | Stand-ins for B's §4 interfaces |
| `backend/app/db/models_memory.py`, `models_trace.py` *(new)* | A | |
| `backend/app/db/models_knowledge.py`, `models_learning.py` *(new)* | B | `concepts`, `documents`, `chunks`, `assessments`, `mastery` |
| `backend/app/api/v1/{me,learn,profile,traces}.py` *(new)* | A | |
| `backend/app/api/v1/{documents,concepts,assessments,practice,retrieval}.py` *(new)* | B | |
| `backend/migrations/` *(new)* | Shared; each revision owned by its author | Order and ownership: [DATABASE_SCHEMA §6](DATABASE_SCHEMA.md#6-migration-ordering-and-ownership) |
| `backend/data/taxonomy/<course>/concepts.yaml` *(new)* | B | Concept IDs and prerequisite edges |
| `backend/data/taxonomy/<course>/misconceptions.yaml` *(new)* | A | Must reference B's concept IDs |
| `backend/scripts/load_taxonomy.py` *(new)* | B (P), A (S) | Reusable course taxonomy loader: validates IDs, the acyclic graph and course scoping; idempotent upsert |
| `backend/scripts/reset_demo_user.py` *(new)* | A | Deletes demo-user rows only (guarded) |
| `backend/tests/conftest.py`, `pytest.ini`, `requirements-dev.txt` | A (P), B (S) | B may add fixtures in a B section |
| `backend/tests/test_llm_migration.py` | A | |
| `backend/tests/<area>/` *(new)* | Area owner | `tests/intelligence` (A), `tests/knowledge` and `tests/learning` (B), `tests/e2e` (shared) |
| `backend/eval/` *(new)*: `harness.py`, `configs.py`, `metrics.py` | B (P), A (S) | |
| `backend/eval/datasets/{diagnosis,recurrence,policy}*` | A | |
| `backend/eval/datasets/{retrieval,qa,assessment}*` | B | |
| `backend/requirements.txt` | Shared | Append dependencies; never bump the other's pins without telling them |

### Frontend (`studycoach-frontend/`)

| Path | Owner | Notes |
|---|---|---|
| `lib/api.ts`, `lib/auth.ts` *(new)*, `lib/supabaseClient.ts`, `lib/env.ts` | A | Bearer token injection, typed errors |
| `lib/api-types.ts` *(new, generated)* | Generated | `npm run gen:api` from the backend `/openapi.json`. Never edit by hand; regenerate in any PR that changes a response model |
| `components/Shell.tsx`, `components/UI.tsx` | A (P), B (S) | B adds nav entries in a marked block |
| `app/login`, `app/auth/callback`, `app/page.tsx` | A | |
| `app/dashboard`, `app/diagnose`, `app/profile`, `app/inspector` *(new except diagnose)* | A | |
| `app/patterns`, `app/drill`, `components/DrillRenderer.tsx` (v0) | A | Legacy; replaced by profile and practice |
| `app/knowledge`, `app/study`, `app/practice`, `components/knowledge/*`, `components/practice/*` *(new)* | B | |

### Documentation

| File | Owner |
|---|---|
| `CLAUDE.md`, `docs/PROJECT_BLUEPRINT.md`, `docs/ARCHITECTURE.md` | A (P), B (S). B owns the knowledge and learning sections |
| `docs/API_CONTRACTS.md`, `docs/DATABASE_SCHEMA.md` | Each endpoint or table section is owned by its implementer |
| `docs/TASK_BOARD.md` | Each developer updates their own rows |
| `docs/DECISIONS.md` | Append-only, either developer |
| `docs/AI_USAGE_LOG.md` | Each developer writes their own section |
| `docs/DEVELOPMENT.md` | A (P), B (S) |

## 3. Parallel development workflow

```mermaid
gitGraph
  commit id: "87fe8a2" tag: "baseline-v0"
  branch develop
  commit id: "model migration + tests"
  commit id: "workspace docs"
  branch feature/intelligence-engine
  commit id: "A: tasks…"
  checkout develop
  branch feature/learning-engine
  commit id: "B: tasks…"
  checkout develop
  merge feature/intelligence-engine id: "PR A"
  merge feature/learning-engine id: "PR B"
  checkout main
  merge develop id: "release (approved)"
```

- `main`: stable production. Render and Vercel production deploy from it. Never commit directly to `main`; merge `develop` → `main` only with explicit human approval.
- `develop`: integration branch. Must always build and pass tests.
- Feature branches: long-lived per developer. Merge small, usable increments into `develop` through PRs at least once a day while active.
- Sync your branch: `git fetch origin && git merge origin/develop`. Don't use rebase on pushed branches and never force-push.
- Commit style: imperative subject line, with the task ID where relevant (e.g. `B-014: add sufficiency check`).
- Pushing a branch may create a Vercel **preview** deployment. That's fine; previews don't affect production.

### Pull requests (lightweight)

- Open a PR into `develop` when a task or coherent slice is done and tests pass.
- Title `<TASK-ID>: summary`. Body: what changed, how it was tested, which contracts or migrations it touches.
- The author may merge their own PR once CI passes, **unless** it changes a shared contract (`docs/API_CONTRACTS.md`, `app/contracts/`, generated `lib/api-types.ts`), adds a migration, or edits the other developer's primary files. Those need a 👍 from the other developer: a visibility check, not a full review. Use a merge commit, not squash, so both histories stay traceable.

## 4. Integration strategy

1. **Contracts first (M0).** Both engines code against the interfaces in API_CONTRACTS §4. Each engine ships a stub implementation of its interface (returns fixed, valid data) in its first PR, so the other side can integrate before the real implementation exists.
2. **Testing seams.** A's orchestrator tests use fake retrieval, graph, mastery and assessment services. B's API tests override `get_current_user` with a test user. Nobody waits for the other engine to start.
3. **Migration chain.** Pre-assigned revision IDs and order (DATABASE_SCHEMA §6) prevent Alembic multiple-head conflicts.
4. **Integration points:**
   - After M1: retrieval → diagnosis.
   - After M2: orchestrator ↔ assessment, mastery and graph.
   - In M3: UI flows.
   - Every integration lands on `develop` with an e2e test.

## 5. Conflict resolution

- **Code conflicts:** whoever merges second resolves them. When in doubt, keep both changes and ping the primary owner of the file.
- **Contract disagreements:** the owner of the interface decides, unless it breaks the other side. Breaking changes need agreement and a DECISIONS.md entry.
- **Schema conflicts:** the owner of the table decides; additive changes are preferred over breaking ones.
- **Unresolved after 30 minutes:** choose the simpler option that keeps the MVP on track, record it in DECISIONS.md as "revisit", and move on.

## 6. Daily synchronisation (≈10 min, async allowed)

Once a day, ideally at the start of the day, each developer posts in the team chat:

1. Tasks moved since the last sync (TASK_BOARD IDs).
2. What's next.
3. Blockers or contract or schema changes needed from the other.
4. PRs waiting for a 👍.

Then each developer runs `git fetch && git merge origin/develop` on their own branch and re-runs the tests.

## 7. Definition of done

A task is **Done** when all of these are true:

- The implementation meets the task's acceptance criteria in TASK_BOARD.md.
- Tests cover the normal path and the failure branches. Backend pytest passes; frontend `tsc` and build pass.
- It's merged to `develop` (status **Testing** while the PR is open or awaiting integration verification).
- Affected docs are updated in the same PR: contracts, schema, decisions, DEVELOPMENT.
- No secrets, course PDFs or personal data are in the diff.
- AI assistance is recorded in AI_USAGE_LOG.md.
