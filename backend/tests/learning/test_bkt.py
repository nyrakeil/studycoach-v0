# Owner: B
"""B-022: BKT update equations with worked numbers (BLUEPRINT §8.8; uncalibrated prototype parameters)."""
import pytest

from app.learning import bkt


def test_worked_examples_short_answer():
    # correct: 0.2*0.9 / (0.18 + 0.8*0.2) = 0.18/0.34 = 0.52941; + (1-0.52941)*0.1 = 0.57647
    assert bkt.update(0.2, True, "short_answer") == pytest.approx(0.576470588, abs=1e-9)
    # incorrect: 0.2*0.1 / (0.02 + 0.8*0.8) = 0.02/0.66 = 0.030303; + 0.969697*0.1 = 0.127273
    assert bkt.update(0.2, False, "short_answer") == pytest.approx(0.127272727, abs=1e-9)


def test_mcq_uses_higher_guess_rate():
    # correct MCQ is weaker evidence than correct short answer
    assert bkt.update(0.2, True, "mcq") < bkt.update(0.2, True, "short_answer")
    assert bkt.update(0.2, True, "mcq") == pytest.approx(0.18 / (0.18 + 0.8 * 0.25) * 0.9 + 0.1, abs=1e-9)


def test_three_correct_answers_reach_mastery_threshold():
    p = 0.2
    trace = []
    for _ in range(3):
        p = bkt.update(p, True, "short_answer")
        trace.append(round(p, 4))
    assert trace == [0.5765, 0.8737, 0.972]
    assert bkt.mastery_state(p, 3, 3) == "mastered"
    assert bkt.mastery_state(trace[1], 2, 2) == "insufficient_evidence"


def test_bounds_and_degenerate_inputs():
    assert 0.0 <= bkt.update(0.0, False, "short_answer") <= 1.0
    assert bkt.update(1.0, False, "short_answer") == pytest.approx(1.0)
    assert bkt.posterior(0.5, True, slip=0.0, guess=0.0) == 1.0
    assert bkt.posterior(0.0, True, slip=1.0, guess=0.0) == 0.0  # den = 0 -> unchanged


def test_partial_counts_as_incorrect_and_params_are_flagged_uncalibrated():
    assert bkt.is_correct("correct") and not bkt.is_correct("partially_correct") and not bkt.is_correct("incorrect")
    assert bkt.DEFAULT_PARAMS.as_dict()["calibrated"] is False
