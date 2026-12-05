# Architecture

Status: draft v1 (2026-12-05).

- **[V]** = exists and verified in the repo.
- **[P]** = planned.

Canonical interface signatures are in [API_CONTRACTS §4](API_CONTRACTS.md#4-shared-internal-service-interfaces).

## 1. System boundaries

```mermaid
flowchart TB
  user([Student browser])
  subgraph vercel[Vercel]
    fe[Next.js 16 App Router<br/>studycoach-frontend]
  end
  subgraph render[Render]
    api[FastAPI service<br/>backend/main.py]
  end
  subgraph supabase[Supabase project]
    auth[Auth<br/>magic link / password<br/>JWKS]
    db[(Postgres<br/>+ pgvector)]
    rest[Auto REST API<br/>PostgREST]
  end
  anthropic[Anthropic Messages API<br/>claude-sonnet-5-5]
  emb[Embedding model<br/>local FastEmbed or hosted API<br/>D-007]

  user --> fe
  fe -- sign-in --> auth
  fe -- "HTTPS + Bearer JWT [P]<br/>(v0: user_id in body [V])" --> api
  api -- verify JWT [P] --> auth
  api -- SQLAlchemy / psycopg3 --> db
  api --> anthropic
  api --> emb
  rest -. "exposes public tables to anon key<br/>unless RLS on (check S-002)" .- db
```

Trust boundaries:

| Boundary | Who is trusted |
|---|---|
| Browser → API | Nothing from the browser is trusted except a JWT that verifies |
| API → Postgres | The backend role probably bypasses RLS ([U], S-002), so the API enforces user isolation itself |
| Content → LLM | Student text and document chunks are untrusted data inside delimited blocks |

## 2. Backend module organization

```
backend/
  main.py                      app factory, CORS, router registration
  app/
    config.py                  [V] Settings (pydantic-settings)
    database.py                [V] engine, SessionLocal, get_db
    models.py                  [V] v0 ORM: Attempt, MemoryUnit (legacy)
    routes_*.py                [V] v0 routes (legacy, unauthenticated) → disabled after cutover (A-034)
    services/                  [V] v0 services; claude_json.py + claude_models.py = current shared LLM entry
    core/                      [P] A: auth.py (get_current_user), errors.py (envelope + handlers), cors.py, ratelimit.py, deps.py
    contracts/                 [P] shared Pydantic models (see TEAM_WORKSPACE ownership)
    llm/                       [P] A: client.py (call_structured), models.py (model profiles), prompts.py (data blocks)
    intelligence/              [P] A: diagnosis, taxonomy, memory, policy, orchestrator, traces
    knowledge/                 [P] B: ingestion, chunking, screening, embeddings, retrieval, grounding, graph
    learning/                  [P] B: assessment, grading, bkt, mastery
    db/                        [P] v1 ORM models split per owner
    api/v1/                    [P] routers: A (me, learn, profile, traces), B (documents, concepts, assessments, practice, retrieval)
  migrations/                  [P] Alembic
  data/taxonomy/<course>/      [P] concepts.yaml (B), misconceptions.yaml (A); demo course: llm/
  scripts/                     [P] load_taxonomy.py (reusable course loader + cycle check), reset_demo_user.py
  eval/                        [P] harness, configs, metrics, datasets
  tests/                       [V] offline pytest suite (conftest + LLM migration tests)
```

Dependency rules (enforced by review):

- `api/v1/*` → `intelligence/*` or `knowledge/*`/`learning/*` → `contracts`, `llm`, `db`, `core`.
- `intelligence` may call `knowledge` and `learning` **only** through their public service functions listed in API_CONTRACTS §4. The same applies the other way: `learning.grading` calls `intelligence.memory.record_observation` only through its interface.
- Nothing outside `llm/` imports `anthropic`. Nothing outside `knowledge/embeddings.py` imports the embedding library.
- The LLM gets **no tools, no database access and no code execution**. It receives text blocks and returns schema-validated JSON. Every output is validated (schema → allowed taxonomy IDs → citations) before anything is persisted.
- LLM-heavy routes (`/learn`, submissions, uploads) pass through a per-user rate limiter (`core/ratelimit.py`, A).

## 3. Frontend architecture

| Route | Status | Owner | Purpose |
|---|---|---|---|
| `/login`, `/auth/callback` | [V] | A | Supabase sign-in. Random-UUID demo mode replaced by a demo **account** [P] |
| `/diagnose` | [V] v0, [P] v1 | A | Ask or answer → grounded explanation, diagnosis, intervention, assessment |
| `/patterns`, `/drill` | [V] | A | v0 legacy; replaced by `/profile` and `/practice` |
| `/dashboard` | [P] | A | Entry: course progress, recent activity, next recommendation |
| `/profile` | [P] | A | Cognitive profile: misconception history, mastery per concept |
| `/inspector` | [P] | A | Execution traces: steps, decisions, timings, grounding |
| `/knowledge` | [P] | B | Upload, ingestion status, document list, delete |
| `/study` | [P] | B | Browse concepts and prerequisites, grounded study Q&A |
| `/practice` | [P] | B | Assessments: answer, grade, feedback, mastery change |

Conventions:

- Client components call the API through `lib/api.ts`, which attaches `Authorization: Bearer <supabase access_token>` [P] and maps the error envelope to typed errors.
- Response types are **generated** from FastAPI's OpenAPI schema into `lib/api-types.ts` with `openapi-typescript` (`npm run gen:api`) [P]. Don't hand-write duplicates of backend models.
- No secrets in `NEXT_PUBLIC_*` variables. The anon key is public by design.

## 4. Service dependencies

```mermaid
flowchart LR
  subgraph A[Intelligence engine — A]
    orch[orchestrator]
    pol[policy]
    diag[diagnosis]
    tax[taxonomy]
    mem[memory]
    tr[traces]
    llm[llm.client]
  end
  subgraph B[Learning engine — B]
    ret[retrieval]
    gr[grounding/citations]
    kg[graph]
    asm[assessment]
    grd[grading]
    bkt[mastery/BKT]
    ing[ingestion]
    emb[embeddings]
    scr[screening]
  end
  orch --> ret & gr & kg & bkt & asm & diag & mem & pol & tr
  diag --> tax & llm
  orch --> llm
  asm --> llm
  grd --> llm
  grd --> bkt
  grd --> mem
  ing --> scr & emb
  ret --> emb
  pol -.pure function.- pol
```

## 5. Agent state machine

One request equals one run of this machine. Each transition appends a trace step. **Failures exit without learning writes.**

```mermaid
stateDiagram-v2
  [*] --> Retrieve
  Retrieve --> CheckGrounding
  Retrieve --> Failed: infra/LLM error
  CheckGrounding --> Ungrounded: insufficient evidence
  CheckGrounding --> Diagnose: sufficient
  Diagnose --> ValidateTaxonomy
  Diagnose --> Failed: LLM error / invalid output
  ValidateTaxonomy --> Clarify: low_confidence
  ValidateTaxonomy --> GeneralFeedback: unclassified
  ValidateTaxonomy --> LoadLearnerState: confirmed / no_error
  LoadLearnerState --> CheckPrerequisites
  CheckPrerequisites --> SelectIntervention
  SelectIntervention --> PrereqRemediation: weak prerequisite
  SelectIntervention --> TargetedContrast: repeated misconception
  SelectIntervention --> Advance: mastered + correct
  SelectIntervention --> ExplainAndCheck: default
  PrereqRemediation --> Explain
  TargetedContrast --> Explain
  ExplainAndCheck --> Explain
  GeneralFeedback --> Explain
  Explain --> ValidateCitations
  ValidateCitations --> GenerateAssessment: grounded
  ValidateCitations --> Respond: citations invalid → mark ungrounded, no assessment
  GenerateAssessment --> Persist
  Clarify --> Persist
  Advance --> Persist
  Ungrounded --> Persist
  Persist --> Respond
  Failed --> Respond
  Respond --> [*]
```

Writes per terminal path:

| Path | Attempt row | Confirmed observation + stats | Unverified observation | Trace |
|---|---|---|---|---|
| Confirmed → any intervention | yes (`status=completed`) | yes, once per source | no | yes |
| Clarify / GeneralFeedback | yes (`status=completed`) | **no** | yes | yes |
| Ungrounded | yes (`status=ungrounded`) | **no** | no | yes |
| Failed | yes (`status=failed`, no diagnosis fields) | **no** | **no** | yes |

The phase 2 machine (assessment submission) runs:

```
CheckIdempotency → LoadAssessment(owner check) → Grade → [grading failed → Failed, no writes]
→ Transaction{ save submission; BKT update (unique per submission); observation if incorrect with
  the targeted misconception (source=assessment) } → Recommend → Respond
```

## 6. Data flow

1. **Ingestion (B):** upload → validate (size, pages, magic bytes) → SHA-256 dedupe → `pypdf` per-page text → chunk (page-aware) → screen (flag injection patterns) → embed non-quarantined chunks → insert `document_chunks` → `documents.status=ready`.
2. **Learn (A orchestrates):** query embedding → user/course-filtered cosine top-k → sufficiency → diagnosis with taxonomy candidates → validation → learner state (stats + mastery) → prerequisites → policy → grounded explanation with chunk-ID citations → citation validation → assessment (private rubric stored) → persist attempt, observation and trace.
3. **Submit (B):** idempotency check → grade against the stored rubric → one transaction (submission, mastery event + state, misconception observation through A's memory interface) → recommendation.
4. **Read models:**
   - Profile = `learner_misconception_stats` + `mastery_states`.
   - Inspector = `agent_traces` + `agent_trace_steps`.

## 7. Sequence diagrams

### 7.1 Authentication [P]

```mermaid
sequenceDiagram
  participant U as Browser
  participant SA as Supabase Auth
  participant API as FastAPI
  U->>SA: signInWithPassword (demo) / magic link
  SA-->>U: session (access_token JWT, refresh_token)
  U->>API: GET /api/v1/me  Authorization: Bearer JWT
  API->>API: decode header → alg ∈ allowlist, kid
  API->>SA: GET /auth/v1/.well-known/jwks.json (cached ≤10 min, refetch on unknown kid)
  API->>API: verify signature, iss, aud=authenticated, exp, sub=UUID
  API-->>U: 200 {user_id, email}  (or 401 envelope)
```

### 7.2 Document ingestion [P]

```mermaid
sequenceDiagram
  participant U as Browser
  participant API as api/v1/documents (B)
  participant ING as knowledge.ingestion
  participant DB as Postgres
  U->>API: POST /api/v1/documents (multipart PDF, course_id)
  API->>API: auth, size/type checks
  API->>DB: insert documents(status=processing) (unique user_id+sha256)
  API-->>U: 202 {document_id, status: processing}
  API->>ING: background task
  ING->>ING: parse pages → chunk → screen → embed
  ING->>DB: insert document_chunks (+ embedding)
  ING->>DB: update documents status=ready | failed(error_code)
  U->>API: GET /api/v1/documents/{id}
  API-->>U: {status: ready, chunk_count, flagged_chunks}
```

### 7.3 Learn request [P]

```mermaid
sequenceDiagram
  participant U as Browser
  participant L as api/v1/learn (A)
  participant O as orchestrator (A)
  participant R as retrieval (B)
  participant D as diagnosis (A)
  participant M as memory (A)
  participant K as graph + mastery (B)
  participant P as policy (A)
  participant X as llm (A)
  participant AS as assessment (B)
  participant T as traces (A)
  U->>L: POST /api/v1/learn {course_id, question, student_answer?}
  L->>O: run(user_id from JWT)
  O->>T: start trace
  O->>R: retrieve(user_id, course_id, query)
  R-->>O: RetrievalResult(sufficient?)
  alt insufficient
    O->>T: step(ungrounded)
    O-->>L: status=ungrounded
  else sufficient
    O->>D: diagnose(question, answer, chunks, candidates)
    D->>X: call_structured(DiagnosisOutput)
    D-->>O: DiagnosisResult(status, ids, confidence)
    O->>M: learner_misconceptions(user_id, course_id)
    O->>K: mastery + weak_prerequisites(concept_id)
    O->>P: select(signals)
    P-->>O: Intervention
    O->>X: explanation with chunk citations
    O->>R: validate_citations
    O->>AS: generate(concept, misconception, chunks)
    AS-->>O: AssessmentPublic (rubric stored server-side)
    O->>M: record_observation (only if confirmed) — same transaction as attempt
    O->>T: finish(trace)
    O-->>L: LearnResponse
  end
  L-->>U: 200 LearnResponse (trace_id)
```

### 7.4 Assessment submission [P]

```mermaid
sequenceDiagram
  participant U as Browser
  participant A as api/v1/assessments (B)
  participant G as grading (B)
  participant X as llm (A)
  participant B as mastery/BKT (B)
  participant M as memory (A)
  participant DB as Postgres
  U->>A: POST /api/v1/assessments/{id}/submissions {answer, idempotency_key}
  A->>DB: existing submission for (user, key)? → return stored result
  A->>G: grade(assessment(private), answer)
  G->>X: call_structured(GradeOutput)
  alt grading failed
    A-->>U: 503/502 envelope, no writes (retry with same key)
  else graded
    A->>DB: BEGIN
    A->>DB: insert submission
    A->>B: apply_evidence(user, concept, correct, submission_id)
    A->>M: record_observation(source=assessment) if incorrect on target misconception
    A->>DB: COMMIT
    A-->>U: 200 {grade, feedback, mastery_before/after, recommendation}
  end
```

## 8. Shared service interfaces (summary)

Full signatures and models: [API_CONTRACTS §4](API_CONTRACTS.md#4-shared-internal-service-interfaces).

| Interface | Owner | Consumers |
|---|---|---|
| `llm.call_structured` | A | diagnosis, explanation, assessment generation, grading |
| `knowledge.retrieval.retrieve`, `validate_citations` | B | orchestrator, study workspace, eval |
| `knowledge.graph.prerequisites/successors/weak_prerequisites` | B | orchestrator, policy signals, practice/next |
| `intelligence.taxonomy.candidates/validate` | A | diagnosis, assessment (target misconception), seed |
| `intelligence.diagnosis.diagnose` | A | orchestrator, eval |
| `intelligence.memory.record_observation/learner_misconceptions` | A | orchestrator, grading |
| `learning.mastery.get_mastery/apply_evidence` | B | orchestrator, grading, profile |
| `learning.assessment.generate`, `learning.grading.submit` | B | orchestrator, practice API |
| `intelligence.policy.select` | A | orchestrator, eval (scenario tests) |
| `intelligence.traces.TraceRecorder` | A | orchestrator, submission flow, inspector API |
