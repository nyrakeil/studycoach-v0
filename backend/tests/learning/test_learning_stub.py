# Owner: B
"""S-003 (B part): the learning stub follows API_CONTRACTS §4.7/§4.8."""
import inspect
import uuid

import pytest

from app.contracts.assessment import AssessmentNotFound, AssessmentPublic, IdempotencyConflict
from app.contracts.common import LLMError
from app.stubs import knowledge as kstub
from app.stubs import learning as lstub


@pytest.fixture(autouse=True)
def _reset():
    lstub.reset()
    kstub.reset()
    yield
    lstub.reset()
    kstub.reset()


USER = uuid.uuid4()


def _retrieval():
    return kstub.retrieve(None, user_id=USER, course_id="llm", query="q")


def _generate(user=USER, concept="llm.sdpa"):
    return lstub.generate(None, user_id=user, course_id="llm", concept_id=concept,
                          target_misconception_id="llm.sdpa.scaling_for_efficiency", retrieval=_retrieval())


def test_unseen_concept_returns_prior():
    m = lstub.get_mastery(None, user_id=USER, concept_ids=["llm.sdpa"])["llm.sdpa"]
    assert (m.p_mastery, m.n_observations, m.state) == (0.2, 0, "insufficient_evidence")


def test_bkt_worked_numbers():
    # BLUEPRINT §8.8, short answer (G=0.2): p=0.2 correct -> 0.18/(0.18+0.16)=0.5294 -> +T -> 0.5765
    assert lstub.bkt_update(0.2, True, 0.2) == pytest.approx(0.576470588, abs=1e-6)
    # incorrect: 0.02/(0.02+0.64)=0.0303 -> +T -> 0.12727
    assert lstub.bkt_update(0.2, False, 0.2) == pytest.approx(0.127272727, abs=1e-6)


def test_apply_evidence_is_idempotent_per_submission():
    sub, item = uuid.uuid4(), uuid.uuid4()
    before, after = lstub.apply_evidence(None, user_id=USER, concept_id="llm.sdpa", assessment_id=item,
                                         submission_id=sub, correct=True, kind="short_answer")
    assert before.n_observations == 0 and after.n_observations == 1 and after.p_mastery > before.p_mastery
    again = lstub.apply_evidence(None, user_id=USER, concept_id="llm.sdpa", assessment_id=item,
                                 submission_id=sub, correct=True, kind="short_answer")
    assert again == (before, after)
    assert lstub.get_mastery(None, user_id=USER, concept_ids=["llm.sdpa"])["llm.sdpa"].n_observations == 1


def test_mastered_needs_three_observations_and_two_items():
    item = uuid.uuid4()
    for _ in range(4):  # same item every time: p high but only 1 distinct item
        lstub.apply_evidence(None, user_id=USER, concept_id="llm.sdpa", assessment_id=item,
                             submission_id=uuid.uuid4(), correct=True, kind="mcq")
    m = lstub.get_mastery(None, user_id=USER, concept_ids=["llm.sdpa"])["llm.sdpa"]
    assert m.p_mastery >= 0.85 and m.state == "learning"
    lstub.apply_evidence(None, user_id=USER, concept_id="llm.sdpa", assessment_id=uuid.uuid4(),
                         submission_id=uuid.uuid4(), correct=True, kind="mcq")
    assert lstub.get_mastery(None, user_id=USER, concept_ids=["llm.sdpa"])["llm.sdpa"].state == "mastered"


def test_generate_returns_public_view_only():
    a = _generate()
    assert isinstance(a, AssessmentPublic) and a.status == "open"
    dumped = a.model_dump()
    assert "expected_answer" not in dumped and "rubric" not in dumped
    assert a.source_refs and all(r.filename for r in a.source_refs)


def test_generate_failure_raises_llm_error_and_stores_nothing():
    lstub.fail_next_generate("refusal")
    with pytest.raises(LLMError) as e:
        _generate()
    assert e.value.kind == "refusal"
    assert lstub._items == {}
    assert isinstance(_generate(), AssessmentPublic)  # one-shot failure


def test_submit_grades_updates_mastery_and_is_idempotent():
    a = _generate()
    key = uuid.uuid4()
    r1 = lstub.submit(None, user_id=USER, assessment_id=a.assessment_id, answer="variance", idempotency_key=key)
    assert r1.verdict == "correct" and r1.mastery.n_observations == 1
    assert r1.mastery.state == "insufficient_evidence" and r1.recommendation.type == "practice_more"
    r2 = lstub.submit(None, user_id=USER, assessment_id=a.assessment_id, answer="variance", idempotency_key=key)
    assert r2 == r1  # identical stored result
    assert lstub.get_mastery(None, user_id=USER, concept_ids=["llm.sdpa"])["llm.sdpa"].n_observations == 1
    with pytest.raises(IdempotencyConflict):
        lstub.submit(None, user_id=USER, assessment_id=a.assessment_id, answer="other", idempotency_key=key)
    with pytest.raises(IdempotencyConflict):  # one graded answer per item
        lstub.submit(None, user_id=USER, assessment_id=a.assessment_id, answer="x", idempotency_key=uuid.uuid4())


def test_submit_incorrect_recommends_remediation():
    a = _generate()
    lstub.set_next_verdict("partially_correct")
    r = lstub.submit(None, user_id=USER, assessment_id=a.assessment_id, answer="a", idempotency_key=uuid.uuid4())
    assert r.verdict == "partially_correct" and r.recommendation.type == "remediate"
    assert r.mastery.p_after < r.mastery.p_before  # partially_correct counts as incorrect (BLUEPRINT §8.8)


def test_submit_not_found_for_unknown_or_foreign_items():
    a = _generate()
    with pytest.raises(AssessmentNotFound):
        lstub.submit(None, user_id=uuid.uuid4(), assessment_id=a.assessment_id, answer="a",
                     idempotency_key=uuid.uuid4())
    with pytest.raises(AssessmentNotFound):
        lstub.submit(None, user_id=USER, assessment_id=uuid.uuid4(), answer="a", idempotency_key=uuid.uuid4())


def test_grading_failure_writes_nothing_and_allows_retry():
    a = _generate()
    key = uuid.uuid4()
    lstub.fail_next_submit("unavailable")
    with pytest.raises(LLMError):
        lstub.submit(None, user_id=USER, assessment_id=a.assessment_id, answer="a", idempotency_key=key)
    assert lstub.get_mastery(None, user_id=USER, concept_ids=["llm.sdpa"])["llm.sdpa"].n_observations == 0
    r = lstub.submit(None, user_id=USER, assessment_id=a.assessment_id, answer="a", idempotency_key=key)
    assert r.mastery.n_observations == 1


EXPECTED = {
    lstub.get_mastery: ["db", "user_id", "concept_ids"],
    lstub.apply_evidence: ["db", "user_id", "concept_id", "assessment_id", "submission_id", "correct", "kind"],
    lstub.generate: ["db", "user_id", "course_id", "concept_id", "target_misconception_id", "retrieval"],
    lstub.submit: ["db", "user_id", "assessment_id", "answer", "idempotency_key"],
}


@pytest.mark.parametrize("fn", list(EXPECTED), ids=lambda f: f.__name__)
def test_signatures_match_contract(fn):
    params = inspect.signature(fn).parameters
    assert list(params) == EXPECTED[fn]
    assert all(p.kind is inspect.Parameter.KEYWORD_ONLY for name, p in params.items() if name != "db")
