# Owner: B
"""eval.bench.tau_calibrate threshold choice (offline, synthetic scores)."""
from eval.bench import tau_calibrate as tc


def rows(*specs):
    return [{"id": f"r{n}", "in_scope": ins, "scores": list(sc)} for n, (ins, sc) in enumerate(specs)]


def test_rule_matches_assess_sufficiency():
    from app.knowledge.grounding import assess_sufficiency
    for sc in ([0.8, 0.7, 0.4], [0.8, 0.4, 0.3], [0.5, 0.5], []):
        assert tc.sufficient(sc, 0.6, 0.5) == assess_sufficiency(sc, tau1=0.6, tau2=0.5)[0]


def test_separable_scores_pick_midpoints_with_no_errors():
    r = rows((True, [0.80, 0.75]), (True, [0.70, 0.66]), (False, [0.50, 0.48]), (False, [0.58, 0.40]))
    c = tc.choose(r)
    assert c["separable_on_top_score"] and c["tau1"] == 0.64 and c["tau2"] <= c["tau1"]
    assert c["in_scope_not_grounded"] == [] and c["out_of_scope_grounded"] == []


def test_overlap_is_reported_and_out_of_scope_errors_cost_double():
    # r1 (in scope) is dominated by r2 (out of scope): no threshold separates them
    r = rows((True, [0.80, 0.78]), (True, [0.64, 0.62]), (False, [0.70, 0.68]), (False, [0.47, 0.46]))
    c = tc.choose(r)
    assert not c["separable_on_top_score"]
    assert c["out_of_scope_grounded"] == [] and c["in_scope_not_grounded"] == ["r1"] and c["cost"] == 1
    assert tc.errors(r, 0.60, 0.50)["out_of_scope_grounded"] == ["r2"]
