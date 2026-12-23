"""The free-standing columns of a building lifted off the ground.

UH's sheets draw a square column with the thin pen, the one doors and furniture are drawn with,
and a column out under an upper floor touches no wall, so reading the walls misses it: the Art
Building's upper floor hung in the air. What tells a column from a table is that it has a twin
at every bay. A square counts only with others of its size in line with it along both of its own
directions, or in a long enough row.
"""

from __future__ import annotations

import math

import numpy as np
from shapely.geometry import Point, Polygon
from shapely.ops import unary_union

SMALL_FT, LARGE_FT = 0.9, 4.5
BAY_FT = 8.0                 # two columns are never nearer than this
ROW = 4                      # this many alike in one line, or a line each way


def _key(p) -> tuple[int, int]:
    return round(p[0] * 10), round(p[1] * 10)


def find_squares(segments, small: float = SMALL_FT, large: float = LARGE_FT) -> list[tuple]:
    """Every little square drawn on its own four strokes: `(x, y, side, degrees)`."""
    seg = np.asarray(segments, float).reshape(-1, 4)
    size = np.hypot(seg[:, 2] - seg[:, 0], seg[:, 3] - seg[:, 1])
    seg = seg[(size > small) & (size < large)]
    drawn: dict[tuple, set] = {}

    def near(k):
        return [(k[0] + i, k[1] + j) for i in (-1, 0, 1) for j in (-1, 0, 1)]

    for x0, y0, x1, y1 in seg:
        a, b = _key((x0, y0)), _key((x1, y1))
        drawn.setdefault(a, set()).add(b)
        drawn.setdefault(b, set()).add(a)

    def joined(p, q) -> bool:
        ends = set(near(_key(q)))
        return any(ends & drawn.get(k, set()) for k in near(_key(p)))

    out: dict[tuple, tuple] = {}
    for x0, y0, x1, y1 in seg:
        p, q = np.array([x0, y0]), np.array([x1, y1])
        d = q - p
        for up in (np.array([-d[1], d[0]]), np.array([d[1], -d[0]])):
            r, s = q + up, p + up
            if joined(q, r) and joined(r, s) and joined(s, p):
                x, y = (p + r) / 2
                turn = math.degrees(math.atan2(d[1], d[0])) % 90.0
                turn = turn - 90.0 if turn > 45.0 else turn
                out.setdefault((round(x * 2), round(y * 2)),
                               (float(x), float(y), float(np.hypot(*d)), float(turn)))
    return list(out.values())


def on_a_grid(squares) -> list[tuple]:
    """Those that repeat bay after bay, as columns do and furniture does not."""
    out = []
    for x, y, w, turn in squares:
        c, s = math.cos(math.radians(turn)), math.sin(math.radians(turn))
        along = across = 0
        for q in squares:
            dx, dy = q[0] - x, q[1] - y
            if abs(q[2] - w) > 0.15 or math.hypot(dx, dy) < BAY_FT \
                    or abs((q[3] - turn + 45.0) % 90.0 - 45.0) > 3.0:
                continue
            u, v = c * dx + s * dy, -s * dx + c * dy
            along += abs(v) < 0.5
            across += abs(u) < 0.5
        if (along and across and along + across >= ROW - 1) or max(along, across) >= ROW - 1:
            out.append((x, y, w, turn))
    return out


def shape(square) -> Polygon:
    x, y, w, turn = square
    c, s = math.cos(math.radians(turn)) * w / 2, math.sin(math.radians(turn)) * w / 2
    return Polygon([(x + c * u - s * v, y + s * u + c * v)
                    for u, v in ((-1, -1), (1, -1), (1, 1), (-1, 1))])


def clear_of_rooms(squares, rooms, taken=()) -> list[Polygon]:
    """The columns that show: not inside a room, and not one the wall pen has drawn already."""
    inner = unary_union(list(rooms)).buffer(-0.4) if rooms else Polygon()
    built = unary_union(list(taken)) if taken else Polygon()
    found = [(q, shape(q)) for q in squares]
    return [p for q, p in found if not inner.contains(Point(q[:2]))
            and (built.is_empty or p.intersection(built).area < 0.3 * p.area)]


def carried(floors: dict) -> dict[int, list[Polygon]]:
    """Of each floor's columns the ones with something over them or a floor round them: a
    sheet draws the grid on past the building's edge."""
    out = {}
    for n, f in floors.items():
        over = [p for m, g in floors.items() if m > n for p in g.slab]
        cover = unary_union([*over, *f.slab]).buffer(0.4)
        out[n] = [p for p in f.posts if cover.contains(p.centroid)]
    return out


def out_of_step(columns, turn: float, slack: float = 2.0) -> float:
    """How much of a building's column grid is off its own beat: 0 is every bay alike.

    A building drawn on two sheets carries one grid across the join. Holmes Hall's sheets were
    once joined half a bay out and still covered the surveyed outline, by 0.948 against 0.938;
    the columns, 9.14 m apart up to the join and 4.3 m across it, say which is right.
    `columns`: their centres in metres, `turn`: the plan's bearing in degrees. `slack` lets a
    sheet lie a metre or two out, which `drawing.line_up` mends; half a bay it cannot.
    """
    at = np.asarray(columns, float).reshape(-1, 2)
    if len(at) < 2 * ROW:
        return 0.0
    c, s = math.cos(math.radians(turn)), math.sin(math.radians(turn))
    at = np.round(np.c_[c * at[:, 0] + s * at[:, 1], -s * at[:, 0] + c * at[:, 1]], 2)
    off = 0.0
    for k in (0, 1):
        row = at[:, 1 - k]
        steps = []
        for y in row:                                    # the usual step to the next in line
            v = np.unique(np.round(at[np.abs(row - y) < 0.6, k], 1))
            steps += [d for d in np.diff(v) if d > BAY_FT * 0.3]
        if len(steps) < ROW:
            continue
        apart = at[:, k][:, None] - at[:, k][None]
        # a bay a centimetre out is a third of a metre out at the far end, so it is tuned
        off += min(1.0 - float((np.abs((apart + b / 2) % b - b / 2) < slack).mean(axis=0).max())
                   for b in float(np.median(steps)) * np.linspace(0.98, 1.02, 41))
    return off
