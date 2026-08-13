"""Run the CVRP demo on OpenEvolve — the open-source AlphaEvolve.

The counterpart to run_cloud.py. Same seed program, same evaluator, same problem brief;
the only thing that changes is the engine driving the search:

  run_cloud.py       Google Gemini Enterprise (discoveryengine v1alpha) — hosted service,
                     you POST candidates' scores back to a cloud experiment.
  run_openevolve.py  OpenEvolve (pip install openevolve) — a local library that talks to
                     any OpenAI-compatible endpoint and keeps a MAP-Elites archive of
                     diverse programs across several islands.

Both write the same run schema, so report.py renders both and the dashboard can put the
two evolved heuristics side by side with OR-Tools.

Run:  uv run python run_openevolve.py [--iterations N] [--model NAME]

Needs an OpenAI-compatible LLM endpoint. Put these in ../.env:
  OPENEVOLVE_API_KEY=...        (required)
  OPENEVOLVE_API_BASE=https://generativelanguage.googleapis.com/v1beta/openai/
  OPENEVOLVE_MODEL=gemini-3.6-flash
"""

import argparse
import difflib
import json
import os
import shutil
import sys
import time

import report
from evaluator import score_program, scalar

HERE = os.path.dirname(os.path.abspath(__file__))
SEED_PATH = os.path.join(HERE, "initial_program.py")
CONFIG_PATH = os.path.join(HERE, "openevolve_config.yaml")
EVALUATOR_PATH = os.path.join(HERE, "openevolve_evaluator.py")
RESULTS_PATH = os.path.join(HERE, "openevolve_results.json")
REPORT_PATH = os.path.join(HERE, "openevolve_report.html")
OUTPUT_DIR = os.path.join(HERE, "openevolve_output")
TRACE_PATH = os.path.join(OUTPUT_DIR, "trace.jsonl")

METRIC = "score"
DEFAULT_API_BASE = "https://generativelanguage.googleapis.com/v1beta/openai/"
DEFAULT_MODEL = "gemini-3.6-flash"

PROBLEM = (
    "Capacitated Vehicle Routing: evolve solve(instance) to route a fleet through all "
    "customers with minimum total distance, respecting vehicle capacity."
)
METRIC_DESC = (
    "score = mean(NN_dist / (NN_dist + route_dist)); 0.5 = matches nearest-neighbour, "
    "higher = shorter routes"
)


def load_env():
    """Load ../.env into os.environ (without clobbering real env vars)."""
    path = os.path.join(HERE, "..", ".env")
    if not os.path.exists(path):
        return
    with open(path) as f:
        for line in f:
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.strip().split("=", 1)
                os.environ.setdefault(k, v)


def read_trace():
    """Rebuild the per-candidate score progression from the evaluator's trace file."""
    if not os.path.exists(TRACE_PATH):
        return []
    rows = []
    with open(TRACE_PATH) as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    pass  # a torn line from concurrent workers — skip it
    rows.sort(key=lambda r: r["t"])
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument(
        "--iterations",
        type=int,
        default=None,
        help="candidates to generate (overrides the YAML max_iterations)",
    )
    ap.add_argument(
        "--model", default=None, help="model name (overrides OPENEVOLVE_MODEL)"
    )
    ap.add_argument("--api-base", default=None, help="OpenAI-compatible endpoint URL")
    ap.add_argument(
        "--keep-output",
        action="store_true",
        help="keep openevolve_output/ (checkpoints, logs) from a previous run",
    )
    args = ap.parse_args()

    load_env()
    if args.model:
        os.environ["OPENEVOLVE_MODEL"] = args.model
    if args.api_base:
        os.environ["OPENEVOLVE_API_BASE"] = args.api_base
    os.environ.setdefault("OPENEVOLVE_API_BASE", DEFAULT_API_BASE)
    os.environ.setdefault("OPENEVOLVE_MODEL", DEFAULT_MODEL)

    if not os.environ.get("OPENEVOLVE_API_KEY"):
        sys.exit(
            "OPENEVOLVE_API_KEY is not set.\n"
            "OpenEvolve runs locally but still needs an LLM. Add to .env:\n"
            "  OPENEVOLVE_API_KEY=<your key>\n"
            f"  OPENEVOLVE_API_BASE={DEFAULT_API_BASE}\n"
            f"  OPENEVOLVE_MODEL={DEFAULT_MODEL}\n"
            "Any OpenAI-compatible endpoint works (Gemini, OpenAI, Ollama, vLLM…)."
        )

    model = os.environ["OPENEVOLVE_MODEL"]
    api_base = os.environ["OPENEVOLVE_API_BASE"]

    print("#" * 74)
    print("# OpenEvolve run — Capacitated Vehicle Routing (CVRP) heuristic")
    print(f"# model={model}  endpoint={api_base}")
    print("#" * 74)

    # 1. baseline: score the seed with the very same evaluator
    seed_code = open(SEED_PATH).read()
    seed_payload = score_program(SEED_PATH)
    seed_score = scalar(seed_payload)
    print(f"\n### STEP 1 — score the seed program locally")
    print(f"  seed evolve-block:\n{report.evolve_block(seed_code)}")
    print(f"  seed baseline {METRIC} = {seed_score}")

    # 2. fresh output dir + trace file (the evaluator appends one line per candidate)
    if os.path.exists(OUTPUT_DIR) and not args.keep_output:
        shutil.rmtree(OUTPUT_DIR)
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    if os.path.exists(TRACE_PATH):
        os.remove(TRACE_PATH)
    os.environ["OE_TRACE"] = TRACE_PATH

    # 3. evolve
    from openevolve import run_evolution  # imported late: needs OPENEVOLVE_API_KEY set
    from openevolve.config import Config

    # OpenEvolve resolves ${VAR} for api_key only, so point the endpoint + model at what
    # .env / the CLI flags asked for ourselves.
    cfg = Config.from_yaml(CONFIG_PATH)
    cfg.llm.api_base = api_base
    for mc in cfg.llm.models + cfg.llm.evaluator_models:
        mc.api_base = api_base
        mc.name = model

    print(
        f"\n### STEP 2 — evolve (MAP-Elites over islands; artifacts feed the next prompt)"
    )
    print(
        f"  iterations={args.iterations or cfg.max_iterations} "
        f"islands={cfg.database.num_islands} population={cfg.database.population_size}"
    )
    t0 = time.time()
    result = run_evolution(
        initial_program=SEED_PATH,
        evaluator=EVALUATOR_PATH,
        config=cfg,
        iterations=args.iterations,
        output_dir=OUTPUT_DIR,
        cleanup=False,
    )
    elapsed = time.time() - t0

    # 4. rebuild the step-by-step story from the trace
    print(f"\n### STEP 3 — results  ({elapsed:.0f}s)")
    rows = read_trace()
    # OpenEvolve scores the initial program once before mutating it, so the first trace
    # row is the seed, not a candidate. Drop it: report.py already renders the seed as
    # its own card, and this keeps "5 candidates" meaning the same thing here as in the
    # AlphaEvolve run.
    seed_reevals = 0
    if rows and rows[0]["code"].strip() == seed_code.strip():
        rows.pop(0)
        seed_reevals = 1

    steps = []
    for i, r in enumerate(rows, 1):
        steps.append(
            {
                "n": i,
                "t": int(r["t"] - t0),
                "score": round(r["score"], 4),
                "code": r["code"],
                "block": report.evolve_block(r["code"]),
                "valid": r["valid"],
                "sub": f"t+{int(r['t'] - t0)}s · {'ok' if r['valid'] else 'rejected (infeasible)'}",
                "insight": r["note"],
            }
        )

    best_code = result.best_code or seed_code
    best_score = round(max(result.best_score, 0.0), 4)
    diff = "\n".join(
        difflib.unified_diff(
            seed_code.splitlines(),
            best_code.splitlines(),
            fromfile="seed",
            tofile="winner",
            lineterm="",
        )
    )

    run = {
        "meta": {
            "engine": "openevolve",
            "model": model,
            "apiBase": api_base,
            "maxPrograms": args.iterations,
            "problem": PROBLEM,
            "metric": METRIC_DESC,
            "runner": "run_openevolve.py",
            "resultsFile": "openevolve_results.json",
            "elapsedSeconds": round(elapsed, 1),
        },
        "seed": {
            "code": seed_code,
            "block": report.evolve_block(seed_code),
            "score": seed_score,
            "insight": seed_payload["insights"]["insights"][0]["text"],
        },
        "steps": steps,
        "result": {
            "bestScore": best_score,
            "bestCode": best_code,
            "bestBlock": report.evolve_block(best_code),
            "diff": diff,
            "metrics": result.metrics,
            "programCount": len(steps),
            "stats": {"evaluatedCandidatesCount": len(steps)},
        },
    }

    valid = [s for s in steps if s["valid"]]
    print(
        f"  candidates evaluated: {len(steps)}  ({len(valid)} feasible, "
        f"{len(steps) - len(valid)} rejected)"
        + (f"  [+{seed_reevals} seed re-evaluation]" if seed_reevals else "")
    )
    for s in sorted(steps, key=lambda s: -s["score"])[:5]:
        print(f"    {METRIC}={s['score']}  candidate #{s['n']}")
    print(
        f"\n  seed {seed_score} → best {best_score}  (+{round(best_score - seed_score, 4)})"
    )
    print("\n  === WINNING EVOLVED PROGRAM ===")
    print(run["result"]["bestBlock"])

    with open(RESULTS_PATH, "w") as fh:
        json.dump(run, fh, indent=2)
    with open(REPORT_PATH, "w") as fh:
        fh.write(report.render_html(run, brand="openevolve", metric=METRIC))
    print(
        f"\n  wrote {os.path.basename(RESULTS_PATH)} and {os.path.basename(REPORT_PATH)}"
    )
    print("  restart server.py to pick the new heuristic up in the UI")


if __name__ == "__main__":
    main()
