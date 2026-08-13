# evaluator.py
# The "tape measure". AlphaEvolve NEVER trusts the LLM to grade itself —
# you compute a deterministic score and submit it. This mirrors the
# scores/insights payload the real AlphaEvolve API expects.

import importlib.util

TARGET = 100
TESTS = [
    [18, 42, 7, 33, 55, 21, 12, 9],
    [5, 5, 5, 90, 3, 40],
    [60, 60, 41, 1, 2, 30],
]


def load_solve(program_path):
    spec = importlib.util.spec_from_file_location("candidate", program_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.solve


def score_program(program_path):
    """Return the AlphaEvolve-style {scores, insights} payload."""
    try:
        solve = load_solve(program_path)
    except Exception as e:  # candidate didn't even import -> ignore it
        return {
            "scores": {"scores": [{"metric": "closeness", "score": -100000}]},
            "insights": {
                "insights": [{"label": "validation", "text": f"import error: {e}"}]
            },
        }

    total = 0.0
    per_test = []
    for numbers in TESTS:
        try:
            chosen = solve(list(numbers))
            s = sum(chosen)
        except Exception as e:
            return {
                "scores": {"scores": [{"metric": "closeness", "score": -100000}]},
                "insights": {
                    "insights": [{"label": "validation", "text": f"runtime error: {e}"}]
                },
            }

        if s > TARGET:  # broke the rule -> heavy penalty, whole program rejected
            return {
                "scores": {"scores": [{"metric": "closeness", "score": -10000}]},
                "insights": {
                    "insights": [
                        {
                            "label": "verification",
                            "text": f"sum {s} exceeds {TARGET} on {numbers}",
                        }
                    ]
                },
            }
        # closer to TARGET == higher; perfect (==TARGET) == 1.0
        c = 1.0 - (TARGET - s) / TARGET
        per_test.append((numbers, s, round(c, 3)))
        total += c

    avg = total / len(TESTS)  # in [0, 1]
    return {
        "scores": {"scores": [{"metric": "closeness", "score": round(avg, 4)}]},
        "insights": {
            "insights": [
                {
                    "label": "verification",
                    "text": f"avg closeness={avg:.3f}; per-test={per_test}",
                }
            ]
        },
    }


def scalar(payload):
    """Pull the single scalar metric AlphaEvolve hill-climbs on."""
    return payload["scores"]["scores"][0]["score"]
