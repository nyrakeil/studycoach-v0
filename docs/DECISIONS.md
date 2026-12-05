# Decision log

Append-only. Format: ID, date, status (**Accepted / Provisional / Open / Superseded**), decision, rationale, alternatives. Either developer may add entries. To change a decision, add a new entry that supersedes the old one.

---

**D-001 · 2026-12-05 · Accepted — Modular monolith, no agent framework.**
One FastAPI service, one Next.js app, one Postgres. Orchestration is an explicit Python state machine.
*Rationale:* two developers and 8 days; explicit code is easier to test, trace and evaluate.
*Alternatives:* LangGraph or LangChain agents (extra abstraction and dependencies, harder to trace deterministically); microservices (operational overhead).

**D-002 · 2026-12-05 · Accepted, live-verified 2026-12-05 (TASK_BOARD A-005) — Model `claude-sonnet-5-5` via `ANTHROPIC_MODEL`.**
- `claude-sonnet-4-20250514` was retired on 2026-06-15. Per Anthropic's deprecation page, `claude-sonnet-5-5` is its official replacement, with retirement no sooner than 2027-09-28.
- Per-model parameter profiles live in `services/claude_models.py`:
  - On Sonnet 5.5, `temperature` is never sent (a non-default value returns 400 on Claude 4.7 and later).
  - Thinking is turned off with `between_tools` + effort `low`, because the small `max_tokens` budgets must go to the JSON reply.
  - Unknown models get minimal parameters.
- The server-side refusal fallback is **not** implemented yet; refusals take the explicit error or fallback path.
- *Alternatives:* `claude-sonnet-4-6` (accepts temperature, but retirement no sooner than 2027-02-17).

**D-003 · 2026-12-05 · Resolved by D-026 (stay on 0.34.2) — Anthropic Python SDK version.**
- Stay on `anthropic==0.34.2` for the restore: it works through `extra_body`, and the wire tests prove it.
- Decide in A-011 whether to upgrade to 1.x for typed `output_config` and `messages.parse`.
- If upgraded:
  - The SDK sends API version `2026-10-21`, which rejects `temperature` on every model; the profiles must drop it.
  - Python ≥ 3.10 is required; Render uses 3.12 (ok).
  - `httpx` → `httpx2`.

**D-004 · 2026-12-05 · Accepted — Structured outputs + Pydantic validation.**
Use `output_config.format` (`json_schema`) where the model supports it. Always validate with Pydantic, then validate IDs and citations against the allowed sets. One repair retry, then an explicit error.
*Alternative:* the forced tool-use trick, which `claude-sonnet-5-5` rejects (forced `tool_choice` → 400).

**D-005 · 2026-12-05 · Accepted (signing mode Open → S-002) — Supabase Auth only, verified in the backend.**
- Identity is the JWT `sub`. Verify the signature with an explicit `alg` allowlist, plus `iss = https://<ref>.supabase.co/auth/v1`, `aud = authenticated` and `exp`.
- Keys come from JWKS (`/auth/v1/.well-known/jwks.json`, ES256/RS256). Cache for ≤ 10 minutes and refetch on an unknown `kid`. The legacy HS256 secret is used only if the project hasn't migrated to signing keys.
- The demo uses a **dedicated password-authenticated Supabase account**. No custom demo-JWT system.
- *Alternatives:* keep the random-UUID demo mode (insecure); a custom demo token (a second auth system).

**D-006 · 2026-12-05 · Accepted — Alembic with a pre-assigned linear revision chain.**
- `0001` baseline mirrors the production v0 tables: stamped on production, created on dev.
- Revision order and owners: DATABASE_SCHEMA §6.
- *Alternatives:* Supabase CLI SQL migrations (needs project linking; separate from the Python stack); hand-run SQL (not reproducible).

**D-007 · 2026-12-05 · Open → B-003 — Embedding model and runtime.** (Target confirmed in D-024: 512 MB / 0.1 CPU, budget ≈ 358 MB peak for the whole backend; protocol in D-025.)
- Candidate: FastEmbed `BAAI/bge-small-en-v1.5`, 384 dimensions, ONNX on CPU.
- Benchmark on the **actual Render instance**: peak RSS, cold start, query embedding latency, PDF ingestion latency.
- If peak RSS exceeds about **70% of instance RAM**, or cold start or latency is unacceptable, switch to an external embedding API after evaluating cost and compatibility. Anthropic doesn't offer embeddings; Anthropic's docs point to Voyage AI.
- Record the model ID and dimension per chunk. A dimension change needs a vector column and index migration plus re-embedding.

**D-008 · 2026-12-05 · Provisional — Exact filtered cosine search, no ANN index at first.**
- At assignment scale (a few thousand chunks per user), `WHERE user_id AND course_id ORDER BY embedding <=> q LIMIT k` is fast and has exact recall.
- Add HNSW if p95 search latency > 300 ms.
- pgvector availability on the Supabase project: S-002.

**D-009 · 2026-12-05 · Accepted — Deterministic intervention policy.**
The LLM generates content; a pure function chooses the intervention (BLUEPRINT §7.1). Intervention selection can be unit-tested and evaluated, and is reproducible.

**D-010 · 2026-12-05 · Accepted — BKT as deterministic code with provisional parameters.**
- Parameters: P(L₀)=0.2, T=0.1, S=0.1, G=0.2 (0.25 for MCQ).
- Mastered = p_known ≥ **0.85**, with ≥ 3 valid graded observations and ≥ 2 distinct items. Below 3 observations the state is `insufficient_evidence`.
- The parameters are **uncalibrated prototype assumptions**. A ±50% sensitivity analysis is done if time permits (X-002).
- *Alternative:* LLM-assigned mastery percentages (rejected: unverifiable and non-deterministic).

**D-011 · 2026-12-05 · Accepted — Append-only learner memory.**
- `misconception_observations` (append-only, deduplicated by source) plus the derived `learner_misconception_stats`. Uncertain or novel diagnoses go to `unverified_observations`.
- Failures, fallbacks, low-confidence and unclassified results never change confirmed memory.
- v0 `memory_units` becomes read-only.

**D-012 · 2026-12-05 · Accepted — Citations by chunk ID, validated server-side.**
The model cites the IDs of chunks it was given; the validator checks membership and optional quote substrings.
*Alternative:* Anthropic's citations feature on document blocks. It's incompatible with `output_config.format` in the same request.

**D-013 · 2026-12-05 · Accepted — `/api/v1` namespace; v0 routes kept until cutover.**
v0 routes are unauthenticated. They stay up for the current frontend and are disabled in production (`LEGACY_V0_ROUTES_ENABLED=false`) after A-034.

**D-014 · 2026-12-05 · Accepted — Git flow.**
- Branches: `main` (production), `develop` (integration), one long-lived feature branch per developer.
- Sync by merging `develop`; no rebase or force-push on pushed branches. PRs into `develop`, merge commits.
- Two baselines: `baseline-v0` (original, `87fe8a2`) and `baseline-v0-restored` (created only after live verification passes).

**D-015 · 2026-12-05 · Accepted — Course-scoped, namespaced taxonomy IDs.**
- Examples: course `llm`, concept `llm.sdpa`, misconception `llm.sdpa.scaling_for_efficiency`.
- `courses` table; concepts and misconceptions carry `course_id`. A reusable course taxonomy loader reads reviewed YAML.
- LLM-generated labels are **never** promoted into the confirmed taxonomy automatically; a review queue is a stretch goal.

**D-016 · 2026-12-05 · Accepted — No course PDFs or personal data in the repository.**
The repository is public, so course material may be copyrighted. Evaluation PDFs live outside git; the repo holds only their filenames and SHA-256 hashes.

**D-017 · 2026-12-05 · Accepted — Shared contracts are code; frontend types are generated.**
Request and response models are Pydantic in `app/contracts/`. TypeScript types are generated from FastAPI's OpenAPI schema (`openapi-typescript`). Each engine ships stubs of its interfaces so the other can build against them.

**D-018 · 2026-12-05 · Accepted — Per-user rate limiting, in-process.**
- A sliding window per `user_id` on LLM-heavy routes.
- In-process memory is acceptable because Render runs one instance. Revisit if the service scales out (move to Postgres or Redis).

**D-019 · 2026-12-05 · Accepted — Prompt-injection posture.**
- Student inputs and documents are untrusted data in delimited blocks. The LLM gets no DB access or tools.
- Every output is validated before persistence.
- An adversarial set of 5–10 cases is part of the evaluation. Results are reported as observed mitigation effectiveness, never as immunity.

**D-020 · 2026-12-05 · Accepted — v0 fallbacks are shown, never stored; old fallback rows are hidden on read (A-002).**
- `/orchestrate/diagnose` still returns 200 on an LLM failure, with `llm_fallback=true` and the placeholder text, so the v0 UI keeps working. It writes no `attempts` or `memory_units` row, skips the tutor and drill agents, and returns `attempt_id`/`memory_unit_id` = null (an additive, nullable change to the response).
- `/coach/diagnose` has no fallback: every failure is a 502/503 with no write.
- Rows already written by fallbacks are filtered out on read (prompt memory context, `/me/patterns`, drill lookup) instead of deleted; deletion is a production data change and waits for A-004 approval.
- *Alternative:* return 503 from `/orchestrate/diagnose` on fallback (cleaner, but breaks the deployed v0 frontend, which has no error state for it).

**D-021 · 2026-12-05 · Accepted — v0 error mapping (A-003).**
- App-level handlers: `SQLAlchemyError` → 503 `Database unavailable`; anything else → 500 `Internal server error`. The engine uses `hide_parameters=True`, so logged SQL errors carry no student text.
- LLM network/API errors: tutor and drill fall back deterministically; `/coach/diagnose` → 503. Bad `user_id` → 400 on every v0 route; `limit` bounded to 1–100.
- The v1 error envelope (A-018) replaces this for `/api/v1`.

**D-022 · 2026-12-05 · Accepted (pgvector, Render and DB-role rows superseded by D-024) — Platform facts verified from public endpoints (S-002, partial).**
Checked without any credentials beyond the anon key that already ships in the public frontend bundle. No production data was read or written; the RLS probe returned only row counts.

| Fact | Finding | How verified |
|---|---|---|
| Supabase project | `vvlvvibfwtohfklggzkq` (URL is public in the frontend bundle) | Production frontend JS |
| JWT signing (Q1) | **Asymmetric ES256** (one EC P-256 key in JWKS). The anon key itself is a legacy HS256 JWT (`role=anon`), which is normal for projects with signing keys | `GET /auth/v1/.well-known/jwks.json` → 200 |
| RLS on `attempts`, `memory_units` (part of Q2) | **Effectively on for reads**: the anon key gets 200 with 0 visible rows, while the backend counts 132 attempts | PostgREST `HEAD …?select=id` with `Prefer: count=exact`; backend `/attempts/test` |
| Backend DB role (part of Q2) | **Inferred** to bypass RLS (owner, superuser or `BYPASSRLS`), because it sees rows the anon role can't. Not verified directly | Inference from the row above |
| Anon **write** exposure | Not tested (would write to production) | — |
| pgvector (part of Q3) | Not verified for this project; it is a standard Supabase extension | — |
| Render plan and RAM (part of Q3) | Unknown; needs the Render dashboard | — |
| Vercel | **Three** Vercel projects (`studycoach-v0`, `studycoach-v0-p294`, `studycoach-v0-djxq`) deploy Production from `main`, and each creates a Preview for every pushed branch | GitHub deployments API |

Consequences:
- **D-005 signing mode resolved:** A-012 verifies tokens against JWKS with `algorithms=["ES256"]` (RS256 allowed only if a key with that `alg` appears). No HS256 secret is needed.
- The "anon key can read production tables" concern from the inspection is **not confirmed for reads**. Write exposure stays open until someone checks policies in the dashboard.
- RLS gives the backend no protection (consistent with DATABASE_SCHEMA §4): application-level `user_id` filtering stays mandatory.
- Remaining S-002 items need a human with dashboard or `DATABASE_URL` access: run the three role/RLS queries in DATABASE_SCHEMA §4 plus `select * from pg_available_extensions where name = 'vector'` (read-only), and read the Render plan and RAM. Decide whether the two extra Vercel projects should be removed (they triple preview builds).

**D-023 · 2026-12-05 · Accepted — Misconception file format (A-010).**
- `backend/data/taxonomy/<course>/misconceptions.yaml`: top-level `course_id`, `version`, `review_status` (`draft` until a human has reviewed every entry); entries have exactly `id`, `concept_id`, `name`, `description` (the mistaken belief), `correct` (the accurate view, used for targeted contrast), `status`.
- `app/intelligence/taxonomy.check_misconceptions` is pure and returns every problem; B's loader (B-010) can call it before upserting. When `concepts.yaml` exists, concept references are checked against it automatically.
- Parsed with `yaml.safe_load` only.
- 0003 needs a `correct text` column on `misconceptions` (additive to DATABASE_SCHEMA §2.2; A owns that table).

**D-024 · 2026-12-05 · Accepted — Platform facts confirmed in the dashboards (S-002 complete). Supersedes the unverified rows of D-022.**
Checked by Developer A in the Render and Supabase dashboards on 2026-12-05 and reported to the Claude Code session. Read-only; nothing was changed.

*Confirmed:*

| Fact | Value | Source |
|---|---|---|
| Render instance | **Free** ($0/month): **512 MB RAM, 0.1 CPU** | Render dashboard |
| Render limits | No SSH, persistent disks, scaling or one-off jobs | Render dashboard |
| Render deploy branch | `main` | Render dashboard |
| Render deployed commit | `5206305` ("Phase C"). Its `backend/` is identical to `main`/`baseline-v0` (`87fe8a2`); the 5 later commits touch only the frontend and docs | Render dashboard + `git diff 5206305 87fe8a2 -- backend` (empty) |
| Supabase SQL Editor role | `current_user = postgres`, `rolsuper = false`, **`rolbypassrls = true`** | SQL Editor |
| RLS on v0 tables | **Enabled** on `public.attempts` and `public.memory_units` | SQL Editor |
| pgvector | **Installed**, version 0.8.0 (default 0.8.0) | SQL Editor |
| JWT signing | ES256 via JWKS | Public JWKS endpoint (D-022) |
| CI | PR #1 passed all five checks; backend and frontend green on push and pull_request | GitHub |

*Still assumptions (not independently verified):*
- **The backend's own DB role.** The `postgres` result comes from the SQL Editor, not from the Render `DATABASE_URL` connection. That the backend bypasses RLS is still an **inference** (it sees 132 attempts the anon key can't). Treat it as unverified until `select current_user` runs through the backend's connection (e.g. a temporary diagnostic in a non-production deploy). Either way the design doesn't change: application-level `user_id` filtering is mandatory.
- **Anon write exposure.** RLS is enabled, so writes are denied unless a policy allows them, but the policy list was not reviewed. Check `pg_policies` for the two tables (read-only).
- **Render free-tier behaviour** (idle spin-down and cold starts) is documented by Render but was not measured here.
- **Column-level equality** of `0001_baseline_v0` with production (needs a schema-only dump).

*Consequences:*
- **Embeddings (D-007, B-003):** the peak-memory budget is 70% of 512 MB ≈ **358 MB for the whole backend process** (FastAPI app, SQLAlchemy pool, PDF parsing, embedding model and its runtime together), not for the model alone. With 0.1 CPU, local ONNX inference and PDF ingestion latency may be the binding constraint even if memory fits. Benchmark first; no paid infrastructure and no automatic Render upgrade (D-025).
- **Migrations (S-047):** the free instance has no one-off jobs or shell, so production migrations would run from a developer machine against the production URL after a backup and explicit approval. They are never part of the Render start command.
- **pgvector:** migration 0004 can keep `CREATE EXTENSION IF NOT EXISTS vector`; it is a no-op on production.
- **Rate limiting (D-018):** a single instance is confirmed, so in-process limits are consistent. They reset on restart or spin-down, which is acceptable for the assignment.

**D-025 · 2026-12-05 · Accepted — Embedding benchmark protocol for the 512 MB / 0.1 CPU target (B-003, coordinated with B).**
- **Never benchmark on the production service.** Use one of:
  1. **Primary:** a local Docker container limited to the production envelope: `docker run --memory=512m --memory-swap=512m --cpus=0.1 …`, with the full backend running (not just the model).
  2. **Confirmation (optional):** a separate **free** Render web service from a non-`main` branch, created by a human. Never upgraded, deleted after the benchmark.
- Measure peak RSS of the whole backend process (`/proc/self/status` VmHWM, or `psutil`) across startup + model load, a 30-page PDF ingestion, and 20 query embeddings; also cold start and p50/p95 latencies.
- Decision rule: local FastEmbed only if peak RSS ≤ **358 MB** and latencies are acceptable at 0.1 CPU; otherwise an external embedding API, chosen after a cost and compatibility check (free tier or negligible cost; any paid plan needs human approval).
- Owner: B (B-003). A provides the container recipe and measures the app's baseline RSS without embeddings, so B knows the remaining budget.
- **Baseline measured (A-036, 2026-12-05):** `backend/bench/measure_rss.sh` (Docker, `--memory=512m --memory-swap=512m --cpus=0.1`, `python:3.12-slim`, current `feature/intelligence-engine` code, no DB connection, no embeddings).
  - uvicorn after 60 requests (`/health`, `/openapi.json`, `/api/v1/me`): **VmHWM 89 MB**; cgroup peak 76 MB.
  - All backend modules imported (incl. `anthropic`, `jwt`, `cryptography`, `alembic`): **peak RSS 89 MB**; imports take **≈14 s** at 0.1 CPU, i.e. cold start is CPU-bound.
  - **Remaining budget for embeddings + ingestion ≈ 358 − 90 ≈ 268 MB** (before DB connections and PDF parsing, which B-003 measures as part of the full workload).
  - Measured on an Apple-silicon Mac through Docker (arm64 image); Render runs x86-64, so expect small differences. Re-measure there if the result is near the threshold.

**D-026 · 2026-12-05 · Accepted — Resolves D-003: stay on `anthropic==0.34.2`; structured outputs through `extra_body` (A-011).**
- `app/llm/client.call_structured` sends `output_config.format` (`json_schema`) through `extra_body`, merged with the profile's `effort`. The profile flag `structured_outputs` is true for every listed model (Anthropic docs, 2026-12-05); unknown models get the schema in the system prompt instead.
- SDK 0.34.2 doesn't strip unsupported schema keywords, so `output_schema()` removes them (`minimum`/`maximum`, `minLength`/`maxLength`, `pattern`, `minItems`/`maxItems`, `default`, …) and sets `additionalProperties: false` on every object. Pydantic re-validates every constraint after the call.
- Errors → `LLMError.kind`: 429 → `rate_limited`; connection, timeout, 5xx, 529 and other API statuses → `unavailable`; `refusal` → `refusal`; `max_tokens` → `truncated`; unparsable or invalid output after **one** repair turn → `invalid_output`. SDK retries (2) cover 429/5xx/connection; refusals and truncation are not retried.
- The repair message lists field paths and messages only, never input values.
- `app/llm` is the only package that imports `anthropic` (test-enforced); v0's `claude_json` gets its client from `app.llm.client.get_client`.
- Upgrading to SDK 1.x stays optional (typed `output_config`, `messages.parse`). It would switch the API version to `2026-10-21`, which rejects `temperature` on every model.

**D-027 · 2026-12-05 · Accepted — v1 auth, CORS and error envelope (A-012, A-013, A-018).**
- **Auth:** JWKS only, with an algorithm allowlist (`ES256`; `RS256` only for a JWKS key that declares it). The header `alg` must equal the key's `alg`. HS256 and `none` are rejected outright, and no shared secret is configured, so HS/RS key confusion is impossible. Required claims: `exp`, `sub` (UUID), `iss` = `<SUPABASE_URL>/auth/v1`, `aud` = `authenticated`, `role` = `authenticated`. Leeway 10 s. JWKS cache 10 min; refetch for an unknown `kid` at most every 30 s; JWKS unreachable → 503. Supersedes the planned `SUPABASE_JWT_ALGORITHMS`/`SUPABASE_JWT_SECRET` settings.
- **CORS:** exact-origin allowlist (`CORS_ALLOWED_ORIGINS`) plus an optional full-match regex; `allow_credentials=false` (Bearer tokens, no cookies). The default is localhost only, which **replaces v0's `*`**: the production Render service must set the frontend origin(s) before the next deploy, or the live frontend's requests are blocked.
- **Errors:** handlers are path-aware. `/api/v1/*` gets the envelope; v0 keeps `{"detail"}`. v0 validation errors no longer echo submitted values either.
- **Request IDs:** a pure ASGI middleware echoes a well-formed `X-Request-ID` (`[A-Za-z0-9._-]{1,64}`) or generates a UUID.

**D-028 · 2026-12-05 · Accepted (threshold provisional) — Diagnosis status rules (A-016).**
- The model returns `verdict ∈ {correct, misconception, other_error, unclear}`, IDs, a self-reported confidence and evidence chunk IDs. Code decides the status:
  - `correct` → `no_error`; `unclear` → `low_confidence`.
  - `misconception` with an ID from the course's reviewed taxonomy, a matching concept, and confidence ≥ **0.7** → `confirmed`; below 0.7 → `low_confidence`.
  - `other_error`, or any unknown, foreign-course or concept-mismatched ID → `unclassified`, whatever the confidence.
- Evidence chunk IDs not in the retrieval result are dropped.
- The confidence is the model's own and **uncalibrated**; 0.7 is a prototype value to evaluate in S-041 (diagnosis dataset), not a tuned threshold.
- No answer → `no_error` without an LLM call. LLM failures raise `LLMError`, and the caller writes nothing.
- The taxonomy comes from the YAML through `taxonomy.candidates`/`validate` until migrations 0002/0003 put it in the database; the signatures already take `db`.

**D-029 · 2026-12-05 · Accepted — Learn orchestration details (A-021, A-023).**
- `run_learn` owns the transaction. A failure after the observation was written (e.g. explanation LLM error) **rolls back** the attempt and observation, then records only a `failed` attempt (no diagnosis fields) and the trace, then raises the error envelope with `details.trace_id`.
- `clarify` and `advance` use fixed texts (no LLM call). `ungrounded` uses a fixed "not covered by your materials" text: MVP answer to Q5.
- A targeted assessment is generated for `explain_and_check`, `targeted_contrast` and `prerequisite_remediation` when the explanation is `grounded` or `partially_grounded` (invalid citations already stripped); never when `ungrounded`. Assessment failure **degrades** to `assessment: null` (trace step `failed`) instead of failing the request.
- `target_misconception_id` is passed only when the assessment targets the diagnosed concept (not for prerequisite remediation).
- Retrieval or persistence exceptions → 503 `dependency_unavailable` (generic message).
- The explanation prompt includes the taxonomy's human-reviewed `correct` text as the reference view; the model may only cite retrieved chunk IDs, and anything not validated is removed before the response.

**D-030 · 2026-12-05 · Accepted — Memory and trace persistence details (A-017, A-022).**
- v1 ORM models live in `app/db/`. Foreign keys to B's `courses`/`concepts` (and to `misconceptions`) are declared **only in the migrations**, so A's models load and are testable before B's models exist.
- `record_observation` uses `INSERT … ON CONFLICT DO NOTHING RETURNING` for idempotency, and updates `learner_misconception_stats` only when the observation row was actually inserted. A "confirmed" diagnosis is re-validated against the course taxonomy and refused (`InvalidDiagnosisError`) if it doesn't match, as a second line of defence after diagnosis.
- `learner_misconception_stats` gains `concept_id` (DATABASE_SCHEMA §2.2) so profile reads need no join.
- Traces buffer steps and write them in `finish()`, so a failed run's trace survives the rollback of its learning writes. Step `data` is sanitised: strings ≤ 120 characters, at most 20 items, two levels of nesting.
- The v0 `Attempt` model is **not** extended until migration 0003 is applied; production lacks the columns, and v0 queries would break.

> **Numbering note (2026-12-06).** D-024 to D-030 were assigned independently on both feature branches; the renumbering map is in `docs/INTEGRATION_PLAN.md` §4. **Human-approved 2026-12-06** (subject to B's agreement and the collision check): B's D-024…D-030 become D-031…D-037; D-031…D-039 verified unused on A, B, `develop` and `main`. B's branch is not modified by A. To avoid further collisions, A's new decisions start at **D-040** and B is asked to start new ones at **D-050** until the branches are merged.

**D-040 · 2026-12-06 · Accepted — v0 legacy routes require a verified token (C1 remediation).**
- Every v0 route (`/attempts/*`, `/me/patterns`, `/coach/diagnose`, `/orchestrate/diagnose`, `/orchestrate/drill`) depends on `get_current_user`. The user comes from the token only (`app/core/legacy.legacy_user_id`).
- The `user_id` field is kept as **optional and deprecated** so the deployed frontend keeps working: omitted → token user; not a UUID → 400; another user's ID → 403, and nothing is read or written.
- The three LLM routes count against the per-user `learn` budget (`rate_limited("learn")`), shared with `/api/v1/learn` once it exists.
- `/attempts/test` now counts only the caller's rows (it exposed the global count). `/demo/user` is removed: it advertised a fixed user ID for unauthenticated testing.
- v0 responses keep the `{"detail"}` shape, including 401/403/429.
- A test (`tests/core/test_legacy_auth.py::test_only_public_routes_skip_auth`) fails if any route outside `/`, `/health` and the docs is added without `get_current_user`. It will also cover B's routers after the merge.
- **Deploy impact:** the production frontend must send the Bearer token (A-014) before this backend reaches `main`; otherwise every v0 call returns 401. Ship backend and frontend together.

**D-041 · 2026-12-06 · Accepted — JWKS cache hardening (M1).**
- One thread fetches JWKS at a time (single flight); the others wait up to 6 s for its result. The network call runs outside the lock.
- A failed fetch, or one that yields no usable key, is remembered for 30 s: an outage or a wrong `SUPABASE_URL` costs one outbound call per 30 s instead of one per request.
- If a refresh fails, the last good keys keep working for up to 24 h. With no usable keys the response is 503 `dependency_unavailable`, not 401. An unknown `kid` with a valid key set is still 401, and refetches for unknown kids stay limited to one per 30 s.
- Keys without `alg` are accepted only as ES256 (EC P-256) or RS256 (RSA). Keys with `use` other than `sig`, without `verify` in `key_ops`, or with any other algorithm are ignored; at most 20 keys are read.

**D-042 · 2026-12-06 · Accepted — One v1 error envelope for both engines; CORS on 500s; production config gate (M6, M7).**
- `HTTPException(detail={"code", "message"[, "details"]})` (B's interim shape, B's D-028) is lifted into the envelope when the code is a contract code **for that HTTP status** (API_CONTRACTS §1.1, plus `request_in_progress` for 409) and the message is safe text (printable, no markup or braces, ≤ 300 characters). Otherwise the status default code and message are used. Only flat, short, scalar `details` survive. Plain-string details are kept for 4xx only. B's routes need no change; `APIError` remains the preferred way to raise.
- Unexpected exceptions are turned into the 500 response by a pure ASGI middleware that sits **inside** CORS, so browsers receive the real 500 (with `Access-Control-Allow-Origin` and `X-Request-ID`) instead of an opaque CORS failure.
- With `ENVIRONMENT=production` (or `prod`), startup refuses to run unless: `SUPABASE_URL` is `https://<ref>.supabase.co`; `SUPABASE_JWT_AUDIENCE` is `authenticated`; `CORS_ALLOWED_ORIGINS` lists only `https://` origins (no `*`, no localhost); any `CORS_ALLOWED_ORIGIN_REGEX` is anchored `^https://…$` and rejects a fixed list of foreign origins (e.g. `https://attacker.vercel.app`); `ANTHROPIC_API_KEY` is set; `DATABASE_URL` is not a placeholder. The error lists setting names, never values.
- **Deploy precondition (A-006):** Render must set `ENVIRONMENT=production`, otherwise the gate does not run. The current Render value is unverified.
- **Amendment 2026-12-06 (readiness review): the Alembic guard uses the same production set** (`production`, `prod`) as the startup gate. Previously `migrations/env.py` recognised only `production`. It now also refuses any online command against a hosted-provider URL (Supabase, pooler, Render, Neon, RDS) unless `ALEMBIC_CONFIRM_PRODUCTION=yes`, so a dev `.env` still holding the production URL cannot migrate production by accident. `stamp` stays allowed. `app/core/config_check.migration_guard_problem`, `tests/core/test_migration_guard.py` (including an Alembic run that must stop before connecting).

**D-043 · 2026-12-06 · Accepted (A); integration pending B's 👍 — One rate limiter for both engines.**
- `app/core/ratelimit.py` is the only limiter. Buckets: `learn` (v1 learn + v0 LLM routes, shared), `submissions`, `practice` (new: B's `GET /practice/next`, `RATE_LIMIT_PRACTICE_PER_10MIN`, default 20) and `uploads`.
- B's `learning/http.limited(SUBMIT_LIMIT | GENERATE_LIMIT | UPLOAD_LIMIT)` maps one-to-one onto `rate_limited_user_id("submissions" | "practice" | "uploads")`, which yields the user's UUID exactly as B's routes expect. At merge, B's `SlidingWindowLimiter` and the three module-level limiters are removed (INTEGRATION_PLAN §1).
- Idle keys are swept at most once per minute (fixes the O(n) scan after 10,000 keys, review L2).
- **Limitations, accepted for the assignment:** in-process memory, correct only with one Render instance and one worker process; counts reset on restart or spin-down; a request is counted when admitted, so failed requests use budget. Move to Postgres or Redis before scaling out. Render's start command (worker count) has not been verified from the dashboard.

**D-044 · 2026-12-06 · Provisional (A approves B's contract; final at merge) — Retrieval failure vs insufficient evidence; learn error classes; evidence rule.**
- **`RetrievalUnavailable` (B, `app/contracts/retrieval.py`) is provisionally approved as a shared §4.3 contract exception.** Meaning: `retrieve()` could not run (embedding model or database down). It is an **infrastructure failure** → error branch (503 `dependency_unavailable`, failed attempt + trace, no observation, no mastery evidence). It is never mapped to "ungrounded". **Insufficient evidence** is a normal `RetrievalResult(sufficient=False, reason=…)` → 200 `status: "ungrounded"`, no diagnosis call. A's orchestrator imports the class when present (a placeholder with the same meaning is used until the merge). Approval becomes final when the integration tests in INTEGRATION_PLAN §3 pass.
- `run_learn` failure classes (review L4): `LLMError` → its mapped status; `RetrievalUnavailable`, `SQLAlchemyError`, `httpx.HTTPError`, `ConnectionError`, `TimeoutError`, `OSError` → 503; anything else is a bug → 500 `internal_error`, logged with a stack trace. All three still roll back, record the failed attempt and trace, and write no observation.
- Assessment generation runs inside a SAVEPOINT (`db.begin_nested()`), so a failure inside B's `generate` (including a DB error) is rolled back alone and the request still completes with `assessment: null` (review M2, first part).
- A diagnosis is `confirmed` only with confidence ≥ 0.7 **and** at least one cited chunk that was actually retrieved; otherwise it stays `low_confidence` (unverified, never in stats). Refines D-028 (review L3).

**D-045 · 2026-12-06 · Accepted (A); B's fixtures adopt it at merge — Safe test databases, dev port, Windows encoding.**
- `tests/db_safety.require_disposable_db` runs before any DB-backed test module that creates, drops or downgrades schema. `TEST_DATABASE_URL` must use a local host (or CI's `postgres` service), a database name containing `test` or `ci`, and no hosted provider (Supabase, Render, Neon, RDS, poolers); otherwise the run stops. The URL is never printed. After the merge, B's `pg_engine` fixture calls the same function (INTEGRATION_PLAN §1).
- The local development database uses host port **55432**. 54322 is the Supabase CLI's local database port and clashed with it. CI keeps its service container on 5432.
- Text file I/O names `encoding="utf-8"` (Windows defaults to cp1252); `scripts/export_openapi.py` writes LF line endings so the drift check is stable across OSes. `tests/test_encoding_audit.py` scans `app/`, `tests/`, `scripts/`, `migrations/` and `eval/` and fails on text I/O without an encoding. After the merge it will flag B's `eval/bench/bench_embeddings.py` (`open("/proc/self/status")`), which then needs `encoding="utf-8"`.

**D-046 · 2026-12-06 · Accepted — Structured outputs verified live on SDK 0.34.2 (M4).**
- `scripts/live_check_structured.py --live` sent one diagnosis and one explanation request through the production code path (`call_structured`), with `extra_body.output_config = {effort: "low", format: json_schema}` and `thinking: between_tools` on `claude-sonnet-5-5`. Inputs were synthetic.
- Both requests were accepted (HTTP 200, `stop_reason: end_turn`), both outputs validated against the Pydantic models on the **first attempt** (no repair turn, no SDK retry), and both passed the deterministic checks: the diagnosis mapped to a taxonomy ID with one valid evidence chunk; the explanation's two citations were both retrieved chunks.
- Measured: diagnosis 3,899 ms, 3,913 input / 245 output tokens; explanation 5,733 ms, 1,205 input / 561 output tokens. Total 2 requests, 5,118 / 806 tokens. Record: `docs/verification/m4_structured_outputs_2026-12-06.json`.
- Not covered by this check: other models in `claude_models._PROFILES`, refusal and truncation on the live API (covered offline), and answer quality (that is evaluation, not this check).

**D-047 · 2026-12-06 · Accepted (A); schema part needs B's 👍 in S-004 — Learn idempotency and transaction boundaries (M3, M2).**
- `POST /api/v1/learn` requires `Idempotency-Key: <uuid>`: one key per user action, reused on retry. Scope: unique `(user_id, idempotency_key)` on `attempts`. `X-Request-ID` is not used for this (client-chosen free text, not user-scoped); traces store it as text (≤ 64 chars), so `agent_traces.request_id` becomes `text`.
- Migration 0003 replaces the planned `attempts.request_id uuid` with `idempotency_key uuid`, `request_hash text` (SHA-256 of the canonical request body), `response jsonb` (for replay), `claimed_at timestamptz` and `attempt_count int`, and adds `in_progress` to the status check.
- Protocol (`app/intelligence/idempotency.py`): claim with `INSERT … ON CONFLICT DO NOTHING` in its own committed transaction (exactly one concurrent winner). If the key exists: different hash → 409 `idempotency_conflict`; completed/ungrounded/clarify → replay the stored response with no LLM call and no new evidence; `in_progress` within a 180 s lease → 409 `request_in_progress` + `Retry-After`; `failed`, or `in_progress` past the lease → atomic reclaim (`UPDATE … WHERE status …`, one winner). A reclaimed attempt keeps its id, so observations stay idempotent on `(attempt, attempt_id, misconception)`; a stored diagnosis is reused instead of calling the LLM again.
- Transaction boundaries for the wired endpoint (replaces "run_learn owns one transaction", D-029): (1) claim, commit; (2) retrieval and learner-state reads, then end the transaction **before** each LLM call, so no connection is held idle in a transaction during model calls; (3) one write transaction for attempt fields + observation/stats + trace + stored response, commit; (4) assessment generation in its own transaction (savepoint today, D-044), and the stored response updated after it. On failure: rollback, mark the attempt `failed` (retryable), write the failed trace.
- Verified on Postgres with the assembled chain (`PENDING_CHAIN_DIR`): one winner for 8 concurrent claims and for 5 concurrent reclaims; keys per user; lease expiry; hash mismatch refused.
- **Amendment 2026-12-06 (readiness review): the lease is not an upper bound on the pipeline.** Worst case per LLM task is 60 s × 3 SDK attempts × 2 (repair) ≈ 6 min, and learn has 2–3 tasks, so a slow but live request can be reclaimed after 180 s. **Required in the wiring PR:** fence the terminal write on the `attempt_count` the request claimed (`… WHERE attempt_count = :mine AND status = 'in_progress'`). A request whose fence fails discards its result. Memory writes stay idempotent through their unique `(source_type, source_id[, misconception_id])` constraints. Not exploitable today: `/api/v1/learn` is not wired. **Human decision 2026-12-06: this ownership (fence) fix is a mandatory acceptance criterion before `/api/v1/learn` is exposed.**

**D-048 · 2026-12-06 · Provisional (A); registration at merge needs B's 👍 — A's evaluation runners and LLM usage records.**
- `backend/eval/runners_a.py` implements B's runner signature `(ds, items, cfg, ctx) -> {records, metrics}` and registers through `register(register_runner)` after the merge:
  - **diagnosis** (C2, A1, A3, A4): accuracy, confirmed precision, coverage on taxonomy items, **false-confirmation rate** (confirmed when gold is `none`/`other`), abstention rate, human–human κ, items needing adjudication, failure rate. Memory and orchestration don't change a single diagnosis, so C2/A1/A3 are config-independent. **A4 cannot confirm anything** under D-044 (no retrieved evidence); that is reported, not adjusted. **A2 (no taxonomy) is not registered**: free-text labels have no ID-level prediction to score, so it stays `not_available`.
  - **recurrence** (all ablations): **simulated** learners with oracle diagnoses, measuring memory + policy only; labelled `simulated: true`.
  - **policy** (all ablations): accuracy and confusion against gold interventions; A3 uses the fixed "explain and assess" baseline.
  - **QA through the orchestrator (C2, A1–A4)** is registered only once `POST /api/v1/learn` is wired after the merge (INTEGRATION_PLAN §4).
- Dataset kinds `diagnosis`, `recurrence` and `policy` need entries in B's `eval/datasets.REQUIRED` (`runners_a.A_REQUIRED`), appended in A's secondary section at merge.
- **Usage accounting:** `call_structured` now also emits one record per API response on the `app.llm.usage` logger, with a structured `record.llm_usage` (task, model, attempt, stop_reason, input/output tokens, latency). B's harness `TokenCounter` currently parses the old `claude_json` log line, so after the merge every run through `call_structured` would report **zero tokens**. At merge it switches to `app.llm.usage` (INTEGRATION_PLAN §1, `eval/harness.py`).
- **Amendment 2026-12-06 (methodology, human-requested; approved as revised by the human 2026-12-06):**
  - Diagnosis now reports **raw_label_accuracy** (the model's label before the confirmation gate) separately from the gate-dependent metrics: decision accuracy, evidence-grounded confirmed precision, coverage, false-confirmation rate, **unsupported confirmation rate** (confirmed without retrieved evidence; 0 by construction and reported as an integrity check) and abstention.
  - **A4:** the gate-dependent metrics are marked `not_comparable` (structural under D-044). A4 is compared with C2 on raw_label_accuracy only, and is never presented as evidence of weaker diagnosis.
  - **A2:** not comparable. There is no validated mapping from free-text diagnoses to reference IDs: string matching is unreliable, and a taxonomy-aware mapper would re-introduce the ablated component.
  - **Recurrence** results carry `evidence_type` = "SIMULATION … NOT evidence of real student learning outcomes".

**D-049 · 2026-12-06 · Provisional (A's review of B-003; needs B's reply and human approval) — FastEmbed stays provisional until an integrated benchmark passes; ingestion risks for B.**
- B-003 (B's D-026) measured fastembed in a **standalone process**. A-036 (D-025) measured the backend **without** embeddings. They overlap only in the bare interpreter (≈10–15 MB). Combined estimates:
  - peak RSS 89 + 277 − ~12 ≈ **350–355 MB**;
  - cgroup peak 76 + 235 − ~12 ≈ **≈300 MB**;
  - the ceiling is **358 MB**.
  - The RSS estimate leaves a few MB, before request handling, held upload bytes and concurrent ingestions. That is not a demonstrated pass.
- Decision: **FastEmbed stays provisional**. The integrated run D-025 requires (merged backend image, 512 MB / 0.1 CPU, ingest + concurrent query + `/learn` with a stubbed LLM + a queued upload) decides it. If it fails, use B's hybrid fallback (production-DB writes from a developer machine need approval each time). No paid infrastructure; no Render upgrade.
- Ingestion findings for B (B decides the fixes; INTEGRATION_PLAN §8.2):
  1. ≈4.9 s/page means `MAX_PDF_PAGES=300` takes ≈24 min, longer than `STALE_PROCESSING=15 min`, so a valid ingest is expired while running.
  2. The final `ready` write is not conditional on `status='processing'`.
  3. There is no cap on concurrent ingestions (the embedder lock covers model load only).
  4. Upload bytes are held for the whole ingest.
- **Decision-ID collision:** both branches use D-024…D-030. Proposal in INTEGRATION_PLAN §4: B's move to D-031…D-037 on B's branch before the merge. A human decides which side renumbers.

## Open questions

| # | Question | Owner | Resolve by |
|---|---|---|---|
| Q1 | ~~Which JWT signing mode does the Supabase project use?~~ **Resolved (D-022): JWKS, ES256** | A (S-002) | Done |
| Q2 | Which role does `DATABASE_URL` use; does it bypass RLS; is RLS on for the v0 tables? **Mostly resolved (D-024):** RLS enabled on both tables (confirmed); SQL Editor role `postgres` has `BYPASSRLS` (confirmed). The backend connection's own role is still an assumption | A | Dec 8 (non-blocking) |
| Q3 | ~~Render plan and RAM; is pgvector available?~~ **Resolved (D-024):** Free, 512 MB, 0.1 CPU; pgvector 0.8.0 installed | A (S-002) → B (B-003) | Done |
| Q4 | Dev database: local Docker Postgres + pgvector, or a free second Supabase project? | A+B (S-005) | Dec 6 |
| Q5 | When grounding is insufficient: refuse, or give a general explanation clearly labelled "not from your materials"? MVP: label it and skip the assessment | A | Dec 8 |
| Q6 | Does `partially_correct` count as incorrect in BKT (current choice) or as fractional evidence? | B | Dec 9 |
| Q7 | Keep the v0 exam-context (JEE/NEET) options in the 1.0 UI? Proposal: hide them for the LLM course | A | Dec 9 |
| Q8 | Production cutover timing for v1, and whether production v0 data needs cleanup first (A-004) | A (approval) | Dec 11 |
