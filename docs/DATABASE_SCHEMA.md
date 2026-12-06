# Database schema

Status: draft v1 (2026-12-05). Database: Supabase Postgres (production), plus a separate development database ([DEVELOPMENT.md](DEVELOPMENT.md)).

- **[V]** = from the SQLAlchemy models in the repo.
- **[U]** = unverified against the live database.
- **[P]** = proposed.

## 1. Existing tables (v0)

The tables were created outside the repository; the code has no migrations or `create_all`. The DDL below comes from `backend/app/models.py` **[V]**. Actual constraints, indexes, defaults and RLS state in Supabase are **[U]** and get verified in S-002 by a schema-only dump.

### `attempts` [V]

| Column | Type | Null | Default |
|---|---|---|---|
| id | uuid PK | no | `uuid4()` (app) |
| user_id | uuid | no | — (not a FK; v0 user IDs include random demo UUIDs) |
| question_text | text | no | |
| user_answer | text | yes | |
| correct_answer | text | yes | |
| diagnosis | text | yes | corrected reasoning |
| mistake_type | varchar | yes | free-text LLM label |
| created_at | timestamptz | — | `now()` (server) |

### `memory_units` [V]

| Column | Type | Null | Default |
|---|---|---|---|
| id | uuid PK | no | `uuid4()` (app) |
| user_id | uuid | no | |
| pattern_key | varchar | no | slug of the LLM label |
| summary | text | yes | **overwritten** on each upsert |
| frequency | int | — | 1 |
| first_seen | timestamptz | — | `now()` |
| last_seen | timestamptz | — | `now()` |
| metadata_json | jsonb | — | `{}`, **overwritten** on each upsert |

Known data quality issues:

- Rows created by fallbacks (`pattern_key` = `fallback_mode`, `fallback_mode_no_ca`, or `unknown` from the no-key path of `/coach/diagnose`) are mixed in with genuine patterns (A-004).
  - Since A-002 no new fallback rows are written. Existing ones are hidden on read (`memory_service.exclude_fallback_rows`: known fallback `pattern_key`s or `metadata_json @> {"fallback": true}`) from the prompt context, `/me/patterns` and drill lookup. They stay in the table until A-004 is approved.
- No unique `(user_id, pattern_key)` constraint is declared in the code, so concurrent upserts could duplicate rows [U].

## 2. Proposed tables (v1)

Conventions:

- `uuid` primary keys default to `gen_random_uuid()`; timestamps are `timestamptz` defaulting to `now()`.
- **Every user-owned table has `user_id uuid not null` and an index that begins with `user_id`.**
- `user_id` is the Supabase `auth.users.id` (JWT `sub`). There is no FK to `auth.users`: it would couple the app to the Supabase auth schema and break the local dev database. Isolation is enforced in application code (§4).
- Stable taxonomy IDs are `text`, course-scoped and namespaced: course `llm`, concept `llm.sdpa`, misconception `llm.sdpa.scaling_for_efficiency`. They are never reused with a different meaning. Concept and misconception rows also store `course_id`, and a check enforces that each ID starts with its parent's ID plus a dot. Taxonomy rows come only from the reviewed YAML files (reusable loader `scripts/load_taxonomy.py`); LLM-generated labels are never inserted here.

### 2.1 Courses and concepts — owner B (migration 0002)

```sql
courses(id text PK, title text not null, created_at)
concepts(id text PK, course_id text not null FK courses, name text not null, description text,
         status text not null default 'active' check (status in ('active','deprecated')), created_at,
         CHECK (id LIKE course_id || '.%'))
concept_prerequisites(concept_id text FK concepts, prerequisite_id text FK concepts,
         PRIMARY KEY (concept_id, prerequisite_id), CHECK (concept_id <> prerequisite_id))
  index (prerequisite_id)
```

Acyclicity is validated in the application: the seed script runs a topological sort and fails on a cycle. A DB constraint can't express it.

### 2.2 Misconceptions and learner memory — owner A (migration 0003)

```sql
misconceptions(id text PK, course_id text not null FK courses, concept_id text not null FK concepts,
         name text not null, description text not null, correct text not null,   -- D-023
         status text not null default 'active' check (status in ('active','deprecated')), created_at,
         CHECK (id LIKE concept_id || '.%'))
  index (concept_id)

-- v0 table extended (additive, nullable; existing rows untouched)
ALTER TABLE attempts ADD COLUMN course_id text, ADD COLUMN status text
  check (status in ('in_progress','completed','ungrounded','clarify','failed','legacy')),
  ADD COLUMN concept_id text, ADD COLUMN misconception_id text, ADD COLUMN diagnosis_status text,
  ADD COLUMN confidence real, ADD COLUMN trace_id uuid,
  ADD COLUMN idempotency_key uuid, ADD COLUMN request_hash text,      -- D-047 (was: request_id uuid)
  ADD COLUMN response jsonb, ADD COLUMN claimed_at timestamptz, ADD COLUMN attempt_count int;
  unique (user_id, idempotency_key) where idempotency_key is not null   -- learn idempotency (D-047)
  index (user_id, created_at desc)

misconception_observations(            -- APPEND-ONLY: no UPDATE/DELETE in app code
  id uuid PK, user_id uuid not null, course_id text not null,
  misconception_id text not null FK misconceptions, concept_id text not null FK concepts,
  source_type text not null check (source_type in ('attempt','assessment')), source_id uuid not null,
  confidence real not null check (confidence between 0 and 1),
  model text, evidence jsonb not null default '{}', observed_at timestamptz not null default now(),
  UNIQUE (source_type, source_id, misconception_id))           -- prevents duplicate events
  index (user_id, misconception_id, observed_at)

learner_misconception_stats(           -- derived aggregate; rebuildable from observations
  user_id uuid, misconception_id text FK misconceptions, course_id text not null, concept_id text not null,
  count int not null check (count >= 1), first_seen timestamptz not null, last_seen timestamptz not null,
  PRIMARY KEY (user_id, misconception_id))
  index (user_id, course_id)

unverified_observations(               -- low_confidence / unclassified / novel; never feeds stats
  id uuid PK, user_id uuid not null, course_id text not null, source_type text not null, source_id uuid not null,
  diagnosis_status text not null check (diagnosis_status in ('low_confidence','unclassified')),
  proposed_concept_id text, proposed_misconception_id text, proposed_label text,
  confidence real, rationale text, observed_at timestamptz not null default now(),
  UNIQUE (source_type, source_id))
  index (user_id, observed_at desc)
```

Stats are updated in the same transaction as the observation insert (`INSERT … ON CONFLICT (user_id, misconception_id) DO UPDATE SET count = count + 1, last_seen = excluded.last_seen`), and only when the observation insert actually inserted a row.

### 2.3 Documents and vectors — owner B (migration 0004)

```sql
CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA extensions;   -- confirmed installed on production, v0.8.0 (D-024); no-op there

documents(id uuid PK, user_id uuid not null, course_id text not null FK courses,
  filename text not null, sha256 char(64) not null, byte_size int not null, page_count int,
  status text not null check (status in ('processing','ready','failed')), error_code text,
  created_at, updated_at, UNIQUE (user_id, sha256))
  index (user_id, course_id)

document_chunks(id uuid PK, document_id uuid not null FK documents ON DELETE CASCADE,
  user_id uuid not null, course_id text not null,                -- denormalized for filtered search
  chunk_index int not null, page_start int not null, page_end int not null,
  content text not null, token_count int,
  embedding vector(384),                                          -- dim fixed by D-007 (384 = bge-small)
  embedding_model text not null, embedding_dim int not null,
  quarantined boolean not null default false, screening_flags jsonb not null default '[]',
  UNIQUE (document_id, chunk_index))
  index (user_id, course_id) where not quarantined
  -- vector index: none at assignment scale (exact search over a user's chunks);
  -- add HNSW (embedding vector_cosine_ops) if p95 search latency > 300 ms (D-008)
```

`embedding_model` records the model identity (default `Xenova/bge-small-en-v1.5-int8`, D-049) and `embedding_dim` the dimension. Changing either needs a new migration (vector column type, plus any index) and a re-embedding job. Never mix models: queries filter on `embedding_model`.

### 2.4 Assessment and mastery — owner B (migration 0005)

```sql
assessments(id uuid PK, user_id uuid not null, course_id text not null,
  concept_id text not null FK concepts, target_misconception_id text FK misconceptions,
  kind text not null check (kind in ('short_answer','mcq')), question text not null, options jsonb,
  expected_answer text not null, rubric jsonb not null,        -- PRIVATE: never serialized before grading
  source_chunk_ids uuid[] not null default '{}', origin_trace_id uuid,
  status text not null default 'open' check (status in ('open','graded')), created_at)
  index (user_id, concept_id, created_at desc)

assessment_submissions(id uuid PK, assessment_id uuid not null FK assessments, user_id uuid not null,
  idempotency_key uuid not null, answer text not null, answer_sha256 char(64) not null,
  verdict text not null check (verdict in ('correct','partially_correct','incorrect')),
  score real not null, feedback text not null, criteria_met jsonb not null, grader_model text,
  created_at, UNIQUE (user_id, idempotency_key), UNIQUE (assessment_id))   -- one graded answer per item (MVP)

mastery_states(user_id uuid, concept_id text FK concepts, course_id text not null,
  p_mastery real not null check (p_mastery between 0 and 1), n_observations int not null default 0,  -- valid graded only
  n_correct int not null default 0, distinct_items int not null default 0,
  params jsonb not null,            -- BKT params used (uncalibrated prototype values), for reproducibility
  updated_at, PRIMARY KEY (user_id, concept_id))
  -- state is derived, not stored: insufficient_evidence (n<3) | learning | mastered (p>=0.85, n>=3, distinct_items>=2)

mastery_events(id uuid PK, user_id uuid not null, concept_id text not null, submission_id uuid not null
  FK assessment_submissions, correct boolean not null, p_before real not null, p_after real not null,
  created_at, UNIQUE (submission_id))                            -- idempotent BKT update
  index (user_id, concept_id, created_at)
```

### 2.5 Traces — owner A (migration 0006)

```sql
agent_traces(id uuid PK, user_id uuid not null, workflow text not null check (workflow in ('learn','submit','ingest')),
  status text not null, request_id text /* X-Request-ID, <= 64 chars (D-047) */, model text, started_at timestamptz not null, finished_at timestamptz,
  duration_ms int, error_code text)
  index (user_id, started_at desc)

agent_trace_steps(trace_id uuid FK agent_traces ON DELETE CASCADE, seq int, step text not null,
  decision text, duration_ms int, data jsonb not null default '{}',   -- IDs, scores, decisions; no raw prompts/student text
  PRIMARY KEY (trace_id, seq))
```

## 3. Relationships

```mermaid
erDiagram
  courses ||--o{ concepts : has
  concepts ||--o{ concept_prerequisites : "requires"
  concepts ||--o{ misconceptions : has
  misconceptions ||--o{ misconception_observations : observed
  misconceptions ||--o{ learner_misconception_stats : aggregated
  attempts ||--o{ misconception_observations : "source (attempt)"
  assessment_submissions ||--o{ misconception_observations : "source (assessment)"
  courses ||--o{ documents : scopes
  documents ||--o{ document_chunks : contains
  concepts ||--o{ assessments : targets
  assessments ||--o| assessment_submissions : graded_by
  assessment_submissions ||--|| mastery_events : produces
  concepts ||--o{ mastery_states : estimated
  agent_traces ||--o{ agent_trace_steps : records
  attempts }o--o| agent_traces : trace_id
```

Observation sources are polymorphic (`source_type`, `source_id`), so they have no FK. Integrity comes from the unique constraint and from writes inside the same transaction.

## 4. User isolation

1. **The application layer is the primary control.** Every repository function takes `user_id` from `get_current_user` and filters on it. Retrieval SQL always contains `WHERE user_id = :uid AND course_id = :cid`. Tests assert that user B cannot read user A's documents, chunks, assessments, observations or traces (S-044).
2. **Verified status (S-002, D-024):**
   - **Confirmed:** RLS is **enabled** on `public.attempts` and `public.memory_units`. In the SQL Editor, `current_user = postgres` with `rolsuper = false` and **`rolbypassrls = true`**. The anon key sees 0 rows while the backend counts 132 attempts.
   - **Assumption:** the backend's `DATABASE_URL` connects as a role that bypasses RLS. This is inferred from the row counts; the SQL Editor result does not prove which role Render uses.
   - **Not checked:** the policy list (`select * from pg_policies where tablename in ('attempts','memory_units')`), which determines anonymous write exposure.
   **RLS does not protect backend queries.** In Postgres, superusers, roles with `BYPASSRLS`, and table owners (unless `FORCE ROW LEVEL SECURITY` is set) bypass RLS. The backend's `DATABASE_URL` role is [U]. S-002 checks it with:

   ```sql
   select current_user;
   select rolname, rolsuper, rolbypassrls from pg_roles where rolname = current_user;
   select relname, relrowsecurity, relforcerowsecurity from pg_class
    where relname in ('attempts','memory_units');
   ```

3. **Supabase REST exposure.** Tables in `public` are reachable through the auto-generated REST API with the anon key, which is public, unless RLS is enabled. Every v1 migration runs `ALTER TABLE … ENABLE ROW LEVEL SECURITY`. Policies:
   - **User tables:** deny-all by default, because the MVP frontend never reads tables directly. If a direct read is ever added, use an owner-only `select` policy `using (auth.uid() = user_id)` for role `authenticated`; never add insert, update or delete policies.
   - **Taxonomy tables:** no write policies.
   - **v0 tables:** enabling RLS on the existing v0 tables is a **production change that needs approval** (A-004 / S-002).
4. Taxonomy tables (`courses`, `concepts`, `concept_prerequisites`, `misconceptions`) aren't user data, but they also get RLS enabled so they can't be written through REST.
5. **Per-request DB roles** (`SET LOCAL ROLE authenticated` plus `request.jwt.claims`, so RLS applies to backend queries too) are a stretch goal.
6. **Demo reset.** `scripts/reset_demo_user.py` deletes rows only `WHERE user_id = :demo_user_id`. It refuses any ID other than `DEMO_USER_ID` and requires `--confirm`. Running it on production needs approval.

## 5. Constraints and indexes summary

| Concern | Mechanism |
|---|---|
| Duplicate misconception events | `UNIQUE (source_type, source_id, misconception_id)` |
| Duplicate submissions | `UNIQUE (user_id, idempotency_key)`, `UNIQUE (assessment_id)` |
| Double BKT update | `UNIQUE (submission_id)` on `mastery_events` |
| Duplicate uploads | `UNIQUE (user_id, sha256)` |
| Learn retries | `UNIQUE (user_id, request_id)` on `attempts` |
| Self prerequisite | `CHECK (concept_id <> prerequisite_id)` |
| Filtered vector search | B-tree `(user_id, course_id)` partial index on non-quarantined chunks; exact cosine scan |

## 6. Migration ordering and ownership

Tool: **Alembic** in `backend/migrations` ([D-006](DECISIONS.md)). Revision IDs are pre-assigned and linear, so parallel work can't create multiple heads:

| Rev | Name | Owner | Depends on | Notes |
|---|---|---|---|---|
| `0001` | `baseline_v0` | A | — | **Implemented** (`migrations/versions/0001_baseline_v0.py`). Creates `attempts` and `memory_units` from `models.py`, plus `(user_id, …)` indexes, and enables RLS. Column-level equality with production is **not verified** (needs a schema-only dump, S-002). On production: **`alembic stamp 0001`, never `upgrade`** |
| `0002` | `courses_concepts` | B | 0001 | **Implemented** (`migrations/versions/0002_courses_concepts.py`, B-010): §2.1 as written + RLS + `courses.id` format check. Seed: `scripts/load_taxonomy.py --course llm` (idempotent) |
| `0003` | `misconceptions_memory` | A | 0002 | Additive `ALTER attempts`; new memory tables. **Written** (`migrations/pending/0003_misconceptions_memory.py`); moves to `versions/` at merge. Verified locally on a disposable Postgres with B's 0002/0004/0005: upgrade, downgrade, upgrade and ORM consistency (`tests/test_schema_consistency.py`) |
| `0004` | `documents_vectors` | B | 0003 | `CREATE EXTENSION IF NOT EXISTS vector`, in the `extensions` schema when present (S-002 done: pgvector 0.8.0 already installed on production, D-024). Drafted in `migrations/pending/` until 0003 moves to `versions/` (D-031 #1) |
| `0005` | `assessment_mastery` | B | 0004 | Drafted in `migrations/pending/` until 0003 moves to `versions/` (FK to `misconceptions`; D-031 #1) |
| `0006` | `agent_traces` | A | 0005 | **Written** (`migrations/pending/0006_agent_traces.py`), verified the same way |

Rules:

- If you need a revision before an earlier-numbered one is merged, write yours against the agreed `down_revision` anyway and don't run it on shared databases until its predecessors are merged. If heads still diverge, the second merger runs `alembic merge heads` in their PR.
- Migrations must be reversible (`downgrade` implemented) and **additive** where they touch v0 tables: no drops or renames, and new columns are nullable.
- Test every migration on the dev database: `upgrade head` → `downgrade 0001` → `upgrade head`.
- Production: back up first (Supabase dashboard backup or `pg_dump`), then `stamp 0001`, then `upgrade head`. This is a **production DB change: explicit human approval required** (S-047). The Render free instance has no shell or one-off jobs (D-024), so it runs from a developer machine, never from the Render start command.

## 7. Compatibility and data preservation

- v0 tables and rows are preserved. v0 routes keep working until the cutover. Existing `attempts` rows get `status='legacy'` through a backfill in 0003, run on dev first.
- `memory_units` is kept read-only for v0 history. It isn't migrated into `misconception_observations`, because free-text v0 labels can't be mapped to taxonomy IDs reliably. A best-effort mapping is a stretch goal.
- Fallback-contaminated `memory_units` rows (`fallback_mode*`, `unknown`, `setup_missing_anthropic_key`): first count them read-only, then delete or flag them **with approval** (A-004).
- Seed data (taxonomy YAML) is idempotent. Re-running updates names and descriptions but never changes an existing ID's meaning. A removed concept or misconception gets `status='deprecated'`, never a delete.
