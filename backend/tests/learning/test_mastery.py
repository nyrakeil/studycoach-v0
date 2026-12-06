# Owner: B
"""B-022: mastery service on Postgres (needs TEST_DATABASE_URL)."""
import uuid

import pytest

from app.learning import mastery
from tests.conftest import make_graded_submission


@pytest.fixture
def db(llm_db, b_pending_schema):
    return llm_db


def apply(db, user, verdict="correct", concept="llm.sdpa", kind="short_answer"):
    a, s = make_graded_submission(db, user_id=user, concept_id=concept, verdict=verdict, kind=kind)
    return s, mastery.apply_evidence(db, user_id=user, concept_id=concept, assessment_id=a.id, submission_id=s.id,
                                     correct=verdict == "correct", kind=kind)


def test_prior_for_unseen_concepts(db):
    m = mastery.get_mastery(db, user_id=uuid.uuid4(), concept_ids=["llm.sdpa", "llm.rag"])
    assert m["llm.sdpa"].p_mastery == pytest.approx(0.2) and m["llm.rag"].state == "insufficient_evidence"
    assert mastery.get_mastery(db, user_id=uuid.uuid4(), concept_ids=[]) == {}


def test_three_correct_reach_mastered_with_worked_numbers(db):
    user = uuid.uuid4()
    states = []
    for _ in range(3):
        _, (before, after) = apply(db, user)
        states.append((round(before.p_mastery, 4), round(after.p_mastery, 4), after.n_observations, after.state))
    assert states == [(0.2, 0.5765, 1, "insufficient_evidence"), (0.5765, 0.8737, 2, "insufficient_evidence"),
                      (0.8737, 0.972, 3, "mastered")]
    m = mastery.get_mastery(db, user_id=user, concept_ids=["llm.sdpa"])["llm.sdpa"]
    assert (m.n_observations, m.distinct_items, m.state) == (3, 3, "mastered")
    assert [e.concept_id for e in mastery.course_mastery(db, user_id=user, course_id="llm")] == ["llm.sdpa"]


def test_replay_is_a_noop_and_returns_the_same_result(db):
    user = uuid.uuid4()
    apply(db, user)
    s, first = apply(db, user, verdict="incorrect")
    a_id = s.assessment_id
    again = mastery.apply_evidence(db, user_id=user, concept_id="llm.sdpa", assessment_id=a_id, submission_id=s.id,
                                   correct=False, kind="short_answer")
    assert again == first
    assert mastery.get_mastery(db, user_id=user, concept_ids=["llm.sdpa"])["llm.sdpa"].n_observations == 2


def test_users_are_isolated_and_unknown_concept_rejected(db):
    alice, bob = uuid.uuid4(), uuid.uuid4()
    apply(db, alice)
    assert mastery.get_mastery(db, user_id=bob, concept_ids=["llm.sdpa"])["llm.sdpa"].n_observations == 0
    with pytest.raises(ValueError):
        mastery.apply_evidence(db, user_id=alice, concept_id="llm.nope", assessment_id=uuid.uuid4(),
                               submission_id=uuid.uuid4(), correct=True, kind="mcq")


def test_consecutive_incorrect(db):
    user = uuid.uuid4()
    assert mastery.consecutive_incorrect(db, user_id=user, concept_id="llm.sdpa") == 0
    apply(db, user, "incorrect")
    apply(db, user, "correct")
    apply(db, user, "incorrect")
    apply(db, user, "partially_correct")
    assert mastery.consecutive_incorrect(db, user_id=user, concept_id="llm.sdpa") == 2
