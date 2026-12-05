# backend/tests/test_contracts.py
"""S-003: shared contracts and A's interface stubs."""
import inspect
import pathlib
import uuid

import pytest
from pydantic import ValidationError

from app.contracts import assessment, common, diagnosis, llm, mastery, orchestration, retrieval
from app.contracts.common import LLMError
from app.stubs import intelligence as istub
from app.stubs import llm as llm_stub

APP_DIR = pathlib.Path(__file__).resolve().parents[1] / "app"


@pytest.fixture(autouse=True)
def _reset_stubs():
    istub.reset()
    llm_stub.reset()
    yield
    istub.reset()
    llm_stub.reset()


# ---- ID helpers -------------------------------------------------------------

@pytest.mark.parametrize("value,ok", [
    ("llm.sdpa", True), ("llm.sdpa.scaling_for_efficiency", True), ("llm", False),
    ("LLM.sdpa", False), ("llm..x", False), ("llm.sdpa.", False), ("", False), ("llm.sdpa x", False),
])
def test_taxonomy_id_format(value, ok):
    assert common.is_taxonomy_id(value) is ok


def test_is_child_id():
    assert common.is_child_id("llm.sdpa", "llm")
    assert common.is_child_id("llm.sdpa.scaling_for_efficiency", "llm.sdpa")
    assert not common.is_child_id("llm.sdpa.x.y", "llm.sdpa")       # two levels down
    assert not common.is_child_id("llm.sdpax.y", "llm.sdpa")        # prefix without dot
    assert not common.is_child_id("bio.sdpa.x", "llm.sdpa")
    assert common.course_of("llm.sdpa.x") == "llm"


# ---- contract validation ----------------------------------------------------

def test_confirmed_diagnosis_requires_namespaced_ids():
    ok = diagnosis.DiagnosisResult(status="confirmed", concept_id="llm.sdpa",
                                   misconception_id="llm.sdpa.scaling_for_efficiency",
                                   confidence=0.9, rationale="r")
    assert ok.status == "confirmed"
    with pytest.raises(ValidationError):
        diagnosis.DiagnosisResult(status="confirmed", concept_id="llm.sdpa",
                                  misconception_id="llm.tokenization.x", confidence=0.9, rationale="r")
    with pytest.raises(ValidationError):
        diagnosis.DiagnosisResult(status="confirmed", confidence=0.9, rationale="r")
    with pytest.raises(ValidationError):
        diagnosis.DiagnosisResult(status="no_error", misconception_id="llm.sdpa.x", confidence=1, rationale="r")
    with pytest.raises(ValidationError):
        diagnosis.DiagnosisResult(status="unclassified", confidence=1.5, rationale="r")


def test_assessment_public_never_has_private_fields():
    fields = set(assessment.AssessmentPublic.model_fields)
    assert not fields & {"expected_answer", "rubric", "answer_key"}
    with pytest.raises(ValidationError):  # extra="forbid": cannot be smuggled in either
        assessment.AssessmentPublic(assessment_id=uuid.uuid4(), concept_id="llm.sdpa", kind="mcq",
                                    question="q", expected_answer="B")


def test_learn_request_limits_and_no_user_id():
    assert "user_id" not in orchestration.LearnRequest.model_fields
    with pytest.raises(ValidationError):
        orchestration.LearnRequest(course_id="llm", question="x" * 4001)
    with pytest.raises(ValidationError):
        orchestration.LearnRequest(course_id="llm", question="q", user_id=str(uuid.uuid4()))
    with pytest.raises(ValidationError):
        orchestration.LearnRequest(course_id="LLM; drop", question="q")


def test_learn_response_cannot_be_failed_200():
    assert "failed" not in orchestration.LearnResponse.model_fields["status"].annotation.__args__


@pytest.mark.parametrize("p,n,items,state", [
    (0.99, 2, 2, "insufficient_evidence"),
    (0.90, 3, 2, "mastered"),
    (0.90, 3, 1, "learning"),
    (0.84, 5, 3, "learning"),
    (0.85, 3, 2, "mastered"),
])
def test_mastery_state_rule(p, n, items, state):
    assert mastery.mastery_state(p, n, items) == state


# ---- LLM stub ----------------------------------------------------------------

def test_llm_stub_validates_and_raises():
    blocks = [llm.PromptBlock(kind="student_input", label="answer", text="x")]
    with pytest.raises(LLMError) as e:
        llm_stub.call_structured(task="t", system="s", blocks=blocks, output_model=retrieval.Citation, max_tokens=10)
    assert e.value.kind == "unavailable"

    cid = uuid.uuid4()
    llm_stub.register("t", {"chunk_id": str(cid), "quote": "q"})
    out = llm_stub.call_structured(task="t", system="s", blocks=blocks, output_model=retrieval.Citation, max_tokens=10)
    assert out.chunk_id == cid and llm_stub.calls[-1]["task"] == "t"

    llm_stub.register("t", {"wrong": 1})
    with pytest.raises(LLMError) as e:
        llm_stub.call_structured(task="t", system="s", blocks=blocks, output_model=retrieval.Citation, max_tokens=10)
    assert e.value.kind == "invalid_output"

    llm_stub.fail("t", "refusal")
    with pytest.raises(LLMError) as e:
        llm_stub.call_structured(task="t", system="s", blocks=blocks, output_model=retrieval.Citation, max_tokens=10)
    assert e.value.kind == "refusal"


# ---- intelligence stub semantics (what B's submit flow relies on) -----------

def _diag(status, mid="llm.sdpa.scaling_for_efficiency"):
    if status == "confirmed":
        return diagnosis.DiagnosisResult(status=status, concept_id="llm.sdpa", misconception_id=mid,
                                         confidence=0.9, rationale="r")
    return diagnosis.DiagnosisResult(status=status, confidence=0.4, rationale="r")


def test_record_observation_outcomes_and_idempotency():
    user, src = uuid.uuid4(), uuid.uuid4()
    rec = lambda d, s=src: istub.record_observation(None, user_id=user, course_id="llm", source_type="assessment",
                                                     source_id=s, diagnosis=d)
    assert rec(_diag("confirmed")) == "confirmed"
    assert rec(_diag("confirmed")) == "duplicate"
    assert rec(_diag("no_error")) == "skipped"
    assert rec(_diag("low_confidence"), uuid.uuid4()) == "unverified"
    assert rec(_diag("unclassified"), uuid.uuid4()) == "unverified"
    rec(_diag("confirmed"), uuid.uuid4())
    stats = istub.learner_misconceptions(None, user_id=user, course_id="llm")
    assert [(s.misconception_id, s.count) for s in stats] == [("llm.sdpa.scaling_for_efficiency", 2)]
    assert istub.learner_misconceptions(None, user_id=uuid.uuid4(), course_id="llm") == []  # isolation


def test_taxonomy_stub_is_course_scoped():
    assert all(m.misconception_id.startswith("llm.") for m in istub.candidates(None, course_id="llm", concept_ids=[]))
    assert istub.candidates(None, course_id="bio", concept_ids=[]) == []
    assert istub.validate(None, concept_id="llm.sdpa", misconception_id="llm.sdpa.scaling_for_efficiency")
    assert not istub.validate(None, concept_id="llm.sdpa", misconception_id="llm.sdpa.made_up")


def test_trace_recorder_stub():
    t = istub.TraceRecorder(None, user_id=uuid.uuid4(), workflow="learn")
    t.step("retrieve", decision="sufficient", data={"chunk_count": 3})
    tid = t.finish("completed")
    assert istub.traces[tid].steps[0].seq == 1 and istub.traces[tid].status == "completed"


# ---- signatures match API_CONTRACTS §4 ---------------------------------------

EXPECTED = {
    llm_stub.call_structured: ["task", "system", "blocks", "output_model", "max_tokens"],
    istub.candidates: ["db", "course_id", "concept_ids"],
    istub.validate: ["db", "concept_id", "misconception_id"],
    istub.diagnose: ["db", "course_id", "question", "student_answer", "retrieval"],
    istub.record_observation: ["db", "user_id", "course_id", "source_type", "source_id", "diagnosis"],
    istub.learner_misconceptions: ["db", "user_id", "course_id"],
}


@pytest.mark.parametrize("fn", list(EXPECTED), ids=lambda f: f.__name__)
def test_stub_signatures_match_contract(fn):
    assert list(inspect.signature(fn).parameters) == EXPECTED[fn]


def test_production_code_never_imports_stubs():
    offenders = [str(p.relative_to(APP_DIR)) for p in APP_DIR.rglob("*.py")
                 if "stubs" not in p.parts and "app.stubs" in p.read_text(encoding="utf-8")]
    assert offenders == []
