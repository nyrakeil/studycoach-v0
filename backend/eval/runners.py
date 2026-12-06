# Owner: B (P), A (S)
"""
Per-dataset runners (BLUEPRINT §11). A runner takes (dataset items, config, context) and returns
per-item records plus aggregate metrics. Runners never invent outcomes: a failed call is recorded
as a failure (and counted in the failure rate), never as a correct or incorrect answer.

B's runners: retrieval (configs with retrieval), grading (LLM grader vs human gold; config
independent), qa for C0 and C1. A registers diagnosis / recurrence / policy and the orchestrated
configs (C2, A1-A4) with register_runner(); unregistered pairs are reported "not_available".
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Callable, Optional
from uuid import UUID

from pydantic import BaseModel, Field

from app.contracts.common import LLMError
from app.contracts.llm import PromptBlock
from eval import metrics
from eval.configs import EvalConfig
from eval.datasets import Dataset, gold_label


@dataclass
class RunContext:
    db: Any = None                       # SQLAlchemy session (retrieval, qa C1)
    user_id: Optional[UUID] = None       # eval account that owns the ingested course PDFs
    k: int = 5
    call_llm: Optional[Callable[..., Any]] = None   # learning.ports.call_structured or a fake
    notes: list[str] = field(default_factory=list)


Runner = Callable[[Dataset, list[dict], EvalConfig, RunContext], dict]
_REGISTRY: dict[tuple[str, str], Runner] = {}


def register_runner(dataset: str, configs: list[str], fn: Runner) -> None:
    for c in configs:
        _REGISTRY[(dataset, c)] = fn


def get_runner(dataset: str, config: str) -> Optional[Runner]:
    return _REGISTRY.get((dataset, config))


def _timed(fn: Callable[[], Any]) -> tuple[Any, float, Optional[str]]:
    t0 = time.perf_counter()
    try:
        out = fn()
        return out, time.perf_counter() - t0, None
    except LLMError as e:
        return None, time.perf_counter() - t0, f"llm_{e.kind}"
    except Exception as e:  # recorded, never hidden
        return None, time.perf_counter() - t0, type(e).__name__


def _latency(lat: list[float]) -> dict:
    return {"p50_s": round(metrics.percentile(lat, 50), 4) if lat else None,
            "p95_s": round(metrics.percentile(lat, 95), 4) if lat else None, "n": len(lat)}


# ---- retrieval -------------------------------------------------------------------------

def _doc_map(ds: Dataset, ctx: RunContext) -> dict[str, set[UUID]]:
    from sqlalchemy import select

    from app.db.models_knowledge import Document

    out: dict[str, set[UUID]] = {}
    for d in ds.documents:
        ids = ctx.db.scalars(select(Document.id).where(Document.user_id == ctx.user_id,
                                                       Document.sha256 == d.get("sha256"),
                                                       Document.status == "ready")).all()
        out[d["doc_key"]] = set(ids)
    return out


def first_hit_rank(chunks: list, gold: list[dict], doc_ids: dict[str, set[UUID]]) -> Optional[int]:
    for rank, c in enumerate(chunks, start=1):
        for g in gold:
            if c.document_id in doc_ids.get(g["doc_key"], set()) and any(
                    c.page_start <= p <= c.page_end for p in g["pages"]):
                return rank
    return None


def run_retrieval(ds: Dataset, items: list[dict], cfg: EvalConfig, ctx: RunContext) -> dict:
    from app.knowledge.retrieval import retrieve

    doc_ids = _doc_map(ds, ctx)
    missing = [k for k, v in doc_ids.items() if not v]
    if missing:
        raise RuntimeError(f"documents not ingested (ready) for the eval user: {missing}")
    records, ranks, lat = [], [], []
    for it in items:
        res, dt, err = _timed(lambda: retrieve(ctx.db, user_id=ctx.user_id, course_id=ds.course_id,
                                               query=it["question"], k=ctx.k))
        rank = None if err else first_hit_rank(res.chunks, it["gold"], doc_ids)
        if not err:
            ranks.append(rank)
            lat.append(dt)
        records.append({"id": it["id"], "rank": rank, "error": err, "latency_s": round(dt, 4),
                        "top_score": None if err else res.top_score, "sufficient": None if err else res.sufficient})
    per_item = {k: [1.0 if r is not None and r <= k else 0.0 for r in ranks] for k in (1, 3, 5)}
    rr = [1.0 / r if r else 0.0 for r in ranks]
    return {"records": records,
            "metrics": {**{f"hit@{k}": metrics.summary(v) for k, v in per_item.items()},
                        "mrr": metrics.summary(rr), "latency": _latency(lat),
                        "failure_rate": metrics.rate([r["error"] is not None for r in records])}}


# ---- grading ---------------------------------------------------------------------------

def run_grading(ds: Dataset, items: list[dict], cfg: EvalConfig, ctx: RunContext) -> dict:
    """LLM grader vs adjudicated human gold; human-human kappa reported separately (S-043)."""
    from app.db.models_learning import Assessment
    from app.learning import grading

    records, gold, pred, lat = [], [], [], []
    for it in items:
        g = gold_label(it)
        a = Assessment(question=it["question"], expected_answer=it["expected_answer"], rubric=it["rubric"],
                       kind=it.get("kind", "short_answer"), options=it.get("options"),
                       target_misconception_id=it.get("target_misconception_id"))
        out, dt, err = _timed(lambda: grading._grade(a, it["answer"], call=ctx.call_llm))
        rec = {"id": it["id"], "gold": g, "pred": None if err else out.verdict, "error": err,
               "latency_s": round(dt, 4)}
        records.append(rec)
        if err is None:
            lat.append(dt)
            if g is not None:
                gold.append(g)
                pred.append(out.verdict)
    pairs = [(it["labels"].get("A"), it["labels"].get("B")) for it in items
             if it["labels"].get("A") and it["labels"].get("B")]
    hh = {"kappa": round(metrics.cohens_kappa([p[0] for p in pairs], [p[1] for p in pairs]), 4) if pairs else None,
          "n": len(pairs)}
    agree = [1.0 if g == p else 0.0 for g, p in zip(gold, pred)]
    return {"records": records,
            "metrics": {"human_human": hh,
                        "llm_vs_gold_accuracy": metrics.summary(agree),
                        "llm_vs_gold_kappa": round(metrics.cohens_kappa(gold, pred), 4) if gold else None,
                        "confusion_gold_by_pred": metrics.confusion(gold, pred),
                        "needs_adjudication": sum(1 for r in records if r["gold"] is None),
                        # who the gold labels come from ("draft-ai" = Claude-drafted, not human labels)
                        "gold_annotators": sorted({w for it in items for w in it["labels"]}),
                        "latency": _latency(lat),
                        "failure_rate": metrics.rate([r["error"] is not None for r in records])}}


# ---- grounded QA (C0, C1) --------------------------------------------------------------

class QAOut(BaseModel):
    abstain: bool
    answer: str = Field(default="", max_length=4000)
    citations: list[dict] = Field(default_factory=list, max_length=8)


class JudgeOut(BaseModel):
    correct: bool


QA_SYSTEM_C0 = ("Answer the student's question about an introductory LLM course in 2-5 sentences. If the question "
                "is outside that course, set abstain=true and leave answer empty.")
QA_SYSTEM_C1 = ("Answer the student's question in 2-5 sentences using ONLY the course material blocks. Cite the "
                "chunk IDs (from the block labels) with a short verbatim quote each. If the material does not "
                "answer the question, set abstain=true and leave answer empty.")
JUDGE_SYSTEM = ("Decide whether the candidate answer is correct with respect to the reference answer: it must state "
                "the reference's key point and contain no contradicting claim. Extra correct detail is fine.")


def _judge(ctx: RunContext, question: str, reference: str, answer: str) -> bool:
    out = ctx.call_llm(task="eval_qa_judge", system=JUDGE_SYSTEM, blocks=[
        PromptBlock(kind="instruction", label="question", text=question),
        PromptBlock(kind="instruction", label="reference_answer", text=reference),
        PromptBlock(kind="student_input", label="candidate_answer", text=answer)], output_model=JudgeOut,
        max_tokens=100)
    return out.correct


def run_qa_baseline(ds: Dataset, items: list[dict], cfg: EvalConfig, ctx: RunContext) -> dict:
    from app.contracts.retrieval import Citation
    from app.knowledge.grounding import validate_citations
    from app.knowledge.retrieval import retrieve

    records, lat = [], []
    for it in items:
        def one():
            ret = None
            blocks = [PromptBlock(kind="student_input", label="question", text=it["question"])]
            if cfg.retrieval:
                ret = retrieve(ctx.db, user_id=ctx.user_id, course_id=ds.course_id, query=it["question"], k=ctx.k)
                if not ret.sufficient:  # deterministic abstention: no LLM call
                    return QAOut(abstain=True), ret
                blocks += [PromptBlock(kind="course_material", label=f"chunk:{c.chunk_id}", text=c.text)
                           for c in ret.chunks]
            out = ctx.call_llm(task="eval_qa", system=QA_SYSTEM_C1 if cfg.retrieval else QA_SYSTEM_C0,
                               blocks=blocks, output_model=QAOut, max_tokens=600)
            return out, ret

        res, dt, err = _timed(one)
        rec: dict[str, Any] = {"id": it["id"], "in_scope": it["in_scope"], "error": err, "latency_s": round(dt, 4)}
        if err is None:
            lat.append(dt)
            out, ret = res
            rec["abstained"] = out.abstain
            if ret is not None:
                rec["retrieval"] = {"sufficient": ret.sufficient, "reason": ret.reason, "top_score": ret.top_score}
            rec["abstention_correct"] = out.abstain != it["in_scope"]
            if cfg.retrieval and not out.abstain and ret is not None:
                cits = []
                for c in out.citations:
                    try:
                        cits.append(Citation.model_validate({"chunk_id": c.get("chunk_id"), "quote": c.get("quote")}))
                    except Exception:
                        rec.setdefault("malformed_citations", 0)
                        rec["malformed_citations"] += 1
                rep = validate_citations(cits, ret)
                rec["citation_status"] = rep.status
            if it["in_scope"] and not out.abstain:
                verdict, _, jerr = _timed(lambda: _judge(ctx, it["question"], it["reference_answer"], out.answer))
                rec["correct"] = verdict if jerr is None else None
                rec["judge_error"] = jerr
        records.append(rec)

    ok = [r for r in records if r["error"] is None]
    in_scope = [r for r in ok if r["in_scope"]]
    out_scope = [r for r in ok if not r["in_scope"]]
    judged = [1.0 if r.get("correct") else 0.0 for r in in_scope if r.get("correct") is not None or r.get("abstained")]
    cited = [r for r in ok if "citation_status" in r]
    return {"records": records,
            "metrics": {"answer_correctness_llm_judged": metrics.summary(judged),
                        "correct_abstention_out_of_scope": metrics.summary(
                            [1.0 if r["abstained"] else 0.0 for r in out_scope]),
                        "false_abstention_in_scope": metrics.summary(
                            [1.0 if r["abstained"] else 0.0 for r in in_scope]),
                        "citation_valid": metrics.summary(
                            [1.0 if r["citation_status"] == "grounded" else 0.0 for r in cited]) if cfg.retrieval
                        else None,
                        "latency": _latency(lat),
                        "failure_rate": metrics.rate([r["error"] is not None for r in records])}}


register_runner("retrieval", ["C1", "C2", "A1", "A2", "A3"], run_retrieval)
register_runner("grading", ["C2"], run_grading)
register_runner("qa", ["C0", "C1"], run_qa_baseline)


# ---- A section (secondary owner; INTEGRATION_PLAN §6.2) ------------------------------------------
# A's runners: diagnosis (C2, A1, A3, A4; A2 not comparable), recurrence and policy (all configs).
from eval import runners_a as _runners_a  # noqa: E402

_runners_a.register(register_runner)
# ---- end A section --------------------------------------------------------------------------------
