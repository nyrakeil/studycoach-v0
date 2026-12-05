# Owner: B
"""
Assessment generation (B-021; API_CONTRACTS §4.8, BLUEPRINT §8.7).

generate() asks the LLM for ONE targeted item grounded in the retrieved chunks, validates
it (schema, MCQ consistency, cited chunks must be in the retrieval set), stores the private
item (expected_answer, rubric, source_chunk_ids) and returns only AssessmentPublic.
Never commits (caller owns the transaction). No assessment from ungrounded retrieval (MVP).
"""
from __future__ import annotations

import logging
from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.contracts.assessment import AssessmentNotFound, AssessmentPublic, SourceRef
from app.contracts.common import LLMError, is_child_id
from app.contracts.llm import PromptBlock
from app.contracts.retrieval import RetrievalResult
from app.db.models_knowledge import Concept, Document, DocumentChunk
from app.db.models_learning import Assessment
from app.learning import ports

logger = logging.getLogger(__name__)

MAX_TOKENS = 900
SYSTEM = (
    "You write one assessment item for a university course. It must test the given concept and, if a "
    "misconception is given, be answerable correctly only by someone who does NOT hold it. Use only facts "
    "stated in the course material blocks. Cite the chunk IDs (from the block labels) you used. "
    "short_answer: a question answerable in 1-3 sentences. mcq: exactly 4 distinct options, one correct, "
    "expected_answer equal to the correct option text. The rubric lists 1-4 concrete criteria a grader can check."
)


class UngroundedAssessment(ValueError):
    """Retrieval was insufficient: no assessment is generated from ungrounded content (BLUEPRINT §7.1)."""


class GeneratedItem(BaseModel):
    kind: Literal["short_answer", "mcq"]
    question: str = Field(min_length=10, max_length=1500)
    options: Optional[list[str]] = None
    expected_answer: str = Field(min_length=1, max_length=1500)
    rubric: list[str] = Field(min_length=1, max_length=4)
    source_chunk_ids: list[UUID] = Field(min_length=1, max_length=6)

    @field_validator("rubric")
    @classmethod
    def _rubric_non_empty(cls, v: list[str]) -> list[str]:
        v = [c.strip() for c in v if c and c.strip()]
        if not v:
            raise ValueError("rubric needs at least one criterion")
        return v

    @model_validator(mode="after")
    def _mcq_consistent(self) -> "GeneratedItem":
        if self.kind == "mcq":
            opts = [o.strip() for o in (self.options or [])]
            if len(opts) != 4 or len(set(opts)) != 4 or any(not o for o in opts):
                raise ValueError("mcq needs exactly 4 distinct non-empty options")
            if self.expected_answer.strip() not in opts:
                raise ValueError("mcq expected_answer must be one of the options")
            self.options = opts
        else:
            self.options = None
        return self


def to_public(a: Assessment, refs: list[SourceRef]) -> AssessmentPublic:
    """The ONLY way an Assessment row becomes a response: expected_answer and rubric are dropped."""
    return AssessmentPublic(assessment_id=a.id, concept_id=a.concept_id,
                            target_misconception_id=a.target_misconception_id, kind=a.kind, question=a.question,
                            options=list(a.options) if a.options else None, source_refs=refs, status=a.status)


def source_refs(db: Session, chunk_ids: list[UUID], user_id: UUID) -> list[SourceRef]:
    if not chunk_ids:
        return []
    rows = db.execute(select(DocumentChunk.id, Document.filename, DocumentChunk.page_start, DocumentChunk.page_end)
                      .join(Document, Document.id == DocumentChunk.document_id)
                      .where(DocumentChunk.id.in_(chunk_ids), DocumentChunk.user_id == user_id)).all()
    by_id = {r[0]: SourceRef(chunk_id=r[0], filename=r[1], page_start=r[2], page_end=r[3]) for r in rows}
    return [by_id[c] for c in chunk_ids if c in by_id]  # deleted sources simply drop out


def _misconception_text(course_id: str, misconception_id: str) -> Optional[str]:
    """Description from A's reviewed taxonomy (YAML is the source of truth until A-016 lands)."""
    try:
        from app.intelligence.taxonomy import load_misconceptions

        for m in load_misconceptions(course_id):
            if m.misconception_id == misconception_id:
                return f"{m.name}: {m.description}"
    except (ImportError, OSError, ValueError):
        return None
    return None


def generate(db: Session, *, user_id: UUID, course_id: str, concept_id: str,
             target_misconception_id: Optional[str], retrieval: RetrievalResult) -> AssessmentPublic:
    """Stores the private item (expected_answer, rubric, source_chunk_ids). Raises LLMError,
    UngroundedAssessment (insufficient retrieval) or ValueError (concept/misconception not in course)."""
    if not retrieval.sufficient or not retrieval.chunks:
        raise UngroundedAssessment("retrieval insufficient: no assessment from ungrounded content")
    concept = db.get(Concept, concept_id)
    if concept is None or concept.course_id != course_id or concept.status != "active":
        raise ValueError(f"concept {concept_id!r} is not an active concept of course {course_id!r}")
    mis_text = None
    if target_misconception_id is not None:
        if not is_child_id(target_misconception_id, concept_id):
            raise ValueError("target_misconception_id must belong to concept_id")
        mis_text = _misconception_text(course_id, target_misconception_id)
        if mis_text is None:
            raise ValueError(f"unknown misconception {target_misconception_id!r}")

    blocks = [PromptBlock(kind="instruction", label="concept",
                          text=f"{concept.id} - {concept.name}: {concept.description or ''}")]
    if mis_text:
        blocks.append(PromptBlock(kind="instruction", label="target_misconception", text=mis_text))
    blocks += [PromptBlock(kind="course_material", label=f"chunk:{c.chunk_id}",
                           text=f"({c.filename}, pages {c.page_start}-{c.page_end})\n{c.text}")
               for c in retrieval.chunks]
    item = ports.call_structured(task="assessment_generate", system=SYSTEM, blocks=blocks,
                                 output_model=GeneratedItem, max_tokens=MAX_TOKENS)

    allowed = [c.chunk_id for c in retrieval.chunks]
    cited = [c for c in dict.fromkeys(item.source_chunk_ids) if c in set(allowed)]
    if not cited:  # the item must be grounded in what we retrieved; never invent a source
        raise LLMError("invalid_output", "assessment cites no retrieved chunk")
    row = Assessment(user_id=user_id, course_id=course_id, concept_id=concept_id,
                     target_misconception_id=target_misconception_id, kind=item.kind,
                     question=item.question.strip(), options=item.options,
                     expected_answer=item.expected_answer.strip(), rubric=item.rubric,
                     source_chunk_ids=cited, status="open")
    db.add(row)
    db.flush()
    by_id = {c.chunk_id: c for c in retrieval.chunks}
    refs = [SourceRef(chunk_id=c, filename=by_id[c].filename, page_start=by_id[c].page_start,
                      page_end=by_id[c].page_end) for c in cited]
    return to_public(row, refs)


def get_public(db: Session, *, user_id: UUID, assessment_id: UUID) -> AssessmentPublic:
    a = db.scalar(select(Assessment).where(Assessment.id == assessment_id, Assessment.user_id == user_id))
    if a is None:
        raise AssessmentNotFound(str(assessment_id))
    return to_public(a, source_refs(db, list(a.source_chunk_ids or []), user_id))


def open_assessment(db: Session, *, user_id: UUID, course_id: str) -> Optional[Assessment]:
    """Most recent ungraded item of the course (practice/next resumes it instead of generating)."""
    return db.scalar(select(Assessment).where(Assessment.user_id == user_id, Assessment.course_id == course_id,
                                              Assessment.status == "open")
                     .order_by(Assessment.created_at.desc()).limit(1))
