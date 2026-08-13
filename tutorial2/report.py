"""Shared HTML report renderer for evolution runs.

Both runners produce the SAME `run` dict, so one renderer serves both and the two
reports stay visually comparable side by side:

  run_cloud.py       -> Google's hosted AlphaEvolve API  -> run_results.json
  run_openevolve.py  -> the open-source OpenEvolve lib   -> openevolve_results.json

Shape:
    {
      "meta":   {"problem": str, "model": str, "engine": str, "project": str,
                 "metric": str},
      "seed":   {"code": str, "block": str, "score": float},
      "steps":  [{"n": int, "t": int, "score": float, "block": str, "sub": str}, ...],
      "result": {"bestScore": float, "bestCode": str, "bestBlock": str,
                 "diff": str, "stats": {...}},
    }
"""

import html
import re

# One accent per engine so the two reports are instantly distinguishable.
BRANDS = {
    "alphaevolve": {"title": "🧬 AlphaEvolve run report", "accent": "#22c55e"},
    "openevolve": {"title": "🧪 OpenEvolve run report", "accent": "#f59e0b"},
}


def evolve_block(code):
    """Extract just the evolvable region of a program for compact display."""
    m = re.search(r"EVOLVE-BLOCK-START\n(.*?)\s*# EVOLVE-BLOCK-END", code, re.S)
    return (m.group(1).rstrip() if m else code).strip("\n")


def _caption(step):
    """The one-line caption under a candidate's badge.

    Runners set `sub` directly; older run_results.json files predate it, so rebuild
    something useful from the fields they do have.
    """
    if step.get("sub"):
        return step["sub"]
    bits = [f"t+{step['t']}s"] if "t" in step else []
    if step.get("programId"):
        bits.append(f"program …{step['programId'][-6:]}")
    if step.get("parents"):
        bits.append("parent …" + ", ".join(p[-6:] for p in step["parents"]))
    if step.get("submitHttp"):
        bits.append(f"submit HTTP {step['submitHttp']}")
    return " · ".join(bits)


def render_html(run, brand="alphaevolve", metric="score"):
    """Build a self-contained HTML report of a whole evolution run."""
    b = BRANDS.get(brand, BRANDS["alphaevolve"])
    accent = b["accent"]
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
            accent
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
            f'<span class="score" style="--v:{score}">{e(metric)} {score} <i>({pct})</i></span></div>'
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
        cards.append(card(f"candidate #{s['n']}", s["score"], _caption(s), s["block"]))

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
    subtitle = " · ".join(
        f"{k} <code>{e(str(v))}</code>"
        for k, v in (("engine", m.get("engine")), ("project", m.get("project")))
        if v
    )

    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(b['title'])} — {e(m.get('model',''))}</title>
<style>
  :root {{ color-scheme: dark; --accent:{accent}; }}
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
  .kpi.good .v {{ color:var(--accent); }}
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
  .winner {{ border:1px solid var(--accent); background:rgba(0,0,0,.25); border-radius:12px; padding:16px; }}
  .winner pre {{ background:#0b1220; }}
  .diff {{ font:13px/1.5 monospace; background:#0f172a; border:1px solid #1e293b; border-radius:8px; padding:12px; overflow:auto; white-space:pre; }}
</style></head>
<body><div class="wrap">
  <h1>{e(b['title'])}</h1>
  <div class="muted">Problem: {e(m.get('problem',''))}<br>
    Model <b>{e(m.get('model',''))}</b>{' · ' + subtitle if subtitle else ''} · metric: {e(m.get('metric',''))}</div>

  <div class="cards">
    <div class="kpi"><div class="v">{base}</div><div class="l">Seed score</div></div>
    <div class="kpi good"><div class="v">{best}</div><div class="l">Best score</div></div>
    <div class="kpi good"><div class="v">+{improvement}</div><div class="l">Improvement</div></div>
    <div class="kpi"><div class="v">{stats.get('evaluatedCandidatesCount','?')}</div><div class="l">Candidates evaluated</div></div>
    <div class="kpi"><div class="v">{stats.get('outputTokenCount','?')}</div><div class="l">Output tokens</div></div>
  </div>

  <h2>Score progression</h2>
  <div class="panel">{chart}
    <div class="muted" style="font-size:12px;margin-top:8px">Grey = seed (what we gave it) · blue = generated candidates · coloured = best. Higher is better.</div>
  </div>

  <h2>Every step: code generated &amp; its score</h2>
  {''.join(cards)}

  <h2>Winner</h2>
  <div class="winner">
    <div class="score" style="margin-bottom:10px">🏆 {e(metric)} {best} — full program returned by the engine</div>
    <pre><code>{e(winner)}</code></pre>
    <div class="muted" style="margin:14px 0 6px">Diff: seed → winner</div>
    <div class="diff">{diff_block}</div>
  </div>

  <p class="muted" style="margin-top:30px;font-size:12px">Generated by {e(m.get('runner','run_cloud.py'))} · raw data in {e(m.get('resultsFile','run_results.json'))}</p>
</div></body></html>"""
