"""Builds the synthetic 3-way comparison data (Naive / OR-Tools / AlphaEvolve) that the
Dashboard tab renders. Runs all three on the shared cvrp.INSTANCES and folds in the
AlphaEvolve evolution info from run_results.json. Used by server.py.
"""
import copy
import json
import os
import time

import cvrp
import baseline_ortools
import initial_program
from winner import load_winner

HERE = os.path.dirname(__file__)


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
        out.append({"routes": routes, "distance": dist, "runtime_ms": rt,
                    "feasible": ok, "vehicles": len([r for r in routes if r])})
    return out


def build_data():
    solve_ae, ae_label, meta = load_winner()
    rr_path = os.path.join(HERE, "run_results.json")
    rr = json.load(open(rr_path)) if os.path.exists(rr_path) else {}
    result, steps, seed = rr.get("result", {}), rr.get("steps", []), rr.get("seed", {})

    methods = {"naive": _run(initial_program.solve), "ortools": None,
               "alphaevolve": _run(solve_ae)}
    ort = baseline_ortools.run_all(time_limit_s=2)
    methods["ortools"] = [{"routes": r["routes"], "distance": r["distance"],
                           "runtime_ms": r["runtime"] * 1000, "feasible": r["feasible"],
                           "vehicles": r["num_vehicles_used"]} for r in ort]

    instances = []
    for i, inst in enumerate(cvrp.INSTANCES):
        instances.append({
            "name": inst["name"], "N": len(inst["coords"]) - 1,
            "K": inst["num_vehicles"], "Q": inst["capacity"],
            "coords": [[round(x, 2), round(y, 2)] for x, y in inst["coords"]],
            "demands": inst["demands"], "ref": round(cvrp.REF[inst["name"]], 1),
            "methods": {m: {**methods[m][i],
                            "distance": (round(methods[m][i]["distance"], 1)
                                         if methods[m][i]["distance"] else None),
                            "runtime_ms": round(methods[m][i]["runtime_ms"], 3)}
                        for m in methods},
        })

    def summary(m):
        tot = sum(x["methods"][m]["distance"] or 0 for x in instances)
        tms = sum(x["methods"][m]["runtime_ms"] for x in instances)
        feas = sum(1 for x in instances if x["methods"][m]["feasible"])
        return {"total": round(tot, 1), "time_ms": round(tms, 2), "feasible": feas}

    summ = {m: summary(m) for m in methods}
    or_tot = summ["ortools"]["total"] or 1
    summ["gap_ae_pct"] = round((summ["alphaevolve"]["total"] - or_tot) / or_tot * 100, 2)
    summ["gap_naive_pct"] = round((summ["naive"]["total"] - or_tot) / or_tot * 100, 2)

    return {
        "meta": {"model": meta.get("model", "gemini-3.5-flash"),
                 "problem": "Capacitated Vehicle Routing (CVRP)",
                 "inputTokens": result.get("stats", {}).get("inputTokenCount"),
                 "outputTokens": result.get("stats", {}).get("outputTokenCount"),
                 "candidates": result.get("stats", {}).get("evaluatedCandidatesCount"),
                 "aeLabel": ae_label},
        "coordMax": cvrp.COORD_MAX, "instances": instances, "summary": summ,
        "evolution": {"seedScore": seed.get("score"),
                      "steps": [{"n": s["n"], "score": s["score"], "t": s["t"]} for s in steps],
                      "bestScore": result.get("bestScore"),
                      "bestBlock": result.get("bestBlock", ""), "diff": result.get("diff", "")},
    }
