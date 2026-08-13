"""Tests for the OpenEvolve integration.

The interesting one — test_evolution_loop_improves_the_seed — runs a REAL OpenEvolve
evolution against a stub OpenAI-compatible endpoint served from this process. No API key,
no network, no cost, but it exercises the whole loop: prompt → LLM → candidate program →
openevolve_evaluator.evaluate → MAP-Elites archive → best program.

Run from the tutorial2 directory:  uv run pytest test_openevolve.py
"""

import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

sys.path.insert(0, os.path.dirname(__file__))

import cvrp
import evaluator
import openevolve_evaluator
import report
import winner

HERE = os.path.dirname(os.path.abspath(__file__))
SEED_PATH = os.path.join(HERE, "initial_program.py")

# What the stub LLM "invents": a capacity-respecting nearest-neighbour construction.
# Strictly better than the seed's first-fit-by-index, so the score has to go up.
BETTER_PROGRAM = """\
def solve(instance):
    demands = instance["demands"]
    capacity = instance["capacity"]
    num_vehicles = instance["num_vehicles"]
    coords = instance["coords"]
    n = len(coords) - 1

    # EVOLVE-BLOCK-START
    # STUB-LLM-HEURISTIC: capacity-aware nearest neighbour.
    def d(i, j):
        return ((coords[i][0] - coords[j][0]) ** 2 + (coords[i][1] - coords[j][1]) ** 2) ** 0.5

    unserved = set(range(1, n + 1))
    routes = []
    while unserved:
        route, load, cur = [], 0, 0
        while True:
            cand = [c for c in unserved if load + demands[c] <= capacity]
            if not cand:
                break
            nxt = min(cand, key=lambda c: d(cur, c))
            route.append(nxt)
            load += demands[nxt]
            unserved.discard(nxt)
            cur = nxt
        if not route:
            break
        routes.append(route)
    return routes
    # EVOLVE-BLOCK-END
"""


class _StubLLM(BaseHTTPRequestHandler):
    """Minimal OpenAI-compatible /chat/completions that always returns BETTER_PROGRAM."""

    prompts = []

    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(
            self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}"
        )
        _StubLLM.prompts.append(body)
        content = f"Here is an improved heuristic.\n\n```python\n{BETTER_PROGRAM}```\n"
        payload = json.dumps(
            {
                "id": "stub",
                "object": "chat.completion",
                "created": 0,
                "model": body.get("model", "stub"),
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "stop",
                        "message": {"role": "assistant", "content": content},
                    }
                ],
                "usage": {
                    "prompt_tokens": 1,
                    "completion_tokens": 1,
                    "total_tokens": 2,
                },
            }
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


@pytest.fixture
def stub_llm():
    _StubLLM.prompts = []
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _StubLLM)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


# ---------------- the evaluator adapter ----------------
def test_evaluator_matches_the_alphaevolve_tape_measure():
    """Both engines must be graded by identical maths, or the comparison is meaningless."""
    res = openevolve_evaluator.evaluate(SEED_PATH)
    assert res.metrics["score"] == evaluator.scalar(evaluator.score_program(SEED_PATH))
    assert res.metrics["combined_score"] == res.metrics["score"]
    assert res.metrics["valid"] == 1.0
    assert 0.0 < res.metrics["score"] < 1.0


def test_evaluator_clamps_penalties_and_explains_why(tmp_path):
    """Infeasible => 0.0 (not -100000, which would wreck MAP-Elites binning) + an artifact."""
    bad = tmp_path / "bad.py"
    bad.write_text(
        "def solve(instance):\n    return [[1]]\n"
    )  # leaves customers unserved
    res = openevolve_evaluator.evaluate(str(bad))
    assert res.metrics["score"] == 0.0
    assert res.metrics["valid"] == 0.0
    assert "REJECTED" in res.artifacts["status"]
    assert "infeasible" in res.artifacts["verification"]


def test_evaluator_traces_when_asked(tmp_path, monkeypatch):
    trace = tmp_path / "trace.jsonl"
    monkeypatch.setenv("OE_TRACE", str(trace))
    openevolve_evaluator.evaluate(SEED_PATH)
    openevolve_evaluator.evaluate(SEED_PATH)
    rows = [json.loads(l) for l in trace.read_text().splitlines() if l.strip()]
    assert len(rows) == 2
    assert all(
        r["valid"] and r["score"] > 0 and "EVOLVE-BLOCK" in r["code"] for r in rows
    )


# ---------------- the config shipped with the tutorial ----------------
def test_config_is_valid_and_mirrors_the_alphaevolve_setup(monkeypatch):
    from openevolve.config import Config

    monkeypatch.setenv("OPENEVOLVE_API_KEY", "test-key")
    cfg = Config.from_yaml(os.path.join(HERE, "openevolve_config.yaml"))
    # ${VAR} expansion works for api_key only — the runner overrides base/model itself.
    assert cfg.llm.api_key == "test-key"  # pragma: allowlist secret
    assert all(
        m.api_key == "test-key" for m in cfg.llm.models
    )  # pragma: allowlist secret
    assert len(cfg.llm.models) == 1 and "${" not in cfg.llm.models[0].name
    assert "${" not in cfg.llm.api_base
    assert cfg.diff_based_evolution is True  # uses the EVOLVE-BLOCK markers
    assert cfg.evaluator.enable_artifacts is True
    assert cfg.evaluator.use_llm_feedback is False  # deterministic grading only
    assert cfg.random_seed == 42


# ---------------- the full loop, against a stub LLM ----------------
def test_evolution_loop_improves_the_seed(stub_llm, tmp_path, monkeypatch):
    from openevolve import run_evolution
    from openevolve.config import Config, LLMModelConfig

    trace = tmp_path / "trace.jsonl"
    monkeypatch.setenv("OE_TRACE", str(trace))

    cfg = Config()
    cfg.max_iterations = 3
    cfg.checkpoint_interval = 100  # don't bother writing checkpoints
    cfg.diff_based_evolution = False  # the stub returns whole programs, not diffs
    cfg.llm.models = [LLMModelConfig(name="stub", api_base=stub_llm, api_key="x")]
    cfg.database.population_size = 10
    cfg.database.num_islands = 1
    cfg.evaluator.parallel_evaluations = 1
    cfg.evaluator.cascade_evaluation = False

    seed_score = evaluator.scalar(evaluator.score_program(SEED_PATH))
    result = run_evolution(
        initial_program=SEED_PATH,
        evaluator=os.path.join(HERE, "openevolve_evaluator.py"),
        config=cfg,
        iterations=3,
        output_dir=str(tmp_path / "out"),
        cleanup=False,
    )

    assert _StubLLM.prompts, "OpenEvolve never called the LLM endpoint"
    assert result.best_score > seed_score
    assert "STUB-LLM-HEURISTIC" in result.best_code
    # the winning code must be a real, feasible CVRP solver
    win = tmp_path / "win.py"
    win.write_text(result.best_code)
    solve = evaluator.load_solve(str(win))
    for inst in cvrp.INSTANCES:
        assert cvrp.feasible(solve(dict(inst)), inst)[0] is True
    # the trace the runner turns into its step-by-step report
    rows = [json.loads(l) for l in trace.read_text().splitlines() if l.strip()]
    assert len(rows) >= 2  # the seed plus at least one candidate


# ---------------- winner loading / fallback ----------------
def test_winner_falls_back_to_seed_when_no_run_exists(monkeypatch, tmp_path):
    monkeypatch.setattr(winner, "HERE", str(tmp_path))
    import shutil

    shutil.copy(SEED_PATH, tmp_path / "initial_program.py")
    solve, label, meta = winner.load_engine("openevolve")
    assert meta["usedSeed"] is True and "has not been run" in label
    assert cvrp.feasible(solve(dict(cvrp.INSTANCES[0])), cvrp.INSTANCES[0])[0] is True


def test_winner_loads_an_evolved_program(monkeypatch, tmp_path):
    monkeypatch.setattr(winner, "HERE", str(tmp_path))
    (tmp_path / "openevolve_results.json").write_text(
        json.dumps({"meta": {"model": "stub"}, "result": {"bestCode": BETTER_PROGRAM}})
    )
    solve, label, meta = winner.load_engine("openevolve")
    assert meta["usedSeed"] is False and meta["model"] == "stub"
    assert "OpenEvolve-evolved" in label
    inst = cvrp.INSTANCES[0]
    assert cvrp.feasible(solve(dict(inst)), inst)[0] is True


# ---------------- report renderer shared by both runners ----------------
def test_report_renders_both_brands():
    run = {
        "meta": {"problem": "p", "model": "m", "metric": "score"},
        "seed": {"score": 0.38, "block": "pass"},
        "steps": [{"n": 1, "score": 0.5, "block": "pass", "sub": "t+1s"}],
        "result": {"bestScore": 0.5, "bestCode": "pass", "diff": "+x", "stats": {}},
    }
    for brand, accent in (("alphaevolve", "#22c55e"), ("openevolve", "#f59e0b")):
        html = report.render_html(run, brand=brand)
        assert accent in html and report.BRANDS[brand]["title"] in html


def test_evolve_block_extraction():
    block = report.evolve_block(open(SEED_PATH).read())
    assert "EVOLVE-BLOCK" not in block
    assert "routes.append(route)" in block
