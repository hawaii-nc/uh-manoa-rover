"""Palms: what sets one apart from another, and fronds that hang like fronds.

UH's survey names every palm on campus, and the names mean very different plants: a coconut
is one leaning trunk under a five-metre crown, a foxtail a grey column with a green neck, an
areca a thicket of thin canes that stops below the second floor. All of them used to be
one generic feather palm at whatever height the lidar read, so the bamboo palm in Holmes
Hall's courtyard, a two-metre clump, stood fifteen metres tall.

A frond here is a bent midrib with a ribbon folded down either side of it, because that is
what a frond is: seen from the end it is an upside-down V, and seen from the side the leaflets
hang. No free scan or photograph of a frond exists, so the leaflets are drawn (`leaf`), in the
olive the palms along Holmes Hall photograph as.

A fan palm holds each leaf out on a stalk about as long as its blade, and the crown is a ball.
The figures for loulu (*Pritchardia*) are off the Hawaiian native plant database and CTAHR's
forest tree guide: twenty to forty leaves, blades two to four feet long on two- to three-foot
stalks, split into as many as sixty or seventy segments.

Positions come from UH's tree survey, heights and crown widths from the lidar. The numbers in
`KINDS` -- how many fronds, how far they droop, how tall the kind ever grows -- are ordinary
horticulture, not measurements of UH's plants, and are here so a wrong one is easy to find.
"""

from __future__ import annotations

import functools
import io
import math
from dataclasses import dataclass

import numpy as np

from .assets import Asset, Primitive

# Read off UH's photographs of the palms at Holmes Hall and Sakamaki Hall (campus environments
# page; 1163_01, 1163_02, 1047_01): sunlit fronds sit at an olive near #6E6E4C, never a
# saturated green, and an old coconut's trunk near #8A7A6B.
LEAFLET = [(82, 98, 44), (96, 110, 50), (112, 122, 58), (128, 134, 70)]
RACHIS = (150, 148, 92)
TRUNK_BROWN, TRUNK_GREY = "#8A7A6B", "#8E8B84"
SHAFT_GREEN = (0.16, 0.25, 0.07)          # linear light
# A foxtail is darker and cooler than the coconuts, its neck a grey green: UH's own picture of
# the foxtails at Sakamaki Hall (map.hawaii.edu/images/MA/Plants/Wodyetia.20210814_SakamakiDH.jpg)
# has lit leaflets about (66, 85, 60).
FOXTAIL = [(54, 74, 48), (64, 85, 55), (74, 96, 60), (88, 106, 64)]
FOXTAIL_SHAFT = (0.12, 0.17, 0.09)        # linear light
NUT = (0.20, 0.20, 0.05)
CANE = (0.30, 0.30, 0.11)
STALK = (0.16, 0.19, 0.06)
# A Bismarck palm is grown for its colour, a waxy blue-grey: ordinary horticulture, like `KINDS`.
SILVER = [(120, 136, 126), (134, 150, 140), (148, 163, 154), (160, 172, 164)]


@dataclass(frozen=True)
class Palm:
    """One kind of palm, as far as its silhouette goes."""

    words: tuple[str, ...]                 # what its name has in it, common or scientific
    fronds: int = 14
    leaf: str = "palm_feather"             # the leaflet card: see `leaf`
    width: float = 0.34                    # across the leaflets, over the frond's length
    up: float = 75.0                       # degrees above level: the newest frond leaves here,
    down: float = -20.0                    # the oldest here,
    bend: float = 65.0                     # and each falls this much more by its tip
    fold: float = 32.0                     # how far the leaflets hang off the midrib
    shaft: float = 0.0                     # a smooth green neck, over the crown's radius
    nuts: int = 0
    canes: int = 1                         # more than one: a clump, not a tree
    trunk: str = TRUNK_GREY
    lean: float = 0.05                     # how far the top stands off the foot, over height
    crown_m: tuple[float, float] = (1.0, 7.5)     # crown radii this kind is ever seen with
    ceiling_m: float = 25.0                # taller than this is a reading of something else
    usual_m: float = 8.0                   # what it is drawn at when that happens
    neck: tuple = SHAFT_GREEN              # the neck's colour, linear light
    stalk: float = 0.0                     # a fan leaf's stalk, over stalk and blade together
    tips: float = 0.0                      # how far a fan's tips hang, over the blade's length


KINDS = {
    # Long fronds that arch over and end pointing at the ground, their leaflets hanging: the
    # owner's walk photographs 87_69 and 198_195.
    "coconut": Palm(("coconut", "niu", "cocos"), fronds=30, leaf="palm_coconut", width=0.46,
                    up=78, down=-48, bend=84, fold=50, nuts=7, trunk=TRUNK_BROWN, lean=0.16,
                    # Seven crowns in the campus environments picture of Holmes Hall, against
                    # the building's surveyed length, come to 3.3-3.8 m.
                    crown_m=(3.2, 7.7), ceiling_m=30, usual_m=15),
    "foxtail": Palm(("foxtail", "wodyetia"), fronds=10, leaf="palm_foxtail", width=0.30, up=70,
                    down=5, bend=75, fold=20, shaft=0.38, crown_m=(1.6, 3.2), ceiling_m=11,
                    usual_m=7, neck=FOXTAIL_SHAFT),
    "royal": Palm(("royal palm", "roystonea"), fronds=16, leaf="palm_plume", width=0.30,
                  up=80, down=-15, bend=60, fold=28, shaft=0.5, crown_m=(2.2, 5.4),
                  ceiling_m=28, usual_m=15),
    "veitchia": Palm(("joannis", "niusawa", "manila palm", "christmas palm", "veitchia"),
                     fronds=12, width=0.36, up=75, down=0, bend=80, fold=30, shaft=0.36,
                     crown_m=(1.4, 4.2), ceiling_m=25, usual_m=10),
    "date": Palm(("dwarf date", "roebelenii"), fronds=30, width=0.26, up=80, down=-30, bend=95,
                 fold=25, trunk=TRUNK_BROWN, crown_m=(0.8, 2.3), ceiling_m=3.6, usual_m=2.4),
    "areca": Palm(("areca palm", "golden cane", "dypsis lutescens", "cabada", "sugar-cane palm"),
                  canes=13, fronds=6, width=0.42, up=78, down=30, bend=88, fold=26,
                  crown_m=(1.0, 3.6), ceiling_m=8.0, usual_m=4.8),
    "macarthur": Palm(("macarthur", "hurricane palm", "ptychosperma", "sealing wax",
                       "fishtail palm"), canes=6, fronds=6, width=0.40, up=70, down=5, bend=70,
                      fold=20, crown_m=(0.9, 4.2), ceiling_m=9.0, usual_m=5.0),
    "lady": Palm(("bamboo palm", "lady palm", "rhapis"), canes=22, fronds=5, leaf="fan",
                 crown_m=(0.7, 3.0), ceiling_m=4.0, usual_m=2.4),
    # The fans. Pritchardia first: UH's "Nihoa", "Fiji" and "Lau" fan palms are all loulu.
    "loulu": Palm(("loulu", "nihoa", "fiji fan", "lau fan", "pritchardia"), fronds=30,
                  leaf="fan_green", up=82, down=-38, bend=16, stalk=0.46, tips=0.16,
                  crown_m=(1.3, 4.0), ceiling_m=14, usual_m=6),
    "bismarck": Palm(("bismarck",), fronds=22, leaf="fan_silver", up=80, down=-25, bend=10,
                     stalk=0.42, tips=0.06, crown_m=(1.8, 4.0), ceiling_m=16, usual_m=7),
    "fan": Palm(("fan palm", "washingtonia", "livistona"), fronds=34, leaf="fan_green", up=80,
                down=-52, bend=18, stalk=0.48, tips=0.34, trunk=TRUNK_BROWN,
                crown_m=(1.3, 4.0), ceiling_m=28, usual_m=9),
    # A feather palm the survey names and nothing above knows better.
    "feather": Palm((), fronds=16, up=75, down=-15, bend=70, crown_m=(0.9, 7.4),
                    ceiling_m=20, usual_m=8),
}


def palm_kind(species: str | None) -> str:
    """Which of `KINDS` a surveyed name is; "feather" when it is none of them."""
    name = (species or "").lower()
    for kind, palm in KINDS.items():
        if any(w in name for w in palm.words):
            return kind
    return "feather"


def believable(kind: str, height: float, radius: float) -> tuple[float, float, bool]:
    """(height, crown radius, whether the height was replaced) held to what the kind grows to.

    The lidar reads the top of whatever is over a point. Over a two-metre bamboo palm under
    a tree, or in a courtyard, that is the tree or the parapet, so a reading past the kind's
    own ceiling is dropped for its usual height rather than cut to the ceiling."""
    palm = KINDS[kind]
    replaced = height > palm.ceiling_m
    lo, hi = palm.crown_m
    return (palm.usual_m if replaced else height), min(max(radius, lo), hi), replaced


def crown_radius(rasters, x: float, y: float, top: float, reach: float = 4.5,
                 depth: float = 3.5) -> float | None:
    """Crown radius from the lidar: the disc with the same area as the returns that sit in
    the crown's own height band around the trunk.

    UH's `CANOPY_DIAMETER_M` is 2.41-2.45 m on 354 of its 3,414 trees, most of the palms among
    them: a default somebody keyed in, not a tape measure. The coconuts along Holmes Hall
    photograph at two to three times that, and the lidar agrees (median 5.8 m across)."""
    if getattr(rasters, "dsm_veg", None) is None:
        return None
    ground = float(rasters.ground_z(x, y))
    r, c = rasters.cell(x, y)
    n = int(math.ceil(reach / rasters.res))
    r0, c0 = max(r - n, 0), max(c - n, 0)
    win = rasters.dsm_veg[r0:r + n + 1, c0:c + n + 1] - ground
    rows, cols = np.mgrid[r0:r0 + win.shape[0], c0:c0 + win.shape[1]]
    near = np.hypot(rows - r, cols - c) * rasters.res <= reach
    band = np.isfinite(win) & (win > max(top - depth, 1.5)) & (win < top + 0.7) & near
    if band.sum() < 6:
        return None
    return math.sqrt(float(band.sum()) * rasters.res ** 2 / math.pi)


# ---- the leaflet cards --------------------------------------------------------------------

# leaflets a side, how far they lean toward the tip, bare stalk at the foot, leaflet thickness
CARDS = {"palm_coconut": (60, 0.72, 0.14, 0.0078), "palm_feather": (40, 0.55, 0.20, 0.0205),
         "palm_plume": (74, 0.38, 0.12, 0.0130), "palm_foxtail": (74, 0.38, 0.12, 0.0130)}
PLUMES = ("palm_plume", "palm_foxtail")          # leaflets all round the midrib


@functools.cache
def leaf(kind: str, height: int = 1024) -> bytes:
    """An RGBA frond card, foot at the bottom. The clear part carries the leaf's own colour,
    so a distant, shrunken copy fades to olive and not to a black outline."""
    from PIL import Image, ImageDraw

    if kind in FANS:
        return _fan_card(kind, height)
    n, lean, bare, thick = CARDS[kind]
    greens = FOXTAIL if kind == "palm_foxtail" else LEAFLET
    rng = np.random.default_rng(sum(map(ord, kind)))
    w, h = height // 4 * 2, height * 2
    img = Image.new("RGBA", (w, h), (*greens[1], 0))
    d = ImageDraw.Draw(img)
    mid = w / 2
    layers = 2 if kind in PLUMES else 1
    for layer in range(layers):
        for k in range(n):
            t = bare + (0.985 - bare) * (k + 0.5 * layer) / n
            y = h * (1 - t)
            # short at the foot, longest a third of the way out, short again at the tip
            f = (t - bare) / (1 - bare)
            grow = min(1.0, 0.55 + 1.6 * f) * (1 - 0.62 * max(f - 0.35, 0) / 0.65)
            for side in (-1, 1):
                size = mid * 0.97 * grow * rng.uniform(0.86, 1.0)
                rise = size * lean * rng.uniform(0.85, 1.2) * (1 + 0.9 * f)
                half = h * thick / 2 * rng.uniform(0.8, 1.15)
                col = greens[int(rng.integers(len(greens)))]
                j = int(rng.integers(-7, 8))
                fill = (col[0] + j, col[1] + j, max(col[2] + j, 0), 255)
                tip = (mid + side * size, y - rise)
                knee = (mid + side * size * 0.55, y - rise * 0.62)
                d.polygon([(mid, y + half), (knee[0], knee[1] + half), tip,
                           (knee[0], knee[1] - half), (mid, y - half)], fill=fill)
                if rng.random() < 0.25:                          # a dry tip
                    dry = (mid + side * size * 0.82, y - rise * 0.88)
                    d.polygon([(dry[0], dry[1] + half * 0.7), tip, (dry[0], dry[1] - half * 0.7)],
                              fill=(150, 130, 84, 255))
    d.polygon([(mid - w * 0.022, h), (mid + w * 0.022, h), (mid + 2, h * 0.02),
               (mid - 2, h * 0.02)], fill=(*RACHIS, 255))
    out = img.resize((w // 2, h // 2), Image.LANCZOS)
    px = np.array(out)
    solid = px[..., 3] > 100
    px[~solid] = (*greens[1], 0)                    # shrinking the drawing turned these black
    px[solid, 3] = 255
    out = Image.fromarray(px)
    buf = io.BytesIO()
    out.save(buf, "PNG", optimize=True)
    return buf.getvalue()


# segments, how much of the circle they fill (degrees either side of the midrib), how far out
# they are joined, and their colours
FANS = {"fan_green": (58, 138.0, 0.52, LEAFLET), "fan_silver": (46, 150.0, 0.58, SILVER)}
FAN_HUB = 0.44                             # where the stalk meets the card, up from its foot


def _fan_card(kind: str, size: int) -> bytes:
    """A pleated fan, its hub at (0.5, `FAN_HUB`): joined segments that part into fingers.

    A fan is folded like paper, so one side of every pleat is lit and the other is not. At the
    size a leaf has on camera that striping is what says "fan" and not "disc"."""
    from PIL import Image, ImageDraw

    n, spread, joined, colours = FANS[kind]
    rng = np.random.default_rng(sum(map(ord, kind)))
    s = size * 2
    img = Image.new("RGBA", (s, s), (*colours[1], 0))
    d = ImageDraw.Draw(img)
    step = math.radians(2 * spread / n)

    def at(a, r):
        return s * (0.5 + 0.5 * r * math.sin(a)), s * (1 - FAN_HUB - 0.5 * r * math.cos(a))

    for k in range(n):
        a = math.radians(-spread) + (k + 0.5) * step
        long = (0.80 + 0.17 * math.cos(a * 0.75)) * rng.uniform(0.95, 1.0)   # longest in front
        base = np.array(colours[int(rng.integers(len(colours)))], float) + rng.uniform(-6, 6)
        for side, light in ((-1, 0.80), (1, 1.10)):
            fill = (*(int(min(max(c * light, 0), 255)) for c in base), 255)
            edge = a + side * step * 0.52
            d.polygon([at(a, 0.0), at(edge, joined * long), at(a + side * step * 0.30, 0.8 * long),
                       at(a, long), at(a, joined * long)], fill=fill)
        if rng.random() < 0.3:                                   # a dry tip
            d.polygon([at(a - step * 0.2, 0.88 * long), at(a, long),
                       at(a + step * 0.2, 0.88 * long)], fill=(150, 130, 84, 255))
    px = np.array(img.resize((size, size), Image.LANCZOS))
    solid = px[..., 3] > 100
    px[~solid] = (*colours[1], 0)
    px[solid, 3] = 255
    buf = io.BytesIO()
    Image.fromarray(px).save(buf, "PNG", optimize=True)
    return buf.getvalue()


# ---- geometry -------------------------------------------------------------------------------

UP = np.array([0.0, 0.0, 1.0])


class _Mesh:
    def __init__(self) -> None:
        self.v: list = []
        self.uv: list = []
        self.f: list = []

    def rows(self, rows: list, us, vs) -> None:
        """A sheet from rows of points, `us` across and `vs` along."""
        base, n = len(self.v), len(us)
        for row, t in zip(rows, vs, strict=True):
            self.v.extend(row)
            self.uv.extend((u, t) for u in us)
        for k in range(len(rows) - 1):
            for i in range(n - 1):
                a = base + k * n + i
                self.f += [(a, a + 1, a + n + 1), (a, a + n + 1, a + n)]

    def tube(self, pts, radii, seg: int = 7) -> None:
        from .vegetation import trunk_tube

        v, f = trunk_tube(pts, radii, seg)
        base = len(self.v)
        self.v.extend(map(tuple, v))
        self.uv.extend([(0.0, 0.0)] * len(v))
        self.f.extend((a + base, b + base, c + base) for a, b, c in f)

    def leaves(self, png: bytes) -> Primitive:
        return Primitive(np.asarray(self.v, float), np.asarray(self.f, np.int64),
                         np.asarray(self.uv, float), (1.0, 1.0, 1.0), png, alpha=True)

    def solid(self, color) -> Primitive:
        return Primitive(np.asarray(self.v, float), np.asarray(self.f, np.int64), None, color)


def frond(mesh: _Mesh, foot, azimuth: float, elevation: float, length: float, palm: Palm,
          rng, lod: int = 0) -> np.ndarray:
    """One frond from `foot`: leaves at `elevation`, falls by `palm.bend` along its length,
    leaflets folded down off the midrib. Returns the midrib's points."""
    n = 7 if lod == 0 else 4
    out = np.array([math.cos(azimuth), math.sin(azimuth), 0.0])
    side = np.array([-out[1], out[0], 0.0])
    bend = math.radians(palm.bend) * rng.uniform(0.8, 1.15)
    roll = rng.uniform(-0.35, 0.35)                  # no frond hangs quite level
    p = np.asarray(foot, float)
    spine, across, down = [], [], []
    for k in range(n + 1):
        t = k / n
        el = elevation - bend * t ** 1.4
        along = out * math.cos(el) + UP * math.sin(el)
        over = -out * math.sin(el) + UP * math.cos(el)
        twist = roll * t
        across.append(side * math.cos(twist) + over * math.sin(twist))
        down.append(-(over * math.cos(twist) - side * math.sin(twist)))
        spine.append(p.copy())
        p = p + along * length / n
    half = palm.width * length / 2
    fold = math.radians(palm.fold)
    vs = [k / n for k in range(n + 1)]
    if lod:
        rows = [[s - a * half * math.cos(fold) + d * half * math.sin(fold), s,
                 s + a * half * math.cos(fold) + d * half * math.sin(fold)]
                for s, a, d in zip(spine, across, down, strict=True)]
        mesh.rows(rows, (0.0, 0.5, 1.0), vs)
        return np.array(spine)
    # Two folds a side: the leaflet leaves stiffly, then its outer half hangs with gravity.
    rows = []
    for s, a, d in zip(spine, across, down, strict=True):
        row = []
        for sign in (-1, 1):
            knee = s + sign * a * half * 0.55 * math.cos(fold * 0.6) \
                + d * half * 0.55 * math.sin(fold * 0.6)
            hang = d * 0.5 - UP * 0.5
            tip = knee + sign * a * half * 0.45 * math.cos(fold * 1.7) \
                + hang * half * 0.45 * math.sin(fold * 1.7)
            row.append((knee, tip))
        rows.append([row[0][1], row[0][0], s, row[1][0], row[1][1]])
    mesh.rows(rows, (0.0, 0.225, 0.5, 0.775, 1.0), vs)
    if palm.leaf in PLUMES:                          # leaflets all round, not in one plane
        rows = [[s - d * half * 0.62, s, s + d * half * 0.62]
                for s, d in zip(spine, down, strict=True)]
        mesh.rows(rows, (0.0, 0.5, 1.0), vs)
    return np.array(spine)


def fan_leaf(mesh: _Mesh, stalks: _Mesh, foot, azimuth: float, elevation: float,
             length: float, palm: Palm, rng, lod: int = 0) -> None:
    """One fan from `foot`: a stalk that sags a little, and a pleated blade at the end of it,
    folded up along its midrib and hanging at the tips."""
    out = np.array([math.cos(azimuth), math.sin(azimuth), 0.0])
    side = np.array([-out[1], out[0], 0.0])
    sag = math.radians(palm.bend) * rng.uniform(0.7, 1.3)
    stalk = length * palm.stalk
    first = out * math.cos(elevation) + UP * math.sin(elevation)
    then = out * math.cos(elevation - sag) + UP * math.sin(elevation - sag)
    foot = np.asarray(foot, float)
    hub = foot + (first + then) * stalk / 2
    stalks.tube([foot, foot + first * stalk / 2, hub] if not lod else [foot, hub],
                [0.012, 0.010, 0.008] if not lod else [0.011, 0.008], 3)
    tilt = elevation - sag * rng.uniform(1.5, 2.6)               # the blade nods past its stalk
    ahead = out * math.cos(tilt) + UP * math.sin(tilt)
    over = -out * math.sin(tilt) + UP * math.cos(tilt)
    roll = rng.uniform(-0.45, 0.45)
    side, over = (side * math.cos(roll) + over * math.sin(roll),
                  over * math.cos(roll) - side * math.sin(roll))
    blade = length - stalk
    spread = math.radians(FANS[palm.leaf][1] + 4)
    angles = np.linspace(-spread, spread, 9 if not lod else 5)
    rings = (0.0, 0.55, 0.82, 1.0) if not lod else (0.0, 1.0)
    base = len(mesh.v)
    for r in rings:
        for a in angles:
            p = hub + blade * r * (math.cos(a) * ahead + math.sin(a) * side)
            p = p + over * blade * r * (0.30 * abs(math.sin(a)))
            mesh.v.append(p - UP * blade * palm.tips * r ** 3)
            mesh.uv.append((0.5 + 0.5 * r * math.sin(a), FAN_HUB + 0.5 * r * math.cos(a)))
    n = len(angles)
    for k in range(len(rings) - 1):
        for i in range(n - 1):
            a = base + k * n + i
            if k:                                                # at the hub a ring is a point
                mesh.f.append((a, a + 1, a + n + 1))
            mesh.f.append((a, a + n + 1, a + n))


def crown(kind: str, lod: int, seed: int, cls: str = "canopy") -> Asset:
    """The head of a single-trunk palm, one metre in radius, the trunk's top at the origin."""
    palm = KINDS[kind]
    rng = np.random.default_rng(seed * 7919 + sum(map(ord, kind)))
    leaves, solid, stalks = _Mesh(), _Mesh(), _Mesh()
    n = palm.fronds if lod == 0 else max(palm.fronds * 3 // 5, 7)
    shaft = palm.shaft
    for i in range(n):
        f = (i + 0.5) / n                            # 0 = the newest, in the middle
        el = math.radians(palm.up + (palm.down - palm.up) * f ** 0.85 + rng.uniform(-6, 6))
        az = i * 2.39996 + rng.uniform(-0.15, 0.15)  # the golden angle, as they grow
        size = (0.72 + 0.28 * min(f * 3, 1.0)) * rng.uniform(0.92, 1.05)
        foot = np.array([0.02 * math.cos(az), 0.02 * math.sin(az), shaft + 0.05 * (1 - f)])
        if palm.stalk:
            fan_leaf(leaves, stalks, foot, az, el, size, palm, rng, lod)
        else:
            frond(leaves, foot, az, el, size, palm, rng, lod)
    # one metre across the tips, whatever the bend made of it
    reach = float(np.percentile(np.hypot(*np.asarray(leaves.v)[:, :2].T), 99.5))
    prims = [leaves.leaves(leaf(palm.leaf, 512 if palm.stalk else 1024))]
    if palm.stalk:
        prims.append(stalks.solid(STALK))
    if shaft:
        solid.tube([(0, 0, -0.02), (0, 0, shaft * 0.35), (0, 0, shaft + 0.05)],
                   [0.055, 0.062, 0.03], 9 if lod == 0 else 6)
        prims.append(solid.solid(palm.neck))
    if palm.nuts and lod == 0:
        from .meshkit import _icosphere

        v, f = _icosphere(1)
        nuts = _Mesh()
        for _ in range(palm.nuts):
            a = rng.uniform(0, 2 * math.pi)
            c = np.array([0.075 * math.cos(a), 0.075 * math.sin(a), rng.uniform(-0.10, -0.03)])
            base = len(nuts.v)
            nuts.v.extend(map(tuple, v * (0.032, 0.032, 0.040) + c))
            nuts.uv.extend([(0.0, 0.0)] * len(v))
            nuts.f.extend((p + base, q + base, r + base) for p, q, r in f)
        prims.append(nuts.solid(NUT))
    for p in prims:
        p.verts = p.verts / reach
    return Asset(f"palm_{kind}_{lod}_{seed}_{cls}", cls, prims,
                 {"archetype": kind, "radius": 1.0, "source": "drawn for this project"})


def clump(kind: str, lod: int, seed: int) -> Asset:
    """A many-stemmed palm, canes and all, at its usual height and standing on z = 0."""
    palm = KINDS[kind]
    rng = np.random.default_rng(seed * 6007 + sum(map(ord, kind)))
    leaves, canes = _Mesh(), _Mesh()
    tall = palm.usual_m
    n = palm.canes if lod == 0 else max(palm.canes // 2, 3)
    for i in range(n):
        az = i * 2.39996 + rng.uniform(-0.3, 0.3)
        out = np.array([math.cos(az), math.sin(az), 0.0])
        k = math.sqrt((i + 0.5) / n)                 # inner canes stand up, outer ones lean out
        foot = out * k * 0.10 * tall
        if palm.leaf == "fan":
            top = foot + out * k * 0.10 * tall + UP * tall * rng.uniform(0.45, 0.95)
            canes.tube([foot, top], [0.014, 0.010], 5)
            for j in range(palm.fronds if lod == 0 else 3):
                a = az + j * 2.39996
                hold = np.array([math.cos(a), math.sin(a), 0.0])
                c = foot + (top - foot) * (1 - 0.13 * j) + hold * 0.26 + UP * 0.06
                u = np.array([-hold[1], hold[0], 0.0]) * 0.24
                v = (hold * 0.85 - UP * 0.5) * 0.24
                leaves.rows([[c - u - v, c + u - v], [c - u + v, c + u + v]], (0, 1), (0, 1))
            continue
        height = tall * rng.uniform(0.38, 0.62) * (1.1 - 0.35 * k)
        top = foot + out * k * 0.16 * tall + UP * height
        canes.tube([foot, (foot + top) / 2 - out * 0.04 * tall * k, top],
                   [0.045, 0.04, 0.03], 6 if lod == 0 else 4)
        for j in range(palm.fronds if lod == 0 else 4):
            f = (j + 0.5) / palm.fronds
            el = math.radians(palm.up + (palm.down - palm.up) * f + rng.uniform(-8, 8))
            frond(leaves, top, az + (j - 2) * 1.05 + rng.uniform(-0.3, 0.3), el,
                  tall * rng.uniform(0.42, 0.56), palm, rng, lod)
    from .vegetation import texture

    png = texture("fan") if palm.leaf == "fan" else leaf(palm.leaf)
    prims = [leaves.leaves(png), canes.solid(CANE)]
    top = max(float(p.verts[:, 2].max()) for p in prims)
    reach = float(np.percentile(np.hypot(*prims[0].verts[:, :2].T), 98))
    return Asset(f"palm_{kind}_{lod}_{seed}_tree", "tree", prims,
                 {"archetype": kind, "height": top, "radius": reach,
                  "source": "drawn for this project"})


def trunk(kind: str, height: float, radius: float, rng):
    """(points, radii) of a single trunk: swollen at the foot, leaning most low down and
    straightening as it climbs, the way the coconuts by Holmes Hall stand (1163_01)."""
    palm = KINDS[kind]
    a = rng.uniform(0, 2 * math.pi)
    lean = palm.lean * height * rng.uniform(0.15, 1.0)
    n = 8
    pts, radii = [], []
    for k in range(n + 1):
        t = k / n
        off = lean * (1 - (1 - t) ** 1.9)
        pts.append(np.array([math.cos(a) * off, math.sin(a) * off, height * t]))
        flare = 0.55 * math.exp(-t * height / 0.55)
        radii.append(radius * (1.0 - 0.32 * t + flare))
    return pts, radii


def place(scene, cache: dict, kind: str, x, y, z, height: float, radius: float, trunk_d: float,
          seed: int, lod: int, clearance_m: float) -> str:
    """Stand one palm in the scene. Returns the class its crown got: "canopy" when the rover
    drives under it, "tree" when it would drive into it."""
    from .meshkit import hex_to_linear
    from .vegetation import trunk_tube

    palm, rng = KINDS[kind], np.random.default_rng(seed)
    yaw = rng.uniform(0, 2 * math.pi)
    if palm.canes > 1:
        key = ("palm", kind, lod, seed % 3)
        if key not in cache:
            cache[key] = clump(kind, lod, seed % 3)
        own = cache[key].meta
        sv = height / own["height"]
        sh = min(max(radius / own["radius"], sv * 0.55), sv * 1.7)      # keep it a palm
        scene.place(cache[key], "trees", x, y, z, yaw, scale=(sh, sh, sv))
        return "tree"
    head = radius * (palm.shaft + (0.85 if palm.stalk else 0.55))      # above the trunk's top
    top = max(height - head, height * 0.45)
    r = min(max(trunk_d / 2, 0.11), 0.24)
    pts, radii = trunk(kind, top, r, rng)
    pts[0] = pts[0] - UP * 0.35                      # into the ground: on a slope one side shows
    if lod:
        pts, radii = [pts[0], pts[-1]], [radii[1], radii[-1]]
    bark = scene.material(f"bark_palm_{palm.trunk.lstrip('#').lower()}",
                          hex_to_linear(palm.trunk), texture="palm_bark", tint=True)
    v, f = trunk_tube([p + np.array([x, y, z]) for p in pts], radii, 10 if not lod else 5)
    scene.mesh("trees", "tree", bark).add([tuple(q) for q in v], [list(q) for q in f])
    cls = "canopy" if float(pts[-1][2]) >= clearance_m else "tree"
    key = ("palm", kind, lod, seed % 3, cls)
    if key not in cache:
        cache[key] = crown(kind, lod, seed % 3, cls)
    scene.place(cache[key], "trees", x + pts[-1][0], y + pts[-1][1], z + pts[-1][2], yaw,
                scale=radius)
    return cls
