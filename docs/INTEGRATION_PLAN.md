# Integration plan: `feature/intelligence-engine` (A, PR #2) + `feature/learning-engine` (B)

Owner: A (drafted on A's branch; B reviews and edits their own parts). Status: **proposal**.
Nothing here has been executed on B's branch, `develop`, `main` or any production system.

Snapshot used: A `8e5705d` (+ readiness fixes), B `58c12d6` (S-040), `develop` `a027032`, `main` `87fe8a2`. Re-run the commands in §9 before executing,
because both branches keep moving.

Contents: [1. Order](#1-merge-order-and-mechanics) · [2. Conflicts](#2-the-nine-conflicting-files) ·
[3. Shared systems](#3-one-shared-auth-limiter-envelope-llm-and-contracts) ·
[4. Decision IDs](#4-decision-id-renumbering) · [5. Phase 3](#5-phase-3-after-both-branches-are-in-develop) ·
[6. Evaluation](#6-evaluation-harness-integration) · [7. S-004](#7-s-004-joint-schema-review-checklist) ·
[8. B-003 review](#8-review-of-b-003-fastembed-memory-and-pdf-ingestion) · [9. Commands](#9-reproduce-the-conflict-analysis) ·
[10. Approvals](#10-decisions-that-need-human-approval)

---

## 1. Merge order and mechanics

**Human-approved 2026-12-06:**
- the merge order: A first, B second;
- renumbering B's D-024…D-030 to D-031…D-037, subject to the collision check (done, §4) and **B's agreement (pending)**;
- FastEmbed stays provisional (D-049);
- A's auth, limiter, error envelope and generated API contracts are the integration standard (§3).

Nothing below is executed without the approval named in its row.

| Step | What | Who acts | Approval needed before acting |
|---|---|---|---|
| 1 | B agrees to the renumbering map (§4) in PR #3 or PR #2 | B | **B** |
| 2 | Merge PR #2 (A) → `develop` (merge commit, no squash/rebase) | Human / A | **Done 2026-12-05T23:14Z** (human-approved): merge commit `23b01aa` = `a027032` (develop) + `d86befa` (PR head); CI green on `develop`; only Preview deployments were created, `main` unchanged at `87fe8a2` |
| 3 | B renumbers D-024…D-030 → D-031…D-037 **on B's branch** (one commit, §4 script, grep check) | B | **B** (A never edits B's branch) |
| 4 | B merges `origin/develop` into B's branch and resolves the 9 files with §2, plus the §2.10 follow-ups in B's files: `pg_engine` guard, UTF-8 in `bench_embeddings.py`, limiter switch, TokenCounter, 55432 | B (A pairs on A's files) | **B** for B's files; **A** for A's files (`main.py` A block, `.env.example` A lines, DECISIONS/TASK_BOARD A rows) |
| 5 | A appends the reference updates on A's side (`errors.py`, `config.py`, `runners_a.py`, D-042 body → D-035/D-037) in a small PR to `develop` | A | A; B reviews |
| 6 | Merge B's PR #3 → `develop` | Human / B | **Human: explicit merge approval**; CI green; §2 regression tests |
| 7 | Migration PR: pending 0003–0006 → `versions/`; remove `b_pending_schema`; the 14 DB tests that CI skips today start running in CI (§5.2) | A+B | **S-004 sign-off by both A and B** (§7) |
| 8 | Wiring PR: learn endpoint with the D-047 fence (**mandatory acceptance criterion before `/api/v1/learn` is exposed**, human decision 2026-12-06), real mastery provider, eval registration, regenerated types (§5.3–5.8) | A (B reviews) | B's review; CI incl. Postgres E2E |
| 9 | Integrated memory/CPU benchmark (§8.1), local Docker only | B (A provides image) | None (no production); a FastEmbed final decision needs human approval |
| 10 | Production (S-047): backup → `stamp 0001` → `upgrade head`; Render env; `develop` → `main` | Human | **Human, each step separately** |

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

**Approved by the human 2026-12-06, pending B's agreement:** B's seven move into the free gap **D-031…D-037**. Collision check (2026-12-06, `git grep -nE 'D-03[1-9]'` on A `8e5705d`, B `58c12d6`, `develop` `a027032`, `main` `87fe8a2`): no decision is defined with any of D-031…D-039 anywhere. The only matches are this plan's own proposal text on A. B's branch also has no D-04x/D-05x, so there is no clash with A's D-040…D-049. **Re-run the check right before B's renumbering commit.**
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
- **Fence the terminal write** (D-047 amendment). The 180 s lease is shorter than the worst-case pipeline (≈6 min per LLM task), so a slow live request can be reclaimed. The final `UPDATE` must include `WHERE attempt_count = :mine AND status = 'in_progress'`; on 0 rows, discard the result and replay the winner's. **Test:** two workers, one reclaimed mid-flight; only one terminal write and one observation.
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
6. **Methodology (D-048 amendment; reported, never adjusted to look better):**

   | Metric | Measures | C2 / A1 / A3 | A4 (no retrieval) | A2 (no taxonomy) |
   |---|---|---|---|---|
   | `raw_label_accuracy` | Diagnostic ability: model label **before** the confirmation gate vs gold | reported | reported, **the only A4-vs-C2 comparison** | not comparable |
   | `confirmed_precision` | Evidence-grounded confirmations that match gold | reported | `not_comparable` (structural) | not comparable |
   | `coverage_on_taxonomy_items` | In-taxonomy gold items that end up confirmed | reported | `not_comparable` | not comparable |
   | `false_confirmation_rate` | Confirmed although gold is `none`/`other` (safety) | reported | `not_comparable` | not comparable |
   | `unsupported_confirmation_rate` | Confirmed without a retrieved evidence chunk (integrity: 0 by construction, D-044) | reported | `not_comparable` | not comparable |
   | `abstention_rate`, `decision_accuracy` | Final claim; abstentions are not counted correct | reported | `not_comparable` | not comparable |

   - **A4 cannot confirm by construction** (D-044 requires a retrieved evidence chunk). Its zero confirmations are a property of the gate, **not independent evidence of weaker diagnosis**. Report writing must say so.
   - **A2:** investigated. Without the taxonomy the model returns free-text labels, and no validated mapping to reference IDs exists:
     - string or alias matching is unreliable;
     - an LLM mapper given the taxonomy would re-introduce the ablated component.
     A2 diagnosis is therefore **not comparable** (`NotApplicable`, reported as `not_available` with that reason). A2 can still be reported on recurrence and policy.
   - **Recurrence is a simulation:** scripted learners with oracle diagnoses. Every result carries `simulated: true` and `evidence_type` "SIMULATION … NOT evidence of real student learning outcomes". It measures whether memory and policy react to repeats, nothing about learning.
   - C2, A1 and A3 give identical diagnosis numbers (memory and orchestration do not change a single diagnosis). Report them once, with that note.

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
| 10 | Production path: backup → `stamp 0001` → `upgrade head`, from a developer machine, with explicit approval (S-047) | Human | Alembic guard refuses `upgrade`/`downgrade` when `ENVIRONMENT` is production/prod **or** the URL is a hosted provider, unless `ALEMBIC_CONFIRM_PRODUCTION=yes` (D-042 amendment, `test_migration_guard.py`) |
| 11 | `0001` matches the production v0 columns before `stamp 0001` (open S-002 assumption) | A (human runs a read-only column query) | Column list from the production SQL Editor compared with 0001; no data read |
| 12 | Pending migrations are not in Alembic's search path: `alembic.ini` uses only `migrations/versions` (0001 today); `pending/` is loaded only through `PENDING_CHAIN_DIR` in tests | A+B | `ls migrations/versions`; the 14 CI-skipped tests |

**Pre-sign-off evidence (A, 2026-12-06, local disposable DB only):**
- the chain assembled read-only from both branches (files byte-identical to A `8e5705d+` pending and B `58c12d6`) gives 400 passed, 0 skipped with `TEST_DATABASE_URL` + `PENDING_CHAIN_DIR`;
- in CI the same 14 DB tests skip (no 0003 in `versions/`) until step 7 of §1.

Neither result is a sign-off.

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

| # | Decision | Status |
|---|---|---|
| 1 | Merge order (A first, B second) | **Approved 2026-12-06** |
| 2 | B's D-024…D-030 → D-031…D-037 | **Approved 2026-12-06**; collision check passed. **Waiting for B's agreement** |
| 3 | Shared auth, limiter, envelope and generated contracts as the integration standard | **Approved 2026-12-06** |
| 4 | FastEmbed stays provisional until the integrated backend passes the benchmark (§8.1) | **Approved 2026-12-06**. The final choice needs a new approval; hybrid-fallback production writes need approval each time |
| 5 | Merging PR #2, then B's PR #3 | PR #2 **merged** (`23b01aa`). PR #3 **pending**: explicit approval |
| 6 | S-004 schema sign-off (§7), including 0003's idempotency columns | **Pending**: A and B; neither is implied |
| 7 | Evaluation methodology (§6 item 6) | **Approved as revised 2026-12-06**: raw diagnostic accuracy stays separate from evidence-grounded confirmation metrics; simulated recurrence is labelled explicitly |
| 8 | Production (S-047): backup → `stamp 0001` → `upgrade head`; Render `ENVIRONMENT=production` + CORS + `SUPABASE_URL`; backend and frontend together; `develop` → `main` | **Pending**: each step separately |
| 9 | Failed Vercel project `studycoach-v0-djxq` | **Pending**: left untouched |
