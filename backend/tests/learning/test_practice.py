# Owner: B
"""B-025: deterministic practice/next target selection, one test per branch (needs TEST_DATABASE_URL)."""
import uuid
from datetime import datetime, timezone

import pytest

from app.contracts.memory import MisconceptionStat
from app.learning import mastery, ports, practice
from tests.conftest import make_graded_submission

MIS = "llm.sdpa.scaling_for_efficiency"


@pytest.fixture
def db(llm_db, b_pending_schema, monkeypatch):
    monkeypatch.setattr(ports, "learner_misconceptions", lambda db, **kw: [])
    return llm_db


def answer(db, user, concept, verdict="correct", n=1):
    for _ in range(n):
        a, s = make_graded_submission(db, user_id=user, concept_id=concept, verdict=verdict)
        mastery.apply_evidence(db, user_id=user, concept_id=concept, assessment_id=a.id, submission_id=s.id,
                               correct=verdict == "correct", kind="short_answer")


def test_new_learner_starts_at_a_root(db):
    t = practice.choose_target(db, user_id=uuid.uuid4(), course_id="llm")
    # roots are probability_softmax and tokenization; topological ties break alphabetically
    assert (t.type, t.concept_id) == ("practice_more", "llm.probability_softmax")
    assert t.reason.startswith("start with the foundations")


def test_recurring_misconception_wins(db, monkeypatch):
    now = datetime.now(timezone.utc)
    monkeypatch.setattr(ports, "learner_misconceptions", lambda db, **kw: [
        MisconceptionStat(misconception_id=MIS, concept_id="llm.sdpa", count=2, first_seen=now, last_seen=now)])
    t = practice.choose_target(db, user_id=uuid.uuid4(), course_id="llm")
    assert (t.type, t.concept_id, t.misconception_id) == ("remediate", "llm.sdpa", MIS)


def test_mastered_misconception_concept_is_skipped(db, monkeypatch):
    user = uuid.uuid4()
    answer(db, user, "llm.sdpa", n=3)
    now = datetime.now(timezone.utc)
    monkeypatch.setattr(ports, "learner_misconceptions", lambda db, **kw: [
        MisconceptionStat(misconception_id=MIS, concept_id="llm.sdpa", count=2, first_seen=now, last_seen=now)])
    assert practice.choose_target(db, user_id=user, course_id="llm").misconception_id is None


def test_two_misses_remediate_weakest_prerequisite(db):
    user = uuid.uuid4()
    answer(db, user, "llm.probability_softmax", "incorrect")
    answer(db, user, "llm.sdpa", "incorrect", n=2)
    t = practice.choose_target(db, user_id=user, course_id="llm")
    # probability_softmax p=0.127 (one miss) < attention p=0.2 (prior): weakest first
    assert (t.type, t.concept_id) == ("remediate", "llm.probability_softmax")


def test_in_progress_concept_continues(db):
    user = uuid.uuid4()
    answer(db, user, "llm.rag", "correct")
    t = practice.choose_target(db, user_id=user, course_id="llm")
    assert (t.type, t.concept_id) == ("practice_more", "llm.rag")


def test_frontier_after_mastering_roots(db):
    user = uuid.uuid4()
    from app.knowledge.graph import list_concepts
    order = [r.concept_id for r in list_concepts(db, "llm")]
    answer(db, user, order[0], n=3)
    t = practice.choose_target(db, user_id=user, course_id="llm")
    assert t.concept_id != order[0] and t.type == "practice_more"


def test_unknown_course_advances_without_item(db):
    t = practice.choose_target(db, user_id=uuid.uuid4(), course_id="nope")
    assert (t.type, t.concept_id) == ("advance", None)
