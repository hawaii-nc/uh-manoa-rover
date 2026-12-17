"""One rover in one world, seeing only what its four cameras would show. Fast and flat, for training. The physics test is drive_physics.py."""
import os
import sys

import numba as nb
import numpy as np
from scipy.ndimage import distance_transform_edt

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import planner as P  # noqa: E402
import worlds as W  # noqa: E402

G, RES, BACK, SIDE = 48, 0.125, 1.5, 3.0                                          # the picture the network gets: 6 x 6 m, 1.5 m of it behind
HIST = (0, 3, 6)                                                              # people now, 0.6 s ago, 1.2 s ago
SEE = 5.5                                                                    # m, how far depth is worth using
FOV = [(np.radians(a), np.radians(43)) for a in (0, 70, -70, 180)]
RAYS = np.array([a for a in np.linspace(-np.pi, np.pi, 300, endpoint=False) if any(abs((a - c + np.pi) % (2 * np.pi) - np.pi) < h for c, h in FOV)])


@nb.njit(cache=True, fastmath=True)
def look(tall, seen, cell, x, y, th, rays, people, spotted, far):
    """Walk each ray out until something tall or a person stops it. Marks cells as seen and people as spotted."""
    n, m = tall.shape
    spotted[:] = False
    for r in range(len(rays)):
        c, s = np.cos(th + rays[r]), np.sin(th + rays[r])
        lim, who = far[r], -1
        for k in range(len(people)):
            ex, ey = people[k, 0] - x, people[k, 1] - y
            a = ex * c + ey * s
            if a <= 0 or a > lim + 0.25:
                continue
            b = abs(-ex * s + ey * c)
            if b < 0.25:
                h = a - np.sqrt(0.0625 - b * b)
                if h < lim:
                    lim, who = h, k
        d, hit = 0.0, False
        while d < lim:
            i, j = int((x + c * d) / cell), int((y + s * d) / cell)
            if i < 0 or j < 0 or i >= n or j >= m:
                hit = True
                break
            seen[i, j] = 1
            if tall[i, j]:
                a, b = int((x + c * (d + cell)) / cell), int((y + s * (d + cell)) / cell)
                if 0 <= a < n and 0 <= b < m:
                    seen[a, b] = 1
                hit = True
                break
            d += cell * 0.7
        if not hit and who >= 0:
            spotted[who] = True


@nb.njit(cache=True, fastmath=True)
def crop(blocked, grass, seen, cell, x, y, th, ppl, when, route, out, near):
    """The rover's picture, forward is row 0 up: bits 1 blocked, 2 grass, 4 seen, 8 16 32 people now and before. near: how far off the route."""
    n, m = blocked.shape
    c, s = np.cos(th), np.sin(th)
    for i in range(G):
        for j in range(G):
            b = 0
            fx, fy = (i + 0.5) * RES - BACK, (j + 0.5) * RES - SIDE
            for q in range(4):
                gx, gy = fx + (-0.03 if q < 2 else 0.03), fy + (-0.03 if q % 2 else 0.03)
                a, e = int((x + gx * c - gy * s) / cell), int((y + gx * s + gy * c) / cell)
                if a < 0 or e < 0 or a >= n or e >= m:
                    b |= 5
                elif seen[a, e]:
                    b |= 4
                    if blocked[a, e]:
                        b |= 1
                    if grass[a, e] > 0.5:
                        b |= 2
            wx, wy = x + fx * c - fy * s, y + fx * s + fy * c
            for k in range(len(ppl)):
                if (ppl[k, 0] - wx) ** 2 + (ppl[k, 1] - wy) ** 2 < 0.085:
                    b |= 8 << int(when[k])
            out[i, j] = b
            a, e = int(wx / cell / 2), int(wy / cell / 2)
            near[i, j] = route[a, e] if 0 <= a < route.shape[0] and 0 <= e < route.shape[1] else 255


class Env:
    def __init__(self, seed, noise=True, world=None, **k):
        self.w = w = world if world is not None else W.make(seed, **k)
        self.nx, self.ny = getattr(w, "nx", W.NX), getattr(w, "ny", W.NY)
        self.r = np.random.default_rng(seed + 7)
        self.s = w.start.copy()
        self.v = self.k = 0.0
        if hasattr(w, "crowd"):
            w.crowd.reset()
            self.now = w.crowd.pos
        else:
            self.now = w.people[:, 0].astype(np.float64)
        self.t, self.noise = 0, noise
        self.tall = (w.obst > 0.35)
        self.seen = np.zeros(w.blocked.shape, np.uint8)
        self.known = w.blocked.copy()
        self.fake = None                                                           # depth cameras see a few things that are not there, one frame at a time
        self.past = []
        self.spot = np.zeros(len(self.now), bool)
        line = np.ones((self.nx // 2, self.ny // 2), bool)
        q = (w.route / W.CELL / 2).astype(int)
        line[q[:, 0].clip(0, self.nx // 2 - 1), q[:, 1].clip(0, self.ny // 2 - 1)] = False
        self.route = np.minimum(255, distance_transform_edt(line) * W.CELL * 200).astype(np.uint8)                     # cm from the route
        self.done, self.why, self.odo, self.near, self.close_s, self.bumped = False, "", 0.0, 9.0, 0.0, False
        self.togo = getattr(w, "togo", None)
        self.sense()

    def sense(self):
        if self.noise:                                                             # speckle: a few phantom cells near the rover, gone the next frame as a real map clears them
            if self.fake is not None:
                self.known[self.fake] = self.w.blocked[self.fake]
            k = self.r.poisson(6)
            a, d = self.s[2] + self.r.uniform(-np.pi, np.pi, k), self.r.uniform(0.6, SEE, k)
            fx = ((self.s[0] + d * np.cos(a)) / W.CELL).astype(int).clip(0, self.nx - 1)
            fy = ((self.s[1] + d * np.sin(a)) / W.CELL).astype(int).clip(0, self.ny - 1)
            self.fake = (fx, fy)
            self.known[self.fake] = True
        far = np.full(len(RAYS), SEE)
        if self.noise:
            far = np.minimum(far, self.r.uniform(3.5, 7.0, len(RAYS)))
        c, s = np.cos(self.s[2]), np.sin(self.s[2])
        look(self.tall, self.seen, W.CELL, self.s[0] + 0.2 * c, self.s[1] + 0.2 * s, self.s[2], RAYS, self.now, self.spot, far)
        p = self.now[self.spot]
        if self.noise and len(p):
            p = p[self.r.uniform(size=len(p)) > 0.05] + 0
            p += self.r.normal(0, 0.04, p.shape)
        self.past = [p.copy(), *self.past[:HIST[-1]]]

    def picture(self):
        a = np.zeros((G, G), np.uint8)
        b = np.zeros((G, G), np.uint8)
        pp = [self.past[h] for h in HIST if h < len(self.past)]
        when = np.concatenate([np.full(len(q), i) for i, q in enumerate(pp)]) if pp else np.zeros(0)
        crop(self.known, self.w.cost, self.seen, W.CELL, *self.s, np.concatenate(pp) if pp else np.zeros((0, 2)), when, self.route, a, b)
        return a, b, self.numbers()

    def target(self, ahead=4.0):
        i = np.argmin(np.hypot(*(self.w.route - self.s[:2]).T))
        return self.w.route[min(i + int(ahead / W.CELL), len(self.w.route) - (31 if getattr(self.w, "straight", True) else 1))]

    def numbers(self):
        """Speed, steering, and where the route is 1.5 and 4 m on, seen from the rover."""
        c, s = np.cos(self.s[2]), np.sin(self.s[2])
        o = [self.v / 0.45, self.k / 1.3]
        for a in (1.5, 4.0):
            d = self.target(a) - self.s[:2]
            o += [(d[0] * c + d[1] * s) / 4, (-d[0] * s + d[1] * c) / 4]
        return np.array(o, np.float32)

    # ---- three ways to score the 22 first moves
    def teacher(self):
        """Knows the whole map and where everybody will walk."""
        w = self.w
        if self.togo is None:
            self.togo = W.to_go(w.dist, w.cost, w.goal, W.CELL)
        last = w.people.shape[1] - 1
        near = np.nonzero(np.hypot(*(self.now - self.s[:2]).T) < 12)[0] if len(self.now) else np.zeros(0, int)    # the planner only needs the people within reach
        f = np.stack([w.people[near, min(self.t + i, last)] - w.people[near, min(self.t, last)] + self.now[near] for i in range(1, 26)]) if len(near) else np.zeros((25, 0, 2))
        return P.plan(*self.s, self.v, self.k, w.dist, W.CELL, 0.0, 0.0, self.togo, W.CELL * 2, w.cost, f.astype(np.float64), len(near), P.ACTIONS, W.CIRC, W.RAD, 0.5)

    def local(self):
        """The map round the rover as the cameras know it: distance to things, grass, corner."""
        i, j = int(self.s[0] / W.CELL), int(self.s[1] / W.CELL)
        a, b = max(0, i - 100), max(0, j - 100)                                     # 10 x 10 m round the rover, whichever way it faces
        c, d = min(self.nx, i + 100), min(self.ny, j + 100)
        B = self.known[a:c, b:d] & (self.seen[a:c, b:d] > 0)
        return (distance_transform_edt(~B) * W.CELL).astype(np.float32), self.w.cost[a:c, b:d] * self.seen[a:c, b:d], a * W.CELL, b * W.CELL

    def plain(self, guess=True):
        """The same search, but with only what the cameras saw. guess: people keep walking as they do now; if not, they are taken as standing."""
        D, C, ox, oy = self.local()
        T = self.target(4.5)
        n, m = D.shape
        gi, gj = int(np.clip((T[0] - ox) / W.CELL, 2, n - 3)), int(np.clip((T[1] - oy) / W.CELL, 2, m - 3))
        if D[gi, gj] < W.HALF_W + 0.05:                                              # something on the route there: the nearest free spot
            ok = np.argwhere(D > W.HALF_W + 0.06)
            if len(ok):
                gi, gj = ok[np.argmin(np.hypot(ok[:, 0] - gi, ok[:, 1] - gj))]
        T2 = W.to_go(D, C, (gi * W.CELL, gj * W.CELL), W.CELL)
        if P._look(T2, W.CELL * 2, ox, oy, self.s[0], self.s[1]) >= 40.0:          # squeezed closer to something than the map allows: no answer here.
            T2 = W.to_go(D, C, (gi * W.CELL, gj * W.CELL), W.CELL, need=W.HALF_W - 0.13)   # map the way with less room; the search still checks every move for touching
        p = self.past[0]
        v = np.zeros_like(p)
        if guess and len(p) and len(self.past) > 3 and len(self.past[3]):
            q = self.past[3]
            g = np.hypot(p[:, None, 0] - q[None, :, 0], p[:, None, 1] - q[None, :, 1])
            k = g.argmin(1)
            v = np.where((g.min(1) < 1.3)[:, None], (p - q[k]) / 3, 0)
        f = np.stack([p + v * (i + 1) for i in range(25)]).astype(np.float64) if len(p) else np.zeros((25, 0, 2))
        return P.plan(*self.s, self.v, self.k, D, W.CELL, ox, oy, T2, W.CELL * 2, C, f, len(p), P.ACTIONS, W.CIRC, W.RAD, 0.5)

    def safe(self, order):
        """The guard: the first move in `order` after which the rover can still stop short of everything the cameras see, and no faster than
        the slow speed with anyone close ahead; else stop."""
        D, _, ox, oy = self.local()
        p = self.past[0]
        v = np.zeros_like(p)
        if len(p) and len(self.past) > 3 and len(self.past[3]):
            q = self.past[3]
            g = np.hypot(p[:, None, 0] - q[None, :, 0], p[:, None, 1] - q[None, :, 1])
            v = np.where((g.min(1) < 1.3)[:, None], (p - q[g.argmin(1)]) / 3, 0)
        return guard(np.asarray(order), P.ACTIONS, *self.s, self.v, self.k, D, W.CELL, ox, oy, p.astype(np.float64), v.astype(np.float64), W.CIRC, W.RAD)

    def step(self, a):
        self.move(a)
        self.after()

    def move(self, a):
        """The flat model of how the rover answers a command over 0.2 s. drive_physics.py puts the physics rover here instead."""
        av, ak = P.ACTIONS[a]
        if av == 0:
            ak = self.k
        self.k += np.clip(ak - self.k, -0.5, 0.5)
        self.v += np.clip(av - self.v, -0.2, 0.12)
        d = self.v * W.DT
        self.s[2] += d * self.k
        self.s[0] += d * np.cos(self.s[2])
        self.s[1] += d * np.sin(self.s[2])
        self.odo += abs(d)

    def after(self):
        """People move, then: did it touch anything, is it there."""
        c, s = np.cos(self.s[2]), np.sin(self.s[2])
        if hasattr(self.w, "crowd"):
            self.w.crowd.step((self.s[0], self.s[1], self.s[2], self.v, W.CIRC, W.RAD), self.w.free, W.CELL)
            self.now = self.w.crowd.pos
        else:
            W.step_people(self.w.people, self.now, self.w.phone, self.t, self.s[0] + 0.25 * c, self.s[1] + 0.25 * s, self.v)
        self.t += 1
        C = self.s[:2] + W.CIRC[:, None] * [c, s]
        ij = (C / W.CELL).astype(int)
        if self.w.dist[ij[:, 0].clip(0, self.nx - 1), ij[:, 1].clip(0, self.ny - 1)].min() < 0.31:             # the wheels or the body touch
            self.done, self.why = True, "hit a thing"
        if len(self.now):
            G = np.hypot(C[:, None, 0] - self.now[None, :, 0], C[:, None, 1] - self.now[None, :, 1])
            G = G - (self.w.crowd.rad[None, :] if hasattr(self.w, "crowd") else 0.25)       # each one's own size: a bike or a wheelchair is wider than a walker
            g = G.min() - 0.33
            self.near = min(self.near, g)
            if abs(self.v) > 0.05:
                self.close_s += W.DT * (g < 0.25)
            if g < 0:
                i, k = np.unravel_index(G.argmin(), G.shape)
                u = self.now[k] - C[i]
                if self.v * (u[0] * c + u[1] * s) / (np.hypot(*u) + 1e-9) > 0.05:          # the rover drove into them
                    self.done, self.why = True, "hit a person"
                elif not self.bumped:
                    self.bumped = True                                                 # they walked into it: counted, not a failure
        if np.hypot(*(self.s[:2] - self.w.goal)) < 0.9 or (getattr(self.w, "straight", True) and self.s[0] > self.w.goal[0]):
            self.done, self.why = True, "there"
        elif self.t >= getattr(self.w, "limit", 700):
            self.done, self.why = True, "too slow"
        self.sense()


SLOW_NEAR, SLOW_V = 1.5, 0.25                                                       # m, m/s: near people the rover keeps to its slow speed (0.22 m/s). People on phones notice it late (an assumption, walkers.py)


@nb.njit(cache=True, fastmath=True)
def guard(order, acts, x, y, th, v0, k0, D, cell, ox, oy, p, pv, circ, rad):
    """The first move in `order` after which the rover can still brake to a stop without touching anything it sees:
    the move for 0.6 s, as the planner uses it, then full braking with the steering held. Stop if none."""
    n, m = D.shape
    slow = False                                                                    # someone within 1.5 m ahead: no faster than the slow speed
    for w in range(len(p)):
        fx, fy = x + circ[2] * np.cos(th), y + circ[2] * np.sin(th)
        dx, dy = p[w, 0] - fx, p[w, 1] - fy
        if np.hypot(dx, dy) < SLOW_NEAR + rad and dx * np.cos(th) + dy * np.sin(th) > -0.2:
            slow = True
    for a in order:
        av, ak = acts[a]
        if av == 0:
            return a
        if slow and av > SLOW_V:
            continue
        px, py, pt, v, k, ok = x, y, th, v0, k0, True
        for q in range(9):
            tv = av if q < 3 else 0.0
            k += min(max(ak - k, -0.5), 0.5)
            v += min(max(tv - v, -0.2), 0.12)
            pt += v * 0.2 * k
            px += v * 0.2 * np.cos(pt)
            py += v * 0.2 * np.sin(pt)
            for e in circ:
                cx, cy = px + e * np.cos(pt), py + e * np.sin(pt)
                i, j = int((cx - ox) / cell), int((cy - oy) / cell)
                if 0 <= i < n and 0 <= j < m and D[i, j] < rad - 0.02:
                    ok = False
                for w in range(len(p)):
                    if np.hypot(p[w, 0] + pv[w, 0] * (q + 1) - cx, p[w, 1] + pv[w, 1] * (q + 1) - cy) < rad + 0.25 + 0.08:
                        ok = False
                    if av > 0 and q < 4 and np.hypot(p[w, 0] - cx, p[w, 1] - cy) < rad + 0.25 + 0.12:        # or if they stopped where they are
                        ok = False
            if not ok or (q >= 3 and abs(v) < 0.01):
                break
        if ok:
            return a
    return 0
