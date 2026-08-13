"""OpenEvolve evaluator for the CVRP — the same tape measure AlphaEvolve uses.

OpenEvolve's contract is a module-level `evaluate(program_path)` that returns a dict of
metrics (higher = better) or an `EvaluationResult` carrying metrics + artifacts. We wrap
the existing `evaluator.score_program()` so BOTH engines are graded by byte-identical
maths — that is the whole point of the comparison.

Two deliberate differences from the AlphaEvolve payload:

  * Penalties are clamped to 0.0. AlphaEvolve hill-climbs on a raw scalar and copes with
    -100000; OpenEvolve bins metric values into a MAP-Elites grid, where one huge
    negative outlier would collapse every other program into a single bin.
  * The failure reason is returned as an **artifact** instead. OpenEvolve feeds artifacts
    back into the next prompt under "Previous Execution Feedback", so a candidate that
    leaves a customer unserved is told exactly that on the next attempt.

Set OE_TRACE=<path.jsonl> to record one line per evaluation; run_openevolve.py uses that
to rebuild the per-candidate score progression for its report.
"""

import json
import os
import sys
import time

sys.path.insert(
    0, os.path.dirname(os.path.abspath(__file__))
)  # evaluator runs anywhere

import evaluator  # noqa: E402  (needs the sys.path line above)

from openevolve.evaluation_result import EvaluationResult  # noqa: E402

METRIC = "score"


def _trace(record):
    """Append one evaluation to $OE_TRACE (one JSON object per line), if enabled."""
    path = os.environ.get("OE_TRACE")
    if not path:
        return
    try:
        with open(
            path, "a"
        ) as fh:  # single small write => safe across worker processes
            fh.write(json.dumps(record) + "\n")
    except OSError:
        pass  # tracing is best-effort; never fail an evaluation over it


def evaluate(program_path):
    """Score one candidate program. Returns metrics + artifacts for the feedback loop."""
    t0 = time.time()
    payload = evaluator.score_program(program_path)
    raw = evaluator.scalar(payload)
    note = payload["insights"]["insights"][0]
    ok = raw > 0  # score_program returns a big negative number for invalid programs
    score = raw if ok else 0.0

    try:
        code = open(program_path).read()
    except OSError:
        code = ""
    _trace({"t": t0, "score": score, "valid": ok, "code": code, "note": note["text"]})

    return EvaluationResult(
        # `combined_score` is the value OpenEvolve ranks and early-stops on.
        metrics={METRIC: score, "combined_score": score, "valid": 1.0 if ok else 0.0},
        artifacts={
            "verification": note["text"],
            "status": "ok" if ok else f"REJECTED ({note['label']})",
        },
    )


if __name__ == "__main__":
    seed = os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "initial_program.py"
    )
    res = evaluate(sys.argv[1] if len(sys.argv) > 1 else seed)
    print("metrics:", res.metrics)
    print("artifacts:", res.artifacts)
