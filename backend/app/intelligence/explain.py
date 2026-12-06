# Owner: A
"""
Grounded explanation with chunk-ID citations (A-023, D-012).

The model may cite only chunk IDs it was given. Citations are validated by B's
`validate_citations` (injected); invalid or unparsable citations are removed and
the grounding status is downgraded. Invalid citations are never shown as valid.
Raises LLMError on LLM failure.
"""
from __future__ import annotations

import uuid
from typing import Callable, Optional

from pydantic import BaseModel, Field

from app.contracts.diagnosis import DiagnosisResult
from app.contracts.llm import PromptBlock
from app.contracts.orchestration import CitationOut, ExplanationOut, Intervention
from app.contracts.retrieval import Citation, CitationReport, RetrievalResult
from app.intelligence import taxonomy
from app.llm import client as llm

TASK = "explanation"
MAX_TOKENS = 900

SYSTEM = (
    "You are the explanation component of an adaptive tutor for a university course. Write a clear, "
    "concise explanation for the student (at most about 200 words). Base every factual statement on the "
    "course material provided, and cite the chunks you used by their chunk IDs (the part after 'chunk:' "
    "in each label), with a short verbatim quote where possible. Do not cite anything else. If the "
    "material does not support a statement, leave the statement out."
)

GOALS = {
    "explain_and_check": "Explain the concept the question is about and correct the student's specific misunderstanding.",
    "targeted_contrast": "The student has made this same mistake before. Contrast the mistaken belief directly with the correct view, "
                         "explicitly saying why the mistaken belief is wrong.",
    "prerequisite_remediation": "The student is weak on a prerequisite concept. Explain that prerequisite first, then connect it to the question.",
    "general_feedback": "Give general feedback on the answer and explain the relevant concept correctly.",
}


class CitationLLM(BaseModel):
    chunk_id: str
    quote: Optional[str] = Field(default=None, max_length=400)


class ExplanationLLMOut(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    citations: list[CitationLLM] = []


def _blocks(*, question: str, student_answer: Optional[str], intervention: Intervention,
            diagnosis: Optional[DiagnosisResult], retrieval: RetrievalResult) -> list[PromptBlock]:
    goal = GOALS.get(intervention.type, GOALS["explain_and_check"])
    ctx = [f"Goal: {goal}"]
    if intervention.target_concept_id:
        ctx.append(f"Target concept: {intervention.target_concept_id}")
    if diagnosis and diagnosis.misconception_id:
        ref = next((m for m in taxonomy.candidates(None, course_id=diagnosis.misconception_id.split(".")[0],
                                                     concept_ids=[]) if m.misconception_id == diagnosis.misconception_id), None)
        if ref:
            ctx.append(f"Diagnosed misconception: {ref.name}: {ref.description}")
        correct = taxonomy.correct_view(diagnosis.misconception_id)
        if correct:
            ctx.append(f"Correct view (reviewed by the teaching team): {correct}")
    blocks = [PromptBlock(kind="context", label="teaching_plan", text="\n".join(ctx))]
    for c in retrieval.chunks:
        blocks.append(PromptBlock(kind="course_material", label=f"chunk:{c.chunk_id}",
                                  text=f"[{c.filename} p.{c.page_start}-{c.page_end}]\n{c.text}"))
    blocks.append(PromptBlock(kind="student_input", label="question", text=question))
    if student_answer:
        blocks.append(PromptBlock(kind="student_input", label="student_answer", text=student_answer))
    blocks.append(PromptBlock(kind="instruction", label="task", text="Write the explanation and return the JSON object."))
    return blocks


def explain(*, question: str, student_answer: Optional[str], intervention: Intervention,
            diagnosis: Optional[DiagnosisResult], retrieval: RetrievalResult,
            validate_citations: Callable[[list[Citation], RetrievalResult], CitationReport],
            ) -> tuple[ExplanationOut, str]:
    """Returns (explanation with only valid citations, grounding status)."""
    out = llm.call_structured(task=TASK, system=SYSTEM,
                              blocks=_blocks(question=question, student_answer=student_answer,
                                             intervention=intervention, diagnosis=diagnosis, retrieval=retrieval),
                              output_model=ExplanationLLMOut, max_tokens=MAX_TOKENS)
    parsed: list[Citation] = []
    unparsable = 0
    for c in out.citations:
        try:
            parsed.append(Citation(chunk_id=uuid.UUID(c.chunk_id.removeprefix("chunk:").strip()), quote=c.quote))
        except ValueError:
            unparsable += 1
    report = validate_citations(parsed, retrieval)
    status = report.status
    if not report.valid:
        status = "ungrounded"
    elif (report.invalid or unparsable) and status == "grounded":
        status = "partially_grounded"

    by_id = {c.chunk_id: c for c in retrieval.chunks}
    citations = [CitationOut(chunk_id=c.chunk_id, document_id=by_id[c.chunk_id].document_id,
                             filename=by_id[c.chunk_id].filename, page_start=by_id[c.chunk_id].page_start,
                             page_end=by_id[c.chunk_id].page_end, quote=c.quote)
                 for c in report.valid if c.chunk_id in by_id]
    return ExplanationOut(text=out.text, citations=citations), status
