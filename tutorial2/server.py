"""Local server for the real-world Singapore map view.

Serves map.html (a Google Maps page where you drop a depot + delivery stops) and a
/solve API that runs all three CVRP methods (naive / OR-Tools / AlphaEvolve-evolved)
on the dropped locations and returns their routes.

Why a server? OR-Tools runs in Python, not the browser — so the map POSTs the dropped
points here, we solve, and send routes back for Google Maps to draw.

Run:  uv run python server.py     then open http://127.0.0.1:8000
"""
import copy
import json
import math
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import cvrp
import baseline_ortools
import initial_program
import compare

HERE = os.path.dirname(__file__)
PORT = 8000
MAX_POINTS = 40          # keep OR-Tools interactive
ORTOOLS_TIME_S = 3

# Singapore reference for the equirectangular lat/lng -> km projection.
LAT0, LNG0 = 1.3521, 103.8198
KX = 111.320 * math.cos(math.radians(LAT0))  # km per degree lng
KY = 110.574                                  # km per degree lat

# ---- load .env (for the Google Maps key) and the evolved winner ----
ENV = {}
with open(os.path.join(HERE, "..", ".env")) as f:
    for line in f:
        if "=" in line and not line.startswith("#"):
            k, v = line.strip().split("=", 1)
            ENV[k] = v
GMAPS_KEY = ENV.get("GOOGLE_MAP_API", "")
AE_SOLVE, AE_LABEL, AE_META = compare._load_winner()


def project(lat, lng):
    """lat/lng degrees -> local planar (x, y) in km around Singapore."""
    return ((lng - LNG0) * KX, (lat - LAT0) * KY)


def build_instance(payload):
    depot = payload["depot"]
    points = payload["points"]
    coords = [project(depot["lat"], depot["lng"])]
    demands = [0]
    for p in points:
        coords.append(project(p["lat"], p["lng"]))
        demands.append(int(p.get("demand", 1)))
    return {"name": "singapore", "coords": coords, "demands": demands,
            "num_vehicles": int(payload.get("num_vehicles", 4)),
            "capacity": int(payload.get("capacity", 10))}


def _run(solve, inst):
    t0 = time.perf_counter()
    try:
        routes = solve(copy.deepcopy(inst))
        rt = (time.perf_counter() - t0) * 1000
        ok, reason = cvrp.feasible(routes, inst)
        dist = cvrp.total_distance(routes, inst["coords"]) if ok else None
    except Exception as e:
        routes, rt, ok, reason, dist = [], (time.perf_counter() - t0) * 1000, False, str(e), None
    return {"routes": routes, "distance_km": round(dist, 2) if dist is not None else None,
            "runtime_ms": round(rt, 2), "feasible": ok, "reason": reason,
            "vehicles": len([r for r in routes if r])}


def solve_all(inst):
    out = {"naive": _run(initial_program.solve, inst),
           "alphaevolve": _run(AE_SOLVE, inst)}
    # OR-Tools via its own runner (returns routes/runtime), normalize to same shape
    t0 = time.perf_counter()
    r = baseline_ortools.solve_instance(inst, time_limit_s=ORTOOLS_TIME_S)
    out["ortools"] = {"routes": r["routes"],
                      "distance_km": round(r["distance"], 2) if r["distance"] else None,
                      "runtime_ms": round(r["runtime"] * 1000, 2), "feasible": r["feasible"],
                      "reason": "ok" if r["feasible"] else "no solution",
                      "vehicles": r["num_vehicles_used"]}
    return out


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):  # quieter console
        pass

    def _send(self, code, body, ctype="application/json"):
        data = body.encode() if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path in ("/", "/map.html"):
            html = open(os.path.join(HERE, "map.html")).read()
            html = html.replace("__GMAPS_KEY__", GMAPS_KEY)
            return self._send(200, html, "text/html; charset=utf-8")
        if self.path == "/health":
            return self._send(200, json.dumps({"ok": True, "winner": AE_LABEL}))
        return self._send(404, json.dumps({"error": "not found"}))

    def do_POST(self):
        if self.path != "/solve":
            return self._send(404, json.dumps({"error": "not found"}))
        try:
            n = int(self.headers.get("Content-Length", 0))
            payload = json.loads(self.rfile.read(n) or b"{}")
            if not payload.get("depot"):
                return self._send(400, json.dumps({"error": "drop a depot first"}))
            pts = payload.get("points", [])
            if len(pts) < 2:
                return self._send(400, json.dumps({"error": "drop at least 2 stops"}))
            if len(pts) > MAX_POINTS:
                return self._send(400, json.dumps({"error": f"max {MAX_POINTS} stops"}))
            inst = build_instance(payload)
            result = {"methods": solve_all(inst),
                      "meta": {"model": AE_META.get("model", "gemini-3.5-flash"),
                               "label": AE_LABEL, "N": len(pts),
                               "K": inst["num_vehicles"], "Q": inst["capacity"]}}
            return self._send(200, json.dumps(result))
        except Exception as e:
            return self._send(500, json.dumps({"error": str(e)}))


def main():
    if not GMAPS_KEY:
        print("WARNING: GOOGLE_MAP_API not set in .env — the map tiles won't load.")
    print(f"Evolved heuristic in use: {AE_LABEL}")
    print(f"Serving Singapore CVRP map at  http://127.0.0.1:{PORT}")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
