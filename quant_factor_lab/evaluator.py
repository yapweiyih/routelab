"""Honest local backtest judge for Alpha Factor Discovery.

Runs entirely inside the fund's own boundary. Market data, portfolio weights,
and risk penalties never leave the machine — only candidate code comes in and
numeric scores go out.

Return shape matches AlphaEvolve's `submitProgramsEvaluations` schema:
  {"scores":   {"scores":   [{"metric": "score", "score": <float>}]},
   "insights": {"insights": [{"label": <str>,    "text":  <str>}]}}
"""

import importlib.util
import math

import market_data

METRIC = "score"
COST_BPS = 10.0  # 10 bps round-trip transaction cost penalty per unit turnover


def load_factor_fn(program_path):
    spec = importlib.util.spec_from_file_location("factor_candidate", program_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.compute_factor


def _penalty(reason, score=-100.0):
    return {
        "scores": {"scores": [{"metric": METRIC, "score": score}]},
        "insights": {"insights": [{"label": "validation", "text": reason}]},
        "metrics": None,
    }


def _pearson(xs, ys):
    n = len(xs)
    mx = sum(xs) / n
    my = sum(ys) / n
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    dx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    dy = math.sqrt(sum((y - my) ** 2 for y in ys))
    if dx < 1e-12 or dy < 1e-12:
        return 0.0
    return num / (dx * dy)


def _to_active_weights(raw_scores):
    """Convert raw factor scores to dollar-neutral, unit-gross active weights."""
    n = len(raw_scores)
    mean = sum(raw_scores) / n
    centered = [x - mean for x in raw_scores]
    l1 = sum(abs(x) for x in centered)
    if l1 < 1e-12:
        return [0.0] * n
    return [x / l1 for x in centered]


def _evaluate_window(fn, market, start_day, end_day):
    """Run strict no-lookahead daily simulation over [start_day, end_day - 1)."""
    closes = market["closes"]
    volumes = market["volumes"]
    returns = market["returns"]
    idx_ret = market["index_returns"]
    sectors = market["sectors"]
    n = market["n_assets"]

    ics = []
    net_rets = []
    turnovers = []
    prev_w = [0.0] * n

    for t in range(start_day, end_day - 1):
        # Strictly slice history up to day t so candidate cannot read t+1
        c_slice = closes[: t + 1]
        v_slice = volumes[: t + 1]
        raw = fn(c_slice, v_slice, sectors)
        if not isinstance(raw, list) or len(raw) != n:
            raise ValueError(f"Expected list of length {n}, got {type(raw)}")
        if any(not isinstance(x, (int, float)) or math.isnan(x) or math.isinf(x) for x in raw):
            raise ValueError("Factor returned NaN, Inf, or non-numeric value")

        w = _to_active_weights(raw)
        next_excess = [returns[t + 1][i] - idx_ret[t + 1] for i in range(n)]

        ic = _pearson(raw, next_excess)
        gross_ret = sum(w[i] * next_excess[i] for i in range(n))
        to = sum(abs(w[i] - prev_w[i]) for i in range(n))
        net_ret = gross_ret - to * (COST_BPS / 10_000.0)

        ics.append(ic)
        net_rets.append(net_ret)
        turnovers.append(to)
        prev_w = w

    mean_ic = sum(ics) / len(ics)
    mean_r = sum(net_rets) / len(net_rets)
    var_r = sum((r - mean_r) ** 2 for r in net_rets) / max(1, len(net_rets) - 1)
    std_r = math.sqrt(var_r)
    sharpe = (mean_r / std_r) * math.sqrt(252.0) if std_r > 1e-12 else 0.0
    avg_to = sum(turnovers) / len(turnovers)
    return {
        "ic": mean_ic,
        "sharpe": sharpe,
        "turnover": avg_to,
        "daily_returns": net_rets,
    }


def score_program(program_path, market=None):
    """Evaluate a candidate alpha factor on out-of-sample return, cost, and persistence."""
    market = market or market_data.MARKET
    try:
        fn = load_factor_fn(program_path)
    except Exception as e:
        return _penalty(f"import error: {e}")

    try:
        split1 = _evaluate_window(
            fn, market, market_data.IN_SAMPLE_END, market_data.OOS_SPLIT1_END
        )
        split2 = _evaluate_window(
            fn, market, market_data.OOS_SPLIT1_END, market_data.OOS_SPLIT2_END
        )
    except Exception as e:
        return _penalty(f"runtime/validation error: {e}")

    oos_ic = (split1["ic"] + split2["ic"]) / 2.0
    all_rets = split1["daily_returns"] + split2["daily_returns"]
    mean_r = sum(all_rets) / len(all_rets)
    std_r = math.sqrt(sum((r - mean_r) ** 2 for r in all_rets) / max(1, len(all_rets) - 1))
    oos_sharpe = (mean_r / std_r) * math.sqrt(252.0) if std_r > 1e-12 else 0.0
    avg_turnover = (split1["turnover"] + split2["turnover"]) / 2.0

    # Persistence / Longevity: reward signals that stay positive in BOTH OOS halves
    if split1["ic"] <= 0 or split2["ic"] <= 0:
        persistence = 0.0
    else:
        persistence = min(split1["ic"], split2["ic"]) / max(split1["ic"], split2["ic"])

    # Composite objective AlphaEvolve hill-climbs:
    # Rewards net OOS Sharpe, OOS IC, and persistence; penalizes high daily turnover.
    composite = round(
        oos_sharpe + 6.0 * oos_ic + 1.5 * persistence - 1.2 * avg_turnover, 4
    )

    metrics = {
        "score": composite,
        "oos_sharpe": round(oos_sharpe, 2),
        "oos_ic": round(oos_ic, 4),
        "ic_split1": round(split1["ic"], 4),
        "ic_split2": round(split2["ic"], 4),
        "persistence": round(persistence, 3),
        "daily_turnover": round(avg_turnover, 3),
    }

    summary = (
        f"score={composite} | OOS Sharpe={metrics['oos_sharpe']} | "
        f"OOS IC={metrics['oos_ic']} (S1={metrics['ic_split1']}, S2={metrics['ic_split2']}) | "
        f"Persistence={metrics['persistence']} | Turnover={metrics['daily_turnover']}"
    )

    return {
        "scores": {"scores": [{"metric": METRIC, "score": composite}]},
        "insights": {"insights": [{"label": "backtest", "text": summary}]},
        "metrics": metrics,
    }


def scalar(payload):
    return payload["scores"]["scores"][0]["score"]


if __name__ == "__main__":
    import os

    seed_path = os.path.join(os.path.dirname(__file__), "initial_program.py")
    res = score_program(seed_path)
    print(res["insights"]["insights"][0]["text"])
