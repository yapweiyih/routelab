# AlphaEvolve Tutorial

- **`TUTORIAL.md`** — ELI5 explanation + how AlphaEvolve on Gemini Enterprise works.
- **`tutorial1/`** — runnable demo. See [`tutorial1/README.md`](tutorial1/README.md) for
  step-by-step manual run instructions (offline simulation *and* real cloud run).

Quick start:

```bash
uv sync                          # install deps (project root)
cd tutorial1
uv run evolve_demo.py            # offline simulation, no auth
uv run python -u run_cloud.py    # real AlphaEvolve run -> writes report.html
```
