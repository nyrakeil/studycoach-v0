# backend/tests/intelligence/test_orchestrator.py
"""A-021/A-023: learn state machine, every branch, with fake services (no DB, no LLM)."""
import uuid
from unittest import mock

import pytest

from app.contracts.assessment import AssessmentPublic
from app.contracts.common import ConceptRef, LLMError
from app.contracts.diagnosis import DiagnosisResult
from app.contracts.mastery import MasteryEstimate
from app.contracts.memory import MisconceptionStat
from app.contracts.orchestration import ExplanationOut, LearnRequest
from app.contracts.retrieval import Citation, CitationReport, RetrievalResult, RetrievedChunk
from app.core.errors import APIError
from app.intelligence import explain as explain_mod
from app.intelligence.orchestrator import LearnServices, run_learn
from app.llm import client
from app.stubs import intelligence as istub
from app.stubs import llm as llm_stub

USER = uuid.uuid4()
CHUNK = uuid.uuid4()
DOC = uuid.uuid4()
SDPA = "llm.sdpa.scaling_for_efficiency"
GOOD_RETRIEVAL = RetrievalResult(
    chunks=[RetrievedChunk(chunk_id=CHUNK, document_id=DOC, filename="l3.pdf", page_start=4, page_end=4,
                           text="Scaling keeps softmax from saturating.", score=0.8)],
    sufficient=True, reason="ok", top_score=0.8)
CONFIRMED = DiagnosisResult(status="confirmed", concept_id="llm.sdpa", misconception_id=SDPA, confidence=0.9,
                            rationale="r", evidence_chunk_ids=[CHUNK])


class World:
    """Fake services + call log. Memory and traces use A's stubs (same semantics as the real ones)."""

    def __init__(self):
        istub.reset()
        self.db = mock.MagicMock()
        # A real SAVEPOINT context re-raises; a MagicMock __exit__ would swallow the exception.
        self.db.begin_nested.return_value.__exit__.return_value = False
        self.attempts = []
        self.retrieval = GOOD_RETRIEVAL
        self.diagnosis = CONFIRMED
        self.mastery = MasteryEstimate(concept_id="llm.sdpa", p_mastery=0.4, n_observations=3, distinct_items=2,
                                       state="learning")
        self.weak = []
        self.explanation = (ExplanationOut(text="Because variance grows with d_k.", citations=[]), "grounded")
        self.assessment_error = None
        self.calls = []
        self.traces = []

    def services(self, **over):
        def record_attempt(db, *, user_id, course_id, request, status, diagnosis, trace_id):
            aid = uuid.uuid4()
            self.attempts.append({"id": aid, "status": status, "diagnosis": diagnosis, "trace_id": trace_id})
            return aid

        def diagnose(db, **kw):
            self.calls.append("diagnose")
            if isinstance(self.diagnosis, Exception):
                raise self.diagnosis
            return self.diagnosis

        def explain(**kw):
            self.calls.append(("explain", kw["intervention"].type))
            if isinstance(self.explanation, Exception):
                raise self.explanation
            return self.explanation

        def generate_assessment(db, **kw):
            self.calls.append(("assess", kw["concept_id"], kw["target_misconception_id"]))
            if self.assessment_error:
                raise self.assessment_error
            return AssessmentPublic(assessment_id=uuid.uuid4(), concept_id=kw["concept_id"], kind="short_answer",
                                    question="Why scale?")

        def new_trace(db, **kw):
            t = istub.TraceRecorder(db, **kw)
            self.traces.append(t)
            return t

        def retrieve(db, **kw):
            if isinstance(self.retrieval, Exception):
                raise self.retrieval
            return self.retrieval

        base = dict(
            retrieve=retrieve,
            validate_citations=lambda c, r: CitationReport(status="grounded", valid=c, invalid=[]),
            get_mastery=lambda db, *, user_id, concept_ids: {c: self.mastery for c in concept_ids},
            weak_prerequisites=lambda db, *, user_id, concept_id: self.weak,
            generate_assessment=generate_assessment,
            record_attempt=record_attempt,
            record_observation=istub.record_observation,
            learner_misconceptions=istub.learner_misconceptions,
            new_trace=new_trace,
            diagnose=diagnose,
            explain=explain,
        )
        base.update(over)
        return LearnServices(**base)

    def learn(self, answer="It makes attention faster.", **over):
        return run_learn(self.db, user_id=USER, req=LearnRequest(course_id="llm", question="Why scale by sqrt(d_k)?",
                                                                  student_answer=answer), svc=self.services(**over))

    @property
    def trace(self):
        return istub.traces[self.traces[-1].trace_id]


@pytest.fixture
def w():
    world = World()
    yield world
    istub.reset()


def test_first_confirmed_explain_and_check(w):
    r = w.learn()
    assert r.status == "completed" and r.intervention.type == "explain_and_check"
    assert r.diagnosis.misconception_id == SDPA and r.learner_context.misconception_count == 1
    assert r.assessment is not None and ("assess", "llm.sdpa", SDPA) in w.calls
    assert [a["status"] for a in w.attempts] == ["completed"]
    assert w.trace.status == "completed" and w.db.commit.called and not w.db.rollback.called
    assert [s.step for s in w.trace.steps] == ["retrieve", "diagnose", "record_observation", "learner_state",
                                               "select_intervention", "validate_citations", "generate_assessment"]


def test_repeated_misconception_targeted_contrast(w):
    w.learn()
    r = w.learn()
    assert r.intervention.type == "targeted_contrast" and r.learner_context.misconception_count == 2


def test_weak_prerequisite_remediation(w):
    w.weak = [ConceptRef(concept_id="llm.probability_softmax", name="Softmax")]
    r = w.learn()
    assert r.intervention.type == "prerequisite_remediation"
    assert r.intervention.target_concept_id == "llm.probability_softmax"
    assert ("assess", "llm.probability_softmax", None) in w.calls  # misconception targets other concept
    assert r.learner_context.weak_prerequisites == ["llm.probability_softmax"]


def test_correct_and_mastered_advances_without_llm_explanation(w):
    w.diagnosis = DiagnosisResult(status="no_error", concept_id="llm.sdpa", confidence=0.95, rationale="r")
    w.mastery = MasteryEstimate(concept_id="llm.sdpa", p_mastery=0.9, n_observations=4, distinct_items=3,
                                state="mastered")
    r = w.learn()
    assert r.intervention.type == "advance" and r.assessment is None
    assert not any(isinstance(c, tuple) and c[0] == "explain" for c in w.calls)
    assert istub._observations == {}  # no_error -> skipped


def test_low_confidence_clarify_unverified_only(w):
    w.diagnosis = DiagnosisResult(status="low_confidence", concept_id="llm.sdpa", confidence=0.4, rationale="r")
    r = w.learn()
    assert r.status == "clarify" and r.intervention.type == "clarify" and r.assessment is None
    assert istub._observations == {} and len(istub._unverified) == 1
    assert w.trace.status == "clarify"


def test_unclassified_general_feedback_unverified_only(w):
    w.diagnosis = DiagnosisResult(status="unclassified", confidence=0.8, rationale="novel")
    r = w.learn()
    assert r.intervention.type == "general_feedback" and r.assessment is None
    assert istub._observations == {} and len(istub._unverified) == 1


def test_question_only_no_diagnosis(w):
    r = w.learn(answer=None)
    assert "diagnose" not in w.calls and r.diagnosis.status is None
    assert r.intervention.type == "explain_and_check"
    assert r.assessment is None  # no target concept without a diagnosis
    assert istub._observations == {} and istub._unverified == {}


def test_ungrounded_no_diagnosis_no_memory(w):
    w.retrieval = RetrievalResult(chunks=[], sufficient=False, reason="low_similarity", top_score=0.2)
    r = w.learn()
    assert r.status == "ungrounded" and r.intervention.type == "ungrounded"
    assert r.grounding.status == "ungrounded" and r.assessment is None
    assert "diagnose" not in w.calls and istub._observations == {}
    assert [a["status"] for a in w.attempts] == ["ungrounded"] and w.trace.status == "ungrounded"


@pytest.mark.parametrize("kind,status,code", [
    ("unavailable", 503, "llm_unavailable"), ("refusal", 502, "llm_output_invalid"),
    ("truncated", 502, "llm_output_invalid"), ("invalid_output", 502, "llm_output_invalid"),
    ("rate_limited", 429, "rate_limited"),
])
def test_diagnosis_failure_writes_no_observation(w, kind, status, code):
    w.diagnosis = LLMError(kind)
    with pytest.raises(APIError) as e:
        w.learn()
    assert (e.value.status, e.value.code) == (status, code)
    assert e.value.details["trace_id"] == str(w.traces[-1].trace_id)
    assert istub._observations == {} and istub._unverified == {}
    assert [a["status"] for a in w.attempts] == ["failed"] and w.attempts[0]["diagnosis"] is None
    assert w.db.rollback.called and w.trace.status == "failed"


def test_explanation_failure_rolls_back_observation(w):
    w.explanation = LLMError("unavailable")
    rollback_seen = {}
    w.db.rollback.side_effect = lambda: rollback_seen.setdefault("at", len(w.attempts))
    with pytest.raises(APIError):
        w.learn()
    # The confirmed observation was written before explain; rollback() is what undoes it in the DB.
    assert rollback_seen["at"] == 1
    assert w.attempts[-1]["status"] == "failed" and w.trace.status == "failed"


def test_retrieval_unavailable_is_503_never_ungrounded(w):
    from app.intelligence.orchestrator import RetrievalUnavailable
    w.retrieval = RetrievalUnavailable("embedding service down")
    with pytest.raises(APIError) as e:
        w.learn()
    assert e.value.status == 503 and e.value.code == "dependency_unavailable"
    assert "embedding" not in e.value.message
    assert [a["status"] for a in w.attempts] == ["failed"] and w.trace.status == "failed"
    assert istub._observations == {} and istub._unverified == {}


def test_insufficient_retrieval_is_ungrounded_not_error(w):
    w.retrieval = GOOD_RETRIEVAL.model_copy(update={"sufficient": False, "reason": "low_similarity"})
    r = w.learn()
    assert r.status == "ungrounded" and [a["status"] for a in w.attempts] == ["ungrounded"]
    assert "diagnose" not in w.calls


@pytest.mark.parametrize("exc", [OSError("disk"), TimeoutError()])
def test_infrastructure_errors_are_503(w, exc):
    w.retrieval = exc
    with pytest.raises(APIError) as e:
        w.learn()
    assert e.value.status == 503


def test_programming_error_is_500_with_failed_trace(w):
    w.retrieval = KeyError("bug")
    with pytest.raises(APIError) as e:
        w.learn()
    assert e.value.status == 500 and e.value.code == "internal_error"
    assert w.trace.status == "failed" and w.trace.steps[-1].data == {"error": "internal"}


def test_ungrounded_explanation_gets_no_assessment(w):
    w.explanation = (ExplanationOut(text="t", citations=[]), "ungrounded")
    r = w.learn()
    assert r.grounding.status == "ungrounded" and r.assessment is None
    assert not any(isinstance(c, tuple) and c[0] == "assess" for c in w.calls)


def test_assessment_failure_degrades(w):
    w.assessment_error = LLMError("truncated")
    r = w.learn()
    assert r.status == "completed" and r.assessment is None
    assert w.trace.steps[-1].decision == "failed"


def test_assessment_db_error_is_isolated_by_savepoint(w):
    from sqlalchemy.exc import OperationalError
    w.assessment_error = OperationalError("INSERT", {}, Exception("x"))
    r = w.learn()
    assert r.status == "completed" and r.assessment is None
    w.db.begin_nested.assert_called_once()
    savepoint = w.db.begin_nested.return_value
    # The context manager saw the exception, i.e. the savepoint was rolled back, then we committed.
    exc_type = savepoint.__exit__.call_args.args[0]
    assert exc_type is OperationalError and w.db.commit.called
    assert w.trace.steps[-1].step == "generate_assessment" and w.trace.steps[-1].decision == "failed"


# ---- A-023 explain(): citation validation ---------------------------------

@pytest.fixture
def stub_llm(monkeypatch):
    llm_stub.reset()
    monkeypatch.setattr(client, "call_structured", llm_stub.call_structured)
    yield
    llm_stub.reset()


def _validator(c, r):
    allowed = {x.chunk_id for x in r.chunks}
    valid = [x for x in c if x.chunk_id in allowed]
    invalid = [x for x in c if x.chunk_id not in allowed]
    status = "grounded" if valid and not invalid else ("partially_grounded" if valid else "ungrounded")
    return CitationReport(status=status, valid=valid, invalid=invalid)


def _explain(diag=CONFIRMED):
    from app.contracts.orchestration import Intervention
    return explain_mod.explain(question="q", student_answer="a",
                               intervention=Intervention(type="targeted_contrast", reason="r",
                                                         target_concept_id="llm.sdpa"),
                               diagnosis=diag, retrieval=GOOD_RETRIEVAL, validate_citations=_validator)


@pytest.mark.parametrize("cites,status,n_valid", [
    ([{"chunk_id": str(CHUNK), "quote": "Scaling"}], "grounded", 1),
    ([{"chunk_id": f"chunk:{CHUNK}"}], "grounded", 1),
    ([{"chunk_id": str(CHUNK)}, {"chunk_id": str(uuid.uuid4())}], "partially_grounded", 1),
    ([{"chunk_id": str(CHUNK)}, {"chunk_id": "page 4"}], "partially_grounded", 1),
    ([{"chunk_id": str(uuid.uuid4())}], "ungrounded", 0),
    ([], "ungrounded", 0),
])
def test_explain_citations(stub_llm, cites, status, n_valid):
    llm_stub.register("explanation", {"text": "Because variance grows.", "citations": cites})
    out, grounding = _explain()
    assert grounding == status and len(out.citations) == n_valid
    if n_valid:
        assert out.citations[0].document_id == DOC and out.citations[0].page_start == 4


def test_explain_prompt_uses_reviewed_correct_view(stub_llm):
    llm_stub.register("explanation", {"text": "t", "citations": []})
    _explain()
    plan = llm_stub.calls[-1]["blocks"][0]
    assert plan.kind == "context" and "Correct view" in plan.text and "saturate" in plan.text
    assert "same mistake before" in plan.text
