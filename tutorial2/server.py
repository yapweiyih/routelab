"""Local server for the RouteLab UI.

Serves app.html — the combined RouteLab UI (📊 Dashboard + 🇮🇩 Live Map + 🏬 Warehouse
tabs) — with the Google Maps key and dashboard data injected, plus APIs that run all
four CVRP methods on user-built problems:

  naive       the frozen seed heuristic (first-fit by index)
  ortools     Google OR-Tools, the classic solver — re-solves every instance
  alphaevolve the heuristic evolved by Google's hosted AlphaEvolve  (run_cloud.py)
  openevolve  the heuristic evolved by open-source OpenEvolve      (run_openevolve.py)

Either evolved method falls back to the seed until its runner has been executed.

  POST /solve               — Live Map: user-dropped Jakarta locations.
  POST /warehouse/generate  — Warehouse: a random floor plan + a random pick list.
  POST /warehouse/solve     — Warehouse: order-picking tour, measured on true walking
                              distances down the aisles (warehouse.walk_matrix).

Routing modes for /solve (per request):
  - "driving"  : uses the Google **Routes API** — real road distances (Compute Route
                 Matrix, fed to OR-Tools) and real road polylines (computeRoutes).
  - "straight" : great-circle / planar distances and straight lines (no extra API).
Driving mode falls back to straight-line (with a warning) if the Routes API errors.

Why a server? OR-Tools + the Routes API key run in Python, not the browser. (The
Warehouse tab needs no key at all — it is fully offline.)

Run:  uv run python server.py     then open http://127.0.0.1:8000
"""

import copy
import json
import math
import os
import random
import time
import urllib.request
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import cvrp
import baseline_ortools
import initial_program
import vizdata
import warehouse
from winner import load_engine

HERE = os.path.dirname(__file__)
# Cloud Run injects PORT and requires binding 0.0.0.0; locally we default to a private
# bind on 8000 so `uv run python server.py` never exposes the box to the network.
PORT = int(os.environ.get("PORT", 8000))
HOST = os.environ.get("HOST", "127.0.0.1")
MAX_POINTS = 40
DRIVE_MAX_POINTS = 25  # Routes API matrix limit is 625 elements (25x25)
ORTOOLS_TIME_S = 3
WH_MAX_ITEMS = 40

LAT0, LNG0 = -6.1754, 106.8272  # Monas, Jakarta
KX = 111.320 * math.cos(math.radians(LAT0))
KY = 110.574

MATRIX_URL = "https://routes.googleapis.com/distanceMatrix/v2:computeRouteMatrix"
ROUTES_URL = "https://routes.googleapis.com/directions/v2:computeRoutes"


def load_env():
    """Real environment first, then ../.env as a fallback.

    Locally the .env file supplies everything. On Cloud Run there is no .env — the
    values arrive as environment variables / secrets — so a missing file is fine.
    """
    env = dict(os.environ)
    path = os.path.join(HERE, "..", ".env")
    if os.path.exists(path):
        with open(path) as f:
            for line in f:
                if "=" in line and not line.strip().startswith("#"):
                    k, v = line.strip().split("=", 1)
                    env.setdefault(k, v)  # a real env var always wins
    return env


ENV = load_env()
# The browser key is embedded in the served HTML, so it should be locked to your
# origin by HTTP referrer. A referrer-restricted key CANNOT be used for the
# server-side Routes API calls (no Referer header is sent), hence the optional split.
# Falls back to one key for both, which is what the local setup uses.
GMAPS_KEY = ENV.get("GOOGLE_MAP_API", "")
ROUTES_KEY = ENV.get("GOOGLE_ROUTES_API_KEY") or GMAPS_KEY
AE_SOLVE, AE_LABEL, AE_META = load_engine("alphaevolve")
OE_SOLVE, OE_LABEL, OE_META = load_engine("openevolve")

_VIZ = None  # cached dashboard data (built once from the current winner + instances)


def viz():
    global _VIZ
    if _VIZ is None:
        _VIZ = vizdata.build_data()
    return _VIZ


def project(lat, lng):
    return ((lng - LNG0) * KX, (lat - LAT0) * KY)


def build_instance(payload):
    depot = payload["depot"]
    points = payload["points"]
    latlngs = [(depot["lat"], depot["lng"])]
    coords = [project(*latlngs[0])]
    demands = [0]
    for p in points:
        latlngs.append((p["lat"], p["lng"]))
        coords.append(project(p["lat"], p["lng"]))
        demands.append(int(p.get("demand", 1)))
    inst = {
        "name": "jakarta",
        "coords": coords,
        "demands": demands,
        "num_vehicles": int(payload.get("num_vehicles", 4)),
        "capacity": int(payload.get("capacity", 10)),
    }
    return inst, latlngs


# ---------------- Google Routes API ----------------
def _routes_post(url, body, field_mask):
    data = json.dumps(body).encode()
    req = urllib.request.Request(
        url,
        data=data,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "X-Goog-Api-Key": ROUTES_KEY,
            "X-Goog-FieldMask": field_mask,
        },
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())


def _wp(lat, lng):
    return {"waypoint": {"location": {"latLng": {"latitude": lat, "longitude": lng}}}}


def driving_matrix(latlngs):
    """Full NxN driving distance (metres) + duration (seconds) matrices."""
    n = len(latlngs)
    pts = [_wp(a, b) for a, b in latlngs]
    resp = _routes_post(
        MATRIX_URL,
        {
            "origins": pts,
            "destinations": pts,
            "travelMode": "DRIVE",
            "routingPreference": "TRAFFIC_UNAWARE",
        },
        "originIndex,destinationIndex,distanceMeters,duration,condition",
    )
    BIG = 10**9
    D = [[BIG] * n for _ in range(n)]
    T = [[BIG] * n for _ in range(n)]
    for el in resp:
        i, j = el["originIndex"], el["destinationIndex"]
        if el.get("condition") == "ROUTE_EXISTS" and "distanceMeters" in el:
            D[i][j] = el["distanceMeters"]
            T[i][j] = float(str(el.get("duration", "0s")).rstrip("s") or 0)
        if i == j:
            D[i][j] = 0
            T[i][j] = 0
    return D, T


def decode_polyline(enc):
    """Decode a Google encoded polyline into [[lat, lng], ...]."""
    pts, idx, lat, lng = [], 0, 0, 0
    while idx < len(enc):
        for is_lng in (0, 1):
            shift, result = 0, 0
            while True:
                b = ord(enc[idx]) - 63
                idx += 1
                result |= (b & 0x1F) << shift
                shift += 5
                if b < 0x20:
                    break
            d = ~(result >> 1) if (result & 1) else (result >> 1)
            if is_lng:
                lng += d
            else:
                lat += d
        pts.append([lat / 1e5, lng / 1e5])
    return pts


def road_polyline(ordered_latlngs):
    """Real road path (list of [lat,lng]) for a depot->stops->depot ordering."""
    body = {
        "origin": {
            "location": {
                "latLng": {
                    "latitude": ordered_latlngs[0][0],
                    "longitude": ordered_latlngs[0][1],
                }
            }
        },
        "destination": {
            "location": {
                "latLng": {
                    "latitude": ordered_latlngs[-1][0],
                    "longitude": ordered_latlngs[-1][1],
                }
            }
        },
        "intermediates": [
            {"location": {"latLng": {"latitude": a, "longitude": b}}}
            for a, b in ordered_latlngs[1:-1]
        ],
        "travelMode": "DRIVE",
        "polylineEncoding": "ENCODED_POLYLINE",
    }
    resp = _routes_post(ROUTES_URL, body, "routes.polyline.encodedPolyline")
    return decode_polyline(resp["routes"][0]["polyline"]["encodedPolyline"])


# ---------------- solving ----------------
# The pure-Python heuristics, in display order. OR-Tools is handled separately because
# it is a solver (it gets the cost matrix and a time limit, not just the instance).
HEURISTICS = {
    "naive": initial_program.solve,
    "alphaevolve": AE_SOLVE,
    "openevolve": OE_SOLVE,
}


def _plan(solve, inst):
    t0 = time.perf_counter()
    try:
        routes = solve(copy.deepcopy(inst))
        rt = (time.perf_counter() - t0) * 1000
        ok, reason = cvrp.feasible(routes, inst)
    except Exception as e:
        routes, rt, ok, reason = [], (time.perf_counter() - t0) * 1000, False, str(e)
    return routes, rt, ok, reason


def _matrix_len(routes, M):
    tot = 0
    for r in routes:
        if not r:
            continue
        tot += (
            M[0][r[0]] + sum(M[r[i]][r[i + 1]] for i in range(len(r) - 1)) + M[r[-1]][0]
        )
    return tot


def solve_all(inst, latlngs, mode):
    warning = None
    D = T = None
    if mode == "driving":
        if len(latlngs) > DRIVE_MAX_POINTS:
            warning = f"driving mode supports ≤{DRIVE_MAX_POINTS-1} stops; showing straight-line."
            mode = "straight"
        else:
            try:
                D, T = driving_matrix(latlngs)
            except Exception as e:
                warning = f"Routes API error ({e}); showing straight-line."
                mode = "straight"

    path_cache = {}

    def path_for(route):
        key = tuple(route)
        if key in path_cache:
            return path_cache[key]
        ordered = [latlngs[0]] + [latlngs[i] for i in route] + [latlngs[0]]
        if D is not None:
            try:
                p = road_polyline(ordered)
            except Exception:
                p = [[a, b] for a, b in ordered]  # fall back to straight for this route
        else:
            p = [[a, b] for a, b in ordered]
        path_cache[key] = p
        return p

    def assemble(routes, rt, ok, reason):
        paths = [path_for(r) for r in routes if r] if ok else []
        if D is not None and ok:
            dist_km = round(_matrix_len(routes, D) / 1000, 2)
            dur_min = round(_matrix_len(routes, T) / 60, 1)
        else:
            dist_km = (
                round(cvrp.total_distance(routes, inst["coords"]), 2) if ok else None
            )
            dur_min = None
        # per-vehicle detail (aligned with `paths`, i.e. non-empty routes in order)
        info = []
        if ok:
            for r in routes:
                if not r:
                    continue
                load = sum(inst["demands"][c] for c in r)
                if D is not None:
                    rkm = round(_matrix_len([r], D) / 1000, 2)
                else:
                    rkm = round(cvrp.total_distance([r], inst["coords"]), 2)
                info.append({"load": load, "stops": len(r), "distance_km": rkm})
        return {
            "routes": routes,
            "distance_km": dist_km,
            "duration_min": dur_min,
            "runtime_ms": round(rt, 2),
            "feasible": ok,
            "reason": reason,
            "vehicles": len([r for r in routes if r]),
            "paths": paths,
            "routes_info": info,
        }

    out = {}
    for key, solve in HEURISTICS.items():
        out[key] = assemble(*_plan(solve, inst))

    t0 = time.perf_counter()
    ort = baseline_ortools.solve_instance(inst, time_limit_s=ORTOOLS_TIME_S, dmatrix=D)
    ort_rt = (time.perf_counter() - t0) * 1000
    out["ortools"] = assemble(
        ort["routes"],
        ort_rt,
        ort["feasible"],
        "ok" if ort["feasible"] else "no solution",
    )
    return out, (mode, warning)


# ---------------- warehouse (order picking) ----------------
def warehouse_instance(layout, items, capacity, max_trips):
    """Turn a pick list into a plain CVRP instance (station = depot, units = demand)."""
    sx, sy = layout["station"]
    return {
        "name": "warehouse",
        "coords": [(sx, sy)] + [(i["x"], i["y"]) for i in items],
        "demands": [0] + [int(i["units"]) for i in items],
        "num_vehicles": int(max_trips),
        "capacity": int(capacity),
    }


def solve_warehouse(layout, items, capacity, max_trips):
    """Run all three methods on the pick list, measured on true walking distances.

    Same pattern as the Live Map's "follow actual roads" mode: the heuristics plan on
    (x, y), OR-Tools is *given* the walking matrix, and every method is *scored* on it.
    """
    inst = warehouse_instance(layout, items, capacity, max_trips)
    coords = inst["coords"]
    D = warehouse.walk_matrix(layout, coords)  # true aisle-walking metres

    def assemble(routes, rt, ok, reason):
        paths, info = [], []
        dist_m = dur_min = None
        if ok:
            for r in routes:
                if not r:
                    continue
                paths.append(warehouse.route_polyline(layout, coords, r))
                info.append(
                    {
                        "load": sum(inst["demands"][c] for c in r),
                        "stops": len(r),
                        "distance_m": round(_matrix_len([r], D), 1),
                    }
                )
            # keep the total exactly equal to the sum of the per-trip numbers shown
            dist_m = round(sum(v["distance_m"] for v in info), 1)
            picks = sum(v["stops"] for v in info)
            walk_s = dist_m / warehouse.WALK_SPEED_MPS
            dur_min = round((walk_s + picks * warehouse.PICK_SECONDS) / 60, 1)
        return {
            "routes": routes,
            "distance_m": dist_m,
            "duration_min": dur_min,
            "runtime_ms": round(rt, 2),
            "feasible": ok,
            "reason": reason,
            "trips": len([r for r in routes if r]),
            "paths": paths,
            "routes_info": info,
        }

    out = {}
    for key, solve in HEURISTICS.items():
        out[key] = assemble(*_plan(solve, inst))

    t0 = time.perf_counter()
    ort = baseline_ortools.solve_instance(inst, time_limit_s=ORTOOLS_TIME_S, dmatrix=D)
    ort_rt = (time.perf_counter() - t0) * 1000
    out["ortools"] = assemble(
        ort["routes"],
        ort_rt,
        ort["feasible"],
        "ok" if ort["feasible"] else "no solution",
    )
    return out, inst


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json"):
        data = body.encode() if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path in ("/", "/app.html"):
            html = open(os.path.join(HERE, "app.html")).read()
            html = html.replace("__GMAPS_KEY__", GMAPS_KEY)
            html = html.replace("__DATA__", json.dumps(viz()).replace("</", "<\\/"))
            return self._send(200, html, "text/html; charset=utf-8")
        if self.path == "/health":
            return self._send(
                200,
                json.dumps(
                    {"ok": True, "alphaevolve": AE_LABEL, "openevolve": OE_LABEL}
                ),
            )
        return self._send(404, json.dumps({"error": "not found"}))

    def do_POST(self):
        routes = {
            "/solve": self.h_solve,
            "/warehouse/generate": self.h_wh_generate,
            "/warehouse/solve": self.h_wh_solve,
        }
        handler = routes.get(self.path)
        if handler is None:
            return self._send(404, json.dumps({"error": "not found"}))
        try:
            n = int(self.headers.get("Content-Length", 0))
            payload = json.loads(self.rfile.read(n) or b"{}")
            return handler(payload)
        except Exception as e:
            return self._send(500, json.dumps({"error": str(e)}))

    def _meta(self, inst, n):
        return {
            "model": AE_META.get("model", "gemini-3.5-flash"),
            "label": AE_LABEL,
            "engines": {
                "alphaevolve": {
                    "model": AE_META.get("model", "—"),
                    "label": AE_LABEL,
                    "usedSeed": AE_META.get("usedSeed", True),
                },
                "openevolve": {
                    "model": OE_META.get("model", "—"),
                    "label": OE_LABEL,
                    "usedSeed": OE_META.get("usedSeed", True),
                },
            },
            "N": n,
            "K": inst["num_vehicles"],
            "Q": inst["capacity"],
        }

    # ---- POST /solve : Live Map ----
    def h_solve(self, payload):
        if not payload.get("depot"):
            return self._send(400, json.dumps({"error": "drop a depot first"}))
        pts = payload.get("points", [])
        if len(pts) < 2:
            return self._send(400, json.dumps({"error": "drop at least 2 stops"}))
        if len(pts) > MAX_POINTS:
            return self._send(400, json.dumps({"error": f"max {MAX_POINTS} stops"}))
        mode = payload.get("mode", "driving")
        inst, latlngs = build_instance(payload)
        methods, (used_mode, warning) = solve_all(inst, latlngs, mode)
        return self._send(
            200,
            json.dumps(
                {
                    "methods": methods,
                    "mode": used_mode,
                    "warning": warning,
                    "meta": self._meta(inst, len(pts)),
                }
            ),
        )

    # ---- POST /warehouse/generate : a random floor plan + pick list ----
    def h_wh_generate(self, payload):
        n_items = int(payload.get("n_items") or 12)
        if n_items < 2:
            return self._send(400, json.dumps({"error": "need at least 2 items"}))
        if n_items > WH_MAX_ITEMS:
            return self._send(400, json.dumps({"error": f"max {WH_MAX_ITEMS} items"}))
        seed = payload.get("seed")
        seed = random.randrange(1, 10**6) if seed is None else int(seed)
        layout = warehouse.generate_layout(seed)
        items = warehouse.random_items(layout, n_items, seed)
        return self._send(
            200, json.dumps({"layout": layout, "items": items, "seed": seed})
        )

    # ---- POST /warehouse/solve : pick tour on true walking distances ----
    def h_wh_solve(self, payload):
        items = payload.get("items", [])
        capacity = int(payload.get("capacity") or 8)
        max_trips = int(payload.get("max_trips") or 5)
        if len(items) < 2:
            return self._send(400, json.dumps({"error": "need at least 2 items"}))
        if len(items) > WH_MAX_ITEMS:
            return self._send(400, json.dumps({"error": f"max {WH_MAX_ITEMS} items"}))
        if capacity < 1 or max_trips < 1:
            return self._send(
                400, json.dumps({"error": "capacity and max trips must be ≥ 1"})
            )
        big = max(int(i["units"]) for i in items)
        if big > capacity:
            return self._send(
                400,
                json.dumps(
                    {
                        "error": f"an item needs {big} units but the picker carries "
                        f"only {capacity} — raise capacity."
                    }
                ),
            )
        # rebuild the layout from the seed so the client's rendering matches exactly
        layout = warehouse.generate_layout(int(payload.get("seed", 0)))
        methods, inst = solve_warehouse(layout, items, capacity, max_trips)
        return self._send(
            200,
            json.dumps(
                {
                    "layout": layout,
                    "items": items,
                    "methods": methods,
                    "meta": self._meta(inst, len(items)),
                }
            ),
        )


def main():
    if not GMAPS_KEY:
        print("WARNING: GOOGLE_MAP_API not set — the Live Map tab won't load.")
    print(f"AlphaEvolve heuristic in use: {AE_LABEL}")
    print(f"OpenEvolve  heuristic in use: {OE_LABEL}")
    if OE_META.get("usedSeed"):
        print(
            "  (run `uv run python run_openevolve.py` to evolve one — see .env.example)"
        )
    print("Building dashboard comparison data (runs OR-Tools on all instances)…")
    viz()  # warm the cache so the first page load is instant
    print(
        f"Serving RouteLab on  http://{HOST}:{PORT}"
        "   (📊 Dashboard + 🇮🇩 Live Map + 🏬 Warehouse tabs)"
    )
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
