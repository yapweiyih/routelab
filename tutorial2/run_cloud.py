"""Run the subset-sum demo on the REAL AlphaEvolve (Gemini Enterprise) API.

Verbose edition: logs exactly what is sent IN to AlphaEvolve and what comes
OUT of it at every step.

Flow (matches the discoveryengine v1alpha schema):
  create experiment -> seed program (with EVOLVE-BLOCK) -> start
  -> loop: acquirePrograms -> run evaluator.py -> submitProgramsEvaluations
  -> list programs, report the best evolved program + diff vs the seed.
"""

import difflib
import html
import json
import os
import re
import subprocess
import sys
import tempfile
import textwrap
import time
import urllib.request
import urllib.error

from evaluator import score_program, scalar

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


def evolve_block(code):
    """Extract just the evolvable region for compact display."""
    m = re.search(r"EVOLVE-BLOCK-START\n(.*?)\s*# EVOLVE-BLOCK-END", code, re.S)
    return (m.group(1).rstrip() if m else code).strip("\n")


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


def render_html(run):
    """Build a self-contained HTML report of the whole evolution run."""
    m = run["meta"]
    seed = run["seed"]
    steps = run["steps"]
    res = run["result"]
    e = html.escape

    # score series: seed (gen 0) + each step
    series = [("seed", seed.get("score", 0))] + [
        (f"#{s['n']}", s["score"]) for s in steps
    ]
    best = res.get("bestScore", max((v for _, v in series), default=0))
    base = seed.get("score", 0)
    improvement = round(best - base, 4)

    # --- score chart (SVG) ---
    W, H, pad = max(360, 60 * len(series) + 60), 200, 34
    n = max(1, len(series))
    bw = (W - 2 * pad) / n * 0.6
    bars = []
    for i, (lbl, v) in enumerate(series):
        x = pad + (W - 2 * pad) * (i + 0.5) / n - bw / 2
        bh = (H - 2 * pad) * max(0, min(1, v))
        y = H - pad - bh
        color = (
            "#22c55e"
            if v >= best - 1e-9 and v > base
            else ("#64748b" if i == 0 else "#38bdf8")
        )
        bars.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="3" fill="{color}"><title>{e(lbl)}: {v}</title></rect>'
            f'<text x="{x+bw/2:.1f}" y="{y-5:.1f}" text-anchor="middle" font-size="10" fill="#cbd5e1">{v}</text>'
            f'<text x="{x+bw/2:.1f}" y="{H-pad+14:.1f}" text-anchor="middle" font-size="10" fill="#94a3b8">{e(lbl)}</text>'
        )
    chart = (
        f'<svg viewBox="0 0 {W} {H}" width="100%" style="max-width:{W}px">'
        f'<line x1="{pad}" y1="{H-pad}" x2="{W-pad}" y2="{H-pad}" stroke="#334155"/>'
        f'<line x1="{pad}" y1="{pad}" x2="{pad}" y2="{H-pad}" stroke="#334155"/>'
        f'<text x="{pad-6}" y="{pad+4}" text-anchor="end" font-size="10" fill="#94a3b8">1.0</text>'
        f'<text x="{pad-6}" y="{H-pad+4}" text-anchor="end" font-size="10" fill="#94a3b8">0</text>'
        + "".join(bars)
        + "</svg>"
    )

    # --- step cards ---
    def card(title, score, sub, code, cls="step"):
        pct = f"{score*100:.1f}%"
        return (
            f'<div class="{cls}">'
            f'<div class="head"><span class="badge">{e(title)}</span>'
            f'<span class="sub">{e(sub)}</span>'
            f'<span class="score" style="--v:{score}">{METRIC} {score} <i>({pct})</i></span></div>'
            f"<pre><code>{e(code)}</code></pre></div>"
        )

    cards = [
        card(
            "SEED · gen 0",
            seed.get("score", 0),
            "the weak starting program we provided",
            seed.get("block", ""),
            "step seed",
        )
    ]
    for s in steps:
        parents = ", ".join(p[-6:] for p in s["parents"]) or "—"
        sub = f"t+{s['t']}s · program …{s['programId'][-6:]} · parent …{parents} · submit HTTP {s['submitHttp']}"
        cards.append(card(f"candidate #{s['n']}", s["score"], sub, s["block"]))

    # --- diff (colorized) ---
    diff_html = []
    for ln in res.get("diff", "").splitlines():
        c = "#94a3b8"
        if ln.startswith("+") and not ln.startswith("+++"):
            c = "#22c55e"
        elif ln.startswith("-") and not ln.startswith("---"):
            c = "#f87171"
        elif ln.startswith("@@"):
            c = "#c084fc"
        diff_html.append(f'<span style="color:{c}">{e(ln)}</span>')
    diff_block = "<br>".join(diff_html)

    stats = res.get("stats", {})
    winner = res.get("bestCode", "")

    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AlphaEvolve run — {e(m['model'])}</title>
<style>
  :root {{ color-scheme: dark; }}
  * {{ box-sizing: border-box; }}
  body {{ margin:0; background:#0f172a; color:#e2e8f0; font:15px/1.55 -apple-system,Segoe UI,Roboto,sans-serif; }}
  .wrap {{ max-width:960px; margin:0 auto; padding:28px 20px 80px; }}
  h1 {{ font-size:24px; margin:0 0 4px; }}
  h2 {{ font-size:16px; text-transform:uppercase; letter-spacing:.08em; color:#94a3b8; margin:36px 0 14px; border-bottom:1px solid #1e293b; padding-bottom:6px; }}
  .muted {{ color:#94a3b8; }}
  .cards {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(150px,1fr)); gap:12px; margin:18px 0; }}
  .kpi {{ background:#1e293b; border:1px solid #334155; border-radius:12px; padding:14px 16px; }}
  .kpi .v {{ font-size:26px; font-weight:700; }}
  .kpi .l {{ font-size:12px; color:#94a3b8; text-transform:uppercase; letter-spacing:.05em; }}
  .kpi.good .v {{ color:#22c55e; }}
  .panel {{ background:#0b1220; border:1px solid #1e293b; border-radius:12px; padding:16px; }}
  .step {{ background:#111a2e; border:1px solid #24314d; border-left:4px solid #38bdf8; border-radius:10px; padding:12px 14px; margin:12px 0; }}
  .step.seed {{ border-left-color:#64748b; }}
  .step .head {{ display:flex; flex-wrap:wrap; align-items:center; gap:10px; margin-bottom:8px; }}
  .badge {{ background:#1d4ed8; color:#fff; font-size:12px; font-weight:700; padding:3px 9px; border-radius:999px; }}
  .step.seed .badge {{ background:#475569; }}
  .sub {{ font-size:12px; color:#94a3b8; flex:1 1 auto; }}
  .score {{ font-size:13px; font-weight:600; color:#e2e8f0; }}
  .score i {{ color:#94a3b8; font-weight:400; font-style:normal; }}
  pre {{ margin:0; background:#0f172a; border:1px solid #1e293b; border-radius:8px; padding:12px; overflow:auto; }}
  code {{ font:13px/1.5 "SF Mono",Consolas,Menlo,monospace; color:#e2e8f0; }}
  .winner {{ border:1px solid #14532d; background:#052e16; border-radius:12px; padding:16px; }}
  .winner pre {{ background:#031b0d; border-color:#14532d; }}
  .diff {{ font:13px/1.5 monospace; background:#0f172a; border:1px solid #1e293b; border-radius:8px; padding:12px; overflow:auto; white-space:pre; }}
</style></head>
<body><div class="wrap">
  <h1>🧬 AlphaEvolve run report</h1>
  <div class="muted">Problem: {e(m['problem'])}<br>
    Model <b>{e(m['model'])}</b> · engine <code>{e(m['engine'])}</code> · project <code>{e(m['project'])}</code> · metric: {e(m['metric'])}</div>

  <div class="cards">
    <div class="kpi"><div class="v">{base}</div><div class="l">Seed score</div></div>
    <div class="kpi good"><div class="v">{best}</div><div class="l">Best score</div></div>
    <div class="kpi good"><div class="v">+{improvement}</div><div class="l">Improvement</div></div>
    <div class="kpi"><div class="v">{stats.get('evaluatedCandidatesCount','?')}</div><div class="l">Candidates evaluated</div></div>
    <div class="kpi"><div class="v">{stats.get('outputTokenCount','?')}</div><div class="l">Output tokens</div></div>
  </div>

  <h2>Score progression</h2>
  <div class="panel">{chart}
    <div class="muted" style="font-size:12px;margin-top:8px">Grey = seed (what we gave it) · blue = generated candidates · green = best. Higher is better.</div>
  </div>

  <h2>Every step: code generated &amp; its score</h2>
  {''.join(cards)}

  <h2>Winner</h2>
  <div class="winner">
    <div class="score" style="margin-bottom:10px">🏆 {METRIC} {best} — full program returned by AlphaEvolve</div>
    <pre><code>{e(winner)}</code></pre>
    <div class="muted" style="margin:14px 0 6px">Diff: seed → winner</div>
    <div class="diff">{diff_block}</div>
  </div>

  <p class="muted" style="margin-top:30px;font-size:12px">Generated by run_cloud.py · raw data in run_results.json</p>
</div></body></html>"""


def main():
    run = {
        "meta": {
            "project": PROJECT,
            "projectNumber": PNUM,
            "engine": ENGINE,
            "model": "gemini-3.5-flash",
            "maxPrograms": MAX_PROGRAMS,
            "problem": "Capacitated Vehicle Routing: evolve solve(instance) to route a "
            "fleet through all customers with minimum total distance, respecting vehicle "
            "capacity.",
            "metric": "score = mean(NN_dist / (NN_dist + route_dist)); 0.5 = matches "
            "nearest-neighbour, higher = shorter routes",
        },
        "seed": {},
        "steps": [],
        "result": {},
    }
    print("#" * 74)
    print("# AlphaEvolve run — Capacitated Vehicle Routing (CVRP) heuristic")
    print(f"# project={PROJECT} ({PNUM})  engine={ENGINE}  model=gemini-3.5-flash")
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
                "models": [{"name": "gemini-3.5-flash", "weight": 1.0}],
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
            run["steps"].append(
                {
                    "n": submitted,
                    "t": int(time.time() - t0),
                    "programId": pid,
                    "parents": parents,
                    "state": p.get("state"),
                    "code": code,
                    "block": evolve_block(code),
                    "score": scalar(payload),
                    "submitHttp": st_sub,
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
        fh.write(render_html(run))
    print("  wrote run_results.json and report.html")


if __name__ == "__main__":
    main()
