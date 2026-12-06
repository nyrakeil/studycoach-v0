# Owner: B
"""B-002: the llm concept graph is well-formed, acyclic and matches A's misconception taxonomy."""
import copy

import pytest

from app.contracts.knowledge import GraphCycleError
from app.intelligence import taxonomy as misconceptions
from app.knowledge import concepts
from app.stubs import knowledge as kstub

# The 23 draft IDs of PROJECT_BLUEPRINT §8.10 that A-010 references. Changing this set is a
# shared-contract change (rename/removal must be agreed with A).
BLUEPRINT_IDS = {f"llm.{c}" for c in """
probability_softmax tokenization embeddings language_modeling attention sdpa self_attention
multi_head_attention positional_encoding transformer_architecture pretraining scaling_laws fine_tuning
instruction_tuning rlhf decoding_strategies sampling_temperature context_window in_context_learning
prompt_engineering hallucination rag evaluation_perplexity""".split()}

# Example edges given in BLUEPRINT §8.10 (prerequisite -> concept).
BLUEPRINT_EDGES = [
    ("tokenization", "embeddings"), ("embeddings", "self_attention"), ("self_attention", "multi_head_attention"),
    ("multi_head_attention", "transformer_architecture"), ("positional_encoding", "transformer_architecture"),
    ("probability_softmax", "language_modeling"), ("language_modeling", "pretraining"),
    ("pretraining", "fine_tuning"), ("fine_tuning", "instruction_tuning"), ("instruction_tuning", "rlhf"),
    ("language_modeling", "decoding_strategies"), ("decoding_strategies", "sampling_temperature"),
    ("embeddings", "rag"), ("context_window", "rag"),
]


@pytest.fixture(scope="module")
def data():
    return concepts.read_yaml(concepts.taxonomy_path("llm"))


@pytest.fixture(scope="module")
def tax():
    return concepts.load_concepts("llm")


def test_ids_are_exactly_the_blueprint_ids(tax):
    assert set(tax.ids) == BLUEPRINT_IDS and len(tax.ids) == 23
    assert all(c.status == "active" and c.course_id == "llm" for c in tax.concepts)


def test_blueprint_example_edges_present(tax):
    edges = set(tax.edges)
    missing = [(p, c) for p, c in BLUEPRINT_EDGES if (f"llm.{c}", f"llm.{p}") not in edges]
    assert missing == []


def test_graph_is_acyclic_and_order_respects_prerequisites(tax):
    order = concepts.topological_order(tax.edges, tax.ids)
    pos = {c: i for i, c in enumerate(order)}
    assert sorted(order) == sorted(tax.ids)
    assert all(pos[p] < pos[c] for c, p in tax.edges)
    assert order == concepts.topological_order(list(reversed(tax.edges)), tax.ids)  # deterministic


def test_misconceptions_validate_against_this_file():
    refs = misconceptions.load_misconceptions("llm")  # A's loader checks concept refs against concepts.yaml
    assert {r.concept_id for r in refs} <= BLUEPRINT_IDS


def test_stub_graph_is_a_consistent_subset(tax):
    by_id = {c.id: set(c.prerequisites) for c in tax.concepts}
    for cid, (_, prereqs) in kstub.SAMPLE_CONCEPTS.items():
        assert cid in by_id and set(prereqs) == by_id[cid], cid


def test_file_is_marked_draft(data):
    assert data["review_status"] == "draft"  # flip only after human review


# ---- validator failure branches ---------------------------------------------------

def _mut(data, i, **changes):
    d = copy.deepcopy(data)
    d["concepts"][i].update(changes)
    return d


@pytest.mark.parametrize("i,changes,fragment", [
    (0, dict(id="llm"), "must be llm.<slug>"),
    (0, dict(id="bio.cells"), "must be llm.<slug>"),
    (0, dict(id="llm.a.b"), "must be llm.<slug>"),
    (0, dict(status="maybe"), "status must be"),
    (0, dict(name=""), "name must be a non-empty string"),
    (0, dict(owner="b"), "unknown fields"),
    (2, dict(prerequisites="llm.tokenization"), "must be a list"),
    (2, dict(prerequisites=["llm.nope"]), "unknown prerequisite"),
    (2, dict(prerequisites=["llm.tokenization", "llm.tokenization"]), "duplicate prerequisites"),
])
def test_check_rejects(data, i, changes, fragment):
    errors = concepts.check_concepts(_mut(data, i, **changes))
    assert any(fragment in e for e in errors), errors


def test_check_rejects_missing_fields_duplicates_and_bad_course(data):
    d = copy.deepcopy(data)
    del d["concepts"][0]["prerequisites"]
    assert any("missing prerequisites" in e for e in concepts.check_concepts(d))
    d = copy.deepcopy(data)
    d["concepts"].append(copy.deepcopy(d["concepts"][0]))
    assert any("duplicate id" in e for e in concepts.check_concepts(d))
    assert concepts.check_concepts({**data, "course_id": "LLM!"}) == ["invalid course_id 'LLM!'"]
    assert concepts.check_concepts({**data, "concepts": []}) == ["concepts must be a non-empty list"]


def test_check_rejects_cycle_and_self_edge(data):
    # tokenization <- embeddings already exists; adding embeddings as a prerequisite of tokenization closes a cycle
    cyc = _mut(data, 1, prerequisites=["llm.embeddings"])
    errors = concepts.check_concepts(cyc)
    assert any("prerequisite cycle" in e and "llm.embeddings" in e and "llm.tokenization" in e for e in errors)
    errors = concepts.check_concepts(_mut(data, 1, prerequisites=["llm.tokenization"]))
    assert any("prerequisite cycle" in e for e in errors)


def test_check_rejects_active_on_deprecated(data):
    d = _mut(data, 1, status="deprecated")  # tokenization deprecated, but embeddings depends on it
    assert any("depends on deprecated" in e for e in concepts.check_concepts(d))


def test_parse_raises_with_all_problems(data):
    with pytest.raises(ValueError) as e:
        concepts.parse_taxonomy(_mut(data, 0, status="x", name=""))
    assert "status must be" in str(e.value) and "name must be" in str(e.value)


def test_topological_order_and_validate_acyclic():
    assert concepts.topological_order([("b", "a"), ("c", "b"), ("c", "a")]) == ["a", "b", "c"]
    assert concepts.topological_order([], ["x", "y"]) == ["x", "y"]
    concepts.validate_acyclic([("b", "a")])
    with pytest.raises(GraphCycleError) as e:
        concepts.validate_acyclic([("b", "a"), ("c", "b"), ("a", "c"), ("d", "a")])
    cyc = e.value.cycle
    assert cyc[0] == cyc[-1] and set(cyc) == {"a", "b", "c"}  # 'd' is not part of the cycle
    with pytest.raises(GraphCycleError):
        concepts.validate_acyclic([("a", "a")])


def test_course_id_is_validated():
    with pytest.raises(ValueError):
        concepts.taxonomy_path("../etc")


def test_check_script(capsys):
    import importlib.util, pathlib
    path = pathlib.Path(concepts.__file__).resolve().parents[2] / "scripts" / "check_taxonomy.py"
    spec = importlib.util.spec_from_file_location("check_taxonomy", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.main(["--course", "llm"]) == 0
    out = capsys.readouterr().out
    assert "23 concepts" in out and "acyclic" in out and "40 active misconceptions" in out
