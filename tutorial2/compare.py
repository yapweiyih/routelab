"""Compare OR-Tools vs the AlphaEvolve-evolved heuristic on the shared CVRP instances,
and render a user-friendly comparison.html.

Reads the winning evolved program from run_results.json (produced by run_cloud.py),
runs it and OR-Tools on the same cvrp.INSTANCES, and writes comparison.html.
This step is offline and cheap — it never triggers a cloud run.
"""
import copy
import html
import json
import os
import tempfile
import time

import cvrp
import baseline_ortools
from evaluator import load_solve

HERE = os.path.dirname(__file__)
PALETTE = ["#38bdf8", "#f472b6", "#22c55e", "#f59e0b", "#a78bfa",
           "#f87171", "#2dd4bf", "#facc15"]


def _load_winner():
    """Return (solve_fn, label, meta). Falls back to the seed if no winner was found."""
    path = os.path.join(HERE, "run_results.json")
    meta = {}
    code = ""
    if os.path.exists(path):
        data = json.load(open(path))
        meta = data.get("meta", {})
        code = (data.get("result") or {}).get("bestCode") or ""
    used_seed = False
    if not code.strip():
        used_seed = True
        code = open(os.path.join(HERE, "initial_program.py")).read()
    fd, tmp = tempfile.mkstemp(suffix="_winner.py", prefix="ae_", dir=HERE)
    with os.fdopen(fd, "w") as fh:
        fh.write(code)
    try:
        solve = load_solve(tmp)
    finally:
        os.remove(tmp)
    label = "seed heuristic (AlphaEvolve found nothing better)" if used_seed \
        else "AlphaEvolve-evolved heuristic"
    return solve, label, meta


def run_evolved(solve):
    rows = []
    for inst in cvrp.INSTANCES:
        t0 = time.perf_counter()
        try:
            routes = solve(copy.deepcopy(inst))
            rt = time.perf_counter() - t0
            ok, reason = cvrp.feasible(routes, inst)
            dist = cvrp.total_distance(routes, inst["coords"]) if ok else None
        except Exception as e:
            routes, rt, ok, reason, dist = [], time.perf_counter() - t0, False, str(e), None
        rows.append({"name": inst["name"], "distance": dist, "runtime": rt,
                     "routes": routes, "feasible": ok, "reason": reason})
    return rows


# ---------------- HTML rendering ----------------
def route_svg(inst, routes, title, box=260):
    e = html.escape
    coords = inst["coords"]
    pad = 18
    sc = (box - 2 * pad) / cvrp.COORD_MAX

    def X(x):
        return pad + x * sc

    def Y(y):
        return box - pad - y * sc  # flip so y grows upward

    parts = [f'<svg viewBox="0 0 {box} {box}" width="100%" style="max-width:{box}px;'
             f'background:#0b1220;border:1px solid #1e293b;border-radius:8px">']
    # routes as colored polylines depot -> customers -> depot
    for ri, r in enumerate(routes):
        if not r:
            continue
        color = PALETTE[ri % len(PALETTE)]
        pts = [(X(coords[0][0]), Y(coords[0][1]))]
        pts += [(X(coords[c][0]), Y(coords[c][1])) for c in r]
        pts.append((X(coords[0][0]), Y(coords[0][1])))
        d = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
        parts.append(f'<polyline points="{d}" fill="none" stroke="{color}" '
                     f'stroke-width="1.6" opacity="0.85"/>')
    # customer dots
    for i, (x, y) in enumerate(coords):
        if i == 0:
            parts.append(f'<rect x="{X(x)-4:.1f}" y="{Y(y)-4:.1f}" width="8" height="8" '
                         f'fill="#e2e8f0"><title>depot</title></rect>')
        else:
            parts.append(f'<circle cx="{X(x):.1f}" cy="{Y(y):.1f}" r="3" fill="#94a3b8">'
                         f'<title>customer {i} (demand {inst["demands"][i]})</title></circle>')
    parts.append(f'<text x="{box/2}" y="14" text-anchor="middle" font-size="11" '
                 f'fill="#cbd5e1">{e(title)}</text></svg>')
    return "".join(parts)


def render(rows_or, rows_ae, ae_label, meta):
    e = html.escape
    # summary
    def total(rows):
        return sum(r["distance"] for r in rows if r["distance"] is not None)
    def rt_ms(rows):
        return sum(r["runtime"] for r in rows) * 1000
    or_total, ae_total = total(rows_or), total(rows_ae)
    gaps = []
    trows = []
    for ro, ra in zip(rows_or, rows_ae):
        od, ad = ro["distance"], ra["distance"]
        gap = ((ad - od) / od * 100) if (od and ad) else None
        if gap is not None:
            gaps.append(gap)
        gap_txt = f"{gap:+.1f}%" if gap is not None else "—"
        gap_col = "#22c55e" if (gap is not None and gap <= 0) else "#f87171"
        n = len(cvrp.INSTANCES[[i["name"] for i in cvrp.INSTANCES].index(ro["name"])]["coords"]) - 1
        trows.append(
            f"<tr><td>{e(ro['name'])}</td><td>{n}</td>"
            f"<td>{od:.1f}</td><td>{ro['runtime']*1000:.0f}</td>"
            f"<td>{'%.1f' % ad if ad else '—'}</td><td>{ra['runtime']*1000:.1f}</td>"
            f"<td style='color:{gap_col};font-weight:600'>{gap_txt}</td>"
            f"<td>{'✓' if ra['feasible'] else '✗ ' + e(ra.get('reason',''))}</td></tr>")
    avg_gap = sum(gaps) / len(gaps) if gaps else 0.0

    # route maps for the largest instance
    big = cvrp.INSTANCES[-1]
    idx = [i["name"] for i in cvrp.INSTANCES].index(big["name"])
    map_or = route_svg(big, rows_or[idx]["routes"], f"OR-Tools · {big['name']}")
    map_ae = route_svg(big, rows_ae[idx]["routes"], f"Evolved · {big['name']}")

    gap_color = "#22c55e" if avg_gap <= 0 else "#f59e0b"
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>CVRP — OR-Tools vs AlphaEvolve</title>
<style>
  :root {{ color-scheme: dark; }}
  * {{ box-sizing: border-box; }}
  body {{ margin:0; background:#0f172a; color:#e2e8f0; font:15px/1.55 -apple-system,Segoe UI,Roboto,sans-serif; }}
  .wrap {{ max-width:960px; margin:0 auto; padding:28px 20px 80px; }}
  h1 {{ font-size:24px; margin:0 0 4px; }}
  h2 {{ font-size:16px; text-transform:uppercase; letter-spacing:.08em; color:#94a3b8; margin:34px 0 14px; border-bottom:1px solid #1e293b; padding-bottom:6px; }}
  .muted {{ color:#94a3b8; }}
  .cards {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(150px,1fr)); gap:12px; margin:18px 0; }}
  .kpi {{ background:#1e293b; border:1px solid #334155; border-radius:12px; padding:14px 16px; }}
  .kpi .v {{ font-size:24px; font-weight:700; }}
  .kpi .l {{ font-size:12px; color:#94a3b8; text-transform:uppercase; letter-spacing:.05em; }}
  table {{ width:100%; border-collapse:collapse; font-size:14px; }}
  th,td {{ padding:8px 10px; text-align:right; border-bottom:1px solid #1e293b; }}
  th:first-child,td:first-child,th:last-child,td:last-child {{ text-align:left; }}
  th {{ color:#94a3b8; font-size:12px; text-transform:uppercase; letter-spacing:.04em; }}
  .maps {{ display:grid; grid-template-columns:1fr 1fr; gap:16px; }}
  .legend {{ font-size:12px; color:#94a3b8; margin-top:8px; }}
  @media (max-width:640px) {{ .maps {{ grid-template-columns:1fr; }} }}
</style></head>
<body><div class="wrap">
  <h1>🚚 CVRP: OR-Tools vs AlphaEvolve</h1>
  <div class="muted">Same {len(cvrp.INSTANCES)} capacitated routing instances solved two ways.<br>
    OR-Tools = classic solver (near-optimal, per-instance search). Heuristic = {e(ae_label)}
    (model <b>{e(meta.get('model','?'))}</b>), runs instantly with no per-instance search.</div>

  <div class="cards">
    <div class="kpi"><div class="v">{or_total:.0f}</div><div class="l">OR-Tools total dist</div></div>
    <div class="kpi"><div class="v">{ae_total:.0f}</div><div class="l">Evolved total dist</div></div>
    <div class="kpi"><div class="v" style="color:{gap_color}">{avg_gap:+.1f}%</div><div class="l">Avg gap (evolved vs OR-Tools)</div></div>
    <div class="kpi"><div class="v">{rt_ms(rows_or):.0f} ms</div><div class="l">OR-Tools total time</div></div>
    <div class="kpi"><div class="v">{rt_ms(rows_ae):.1f} ms</div><div class="l">Evolved total time</div></div>
  </div>

  <h2>Per-instance results</h2>
  <table>
    <tr><th>Instance</th><th>N</th><th>OR-Tools dist</th><th>OR-Tools ms</th>
        <th>Evolved dist</th><th>Evolved ms</th><th>Gap %</th><th>Evolved feasible</th></tr>
    {''.join(trows)}
  </table>
  <div class="muted" style="font-size:12px;margin-top:8px">Gap % = (evolved − OR-Tools) / OR-Tools.
    Green ≤ 0 means the evolved heuristic matched or beat OR-Tools; positive = OR-Tools shorter.</div>

  <h2>Routes on the largest instance ({e(big['name'])}, N={len(big['coords'])-1})</h2>
  <div class="maps"><div>{map_or}</div><div>{map_ae}</div></div>
  <div class="legend">■ depot · ● customer · colored lines = one route per vehicle.</div>

  <p class="muted" style="margin-top:30px;font-size:12px">OR-Tools time limit {baseline_ortools_time()}s/instance ·
    experiment {e(str(meta.get('project','')))} · distances via shared cvrp.total_distance.</p>
</div></body></html>"""


def baseline_ortools_time():
    return 2  # keep in sync with run() below


def main():
    solve, ae_label, meta = _load_winner()
    print(f"Evaluating: {ae_label}")
    rows_ae = run_evolved(solve)
    print("Running OR-Tools baseline…")
    rows_or = baseline_ortools.run_all(time_limit_s=baseline_ortools_time())

    for ro, ra in zip(rows_or, rows_ae):
        ad = f"{ra['distance']:.1f}" if ra["distance"] else "infeasible"
        print(f"  {ro['name']}: OR-Tools {ro['distance']:.1f}  |  evolved {ad}")

    out = os.path.join(HERE, "comparison.html")
    with open(out, "w") as fh:
        fh.write(render(rows_or, rows_ae, ae_label, meta))
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
