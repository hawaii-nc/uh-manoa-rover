"""The slopes of a roof, from the lidar: which planes it is made of and where they meet.

A hip roof is four planes, a gable two, a lean-to one. The half-metre grid is good enough to say
which planes there are and how steep; it is far too coarse to say where a ridge runs. So the
planes are fitted to the cells, squared to the walls, and the ridges, hips and valleys are then
the lines in which those planes meet, which is exact.
"""

from __future__ import annotations

import math

import numpy as np
from scipy import ndimage
from shapely.geometry import LineString, Polygon
from shapely.ops import polygonize, unary_union

from .data import polys, raster_poly

FLAT_SLOPE = 0.06         # under 3.5 degrees a roof is flat, laid to drain
MIN_SLOPED = 0.40         # how much of a roof has to slope for it to be a sloped roof
OFF_M = 0.30              # a cell this near a plane belongs to it
MIN_PLANE_M2 = 9.0
STRIP_OFF_M = 0.35              # how far a ridge's top row of cells lies under the two sides' edge
MAX_SLOPE = 1.7


def _cells(poly, grids, inset: float):
    x0, y0, x1, y1 = poly.bounds
    r0, c0, rows, cols = grids.window(x0 - 1, y0 - 1, x1 + 1, y1 + 1)
    if rows < 3 or cols < 3:
        return None
    gx, gy = grids.x0 + c0 * grids.res, grids.y1 - r0 * grids.res
    h = grids.dsm[r0:r0 + rows, c0:c0 + cols].astype(float)
    core = poly.buffer(-inset)
    if core.is_empty:
        return None
    inside = raster_poly(core, gx, gy, grids.res, h.shape).astype(bool) & np.isfinite(h)
    x = gx + (np.arange(cols) + 0.5) * grids.res
    y = gy - (np.arange(rows) + 0.5) * grids.res
    return h, inside, *np.meshgrid(x, y)


def slopes(h, inside, res: float, reach: int = 2):
    """Each cell's own plane, `dz/dx, dz/dy` and how rough, from the cells round it."""
    n = 2 * reach + 1
    v = np.where(inside, h, np.nan)
    pad = np.pad(v, reach, constant_values=np.nan)
    win = np.lib.stride_tricks.sliding_window_view(pad, (n, n)).reshape(*h.shape, -1)
    off = (np.arange(n) - reach) * res
    ox, oy = np.meshgrid(off, -off)
    ox, oy = ox.ravel(), oy.ravel()
    ok = np.isfinite(win)
    k = ok.sum(-1)
    z = np.where(ok, win, 0.0)
    good = inside & (k >= 0.7 * n * n)
    mx, my, mz = ((ok * ox).sum(-1), (ok * oy).sum(-1), z.sum(-1))
    with np.errstate(all="ignore"):
        mx, my, mz = mx / k, my / k, mz / k
        sxx = (ok * ox ** 2).sum(-1) / k - mx ** 2
        syy = (ok * oy ** 2).sum(-1) / k - my ** 2
        sxy = (ok * ox * oy).sum(-1) / k - mx * my
        sxz, syz = (z * ox).sum(-1) / k - mx * mz, (z * oy).sum(-1) / k - my * mz
        det = sxx * syy - sxy ** 2
        gx, gy = (syy * sxz - sxy * syz) / det, (sxx * syz - sxy * sxz) / det
        miss = (z ** 2).sum(-1) / k - mz ** 2 - gx * sxz - gy * syz
    return gx, gy, np.sqrt(np.maximum(miss, 0)), good & np.isfinite(gx) & np.isfinite(gy)


def _walls(poly) -> list[float]:
    """Directions a roof's own outline runs in, radians, the longest first."""
    c = list(poly.exterior.coords)
    size: dict[int, float] = {}
    for a, b in zip(c[:-1], c[1:], strict=True):
        t = round(math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 90)
        size[t % 90] = size.get(t % 90, 0) + math.dist(a, b)
    best = sorted(size, key=lambda t: -size[t])
    return [math.radians(t) for t in best[:2]]


def sloped(poly, grids) -> bool:
    """Is this roof smooth and mostly on a slope, whatever its shape (a dome is)?"""
    got = _cells(poly, grids, 0.5)
    if got is None or got[1].sum() < 30:
        return False
    gx, gy, rough, good = slopes(got[0], got[1], grids.res)
    calm = good & (rough < 0.25) & (np.hypot(gx, gy) < MAX_SLOPE)
    return bool(calm.sum() > 0.5 * got[1].sum()
                and (np.hypot(gx, gy)[calm] > FLAT_SLOPE).mean() > MIN_SLOPED)


def drape(poly, grids, step: float = 2.0):
    """A curved roof as a net of points on the lidar surface: `(points, triangles)`."""
    from scipy.ndimage import median_filter
    from scipy.spatial import Delaunay
    from shapely import contains_xy

    got = _cells(poly, grids, 0.0)
    if got is None:
        return None
    h, inside, X, Y = got
    fill = np.where(inside, h, np.nan)
    med = np.nanmedian(fill)
    calm = median_filter(np.where(np.isfinite(fill), fill, med), 5)
    core = poly.buffer(-1.2)
    edge = [poly.exterior.interpolate(d) for d in np.arange(0, poly.exterior.length, step)]
    x0, y0, x1, y1 = poly.bounds

    mx, my = np.meshgrid(np.arange(x0, x1, step), np.arange(y0, y1, step))
    keep = contains_xy(core, mx.ravel(), my.ravel())
    pts = np.r_[[(p.x, p.y) for p in edge], np.c_[mx.ravel()[keep], my.ravel()[keep]]]
    # a rim point takes its height just inside, where the lidar is on the roof for certain
    c = np.array(poly.representative_point().coords[0])
    at = pts.copy()
    rim = len(edge)
    d = c - at[:rim]
    at[:rim] += d / np.maximum(np.hypot(*d.T), 1e-6)[:, None] * 1.2
    col = np.clip(((at[:, 0] - X[0, 0]) / grids.res + 0.5).astype(int), 0, h.shape[1] - 1)
    row = np.clip(((Y[0, 0] - at[:, 1]) / grids.res + 0.5).astype(int), 0, h.shape[0] - 1)
    tri = Delaunay(pts).simplices
    mid = pts[tri].mean(1)
    tri = tri[contains_xy(poly.buffer(0.02), mid[:, 0], mid[:, 1])]
    a, b, q = pts[tri[:, 0]], pts[tri[:, 1]], pts[tri[:, 2]]
    u, v = b - a, q - a
    back = u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0] < 0
    tri[back] = tri[back][:, ::-1]
    return np.c_[pts, calm[row, col]], tri


def fit(poly, grids, seed: int = 3) -> list[tuple] | None:
    """The planes `(a, b, c)`, `z = a x + b y + c`, of a sloped roof; None if it is flat."""
    got = _cells(poly, grids, 0.5)
    if got is None:
        return None
    h, inside, X, Y = got
    if inside.sum() < 30:
        return None
    gx, gy, rough, good = slopes(h, inside, grids.res)
    steep = np.hypot(gx, gy)
    calm = good & (rough < 0.25) & (steep < MAX_SLOPE)
    if calm.sum() < 0.35 * inside.sum():
        return None
    if (steep[calm] > FLAT_SLOPE).mean() < MIN_SLOPED:
        return None
    ox, oy = X[inside].mean(), Y[inside].mean()
    left = inside.copy()
    rng = np.random.default_rng(seed)
    planes = []
    total = inside.sum()
    while len(planes) < 14:
        pool = np.argwhere(left & calm)
        if len(pool) * grids.res ** 2 < MIN_PLANE_M2:
            break
        best, mine = 0, None
        for r, c in pool[rng.choice(len(pool), min(60, len(pool)), replace=False)]:
            a, b = gx[r, c], gy[r, c]
            z = h[r, c] + a * (X - X[r, c]) + b * (Y - Y[r, c])
            hit = left & (np.abs(h - z) < OFF_M)
            hit &= ~good | (np.hypot(gx - a, gy - b) < 0.2)
            if hit.sum() > best:
                best, mine = hit.sum(), hit
        if mine is None or best * grids.res ** 2 < MIN_PLANE_M2 or best < 0.03 * total:
            break
        for _ in range(3):                                      # fit, gather again, fit
            A = np.c_[X[mine] - ox, Y[mine] - oy, np.ones(mine.sum())]
            (a, b, c), *_ = np.linalg.lstsq(A, h[mine], rcond=None)
            z = a * (X - ox) + b * (Y - oy) + c
            mine = left & (np.abs(h - z) < OFF_M) & (~good | (np.hypot(gx - a, gy - b) < 0.25))
            if mine.sum() < 12:
                break
        if mine.sum() * grids.res ** 2 < MIN_PLANE_M2:
            left &= ~mine
            left[tuple(pool[0])] = False
            continue
        planes.append([a, b, c, int(mine.sum()), X[mine].mean() - ox, Y[mine].mean() - oy])
        left &= ~mine
    if not planes or sum(p[3] for p in planes) < 0.55 * total:
        return None
    planes = _square(planes, _walls(poly))
    planes = _needed(planes, h[inside], X[inside] - ox, Y[inside] - oy, grids.res)
    if len(planes) == 1 and math.hypot(*planes[0][:2]) < FLAT_SLOPE:
        return None
    return [(a, b, c - a * ox - b * oy) for a, b, c, *_ in planes]


def _needed(planes: list, z, x, y, res: float) -> list:
    """Drop a plane the others already explain: the smear along a ridge fits a level one."""
    while len(planes) > 1:
        err = np.abs(np.array([a * x + b * y + c - z for a, b, c, *_ in planes]))
        alone = []
        for i in range(len(planes)):
            rest = np.delete(err, i, axis=0).min(axis=0)
            alone.append(((rest - err[i] > 0.12) & (err[i] < OFF_M)).sum() * res ** 2)
        least = int(np.argmin(alone))
        if alone[least] >= 0.6 * MIN_PLANE_M2:
            break
        planes = planes[:least] + planes[least + 1:]
    return planes


def _square(planes: list, walls: list[float]) -> list:
    """Turn each plane to face square off a wall, and give near-equal pitches one pitch."""
    out = []
    for a, b, c, n, mx, my in planes:
        steep, turn = math.hypot(a, b), math.atan2(b, a)
        if steep < FLAT_SLOPE:
            a2 = b2 = 0.0
        else:
            quarter = math.pi / 2
            near = min((w + quarter * round((turn - w) / quarter) for w in walls),
                       key=lambda t: abs(t - turn), default=turn)
            if abs(near - turn) < math.radians(12):
                turn = near
            a2, b2 = steep * math.cos(turn), steep * math.sin(turn)
        out.append([a2, b2, c + (a - a2) * mx + (b - b2) * my, n, mx, my])
    done: list[tuple[float, float]] = []                       # (pitch, weight)
    for p in sorted(out, key=lambda q: -q[3]):
        steep = math.hypot(p[0], p[1])
        if steep < FLAT_SLOPE:
            continue
        same = next((v for v in done if abs(v[0] - steep) < 0.16 * v[0]), None)
        if same is None:
            done.append((steep, p[3]))
            continue
        k = same[0] / steep
        a, b = p[0] * k, p[1] * k
        p[2] += (p[0] - a) * p[4] + (p[1] - b) * p[5]
        p[0], p[1] = a, b
    return out


def height(planes, x, y):
    a = np.asarray(planes, float)
    return a[:, 0, None] * np.ravel(x) + a[:, 1, None] * np.ravel(y) + a[:, 2, None]


def facets(poly, planes, grids, cuts=()) -> list[tuple[Polygon, tuple]]:
    """Cut a roof's outline along the lines its planes meet in: `[(polygon, plane)]`.

    A cut that stops a hand short of the next one leaves two slopes as one piece, and the wrong
    plane is then carried across the other's roof: Hemenway Hall's rose 20 m that way. Where the
    lidar says so, the roof is cut again with longer lines, and the best cut is kept.
    """
    best = None
    for past in (4.0, 8.0, 16.0):
        got = _facets(poly, planes, grids, cuts, past)
        off = _astray(got, planes, grids)
        if best is None or off < best[0] - 1.0:
            best = (off, got)
        if best[0] < MIN_PLANE_M2:
            break
    return best[1]


def _astray(parts, planes, grids, gap: float = 1.0) -> float:
    """Square metres where a part's own plane misses the lidar and another one fits it."""
    area = 0.0
    for p, own in parts:
        got = _cells(p, grids, 0.3)
        if got is None:
            continue
        h, inside, X, Y = got
        z = h[inside]
        err = np.abs(height(planes, X[inside], Y[inside]) - z)
        mine = np.abs(own[0] * X[inside] + own[1] * Y[inside] + own[2] - z)
        area += float(((mine > gap) & (err.min(0) < OFF_M)).sum()) * grids.res ** 2
    return area


def _facets(poly, planes, grids, cuts, past: float) -> list[tuple[Polygon, tuple]]:
    """One cut, each line running `past` metres beyond the cells it was found by.

    Which plane is on top where is read off the lidar cells, so a valley and a ridge need no
    telling apart. A part no plane explains takes the plane nearest its cells. `cuts` are lines
    a roof may step along, where one floor stops and the next carries on.
    """
    if len(planes) == 1 and not cuts:
        return [(poly, planes[0])]
    got = _cells(poly, grids, 0.0)
    if got is None:
        return []
    h, inside, X, Y = got
    x0, y0, x1, y1 = poly.bounds
    far = math.hypot(x1 - x0, y1 - y0) + 5
    err = np.abs(height(planes, X, Y).reshape(len(planes), *h.shape) - h)
    # a cell no plane explains (a crown, a tank) says nothing about where the planes meet, and
    # a plane left with only scattered cells was never a side of this roof
    lab = _settle(np.where(inside & (err.min(0) < 1.5 * OFF_M), err.argmin(0), -1), len(planes))
    size = np.bincount(lab[lab >= 0], minlength=len(planes)) * grids.res ** 2
    for i in np.nonzero(size >= 0.6 * MIN_PLANE_M2)[0] if len(planes) > 2 else ():
        # A ridge between two rows of cells reads as a narrow flat roof: a strip that the sides
        # next to it explain nearly as well is not a side of its own.
        mine = lab == i
        if not ndimage.binary_erosion(mine, np.ones((3, 3)), iterations=2).any() \
                and np.percentile(np.delete(err, i, axis=0).min(0)[mine], 90) < STRIP_OFF_M:
            return _facets(poly, [p for k, p in enumerate(planes) if k != i], grids, cuts, past)
    if (size < 0.6 * MIN_PLANE_M2).any() and (size >= 0.6 * MIN_PLANE_M2).any():
        return _facets(poly, [p for p, s in zip(planes, size, strict=True)
                              if s >= 0.6 * MIN_PLANE_M2], grids, cuts, past)
    lines = [LineString(poly.exterior.coords), *[LineString(q.coords) for q in poly.interiors]]
    lines += [g for c in cuts for g in getattr(c, "geoms", [c]) if g.length > 0.5]
    mx, my = (x0 + x1) / 2, (y0 + y1) / 2
    for i in range(len(planes)):
        for j in range(i + 1, len(planes)):
            a, b, c = (planes[i][k] - planes[j][k] for k in range(3))
            size = math.hypot(a, b)
            lines += _steps(lab, i, j, X, Y, (a, b, c), _walls(poly))
            if size < 0.03:
                continue
            # the line a x + b y + c = 0, near the middle of the roof
            d = (a * mx + b * my + c) / size
            if abs(d) > far:
                continue
            px, py = mx - a / size * d, my - b / size * d
            ux, uy = -b / size, a / size
            s = (X - px) * ux + (Y - py) * uy
            off = np.abs((X - px) * a / size + (Y - py) * b / size)
            # only where both planes are really found on either side of it
            near = inside & (off < 1.3) & ((lab == i) | (lab == j))
            if near.sum() < 6:
                continue
            si, sj = s[near & (lab == i)], s[near & (lab == j)]
            if len(si) < 3 or len(sj) < 3:
                continue
            lo = max(np.percentile(si, 2), np.percentile(sj, 2)) - past
            hi = min(np.percentile(si, 98), np.percentile(sj, 98)) + past
            if hi - lo > 2.4:
                lines.append(LineString([(px + ux * lo, py + uy * lo),
                                         (px + ux * hi, py + uy * hi)]))
    found, unsure = [], []
    for part in polygonize(unary_union(lines)):
        inner = part.representative_point()
        if not poly.buffer(0.05).contains(inner) or part.area < 0.02:
            continue
        got = raster_poly(part, *_corner(X, Y, grids.res), grids.res, h.shape).astype(bool)
        got &= inside
        if got.sum() >= 3:
            gap = [np.median(err[i][got]) for i in range(len(planes))]
            k = int(np.argmin(gap))
            if gap[k] < 0.6 or part.area > 6.0:
                found.append((part, (k, bool(gap[k] < 0.6))))
                continue
        unsure.append(part)
    # a sliver too thin to read takes the plane of the neighbour it shares most edge with
    while unsure:
        def shared(p):
            return max(((p.buffer(0.02).intersection(q.exterior).length, k) for q, k in found),
                       default=(0.0, (0, True)))
        best = max(unsure, key=lambda p: shared(p)[0])
        unsure.remove(best)
        found.append((best, shared(best)[1]))
    # a part its plane misses (a low wing beside the slope) is not joined to one it fits
    joined = []
    for key in dict.fromkeys(k for _, k in found):
        for q in polys(unary_union([a.buffer(1e-4, join_style=2) for a, k in found
                                    if k == key])):
            joined.append((q, planes[key[0]]))
    return joined


def _settle(lab, count: int):
    """Each cell takes the label most of the cells round it have."""
    import cv2

    votes = np.stack([cv2.blur((lab == k).astype(np.float32), (5, 5)) for k in range(count)])
    best = votes.argmax(0)
    return np.where((lab >= 0) & (votes.max(0) > 0.2), best, lab)


def _steps(lab, i: int, j: int, X, Y, gap, walls) -> list:
    """The lines along which one plane stops and another starts higher or lower."""
    touch = np.zeros(lab.shape, bool)
    across = ((lab[:, :-1] == i) & (lab[:, 1:] == j)) | ((lab[:, :-1] == j) & (lab[:, 1:] == i))
    down = ((lab[:-1] == i) & (lab[1:] == j)) | ((lab[:-1] == j) & (lab[1:] == i))
    touch[:, :-1] |= across
    touch[:-1] |= down
    a, b, c = gap
    touch &= np.abs(a * X + b * Y + c) > 0.35               # they do not meet here
    if touch.sum() < 6:
        return []
    x, y = X[touch], Y[touch]
    best = None
    for w in [t + q for t in walls for q in (0.0, math.pi / 2)]:
        ux, uy = math.cos(w), math.sin(w)
        off = -uy * x + ux * y
        mid = np.median(off)
        on = np.abs(off - mid) < 0.6
        if on.any() and (best is None or on.sum() > best[0]):
            s = (ux * x + uy * y)[on]
            best = (on.sum(), ux, uy, mid, s.min() - 2.0, s.max() + 2.0)
    if best is None or best[0] < 6:
        return []
    _, ux, uy, mid, lo, hi = best
    return [LineString([(ux * lo - uy * mid, uy * lo + ux * mid),
                        (ux * hi - uy * mid, uy * hi + ux * mid)])]


def _corner(X, Y, res):
    return X[0, 0] - res / 2, Y[0, 0] + res / 2


def miss(parts, grids) -> float:
    """The typical gap between the lidar and the roof as cut, metres."""
    gaps = []
    for p, plane in parts:
        got = _cells(p, grids, 0.3)
        if got is None:
            continue
        h, inside, X, Y = got
        z = plane[0] * X[inside] + plane[1] * Y[inside] + plane[2]
        gaps.append(np.abs(h[inside] - z))
    v = np.concatenate(gaps) if gaps else np.zeros(0)
    return float(np.median(v)) if len(v) else math.inf
