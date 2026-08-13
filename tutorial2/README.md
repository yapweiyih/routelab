# tutorial2 — CVRP: OR-Tools vs AlphaEvolve vs OpenEvolve

**Problem:** Capacitated Vehicle Routing (CVRP). A fleet of `K` vehicles (each capacity `Q`)
must serve every customer from a depot, minimizing total travel distance, with each route's
demand ≤ `Q`. Classic NP-hard optimization.

**The comparison — one solver and two evolutionary coding agents:**
- **OR-Tools** — Google's classic routing solver. Runs a real per-instance search (near-optimal,
  but seconds per instance).
- **AlphaEvolve** — evolves a *reusable heuristic* (`solve(instance)`), scored by our evaluator,
  via a **real Gemini Enterprise cloud run**. Runs in microseconds, generalizes to new instances.
- **OpenEvolve** — the open-source implementation of the same idea (`pip install openevolve`).
  Runs **locally** against any OpenAI-compatible LLM endpoint, and keeps a **MAP-Elites archive**
  of diverse programs spread over **islands** rather than one champion lineage.

Both engines are given the **same seed program**, the **same evaluator**, and the **same problem
brief** — so any score difference is the engine, not the setup.

| | AlphaEvolve (`run_cloud.py`) | OpenEvolve (`run_openevolve.py`) |
|---|---|---|
| Where it runs | Google-hosted service (discoveryengine v1alpha) | your machine, `pip install openevolve` |
| Auth | `gcloud auth application-default login` | an API key for any OpenAI-compatible endpoint |
| You supply | scores, by polling `acquirePrograms` → `submitProgramsEvaluations` | an `evaluate(path)` function; the library drives the loop |
| Population | parent sampling / Pareto config | MAP-Elites grid × islands with periodic migration |
| Feedback | the score you submit | the score **plus artifacts** (stderr/reasons) injected into the next prompt |
| Reproducible | no seed knob | `random_seed: 42` |

| File | What it is |
|---|---|
| `cvrp.py` | Shared source of truth: deterministic instances + distance/feasibility helpers. Imported by everything. |
| `initial_program.py` | The seed. Only the `# EVOLVE-BLOCK` is evolved. Weak first-fit heuristic. **Both** engines start here. |
| `evaluator.py` | The judge — scores a heuristic's routes (higher = shorter), enforces feasibility. |
| `baseline_ortools.py` | OR-Tools routing solver over the same instances. |
| `run_cloud.py` | **Real AlphaEvolve run** → writes `run_results.json` + `report.html`. |
| `run_openevolve.py` | **Real OpenEvolve run** → writes `openevolve_results.json` + `openevolve_report.html`. |
| `openevolve_evaluator.py` | Adapter exposing `evaluate(program_path)` in OpenEvolve's shape, wrapping the shared `evaluator.py`. |
| `openevolve_config.yaml` | OpenEvolve config — LLM endpoint, MAP-Elites/island settings, and the same problem brief AlphaEvolve gets. |
| `report.py` | Shared HTML report renderer — both runners produce the same run schema. |
| `winner.py` | Loads either engine's evolved heuristic (`load_engine("alphaevolve"|"openevolve")`), falling back to the seed. |
| `vizdata.py` | Builds the dashboard's 4-way comparison data (naive / OR-Tools / AlphaEvolve / OpenEvolve). |
| `warehouse.py` | Warehouse floor plan: rack/slot layout generator, random pick lists, and **true aisle-walking** distances (`walk_matrix`) + paths (`walk_path`, `route_polyline`). |
| `server.py` + `app.html` | **RouteLab** — the one UI. Serves a page with three tabs: **📊 Dashboard** (animated three.js comparison), **🇮🇩 Live Map** (drop your own stops on real Jakarta roads) and **🏬 Warehouse** (order picking on a simulated floor plan). |
| `test_tutorial2.py`, `test_openevolve.py` | Test suite. The OpenEvolve tests run a **real evolution loop against a stub LLM served in-process** — no API key, no network. |
| `deploy.sh` + `../Dockerfile` | Deploy the whole server to **Cloud Run** (see [Deploy to Cloud Run](#4-deploy-to-cloud-run)). |
| `report.html`, `openevolve_report.html` | Optional generated artifacts — the evolution reports. |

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
GOOGLE_MAP_API=...              # Google Maps JS API key, for the Jakarta map (step 5)

# for the OpenEvolve run — any OpenAI-compatible endpoint
OPENEVOLVE_API_KEY=...
OPENEVOLVE_API_BASE=https://generativelanguage.googleapis.com/v1beta/openai/
OPENEVOLVE_MODEL=gemini-3.6-flash
```
OpenEvolve needs **no Google Cloud auth** — just a key for whatever LLM you point it at. A local
model works too: `OPENEVOLVE_API_BASE=http://localhost:11434/v1`, `OPENEVOLVE_MODEL=qwen2.5-coder:7b`.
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
uv run python openevolve_evaluator.py # the same score, in OpenEvolve's metrics+artifacts shape
uv run pytest                         # full suite, incl. a real OpenEvolve loop vs a stub LLM
```

### 2. Real AlphaEvolve run (costs tokens, takes a few minutes)
```bash
uv run python -u run_cloud.py         # -u = live progress
```
Writes `run_results.json` (contains the winning `bestCode`) and `report.html`.

### 2b. Real OpenEvolve run (costs tokens, runs locally)
```bash
uv run python -u run_openevolve.py                       # uses openevolve_config.yaml + .env
uv run python -u run_openevolve.py --iterations 50       # longer search
uv run python -u run_openevolve.py --model gemini-2.5-pro
uv run python -u run_openevolve.py --api-base http://localhost:11434/v1 --model qwen2.5-coder:7b
```
Writes `openevolve_results.json` + `openevolve_report.html` (same layout as `report.html`, amber
accent), and leaves `openevolve_output/` with OpenEvolve's own checkpoints, logs and best program.

The two runs are independent — do either, both, or neither. Any engine you skip falls back to the
seed heuristic and the UI labels it "not run yet" with a ⚠ next to its row.

### 3. Explore in the browser — RouteLab (`server.py`)
One server serves everything. Start it and open the URL; use the tabs at the top.
```bash
uv run python server.py          # builds the comparison data, then serves http://127.0.0.1:8000
# open http://127.0.0.1:8000 in your browser
```
> Works even *before* a cloud run — it falls back to the seed heuristic and labels that in the UI.

**📊 Dashboard tab** — a beginner-friendly (ELI5) explainer plus the animated comparison of
**Naive vs OR-Tools vs AlphaEvolve vs OpenEvolve**:
- **Animated 3D route maps** (one per method); **drag to rotate/zoom**. Distance counters race as routes build.
- **Instance selector** (vrp-01…05), **play/pause**, **speed** slider, and **method toggles**.
- A **total-distance bar chart**, a **score-progression sparkline per engine** (side by side, so you
  can see which one climbed further and in how many candidates), and a tabbed view of each engine's
  evolved **source code** (syntax-highlighted).

Example four-way result (5 shared instances, total distance). **Both engines get the same budget of
5 candidates**, so this measures the engine, not who was allowed more tries:

| method | total | time | vs OR-Tools |
|---|---|---|---|
| 🐌 Naive | 5264.4 | 0.3 ms | +94.23% |
| 🧭 OR-Tools | 2710.4 | 10.0 s | baseline |
| 🧬 AlphaEvolve (`gemini-3.5-flash`, 5 candidates) | **2692.0** | 176 ms | **−0.68%** |
| 🧪 OpenEvolve (`gemini-3.6-flash`, 5 candidates) | 2766.8 | 3 ms | +2.08% |

At equal budget AlphaEvolve edges it: it beats the solver, OpenEvolve gets within ~2%. Give
OpenEvolve more tries (`--iterations 30`) and it closes the gap to −0.39% — see
[Example results from real runs](#example-results-from-real-runs) below.

**🇮🇩 Live Map tab** *(needs the Google Maps key)* — a real **Google Maps** Jakarta view:
- **📍 Place depot**, **📦 Place stop** (each stop has a demand); **click a stop to remove**, **drag to move**.
- Set vehicles/capacity, hit **Solve** — or **Load Jakarta sample** (Monas depot; Kota Tua, Tanjung
  Priok, Kelapa Gading, …).
- **🛣 Follow actual roads** (default on) uses the **Google Routes API** for real driving
  distances/times and draws routes along real roads. Uncheck for instant straight-line mode.
- Pick which algorithm's routes to show; a legend lists each vehicle's colour, load, and distance.

Why a server? OR-Tools and the Routes API key run in Python, not the browser. The Live Map POSTs
your dropped points to `/solve`, which:
- (driving mode) calls the **Routes API Compute Route Matrix** for a real road-distance matrix,
  feeds it to OR-Tools, measures every method's routes on it, and fetches real road polylines via
  **computeRoutes**; falls back to straight-line with a warning if the Routes API errors;
- runs all four methods, each evolved heuristic taken from that engine's last run.

Requires the **Routes API** enabled on your key (in addition to Maps JavaScript API). Driving mode
is limited to ≤24 stops (Routes API matrix cap). Example on the sample stops (real roads, K=4 Q=12):
Naive `128.49 km` → AlphaEvolve `107.03 km` (4 ms) → OpenEvolve `107.03 km` (0.3 ms) → OR-Tools
`106.44 km` (3 s) — both evolved heuristics find the *same* tour, within 0.6% of the solver, on a
road network neither was trained on, ~1000× faster.

**🏬 Warehouse tab** *(no Maps key — works fully offline)* — the same CVRP, re-skinned as **order
picking**. A human stock picker works a warehouse floor:
- ★ **Station** = the picking station (the CVRP depot). Every trip starts and ends there.
- ⚪ Each **item** sits in a slot at a rack face; the number in the circle is its **units** (the demand).
- **Capacity** = units the picker can carry per trip; **max trips** = how many times they may come
  back to the station (the vehicle count). Each trip's units must sum to ≤ capacity, so a long pick
  list splits into several walks.
- 🚶 Distances are **true walking metres down the aisles around the rack blocks** — not straight
  lines. Exactly like the Live Map's 🛣 road mode: the heuristics plan on (x, y), OR-Tools is *given*
  the walking matrix, and **every** method is measured on it, so the comparison is apples-to-apples.
- Controls: `items` / `capacity` / `max trips`, **🎲 Randomize warehouse** (new layout + pick list),
  **▶ Solve**, **Clear**. Click an item to drop it from the list, or click a faint empty slot to add
  one there (units from the small input) — results invalidate just like the map tab.
- Results mirror the Live Map: an algorithm selector, a legend of every **trip** (colour, load `n/Q`,
  item count, metres) and a table of metres / minutes / ms / trips / gap-vs-OR-Tools. **▶ Walk it**
  animates the picker along the selected plan while a counter races to its total distance.
- Minutes = walking time at `WALK_SPEED_MPS` (1.2 m/s) plus `PICK_SECONDS` (10 s) per item picked.

The floor plan is an **inline SVG** drawn in warehouse metres (0,0 bottom-left), so the coordinate
system, racks, slots and routes are all in real units.

Example (seed 7, 14 items, Q=8, 6 trips): Naive `910 m` → OpenEvolve `568 m` (+2.7%, 0.8 ms) →
AlphaEvolve `559 m` (+1.1%, 41 ms) → OR-Tools `553 m` (3 s). Note the reversal from the Dashboard:
here OR-Tools *wins*, and **both** evolved heuristics trail it. They were evolved against
**Euclidean** instances, so aisle-walking distance is out-of-distribution for them — their geometric
intuitions (savings, sweep angles, 2-opt on straight lines) no longer match the metric they are
scored on, while OR-Tools simply plans on whatever matrix you hand it. Still ~100× faster, and still
far better than naive. That both engines fail the *same* way is the useful signal: it is the
evaluator's instance distribution that is limiting, not either engine. Re-running either runner with
a walking-distance evaluator would be the fix.

Endpoints behind it:
- `POST /warehouse/generate` `{"seed": int|null, "n_items": int}` → `{"layout", "items", "seed"}`.
- `POST /warehouse/solve` `{"seed", "items", "capacity", "max_trips"}` → `{"layout", "items",
  "methods", "meta"}`, where each method has `distance_m`, `duration_min`, `runtime_ms`, `feasible`,
  `trips`, `routes`, `paths` and `routes_info`. The layout is rebuilt from the seed, so what the
  server solved is exactly what the browser drew.

---

## Quick reference — full run, in order
```bash
cd .. && uv sync                        # 1. deps (once)
gcloud auth application-default login    # 2. auth for the cloud run (once)
cd tutorial2
uv run pytest                            # 3. (optional) tests
uv run python -u run_cloud.py            # 4a. AlphaEvolve run -> run_results.json, report.html
uv run python -u run_openevolve.py       # 4b. OpenEvolve run  -> openevolve_results.json, …report.html
uv run python server.py                  # 5. serve RouteLab -> http://127.0.0.1:8000
# open http://127.0.0.1:8000  (📊 Dashboard + 🇮🇩 Live Map + 🏬 Warehouse tabs)
```

---

## 4. Deploy to Cloud Run

```bash
./tutorial2/deploy.sh                        # from the repo root
REGION=us-central1 ./tutorial2/deploy.sh     # override any setting
```

**We deploy the server, not just the page.** `app.html` is not standalone — OR-Tools, the Routes
API key, the walking-distance matrix and the evolved heuristics all live in Python, and the server
injects the data and the Maps key into the HTML before serving it. On a static bucket you would get
the Dashboard tab and two dead tabs.

The repo-root `Dockerfile` builds it: `uv sync --frozen` from `uv.lock`, then `COPY tutorial2/`.
`server.py` reads `PORT` and `HOST` from the environment (Cloud Run supplies `PORT` and requires
binding `0.0.0.0`), and treats a missing `.env` as fine — config arrives as env vars instead.

Test the exact container Cloud Run will run, before deploying:
```bash
docker build -t routelab .
docker run --rm -p 8080:8080 -e GOOGLE_MAP_API=... routelab
# http://127.0.0.1:8080 — should behave identically to the local server
```

### The `.gcloudignore` trap ⚠️
`gcloud run deploy --source` falls back to **`.gitignore`** when no `.gcloudignore` exists. This
repo's `.gitignore` excludes `run_results.json` and `openevolve_results.json` — but *those two files
are the evolved heuristics*. Without an explicit `.gcloudignore`, the deploy succeeds and the app
quietly serves the naive seed as both "AlphaEvolve" and "OpenEvolve". The committed `.gcloudignore`
prevents that; `deploy.sh` also warns if either file is missing. Verify after deploying:
```bash
curl -s https://YOUR-URL/health
# {"ok":true,"alphaevolve":"AlphaEvolve-evolved heuristic","openevolve":"OpenEvolve-evolved heuristic"}
# "seed heuristic (… has not been run yet)" means the JSON did not make it into the image.
```

### Settings and why
| flag | value | why |
|---|---|---|
| `--memory` | `1Gi` | ortools + numpy + the cached dashboard data |
| `--concurrency` | `8` | each `/solve` burns ~3 CPU-seconds in OR-Tools; the default 80 would thrash |
| `--max-instances` | `3` | caps blast radius on a public endpoint (see below) |
| `--timeout` | `120` | driving mode does a Routes matrix call plus one polyline call per vehicle |
| `--allow-unauthenticated` | on | so the URL works in a browser. Drop it and use `gcloud run services proxy` for a private demo |

Cold start is ~15 s: startup pre-computes the dashboard by running OR-Tools over all 5 instances, so
the first page load is instant afterwards. `--min-instances 1` removes the cold start at the cost of
an always-on instance.

### Security: the public endpoint costs you money ⚠️
Two things are worth understanding before sharing the URL:

1. **The Maps key is embedded in the served HTML** — unavoidable for Maps JS, which is why such keys
   are meant to be locked to your origin by HTTP referrer. Add `https://YOUR-URL/*` under the key's
   *Application restrictions → HTTP referrers*.
2. **A referrer-restricted key cannot make the server-side Routes API calls** (no `Referer` header is
   sent), so restricting the single key breaks driving mode. That is what `GOOGLE_ROUTES_API_KEY` is
   for: use a referrer-locked browser key for `GOOGLE_MAP_API` and a separate, IP- or
   API-restricted key for the server. `deploy.sh` passes it through when set, and `server.py` falls
   back to one key for both when it is not.

Until you split them, an unrestricted key in a public page can be scraped and billed to your
project. Check what yours allows with:
```bash
gcloud services api-keys list --format="table(displayName,restrictions.browserKeyRestrictions.allowedReferrers)"
```
Also note `/solve` in driving mode spends Routes API quota per request and is unauthenticated —
`--max-instances` bounds the CPU, not the API spend. For anything beyond a demo, put the service
behind IAM or add rate limiting.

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

## Example results from real runs
From the identical naive first-fit seed and the identical evaluator, both engines get within a few
percent of OR-Tools while running **~100–1000× faster**. That's the whole point: OR-Tools finds a
great answer for *one* instance slowly; an evolutionary coding agent evolves an *algorithm* that
gets near-solver quality instantly and generalizes.

**At the matched 5-candidate budget** (what `openevolve_config.yaml` ships with):

| engine | candidates | wall clock | score | total | vs OR-Tools | what it invented |
|---|---|---|---|---|---|---|
| AlphaEvolve `gemini-3.5-flash` | 5 | ~3 min | 0.3833 → **0.5395** | **2692.0** | **−0.68%** | Clarke-Wright Savings |
| OpenEvolve `gemini-3.6-flash` | 5 | 25 s | 0.3833 → 0.5325 | 2766.8 | +2.08% | Clarke-Wright + 2-opt + relocate |

**Letting OpenEvolve run longer** (`--iterations 30`, 149 s, still ~free): score `0.3833 → 0.5391`,
total `2693.5`, **−0.39%** vs OR-Tools — essentially tying AlphaEvolve. It got there by *refining*
the same idea: multi-start Clarke-Wright sweeping several λ values, an explicit merge pass to
respect the `K` vehicle limit, and a combined 2-opt / relocate / swap local search.

Three things worth taking away:

1. **Both engines rediscovered Clarke-Wright Savings**, independently, from a seed that packs
   customers in list order. Clarke-Wright is what this problem *wants*; two different searches
   found it. That is the result, more than any gap number.
2. **The budget is the variable, not the engine.** At 5 candidates AlphaEvolve is clearly ahead; at
   30, OpenEvolve matches it. The extra tries buy refinement, not a different algorithm.
3. **Run-to-run variance is real.** Two 5-candidate OpenEvolve runs scored 0.5356 and 0.5325.
   `random_seed: 42` fixes OpenEvolve's own sampling, but the LLM at `temperature: 0.8` is not
   reproducible — so treat any single run as one sample, not a benchmark.

On artifacts: the 30-candidate run produced one infeasible program — `runtime error on vrp-01: name
'dist' is not defined` — scored 0.0 with that reason attached as an artifact. In that run the
artifact never actually reached a prompt: the program was never sampled as a parent, so nothing
downstream saw it. The channel only pays off when a failing program gets picked up again. Check for
yourself by grepping the stored prompts in
`openevolve_output/checkpoints/checkpoint_*/programs/*.json` for `REJECTED`.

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

### OpenEvolve gotchas
- **`${VAR}` expansion in the YAML only works for `api_key`** (it happens in
  `LLMModelConfig.__post_init__`). `llm.api_base` and the model `name` are plain literals in
  `openevolve_config.yaml`; `run_openevolve.py` overrides them from `OPENEVOLVE_API_BASE` /
  `OPENEVOLVE_MODEL` (or `--api-base` / `--model`) after loading the config.
- **Penalties are clamped to 0.0**, not passed through as `-100000`. AlphaEvolve hill-climbs on a
  raw scalar and copes; OpenEvolve *bins* metric values into a MAP-Elites grid, where one huge
  negative outlier collapses every other program into a single bin. The rejection reason goes back
  as an **artifact** instead, which OpenEvolve injects into the next prompt — so the LLM is told
  "infeasible on vrp-03: customers not served exactly once" rather than just seeing a bad number.
- **`combined_score`** is the metric OpenEvolve ranks and early-stops on; emit it explicitly or it
  averages every numeric metric you return (which would drag `valid: 1.0` into the score).
- **The same `# EVOLVE-BLOCK-START/END` markers work in both engines** — that is why one
  `initial_program.py` seeds both. With `diff_based_evolution: true` OpenEvolve edits inside them
  via SEARCH/REPLACE blocks.
- The evaluator runs in **worker subprocesses** with a different cwd, so
  `openevolve_evaluator.py` puts its own directory on `sys.path` before importing `evaluator`.
