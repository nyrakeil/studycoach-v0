# Owner: A
"""
Stand-ins for A's engine interfaces (API_CONTRACTS §4.5, §4.6, §4.9):
taxonomy.candidates/validate, diagnosis.diagnose, memory.record_observation/
learner_misconceptions, TraceRecorder.

Behaviour follows the agreed semantics (outcomes, idempotency, no writes for
failures) so B's submission flow can be tested against them. State is
in-memory and per process; call reset() between tests.
"""
from __future__ import annotations

import time
import uuid
from datetime import datetime, timezone
from typing import Any, Literal, Optional
from uuid import UUID

from app.contracts.common import is_child_id
from app.contracts.diagnosis import DiagnosisResult, MisconceptionRef
from app.contracts.memory import MisconceptionStat, ObservationOutcome, SourceType
from app.contracts.retrieval import RetrievalResult
from app.contracts.trace import TraceDetail, TraceStatus, TraceStep, Workflow

# Fixed sample taxonomy (the real one is loaded from backend/data/taxonomy/<course>/).
SAMPLE_MISCONCEPTIONS: list[MisconceptionRef] = [
    MisconceptionRef(
        misconception_id="llm.sdpa.scaling_for_efficiency",
        concept_id="llm.sdpa",
        name="Scaling by sqrt(d_k) is for speed",
        description="Believes the 1/sqrt(d_k) factor exists to make attention cheaper, "
                    "not to keep dot-product variance (and softmax saturation) under control.",
    ),
    MisconceptionRef(
        misconception_id="llm.sampling_temperature.increases_accuracy",
        concept_id="llm.sampling_temperature",
        name="Higher temperature is more accurate",
        description="Believes raising temperature makes outputs more correct rather than more random.",
    ),
]

# ---- taxonomy (§4.5) ---------------------------------------------------------

def candidates(db: Any, *, course_id: str, concept_ids: list[str]) -> list[MisconceptionRef]:
    return [m for m in SAMPLE_MISCONCEPTIONS
            if m.misconception_id.startswith(course_id + ".") and (not concept_ids or m.concept_id in concept_ids)]


def validate(db: Any, *, concept_id: str, misconception_id: Optional[str]) -> bool:
    if misconception_id is None:
        return any(m.concept_id == concept_id for m in SAMPLE_MISCONCEPTIONS)
    return any(m.misconception_id == misconception_id and m.concept_id == concept_id
               for m in SAMPLE_MISCONCEPTIONS) and is_child_id(misconception_id, concept_id)


# ---- diagnosis (§4.5) --------------------------------------------------------

_next_diagnosis: Optional[DiagnosisResult] = None


def set_next_diagnosis(result: Optional[DiagnosisResult]) -> None:
    """Override what diagnose() returns next (default: a confirmed SDPA misconception)."""
    global _next_diagnosis
    _next_diagnosis = result


def diagnose(db: Any, *, course_id: str, question: str, student_answer: Optional[str],
             retrieval: RetrievalResult) -> DiagnosisResult:
    if _next_diagnosis is not None:
        return _next_diagnosis
    if not student_answer:
        return DiagnosisResult(status="no_error", confidence=1.0, rationale="stub: no answer given",
                               evidence_chunk_ids=[])
    m = SAMPLE_MISCONCEPTIONS[0]
    return DiagnosisResult(
        status="confirmed", concept_id=m.concept_id, misconception_id=m.misconception_id,
        confidence=0.9, rationale="stub diagnosis",
        evidence_chunk_ids=[c.chunk_id for c in retrieval.chunks[:1]],
    )


# ---- memory (§4.6) -----------------------------------------------------------

_observations: dict[tuple[str, UUID, str], dict[str, Any]] = {}
_unverified: dict[tuple[str, UUID], dict[str, Any]] = {}


def record_observation(db: Any, *, user_id: UUID, course_id: str, source_type: SourceType,
                       source_id: UUID, diagnosis: DiagnosisResult) -> ObservationOutcome:
    """confirmed → observation; low_confidence/unclassified → unverified; no_error → skipped.
    Idempotent on (source_type, source_id, misconception_id)."""
    if diagnosis.status == "no_error":
        return "skipped"
    if diagnosis.status in ("low_confidence", "unclassified"):
        key_u = (source_type, source_id)
        if key_u in _unverified:
            return "duplicate"
        _unverified[key_u] = {"user_id": user_id, "course_id": course_id, "diagnosis": diagnosis}
        return "unverified"
    assert diagnosis.misconception_id is not None  # guaranteed by DiagnosisResult
    key = (source_type, source_id, diagnosis.misconception_id)
    if key in _observations:
        return "duplicate"
    _observations[key] = {"user_id": user_id, "course_id": course_id, "concept_id": diagnosis.concept_id,
                          "misconception_id": diagnosis.misconception_id,
                          "observed_at": datetime.now(timezone.utc)}
    return "confirmed"


def learner_misconceptions(db: Any, *, user_id: UUID, course_id: str) -> list[MisconceptionStat]:
    stats: dict[str, MisconceptionStat] = {}
    for obs in _observations.values():
        if obs["user_id"] != user_id or obs["course_id"] != course_id:
            continue
        mid = obs["misconception_id"]
        if mid in stats:
            s = stats[mid]
            s.count += 1
            s.first_seen = min(s.first_seen, obs["observed_at"])
            s.last_seen = max(s.last_seen, obs["observed_at"])
        else:
            stats[mid] = MisconceptionStat(misconception_id=mid, concept_id=obs["concept_id"], count=1,
                                           first_seen=obs["observed_at"], last_seen=obs["observed_at"])
    return sorted(stats.values(), key=lambda s: (-s.count, s.misconception_id))


# ---- traces (§4.9) -----------------------------------------------------------

traces: dict[UUID, TraceDetail] = {}


class TraceRecorder:
    def __init__(self, db: Any, *, user_id: UUID, workflow: Literal["learn", "submit", "ingest"]):
        self.user_id = user_id
        self.workflow: Workflow = workflow
        self.trace_id = uuid.uuid4()
        self.steps: list[TraceStep] = []
        self._last = time.perf_counter()

    def step(self, name: str, *, decision: Optional[str] = None, data: Optional[dict] = None) -> None:
        now = time.perf_counter()
        self.steps.append(TraceStep(seq=len(self.steps) + 1, step=name, decision=decision,
                                    duration_ms=int((now - self._last) * 1000), data=dict(data or {})))
        self._last = now

    def finish(self, status: Literal["completed", "ungrounded", "clarify", "failed"]) -> UUID:
        s: TraceStatus = status
        traces[self.trace_id] = TraceDetail(trace_id=self.trace_id, workflow=self.workflow,
                                            status=s, steps=list(self.steps))
        return self.trace_id


def reset() -> None:
    global _next_diagnosis
    _next_diagnosis = None
    _observations.clear()
    _unverified.clear()
    traces.clear()
