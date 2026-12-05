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

**D-003 · 2026-12-05 · Open — Anthropic Python SDK version.**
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

**D-007 · 2026-12-05 · Open → B-003 — Embedding model and runtime.**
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

**D-022 · 2026-12-05 · Accepted — Platform facts verified from public endpoints (S-002, partial).**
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

**D-024 · 2026-12-05 · Provisional (B-001) — Developer B's review of code, blueprint and contracts.**
Each item says what B will do. Items marked *needs A* wait for A's 👍; nothing here changes an A-owned file.

1. **Migration chain vs. unmerged 0003 (*needs A*).** DATABASE_SCHEMA §6 says "write yours against the agreed `down_revision` anyway". In practice, a revision whose `down_revision` (`0003`) does not exist makes Alembic fail to load the script directory, so every `alembic` command and `tests/test_migrations.py` would fail in CI. B therefore keeps `0004_documents_vectors` and `0005_assessment_mastery` in `backend/migrations/pending/` (not on Alembic's version path) with the agreed `down_revision`s, and moves them into `versions/` in the same PR that follows A-015's merge. Until then, B's DB-backed tests build B's tables from the ORM metadata on the disposable test database. **Request to A:** land `0003` early in M1. 0005 cannot exist without it (`assessments.target_misconception_id` references `misconceptions`).
2. **`CREATE EXTENSION vector WITH SCHEMA extensions` fails on plain Postgres** (local Docker and the CI service have no `extensions` schema). 0004 creates the extension in `extensions` when that schema exists (Supabase), otherwise in the default schema, and no-ops when it is already installed. The `vector` type and the `<=>` operator are then resolved through `search_path`. **To verify (S-002, read-only):** `show search_path` for the `DATABASE_URL` role on Supabase includes `extensions`.
3. **The 384-dimension column depends on D-007.** `vector(384)` holds only if the model stays `bge-small-en-v1.5` (local, or the same model served by an API). 0004 is finalised after B-003. Every chunk records `embedding_model`/`embedding_dim`, and retrieval filters on the model.
4. **Sufficiency thresholds τ₁=0.55 / τ₂=0.45 are probably too low for bge-small.** BGE cosine similarities are compressed into a high band, so unrelated text often scores above 0.5. The thresholds become settings (`RETRIEVAL_TAU1`, `RETRIEVAL_TAU2`), queries use the BGE query instruction prefix, and the B-003 benchmark measures related vs. unrelated similarity. Final values are calibrated on the retrieval set (B-004/S-042); until then they are explicitly provisional.
5. **Second submission to an already graded item.** The schema has `UNIQUE (assessment_id)` (one graded answer per item), but the contract only described key reuse. A new key on a graded item returns **409 `idempotency_conflict`**; no new error code is added. `submit()` raises `IdempotencyConflict` for both (API_CONTRACTS §4.8).
6. **When grading produces a misconception observation.** BLUEPRINT §7 step 15 says "if graded evidence confirms it"; ARCHITECTURE §5 says "if incorrect with the targeted misconception". B's grader output therefore includes `misconception_evident` + `confidence`. Only an incorrect or partially correct answer on an item that has a `target_misconception_id` produces a `DiagnosisResult` for `record_observation(source_type="assessment")`: `confirmed` if evident with confidence ≥ 0.7 (same threshold as diagnosis), otherwise `low_confidence` (unverified path). Correct answers and grading failures never produce observations.
7. **Q6 resolved for the MVP:** `partially_correct` counts as **incorrect** in BKT (conservative; BLUEPRINT §8.8). Fractional evidence can be revisited with X-002.
8. **Remediation loop (§7.1 "at most 2 loops").** Computed by B from `mastery_events`: after 2 consecutive incorrect results on a concept, the recommendation is still `remediate`, but with `target_concept_id` set to its weakest direct prerequisite (if any). This keeps the `Recommendation` contract unchanged.
9. **Interrupted ingestion.** Ingestion runs as an in-process background task. If Render restarts mid-ingestion, a document would stay `processing` forever. Reads mark documents still `processing` after 15 minutes as `failed` with `error_code=ingestion_interrupted`, so the UI never spins indefinitely.
10. **Quarantined chunks are embedded too.** `document_chunks.embedding_model`/`embedding_dim` are `NOT NULL`, so screened-out chunks are embedded like the others and excluded from retrieval by the `WHERE NOT quarantined` filter. This avoids a schema change at the cost of a few extra embeddings.
11. **Until A's modules land, B uses seams, never fakes in production:**
    - *LLM:* B calls a thin B-side port that uses `app.llm.client.call_structured` when it exists and, until then, an adapter over the current shared entry `services.claude_json.call_claude_json`. The adapter maps `ClaudeResponseError` and the no-key `{"fallback": true}` reply to `LLMError`, so they are never treated as content. Tests inject `app.stubs.llm`.
    - *Auth:* B's routers depend on a **fail-closed** placeholder (always 401) until A-012's `get_current_user` exists. Tests override it.
    - *Memory:* `submit()` resolves `app.intelligence.memory.record_observation` lazily. If it is missing, no observation is written (logged), never a fake one.
12. **Dependencies:** `app/intelligence/taxonomy.py` imports `yaml`, but PyYAML is not in `requirements.txt` (it is only installed transitively via `anthropic → tokenizers → huggingface-hub`). B appends an explicit `PyYAML` pin with the loader (B-010). That is an addition, not a bump.
13. **Windows portability (for A):** `tests/test_contracts.py::test_production_code_never_imports_stubs` and `tests/test_llm_migration.py::test_retired_model_not_used_as_literal` read files without `encoding="utf-8"` and fail on Windows (cp1252). CI on Linux is unaffected. Suggested fix: pass `encoding="utf-8"`.

**D-025 · 2026-12-05 · Open (S-004 input from B) — Schema review notes for B's tables. No change is applied without A's 👍.**
B implements DATABASE_SCHEMA §2.1, §2.3 and §2.4 **as written**. Proposed refinements, all additive and optional for the MVP:
- `documents`: enumerate `error_code` (`parse_failed`, `no_text`, `too_many_pages`, `embedding_failed`, `ingestion_interrupted`) in a CHECK; `byte_size > 0`.
- `document_chunks`: allow `embedding`, `embedding_model` and `embedding_dim` to be NULL for quarantined chunks, with `CHECK (quarantined OR embedding IS NOT NULL)`. That would save embedding flagged chunks (see D-024 #10).
- `assessments`: `CHECK (kind <> 'mcq' OR options IS NOT NULL)`.
- `assessment_submissions`: index `(user_id, created_at DESC)` for practice history.
- `mastery_states`: index `(user_id, course_id)` for the profile query.
- `mastery_events`: add `assessment_id` so `distinct_items` can be rebuilt from events alone (today it lives only in `mastery_states`).
- Revision order unchanged. The blocker is the 0003 dependency (D-024 #1).

**D-026 · 2026-12-06 · Provisional (B-003; resolves D-007 pending confirmation on Render) — Local FastEmbed `bge-small-en-v1.5`, batch size 1; chunks ≤ ~480 tokens; provisional τ₁/τ₂ = 0.60/0.50.**
Benchmark: `backend/eval/bench/` (reproducible Docker image, model cached at build time, runtime offline). Results: `backend/eval/results/b003_embeddings_*.json` and the README next to them. These are emulated Render free-tier limits (512 MB without swap, 0.1 CPU) on a developer machine, n=1 per configuration. **They are not yet measured on Render**; Developer B confirms on a throwaway free service.

| Rule (from D-007 / B-003) | Result at 512 MB / 0.1 CPU | Verdict |
|---|---|---|
| Peak RSS ≤ ~360 MB (≈70% of 512) | batch 8: **493 MB** (fails, near OOM); **batch 1: 277 MB** | Pass with batch 1 |
| Query latency acceptable | batch 1: p50 0.10 s, p95 0.20 s (n=30) | Pass |
| Cold start | 10.8 s (import 7–9 s, load ~2.5 s, first query 0.2 s) | Acceptable with lazy load; see below |
| 50-page PDF ingestion | 244 s at batch 1 (0.34 chunks/s; 27 s at 1 CPU) | Slow but asynchronous |

Decision:
- Keep **local FastEmbed** on Render with `EMBEDDING_BATCH_SIZE=1` and `EMBEDDING_THREADS=1` (defaults). The model is downloaded in the **build** step into `EMBEDDING_CACHE_DIR`, so the runtime never downloads.
- Consequences:
  - Ingestion is a background task and the document shows `processing` for about 4 minutes per 50 pages. While it runs, it shares the 0.1 CPU with requests, so other endpoints slow down.
  - For the demo, upload the course PDFs well before presenting.
  - The model loads lazily on the first embedding call: about 11 s extra on the first retrieval after each Render cold boot.
- **Hybrid fallback** if the Render confirmation shows higher memory or unacceptable latency: keep query embedding on Render (252 MB, p95 0.20 s) and compute ingestion embeddings off-Render with the same model. Vectors are compatible because `embedding_model` is identical. That needs a CLI ingestion path (not built yet), and writing to the production DB with it needs approval each time.
- **Free-tier APIs: not viable as the primary path.**
  - Hugging Face Inference Providers give free users about $0.10 of credits per month.
  - Voyage's current free tier appears to cover only its newer model series, and its dimensions (256–2048) would change the `vector(384)` column. Pricing is [U] and must be re-checked before any switch.
  - No paid infrastructure is used.
- **Chunk size:** bge-small embeds at most 512 tokens and silently truncates the rest, so chunks target ~400 tokens (cap ~480, overlap ~80) instead of the blueprint's 500–800 (`app/knowledge/chunking.py`).
- **Thresholds:** related pairs scored 0.61–0.73 and unrelated pairs 0.31–0.57, so the blueprint's 0.55 accepts unrelated text. Provisional defaults are τ₁ = 0.60 and τ₂ = 0.50 (`RETRIEVAL_TAU1`/`RETRIEVAL_TAU2`). Recalibrate on the retrieval dev split (B-004/S-042) before reporting.

**D-027 · 2026-12-06 · Provisional (B-021/B-023) — Generation, grading and recommendation semantics.**
- **Generation.** No item is generated from insufficient retrieval: the call is rejected before the LLM runs. The item must cite at least one *retrieved* chunk ID, otherwise `LLMError(invalid_output)` and nothing is stored. Concept and target misconception are checked deterministically before the call: active concept of the course; misconception namespaced under the concept and present in A's reviewed YAML. An MCQ needs exactly 4 distinct options, with `expected_answer` equal to one of them.
- **Grading.** `criteria_met` keeps only criteria that exactly match the stored rubric (case and whitespace normalised). The LLM cannot add criteria.
- **Observation from grading (D-024 #6).** Recorded only when the item has a target misconception and the verdict is not `correct`. Status:
  - `confirmed` only if `misconception_evident` and confidence ≥ 0.7;
  - otherwise `low_confidence`, which A's memory stores as unverified, never as evidence.
  It goes through A's `record_observation` inside the same transaction. If memory raises, everything rolls back. Until A-017 merges the port writes nothing.
- **Recommendation** (deterministic):
  - not correct → `remediate`. Target: the same concept, or after **2 consecutive non-correct** answers on it, the weakest direct prerequisite (D-024 #8).
  - correct and `mastered` → `advance` to the first successor whose direct prerequisites are all mastered (or `null`).
  - otherwise → `practice_more`.
- **Replay.** Verdict, score, feedback, criteria and mastery change are returned from storage. The recommendation is **recomputed**, so it can differ if mastery changed in between. That is acceptable, because the recommendation is advice and not evidence.
- **FK to misconceptions.** `assessments.target_misconception_id` references A's table, so the taxonomy loader must have synced misconceptions before a targeted item is stored. That is already the case through `scripts/load_taxonomy.py` once A's table exists.

**D-028 · 2026-12-06 · Provisional (B-017/B-025) — B's HTTP layer: practice selection, interim auth/errors/rate limits.**
- **`GET /practice/next` target, first match wins** (`app/learning/practice.py`):
  1. resume the open item, with no LLM call;
  2. a recurring misconception from A's memory on a concept that is not mastered → targeted item;
  3. two consecutive non-correct answers on a concept → its weakest direct prerequisite;
  4. a concept in progress without weak prerequisites;
  5. the frontier: the first not-mastered concept in topological order whose direct prerequisites are all mastered;
  6. everything mastered → `advance` with no item.

  If retrieval for the target concept is insufficient, the response carries the recommendation with `assessment: null` and a reason asking for course material. No LLM call is made in that case.
- **GET with side effect.** `practice/next` may create an item, as the contract specifies. It is rate-limited like learn (20 per 10 min) and resumes the open item instead of generating a second one.
- **Interim auth (until A-012).** `app/learning/http.get_current_user` fails closed (401). When `app.core.auth` exists, it is used automatically. B's routers mount in the `# --- learning engine routers (B) ---` block of `main.py`, as TEAM_WORKSPACE allows.
- **Interim error shape (needs A's 👍).** B's routes raise `HTTPException(detail={"code", "message"})` with the §1.1 codes and statuses. A's `core/errors.py` handler can lift `detail` into the top-level envelope without route changes.
- **Interim rate limiter.** An in-process sliding window per user (`http.SlidingWindowLimiter`): submissions 20 per 10 min, practice/next 20 per 10 min, uploads 10 per day. It resets on restart and is only correct with a single instance. Replace it with A's `core/ratelimit.py` when that lands.
- **Additive response models.**
  - `ConceptDetail` for `GET /concepts/{id}`: `ConceptOut` plus `course_id`, `prerequisites` / `successors` as `{concept_id, name}`, and `misconceptions` as `{misconception_id, name}`.
  - `PracticeNext` `{recommendation, assessment}` and `SearchRequest`.

  These live in B's modules, and the OpenAPI schema exposes them for `npm run gen:api` (S-006).
- **Dependency.** `python-multipart==0.0.20`, needed by FastAPI for the multipart upload.

**D-029 · 2026-12-06 · Provisional (B-030..B-032) — Frontend types and client for B's pages.**
- `lib/api-types.ts` is **generated**. The command was `openapi-typescript@7.4.4` over `app.openapi()` from `backend/main.py`, so B's pages use generated types rather than hand-written duplicates. S-006 (A) still owns adding `openapi-typescript` as a dev dependency and the `npm run gen:api` script that reproduces this file. Until then, regenerate with the same command in any PR that changes a response model.
- B's pages call the API through `components/knowledge/client.ts`. It sends the Supabase access token as a Bearer token and reads both the `{error:{...}}` and `{detail:{...}}` error shapes. Switch to A's `lib/api.ts` once it injects the token (A-012/A-030).
- Nav entries are added in a marked B block in `components/Shell.tsx` (TEAM_WORKSPACE).

**D-030 · 2026-12-06 · Provisional (S-040) — Evaluation harness rules and extension point for A.**
- **Runner registry.** One runner per (dataset, config): `eval.runners.register_runner(dataset, [configs], fn)`. Pairs without a runner are written as `status: not_available`, never estimated.
  - B registered: retrieval for the configs with retrieval (C1, C2, A1–A3; the result is config-independent because all of them use the same retriever); grading under C2 (a component evaluation); QA for C0/C1.
  - A registers diagnosis, recurrence (simulated, labelled as such) and policy, plus QA for C2/A1–A4 through the orchestrator.
- **Safety.**
  - Without `--live` no LLM is called.
  - `--split test` refuses any dataset whose `review_status` is not `reviewed`. `--allow-draft` marks results `draft: true`, and those must not be reported.
  - A failed call counts toward `failure_rate` and is never scored as an answer.
  - Token usage is read from the shared LLM service's per-call log line, so A's code is unchanged.
- **QA correctness** is LLM-judged against the human reference answer and labelled `answer_correctness_llm_judged`. A human spot-checks a sample before reporting.
- **C1 abstention.** Abstention on insufficient retrieval is deterministic: the LLM is not called.
- **Grading gold.** Gold is the adjudicated `gold` field, or the unanimous label. Items that still need adjudication are counted and excluded. Human–human κ (S-043) is reported separately from LLM-vs-gold agreement.
- **No fabricated data.** Results files are only written by the harness. The tests use temporary directories and fixture data, never `eval/results/`.

## Open questions

| # | Question | Owner | Resolve by |
|---|---|---|---|
| Q1 | ~~Which JWT signing mode does the Supabase project use?~~ **Resolved (D-022): JWKS, ES256** | A (S-002) | Done |
| Q2 | Which role does `DATABASE_URL` use; does it bypass RLS; is RLS on for the v0 tables? **Partly resolved (D-022):** RLS effectively on for anon reads; backend role inferred to bypass. Direct role query pending | A (S-002) + human | Dec 6 |
| Q3 | Render plan and RAM; is pgvector available on the Supabase project? **B-003 part (D-026):** benchmarked under emulated free-tier limits (512 MB / 0.1 CPU); confirmation on Render and pgvector availability still pending | A (S-002) → B (B-003) | Dec 6 |
| Q4 | Dev database: local Docker Postgres + pgvector, or a free second Supabase project? | A+B (S-005) | Dec 6 |
| Q5 | When grounding is insufficient: refuse, or give a general explanation clearly labelled "not from your materials"? MVP: label it and skip the assessment | A | Dec 8 |
| Q6 | ~~Does `partially_correct` count as incorrect in BKT (current choice) or as fractional evidence?~~ **Resolved (D-024 #7): incorrect for the MVP** | B | Done |
| Q7 | Keep the v0 exam-context (JEE/NEET) options in the 1.0 UI? Proposal: hide them for the LLM course | A | Dec 9 |
| Q8 | Production cutover timing for v1, and whether production v0 data needs cleanup first (A-004) | A (approval) | Dec 11 |
