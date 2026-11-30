"""Local simulation of the AlphaEvolve Alpha-Factor Discovery loop.

Mirrors the exact Gemini Enterprise AlphaEvolve workflow:
  acquirePrograms -> local evaluator.py -> submitProgramsEvaluations -> keep winners

Runs offline with zero cloud auth so you can verify the backtest judge and
demonstrate how evolutionary mutations improve OOS Sharpe, IC, turnover, and
factor persistence across time splits.
"""

import difflib
import json
import os
import tempfile
import textwrap

from evaluator import scalar, score_program

TEMPLATE = '''\
import math


def compute_factor(closes, volumes, sectors):
    """Score every asset using ONLY historical data up to the latest bar."""
    # EVOLVE-BLOCK-START
{block}
    # EVOLVE-BLOCK-END
'''

CANDIDATES = [
    (
        "gen0",
        "Baseline: raw 5-day momentum",
        textwrap.indent(
            "n = len(closes[-1])\n"
            "if len(closes) < 6:\n"
            "    return [0.0] * n\n"
            "return [closes[-1][i] / closes[-6][i] - 1.0 for i in range(n)]",
            "    ",
        ),
    ),
    (
        "gen1",
        "Volatility-scaled 20-day momentum",
        textwrap.indent(
            "n = len(closes[-1])\n"
            "if len(closes) < 22:\n"
            "    return [0.0] * n\n"
            "out = []\n"
            "for i in range(n):\n"
            "    ret20 = closes[-1][i] / closes[-21][i] - 1.0\n"
            "    daily = [closes[-k][i] / closes[-k - 1][i] - 1.0 for k in range(1, 21)]\n"
            "    vol = math.sqrt(sum(r * r for r in daily) / len(daily)) + 1e-6\n"
            "    out.append(ret20 / vol)\n"
            "return out",
            "    ",
        ),
    ),
    (
        "gen2",
        "Sector-neutral trend skipping 1-day reversal",
        textwrap.indent(
            "n = len(closes[-1])\n"
            "if len(closes) < 24:\n"
            "    return [0.0] * n\n"
            "raw = []\n"
            "for i in range(n):\n"
            "    ret = closes[-2][i] / closes[-22][i] - 1.0\n"
            "    daily = [closes[-k][i] / closes[-k - 1][i] - 1.0 for k in range(1, 21)]\n"
            "    vol = math.sqrt(sum(r * r for r in daily) / len(daily)) + 1e-6\n"
            "    raw.append(ret / vol)\n"
            "sec_sums, sec_cnts = {}, {}\n"
            "for i, s in enumerate(sectors):\n"
            "    sec_sums[s] = sec_sums.get(s, 0.0) + raw[i]\n"
            "    sec_cnts[s] = sec_cnts.get(s, 0) + 1\n"
            "return [raw[i] - sec_sums[sectors[i]] / sec_cnts[sectors[i]] for i in range(n)]",
            "    ",
        ),
    ),
    (
        "gen3",
        "EMA-smoothed multi-horizon sector-neutral alpha",
        textwrap.indent(
            "n = len(closes[-1])\n"
            "if len(closes) < 32:\n"
            "    return [0.0] * n\n"
            "# Blend 12d + 24d vol-scaled trends with 4-bar decay to cut turnover\n"
            "accum = [0.0] * n\n"
            "for lag in range(4):\n"
            "    t = len(closes) - 1 - lag\n"
            "    snap = []\n"
            "    for i in range(n):\n"
            "        r_short = closes[t - 1][i] / closes[t - 13][i] - 1.0\n"
            "        r_long = closes[t - 1][i] / closes[t - 25][i] - 1.0\n"
            "        daily = [closes[t - k][i] / closes[t - k - 1][i] - 1.0 for k in range(1, 21)]\n"
            "        vol = math.sqrt(sum(r * r for r in daily) / len(daily)) + 1e-6\n"
            "        snap.append((0.45 * r_short + 0.55 * r_long) / vol)\n"
            "    sec_sums, sec_cnts = {}, {}\n"
            "    for i, s in enumerate(sectors):\n"
            "        sec_sums[s] = sec_sums.get(s, 0.0) + snap[i]\n"
            "        sec_cnts[s] = sec_cnts.get(s, 0) + 1\n"
            "    w = 0.72 ** lag\n"
            "    for i in range(n):\n"
            "        accum[i] += w * (snap[i] - sec_sums[sectors[i]] / sec_cnts[sectors[i]])\n"
            "return accum",
            "    ",
        ),
    ),
]


def materialize(block_src):
    code = TEMPLATE.format(block=block_src)
    fd, path = tempfile.mkstemp(suffix="_factor.py", prefix="ae_quant_")
    with os.fdopen(fd, "w") as f:
        f.write(code)
    return path, code


def run_evolution():
    results = []
    for gen_id, title, block in CANDIDATES:
        path, _ = materialize(block)
        try:
            payload = score_program(path)
        finally:
            os.remove(path)
        results.append(
            {
                "id": gen_id,
                "title": title,
                "score": scalar(payload),
                "metrics": payload["metrics"],
                "summary": payload["insights"]["insights"][0]["text"],
                "block": textwrap.dedent(block),
            }
        )
    return results


def main():
    print("=" * 76)
    print("AlphaEvolve Quant Factor Lab (local simulation) — Index-Enhanced Alpha")
    print("=" * 76)

    results = run_evolution()
    for r in results:
        print(f"\n>> {r['id']}: {r['title']}")
        print(f"   {r['summary']}")

    ranked = sorted(results, key=lambda x: x["score"], reverse=True)
    winner = ranked[0]
    baseline = results[0]

    print("\n" + "=" * 76)
    print("LEADERBOARD (ranked by composite score: Net Sharpe + IC + Persistence - Turnover)")
    print("=" * 76)
    for rank, r in enumerate(ranked, 1):
        m = r["metrics"]
        tag = "  <-- WINNER" if rank == 1 else ""
        print(
            f"  {rank}. score={r['score']:>6.2f} | Sharpe={m['oos_sharpe']:>5.2f} | "
            f"IC={m['oos_ic']:>6.4f} | Persist={m['persistence']:>5.3f} | "
            f"TO={m['daily_turnover']:>5.3f} | {r['id']}{tag}"
        )

    print("\n" + "=" * 76)
    print(f"DIFF ({baseline['id']} -> {winner['id']})")
    print("=" * 76)
    diff = difflib.unified_diff(
        baseline["block"].splitlines(),
        winner["block"].splitlines(),
        fromfile="evolve-block (gen0 baseline)",
        tofile=f"evolve-block ({winner['id']})",
        lineterm="",
    )
    print("\n".join(diff))

    out_path = os.path.join(os.path.dirname(__file__), "demo_results.json")
    with open(out_path, "w") as f:
        json.dump(results, f, indent=2)
    print(f"\nWrote {out_path}")


if __name__ == "__main__":
    main()
