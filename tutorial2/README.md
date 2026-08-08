# tutorial2 — CVRP: OR-Tools vs AlphaEvolve

**Problem:** Capacitated Vehicle Routing (CVRP). A fleet of `K` vehicles (each capacity `Q`)
must serve every customer from a depot, minimizing total travel distance, with each route's
demand ≤ `Q`. Classic NP-hard optimization.

**The comparison:**
- **OR-Tools** — Google's classic routing solver. Runs a real per-instance search (near-optimal,
  but seconds per instance).
- **AlphaEvolve** — evolves a *reusable heuristic* (`solve(instance)`), scored by our evaluator,
  via a **real Gemini Enterprise cloud run**. Runs in microseconds, generalizes to new instances.

| File | What it is |
|---|---|
| `cvrp.py` | Shared source of truth: deterministic instances + distance/feasibility helpers. Imported by everything. |
| `initial_program.py` | The seed. Only the `# EVOLVE-BLOCK` is evolved. Weak first-fit heuristic. |
| `evaluator.py` | The judge — scores a heuristic's routes (higher = shorter), enforces feasibility. |
| `baseline_ortools.py` | OR-Tools routing solver over the same instances. |
| `run_cloud.py` | **Real AlphaEvolve run** → writes `run_results.json` + `report.html`. |
| `winner.py` | Loads the evolved winning heuristic from `run_results.json` (shared by app + server). |
| `vizdata.py` | Builds the dashboard's 3-way comparison data (naive/OR-Tools/evolved). |
| `server.py` + `app.html` | **RouteLab** — the one UI. Serves a page with two tabs: **📊 Dashboard** (animated three.js comparison) and **🇸🇬 Live Map** (drop your own stops on real Singapore roads). |
| `report.html` | Optional generated artifact — the AlphaEvolve evolution report. |

---

## Prerequisites

```bash
cd ..                 # repo root
uv sync               # installs deps, including ortools
```
For the real AlphaEvolve run you also need Google auth (reused from tutorial1):
```bash
gcloud auth application-default login          # one time
```
The repo-root `.env` supplies:
```
GOOGLE_CLOUD_PROJECT=...        # for the AlphaEvolve cloud run
GOOGLE_MAP_API=...              # Google Maps JS API key, for the Singapore map (step 5)
```
The engine (`alpha-evolve-experiment-engine`) + `default_assistant` already exist for this project.
For the map step, your key must have **Maps JavaScript API** and **Routes API** enabled (see
Troubleshooting below).

---

## How to run manually

Everything uses `uv` (project lives at the repo root).

### 1. Sanity checks (offline, no auth)
```bash
cd tutorial2
uv run python cvrp.py                 # list instances + nearest-neighbour reference distances
uv run python initial_program.py      # seed routes + feasibility on instance 0
uv run python evaluator.py            # seed score (in (0,1); below 0.5 = worse than nearest-neighbour)
uv run python baseline_ortools.py     # OR-Tools distance/runtime per instance
uv run pytest                         # run the test suite (test_tutorial2.py)
```

### 2. Real AlphaEvolve run (costs tokens, takes a few minutes)
```bash
uv run python -u run_cloud.py         # -u = live progress
```
Writes `run_results.json` (contains the winning `bestCode`) and `report.html`.

### 3. Explore in the browser — RouteLab (`server.py`)
One server serves everything. Start it and open the URL; use the tabs at the top.
```bash
uv run python server.py          # builds the comparison data, then serves http://127.0.0.1:8000
# open http://127.0.0.1:8000 in your browser
```
> Works even *before* a cloud run — it falls back to the seed heuristic and labels that in the UI.

**📊 Dashboard tab** — a beginner-friendly (ELI5) explainer plus the animated comparison of
**Naive vs OR-Tools vs AlphaEvolve**:
- **Animated 3D route maps** (one per method); **drag to rotate/zoom**. Distance counters race as routes build.
- **Instance selector** (vrp-01…05), **play/pause**, **speed** slider, and **method toggles**.
- A **total-distance bar chart**, the **AlphaEvolve score-progression** sparkline, and the evolved
  heuristic's **source code** (syntax-highlighted).

Example three-way result: Naive `5264` (+94% vs OR-Tools) → OR-Tools `2710` (≈10 s) → AlphaEvolve
`2707` (−0.1%, ≈8 ms) — the evolved heuristic matches (sometimes beats) the solver, ~1000× faster.

**🇸🇬 Live Map tab** *(needs the Google Maps key)* — a real **Google Maps** Singapore view:
- **📍 Place depot**, **📦 Place stop** (each stop has a demand); **click a stop to remove**, **drag to move**.
- Set vehicles/capacity, hit **Solve** — or **Load Singapore sample** (Changi, Jurong, Orchard, …).
- **🛣 Follow actual roads** (default on) uses the **Google Routes API** for real driving
  distances/times and draws routes along real roads. Uncheck for instant straight-line mode.
- Pick which algorithm's routes to show; a legend lists each vehicle's colour, load, and distance.

Why a server? OR-Tools and the Routes API key run in Python, not the browser. The Live Map POSTs
your dropped points to `/solve`, which:
- (driving mode) calls the **Routes API Compute Route Matrix** for a real road-distance matrix,
  feeds it to OR-Tools, measures every method's routes on it, and fetches real road polylines via
  **computeRoutes**; falls back to straight-line with a warning if the Routes API errors;
- runs all three methods using the **same evolved winner** from your last cloud run.

Requires the **Routes API** enabled on your key (in addition to Maps JavaScript API). Driving mode
is limited to ≤24 stops (Routes API matrix cap). Example on the sample stops (real roads): Naive
`181 km` → AlphaEvolve `110.8 km` → OR-Tools `108.5 km`.

---

## Quick reference — full run, in order
```bash
cd .. && uv sync                        # 1. deps (once)
gcloud auth application-default login    # 2. auth for the cloud run (once)
cd tutorial2
uv run pytest                            # 3. (optional) tests
uv run python -u run_cloud.py            # 4. real AlphaEvolve run -> run_results.json, report.html
uv run python server.py                  # 5. serve RouteLab -> http://127.0.0.1:8000
# open http://127.0.0.1:8000  (📊 Dashboard + 🇸🇬 Live Map tabs)
```

## Troubleshooting the map
- **"This page didn't load Google Maps correctly"** — an API-key/authorization issue, not a bug:
  1. Enable **Maps JavaScript API** (basemap) and **Routes API** (road routing) in Google Cloud.
  2. On the key's **API restrictions**, allow both APIs (or "Don't restrict key").
  3. If the key has **HTTP-referrer restrictions**, add `http://127.0.0.1:8000/*` and
     `http://localhost:8000/*`.
- **Always open `http://127.0.0.1:8000`** (served by `server.py`) — do **not** double-click
  `app.html` (the key + data are injected by the server; opening the file directly leaves it blank).
- After editing `server.py`/`app.html` or a new cloud run, **restart the server** to pick up
  changes and the latest evolved winner.

## Example result from a real run
The evolved heuristic (which rediscovered the **Clarke-Wright Savings** algorithm from a naive
first-fit seed) came within **~0.1% of OR-Tools' total distance while running ~1000× faster**
(≈8 ms total vs ≈10 s), sometimes edging it out overall. That's the whole point: OR-Tools finds a
great answer for *one* instance slowly; AlphaEvolve evolves an *algorithm* that gets near-solver
quality instantly and generalizes.

---

## Notes & gotchas
- **Self-contained candidates:** the evolved `solve(instance)` gets everything via its `instance`
  argument and must use the stdlib only (no imports/file reads) — enforced in the prompt/context.
- **Score metric:** `mean(NN_ref / (NN_ref + distance))` — a non-saturating score in (0,1) where
  0.5 == matches nearest-neighbour and higher == shorter routes. (An earlier `min(1.0, ref/dist)`
  saturated at 1.0 once candidates beat NN, flattening AlphaEvolve's gradient.)
- **Fairness:** every method scores distance via the same `cvrp.total_distance`; OR-Tools uses
  integer arc costs internally (`round(dist*1000)`) but is reported with the shared float math.
- Same AlphaEvolve API gotchas as tutorial1 (project number, UUID session, `gemini-3.5-flash`,
  seed-needs-eval, one-submission-per-call) — all handled in `run_cloud.py`.
