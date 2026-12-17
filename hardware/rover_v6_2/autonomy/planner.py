"""The search planner. With the full truth (where everybody will walk) it is the teacher. With only what the cameras saw it is the plain,
not-learned planner we compare against, and the one to put on the rover first.

It tries about 3,000 short drives, 4.8 s ahead, keeps the best few for each first move, and scores each first move.
"""
import numba as nb
import numpy as np


VMAX, VSLOW, VBACK, KMAX = 0.45, 0.22, -0.20, 1.30                                # m/s; 1/m (the real limit is 1.33)
CURVES = np.array([-1.30, -0.85, -0.5, -0.22, 0.0, 0.22, 0.5, 0.85, 1.30])
ACTIONS = np.array([(0.0, 0.0)] + [(VMAX / (1 + 0.28 * abs(c)), c) for c in CURVES] + [(VSLOW, c) for c in CURVES] + [(VBACK, c) for c in (-1.0, 0.0, 1.0)])        # 22 first moves
NA = len(ACTIONS)
LAYER, SUB, LAYERS, KEEP = 0.6, 3, 8, 7
BAD = 60.0                                                                     # s, the price of a move that ends in a crash


@nb.njit(cache=True, fastmath=True)
def plan(x, y, th, v0, k0, dist, cell, ox, oy, togo, tcell, cost, people, npeople, acts, circ, rad, comfort):
    """people: [time step of 0.2 s, person, xy]. Returns the price of each first move, in seconds (lower is better)."""
    na = len(acts)
    n, m = dist.shape
    tn, tm = togo.shape
    best = np.full(na, BAD)
    nl = people.shape[0]
    # keep KEEP states for each first move: x y th k v price
    cur = np.zeros((na, KEEP, 6))
    cnt = np.zeros(na, np.int64)
    new = np.zeros((KEEP * na, 6))
    _tot = np.zeros(KEEP * na)
    here = _look(togo, tcell, ox, oy, x, y)
    for f in range(na):
        cur[f, 0] = (x, y, th, k0, v0, 0.0)
        cnt[f] = 1
        for layer in range(LAYERS):
            c = 0
            for b in range(cnt[f]):
                s = cur[f, b]
                lo, hi = (f, f + 1) if layer == 0 else (0, na if f >= na - 3 and layer < 5 else na - 3)        # backing up may go on for 3 s
                for a in range(lo, hi):
                    if layer > 0 and 9 < a < na - 3 and a % 2 == 0:                               # thin out the slow moves later on
                        continue
                    px, py, pt, pk, pv, pr = s[0], s[1], s[2], s[3], s[4], s[5]
                    av, ak = acts[a, 0], acts[a, 1]
                    ok = True
                    if av == 0.0:
                        ak = pk
                        if layer == 0:
                            pr += 1.2                                                  # standing still costs, or it may wait for ever
                    pr += 0.10 * abs(ak - pk) + (0.5 if av < 0 else 0.0) + 0.15 * abs(av - pv)
                    for q in range(SUB):
                        pk += min(max(ak - pk, -0.5), 0.5)                              # the steering takes time
                        pv += min(max(av - pv, -0.2), 0.12)
                        d = pv * LAYER / SUB
                        pt += d * pk
                        px += d * np.cos(pt)
                        py += d * np.sin(pt)
                        near = 9.0
                        ct, st = np.cos(pt), np.sin(pt)
                        for e in circ:
                            i, j = int((px + e * ct - ox) / cell), int((py + e * st - oy) / cell)
                            if i < 0 or j < 0 or i >= n or j >= m:
                                continue
                            near = min(near, dist[i, j])
                        if near < rad - 0.02:
                            ok = False
                            break
                        pr += 0.12 * max(0.0, (rad + 0.18 - near) / 0.18) ** 2
                        i, j = int((px - ox) / cell), int((py - oy) / cell)
                        if 0 <= i < n and 0 <= j < m:
                            pr += 0.25 * cost[i, j] * abs(pv) / 0.45
                        t = min(layer * SUB + q + 1, nl - 1)
                        for w in range(npeople):
                            ex, ey = people[t, w, 0] - px - 0.25 * ct, people[t, w, 1] - py - 0.25 * st
                            if abs(ex) > 1.8 or abs(ey) > 1.8:
                                continue
                            g = 9.0
                            for e in circ:
                                g = min(g, np.hypot(people[t, w, 0] - px - e * ct, people[t, w, 1] - py - e * st))
                            g -= 0.25 + rad
                            if g < 0.03:
                                if abs(pv) > 0.06:
                                    ok = False
                                    break
                                pr += 0.4
                            elif g < comfort:
                                pr += 0.35 * ((comfort - g) / comfort) ** 2 * (0.4 + abs(pv) / 0.45)
                        if not ok:
                            break
                    if not ok:
                        continue
                    left = _look(togo, tcell, ox, oy, px + 0.1 * np.cos(pt), py + 0.1 * np.sin(pt))
                    tot = pr + left / 0.45 * 1.15
                    # put it in if it is among the best
                    if c < KEEP * na:
                        new[c] = (px, py, pt, pk, pv, pr)
                        _tot[c] = tot
                        c += 1
            if c == 0:
                cnt[f] = 0
                break
            k = 0
            while k < KEEP and k < c:                                                   # best ones, not two in the same place
                b = -1
                for i in range(c):
                    if _tot[i] < 1e8 and (b < 0 or _tot[i] < _tot[b]):
                        b = i
                if b < 0:
                    break
                cur[f, k] = new[b]
                tb = _tot[b]
                for i in range(c):
                    if abs(new[i, 0] - new[b, 0]) < 0.06 and abs(new[i, 1] - new[b, 1]) < 0.06 and abs(new[i, 2] - new[b, 2]) < 0.15:
                        _tot[i] = 1e9
                if k == 0:
                    best[f] = tb - here / 0.45 * 1.15 + LAYER * (layer + 1)
                k += 1
            cnt[f] = k
        if cnt[f] == 0:
            best[f] = BAD
    return best





@nb.njit(cache=True, fastmath=True)
def _look(F, c, ox, oy, x, y):
    i, j = int((x - ox) / c), int((y - oy) / c)
    n, m = F.shape
    if i < 0 or j < 0 or i >= n or j >= m:
        return 60.0
    v = F[i, j]
    if v > 1e3:                                                                   # in the tight zone beside something: nearest cell that has an answer
        for r in range(1, 5):
            b = 1e6
            for a in range(max(0, i - r), min(n, i + r + 1)):
                for e in range(max(0, j - r), min(m, j + r + 1)):
                    b = min(b, F[a, e])
            if b < 1e3:
                return b + r * c * 2
        return 40.0
    return v
