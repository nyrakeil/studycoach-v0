# Owner: A
"""
Diagnosis v1 (A-016, API_CONTRACTS §4.5).

The LLM proposes; deterministic code decides:
  - IDs must come from the course's reviewed taxonomy. Unknown, foreign or
    mismatched IDs are never accepted: the result becomes `unclassified`.
  - confirmed requires a valid ID AND confidence >= CONFIRM_THRESHOLD.
  - The model's confidence is self-reported and uncalibrated; the threshold is a
    provisional prototype value, evaluated in S-041.
  - evidence_chunk_ids are kept only if they were actually retrieved.
Raises LLMError on any LLM failure; the caller must then record NOTHING (D-011).
"""
from __future__ import annotations

from typing import Any, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field

from app.contracts.common import MAX_ANSWER_CHARS, MAX_QUESTION_CHARS
from app.contracts.diagnosis import DiagnosisResult, MisconceptionRef
from app.contracts.llm import PromptBlock
from app.contracts.retrieval import RetrievalResult
from app.intelligence import taxonomy
from app.llm import client as llm

CONFIRM_THRESHOLD = 0.7
MAX_TOKENS = 700
TASK = "diagnosis"

SYSTEM = (
    "You are the diagnosis component of an adaptive tutor for a university course. "
    "Given a question, a student's answer, excerpts of the course material and a list of known "
    "misconceptions, decide whether the answer is correct and, if not, which listed misconception "
    "(if any) best explains the error. Use only misconception IDs from the list. If the error matches "
    "none of them, use verdict \"other_error\". If you cannot tell, use verdict \"unclear\". "
    "Give a calibrated confidence between 0 and 1 and a short rationale addressed to the teacher. "
    "Cite only chunk IDs that appear in the course material labels."
)


class DiagnosisLLMOut(BaseModel):
    """What the model returns. Never persisted directly."""

    verdict: Literal["correct", "misconception", "other_error", "unclear"]
    concept_id: Optional[str] = None
    misconception_id: Optional[str] = None
    confidence: float = Field(ge=0.0, le=1.0)
    rationale: str = Field(max_length=1200)
    evidence_chunk_ids: list[str] = []


def _candidate_block(cands: list[MisconceptionRef]) -> str:
    lines = ["Known misconceptions (id | concept | name: description):"]
    lines += [f"- {m.misconception_id} | {m.concept_id} | {m.name}: {m.description}" for m in cands]
    return "\n".join(lines)


def build_blocks(*, question: str, student_answer: str, retrieval: RetrievalResult,
                 cands: list[MisconceptionRef]) -> list[PromptBlock]:
    blocks = [PromptBlock(kind="context", label="misconceptions", text=_candidate_block(cands))]
    for c in retrieval.chunks:
        blocks.append(PromptBlock(kind="course_material", label=f"chunk:{c.chunk_id}",
                                  text=f"[{c.filename} p.{c.page_start}-{c.page_end}]\n{c.text}"))
    blocks.append(PromptBlock(kind="student_input", label="question", text=question[:MAX_QUESTION_CHARS]))
    blocks.append(PromptBlock(kind="student_input", label="student_answer", text=student_answer[:MAX_ANSWER_CHARS]))
    blocks.append(PromptBlock(kind="instruction", label="task",
                              text="Diagnose the student_answer to the question. Return the JSON object."))
    return blocks


def _evidence(ids: list[str], retrieval: RetrievalResult) -> list[UUID]:
    allowed = {str(c.chunk_id): c.chunk_id for c in retrieval.chunks}
    out: list[UUID] = []
    for raw in ids:
        key = raw.removeprefix("chunk:").strip().lower()
        if key in allowed and allowed[key] not in out:
            out.append(allowed[key])
    return out


def decide(out: DiagnosisLLMOut, *, course_id: str, cands: list[MisconceptionRef],
           retrieval: RetrievalResult) -> DiagnosisResult:
    """Deterministic mapping from the model's proposal to a validated DiagnosisResult."""
    evidence = _evidence(out.evidence_chunk_ids, retrieval)
    by_id = {m.misconception_id: m for m in cands}
    known_concepts = {m.concept_id for m in cands}
    concept = out.concept_id if out.concept_id in known_concepts else None

    if out.verdict == "correct":
        return DiagnosisResult(status="no_error", concept_id=concept, confidence=out.confidence,
                               rationale=out.rationale, evidence_chunk_ids=evidence)
    if out.verdict == "unclear":
        return DiagnosisResult(status="low_confidence", concept_id=concept, confidence=out.confidence,
                               rationale=out.rationale, evidence_chunk_ids=evidence)

    ref = by_id.get(out.misconception_id or "")
    valid = (out.verdict == "misconception" and ref is not None
             and ref.misconception_id.startswith(course_id + ".")
             and (out.concept_id in (None, ref.concept_id)))
    if not valid:
        # other_error, or an ID the taxonomy doesn't contain / that doesn't match its concept.
        return DiagnosisResult(status="unclassified", concept_id=concept, confidence=out.confidence,
                               rationale=out.rationale, evidence_chunk_ids=evidence)
    # A confirmed misconception needs evidence: at least one cited chunk that was actually
    # retrieved (review L3, D-044). Without it the proposal is kept as low_confidence (unverified).
    confident = out.confidence >= CONFIRM_THRESHOLD and bool(evidence)
    status: Any = "confirmed" if confident else "low_confidence"
    return DiagnosisResult(status=status, concept_id=ref.concept_id, misconception_id=ref.misconception_id,
                           confidence=out.confidence, rationale=out.rationale, evidence_chunk_ids=evidence)


def diagnose(db: Any, *, course_id: str, question: str, student_answer: Optional[str],
             retrieval: RetrievalResult) -> DiagnosisResult:
    """§4.5. No answer → no_error without an LLM call. Raises LLMError on LLM failure."""
    if not student_answer or not student_answer.strip():
        return DiagnosisResult(status="no_error", confidence=1.0, rationale="No answer to diagnose.",
                               evidence_chunk_ids=[])
    cands = taxonomy.candidates(db, course_id=course_id, concept_ids=[])
    out = llm.call_structured(task=TASK, system=SYSTEM,
                              blocks=build_blocks(question=question, student_answer=student_answer,
                                                  retrieval=retrieval, cands=cands),
                              output_model=DiagnosisLLMOut, max_tokens=MAX_TOKENS)
    return decide(out, course_id=course_id, cands=cands, retrieval=retrieval)
