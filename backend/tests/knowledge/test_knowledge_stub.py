# Owner: B
"""S-003 (B part): the knowledge stub follows API_CONTRACTS §4.3/§4.4."""
import inspect
import uuid

import pytest

from app.contracts.knowledge import GraphCycleError
from app.contracts.retrieval import Citation, RetrievalResult
from app.stubs import knowledge as kstub
from app.stubs import learning as lstub


@pytest.fixture(autouse=True)
def _reset():
    kstub.reset()
    lstub.reset()
    yield
    kstub.reset()
    lstub.reset()


USER = uuid.uuid4()


def test_retrieve_default_is_sufficient_and_valid():
    r = kstub.retrieve(None, user_id=USER, course_id="llm", query="why scale by sqrt(d_k)?")
    assert isinstance(r, RetrievalResult)
    assert r.sufficient and r.reason == "ok" and len(r.chunks) == 3
    assert r.top_score == r.chunks[0].score == max(c.score for c in r.chunks)
    assert kstub.retrieve(None, user_id=USER, course_id="llm", query="q", k=1).chunks == r.chunks[:1]
    # stable IDs: the orchestrator's tests can refer to them
    again = kstub.retrieve(None, user_id=uuid.uuid4(), course_id="llm", query="other")
    assert [c.chunk_id for c in again.chunks] == [c.chunk_id for c in r.chunks]


@pytest.mark.parametrize("reason", ["low_similarity", "too_few_chunks", "no_documents"])
def test_retrieve_can_be_driven_to_ungrounded(reason):
    kstub.set_next_retrieval(kstub.insufficient(reason))
    r = kstub.retrieve(None, user_id=USER, course_id="llm", query="q")
    assert not r.sufficient and r.reason == reason
    assert (r.chunks == []) is (reason == "no_documents")
    kstub.set_next_retrieval(None)
    assert kstub.retrieve(None, user_id=USER, course_id="llm", query="q").sufficient


def test_validate_citations_membership_and_quotes():
    r = kstub.retrieve(None, user_id=USER, course_id="llm", query="q")
    c0, c1 = r.chunks[0], r.chunks[1]
    good = Citation(chunk_id=c0.chunk_id, quote="keeps the variance of the dot products")
    no_quote = Citation(chunk_id=c1.chunk_id)
    bad_id = Citation(chunk_id=uuid.uuid4())
    bad_quote = Citation(chunk_id=c0.chunk_id, quote="attention is a database lookup")

    rep = kstub.validate_citations([good, no_quote], r)
    assert rep.status == "grounded" and rep.invalid == []
    rep = kstub.validate_citations([good, bad_id, bad_quote], r)
    assert rep.status == "partially_grounded" and rep.valid == [good] and rep.invalid == [bad_id, bad_quote]
    assert kstub.validate_citations([bad_id], r).status == "ungrounded"
    assert kstub.validate_citations([], r).status == "ungrounded"


def test_graph_prerequisites_successors():
    ids = lambda refs: [r.concept_id for r in refs]
    assert ids(kstub.prerequisites(None, "llm.sdpa")) == ["llm.attention", "llm.probability_softmax"]
    two = ids(kstub.prerequisites(None, "llm.sdpa", depth=2))
    assert two[:2] == ["llm.attention", "llm.probability_softmax"] and "llm.embeddings" in two
    assert len(two) == len(set(two))
    assert kstub.prerequisites(None, "llm.tokenization") == []
    assert kstub.prerequisites(None, "llm.unknown") == []
    assert "llm.sdpa" in ids(kstub.successors(None, "llm.attention"))
    assert all(r.concept_id.startswith("llm.") for r in kstub.list_concepts(None, "llm"))
    assert kstub.list_concepts(None, "bio") == []


def test_weak_prerequisites_need_evidence_and_low_mastery():
    # no observations -> nothing is "weak", even though the prior is 0.2
    assert kstub.weak_prerequisites(None, user_id=USER, concept_id="llm.sdpa") == []
    lstub.set_mastery(USER, "llm.probability_softmax", 0.3, 1)
    lstub.set_mastery(USER, "llm.attention", 0.7, 2)
    weak = kstub.weak_prerequisites(None, user_id=USER, concept_id="llm.sdpa")
    assert [r.concept_id for r in weak] == ["llm.probability_softmax"]
    assert kstub.weak_prerequisites(None, user_id=uuid.uuid4(), concept_id="llm.sdpa") == []  # isolation
    assert kstub.weak_prerequisites(None, user_id=USER, concept_id="llm.sdpa", threshold=0.8) != weak


def test_validate_acyclic():
    kstub.validate_acyclic([("b", "a"), ("c", "b"), ("c", "a")])
    with pytest.raises(GraphCycleError) as e:
        kstub.validate_acyclic([("b", "a"), ("c", "b"), ("a", "c")])
    assert e.value.cycle[0] == e.value.cycle[-1] and set(e.value.cycle) == {"a", "b", "c"}
    with pytest.raises(GraphCycleError):
        kstub.validate_acyclic([("a", "a")])
    edges = [(c, p) for c, (_, ps) in kstub.SAMPLE_CONCEPTS.items() for p in ps]
    kstub.validate_acyclic(edges)  # the sample graph itself is a DAG


EXPECTED = {
    kstub.retrieve: ["db", "user_id", "course_id", "query", "k"],
    kstub.validate_citations: ["citations", "retrieval"],
    kstub.list_concepts: ["db", "course_id"],
    kstub.prerequisites: ["db", "concept_id", "depth"],
    kstub.successors: ["db", "concept_id"],
    kstub.weak_prerequisites: ["db", "user_id", "concept_id", "threshold"],
    kstub.validate_acyclic: ["edges"],
}


@pytest.mark.parametrize("fn", list(EXPECTED), ids=lambda f: f.__name__)
def test_signatures_match_contract(fn):
    assert list(inspect.signature(fn).parameters) == EXPECTED[fn]


def test_keyword_only_where_contract_says_so():
    sig = inspect.signature(kstub.retrieve)
    assert all(sig.parameters[p].kind is inspect.Parameter.KEYWORD_ONLY
               for p in ["user_id", "course_id", "query", "k"])
    sig = inspect.signature(kstub.weak_prerequisites)
    assert sig.parameters["user_id"].kind is inspect.Parameter.KEYWORD_ONLY
