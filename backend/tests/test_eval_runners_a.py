# backend/tests/test_eval_runners_a.py
"""A's eval runners with fake configs/contexts; no LLM, no DB (the LLM stub stands in)."""
import uuid
from types import SimpleNamespace as NS

import pytest

from app.contracts.common import LLMError
from app.contracts.retrieval import RetrievalResult, RetrievedChunk
from app.intelligence import taxonomy
from app.llm import client
from app.stubs import llm as llm_stub
from eval import runners_a as ra

MIS = taxonomy.course_misconceptions("llm")[0]
CHUNK = uuid.uuid4()
RET = RetrievalResult(sufficient=True, reason="ok", top_score=0.8, chunks=[
    RetrievedChunk(chunk_id=CHUNK, document_id=uuid.uuid4(), filename="f.pdf", page_start=1, page_end=1,
                   score=0.8, text="t")])


def cfg(name, retrieval=True, memory=True, taxonomy=True, orchestration=True):
    return NS(name=name, retrieval=retrieval, memory=memory, taxonomy=taxonomy, orchestration=orchestration)


DS = NS(course_id="llm", kind="x")


@pytest.fixture
def stub_llm(monkeypatch):
    llm_stub.reset()
    monkeypatch.setattr(client, "call_structured", llm_stub.call_structured)
    yield
    llm_stub.reset()


def _diag_items():
    return [
        {"id": "d1", "split": "dev", "question": "q", "student_answer": "a",
         "labels": {"A": MIS.misconception_id, "B": MIS.misconception_id}},
        {"id": "d2", "split": "dev", "question": "q", "student_answer": "a", "labels": {"A": "none", "B": "none"}},
        {"id": "d3", "split": "dev", "question": "q", "student_answer": "a", "labels": {"A": "other", "B": "none"}},
    ]


def test_diagnosis_metrics_and_false_confirmation(stub_llm):
    llm_stub.register("diagnosis", {"verdict": "misconception", "concept_id": MIS.concept_id,
                                    "misconception_id": MIS.misconception_id, "confidence": 0.9,
                                    "rationale": "r", "evidence_chunk_ids": [str(CHUNK)]})
    ctx = NS(db=None, retrieve=lambda q: RET)
    out = ra.run_diagnosis(DS, _diag_items(), cfg("C2"), ctx)
    m = out["metrics"]
    assert m["decision_accuracy"]["value"] == 0.5 and m["confirmed_precision"]["value"] == 0.5
    assert m["raw_label_accuracy"]["value"] == 0.5 and m["unsupported_confirmation_rate"] == 0.0
    assert m["false_confirmation_rate"] == 1.0          # d2 gold "none" was confirmed: the safety metric
    assert m["needs_adjudication"] == 1 and m["failure_rate"] == 0.0


def test_diagnosis_failures_are_not_scored(stub_llm):
    llm_stub.fail("diagnosis", "unavailable")
    out = ra.run_diagnosis(DS, _diag_items(), cfg("C2"), NS(db=None, retrieve=lambda q: RET))
    assert out["metrics"]["failure_rate"] == 1.0 and out["metrics"]["raw_label_accuracy"]["n"] == 0
    assert all(r["pred"] is None and r["error"] == "llm_unavailable" for r in out["records"])


def test_a4_gate_metrics_are_structural_and_raw_accuracy_still_compares(stub_llm):
    llm_stub.register("diagnosis", {"verdict": "misconception", "concept_id": MIS.concept_id,
                                    "misconception_id": MIS.misconception_id, "confidence": 0.95,
                                    "rationale": "r", "evidence_chunk_ids": [str(CHUNK)]})
    out = ra.run_diagnosis(DS, _diag_items()[:1], cfg("A4", retrieval=False), NS(db=None))
    rec, m = out["records"][0], out["metrics"]
    assert rec["status"] == "low_confidence" and rec["raw"] == MIS.misconception_id  # gate, not ability
    assert m["raw_label_accuracy"]["value"] == 1.0
    for k in ra.GATE_DEPENDENT:
        assert m[k] == {"not_comparable": ra.A4_STRUCTURAL}


def test_raw_label_mapping():
    from app.contracts.diagnosis import DiagnosisResult as D
    assert ra.raw_label(D(status="unclassified", confidence=0.9, rationale="r")) == "other"
    assert ra.raw_label(D(status="low_confidence", confidence=0.3, rationale="r")) == "abstain"
    assert ra.raw_label(D(status="no_error", confidence=0.9, rationale="r")) == "none"


def test_diagnosis_not_applicable_without_taxonomy_or_retriever():
    with pytest.raises(ra.NotApplicable, match="not comparable"):
        ra.run_diagnosis(DS, [], cfg("A2", taxonomy=False), NS(db=None))
    with pytest.raises(ra.NotApplicable):
        ra.run_diagnosis(DS, [], cfg("C2"), NS(db=None))


REC = [{"id": "s1", "split": "dev", "learner": "sim-1", "steps": [
    {"misconception_id": MIS.misconception_id, "concept_id": MIS.concept_id},
    {"misconception_id": MIS.misconception_id, "concept_id": MIS.concept_id},
    {"misconception_id": MIS.misconception_id, "concept_id": MIS.concept_id}]}]


def test_recurrence_memory_vs_no_memory():
    with_mem = ra.run_recurrence(DS, REC, cfg("C2"), NS())
    no_mem = ra.run_recurrence(DS, REC, cfg("A1", memory=False), NS())
    no_orch = ra.run_recurrence(DS, REC, cfg("A3", orchestration=False), NS())
    assert with_mem["simulated"] is True and "NOT evidence of real student learning" in with_mem["evidence_type"]
    assert with_mem["metrics"]["note"] == ra.SIMULATION_LABEL
    assert with_mem["metrics"]["recurrence_detected_rate"] == 1.0
    assert with_mem["metrics"]["targeted_on_repeat_rate"] == 1.0
    assert with_mem["metrics"]["targeted_on_first_rate"] == 0.0
    assert no_mem["metrics"]["recurrence_detected_rate"] == 0.0
    assert no_mem["metrics"]["targeted_on_repeat_rate"] == 0.0
    assert no_orch["metrics"]["targeted_on_repeat_rate"] == 0.0


POL = [
    {"id": "p1", "split": "dev", "signals": {"failure": False, "grounding_sufficient": False},
     "gold_intervention": "ungrounded"},
    {"id": "p2", "split": "dev", "signals": {"failure": True, "grounding_sufficient": True},
     "gold_intervention": "error"},
]


def test_policy_accuracy_and_a3_baseline():
    full = ra.run_policy(DS, POL, cfg("C2"), NS())
    a3 = ra.run_policy(DS, POL, cfg("A3", orchestration=False), NS())
    assert full["metrics"]["accuracy"]["value"] == 1.0
    assert a3["metrics"]["accuracy"]["value"] == 0.0
    assert a3["metrics"]["confusion_gold_by_pred"]["ungrounded"] == {"explain_and_check": 1}


def test_register_uses_b_registry_shape():
    seen = []
    ra.register(lambda ds, configs, fn: seen.append((ds, tuple(configs), fn.__name__)))
    assert ("diagnosis", ("C2", "A1", "A3", "A4"), "run_diagnosis") in seen
    assert {s[0] for s in seen} == {"diagnosis", "recurrence", "policy"}


def test_a_runners_are_registered_in_b_registry():
    from eval import runners
    for c in ra.DIAGNOSIS_CONFIGS:
        assert runners.get_runner("diagnosis", c) is ra.run_diagnosis
    assert runners.get_runner("diagnosis", "A2") is None       # not comparable: reported not_available
    assert runners.get_runner("recurrence", "A1") is ra.run_recurrence
    assert runners.get_runner("policy", "C2") is ra.run_policy


def test_harness_refuses_diagnosis_without_live_and_db(tmp_path):
    """Diagnosis makes real LLM calls and reads the taxonomy: never run silently without --live / DB."""
    import yaml

    from eval import harness
    assert "diagnosis" in harness.NEEDS_LLM and "diagnosis" in harness.NEEDS_DB
    p = tmp_path / "diag.yaml"
    p.write_text(yaml.safe_dump({"kind": "diagnosis", "course_id": "llm", "items": _diag_items()}), encoding="utf-8")
    assert harness.main(["--dataset", str(p)]) == 2              # --user-id required


def test_retriever_falls_back_to_b_retrieve_for_the_eval_user(monkeypatch):
    from app.knowledge import retrieval
    seen = {}
    monkeypatch.setattr(retrieval, "retrieve", lambda db, **kw: seen.update(kw) or RET)
    user = uuid.uuid4()
    r = ra._retriever(NS(db=object(), user_id=user, k=3), "llm")
    assert r("q") is RET and seen == {"user_id": user, "course_id": "llm", "query": "q", "k": 3}
    assert ra._retriever(NS(db=None, user_id=user, k=3), "llm") is None


def test_no_kappa_claim_without_double_annotation(stub_llm):
    llm_stub.register("diagnosis", {"verdict": "no_error", "confidence": 0.9, "rationale": "r"})
    items = [{"id": "s1", "split": "dev", "question": "q", "student_answer": "a", "labels": {"A": "none"}}]
    m = ra.run_diagnosis(DS, items, cfg("C2"), NS(db=None, retrieve=lambda q: RET))["metrics"]
    assert m["human_human_kappa"] == {"not_available": "no double-annotated items"}
