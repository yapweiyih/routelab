# tutorial2 — CVRP: Naive vs OR-Tools vs AlphaEvolve

**Problem:** Capacitated Vehicle Routing (CVRP). A fleet of `K` vehicles (each capacity `Q`)
must serve every customer from a depot, minimizing total travel distance, with each route's
demand ≤ `Q`. Classic NP-hard optimization.

**The comparison — a classic solver vs an evolutionary coding agent:**
- **OR-Tools** — Google's classic routing solver. Runs a real per-instance search (near-optimal,
  but seconds per instance).
- **AlphaEvolve** — evolves a *reusable heuristic* (`solve(instance)`), scored by our evaluator,
  via a **real Gemini Enterprise cloud run**. Runs in milliseconds, generalizes to new instances.

| File | What it is |
|---|---|
| `cvrp.py` | Shared source of truth: deterministic instances + distance/feasibility helpers. Imported by everything. |
| `initial_program.py` | The seed. Only the `# EVOLVE-BLOCK` is evolved. Weak first-fit heuristic. |
| `evaluator.py` | The judge — scores a heuristic's routes (higher = shorter), enforces feasibility. |
| `baseline_ortools.py` | OR-Tools routing solver over the same instances. |
| `run_cloud.py` | **Real AlphaEvolve run** → writes `run_results.json` + `report.html`. |
| `report.py` | HTML report renderer for AlphaEvolve runs. |
| `winner.py` | Loads AlphaEvolve's evolved heuristic (`load_engine("alphaevolve")`), falling back to the seed. |
| `vizdata.py` | Builds the dashboard's 3-way comparison data (naive / OR-Tools / AlphaEvolve). |
| `warehouse.py` | Warehouse floor plan: rack/slot layout generator, random pick lists, and **true aisle-walking** distances (`walk_matrix`) + paths (`walk_path`, `route_polyline`). |
| `server.py` + `app.html` | **RouteLab** — the one UI. Serves a page with three sections: **Benchmark Dashboard** (animated three.js comparison), **Jakarta Live Map** (drop your own stops on real Jakarta roads) and **Warehouse** (order picking on a simulated floor plan). |
| `test_tutorial2.py` | Test suite. |
| `deploy.sh` + `../Dockerfile` | Deploy the whole server to **Cloud Run** (see [Deploy to Cloud Run](#4-deploy-to-cloud-run)). |
| `report.html` | Optional generated artifact — the evolution report. |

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
GOOGLE_MAP_API=...              # Google Maps JS API key, for the Jakarta map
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
uv run pytest                         # test suite
```

### 2. Real AlphaEvolve run (costs tokens, takes a few minutes)
```bash
uv run python -u run_cloud.py         # -u = live progress
```
Writes `run_results.json` (contains the winning `bestCode`) and `report.html`.

### 3. Explore in the browser — RouteLab (`server.py`)
One server serves everything. Start it and open the URL; use the sidebar navigation.
```bash
uv run python server.py          # builds the comparison data, then serves http://127.0.0.1:8000
# open http://127.0.0.1:8000 in your browser
```
> Works even *before* a cloud run — it falls back to the seed heuristic and labels that in the UI.

**Benchmark Dashboard** — a beginner-friendly explainer plus the animated comparison of
**Naive vs OR-Tools vs AlphaEvolve**:
- **Animated 3D route maps** (one per method); **drag to rotate/zoom**. Distance counters race as routes build.
- **Instance selector** (vrp-01…05), **play/pause**, **speed** slider, and **method toggles**.
- A **total-distance bar chart**, AlphaEvolve's **score-progression sparkline**, and the evolved
  **source code** (syntax-highlighted with copy button).

Example three-way result (5 shared instances, total distance):

| method | total | time | vs OR-Tools |
|---|---|---|---|
| Naive seed | 5264.4 | 0.3 ms | +94.23% |
| OR-Tools | 2710.4 | 10.0 s | baseline |
| AlphaEvolve (`gemini-3.5-flash`, 5 candidates) | **2692.0** | 176 ms | **−0.68%** |

**Jakarta Live Map** *(needs the Google Maps key)* — a real **Google Maps** Jakarta view:
- Place depot and stops (each stop has a demand); click a stop to remove, drag to move.
- Set vehicles/capacity, hit **Solve** — or **Load Jakarta sample** (Monas depot; Kota Tua, Tanjung
  Priok, Kelapa Gading, …).
- **Follow actual roads** (default on) uses the **Google Routes API** for real driving
  distances/times and draws routes along real roads. Uncheck for instant straight-line mode.
- Pick which algorithm's routes to show; a legend lists each vehicle's colour, load, and distance.

**Warehouse Order Picking** *(no Maps key — works fully offline)* — the same CVRP, re-skinned as
**order picking**. A human stock picker works a warehouse floor:
- **Station** = the picking station (the CVRP depot). Every trip starts and ends there.
- Each **item** sits in a slot at a rack face; the number in the circle is its **units** (the demand).
- **Capacity** = units the picker can carry per trip; **max trips** = how many times they may come
  back to the station (the vehicle count).
- Distances are **true walking metres down the aisles around the rack blocks** — not straight
  lines.

---

## 4. Deploy to Cloud Run

```bash
./tutorial2/deploy.sh                        # from the repo root
SERVICE=routelab-demo REGION=asia-southeast1 ./tutorial2/deploy.sh
```

**We deploy the server, not just the page.** `app.html` is not standalone — OR-Tools, the Routes
API key, the walking-distance matrix and the evolved heuristic all live in Python, and the server
injects the data and the Maps key into the HTML before serving it.

### The `.gcloudignore` trap
`gcloud run deploy --source` falls back to **`.gitignore`** when no `.gcloudignore` exists. This
repo's `.gitignore` excludes `run_results.json` — but *that file is the AlphaEvolve evolved
heuristic*. Without an explicit `.gcloudignore`, the deploy succeeds and the app quietly serves the
naive seed as AlphaEvolve. Verify after deploying:
```bash
curl -s https://YOUR-URL/health
# {"ok":true,"alphaevolve":"AlphaEvolve-evolved heuristic"}
```
