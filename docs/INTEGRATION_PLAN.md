# Integration plan: `feature/intelligence-engine` (A, PR #2) + `feature/learning-engine` (B)

Owner: A (drafted on A's branch; B reviews and edits their own parts). Status: **proposal**.
Nothing here has been executed on B's branch, `develop`, `main` or any production system.

Snapshot used: A `a269aac` (+ this doc), B `58c12d6` (S-040). Re-run the commands in §9 before executing,
because both branches keep moving.

Contents: [1. Order](#1-merge-order-and-mechanics) · [2. Conflicts](#2-the-nine-conflicting-files) ·
[3. Shared systems](#3-one-shared-auth-limiter-envelope-llm-and-contracts) ·
[4. Decision IDs](#4-decision-id-renumbering) · [5. Phase 3](#5-phase-3-after-both-branches-are-in-develop) ·
[6. Evaluation](#6-evaluation-harness-integration) · [7. S-004](#7-s-004-joint-schema-review-checklist) ·
[8. B-003 review](#8-review-of-b-003-fastembed-memory-and-pdf-ingestion) · [9. Commands](#9-reproduce-the-conflict-analysis) ·
[10. Approvals](#10-decisions-that-need-human-approval)

---

## 1. Merge order and mechanics

| Step | What | Who | Gate |
|---|---|---|---|
| 0 | B renumbers B's decisions (§4) **on B's branch** | B | Human picks which side renumbers (§10) |
| 1 | PR #2 (A) → `develop` | A | Human approval; CI green |
| 2 | B merges `origin/develop` into B's branch, resolves the 9 files with §2 | B (A pairs on A's files) | Both 👍 on the resolution |
| 3 | B's PR → `develop` | B | Human approval; CI green; §2 regression tests |
| 4 | Migration PR: pending 0003–0006 → `versions/` (§5.1) | A+B | S-004 sign-off by **both** (§7) |
| 5 | Wiring PR: learn endpoint, real mastery provider, eval registration, regenerated types (§5.3–5.8) | A (B reviews) | Postgres E2E green |

Step 1 before 3 is a proposal, not a requirement: whichever goes first, the second resolves the conflicts.
No rebase or force-push on either branch (CLAUDE.md). Nothing goes to `main` without explicit approval.

## 2. The nine conflicting files

`git merge-tree --write-tree HEAD origin/feature/learning-engine` reports conflicts in exactly these files.
Everything else merges cleanly. That includes `app/config.py` (no duplicate settings: checked), `tests/conftest.py`, `API_CONTRACTS.md` and `AI_USAGE_LOG.md`.
Clean merges still need the follow-ups in §2.10.

### 2.1 `backend/.env.example` (content)
- **A:** dev DB port moved to 55432 (D-045; 54322 is Supabase CLI's default). Commented `EMBEDDING_*` placeholders.
- **B:** full learning-engine block (`EMBEDDING_*`, `RETRIEVAL_TAU1/2`, `MAX_UPLOAD_MB`, `MAX_PDF_PAGES`, `MAX_DOCUMENTS_PER_USER`) and the rate-limit lines.
- **Combined:**
  - B's block verbatim, in B's marked section.
  - Drop A's two commented `EMBEDDING_*` lines (B owns them).
  - Keep A's rate-limit lines plus `RATE_LIMIT_PRACTICE_PER_10MIN=20`.
  - **The `DATABASE_URL` line must use 55432.** B's side still has 54322 on line 6, which merges silently.
- **Incompatible assumption:** port. B's docs and fixtures assume 54322.
- **Regression test:** none in code. The §5.2 Postgres test run uses 55432.

### 2.2 `backend/app/db/__init__.py` (add/add)
- Both sides wrote a one-paragraph docstring.
- **Combined:** keep B's ownership sentence plus A's sentence "Tables are created by Alembic revisions, never by `create_all` in the app."
- **Regression test:** `tests/test_schema_consistency.py` imports all four model modules.

### 2.3 `backend/main.py` (content)
- **A:**
  - `check_production_config(get_settings())` before app creation (D-042).
  - `CatchAllMiddleware` registered inside `register_error_handlers` (innermost).
  - v0 demo router removed (C1).
  - v1 routers `me`, `traces`, `profile` in A's block.
- **B:** imports and includes `knowledge_router` and `learning_router` inside `# --- learning engine routers (B) ---`.
- **Combined:** A's block, then B's block unchanged, in that order. Both blocks keep their markers. Do not re-add `routes_demo`.
- **Incompatible assumption:** none. B's routers rely on `get_current_user` and the envelope, both of which come from A after the merge (§3).
- **Regression tests:**
  - `tests/core/test_legacy_auth.py::test_only_public_routes_skip_auth`. Every route except `/`, `/health` and the docs must 401 without a token. This covers B's new routes too.
  - `tests/core/test_envelope_prod_config.py`.

### 2.4 `backend/requirements.txt` (content)
- **Combined:** the union.
  - A's `PyJWT==2.15.1` and `cryptography==51.0.1`.
  - B's `pypdf`, `PyYAML`, `pgvector==0.5.1`, `fastembed==0.9.1` and `python-multipart`, in B's section.
  - No version overlaps.
- **Note:** `fastembed` pulls onnxruntime and numpy into the Render image. That is the subject of §8.
- **Regression test:** CI installs from scratch; `pip check`.

### 2.5 `docs/DATABASE_SCHEMA.md` (1 hunk: §6 revision table)
- **Combined:** row by row, each owner's text for their own revisions.
  - Rows 0002, 0004 and 0005 from B.
  - Rows 0003 and 0006 from A ("written, verified on the assembled chain").
  - Then §4 renumbering of B's "D-024 #1" refs.
- **Incompatible assumption:** B's 0004 note says "needs S-002". S-002 is Done (pgvector 0.8.0 installed, D-024 A-side), so update the note.

### 2.6 `docs/DECISIONS.md` (2 hunks)
- Resolve **only** after §4. Then it is append-only: A's D-024…D-030 and D-040…D-049, then B's renumbered D-031…D-037.
- Both sides edited D-003, D-007 and D-022 headers ("Resolved by D-026", "Target confirmed in D-024"). Keep A's header text, which points to A's IDs. B's D-007 resolution moves to the renumbered D-033 (§4).

### 2.7 `docs/TASK_BOARD.md` (3 hunks)
- Every row keeps its owner's status text (the rule is "update only your own rows").
- S-004, S-040 and the A+B rows: take the more recent text and add the other owner's note.
- Then apply the §4 renumbering to B's rows.

### 2.8 `studycoach-frontend/components/Shell.tsx` (content)
- **Combined:** both nav blocks. A's `Profile` and `Inspector`, then B's marked block (`Knowledge`, `Study`, `Practice`).
- **Regression test:** `npx tsc --noEmit && npm run build`.

### 2.9 `studycoach-frontend/lib/api-types.ts` (add/add, 26 hunks)
- **Never resolve this by hand.** It is generated: take either side, then regenerate from the merged backend:
  `cd backend && .venv/bin/python scripts/export_openapi.py && cd ../studycoach-frontend && npm run gen:api`.
- **Incompatible assumption:** B generated with openapi-typescript 7.4.4; A pins 7.13.0 in `package.json`. Use A's `gen:api`.
  The output then matches CI's drift check. B's pages compile against the regenerated schema names (`components["schemas"][…]`); fix any renamed reference in B's pages, then run tsc.
- **Regression test:** CI OpenAPI drift check; `tsc`; `npm run build`.

### 2.10 Clean merges that still need a follow-up
| File | Follow-up |
|---|---|
| `docs/DEVELOPMENT.md` | B's lines 73/76/112 still say 54322 → 55432 (D-045) |
| `backend/tests/conftest.py` | B's `pg_engine` fixture must call `tests.db_safety.require_disposable_db(url)` before any `DROP`/`downgrade` (D-045, item 9 of B's report) |
| `backend/eval/bench/bench_embeddings.py` | `open(...)` without `encoding=` → `test_encoding_audit.py` will fail until `encoding="utf-8"` is added |
| `backend/eval/harness.py` | `TokenCounter` → `app.llm.usage` (§6) |
| `backend/eval/datasets.py` | `REQUIRED.update(runners_a.A_REQUIRED)` in A's secondary section (§6) |
| `backend/app/learning/http.py` | Delete B's limiter; use A's (§3) |
| `backend/app/models.py` (v0 `Attempt`) | Gains the 0003 columns (§5.1); A |

## 3. One shared auth, limiter, envelope, LLM and contracts

| System | Single implementation (A) | B's code today | Change at merge (by B, in B's files) |
|---|---|---|---|
| Auth | `app.core.auth.get_current_user` (ES256 JWKS, D-041) | `app/learning/http.py` seam already imports A's when present (D-024 #11 B-side) | None: the seam picks up A's. Delete the fallback branch once merged |
| Rate limiter | `app.core.ratelimit`: buckets `learn`, `submissions`, `practice`, `uploads` (D-043) | Own `SlidingWindowLimiter` instances `SUBMIT_LIMIT`, `GENERATE_LIMIT`, `UPLOAD_LIMIT` + `limited()` | `Depends(limited(SUBMIT_LIMIT))` → `Depends(rate_limited_user_id("submissions"))`. `GENERATE_LIMIT` → `"practice"`. `UPLOAD_LIMIT` → `"uploads"`. Delete B's class. Same numbers (20/10 min, 20/10 min, 10/day) |
| Error envelope | `app.core.errors`: `{error:{code,message,request_id,details}}`, CatchAll inside CORS (D-042) | `HTTPException(detail={"code","message"})` via `api_error()` | **None required:** dict details are lifted into the envelope when the code is in the allowed set and the message is safe. Optional cleanup: raise `APIError` directly |
| LLM | `app.llm.client.call_structured` | `app/learning/ports.py` uses it when importable, else an adapter over `call_claude_json` | Delete the adapter branch after the merge |
| Retrieval errors | `RetrievalUnavailable` (B's contract, provisionally approved in D-044) → 503 `dependency_unavailable`. Insufficient evidence → `ungrounded` | B raises it | None. The orchestrator imports it from `app.contracts.retrieval` (placeholder removed once B's module exists) |
| Contracts | `app/contracts/*` (shared Pydantic models) | B adds `retrieval`, `assessment`, `mastery` | None beyond review. API_CONTRACTS §4 is the source of truth |

Single-instance limits apply (documented in `ratelimit.py` and D-043). Limits are per worker process, so Render must run **one** worker.
Horizontal scaling would need a shared store. That is not in scope.

## 4. Decision-ID renumbering

**Collision:** both branches define D-024…D-030 with different content. A's new decisions already start at D-040 (the D-040 note in DECISIONS.md).

**Proposal (needs a human decision, §10):** B's seven move into the free gap **D-031…D-037**.
A's IDs are referenced from shipped docs (BLUEPRINT, DEVELOPMENT, API_CONTRACTS) and from A's later decisions D-040…D-049.
The renumbering is done by B on B's branch before the merge. Then no file ever contains two meanings of one ID.

| B's ID | New ID | B's title |
|---|---|---|
| D-024 | **D-031** | Developer B's review of code, blueprint and contracts (items #1–#13) |
| D-025 | **D-032** | Schema review notes for B's tables (S-004 input) |
| D-026 | **D-033** | Local FastEmbed `bge-small-en-v1.5`, batch 1; chunk sizes; τ₁/τ₂ |
| D-027 | **D-034** | Generation, grading and recommendation semantics |
| D-028 | **D-035** | B's HTTP layer: practice selection, interim auth/errors/rate limits |
| D-029 | **D-036** | Frontend types and client for B's pages |
| D-030 | **D-037** | Evaluation harness rules and extension point for A |

Sub-item references keep their numbers ("D-024 #11" → "D-031 #11").

**Every reference on B's branch** (`git grep -nE 'D-0(2[4-9]|30)' origin/feature/learning-engine`, 47 lines). All of them are B's own decisions:
- Code: `.env.example` (1), `app/config.py` (1), `app/db/models_knowledge.py` (1), `app/knowledge/chunking.py` (2), `grounding.py` (1), `ingestion.py` (3), `app/learning/bkt.py` (1), `grading.py` (2), `http.py` (1), `mastery.py` (1), `ports.py` (1), `practice.py` (1), `eval/bench/bench_embeddings.py` (1), `eval/results/README.md` (1), `migrations/pending/0004_…` (2), `0005_…` (1), `migrations/pending/README.md` (1), `requirements.txt` (1), `tests/conftest.py` (1).
- Docs: `DECISIONS.md` (13: headers and cross-references), `TASK_BOARD.md` (8: B-001, B-003, B-011, B-021, B-023, B-025, S-004, S-040), `DATABASE_SCHEMA.md` (2: rows 0004/0005), `AI_USAGE_LOG.md` (2: B-001, B-003 rows).
- **Exception:** do not touch B's references to shared IDs ≤ D-023 (e.g. D-007, D-022).

**References on A's branch to B's decisions** (A updates these, in the same PR as the merge):
- `app/core/errors.py:37` "D-028(B)" → "D-035"
- `app/config.py:51` "B's D-028" → "D-035"
- `eval/runners_a.py:1,9` "B's D-030" → "D-037"
- `docs/DECISIONS.md` D-042 body "B's D-028" → "D-035"
- D-048 body "B's harness" (no ID)

**A's own D-024…D-030 references** (stay as they are; listed so nobody renumbers them by mistake):
- `core/auth.py`, `core/ratelimit.py`, `core/errors.py`, `config.py`, `bench/*`, `migrations/pending/0003`, `0006`, `inspector/page.tsx`.
- Docs: BLUEPRINT ×3, DEVELOPMENT ×3, API_CONTRACTS ×1, DATABASE_SCHEMA ×4, TASK_BOARD ×5, AI_USAGE_LOG ×2.

**Mechanics** (B, one commit). Process B's files in place, longest ID first, then grep to confirm zero B-side D-024…D-030 references remain:
```
git grep -lE 'D-0(2[4-9]|30)' | xargs perl -pi -e 's/\bD-030\b/D-037/g; s/\bD-029\b/D-036/g; s/\bD-028\b/D-035/g; s/\bD-027\b/D-034/g; s/\bD-026\b/D-033/g; s/\bD-025\b/D-032/g; s/\bD-024\b/D-031/g'
```
This runs on B's branch, where every match is B's own. **Never run it on a merged tree.**

## 5. Phase 3 (after both branches are in `develop`)

### 5.1 Migration chain (A+B; needs S-004)
- **Chain:** `0001` (A, in `versions/`), `0002` (B, in `versions/`), then the pending revisions:
  - `0003` (A): `pending/0003_misconceptions_memory.py`.
  - `0004`/`0005` (B): `pending/`.
  - `0006` (A): `pending/0006_agent_traces.py`, down_revision `0005`.
- **Already verified offline-from-branches:** the assembled chain (copied read-only into a scratch dir via `git show`; neither branch modified) passed on a disposable pgvector/pg17 container.
  - Passed: upgrade head, downgrade base, re-upgrade.
  - `test_schema_consistency.py` (ORM = migrated tables for A's six tables, RLS on, idempotency uniqueness, up/down/up) and the idempotency DB tests passed.
- **Move:** one PR moves all four files into `versions/` unchanged and deletes `pending/README.md`'s waiting note. B's `b_pending_schema` fixture then becomes a no-op; remove it in the same PR.
- **0003 changes the agreed schema** (needs B's 👍, §7): `attempts.idempotency_key` + `request_hash` + `response` + `claimed_at` + `attempt_count` replace the blueprint's `request_id` idempotency (D-047).
- **v0 `Attempt` ORM** gains 0003's columns. `test_v0_orm_columns_exist_in_migrated_attempts` already checks the subset relation.

### 5.2 Postgres end-to-end tests with Alembic (never `create_all`)
- `TEST_DATABASE_URL=postgresql://postgres:devpass@127.0.0.1:55432/studycoach_test` (guarded by `tests/db_safety.py`), running:
  - `test_migrations.py`, `test_schema_consistency.py`, `tests/intelligence/test_idempotency.py`, `test_memory_traces_db.py`;
  - B's DB tests through `pg_engine` (after it calls the guard).
- New E2E (A, wiring PR):
  1. `POST /api/v1/learn` with a stubbed LLM and B's hash embedder, from a fresh migration to an attempt, observation, stats and trace.
  2. The same Idempotency-Key replays and does no second write.
  3. A different body under the same key gives 409.
  4. Another user's trace or attempt gives 404.
  5. A retrieval DB failure gives 503 and leaves no observation.
- **CI:** add a Postgres job (pgvector image) running these on every PR into `develop`.

### 5.3 Orchestrator transaction boundaries (D-047)
- `claim()` is its own committed transaction.
- The LLM calls run with **no open transaction**. The orchestrator must `db.commit()` or roll back any implicit transaction opened by reads before calling the LLM.
- The terminal write (observation + stats + attempt fields + trace + stored response) is **one** transaction.
- Assessment generation (B) runs inside `db.begin_nested()`, so its failure cannot roll back A's learning writes (already in code, tested).
- On any failure: `status='failed'`, retryable with the same key. A fallback, low confidence or unclassified result is never written as an observation (D-020, D-028).

### 5.4 Idempotency integration
- `app/intelligence/idempotency.py` is done and tested: claim, read, `decide()`, atomic reclaim and the lease.
- `POST /api/v1/learn` handler:
  1. Require the `Idempotency-Key` header (UUID; 400 if malformed).
  2. `request_hash(body)`.
  3. `claim()`. If the claim is lost, `read()` the row, then `decide()`, then replay, 409 `idempotency_conflict`, 409 `request_in_progress` + `Retry-After`, or `reclaim()`.
- The memory write is keyed on `(source_type='attempt', source_id=attempt_id)`, so a reclaimed attempt cannot double-count.
- B's submissions keep their own key handling (B-023). Both use the same 409 codes.

### 5.5 Real mastery provider
- `app/intelligence/providers.course_mastery` → B's `app.learning.mastery.course_mastery(db, user_id, course_id)` through the API_CONTRACTS §4 interface.
- Profile shows `mastery_available=true` only when 0005 is migrated. The "insufficient evidence" state comes from B's evidence count (no percentage shown).
- **Test:** profile with zero, one and many graded submissions; another user's mastery is never visible.

### 5.6 OpenAPI and frontend types
- After the routers are combined, regenerate as in §2.9 and commit `backend/openapi.json` and `lib/api-types.ts` together.
- CI drift check passes.
- Hand-written duplicates in B's or A's pages are replaced by `components["schemas"][…]`.

### 5.7 Learn endpoint + frontend (A-021, A-031)
- `POST /api/v1/learn` (rate bucket `learn`, Idempotency-Key, envelope errors).
- `/diagnose` UI on v1:
  - states for grounding (`ungrounded` shows "not enough course material", no answer invented);
  - citations as chunk links (filename and page);
  - diagnosis status (`confirmed` / `low_confidence` / `no_error` / `unclassified`), worded so only `confirmed` reads as a misconception;
  - intervention; assessment hand-off to B's `/practice`.
- The v0 diagnose page stays until A-034 cutover.

### 5.8 Cleanup after wiring
- Remove the `RetrievalUnavailable` placeholder in the orchestrator, B's LLM adapter branch, B's limiter and the `b_pending_schema` fixture.

## 6. Evaluation harness integration (B's S-040 + A's `eval/runners_a.py`, D-048)
1. `eval/runners.py` (B's file, A appends in a marked section): `from eval import runners_a; runners_a.register(register_runner)`.
2. `eval/datasets.py`: `REQUIRED.update(runners_a.A_REQUIRED)`. Kinds `diagnosis`, `recurrence` and `policy` are validated like B's (draft datasets refused on `test`).
3. **TokenCounter:**
   - B's counter parses the `app.services.claude_json` log line `"claude call model=…"`.
   - After the merge, `ports.call_structured` routes through `app.llm.client`, which logs elsewhere, so **every run would report 0 tokens**.
   - Switch the counter to the `app.llm.usage` logger and read `record.llm_usage` (`input_tokens`, `output_tokens`, `latency_ms`, `model`, `task`; one record per API response, repairs included).
   - **Test:** a harness run over the LLM stub counts non-zero tokens.
4. `RunContext` gains an optional `retrieve` (B's `retrieve` bound to the eval user and course). Without it, A's diagnosis runner raises `NotApplicable` for configs with retrieval. It never guesses.
5. **QA through the orchestrator (C2, A1–A4)** is registered only after §5.7. Until then those cells are `not_available`.
6. **Methodology flags for the humans (not adjusted in code):**
   - A4 can never confirm under D-044 (no evidence without retrieval).
   - A2 diagnosis is not applicable.
   - Recurrence is **simulated** with oracle diagnoses.
   - The results files must say so.

## 7. S-004 joint schema review checklist
Sign-off requires **both** developers' 👍 in one PR comment. Neither 👍 is implied by the other's commits.

| # | Item | Owner of the answer | Evidence |
|---|---|---|---|
| 1 | Revision order 0001→0006 and owners as in DATABASE_SCHEMA §6 | A+B | Assembled chain passes up/down/up (§5.1) |
| 2 | 0003 replaces `attempts.request_id` idempotency with `idempotency_key` + `request_hash` + `response` + `claimed_at` + `attempt_count`; partial unique `(user_id, idempotency_key)` (D-047) | **B's 👍 needed** | `test_idempotency_key_unique_per_user`, concurrency tests |
| 3 | `attempts.status` adds `in_progress`, `failed`, `legacy`; existing rows backfilled `legacy` | B 👍 | 0003 upgrade on a copy of v0 data shape |
| 4 | FKs from A's tables to B's `courses`/`concepts` (0003) and from B's 0005 to A's `misconceptions` | A+B | Consistency test; FK direction reviewed |
| 5 | `agent_traces.request_id` is `text` (≤64), not uuid (client-chosen X-Request-ID) | B 👍 | ORM = migration test |
| 6 | RLS enabled on every new table; backend still filters by `user_id` in code (role may bypass RLS, S-002 assumption) | A+B | `test_rls_enabled_on_new_tables`; B's equivalent |
| 7 | B's D-025 (→ D-032) schema notes: each one accepted, rejected or deferred, with the reason | A answers, B confirms | D-032 updated |
| 8 | `vector(384)` + `embedding_model`/`embedding_dim` NOT NULL; extension in `extensions` schema when present | A 👍 | B's 0004 tests |
| 9 | Downgrades are complete and never run on production | A+B | Tests run only behind `require_disposable_db` |
| 10 | Production path: backup → `stamp 0001` → `upgrade head`, from a developer machine, with explicit approval (S-047) | Human | — |

## 8. Review of B-003: FastEmbed memory and PDF ingestion
Inputs: B's `eval/results/b003_*.json` + README, B's D-026 (→ D-033), A's D-025 baseline. Nothing was re-run for this review.

### 8.1 Do the two numbers overlap?
- **A's ≈89 MB** (A-036) is the whole backend process at 512 MB / 0.1 CPU: uvicorn `VmHWM` after 60 requests with every module imported; cgroup peak 76 MB. It has no fastembed, onnxruntime or numpy.
- **B's 277 MB** (`ru_maxrss`, batch 1) is a **standalone benchmark process**: Python, fastembed, onnxruntime, numpy, the model, pypdf and a 50-page ingest. It imports **nothing** from the app: no FastAPI, SQLAlchemy, anthropic, pydantic-settings or uvicorn (`bench_embeddings.py` imports).
- **Overlap** is therefore only the bare interpreter and the stdlib (≈10–15 MB). Neither measurement contains the other's libraries.
- **Combined estimate:** ≈ 89 + 277 − ~12 ≈ **≈350–355 MB peak RSS**, against the **358 MB** ceiling (70% of 512 MB). That is a margin of a few MB, before counting:
  - request handling during an ingest;
  - the uploaded PDF bytes held for the background task (up to `MAX_UPLOAD_MB=20`);
  - concurrent ingestions (§8.2).
- On the cgroup metric (what the container limit enforces), the estimate is 76 + 235 − ~12 ≈ **≈300 MB**. On peak RSS it is ≈350–355 MB. Compare like with like. The two metrics bracket the real figure, and the RSS one is at the ceiling.
- **Protocol deviation:** D-025 asked for the *whole backend* in the constrained container. B-003 measured the embedder alone. Read that way, B's 277 MB already exceeds the ≈268 MB budget A-036 left, although the overlap above makes the real excess smaller. Either way the integrated run below is what D-025 requires.
- **Conclusion:** the estimate **does not show** that the integrated backend fits. **FastEmbed stays provisional** (D-049) until an integrated benchmark passes. Run the merged backend image (A's `bench/Dockerfile` with B's requirements and the model cached at build) at `--memory=512m --memory-swap=512m --cpus=0.1`, measuring cgroup `memory.peak` and `VmHWM` while:
  - (a) a 50-page ingest runs;
  - (b) a retrieval query and a `/learn` request with a stubbed LLM arrive during it;
  - (c) two uploads are queued.
- **Pass** = peak ≤ 358 MB with no OOM. Otherwise use B's hybrid fallback (query embeddings on Render, ingestion embeddings off-Render; same model, so the vectors are compatible).

### 8.2 PDF ingestion: duration, timeouts, concurrency, memory (for B; not changed by A)
| Finding | Evidence | Risk | Suggested fix (B decides) |
|---|---|---|---|
| Duration scales ≈ 4.9 s/page at 0.1 CPU | 244 s for 50 pages (batch 1) | `MAX_PDF_PAGES=300` ≈ **24 min** | Lower the free-tier page cap (e.g. 100 ≈ 8 min) or document the expected wait |
| Stale timeout shorter than a legal ingest | `STALE_PROCESSING = 15 min`, compared to `updated_at`, which is set only at start | A 300-page (or slow) ingest is marked `failed/ingestion_interrupted` **while still running** | Heartbeat `updated_at` per batch, or derive the cutoff from `page_count` |
| Final status write is not guarded | `ingest_document` sets `doc.status="ready"` on the ORM object it loaded at the start, without `WHERE status='processing'` | After the expiry above, the document flips `failed` → `ready`. A user who deleted or re-uploaded meanwhile gets an inconsistent state | Conditional `UPDATE … WHERE status='processing'`, or `SELECT … FOR UPDATE` before the final write |
| No concurrency cap | Each upload adds a `BackgroundTasks` job (threadpool). The embedder lock covers **model load only**, so N ingestions embed in parallel | N× activation memory (batch 8 alone reached 493 MB) and N-way CPU sharing at 0.1 CPU. The 10/day/user limit does not bound concurrent users | One process-wide semaphore (1 ingest at a time); others wait as `processing` |
| CPU starvation | One 0.1 CPU core shared | `/learn` and retrieval slow down during ingest (LLM timeouts are 60 s; retrieval embedding p95 0.2 s idle) | Measure in §8.1(b); keep the demo's PDFs pre-ingested (D-033 already says so) |
| PDF bytes held for the whole ingest | `run_ingestion_task(…, data)` | ≤ 20 MB per queued upload, plus extracted text and all vectors until the single commit | Drop `data` after extraction; insert chunks in batches inside the one transaction |
| Render free spin-down | Instance sleeps after inactivity | A background ingest with no inbound traffic can be killed. Then expiry marks it failed (correct) and the user must re-upload | Document; out of scope for the free tier |

## 9. Reproduce the conflict analysis
```
git -c credential.helper='!gh auth git-credential' fetch origin   # SSH is not configured on A's machine
git merge-tree --write-tree --name-only HEAD origin/feature/learning-engine
git grep -nE 'D-0(2[4-9]|30)' origin/feature/learning-engine -- . ':!docs/DECISIONS.md'
```
`merge-tree` writes only objects. It changes no branch or working tree.

## 10. Decisions that need human approval
1. **Which side renumbers decisions** (proposal: B's D-024…D-030 → D-031…D-037, §4), and the merge order (§1).
2. **Merging PR #2** into `develop`, and later B's PR.
3. **S-004 schema sign-off by both developers** (§7), including 0003's idempotency columns replacing `request_id` (B's 👍).
4. **FastEmbed** (D-049): stays provisional until the integrated benchmark (§8.1) passes. The hybrid fallback needs approval for every production-DB write from a developer machine.
5. **Evaluation methodology**: report A4 = "cannot confirm" and A2 = "not applicable", and label recurrence as simulated (§6).
6. **Production**, each step separately (S-047):
   - DB backup, then `stamp 0001`, then `upgrade head` from a developer machine;
   - Render env `ENVIRONMENT=production` with valid CORS and `SUPABASE_URL` (the config gate refuses to start otherwise);
   - deploying backend and frontend together (v0 routes now require a token, so an old frontend would get 401s);
   - `develop` → `main`.
7. **Vercel housekeeping**: the failed `studycoach-v0-djxq` project is left untouched until a human decides.
