# initial_program.py
# The STARTING program AlphaEvolve is given for the CVRP. Only the code between the
# EVOLVE-BLOCK markers may be rewritten; everything else is frozen.
#
# solve(instance) contract:
#   instance is a dict with keys:
#     coords:       list of (x, y); index 0 is the depot, 1..N are customers
#     demands:      list parallel to coords; demands[0] == 0
#     num_vehicles: K (max number of routes you may use)
#     capacity:     Q (max total demand per route)
#   Return a list of routes. Each route is a list of customer indices (1..N).
#   The depot (0) is implied at the start and end of every route.
#   Rules: serve every customer exactly once, use <= K routes, and keep each route's
#   total demand <= Q. Goal: minimize total euclidean distance.
#
# The evolvable heuristic MUST be self-contained: standard library only, no imports,
# no file reads. It receives everything it needs via the `instance` argument.


def solve(instance):
    demands = instance["demands"]
    capacity = instance["capacity"]
    num_vehicles = instance["num_vehicles"]
    n = len(instance["coords"]) - 1

    # EVOLVE-BLOCK-START
    # Naive starting heuristic: first-fit by customer index, ignoring geometry.
    # Feasible but weak (worse than nearest-neighbour) — lots of room to evolve.
    routes = []
    route, load = [], 0
    for c in range(1, n + 1):
        if load + demands[c] > capacity:
            routes.append(route)
            route, load = [], 0
        route.append(c)
        load += demands[c]
    if route:
        routes.append(route)
    return routes
    # EVOLVE-BLOCK-END


if __name__ == "__main__":
    # Frozen harness: manual sanity check only (import kept out of the evolve block).
    import cvrp

    inst = cvrp.INSTANCES[0]
    routes = solve(inst)
    print("routes:", routes)
    print("feasible:", cvrp.feasible(routes, inst))
    print(
        "distance:",
        round(cvrp.total_distance(routes, inst["coords"]), 1),
        "vs NN ref",
        round(cvrp.REF[inst["name"]], 1),
    )
