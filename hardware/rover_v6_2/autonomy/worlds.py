"""Random walkways to train and test the path planner in: bends, grass, curbs, walls, bins, benches, parked bikes, people.

Every world comes from its number, so "world 90017" is the same for every planner. Training uses numbers under 50,000, tests 90,000 up.
Cells are 5 cm. x runs along the path, y across it.
"""
import heapq

import numba as nb
import numpy as np
from scipy.ndimage import distance_transform_edt, gaussian_filter1d, label

CELL, LX, LY = 0.05, 24.0, 14.0
NX, NY = int(LX / CELL), int(LY / CELL)
CONCRETE, BRICK, GRASS, ROAD = 0, 1, 2, 3
STEP = 0.035                                                                  # m, a step the rover must not take
HALF_W, MARGIN = 0.35, 0.05                                                   # half the rover's width over the tyres, and air beside it
CIRC = np.array([0.03, 0.25, 0.47])                                           # three circles along the rover, metres ahead of the rear axle
RAD = 0.37
DT = 0.2


class World:
    pass


def make(seed, people=None, hard=1.0):
    """hard: 1 is busy, 0.5 is quiet."""
    for k in range(60):
        w = _make(np.random.default_rng((seed, k)), people, hard)
        if w is not None:
            w.seed = seed
            return w
    raise RuntimeError(seed)


def _make(r, people, hard):
    w = World()
    x = (np.arange(NX) + 0.5) * CELL
    y = (np.arange(NY) + 0.5) * CELL
    mid = LY / 2 + sum(r.uniform(0, 1.5) * np.sin(2 * np.pi * x / r.uniform(10, 26) + r.uniform(0, 6.28)) for _ in range(2))
    mid = gaussian_filter1d(mid, 10)
    wide = gaussian_filter1d(np.repeat(r.uniform(1.7, 3.8, 13), NX // 13 + 1)[:NX], 25)
    X, Y = np.meshgrid(x, y, indexing="ij")
    off = Y - mid[:, None]
    H, K, O = np.zeros((NX, NY), np.float32), np.full((NX, NY), r.choice([CONCRETE, BRICK]), np.uint8), np.zeros((NX, NY), np.float32)
    for s in (1, -1):                                                             # what lies beside the path, in stretches
        cuts = np.sort(r.uniform(0, LX, r.integers(0, 3)))
        for i, kind in enumerate(r.choice(4, len(cuts) + 1, p=[0.5, 0.2, 0.15, 0.15])):
            a, b = ([0.0, *cuts][i], [*cuts, LX][i])
            m = (X >= a) & (X < b) & (off * s > wide[:, None] / 2)
            if kind == 0:
                K[m] = GRASS
                H[m] += r.uniform(-0.015, 0.015)
            elif kind == 1:                                                       # a road, one curb down
                K[m], H[m] = ROAD, -r.uniform(0.10, 0.16)
            elif kind == 2:
                O[m & (off * s < wide[:, None] / 2 + 0.3)] = r.uniform(0.5, 2.0)     # wall or hedge
                K[m] = GRASS
            else:                                                                 # a raised bed
                H[m], K[m] = r.uniform(0.06, 0.4), GRASS
    things = []
    for _ in range(int(r.integers(2, 4 + 7 * hard))):
        px = r.uniform(4.0, LX - 3)
        i = int(px / CELL)
        py = mid[i] + r.uniform(-0.55, 0.55) * wide[i]
        kind = r.integers(0, 6)
        a = np.arctan2(mid[min(i + 8, NX - 1)] - mid[i], 8 * CELL) + (r.normal(0, 0.15) if kind != 3 else r.uniform(0, 3))
        lx, ly, h = [(0.08, 0.08, 2.5), (0.30, 0.30, 1.0), (0.75, 0.25, 0.8), (0.80, 0.22, 0.6), (0.30, 0.35, 1.0), (0.6, 0.6, 0.5)][kind]          # pole, bin, bench, bike, board, planter (half sizes)
        u, v = (X - px) * np.cos(a) + (Y - py) * np.sin(a), -(X - px) * np.sin(a) + (Y - py) * np.cos(a)
        O[(np.abs(u) < lx) & (np.abs(v) < ly) if kind > 1 else np.hypot(u, v) < lx] = h
        things.append((int(kind), px, py, float(a), lx, ly, h))
    edge = np.zeros_like(O, bool)
    for ax in (0, 1):
        d = np.abs(np.diff(H, axis=ax)) > STEP
        if ax == 0:
            edge[:-1] |= d
            edge[1:] |= d
        else:
            edge[:, :-1] |= d
            edge[:, 1:] |= d
    w.ground, w.kind, w.obst, w.things = H, K, O, things
    w.blocked = (O > 0) | edge
    w.blocked[:, [0, -1]] = True
    w.blocked[[0, -1]] = True
    w.mid, w.wide = mid, wide
    w.dist = (distance_transform_edt(~w.blocked) * CELL).astype(np.float32)           # metres to the nearest thing in the way
    w.cost = np.where(K == GRASS, 1.0, 0.0).astype(np.float32)
    i0 = int(1.5 / CELL)
    w.start = np.array([1.5, mid[i0] + r.uniform(-0.2, 0.2), np.arctan2(mid[i0 + 10] - mid[i0], 10 * CELL) + r.normal(0, 0.2)])
    w.goal = np.array([LX - 1.5, mid[int((LX - 1.5) / CELL)]])
    free = w.dist > HALF_W + MARGIN
    lab, _ = label(free)
    g = lab[int(w.goal[0] / CELL), int(w.goal[1] / CELL)]
    if g == 0 or g != lab[i0, int(w.start[1] / CELL)] or min(w.dist[int((w.start[0] + c * np.cos(w.start[2])) / CELL), int((w.start[1] + c * np.sin(w.start[2])) / CELL)] for c in CIRC) < 0.5:
        return None
    # the line the campus route planner would give: the middle of the path, a bit wrong, blind to bins and people
    wob = gaussian_filter1d(r.normal(0, 1, NX), 60)
    w.route = np.stack([x, mid + wob / (wob.std() + 1e-9) * r.uniform(0, 0.25) + r.normal(0, 0.1)], 1)
    n = int(r.integers(0, 2 + 9 * hard)) if people is None else people
    w.people = _people(r, n, mid, wide)
    d = np.hypot(w.people[:, 0, 0] - w.start[0], w.people[:, 0, 1] - w.start[1])
    if n and d.min() < 1.6:
        return None
    w.phone = r.uniform(size=n) < 0.15                                            # looking at a phone: steps aside late
    return w


STEPS = 800                                                                   # 160 s


def _people(r, n, mid, wide):
    """Where each person would be at every 0.2 s if nobody were in the way. Some stop, turn or stand about."""
    P = np.zeros((n, STEPS, 2), np.float32)
    for k in range(n):
        x = r.uniform(2, LX)
        mode = r.choice(4, p=[0.35, 0.35, 0.15, 0.15])                              # with, against, across, standing
        v = float(np.clip(r.normal(1.25, 0.25), 0.6, 1.8)) if mode != 3 else 0.0
        lane = r.uniform(-0.4, 0.4)
        s = {0: 1.0, 1: -1.0, 2: 0.0, 3: 0.0}[mode]
        c = r.choice([-1, 1]) if mode == 2 else 0
        wait = r.uniform(0, 12) if mode == 2 else 0.0
        o = -c * 5.0 if mode == 2 else None
        pause, drift = 0.0, 0.0
        for t in range(STEPS):
            if r.uniform() < 0.004:
                pause = r.uniform(1, 6)                                             # stops to look at a phone
            if r.uniform() < 0.01:
                drift = r.uniform(-0.12, 0.12)
            go = 0.0 if pause > 0 else v
            pause -= DT
            if mode == 2:
                wait -= DT
                if wait < 0:
                    o += c * go * DT
                    x += drift * DT
                if abs(o) > 5.5:
                    c, wait = -c, r.uniform(2, 15)
                i = int(np.clip(x / CELL, 0, NX - 1))
                P[k, t] = x, mid[i] + o
            else:
                x += s * go * DT
                lane = float(np.clip(lane + drift * DT * 0.3, -0.45, 0.45))
                if x > LX + 1:
                    x = -1.0
                if x < -1:
                    x = LX + 1
                i = int(np.clip(x / CELL, 0, NX - 1))
                P[k, t] = x, mid[i] + lane * wide[i]
    return P


@nb.njit(cache=True)
def step_people(base, now, phone, t, rx, ry, rv):
    """Move people one step along their way; most step aside for the rover, some are on their phone."""
    for k in range(len(now)):
        a, b = base[k, t], base[k, min(t + 1, base.shape[1] - 1)]
        tx, ty = b[0] - a[0], b[1] - a[1]
        if abs(tx) > 5:                                                            # went round to the other end
            now[k, 0], now[k, 1] = b[0], b[1]
            continue
        ex, ey = now[k, 0] - a[0], now[k, 1] - a[1]                                  # how far off their own line they stepped
        dx, dy = rx - now[k, 0], ry - now[k, 1]
        d = np.hypot(dx, dy)
        sp = np.hypot(tx, ty)
        mx, my = tx - 0.05 * ex, ty - 0.05 * ey
        look = 1.0 if phone[k] else 2.2                                              # someone on a phone looks up late
        if sp > 0.02 and d < look + 0.5:
            along = (dx * tx + dy * ty) / sp                                              # how far ahead of them the rover is
            side = (tx * dy - ty * dx) / sp                                               # and how far to the side (+ left)
            if 0 < along < look and abs(side) < 0.9:
                g = -1.0 if side > 0 else 1.0                                             # step away from it
                mx += g * -ty / sp * 0.11
                my += g * tx / sp * 0.11
                if along < 1.0 and abs(side) < 0.75:
                    mx *= 0.25
                    my *= 0.25
        if d < (0.85 if phone[k] else 1.05) and sp > 0.02:                          # nobody walks into a robot on purpose: keep clear of it
            mx -= dx / d * 0.09
            my -= dy / d * 0.09
        if sp <= 0.02 and d < 1.5:                                                    # standing: shuffles out of the way
            mx -= dx / d * 0.06
            my -= dy / d * 0.06
        now[k, 0] += mx
        now[k, 1] += my


@nb.njit(cache=True)
def field(dist, cost, gi, gj, need, near):
    """Metres still to go from every cell to (gi, gj), dearer on grass and close to things. Dijkstra."""
    n, m = dist.shape
    D = np.full((n, m), 1e6)                                                       # 64 bit: with 32 the rounding makes it loop for ever
    D[gi, gj] = 0.0
    q = [(0.0, gi * m + gj)]
    while q:
        d, c = heapq.heappop(q)
        i, j = c // m, c % m
        if d > D[i, j]:
            continue
        for di in (-1, 0, 1):
            for dj in (-1, 0, 1):
                a, b = i + di, j + dj
                if (di == 0 and dj == 0) or a < 0 or b < 0 or a >= n or b >= m:
                    continue
                f = dist[a, b]
                if f < need:
                    continue
                e = d + (1.4142 if di and dj else 1.0) * (1.0 + 2.0 * cost[a, b] + near * max(0.0, (0.65 - f) / 0.3))
                if e < D[a, b]:
                    D[a, b] = e
                    heapq.heappush(q, (e, a * m + b))
    return D


def to_go(dist, cost, goal, cell, k=2, need=HALF_W + 0.02):
    """Coarser by k: distance still to go, metres, for the whole grid."""
    d, c = dist[::k, ::k], cost[::k, ::k]
    return field(d, c, int(goal[0] / cell / k), int(goal[1] / cell / k), need, 1.5) * cell * k
