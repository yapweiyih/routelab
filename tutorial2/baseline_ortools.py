"""OR-Tools reference solver for the CVRP — the classic-solver baseline.

Solves the SAME instances from cvrp.py so the numbers are directly comparable to the
AlphaEvolve-evolved heuristic. Reports distance via cvrp.total_distance (shared float
math), NOT the scaled integer objective, so the comparison is honest.
"""

import time

from ortools.constraint_solver import pywrapcp, routing_enums_pb2

import cvrp

SCALE = 1000  # OR-Tools needs integer arc costs; scale floats then round


def solve_instance(inst, time_limit_s=2, dmatrix=None):
    """Solve one instance. If `dmatrix` (a full NxN cost matrix, e.g. real road
    distances in metres) is given, OR-Tools plans on it; otherwise it uses the
    Euclidean distance between coords."""
    coords = inst["coords"]
    demands = inst["demands"]
    n_nodes = len(coords)
    K = inst["num_vehicles"]

    manager = pywrapcp.RoutingIndexManager(n_nodes, K, 0)  # depot = node 0
    routing = pywrapcp.RoutingModel(manager)

    def distance_cb(i, j):
        a = manager.IndexToNode(i)
        b = manager.IndexToNode(j)
        if dmatrix is not None:
            return int(round(dmatrix[a][b]))
        return int(round(cvrp.dist(coords[a], coords[b]) * SCALE))

    transit = routing.RegisterTransitCallback(distance_cb)
    routing.SetArcCostEvaluatorOfAllVehicles(transit)

    def demand_cb(i):
        return demands[manager.IndexToNode(i)]

    demand_idx = routing.RegisterUnaryTransitCallback(demand_cb)
    routing.AddDimensionWithVehicleCapacity(
        demand_idx, 0, [inst["capacity"]] * K, True, "Capacity"
    )

    params = pywrapcp.DefaultRoutingSearchParameters()
    params.first_solution_strategy = (
        routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC
    )
    params.local_search_metaheuristic = (
        routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    )
    params.time_limit.FromSeconds(time_limit_s)

    t0 = time.perf_counter()
    sol = routing.SolveWithParameters(params)
    runtime = time.perf_counter() - t0

    if sol is None:
        return {
            "name": inst["name"],
            "distance": None,
            "runtime": runtime,
            "routes": [],
            "num_vehicles_used": 0,
            "feasible": False,
        }

    routes = []
    for v in range(K):
        idx = routing.Start(v)
        route = []
        while not routing.IsEnd(idx):
            node = manager.IndexToNode(idx)
            if node != 0:  # skip depot
                route.append(node)
            idx = sol.Value(routing.NextVar(idx))
        if route:
            routes.append(route)

    distance = cvrp.total_distance(routes, coords)
    ok, _ = cvrp.feasible(routes, inst)
    return {
        "name": inst["name"],
        "distance": distance,
        "runtime": runtime,
        "routes": routes,
        "num_vehicles_used": len(routes),
        "feasible": ok,
    }


def run_all(time_limit_s=2):
    return [solve_instance(inst, time_limit_s) for inst in cvrp.INSTANCES]


if __name__ == "__main__":
    for r in run_all():
        print(
            f"{r['name']}: dist={r['distance']:.1f}  time={r['runtime']*1000:.0f}ms  "
            f"vehicles={r['num_vehicles_used']}  feasible={r['feasible']}  "
            f"(NN ref {cvrp.REF[r['name']]:.1f})"
        )
