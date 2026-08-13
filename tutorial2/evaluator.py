# evaluator.py
# The "tape measure" for the CVRP. AlphaEvolve MAXIMIZES, so we convert route cost
# (lower = better) into a score in [0, 1] where higher = better. Deterministic; the
# LLM never grades itself.
#
# Return shape is identical to tutorial1 (the shape the AlphaEvolve API expects):
#   {"scores":   {"scores":   [{"metric": "score", "score": <float>}]},
#    "insights": {"insights": [{"label": <str>,    "text":  <str>}]}}

import copy
import importlib.util

import cvrp

METRIC = "score"


def load_solve(program_path):
    spec = importlib.util.spec_from_file_location("candidate", program_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.solve


def _penalty(reason, score=-100000):
    return {
        "scores": {"scores": [{"metric": METRIC, "score": score}]},
        "insights": {"insights": [{"label": "validation", "text": reason}]},
    }


def score_program(program_path):
    try:
        solve = load_solve(program_path)
    except Exception as e:  # candidate didn't even import -> ignore it
        return _penalty(f"import error: {e}")

    ratios, per_instance = [], []
    for inst in cvrp.INSTANCES:
        try:
            routes = solve(copy.deepcopy(inst))  # deepcopy: a mutating candidate can't
        except Exception as e:  # corrupt the shared instance
            return _penalty(f"runtime error on {inst['name']}: {e}")

        ok, reason = cvrp.feasible(routes, inst)
        if not ok:  # infeasible -> whole program rejected
            return _penalty(f"infeasible on {inst['name']}: {reason}", score=-10000)

        cand = cvrp.total_distance(routes, inst["coords"])
        ref = cvrp.REF[inst["name"]]
        # Non-saturating score in (0,1): strictly monotonic in route distance, so it
        # keeps giving AlphaEvolve a gradient even when a heuristic beats nearest-
        # neighbour. 0.5 == exactly matches NN; >0.5 == shorter than NN; →1 as dist→0.
        # (Earlier we used min(1.0, ref/cand), which saturated at 1.0 and flattened the
        # signal once candidates beat NN.)
        s = ref / (ref + cand) if cand > 0 else 1.0
        ratios.append(s)
        per_instance.append((inst["name"], round(cand, 1), round(ref, 1), round(s, 3)))

    score = round(sum(ratios) / len(ratios), 4)  # mean in [0,1]
    return {
        "scores": {"scores": [{"metric": METRIC, "score": score}]},
        "insights": {
            "insights": [
                {
                    "label": "verification",
                    "text": f"mean ratio={score}; per-instance "
                    f"(name,dist,ref,s)={per_instance}",
                }
            ]
        },
    }


def scalar(payload):
    """Pull the single scalar metric AlphaEvolve hill-climbs on."""
    return payload["scores"]["scores"][0]["score"]


if __name__ == "__main__":
    import os

    seed = os.path.join(os.path.dirname(__file__), "initial_program.py")
    payload = score_program(seed)
    print("seed score:", scalar(payload))
    print(payload["insights"]["insights"][0]["text"])
