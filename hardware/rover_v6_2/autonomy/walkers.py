"""People who walk like people, for the Mānoa worlds (manoa.py).

How many, and where: the repo's crowd model (people per 100 m on each walkway, read at the scenario's day and hour,
exported by manoa_export.py) and the shares the 3D world uses for wheelchairs, standing groups, bikes and skateboards
(campus_rover.agents.Scenario: 1.5 %, 12 %, 7.2 %, 4.8 %).

How they move: a social force model. Each person heads for the next corner of their way along the surveyed walkway
network at their own comfortable speed (Helbing and Molnár 1995), and is pushed away from walls and from where the
people near them, and the rover, are about to be, not where they are now (collision prediction, Zanlungo, Ikeda and
Kanda 2011). That one change is what makes two people passing each other swerve early and smoothly instead of bumping.

Every number below that is not from those papers or the repo is an assumption and says so.
"""
import math

import numba as nb
import numpy as np

DT, SUB = 0.05, 4                     # s; four small steps for every 0.2 s step of the rover
TAU = 0.5                             # s, how fast a person gets back to their own speed and way (Helbing and Molnár 1995)
A_P, B_P, LAMBDA = 1.6, 0.55, 0.3     # m/s2, m: push from where someone is about to be; weight for people behind (Zanlungo et al. 2011 have 1.13, 0.71, 0.29; a bit stronger here so nobody ends up touching)
A_W, B_W = 5.0, 0.15                  # m/s2, m: push from walls, fences, buildings (assumption)
HORIZON = 3.0                         # s, how far ahead people look for a collision (assumption)
FAR = 1e4                             # where someone is parked when they are not in the world (yet, or any more)

WALK, PHONE, WHEELCHAIR, BIKE, SKATE, STAND = range(6)
NAMES = ["walking", "on a phone", "wheelchair", "bike", "skateboard", "standing"]
RADIUS = np.array([0.25, 0.25, 0.40, 0.45, 0.35, 0.25])
REACT = np.array([8.0, 1.2, 8.0, 12.0, 10.0, 1.5])          # m: how near the rover is before they react to it. A phone user looks up late (assumption)


def speeds(kind, r):
    """Comfortable speed, m/s. Walking: 1.34 +- 0.26 (Weidmann 1993). The rest are assumptions."""
    return {WALK: np.clip(r.normal(1.34, 0.26), 0.7, 2.0), PHONE: np.clip(r.normal(1.10, 0.20), 0.6, 1.6), WHEELCHAIR: np.clip(r.normal(1.0, 0.2), 0.6, 1.5),
            BIKE: np.clip(r.normal(3.5, 0.8), 2.0, 5.5), SKATE: np.clip(r.normal(3.0, 0.6), 1.8, 4.5), STAND: 0.0}[kind]


class Crowd:
    """Everyone in one world: who they are, when they come in, and the way each one walks."""

    def __init__(self, r, edges, box, steps, scale=1.0, min_per_100m=0.6, keep_out=None):
        """edges: (ax, ay, bx, by, people per 100 m, width, stairs) in world metres. box: (x0, y0, x1, y1) where people are simulated.
        keep_out: (x, y, radius) nobody starts inside (the rover's start)."""
        self.r, self.box, self.steps = r, box, steps
        nodes, self.adj, E = {}, {}, []
        for ax, ay, bx, by, dens, wide, stairs in edges:
            a, b = (round(ax, 1), round(ay, 1)), (round(bx, 1), round(by, 1))
            ia, ib = nodes.setdefault(a, len(nodes)), nodes.setdefault(b, len(nodes))
            e = len(E)
            E.append((ia, ib, max(dens * scale, min_per_100m), wide if np.isfinite(wide) else 2.5, bool(stairs)))
            self.adj.setdefault(ia, []).append((ib, e))
            self.adj.setdefault(ib, []).append((ia, e))
        self.xy = np.array(list(nodes), float).reshape(-1, 2)
        self.E = E
        who = []
        for e, (ia, ib, dens, _wide, _stairs) in enumerate(E):
            A, B = self.xy[ia], self.xy[ib]
            L = float(np.hypot(*(B - A)))
            for _ in range(r.poisson(dens * L / 100)):                                # as many as the crowd model expects, now
                t = r.uniform()
                who.append((0.0, e, t, r.uniform() < 0.5))
            ins = [self.inside(A), self.inside(B)]
            if ins[0] != ins[1]:                                                      # and a stream of new ones coming in from outside
                rate = dens / 100 * 1.3 / 2                                           # per second: people per metre times walking speed, half of them inward
                t = r.exponential(1 / rate) if rate > 0 else 1e9
                s = np.linspace(0, 1, 60)
                edge_in = [self.inside(A + (B - A) * q) for q in s]
                enter = s[edge_in.index(True)] if not ins[0] else s[len(edge_in) - 1 - edge_in[::-1].index(True)]   # where the walkway crosses into the world
                while t < steps * 0.2:
                    who.append((t, e, float(enter), not ins[0]))
                    t += r.exponential(1 / rate)
        self._make(who, keep_out)

    def inside(self, p):
        x0, y0, x1, y1 = self.box
        return x0 <= p[0] <= x1 and y0 <= p[1] <= y1

    def _make(self, who, keep_out):
        r = self.r
        kind, start, way, lane, v0, grp, pos = [], [], [], [], [], [], []
        g = 0
        for t0, e, t, forward in who:
            ia, ib, dens, wide, stairs = self.E[e]
            roll = r.uniform()
            k = WHEELCHAIR if roll < 0.015 else STAND if roll < 0.135 else BIKE if roll < 0.207 else SKATE if roll < 0.255 else (PHONE if r.uniform() < 0.15 else WALK)
            if stairs and k in (WHEELCHAIR, BIKE, SKATE):
                k = WALK
            if t0 > 0 and k == STAND:
                k = WALK
            A, B = self.xy[ia], self.xy[ib]
            d = (B - A) / max(np.hypot(*(B - A)), 1e-6)
            half = max(0.0, max(1.0, wide / 2) - 0.55)                               # lanes stay on the walkway, as wide as UH surveyed it
            n = 1
            if k == STAND:
                n = int(r.integers(2, 5))                                             # a knot of 2 to 4 people talking (agents.py)
            elif k in (WALK, PHONE) and r.uniform() < 0.4:
                n = int(r.integers(2, 4))                                             # walking together, side by side. Up to 70 % walk in groups on a busy street (Moussaïd et al. 2010); 40 % here, an assumption
            g += 1
            path = self._way(ib if forward else ia, ia if forward else ib, k)
            p0 = A + (B - A) * t
            base = r.uniform(-half, half) if k != STAND else 0.0
            if k != STAND and r.uniform() < 0.7:
                base = abs(base)                                                      # most keep to their right (an assumption for the US). Lanes: + is right of where they walk
            v = speeds(k, r)
            for m in range(n):
                if k == STAND:
                    a = 2 * math.pi * m / n + r.uniform(0, 1)
                    q = p0 + (0.45 + 0.10 * n) * np.array([math.cos(a), math.sin(a)])
                    ln = 0.0
                else:
                    ln = float(np.clip(base + (m - (n - 1) / 2) * 0.75, -half, half))
                    q = p0 + ln * np.array([d[1], -d[0]]) * (1 if forward else -1)
                if keep_out is not None and t0 == 0 and np.hypot(q[0] - keep_out[0], q[1] - keep_out[1]) < keep_out[2]:
                    continue
                kind.append(k), start.append(t0), way.append(path), lane.append(ln), v0.append(v * (1 + r.normal(0, 0.03))), grp.append(g), pos.append(q)
        self.n = n = len(kind)
        K = max([len(w) for w in way] + [1])
        self.kind, self.start = np.array(kind, np.int64), np.array(start)
        self.way = np.full((n, K, 2), np.nan)
        for i, w in enumerate(way):
            self.way[i, :len(w)] = w
        self.lane, self.v0, self.grp = np.array(lane), np.array(v0), np.array(grp, np.int64)
        self.p0 = np.array(pos).reshape(-1, 2)
        self.rad = RADIUS[self.kind] if n else np.zeros(0)
        self.react = REACT[self.kind] if n else np.zeros(0)
        self.phone = self.kind == PHONE

    def _way(self, a, prev, k, far=400.0):
        """The corners a person walks through: on along the network, never straight back, busier walkways more likely."""
        out, L = [self.xy[a]], 0.0
        for _ in range(60):
            opts = [(b, e) for b, e in self.adj.get(a, []) if b != prev and not (self.E[e][4] and k in (WHEELCHAIR, BIKE, SKATE))]
            if not opts or L > far:
                break
            w = np.array([self.E[e][2] + 0.5 for _, e in opts])
            b, e = opts[int(self.r.choice(len(opts), p=w / w.sum()))]
            L += float(np.hypot(*(self.xy[b] - self.xy[a])))
            prev, a = a, b
            out.append(self.xy[a])
        return out

    # ---- running it
    def settle(self, free, cell=0.05, ox=0.0, oy=0.0):
        """Nobody starts inside a wall: someone whose lane put them there moves to the middle of their walkway, or is left out."""
        nw, mw = free.shape
        def f(p):
            a, b = int((p[0] - ox) / cell), int((p[1] - oy) / cell)
            return free[a, b] if 0 <= a < nw and 0 <= b < mw else 99.0
        keep = np.ones(self.n, bool)
        for i in range(self.n):
            if f(self.p0[i]) >= self.rad[i]:
                continue
            w0 = self.way[i, 0]
            for t in np.linspace(0, 1, 11)[1:]:
                q = self.p0[i] + (w0 - self.p0[i]) * t * 0.5 if self.kind[i] != STAND else self.p0[i]
                if f(q) >= self.rad[i]:
                    self.p0[i] = q
                    break
            else:
                keep[i] = False
        self.start[~keep] = 1e9                                                       # never comes in

    def reset(self):
        n = self.n
        self.pos = np.where((self.start == 0)[:, None], self.p0, FAR) if n else np.zeros((0, 2))
        self.vel = np.zeros((n, 2))
        self.idx = np.zeros(n, np.int64)
        self.on = (self.start == 0)
        self.left = np.zeros(n, bool)                                                 # walked out: never comes back
        self.t = 0.0
        for i in np.nonzero(self.on)[0]:
            self._aim(i)

    def _aim(self, i):
        """Start them heading the way they walk, already at their speed."""
        w = self.way[i, 0]
        d = w - self.pos[i]
        if np.hypot(*d) > 1e-6 and self.kind[i] != STAND:
            self.vel[i] = d / np.hypot(*d) * self.v0[i]

    def step(self, rover=None, free=None, cell=0.05, ox=0.0, oy=0.0):
        """0.2 s. rover: (x, y, heading, speed, circle offsets, circle radius) or None. free: metres to the nearest wall, per cell."""
        if not self.n:
            return
        for _ in range(SUB):
            self.t += DT
            come = (~self.on) & (~self.left) & (self.start <= self.t) & (self.start > 0)
            for i in np.nonzero(come)[0]:
                self.on[i] = True
                self.pos[i] = self.p0[i]
                self._aim(i)
            if rover is None:
                rx = np.zeros((0, 2))
                rv = np.zeros(2)
                rr = 0.0
            else:
                x, y, th, v, circ, rr = rover
                rx = np.array([[x + c * math.cos(th), y + c * math.sin(th)] for c in circ])
                rv = np.array([v * math.cos(th), v * math.sin(th)])
            W = free if free is not None else np.full((1, 1), 99.0, np.float32)
            _move(self.pos, self.vel, self.idx, self.on, self.way, self.lane, self.v0, self.kind, self.grp, self.rad, self.react, rx, rv, rr, W, cell, ox, oy)
            x0, y0, x1, y1 = self.box
            out = (self.pos[:, 0] < x0 - 3) | (self.pos[:, 0] > x1 + 3) | (self.pos[:, 1] < y0 - 3) | (self.pos[:, 1] > y1 + 3)
            gone = self.on & ((self.idx < 0) | out)                                    # at the end of their way, or out of the world
            self.on[gone] = False
            self.left[gone] = True
            self.pos[gone] = FAR

    def plan_ahead(self, steps, free=None, cell=0.05, ox=0.0, oy=0.0):
        """Where everyone would be at every 0.2 s with no rover there: what the teacher is allowed to know."""
        self.reset()
        P = np.full((self.n, steps, 2), FAR, np.float32)
        for t in range(steps):
            P[:, t] = self.pos
            self.step(None, free, cell, ox, oy)
        self.reset()
        return P


@nb.njit(cache=True)                                                              # not fastmath: it assumes no NaN, and NaN marks where a way ends
def _move(pos, vel, idx, on, way, lane, v0, kind, grp, rad, react, rx, rv, rr, W, cell, ox, oy):
    n = len(pos)
    F = np.zeros((n, 2))
    nw, mw = W.shape
    for i in range(n):
        if not on[i]:
            continue
        px, py = pos[i, 0], pos[i, 1]
        if kind[i] == 5:                                                          # standing: stays put, steps back from the rover
            ex, ey = 0.0, 0.0
            F[i, 0], F[i, 1] = -vel[i, 0] / TAU, -vel[i, 1] / TAU
        else:
            # the corner they head for, moved sideways to their own lane
            k = idx[i]
            while True:
                tx, ty = way[i, k, 0], way[i, k, 1]
                if k + 1 < way.shape[1] and not math.isnan(way[i, k + 1, 0]):
                    nx_, ny_ = way[i, k + 1, 0] - tx, way[i, k + 1, 1] - ty
                else:
                    nx_, ny_ = tx - (way[i, k - 1, 0] if k > 0 else px), ty - (way[i, k - 1, 1] if k > 0 else py)
                L = math.hypot(nx_, ny_) + 1e-9
                gx, gy = tx - ny_ / L * lane[i] * -1.0, ty + nx_ / L * lane[i] * -1.0
                if math.hypot(gx - px, gy - py) < 1.2 and k + 1 < way.shape[1] and not math.isnan(way[i, k + 1, 0]):
                    k += 1
                    continue
                break
            idx[i] = k
            dx, dy = gx - px, gy - py
            d = math.hypot(dx, dy)
            if d < 0.6 and (k + 1 >= way.shape[1] or math.isnan(way[i, k + 1, 0])):
                idx[i] = -1                                                       # walked out of the world
                continue
            ex, ey = dx / (d + 1e-9), dy / (d + 1e-9)
            want = v0[i]
            # walking together: the one ahead slows, the one behind catches up
            for j in range(n):
                if j != i and on[j] and grp[j] == grp[i]:
                    a = (pos[j, 0] - px) * ex + (pos[j, 1] - py) * ey
                    if a > 0.4:
                        want = v0[i] * 1.15
                    elif a < -0.4:
                        want = min(want, v0[i] * 0.85)
            F[i, 0] = (want * ex - vel[i, 0]) / TAU
            F[i, 1] = (want * ey - vel[i, 1]) / TAU
        # other people: pushed from where the two would come closest
        for j in range(n):
            if j == i or not on[j]:
                continue
            qx, qy = pos[j, 0] - px, pos[j, 1] - py
            if abs(qx) > 7 or abs(qy) > 7:
                continue
            if grp[j] == grp[i] and kind[i] != 5:
                R = rad[i] + rad[j] - 0.15                                             # friends walk close
            else:
                R = rad[i] + rad[j] + 0.1
            f = _push(qx, qy, vel[j, 0] - vel[i, 0], vel[j, 1] - vel[i, 1], R, ex, ey, kind[i] == 5)
            F[i, 0] += f[0]
            F[i, 1] += f[1]
        # the rover, three circles moving together; a phone user only notices it close by
        for c in range(len(rx)):
            qx, qy = rx[c, 0] - px, rx[c, 1] - py
            dd = math.hypot(qx, qy)
            if dd > react[i] + rr:
                continue
            f = _push(qx, qy, rv[0] - vel[i, 0], rv[1] - vel[i, 1], rad[i] + rr + 0.15, ex, ey, kind[i] == 5)
            F[i, 0] += 1.3 * f[0]
            F[i, 1] += 1.3 * f[1]
        # walls, buildings, fences
        a, b = int((px - ox) / cell), int((py - oy) / cell)
        if 1 <= a < nw - 1 and 1 <= b < mw - 1:
            w = W[a, b]
            if w < 1.0:
                gx2 = (W[a + 1, b] - W[a - 1, b]) / (2 * cell)
                gy2 = (W[a, b + 1] - W[a, b - 1]) / (2 * cell)
                gl = math.hypot(gx2, gy2) + 1e-9
                m = A_W * math.exp(-(w - rad[i]) / B_W)
                F[i, 0] += m * gx2 / gl
                F[i, 1] += m * gy2 / gl
    for i in range(n):
        if not on[i] or idx[i] < 0:
            continue
        vel[i, 0] += F[i, 0] * DT
        vel[i, 1] += F[i, 1] * DT
        top = 0.6 if kind[i] == 5 else 1.3 * v0[i]
        s = math.hypot(vel[i, 0], vel[i, 1])
        if s > top:
            vel[i, 0] *= top / s
            vel[i, 1] *= top / s
        nx_, ny_ = pos[i, 0] + vel[i, 0] * DT, pos[i, 1] + vel[i, 1] * DT
        a, b = int((nx_ - ox) / cell), int((ny_ - oy) / cell)
        a0, b0 = int((pos[i, 0] - ox) / cell), int((pos[i, 1] - oy) / cell)
        here = W[a0, b0] if 0 <= a0 < nw and 0 <= b0 < mw else 99.0
        if 0 <= a < nw and 0 <= b < mw and W[a, b] < rad[i] * 0.5 and W[a, b] < here:   # would step deeper into a wall: slide along it instead
            if 1 <= a0 < nw - 1 and 1 <= b0 < mw - 1:
                gx2, gy2 = W[a0 + 1, b0] - W[a0 - 1, b0], W[a0, b0 + 1] - W[a0, b0 - 1]
                gl = math.hypot(gx2, gy2)
                if gl > 1e-9:
                    into = (vel[i, 0] * gx2 + vel[i, 1] * gy2) / gl
                    if into < 0:
                        vel[i, 0] -= into * gx2 / gl
                        vel[i, 1] -= into * gy2 / gl
            nx_, ny_ = pos[i, 0] + vel[i, 0] * DT, pos[i, 1] + vel[i, 1] * DT
            a, b = int((nx_ - ox) / cell), int((ny_ - oy) / cell)
            if 0 <= a < nw and 0 <= b < mw and W[a, b] < here and W[a, b] < rad[i] * 0.5:
                vel[i, 0] *= 0.2
                vel[i, 1] *= 0.2
                continue
        pos[i, 0], pos[i, 1] = nx_, ny_


@nb.njit(cache=True, fastmath=True)
def _push(qx, qy, dvx, dvy, R, ex, ey, standing):
    """qx, qy: where the other one is from me; dv: how they move relative to me; R: closest two bodies may be."""
    out = np.zeros(2)
    v2 = dvx * dvx + dvy * dvy
    t = 0.0
    if v2 > 1e-6:
        t = min(max(-(qx * dvx + qy * dvy) / v2, 0.0), HORIZON)
    cx, cy = qx + dvx * t, qy + dvy * t                                            # where they will be from me when closest
    d = math.hypot(cx, cy) + 1e-9
    now = math.hypot(qx, qy) + 1e-9
    m = A_P * math.exp(-(d - R) / B_P) / (1.0 + t)                                # a meeting far off pushes less
    m += 3.0 * math.exp(-(now - R) / 0.08)                                        # and nobody walks through anybody
    cosang = -(qx * ex + qy * ey) / now
    if not standing:
        m *= LAMBDA + (1 - LAMBDA) * (1 - cosang) / 2                             # people ahead count more than people behind
    out[0] = -cx / d * m
    out[1] = -cy / d * m
    return out
