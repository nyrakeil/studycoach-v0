# Task board

Statuses: **Backlog · Ready · In Progress · Testing · Done · Blocked**.

- Priority: **P0** = MVP-critical. **P1** = needed for the full assignment. **P2** = stretch.
- Owners: **A**, **B**, or **A+B**; the first-named owner is primary.
- Update only your own rows. Keep IDs stable; add new tasks at the end of their milestone.
- ⚠ = needs explicit human approval before execution (production, destructive or irreversible).

Deadline: before **2026-12-14**. Code freeze **2026-12-12 18:00**.

## Milestone 0 — Restore and prepare (Dec 5–6)

| ID | Task | Owner | Pri | Depends on | Acceptance criteria | Status |
|---|---|---|---|---|---|---|
| S-001 | Workspace setup: docs, `develop`, feature branches, `baseline-v0` tag, `.env.example` files | A | P0 | — | Docs committed on `develop`; branches and tag pushed; `main` untouched | Done |
| A-001 | Anthropic model migration: `ANTHROPIC_MODEL` (default `claude-sonnet-5-5`), per-model parameter profiles, `stop_reason` handling, offline pytest suite in `backend/tests` | A | P0 | — | Committed on `develop` (`6b5a290`); `pytest` → 48 passed, 1 xfail | Done |
| A-005 | Live Anthropic verification: one real call through the production diagnosis path, using the key in `backend/.env` (no key printed) | A | P0 | A-001 | Status 200, `stop_reason=end_turn`, JSON parsed, usage recorded; result written below | Done |
| A-005b | Tag `baseline-v0-restored` on the verified commit | A | P0 | A-005 passed | Annotated tag `baseline-v0-restored` → `6b5a290`, pushed | Done |
| A-002 | **Fallback-memory contamination (code):** don't persist fallback or failed diagnoses as an Attempt diagnosis or memory unit in `/orchestrate/diagnose`. Same for the no-key path in `/coach/diagnose`. Make `attempt_id`/`memory_unit_id` optional in responses (additive), and show the fallback in the response | A | P0 | A-001 | The strict-xfail test `test_orchestrate_fallback_does_not_write_memory` passes (the xfail marker is removed); no `fallback_mode*` row is created in tests | Done (`tests/test_v0_hardening.py`; 88 passed) |
| A-003 | Remaining v0 error handling: network and API errors in tutor and drill (no 500); `/orchestrate/drill` error handling; stop returning raw `str(e)` in 500 details; `/attempts` bad UUID → 400 | A | P0 | A-001 | Tests per path; no raw exception or model text in any response | Done (`tests/test_v0_hardening.py`) |
| A-004 | **Fallback-memory contamination (data):** count `memory_units`/`attempts` rows created by fallbacks in production (read-only query); propose a cleanup (flag or delete) ⚠ | A | P0 | S-002 | Counts reported; cleanup executed only after approval, with a backup | Ready |
| A-006 | Deploy restored v0 to production (merge `develop` → `main`) ⚠ | A | P0 | A-002 ✓, A-005 ✓ | Production `/orchestrate/diagnose` returns `llm_fallback=false` on a real question. **Preconditions:** Render env `CORS_ALLOWED_ORIGINS` lists the production frontend origin(s) and `SUPABASE_URL` is set (A-013/A-012); deploy after the security foundation and integration tests | Blocked (human approval; deferred until security foundation + integration tests) |
| A-007 | v0 frontend: show a "fallback / LLM unavailable" banner when `llm_fallback=true` | A | P1 | A-001 | Banner shown; no misleading pattern callout | Done (`app/diagnose/page.tsx`: `isFallback` hides the pattern callout, amber "AI diagnosis unavailable" alert; v0 backend no longer persists fallbacks, A-002) |
| A-008 | CI: GitHub Actions running backend `pytest` and frontend `tsc` + `build` on PRs to `develop` and `main` | A | P0 | A-001 | Green run on a PR | Done: `.github/workflows/ci.yml`; green on PR #1 (run 47542454164) and on push (backend pytest incl. migration tests on a pgvector service; frontend tsc + build) |
| A-009 | Alembic setup + revision `0001_baseline_v0` matching the production DDL (from a schema-only dump) | A | P0 | S-002 | `upgrade head` on an empty dev DB recreates the v0 tables; production plan is `stamp 0001` | Done for dev: up/down/up verified on local pgvector pg17 and in CI (`tests/test_migrations.py`); production guard in `env.py`. **Open:** compare with a production schema-only dump (S-002) |
| A-010 | Misconception taxonomy draft `backend/data/taxonomy/llm/misconceptions.yaml` (~30–40, course-scoped IDs like `llm.sdpa.scaling_for_efficiency`) | A | P0 | B-002 concept IDs (draft) | Every misconception references an existing concept; IDs follow `<concept_id>.<slug>` | Testing: 40 misconceptions over the 23 BLUEPRINT §8.10 draft concepts; validator `app/intelligence/taxonomy.py` + tests. **Open:** human content review (A); re-check against B's `concepts.yaml` when B-002 lands (automatic in `load_misconceptions`) |
| S-002 | Verify platform facts: Supabase JWT signing mode (JWKS ES256/RS256 vs HS256), `DATABASE_URL` role and its `BYPASSRLS`/ownership, RLS status on v0 tables, pgvector availability, Render plan and RAM, Vercel root and environment | A | P0 | — | Findings recorded in DECISIONS.md (D-005, D-007, D-008) and DATABASE_SCHEMA §4 | Done (D-022, D-024). Confirmed: ES256 JWKS; RLS enabled on both v0 tables; SQL Editor role `postgres` has BYPASSRLS; pgvector 0.8.0 installed; Render Free, 512 MB, 0.1 CPU, deploys `main` (running `5206305`, backend identical to `baseline-v0`). **Assumptions left:** the backend connection's own role; anon write policies (`pg_policies` not reviewed); `0001` vs production columns |
| S-003 | Contract skeleton: `backend/app/contracts/*` Pydantic models from API_CONTRACTS §4 plus **stub implementations** of each engine interface | A+B | P0 | — | Both engines import contracts; stubs return valid fixed data; `pytest` green | In Progress: **A part done** (all §4 types in `app/contracts/`, A stubs in `app/stubs/`, `tests/test_contracts.py`). **B part:** review the transcribed B contract files; ship `stubs/knowledge.py`, `stubs/learning.py` |
| S-004 | Schema freeze: review DATABASE_SCHEMA together; fix revision order | A+B | P0 | — | Both 👍 in a PR comment; changes logged in DECISIONS | In Progress: joint checklist in INTEGRATION_PLAN §7 (10 items incl. 0003's idempotency columns, D-047). **No sign-off yet: needs both 👍**; B's notes in B's D-025 (→ D-032 after renumbering) |
| S-005 | Dev environment per DEVELOPMENT.md: local Postgres + pgvector (or a free dev Supabase project), `.env` from `.env.example` | A+B | P0 | — | Each developer runs the backend and frontend locally; pytest green | In Progress: A uses Option A (Docker `pgvector/pgvector:pg17`); migrations verified there. B pending |
| A-036 | Baseline memory for B-003: constrained Docker recipe (512 MB, 0.1 CPU) and the backend's peak RSS **without** embeddings, so B knows the remaining budget (D-025) | A | P0 | S-002 ✓ | Recipe in DEVELOPMENT.md; number recorded in D-025 follow-up | Done: `backend/bench/` (Dockerfile + `measure_rss.sh`); baseline ≈ 89 MB peak, ≈ 14 s import at 0.1 CPU → ≈ 268 MB left for B-003 (D-025) |
| S-007 | **Housekeeping — Vercel projects:** three projects (`studycoach-v0`, `studycoach-v0-p294`, `studycoach-v0-djxq`) deploy from this repo. For the PR #1 head, the `studycoach-v0` and `p294` previews succeeded and the **`djxq` preview failed**. Find out which project production traffic uses and why `djxq` fails, then propose keeping one ⚠ (no deletion or settings change without approval) | A | P2 | — | Recommendation recorded; projects untouched until approved | Ready |
| S-006 | OpenAPI type generation: `openapi-typescript` dev dependency, `npm run gen:api` → `lib/api-types.ts` | A | P1 | S-003 | Generated file compiles; documented in DEVELOPMENT.md | Done (`backend/scripts/export_openapi.py` → `backend/openapi.json`, `npm run gen:api` → `lib/api-types.ts`; CI drift check in both jobs) |
| B-001 | Review code, blueprint and contracts; record disagreements as DECISIONS entries | B | P0 | — | Comments resolved or logged | Ready |
| B-002 | Concept graph draft `backend/data/taxonomy/llm/concepts.yaml` (~20–25 concepts, prerequisite edges) + acyclicity validator | B | P0 | — | Validator passes; topological order printed; IDs `llm.<concept>` | Ready |
| B-003 | Embedding benchmark **in an environment matching the Render envelope (512 MB, 0.1 CPU; D-024)**, never on production: Docker with `--memory=512m --cpus=0.1`, optionally confirmed on a separate free Render service (D-025). FastEmbed `bge-small-en-v1.5` whole-backend peak RSS, cold start, query embedding latency, PDF ingestion latency; compare with an external API (cost and compatibility) | B | P0 | S-002 ✓ | D-007 decided with numbers; keep local only if whole-backend peak RSS ≤ **358 MB** (70% of 512 MB) and latency is acceptable at 0.1 CPU. No paid infrastructure or Render upgrade without approval | Ready |
| B-004 | Evaluation material: pick course PDFs (license check; **not committed** to the public repo), draft retrieval questions with gold pages | B | P1 | — | ~30 questions with gold pages; storage location documented | Ready |

### A-005 live verification record

- Run: **2026-12-05**, through `orchestrator_service.diagnosis_agent`, the production `/orchestrate/diagnose` path with `lite_mode=false` and `max_tokens=750`.
- Setup: key loaded from `backend/.env` by the app's settings and never printed; DB replaced by a placeholder; SDK retries off.

| Item | Result |
|---|---|
| HTTP requests | 1 |
| HTTP status | 200 |
| API version header | `2023-06-01` (anthropic SDK 0.34.2) |
| Request parameters | `model=claude-sonnet-5-5`, `max_tokens=750`, `thinking={"type":"between_tools"}`, `output_config={"effort":"low"}`, no `temperature` |
| Response model | `claude-sonnet-5-5` |
| `stop_reason` | `end_turn` |
| Content blocks | `text` only (no thinking block) |
| Usage | 428 input / 334 output tokens (416 below the 750 cap) |
| JSON parsed and schema-valid | yes (`llm_fallback=false`); `mistake_type=algebra_error` |
| Latency | 3.26 s |

Not covered by this single call: the tighter lite-mode budgets (tutor 260, drill 380, diagnosis 520) and the `/coach/diagnose`, tutor and drill prompts. Truncation there is now detected (`stop_reason=max_tokens`) and handled. Watch for `fallback_reason=max_tokens` after deployment (A-006).

## Milestone 1 — Independent core engines (Dec 6–8)

| ID | Task | Owner | Pri | Depends on | Acceptance criteria | Status |
|---|---|---|---|---|---|---|
| A-011 | Structured LLM service `app/llm`: `call_structured` (Pydantic, `output_config.format` JSON schema where supported, repair retry, `LLMError` kinds, data-block prompts). Decide on the SDK 1.x upgrade (D-003) | A | P0 | A-001, S-003 | Unit tests per error kind; no other module imports `anthropic` | Done (`app/llm/`, `tests/llm/test_client.py`, D-026) |
| A-012 | Auth: `get_current_user` (JWKS or HS256 per S-002, alg allowlist, `iss`/`aud`/`exp`/`sub`); `GET /api/v1/me` | A | P0 | S-002 | Tests: valid, expired, wrong `aud`, wrong `iss`, `alg=none`, HS/RS confusion, bad signature → 401 | Done (`app/core/auth.py`, `tests/core/test_auth.py`). Live check against the real Supabase project pending (needs a demo sign-in, A-014) |
| A-013 | CORS allowlist `CORS_ALLOWED_ORIGINS` (+ optional preview regex) | A | P0 | — | Disallowed origin gets no ACAO header | Done (`app/core/cors.py`). **Deploy precondition:** set `CORS_ALLOWED_ORIGINS` on Render (A-006) |
| A-014 | Frontend auth: password demo account sign-in, Bearer token in `lib/api.ts`, remove random-UUID demo mode | A | P0 | A-012 | Every v1 call sends the token; a signed-out user is redirected | Done in code (`lib/auth.ts`, `lib/api.ts`, `app/login`; demo mode removed). Pending: create the password demo account in Supabase Auth (dashboard, human) and a live sign-in → `GET /api/v1/me` check |
| A-015 | Migration `0003_misconceptions_memory` (+ RLS enabled) | A | P0 | A-009, B-010 | Up, down, up on dev passes | Testing: written as `migrations/pending/0003_misconceptions_memory.py` (down_revision 0002). Verified only on a locally assembled chain 0001–0006 (up/down/up, ORM consistency, RLS, idempotency uniqueness). **Not Done:** moves to `versions/` after S-004 sign-off; CI Postgres run pending (INTEGRATION_PLAN §5.1–5.2) |
| A-016 | Diagnosis v1: taxonomy candidates, validation to allowed course IDs, confidence → status | A | P0 | A-011, A-010 | Invalid or foreign IDs → `unclassified`; tests for every status | Done (`app/intelligence/diagnosis.py`, D-028). Taxonomy read from the reviewed YAML until the DB tables exist (A-015/B-010) |
| A-017 | Memory v1: append-only observations, stats in the same transaction, dedupe, unverified table, no writes on failure | A | P0 | A-015 | Duplicate source → `duplicate`; failure → no rows | Testing: service + ORM done (`app/intelligence/memory.py`, `app/db/models_memory.py`), verified on Postgres. ORM = migration checked on the assembled chain. **Not Done** until 0003 is in `versions/` and the learn E2E (INTEGRATION_PLAN §5.2) passes |
| A-018 | v1 error envelope + exception handlers + request ID | A | P0 | — | Contract-shaped errors in tests | Done (`app/core/errors.py`, `request_id.py`, `tests/core/test_errors_cors.py`) |
| A-019 | Per-user rate limiting for `/learn`, submissions, uploads (`core/ratelimit.py`) | A | P0 | A-012 | 21st learn request in 10 min → 429 + `Retry-After` | Done (`app/core/ratelimit.py`: `Depends(rate_limited("learn"|"submissions"| Testing: library done (`app/core/ratelimit.py`; buckets `learn`, `submissions`, `practice`, `uploads`; sweep; documented single-instance limits, D-043) and applied to v0 LLM routes (C1). **Open:** v1 learn route (A-021); B's routes move from B's limiter at merge (INTEGRATION_PLAN §3) |
| B-010 | Migration `0002_courses_concepts` + reusable course taxonomy loader `scripts/load_taxonomy.py` (idempotent, cycle check, course-scoped ID check) | B | P0 | A-009, B-002 | Loader re-run is a no-op; a cycle fails the load | Backlog |
| B-011 | Migration `0004_documents_vectors` (pgvector, `embedding_model` + `embedding_dim`, RLS) | B | P0 | B-010, B-003, S-002 | Up, down, up on dev | Backlog |
| B-012 | PDF ingestion: limits, magic bytes, SHA-256 dedupe, `pypdf` per page, page-aware chunking | B | P0 | B-011 | Tests with fixture PDFs (generated, not course material) | Backlog |
| B-013 | Embedding module per D-007 | B | P0 | B-003 | Model ID and dimension recorded per chunk | Backlog |
| B-014 | Retrieval: user/course-filtered cosine top-k + sufficiency check | B | P0 | B-012, B-013 | Cross-user test: never returns another user's chunks | Backlog |
| B-015 | Document injection screening at ingestion (flag and quarantine) | B | P1 | B-012 | Fixture injected PDFs flagged; quarantined chunks never retrieved | Backlog |
| B-016 | Knowledge graph service: prerequisites, successors, `weak_prerequisites`, `validate_acyclic` | B | P0 | B-010 | Unit tests incl. cycle detection | Backlog |
| B-017 | Documents API (upload, list, get, delete) + retrieval search endpoint | B | P0 | B-012, A-012 (override in tests) | Contract tests; 404 for other users' documents | Backlog |
| A-040 | PR #2 review C1: every v0 route needs a verified token; identity from the token (`user_id` param deprecated, mismatch → 403); v0 LLM routes rate-limited; demo routes removed | A | P0 | A-012 | No route except `/`, `/health`, docs is reachable without a token (test) | Done (`app/core/legacy.py`, D-040, `tests/core/test_legacy_auth.py`). Frontend and backend must deploy together (§10 of INTEGRATION_PLAN) |
| A-041 | PR #2 review M1: JWKS cache hardening (single flight, failure backoff, stale keys ≤ 24 h, key filtering) | A | P0 | A-012 | Tests for each branch | Done (D-041, `tests/core/test_jwks_cache.py`) |
| A-042 | PR #2 review M6/M7: safe codes lifted into the v1 envelope; CORS on 500s; production config gate | A | P0 | A-018 | Tests for lifted/unsafe details, CORS on 500, each gate rule | Done (D-042, `app/core/config_check.py`, `tests/core/test_envelope_prod_config.py`) |
| A-043 | PR #2 review M3/M2: learn idempotency (Idempotency-Key, claim/reclaim, lease) and transaction boundaries | A | P0 | A-015 | One winner under concurrency; replay; conflict; reclaim | Testing: library + Postgres tests done (D-047). **Mandatory acceptance criterion before `/api/v1/learn` is exposed (human decision 2026-12-06):** fence the terminal write on `attempt_count` (D-047 amendment: the 180 s lease is shorter than the worst-case pipeline) + two-worker test |
| A-044 | PR #2 review M4: bounded live check of structured outputs on SDK 0.34.2 | A | P0 | A-011 | Real API, ≤ 2 requests, model/latency/tokens/validation recorded, no credentials printed | Done (D-046, `docs/verification/m4_structured_outputs_2026-12-06.json`: 2 requests, 5118 in / 806 out tokens, both valid first try) |
| A-045 | Test safety and portability: disposable-DB guard for destructive tests, UTF-8 I/O audit, dev DB port 55432 | A | P0 | — | Guard refuses non-local/non-test DBs (test); audit test | Done for A's tests (D-045). **Open:** B's `pg_engine` and `bench_embeddings.py` adopt it at merge |
| A-046 | A's eval runners (diagnosis, simulated recurrence, policy) + `app.llm.usage` records for B's harness | A | P0 | S-040 | Runner tests offline; registration shape matches B's registry | Testing: `eval/runners_a.py`, 9 tests (D-048 + methodology amendment: raw label accuracy separate from gate metrics; A4 gate metrics `not_comparable`; A2 not comparable; recurrence labelled SIMULATION). **Not Done:** registration, dataset kinds and TokenCounter switch at merge (INTEGRATION_PLAN §6); methodology **approved as revised (human, 2026-12-06)**; code and results review still pending |
| A-047 | Integration plan: 9-file conflict resolution, decision renumbering map, Phase 3 steps, S-004 checklist, B-003 review | A (B) | P0 | — | B reviews; humans approve §10 items | Testing: `docs/INTEGRATION_PLAN.md`. Merge order, renumbering (subject to B), FastEmbed-provisional and shared standards **human-approved 2026-12-06**; PR #2 merged into `develop` as `23b01aa`; B's agreement and S-004 sign-off pending; nothing executed on B's branch |
| A-048 | Readiness review fix: Alembic guard refuses `prod` and hosted-provider URLs (not only `ENVIRONMENT=production`) unless `ALEMBIC_CONFIRM_PRODUCTION=yes` | A | P0 | A-009 | Guard tests incl. an Alembic run that stops before connecting | Done (D-042 amendment, `tests/core/test_migration_guard.py`) |

## Milestone 2 — Adaptive learning (Dec 8–10)

| ID | Task | Owner | Pri | Depends on | Acceptance criteria | Status |
|---|---|---|---|---|---|---|
| A-020 | Intervention policy `select()` (pure, precedence per BLUEPRINT §7.1) | A | P0 | S-003 | One test per branch (≥ 11) | Done (`app/intelligence/policy.py`; 12 branch + 6 precedence tests) |
| A-021 | Orchestrator + `POST /api/v1/learn`: state machine incl. ungrounded, low-confidence, unclassified, weak prerequisite, repeated, mastered and failure branches | A | P0 | A-016, A-017, A-020, B-014, B-016, B-022 (stubs acceptable first) | Branch tests with fake services; failure path writes no observations | In Progress: state machine done (`app/intelligence/orchestrator.py`; 503 vs 500 split, assessment savepoint); idempotency protocol done and tested (`app/intelligence/idempotency.py`, concurrency tests on Postgres, D-047). **Open:** wire `POST /api/v1/learn` after the merge and migrations (INTEGRATION_PLAN §5.3–5.4, §5.7) |
| A-022 | Traces: migration `0006`, `TraceRecorder`, `/api/v1/traces` | A | P0 | A-015 | Every learn and submit run has a trace; no raw prompts stored | Testing: `TraceRecorder`, sanitised steps, owner-only trace API, verified on Postgres. Migration written as `migrations/pending/0006_agent_traces.py` (down_revision 0005, `request_id` text), verified on the assembled chain. **Not Done** until in `versions/` and migrated in CI |
| A-023 | Grounded explanation generation with chunk-ID citations + validation via B-018 | A | P0 | A-011, B-018 | Invalid citations → `partially_grounded`/`ungrounded`, never shown as valid | Done (`app/intelligence/explain.py`; `validate_citations` injected until B-018) |
| A-024 | Profile API: misconception stats, history, mastery (from B), unverified count | A | P0 | A-017, B-022 | Contract tests | Testing: code done against B's §4 interfaces (`app/api/v1/profile.py`, `intelligence/providers.py`, 16 tests). **Not Done:** mastery is `mastery_available=false` until B-022 is merged and 0005 migrated; real provider wiring and integration test in INTEGRATION_PLAN §5.5 |
| B-018 | Citation validator (`validate_citations`) | B | P0 | B-014 | Unknown chunk ID / bad quote → invalid | Backlog |
| B-020 | Migration `0005_assessment_mastery` (+ RLS) | B | P0 | B-011 | Up, down, up on dev | Backlog |
| B-021 | Assessment generation (private rubric and expected answer; public view) | B | P0 | A-011, B-020 | Public schema never contains the rubric (test) | Backlog |
| B-022 | BKT mastery: deterministic update, idempotent per submission, `insufficient_evidence` (<3 valid), mastered = p ≥ 0.85, ≥3 obs, ≥2 distinct items | B | P0 | B-020 | Unit tests with worked numbers; replay is a no-op | Backlog |
| B-023 | Grading + `POST /assessments/{id}/submissions`: idempotency, one transaction (submission + BKT + observation through A's interface) | B | P0 | B-021, B-022, A-017 (stub ok) | Retry returns the same result; key reuse with a different answer → 409; grading failure → no writes | Backlog |
| B-024 | Prerequisite reasoning helper for the policy (weak prerequisites from mastery) | B | P0 | B-016, B-022 | Tests | Backlog |
| B-025 | Concepts API + `GET /practice/next` | B | P1 | B-016, B-022 | Contract tests | Backlog |

## Milestone 3 — Frontend and integration (Dec 9–11)

| ID | Task | Owner | Pri | Depends on | Acceptance criteria | Status |
|---|---|---|---|---|---|---|
| A-030 | Dashboard (minimal: next recommendation, recent activity) | A | P1 | A-024 | Renders with demo data | Backlog |
| A-031 | Diagnosis / learn UI: grounding state, citations, diagnosis status, intervention, assessment hand-off | A | P0 | A-021 | All statuses visibly distinct; ungrounded and failure never look like a diagnosis | Backlog |
| A-032 | Cognitive profile UI: misconceptions with history; mastery incl. "insufficient evidence" | A | P0 | A-024 | No percentage shown in the insufficient-evidence state | Testing: code done (`app/profile/page.tsx`): history per misconception, unverified count, no percentage for insufficient evidence, explicit "not available" while `mastery_available=false`. **Not Done:** live check with real data pending (A-021, B-022) |
| A-033 | Execution inspector UI (trace list + steps) | A | P1 | A-022 | Shows decisions and timings | Testing: code done (`app/inspector/page.tsx`, nav link). **Not Done:** live check pending: no traces are written until `/api/v1/learn` is wired (A-021) and 0006 is migrated |
| A-034 | Cutover: frontend on v1; `LEGACY_V0_ROUTES_ENABLED=false` in production ⚠ | A | P0 | A-031, B-032 | v0 routes return 404 in production | Backlog |
| A-035 | `scripts/reset_demo_user.py` (scoped to `DEMO_USER_ID`, `--confirm`) + demo account setup docs | A | P1 | A-017, B-023 | Refuses other IDs (test); production run ⚠ | Backlog |
| B-030 | Knowledge base UI: upload, ingestion status, list, delete | B | P0 | B-017 | Shows processing, ready, failed and flagged states | Backlog |
| B-031 | Study workspace: concept browser with prerequisites, grounded Q&A entry | B | P1 | B-025, A-021 | Uses `/learn` for questions | Backlog |
| B-032 | Practice UI: answer, grade, feedback, mastery change (incl. insufficient evidence) | B | P0 | B-023 | Idempotent submit on double click | Backlog |
| S-030 | End-to-end integration on `develop`: upload → learn → assess → grade → profile → trace | A+B | P0 | M2 tasks | Manual run recorded; issues triaged | Backlog |
| S-031 | Automated e2e/API tests for every branch in BLUEPRINT §7.1 (LLM mocked) | A+B | P0 | S-030 | In CI | Backlog |

## Milestone 4 — Evaluation and delivery (Dec 11–13)

| ID | Task | Owner | Pri | Depends on | Acceptance criteria | Status |
|---|---|---|---|---|---|---|
| S-040 | Evaluation harness: configs C0–C2 + ablations A1–A4 (−memory, −taxonomy, −conditional orchestration, −retrieval), same model and data; `split: dev\|test` | B (A) | P0 | S-031 | One command produces a results file per config | Backlog |
| S-041 | Datasets A: diagnosis (~30), recurrence (**simulated**, ~10), policy scenarios (~25) | A | P0 | A-010 | Held-out `test` split separate from prompt-tuning `dev` | Backlog |
| S-042 | Datasets B: retrieval (~30), grounded QA (~30), grading (~30) | B | P0 | B-004 | Gold labels; held-out split | Backlog |
| S-043 | Independent double annotation of a shared subset (≥15 items each for diagnosis and grading); Cohen's κ; then LLM-grader agreement reported separately | A+B | P0 | S-041, S-042 | κ computed by script; disagreements adjudicated | Backlog |
| S-044 | Security tests: auth negatives, **cross-user isolation**, CORS, rate limits, 5–10 adversarial documents and inputs (mitigation rate reported, no immunity claim) | A (B) | P0 | A-012, B-014, A-019 | Test report in `eval/results/` | Backlog |
| S-045 | Run evaluation; write results (no fabricated numbers; n and CIs; simulations labelled) | A+B | P0 | S-040–S-044 | Results file + summary committed together with the harness commit | Backlog |
| S-046 | Performance: latency p50/p95 per endpoint, Render memory under ingestion | B | P1 | S-030 | Numbers recorded | Backlog |
| S-047 | Production deployment: DB backup, `alembic stamp 0001` + `upgrade head`, Render/Vercel env, merge `develop` → `main` ⚠ | A | P0 | S-031 | Approved; smoke test on production | Backlog |
| S-048 | Final docs + AI usage log + limitations section | A+B | P0 | — | AI_USAGE_LOG complete for both | Backlog |
| S-049 | Presentation + backup demo recording | A+B | P0 | S-030 | Recording saved outside the repo | Backlog |

## Stretch (P2, only after MVP)

| ID | Task | Owner | Pri | Status |
|---|---|---|---|---|
| X-001 | Novel-misconception review queue (human promotion only, never automatic) | A | P2 | Backlog |
| X-002 | BKT sensitivity analysis (each parameter ±50%, clipped to [0.001, 0.999]); report whether conclusions change | B | P2 | Backlog |
| X-003 | Per-request DB roles (`SET LOCAL ROLE authenticated` + JWT claims) | A | P2 | Backlog |
| X-004 | Concept graph / mastery visualisations, dashboard polish | A+B | P2 | Backlog |
| X-005 | Multi-course UI | A+B | P2 | Backlog |
| X-006 | Hybrid search, HNSW tuning, streaming responses | B | P2 | Backlog |
| X-007 | Frontend lint debt (11 `no-explicit-any` errors in v0 pages; was 12 before A-014) | A | P2 | Backlog |
