# backend/tests/intelligence/test_taxonomy.py
"""A-010: the misconception taxonomy draft is well-formed and course-scoped."""
import copy

import pytest

from app.intelligence import taxonomy

# Concept IDs from PROJECT_BLUEPRINT §8.10 (draft). Replaced by B's concepts.yaml (B-002):
# load_misconceptions() then checks references against that file automatically.
BLUEPRINT_CONCEPTS = {f"llm.{c}" for c in """
probability_softmax tokenization embeddings language_modeling attention sdpa self_attention
multi_head_attention positional_encoding transformer_architecture pretraining scaling_laws fine_tuning
instruction_tuning rlhf decoding_strategies sampling_temperature context_window in_context_learning
prompt_engineering hallucination rag evaluation_perplexity""".split()}

BLUEPRINT_EXAMPLES = {
    "llm.tokenization.tokens_are_words", "llm.sampling_temperature.increases_accuracy",
    "llm.sampling_temperature.zero_guarantees_correctness", "llm.sdpa.scaling_for_efficiency",
    "llm.language_modeling.looks_up_facts_in_database", "llm.context_window.is_persistent_memory",
    "llm.self_attention.weights_are_explanations", "llm.positional_encoding.order_is_implicit",
    "llm.fine_tuning.reliably_adds_knowledge", "llm.rlhf.teaches_facts", "llm.rag.eliminates_hallucination",
    "llm.evaluation_perplexity.lower_means_more_factual", "llm.embeddings.similarity_means_truth",
    "llm.in_context_learning.updates_weights",
}


@pytest.fixture(scope="module")
def data():
    return taxonomy.read_yaml(taxonomy.taxonomy_path("llm", "misconceptions"))


def test_llm_file_is_valid_against_blueprint_concepts(data):
    assert taxonomy.check_misconceptions(data, concept_ids=BLUEPRINT_CONCEPTS) == []


def test_llm_file_loads(data):
    refs = taxonomy.load_misconceptions("llm")
    assert 30 <= len(refs) <= 40
    assert {r.misconception_id for r in refs} >= BLUEPRINT_EXAMPLES
    assert {r.concept_id for r in refs} == BLUEPRINT_CONCEPTS  # every draft concept covered


def test_file_is_marked_draft(data):
    assert data["review_status"] == "draft"  # flip only after human review


def _with(data, **changes):
    d = copy.deepcopy(data)
    d["misconceptions"][0].update(changes)
    return d


@pytest.mark.parametrize("changes,fragment", [
    (dict(id="llm.tokenization"), "must be <concept_id>.<slug>"),
    (dict(id="llm.sdpa.x"), "must be <concept_id>.<slug>"),
    (dict(id="LLM.Bad.Id"), "malformed id"),
    (dict(concept_id="bio.cells"), "is not a concept of course"),
    (dict(status="maybe"), "status must be"),
    (dict(name=""), "missing or empty name"),
    (dict(source="llm"), "unknown fields"),
])
def test_check_rejects(data, changes, fragment):
    errors = taxonomy.check_misconceptions(_with(data, **changes), concept_ids=BLUEPRINT_CONCEPTS)
    assert any(fragment in e for e in errors), errors


def test_check_rejects_duplicates_and_unknown_concepts(data):
    d = copy.deepcopy(data)
    d["misconceptions"].append(copy.deepcopy(d["misconceptions"][0]))
    assert any("duplicate id" in e for e in taxonomy.check_misconceptions(d))
    assert any("unknown concept_id" in e
               for e in taxonomy.check_misconceptions(data, concept_ids=BLUEPRINT_CONCEPTS - {"llm.rag"}))


def test_course_id_is_validated():
    with pytest.raises(ValueError):
        taxonomy.taxonomy_path("../etc", "misconceptions")
