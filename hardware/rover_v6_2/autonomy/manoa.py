"""Worlds cut from the Mānoa map, for training and testing the planner on the real campus.

Each world is one stretch of 25 to 55 m along walkways the rover is allowed to use (the repo's route planner rules:
no stairs, nothing steeper than 8.3 %, no unverified crossings, no closures), with the ground round it as the campus
grid has it: walkway, ramp, grass, road, curbs, walls, buildings, planters, 25 cm a cell, from UH's survey and the lidar.
People come from the crowd model at one of the four scenario hours and walk with walkers.py.

Places are split as the repo's datasets are: the campus is cut into 150 m squares, one in five is for tests only, and a
training stretch must stay 10 m clear of every test square. So a test is always somewhere the planner has never been.

Needs manoa_export.py to have run (it writes WORK/autonomy/manoa/).
"""
import os
import sys
import zlib

import numpy as np
from scipy.ndimage import distance_transform_edt, map_coordinates

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import walkers as K  # noqa: E402
import worlds as W  # noqa: E402

WORK = os.environ.get("ROVER_V6_2_WORK", os.path.expanduser("~/UHMANOA/out/rover_v6_2_work/v62"))
SRC = os.path.join(WORK, "autonomy", "manoa")
UP = 5                                                                         # 25 cm grid to the planner's 5 cm
PLACE, GUARD = 150.0, 10.0
TALL = ("building", "wall", "fence", "rock_wall", "obstacle")                   # what stops a depth camera's view
NO_WALK = TALL + ("planter", "water")                                           # what people walk round
SURFACES = ["concrete", "asphalt", "grass", "dirt", "gravel"]
SURF = {"walkway": 0, "ramp": 0, "building_slab": 0, "road": 1, "sports_court": 1, "grass": 2, "dirt": 3, "gravel": 4, "rock": 4, "stepstone": 4}
COST = {"grass": 1.0, "dirt": 1.0, "gravel": 1.0, "rock": 1.0, "stepstone": 1.0, "sports_court": 0.5, "road": 1.5}
GAP_M = 1.0                                                                     # narrower than this, a 25 cm grid cannot say whether the 0.7 m rover fits: such stretches are left out and counted (an assumption)
SCENARIOS = {"class_change": 0.35, "midday": 0.25, "afternoon": 0.25, "quiet": 0.15}
_D = {}


def data():
    if not _D:
        g = dict(np.load(os.path.join(SRC, "graph.npz")))
        m = dict(np.load(os.path.join(SRC, "grid.npz")))
        names = [str(n) for n in m["names"]]
        ids = lambda keys: np.array([names.index(k) for k in keys if k in names])  # noqa: E731
        _D.update(g=g, m=m, names=names, tall=ids(TALL), nowalk=ids(NO_WALK))
        lut_s, lut_c = np.zeros(len(names), np.uint8), np.zeros(len(names), np.float32)
        for k, v in SURF.items():
            if k in names:
                lut_s[names.index(k)] = v
        for k, v in COST.items():
            if k in names:
                lut_c[names.index(k)] = v
        _D.update(lut_s=lut_s, lut_c=lut_c)
        ok = g["rover_ok"]
        adj = {}
        for e in np.nonzero(ok)[0]:
            a, b = int(g["u"][e]), int(g["v"][e])
            adj.setdefault(a, []).append(b)
            adj.setdefault(b, []).append(a)
        _D["adj"] = adj
        _D["ok_edges"] = np.nonzero(ok)[0]
        mid = (g["xy"][g["u"]] + g["xy"][g["v"]]) / 2
        _D["by_split"] = {k: np.array([e for e in _D["ok_edges"] if place(*mid[e]) == k]) for k in ("train", "test")}
    return _D


def place(x, y):
    """train or test, by the 150 m square this point is in."""
    i, j = int((x - 622000) // PLACE), int((y - 2355000) // PLACE)
    return "test" if zlib.crc32(f"{i},{j}".encode()) % 5 == 0 else "train"


def fits(box, split):
    x0, y0, x1, y1 = box
    if split == "test":
        return all(place(x, y) == "test" for x in (x0, x1) for y in (y0, y1)) and place((x0 + x1) / 2, (y0 + y1) / 2) == "test"
    pts = [(x, y) for x in np.linspace(x0 - GUARD, x1 + GUARD, 6) for y in np.linspace(y0 - GUARD, y1 + GUARD, 6)]
    return all(place(x, y) == "train" for x, y in pts)


def stretch(r, split, lo=25.0, hi=55.0):
    """Nodes along walkways the rover may use, lo to hi metres, no corner visited twice, starting in a place of that split."""
    D = data()
    g, adj = D["g"], D["adj"]
    e = D["by_split"][split][r.integers(len(D["by_split"][split]))]
    path = [int(g["u"][e]), int(g["v"][e])]
    want = r.uniform(lo, hi)
    xy = g["xy"]
    L = float(np.hypot(*(xy[path[1]] - xy[path[0]])))
    for _ in range(80):
        if L >= want:
            break
        end = r.integers(2)
        a = path[-1] if end else path[0]
        b = path[-2] if end else path[1]
        opts = [c for c in adj.get(a, []) if c not in path]
        if not opts:
            if L >= lo:
                break
            continue
        d0 = xy[a] - xy[b]
        turn = [abs(np.arctan2(d0[0] * (xy[c] - xy[a])[1] - d0[1] * (xy[c] - xy[a])[0], np.dot(d0, xy[c] - xy[a]))) for c in opts]
        c = opts[int(np.argmin(np.array(turn) + r.uniform(0, 1.2, len(opts))))]          # mostly on ahead, sometimes round a corner
        L += float(np.hypot(*(xy[c] - xy[a])))
        if end:
            path.append(c)
        else:
            path.insert(0, c)
    return path if L >= lo else None


def make(seed, split="train", scenario=None, busy=None, tries=60):
    D = data()
    r = np.random.default_rng((seed, 11 if split == "train" else 13))
    why = {}
    for _ in range(tries):
        nodes = stretch(r, split)
        if nodes is None:
            why["dead end"] = why.get("dead end", 0) + 1
            continue
        if r.uniform() < 0.5:
            nodes = nodes[::-1]
        pts = D["g"]["xy"][nodes]
        box = (*(pts.min(0) - 6), *(pts.max(0) + 6))
        if not fits(box, split):
            why["other split"] = why.get("other split", 0) + 1
            continue
        w, bad = build(pts, r, scenario, busy)
        if w is None:
            why[bad] = why.get(bad, 0) + 1
            continue
        w.seed, w.split, w.nodes, w.tries = seed, split, nodes, why
        return w
    raise RuntimeError(f"no world for {seed}: {why}")


def build(pts, r, scenario=None, busy=None):
    D = data()
    m = D["m"]
    res, X0, Y0 = float(m["res"]), float(m["x0"]), float(m["y0"])
    lev, cls = m["level"], m["cls"]
    lo, hi = pts.min(0) - 6, pts.max(0) + 6
    ix0, iy0 = max(0, int((lo[0] - X0) / res)), max(0, int((lo[1] - Y0) / res))
    ix1, iy1 = min(lev.shape[1], int((hi[0] - X0) / res) + 1), min(lev.shape[0], int((hi[1] - Y0) / res) + 1)
    L = np.repeat(np.repeat(lev[iy0:iy1, ix0:ix1].T, UP, 0), UP, 1)                  # [x, y] like the practice worlds
    Cl = np.repeat(np.repeat(cls[iy0:iy1, ix0:ix1].T, UP, 0), UP, 1)
    ox, oy = X0 + ix0 * res, Y0 + iy0 * res
    w = W.World()
    w.utm = (ox, oy)
    w.nx, w.ny = L.shape
    w.lx, w.ly = w.nx * W.CELL, w.ny * W.CELL
    w.blocked = (L == 0) | (L == 255)
    w.blocked[[0, -1]] = True
    w.blocked[:, [0, -1]] = True
    w.dist = (distance_transform_edt(~w.blocked) * W.CELL).astype(np.float32)
    w.obst = np.isin(Cl, D["tall"]).astype(np.float32)
    w.cost = D["lut_c"][Cl]
    w.kind, w.surfaces, w.cls, w.names = D["lut_s"][Cl], SURFACES, Cl, D["names"]
    # the route as the campus route planner gives it: the walkway centre lines, every 5 cm
    p = pts - (ox, oy)
    seg = np.hypot(*np.diff(p, axis=0).T)
    s = np.r_[0, np.cumsum(seg)]
    t = np.arange(0, s[-1], W.CELL)
    w.route = np.stack([np.interp(t, s, p[:, 0]), np.interp(t, s, p[:, 1])], 1)
    w.length = float(s[-1])
    need = W.HALF_W + W.MARGIN + 0.02

    def spot(k0, k1):
        """First point of the route in [k0, k1) where the rover fits, or None."""
        for k in range(k0, k1, 1 if k1 > k0 else -1):
            x, y = w.route[k]
            if 0 < x < w.lx and 0 < y < w.ly and w.dist[int(x / W.CELL), int(y / W.CELL)] > need + 0.1:
                return k
        return None
    a = spot(0, min(len(w.route), 80))
    b = spot(len(w.route) - 1, max(0, len(w.route) - 80))
    if a is None or b is None or b - a < 300:
        return None, "rover does not fit at an end"
    j = min(a + 20, len(w.route) - 1)
    th = float(np.arctan2(*(w.route[j] - w.route[a])[::-1]))
    w.start = np.array([*w.route[a], th])
    if min(w.dist[int((w.start[0] + c * np.cos(th)) / W.CELL), int((w.start[1] + c * np.sin(th)) / W.CELL)] for c in W.CIRC) < W.RAD + 0.05:
        return None, "rover does not fit at the start"
    w.goal = w.route[b].copy()
    w.togo = W.to_go(w.dist, w.cost, w.goal, W.CELL)
    if w.togo[int(w.start[0] / W.CELL / 2), int(w.start[1] / W.CELL / 2)] > 1e4:
        return None, "the grid has no way through for the rover"
    wide = W.to_go(w.dist, w.cost, w.goal, W.CELL, need=GAP_M / 2)
    if wide[int(w.start[0] / W.CELL / 2), int(w.start[1] / W.CELL / 2)] > 1e4:
        return None, f"a gap under {GAP_M} m on the way"
    w.route = w.route[a:b + 1]
    w.straight = False
    w.limit = int((w.length / 0.25 + 25) / W.DT)
    # ground height for the physics rover, from the lidar
    hres, hx0, hy0 = float(m["hres"]), float(m["hx0"]), float(m["hy0"])
    gx = (ox + (np.arange(w.nx) + 0.5) * W.CELL - hx0) / hres - 0.5
    gy = (oy + (np.arange(w.ny) + 0.5) * W.CELL - hy0) / hres - 0.5
    GX, GY = np.meshgrid(gx, gy, indexing="ij")
    H = map_coordinates(m["dtm"], [GY.ravel(), GX.ravel()], order=1, mode="nearest").reshape(w.nx, w.ny)
    w.ground = (H - H[int(w.start[0] / W.CELL), int(w.start[1] / W.CELL)]).astype(np.float32)
    # people
    g = D["g"]
    sc = scenario or str(r.choice(list(SCENARIOS), p=list(SCENARIOS.values())))
    col = list(g["scenarios"]).index(sc)
    w.scenario = sc
    w.busy = float(busy if busy is not None else r.choice([1.0, 1.0, 2.0, 3.0]))     # busier than the crowd model, to learn crowds (an assumption)
    box = (0.5, 0.5, w.lx - 0.5, w.ly - 0.5)
    sel = g["walk_ok"]
    U, V = g["xy"][g["u"]] - (ox, oy), g["xy"][g["v"]] - (ox, oy)
    lo_e, hi_e = np.minimum(U, V), np.maximum(U, V)
    near = sel & (hi_e[:, 0] > 0) & (lo_e[:, 0] < w.lx) & (hi_e[:, 1] > 0) & (lo_e[:, 1] < w.ly)
    edges = [(*U[e], *V[e], g["density"][e, col], g["width"][e], g["kind"][e] == 3) for e in np.nonzero(near)[0] if _cuts(U[e], V[e], box)]
    # where people may not walk: buildings, walls, planters, water, and what the grid does not know, except along UH's surveyed
    # walkways, which pass under covered walkways and open ground floors the grid draws as building
    walkway = np.zeros(L.shape, bool)
    for e in np.nonzero(near)[0]:
        half = max(1.0, (g["width"][e] if np.isfinite(g["width"][e]) else 2.5) / 2)
        lo_, hi_ = np.minimum(U[e], V[e]) - half, np.maximum(U[e], V[e]) + half
        i0, j0 = max(0, int(lo_[0] / W.CELL)), max(0, int(lo_[1] / W.CELL))
        i1, j1 = min(w.nx, int(hi_[0] / W.CELL) + 1), min(w.ny, int(hi_[1] / W.CELL) + 1)
        if i1 <= i0 or j1 <= j0:
            continue
        X, Y = np.meshgrid((np.arange(i0, i1) + 0.5) * W.CELL, (np.arange(j0, j1) + 0.5) * W.CELL, indexing="ij")
        d = V[e] - U[e]
        t = np.clip(((X - U[e][0]) * d[0] + (Y - U[e][1]) * d[1]) / max(d @ d, 1e-9), 0, 1)
        walkway[i0:i1, j0:j1] |= np.hypot(X - U[e][0] - t * d[0], Y - U[e][1] - t * d[1]) < half
    w.free = (distance_transform_edt(~((np.isin(Cl, D["nowalk"]) | (L == 255)) & ~walkway)) * W.CELL).astype(np.float32)
    w.crowd = K.Crowd(r, edges, box, w.limit + 30, scale=w.busy, min_per_100m=0.15 if sc == "quiet" else 0.6, keep_out=(*w.start[:2], 2.5))
    w.crowd.settle(w.free, W.CELL)
    w.people = w.crowd.plan_ahead(w.limit + 30, w.free, W.CELL)
    w.phone = w.crowd.phone
    w.who = w.crowd.kind
    return w, ""


def _cuts(a, b, box):
    """Does the line a-b run through the box (roughly: either end inside, or it crosses the middle)?"""
    x0, y0, x1, y1 = box
    for t in np.linspace(0, 1, 12):
        x, y = a + (b - a) * t
        if x0 <= x <= x1 and y0 <= y <= y1:
            return True
    return False
