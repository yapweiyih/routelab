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
| `winner.py` | Loads the evolved winning heuristic from `run_results.json` (shared by dashboard + server). |
| `dashboard.py` + `dashboard_template.py` | Builds the **interactive `dashboard.html`** (three.js) + `viz_data.json`. |
| `server.py` + `map.html` | **Live Singapore map** (Google Maps): drop your own depot + stops, solve with all three methods. |
| `report.html` / `dashboard.html` | Generated artifacts (AlphaEvolve evolution report, interactive comparison dashboard). |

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
The repo-root `.env` supplies `GOOGLE_CLOUD_PROJECT`. The engine
(`alpha-evolve-experiment-engine`) + `default_assistant` already exist for this project.

---

## How to run manually

Everything uses `uv` (project lives at the repo root).

### 1. Sanity checks (offline, no auth)
```bash
cd tutorial2
uv run python cvrp.py                 # list instances + nearest-neighbour reference distances
uv run python initial_program.py      # seed routes + feasibility on instance 0
uv run python evaluator.py            # seed score (should be in [0,1], below 1.0)
uv run python baseline_ortools.py     # OR-Tools distance/runtime per instance
```

### 2. Real AlphaEvolve run (costs tokens, takes a few minutes)
```bash
uv run python -u run_cloud.py         # -u = live progress
```
Writes `run_results.json` (contains the winning `bestCode`) and `report.html`.

### 3. Compare (offline, cheap — re-runnable without another cloud run)
```bash
uv run python dashboard.py            # interactive 3-way dashboard -> dashboard.html + viz_data.json
open dashboard.html                   # macOS  (xdg-open on Linux)
```
> If you run this *before* a cloud run, it falls back to the seed heuristic and labels that in
> the UI — handy for testing OR-Tools + the dashboard without spending tokens.

### The interactive dashboard (`dashboard.html`)
A self-contained page (run data inlined; three.js + highlight.js from CDN) showing all three
approaches — **Naive seed vs OR-Tools vs AlphaEvolve** — with:
- **Animated 3D route maps** (one per method) that draw the routes and move a vehicle marker along
  each; **drag to rotate/zoom** (OrbitControls). Live distance counters race as routes build.
- **Instance selector** (vrp-01…05), **play/pause**, and a **speed** slider.
- **Method toggles** to show/hide any approach.
- A **total-distance bar chart**, the **AlphaEvolve score-progression** sparkline, and the evolved
  heuristic's **source code** (syntax-highlighted).
- **Drag-and-drop** a different `viz_data.json` onto the page to load another run.

Example three-way result: Naive `5264` (+94% vs OR-Tools) → OR-Tools `2710` (≈10 s) → AlphaEvolve
`2732` (+0.8%, ≈8 ms). The evolved heuristic nearly matches the solver but runs ~1000× faster.

### 4. Live Singapore map (drop your own stops) — `server.py`
A real-world **Google Maps** view of Singapore where you place the depot and delivery stops
yourself, then solve them with all three methods on the spot.

```bash
uv run python server.py          # serves http://127.0.0.1:8000
# then open that URL in your browser
```
- Requires `GOOGLE_MAP_API` in the repo-root `.env` (a Google Maps **JavaScript** API key).
  The server injects it into the page at serve time, so it never lives in source.
- Click **📍 Place depot**, then **📦 Place stop** to drop markers (each stop has a demand),
  set vehicles/capacity, and hit **Solve** — or click **Load Singapore sample** for preset
  locations (Changi, Jurong, Orchard, Sentosa, …).
- **🛣 Follow actual roads** (on by default) uses the **Google Routes API** for real driving
  distances/times and draws routes along real roads. Uncheck it for instant straight-line mode.
- Routes for the selected method are drawn on the map; a table compares distance (km), duration
  (min, driving mode), runtime, vehicles, and gap for Naive / OR-Tools / AlphaEvolve.

Why a server? OR-Tools and the Routes API key run in Python, not the browser. The map POSTs your
dropped points to `/solve`, which:
- (driving mode) calls the **Routes API Compute Route Matrix** for a real road-distance matrix,
  feeds it to OR-Tools, measures every method's routes on it, and fetches real road polylines via
  **computeRoutes**; falls back to straight-line with a warning if the Routes API errors;
- runs all three methods using the **same evolved winner** from your last cloud run.

Requires the **Routes API** enabled on your key (in addition to Maps JavaScript API). Driving mode
is limited to ≤24 stops (Routes API matrix cap). Example on the sample stops (real roads): Naive
`181 km` → AlphaEvolve `110.8 km` → OR-Tools `108.5 km`.

---

## What `comparison.html` shows
- KPI cards: OR-Tools vs evolved **total distance**, **average gap %**, and **total runtime**.
- Per-instance table: distance + runtime for each method, gap % (green if evolved ≤ OR-Tools).
- Two side-by-side **SVG route maps** for the largest instance (depot ■, customers ●, one colored
  line per vehicle).

## Example result from a real run
The evolved heuristic (which rediscovered the **Clarke-Wright Savings** algorithm from a naive
first-fit seed) came within **+0.7% of OR-Tools' total distance while running ~1200× faster**
(≈8 ms total vs ≈10 s), and even *beat* OR-Tools on one instance. That's the whole point:
OR-Tools finds a great answer for *one* instance slowly; AlphaEvolve evolves an *algorithm* that
gets near-solver quality instantly and generalizes.

---

## Notes & gotchas
- **Self-contained candidates:** the evolved `solve(instance)` gets everything via its `instance`
  argument and must use the stdlib only (no imports/file reads) — enforced in the prompt/context.
- **Metric saturation:** the score is `mean(min(1.0, NN_ref / distance))`. Once a heuristic beats
  nearest-neighbour it hits 1.0 and AlphaEvolve loses gradient (all our candidates scored 1.0). For
  a longer search, switch `evaluator.py` to the non-clamping `ref / (ref + dist)` (noted in the code).
- **Fairness:** both methods score distance via the same `cvrp.total_distance`; OR-Tools uses integer
  arc costs internally (`round(dist*1000)`) but is reported with the shared float math.
- Same AlphaEvolve API gotchas as tutorial1 (project number, UUID session, `gemini-3.5-flash`,
  seed-needs-eval, one-submission-per-call) — all handled in `run_cloud.py`.
