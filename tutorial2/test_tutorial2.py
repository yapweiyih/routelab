"""Tests for the tutorial2 CVRP building blocks.

Run from the tutorial2 directory:  uv run pytest
"""
import copy
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))

import cvrp
import initial_program
import evaluator
import server
import warehouse


# ---------------- cvrp.py ----------------
def test_instances_deterministic_and_feasible():
    a = cvrp._gen()
    b = cvrp._gen()
    assert [i["name"] for i in a] == [i["name"] for i in b]  # deterministic
    for inst in cvrp.INSTANCES:
        assert inst["demands"][0] == 0                       # depot has no demand
        assert max(inst["demands"]) <= inst["capacity"]      # every demand fits a vehicle
        assert sum(inst["demands"]) <= inst["num_vehicles"] * inst["capacity"]


def test_reference_positive():
    assert all(v > 0 for v in cvrp.REF.values())


def test_distance_math():
    coords = [(0, 0), (3, 4)]           # depot -> customer 1 -> depot
    assert cvrp.dist(coords[0], coords[1]) == pytest.approx(5.0)
    assert cvrp.route_distance([1], coords) == pytest.approx(10.0)  # 5 out + 5 back


def test_feasible_detects_violations():
    inst = cvrp.INSTANCES[0]
    n = len(inst["coords"]) - 1
    ok, _ = cvrp.feasible(cvrp.nearest_neighbor_routes(inst), inst)
    assert ok
    # missing a customer -> infeasible
    bad = [[c] for c in range(1, n)]     # drops customer n
    assert cvrp.feasible(bad, inst)[0] is False
    # duplicate customer -> infeasible
    assert cvrp.feasible([[1, 1]], inst)[0] is False


# ---------------- initial_program.py + evaluator.py ----------------
def test_seed_feasible_on_all_instances():
    for inst in cvrp.INSTANCES:
        routes = initial_program.solve(copy.deepcopy(inst))
        assert cvrp.feasible(routes, inst)[0] is True


def test_evaluator_seed_score_in_range():
    payload = evaluator.score_program(os.path.join(os.path.dirname(__file__), "initial_program.py"))
    s = evaluator.scalar(payload)
    assert 0.0 < s < 1.0                 # non-saturating metric


def test_evaluator_penalizes_bad_program(tmp_path):
    bad = tmp_path / "bad.py"
    bad.write_text("def solve(instance):\n    return [[1]]\n")  # leaves customers unserved
    payload = evaluator.score_program(str(bad))
    assert evaluator.scalar(payload) < 0    # heavy penalty


# ---------------- server.py /solve logic (straight mode, no network) ----------------
def test_server_solve_all_straight():
    payload = {
        "depot": {"lat": -6.1754, "lng": 106.8272},
        "num_vehicles": 4, "capacity": 12,
        "points": [{"lat": -6.1352, "lng": 106.8133, "demand": 3},
                   {"lat": -6.1045, "lng": 106.8804, "demand": 2},
                   {"lat": -6.1588, "lng": 106.9056, "demand": 4}],
    }
    inst, latlngs = server.build_instance(payload)
    methods, (mode, warning) = server.solve_all(inst, latlngs, "straight")
    assert mode == "straight" and warning is None
    assert set(methods) == {"naive", "ortools", "alphaevolve", "openevolve"}
    for name, m in methods.items():
        assert m["feasible"] is True, name
        assert m["distance_km"] > 0
        assert len(m["routes_info"]) == m["vehicles"] >= 1


def test_server_warehouse_runs_every_method():
    layout = warehouse.generate_layout(5)
    items = warehouse.random_items(layout, 10, 5)
    methods, inst = server.solve_warehouse(layout, items, capacity=8, max_trips=5)
    assert set(methods) == {"naive", "ortools", "alphaevolve", "openevolve"}
    for name, m in methods.items():
        assert m["feasible"] is True, name
        assert m["distance_m"] > 0
        # every method is measured on the same true aisle-walking matrix
        assert sum(v["distance_m"] for v in m["routes_info"]) == pytest.approx(
            m["distance_m"], abs=0.1)


# ---------------- warehouse.py ----------------
LAYOUT = warehouse.generate_layout(1)


def _in_rack(layout, x, y, eps=0.0):
    """True if (x, y) is strictly inside any rack rectangle (shrunk by eps)."""
    return any(
        r["x"] + eps < x < r["x"] + r["w"] - eps
        and r["y"] + eps < y < r["y"] + r["h"] - eps
        for r in layout["racks"]
    )


def _slot(layout, slot_id):
    return next(s for s in layout["slots"] if s["id"] == slot_id)


def test_warehouse_layout_deterministic():
    assert warehouse.generate_layout(1) == LAYOUT          # same seed => same plan
    assert warehouse.generate_layout(2) != LAYOUT          # different seed => new plan
    a = warehouse.random_items(LAYOUT, 8, 42)
    b = warehouse.random_items(LAYOUT, 8, 42)
    assert a == b                                          # items are deterministic too
    assert len({i["slot"] for i in a}) == 8                # distinct slots
    assert all(1 <= i["units"] <= 3 for i in a)
    with pytest.raises(ValueError):
        warehouse.random_items(LAYOUT, len(LAYOUT["slots"]) + 1, 42)


def test_warehouse_slots_are_on_walkable_floor():
    sx, sy = LAYOUT["station"]
    assert not _in_rack(LAYOUT, sx, sy)
    for s in LAYOUT["slots"]:
        assert not _in_rack(LAYOUT, s["x"], s["y"])        # never inside shelving
        assert 0 <= s["x"] <= LAYOUT["width"]
        assert 0 <= s["y"] <= LAYOUT["height"]


def test_walk_matrix_symmetric_and_never_shorter_than_flying():
    items = warehouse.random_items(LAYOUT, 12, 7)
    pts = [tuple(LAYOUT["station"])] + [(i["x"], i["y"]) for i in items]
    M = warehouse.walk_matrix(LAYOUT, pts)
    for i in range(len(pts)):
        assert M[i][i] == 0
        for j in range(len(pts)):
            assert M[i][j] == pytest.approx(M[j][i])
            # walking around racks can never beat the straight line
            assert M[i][j] >= cvrp.dist(pts[i], pts[j]) - 1e-9


def test_walk_around_rack_is_strictly_longer():
    a, b = _slot(LAYOUT, "A-01-L"), _slot(LAYOUT, "A-01-R")   # opposite faces, same bay
    pts = [(a["x"], a["y"]), (b["x"], b["y"])]
    M = warehouse.walk_matrix(LAYOUT, pts)
    assert M[0][1] > cvrp.dist(pts[0], pts[1]) + 1.0          # forced around the rack


def test_walk_path_matches_matrix_and_avoids_racks():
    a = tuple(LAYOUT["station"])
    b = (_slot(LAYOUT, "C-08-R")["x"], _slot(LAYOUT, "C-08-R")["y"])
    path = warehouse.walk_path(LAYOUT, a, b)
    assert path[0] == pytest.approx(list(a))
    assert path[-1] == pytest.approx(list(b))
    M = warehouse.walk_matrix(LAYOUT, [a, b])
    assert warehouse.polyline_length(path) == pytest.approx(M[0][1], abs=LAYOUT["cell"])
    # sample every segment densely: no part of the drawn line cuts through shelving
    for p, q in zip(path, path[1:]):
        steps = max(2, int(cvrp.dist(p, q) / 0.1))
        for k in range(steps + 1):
            t = k / steps
            x, y = p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1])
            assert not _in_rack(LAYOUT, x, y)


def test_route_polyline_is_a_clean_loop():
    items = warehouse.random_items(LAYOUT, 6, 3)
    pts = [tuple(LAYOUT["station"])] + [(i["x"], i["y"]) for i in items]
    poly = warehouse.route_polyline(LAYOUT, pts, [1, 3, 5])
    assert poly[0] == pytest.approx(list(pts[0]))          # leaves the station
    assert poly[-1] == pytest.approx(list(pts[0]))         # and comes back to it
    for p, q in zip(poly, poly[1:]):
        assert cvrp.dist(p, q) > 1e-9                      # no duplicated vertices
    assert warehouse.route_polyline(LAYOUT, pts, []) == [list(pts[0])]
