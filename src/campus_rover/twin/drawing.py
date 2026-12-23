"""Walls, windows, doors, piers and open floors, read off a floor plan's own line work.

`sheets.py` reads a page as pictures: enough for a floor's outline, not for what is in its
walls. The PDF holds more. UH's Space Inventory sheets are drawn by a building model, and
every one of the 142 uses its pens the same way:

- a cut wall, column or pier is drawn with the heaviest pen on the sheet (`wall_pen`: 1.2 pt
  on most, 0.6 pt on a parking structure or a dormitory exported at another setting)
- glass, mullions, railings and stair treads are thin lines
- a door is a leaf with the arc it swings through (`marks.find_doors`)
- a room is a coloured patch with its use printed on it, and a corridor a light grey one

So a gap in the thick line round a room is an opening, and what is drawn across the gap says
which kind: a door swing, thin parallel lines (glass), or nothing at all (a way through).

`read` turns that into one `Floor` per level, in world metres:

- `solid`   the rooms with walls round them, one polygon per block, each with its `runs`: what
            every stretch of its outside is, in order (`wall`, `glass`, `door`, `open`)
- `air`     floor with no wall between it and the open air: passages, galleries, undercrofts
- `piers`   columns, fins and free-standing walls, at their drawn shape
- `rails`   the edges of `air` that a thin line is drawn along
- `flights` runs of stair treads that stand in `air`

A plan cannot tell a railing from a glass wall: both are thin lines. That is the question
CLAUDE.md sends to a photograph, so `open_corridors` comes from the building's style sheet.
Where the drawing puts no line at all across a gap at least `WAY_THROUGH_FT` wide, nothing is
there to ask about, and the ground floor is open whatever the floors above do.

What comes out is a layout fitted from UH's drawing: it goes to the site's cache and is never
committed (see "Data sourcing rule" in CLAUDE.md).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import shapely
from shapely import affinity
from shapely.geometry import LineString, Point, Polygon, box
from shapely.geometry.polygon import orient
from shapely.ops import unary_union

from . import posts
from .data import polys

PX = 6                        # raster cells to a plan foot, for sorting out what is a room
PEN_SHARE = 0.08              # a pen that draws less of the sheet than this is not the wall pen
WALL_FT = 1.9                 # the thickest outside wall, room face to outer face
WAY_THROUGH_FT = 7.0          # a gap with nothing drawn across it: a way through, not an error
MIN_VOID_SF = 80.0            # a closed white patch smaller than this is wall, not a court
MIN_ROOM_SF = 25.0
PORCH_SF = 400.0              # the most floor a porch over a basement has
OUTDOOR_CODES = {"CORR", "STAIR", "STAIRS", "LOBBY", "EXTERNAL", "LANAI", "COURT", "PATIO"}
INDOOR_CODES = {"MECH", "ELEC", "TELE", "JAN", "CUST", "WOMEN", "MEN", "RR", "BATH", "ELEV",
                "PUBRSVC", "SHAFT", "STOR", "MACH", "DATA", "COMM"}


@dataclass
class Sheet:
    """One page in plan feet, y up."""

    thick: np.ndarray                       # (n, 4) segments
    thin: np.ndarray
    doors: list                             # as `marks.find_doors`
    rooms: np.ndarray                       # raster: 0 nothing, 1 a department's room, 2 grey
    origin: tuple                           # plan feet of the raster's top left corner
    labels: list = field(default_factory=list)      # (code, x, y)
    rounds: list = field(default_factory=list)      # (x, y, radius) of each circle drawn
    crosses: list = field(default_factory=list)     # as `find_crosses`
    squares: list = field(default_factory=list)     # as `posts.find_squares`


@dataclass
class Floor:
    level: int
    solid: list = field(default_factory=list)       # [(ring, runs)]
    air: list = field(default_factory=list)         # polygons, courts left as holes
    piers: list = field(default_factory=list)
    rails: list = field(default_factory=list)       # polylines
    flights: list = field(default_factory=list)     # (corner, along, across, treads)
    slab: list = field(default_factory=list)
    courts: list = field(default_factory=list)
    rounds: list = field(default_factory=list)      # (x, y, radius) of round columns outside
    crosses: list = field(default_factory=list)     # (x, y, width, arm, degrees) of the crosses
    posts: list = field(default_factory=list)       # square columns standing free: `posts.py`
    stats: dict = field(default_factory=dict)


# ----------------------------------------------------------------------------- one page
def find_rounds(segments, small: float = 0.45, large: float = 2.4,
                share: float = 0.45, longest: float = 1.2,
                bowl: float = 1.0) -> list[tuple[float, float, float]]:
    """The circles among a page's strokes: `(x, y, radius)` in plan feet.

    UH's PDFs hold an arc as a string of short straight strokes, each end rounded to the page's
    grid. Every bend where one stroke carries on into the next names a circle; where several name
    the same one it is fitted to all the strokes that lie along it, and kept if they go round at
    least `share` of it (a column half sunk in a wall is drawn as half a circle). One smaller
    than `bowl` has to go nearly all the way round: the front of a toilet is two thirds of a
    circle 0.55 to 0.9 ft in radius, and there are more of those than of thin columns. The dot a
    label's leader line ends in is not one either (`leader_dots`). Of rings drawn
    one inside the other the inner is the shaft of the column and the outer its base, unless the
    inner is only a pipe in it.
    """
    seg = np.asarray(segments, float).reshape(-1, 4)
    size = np.hypot(seg[:, 2] - seg[:, 0], seg[:, 3] - seg[:, 1])
    seg = seg[(size > 0.02) & (size < longest)]
    ends: dict[tuple, list] = {}
    for k, v in enumerate(seg):
        for at, far in ((v[:2], v[2:]), (v[2:], v[:2])):
            ends.setdefault((round(at[0] * 50), round(at[1] * 50)), []).append((k, at, far))
    votes: list[list] = []
    for met in ends.values():
        if not 2 <= len(met) <= 4:
            continue
        for i in range(len(met)):
            for j in range(i + 1, len(met)):
                (ka, b, a), (kb, _, c) = met[i], met[j]
                u, v = b - a, c - b
                turn = abs(math.atan2(u[0] * v[1] - u[1] * v[0], float(u @ v)))
                if ka == kb or not 0.6 * np.hypot(*v) < np.hypot(*u) < 1.7 * np.hypot(*v) \
                        or not 0.05 < turn < 0.9:
                    continue
                d = 2 * (a[0] * (b[1] - c[1]) + b[0] * (c[1] - a[1]) + c[0] * (a[1] - b[1]))
                q = [float(w @ w) for w in (a, b, c)]
                x = (q[0] * (b[1] - c[1]) + q[1] * (c[1] - a[1]) + q[2] * (a[1] - b[1])) / d
                y = (q[0] * (c[0] - b[0]) + q[1] * (a[0] - c[0]) + q[2] * (b[0] - a[0])) / d
                r = math.dist((x, y), a)
                if not 0.8 * small <= r <= 1.3 * large:
                    continue
                for w in votes:
                    x0, y0, r0 = (t / w[3] for t in w[:3])
                    if math.hypot(x0 - x, y0 - y) < 0.35 * r0 and abs(r0 - r) < 0.3 * r0:
                        w[:] = [w[0] + x, w[1] + y, w[2] + r, w[3] + 1]
                        break
                else:
                    votes.append([x, y, r, 1])
    mid = (seg[:, :2] + seg[:, 2:]) / 2
    along = seg[:, 2:] - seg[:, :2]
    whole = []
    for sx, sy, sr, n in votes:
        if n < 3:
            continue
        cx, cy, about = sx / n, sy / n, sr / n
        far = np.hypot(mid[:, 0] - cx, mid[:, 1] - cy)
        left = (far > 0.6 * about) & (far < 1.4 * about)
        for _ in range(3):                  # one centre can carry a shaft and its base
            if left.sum() < 5:
                break
            tight = np.abs(far[left][:, None] - far[left]) < 0.06 * about + 0.03
            x, y, r = cx, cy, float(far[left][tight.sum(axis=0).argmax()])
            for slack in (0.1, 0.06, 0.06):
                near = np.abs(np.hypot(mid[:, 0] - x, mid[:, 1] - y) - r) < slack * r + 0.03
                if near.sum() < 5:
                    break
                px, py = mid[near].T
                fit = np.linalg.lstsq(np.c_[2 * px, 2 * py, np.ones(len(px))],
                                      px ** 2 + py ** 2, rcond=None)[0]
                x, y = float(fit[0]), float(fit[1])
                r = math.sqrt(max(float(fit[2]) + x * x + y * y, 1e-9))
            used = near | (np.abs(far - r) < 0.06 * about + 0.03)
            if not (left & used).any():
                break
            left &= ~used
            if near.sum() < 5 or not small <= r <= large or math.dist((x, y), (cx, cy)) > 0.5 * r:
                continue
            out = mid[near] - (x, y)
            flat = np.abs((along[near] * out).sum(axis=1)) \
                < 0.35 * np.hypot(*along[near].T) * np.hypot(*out.T)
            turn = np.sort(np.degrees(np.arctan2(out[flat, 1], out[flat, 0])))
            if r <= bowl:
                gone = np.diff(np.r_[turn, turn[:1] + 360.0]).max(initial=360.0 * (len(turn) < 2))
                round_enough = gone < 55.0
            else:
                round_enough = len(np.unique(np.floor(turn / 20.0))) >= share * 18
            if round_enough:
                whole.append((x, y, r))
    kept: list[list[float]] = []
    for x, y, r in sorted(whole, key=lambda f: -f[2]):
        ring = next((o for o in kept if math.hypot(o[0] - x, o[1] - y) < 0.3), None)
        if ring is None:
            kept.append([x, y, r])
        elif r > 0.6 * ring[2]:
            ring[2] = r
    return [tuple(o) for o in kept]


def find_crosses(segments, small: float = 1.2, large: float = 8.0) -> list[tuple]:
    """The columns drawn as an upright cross: `(x, y, width, arm, degrees)` in plan feet.

    Twelve strokes that close on themselves, turning a right angle at every corner, the four
    ends of the arms as long as each other. Nothing else on a floor plan looks like that, so
    the pen they are drawn with does not matter (UH's tower columns carry the thin one).
    """
    seg = np.asarray(segments, float).reshape(-1, 4)
    size = np.hypot(seg[:, 2] - seg[:, 0], seg[:, 3] - seg[:, 1])
    seg = seg[(size > 0.15 * small) & (size < 0.6 * large)]
    seg = np.unique(np.round(seg, 3), axis=0)
    ends: dict[tuple, list] = {}
    for k, v in enumerate(seg):
        for at in (v[:2], v[2:]):
            ends.setdefault((round(at[0] * 20), round(at[1] * 20)), []).append(k)
    joined: dict[int, set] = {}
    for met in ends.values():
        if len(met) == 2 and met[0] != met[1]:
            joined.setdefault(met[0], set()).add(met[1])
            joined.setdefault(met[1], set()).add(met[0])
    out, seen = [], set()
    for first in joined:
        if first in seen:
            continue
        ring, last = [first], None
        while True:                               # round the outline, one stroke to the next
            nxt = [k for k in joined.get(ring[-1], ()) if k != last]
            if not nxt or nxt[0] == first or len(ring) > 12:
                break
            last = ring[-1]
            ring.append(nxt[0])
        seen.update(ring)
        if len(ring) != 12 or first not in joined.get(ring[-1], ()):
            continue
        s = seg[ring]
        d = s[:, 2:] - s[:, :2]
        long = np.hypot(d[:, 0], d[:, 1])
        turn = np.degrees(np.arctan2(d[:, 1], d[:, 0])) % 90.0
        turn = np.where(turn > 45.0, turn - 90.0, turn)
        if np.ptp(turn) > 4.0:
            continue
        a = math.radians(float(np.median(turn)))
        pts = np.vstack([s[:, :2], s[:, 2:]])
        u = pts @ np.array([math.cos(a), math.sin(a)])
        v = pts @ np.array([-math.sin(a), math.cos(a)])
        wide, tall = np.ptp(u), np.ptp(v)
        # the ends of the arms are the four strokes on the outline's own edges
        arm = [w for w, p, q in zip(long, s[:, :2], s[:, 2:], strict=True)
               for along, lo, hi in ((np.array([math.cos(a), math.sin(a)]), u.min(), u.max()),
                                     (np.array([-math.sin(a), math.cos(a)]), v.min(), v.max()))
               for edge in (lo, hi)
               if abs(p @ along - edge) < 0.05 and abs(q @ along - edge) < 0.05]
        if len(arm) != 4 or not small <= wide <= large or abs(wide - tall) > 0.15 * wide \
                or max(arm) - min(arm) > 0.15 * wide or not 0.15 < arm[0] / wide < 0.7:
            continue
        cu, cv = (u.min() + u.max()) / 2, (v.min() + v.max()) / 2
        out.append((float(cu * math.cos(a) - cv * math.sin(a)),
                    float(cu * math.sin(a) + cv * math.cos(a)),
                    float((wide + tall) / 2), float(np.mean(arm)), math.degrees(a)))
    return out


def leader_dots(rounds, segments, most: float = 0.8) -> list:
    """The circles a straight line runs out of the middle of: the dot at the end of the line
    that ties a label to its room. A column has walls and rails drawn up to its edge."""
    seg = np.asarray(segments, float).reshape(-1, 4)
    size = np.hypot(seg[:, 2] - seg[:, 0], seg[:, 3] - seg[:, 1])
    out = []
    for x, y, r in rounds:
        if r > most:
            continue
        long = seg[size > 2.0 * r]
        ends = np.minimum(np.hypot(long[:, 0] - x, long[:, 1] - y),
                          np.hypot(long[:, 2] - x, long[:, 3] - y))
        if (ends < 0.35 * r).any():
            out.append((x, y, r))
    return out


def wall_pen(lengths: dict[float, float]) -> float:
    """The pen that draws cut walls, from how much line each pen width draws.

    The heaviest pen that draws a fair share of the sheet: a title rule or a match line can
    be heavier, but there is little of it.
    """
    whole = sum(lengths.values())
    fair = [w for w, v in lengths.items() if v >= PEN_SHARE * whole]
    return max(fair) if fair else 1.2


def pens(doc, pages, viewport) -> dict[float, float]:      # pragma: no cover - needs a PDF
    """Points of black, undashed line that each pen width draws inside the frame."""
    out: dict[float, float] = {}
    for number in pages:
        page = doc[number]
        m = page.rotation_matrix
        for d in page.get_drawings():
            width, pen = round(d.get("width") or 0, 2), d.get("color")
            if pen is None or max(pen) > 0.35 or not 0.3 <= width <= 3.0 \
                    or (d.get("dashes") or "[] 0").replace(" ", "") != "[]0":
                continue
            r = d["rect"] * m
            if r.y0 < viewport[1] + 15 or r.y1 > viewport[3] - 20:      # the title rules
                continue
            for it in d["items"]:
                if it[0] == "l":
                    out[width] = out.get(width, 0.0) + math.dist(it[1], it[2])
                elif it[0] == "re":
                    out[width] = out.get(width, 0.0) + 2 * (it[1].width + it[1].height)
    return out


def real_doors(doors, rounds) -> list:
    """The doors that are not a round column's own arc, read as the swing of a leaf."""
    def on(d, x, y, r):
        return sum(math.hypot(d[k] - x, d[k + 1] - y) < 2.0 * r for k in (0, 2, 4)) >= 2

    return [d for d in doors if not any(on(d, *c) for c in rounds)]


def read_page(doc, number: int, ft_per_pt: float, viewport,
              thick_pt: float = 1.1) -> Sheet:              # pragma: no cover - needs a PDF
    """Read one page: pens from the vectors, rooms from the page drawn without its words."""
    import pymupdf

    from .marks import find_doors
    from .sheets import annotation_boxes, key_plan, smoothing

    page = doc[number]
    notes = annotation_boxes(page)
    key = key_plan(page)
    if key:                                # the thumbnail of the whole is not a small building
        notes = [*notes, tuple(v + d for v, d in zip(key[1], (-6, -6, 6, 6), strict=True))]
    ma, mb, mc, md, me, mf = page.rotation_matrix
    x0, y0, x1, y1 = viewport
    thick, thin, swings, fills = [], [], [], set()

    def upright(p):
        x, y = p[0], p[1]
        return ma * x + mc * y + me, mb * x + md * y + mf

    def ft(p):
        x, y = upright(p)
        return x * ft_per_pt, -y * ft_per_pt

    def inside(p):
        x, y = upright(p)
        return x0 <= x <= x1 and y0 <= y <= y1 and not any(
            b[0] <= x <= b[2] and b[1] <= y <= b[3] for b in notes)

    for d in page.get_drawings():
        fill, pen = d.get("fill"), d.get("color")
        if fill is not None and 0.2 < max(fill) and min(fill) < 0.985:
            fills.add(tuple(round(255 * v) for v in fill))
        if pen is None or max(pen) > 0.35:
            continue
        dashed = (d.get("dashes") or "[] 0").replace(" ", "") not in ("[]0", "")
        width = d.get("width") or 0
        if width > 3.0:                     # a match line
            continue
        into = thick if width >= 0.95 * thick_pt else thin
        for it in d["items"]:
            if it[0] == "l" and inside(it[1]) and inside(it[2]):
                seg = (*ft(it[1]), *ft(it[2]))
                swings.append(seg)
                if not dashed:
                    into.append(seg)
            elif it[0] == "c" and inside(it[1]) and inside(it[4]):
                p = np.array([[q.x, q.y] for q in it[1:5]])
                t = np.linspace(0, 1, 7)[:, None]
                run = ((1 - t) ** 3 * p[0] + 3 * (1 - t) ** 2 * t * p[1]
                       + 3 * (1 - t) * t ** 2 * p[2] + t ** 3 * p[3])
                run = [ft(tuple(q)) for q in run]
                segs = [(*a, *b) for a, b in zip(run[:-1], run[1:], strict=True)]
                swings += segs
                if not dashed:
                    into += segs
            elif it[0] == "re" and inside(it[1].tl) and inside(it[1].br):
                c = [ft(q) for q in (it[1].tl, it[1].tr, it[1].br, it[1].bl)]
                into += [(*a, *b) for a, b in zip(c, c[1:] + c[:1], strict=True)]

    labels = []
    for w in page.get_text("words"):
        q = ((w[0] + w[2]) / 2, (w[1] + w[3]) / 2)
        if inside(q) and w[4].isalpha() and w[4].isupper() and 2 < len(w[4]) < 10:
            labels.append((w[4], *ft(q)))

    # The words are taken off the page before it is drawn, or each would leave a hole in the
    # room it is printed on.
    import re

    for xref in page.get_contents():
        body = doc.xref_stream(xref)
        doc.update_stream(xref, re.sub(rb"\bBT\b.*?\bET\b", b"", body, flags=re.S))
    page = doc[number]
    zoom = PX * ft_per_pt
    with smoothing(0):                                    # a room's colour, not a blend of two
        pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), clip=pymupdf.Rect(viewport))
    img = np.frombuffer(pix.samples, np.uint8).reshape(pix.h, pix.w, pix.n)[:, :, :3].astype(int)
    rooms = np.zeros(img.shape[:2], np.uint8)
    for c in fills:
        grey = max(c) - min(c) <= 12 and max(c) > 220
        rooms[np.abs(img - np.array(c)).max(axis=2) <= 3] = 2 if grey else 1
    for b in notes:
        c0, c1 = (int((v - x0) * zoom) for v in (b[0], b[2]))
        r0, r1 = (int((v - y0) * zoom) for v in (b[1], b[3]))
        rooms[max(r0, 0):max(r1, 0), max(c0, 0):max(c1, 0)] = 0
    rounds = find_rounds(swings)
    dots = leader_dots(rounds, swings)
    rounds = [c for c in rounds if c not in dots]
    return Sheet(np.array(thick).reshape(-1, 4), np.array(thin).reshape(-1, 4),
                 real_doors(find_doors(swings), rounds), rooms, (pix.x / PX, -pix.y / PX),
                 labels, rounds, find_crosses(swings), posts.find_squares(swings))


# --------------------------------------------------------------------- a floor's raster

class Canvas:
    """All the sheet parts of one floor on one grid, in plan feet."""

    def __init__(self, bounds):
        x0, y0, x1, y1 = bounds
        self.x0, self.y1 = math.floor(x0) - 6.0, math.ceil(y1) + 6.0
        self.shape = (int((self.y1 - y0 + 6.0) * PX), int((x1 + 6.0 - self.x0) * PX))
        self.rooms = np.zeros(self.shape, np.uint8)
        self.thick, self.thin, self.swings = [], [], []
        self.doors, self.doorways, self.labels, self.rounds = [], [], [], []
        self.crosses: list = []
        self.squares: list = []

    def add(self, sheet: Sheet, shift, keep=None) -> None:
        """`keep`: the part of the page that is this floor, in the shifted frame."""
        dx, dy = shift
        r0 = int(round((self.y1 - (sheet.origin[1] + dy)) * PX))
        c0 = int(round((sheet.origin[0] + dx - self.x0) * PX))
        h, w = sheet.rooms.shape
        rr0, cc0 = max(r0, 0), max(c0, 0)
        rr1, cc1 = min(r0 + h, self.shape[0]), min(c0 + w, self.shape[1])
        if rr1 <= rr0 or cc1 <= cc0:
            return
        tile = sheet.rooms[rr0 - r0:rr1 - r0, cc0 - c0:cc1 - c0].copy()
        mask = None
        if keep is not None:
            mask = self.mask(keep)
            tile[mask[rr0:rr1, cc0:cc1] == 0] = 0
        here = self.rooms[rr0:rr1, cc0:cc1]
        here[tile > 0] = tile[tile > 0]
        move = np.array([dx, dy, dx, dy])

        def kept(seg):
            if keep is None or not len(seg):
                return seg
            mid = (seg[:, :2] + seg[:, 2:]) / 2
            return seg[shapely.contains_xy(keep, mid[:, 0], mid[:, 1])]

        self.thick.append(kept(sheet.thick + move))
        self.thin.append(kept(sheet.thin + move))
        thin = self.thin[-1]
        drop = swing_lines(thin, [tuple(v + (dx, dy)[k % 2] for k, v in enumerate(d))
                                  for d in sheet.doors])
        self.thin[-1] = thin[~drop]
        self.swings.append(thin[drop])
        for d in sheet.doors:
            d = tuple(v + (dx, dy)[k % 2] for k, v in enumerate(d))
            if keep is None or keep.contains(Point(d[0], d[1])):
                self.doors.append(d)
        near = None if keep is None else keep.buffer(6.0)      # columns stand clear of a wall
        for x, y, r in sheet.rounds:
            if near is None or near.contains(Point(x + dx, y + dy)):
                self.rounds.append((x + dx, y + dy, r))
        self.crosses += [(x + dx, y + dy, *size) for x, y, *size in sheet.crosses
                         if near is None or near.contains(Point(x + dx, y + dy))]
        wide = None if keep is None else keep.buffer(60.0)     # under a floor carried far out
        self.squares += [(x + dx, y + dy, *size) for x, y, *size in sheet.squares
                         if wide is None or wide.contains(Point(x + dx, y + dy))]
        for code, x, y in sheet.labels:
            if keep is None or keep.contains(Point(x + dx, y + dy)):
                self.labels.append((code, x + dx, y + dy))

    def cell(self, x, y):
        return (np.asarray(x) - self.x0) * PX, (self.y1 - np.asarray(y)) * PX

    def lines(self, seg, width: int = 1) -> np.ndarray:
        import cv2

        out = np.zeros(self.shape, np.uint8)
        if len(seg):
            c0, r0 = self.cell(seg[:, 0], seg[:, 1])
            c1, r1 = self.cell(seg[:, 2], seg[:, 3])
            pts = np.stack([np.stack([c0, r0], 1), np.stack([c1, r1], 1)], 1)
            cv2.polylines(out, list(np.round(pts).astype(np.int32)), False, 1, width)
        return out

    def mask(self, geom) -> np.ndarray:
        import cv2

        out = np.zeros(self.shape, np.uint8)
        for p in polys(geom):
            for ring, v in [(p.exterior, 1)] + [(h, 0) for h in p.interiors]:
                c, r = self.cell(*np.array(ring.coords)[:, :2].T)
                cv2.fillPoly(out, [np.round(np.stack([c, r], 1)).astype(np.int32)], v)
        return out

    def outline(self, mask, eps_ft: float) -> list:
        """Polygons of a mask, in plan feet, with their holes."""
        import cv2

        cnts, tree = cv2.findContours(mask, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
        if tree is None:
            return []

        def ring(k):
            c = cv2.approxPolyDP(cnts[k], eps_ft * PX, True)[:, 0, :].astype(float)
            return [(self.x0 + (a + 0.5) / PX, self.y1 - (b + 0.5) / PX) for a, b in c]

        out = []
        for k, (_, _, child, parent) in enumerate(tree[0]):
            if parent >= 0 or len(cnts[k]) < 4:
                continue
            shell = ring(k)
            if len(shell) < 3:
                continue
            holes = []
            while child >= 0:
                h = ring(child)
                if len(h) >= 3 and Polygon(h).area > MIN_ROOM_SF:
                    holes.append(h)
                child = tree[0][child][0]
            p = Polygon(shell, holes)
            out += polys(p if p.is_valid else p.buffer(0))
        return out


def swing_lines(seg: np.ndarray, doors) -> np.ndarray:
    """Which thin lines are a door's leaf or the arc it swings through.

    They are drawn in the room or corridor the door opens into, not in the wall, and left in
    they read as pieces of window standing out from it.
    """
    if not len(seg) or not len(doors):
        return np.zeros(len(seg), bool)
    drop = np.zeros(len(seg), bool)
    for d in doors:
        hinge, far, tip = np.array(d[0:2]), np.array(d[2:4]), np.array(d[4:6])
        r = float(np.hypot(*(far - hinge)))
        r0 = np.hypot(*(seg[:, :2] - hinge).T)
        r1 = np.hypot(*(seg[:, 2:] - hinge).T)
        arc = (np.abs(r0 - r) < 0.08 * r) & (np.abs(r1 - r) < 0.08 * r)
        size = np.hypot(*(seg[:, 2:] - seg[:, :2]).T)
        u = (tip - hinge) / max(float(np.hypot(*(tip - hinge))), 1e-6)
        n = np.array([-u[1], u[0]])
        o0, o1 = (seg[:, :2] - hinge) @ n, (seg[:, 2:] - hinge) @ n
        leaf = (np.abs(o0) < 0.3) & (np.abs(o1) < 0.3) & (r0 < 1.08 * r) & (r1 < 1.08 * r) \
            & ((seg[:, :2] - hinge) @ u > -0.3) & ((seg[:, 2:] - hinge) @ u > -0.3)
        drop |= (arc & (size < 0.7 * r)) | leaf
    return drop


def doubled(seg: np.ndarray, near=(0.08, 0.9), share: float = 0.5) -> np.ndarray:
    """The thin lines that run in pairs: glass or a railing. A joint in the paving is single."""
    if len(seg) < 2:
        return seg[:0]
    d = seg[:, 2:] - seg[:, :2]
    length = np.hypot(*d.T)
    keep = np.zeros(len(seg), bool)
    ok = length > 0.8
    ang = np.arctan2(d[:, 1], d[:, 0]) % math.pi
    idx = np.flatnonzero(ok)
    for i in idx:
        turn = np.abs((ang[idx] - ang[i] + math.pi / 2) % math.pi - math.pi / 2)
        same = idx[turn < 0.05]
        u = d[i] / length[i]
        rel0, rel1 = seg[same, :2] - seg[i, :2], seg[same, 2:] - seg[i, :2]
        off = np.abs(rel0 @ np.array([-u[1], u[0]]))
        lo = np.minimum(rel0 @ u, rel1 @ u).clip(0, length[i])
        hi = np.maximum(rel0 @ u, rel1 @ u).clip(0, length[i])
        near_by = (off > near[0]) & (off < near[1])
        if (hi - lo)[near_by].sum() > share * length[i]:
            keep[i] = True
    return seg[keep]


def whole_doorways(cv: Canvas, thick_mask) -> list[tuple]:
    """Each drawn door as the full opening it stands in: `(ax, ay, bx, by)`.

    One leaf of a pair is found and the other sometimes is not, and a leaf stops short of the
    jamb. From each end the opening is followed until it meets a cut wall, no further than
    another leaf and a bit.
    """
    out = []
    for d in cv.doors:
        a, b = np.array(d[0:2]), np.array(d[2:4])
        leaf = float(np.hypot(*(b - a)))
        u = (b - a) / max(leaf, 1e-6)
        ends = []
        for start, way, most in ((a, -u, 0.8), (b, u, 1.3 * leaf + 0.5)):
            end = start
            for k in range(1, int(most * PX) + 1):
                q = start + way * k / PX
                c, r = cv.cell(q[0], q[1])
                r, c = int(r), int(c)
                if not (0 <= r < cv.shape[0] and 0 <= c < cv.shape[1]):
                    break
                if thick_mask[r, c]:
                    end = q
                    break
            ends.append(end)
        out.append((*map(float, ends[0]), *map(float, ends[1])))
    return out


def mend(thick: np.ndarray, reach: float = 2.6) -> np.ndarray:
    """Short lines across the gaps a sheet leaves in its walls.

    Two ends that nothing else touches, a couple of feet apart, are one wall drawn in two
    strokes: Sakamaki Hall's stair towers have such a gap at each corner. Only the flood fill
    uses these; what a wall is made of is still read from the lines themselves.
    """
    if len(thick) < 2:
        return np.zeros((0, 4))
    from scipy.spatial import cKDTree

    ends = np.concatenate([thick[:, :2], thick[:, 2:]])
    owner = np.tile(np.arange(len(thick)), 2)
    # an end lying on another line's body is not loose
    loose = []
    a, d = thick[:, :2], thick[:, 2:] - thick[:, :2]
    size2 = np.maximum((d ** 2).sum(1), 1e-9)
    for i, e in enumerate(ends):
        t = np.clip(((e - a) * d).sum(1) / size2, 0, 1)
        gap = np.hypot(*(a + d * t[:, None] - e).T)
        gap[owner[i]] = np.inf
        if gap.min() > 0.3:
            loose.append(i)
    if len(loose) < 2:
        return np.zeros((0, 4))
    pts = ends[loose]
    out = []
    for i, j in cKDTree(pts).query_pairs(reach):
        if owner[loose[i]] != owner[loose[j]]:
            out.append([*pts[i], *pts[j]])
    return np.array(out).reshape(-1, 4)


def _grow(mask, through, steps: int) -> np.ndarray:
    """`mask` spread `steps` cells through the cells `through` allows."""
    import cv2

    k = np.ones((3, 3), np.uint8)
    out = mask.copy()
    for _ in range(steps):
        out = (cv2.dilate(out, k) & through) | mask
    return out


def _parts(mask, least: int = 1):
    import cv2

    n, lab, stat, _ = cv2.connectedComponentsWithStats(mask, connectivity=4)
    return lab, [i for i in range(1, n) if stat[i, cv2.CC_STAT_AREA] >= least], stat


def sort_floor(cv: Canvas, ground: bool, open_corridors: bool, porch: bool = False) -> dict:
    """Which cells of a floor are rooms, open floor, court and pier.

    `porch`: a floor over a basement that steps lead up to. A small patch with nothing drawn
    across its front is the porch there, not a corridor somebody forgot to close."""
    import cv2

    thick = np.concatenate(cv.thick) if cv.thick else np.zeros((0, 4))
    thin = np.concatenate(cv.thin) if cv.thin else np.zeros((0, 4))
    pair = doubled(thin)
    T = cv.lines(thick, 2) | cv.lines(mend(thick), 1)
    cv.doorways = whole_doorways(cv, T)
    door = np.array(cv.doorways).reshape(-1, 4)
    t = cv.lines(thin, 1)
    D = cv.lines(door, 2)
    P = cv.lines(pair, 1)
    room, grey = (cv.rooms == 1).astype(np.uint8), (cv.rooms == 2).astype(np.uint8)

    # a door's swing is drawn over the floor it opens on to, and is that floor
    if any(len(v) for v in cv.swings):
        over = (cv.lines(np.concatenate(cv.swings), 4) & (1 - T) & (1 - cv.lines(door, 3))
                & (1 - room) & (1 - grey)).astype(np.uint8)
        grey = _grow(grey, over, 4)
        room = _grow(room, over & (1 - grey), 4)

    # white: outside where it runs to the page edge, else a court, else the body of a wall
    shaft = stair_shafts(cv, thin, T | D)
    room, grey = room | shaft, grey & (1 - shaft)
    free = ((room | grey | T | t | D) == 0).astype(np.uint8)
    lab, ids, stat = _parts(free)
    edge = set(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]])))
    out, court, body = (np.zeros(cv.shape, np.uint8) for _ in range(3))
    big = cv2.morphologyEx(free, cv2.MORPH_OPEN, np.ones((5 * PX, 5 * PX), np.uint8))
    roomy = set(np.unique(lab[big > 0]))
    kind = np.zeros(len(stat), np.uint8)
    for i in ids:
        if i in edge:
            kind[i] = 1
        elif stat[i, cv2.CC_STAT_AREA] >= MIN_VOID_SF * PX * PX and i in roomy:
            kind[i] = 2
        else:
            kind[i] = 3
    k = kind[lab]
    out[k == 1], court[k == 2], body[k == 3] = 1, 1, 1
    beyond = out | court

    # the grey patches: a corridor is open where nothing solid stands between it and the air
    grey = (grey & (1 - T) & (1 - D)).astype(np.uint8)
    lab, ids, stat = _parts(grey & (1 - P), 8 * PX * PX)
    codes: dict[int, set] = {}
    for code, x, y in cv.labels:
        c, r = cv.cell(x, y)
        r, c = int(r), int(c)
        if 0 <= r < cv.shape[0] and 0 <= c < cv.shape[1]:
            near = lab[max(r - 4, 0):r + 5, max(c - 4, 0):c + 5]
            hit = near[near > 0]
            if len(hit):
                codes.setdefault(int(np.bincount(hit).argmax()), set()).add(code)
    steps = int(WALL_FT * PX) + 2
    rim = beyond & cv2.dilate(1 - beyond, np.ones((3, 3), np.uint8))
    air = np.zeros(cv.shape, np.uint8)
    facts = []
    for i in ids:
        x, y, w, h = stat[i, :4]
        pad = steps + 3
        win = (slice(max(y - pad, 0), y + h + pad), slice(max(x - pad, 0), x + w + pad))
        me = (lab[win] == i).astype(np.uint8)
        wall_free = 1 - (T[win] | D[win])
        across = _grow(me, wall_free & (1 - room[win]), steps) & rim[win]
        clear = _grow(me, wall_free & (1 - room[win]) & (1 - t[win]), steps) & rim[win]
        n_across, n_clear = across.sum() / PX, clear.sum() / PX
        said = codes.get(i, set())
        shut = bool(said & INDOOR_CODES) and not said & OUTDOOR_CODES
        small = stat[i, 4] < PORCH_SF * PX * PX
        way = n_clear >= WAY_THROUGH_FT and (ground or open_corridors or (porch and small))
        gallery = open_corridors and n_across >= WAY_THROUGH_FT
        is_air = not shut and (way or gallery)
        facts.append(dict(sf=round(stat[i, 4] / PX ** 2), codes=sorted(said),
                          across=round(n_across, 1), clear=round(n_clear, 1), air=is_air))
        if is_air:
            air[win] |= me
    indoor = room | (grey & (1 - air))
    # slivers the pair lines cut off, and floor between two pieces of open floor
    air = cv2.morphologyEx(air, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8)) & (1 - room) & (1 - T)
    small, ids2, st2 = _parts((grey & (1 - air)).astype(np.uint8))
    for i in ids2:
        if st2[i, cv2.CC_STAT_AREA] < 20 * PX * PX:
            x, y, w, h = st2[i, :4]
            win = (slice(max(y - 3, 0), y + h + 3), slice(max(x - 3, 0), x + w + 3))
            me = (small[win] == i).astype(np.uint8)
            ring = cv2.dilate(me, np.ones((5, 5), np.uint8)) & (1 - me)
            if (ring & air[win]).sum() > 0.4 * ring.sum():
                air[win] |= me
                indoor[win] &= 1 - me
    return dict(T=T, t=t, D=D, P=P, body=body, out=out, court=court, air=air, indoor=indoor,
                thick=thick, thin=thin, pair=pair, facts=facts)


def stair_shafts(cv: Canvas, thin, wall) -> np.ndarray:
    """Cells of the stairs that stand between walls: from outside, one closed shaft."""
    import cv2

    out = np.zeros(cv.shape, np.uint8)
    everywhere = [box(cv.x0, cv.y1 - cv.shape[0] / PX, cv.x0 + cv.shape[1] / PX, cv.y1)]
    zones = []
    for (x, y), (ax, ay), (wx, wy), _ in find_flights(thin, everywhere):
        run = math.hypot(ax, ay)
        e = (ax / run * 4.5, ay / run * 4.5)              # a landing at each end
        zones.append(Polygon([(x - e[0], y - e[1]), (x + ax + e[0], y + ay + e[1]),
                              (x + ax + e[0] + wx, y + ay + e[1] + wy),
                              (x - e[0] + wx, y - e[1] + wy)]).buffer(0.6, join_style=2))
    for zone in polys(unary_union(zones).buffer(0)) if zones else []:
        rect = zone.minimum_rotated_rectangle
        line = rect.exterior
        n = max(int(line.length * 2), 8)
        near = 0
        for k in range(n):                                # is there a wall just beside it?
            q = line.interpolate(k / n, normalized=True)
            c, r = cv.cell(q.x, q.y)
            r, c, w = int(r), int(c), int(2.2 * PX)
            near += bool(wall[max(r - w, 0):r + w + 1, max(c - w, 0):c + w + 1].any())
        if near < 0.7 * n:
            continue
        me = cv.mask(rect.buffer(1.0, join_style=2)) & (1 - wall)
        # only what the walls keep in: grown from the treads, never past the box
        got = _grow(cv.mask(zone.buffer(-1.2)) & (1 - wall), me, 6 * PX)
        whole = [q for q in cv.outline(cv2.morphologyEx(
            got, cv2.MORPH_CLOSE, np.ones((2 * PX, 2 * PX), np.uint8)), 0.3) if q.area > 40]
        for q in whole:
            full = q.minimum_rotated_rectangle
            out |= cv.mask(full if q.area > 0.7 * full.area else q)
    return out


def axes(thick: np.ndarray, least: float = 0.05) -> list[float]:
    """The directions (degrees, 0-180) a floor's walls run in, the commonest first."""
    if not len(thick):
        return [0.0, 90.0]
    d = thick[:, 2:] - thick[:, :2]
    size = np.hypot(*d.T)
    turn = np.degrees(np.arctan2(d[:, 1], d[:, 0])) % 180
    keep = size > 0.8
    hist = np.bincount(np.round(turn[keep]).astype(int) % 180, size[keep], 180)
    near = hist + np.roll(hist, 1) + np.roll(hist, -1)
    out: list[float] = []
    for k in np.argsort(-near):
        if near[k] < least * hist.sum():
            break
        if any(min(abs(k - v), 180 - abs(k - v)) < 8 for v in out):
            continue
        off = (turn - k + 90) % 180 - 90
        me = keep & (np.abs(off) < 1.6)
        out.append(float((k + np.average(off[me], weights=size[me])) % 180))
    return out or [0.0, 90.0]


def true_up(poly: Polygon, turns, ref=None, snap: float = 0.5) -> Polygon:
    """An outline traced off a raster, with its walls put back on straight lines.

    `turns` are the directions the sheet's walls run in; `ref` is the walls of the floor
    below, `(nx, ny, c, lo, hi)`: a wall within `snap` feet of one stands on it.
    """
    out = [_true_ring(list(ring.coords)[:-1], turns, ref, snap)
           for ring in (poly.exterior, *poly.interiors)]
    p = Polygon(out[0], out[1:])
    if not p.is_valid:
        p = p.buffer(0)
    if p.geom_type != "Polygon" or abs(p.area - poly.area) > 0.05 * poly.area + 6.0 \
            or p.symmetric_difference(poly).area > 0.6 * poly.length:
        return poly
    return p


def _true_ring(ring, turns, ref, snap):
    edges = []
    for a, b in zip(ring, ring[1:] + ring[:1], strict=True):
        d = (b[0] - a[0], b[1] - a[1])
        size = math.hypot(*d)
        if size < 1e-6:
            continue
        turn = math.degrees(math.atan2(d[1], d[0]))
        give = 5.0 if size > 5.0 else 14.0
        best = min(turns, key=lambda t: abs((turn - t + 90) % 180 - 90))
        if abs((turn - best + 90) % 180 - 90) <= give:
            sign = 1 if abs((turn - best + 180) % 360 - 180) < 90 else -1
            t = math.radians(best if sign > 0 else best + 180)
            u, on = (math.cos(t), math.sin(t)), True
        else:
            u, on = (d[0] / size, d[1] / size), False
        n = (u[1], -u[0])
        mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        edges.append(dict(u=u, n=n, c=mid[0] * n[0] + mid[1] * n[1], size=size, a=a, b=b, on=on))
    _drop_bumps(edges, snap)
    changed = True
    while changed and len(edges) > 4:
        changed = False
        for i in range(len(edges)):
            e, f = edges[i], edges[(i + 1) % len(edges)]
            if e["on"] and f["on"] and e["u"] == f["u"] and abs(e["c"] - f["c"]) < snap:
                size = e["size"] + f["size"]
                e.update(c=(e["c"] * e["size"] + f["c"] * f["size"]) / size, size=size, b=f["b"])
                edges.pop((i + 1) % len(edges))
                changed = True
                break
            short = min((e, f), key=lambda q: q["size"])
            if short["size"] < 0.7:
                k = edges.index(short)
                before, after = edges[k - 1], edges[(k + 1) % len(edges)]
                level = before["u"] == after["u"] and before["on"]
                if not level or abs(before["c"] - after["c"]) < snap:
                    edges.pop(k)
                    changed = True
                    break
    for e in edges:
        if ref is None or not len(ref) or not e["on"] or e["size"] < 2.0:
            continue
        s = sorted((e["a"][0] * e["u"][0] + e["a"][1] * e["u"][1],
                    e["b"][0] * e["u"][0] + e["b"][1] * e["u"][1]))
        same = (np.abs(ref[:, 0] * e["n"][0] + ref[:, 1] * e["n"][1]) > 0.999)
        if not same.any():
            continue
        q = ref[same]
        way = np.sign(q[:, 0] * e["n"][0] + q[:, 1] * e["n"][1])
        c = q[:, 2] * way
        lo, hi = np.where(way > 0, q[:, 3], -q[:, 4]), np.where(way > 0, q[:, 4], -q[:, 3])
        ok = (np.abs(c - e["c"]) < snap) & (np.minimum(hi, s[1]) - np.maximum(lo, s[0]) > 1.0)
        if ok.any():
            e["c"] = float(c[ok][np.argmin(np.abs(c[ok] - e["c"]))])
    out = []
    for e, f in zip(edges, edges[1:] + edges[:1], strict=True):
        cross = e["n"][0] * f["n"][1] - e["n"][1] * f["n"][0]
        if abs(cross) > 0.2:
            x = (e["c"] * f["n"][1] - f["c"] * e["n"][1]) / cross
            y = (e["n"][0] * f["c"] - f["n"][0] * e["c"]) / cross
            near = 2.5 if abs(cross) > 0.8 else 0.8          # a shallow corner makes a spike
            if min(math.dist((x, y), e["b"]), math.dist((x, y), f["a"])) < near:
                out.append((x, y))
                continue
        for q, v in ((e, e["b"]), (f, f["a"])):
            off = q["c"] - (v[0] * q["n"][0] + v[1] * q["n"][1])
            w = (v[0] + q["n"][0] * off, v[1] + q["n"][1] * off)
            if not out or math.dist(w, out[-1]) > 0.05:
                out.append(w)
    return out if len(out) >= 3 else ring


def _drop_bumps(edges: list, snap: float, wide: float = 7.0, deep: float = 1.7) -> None:
    """Take out what a door's swing or a column leaves on a wall that carries straight on."""
    i = 0
    while i < len(edges) and len(edges) > 5:
        e = edges[i]
        if e["on"]:
            for k in range(2, min(9, len(edges) - 2)):
                f = edges[(i + k) % len(edges)]
                if math.dist(e["b"], f["a"]) > wide:
                    break
                if not f["on"] or f["u"] != e["u"] or abs(f["c"] - e["c"]) > snap \
                        or max(e["size"], f["size"]) < 1.0:
                    continue
                between = [edges[(i + m) % len(edges)] for m in range(1, k)]
                out = max(abs(q["b"][0] * e["n"][0] + q["b"][1] * e["n"][1] - e["c"])
                          for q in between)
                swing = any(not q["on"] for q in between)       # a door's arc, 3 ft of it
                if out < (2 * deep if swing else deep):
                    size = e["size"] + f["size"]
                    e.update(c=(e["c"] * e["size"] + f["c"] * f["size"]) / size, size=size,
                             b=f["b"])
                    gone = {id(q) for q in [*between, f]}
                    edges[:] = [q for q in edges if id(q) not in gone]
                    i = edges.index(e) - 1
                    break
        i += 1


def wall_lines(rooms) -> np.ndarray:
    """The straight walls of a floor as `(nx, ny, c, lo, hi)`, for the floor above."""
    out = []
    for p in rooms:
        for ring in (p.exterior, *p.interiors):
            for a, b in zip(ring.coords[:-1], ring.coords[1:], strict=True):
                size = math.dist(a, b)
                if size < 2.0:
                    continue
                u = ((b[0] - a[0]) / size, (b[1] - a[1]) / size)
                n = (u[1], -u[0])
                s = sorted((a[0] * u[0] + a[1] * u[1], b[0] * u[0] + b[1] * u[1]))
                out.append([*n, a[0] * n[0] + a[1] * n[1], *s])
    return np.array(out).reshape(-1, 5)


def _tidy(poly: Polygon, narrow_ft: float) -> list:
    """Drop what sticks out narrower than `narrow_ft`, keeping square corners square."""
    b = narrow_ft / 2
    p = poly.buffer(-b, join_style=2, mitre_limit=8).buffer(b, join_style=2, mitre_limit=8)
    return [q for q in polys(p.simplify(0.12)) if q.area >= MIN_ROOM_SF]


def _stands_on(p: Polygon, below: Floor | None) -> Polygon:
    """The room below, where this one is the same room: shafts and towers run straight up."""
    for ring, _ in below.solid if below else []:
        q = Polygon(ring)
        if not q.is_valid or not q.exterior.is_ccw or not p.intersects(q):
            continue
        both = p.intersection(q).area / max(p.union(q).area, 1e-9)
        if both > (0.75 if p.area < 1200 and not p.interiors else 0.99):
            return Polygon(q.exterior, p.interiors) if p.interiors else q
    return p


def despike(p: Polygon, sharp: float = 35.0, most_sf: float = 20.0) -> Polygon:
    """The outline without the needles a stray line leaves: no wall turns back on itself."""
    def clean(ring):
        c = list(ring.coords)[:-1]
        k = 0
        while len(c) > 4 and k < len(c):
            a, b, d = c[k - 1], c[k], c[(k + 1) % len(c)]
            u, v = (a[0] - b[0], a[1] - b[1]), (d[0] - b[0], d[1] - b[1])
            turn = abs(math.degrees(math.atan2(u[0] * v[1] - u[1] * v[0],
                                               u[0] * v[0] + u[1] * v[1])))
            if turn < sharp and Polygon([a, b, d]).area < most_sf:
                del c[k]
                k = max(k - 2, 0)
            else:
                k += 1
        return c

    out = Polygon(clean(p.exterior), [clean(h) for h in p.interiors])
    return out if out.is_valid and out.area > 0.8 * p.area else p


def shape_floor(cv: Canvas, s: dict, below: Floor | None = None) -> dict:
    """Outlines of the rooms, the open floor and the piers, in plan feet."""
    import cv2

    turns = axes(s["thick"])
    ref = None if below is None else wall_lines([Polygon(q) for q, _ in below.solid])

    k3 = np.ones((3, 3), np.uint8)
    wallish = s["T"] | s["body"] | s["t"] | s["D"]
    solid = _grow(s["indoor"], (wallish & (1 - s["air"])).astype(np.uint8), int(WALL_FT * PX))
    solid = cv2.morphologyEx(solid, cv2.MORPH_CLOSE, np.ones((2 * PX + 1,) * 2, np.uint8))
    solid &= 1 - (s["air"] | s["court"] | s["out"])
    # fill what is enclosed by rooms: shafts, the space round a column
    lab, ids, stat = _parts((1 - solid).astype(np.uint8))
    for i in ids:
        if stat[i, cv2.CC_STAT_AREA] < MIN_VOID_SF * PX * PX:
            solid[lab == i] = 1
    rooms = [q for p in cv.outline(solid, 0.35) if p.area >= MIN_ROOM_SF
             for q in _tidy(p, 3.0)]
    rooms = [_stands_on(despike(true_up(p, turns, ref)), below) for p in rooms]
    inside = cv.mask(unary_union(rooms).buffer(0.25)) if rooms else np.zeros(cv.shape, np.uint8)

    # What is drawn with the wall pen outside the rooms: columns, fins, free-standing walls.
    # A closed shape's white middle belongs to it when the wall pen is most of its border.
    body = np.zeros(cv.shape, np.uint8)
    lab, ids, stat = _parts(s["body"])
    for i in ids:
        x, y, w, h = stat[i, :4]
        win = (slice(max(y - 2, 0), y + h + 2), slice(max(x - 2, 0), x + w + 2))
        me = (lab[win] == i).astype(np.uint8)
        ring = cv2.dilate(me, k3) & (1 - me)
        if (ring & s["T"][win]).sum() >= 0.55 * ring.sum():
            body[win] |= me
    free = ((s["T"] | body) & (1 - inside)).astype(np.uint8)
    piers = []
    for p in cv.outline(free, 0.12):
        # the pen is centred on the face, so half its width is outside the thing drawn
        p = p.buffer(-0.08, join_style=2)
        for q in polys(p):
            if q.area >= 0.3 and q.buffer(-0.12).area > 0:
                q = Polygon(q.exterior, [h for h in q.interiors if Polygon(h).area > 12.0])
                rect = q.minimum_rotated_rectangle
                q = rect if q.area > 0.8 * rect.area else q
                # a column runs straight up: where it stands on one, it is that one
                same = [w for w in (below.piers if below else [])
                        if w.intersection(q).area > 0.7 * max(w.area, q.area)]
                piers.append(same[0] if same else q)

    rail_band = cv2.dilate(s["air"], np.ones((2 * PX + 1,) * 2, np.uint8)) & (s["t"] | s["body"])
    floor = s["air"] | rail_band | ((s["T"] | body) & cv2.dilate(s["air"], k3, iterations=PX))
    floor = cv2.morphologyEx(floor, cv2.MORPH_CLOSE, np.ones((PX + 1,) * 2, np.uint8))
    floor &= 1 - (s["out"] | cv.mask(unary_union(rooms)) if rooms else s["out"])
    air = [true_up(q, turns) for p in cv.outline(floor & (1 - s["court"]), 0.3) if p.area > 15
           for q in polys(p.buffer(-0.4, join_style=2).buffer(0.4, join_style=2))
           if q.area > 15]
    courts = [q for p in cv.outline(s["court"], 0.35) for q in polys(p)
              if q.area >= MIN_VOID_SF]
    return dict(rooms=rooms, air=air, piers=piers, courts=courts)


# --------------------------------------------------------------- what is in each wall

def _along(seg, a, u, n, length, off, turn_deg: float = 12.0) -> list:
    """`(s0, s1)` of the segments that run beside an edge, `off` = (inside, outside) reach."""
    if not len(seg):
        return []
    d = seg[:, 2:] - seg[:, :2]
    size = np.hypot(*d.T)
    ok = size > 0.12
    par = np.zeros(len(seg), bool)
    par[ok] = np.abs(d[ok] @ np.asarray(n)) < math.sin(math.radians(turn_deg)) * size[ok]
    r0, r1 = seg[:, :2] - np.asarray(a), seg[:, 2:] - np.asarray(a)
    mid = ((r0 + r1) / 2) @ np.asarray(n)
    s0, s1 = r0 @ np.asarray(u), r1 @ np.asarray(u)
    lo, hi = np.minimum(s0, s1), np.maximum(s0, s1)
    hit = par & (mid > -off[0]) & (mid < off[1]) & (hi > 0) & (lo < length)
    return [(max(x, 0.0), min(y, length)) for x, y in zip(lo[hit], hi[hit], strict=True)]


def _merge(spans, gap: float = 0.0) -> list:
    out: list[list[float]] = []
    for lo, hi in sorted(spans):
        if out and lo - out[-1][1] <= gap:
            out[-1][1] = max(out[-1][1], hi)
        else:
            out.append([lo, hi])
    return [tuple(v) for v in out]


def _less(spans, cut) -> list:
    out = []
    for lo, hi in spans:
        at = lo
        for c0, c1 in cut:
            if c1 <= at or c0 >= hi:
                continue
            if c0 > at:
                out.append((at, c0))
            at = max(at, c1)
        if at < hi:
            out.append((at, hi))
    return out


def edge_runs(a, b, thick, thin, doors, wall_ft: float = WALL_FT) -> list[tuple]:
    """What one straight stretch of outside wall is made of: `[(kind, s0, s1, extra)]`.

    `a` to `b` with the room on the left. `extra` is, for glass, where its mullions stand.
    """
    length = math.dist(a, b)
    if length < 1e-6:
        return []
    u = ((b[0] - a[0]) / length, (b[1] - a[1]) / length)
    n = (u[1], -u[0])
    reach = (wall_ft + 0.5, 0.7)
    solid = _merge(_along(thick, a, u, n, length, reach), 0.25)
    # a cut line that runs into the wall is a partition or a pier: solid where it lands
    if len(thick):
        d = thick[:, 2:] - thick[:, :2]
        size = np.hypot(*d.T)
        r0, r1 = thick[:, :2] - np.asarray(a), thick[:, 2:] - np.asarray(a)
        o0, o1 = r0 @ np.asarray(n), r1 @ np.asarray(n)
        cross = (np.abs(d @ np.asarray(n)) > 0.8 * size) & (np.maximum(o0, o1) > -wall_ft) \
            & (np.minimum(o0, o1) < 0.7) & (size > 0.12)
        at = ((r0 + r1) / 2 @ np.asarray(u))[cross]
        at = np.sort(at[(at > -0.2) & (at < length + 0.2)])
    else:
        at = np.zeros(0)
    ways = []
    for d in doors:
        s = [((d[k] - a[0]) * u[0] + (d[k + 1] - a[1]) * u[1]) for k in (0, 2)]
        o = [((d[k] - a[0]) * n[0] + (d[k + 1] - a[1]) * n[1]) for k in (0, 2)]
        if max(o) < 1.2 and min(o) > -wall_ft - 0.9 and abs(s[0] - s[1]) > 1.4 \
                and -0.3 < min(s) and max(s) < length + 0.3:
            ways.append((max(min(s), 0.0), min(max(s), length)))
    ways = _merge(ways, 0.8)
    solid = _less(solid, ways)
    # the two faces of a pier are two cross lines a foot or so apart
    for p, q in zip(at[:-1], at[1:], strict=True):
        if 0.15 < q - p < 2.2 and not any(w0 < (p + q) / 2 < w1 for w0, w1 in ways):
            solid.append((p, q))
    solid = [w for w in _merge(solid, 0.3) if w[1] - w[0] > 0.12]
    glass = _less(_merge(_along(thin, a, u, n, length, reach), 0.7), _merge([*ways, *solid]))
    # a mullion drawn between two panes is part of the window, a pier is not
    bars = [w for w in solid if w[1] - w[0] < 0.75
            and any(abs(g[1] - w[0]) < 0.4 for g in glass)
            and any(abs(g[0] - w[1]) < 0.4 for g in glass)]
    solid = [w for w in solid if w not in bars]
    glass = _merge([*glass, *bars], 0.45)
    ticks = []
    if len(thin):
        d = thin[:, 2:] - thin[:, :2]
        size = np.hypot(*d.T)
        r0, r1 = thin[:, :2] - np.asarray(a), thin[:, 2:] - np.asarray(a)
        o = (r0 + r1) / 2 @ np.asarray(n)
        cross = (np.abs(d @ np.asarray(n)) > 0.95 * size) & (o > -wall_ft - 0.3) & (o < 0.6) \
            & (size > 0.12) & (size < 1.6)
        ticks = sorted(((r0 + r1) / 2 @ np.asarray(u))[cross])
    runs = [("wall", lo, hi, []) for lo, hi in solid] + [("door", lo, hi, []) for lo, hi in ways]
    for lo, hi in glass:
        if hi - lo < 0.9:
            runs.append(("wall", lo, hi, []))
            continue
        posts = [(w[0] + w[1]) / 2 for w in bars if lo < w[0] and w[1] < hi]
        for s in ticks:
            if lo + 0.5 < s < hi - 0.5 and all(abs(s - p) > 0.9 for p in posts):
                posts.append(s)
        runs.append(("glass", lo, hi, sorted(float(p) for p in posts)))
    runs.sort(key=lambda r: r[1])
    # nothing drawn: a sliver is wall, a wide one is a way through
    full, here = [], 0.0
    for kind, lo, hi, extra in [*runs, ("end", length, length, [])]:
        if lo - here > 1e-6:
            full.append(("open" if lo - here >= WAY_THROUGH_FT else "wall", here, lo, []))
        if kind != "end" and hi > max(lo, here):
            full.append((kind, max(lo, here), hi, extra))
        here = max(here, hi)
    out: list[tuple] = []
    for kind, lo, hi, extra in full:
        if out and out[-1][0] == kind and kind != "door":
            out[-1] = (kind, out[-1][1], hi, out[-1][3] + extra)
        else:
            out.append((kind, lo, hi, extra))
    return out


def find_flights(thin, air, pitch=(0.75, 1.25), wide=(2.5, 14.0), rooms=None) -> list:
    """Stairs in the open: parallel lines of one length, a tread apart.

    Each comes back as `(corner, along, across, treads)`: the first tread's one end, the
    vector to the last tread, the vector along a tread, and how many there are. With `rooms`,
    the steps outside the building are looked for too: a stair on the ground floor often runs
    down from a door on to the grass, over nothing the sheet fills in.
    """
    if not len(thin):
        return []
    if rooms:                               # the steps up to a main door are as wide as its porch
        wide = (wide[0], 45.0)
    d = thin[:, 2:] - thin[:, :2]
    size = np.hypot(*d.T)
    seg = thin[(size >= wide[0]) & (size <= wide[1])]
    if len(seg) < 4:
        return []
    zone = unary_union(air).buffer(2.0) if air else None
    if rooms:
        yard = unary_union([*rooms, *(air or [])])
        zone = yard.buffer(14.0).difference(unary_union(rooms).buffer(-0.3))
    if zone is None or zone.is_empty:
        return []
    mid = (seg[:, :2] + seg[:, 2:]) / 2
    seg = seg[shapely.contains_xy(zone, mid[:, 0], mid[:, 1])]
    flip = (seg[:, 2] < seg[:, 0] - 1e-6) | ((np.abs(seg[:, 2] - seg[:, 0]) < 1e-6)
                                            & (seg[:, 3] < seg[:, 1]))
    seg[flip] = seg[flip][:, [2, 3, 0, 1]]
    used = np.zeros(len(seg), bool)
    out = []
    for i in range(len(seg)):
        if used[i]:
            continue
        u = seg[i, 2:] - seg[i, :2]
        width = float(np.hypot(*u))
        u = u / width
        n = np.array([-u[1], u[0]])
        same = (np.abs(seg[:, :2] @ u - seg[i, :2] @ u) < 0.25) \
            & (np.abs(seg[:, 2:] @ u - seg[i, 2:] @ u) < 0.25) \
            & (np.abs((seg[:, 2:] - seg[:, :2]) @ n) < 0.05) & ~used
        at = np.sort(np.unique(np.round(seg[same, :2] @ n, 2)))
        if len(at) < 4:
            continue
        run, best = [at[0]], []
        for v in at[1:]:
            if pitch[0] <= v - run[-1] <= pitch[1]:
                run.append(v)
            elif v - run[-1] > pitch[1]:
                best = max(best, run, key=len)
                run = [v]
        best = max(best, run, key=len)
        if len(best) < 4:
            continue
        used |= same & (seg[:, :2] @ n >= best[0] - 0.1) & (seg[:, :2] @ n <= best[-1] + 0.1)
        foot = u * (seg[i, :2] @ u) + n * best[0]
        out.append((tuple(foot), tuple(n * (best[-1] - best[0])), tuple(u * width), len(best)))
    return out


def rail_lines(air, rooms, piers, thick, beyond_ok=None, near: float = 1.3) -> list:
    """The edges of open floor with nothing solid on them: where people need a railing."""
    if not air:
        return []
    keep_off = unary_union([p.buffer(near) for p in rooms]) if rooms else Polygon()
    posts = unary_union([p.buffer(0.2) for p in piers]) if piers else Polygon()
    out = []
    for p in air:
        for ring in [p.exterior, *p.interiors]:
            line = LineString(ring.coords).difference(keep_off).difference(posts)
            for g in getattr(line, "geoms", [line]):
                if g.is_empty or g.length < 2.0:
                    continue
                out.append([(float(x), float(y)) for x, y in g.coords])
    return out


# --------------------------------------------------------------------- one whole floor

def floor_from(cv: Canvas, level: int, ground: bool, open_corridors: bool,
               below: Floor | None = None, yard: bool | None = None) -> Floor:
    """Everything one floor has, still in plan feet. `below` is the floor it stands on; with
    `yard`, steps drawn outside the walls are read too (left out: on the ground floor only)."""
    yard = ground if yard is None else yard
    s = sort_floor(cv, ground, open_corridors, porch=yard)
    g = shape_floor(cv, s, below)
    f = Floor(level)
    f.air, f.piers, f.courts = g["air"], g["piers"], g["courts"]
    f.rounds = outside_rounds(cv.rounds, g["rooms"], [*g["rooms"], *g["air"], *g["piers"]])
    f.crosses = [c for c in cv.crosses if (*c[:2], c[2] / 2) in outside_rounds(
        [(*c[:2], c[2] / 2)], g["rooms"], [*g["rooms"], *g["air"], *g["piers"]])]
    # a round column is not also the lump the wall pen made of it
    f.piers = [p for p in f.piers if not any(
        p.distance(Point(x, y)) < 0.5 * r and p.area < 6.0 * r * r for x, y, r in f.rounds)]
    f.posts = posts.clear_of_rooms(posts.on_a_grid(cv.squares), g["rooms"], f.piers)
    tally = dict.fromkeys(("wall", "glass", "door", "open"), 0.0)
    for p in g["rooms"]:
        for ring in [orient(p, 1.0).exterior, *orient(p, 1.0).interiors]:
            c = list(ring.coords)
            runs = [edge_runs(a, b, s["thick"], s["thin"], cv.doorways)
                    for a, b in zip(c[:-1], c[1:], strict=True)]
            for edge in runs:
                for kind, lo, hi, _ in edge:
                    tally[kind] += hi - lo
            f.solid.append((c[:-1], runs))
    f.rails = rail_lines(g["air"], g["rooms"], g["piers"], s["thick"])
    f.flights = find_flights(s["thin"], g["air"],
                             rooms=g["rooms"] if yard else None)
    whole = unary_union([*g["rooms"], *g["air"]]).buffer(0.8, join_style=2)
    f.slab = [q for q in polys(whole.buffer(-0.8, join_style=2)) if q.area > MIN_ROOM_SF]
    f.stats = {**{k: round(v, 1) for k, v in tally.items()},
               "rooms_sf": round(sum(p.area for p in g["rooms"])),
               "air_sf": round(sum(p.area for p in g["air"])),
               "piers": len(f.piers), "doors_drawn": len(cv.doors), "corridors": s["facts"]}
    return f


def outside_rounds(rounds, rooms, built, reach: float = 6.0) -> list:
    """The circles that are columns seen from outside: a basin or a table is inside a room."""
    if not rounds or not built:
        return []
    inner, near = unary_union(rooms).buffer(-0.4), unary_union(built).buffer(reach)
    return [(x, y, r) for x, y, r in rounds
            if near.contains(Point(x, y)) and not inner.contains(Point(x, y))]


def to_world(f: Floor, pose, nudge=(0.0, 0.0)) -> Floor:
    """The floor turned, scaled and moved onto the ground. Runs become metres."""
    theta, tx, ty, k = pose
    c, s = math.cos(math.radians(theta)), math.sin(math.radians(theta))

    def pt(p):
        return (k * (c * p[0] - s * p[1]) + tx + nudge[0],
                k * (s * p[0] + c * p[1]) + ty + nudge[1])

    def vec(p):
        return k * (c * p[0] - s * p[1]), k * (s * p[0] + c * p[1])

    def poly(p):
        return Polygon([pt(q) for q in p.exterior.coords],
                       [[pt(q) for q in h.coords] for h in p.interiors])

    out = Floor(f.level, stats=f.stats)
    out.solid = [([pt(p) for p in ring],
                  [[(kind, lo * k, hi * k, [m * k for m in extra]) for kind, lo, hi, extra in e]
                   for e in runs]) for ring, runs in f.solid]
    out.air = [poly(p) for p in f.air]
    out.piers = [poly(p) for p in f.piers]
    out.courts = [poly(p) for p in f.courts]
    out.posts = [poly(p) for p in f.posts]
    out.rounds = [(*pt((x, y)), r * k) for x, y, r in f.rounds]
    out.crosses = [(*pt((x, y)), w * k, arm * k, turn + theta)
                   for x, y, w, arm, turn in f.crosses]
    out.slab = [poly(p) for p in f.slab]
    out.rails = [[pt(p) for p in line] for line in f.rails]
    out.flights = [(pt(a), vec(b), vec(w), n) for a, b, w, n in f.flights]
    return out


# ----------------------------------------------------------------- the whole building

REACH_FT = 4.0               # how far one floor's sheet is normally out,
FAR_FT = 16.0                # and how far to look when the match lies at the end of that


def line_up(ref: np.ndarray, seg: np.ndarray, reach: float = REACH_FT) -> tuple[float, float]:
    """How far to slide one floor's cut lines so that they fall on the floor below's.

    `stack.py` lines the floors up by their plates at 0.3 ft a cell. Columns and stair walls
    run straight up through a building, so the cut lines themselves settle the last foot.
    A match found at the very end of the reach is the slope of a better one further on
    (Kuykendall Hall's third sheet lies 2.6 m out), so the search goes on, and the better
    one has to be clearly better: a column bay is only 3 m or so.
    """
    import cv2

    if len(ref) < 10 or len(seg) < 10:
        return 0.0, 0.0
    x0, y0 = np.minimum(ref[:, :2].min(0), seg[:, :2].min(0)) - reach - 2
    x1, y1 = np.maximum(ref[:, :2].max(0), seg[:, :2].max(0)) + reach + 2
    cv = Canvas((x0, y0, x1, y1))
    a = cv2.GaussianBlur(cv.lines(ref, 2).astype(np.float32), (0, 0), 1.5)
    b = cv.lines(seg, 2).astype(np.float32)
    r = int(reach * PX)
    score = cv2.matchTemplate(cv2.copyMakeBorder(a, r, r, r, r, cv2.BORDER_CONSTANT), b,
                              cv2.TM_CCORR)
    still = float(score[r, r])
    _, best, _, (c, w) = cv2.minMaxLoc(score)
    near = (0.0, 0.0) if best < 1.03 * still else ((c - r) / PX, -(w - r) / PX)
    if reach < FAR_FT and max(map(abs, near)) > reach - 0.7:
        far = line_up(ref, seg, FAR_FT)
        if max(map(abs, far)) < FAR_FT - 0.7 \
                and _on_top(ref, seg, far) > 1.2 * _on_top(ref, seg, near):
            return far
    return near


def _on_top(ref: np.ndarray, seg: np.ndarray, move) -> float:
    """How much of one floor's cut lines falls on another's, to about 4 inches."""
    import cv2

    seg = seg + np.array([*move, *move])
    lo = np.minimum(ref[:, :2].min(0), seg[:, :2].min(0)) - 2
    hi = np.maximum(ref[:, 2:].max(0), seg[:, 2:].max(0)) + 2
    lo = np.minimum(lo, np.minimum(ref[:, 2:].min(0), seg[:, 2:].min(0)) - 2)
    hi = np.maximum(hi, np.maximum(ref[:, :2].max(0), seg[:, :2].max(0)) + 2)
    cv = Canvas((*lo, *hi))
    a = cv2.GaussianBlur(cv.lines(ref, 2).astype(np.float32), (0, 0), 1.5)
    return float((a * (cv.lines(seg, 2) > 0)).sum())


def read(pdf_path, out_dir, open_corridors: bool,
         lowest: int = 1) -> dict[int, Floor]:                             # pragma: no cover
    """Every level of one building, placed on the ground by the fit `build-twin` made.

    `lowest`: 0 to draw a basement that stands clear of the ground."""
    from pathlib import Path

    import pymupdf
    from shapely import wkt

    from .data import jload

    out_dir = Path(out_dir)
    meta = jload(out_dir / "pages.json")
    pages = {p["page"]: p for p in meta["pages"]}
    stacked = jload(out_dir / "levels.json")
    g = jload(out_dir / "georef.json")
    pose = [g["theta_deg"], g["tx"], g["ty"], g["scale_m_per_ft"]]
    loose = g.get("group_place") or {}
    doc = pymupdf.open(str(pdf_path))
    pen = wall_pen(pens(doc, [p for g in stacked["groups"].values() for p in g.values()],
                        meta["viewport"]))
    levels: dict[str, list] = {}
    for part, pages_of in stacked["groups"].items():
        for level, page in pages_of.items():
            if int(level) >= lowest:
                levels.setdefault(level, []).append((part, page))
    order = sorted(levels, key=int)
    floors: dict[int, Floor] = {}
    below = under = None
    for level in order:
        said = stacked["levels"].get(level) or {}
        parts = said.get("parts") or ({"": said["plate_wkt"]} if "plate_wkt" in said else {})
        sheets = []
        for part, page in levels[level]:
            shift = stacked["page_shift"][str(page)]
            extra = loose.get(part, {}).get("shift_ft", (0.0, 0.0))
            # one sheet of a set can be drawn with a lighter pen than the rest
            own = pens(doc, [page], meta["viewport"])
            sheets.append((read_page(doc, page, pages[page]["ftpt"], meta["viewport"],
                                     min(pen, wall_pen(own)) if own else pen),
                           (shift[0] + extra[0], shift[1] + extra[1]),
                           affinity.translate(wkt.loads(parts[part]), *extra).buffer(3.0)
                           if part in parts else None))
        lines = np.concatenate([sh.thick + np.array([*mv, *mv]) for sh, mv, _ in sheets])
        if not len(lines):
            continue
        slide = line_up(below, lines) if below is not None else (0.0, 0.0)
        # a floor can run on past its last cut wall: a deck, or a room behind glass
        ends = [(lines[:, [0, 2]].min(), lines[:, [1, 3]].min(),
                 lines[:, [0, 2]].max(), lines[:, [1, 3]].max())]
        ends += [p.buffer(-2.0).bounds for *_, p in sheets if p is not None]
        ends = np.array([e for e in ends if np.isfinite(e).all()])
        bounds = (*(ends[:, :2].min(axis=0) + slide), *(ends[:, 2:].max(axis=0) + slide))
        cv = Canvas(bounds)
        for sh, mv, keep in sheets:
            cv.add(sh, (mv[0] + slide[0], mv[1] + slide[1]),
                   None if keep is None else affinity.translate(keep, *slide))
        f = floor_from(cv, int(level), level == order[0], open_corridors, under,
                       yard=level in order[:2])
        f.stats["slide_ft"] = [round(v, 2) for v in slide]
        if not f.slab:                        # a roof sheet, or one with nothing on it
            continue
        under = f
        floors[int(level)] = to_world(f, pose, g.get("level_shift_m", {}).get(level, (0.0, 0.0)))
        below = lines + np.array([*slide, *slide])
    for n, kept in posts.carried(floors).items():
        floors[n].posts = kept
    return floors


def to_json(f: Floor) -> dict:
    """One floor as plain numbers, to a centimetre."""
    def pt(p):
        return [round(float(p[0]), 2), round(float(p[1]), 2)]

    def poly(p):
        return [[pt(q) for q in ring.coords[:-1]] for ring in (p.exterior, *p.interiors)]

    return dict(
        level=f.level,
        solid=[[[pt(p) for p in ring],
                [[[kind, round(float(lo), 2), round(float(hi), 2),
                   [round(float(m), 2) for m in extra]] for kind, lo, hi, extra in e]
                 for e in runs]] for ring, runs in f.solid],
        air=[poly(p) for p in f.air], piers=[poly(p) for p in f.piers],
        courts=[poly(p) for p in f.courts], slab=[poly(p) for p in f.slab],
        rounds=[[round(float(v), 2) for v in c] for c in f.rounds],
        crosses=[[round(float(v), 2) for v in c] for c in f.crosses],
        posts=[poly(p) for p in f.posts],
        rails=[[pt(p) for p in line] for line in f.rails],
        flights=[[pt(a), pt(b), pt(w), int(n)] for a, b, w, n in f.flights],
        stats={k: v for k, v in f.stats.items() if k != "corridors"})


def from_json(d: dict) -> Floor:
    def poly(rings):
        return Polygon(rings[0], rings[1:])

    return Floor(d["level"],
                 solid=[(ring, [[tuple(run) for run in e] for e in runs])
                        for ring, runs in d["solid"]],
                 air=[poly(p) for p in d["air"]], piers=[poly(p) for p in d["piers"]],
                 courts=[poly(p) for p in d["courts"]],
                 rounds=[tuple(c) for c in d.get("rounds", [])],
                 crosses=[tuple(c) for c in d.get("crosses", [])],
                 posts=[poly(p) for p in d.get("posts", [])],
                 slab=[poly(p) for p in d["slab"]],
                 rails=[[tuple(p) for p in line] for line in d["rails"]],
                 flights=[tuple(v) for v in d["flights"]], stats=d.get("stats", {}))
