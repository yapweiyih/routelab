"""Warehouse floor plan + TRUE walking distances for the order-picking view.

This is the third RouteLab scenario: a human stock picker starts at a fixed picking
station, collects a random list of items stored in slots around the warehouse, can only
carry `capacity` units per trip, and must walk back to the station to drop off. That is
exactly CVRP with "vehicles" = trips and "customers" = item slots — so the same three
solvers (naive / OR-Tools / AlphaEvolve) can be pointed straight at it.

What makes this instance interesting is the distance metric. A picker cannot walk through
shelving: they walk down aisles and go AROUND the rack blocks, using the bottom or top
cross-aisle to change aisle. So the "distance" between two slots on opposite faces of the
same rack is not 2.5 m, it is a long trip to the end of the aisle and back. We therefore
compute real shortest walking distances with a BFS over a 0.5 m free-floor grid instead of
Euclidean lines — a bad pick order genuinely costs the picker minutes of backtracking.

Layout schema (a plain dict, JSON-serialisable, handed straight to the browser):
    {
      "seed":    int,
      "width":   60.0, "height": 40.0,      # metres; x in [0, width], y in [0, height]
      "cell":    0.5,                       # walk-grid resolution in metres
      "station": [x, y],                    # the picker's fixed start/drop-off point
      "racks":   [{"id": "A", "x":, "y":, "w":, "h":}, ...],       # blocked rectangles
      "slots":   [{"id": "A-04-L", "rack": "A", "x":, "y": , "side": "L"}, ...],
    }

Every slot (x, y) is a walkable point in the aisle in front of its rack face, and — like
the station — sits exactly on a grid-cell centre, so grid distances and drawn polylines
agree to the millimetre.
"""

import math
import random
import string
import zlib
from collections import deque

# Used by the server to turn metres into an estimated pick time. We deliberately do not
# compute durations here — this module only knows about geometry.
WALK_SPEED_MPS = 1.2
PICK_SECONDS = 10.0

# ---- floor geometry (metres) ----
CELL = 0.5  # walk-grid resolution
FLOOR_W = 60.0
FLOOR_H = 40.0
RACK_DEPTH = 1.5  # how "thick" a rack block is (x direction)
RACK_SPAN = 46.5  # total width the rack field occupies, whatever the rack count
AISLE_MIN = 3.0  # narrowest clear aisle between two rack blocks
BAY_H = 2.5  # one storage bay along the rack (y direction)
RACK_Y = 4.0  # bottom cross-aisle occupies y in [0, RACK_Y]
AISLE_OFFSET = 0.75  # a picker stands 1.5 cells clear of the rack face
STATION = (2.25, 2.25)  # bottom cross-aisle, near the left edge (a grid-cell centre)
BIG = 1e9  # "unreachable" distance, kept finite so solvers don't explode

# A slot always stores the same product, so name/SKU are derived from the slot id.
GOODS = [
    "Blue Widget",
    "Steel Bracket",
    "Packing Tape",
    "LED Bulb 9W",
    "Cable Tie 200mm",
    "Safety Gloves",
    "Cardboard Box M",
    "Bubble Wrap Roll",
    "Hex Bolt M8",
    "Paint Roller",
    "Ink Cartridge",
    "Desk Lamp",
    "Copier Paper A4",
    "Rubber Floor Mat",
    "USB Drive 64GB",
    "Coffee Filters",
]


# ---------------- layout ----------------
def generate_layout(seed: int) -> dict:
    """Deterministic warehouse floor plan for `seed`. Same seed => byte-identical layout.

    Parallel rack blocks make vertical picking aisles; a bottom and a top cross-aisle let
    the picker hop between aisles at either end. Rack count and rack length vary modestly
    with the seed so "Randomize" visibly redraws the plan without ever stranding a slot.
    """
    rng = random.Random(f"warehouse-{int(seed)}")
    n_racks = rng.choice([6, 7, 8, 9, 10])
    top_aisle = rng.choice([3.0, 3.5, 4.0, 5.0])  # depth of the top cross-aisle
    rack_h = FLOOR_H - RACK_Y - top_aisle
    n_bays = int(rack_h / BAY_H + 1e-9)

    # Fewer racks => wider aisles, so the rack field always covers the same footprint
    # (a warehouse doesn't leave half its floor empty). Snapped to the grid.
    gap = (RACK_SPAN - n_racks * RACK_DEPTH) / (n_racks - 1)
    aisle = max(AISLE_MIN, math.floor(gap / CELL) * CELL)
    pitch = RACK_DEPTH + aisle
    span = n_racks * RACK_DEPTH + (n_racks - 1) * aisle
    # Centre the rack field, snapped to the grid, but always leave the left strip (where
    # the station lives) clear.
    x0 = max(5.0, math.floor((FLOOR_W - span) / 2 / CELL) * CELL)

    racks, slots = [], []
    for i in range(n_racks):
        rid = string.ascii_uppercase[i]
        rx = x0 + i * pitch
        racks.append({"id": rid, "x": rx, "y": RACK_Y, "w": RACK_DEPTH, "h": rack_h})
        for b in range(n_bays):
            cy = RACK_Y + (b + 0.5) * BAY_H  # centre of bay b, on a cell centre
            faces = (("L", rx - AISLE_OFFSET), ("R", rx + RACK_DEPTH + AISLE_OFFSET))
            for side, sx in faces:
                slots.append(
                    {
                        "id": f"{rid}-{b + 1:02d}-{side}",
                        "rack": rid,
                        "x": round(sx, 3),
                        "y": round(cy, 3),
                        "side": side,
                    }
                )

    layout = {
        "seed": int(seed),
        "width": FLOOR_W,
        "height": FLOOR_H,
        "cell": CELL,
        "station": [STATION[0], STATION[1]],
        "racks": racks,
        "slots": slots,
    }

    # Sanity: the plan is useless if the picker can't physically stand somewhere.
    grid = _grid(layout)
    start = _cell_index(grid, layout["station"])
    assert start is not None, "station is inside a rack"
    dist, _ = _bfs(grid, start)
    for s in slots:
        idx = _cell_index(grid, (s["x"], s["y"]))
        assert idx is not None, f"slot {s['id']} is inside a rack"
        assert dist[idx] >= 0, f"slot {s['id']} is unreachable from the station"
    return layout


def random_items(layout: dict, n_items: int, seed: int) -> list:
    """`n_items` distinct picks (one per slot), deterministic in (layout seed, n, seed)."""
    slots = layout["slots"]
    if n_items > len(slots):
        raise ValueError(f"asked for {n_items} items but only {len(slots)} slots exist")
    rng = random.Random(f"items-{layout['seed']}-{n_items}-{int(seed)}")
    picked = rng.sample(slots, n_items)
    items = []
    for s in picked:
        h = zlib.crc32(s["id"].encode())  # stable across runs and interpreters
        items.append(
            {
                "slot": s["id"],
                "x": s["x"],
                "y": s["y"],
                "units": rng.randint(1, 3),  # the CVRP demand
                "sku": f"SKU-{1000 + h % 9000}",
                "name": GOODS[h % len(GOODS)],
            }
        )
    return items


# ---------------- walkable grid ----------------
_GRID_CACHE = {}  # layout signature -> grid, so one request rebuilds nothing
_CACHE_MAX = 16


def _signature(layout):
    return (
        layout["seed"],
        layout["width"],
        layout["height"],
        layout["cell"],
        tuple((r["x"], r["y"], r["w"], r["h"]) for r in layout["racks"]),
    )


def _grid(layout):
    """Walkable grid for `layout`, built once and cached."""
    key = _signature(layout)
    g = _GRID_CACHE.get(key)
    if g is None:
        g = _build_grid(layout)
        if len(_GRID_CACHE) >= _CACHE_MAX:
            _GRID_CACHE.pop(next(iter(_GRID_CACHE)))
        _GRID_CACHE[key] = g
    return g


def _build_grid(layout):
    cell = layout["cell"]
    nc = int(round(layout["width"] / cell))
    nr = int(round(layout["height"] / cell))
    free = bytearray([1]) * (nc * nr)
    for r in layout["racks"]:
        c0 = max(0, int(math.floor(r["x"] / cell + 1e-9)))
        c1 = min(nc - 1, int(math.ceil((r["x"] + r["w"]) / cell - 1e-9)) - 1)
        r0 = max(0, int(math.floor(r["y"] / cell + 1e-9)))
        r1 = min(nr - 1, int(math.ceil((r["y"] + r["h"]) / cell - 1e-9)) - 1)
        for row in range(r0, r1 + 1):
            base = row * nc
            for col in range(c0, c1 + 1):
                free[base + col] = 0
    # 4-connectivity baked in once: BFS then walks plain lists, which keeps a 45x45
    # matrix (45 sweeps of a 120x80 grid) well inside a few hundred milliseconds.
    nbrs = [()] * (nc * nr)
    for row in range(nr):
        for col in range(nc):
            i = row * nc + col
            if not free[i]:
                continue
            adj = []
            if row and free[i - nc]:
                adj.append(i - nc)
            if row < nr - 1 and free[i + nc]:
                adj.append(i + nc)
            if col and free[i - 1]:
                adj.append(i - 1)
            if col < nc - 1 and free[i + 1]:
                adj.append(i + 1)
            nbrs[i] = tuple(adj)
    return {"free": free, "nbrs": nbrs, "nc": nc, "nr": nr, "cell": cell, "bfs": {}}


def _centre(grid, idx):
    cell, nc = grid["cell"], grid["nc"]
    return ((idx % nc + 0.5) * cell, (idx // nc + 0.5) * cell)


def _cell_index(grid, p):
    """Flat index of the free cell containing `p`, or None if `p` is inside a rack."""
    nc, nr, cell = grid["nc"], grid["nr"], grid["cell"]
    c = min(nc - 1, max(0, int(p[0] / cell)))
    r = min(nr - 1, max(0, int(p[1] / cell)))
    idx = r * nc + c
    return idx if grid["free"][idx] else None


def _snap(grid, p):
    """Nearest free cell to `p` as (index, offset_metres). Offsets are 0 for slot points."""
    nc, nr = grid["nc"], grid["nr"]
    cell = grid["cell"]
    c0 = min(nc - 1, max(0, int(p[0] / cell)))
    r0 = min(nr - 1, max(0, int(p[1] / cell)))
    best = None
    for rad in range(0, max(nc, nr)):
        for r in range(r0 - rad, r0 + rad + 1):
            if not 0 <= r < nr:
                continue
            for c in range(c0 - rad, c0 + rad + 1):
                # only the ring boundary is new on each radius
                if rad and abs(r - r0) != rad and abs(c - c0) != rad:
                    continue
                if not 0 <= c < nc:
                    continue
                idx = r * nc + c
                if not grid["free"][idx]:
                    continue
                cx, cy = _centre(grid, idx)
                d = math.hypot(cx - p[0], cy - p[1])
                if best is None or d < best[1]:
                    best = (idx, d)
        if best is not None:
            return best
    return (0, math.hypot(p[0], p[1]))  # no free floor at all (cannot happen)


def _bfs(grid, start):
    """4-connected BFS from `start`. Returns (dist_in_steps, prev), -1 where unreachable."""
    hit = grid["bfs"].get(start)
    if hit is not None:
        return hit
    nbrs = grid["nbrs"]
    n = grid["nc"] * grid["nr"]
    dist = [-1] * n
    prev = [-1] * n
    dist[start] = 0
    q = deque([start])
    pop, push = q.popleft, q.append
    while q:
        cur = pop()
        d = dist[cur] + 1
        for nxt in nbrs[cur]:
            if dist[nxt] < 0:
                dist[nxt] = d
                prev[nxt] = cur
                push(nxt)
    if len(grid["bfs"]) > 64:  # each entry is two 9600-int lists; don't hoard them
        grid["bfs"].clear()
    grid["bfs"][start] = (dist, prev)
    return dist, prev


# ---------------- distances and paths ----------------
def walk_matrix(layout: dict, points: list) -> list:
    """Full NxN matrix of true shortest WALKING distances in metres.

    `points` is [(x, y), ...] with index 0 conventionally the station. Travel is
    rectilinear on the free-floor grid, so racks are routed around, never through.
    """
    grid = _grid(layout)
    cell = grid["cell"]
    snapped = [_snap(grid, (p[0], p[1])) for p in points]
    n = len(points)
    M = [[0.0] * n for _ in range(n)]
    for i, (idx_i, off_i) in enumerate(snapped):
        dist, _ = _bfs(grid, idx_i)
        for j, (idx_j, off_j) in enumerate(snapped):
            if i == j:
                continue
            steps = dist[idx_j]
            # off_i/off_j are the (usually zero) walk from the real point to its cell
            # centre; including them keeps walk_path's length identical to this entry.
            M[i][j] = BIG if steps < 0 else steps * cell + off_i + off_j
    return M


def walk_path(layout: dict, a, b) -> list:
    """Shortest walking path a -> b as a simplified polyline [[x, y], ...] in metres.

    Consecutive collinear grid steps are collapsed so the browser only draws corners; the
    collapse is length-preserving, so the polyline measures exactly walk_matrix[a][b].
    """
    grid = _grid(layout)
    ia = _snap(grid, (a[0], a[1]))[0]
    ib = _snap(grid, (b[0], b[1]))[0]
    dist, prev = _bfs(grid, ia)
    if dist[ib] < 0:
        return [[float(a[0]), float(a[1])], [float(b[0]), float(b[1])]]
    chain = []
    cur = ib
    while cur != -1:
        chain.append(list(_centre(grid, cur)))
        if cur == ia:
            break
        cur = prev[cur]
    chain.reverse()
    # The polyline starts/ends at the caller's exact points; the (usually zero) hop onto
    # the grid is the same term walk_matrix adds, so the two agree exactly.
    poly = [[float(a[0]), float(a[1])]] + chain + [[float(b[0]), float(b[1])]]
    return _simplify(poly)


def route_polyline(layout: dict, points: list, route: list) -> list:
    """Walking polyline station -> route[0] -> ... -> route[-1] -> station."""
    station = [float(points[0][0]), float(points[0][1])]
    if not route:
        return [station]
    order = [0] + list(route) + [0]
    poly = []
    for k in range(len(order) - 1):
        leg = walk_path(layout, points[order[k]], points[order[k + 1]])
        if poly:
            leg = leg[1:]  # drop the junction vertex shared with the previous leg
        poly.extend(leg)
    return _simplify(poly)


def _simplify(poly):
    """Drop duplicate vertices and any vertex that merely sits on a straight run."""
    out = []
    for p in poly:
        if out and abs(p[0] - out[-1][0]) < 1e-9 and abs(p[1] - out[-1][1]) < 1e-9:
            continue
        out.append([float(p[0]), float(p[1])])
    if len(out) < 3:
        return out
    res = [out[0]]
    for i in range(1, len(out) - 1):
        p, m, q = res[-1], out[i], out[i + 1]
        v1 = (m[0] - p[0], m[1] - p[1])
        v2 = (q[0] - m[0], q[1] - m[1])
        cross = v1[0] * v2[1] - v1[1] * v2[0]
        dot = v1[0] * v2[0] + v1[1] * v2[1]
        if abs(cross) < 1e-9 and dot > 0:
            continue  # m lies strictly between p and q: removing it preserves length
        res.append(m)
    res.append(out[-1])
    return res


def polyline_length(poly):
    """Total metres of a [[x, y], ...] polyline (handy for tests and the server)."""
    return sum(
        math.hypot(poly[i + 1][0] - poly[i][0], poly[i + 1][1] - poly[i][1])
        for i in range(len(poly) - 1)
    )


# ---------------- eyeball check ----------------
def _ascii(layout, items, step=2):
    """Coarse text render of the floor: '#' rack, '.' floor, 'S' station, '*' pick."""
    grid = _grid(layout)
    nc, nr = grid["nc"], grid["nr"]
    marks = {}
    for it in items:
        idx = _snap(grid, (it["x"], it["y"]))[0]
        marks[(idx // nc // step, idx % nc // step)] = "*"
    sidx = _snap(grid, layout["station"])[0]
    marks[(sidx // nc // step, sidx % nc // step)] = "S"
    lines = []
    for r in range(nr - 1, -1, -step):  # y grows upward, terminals grow downward
        row = []
        for c in range(0, nc, step):
            mark = marks.get((r // step, c // step))
            row.append(mark or ("." if grid["free"][r * nc + c] else "#"))
        lines.append("".join(row))
    return "\n".join(lines)


if __name__ == "__main__":
    for seed in (1, 7):
        lay = generate_layout(seed)
        print(
            f"seed={seed}: floor={lay['width']:.0f}x{lay['height']:.0f}m "
            f"cell={lay['cell']}m racks={len(lay['racks'])} slots={len(lay['slots'])} "
            f"station={lay['station']}"
        )
    lay = generate_layout(1)
    picks = random_items(lay, 8, 42)
    pts = [tuple(lay["station"])] + [(p["x"], p["y"]) for p in picks]
    M = walk_matrix(lay, pts)
    print("\npicks:")
    for i, p in enumerate(picks, 1):
        print(
            f"  {p['slot']:<10} {p['sku']:<9} {p['name']:<18} units={p['units']} "
            f"walk_from_station={M[0][i]:6.1f} m"
        )
    far = max(range(1, len(pts)), key=lambda i: M[0][i])
    path = walk_path(lay, pts[0], pts[far])
    print(
        f"\nfurthest pick {picks[far-1]['slot']}: {M[0][far]:.1f} m via {len(path)} "
        f"corners (polyline={polyline_length(path):.1f} m)"
    )
    print("\nfloor plan (seed=1, '#'=rack, 'S'=station, '*'=pick):\n")
    print(_ascii(lay, picks))
