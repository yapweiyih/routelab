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
        "depot": {"lat": 1.3521, "lng": 103.8198},
        "num_vehicles": 4, "capacity": 12,
        "points": [{"lat": 1.3644, "lng": 103.9915, "demand": 3},
                   {"lat": 1.3329, "lng": 103.7436, "demand": 2},
                   {"lat": 1.3040, "lng": 103.8318, "demand": 4}],
    }
    inst, latlngs = server.build_instance(payload)
    methods, (mode, warning) = server.solve_all(inst, latlngs, "straight")
    assert mode == "straight" and warning is None
    for name in ("naive", "ortools", "alphaevolve"):
        m = methods[name]
        assert m["feasible"] is True
        assert m["distance_km"] > 0
        assert len(m["routes_info"]) == m["vehicles"] >= 1
