# AlphaEvolve Tutorials

- **`TUTORIAL.md`** — ELI5 explanation + how AlphaEvolve on Gemini Enterprise works.
- **`tutorial1/`** — the simplest runnable demo (subset-sum). See
  [`tutorial1/README.md`](tutorial1/README.md) for step-by-step instructions (offline simulation
  *and* real cloud run).
- **`tutorial2/`** — real-world **CVRP: OR-Tools vs AlphaEvolve**, with an interactive three.js
  dashboard and a live Google Maps Singapore view. See [`tutorial2/README.md`](tutorial2/README.md)
  for full step-by-step run instructions.

Quick start (once): `uv sync` at the repo root, then follow either tutorial's README.

```bash
# tutorial1 — simplest
uv sync
cd tutorial1
uv run evolve_demo.py            # offline simulation, no auth
uv run python -u run_cloud.py    # real AlphaEvolve run -> report.html

# tutorial2 — CVRP comparison + maps (RouteLab)
cd ../tutorial2
uv run python -u run_cloud.py    # real AlphaEvolve run
uv run python server.py          # -> http://127.0.0.1:8000 (📊 Dashboard + 🇸🇬 Live Map tabs)
```
