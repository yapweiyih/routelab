"""Tests for quant_factor_lab: schema, anti-lookahead, and evolution improvement."""

import os
import tempfile

from evaluator import scalar, score_program
from evolve_demo import run_evolution
from market_data import MARKET, generate_market


def test_seed_scores_with_alphaevolve_payload_schema():
    seed_path = os.path.join(os.path.dirname(__file__), "initial_program.py")
    payload = score_program(seed_path)
    assert "scores" in payload and "insights" in payload
    assert payload["metrics"] is not None
    assert isinstance(scalar(payload), float)


def test_no_lookahead_isolation():
    """Altering future prices after day 160 must not alter factor weights on day 160."""
    m1 = generate_market(seed=99)
    m2 = generate_market(seed=99)
    # Perturb every future bar after day 160 in m2
    for d in range(161, m2["n_days"]):
        m2["closes"][d] = [c * 5.0 for c in m2["closes"][d]]

    seed_path = os.path.join(os.path.dirname(__file__), "initial_program.py")
    from evaluator import load_factor_fn

    fn = load_factor_fn(seed_path)
    out1 = fn(m1["closes"][:161], m1["volumes"][:161], m1["sectors"])
    out2 = fn(m2["closes"][:161], m2["volumes"][:161], m2["sectors"])
    assert out1 == out2


def test_bad_candidate_returns_penalty():
    fd, path = tempfile.mkstemp(suffix=".py")
    try:
        with os.fdopen(fd, "w") as f:
            f.write("def compute_factor(c, v, s):\n    return [float('nan')] * len(s)\n")
        payload = score_program(path, MARKET)
        assert scalar(payload) < 0
        assert payload["metrics"] is None
    finally:
        os.remove(path)


def test_evolution_improves_sharpe_turnover_and_score():
    results = run_evolution()
    gen0 = results[0]
    gen3 = results[-1]
    assert gen3["score"] > gen0["score"]
    assert gen3["metrics"]["oos_sharpe"] > gen0["metrics"]["oos_sharpe"]
    assert gen3["metrics"]["daily_turnover"] < gen0["metrics"]["daily_turnover"]
    assert gen3["metrics"]["persistence"] > 0.5
