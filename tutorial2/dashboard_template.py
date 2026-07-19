# HTML template for dashboard.py. `__DATA__` is replaced with the inlined viz JSON.
TEMPLATE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>CVRP — Naive vs OR-Tools vs AlphaEvolve</title>
<link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/highlight.js/11.9.0/styles/github-dark.min.css">
<script src="https://cdnjs.cloudflare.com/ajax/libs/highlight.js/11.9.0/highlight.min.js"></script>
<script type="importmap">
{ "imports": {
  "three": "https://unpkg.com/three@0.160.0/build/three.module.js",
  "three/addons/": "https://unpkg.com/three@0.160.0/examples/jsm/"
}}
</script>
<style>
  :root { color-scheme: dark;
    --naive:#f87171; --ortools:#38bdf8; --ae:#22c55e; --bg:#0b1020; --panel:#111a2e; --line:#24314d; }
  * { box-sizing:border-box; }
  body { margin:0; background:radial-gradient(1200px 600px at 50% -10%, #16223f 0%, var(--bg) 60%);
         color:#e2e8f0; font:15px/1.55 -apple-system,Segoe UI,Roboto,sans-serif; }
  .wrap { max-width:1180px; margin:0 auto; padding:26px 20px 90px; }
  h1 { font-size:26px; margin:0 0 6px; letter-spacing:-.01em; }
  h2 { font-size:14px; text-transform:uppercase; letter-spacing:.09em; color:#94a3b8; margin:30px 0 12px;
       border-bottom:1px solid var(--line); padding-bottom:6px; }
  .muted { color:#94a3b8; } .chip { display:inline-block; background:#1e293b; border:1px solid var(--line);
    border-radius:999px; padding:3px 11px; font-size:12px; margin:2px 4px 2px 0; }
  .cards { display:grid; grid-template-columns:repeat(3,1fr); gap:14px; margin:20px 0; }
  .card { background:var(--panel); border:1px solid var(--line); border-radius:14px; padding:16px 18px; position:relative; overflow:hidden; }
  .card::before { content:""; position:absolute; left:0; top:0; bottom:0; width:4px; background:var(--c); }
  .card .name { font-size:13px; text-transform:uppercase; letter-spacing:.06em; color:#cbd5e1; }
  .card .dist { font-size:32px; font-weight:800; margin:4px 0; }
  .card .sub { font-size:12px; color:#94a3b8; }
  .card .tag { position:absolute; right:12px; top:12px; font-size:11px; font-weight:700; padding:2px 8px; border-radius:999px; }
  .win { background:rgba(34,197,94,.16); color:#22c55e; }
  .controls { display:flex; flex-wrap:wrap; gap:10px 18px; align-items:center; background:var(--panel);
    border:1px solid var(--line); border-radius:12px; padding:12px 14px; }
  .seg { display:flex; gap:4px; flex-wrap:wrap; }
  .seg button, .btn { background:#1e293b; color:#e2e8f0; border:1px solid var(--line); border-radius:8px;
    padding:6px 12px; font-size:13px; cursor:pointer; }
  .seg button.active { background:#2563eb; border-color:#2563eb; font-weight:600; }
  .btn:hover, .seg button:hover { border-color:#64748b; }
  input[type=range]{ accent-color:#38bdf8; }
  label.tog { font-size:13px; display:inline-flex; align-items:center; gap:6px; cursor:pointer; }
  .scenes { display:grid; grid-template-columns:repeat(3,1fr); gap:14px; margin-top:14px; }
  .scene { background:var(--panel); border:1px solid var(--line); border-radius:14px; padding:10px; }
  .scene h3 { margin:2px 0 8px; font-size:14px; display:flex; align-items:center; gap:8px; }
  .dot { width:10px; height:10px; border-radius:50%; display:inline-block; }
  .scene canvas { width:100%; height:280px; display:block; border-radius:8px; background:#070b16; }
  .readout { display:flex; justify-content:space-between; font-size:13px; margin-top:8px; }
  .readout b { font-size:18px; }
  .bars { display:flex; flex-direction:column; gap:10px; }
  .bar { display:grid; grid-template-columns:120px 1fr 120px; align-items:center; gap:10px; font-size:13px; }
  .bar .track { background:#0f172a; border:1px solid var(--line); border-radius:6px; height:22px; overflow:hidden; }
  .bar .fill { height:100%; border-radius:6px; transition:width .6s ease; }
  pre { margin:0; background:#0d1526; border:1px solid var(--line); border-radius:10px; padding:14px; overflow:auto; max-height:420px; }
  code { font:13px/1.5 "SF Mono",Consolas,Menlo,monospace; }
  .drop { border:1.5px dashed var(--line); border-radius:12px; padding:14px; text-align:center; color:#94a3b8; font-size:13px; margin-top:16px; }
  .drop.hover { border-color:#38bdf8; color:#e2e8f0; background:rgba(56,189,248,.06); }
  .spark { width:100%; max-width:520px; }
  @media (max-width:900px){ .cards,.scenes{ grid-template-columns:1fr; } }
</style></head>
<body><div class="wrap">
  <h1>🚚 CVRP — <span style="color:var(--naive)">Naive</span> vs
      <span style="color:var(--ortools)">OR-Tools</span> vs
      <span style="color:var(--ae)">AlphaEvolve</span></h1>
  <div id="metachips" class="muted"></div>

  <div id="cards" class="cards"></div>

  <h2>Animated routes — watch them build (drag a map to rotate in 3D)</h2>
  <div class="controls">
    <div class="seg" id="instSel"></div>
    <span style="flex:1"></span>
    <button class="btn" id="play">▶ Play</button>
    <label class="tog">speed <input type="range" id="speed" min="0.25" max="3" step="0.25" value="1"></label>
    <span id="methTogs"></span>
  </div>
  <div class="scenes" id="scenes"></div>

  <h2>Total distance across all instances (shorter = better)</h2>
  <div class="bars" id="bars"></div>

  <h2>AlphaEvolve score progression</h2>
  <div id="spark"></div>

  <h2>The heuristic AlphaEvolve evolved</h2>
  <pre><code class="language-python" id="code"></code></pre>

  <div class="drop" id="drop">⤓ Drop a <b>viz_data.json</b> here (or click) to load a different run</div>
  <input type="file" id="file" accept="application/json" style="display:none">
  <p class="muted" style="margin-top:24px;font-size:12px">Self-contained page · data inlined at build time · three.js + highlight.js via CDN.</p>
</div>

<script type="module">
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';

let DATA = __DATA__;
const COLORS = { naive:'#f87171', ortools:'#38bdf8', alphaevolve:'#22c55e' };
const LABELS = { naive:'Naive seed', ortools:'OR-Tools', alphaevolve:'AlphaEvolve' };
const ROUTE_PALETTE = [0x38bdf8,0xf472b6,0x22c55e,0xf59e0b,0xa78bfa,0xf87171,0x2dd4bf,0xfacc15];
const SUB = 14;                 // subdivisions per edge (smooth reveal)
const DURATION = 3.2;           // seconds for a full draw
const state = { inst:0, playing:false, p:0, speed:1, show:{naive:true,ortools:true,alphaevolve:true} };
const scenes = {};

// ---------- three.js scene per method ----------
class RouteScene {
  constructor(canvas, key){
    this.key = key;
    this.renderer = new THREE.WebGLRenderer({canvas, antialias:true, alpha:true});
    this.scene = new THREE.Scene();
    const cm = DATA.coordMax, d = cm*1.7;
    this.camera = new THREE.PerspectiveCamera(45, 1, 1, 4000);
    this.camera.position.set(0, -d*0.15, d);
    this.camera.up.set(0,1,0);
    this.controls = new OrbitControls(this.camera, canvas);
    this.controls.enablePan = false; this.controls.enableDamping = true;
    this.scene.add(new THREE.AmbientLight(0xffffff, .9));
    const pl = new THREE.PointLight(0xffffff, .6); pl.position.set(0,0,cm); this.scene.add(pl);
    const grid = new THREE.GridHelper(cm, 10, 0x1e293b, 0x152036);
    grid.rotation.x = Math.PI/2; this.scene.add(grid);
    this.group = new THREE.Group(); this.scene.add(this.group);
    this.routes = [];
  }
  clear(){ this.group.clear(); this.routes = []; }
  setInstance(inst){
    this.clear();
    const cm = DATA.coordMax, off = cm/2;
    const P = (i)=> new THREE.Vector3(inst.coords[i][0]-off, inst.coords[i][1]-off, 0);
    // nodes
    inst.coords.forEach((c,i)=>{
      if(i===0){
        const m = new THREE.Mesh(new THREE.OctahedronGeometry(2.6),
          new THREE.MeshStandardMaterial({color:0xffd166, emissive:0x7a5b00, emissiveIntensity:.5}));
        m.position.copy(P(0)); this.group.add(m);
      } else {
        const r = 1.1 + inst.demands[i]*0.10;
        const m = new THREE.Mesh(new THREE.SphereGeometry(r,16,16),
          new THREE.MeshStandardMaterial({color:0x94a3b8}));
        m.position.copy(P(i)); this.group.add(m);
      }
    });
    // routes (dense polylines + moving vehicle markers)
    const res = inst.methods[this.key];
    (res.routes||[]).forEach((r, ri)=>{
      if(!r.length) return;
      const col = ROUTE_PALETTE[ri % ROUTE_PALETTE.length];
      const tour = [0, ...r, 0];
      const pts = [], cum = [0];
      for(let k=0;k<tour.length-1;k++){
        const a=P(tour[k]), b=P(tour[k+1]);
        for(let s=0;s<SUB;s++){ pts.push(a.clone().lerp(b, s/SUB)); }
      }
      pts.push(P(0));
      for(let k=1;k<pts.length;k++) cum.push(cum[k-1] + pts[k].distanceTo(pts[k-1]));
      const geo = new THREE.BufferGeometry().setFromPoints(pts);
      const line = new THREE.Line(geo, new THREE.LineBasicMaterial({color:col}));
      line.geometry.setDrawRange(0,1); this.group.add(line);
      const veh = new THREE.Mesh(new THREE.SphereGeometry(1.8,12,12),
        new THREE.MeshStandardMaterial({color:col, emissive:col, emissiveIntensity:.6}));
      this.group.add(veh);
      this.routes.push({pts, cum, line, veh, len:cum[cum.length-1]});
    });
  }
  update(p){
    let revealed = 0;
    for(const r of this.routes){
      const n = r.pts.length;
      const count = Math.max(1, Math.floor(p*(n-1))+1);
      r.line.geometry.setDrawRange(0, count);
      const idx = Math.min(count-1, n-1);
      r.veh.position.copy(r.pts[idx]);
      revealed += r.cum[idx];
    }
    this.controls.update();
    this.renderer.render(this.scene, this.camera);
    return revealed;
  }
  resize(){
    const c = this.renderer.domElement, w = c.clientWidth, h = c.clientHeight;
    if(c.width!==w || c.height!==h){ this.renderer.setSize(w,h,false);
      this.camera.aspect = w/h; this.camera.updateProjectionMatrix(); }
  }
}

// ---------- build UI from DATA ----------
function fmt(n){ return n==null? '—' : (Math.round(n*10)/10).toLocaleString(); }

function renderMeta(){
  const m = DATA.meta;
  document.getElementById('metachips').innerHTML =
    `<span class="chip">model: ${m.model}</span>`+
    `<span class="chip">${DATA.instances.length} instances</span>`+
    (m.candidates?`<span class="chip">${m.candidates} candidates evolved</span>`:'')+
    (m.outputTokens?`<span class="chip">${(+m.outputTokens).toLocaleString()} output tokens</span>`:'');
}

function renderCards(){
  const s = DATA.summary, best = Math.min(s.naive.total, s.ortools.total, s.alphaevolve.total);
  document.getElementById('cards').innerHTML = ['naive','ortools','alphaevolve'].map(k=>{
    const d = s[k], gap = k==='ortools'? null : (k==='naive'? s.gap_naive_pct : s.gap_ae_pct);
    const win = d.total===best;
    return `<div class="card" style="--c:${COLORS[k]}">
      ${win?'<span class="tag win">shortest</span>':''}
      <div class="name" style="color:${COLORS[k]}">${LABELS[k]}</div>
      <div class="dist">${fmt(d.total)}</div>
      <div class="sub">total distance · ${d.time_ms<10?d.time_ms.toFixed(2):Math.round(d.time_ms)} ms total`+
      (gap==null?' · baseline':` · ${gap>0?'+':''}${gap}% vs OR-Tools`)+`</div></div>`;
  }).join('');
}

function renderControls(){
  document.getElementById('instSel').innerHTML = DATA.instances.map((x,i)=>
    `<button data-i="${i}" class="${i===state.inst?'active':''}">${x.name} (N=${x.N})</button>`).join('');
  document.getElementById('instSel').onclick = (e)=>{
    const b = e.target.closest('button'); if(!b) return;
    state.inst = +b.dataset.i; state.p = 0; state.playing = true;
    document.querySelectorAll('#instSel button').forEach(x=>x.classList.toggle('active', x===b));
    loadInstance(); document.getElementById('play').textContent='⏸ Pause';
  };
  document.getElementById('methTogs').innerHTML = ['naive','ortools','alphaevolve'].map(k=>
    `<label class="tog"><input type="checkbox" data-k="${k}" checked>
      <span class="dot" style="background:${COLORS[k]}"></span>${LABELS[k]}</label>`).join(' ');
  document.getElementById('methTogs').onchange = (e)=>{
    state.show[e.target.dataset.k] = e.target.checked; layoutScenes();
  };
  document.getElementById('play').onclick = ()=>{
    if(state.p>=1) state.p=0;
    state.playing = !state.playing;
    document.getElementById('play').textContent = state.playing?'⏸ Pause':'▶ Play';
  };
  document.getElementById('speed').oninput = (e)=> state.speed = +e.target.value;
}

function layoutScenes(){
  const host = document.getElementById('scenes'); host.innerHTML='';
  const shown = ['naive','ortools','alphaevolve'].filter(k=>state.show[k]);
  host.style.gridTemplateColumns = `repeat(${Math.max(1,shown.length)},1fr)`;
  for(const k of shown){
    const div = document.createElement('div'); div.className='scene';
    div.innerHTML = `<h3><span class="dot" style="background:${COLORS[k]}"></span>${LABELS[k]}</h3>
      <canvas id="cv-${k}"></canvas>
      <div class="readout"><span class="muted">distance</span>
        <b id="ro-${k}" style="color:${COLORS[k]}">0</b></div>`;
    host.appendChild(div);
    scenes[k] = new RouteScene(div.querySelector('canvas'), k);
  }
  loadInstance();
}

function loadInstance(){
  const inst = DATA.instances[state.inst];
  for(const k in scenes){ scenes[k].resize(); scenes[k].setInstance(inst); }
}

function renderBars(){
  const s = DATA.summary, max = Math.max(s.naive.total, s.ortools.total, s.alphaevolve.total);
  document.getElementById('bars').innerHTML = ['naive','ortools','alphaevolve'].map(k=>{
    const d = s[k];
    return `<div class="bar"><span style="color:${COLORS[k]}">${LABELS[k]}</span>
      <div class="track"><div class="fill" style="width:${d.total/max*100}%;background:${COLORS[k]}"></div></div>
      <span style="text-align:right">${fmt(d.total)}</span></div>`;
  }).join('');
}

function renderSpark(){
  const ev = DATA.evolution, pts = [{n:'seed',v:ev.seedScore||0}]
    .concat((ev.steps||[]).map(s=>({n:'#'+s.n, v:s.score})));
  const W=520,H=120,pad=26, n=Math.max(1,pts.length);
  const bw=(W-2*pad)/n*0.62;
  const bars = pts.map((p,i)=>{
    const x=pad+(W-2*pad)*(i+0.5)/n - bw/2, h=(H-2*pad)*Math.max(0,Math.min(1,p.v)), y=H-pad-h;
    const c = i===0? '#64748b' : (p.v>=(ev.bestScore||1)-1e-9?'#22c55e':'#38bdf8');
    return `<rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${bw.toFixed(1)}" height="${h.toFixed(1)}" rx="3" fill="${c}"><title>${p.n}: ${p.v}</title></rect>`+
      `<text x="${(x+bw/2).toFixed(1)}" y="${H-pad+13}" text-anchor="middle" font-size="10" fill="#94a3b8">${p.n}</text>`;
  }).join('');
  document.getElementById('spark').innerHTML =
    `<svg class="spark" viewBox="0 0 ${W} ${H}"><line x1="${pad}" y1="${H-pad}" x2="${W-pad}" y2="${H-pad}" stroke="#334155"/>${bars}</svg>
     <div class="muted" style="font-size:12px">grey = seed · green = best. Metric saturated at 1.0 (all evolved beat nearest-neighbour).</div>`;
}

function renderCode(){
  const el = document.getElementById('code');
  el.textContent = (DATA.evolution.bestBlock || '(no evolved code found)');
  if(window.hljs) hljs.highlightElement(el);
}

// ---------- animation loop ----------
let last = performance.now();
function tick(now){
  const dt = (now-last)/1000; last = now;
  if(state.playing){ state.p = Math.min(1, state.p + dt*state.speed/DURATION);
    if(state.p>=1){ state.playing=false; document.getElementById('play').textContent='▶ Replay'; } }
  for(const k in scenes){
    scenes[k].resize();
    const dist = scenes[k].update(state.p);
    const ro = document.getElementById('ro-'+k);
    if(ro) ro.textContent = Math.round(dist).toLocaleString();
  }
  requestAnimationFrame(tick);
}

function renderAll(){
  renderMeta(); renderCards(); renderControls(); layoutScenes(); renderBars(); renderSpark(); renderCode();
  state.p = 0; state.playing = true; document.getElementById('play').textContent='⏸ Pause';
}

// ---------- drag & drop a different run ----------
const drop = document.getElementById('drop'), fileIn = document.getElementById('file');
drop.onclick = ()=> fileIn.click();
fileIn.onchange = (e)=> e.target.files[0] && readFile(e.target.files[0]);
['dragover','dragenter'].forEach(ev=>drop.addEventListener(ev,e=>{e.preventDefault();drop.classList.add('hover');}));
['dragleave','drop'].forEach(ev=>drop.addEventListener(ev,e=>{e.preventDefault();drop.classList.remove('hover');}));
drop.addEventListener('drop', e=>{ const f=e.dataTransfer.files[0]; if(f) readFile(f); });
function readFile(f){ const r=new FileReader(); r.onload=()=>{ try{ DATA=JSON.parse(r.result);
  state.inst=0; renderAll(); }catch(err){ alert('Invalid viz_data.json: '+err); } }; r.readAsText(f); }

renderAll();
requestAnimationFrame(tick);
</script>
</body></html>
"""
