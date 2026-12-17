"""Puts every wire on a 10 unit grid so that no two share a track, none runs through a part or a label, and all crossings are square.

Same idea as a circuit board router: each wire takes its cheapest path, wires that fight over a track pay more for it each round.
"""
import numpy as np
from numba import njit

G = 10


@njit(cache=True)
def search(W, H, cost, occH, occV, hisH, hisV, pres, sx, sy, tx, ty, bend, cross):
    n = W * H
    INF = 1e18
    dist = np.full(2 * n, INF)
    prev = np.full(2 * n, -1, np.int64)
    hk = np.empty(16 * n)
    hv = np.empty(16 * n, np.int64)
    size = 0

    def_h = 0
    for d in (0, 1):
        s = d * n + sy * W + sx
        dist[s] = 0.0
        hk[size] = abs(sx - tx) + abs(sy - ty)
        hv[size] = s
        size += 1
        i = size - 1
        while i > 0:
            p = (i - 1) // 2
            if hk[p] <= hk[i]:
                break
            hk[p], hk[i] = hk[i], hk[p]
            hv[p], hv[i] = hv[i], hv[p]
            i = p
    goal = -1
    while size > 0:
        k, s = hk[0], hv[0]
        size -= 1
        hk[0], hv[0] = hk[size], hv[size]
        i = 0
        while True:
            l = 2 * i + 1
            if l >= size:
                break
            r = l + 1
            m = r if r < size and hk[r] < hk[l] else l
            if hk[i] <= hk[m]:
                break
            hk[m], hk[i] = hk[i], hk[m]
            hv[m], hv[i] = hv[i], hv[m]
            i = m
        d = s // n
        c = s - d * n
        y = c // W
        x = c - y * W
        if k > dist[s] + abs(x - tx) + abs(y - ty) + 1e-6:
            continue
        if x == tx and y == ty:
            goal = s
            break
        for mv in range(3):
            if mv == 2:
                nx, ny, nd = x, y, 1 - d
                step = bend
            elif d == 0:
                nx, ny, nd = x + (1 if mv == 0 else -1), y, 0
                step = 1.0
            else:
                nx, ny, nd = x, y + (1 if mv == 0 else -1), 1
                step = 1.0
            if nx < 0 or ny < 0 or nx >= W or ny >= H:
                continue
            cc = cost[ny, nx]
            if cc < 0:
                continue
            end = (nx == tx and ny == ty) or (nx == sx and ny == sy)
            if not end:
                if nd == 0:
                    step += cc + (1.0 + hisH[ny, nx]) * pres * occH[ny, nx] + hisH[ny, nx] + (cross if occV[ny, nx] > 0 else 0.0)
                else:
                    step += cc + (1.0 + hisV[ny, nx]) * pres * occV[ny, nx] + hisV[ny, nx] + (cross if occH[ny, nx] > 0 else 0.0)
            ns = nd * n + ny * W + nx
            ndist = dist[s] + step
            if ndist < dist[ns] - 1e-9:
                dist[ns] = ndist
                prev[ns] = s
                if size >= hk.shape[0] - 1:
                    continue
                hk[size] = ndist + abs(nx - tx) + abs(ny - ty)
                hv[size] = ns
                size += 1
                i = size - 1
                while i > 0:
                    p = (i - 1) // 2
                    if hk[p] <= hk[i]:
                        break
                    hk[p], hk[i] = hk[i], hk[p]
                    hv[p], hv[i] = hv[i], hv[p]
                    i = p
    out = np.empty(2 * n, np.int64)
    m = 0
    while goal >= 0:
        out[m] = goal
        m += 1
        goal = prev[goal]
    return out[:m][::-1].copy()


class Router:
    def __init__(self, parts, size, margin_labels=(), radius=None, zones=()):
        self.W, self.H = size[0] // G + 1, size[1] // G + 1
        self.parts = {p.id: p for p in parts}
        self.names = [p.id for p in parts]
        self.radius = radius
        self.fixedH = np.zeros((self.H, self.W))
        self.fixedV = np.zeros((self.H, self.W))
        self.extra = list(margin_labels)
        self.border = np.zeros((self.H, self.W), bool)  # the outlines of the zones: cross them, do not run along them
        for x, y, w, h in zones:
            for yy in (y, y + h):
                self.border[yy // G, x // G:(x + w) // G + 1] = True
            for xx in (x, x + w):
                self.border[y // G:(y + h) // G + 1, xx // G] = True

    def grids(self, variant):
        own = np.full((self.H, self.W), -1, np.int32)
        near = np.zeros((self.H, self.W), np.int32)
        hard = np.zeros((self.H, self.W), bool)
        pin = np.full((self.H, self.W), -1, np.int32)
        self.pid = {}
        big = sorted(self.parts.values(), key=lambda p: -p.w * p.h)
        for p in big:
            if p.only and p.only != variant:
                continue
            i = self.names.index(p.id)
            y0, y1, x0, x1 = int(np.ceil(p.y / G)), int((p.y + p.h) // G), int(np.ceil(p.x / G)), int((p.x + p.w) // G)
            near[max(0, y0 - 1):y1 + 2, max(0, x0 - 1):x1 + 2] += 1
            own[y0:y1 + 1, x0:x1 + 1] = i
        for p in self.parts.values():
            if p.only and p.only != variant:
                continue
            for (x, y, w, h, _) in p.block:
                self._box(hard, x, y, w, h)
        for (x, y, w, h) in self.extra:
            self._box(hard, x, y, w, h)
        k = 0
        for p in self.parts.values():
            if p.only and p.only != variant:
                continue
            for n, q in p.pins.items():
                if q["only"] and q["only"] != variant:
                    continue
                self.pid[f"{p.id}.{n}"] = k
                cx, cy, r = q["x"] // G, q["y"] // G, self.radius.get(q["style"], 0)
                for yy in range(cy - r, cy + r + 1):
                    for xx in range(cx - r, cx + r + 1):
                        if 0 <= yy < self.H and 0 <= xx < self.W and (pin[yy, xx] < 0 or (yy, xx) == (cy, cx)):
                            pin[yy, xx] = k
                k += 1
        for p in self.parts.values():
            for n, q in p.pins.items():
                if f"{p.id}.{n}" in self.pid:
                    hard[q["y"] // G, q["x"] // G] = False
        return own, near, hard, pin

    def _box(self, g, x, y, w, h):
        pad = 4
        x0, x1 = int(np.ceil((x - pad) / G)), int((x + w + pad) // G)
        y0, y1 = int(np.ceil((y - pad) / G)), int((y + h + pad) // G)
        g[max(0, y0):y1 + 1, max(0, x0):x1 + 1] = True

    def route(self, wires, variant, rounds=60, log=print):
        own, near, hard, pin = self.grids(variant)
        H, W = self.H, self.W
        nets = []
        for w in wires:
            pa, pb = w["a"].split(".")[0], w["b"].split(".")[0]
            A, B = self.parts[pa].pins[w["a"].split(".", 1)[1]], self.parts[pb].pins[w["b"].split(".", 1)[1]]
            ia, ib = self.names.index(pa), self.names.index(pb)
            ka, kb = self.pid[w["a"]], self.pid[w["b"]]
            ok = ((own == -1) | (own == ia) | (own == ib)) & ~hard & ((pin == -1) | (pin == ka) | (pin == kb))
            cost = np.where(ok, 0.0, -1.0)
            cost[ok & (own == ia)] += self.parts[pa].own
            cost[ok & (own == ib) & (ia != ib)] += self.parts[pb].own
            cost[ok & (own == -1) & (near > 0)] += 0.8
            cost[ok & self.border] += 1.5
            nets.append((w["id"], cost, A["x"] // G, A["y"] // G, B["x"] // G, B["y"] // G))
        order = sorted(range(len(nets)), key=lambda i: abs(nets[i][2] - nets[i][4]) + abs(nets[i][3] - nets[i][5]))
        occH, occV = self.fixedH.copy() * 50, self.fixedV.copy() * 50
        hisH, hisV = np.zeros((H, W)), np.zeros((H, W))
        paths = {}

        def mark(i, s):
            _, _, sx, sy, tx, ty = nets[i]
            for st in paths[i]:
                d, c = divmod(int(st), W * H)
                y, x = divmod(c, W)
                if (x, y) in ((sx, sy), (tx, ty)):
                    continue
                (occH if d == 0 else occV)[y, x] += s
        pres = 0.6
        for it in range(rounds):
            for i in order:
                if i in paths:
                    mark(i, -1)
                _, cost, sx, sy, tx, ty = nets[i]
                p = search(W, H, cost, occH, occV, hisH, hisV, pres, sx, sy, tx, ty, 5.0, 4.0)
                if len(p) == 0:
                    raise SystemExit(f"no way through for {nets[i][0]} {wires[i]['a']} to {wires[i]['b']}")
                paths[i] = p
                mark(i, 1)
            over = int((occH > 1).sum() + (occV > 1).sum()) if not self.fixedH.any() else int(((occH > 1) & (occH != 50)).sum() + ((occV > 1) & (occV != 50)).sum())
            if it % 5 == 0 or over == 0:
                log(f"  round {it}: {over} shared cells")
            if over == 0:
                break
            hisH += (occH > 1) * 1.0
            hisV += (occV > 1) * 1.0
            pres = min(pres * 1.35, 400)
        out = {}
        for i, n in enumerate(nets):
            pts = []
            for st in paths[i]:
                c = int(st) % (W * H)
                y, x = divmod(c, W)
                if not pts or pts[-1] != (x * G, y * G):
                    pts.append((x * G, y * G))
            q = [pts[0]]
            for a, b, c in zip(pts, pts[1:], pts[2:]):
                if (b[0] - a[0], b[1] - a[1]) != (c[0] - b[0], c[1] - b[1]):
                    q.append(b)
            q.append(pts[-1])
            out[n[0]] = q
        self.last = (occH, occV)
        return out, over

    def freeze(self):
        self.fixedH, self.fixedV = (self.last[0] > 0).astype(float), (self.last[1] > 0).astype(float)
