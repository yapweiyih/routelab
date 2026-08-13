"""Builds the 4-way comparison data the Dashboard tab renders.

Runs Naive / OR-Tools / AlphaEvolve / OpenEvolve on the shared cvrp.INSTANCES and folds
in each engine's evolution history (run_results.json, openevolve_results.json). An engine
that hasn't been run yet falls back to the seed heuristic, so this always produces data.
Used by server.py.
"""

import copy
import json
import os
import time

import cvrp
import baseline_ortools
import initial_program
from winner import ENGINES, load_engine

HERE = os.path.dirname(__file__)

# Engines whose evolution history the dashboard charts, in display order.
EVOLVERS = ("alphaevolve", "openevolve")
METHODS = ("naive", "ortools") + EVOLVERS


def _run(solve):
    out = []
    for inst in cvrp.INSTANCES:
        t0 = time.perf_counter()
        try:
            routes = solve(copy.deepcopy(inst))
            rt = (time.perf_counter() - t0) * 1000
            ok, _ = cvrp.feasible(routes, inst)
            dist = cvrp.total_distance(routes, inst["coords"]) if ok else None
        except Exception:
            routes, rt, ok, dist = [], (time.perf_counter() - t0) * 1000, False, None
        out.append(
            {
                "routes": routes,
                "distance": dist,
                "runtime_ms": rt,
                "feasible": ok,
                "vehicles": len([r for r in routes if r]),
            }
        )
    return out


def _history(engine, meta):
    """The score-progression + winning code for one evolution engine."""
    path = os.path.join(HERE, ENGINES[engine]["results"])
    rr = json.load(open(path)) if os.path.exists(path) else {}
    result, steps, seed = rr.get("result", {}), rr.get("steps", []), rr.get("seed", {})
    return {
        "model": meta.get("model", "—"),
        "usedSeed": meta.get("usedSeed", True),
        "seedScore": seed.get("score"),
        "steps": [
            {"n": s["n"], "score": s["score"], "t": s.get("t", 0)} for s in steps
        ],
        "bestScore": result.get("bestScore"),
        "bestBlock": result.get("bestBlock", ""),
        "diff": result.get("diff", ""),
        "candidates": result.get("stats", {}).get("evaluatedCandidatesCount"),
        "inputTokens": result.get("stats", {}).get("inputTokenCount"),
        "outputTokens": result.get("stats", {}).get("outputTokenCount"),
    }


def build_data():
    solvers, metas = {"naive": initial_program.solve}, {}
    for engine in EVOLVERS:
        solvers[engine], _label, metas[engine] = load_engine(engine)

    methods = {k: _run(fn) for k, fn in solvers.items()}
    ort = baseline_ortools.run_all(time_limit_s=2)
    methods["ortools"] = [
        {
            "routes": r["routes"],
            "distance": r["distance"],
            "runtime_ms": r["runtime"] * 1000,
            "feasible": r["feasible"],
            "vehicles": r["num_vehicles_used"],
        }
        for r in ort
    ]

    instances = []
    for i, inst in enumerate(cvrp.INSTANCES):
        instances.append(
            {
                "name": inst["name"],
                "N": len(inst["coords"]) - 1,
                "K": inst["num_vehicles"],
                "Q": inst["capacity"],
                "coords": [[round(x, 2), round(y, 2)] for x, y in inst["coords"]],
                "demands": inst["demands"],
                "ref": round(cvrp.REF[inst["name"]], 1),
                "methods": {
                    m: {
                        **methods[m][i],
                        "distance": (
                            round(methods[m][i]["distance"], 1)
                            if methods[m][i]["distance"]
                            else None
                        ),
                        "runtime_ms": round(methods[m][i]["runtime_ms"], 3),
                    }
                    for m in methods
                },
            }
        )

    def summary(m):
        tot = sum(x["methods"][m]["distance"] or 0 for x in instances)
        tms = sum(x["methods"][m]["runtime_ms"] for x in instances)
        feas = sum(1 for x in instances if x["methods"][m]["feasible"])
        return {"total": round(tot, 1), "time_ms": round(tms, 2), "feasible": feas}

    summ = {m: summary(m) for m in methods}
    or_tot = summ["ortools"]["total"] or 1
    # gap vs OR-Tools, in percent — negative means shorter routes than the solver
    for m in methods:
        summ[m]["gap_pct"] = round((summ[m]["total"] - or_tot) / or_tot * 100, 2)
    # kept for older report/HTML consumers
    summ["gap_ae_pct"] = summ["alphaevolve"]["gap_pct"]
    summ["gap_naive_pct"] = summ["naive"]["gap_pct"]

    evolution = {e: _history(e, metas[e]) for e in EVOLVERS}
    return {
        "meta": {
            "problem": "Capacitated Vehicle Routing (CVRP)",
            "methods": list(METHODS),
            "model": evolution["alphaevolve"]["model"],
            "inputTokens": evolution["alphaevolve"]["inputTokens"],
            "outputTokens": evolution["alphaevolve"]["outputTokens"],
            "candidates": evolution["alphaevolve"]["candidates"],
        },
        "coordMax": cvrp.COORD_MAX,
        "instances": instances,
        "summary": summ,
        "engines": evolution,
        # back-compat: the Dashboard's original single-engine panels
        "evolution": evolution["alphaevolve"],
    }
