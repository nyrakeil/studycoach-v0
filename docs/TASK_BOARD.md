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
| A-006 | Deploy restored v0 to production (merge `develop` → `main`) ⚠ | A | P0 | A-002 ✓, A-005 ✓ | Production `/orchestrate/diagnose` returns `llm_fallback=false` on a real question | Blocked (needs human approval) |
| A-007 | v0 frontend: show a "fallback / LLM unavailable" banner when `llm_fallback=true` | A | P1 | A-001 | Banner shown; no misleading pattern callout | Ready |
| A-008 | CI: GitHub Actions running backend `pytest` and frontend `tsc` + `build` on PRs to `develop` and `main` | A | P0 | A-001 | Green run on a PR | Done: `.github/workflows/ci.yml`; green on PR #1 (run 47542454164) and on push (backend pytest incl. migration tests on a pgvector service; frontend tsc + build) |
| A-009 | Alembic setup + revision `0001_baseline_v0` matching the production DDL (from a schema-only dump) | A | P0 | S-002 | `upgrade head` on an empty dev DB recreates the v0 tables; production plan is `stamp 0001` | Done for dev: up/down/up verified on local pgvector pg17 and in CI (`tests/test_migrations.py`); production guard in `env.py`. **Open:** compare with a production schema-only dump (S-002) |
| A-010 | Misconception taxonomy draft `backend/data/taxonomy/llm/misconceptions.yaml` (~30–40, course-scoped IDs like `llm.sdpa.scaling_for_efficiency`) | A | P0 | B-002 concept IDs (draft) | Every misconception references an existing concept; IDs follow `<concept_id>.<slug>` | Testing: 40 misconceptions over the 23 BLUEPRINT §8.10 draft concepts; validator `app/intelligence/taxonomy.py` + tests. **Open:** human content review (A); re-check against B's `concepts.yaml` when B-002 lands (automatic in `load_misconceptions`) |
| S-002 | Verify platform facts: Supabase JWT signing mode (JWKS ES256/RS256 vs HS256), `DATABASE_URL` role and its `BYPASSRLS`/ownership, RLS status on v0 tables, pgvector availability, Render plan and RAM, Vercel root and environment | A | P0 | — | Findings recorded in DECISIONS.md (D-005, D-007, D-008) and DATABASE_SCHEMA §4 | In Progress: public-endpoint checks done (D-022: ES256 JWKS, RLS on for anon reads, 3 Vercel projects). **Needs a human:** DB role and pgvector queries (read-only), Render plan and RAM |
| S-003 | Contract skeleton: `backend/app/contracts/*` Pydantic models from API_CONTRACTS §4 plus **stub implementations** of each engine interface | A+B | P0 | — | Both engines import contracts; stubs return valid fixed data; `pytest` green | Testing: **A part done** (all §4 types in `app/contracts/`, A stubs in `app/stubs/`, `tests/test_contracts.py`). **B part done:** B contract files reviewed (additive: `AssessmentNotFound`, `IdempotencyConflict` in `contracts/assessment.py`, needs A's 👍); `stubs/knowledge.py`, `stubs/learning.py` with signature and semantics tests (`tests/knowledge`, `tests/learning`) |
| S-004 | Schema freeze: review DATABASE_SCHEMA together; fix revision order | A+B | P0 | — | Both 👍 in a PR comment; changes logged in DECISIONS | Blocked (needs A): B's review notes in D-032; migration-chain blocker in D-031 #1 |
| S-005 | Dev environment per DEVELOPMENT.md: local Postgres + pgvector (or a free dev Supabase project), `.env` from `.env.example` | A+B | P0 | — | Each developer runs the backend and frontend locally; pytest green | In Progress: A uses Option A (Docker `pgvector/pgvector:pg17`); migrations verified there. B: Option A done (local port differs from the doc because of a clash on the B machine); pytest green incl. migration tests |
| S-006 | OpenAPI type generation: `openapi-typescript` dev dependency, `npm run gen:api` → `lib/api-types.ts` | A | P1 | S-003 | Generated file compiles; documented in DEVELOPMENT.md | Backlog |
| B-001 | Review code, blueprint and contracts; record disagreements as DECISIONS entries | B | P0 | — | Comments resolved or logged | Done: 13 items logged in D-031 (items that need A are marked), schema notes in D-032, Q6 resolved |
| B-002 | Concept graph draft `backend/data/taxonomy/llm/concepts.yaml` (~20–25 concepts, prerequisite edges) + acyclicity validator | B | P0 | — | Validator passes; topological order printed; IDs `llm.<concept>` | Testing: `data/taxonomy/llm/concepts.yaml` (exactly the 23 §8.10 IDs, 33 direct edges incl. all §8.10 example edges, `review_status: draft`); `app/knowledge/concepts.py` (Kahn order + cycle report); `scripts/check_taxonomy.py --course llm` prints the order and passes A's `load_misconceptions` (40/40). **Open:** human content review |
| B-003 | Embedding benchmark **on the intended Render instance**: FastEmbed `bge-small-en-v1.5` peak RSS, cold start, query embedding latency, PDF ingestion latency; compare with an external API (cost and compatibility) | B | P0 | S-002 (Render plan) | D-007 decided with numbers; keep local if peak RSS ≤ ~70% of instance RAM | Blocked (needs B on Render): reproducible benchmark `backend/eval/bench/` run under emulated free-tier limits (512 MB, 0.1 CPU): batch 1 → peak RSS 277 MB, query p95 0.20 s, cold start 10.8 s, 50-page ingest 244 s. Provisional decision D-033 (local FastEmbed, batch 1). **Open:** confirm on a throwaway free Render service |
| B-004 | Evaluation material: pick course PDFs (license check; **not committed** to the public repo), draft retrieval questions with gold pages | B | P1 | — | ~30 questions with gold pages; storage location documented | Blocked (needs the course PDFs from B): storage done: `backend/eval/private/pdfs/` (gitignored, plus a global `*.pdf` ignore), `eval/pdf_manifest.py` (filename + SHA-256 + pages), `eval/datasets/README.md` (manifest, rules), `retrieval.template.yaml`. Questions are drafted once PDFs are placed there |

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
| A-011 | Structured LLM service `app/llm`: `call_structured` (Pydantic, `output_config.format` JSON schema where supported, repair retry, `LLMError` kinds, data-block prompts). Decide on the SDK 1.x upgrade (D-003) | A | P0 | A-001, S-003 | Unit tests per error kind; no other module imports `anthropic` | Backlog |
| A-012 | Auth: `get_current_user` (JWKS or HS256 per S-002, alg allowlist, `iss`/`aud`/`exp`/`sub`); `GET /api/v1/me` | A | P0 | S-002 | Tests: valid, expired, wrong `aud`, wrong `iss`, `alg=none`, HS/RS confusion, bad signature → 401 | Backlog |
| A-013 | CORS allowlist `CORS_ALLOWED_ORIGINS` (+ optional preview regex) | A | P0 | — | Disallowed origin gets no ACAO header | Backlog |
| A-014 | Frontend auth: password demo account sign-in, Bearer token in `lib/api.ts`, remove random-UUID demo mode | A | P0 | A-012 | Every v1 call sends the token; a signed-out user is redirected | Backlog |
| A-015 | Migration `0003_misconceptions_memory` (+ RLS enabled) | A | P0 | A-009, B-010 | Up, down, up on dev passes | Backlog |
| A-016 | Diagnosis v1: taxonomy candidates, validation to allowed course IDs, confidence → status | A | P0 | A-011, A-010 | Invalid or foreign IDs → `unclassified`; tests for every status | Backlog |
| A-017 | Memory v1: append-only observations, stats in the same transaction, dedupe, unverified table, no writes on failure | A | P0 | A-015 | Duplicate source → `duplicate`; failure → no rows | Backlog |
| A-018 | v1 error envelope + exception handlers + request ID | A | P0 | — | Contract-shaped errors in tests | Backlog |
| A-019 | Per-user rate limiting for `/learn`, submissions, uploads (`core/ratelimit.py`) | A | P0 | A-012 | 21st learn request in 10 min → 429 + `Retry-After` | Backlog |
| B-010 | Migration `0002_courses_concepts` + reusable course taxonomy loader `scripts/load_taxonomy.py` (idempotent, cycle check, course-scoped ID check) | B | P0 | A-009, B-002 | Loader re-run is a no-op; a cycle fails the load | Testing: `0002` (+RLS), `app/db/models_knowledge.py`, `app/knowledge/taxonomy_loader.py` (validate-then-upsert, deprecate-never-delete, exact edge sync; misconceptions upserted once A's 0003 table exists, via A's validator), `scripts/load_taxonomy.py` (`--dry-run`, production guard). DB tests in `tests/knowledge/test_taxonomy_loader.py`; dev DB seeded (23 concepts, 33 edges), re-run → no changes |
| B-011 | Migration `0004_documents_vectors` (pgvector, `embedding_model` + `embedding_dim`, RLS) | B | P0 | B-010, B-003, S-002 | Up, down, up on dev | Blocked (needs A-015 `0003`): written to the agreed chain in `migrations/pending/0004_documents_vectors.py` (extension in `extensions` schema if present, `vector(384)`, partial index, RLS); up/down tested on the test DB through the `b_pending_schema` fixture; moves to `versions/` when 0003 merges (D-031 #1) |
| B-012 | PDF ingestion: limits, magic bytes, SHA-256 dedupe, `pypdf` per page, page-aware chunking | B | P0 | B-011 | Tests with fixture PDFs (generated, not course material) | Testing: `app/knowledge/{ingestion,chunking}.py`; synchronous checks (size, magic bytes, encrypted/unreadable → 415, pages → 413, per-user SHA-256 dedupe, quota 20), background parse → chunk (~400 tokens, page-aware) → screen → embed → one transaction; PDF bytes never stored; stale `processing` → `ingestion_interrupted`. DB tests on generated PDFs |
| B-013 | Embedding module per D-007 | B | P0 | B-003 | Model ID and dimension recorded per chunk | Testing: `app/knowledge/embeddings.py` (fastembed lazy load, BGE query prefix, batch 1; `hash` provider for tests, refused in production); model ID + dim stored per chunk; retrieval filters on the model |
| B-014 | Retrieval: user/course-filtered cosine top-k + sufficiency check | B | P0 | B-012, B-013 | Cross-user test: never returns another user's chunks | Testing: `app/knowledge/retrieval.py` + `grounding.assess_sufficiency` (τ from settings); cross-user, cross-course, other-model and unready-document tests; embedding/DB failure → `RetrievalUnavailable` (additive contract), never "ungrounded" |
| B-015 | Document injection screening at ingestion (flag and quarantine) | B | P1 | B-012 | Fixture injected PDFs flagged; quarantined chunks never retrieved | Testing: `app/knowledge/screening.py` (instruction override, role/delimiter spoofing, grading manipulation, ID spoofing, exfiltration); injected generated PDF → quarantined chunks excluded from retrieval (test) |
| B-016 | Knowledge graph service: prerequisites, successors, `weak_prerequisites`, `validate_acyclic` | B | P0 | B-010 | Unit tests incl. cycle detection | Testing: `app/knowledge/graph.py` (topological `list_concepts`, `prerequisites(depth)`, `successors`, `weak_prerequisites` = direct, ≥1 observation, p < 0.5, weakest first; deprecated concepts hidden); DB tests on the loaded llm taxonomy |
| B-017 | Documents API (upload, list, get, delete) + retrieval search endpoint | B | P0 | B-012, A-012 (override in tests) | Contract tests; 404 for other users' documents | Testing: `app/knowledge/api.py` (`POST/GET/DELETE /api/v1/documents`, `POST /api/v1/retrieval/search`; 202 new / 200 duplicate, background ingestion, upload limit 10/day). Auth via `app/learning/http.py` seam: A's `get_current_user` when merged, else **fail-closed 401**; API tests override it (`tests/test_b_api.py`, incl. cross-user 404s) |

## Milestone 2 — Adaptive learning (Dec 8–10)

| ID | Task | Owner | Pri | Depends on | Acceptance criteria | Status |
|---|---|---|---|---|---|---|
| A-020 | Intervention policy `select()` (pure, precedence per BLUEPRINT §7.1) | A | P0 | S-003 | One test per branch (≥ 11) | Done (`app/intelligence/policy.py`; 12 branch + 6 precedence tests) |
| A-021 | Orchestrator + `POST /api/v1/learn`: state machine incl. ungrounded, low-confidence, unclassified, weak prerequisite, repeated, mastered and failure branches | A | P0 | A-016, A-017, A-020, B-014, B-016, B-022 (stubs acceptable first) | Branch tests with fake services; failure path writes no observations | Backlog |
| A-022 | Traces: migration `0006`, `TraceRecorder`, `/api/v1/traces` | A | P0 | A-015 | Every learn and submit run has a trace; no raw prompts stored | Backlog |
| A-023 | Grounded explanation generation with chunk-ID citations + validation via B-018 | A | P0 | A-011, B-018 | Invalid citations → `partially_grounded`/`ungrounded`, never shown as valid | Backlog |
| A-024 | Profile API: misconception stats, history, mastery (from B), unverified count | A | P0 | A-017, B-022 | Contract tests | Backlog |
| B-018 | Citation validator (`validate_citations`) | B | P0 | B-014 | Unknown chunk ID / bad quote → invalid | Testing: `app/knowledge/grounding.validate_citations` (membership + normalised quote substring, dedupe) |
| B-020 | Migration `0005_assessment_mastery` (+ RLS) | B | P0 | B-011 | Up, down, up on dev | Blocked (needs A-015 `0003`): `migrations/pending/0005_assessment_mastery.py` as in DATABASE_SCHEMA §2.4 (+RLS), ORM `app/db/models_learning.py`; up/down tested via `b_pending_schema` (with a test-only `misconceptions` stand-in for the FK) |
| B-021 | Assessment generation (private rubric and expected answer; public view) | B | P0 | A-011, B-020 | Public schema never contains the rubric (test) | Testing: `app/learning/assessment.py` (grounded-only, cites retrieved chunks, MCQ checks, ID checks before the LLM; `to_public` is the only serializer) via `app/learning/ports.py` (LLM seam: `app.llm.client` when merged, else adapter over `call_claude_json` with delimited untrusted blocks + 1 repair retry). D-034 |
| B-022 | BKT mastery: deterministic update, idempotent per submission, `insufficient_evidence` (<3 valid), mastered = p ≥ 0.85, ≥3 obs, ≥2 distinct items | B | P0 | B-020 | Unit tests with worked numbers; replay is a no-op | Testing: `app/learning/bkt.py` (pure; worked numbers 0.2 → 0.5765 → 0.8737 → 0.972) + `app/learning/mastery.py` (`get_mastery` prior, `apply_evidence` idempotent on submission_id with row lock, never commits; `consecutive_incorrect` for the remediation loop) |
| B-023 | Grading + `POST /assessments/{id}/submissions`: idempotency, one transaction (submission + BKT + observation through A's interface) | B | P0 | B-021, B-022, A-017 (stub ok) | Retry returns the same result; key reuse with a different answer → 409; grading failure → no writes | Testing: endpoint `POST /api/v1/assessments/{id}/submissions` + `GET /assessments/{id}` in `app/learning/api.py` (409/404/502/503/429 mapping, 20 per 10 min). Service `app/learning/grading.submit` owns one transaction (submission + BKT + observation via memory port + status), replay without LLM call, 409 on key reuse/already graded, LLM or memory failure → no writes; recommendation rules D-034 |
| B-024 | Prerequisite reasoning helper for the policy (weak prerequisites from mastery) | B | P0 | B-016, B-022 | Tests | Testing: `graph.weak_prerequisites` (direct, ≥1 observation, p < 0.5, weakest first) + remediation target in `grading.recommend` (2 consecutive non-correct → weakest prerequisite) |
| B-025 | Concepts API + `GET /practice/next` | B | P1 | B-016, B-022 | Contract tests | Testing: `GET /api/v1/courses/{id}/concepts`, `GET /api/v1/concepts/{id}` (prerequisites, successors, misconceptions from A's YAML), `GET /api/v1/practice/next` (resume open item, else deterministic target per D-035, grounded generation only, 20 per 10 min); `app/learning/practice.py` branch tests |

## Milestone 3 — Frontend and integration (Dec 9–11)

| ID | Task | Owner | Pri | Depends on | Acceptance criteria | Status |
|---|---|---|---|---|---|---|
| A-030 | Dashboard (minimal: next recommendation, recent activity) | A | P1 | A-024 | Renders with demo data | Backlog |
| A-031 | Diagnosis / learn UI: grounding state, citations, diagnosis status, intervention, assessment hand-off | A | P0 | A-021 | All statuses visibly distinct; ungrounded and failure never look like a diagnosis | Backlog |
| A-032 | Cognitive profile UI: misconceptions with history; mastery incl. "insufficient evidence" | A | P0 | A-024 | No percentage shown in the insufficient-evidence state | Backlog |
| A-033 | Execution inspector UI (trace list + steps) | A | P1 | A-022 | Shows decisions and timings | Backlog |
| A-034 | Cutover: frontend on v1; `LEGACY_V0_ROUTES_ENABLED=false` in production ⚠ | A | P0 | A-031, B-032 | v0 routes return 404 in production | Backlog |
| A-035 | `scripts/reset_demo_user.py` (scoped to `DEMO_USER_ID`, `--confirm`) + demo account setup docs | A | P1 | A-017, B-023 | Refuses other IDs (test); production run ⚠ | Backlog |
| B-030 | Knowledge base UI: upload, ingestion status, list, delete | B | P0 | B-017 | Shows processing, ready, failed and flagged states | Testing: `app/knowledge/page.tsx` (upload, 5 s polling while processing, ready/failed with reason, flagged-chunk notice, delete). Client `components/knowledge/client.ts` (Supabase bearer token; interim until A's `lib/api.ts` adds it). `tsc` + `build` pass; not yet exercised against a live backend because v1 auth (A-012) is not merged (endpoints fail closed). |
| B-031 | Study workspace: concept browser with prerequisites, grounded Q&A entry | B | P1 | B-025, A-021 | Uses `/learn` for questions | Testing (partial): `app/study/page.tsx` concept browser (topological list, prerequisites, successors, misconceptions). Q&A entry links to `/diagnose` until A-031's `/learn` UI exists. Client `components/knowledge/client.ts` (Supabase bearer token; interim until A's `lib/api.ts` adds it). `tsc` + `build` pass; not yet exercised against a live backend because v1 auth (A-012) is not merged (endpoints fail closed). |
| B-032 | Practice UI: answer, grade, feedback, mastery change (incl. insufficient evidence) | B | P0 | B-023 | Idempotent submit on double click | Testing: `app/practice/page.tsx` (one idempotency key per item reused on retry, button disabled while grading, MCQ/short answer, feedback, criteria, mastery change incl. insufficient evidence, recommendation, empty state when no material). Client `components/knowledge/client.ts` (Supabase bearer token; interim until A's `lib/api.ts` adds it). `tsc` + `build` pass; not yet exercised against a live backend because v1 auth (A-012) is not merged (endpoints fail closed). |
| S-030 | End-to-end integration on `develop`: upload → learn → assess → grade → profile → trace | A+B | P0 | M2 tasks | Manual run recorded; issues triaged | Backlog |
| S-031 | Automated e2e/API tests for every branch in BLUEPRINT §7.1 (LLM mocked) | A+B | P0 | S-030 | In CI | Backlog |

## Milestone 4 — Evaluation and delivery (Dec 11–13)

| ID | Task | Owner | Pri | Depends on | Acceptance criteria | Status |
|---|---|---|---|---|---|---|
| S-040 | Evaluation harness: configs C0–C2 + ablations A1–A4 (−memory, −taxonomy, −conditional orchestration, −retrieval), same model and data; `split: dev\|test` | B (A) | P0 | S-031 | One command produces a results file per config | Testing: `backend/eval/{harness,configs,metrics,datasets,runners,agreement}.py`. `python -m eval.harness --dataset … --configs … --split test` writes one JSON per config (commit, model, dataset SHA-256, n, bootstrap 95% CI, failure rate, latency, tokens). B runners: retrieval (hit@1/3/5, MRR), grading (LLM vs gold, human κ), QA C0/C1 (LLM-judged correctness, citation validity, abstention). Refuses draft datasets on `test`; no LLM without `--live`. **A:** register diagnosis/recurrence/policy and orchestrated C2–A4 runners via `eval.runners.register_runner` (D-037). Offline tests only; no live run yet |
| S-041 | Datasets A: diagnosis (~30), recurrence (**simulated**, ~10), policy scenarios (~25) | A | P0 | A-010 | Held-out `test` split separate from prompt-tuning `dev` | Backlog |
| S-042 | Datasets B: retrieval (~30), grounded QA (~30), grading (~30) | B | P0 | B-004 | Gold labels; held-out split | Blocked (needs course PDFs, B-004, and human labels): templates `eval/datasets/{retrieval,qa,grading}.template.yaml` validated by `eval/datasets.py`; κ script `eval/agreement.py` (S-043) |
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
| X-007 | Frontend lint debt (12 `no-explicit-any` errors in v0 pages) | A | P2 | Backlog |
