"""The sculptures and monuments along the route, drawn from UH's photos of each piece.

UH's art layer gives every piece a name, an artist, a year and a photo
(`https://map.hawaii.edu/images/MA/Art/ART_0nn.jpg`), and the surveyed point where it stands. This
module turns the outdoor pieces nearest the route into recognisable shapes at those points. Murals
and indoor pieces are not drawn: they hang on walls inside buildings.

Sizes are read from the photos (a person or a bench gives the scale) except where the title states
them (Krypton is "1 x 6 x 18", feet). They are estimates, listed in `MONUMENTS`, so a check against
the real piece is worth doing. Colours are what the photos show.
"""

from __future__ import annotations

import math

import numpy as np

from .assets import Asset, Primitive

# keyword in the piece's name -> (builder name, what the size is based on)
MONUMENTS = {
    "gate of hope": ("gate_of_hope", "measured: 7.9 m tall in the airborne lidar"),
    "divers": ("divers", "estimate from the photo: a ribbed lens about 7 m long"),
    "krypton": ("krypton", "title: 1 x 6 x 18 ft = 0.30 x 1.83 x 5.49 m"),
    "fourth sign": ("fourth_sign", "estimate from the photo: about 9 m long, 2.5 m high"),
    "peace memorial": ("peace_memorial", "estimate from the photo: about 3.5 m tall"),
    "nth power": ("nth_power", "estimate from the photo: about 3 m tall"),
    "hina o na lani": ("hina", "estimate from the photo: about 1.6 m with its plinth"),
    "instructional steel": ("steel_connection", "estimate from the photo: about 3 m tall"),
    "spirit of loyalty": ("spirit_of_loyalty", "estimate from the photo: about 2 m tall"),
    "mind & heart": ("mind_and_heart", "estimate from the photo: about 1.8 m tall"),
    "chance meeting": ("chance_meeting", "life-size figures (about 1.75 m)"),
    "varney circle": ("varney_fountain", "estimate from the photo: basin 6.8 m across"),
}


# ---- geometry -----------------------------------------------------------------------------


class _Parts:
    """Meshes grouped by colour."""

    def __init__(self) -> None:
        self.by_color: dict = {}

    def add(self, color, verts, faces) -> None:
        v, f = self.by_color.setdefault(tuple(color), ([], []))
        n = sum(len(x) for x in v)
        v.append(np.asarray(verts, float))
        f.append(np.asarray(faces, np.int64) + n)

    def asset(self, name: str, cls: str, note: str, photo: str) -> Asset:
        prims = []
        for color, (v, f) in self.by_color.items():
            prims.append(Primitive(np.vstack(v), np.vstack(f), None, color))
        return Asset(name, cls, prims, {"source": "drawn for this project", "licence": "own work",
                                        "from": photo, "size": note})


def _rot(yaw=0.0, tilt=0.0, roll=0.0):
    cy, sy, cp, sp, cr, sr = (math.cos(yaw), math.sin(yaw), math.cos(tilt), math.sin(tilt),
                              math.cos(roll), math.sin(roll))
    rz = np.array([[cy, -sy, 0], [sy, cy, 0], [0, 0, 1]])
    ry = np.array([[cp, 0, sp], [0, 1, 0], [-sp, 0, cp]])
    rx = np.array([[1, 0, 0], [0, cr, -sr], [0, sr, cr]])
    return rz @ ry @ rx


def _hard(corners, faces):
    """Every triangle with its own corners, so that no edge shades round."""
    v = np.asarray(corners, float)[np.asarray(faces)].reshape(-1, 3)
    return v, np.arange(len(v)).reshape(-1, 3)


def box(center, size, rot=None):
    sx, sy, sz = (s / 2 for s in size)
    v = np.array([[x * sx, y * sy, z * sz] for z in (-1, 1) for y in (-1, 1) for x in (-1, 1)])
    if rot is not None:
        v = v @ np.asarray(rot).T
    v = v + np.asarray(center)
    f = [(0, 2, 1), (1, 2, 3), (4, 5, 6), (5, 7, 6), (0, 1, 4), (1, 5, 4), (2, 6, 3), (3, 6, 7),
         (0, 4, 2), (2, 4, 6), (1, 3, 5), (3, 7, 5)]
    return _hard(v, f)


def slab(profile, x0: float, x1: float):
    """A front view, points (across, up), given its depth from `x0` to `x1`."""
    from .furniture import _slab

    v, f = _slab(profile, (x1 - x0) / 2, -(x0 + x1) / 2)
    return _hard(np.c_[-v[:, 1], v[:, 0], v[:, 2]], f)


def loft(rings, smooth: bool = True):
    """A skin over rings of as many points each (counterclockwise seen from the last ring),
    closed at both ends. `smooth` shades the skin round; the ends keep a crisp rim."""
    rings = [np.asarray(r, float) for r in rings]
    n = len(rings[0])
    faces = []
    for k in range(len(rings) - 1):
        for i in range(n):
            a, b = k * n + i, k * n + (i + 1) % n
            faces += [(a, b, b + n), (a, b + n, a + n)]
    verts = np.vstack(rings)
    faces = np.array(faces)
    if not smooth:
        verts, faces = _hard(verts, faces)
    for ring, turn in ((rings[0], -1), (rings[-1], 1)):
        cap = [(0, i, i + 1) if turn > 0 else (0, i + 1, i) for i in range(1, n - 1)]
        faces = np.vstack([faces, np.array(cap) + len(verts)])
        verts = np.vstack([verts, ring])
    return verts, faces


def ring(z, rx, ry, n=12, x=0.0, y=0.0, turn=0.0):
    """Points round an oval, level at height `z`."""
    return [(x + rx * math.cos(t + turn), y + ry * math.sin(t + turn), z)
            for t in np.linspace(0, 2 * math.pi, n, False)]


def bar(a, b, radius_a, radius_b, seg=8):
    """A round, tapering bar from `a` to `b`: a limb."""
    return cylinder(a, b, radius_a, seg, r1=radius_b)


def cylinder(p0, p1, r, seg=18, cut0=None, cut1=None, r1=None):
    """A cylinder (or cone) from p0 to p1. `cut0`/`cut1` = (plane normal) slice that end
    obliquely through the end point, as a pipe is cut."""
    p0, p1 = np.asarray(p0, float), np.asarray(p1, float)
    a = p1 - p0
    a /= np.linalg.norm(a)
    ref = np.array([0.0, 0.0, 1.0]) if abs(a[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
    u = np.cross(ref, a)
    u /= np.linalg.norm(u)
    v = np.cross(a, u)
    ring = [(u * math.cos(t) + v * math.sin(t)) for t in np.linspace(0, 2 * math.pi, seg, False)]
    r1 = r if r1 is None else r1
    rows = []
    for p, rad, cut in ((p0, r, cut0), (p1, r1, cut1)):
        pts = []
        for d in ring:
            q = p + d * rad
            if cut is not None:
                n = np.asarray(cut, float)
                q = q + a * (np.dot(n, p - q) / np.dot(n, a))
            pts.append(q)
        rows.append(pts)
    # The ends have rims of their own: sharing the tube's, the shading would run smoothly
    # round the cut and a sawn pipe would look like a sausage.
    verts = np.array(rows[0] + rows[1] + [p0, p1] + rows[0] + rows[1])
    faces = []
    rim0, rim1 = 2 * seg + 2, 3 * seg + 2
    for i in range(seg):
        j = (i + 1) % seg
        faces += [(i, j, j + seg), (i, j + seg, i + seg), (2 * seg, rim0 + j, rim0 + i),
                  (2 * seg + 1, rim1 + i, rim1 + j)]
    return verts, faces


def sphere(center, radii, detail=1):
    from .meshkit import _icosphere

    v, f = _icosphere(detail)
    return v * np.asarray(radii) + np.asarray(center), f


def annulus(center, normal, r_out, r_in, thick, seg=28):
    """A flat ring (a washer) with its axis along `normal`."""
    n = np.asarray(normal, float)
    n /= np.linalg.norm(n)
    ref = np.array([0.0, 0.0, 1.0]) if abs(n[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
    u = np.cross(ref, n)
    u /= np.linalg.norm(u)
    w = np.cross(n, u)
    ang = np.linspace(0, 2 * math.pi, seg, False)
    ring = [(u * math.cos(t) + w * math.sin(t)) for t in ang]
    c = np.asarray(center, float)
    pts = []
    for off in (-thick / 2, thick / 2):
        for rad in (r_out, r_in):
            pts += [c + n * off + d * rad for d in ring]
    faces = []
    for i in range(seg):
        j = (i + 1) % seg
        o0, i0, o1, i1 = 0, seg, 2 * seg, 3 * seg
        faces += [(o0 + i, o0 + j, o1 + j), (o0 + i, o1 + j, o1 + i),            # outer wall
                  (i0 + j, i0 + i, i1 + i), (i0 + j, i1 + i, i1 + j),            # inner wall
                  (o1 + i, o1 + j, i1 + j), (o1 + i, i1 + j, i1 + i),            # top face
                  (o0 + j, o0 + i, i0 + i), (o0 + j, i0 + i, i0 + j)]            # bottom face
    return np.array(pts), faces


# ---- the pieces ---------------------------------------------------------------------------


def gate_of_hope() -> Asset:
    """Alexander Liberman, 1972: seven painted steel tubes, each cut on the slant.

    Where each tube stands and how high it reaches is the airborne lidar's: it has about 150
    returns off the piece, from the 2.5 m stub at the north to the 7.9 m tip at the south-west.
    Which tube is which, and the plane each end is cut on, are read from three photographs:
    ART_020 (from the west), 1163_01 and the campus environments page (from the south-east).
    x is east, y is north, both from UH's surveyed point, which is why it is placed unturned.

    Orange in UH's older photographs, since repainted a bright signal red (UH campus
    environments page for Holmes Hall). The colour here is linear light."""
    p, red = _Parts(), (0.72, 0.022, 0.012)
    level = (0.0, 0.0, 1.0)                                  # cut by the lawn it stands on
    for foot, head, r, cut0, cut1 in [
            # the short leaning tube at the north, its top tipped toward the west
            ((-0.9, 0.9, -0.2), (-0.8, 0.1, 2.35), 0.66, level, (-0.42, 0.0, 0.91)),
            # an upright stub, sliced down its north side
            ((0.35, -1.8, -0.2), (0.35, -1.8, 2.15), 0.76, level, (0.0, 0.80, 0.60)),
            # the tube bridging them, climbing south-east to the joint
            ((-0.45, -1.35, 3.25), (1.75, -2.65, 4.75), 0.66, (-0.92, -0.38, -0.10),
             (0.1, -0.3, 0.95)),
            # the raised tube on that joint, running out to the highest point
            ((1.75, -2.6, 4.75), (1.0, -3.45, 7.52), 0.68, (0.0, -0.45, 0.89),
             (0.08, 0.32, 0.94)),
            # the tall upright: its top cut faces west and up, its foot cut west and down, so
            # it stands on the point of its east side
            ((2.7, -3.7, 1.35), (2.7, -3.7, 4.65), 0.80, (-0.86, 0.0, -0.51),
             (-0.86, 0.0, 0.51)),
            # the long tube leaning over from the north-east, its oval facing south-east
            ((4.7, -0.7, -0.3), (4.0, -5.1, 4.65), 0.72, level, (0.60, -0.80, 0.05)),
            # the stub in front, rising out of the lawn toward the north-east
            ((-0.35, -5.4, -0.55), (0.35, -4.15, 0.95), 0.74, level, (0.60, 0.80, 0.05))]:
        p.add(red, *cylinder(foot, head, r, 48, cut0=cut0, cut1=cut1))
    return p.asset("monument_gate_of_hope", "art_piece", MONUMENTS["gate of hope"][1],
                   "UH art photo ART_020, building photo 1163_01 and UH campus environments, "
                   "Holmes Hall; heights and footprint from the airborne lidar")


def divers() -> Asset:
    """Robert Stackhouse, 1991: a long pointed hull of thin slats lying on the lawn, arched a
    little across and along. Weathered pale grey-brown in the photo; about 7 m long."""
    p, wood = _Parts(), (0.33, 0.28, 0.23)
    long, wide = 3.5, 0.82

    def at(x, share):
        half = wide * max(1 - (x / long) ** 2, 0.0) ** 0.9
        return (x, share * half, 0.05 + 0.24 * (1 - (x / long) ** 2) * (1 - 0.7 * share ** 2))

    xs = np.linspace(-long, long, 13)
    for k, share in enumerate(np.linspace(-1, 1, 11)):
        r = 0.035 if k in (0, 10, 5) else 0.022
        for x0, x1 in zip(xs, xs[1:], strict=False):
            p.add(wood, *cylinder(at(x0, share), at(x1, share), r, 4))
    for x in (-2.3, -0.8, 0.8, 2.3):                                       # the ribs under them
        for s0, s1 in ((-1, 0), (0, 1)):
            a, b = np.array(at(x, s0)), np.array(at(x, s1))
            p.add(wood, *cylinder(a - (0, 0, 0.03), b - (0, 0, 0.03), 0.025, 4))
    return p.asset("monument_divers", "art_piece", MONUMENTS["divers"][1], "UH art photo ART_022")


def krypton() -> Asset:
    """Bruce Hopper, 1973: a pale concrete monolith, 1 x 6 x 18 feet, with faint blue-green
    streaks running down it (their places are a guess)."""
    p = _Parts()
    hx, hy, top, c = 0.15, 0.915, 18 * 0.3048, 0.02

    def cut(z, grow=0.0):
        a, b = hx + grow, hy + grow
        return [(a, -b + c, z), (a, b - c, z), (a - c, b, z), (-a + c, b, z), (-a, b - c, z),
                (-a, -b + c, z), (-a + c, -b, z), (a - c, -b, z)]

    p.add((0.47, 0.47, 0.42), *loft([cut(0), cut(top - c), cut(top, -c)], smooth=False))
    for side in (-1, 1):
        for y, w, low, high in ((-0.45, 0.12, 1.6, top - 0.02), (-0.27, 0.05, 2.9, top - 0.02),
                                (0.18, 0.2, 0.5, 3.8), (0.52, 0.07, 2.2, top - 0.02)):
            p.add((0.33, 0.40, 0.35), *slab([(y - w / 2, high), (y - w * 0.2, low),
                                             (y + w * 0.2, low), (y + w / 2, high)],
                                            side * (hx + 0.001) - 0.001,
                                            side * (hx + 0.001) + 0.001))
    return p.asset("monument_krypton", "art_piece", MONUMENTS["krypton"][1],
                   "UH art photo ART_023")


def fourth_sign() -> Asset:
    """Tony Smith, 1976: black painted steel, two open frames with slanting legs joined by a
    low beam."""
    p, black = _Parts(), (0.040, 0.042, 0.048)
    outer = [(-1.95, 0.0), (1.95, 0.0), (0.95, 2.55), (-0.95, 2.45)]
    inner = [(-1.12, 0.55), (1.12, 0.55), (0.52, 1.98), (-0.52, 1.92)]
    for cy, cx in ((-2.55, 0.25), (2.55, -0.25)):
        for i in range(4):
            j = (i + 1) % 4
            piece = [outer[i], outer[j], inner[j], inner[i]]
            p.add(black, *slab([(u + cy, z) for u, z in piece], cx - 0.45, cx + 0.45))
    p.add(black, *slab([(-1.2, 0.0), (1.2, 0.0), (1.2, 0.55), (-1.2, 0.55)], -0.4, 0.4))
    return p.asset("monument_fourth_sign", "art_piece", MONUMENTS["fourth sign"][1],
                   "UH art photo ART_048")


def peace_memorial() -> Asset:
    """Koji, 1986: a granite five-ring pagoda: three square steps of base (earth), a sphere
    (water), a wide roof stone (fire) and two small spheres (wind and void). The characters
    cut into each are not drawn."""
    p, granite = _Parts(), (0.30, 0.30, 0.28)

    def square(z, half):
        return [(half, -half, z), (half, half, z), (-half, half, z), (-half, -half, z)]

    for z0, z1, half in ((0.0, 0.66, 1.12), (0.66, 1.22, 0.70), (1.22, 1.72, 0.45)):
        p.add(granite, *loft([square(z0, half), square(z1 - 0.02, half),
                              square(z1, half - 0.02)], smooth=False))
    p.add(granite, *sphere((0, 0, 2.10), (0.40, 0.40, 0.39), 2))
    p.add(granite, *loft([square(2.45, 0.30), square(2.56, 0.46), square(2.68, 0.40),
                          square(2.86, 0.14)], smooth=False))
    p.add(granite, *sphere((0, 0, 3.02), (0.23, 0.23, 0.18), 2))
    p.add(granite, *sphere((0, 0, 3.31), (0.19, 0.19, 0.17), 2))
    return p.asset("monument_peace_memorial", "art_piece", MONUMENTS["peace memorial"][1],
                   "UH art photo ART_024")


def nth_power() -> Asset:
    """Charles Watson, 1971: five interlocked weathering-steel rings."""
    p, rust = _Parts(), (0.46, 0.21, 0.13)
    for c, n in [((0, 0, 2.7), (1, 0.15, 0.2)), ((0.7, 0.6, 1.5), (0.3, 1, 0.5)),
                 ((-0.6, 0.3, 1.2), (1, 0.2, 0.9)), ((0.1, -0.5, 0.75), (0.2, 1, 0.1)),
                 ((0.8, -0.2, 0.55), (0.1, 0.3, 1))]:
        p.add(rust, *annulus(c, n, 0.95, 0.42, 0.22))
    return p.asset("monument_nth_power", "art_piece", MONUMENTS["nth power"][1],
                   "UH art photo ART_053")


def hina() -> Asset:
    """Greg Clurman, 1975: a squat seated figure carved from one block of pink-grey granite,
    arms folded in two thick bands under a round head, on a black granite plinth."""
    p, granite = _Parts(), (0.27, 0.22, 0.20)
    p.add((0.012, 0.013, 0.015), *box((0, 0, 0.21), (0.74, 1.04, 0.42)))
    p.add((0.20, 0.15, 0.07), *box((0.372, 0, 0.23), (0.006, 0.22, 0.11)))       # the plaque
    body = [(-0.46, 0.42), (0.46, 0.42), (0.48, 1.02), (0.45, 1.42), (0.36, 1.57),
            (-0.36, 1.57), (-0.45, 1.42), (-0.48, 1.02)]
    p.add(granite, *slab(body, -0.28, 0.24))
    front = 0.24
    for side in (-1, 1):                              # shoulders and arms, proud of the block
        p.add(granite, *slab([(side * 0.45, 1.04), (side * 0.53, 1.10), (side * 0.52, 1.40),
                              (side * 0.44, 1.44)][::side], -0.18, 0.18))
        p.add(granite, *bar((front, side * 0.47, 1.20), (front + 0.08, -side * 0.04, 1.15),
                            0.095, 0.085, 10))
        p.add(granite, *bar((front, side * 0.45, 1.00), (front + 0.07, -side * 0.06, 0.96),
                            0.09, 0.08, 10))
        p.add(granite, *bar((front - 0.02, side * 0.43, 0.82), (front + 0.07, side * 0.02, 0.58),
                            0.085, 0.07, 10))          # the folded legs
    p.add(granite, *sphere((front, 0, 1.38), (0.11, 0.19, 0.17), 2))             # the face
    p.add((0.20, 0.16, 0.15), *box((front + 0.112, 0, 1.33), (0.008, 0.15, 0.022)))
    return p.asset("monument_hina", "art_piece", MONUMENTS["hina o na lani"][1],
                   "UH art photo ART_055")


def steel_connection() -> Asset:
    """AISC, 2004: a column with beams bolted to it on both sides, braces and plates, in a flat
    red primer, a curved low wall behind."""
    p, steel = _Parts(), (0.29, 0.13, 0.12)
    dark = (0.12, 0.05, 0.05)

    def beam(y0, y1, z, deep, proud=0.0):
        """An I-beam across: two flanges and the web between them."""
        mid, long = (y0 + y1) / 2, y1 - y0
        for dz in (-deep / 2, deep / 2):
            p.add(steel, *box((proud, mid, z + dz), (0.22, long, 0.035)))
        p.add(steel, *box((proud, mid, z), (0.05, long, deep - 0.035)))

    def plate(y, z, w, h, bolts=(2, 3)):
        p.add(steel, *box((0.12, y, z), (0.03, w, h)))
        for i in range(bolts[0]):
            for k in range(bolts[1]):
                p.add(dark, *box((0.145, y + w * 0.6 * (i / max(bolts[0] - 1, 1) - 0.5),
                                  z + h * 0.7 * (k / max(bolts[1] - 1, 1) - 0.5)),
                                 (0.02, 0.035, 0.035)))

    def brace(a, b, half=0.045):
        p.add(steel, *cylinder((0.02, a[0], a[1]), (0.02, b[0], b[1]), half * 1.4, 4))

    for x in (-0.10, 0.10):                                          # the column
        p.add(steel, *box((x, 0, 1.55), (0.035, 0.26, 3.1)))
    p.add(steel, *box((0, 0, 1.55), (0.17, 0.05, 3.1)))
    p.add(steel, *box((0, 0, 0.03), (0.42, 0.42, 0.06)))
    beam(-1.45, -0.14, 1.18, 0.46)
    beam(0.14, 1.48, 1.18, 0.46)
    beam(-0.62, -0.14, 2.28, 0.44)
    beam(0.14, 1.38, 2.34, 0.46)
    beam(-1.55, -0.14, 2.82, 0.12)
    for y, z, w, h in ((-0.95, 1.18, 0.34, 0.42), (-0.26, 1.18, 0.22, 0.44),
                       (0.27, 1.18, 0.24, 0.44), (0.86, 1.22, 0.20, 0.30),
                       (0.30, 2.33, 0.26, 0.40), (-0.3, 2.28, 0.24, 0.36)):
        plate(y, z, w, h)
    plate(0.0, 1.70, 0.20, 0.34, (2, 3))
    plate(0.0, 2.88, 0.22, 0.28, (2, 2))
    brace((-1.45, 2.90), (-0.12, 2.60))
    brace((-1.05, 2.78), (-0.62, 2.36))
    brace((-0.95, 2.82), (-0.95, 2.36))
    brace((-1.50, 2.36), (-0.62, 2.34))
    brace((-1.35, 0.92), (-0.12, 0.30))
    for y in (-1.3, -0.6, 0.65):                                     # stud bolts on top
        p.add(dark, *box((0, y, 1.46), (0.04, 0.04, 0.09)))
    arc = np.linspace(math.radians(112), math.radians(248), 11)     # the low curved wall
    for t0, t1 in zip(arc, arc[1:], strict=False):
        def pt(t, r, z):
            return (1.3 + r * math.cos(t), r * 1.05 * math.sin(t), z)

        corners = [pt(t0, 2.0, 0), pt(t1, 2.0, 0), pt(t1, 1.82, 0), pt(t0, 1.82, 0)]
        top = [(x, y, 0.46) for x, y, _ in corners]
        p.add((0.33, 0.17, 0.15), *loft([corners, top], smooth=False))
    return p.asset("monument_steel_connection", "art_piece", MONUMENTS["instructional steel"][1],
                   "UH art photo ART_070")


def spirit_of_loyalty() -> Asset:
    """Rick Mills, 1995: a tall four-sided spire, dark green with a paler patina at its foot,
    on a squat tapering concrete base."""
    p = _Parts()

    def square(z, half):
        return [(half, -half, z), (half, half, z), (-half, half, z), (-half, -half, z)]

    p.add((0.40, 0.39, 0.31), *loft([square(0, 0.50), square(0.90, 0.31)], smooth=False))
    p.add((0.09, 0.30, 0.23), *loft([square(0.90, 0.33), square(1.10, 0.37)], smooth=False))
    p.add((0.012, 0.07, 0.052), *loft([square(1.10, 0.36), square(2.50, 0.006)], smooth=False))
    return p.asset("monument_spirit_of_loyalty", "art_piece", MONUMENTS["spirit of loyalty"][1],
                   "UH art photo ART_050")


def mind_and_heart() -> Asset:
    """Frank Sheriff, 1995: a twisting bronze flame of three edges on a dish, on an eight-sided
    stone pedestal."""
    p, bronze = _Parts(), (0.10, 0.065, 0.030)
    p.add((0.44, 0.38, 0.28), *loft([ring(0, 0.66, 0.66, 8), ring(0.50, 0.58, 0.58, 8),
                                     ring(0.75, 0.36, 0.36, 8)], smooth=False))
    p.add(bronze, *loft([ring(0.75, 0.30, 0.30, 16), ring(0.82, 0.52, 0.52, 16),
                         ring(0.90, 0.50, 0.50, 16), ring(0.94, 0.26, 0.26, 16)]))
    steps = 14
    rings = []
    for k in range(steps + 1):
        t = k / steps
        big = 0.34 * (1 - 0.78 * t) * (1 + 0.22 * math.sin(t * math.pi * 3))
        lean = 0.10 * t * t
        rings.append([(lean + big * r * math.cos(a + 4.2 * t), big * r * math.sin(a + 4.2 * t),
                       0.92 + 1.15 * t)
                      for a, r in zip(np.linspace(0, 2 * math.pi, 6, False),
                                      (1.0, 0.42) * 3, strict=True)])
    p.add(bronze, *loft(rings, smooth=False))
    return p.asset("monument_mind_and_heart", "art_piece", MONUMENTS["mind & heart"][1],
                   "UH art photo ART_051")


def chance_meeting() -> Asset:
    """George Segal, 1991: three life-size figures in long belted coats, standing close and
    facing each other: a man with his hands behind him and two more. Dark bronze."""
    p, bronze = _Parts(), (0.040, 0.046, 0.040)
    # where each stands, how tall, which way it faces, hands behind the back
    figures = [((-0.62, -0.05), 1.80, 0.15, True), ((0.30, 0.42), 1.71, -2.35, False),
               ((0.38, -0.36), 1.73, 2.45, False)]
    for (x, y), h, yaw, behind in figures:
        k = h / 1.75
        fwd = np.array([math.cos(yaw), math.sin(yaw), 0.0])
        side = np.array([-fwd[1], fwd[0], 0.0])

        def at(f, s, z, x=x, y=y, fwd=fwd, side=side, k=k):
            return np.array([x, y, 0.0]) + fwd * f + side * s + (0, 0, z * k)

        def oval(z, deep, wide, at=at):
            return [at(deep * math.cos(t), wide * math.sin(t), z)
                    for t in np.linspace(0, 2 * math.pi, 12, False)]

        p.add(bronze, *loft([oval(0.50, 0.17, 0.22), oval(0.80, 0.14, 0.19),
                             oval(1.06, 0.11, 0.155), oval(1.10, 0.115, 0.165),
                             oval(1.30, 0.14, 0.21), oval(1.45, 0.11, 0.235),
                             oval(1.52, 0.07, 0.10)]))                       # the coat
        p.add(bronze, *bar(at(0, 0, 1.49), at(0.01, 0, 1.60), 0.052, 0.050))   # neck
        p.add(bronze, *sphere(at(0.015, 0, 1.655), (0.098, 0.090, 0.118 * k), 1))
        for s in (-1, 1):
            p.add(bronze, *bar(at(0, s * 0.09, 0.52), at(0.02 * s, s * 0.12, 0.08),
                               0.072, 0.055))                                # leg
            p.add(bronze, *box(at(0.05, s * 0.12, 0.045), (0.25, 0.11, 0.09),
                               _rot(yaw)))                                   # shoe
            shoulder = at(0, s * 0.225, 1.41)
            elbow = at(-0.06 if behind else 0.02, s * 0.28, 1.12)
            hand = at(-0.19, s * 0.035, 0.93) if behind else at(0.14, s * 0.21, 0.90)
            p.add(bronze, *bar(shoulder, elbow, 0.070, 0.052))
            p.add(bronze, *bar(elbow, hand, 0.052, 0.038))
            p.add(bronze, *sphere(hand, (0.036, 0.036, 0.05), 0))
    return p.asset("monument_chance_meeting", "art_piece", MONUMENTS["chance meeting"][1],
                   "UH art photo ART_008")


def varney_fountain() -> Asset:
    """Rempel and McIntyre Foley, 1930s: a low white round pool with a carved cream drum in the
    middle on a wide step, its rim broken by four lips. The reliefs are a plain likeness: a
    framed panel with a small squatting figure. Proportions are read off the photo."""
    p, white, cream = _Parts(), (0.74, 0.73, 0.69), (0.56, 0.49, 0.36)
    carved = (0.34, 0.29, 0.20)
    n = 36
    p.add(white, *annulus((0, 0, 0.21), (0, 0, 1), 3.4, 3.02, 0.42, n))
    p.add((0.16, 0.30, 0.34), *cylinder((0, 0, 0.0), (0, 0, 0.30), 3.02, n))
    p.add(white, *annulus((0, 0, 0.25), (0, 0, 1), 1.55, 1.38, 0.50, 24))     # inner ring
    p.add(cream, *cylinder((0, 0, 0.2), (0, 0, 0.58), 1.22, 24))              # the step
    drum, r = (0.58, 1.34), 0.84
    p.add(cream, *cylinder((0, 0, 0.58), (0, 0, 0.66), 0.90, 24))
    p.add(cream, *cylinder((0, 0, drum[0]), (0, 0, drum[1]), r, 24))
    p.add(cream, *loft([ring(1.34, 0.87, 0.87, 24), ring(1.40, 0.95, 0.95, 24),
                        ring(1.50, 0.95, 0.95, 24), ring(1.55, 0.86, 0.86, 24)]))
    for k in range(8):
        a = k * math.tau / 8
        out = np.array([math.cos(a), math.sin(a), 0.0])
        rot = _rot(a)

        def on(across, z, proud, a=a, out=out):
            side = np.array([-math.sin(a), math.cos(a), 0.0])
            return out * (r + proud) + side * across + (0, 0, z)

        for across in (-0.20, 0.20):                                  # the panel's frame
            p.add(carved, *box(on(across, 0.99, 0.006), (0.014, 0.035, 0.54), rot))
        p.add(carved, *box(on(0, 1.26, 0.006), (0.014, 0.43, 0.03), rot))
        p.add(carved, *sphere(on(0, 1.14, 0.0), (0.045, 0.085, 0.075) if k % 2 == 0 else
                              (0.085, 0.045, 0.075), 1))              # head
        p.add(carved, *box(on(0, 0.98, 0.008), (0.018, 0.12, 0.18), rot))       # body
        for s in (-1, 1):
            p.add(carved, *box(on(s * 0.09, 0.86, 0.008), (0.018, 0.05, 0.17),
                               _rot(a, 0, -s * 0.6)))                  # bent legs
    for k in range(4):                                                  # the spouts
        a = k * math.tau / 4 + math.tau / 16
        p.add(cream, *box((0.99 * math.cos(a), 0.99 * math.sin(a), 1.45), (0.14, 0.20, 0.09),
                          _rot(a)))
    return p.asset("monument_varney_fountain", "art_piece", MONUMENTS["varney circle"][1],
                   "UH art photo ART_049")


# Pieces drawn in map axes, because the lidar shows which way they stand. The rest are turned
# to one of eight headings picked from their position: nothing says which way they face.
SURVEYED_HEADING = {"monument_gate_of_hope"}

BUILDERS = {fn.__name__: fn for fn in (gate_of_hope, divers, krypton, fourth_sign, peace_memorial,
                                      nth_power, hina, steel_connection, spirit_of_loyalty,
                                      mind_and_heart, chance_meeting, varney_fountain)}


def monument_for(name: str | None, cache: dict | None = None) -> Asset | None:
    """The model for an art piece by its name, or None (murals and indoor pieces)."""
    text = (name or "").lower()
    for keyword, (builder, _note) in MONUMENTS.items():
        if keyword in text:
            if cache is None:
                return BUILDERS[builder]()
            if builder not in cache:
                cache[builder] = BUILDERS[builder]()
            return cache[builder]
    return None
