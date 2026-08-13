# AlphaEvolve Tutorials

- **`TUTORIAL.md`** — ELI5 explanation + how AlphaEvolve on Gemini Enterprise works.
- **`tutorial1/`** — the simplest runnable demo (subset-sum). See
  [`tutorial1/README.md`](tutorial1/README.md) for step-by-step instructions (offline simulation
  *and* real cloud run).
- **`tutorial2/`** — real-world **CVRP: OR-Tools vs AlphaEvolve vs OpenEvolve**, with an interactive
  three.js dashboard, a live Google Maps Jakarta view and a warehouse order-picking simulator. Two
  evolutionary coding agents — Google's hosted AlphaEvolve and the open-source
  [OpenEvolve](https://github.com/algorithmicsuperintelligence/openevolve) — are given the same
  seed, the same evaluator and the same brief, then raced against the classic solver. See
  [`tutorial2/README.md`](tutorial2/README.md) for full step-by-step run instructions.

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
uv run python -u run_openevolve.py   # real OpenEvolve run  (needs OPENEVOLVE_API_KEY)
uv run python server.py              # -> http://127.0.0.1:8000 (📊 Dashboard + 🇮🇩 Live Map + 🏬 Warehouse)
```
Both runs are optional — the server falls back to the seed heuristic for whichever engine you
haven't run and says so in the UI.

Deploy the same app to Cloud Run (the whole server, not just the page — the UI needs OR-Tools and
the evolved heuristics):
```bash
./tutorial2/deploy.sh
```
See [tutorial2/README.md](tutorial2/README.md#4-deploy-to-cloud-run) for the settings, the
`.gcloudignore` trap, and the API-key restrictions to set before sharing the URL.
