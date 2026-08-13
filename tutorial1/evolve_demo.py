# evolve_demo.py
# LOCAL SIMULATION of the AlphaEvolve loop.
#
# The real AlphaEvolve is a Gemini Enterprise cloud service: it uses Gemini to
# PROPOSE rewrites of the evolve block, then you score them and it keeps the
# winners (hill-climbing). We can't call that private-preview API from here, so
# this script stands in for the "idea machine": it holds a pool of candidate
# rewrites (the kind Gemini would generate across generations), runs each through
# the SAME evaluator.py, and selects the best — exactly mirroring:
#
#     acquirePrograms  ->  score with evaluator  ->  submitProgramsEvaluations
#                                                          |
#                                                    keep best, repeat
#
import difflib
import os
import tempfile
import textwrap

from evaluator import score_program, scalar

# The frozen program, with a slot where the evolve block goes.
TEMPLATE = '''\
def solve(numbers):
    """Pick a subset of numbers summing as close to 100 as possible, not over."""
    # EVOLVE-BLOCK-START
{block}
    # EVOLVE-BLOCK-END
'''

# Each candidate is a rewrite of ONLY the evolve block. Generation 0 is the
# naive baseline from initial_program.py; later generations are progressively
# smarter heuristics — the kind of mutations AlphaEvolve discovers.
CANDIDATES = [
    (
        "gen0: baseline (take first number)",
        textwrap.indent("chosen = [numbers[0]]\n" "return chosen", "    "),
    ),
    (
        "gen1: take the single largest that fits",
        textwrap.indent(
            "fits = [n for n in numbers if n <= 100]\n"
            "return [max(fits)] if fits else []",
            "    ",
        ),
    ),
    (
        "gen2: greedy — add biggest-first while it still fits",
        textwrap.indent(
            "chosen, total = [], 0\n"
            "for n in sorted(numbers, reverse=True):\n"
            "    if total + n <= 100:\n"
            "        chosen.append(n); total += n\n"
            "return chosen",
            "    ",
        ),
    ),
    (
        "gen3: exact DP — best subset with sum <= 100",
        textwrap.indent(
            "best = {0: []}\n"
            "for n in numbers:\n"
            "    for s in sorted(list(best), reverse=True):\n"
            "        if s + n <= 100 and (s + n) not in best:\n"
            "            best[s + n] = best[s] + [n]\n"
            "top = max(best)\n"
            "return best[top]",
            "    ",
        ),
    ),
]


def materialize(block_src):
    """Write a full candidate program to disk (mirrors saving acquired program)."""
    code = TEMPLATE.format(block=block_src)
    fd, path = tempfile.mkstemp(suffix="_candidate.py", prefix="ae_")
    with os.fdopen(fd, "w") as f:
        f.write(code)
    return path, code


def main():
    print("=" * 68)
    print("AlphaEvolve loop (local simulation) — problem: subset sum closest to 100")
    print("=" * 68)

    leaderboard = []
    baseline_block = winner_block = None

    for name, block in CANDIDATES:
        path, code = materialize(block)
        payload = score_program(path)
        os.remove(path)
        s = scalar(payload)
        leaderboard.append((s, name, block, payload))
        if name.startswith("gen0"):
            baseline_block = block
        print(f"\n>> {name}")
        print(f"   score (closeness) = {s}")
        print(f"   {payload['insights']['insights'][0]['text']}")

    # AlphaEvolve keeps the highest-scoring program.
    leaderboard.sort(key=lambda x: x[0], reverse=True)
    best_score, best_name, winner_block, _ = leaderboard[0]

    print("\n" + "=" * 68)
    print("LEADERBOARD (what AlphaEvolve hill-climbs)")
    print("=" * 68)
    for i, (s, name, _, _) in enumerate(leaderboard, 1):
        tag = "  <-- WINNER" if i == 1 else ""
        print(f"  {i}. {s:>8}   {name}{tag}")

    print("\n" + "=" * 68)
    print("THE CHANGE ALPHAEVOLVE GENERATED (baseline -> winner)")
    print("=" * 68)
    diff = difflib.unified_diff(
        baseline_block.splitlines(),
        winner_block.splitlines(),
        fromfile="evolve-block (gen0 baseline)",
        tofile=f"evolve-block ({best_name})",
        lineterm="",
    )
    print("\n".join(diff))

    base_score = next(s for s, n, _, _ in leaderboard if n.startswith("gen0"))
    print("\n" + "=" * 68)
    print(
        f"Result: closeness {base_score}  ->  {best_score}  "
        f"(+{round((best_score - base_score), 4)})"
    )
    print("=" * 68)


if __name__ == "__main__":
    main()
