# backend/tests/intelligence/test_policy.py
"""A-020: one test per policy branch (PROJECT_BLUEPRINT §7.1) plus precedence."""
import pytest

from app.contracts.common import ConceptRef
from app.contracts.diagnosis import DiagnosisResult
from app.contracts.mastery import MasteryEstimate
from app.contracts.orchestration import PolicySignals
from app.intelligence.policy import select

CONFIRMED = DiagnosisResult(status="confirmed", concept_id="llm.sdpa",
                            misconception_id="llm.sdpa.scaling_for_efficiency", confidence=0.9, rationale="r")
LOW = DiagnosisResult(status="low_confidence", concept_id="llm.sdpa", confidence=0.4, rationale="r")
UNCLASSIFIED = DiagnosisResult(status="unclassified", concept_id="llm.sdpa", confidence=0.7, rationale="r")
NO_ERROR = DiagnosisResult(status="no_error", concept_id="llm.sdpa", confidence=0.95, rationale="r")
MASTERED = MasteryEstimate(concept_id="llm.sdpa", p_mastery=0.9, n_observations=4, distinct_items=3, state="mastered")
LEARNING = MasteryEstimate(concept_id="llm.sdpa", p_mastery=0.5, n_observations=4, distinct_items=3, state="learning")
WEAK = [ConceptRef(concept_id="llm.softmax", name="Softmax")]


def sig(**kw):
    base = dict(failure=False, grounding_sufficient=True, diagnosis=CONFIRMED, misconception_count=1,
                concept_mastery=LEARNING, weak_prerequisites=[], answer_correct=False)
    base.update(kw)
    return PolicySignals(**base)


@pytest.mark.parametrize("name,signals,expected_type,target", [
    ("failure", sig(failure=True), "error", None),
    ("ungrounded", sig(grounding_sufficient=False), "ungrounded", None),
    ("low_confidence", sig(diagnosis=LOW), "clarify", "llm.sdpa"),
    ("unclassified", sig(diagnosis=UNCLASSIFIED), "general_feedback", "llm.sdpa"),
    ("weak_prerequisite", sig(weak_prerequisites=WEAK), "prerequisite_remediation", "llm.softmax"),
    ("repeated", sig(misconception_count=2), "targeted_contrast", "llm.sdpa"),
    ("repeated_many", sig(misconception_count=5), "targeted_contrast", "llm.sdpa"),
    ("mastered_correct", sig(diagnosis=NO_ERROR, answer_correct=True, concept_mastery=MASTERED), "advance", "llm.sdpa"),
    ("first_confirmed", sig(), "explain_and_check", "llm.sdpa"),
    ("correct_not_mastered", sig(diagnosis=NO_ERROR, answer_correct=True), "explain_and_check", "llm.sdpa"),
    ("no_answer", sig(diagnosis=None, answer_correct=None, concept_mastery=None), "explain_and_check", None),
    ("mastered_but_incorrect", sig(concept_mastery=MASTERED, answer_correct=False), "explain_and_check", "llm.sdpa"),
])
def test_branch(name, signals, expected_type, target):
    out = select(signals)
    assert out.type == expected_type, name
    assert out.target_concept_id == target, name
    assert out.reason


@pytest.mark.parametrize("signals,expected_type", [
    # failure beats everything
    (sig(failure=True, grounding_sufficient=False, diagnosis=LOW, weak_prerequisites=WEAK), "error"),
    # ungrounded beats diagnosis outcomes
    (sig(grounding_sufficient=False, diagnosis=LOW), "ungrounded"),
    # low confidence beats weak prerequisite and repetition
    (sig(diagnosis=LOW, weak_prerequisites=WEAK, misconception_count=3), "clarify"),
    # weak prerequisite beats repetition and advance
    (sig(weak_prerequisites=WEAK, misconception_count=3), "prerequisite_remediation"),
    (sig(diagnosis=NO_ERROR, answer_correct=True, concept_mastery=MASTERED, weak_prerequisites=WEAK),
     "prerequisite_remediation"),
    # repetition counts only for confirmed diagnoses
    (sig(diagnosis=NO_ERROR, misconception_count=3), "explain_and_check"),
])
def test_precedence(signals, expected_type):
    assert select(signals).type == expected_type


def test_deterministic():
    s = sig(misconception_count=2)
    assert select(s) == select(s)
