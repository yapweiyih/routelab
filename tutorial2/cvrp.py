"""Shared CVRP definitions — the single source of truth for BOTH solvers.

Everyone (evaluator.py, baseline_ortools.py, vizdata.py, server.py) imports this module so the
Capacitated Vehicle Routing instances and the distance math are byte-identical, making
the OR-Tools vs AlphaEvolve comparison apples-to-apples.

Instance schema (a plain dict, passed into solve(instance)):
    {
      "name":         "vrp-01",
      "coords":       [(x, y), ...],   # index 0 = depot, 1..N = customers
      "demands":      [0, d1, ...],    # parallel to coords; demands[0] = 0
      "num_vehicles": K,
      "capacity":     Q,
    }

Route format returned by solve(): a list of routes, each a list of customer indices
(1..N). The depot (0) is implied at the start and end of every route.
"""

import math
import random

SEED = 20260718
COORD_MAX = 100.0


def dist(a, b):
    """Euclidean distance between two (x, y) points."""
    return math.hypot(a[0] - b[0], a[1] - b[1])


def route_distance(route, coords):
    """Distance of one route: depot -> c1 -> ... -> cN -> depot."""
    if not route:
        return 0.0
    total = dist(coords[0], coords[route[0]])
    for i in range(len(route) - 1):
        total += dist(coords[route[i]], coords[route[i + 1]])
    total += dist(coords[route[-1]], coords[0])
    return total


def total_distance(routes, coords):
    """Total distance across all routes."""
    return sum(route_distance(r, coords) for r in routes)


def nearest_neighbor_routes(inst):
    """A cheap, capacity-respecting nearest-neighbour construction.

    Used only to compute the reference distance REF that normalizes the evaluator score.
    """
    coords, demands = inst["coords"], inst["demands"]
    n = len(coords) - 1
    unserved = set(range(1, n + 1))
    routes = []
    while unserved and len(routes) < inst["num_vehicles"]:
        route, load, cur = [], 0, 0  # start at depot
        while True:
            cand = [c for c in unserved if load + demands[c] <= inst["capacity"]]
            if not cand:
                break
            nxt = min(cand, key=lambda c: dist(coords[cur], coords[c]))
            route.append(nxt)
            load += demands[nxt]
            unserved.discard(nxt)
            cur = nxt
        if (
            not route
        ):  # safety: nothing fit (shouldn't happen given feasibility asserts)
            break
        routes.append(route)
    # any leftover customers get appended to existing routes ignoring capacity is wrong;
    # instead put each remaining one on its own route (still counts toward vehicle cap)
    for c in list(unserved):
        routes.append([c])
    return routes


def feasible(routes, inst):
    """Return (ok, reason). Enforces: every customer served exactly once, per-route
    demand <= capacity, and number of non-empty routes <= num_vehicles."""
    n = len(inst["coords"]) - 1
    demands, cap, K = inst["demands"], inst["capacity"], inst["num_vehicles"]
    seen = []
    non_empty = 0
    for r in routes:
        if r:
            non_empty += 1
        load = 0
        for c in r:
            if not isinstance(c, int) or c < 1 or c > n:
                return False, f"invalid customer index {c!r}"
            load += demands[c]
            seen.append(c)
        if load > cap:
            return False, f"route load {load} exceeds capacity {cap}"
    if non_empty > K:
        return False, f"{non_empty} routes used but only {K} vehicles allowed"
    if sorted(seen) != list(range(1, n + 1)):
        return False, "customers not served exactly once"
    return True, "ok"


def _gen():
    """Build a fixed, deterministic set of CVRP instances."""
    rng = random.Random(SEED)
    specs = [  # (N customers, K vehicles, Q capacity)
        (10, 3, 30),
        (12, 3, 30),
        (15, 4, 35),
        (20, 4, 40),
        (25, 5, 45),
    ]
    instances = []
    for i, (n, k, q) in enumerate(specs, 1):
        coords = [(rng.uniform(0, COORD_MAX), rng.uniform(0, COORD_MAX))]  # depot
        demands = [0]
        for _ in range(n):
            coords.append((rng.uniform(0, COORD_MAX), rng.uniform(0, COORD_MAX)))
            demands.append(rng.randint(1, q // 3))  # each demand well under capacity
        # Keep total demand at ~80% of fleet capacity: guarantees feasibility while
        # still forcing multiple vehicles (capacity actually binds).
        budget = int(0.8 * k * q)
        if sum(demands) > budget:
            scale = budget / sum(demands)
            demands = [0] + [max(1, int(d * scale)) for d in demands[1:]]
        inst = {
            "name": f"vrp-{i:02d}",
            "coords": coords,
            "demands": demands,
            "num_vehicles": k,
            "capacity": q,
        }
        # feasibility guarantees so the seed itself always scores without penalty
        assert max(demands) <= q, f"{inst['name']}: a demand exceeds capacity"
        assert (
            sum(demands) <= k * q
        ), f"{inst['name']}: total demand exceeds fleet capacity"
        instances.append(inst)
    return instances


INSTANCES = _gen()
print(f"INSTANCES={INSTANCES}")
REF = {
    inst["name"]: total_distance(nearest_neighbor_routes(inst), inst["coords"])
    for inst in INSTANCES
}


if __name__ == "__main__":
    for inst in INSTANCES:
        print(
            f"{inst['name']}: N={len(inst['coords'])-1} K={inst['num_vehicles']} "
            f"Q={inst['capacity']} totalDemand={sum(inst['demands'])} "
            f"NN_ref={REF[inst['name']]:.1f}"
        )
