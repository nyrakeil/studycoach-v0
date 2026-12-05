# Owner: A (registered into B's eval.runners registry after the merge; B's D-030)
"""
A's evaluation runners: diagnosis, misconception recurrence, intervention policy.

Signature (B's registry): runner(ds, items, cfg, ctx) -> {"records": [...], "metrics": {...}}
`cfg` needs .name/.retrieval/.memory/.taxonomy/.orchestration; `ctx` is B's RunContext
(db, user_id, k, call_llm) plus, optionally, `retrieve` (B's retrieve bound to the eval user).

Rules (BLUEPRINT §11, B's D-030):
- A failed call is recorded as a failure (failure_rate), never scored as right or wrong.
- Recurrence uses SIMULATED learners with ORACLE (gold) diagnoses: it measures memory +
  policy only, and every result is labelled `simulated: true`.
- Nothing is estimated for a config the system cannot run: such pairs raise
  NotApplicable and are not registered (the harness reports "not_available").

Datasets (owner A, BLUEPRINT §11; formats in eval/datasets/README.md after the merge):
  diagnosis:  {id, split, question, student_answer, labels: {A: label, B: label}, gold?: label}
              label = a taxonomy misconception ID, "none" (answer correct) or "other" (error outside the taxonomy)
  recurrence: {id, split, learner, steps: [{misconception_id, concept_id}]}
  policy:     {id, split, signals: {PolicySignals fields}, gold_intervention: InterventionType}
"""
from __future__ import annotations

import time
from typing import Any, Callable, Optional

from app.contracts.common import LLMError

A_REQUIRED: dict[str, tuple[str, ...]] = {
    "diagnosis": ("question", "student_answer", "labels"),
    "recurrence": ("learner", "steps"),
    "policy": ("signals", "gold_intervention"),
}
DIAGNOSIS_CONFIGS = ["C2", "A1", "A3", "A4"]   # A2 (no taxonomy) has no ID-level prediction: not registered
RECURRENCE_CONFIGS = ["C2", "A1", "A2", "A3", "A4"]
POLICY_CONFIGS = ["C2", "A1", "A2", "A3", "A4"]


class NotApplicable(RuntimeError):
    pass


# ---- small metric helpers (switch to eval.metrics.summary/cohens_kappa after the merge) ----

def _rate(flags: list[bool]) -> Optional[float]:
    return round(sum(flags) / len(flags), 4) if flags else None


def _summary(values: list[float]) -> dict:
    try:
        from eval import metrics  # B's module, present after the merge (bootstrap CI)
        return metrics.summary(values)
    except ImportError:
        return {"value": round(sum(values) / len(values), 4) if values else None, "ci95": None, "n": len(values)}


def _kappa(a: list, b: list) -> Optional[float]:
    if not a:
        return None
    try:
        from eval import metrics
        return round(metrics.cohens_kappa(a, b), 4)
    except ImportError:
        n = len(a)
        po = sum(x == y for x, y in zip(a, b)) / n
        cats = set(a) | set(b)
        pe = sum((a.count(c) / n) * (b.count(c) / n) for c in cats)
        return 1.0 if pe == 1 else round((po - pe) / (1 - pe), 4)


def gold_label(item: dict) -> Optional[str]:
    if item.get("gold"):
        return item["gold"]
    labels = set(item["labels"].values())
    return labels.pop() if len(labels) == 1 else None


def _timed(fn: Callable[[], Any]) -> tuple[Any, float, Optional[str]]:
    t0 = time.perf_counter()
    try:
        return fn(), time.perf_counter() - t0, None
    except LLMError as e:
        return None, time.perf_counter() - t0, f"llm_{e.kind}"
    except Exception as e:  # recorded, never hidden
        return None, time.perf_counter() - t0, type(e).__name__


# ---- diagnosis -------------------------------------------------------------------------

def _empty_retrieval():
    from app.contracts.retrieval import RetrievalResult
    return RetrievalResult(chunks=[], sufficient=False, reason="no_documents", top_score=None)


def predicted_label(d) -> str:
    if d.status == "confirmed":
        return d.misconception_id
    if d.status == "no_error":
        return "none"
    return "abstain"  # low_confidence / unclassified: not a claim


def run_diagnosis(ds, items: list[dict], cfg, ctx) -> dict:
    """Diagnosis accuracy and safety vs human gold. Memory/orchestration do not affect a single
    diagnosis, so C2, A1 and A3 give the same numbers (config-independent, like B's retrieval).
    A4 runs without retrieved evidence: under D-044 it can never confirm (reported, not hidden)."""
    from app.intelligence import diagnosis

    if not cfg.taxonomy:
        raise NotApplicable("diagnosis without a taxonomy has no ID-level prediction")
    retrieve = getattr(ctx, "retrieve", None)
    if cfg.retrieval and retrieve is None:
        raise NotApplicable("config needs retrieval: ctx.retrieve not provided")
    records, lat = [], []
    for it in items:
        def call():
            ret = retrieve(it["question"]) if cfg.retrieval else _empty_retrieval()
            return diagnosis.diagnose(ctx.db, course_id=ds.course_id, question=it["question"],
                                      student_answer=it["student_answer"], retrieval=ret)
        out, dt, err = _timed(call)
        g = gold_label(it)
        records.append({"id": it["id"], "gold": g, "pred": None if err else predicted_label(out),
                        "status": None if err else out.status, "confidence": None if err else out.confidence,
                        "error": err, "latency_s": round(dt, 4)})
        if err is None:
            lat.append(dt)
    ok = [r for r in records if r["error"] is None and r["gold"] is not None]
    confirmed = [r for r in ok if r["status"] == "confirmed"]
    in_tax = [r for r in ok if r["gold"] not in ("none", "other")]
    not_misc = [r for r in ok if r["gold"] in ("none", "other")]
    pairs = [(it["labels"].get("A"), it["labels"].get("B")) for it in items
             if it["labels"].get("A") and it["labels"].get("B")]
    return {"records": records, "metrics": {
        "accuracy": _summary([1.0 if r["pred"] == r["gold"] else 0.0 for r in ok]),
        "confirmed_precision": _summary([1.0 if r["pred"] == r["gold"] else 0.0 for r in confirmed]),
        "coverage_on_taxonomy_items": _rate([r["status"] == "confirmed" for r in in_tax]),
        "false_confirmation_rate": _rate([r["status"] == "confirmed" for r in not_misc]),
        "abstention_rate": _rate([r["pred"] == "abstain" for r in ok]),
        "human_human_kappa": {"kappa": _kappa([p[0] for p in pairs], [p[1] for p in pairs]), "n": len(pairs)},
        "needs_adjudication": sum(1 for r in records if r["gold"] is None),
        "latency_p50_s": sorted(lat)[len(lat) // 2] if lat else None,
        "failure_rate": _rate([r["error"] is not None for r in records]),
    }}


# ---- recurrence (simulated, oracle diagnoses) -------------------------------------------

def run_recurrence(ds, items: list[dict], cfg, ctx) -> dict:
    from app.contracts.diagnosis import DiagnosisResult
    from app.contracts.orchestration import PolicySignals
    from app.intelligence import policy

    records = []
    for it in items:
        counts: dict[str, int] = {}
        for i, step in enumerate(it["steps"]):
            mid = step["misconception_id"]
            seen_before = counts.get(mid, 0)
            counts[mid] = seen_before + 1
            occurrence = counts[mid]                      # ground truth
            remembered = occurrence if cfg.memory else 1  # what the system knows
            if cfg.orchestration:
                d = DiagnosisResult(status="confirmed", concept_id=step["concept_id"], misconception_id=mid,
                                    confidence=1.0, rationale="oracle", evidence_chunk_ids=[])
                itype = policy.select(PolicySignals(failure=False, grounding_sufficient=True, diagnosis=d,
                                                    misconception_count=remembered)).type
            else:
                itype = "explain_and_check"  # A3: always explain + assess
            records.append({"id": f'{it["id"]}#{i}', "learner": it["learner"], "misconception_id": mid,
                            "occurrence": occurrence, "remembered_count": remembered, "intervention": itype})
    repeats = [r for r in records if r["occurrence"] >= 2]
    firsts = [r for r in records if r["occurrence"] == 1]
    return {"simulated": True, "records": records, "metrics": {
        "recurrence_detected_rate": _rate([r["remembered_count"] >= 2 for r in repeats]),
        "targeted_on_repeat_rate": _rate([r["intervention"] == "targeted_contrast" for r in repeats]),
        "targeted_on_first_rate": _rate([r["intervention"] == "targeted_contrast" for r in firsts]),
        "n_steps": len(records), "n_repeats": len(repeats),
        "note": "simulated learners, oracle diagnoses: measures memory + policy only",
    }}


# ---- intervention policy ----------------------------------------------------------------

def run_policy(ds, items: list[dict], cfg, ctx) -> dict:
    from app.contracts.orchestration import PolicySignals
    from app.intelligence import policy

    records = []
    for it in items:
        pred, _, err = _timed(lambda: policy.select(PolicySignals(**it["signals"])).type
                              if cfg.orchestration else "explain_and_check")
        records.append({"id": it["id"], "gold": it["gold_intervention"], "pred": pred, "error": err})
    ok = [r for r in records if r["error"] is None]
    confusion: dict[str, dict[str, int]] = {}
    for r in ok:
        confusion.setdefault(r["gold"], {}).setdefault(r["pred"], 0)
        confusion[r["gold"]][r["pred"]] += 1
    return {"records": records, "metrics": {
        "accuracy": _summary([1.0 if r["pred"] == r["gold"] else 0.0 for r in ok]),
        "confusion_gold_by_pred": confusion,
        "failure_rate": _rate([r["error"] is not None for r in records]),
    }}


def register(register_runner: Callable[[str, list[str], Callable], None]) -> None:
    """Called once from eval/runners.py after the merge (INTEGRATION_PLAN §4)."""
    register_runner("diagnosis", DIAGNOSIS_CONFIGS, run_diagnosis)
    register_runner("recurrence", RECURRENCE_CONFIGS, run_recurrence)
    register_runner("policy", POLICY_CONFIGS, run_policy)
