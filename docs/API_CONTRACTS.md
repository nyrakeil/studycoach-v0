# API contracts

Status: draft v1 (2026-12-05).

- **IMPLEMENTED** = exists on `develop` today. **PROPOSED** = contract only; doesn't exist yet.
- Changing a PROPOSED contract after M0 freeze needs the other developer's 👍 (TEAM_WORKSPACE §3). A breaking change to an implemented one needs explicit human approval.

## 1. Conventions

- Base URL: `NEXT_PUBLIC_API_BASE_URL`. Production is `https://studycoach-api.onrender.com`.
- **v1 (PROPOSED):**
  - Every path is under `/api/v1`. JSON uses UTF-8 and snake_case.
  - Every endpoint except `/health` needs `Authorization: Bearer <Supabase access token>`.
  - The user is `sub` from the verified token. Requests never contain `user_id`.
  - Another user's resource → `404`.
  - Text limits: question 4,000 chars, answer 4,000 chars.
  - Request IDs: the server sets an `X-Request-ID` response header and echoes the client's value if one is sent.
- **Single source of truth.** Request and response bodies are Pydantic models in `backend/app/contracts/`. The frontend's TypeScript types are generated from `/openapi.json` (`npm run gen:api` → `lib/api-types.ts`). The JSON below is illustrative; the Pydantic models win if they differ, and both must be updated in the same PR.
- **Mocks.** Each owner ships a stub implementation of its §4 interface (fixed, valid data) in its first PR, so the other side can integrate while the real implementation is in progress.
- Taxonomy IDs are course-scoped: course `llm`, concept `llm.sdpa`, misconception `llm.sdpa.scaling_for_efficiency`. Diagnosis and assessment outputs are rejected unless their IDs belong to the request's `course_id`.
- **v0 (IMPLEMENTED, legacy):** unauthenticated, take `user_id`. Kept until the frontend cutover (A-034), then disabled in production with `LEGACY_V0_ROUTES_ENABLED=false` (PROPOSED setting).

### 1.1 Error envelope (**implemented**, A-018: `app/core/errors.py`; v0 keeps FastAPI's `{"detail": ...}`)

Raise `app.core.errors.APIError(status, code, message)` (or `not_found()`, `unauthenticated()`) from v1 code; `LLMError`, `SQLAlchemyError`, validation and unexpected errors are mapped automatically. `X-Request-ID` is set on every response. Validation `details.errors` carry `loc`, `msg` and `type` only, never the submitted values.

```json
{ "error": { "code": "llm_unavailable", "message": "Human-readable, no internals", "request_id": "…", "details": {} } }
```

| HTTP | `code` | When |
|---|---|---|
| 400 | `bad_request` | Malformed input not caught by schema |
| 401 | `unauthenticated` | Missing, invalid or expired token; wrong `iss` or `aud`; disallowed `alg` |
| 404 | `not_found` | Missing **or not owned** |
| 409 | `idempotency_conflict` | Same idempotency key, different payload |
| 413 | `payload_too_large` | PDF > 20 MB or > 100 pages (`MAX_PDF_PAGES`, D-038) |
| 415 | `unsupported_media_type` | Not a PDF (magic bytes) |
| 422 | `validation_error` | Pydantic request validation (`details.errors`) |
| 429 | `rate_limited` | Per-user limit (learn and submissions 20 per 10 min, uploads 10 per day; `Retry-After` header) or upstream 429 |
| 502 | `llm_output_invalid` | Refused, truncated or invalid LLM output after the repair retry |
| 500 | `internal_error` | Unexpected error (message is generic; details are logged server-side only) |
| 503 | `llm_unavailable` / `dependency_unavailable` | LLM, embedding, auth (JWKS) or DB unavailable |

**Insufficient grounding, low confidence and unclassified are not errors.** They return 200 with an explicit `status`.

Routes that raise `HTTPException(detail={"code", "message"})` get the same envelope when the code is listed above for that status; anything else falls back to the status default (D-042). 409 may also carry `request_in_progress` (§3.4a). Unexpected 500s carry CORS headers and `X-Request-ID`.

## 2. Implemented endpoints (v0)

**Since C1 (D-040) all v0 routes require `Authorization: Bearer <Supabase access token>`.** The user comes from the token. `user_id` in a body or query is optional and deprecated: omitted → token user; not a UUID → 400; another user's ID → 403 (nothing read or written). `/coach/diagnose`, `/orchestrate/diagnose` and `/orchestrate/drill` share the per-user `learn` rate limit (429 + `Retry-After`). `/demo/user` was removed; `/attempts/test` counts only the caller's rows.

Errors (A-003): any `SQLAlchemyError` → **503** `{"detail": "Database unavailable"}`; any other unhandled exception → **500** `{"detail": "Internal server error"}`. No response contains exception text, SQL or model output.

| Method | Path | Request | Response | Notes |
|---|---|---|---|---|
| GET | `/` | — | `{service, version}` | |
| GET | `/health` | — | `{ok, phase, orchestrator_audit, lite_mode, exam_context_light}` | Live production returns 200 |
| GET | `/demo/user` | — | `{demo_user_id, note}` | Exposes `DEMO_USER_ID` |
| GET | `/attempts/test` | — | `{status, attempts_count}` | DB error → 503 `"Database unavailable"` (A-003) |
| POST | `/attempts/` | `{user_id, question_text, user_answer?, correct_answer?}` | `AttemptResponse` | |
| GET | `/attempts/` | `?user_id&limit=10` (1–100) | `AttemptResponse[]` | Bad UUID → 400; limit out of range → 422 (A-003) |
| GET | `/me/patterns` | `?user_id&limit=20` (1–100) | `[{memory_unit_id, pattern_key, summary, frequency, last_seen, metadata}]` | Hides fallback rows written before A-002 (read-side filter; rows are not deleted) |
| POST | `/coach/diagnose` | `{user_id, question_text, user_answer, correct_answer?}` | `{mistake_type, root_cause, corrected_reasoning, one_example, pattern_key, pattern_frequency, pattern_callout?, attempt_id, memory_unit_id}` | Not used by the frontend. No DB write on any failure: unusable LLM reply → **502** `"LLM response unusable: <reason>"` (incl. `invalid_schema`); no API key → **503** `"LLM unavailable: api_key_missing"`; network/API error → **503** `"LLM unavailable"` (A-002, A-003) |
| POST | `/orchestrate/diagnose` | `{user_id, question_text, user_answer, correct_answer?, language_pref="english", lite_mode=false, exam_context="none", include_drill=true}` | `OrchestrateDiagnoseOut`: v0 fields + **`llm_fallback: bool`, `fallback_reason: str?`**; `attempt_id`, `memory_unit_id` are now **nullable** (additive) | On `llm_fallback=true`: 200 with the placeholder text, **nothing persisted**, `attempt_id`/`memory_unit_id` = null, `pattern_frequency` = 0, no drill, no callout (A-002) |
| POST | `/orchestrate/drill` | `{user_id, pattern_key? \| memory_unit_id?, language_pref, lite_mode, exam_context}` | `{pattern_key, drill:{q1,q2}, tips[]}` | Drill exposes `expected_answer`/`rubric` (v0 has no grading). LLM errors → deterministic drill (200); fallback rows → 404 |

## 3. Proposed v1 endpoints

### 3.1 Identity — owner A

`GET /api/v1/me` → `200 {user_id, email, role}`. Use it as the frontend's auth check. **Implemented (A-012).** Auth dependency for every v1 endpoint: `app.core.auth.get_current_user` → `CurrentUser(user_id, email, role)`; B's tests override it with `app.dependency_overrides[get_current_user]`.

### 3.2 Documents — owner B

`POST /api/v1/documents` (multipart: `file`, `course_id`)

- New → `202 DocumentOut`.
- Duplicate (same SHA-256 for this user) → `200 DocumentOut` of the existing document.
- Ingestion queue full (1 running + `MAX_QUEUED_INGESTIONS`, default 2, waiting; process-wide) → `429 rate_limited` with `Retry-After: 120`; no document is created. Retry later (D-038 amendment).
- Upload could not be stored for the background task → `503 dependency_unavailable`; the document is created as `failed` / `storage_failed`.

`GET /api/v1/documents?course_id=` → `DocumentOut[]`

`GET /api/v1/documents/{document_id}` → `DocumentOut`

`DELETE /api/v1/documents/{document_id}` → `204`. Cascades to chunks; citations already stored keep their `chunk_id` and show as "source deleted".

```json
DocumentOut = {
  "document_id": "uuid", "course_id": "llm", "filename": "lecture3.pdf",
  "status": "processing | ready | failed", "error_code": null,
  "page_count": 42, "chunk_count": 118, "flagged_chunk_count": 0,
  "created_at": "iso8601"
}
```

### 3.3 Retrieval (inspector and debug) — owner B

`POST /api/v1/retrieval/search {course_id, query, k=6}` → `RetrievalResult` (§4.2).

### 3.4 Concepts — owner B

`GET /api/v1/courses/{course_id}/concepts` → `[{concept_id, name, description, prerequisite_ids[]}]`

`GET /api/v1/concepts/{concept_id}` → concept, plus `prerequisites[]`, `successors[]` and `misconceptions[]` (`{misconception_id, name}`; misconception data from A's taxonomy).

### 3.5 Learn (orchestrated) — owner A

`POST /api/v1/learn` with header **`Idempotency-Key: <uuid>`** (required; one key per user action, reused on retry; D-047)

```json
{ "course_id": "llm", "question": "…", "student_answer": "… | null" }
```

Idempotency (keys are per user):

- Same key and same body after completion → the stored response (no LLM call, no new writes).
- Same key with a different body → `409 idempotency_conflict`.
- Same key while the first request still runs → `409 request_in_progress` + `Retry-After`.
- Same key after a failure, or after the 180 s lease expired → the attempt is reclaimed and runs again. The terminal write is fenced on the claim token, so a slow request that lost its claim never overwrites the winner and never records a second observation.
- Missing or invalid key → `422 validation_error`. Unknown course → `404`. Rate limit (`learn` bucket) → `429`.

`200 LearnResponse`:

```json
{
  "status": "completed | ungrounded | clarify",
  "grounding": { "status": "grounded | partially_grounded | ungrounded",
                 "top_score": 0.71, "chunk_count": 4 },
  "diagnosis": { "status": "confirmed | low_confidence | unclassified | no_error | null",
                 "concept_id": "llm.sampling_temperature",
                 "misconception_id": "llm.sampling_temperature.increases_accuracy",
                 "confidence": 0.86, "rationale": "…" },
  "intervention": { "type": "explain_and_check | targeted_contrast | prerequisite_remediation | advance | clarify | general_feedback | ungrounded | error",
                    "reason": "first confirmed occurrence", "target_concept_id": "…" },
  "explanation": { "text": "…", "citations": [ { "chunk_id": "uuid", "document_id": "uuid",
                    "filename": "lecture3.pdf", "page_start": 12, "page_end": 12, "quote": "…" } ] },
  "assessment": "AssessmentPublic | null",
  "learner_context": { "misconception_count": 2, "concept_mastery": 0.34,
                       "mastery_state": "insufficient_evidence | learning | mastered | null",
                       "weak_prerequisites": ["llm.probability_softmax"] },
  "trace_id": "uuid"
}
```

`misconception_count` counts confirmed observations of the diagnosed misconception up to and including this answer: Learn answers plus wrong answers to check questions that target it (B's grading records those through the memory interface). `concept_mastery` is the raw BKT probability (uncalibrated); it is an established estimate only when `mastery_state` is `learning` or `mastered` (`mastery_state` added 2026-12-06, optional and additive).

`status=failed` is returned as **503/502 with the error envelope**, with `details.trace_id`. It never comes back as a 200 with fabricated diagnosis fields.

### 3.6 Assessments — owner B

`GET /api/v1/assessments/{assessment_id}` → `AssessmentPublic`

```json
AssessmentPublic = { "assessment_id": "uuid", "concept_id": "…", "target_misconception_id": "… | null",
  "kind": "short_answer | mcq", "question": "…", "options": ["…"] , "source_refs": [ {"chunk_id","filename","page_start","page_end"} ],
  "status": "open | graded" }
```

`expected_answer` and `rubric` are **never** included before grading. After grading, the submission response includes `rubric_feedback`.

`POST /api/v1/assessments/{assessment_id}/submissions`

```json
{ "answer": "…", "idempotency_key": "uuid" }
```

`200 SubmissionResult`:

```json
{ "submission_id": "uuid", "verdict": "correct | partially_correct | incorrect", "score": 0.5,
  "feedback": "…", "criteria_met": ["…"],
  "mastery": { "concept_id": "…", "p_before": 0.34, "p_after": 0.58, "n_observations": 2,
               "state": "insufficient_evidence | learning | mastered" },
  "recommendation": { "type": "remediate | practice_more | advance", "target_concept_id": "…", "reason": "…" } }
```

- A repeat with the same key and the same answer → the identical stored result.
- The same key with a different answer → `409`.
- Grading failure → `502/503`, nothing stored. Retrying with the same key is allowed.

### 3.7 Practice — owner B

`GET /api/v1/practice/next?course_id=` → `{recommendation, assessment: AssessmentPublic | null}`. The next item comes from mastery, weak prerequisites and open misconceptions.

### 3.8 Profile — owner A (data from A memory and B mastery)

- `GET /api/v1/profile?course_id=` → `{misconceptions: MisconceptionStat[], mastery: MasteryEstimate[], unverified_count, recent_attempts[]}`
- `GET /api/v1/profile/misconceptions/{misconception_id}/observations` → append-only history: `[{observed_at, source_type, confidence, attempt_id|submission_id}]`

**Implemented (A-024)** in `app/api/v1/profile.py`, types in `app/contracts/profile.py`. Additive fields, all A-owned:
- each misconception carries `name` (from the reviewed taxonomy); stats whose ID is no longer in the taxonomy are not shown;
- `mastery_available: bool`. It is `false` while B's `app.knowledge.graph` / `app.learning.mastery` modules don't exist, and `mastery` is then `[]`. The UI must say "not available", not show a number. When B lands, mastery comes from `list_concepts` + `get_mastery` (§4.4, §4.7) via `app/intelligence/providers.py`; nothing in A changes;
- `recent_attempts` stays `[]` until A-015 adds `attempts.course_id`.

A course without a reviewed taxonomy, and a misconception ID not in one, return 404. A malformed `course_id` returns 422.

### 3.9 Traces — owner A

- `GET /api/v1/traces?limit=20` → `[{trace_id, workflow, status, started_at, duration_ms}]`
- `GET /api/v1/traces/{trace_id}` → `{trace_id, workflow, status, steps: [{seq, step, decision, duration_ms, data}]}`

`data` holds IDs, scores and decisions only: no raw prompts or student text.

### 3.10 Endpoint ownership summary

| Prefix | Owner |
|---|---|
| `/api/v1/me`, `/learn`, `/profile`, `/traces` | A |
| `/api/v1/documents`, `/retrieval`, `/courses`, `/concepts`, `/assessments`, `/practice` | B |
| v0 legacy routes | A |

## 4. Shared internal service interfaces

Python and Pydantic v2. Modules live in `backend/app/contracts/` (types) and the owning engine (functions). **Implemented (S-003):** every type below exists in `app/contracts/` (B's files transcribed verbatim by A; B owns them). A's stubs are in `app/stubs/llm.py` and `app/stubs/intelligence.py`, with signatures checked against this section by `tests/test_contracts.py`. `app/intelligence/policy.select` is the real implementation (A-020). Every function takes an explicit `db: Session` where it touches the DB and **never commits** unless the docstring says it owns the transaction. Callers own transactions.

### 4.1 Common (A primary)

```python
class LLMError(Exception):
    kind: Literal["unavailable", "rate_limited", "refusal", "truncated", "invalid_output"]

class ConceptRef(BaseModel):
    concept_id: str
    name: str

DiagnosisStatus = Literal["confirmed", "low_confidence", "unclassified", "no_error"]
```

### 4.2 LLM service — A (`app/llm/client.py`) — **implemented (A-011, D-026)**

```python
T = TypeVar("T", bound=BaseModel)

class PromptBlock(BaseModel):
    kind: Literal["instruction", "student_input", "course_material", "context"]
    label: str                     # e.g. "question", "chunk:<uuid>"
    text: str                      # untrusted kinds are wrapped in <student_input>/<course_material> tags, with closing tags escaped

def call_structured(*, task: str, system: str, blocks: list[PromptBlock],
                    output_model: type[T], max_tokens: int) -> T:
    """ANTHROPIC_MODEL; per-model params; output_config.format json_schema where supported;
    Pydantic validation; 1 repair retry on invalid output; raises LLMError. Logs model, stop_reason, usage."""
```

### 4.3 Retrieval and grounding — B (`app/knowledge/retrieval.py`, `grounding.py`)

```python
class RetrievedChunk(BaseModel):
    chunk_id: UUID; document_id: UUID; filename: str
    page_start: int; page_end: int; text: str; score: float   # cosine similarity

class RetrievalResult(BaseModel):
    chunks: list[RetrievedChunk]
    sufficient: bool
    reason: Literal["ok", "no_documents", "low_similarity", "too_few_chunks"]
    top_score: float | None

def retrieve(db, *, user_id: UUID, course_id: str, query: str, k: int = 6) -> RetrievalResult: ...

class Citation(BaseModel):
    chunk_id: UUID; quote: str | None = None

class CitationReport(BaseModel):
    status: Literal["grounded", "partially_grounded", "ungrounded"]
    valid: list[Citation]; invalid: list[Citation]

def validate_citations(citations: list[Citation], retrieval: RetrievalResult) -> CitationReport: ...
```

### 4.4 Knowledge graph — B (`app/knowledge/graph.py`)

```python
def list_concepts(db, course_id: str) -> list[ConceptRef]: ...
def prerequisites(db, concept_id: str, depth: int = 1) -> list[ConceptRef]: ...
def successors(db, concept_id: str) -> list[ConceptRef]: ...
def weak_prerequisites(db, *, user_id: UUID, concept_id: str,
                       threshold: float = 0.5) -> list[ConceptRef]:
    """Direct prerequisites with ≥1 mastery observation and p_mastery < threshold."""
def validate_acyclic(edges: list[tuple[str, str]]) -> None:  # raises GraphCycleError(cycle)
```

### 4.5 Taxonomy and diagnosis — A (`app/intelligence/taxonomy.py`, `diagnosis.py`)

```python
class MisconceptionRef(BaseModel):
    misconception_id: str; concept_id: str; name: str; description: str

def candidates(db, *, course_id: str, concept_ids: list[str]) -> list[MisconceptionRef]: ...
def validate(db, *, concept_id: str, misconception_id: str | None) -> bool: ...

class DiagnosisResult(BaseModel):
    status: DiagnosisStatus
    concept_id: str | None; misconception_id: str | None
    confidence: float; rationale: str; evidence_chunk_ids: list[UUID]

def diagnose(db, *, course_id: str, question: str, student_answer: str | None,
             retrieval: RetrievalResult) -> DiagnosisResult:  # raises LLMError
```

### 4.6 Learner memory — A (`app/intelligence/memory.py`)

```python
class MisconceptionStat(BaseModel):
    misconception_id: str; concept_id: str; count: int
    first_seen: datetime; last_seen: datetime

def record_observation(db, *, user_id: UUID, course_id: str, source_type: Literal["attempt", "assessment"],
                       source_id: UUID, diagnosis: DiagnosisResult) -> Literal["confirmed", "unverified", "skipped", "duplicate"]:
    """confirmed → observation + stats update; low_confidence/unclassified → unverified table;
    no_error → skipped. Idempotent on (source_type, source_id, misconception_id). Caller commits."""

def learner_misconceptions(db, *, user_id: UUID, course_id: str) -> list[MisconceptionStat]: ...
```

### 4.7 Mastery (BKT) — B (`app/learning/mastery.py`)

```python
class MasteryEstimate(BaseModel):
    concept_id: str; p_mastery: float; n_observations: int   # valid graded observations
    distinct_items: int
    state: Literal["insufficient_evidence", "learning", "mastered"]
    # insufficient_evidence: n_observations < 3
    # mastered: p_mastery >= 0.85 and n_observations >= 3 and distinct_items >= 2
    # BKT params are uncalibrated prototype assumptions (BLUEPRINT §8.8)

def get_mastery(db, *, user_id: UUID, concept_ids: list[str]) -> dict[str, MasteryEstimate]:
    """Unseen concepts return the prior (p=P(L0), n=0)."""

def apply_evidence(db, *, user_id: UUID, concept_id: str, assessment_id: UUID,
                   submission_id: UUID, correct: bool, kind: str) -> tuple[MasteryEstimate, MasteryEstimate]:
    """Deterministic BKT. Idempotent on submission_id. Returns (before, after). Caller commits."""
```

### 4.8 Assessment and grading — B (`app/learning/assessment.py`, `grading.py`)

```python
def generate(db, *, user_id: UUID, course_id: str, concept_id: str,
             target_misconception_id: str | None, retrieval: RetrievalResult) -> AssessmentPublic:
    """Stores the private item (expected_answer, rubric, source_chunk_ids). Raises LLMError."""

def submit(db, *, user_id: UUID, assessment_id: UUID, answer: str, idempotency_key: UUID) -> SubmissionResult:
    """Owns its transaction: grade → submission + apply_evidence + record_observation → commit.
    Raises AssessmentNotFound (unknown or not owned → 404), IdempotencyConflict (key reused with a
    different answer, or the item is already graded → 409), LLMError (grading failed; nothing stored)."""

class AssessmentNotFound(LookupError): ...   # app/contracts/assessment.py (S-003, B; additive)
class IdempotencyConflict(ValueError): ...
```

B's stubs (S-003): `app/stubs/knowledge.py` (§4.3, §4.4) and `app/stubs/learning.py` (§4.7, §4.8). Same signatures (test-checked) and semantics: default retrieval is sufficient with three fixed chunks (`set_next_retrieval`/`insufficient()` drive the ungrounded branch); `validate_citations` has the real rules; the graph is a subset of `concepts.yaml`; BKT uses the real equations; `submit` is idempotent and raises the errors above; `fail_next_generate`/`fail_next_submit` raise `LLMError` without writing.

### 4.9 Policy and traces — A (`app/intelligence/policy.py`, `traces.py`)

```python
class PolicySignals(BaseModel):
    failure: bool; grounding_sufficient: bool; diagnosis: DiagnosisResult | None
    misconception_count: int; concept_mastery: MasteryEstimate | None
    weak_prerequisites: list[ConceptRef]; answer_correct: bool | None

class Intervention(BaseModel):
    type: Literal["explain_and_check", "targeted_contrast", "prerequisite_remediation", "advance",
                  "clarify", "general_feedback", "ungrounded", "error"]
    reason: str; target_concept_id: str | None

def select(signals: PolicySignals) -> Intervention:  # pure, deterministic, precedence per BLUEPRINT §7.1

class TraceRecorder:
    def __init__(self, db, *, user_id: UUID, workflow: Literal["learn", "submit", "ingest"]): ...
    def step(self, name: str, *, decision: str | None = None, data: dict | None = None) -> None: ...
    def finish(self, status: Literal["completed", "ungrounded", "clarify", "failed"]) -> UUID: ...
```
