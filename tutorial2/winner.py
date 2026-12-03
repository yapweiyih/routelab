"""Load the winning evolved heuristic from a previous AlphaEvolve run.

    run_cloud.py -> run_results.json (Google AlphaEvolve)

Reads result.bestCode and imports its solve() function, falling back to the
seed program when AlphaEvolve hasn't been run yet — so the UI always has something to
show. Shared by vizdata.py and server.py.
"""

import json
import os
import tempfile

from evaluator import load_solve

HERE = os.path.dirname(__file__)

ENGINES = {
    "alphaevolve": {
        "results": "run_results.json",
        "name": "AlphaEvolve",
        "prefix": "ae_",
    },
}


def load_engine(engine="alphaevolve"):
    """Return (solve_fn, label, meta) for AlphaEvolve, falling back to the seed."""
    spec = ENGINES[engine]
    path = os.path.join(HERE, spec["results"])
    meta, code = {}, ""
    if os.path.exists(path):
        data = json.load(open(path))
        meta = data.get("meta", {})
        code = (data.get("result") or {}).get("bestCode") or ""
    used_seed = not code.strip()
    if used_seed:
        code = open(os.path.join(HERE, "initial_program.py")).read()
    fd, tmp = tempfile.mkstemp(suffix="_winner.py", prefix=spec["prefix"], dir=HERE)
    with os.fdopen(fd, "w") as fh:
        fh.write(code)
    try:
        solve = load_solve(tmp)
    finally:
        os.remove(tmp)
    label = (
        f"seed heuristic ({spec['name']} has not been run yet)"
        if used_seed
        else f"{spec['name']}-evolved heuristic"
    )
    meta = {**meta, "usedSeed": used_seed}
    return solve, label, meta


def load_winner():
    """Backwards-compatible alias for the AlphaEvolve winner."""
    return load_engine("alphaevolve")
