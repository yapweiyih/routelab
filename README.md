# AlphaEvolve Tutorials

- **`TUTORIAL.md`** — ELI5 explanation + how AlphaEvolve on Gemini Enterprise works.
- **`tutorial1/`** — the simplest runnable demo (subset-sum). See
  [`tutorial1/README.md`](tutorial1/README.md) for step-by-step instructions (offline simulation
  *and* real cloud run).
- **`tutorial2/`** — real-world **CVRP: Naive vs OR-Tools vs AlphaEvolve**, with an interactive
  three.js dashboard, a live Google Maps Jakarta view and a warehouse order-picking simulator.
  Google's hosted AlphaEvolve is given a seed heuristic and evaluator, then raced against the
  classic OR-Tools solver. See [`tutorial2/README.md`](tutorial2/README.md) for full step-by-step
  run instructions.

Quick start (once): `uv sync` at the repo root, then follow either tutorial's README.

```bash
# tutorial1 — simplest
uv sync
cd tutorial1
uv run evolve_demo.py            # offline simulation, no auth
uv run python -u run_cloud.py    # real AlphaEvolve run -> report.html

# tutorial2 — CVRP comparison + maps (RouteLab)
cd ../tutorial2
uv run python -u run_cloud.py        # real AlphaEvolve run (needs gcloud auth)
uv run python server.py              # -> http://127.0.0.1:8000 (Dashboard + Live Map + Warehouse)
```
The cloud run is optional — the server falls back to the seed heuristic if AlphaEvolve hasn't been
run yet and says so in the UI.

Deploy the same app to Cloud Run (the whole server, not just the page — the UI needs OR-Tools and
the evolved heuristics):
```bash
./tutorial2/deploy.sh
```
See [tutorial2/README.md](tutorial2/README.md#4-deploy-to-cloud-run) for the settings, the
`.gcloudignore` trap, and the API-key restrictions to set before sharing the URL.
