"""Run the subset-sum demo on the REAL AlphaEvolve (Gemini Enterprise) API.

Verbose edition: logs exactly what is sent IN to AlphaEvolve and what comes
OUT of it at every step.

Flow (matches the discoveryengine v1alpha schema):
  create experiment -> seed program (with EVOLVE-BLOCK) -> start
  -> loop: acquirePrograms -> run evaluator.py -> submitProgramsEvaluations
  -> list programs, report the best evolved program + diff vs the seed.
"""

import difflib
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import time
import urllib.request
import urllib.error

import report
from evaluator import score_program, scalar
from report import evolve_block  # shared with run_openevolve.py

# ---- config from .env ----
ENV = {}
with open(os.path.join(os.path.dirname(__file__), "..", ".env")) as f:
    for line in f:
        if "=" in line and not line.startswith("#"):
            k, v = line.strip().split("=", 1)
            ENV[k] = v
PROJECT = ENV["GOOGLE_CLOUD_PROJECT"]
ENGINE = "alpha-evolve-experiment-engine"
API = "https://discoveryengine.googleapis.com/v1alpha"
# AlphaEvolve's resource-name validator requires the project NUMBER, not the id.
PNUM = ENV.get("GOOGLE_CLOUD_PROJECT_NUMBER")
if not PNUM:
    try:
        PNUM = (
            subprocess.check_output(
                [
                    "gcloud",
                    "projects",
                    "describe",
                    PROJECT,
                    "--format=value(projectNumber)",
                ],
                stderr=subprocess.DEVNULL,
            )
            .decode()
            .strip()
        )
    except Exception:
        PNUM = "671247654914"  # hello-world-418507
COLL = f"{API}/projects/{PNUM}/locations/global/collections/default_collection"

TOKEN = (
    subprocess.check_output(
        ["gcloud", "auth", "application-default", "print-access-token"]
    )
    .decode()
    .strip()
)
HDR = {
    "Authorization": f"Bearer {TOKEN}",
    "x-goog-user-project": PROJECT,
    "Content-Type": "application/json",
}

MAX_PROGRAMS = 6  # generation budget for the VRP search
WALL_CLOCK_LIMIT = 600  # seconds
METRIC = "score"  # the single metric AlphaEvolve maximizes (higher = better routes)
# The generator model. Override with ALPHAEVOLVE_MODEL in .env (mirrors how
# run_openevolve.py takes OPENEVOLVE_MODEL) — the name is passed straight through to
# generationSettings.models, so only models the engine accepts will work.
MODEL = (
    os.environ.get("ALPHAEVOLVE_MODEL")
    or ENV.get("ALPHAEVOLVE_MODEL")
    or "gemini-3.5-flash"
)


# --------------------------------------------------------------------------
# logging helpers
# --------------------------------------------------------------------------
def _shorten(obj, maxlen=500):
    """Recursively trim long strings so logs stay readable."""
    if isinstance(obj, str):
        return (
            obj if len(obj) <= maxlen else obj[:maxlen] + f"…<+{len(obj)-maxlen} chars>"
        )
    if isinstance(obj, dict):
        return {k: _shorten(v, maxlen) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_shorten(v, maxlen) for v in obj]
    return obj


def _blk(text, prefix):
    return textwrap.indent(text, prefix)


def call(method, url, body=None, label=None, log=True):
    """HTTP call to the API. When log=True, prints the request + response."""
    tag = label or url.split("/collections/")[-1]
    if log:
        print(f"\n══ {method} {tag}")
        if body is not None:
            print("  IN ▶ (payload sent to AlphaEvolve):")
            print(_blk(json.dumps(_shorten(body), indent=2), "       "))
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers=HDR, method=method)
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            raw = r.read().decode()
            status, resp = r.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as e:
        status, resp = e.code, {"error": e.read().decode()}
    if log:
        print(f"  OUT ◀ HTTP {status} (returned by AlphaEvolve):")
        print(_blk(json.dumps(_shorten(resp), indent=2), "       "))
    return status, resp


# The seed program is the frozen initial_program.py (kept in sync on disk).
with open(os.path.join(os.path.dirname(__file__), "initial_program.py")) as _sf:
    SEED = _sf.read()


def evaluate_files(files):
    """Write candidate files to a temp dir, score the entry point."""
    with tempfile.TemporaryDirectory() as d:
        entry = None
        for fobj in files:
            p = os.path.join(d, fobj["path"])
            os.makedirs(os.path.dirname(p) or d, exist_ok=True)
            with open(p, "w") as fh:
                fh.write(fobj.get("content", ""))
            if fobj["path"] == "initial_program.py":
                entry = p
        return score_program(entry or p)


def main():
    run = {
        "meta": {
            "project": PROJECT,
            "projectNumber": PNUM,
            "engine": ENGINE,
            "model": MODEL,
            "maxPrograms": MAX_PROGRAMS,
            "problem": "Capacitated Vehicle Routing: evolve solve(instance) to route a "
            "fleet through all customers with minimum total distance, respecting vehicle "
            "capacity.",
            "metric": "score = mean(NN_dist / (NN_dist + route_dist)); 0.5 = matches "
            "nearest-neighbour, higher = shorter routes",
            "runner": "run_cloud.py",
            "resultsFile": "run_results.json",
        },
        "seed": {},
        "steps": [],
        "result": {},
    }
    print("#" * 74)
    print("# AlphaEvolve run — Capacitated Vehicle Routing (CVRP) heuristic")
    print(f"# project={PROJECT} ({PNUM})  engine={ENGINE}  model={MODEL}")
    print("#" * 74)

    # 1. session — must use a UUID sessionId (numeric auto-ids are rejected)
    import uuid

    session_id = str(uuid.uuid4())
    print(f"\n### STEP 1 — create session (UUID id required)")
    call(
        "POST",
        f"{COLL}/engines/{ENGINE}/sessions?sessionId={session_id}",
        {"userPseudoId": "tutorial"},
        label=f"sessions/{session_id[:8]}…",
    )
    parent = f"{COLL}/engines/{ENGINE}/sessions/{session_id}"

    # 2. create experiment
    print(f"\n### STEP 2 — create experiment (this is the campaign config)")
    cfg = {
        "config": {
            "title": "CVRP heuristic — OR-Tools vs AlphaEvolve",
            "problemDescription": (
                "Improve the evolvable block of solve(instance) for the Capacitated "
                "Vehicle Routing Problem. `instance` is a dict with keys: coords (list "
                "of (x, y) tuples, index 0 is the depot, indices 1..N are customers), "
                "demands (list parallel to coords, demands[0]=0), num_vehicles (K), and "
                "capacity (Q). Return a list of routes; each route is a list of customer "
                "indices (1..N); the depot (0) is implied at the start and end of every "
                "route. Constraints: serve every customer exactly once, use at most K "
                "routes, and keep each route's total demand <= Q. Objective: minimize "
                "total euclidean distance (depot->...->depot summed over routes). A "
                "higher score means shorter total distance. Better construction ideas: "
                "nearest-neighbour, savings (Clarke-Wright), sweep, then local swaps."
            ),
            "programLanguage": "python",
            "runSettings": {
                "maxPrograms": MAX_PROGRAMS,
                "concurrency": 2,
                "maxDuration": "1800s",
            },
            "generationSettings": {
                "context": (
                    "solve(instance) MUST be self-contained: use only the Python "
                    "standard library, do not import any project modules, and do not "
                    "read files. Everything needed is in the instance argument. Always "
                    "return a feasible solution (all customers once, <= K routes, "
                    "per-route demand <= Q)."
                ),
                "includeFullProgramInPrompt": True,
                "models": [{"name": MODEL, "weight": 1.0}],
            },
            "evolutionSettings": {
                "parentSamplingConfig": {
                    "paretoSamplingConfig": {"paretoSamplingProbability": 0.0}
                }
            },
        }
    }
    st, exp = call(
        "POST",
        f"{parent}/alphaEvolveExperiments",
        cfg,
        label="alphaEvolveExperiments:create",
    )
    if st != 200:
        print("create experiment FAILED")
        sys.exit(1)
    exp_name = f"{API}/{exp['name']}"  # returned name is relative; make it a full URL
    exp_id = exp["name"].split("/")[-1]

    # 3. seed program (the EVOLVE-BLOCK starting point) — must include an initial evaluation
    print(f"\n### STEP 3 — upload seed program (generation 0) WITH its baseline score")
    seed_files = [
        {"path": "initial_program.py", "content": SEED, "programLanguage": "python"}
    ]
    seed_eval = evaluate_files(seed_files)
    print(
        "  (we score the seed locally first — AlphaEvolve requires ≥1 score on the seed)"
    )
    print(f"  seed evolve-block:\n{_blk(evolve_block(SEED), '        | ')}")
    print(f"  seed baseline {METRIC} = {scalar(seed_eval)}")
    seed_body = {
        "content": {"description": "seed", "files": seed_files},
        "evaluation": seed_eval,
    }
    call(
        "POST",
        f"{exp_name}/alphaEvolvePrograms",
        seed_body,
        label="alphaEvolvePrograms:seed",
    )
    run["seed"] = {
        "code": SEED,
        "block": evolve_block(SEED),
        "score": scalar(seed_eval),
        "insight": seed_eval["insights"]["insights"][0]["text"],
    }

    # 4. start
    print(f"\n### STEP 4 — start the experiment (Gemini begins generating candidates)")
    st, op = call(
        "POST", f"{exp_name}:start", {"name": exp_name}, label="experiment:start"
    )
    if st != 200:
        sys.exit(1)

    # 5. worker loop: acquire -> evaluate -> submit
    print(
        f"\n### STEP 5 — worker loop:  acquire candidates ▶ score them ▶ submit scores"
    )
    t0 = time.time()
    submitted = 0
    while time.time() - t0 < WALL_CLOCK_LIMIT:
        # poll experiment state quietly (no full log — this runs every 10s)
        _, exp_now = call("GET", exp_name, label="experiment:get", log=False)
        stats = exp_now.get("stats", {})
        state = exp_now.get("state")
        if state in ("COMPLETED", "FAILED"):
            print(f"\n  ■ experiment {state}. stats={stats}")
            break

        # acquire candidates AlphaEvolve generated
        _, acq = call(
            "POST",
            f"{exp_name}:acquirePrograms",
            {"desiredProgramsCount": 4},
            log=False,
        )
        progs = acq.get("alphaEvolvePrograms") or acq.get("programs") or []
        if not progs:
            print(
                f"  · [{int(time.time()-t0):>3}s] acquire ▶ queue empty  "
                f"(state={state}, evaluated={stats.get('evaluatedCandidatesCount',0)}/{MAX_PROGRAMS}) — Gemini still generating…"
            )
            time.sleep(10)
            continue

        print(
            f"\n  ┌─[{int(time.time()-t0)}s] acquirePrograms OUT ◀ {len(progs)} candidate(s) RETURNED by AlphaEvolve:"
        )
        for p in progs:
            pid = p["name"].split("/")[-1]
            files = (p.get("content") or {}).get("files", [])
            parents = [pp.split("/")[-1] for pp in p.get("parentPrograms", [])]
            code = files[0].get("content", "") if files else ""
            payload = (
                evaluate_files(files)
                if files
                else {"scores": {"scores": [{"metric": METRIC, "score": -100000}]}}
            )
            print(
                f"  │  ← candidate {pid}  state={p.get('state')}  parents={parents or '—'}  "
                f"lockToken={'yes' if p.get('lockToken') else 'MISSING'}"
            )
            print(_blk(evolve_block(code) or "(no content)", "  │      code▶ "))
            print(f"  │    IN ▶ score we submit back: {METRIC}={scalar(payload)}")
            # NOTE: the API accepts exactly ONE evaluation submission per call.
            st_sub, sub_resp = call(
                "POST",
                f"{exp_name}:submitProgramsEvaluations",
                {
                    "evaluationSubmissions": [
                        {
                            "program": p["name"],
                            "lockToken": p.get("lockToken", ""),
                            "evaluation": payload,
                        }
                    ]
                },
                log=False,
            )
            print(f"  │    submitProgramsEvaluations OUT ◀ HTTP {st_sub}")
            if st_sub != 200:
                print(_blk(json.dumps(_shorten(sub_resp), indent=2), "  │    ⚠ "))
            submitted += 1
            elapsed = int(time.time() - t0)
            run["steps"].append(
                {
                    "n": submitted,
                    "t": elapsed,
                    "programId": pid,
                    "parents": parents,
                    "state": p.get("state"),
                    "code": code,
                    "block": evolve_block(code),
                    "score": scalar(payload),
                    "submitHttp": st_sub,
                    # `sub` is the caption report.py prints on each step card.
                    "sub": f"t+{elapsed}s · program …{pid[-6:]} · parent "
                    f"…{', '.join(x[-6:] for x in parents) or '—'} · submit HTTP {st_sub}",
                    "insight": payload.get("insights", {})
                    .get("insights", [{}])[0]
                    .get("text", ""),
                }
            )
        print("  └─")

        if submitted >= MAX_PROGRAMS:
            time.sleep(8)

    # 6. report
    print(f"\n### STEP 6 — final results (list all programs, ranked)")
    _, lst = call(
        "GET",
        f"{exp_name}/alphaEvolvePrograms?pageSize=100",
        label="alphaEvolvePrograms:list",
        log=False,
    )
    programs = lst.get("alphaEvolvePrograms", [])
    scored = []
    for p in programs:
        sc = ((p.get("evaluation") or {}).get("scores") or {}).get("scores") or []
        if sc:
            scored.append((sc[0]["score"], p))
    scored.sort(key=lambda x: x[0], reverse=True)
    print(f"  programs returned by AlphaEvolve: {len(programs)}")
    for i, (v, p) in enumerate(scored[:5], 1):
        print(f"    {i}. {METRIC}={v}  {p['name'].split('/')[-1]}")

    run["result"]["stats"] = stats
    if scored:
        best = scored[0][1]
        best_code = (best.get("content") or {}).get("files", [{}])[0].get("content", "")
        diff = "\n".join(
            difflib.unified_diff(
                SEED.splitlines(),
                best_code.splitlines(),
                fromfile="seed",
                tofile="winner",
                lineterm="",
            )
        )
        run["result"].update(
            {
                "bestScore": scored[0][0],
                "bestCode": best_code,
                "bestBlock": evolve_block(best_code),
                "diff": diff,
                "programCount": len(programs),
            }
        )
        print("\n  === WINNING EVOLVED PROGRAM (returned by AlphaEvolve) ===")
        print(_blk(best_code, "    "))
        print("  === DIFF: seed (IN) -> winner (OUT) ===")
        print(_blk(diff, "    "))
    print(f"\n  experiment id: {exp_id}")

    # write artifacts
    here = os.path.dirname(__file__)
    with open(os.path.join(here, "run_results.json"), "w") as fh:
        json.dump(run, fh, indent=2)
    with open(os.path.join(here, "report.html"), "w") as fh:
        fh.write(report.render_html(run, brand="alphaevolve", metric=METRIC))
    print("  wrote run_results.json and report.html")


if __name__ == "__main__":
    main()
