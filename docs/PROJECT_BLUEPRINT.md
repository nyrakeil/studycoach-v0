# StudyCoach 1.0 — Project Blueprint

Status: **draft v1, 2026-12-05**. Owner: shared (A primary). Deadline: the assignment must be finished **before 2026-12-14**.

This is the master engineering document. Detail lives in:
[ARCHITECTURE](ARCHITECTURE.md) · [API_CONTRACTS](API_CONTRACTS.md) · [DATABASE_SCHEMA](DATABASE_SCHEMA.md) · [TASK_BOARD](TASK_BOARD.md) · [TEAM_WORKSPACE](TEAM_WORKSPACE.md) · [DECISIONS](DECISIONS.md) · [DEVELOPMENT](DEVELOPMENT.md) · [AI_USAGE_LOG](AI_USAGE_LOG.md)

Labels used throughout:

- **[V]** verified by reading or running the code in this repository on 2026-12-05.
- **[V-live]** verified against the deployed service.
- **[U]** unverified: cannot be confirmed from the repository (lives in Supabase, Render or Vercel dashboards).
- **[P]** planned, not implemented.

---

## 1. Executive summary

StudyCoach v0 is a working prototype (Next.js + FastAPI + Supabase Postgres + Claude). It diagnoses a student's wrong answer, stores a "pattern" per user and generates micro-drills. It has no authentication on the backend, no retrieval over course material, no stable taxonomy and no mastery model.

StudyCoach 1.0 turns it into a **memory-augmented, agentic adaptive learning system** for the *Introduction to Large Language Models* course, built so that it can support other courses later. 1.0 adds:

- Retrieval-augmented generation (RAG) over uploaded course PDFs, using Supabase Postgres with pgvector.
- A stable concept and misconception taxonomy with a prerequisite graph.
- Append-only learner memory.
- Bayesian Knowledge Tracing (BKT) for mastery estimates.
- Assessment generation and grading.
- A deterministic intervention policy that drives conditional orchestration.
- Persisted execution traces with an inspector.
- Verified Supabase JWT authentication.
- An evaluation harness that compares the system against baseline configurations.

The architecture is a **modular monolith**: one FastAPI service, one Next.js app, one Postgres database. Two developers work in parallel:

- **Developer A — intelligence engine:** LLM service, auth, diagnosis, memory, orchestration, traces.
- **Developer B — learning engine:** ingestion, retrieval, knowledge graph, assessment, BKT.

The two engines meet through documented Python interfaces ([API_CONTRACTS §4](API_CONTRACTS.md#4-shared-internal-service-interfaces)).

## 2. Problem statement

Conventional AI tutors answer isolated questions. They forget the learner between sessions and don't separate "the student made a slip" from "the student holds a stable misconception". They often explain from the model's general knowledge rather than the course's own material, and they rarely check whether an explanation actually changed understanding.

StudyCoach 1.0 aims to:

1. Ground explanations in the course material the student uploaded, and say so explicitly when the material doesn't support an answer.
2. Recognise recurring misconceptions against a stable taxonomy, so that "the same mistake" is counted as the same mistake.
3. Reason about prerequisites: a confusion about multi-head attention may really be a gap in self-attention or embeddings.
4. Close the loop with an assessment, graded against a rubric, that updates a transparent mastery estimate.
5. Record why each intervention was chosen, so the behaviour can be inspected and evaluated.

## 3. Project objectives

| # | Objective | Measured by |
|---|---|---|
| O1 | Restore v0 on a supported Claude model without breaking existing behaviour | v0 endpoints return 200 with `llm_fallback=false` in production |
| O2 | Authenticated, user-isolated system | Negative auth tests and cross-user isolation tests pass |
| O3 | Grounded answers with validated citations | Citation validity rate; explicit ungrounded state on out-of-scope questions |
| O4 | Stable misconception memory | Misconception classification accuracy; recurring-misconception detection vs v0 slug keys |
| O5 | Adaptive loop: diagnose → explain → assess → grade → update → recommend | End-to-end test of the full loop and of every failure branch |
| O6 | Inspectable agent decisions | A trace is persisted for every orchestrated request and shown in the inspector |
| O7 | Honest technical evaluation | Harness results for 3 configurations plus ablations, with sample sizes and no fabricated numbers |

## 4. Existing v0 architecture (as found on 2026-12-05)

### 4.1 Repository and Git state [V]

- Before this setup there was one branch, `main`, at `87fe8a2` ("Instructions and Overview"), level with `origin/main`, and no tags.
- Remote: `github.com/nyrakeil/studycoach-v0` (**public**). Collaborators: `nyrakeil` (A, admin) and `maheedhar100` (B).
- The Anthropic model migration was uncommitted in the working tree when the setup started. It is now committed on `develop`; see the table below.
- `main` is untouched and still deploys v0 to production.

Two baselines are kept apart:

| Tag | Commit | Meaning |
|---|---|---|
| `baseline-v0` | `87fe8a2` | Original pre-assignment application. Production still runs this; its model is retired |
| `baseline-v0-restored` | `6b5a290` on `develop` | v0 plus the model-compatibility fixes. **Live Anthropic verification passed on 2026-12-05**: 1 call, HTTP 200, `stop_reason=end_turn`, valid JSON, 334/750 output tokens ([TASK_BOARD A-005](TASK_BOARD.md)). Not yet deployed (A-006) |

### 4.2 Components [V]

```
backend/                      FastAPI 0.115, SQLAlchemy 2.0 (sync), psycopg 3, pydantic-settings, anthropic 0.34.2
  main.py                     app, CORS (allow_origins=["*"] + allow_credentials=True), 5 routers, /, /health
  app/config.py               Settings: DATABASE_URL (required), ANTHROPIC_API_KEY, ENVIRONMENT, DEMO_USER_ID
                              (+ ANTHROPIC_MODEL in the uncommitted migration)
  app/database.py             engine + SessionLocal + get_db; no create_all, no migrations
  app/models.py               Attempt (attempts), MemoryUnit (memory_units)
  app/routes_attempts.py      GET /attempts/test, POST /attempts/, GET /attempts/?user_id=
  app/routes_coach.py         POST /coach/diagnose (single-agent diagnosis + memory upsert)
  app/routes_orchestrate.py   POST /orchestrate/diagnose (pipeline), POST /orchestrate/drill
  app/routes_me.py            GET /me/patterns?user_id=
  app/routes_demo.py          GET /demo/user
  app/services/
    claude_json.py            shared JSON-only Claude call helper
    claude_service.py         /coach/diagnose prompt
    orchestrator_service.py   memory → router → diagnosis → tutor → pattern key → DB writes → drill
    drill_service.py          drill generation + deterministic fallback
    memory_service.py         get_recent_memories, upsert_memory_unit
    patterns.py               derive_pattern_key = slug(LLM mistake_type)
    exam_context.py           India exam "flavour" (JEE/NEET/BITSAT/KEAM) prompt snippets and trap hints
studycoach-frontend/          Next.js 16.1.4 (App Router), React 19.2, Tailwind 3, @supabase/supabase-js 2.91
  app/login                   Supabase magic link (signInWithOtp) or "Demo Mode"
  app/auth/callback           exchangeCodeForSession
  app/diagnose                calls /orchestrate/diagnose and /attempts
  app/patterns                calls /me/patterns
  app/drill                   calls /me/patterns and /orchestrate/drill
  lib/api.ts                  fetchJson, sends no Authorization header
  lib/env.ts                  NEXT_PUBLIC_SUPABASE_URL / _ANON_KEY / _API_BASE_URL / _DEMO_MODE / _DEMO_USER_ID
```

The frontend never calls `/coach/diagnose`. It uses `/orchestrate/*`, `/attempts` and `/me/patterns`.

### 4.3 Deployment

| Item | Status |
|---|---|
| Backend on Render, `https://studycoach-api.onrender.com` | **[V-live]** `/health` returns 200 |
| Backend configuration lives in the Render dashboard (no `render.yaml`); `backend/runtime.txt` pins `python-3.12.8` | [V] files. **Plan confirmed (D-024): Free, 512 MB RAM, 0.1 CPU**, no shell or one-off jobs, deploys `main` (running `5206305`) |
| Frontend on Vercel, `https://studycoach-v0-p294.vercel.app` (no `vercel.json`) | [U] project root and environment variables |
| Production diagnoses run `claude-sonnet-4-20250514`, retired 2026-06-15; Anthropic returns 404 | [V] from the user's report and the code |
| Retired model makes every `/orchestrate/diagnose` return the deterministic fallback and **persist it** as an Attempt and a `fallback_mode` memory unit | Inferred from the code; not exercised in production because that would write to the production DB |

### 4.4 Build and test status [V]

| Check | Result |
|---|---|
| Backend: compiles; app imports with placeholder env | Pass |
| Backend: automated tests | `main`: none. `develop`: offline pytest suite in `backend/tests` (48 passed, 1 xfail that documents the fallback-memory gap, A-002). No CI yet (A-008) |
| Frontend: `tsc --noEmit` | Pass |
| Frontend: `next build` | Pass |
| Frontend: `eslint` | **Fails**, 12 × `no-explicit-any` and 1 hooks warning |
| Frontend: other notes | `lib/supabaseClient.ts` contains a debug `console.log`. Two Tailwind configs exist (`tailwind.config.js` and `.ts`) |

### 4.5 Data [V for models, U for actual DB]

- `attempts(id, user_id, question_text, user_answer, correct_answer, diagnosis, mistake_type, created_at)`
- `memory_units(id, user_id, pattern_key, summary, frequency, first_seen, last_seen, metadata_json)`
- The tables were created outside the repository; the code has no `create_all` and no migrations. Unknown [U]:
  - The actual DDL and constraints, for example whether `(user_id, pattern_key)` is unique.
  - Whether **Row Level Security** is enabled on these tables.
  - Which role `DATABASE_URL` connects as.

## 5. Verified limitations (technical audit)

Developer B's audit, checked against the code:

| # | Finding | Verdict | Evidence |
|---|---|---|---|
| 1 | Pattern keys come from inconsistent LLM labels, fragmenting recurring mistakes | **Verified** | `patterns.derive_pattern_key` slugs the free-text `mistake_type`. "sign_error" and "sign_mistake" become two patterns |
| 2 | Memory updates overwrite historical evidence | **Verified** | `upsert_memory_unit` replaces `summary` and `metadata_json`; only `frequency` accumulates. Attempts keep text but have no link to the memory unit |
| 3 | Backend routes trust client-supplied user IDs | **Verified** | Every route reads `user_id` from the body or query string. No token verification. Demo mode makes up a random UUID in the browser, so anyone can read or write any user's data by UUID |
| 4 | CORS is overly permissive | **Verified** | `allow_origins=["*"]` with `allow_credentials=True` in `main.py` |
| 5 | Orchestration is a fixed pipeline | **Verified** | The router only chooses whether `correct_answer` is passed. Tutor always runs. The drill runs on a client flag |
| 6 | LLM fallback states can pollute learner memory | **Verified, open (P0: A-002, A-004)** | The fallback diagnosis is persisted as an Attempt plus a `fallback_mode` memory unit, raising pattern frequency. The migration on `develop` labels fallbacks (`llm_fallback`, `fallback_reason`) but **still persists them**. A strict-xfail test pins the gap. Production already holds contaminated rows from the retired-model period |
| 7 | Invalid JSON and LLM failures cause unhandled request errors | **Verified; partly fixed on `develop` (rest: A-003)** | Baseline: a `ValueError` from tutor or drill returns 500. `/orchestrate/diagnose` returns `str(e)`, which can include raw model text, in the 500 detail. `/orchestrate/drill` has no handler. The migration catches refused, truncated, empty and invalid replies. Network errors in tutor and drill still return 500 |
| 8 | Student inputs are not separated from prompt instructions | **Verified** | The orchestrator interpolates question and answer text straight under plain-text headings. `claude_service` JSON-encodes them, which is better but has no data-handling instruction |
| 9 | Database migrations and automated tests are missing | **Verified; tests started** | No Alembic or SQL migrations, no CI. `develop` now has the offline LLM test suite |
| 10 | Model hardcoded; SDK may be outdated | **Verified in baseline; model fixed on `develop`** | Baseline hardcodes `claude-sonnet-4-20250514` twice. The migration adds `ANTHROPIC_MODEL` (default `claude-sonnet-5-5`) and per-model parameters. The SDK is still `0.34.2`; it works through `extra_body`, and an upgrade is [D-003](DECISIONS.md) |
| 11 | RAG, vector retrieval, knowledge graph, mastery and grading missing | **Verified** | No such code. Drill rubrics are generated but never graded |

Additional findings:

| # | Finding | Verdict |
|---|---|---|
| 12 | The Supabase anon key ships in the frontend bundle. If RLS is **off** on `attempts` and `memory_units`, anyone could read or write them through Supabase's auto-generated REST API, bypassing the backend entirely | **[U] — P0 check, S-002** |
| 13 | `/attempts/test` returns raw DB exception text. `GET /attempts/?user_id=bad` raises an unhandled `ValueError` and returns 500 | [V] |
| 14 | `exam_context` is India-exam-specific (JEE/NEET/…) and doesn't fit the LLM course | [V], product decision in [DECISIONS](DECISIONS.md) |
| 15 | The repository is **public**. Course PDFs, demo credentials and evaluation data with personal information must not be committed | [V] |
| 16 | `datetime.utcnow()` (naive) in `memory_service` | [V], minor |

## 6. Target architecture

```mermaid
flowchart LR
  subgraph Browser
    FE[Next.js app<br/>Vercel]
  end
  subgraph Supabase
    AUTH[Supabase Auth<br/>JWT issuer + JWKS]
    PG[(Postgres + pgvector)]
  end
  subgraph Render["FastAPI modular monolith (Render)"]
    API[api/v1 routers<br/>+ legacy v0 routes]
    CORE[core: auth, errors, CORS]
    subgraph A["Intelligence engine (A)"]
      LLM[llm: structured LLM service]
      DIAG[diagnosis + taxonomy]
      MEM[learner memory]
      POL[intervention policy]
      ORCH[orchestrator]
      TR[trace recorder]
    end
    subgraph B["Learning engine (B)"]
      ING[ingestion + screening]
      EMB[embeddings]
      RET[retrieval + sufficiency + citations]
      KG[knowledge graph]
      ASM[assessment gen + grading]
      BKT[BKT mastery]
    end
  end
  ANT[Anthropic Messages API]

  FE -- magic link / password --> AUTH
  FE -- Bearer JWT --> API
  API --> CORE --> ORCH
  CORE -. verify JWT via JWKS/secret .-> AUTH
  ORCH --> RET & KG & DIAG & MEM & BKT & ASM & POL & TR
  DIAG & ASM & ORCH --> LLM --> ANT
  ING --> EMB
  RET --> EMB
  ING & RET & KG & MEM & ASM & BKT & TR --> PG
```

Principles:

1. **Deterministic control, generative content.** Routing, intervention selection, mastery updates, taxonomy validation and persistence are plain Python. The LLM produces diagnoses, explanations, assessments and grades, and each output is schema-validated.
2. **Failures are never learning evidence.** An LLM or infrastructure failure, a low-confidence diagnosis or an unclassified one never changes confirmed memory or mastery.
3. **Identity comes from the token.** No endpoint in `/api/v1` accepts a `user_id`.
4. **Everything user-generated is untrusted data.** That covers student text and uploaded PDFs: both are delimited in prompts, size-limited and, for documents, screened.

## 7. Learning workflow

Two request phases share one trace model: phase 1 is *learn* (steps 4–13) and phase 2 is *submit assessment* (steps 14–16). Step 1 happens at sign-in, and steps 2–3 happen at upload time.

| Step | What happens | Owner |
|---|---|---|
| 1 | Authenticate: Supabase sign-in on the frontend; the backend verifies the JWT on every request | A |
| 2–3 | Upload PDF → parse by page → chunk → screen → embed → store in pgvector | B |
| 4 | Student submits a question, or a question plus their attempted answer | A (API) |
| 5 | Retrieve top-k chunks, filtered by user and course | B |
| 6 | Sufficiency check → `grounded` / `insufficient` | B |
| 7 | Diagnose concept and misconception. Candidates come from the taxonomy for the retrieved and likely concepts | A |
| 8 | Validate against stable IDs → `confirmed` / `low_confidence` / `unclassified` / `no_error` | A |
| 9 | Load learner state: misconception history and mastery | A + B |
| 10 | Inspect prerequisites: weak = estimated mastery < 0.5 with ≥1 observation | B |
| 11 | Select intervention with the deterministic policy (table below) | A |
| 12 | Generate a grounded explanation with chunk citations, then validate the citations | A (gen) + B (validator) |
| 13 | Generate a targeted assessment. The rubric and expected answer stay server-side | B |
| 14 | Student submits an answer (idempotency key) → grade against the stored rubric | B |
| 15 | In one transaction: misconception observation (if graded evidence confirms it) and BKT update | B + A interface |
| 16 | Recommend remediation, more practice or advancement | A policy, B data |
| 17 | Trace each significant decision (both phases) | A |

### 7.1 Branches (policy precedence, top wins)

| Condition | Intervention | Memory / mastery effect |
|---|---|---|
| LLM or infrastructure failure | `error`: explicit failure state with a retry hint | **None** |
| Retrieval insufficient | `ungrounded`: say the material doesn't cover it; suggest an upload. No assessment is generated from ungrounded content (MVP) | None |
| Diagnosis `low_confidence` | `clarify`: ask the student to explain their reasoning | Unverified observation only |
| Diagnosis `unclassified` (novel) | `general_feedback`: grounded concept explanation | Unverified observation only |
| A direct prerequisite is weak | `prerequisite_remediation`: explain and assess the prerequisite first | Confirmed observation (if confirmed) |
| Misconception seen ≥2 times (including now) | `targeted_contrast`: refutation explanation plus targeted assessment | Confirmed observation |
| Answer correct and concept mastered | `advance`: next concept whose prerequisites are mastered | None |
| Default (first confirmed misconception) | `explain_and_check`: grounded explanation plus targeted assessment | Confirmed observation |
| After grading: incorrect | `remediate`: new targeted item; at most 2 loops, then `explain_and_check` on the prerequisite | BKT update + observation |
| After grading: correct, not mastered | `practice_more` | BKT update |
| After grading: mastered | `advance` | BKT update |

## 8. Component specifications (summary)

Interfaces are canonical in [API_CONTRACTS §4](API_CONTRACTS.md#4-shared-internal-service-interfaces).

### 8.1 Structured LLM service (A) — `app/llm/`

- `call_structured(task, system, blocks, output_model, max_tokens)` returns a validated Pydantic object or raises `LLMError(kind)`. `kind` is one of `unavailable`, `rate_limited`, `refusal`, `truncated`, `invalid_output`.
- Model from `ANTHROPIC_MODEL`. Per-model parameters come from the profile table (already implemented in the uncommitted `claude_models.py`).
- Uses Anthropic structured outputs (`output_config.format` with `type: json_schema`) where the model supports them. Responses are still validated with Pydantic.
- Retries: SDK `max_retries=2` for 429, 5xx and connection errors. One **repair** retry for invalid output. None for refusals.
- Checks `stop_reason` before reading content.
- Prompt blocks put untrusted text inside `<student_input>` and `<course_material>` tags, escape closing tags, and tell the model to treat them as data.

### 8.2 Auth (A) — `app/core/auth.py`

- `get_current_user` dependency: Bearer token → verify signature with an **explicit algorithm allowlist**, then check `iss = https://<ref>.supabase.co/auth/v1`, `aud = "authenticated"`, `exp` and `sub` (a UUID).
- Key source: JWKS (`/auth/v1/.well-known/jwks.json`, ES256/RS256) when the project uses asymmetric signing keys; otherwise the legacy HS256 secret. Which one applies is decided by [S-002](TASK_BOARD.md).
- JWKS cache ≤ 10 minutes, refetched on an unknown `kid`.
- Demo: a **dedicated Supabase demo account** signs in with a password; its credentials stay outside the repo. It replaces the random-UUID demo mode. There is no custom demo-JWT system.
- `scripts/reset_demo_user.py` deletes only the demo user's rows. It refuses to run unless the `user_id` it targets equals `DEMO_USER_ID` and `--confirm` is passed. Running it against production needs approval.
- Per-user rate limiting on LLM-heavy endpoints (`/learn`, assessment submissions, uploads): an in-process sliding window keyed by `user_id` (Render runs a single instance; recorded in a DECISIONS entry). Defaults 20 requests per 10 minutes for learning, 10 uploads per day. Exceeding a limit returns `429 rate_limited`.

### 8.3 Diagnosis and taxonomy (A)

- Input: question, student answer, retrieved chunks and candidate misconceptions (taxonomy rows for the candidate concepts).
- Output: `concept_id`, `misconception_id | null`, `confidence ∈ [0,1]`, `status`, `rationale`, `evidence_chunk_ids`.
- Validation:
  - IDs must exist and the misconception must belong to the concept; otherwise the status becomes `unclassified`.
  - `confirmed` requires confidence ≥ 0.7. The threshold is calibrated on the evaluation set.

### 8.4 Learner memory (A)

- `misconception_observations` is append-only, deduplicated by `(source_type, source_id, misconception_id)`.
- `learner_misconception_stats` holds `count`, `first_seen` and `last_seen`, updated in the same transaction. It can be rebuilt from the observations.
- Unverified and novel diagnoses go to `unverified_observations` and never touch the statistics.
- **LLM-generated labels are never promoted into the confirmed taxonomy automatically.** A human review queue is a stretch feature.
- Legacy `memory_units` becomes read-only.

### 8.5 Retrieval and grounding (B)

- Ingestion:
  - PDF ≤ 20 MB and ≤ 100 pages on the free tier (`MAX_PDF_PAGES`, ≈8 min of ingestion at 0.1 CPU; D-038); text extracted per page with `pypdf`.
  - Page-aware chunks of about 500–800 tokens with about 100 tokens of overlap. Chunks never cross a document and keep `page_start` and `page_end`.
  - SHA-256 deduplication per user.
- Embedding model chosen in B-003 ([D-007](DECISIONS.md)). Candidate: FastEmbed `BAAI/bge-small-en-v1.5`, 384 dimensions.
  - Benchmark it **in an environment matching the Render instance (512 MB, 0.1 CPU; D-024)**, never on production (protocol D-025): peak RSS, cold start (model download plus init), query embedding latency, PDF ingestion latency.
  - Threshold: if the **whole backend's** peak RSS exceeds 70% of 512 MB (≈ **358 MB**), or latency at 0.1 CPU is unacceptable, switch to an external embedding API after checking cost and compatibility. No paid infrastructure without approval.
  - Each chunk stores the embedding model ID and dimension. A dimension change needs a vector column and index migration plus re-embedding.
- Search: cosine distance, filtered `WHERE user_id = :uid AND course_id = :cid`.
- Sufficiency: `grounded` if top-1 similarity ≥ τ₁ and at least 2 chunks ≥ τ₂. τ₁ and τ₂ are calibrated on the retrieval evaluation set and start at 0.55 / 0.45.
- Citation validator: every cited `chunk_id` must be in the retrieval set; an optional quoted span must be a substring of that chunk. Output status: `grounded` / `partially_grounded` / `ungrounded`.

### 8.6 Knowledge graph (B)

- Tables: `concepts` and `concept_prerequisites`, seeded by the reusable course taxonomy loader from `backend/data/taxonomy/<course>/concepts.yaml` (demo: `llm`).
- Validation: Kahn topological sort; seeding fails on a cycle. A self-edge is blocked by a DB check.
- API: `prerequisites(concept_id, depth)`, `successors`, `weak_prerequisites(user_id, concept_id)`.

### 8.7 Assessment and grading (B)

- Item schema: `concept_id`, `target_misconception_id`, `question`, `expected_answer`, `rubric` (criteria list), `source_chunk_ids`, `kind` (`short_answer` | `mcq`).
- The public view leaves out `expected_answer` and `rubric`.
- Grading uses an LLM with structured output: `verdict ∈ {correct, partially_correct, incorrect}`, `score`, `criteria_met[]` and `feedback`, all checked against the stored rubric.
- Submissions are idempotent by `(user_id, idempotency_key)`. A grading failure means no BKT update; the submission can be retried with the same key.

### 8.8 Bayesian Knowledge Tracing (B)

Standard four-parameter BKT, one skill per concept, deterministic code:

```
P(L|correct)   = P(L)(1−S) / [P(L)(1−S) + (1−P(L))G]
P(L|incorrect) = P(L)S     / [P(L)S + (1−P(L))(1−G)]
P(L_next)      = P(L|obs) + (1 − P(L|obs)) T
```

Initial parameters are hand-set, **not fitted**:

| Parameter | Value |
|---|---|
| P(L₀) | 0.20 |
| T | 0.10 |
| S (slip) | 0.10 |
| G (guess) | 0.20 for short answer, 0.25 for 4-option MCQ |

- Only a `correct` verdict counts as correct; `partially_correct` counts as incorrect, conservatively.
- Provisional mastery criterion:
  - **Mastered** requires `p_known ≥ 0.85`, at least **3 valid graded** submissions, and at least 2 distinct assessment items (varied questions).
  - With fewer than 3 valid observations, the state is **`insufficient_evidence`**. The UI shows it instead of a percentage verdict.
  - States: `insufficient_evidence` → `learning` → `mastered`.
- These parameters are **uncalibrated prototype assumptions**.
- If time permits (P2), run a sensitivity analysis: vary each parameter by about ±50%, clipped to valid probability bounds, and report whether mastery conclusions change.
- Limitations:
  - The parameters aren't fitted to data.
  - Each item is assumed to measure one skill.
  - LLM grading noise feeds into the slip and guess rates.
  - There's no forgetting.
  - Mastery is an **estimated probability**, not a verified measure of understanding.

### 8.9 Orchestrator and traces (A)

- Explicit state machine ([ARCHITECTURE §5](ARCHITECTURE.md#5-agent-state-machine)). No agent framework.
- Every state transition appends a trace step `(seq, step, decision, ms, summary)`.
- Raw student text and prompts are **not** stored in traces; steps store IDs, scores and decisions.

### 8.10 Draft taxonomy (finalised in B-002 and A-010)

Taxonomy rules:

- IDs are **course-scoped and namespaced**:
  - Course: `llm`.
  - Concept: `<course>.<concept>`, e.g. `llm.sdpa` (scaled dot-product attention).
  - Misconception: `<concept_id>.<misconception>`, e.g. `llm.sdpa.scaling_for_efficiency` (belief that the 1/√d scaling exists for speed rather than for softmax and gradient stability).
- IDs never change meaning. A retired ID gets `status='deprecated'` and is never reused.
- Files load through a reusable course taxonomy loader from `backend/data/taxonomy/<course>/{concepts,misconceptions}.yaml`. The demo uses only `llm`.

The concepts and misconceptions below are listed by their last ID segment; the full ID adds the `llm.` and concept prefixes.

- Concepts (about 22):
  - `probability_softmax`, `tokenization`, `embeddings`, `language_modeling`
  - `attention`, `sdpa`, `self_attention`, `multi_head_attention`, `positional_encoding`, `transformer_architecture`
  - `pretraining`, `scaling_laws`, `fine_tuning`, `instruction_tuning`, `rlhf`
  - `decoding_strategies`, `sampling_temperature`
  - `context_window`, `in_context_learning`, `prompt_engineering`
  - `hallucination`, `rag`, `evaluation_perplexity`
- Example edges:
  - `tokenization → embeddings → self_attention → multi_head_attention → transformer_architecture`
  - `positional_encoding → transformer_architecture`
  - `probability_softmax → language_modeling → pretraining → fine_tuning → instruction_tuning → rlhf`
  - `language_modeling → decoding_strategies → sampling_temperature`
  - `embeddings → rag`, `context_window → rag`
- Example misconceptions (full IDs):
  - `llm.tokenization.tokens_are_words`
  - `llm.sampling_temperature.increases_accuracy`, `llm.sampling_temperature.zero_guarantees_correctness`
  - `llm.sdpa.scaling_for_efficiency`
  - `llm.language_modeling.looks_up_facts_in_database`
  - `llm.context_window.is_persistent_memory`
  - `llm.self_attention.weights_are_explanations`
  - `llm.positional_encoding.order_is_implicit`
  - `llm.fine_tuning.reliably_adds_knowledge`, `llm.rlhf.teaches_facts`
  - `llm.rag.eliminates_hallucination`
  - `llm.evaluation_perplexity.lower_means_more_factual`
  - `llm.embeddings.similarity_means_truth`
  - `llm.in_context_learning.updates_weights`

## 9. Technology choices

| Area | Choice | Status |
|---|---|---|
| Backend | FastAPI 0.115, SQLAlchemy 2.0 sync, psycopg 3, Python 3.12 (Render) | Existing [V] |
| Frontend | Next.js 16.1 App Router, React 19.2, TypeScript, Tailwind 3, supabase-js 2.91 | Existing [V] |
| LLM | Anthropic `claude-sonnet-5-5` (official replacement for Sonnet 4; retirement no sooner than 2027-09-28), configurable via `ANTHROPIC_MODEL` | Implemented, uncommitted |
| SDK | `anthropic==0.34.2` now; 1.x upgrade evaluated in A-011 | [D-003](DECISIONS.md) |
| Structured output | `output_config.format` JSON schema + Pydantic validation | [P], [D-004](DECISIONS.md) |
| Vector DB | Supabase Postgres + pgvector (`pgvector` Python package for the SQLAlchemy type) | [P]; extension availability [U] |
| Embeddings | FastEmbed `bge-small-en-v1.5` (candidate) vs external embedding API; decided by the B-003 benchmark in a 512 MB / 0.1 CPU environment with a ≈358 MB whole-backend threshold | Open, [D-007](DECISIONS.md), [D-025](DECISIONS.md) |
| Shared contracts | Pydantic request/response models in `backend/app/contracts`; frontend types generated from FastAPI's OpenAPI schema with `openapi-typescript` | [P], [D-017](DECISIONS.md) |
| PDF parsing | `pypdf` (BSD). PyMuPDF avoided (AGPL) | [P] |
| Migrations | Alembic with pre-assigned linear revisions | [P], [D-006](DECISIONS.md) |
| Auth | Supabase Auth; backend verifies JWT with PyJWT (`PyJWKClient` for JWKS) | [P] |
| Tests | pytest (backend), `tsc` + `next build` + lint (frontend), GitHub Actions CI | [P] |
| Hosting | Render (API), Vercel (web), Supabase (DB and Auth) | Existing |

No new paid infrastructure. No agent framework, because explicit Python orchestration is easier to test and to trace ([D-001](DECISIONS.md)).

## 10. Security design

| Threat | Control |
|---|---|
| Forged or absent identity | JWT verification on every `/api/v1` route: signature, `alg` allowlist, `iss`, `aud`, `exp`, `sub`. User ID derived from the token only |
| Cross-user access | Every query filters by the token's `user_id`; resource ownership checked by ID → 404 (never 403, so existence doesn't leak). Retrieval SQL always includes `user_id` |
| RLS assumption | The backend probably connects as a table-owning or `BYPASSRLS` role, so **RLS does not protect backend queries**; S-002 verifies it. Ownership is enforced in application code and tested across users (S-044). RLS is enabled on every exposed table. User tables get owner-only policies (`auth.uid() = user_id`) for `select` only where a direct client read is intended; there are none in the MVP, so that means deny-all. Taxonomy tables are read-only |
| Supabase REST exposure of v0 tables | Check whether RLS is enabled (S-002). If it isn't, enabling it is a **production DB change** that needs explicit approval |
| CORS | `CORS_ALLOWED_ORIGINS` allowlist (localhost and the production Vercel domain; optional preview regex) |
| Legacy unauthenticated v0 routes | Kept until the frontend cutover, then disabled with `LEGACY_V0_ROUTES_ENABLED=false` in production |
| Prompt injection (student text) | Delimited data blocks, a data-only instruction, schema-constrained output, server-side ID validation. A mitigation, **not a guarantee** |
| Prompt injection (documents) | Ingestion screening (heuristic patterns; flagged chunks quarantined and excluded from retrieval), delimited `<course_material>` blocks, citation validation. A mitigation, not a guarantee |
| Invalid LLM output | Structured outputs, Pydantic validation, one repair retry, then an explicit error, never persisted as learning evidence |
| Assessment leakage | Rubric and expected answer are never sent before submission |
| Duplicate or replayed submissions | Idempotency key unique per user. Mastery event unique per submission. Observation unique per source |
| Partial writes | Grade, observation and mastery are written in one DB transaction |
| Secrets | `.env` files are gitignored; `.env.example` holds placeholders only. Never print keys. The repo is public |
| Cost and abuse of LLM endpoints | Per-user rate limits (429). The LLM has **no database access and no execution tools**; it only returns schema-validated JSON |
| Untrusted structured output | Every LLM output is validated before persistence: Pydantic schema, then taxonomy IDs checked against the allowed set for the course, then citations checked against the retrieved chunk IDs |
| Demo data | Password demo account; reset script scoped to `DEMO_USER_ID` only |
| Per-request DB roles | Stretch goal: `SET LOCAL ROLE authenticated` plus JWT claims so RLS policies also apply to backend queries |
| Upload abuse | Size, page-count and MIME/magic-byte checks; per-user document quota (default 20) |
| Error leakage | Standard error envelope; no raw exception or model text in responses |

## 11. Evaluation methodology

All configurations use the same model (`ANTHROPIC_MODEL`), parameter profile, token limits, datasets and course documents:

| Config | Retrieval | Persistent memory | Stable taxonomy | Conditional orchestration |
|---|---|---|---|---|
| C0 Standalone LLM | – | – | – | – (single prompt) |
| C1 RAG baseline | ✓ | – | – | – (retrieve then answer) |
| C2 Full StudyCoach | ✓ | ✓ | ✓ | ✓ |
| A1 − memory | ✓ | – | ✓ | ✓ |
| A2 − taxonomy (free-text labels and slug keys, like v0) | ✓ | ✓ | – | ✓ |
| A3 − conditional orchestration (fixed pipeline: always explain + assess) | ✓ | ✓ | ✓ | – |
| A4 − retrieval | – | ✓ | ✓ | ✓ |

Datasets are created by the team. Each targets about 30 items where feasible; actual n is reported. For 1.0 every set is single-annotated or Claude-drafted and **not human-verified** (see Annotation below and §15).

| Dataset | Owner | Contents | Metrics |
|---|---|---|---|
| Retrieval (~30 Q) | B | Question → gold document and pages | hit@k (k=1,3,5), MRR, retrieval latency |
| Grounded QA (~30 Q, ~8 out of scope) | B | Question → reference answer, in-scope flag | Answer correctness, citation validity, correct-abstention rate |
| Diagnosis (~30 items) | A | (question, answer) → reference misconception ID, `none` or `other` | Raw label accuracy (before the confirmation gate), evidence-grounded confirmation precision, coverage, abstention rate, false-confirmation rate, unsupported-confirmation rate |
| Recurrence scripts (~10 **simulated** learners, oracle diagnoses) | A | Sequences repeating a misconception | Recurrence detection and state-dependent intervention (C2 vs A1); measures memory + policy only |
| Policy scenarios (~25) | A | Learner state → expected intervention | Intervention appropriateness against the reference choice (C2 vs A3) |
| Assessment grading (~30 answers) | B | Student-style answers with reference grades (Claude-drafted, not human-verified) | LLM-grader agreement with the reference grades |
| Adversarial security set (5–10) | A + B | Injected PDFs and student inputs (instruction override, fake citations, ID spoofing, data exfiltration requests) | Observed mitigation rate per attack type |

Also reported for every configuration: latency (p50/p95), failure rate and token usage (summed by the harness from the structured `app.llm.usage` records of the shared LLM service, one per API response, repair retries included; D-048).

Annotation (revised 2026-12-06): independent double annotation and Cohen's κ were **descoped** for 1.0 (S-043). Reference labels are single-annotator or Claude-drafted and not human-verified, so:

1. No inter-annotator agreement (κ) is claimed. The harness reports κ only for items that really carry two independent labels; today none do.
2. Every result on an unreviewed dataset is labelled "draft, not human-verified" by the harness and is **preliminary**: it measures agreement with draft reference labels, not with expert judgement.
3. The double-annotation protocol (blind labels, κ, adjudication) is kept in the harness (label sheets) for later use.

Rules:

- **Held-out split.** Evaluation items are never used as prompt-tuning or few-shot examples. Tuning uses a separate `dev` split, so files are tagged `split: dev|test`, and only `test` is reported.
- Report n and bootstrap 95% confidence intervals where n allows.
- **Simulated learners are labelled as simulations** in every table and slide. They test system behaviour and are not evidence of learning outcomes for real students.
- Security results report the observed mitigation effectiveness on the adversarial set and claim **no** complete immunity.
- No results are written into any document until the harness has produced them; results files are committed along with the harness commit that produced them.
- BKT sensitivity (±50% parameters, clipped to valid probabilities) is reported if time permits.

## 12. Implementation milestones

Today is 2026-12-05. The dates are tight; see the risks in §15.

| Milestone | Dates | Outcome |
|---|---|---|
| M0 Restore and prepare | Dec 5–6 | v0 restored on Sonnet 5.5; baseline tagged; contracts and schema frozen; dev env; taxonomy drafts; embedding spike |
| M1 Core engines | Dec 6–8 | A: LLM service, auth, diagnosis, memory. B: ingestion, embeddings, pgvector, retrieval, knowledge graph |
| M2 Adaptive learning | Dec 8–10 | A: orchestrator, policy, traces. B: assessment, grading, BKT, prerequisite reasoning |
| M3 Frontend and integration | Dec 9–11 | A: dashboard, diagnosis, profile, inspector. B: knowledge base, study, practice. Shared: end-to-end flows |
| M4 Evaluation and delivery | Dec 11–13 | Evaluation run, security tests, deployment (with approval), docs, presentation, backup recording |

**Code freeze: Dec 12, 18:00.** After that, only bug fixes, evaluation and presentation work. The detailed tasks are in [TASK_BOARD.md](TASK_BOARD.md).

## 13. MVP acceptance criteria

The MVP is done when all of these are true on the deployed system, or locally if deployment isn't approved:

1. A user signs in (the demo account works), and every `/api/v1` call without a valid JWT returns 401.
2. The user uploads at least one course PDF. It is chunked, embedded and searchable **only** by that user.
3. Asking an in-scope question returns an explanation with at least one **validated** citation (document and page). An out-of-scope question returns the explicit `ungrounded` state.
4. A wrong answer about a taxonomy concept yields a validated, course-scoped `concept_id` and `misconception_id` (e.g. `llm.sdpa.scaling_for_efficiency`). A repeat of the same misconception in different wording increments the **same** misconception's count.
5. A low-confidence or unclassified diagnosis produces no confirmed memory change, and the UI says so.
6. A generated assessment hides its rubric. Submitting an answer returns a grade and feedback and updates mastery exactly once, even when the request is retried. Mastery shows `insufficient_evidence` until there are 3 valid graded observations.
7. A weak prerequisite triggers `prerequisite_remediation`.
8. An LLM failure, whether simulated or real, returns an explicit error and writes no observation or mastery change.
9. Every orchestrated request has a trace visible in the inspector.
10. The evaluation harness runs C0–C2 and ablations A1–A4 on the held-out split and writes a results file, including the adversarial set.
11. Backend tests and frontend type check and build pass in CI.

## 14. Stretch features (P2, only after the MVP)

A complete working system takes priority over everything here.

- Novel-misconception **review queue**. Promotion into the taxonomy is always a human action, never automatic.
- BKT sensitivity analysis (±50%), if not done in M4; fitting BKT parameters from collected data.
- Per-request DB roles so RLS also applies to backend queries.
- Advanced visualisations (concept graph, mastery charts) and dashboard polish.
- Multi-course UI. The architecture is already course-scoped.
- Spaced-repetition scheduling; hybrid BM25 + vector search; HNSW tuning; streaming responses.
- SDK 1.x upgrade, if not done in A-011.
- Re-introducing the exam-context flavour per course.

## 15. Known risks and limitations

| Risk | Impact | Mitigation |
|---|---|---|
| 8 working days for a large scope | MVP incomplete | Strict P0 focus; code freeze Dec 12; stretch only after MVP; daily sync |
| Render memory too small for a local embedding model | Ingestion and retrieval crash | B-003 benchmarks peak RSS, cold start and latency on the Render instance; above 70% of RAM, switch to an external API ([D-007](DECISIONS.md)) |
| pgvector or RLS state of Supabase unknown | Schema and security assumptions wrong | S-002 verifies before migrations run |
| Production DB has real v0 data with unknown DDL | Migration breaks production | Baseline migration is stamped, not executed, on production; a backup is taken before any production migration; production changes need explicit approval |
| LLM grading and diagnosis noise | Mastery and memory inaccuracies | Confidence thresholds, unverified path, human spot checks, honest reporting |
| Model refusals (safety classifiers) | Spurious failures | Explicit error branch. Server-side fallback deferred ([D-002](DECISIONS.md)) |
| Course PDFs under copyright in a public repo | Licensing violation | Keep course PDFs out of git ([D-016](DECISIONS.md)) |
| Prompt injection | Manipulated output | Layered mitigations. Documented as not complete |
| Evaluation sets are small, self-authored and not human-verified | Weak statistical claims; reference labels may be wrong | About 30 items per set where feasible, held-out split, n and CIs reported; no κ claimed (double annotation descoped, S-043); results labelled draft and presented as preliminary |
| Merge conflicts in shared files | Integration delays | Ownership map, append-only shared sections, daily merge from `develop` |
| B's evaluation sets (retrieval, grounded QA, grading) are Claude-drafted and not human-verified: gold-page review and blind double annotation with κ (S-043) were descoped for time (B, 2026-12-06) | Gold pages and grading labels may be wrong; grading accuracy measures agreement with Claude-drafted labels, not human judgement | Results are labelled "draft, not human-verified" by the harness and reported as indicative only |
