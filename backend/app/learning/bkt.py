# Owner: B
"""
Bayesian Knowledge Tracing: standard four-parameter model, one skill per concept (B-022;
BLUEPRINT §8.8, D-010). Pure and deterministic.

    P(L|correct)   = P(L)(1-S) / [P(L)(1-S) + (1-P(L))G]
    P(L|incorrect) = P(L)S     / [P(L)S + (1-P(L))(1-G)]
    P(L_next)      = P(L|obs) + (1 - P(L|obs)) T

The parameters are UNCALIBRATED PROTOTYPE ASSUMPTIONS (hand-set, not fitted). Only a
`correct` verdict counts as correct; `partially_correct` counts as incorrect (D-024 #7).
Mastery is an estimated probability, not a verified measure of understanding.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

from app.contracts.mastery import mastery_state  # noqa: F401  (re-exported: the D-010 rule lives in the contract)


@dataclass(frozen=True)
class BKTParams:
    p_l0: float = 0.20
    p_transit: float = 0.10
    p_slip: float = 0.10
    p_guess_short_answer: float = 0.20
    p_guess_mcq: float = 0.25   # 4-option MCQ

    def guess(self, kind: str) -> float:
        return self.p_guess_mcq if kind == "mcq" else self.p_guess_short_answer

    def as_dict(self) -> dict:
        return {**asdict(self), "calibrated": False}


DEFAULT_PARAMS = BKTParams()


def posterior(p: float, correct: bool, *, slip: float, guess: float) -> float:
    if correct:
        num, den = p * (1 - slip), p * (1 - slip) + (1 - p) * guess
    else:
        num, den = p * slip, p * slip + (1 - p) * (1 - guess)
    return num / den if den > 0 else p


def update(p: float, correct: bool, kind: str, params: BKTParams = DEFAULT_PARAMS) -> float:
    """One observation -> P(L_next), clipped to [0, 1]."""
    post = posterior(p, correct, slip=params.p_slip, guess=params.guess(kind))
    return min(1.0, max(0.0, post + (1 - post) * params.p_transit))


def is_correct(verdict: str) -> bool:
    return verdict == "correct"
