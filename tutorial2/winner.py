"""Load the AlphaEvolve-evolved winning heuristic from a previous run.

Reads run_results.json (written by run_cloud.py), extracts result.bestCode, and imports
its solve() function. Falls back to the seed program if no winner is available.
Shared by dashboard.py and server.py.
"""
import json
import os
import tempfile

from evaluator import load_solve

HERE = os.path.dirname(__file__)


def load_winner():
    """Return (solve_fn, label, meta). Falls back to the seed if no winner was found."""
    path = os.path.join(HERE, "run_results.json")
    meta, code = {}, ""
    if os.path.exists(path):
        data = json.load(open(path))
        meta = data.get("meta", {})
        code = (data.get("result") or {}).get("bestCode") or ""
    used_seed = not code.strip()
    if used_seed:
        code = open(os.path.join(HERE, "initial_program.py")).read()
    fd, tmp = tempfile.mkstemp(suffix="_winner.py", prefix="ae_", dir=HERE)
    with os.fdopen(fd, "w") as fh:
        fh.write(code)
    try:
        solve = load_solve(tmp)
    finally:
        os.remove(tmp)
    label = ("seed heuristic (AlphaEvolve found nothing better)" if used_seed
             else "AlphaEvolve-evolved heuristic")
    return solve, label, meta
