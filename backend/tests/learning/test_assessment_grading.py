# Owner: B
"""B-021/B-023: generation and grading on Postgres with a fake LLM port (needs TEST_DATABASE_URL)."""
import uuid

import pytest

from app.contracts.assessment import AssessmentNotFound, IdempotencyConflict
from app.contracts.common import LLMError
from app.contracts.retrieval import RetrievalResult, RetrievedChunk
from app.db.models_knowledge import Document, DocumentChunk
from app.db.models_learning import Assessment, AssessmentSubmission, MasteryEvent
from app.learning import assessment, grading, mastery, ports
from app.learning.assessment import GeneratedItem, UngroundedAssessment
from app.learning.grading import GradeOutput

MIS = "llm.sdpa.scaling_for_efficiency"


@pytest.fixture
def db(llm_db, b_pending_schema):
    from sqlalchemy import text
    # test-only stand-in row for the FK to A's misconceptions table (b_pending_schema)
    llm_db.execute(text("INSERT INTO misconceptions (id) VALUES (:id) ON CONFLICT DO NOTHING"), {"id": MIS})
    return llm_db


class FakeLLM:
    def __init__(self):
        self.replies, self.calls = [], []

    def __call__(self, *, task, system, blocks, output_model, max_tokens):
        self.calls.append({"task": task, "blocks": blocks})
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return output_model.model_validate(r) if isinstance(r, dict) else r


@pytest.fixture
def llm(monkeypatch):
    f = FakeLLM()
    monkeypatch.setattr(ports, "call_structured", f)
    return f


@pytest.fixture
def obs(monkeypatch):
    seen = []
    monkeypatch.setattr(ports, "record_observation", lambda db, **kw: seen.append(kw) or "observation")
    return seen


def chunks(db, user, n=2):
    doc = Document(user_id=user, course_id="llm", filename="lec.pdf", sha256=uuid.uuid4().hex * 2, byte_size=1, page_count=n,
                   status="ready")
    db.add(doc)
    db.flush()
    out = []
    for i in range(n):
        c = DocumentChunk(document_id=doc.id, user_id=user, course_id="llm", chunk_index=i, page_start=i + 1,
                          page_end=i + 1, content=f"scaled dot-product attention divides by sqrt(d_k) {i}",
                          embedding_model="hash-bow-v1", embedding_dim=384)
        db.add(c)
        db.flush()
        out.append(RetrievedChunk(chunk_id=c.id, document_id=doc.id, filename="lec.pdf", page_start=i + 1,
                                  page_end=i + 1, text=c.content, score=0.8))
    return RetrievalResult(chunks=out, sufficient=True, reason="ok", top_score=0.8)


def item(ret, **kw):
    d = dict(kind="short_answer", question="Why is QK^T divided by sqrt(d_k)?",
             expected_answer="To keep the softmax out of saturation.", rubric=["mentions softmax saturation"],
             source_chunk_ids=[str(ret.chunks[0].chunk_id)])
    d.update(kw)
    return d


def make(db, llm, user, mis=None, **kw):
    ret = chunks(db, user)
    llm.replies.append(item(ret, **kw))
    return ret, assessment.generate(db, user_id=user, course_id="llm", concept_id="llm.sdpa",
                                    target_misconception_id=mis, retrieval=ret)


GOOD = {"verdict": "correct", "score": 1.0, "criteria_met": ["Mentions softmax saturation ", "invented"],
        "feedback": "Right."}
BAD = {"verdict": "incorrect", "score": 0.1, "criteria_met": [], "feedback": "Not quite.",
       "misconception_evident": True, "confidence": 0.9}


# ---- generation -------------------------------------------------------------------------

def test_generate_stores_private_fields_and_returns_public_view(db, llm):
    user = uuid.uuid4()
    ret, pub = make(db, llm, user, mis=MIS)
    dumped = pub.model_dump()
    assert "expected_answer" not in dumped and "rubric" not in dumped
    assert pub.status == "open" and pub.target_misconception_id == MIS
    assert [r.chunk_id for r in pub.source_refs] == [ret.chunks[0].chunk_id]
    row = db.get(Assessment, pub.assessment_id)
    assert row.expected_answer and row.rubric == ["mentions softmax saturation"]
    blocks = llm.calls[0]["blocks"]
    assert any(b.label == "target_misconception" for b in blocks)
    assert sum(b.kind == "course_material" for b in blocks) == 2
    assert assessment.get_public(db, user_id=user, assessment_id=pub.assessment_id).source_refs == pub.source_refs
    assert assessment.open_assessment(db, user_id=user, course_id="llm").id == pub.assessment_id


def test_generate_rejects_ungrounded_and_bad_ids(db, llm):
    user = uuid.uuid4()
    ret = chunks(db, user)
    with pytest.raises(UngroundedAssessment):
        assessment.generate(db, user_id=user, course_id="llm", concept_id="llm.sdpa", target_misconception_id=None,
                            retrieval=RetrievalResult(chunks=[], sufficient=False, reason="no_documents"))
    for concept, mis in [("llm.nope", None), ("llm.sdpa", "llm.rag.x"), ("llm.sdpa", "llm.sdpa.not_in_yaml")]:
        with pytest.raises(ValueError):
            assessment.generate(db, user_id=user, course_id="llm", concept_id=concept, target_misconception_id=mis,
                                retrieval=ret)
    assert llm.calls == []


def test_generate_rejects_items_citing_unretrieved_chunks(db, llm):
    user = uuid.uuid4()
    ret = chunks(db, user)
    llm.replies.append(item(ret, source_chunk_ids=[str(uuid.uuid4())]))
    with pytest.raises(LLMError):
        assessment.generate(db, user_id=user, course_id="llm", concept_id="llm.sdpa", target_misconception_id=None,
                            retrieval=ret)
    assert db.query(Assessment).filter_by(user_id=user).count() == 0


def test_generated_item_validation():
    base = dict(question="Which one is right here?", rubric=["x"], source_chunk_ids=[str(uuid.uuid4())])
    ok = GeneratedItem(kind="mcq", options=[" a", "b", "c", "d"], expected_answer="a", **base)
    assert ok.options == ["a", "b", "c", "d"]
    assert GeneratedItem(kind="short_answer", options=["a"], expected_answer="a", **base).options is None
    for bad in [dict(kind="mcq", options=["a", "b", "c"], expected_answer="a"),
                dict(kind="mcq", options=["a", "a", "c", "d"], expected_answer="a"),
                dict(kind="mcq", options=["a", "b", "c", "d"], expected_answer="e")]:
        with pytest.raises(ValueError):
            GeneratedItem(**bad, **base)
    with pytest.raises(ValueError):
        GeneratedItem(kind="short_answer", expected_answer="a", question="Which one is right here?",
                      rubric=["  "], source_chunk_ids=[str(uuid.uuid4())])


def test_get_public_is_owner_scoped(db, llm):
    _, pub = make(db, llm, uuid.uuid4())
    with pytest.raises(AssessmentNotFound):
        assessment.get_public(db, user_id=uuid.uuid4(), assessment_id=pub.assessment_id)


# ---- grading ----------------------------------------------------------------------------

def test_correct_submission_writes_submission_mastery_and_grades_item(db, llm, obs):
    user = uuid.uuid4()
    _, pub = make(db, llm, user, mis=MIS)
    llm.replies.append(GOOD)
    key = uuid.uuid4()
    r = grading.submit(db, user_id=user, assessment_id=pub.assessment_id, answer="softmax saturates", idempotency_key=key)
    assert r.verdict == "correct" and r.criteria_met == ["mentions softmax saturation"]
    assert (r.mastery.p_before, round(r.mastery.p_after, 4), r.mastery.n_observations) == (0.2, 0.5765, 1)
    assert r.recommendation.type == "practice_more" and r.recommendation.target_concept_id == "llm.sdpa"
    assert db.get(Assessment, pub.assessment_id).status == "graded"
    assert obs == []  # correct answer: no misconception observation
    grade_blocks = llm.calls[1]["blocks"]
    assert grade_blocks[-1].kind == "student_input" and grade_blocks[-1].text == "softmax saturates"


def test_replay_returns_stored_result_without_calling_llm(db, llm, obs):
    user = uuid.uuid4()
    _, pub = make(db, llm, user)
    llm.replies.append(GOOD)
    key = uuid.uuid4()
    first = grading.submit(db, user_id=user, assessment_id=pub.assessment_id, answer="a", idempotency_key=key)
    n_calls = len(llm.calls)
    again = grading.submit(db, user_id=user, assessment_id=pub.assessment_id, answer="a", idempotency_key=key)
    assert again == first and len(llm.calls) == n_calls
    assert db.query(MasteryEvent).filter_by(user_id=user).count() == 1
    with pytest.raises(IdempotencyConflict):
        grading.submit(db, user_id=user, assessment_id=pub.assessment_id, answer="different", idempotency_key=key)
    with pytest.raises(IdempotencyConflict):  # already graded, new key
        grading.submit(db, user_id=user, assessment_id=pub.assessment_id, answer="a", idempotency_key=uuid.uuid4())


def test_foreign_or_unknown_assessment_is_not_found(db, llm, obs):
    _, pub = make(db, llm, uuid.uuid4())
    for aid in (pub.assessment_id, uuid.uuid4()):
        with pytest.raises(AssessmentNotFound):
            grading.submit(db, user_id=uuid.uuid4(), assessment_id=aid, answer="a", idempotency_key=uuid.uuid4())


def test_llm_failure_writes_nothing_and_allows_retry(db, llm, obs):
    user = uuid.uuid4()
    _, pub = make(db, llm, user, mis=MIS)
    llm.replies.append(LLMError("unavailable"))
    key = uuid.uuid4()
    with pytest.raises(LLMError):
        grading.submit(db, user_id=user, assessment_id=pub.assessment_id, answer="a", idempotency_key=key)
    assert db.query(AssessmentSubmission).filter_by(user_id=user).count() == 0
    assert mastery.get_mastery(db, user_id=user, concept_ids=["llm.sdpa"])["llm.sdpa"].n_observations == 0
    assert obs == [] and db.get(Assessment, pub.assessment_id).status == "open"
    llm.replies.append(GOOD)
    assert grading.submit(db, user_id=user, assessment_id=pub.assessment_id, answer="a",
                          idempotency_key=key).verdict == "correct"


def test_memory_failure_rolls_back_everything(db, llm, monkeypatch):
    user = uuid.uuid4()
    _, pub = make(db, llm, user, mis=MIS)
    llm.replies.append(BAD)

    def boom(db, **kw):
        raise RuntimeError("memory down")
    monkeypatch.setattr(ports, "record_observation", boom)
    with pytest.raises(RuntimeError):
        grading.submit(db, user_id=user, assessment_id=pub.assessment_id, answer="a", idempotency_key=uuid.uuid4())
    assert db.query(AssessmentSubmission).filter_by(user_id=user).count() == 0
    assert db.query(MasteryEvent).filter_by(user_id=user).count() == 0


@pytest.mark.parametrize("evident,conf,status", [(True, 0.9, "confirmed"), (True, 0.5, "low_confidence"),
                                                 (False, 0.9, "low_confidence")])
def test_incorrect_answer_on_targeted_item_records_observation(db, llm, obs, evident, conf, status):
    user = uuid.uuid4()
    _, pub = make(db, llm, user, mis=MIS)
    llm.replies.append({**BAD, "misconception_evident": evident, "confidence": conf})
    r = grading.submit(db, user_id=user, assessment_id=pub.assessment_id, answer="a", idempotency_key=uuid.uuid4())
    assert r.verdict == "incorrect" and r.recommendation.type == "remediate"
    assert r.recommendation.target_concept_id == "llm.sdpa"
    (o,) = obs
    assert o["source_type"] == "assessment" and o["source_id"] == r.submission_id
    assert o["diagnosis"].status == status and o["diagnosis"].misconception_id == MIS


def test_untargeted_item_records_no_observation(db, llm, obs):
    user = uuid.uuid4()
    _, pub = make(db, llm, user)
    llm.replies.append(BAD)
    grading.submit(db, user_id=user, assessment_id=pub.assessment_id, answer="a", idempotency_key=uuid.uuid4())
    assert obs == []


def test_two_incorrect_in_a_row_remediates_weakest_prerequisite(db, llm, obs):
    user = uuid.uuid4()
    results = []
    for _ in range(2):
        _, pub = make(db, llm, user)
        llm.replies.append({**BAD, "verdict": "partially_correct", "score": 0.5})
        results.append(grading.submit(db, user_id=user, assessment_id=pub.assessment_id, answer="a",
                                      idempotency_key=uuid.uuid4()))
    assert results[0].recommendation.target_concept_id == "llm.sdpa"
    assert results[1].recommendation.type == "remediate"
    assert results[1].recommendation.target_concept_id in {"llm.attention", "llm.probability_softmax"}


def test_mastery_leads_to_advance(db, llm, obs):
    user = uuid.uuid4()
    for c in ("llm.attention", "llm.probability_softmax"):  # successors of sdpa need these mastered too
        mastery_state = mastery.get_mastery(db, user_id=user, concept_ids=[c])
        assert mastery_state[c].state == "insufficient_evidence"
    last = None
    for _ in range(3):
        _, pub = make(db, llm, user)
        llm.replies.append(GOOD)
        last = grading.submit(db, user_id=user, assessment_id=pub.assessment_id, answer="a",
                              idempotency_key=uuid.uuid4())
    assert last.mastery.state == "mastered" and last.recommendation.type == "advance"


def test_grade_output_bounds():
    with pytest.raises(ValueError):
        GradeOutput(verdict="correct", score=1.5, feedback="x")
    with pytest.raises(ValueError):
        GradeOutput(verdict="maybe", score=0.5, feedback="x")
