# Owner: B
"""B-016: knowledge graph service on the loaded llm taxonomy (needs TEST_DATABASE_URL)."""
import uuid

import pytest

from app.contracts.knowledge import GraphCycleError
from app.db.models_knowledge import Concept
from app.knowledge import graph
from app.learning import mastery
from tests.conftest import make_graded_submission


@pytest.fixture
def db(llm_db, b_pending_schema):
    return llm_db


ids = lambda refs: [r.concept_id for r in refs]


def test_list_concepts_topological(db):
    order = ids(graph.list_concepts(db, "llm"))
    assert len(order) == 23 and order.index("llm.tokenization") < order.index("llm.embeddings") < order.index("llm.rag")
    assert graph.list_concepts(db, "nope") == []


def test_prerequisites_depth_and_successors(db):
    assert ids(graph.prerequisites(db, "llm.sdpa")) == ["llm.attention", "llm.probability_softmax"]
    deep = ids(graph.prerequisites(db, "llm.sdpa", depth=3))
    assert deep[:2] == ["llm.attention", "llm.probability_softmax"] and "llm.tokenization" in deep
    assert len(deep) == len(set(deep))
    assert graph.prerequisites(db, "llm.tokenization") == [] and graph.prerequisites(db, "llm.sdpa", 0) == []
    assert "llm.self_attention" in ids(graph.successors(db, "llm.sdpa"))


def test_deprecated_concepts_are_hidden(db):
    db.get(Concept, "llm.attention").status = "deprecated"
    db.flush()
    assert ids(graph.prerequisites(db, "llm.sdpa")) == ["llm.probability_softmax"]
    assert "llm.attention" not in ids(graph.list_concepts(db, "llm"))
    assert graph.concept_out(db, "llm.attention") is None


def test_weak_prerequisites_need_evidence_and_low_mastery(db):
    user = uuid.uuid4()
    assert graph.weak_prerequisites(db, user_id=user, concept_id="llm.sdpa") == []  # prior only: not weak
    a, s = make_graded_submission(db, user_id=user, concept_id="llm.probability_softmax", verdict="incorrect")
    mastery.apply_evidence(db, user_id=user, concept_id="llm.probability_softmax", assessment_id=a.id,
                           submission_id=s.id, correct=False, kind="short_answer")
    a, s = make_graded_submission(db, user_id=user, concept_id="llm.attention", verdict="correct")
    mastery.apply_evidence(db, user_id=user, concept_id="llm.attention", assessment_id=a.id,
                           submission_id=s.id, correct=True, kind="short_answer")
    assert ids(graph.weak_prerequisites(db, user_id=user, concept_id="llm.sdpa")) == ["llm.probability_softmax"]
    assert graph.weak_prerequisites(db, user_id=uuid.uuid4(), concept_id="llm.sdpa") == []


def test_concept_out_and_validate_acyclic(db):
    c = graph.concept_out(db, "llm.rag")
    assert c.name and set(c.prerequisite_ids) == {"llm.embeddings", "llm.context_window", "llm.hallucination"}
    assert graph.concept_out(db, "llm.nope") is None
    with pytest.raises(GraphCycleError):
        graph.validate_acyclic([("a", "b"), ("b", "a")])
