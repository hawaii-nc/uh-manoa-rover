"""Street furniture drawn from what UH's photos of the route show.

- The lamp posts at Architecture and Holmes Hall are slim dark-bronze poles with a flat drum
  shade (UH photos 1016_03 and 1016_04); the Campus Center plaza adds white globes (1055_03).
- The plaza's trash cans are white drums with slots (1055_03).

Positions come from UH's surveyed layers; these shapes are read from the photos, so they are a
fair likeness, not a measurement.
"""

from __future__ import annotations

import math

import numpy as np

from .assets import Asset, Primitive
from .meshkit import hex_to_linear, triangulate_polygon


def _tube(radius0, radius1, z0, z1, seg=8):
    ang = np.linspace(0, 2 * math.pi, seg, endpoint=False)
    ring0 = np.c_[radius0 * np.cos(ang), radius0 * np.sin(ang), np.full(seg, z0)]
    ring1 = np.c_[radius1 * np.cos(ang), radius1 * np.sin(ang), np.full(seg, z1)]
    i = np.arange(seg)
    j = (i + 1) % seg
    faces = np.r_[np.c_[i, j, j + seg], np.c_[i, j + seg, i + seg]]
    verts = np.vstack([ring0, ring1, [[0, 0, z1]]])
    faces = np.r_[faces, np.c_[i + seg, j + seg, np.full(seg, 2 * seg)]]
    return verts, faces


def _join(parts):
    verts, faces, n = [], [], 0
    for v, f in parts:
        verts.append(v)
        faces.append(f + n)
        n += len(v)
    return np.vstack(verts), np.vstack(faces)


def _prim(hex_colour: str, *parts, rough: float = 0.7) -> Primitive:
    """One primitive of a colour read off a photograph or a brand sheet (sRGB hex)."""
    v, f = _join(parts)
    return Primitive(v, f, None, hex_to_linear(hex_colour), roughness=rough)


def _outward(verts, faces):
    """A closed solid with its triangles turned outwards, whichever way they were listed."""
    t = verts[faces]
    volume = np.einsum("ij,ij->i", t[:, 0], np.cross(t[:, 1], t[:, 2])).sum()
    return verts, faces if volume >= 0 else faces[:, ::-1]


def _rod(a, b, radius: float, seg: int = 6):
    """A round bar from `a` to `b`, closed at both ends."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    d = (b - a) / np.linalg.norm(b - a)
    u = np.cross(d, (0, 0, 1) if abs(d[2]) < 0.9 else (1, 0, 0))
    u /= np.linalg.norm(u)
    w = np.cross(d, u)
    ang = np.linspace(0, 2 * math.pi, seg, endpoint=False)
    ring = radius * (np.cos(ang)[:, None] * u + np.sin(ang)[:, None] * w)
    i = np.arange(seg)
    j = (i + 1) % seg
    faces = np.r_[np.c_[i, j, j + seg], np.c_[i, j + seg, i + seg],
                  np.c_[j, i, np.full(seg, 2 * seg)],
                  np.c_[i + seg, j + seg, np.full(seg, 2 * seg + 1)]]
    return _outward(np.vstack([a + ring, b + ring, a, b]), faces)


def _wheel_ring(x: float, z: float, radius: float, thick: float, around: int = 14,
                across: int = 5):
    """A tyre of outer radius `radius`, standing in the x-z plane."""
    a = np.linspace(0, 2 * math.pi, around, endpoint=False)
    t = np.linspace(0, 2 * math.pi, across, endpoint=False)
    r = radius - thick + thick * np.cos(t)
    verts = np.array([(x + r[k] * math.cos(q), thick * math.sin(t[k]), z + r[k] * math.sin(q))
                      for q in a for k in range(across)])
    faces = []
    for i in range(around):
        for k in range(across):
            p, q = i * across + k, i * across + (k + 1) % across
            u, w = (p + across) % len(verts), (q + across) % len(verts)
            faces += [(p, q, w), (p, w, u)]
    return _outward(verts, np.array(faces))


def _flat(polygon):
    """A polygon triangulated, every triangle turning left."""
    flat, faces = triangulate_polygon(polygon)
    flat, faces = np.asarray(flat, float)[:, :2], np.asarray(faces)
    a, b = flat[faces[:, 1]] - flat[faces[:, 0]], flat[faces[:, 2]] - flat[faces[:, 0]]
    turned = a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0] < 0
    faces[turned] = faces[turned][:, ::-1]
    return flat, faces


def _slab(profile, half_width: float, y: float = 0.0):
    """A side view (x, z) given thickness across, centred on `y`."""
    from shapely.geometry import Polygon
    from shapely.geometry.polygon import orient

    shape = orient(Polygon(profile), 1.0)
    flat, faces = _flat(shape)
    n = len(flat)
    verts = [np.c_[flat[:, 0], np.full(n, y + side), flat[:, 1]]
             for side in (-half_width, half_width)]
    walls, ring = [], np.asarray(shape.exterior.coords)[:-1]
    out_f = [faces, faces[:, ::-1] + n]
    base = 2 * n
    for p, q in zip(ring, np.roll(ring, -1, axis=0), strict=True):
        walls += [(p[0], y - half_width, p[1]), (p[0], y + half_width, p[1]),
                  (q[0], y + half_width, q[1]), (q[0], y - half_width, q[1])]
        out_f.append(np.array([(0, 1, 2), (0, 2, 3)]) + base)
        base += 4
    return np.vstack([*verts, np.array(walls)]), np.vstack(out_f)


def _text(text: str, cap: float, centre, facing: float):
    """Flat lettering on an upright face whose outward direction is `facing` radians."""
    from .signs import outlines

    n = np.array([math.cos(facing), math.sin(facing), 0.0])
    right = np.cross((0, 0, 1), n)
    parts = []
    for shape in outlines(text):
        flat, faces = _flat(shape)
        verts = (np.asarray(centre, float)
                 + cap * (flat[:, :1] * right + flat[:, 1:] * np.array([0, 0, 1.0])))
        parts.append((verts, faces))
    return _join(parts)


def _drawn(name: str, cls: str, prims, photo: str) -> Asset:
    return Asset(name, cls, prims, {"source": "drawn for this project", "licence": "own work",
                                    "from": photo})


def drum_lamp(height: float = 5.0) -> Asset:
    """A pole with a flat drum shade, 5 m tall (scale it to the surveyed height): a flange
    with bolts, a hand-hole plate, a collar, the drum's rim, a shallow cap and the glass
    under it (UH photos 1016_03, 1016_04). The bolts and hand hole are guesses."""
    h = height
    pole = [_tube(0.09, 0.09, 0.0, 0.25, 12), _tube(0.065, 0.045, 0.25, h - 0.3, 12),
            _tube(0.13, 0.13, 0.0, 0.025, 12), _tube(0.07, 0.07, h - 0.36, h - 0.3, 12),
            _hbox((0.066, 0, 0.62), (0.012, 0.055, 0.2)),
            *[_tube(0.014, 0.014, 0.025, 0.045, 6) for _ in range(1)]]
    for x, y in ((0.1, 0), (-0.1, 0), (0, 0.1), (0, -0.1)):
        v, f = _tube(0.014, 0.014, 0.025, 0.05, 6)
        pole.append((v + (x, y, 0), f))
    shade = [_tube(0.2, 0.38, h - 0.33, h - 0.27, 16), _tube(0.38, 0.38, h - 0.17, h - 0.12, 16),
             _tube(0.38, 0.16, h - 0.12, h - 0.06, 16), _tube(0.03, 0.02, h - 0.06, h - 0.02, 8)]
    glow = _tube(0.34, 0.34, h - 0.27, h - 0.17, 16)
    prims = [Primitive(*_join(pole), None, (0.13, 0.11, 0.10)),
             Primitive(*_join(shade), None, (0.10, 0.09, 0.09)),
             Primitive(glow[0], glow[1], None, (0.80, 0.78, 0.66), roughness=0.2)]
    return Asset("lamp_drum", "street_light", prims, {"source": "drawn for this project",
                                                      "licence": "own work",
                                                      "from": "UH photos 1016_03, 1016_04"})


def shoebox_lamp(height: float = 5.0) -> Asset:
    """A white pole with a square white lamp box on a tapered neck, 5 m tall (scale it to the
    surveyed height): the lamps around the Pacific Ocean Science building and the lot north of
    Holmes Hall (UH photos 1162_02, 1162_04, 1163_04). The box is about 0.55 m across against
    the pole's 0.13 m; it stands on a concrete stub."""
    white, stub = (0.72, 0.71, 0.67), (0.36, 0.35, 0.32)

    def square(half0, half1, z0, z1):
        """A box whose top and bottom may differ in size: a tapered neck."""
        ring = np.array([(-1, -1), (1, -1), (1, 1), (-1, 1)], float)
        v = np.vstack([np.c_[ring * half0, np.full(4, z0)], np.c_[ring * half1, np.full(4, z1)]])
        f = [(0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7)]
        for i in range(4):
            j = (i + 1) % 4
            f += [(i, j, 4 + j), (i, 4 + j, 4 + i)]
        return v, np.array(f)

    pole = _join([_tube(0.075, 0.06, 0.4, height - 0.42),
                  square(0.07, 0.26, height - 0.42, height - 0.26),
                  square(0.28, 0.28, height - 0.26, height)])
    base = _tube(0.2, 0.2, 0.0, 0.42, 12)
    # a seam round the box and the hand hole: guesses
    dark = _join([_hbox((0, 0, height - 0.1), (0.564, 0.564, 0.014)),
                  _hbox((0.072, 0, 0.95), (0.012, 0.06, 0.22))])
    glow = square(0.23, 0.23, height - 0.29, height - 0.262)
    return Asset("lamp_shoebox", "street_light",
                 [Primitive(pole[0], pole[1], None, white),
                  Primitive(base[0], base[1], None, stub),
                  Primitive(glow[0], glow[1], None, (0.80, 0.78, 0.70), roughness=0.2),
                  Primitive(dark[0], dark[1], None, (0.10, 0.10, 0.10))],
                 {"source": "drawn for this project", "licence": "own work",
                  "from": "UH photos 1162_02, 1162_04, 1163_04"})


def _box(center, size):
    sx, sy, sz = (v / 2 for v in size)
    v = np.array([[x * sx, y * sy, z * sz] for z in (-1, 1) for y in (-1, 1) for x in (-1, 1)])
    f = [(0, 2, 1), (1, 2, 3), (4, 5, 6), (5, 7, 6), (0, 1, 4), (1, 5, 4), (2, 6, 3), (3, 6, 7),
         (0, 4, 2), (2, 4, 6), (1, 3, 5), (3, 7, 5)]
    return v + np.asarray(center), np.array(f)


def _hard(part):
    """Every triangle with its own corners, so a hard edge is not shaded round."""
    v, f = part
    return v[f].reshape(-1, 3), np.arange(len(f) * 3).reshape(-1, 3)


def _hbox(center, size):
    return _hard(_box(center, size))


def _cbox(center, size, bevel: float = 0.008):
    """A box whose upright edges are chamfered, each face with its own corners."""
    hx, hy, hz = (v / 2 for v in size)
    b = bevel
    ring = [(hx - b, -hy), (hx, -hy + b), (hx, hy - b), (hx - b, hy),
            (-hx + b, hy), (-hx, hy - b), (-hx, -hy + b), (-hx + b, -hy)]
    verts, faces = [], []
    for p, q in zip(ring, ring[1:] + ring[:1], strict=True):
        n = len(verts)
        verts += [(*p, -hz), (*q, -hz), (*q, hz), (*p, hz)]
        faces += [(n, n + 1, n + 2), (n, n + 2, n + 3)]
    for z, order in ((hz, 1), (-hz, -1)):
        n = len(verts)
        verts += [(*p, z) for p in ring]
        faces += [(n, n + i, n + i + 1)[::order] for i in range(1, 7)]
    return np.array(verts) + np.asarray(center), np.array(faces)


def _panel(center, width: float, height: float, facing: float = 0.0, tilt: float = 0.0):
    """One flat rectangle (two triangles) facing `facing` radians, turned `tilt` in its plane."""
    n = np.array([math.cos(facing), math.sin(facing), 0.0])
    right = np.cross((0, 0, 1), n)
    up = np.array([0.0, 0.0, 1.0])
    r = right * math.cos(tilt) + up * math.sin(tilt)
    u = up * math.cos(tilt) - right * math.sin(tilt)
    v = np.array([np.asarray(center, float) + r * a * width / 2 + u * b * height / 2
                  for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))])
    return v, np.array([(0, 1, 2), (0, 2, 3)])


# A recycling mark is a small three-sided loop on the drum's wall (UH photo 1055_03).
def _recycle_mark(x: float, z: float):
    corners = [(0.0, z + 0.06), (-0.055, z - 0.035), (0.055, z - 0.035)]
    return _join([_rod((x, p[0], p[1]), (x, q[0], q[1]), 0.008, 4)
                  for p, q in zip(corners, corners[1:] + corners[:1], strict=True)])


def _drum(y: float = 0.0, mark: bool = False):
    """(white parts, dark parts, green parts) of one slotted drum, about 1.05 m tall."""
    white = [_tube(0.31, 0.31, 0.03, 0.14, 16), _tube(0.31, 0.31, 0.78, 0.86, 16),
             _tube(0.33, 0.33, 0.99, 1.05, 16)]
    dark = [_tube(0.24, 0.24, 0.14, 0.80, 10), _tube(0.27, 0.27, 0.0, 0.03, 10)]
    for k in range(22):                                      # the upright bars between slots
        a = 2 * math.pi * k / 22
        c, s = math.cos(a), math.sin(a)
        v, f = _box((0, 0, 0.46), (0.02, 0.05, 0.66))
        turn = np.array([[c, s, 0], [-s, c, 0], [0, 0, 1]])
        white.append((v @ turn + (0.29 * c, 0.29 * s, 0), f))
    for x in (-0.24, 0.24):                                  # the lid stands over an opening
        white.append(_box((x, 0, 0.925), (0.04, 0.07, 0.14)))
    green = [_recycle_mark(0.318, 0.82)] if mark else []
    shift = np.array([0.0, y, 0.0])
    return tuple([(v + shift, f) for v, f in group] for group in (white, dark, green))


def _drums(name: str, cls: str, drums) -> Asset:
    white, dark, green = ([p for d in drums for p in d[k]] for k in range(3))
    prims = [_prim("#e8e8e2", *white), _prim("#33363a", *dark)]
    if green:
        prims.append(_prim("#2f7d52", *green))
    return _drawn(name, cls, prims, "UH photo 1055_03")


def slotted_trash_can(recycling: bool = False) -> Asset:
    """The plaza's white drum: upright slots, a flat lid held over the opening."""
    if recycling:
        return _drums("recycling_drum", "recycling_bin", [_drum(mark=True)])
    return _drums("trash_can_slotted", "trash_can", [_drum()])


def drum_pair() -> Asset:
    """Two drums side by side, one marked for recycling (the pair in photo 1055_03)."""
    return _drums("drum_pair", "recycling_bin", [_drum(-0.38), _drum(0.38, mark=True)])


def wheeled_cart(recycling: bool = False) -> Asset:
    """A 0.6 x 0.7 x 1.1 m two-wheeled cart (the usual 96 US gallon size): blue for
    recycling, dark green for refuse, as in UH photo 1068_01, with a lid lip, moulded ribs,
    a handle, hubs and a white label (walk photograph 83_84). It faces +x."""
    body = _slab([(-0.24, 0.08), (0.22, 0.08), (0.31, 0.99), (-0.31, 0.99)], 0.28)
    lid = _slab([(-0.33, 0.99), (0.34, 0.99), (0.32, 1.06), (0.05, 1.1), (-0.31, 1.07)], 0.3)
    lip = _hbox((0.0, 0, 0.975), (0.66, 0.59, 0.035))
    ribs = [_rod((0.228, y, 0.14), (0.303, y, 0.9), 0.012, 4) for y in (-0.19, 0.19)]
    handle = [_rod((-0.35, -0.24, 1.02), (-0.35, 0.24, 1.02), 0.018, 8),
              *[_rod((-0.3, s * 0.22, 1.0), (-0.35, s * 0.22, 1.02), 0.018) for s in (-1, 1)]]
    wheels = [_rod((-0.22, s * 0.28, 0.1), (-0.22, s * 0.35, 0.1), 0.1, 14) for s in (-1, 1)]
    hubs = [_rod((-0.22, s * 0.35, 0.1), (-0.22, s * 0.358, 0.1), 0.04, 8) for s in (-1, 1)]
    label = _panel((0.287, 0, 0.66), 0.2, 0.2)
    name, cls, colour = (("cart_recycling", "recycling_bin", "#1f5fb8") if recycling
                         else ("cart_refuse", "trash_can", "#2c4a36"))
    return _drawn(name, cls, [_prim(colour, body, lid, lip, *ribs, *handle),
                              _prim("#1c1d1f", *wheels, rough=0.9),
                              _prim("#e4e8e4", label, *hubs)],
                  "UH photo 1068_01, walk photograph 83_84")


def dumpster() -> Asset:
    """A black lidded container on casters, about 1.6 x 1.0 x 1.3 m (UH photo 1068_01; the
    size is read by eye against the carts beside it). The hinge bar, rim and caster forks
    are guesses."""
    body = _slab([(-0.45, 0.18), (0.45, 0.18), (0.5, 1.2), (-0.5, 1.2)], 0.76)
    lids = [_slab([(-0.52, 1.2), (0.53, 1.2), (0.5, 1.27), (-0.52, 1.31)], 0.375, s * 0.385)
            for s in (-1, 1)]
    bars = [_rod((0.0, s * 0.8, 0.95), (0.0, s * 0.74, 0.95), 0.04, 8) for s in (-1, 1)]
    ribs = [_hbox((0.485, y, 0.7), (0.03, 0.06, 0.9)) for y in (-0.5, 0.0, 0.5)]
    rim = [_hbox((x, 0, 1.18), (0.04, 1.54, 0.05)) for x in (-0.5, 0.5)]
    hinge = [_rod((-0.52, -0.74, 1.3), (-0.52, 0.74, 1.3), 0.018, 8)]
    wheels = [_rod((x, y - 0.03, 0.09), (x, y + 0.03, 0.09), 0.09, 12)
              for x in (-0.33, 0.33) for y in (-0.66, 0.66)]
    forks = [_hbox((x, y, 0.16), (0.1, 0.09, 0.05)) for x in (-0.33, 0.33) for y in (-0.66, 0.66)]
    label = _panel((0.488, 0.25, 0.9), 0.24, 0.16)
    return _drawn("dumpster", "trash_can",
                  [_prim("#24282a", body, *bars, *ribs, *rim),
                   _prim("#33393c", *lids, *hinge, *forks),
                   _prim("#151515", *wheels, rough=0.9), _prim("#d8d8d0", label)],
                  "UH photo 1068_01")


def recycling_tote() -> Asset:
    """A small blue lidded tote, 0.45 x 0.4 x 0.6 m: what UH's "Box" and "Other" recycling
    containers are drawn as. A guess: no photograph shows one."""
    body = _slab([(-0.17, 0.0), (0.17, 0.0), (0.2, 0.55), (-0.2, 0.55)], 0.2)
    lid = _box((0, 0, 0.575), (0.45, 0.43, 0.05))
    slot = _box((0.0, 0, 0.603), (0.06, 0.24, 0.006))
    grips = [_rod((-0.14, s * 0.225, 0.5), (0.14, s * 0.225, 0.5), 0.012, 8) for s in (-1, 1)]
    return _drawn("recycling_tote", "recycling_bin",
                  [_prim("#1f5fb8", body, lid, *grips), _prim("#101418", slot)],
                  "UH photo 1068_01")


# The emergency tower, measured off UH photo 1049_04 against the 0.61 m sign beside it.
CALLBOX_POST_M, CALLBOX_HALF_M = 2.48, 0.115
CALLBOX_BLUE = "#1e8fe0"


def call_box() -> Asset:
    """The blue emergency tower: a square post lettered EMERGENCY downwards, a neck with an
    arm and a white lamp towards +x. Its beacon is `beacon`, so that it can be flashed."""
    h, half = CALLBOX_POST_M, CALLBOX_HALF_M
    blue = [_box((0, 0, h / 2), (2 * half, 2 * half, h)), _box((0, 0, 0.03), (0.3, 0.3, 0.06)),
            _rod((0, 0, h), (0.0, 0, 3.36), 0.05, 8),
            _rod((0, 0, 2.95), (0.12, 0, 3.22), 0.022), _rod((0, 0, 3.22), (0.44, 0, 3.24), 0.03),
            _rod((0.0, 0, 2.74), (0.2, 0, 2.86), 0.018)]
    white = []
    for k in range(4):
        a = k * math.pi / 2
        for i, letter in enumerate("EMERGENCY"):
            at = ((half + 0.003) * math.cos(a), (half + 0.003) * math.sin(a), 2.29 - 0.125 * i)
            white.append(_text(letter, 0.095, at, a))
    lamp = [_tube(0.11, 0.13, 3.02, 3.13, 12), _tube(0.13, 0.07, 3.13, 3.2, 12)]
    lamp = [(v + (0.44, 0, 0), f) for v, f in lamp]
    v, f = _tube(0.05, 0.08, 2.82, 2.87, 8)
    lamp.append((v + (0.2, 0, 0), f))
    return _drawn("emergency_call_box", "emergency_call_box",
                  [_prim(CALLBOX_BLUE, *blue, rough=0.45), _prim("#f2f4f2", *white),
                   _prim("#dfe4e2", *lamp, rough=0.3)], "UH photo 1049_04")


def beacon() -> Asset:
    """The blue light on top of the tower, at its height over the same foot."""
    return _drawn("beacon", "emergency_call_box",
                  [_prim("#1040ff", _tube(0.075, 0.075, 3.36, 3.54, 12),
                         _tube(0.085, 0.03, 3.54, 3.6, 12), rough=0.15)], "UH photo 1049_04")


# Lamp-post banners. UH's survey says which poles carry one (BANNER = Y); the art on them is
# not legible in any photograph, so the cloth is Manoa Green
# (manoa.hawaii.edu/brand/brand-elements/typography-colors.php) with no wording.
BANNER_W, BANNER_H, BANNER_OUT = 0.6, 1.5, 0.09
MANOA_GREEN = "#024731"


def banner_cloth() -> Asset:
    """0.6 x 1.5 m of cloth beside a pole, its foot at z = 0, both faces, in small panels so
    that a wind module can bend it. Its material is `banner_0`."""
    xs = np.linspace(BANNER_OUT, BANNER_OUT + BANNER_W, 5)
    zs = np.linspace(0.0, BANNER_H, 9)
    verts = np.array([(x, 0.0, z) for z in zs for x in xs])
    front = []
    for r in range(8):
        for c in range(4):
            a = r * 5 + c
            front += [(a, a + 1, a + 6), (a, a + 6, a + 5)]
    front = np.array(front)
    faces = np.vstack([front, front[:, ::-1] + len(verts)])
    prim = Primitive(np.vstack([verts, verts + (0, 0.004, 0)]), faces, None,
                     hex_to_linear(MANOA_GREEN))
    return _drawn("banner", "street_light", [prim], "UH photo 1017_01")


def banner_bracket() -> Asset:
    """The two arms the cloth is stretched between."""
    end = BANNER_OUT + BANNER_W + 0.03
    arms = [_rod((0.0, 0, z), (end, 0, z), 0.015) for z in (-0.015, BANNER_H + 0.015)]
    return _drawn("banner_bracket", "street_light", [_prim("#3a3a38", *arms)],
                  "UH photo 1017_01")


# Biki, Honolulu's bike share: teal bikes with a black front basket in grey docks (UH photo
# 1049_02). Sizes are those of a city share bike, not a published Biki sheet.
BIKI_TEAL = "#3fa9b8"


def biki_bike() -> Asset:
    """A step-through share bike, 1.75 m long, facing +x."""
    r, rear, front = 0.31, -0.55, 0.55
    tyres = [_wheel_ring(x, r, r, 0.021, 22, 5) for x in (rear, front)]
    spokes = [_rod((x, 0, r), (x + 0.28 * math.cos(a), 0, r + 0.28 * math.sin(a)), 0.004, 3)
              for x in (rear, front) for a in np.linspace(0.3, 0.3 + 2 * math.pi, 7)[:-1]]
    teal = [_rod((0.42, 0, 0.78), (0.2, 0, 0.36), 0.035),
            _rod((0.2, 0, 0.36), (-0.1, 0, 0.3), 0.035),
            _rod((-0.1, 0, 0.3), (-0.22, 0, 0.74), 0.028),
            _rod((0.42, 0, 0.78), (0.45, 0, 0.94), 0.028),
            *[_rod((-0.1, s * 0.04, 0.3), (rear, s * 0.04, r), 0.014, 4) for s in (-1, 1)],
            *[_rod((-0.19, s * 0.04, 0.62), (rear, s * 0.04, r), 0.012, 4) for s in (-1, 1)],
            *[_rod((0.42, s * 0.04, 0.78), (front, s * 0.04, r), 0.018, 4) for s in (-1, 1)]]
    arc = [(rear + 0.34 * math.cos(q), 0, r + 0.34 * math.sin(q))
           for q in np.linspace(0.35, 2.5, 5)]                          # rear mudguard
    teal += [_rod(p, q, 0.022, 4) for p, q in zip(arc, arc[1:], strict=False)]
    black = [_box((-0.25, 0, 0.83), (0.26, 0.15, 0.06)),
             _rod((-0.22, 0, 0.72), (-0.25, 0, 0.82), 0.015),
             _rod((0.45, 0, 0.94), (0.46, 0, 1.06), 0.018),
             _rod((0.42, -0.29, 1.06), (0.42, 0.29, 1.06), 0.016)]
    for z, half in ((0.74, 0.14), (0.86, 0.16), (0.96, 0.17)):          # the basket's rails
        ring = [(0.56, -half), (0.56 + 1.6 * half, -half), (0.56 + 1.6 * half, half),
                (0.56, half)]
        black += [_rod((p[0], p[1], z), (q[0], q[1], z), 0.009, 3)
                  for p, q in zip(ring, ring[1:] + ring[:1], strict=True)]
    black += [_rod((x, y, 0.74), (x, y, 0.96), 0.007, 3)
              for x in (0.57, 0.68, 0.79) for y in (-0.155, 0.155)]
    black.append(_box((0.68, 0, 0.74), (0.22, 0.27, 0.012)))
    return _drawn("biki_bike", "bike_share_dock",
                  [_prim("#17181a", *tyres, rough=0.9), _prim("#9aa0a4", *spokes),
                   _prim(BIKI_TEAL, *teal, rough=0.4), _prim("#1b1d20", *black)],
                  "UH photo 1049_02")


def biki_post(pitch: float) -> Asset:
    """One dock: a grey post on its stretch of ground rail; the bike noses in from -x."""
    post = _slab([(-0.07, 0.04), (0.09, 0.04), (0.06, 0.72), (-0.1, 0.8), (-0.14, 0.74)], 0.06)
    rail = _box((0.02, 0, 0.02), (0.3, pitch, 0.04))
    return _drawn("biki_post", "bike_share_dock",
                  [_prim("#8d9296", post), _prim("#4a4e52", rail)], "UH photo 1049_02")


def biki_kiosk() -> Asset:
    """The pay station at the end of a dock: its shape is a guess."""
    return _drawn("biki_kiosk", "bike_share_dock",
                  [_prim("#8d9296", _box((0, 0, 0.75), (0.16, 0.45, 1.5))),
                   _prim("#15191c", _box((0.085, 0, 1.2), (0.01, 0.3, 0.28))),
                   _prim(BIKI_TEAL, _box((0, 0, 1.82), (0.06, 0.5, 0.65)))], "UH photo 1049_02")


def slat_bench() -> Asset:
    """A wood-slat bench on a steel frame, 1.8 m long: the benches around the Campus Center
    lawn (UH photos 1055_01, 1055_03)."""
    wood, steel = [], []
    for k in range(5):                                       # seat slats
        wood.append(_box((0, -0.18 + 0.09 * k, 0.45), (1.8, 0.07, 0.05)))
    for k in range(3):                                       # back slats
        wood.append(_box((0, -0.24, 0.62 + 0.1 * k), (1.8, 0.03, 0.07)))
    for x in (-0.78, 0.78):
        steel.append(_box((x, 0, 0.22), (0.05, 0.5, 0.44)))
        steel.append(_box((x, -0.24, 0.62), (0.05, 0.05, 0.5)))
    wv, wf = _join(wood)
    sv, sf = _join(steel)
    return Asset("bench_slat", "bench", [Primitive(wv, wf, None, (0.50, 0.30, 0.18)),
                                         Primitive(sv, sf, None, (0.62, 0.64, 0.66))],
                 {"source": "drawn for this project", "licence": "own work",
                  "from": "UH photos 1055_01, 1055_03"})


def picnic_table() -> Asset:
    """A wooden picnic table with attached benches (UH photos 1016_01, 1163_02)."""
    parts = [_box((0, 0, 0.74), (1.8, 0.75, 0.05))]
    for y in (-0.62, 0.62):
        parts.append(_box((0, y, 0.44), (1.8, 0.26, 0.05)))
    for x in (-0.7, 0.7):
        parts.append(_box((x, 0, 0.37), (0.07, 1.5, 0.05)))
        parts.append(_box((x - 0.0, -0.4, 0.37), (0.07, 0.06, 0.74)))
        parts.append(_box((x - 0.0, 0.4, 0.37), (0.07, 0.06, 0.74)))
    v, f = _join(parts)
    return Asset("picnic_table", "bench", [Primitive(v, f, None, (0.34, 0.22, 0.14))],
                 {"source": "drawn for this project", "licence": "own work",
                  "from": "UH photos 1016_01, 1163_02"})


def cafe_set(umbrella: bool = True) -> Asset:
    """A small metal table with four mesh chairs under a sage-green market umbrella: the sets
    in Sakamaki Hall's courts (UH Campus Environments, 29 May 2026; UH News, December 2016).
    Without `umbrella` it is the table of a covered terrace, or one whose parasol is drawn in
    the colour a walk photograph shows (`walkkit.parasol`)."""
    metal, wood = [], []
    v, f = _tube(0.46, 0.46, 0.71, 0.74, 14)
    metal.append((v, f))
    metal.append(_tube(0.30, 0.05, 0.0, 0.06, 10))
    metal.append(_tube(0.035, 0.035, 0.05, 0.71, 6))
    for k in range(4):
        a = math.pi / 4 + k * math.pi / 2
        c, s = math.cos(a), math.sin(a)
        seat = _box((0.86, 0, 0.44), (0.46, 0.48, 0.03))
        back = _box((1.10, 0, 0.66), (0.03, 0.48, 0.42))
        legs = [_box((x, y, 0.22), (0.03, 0.03, 0.44)) for x in (0.66, 1.07) for y in (-0.21, 0.21)]
        arms = [_box((0.90, y, 0.64), (0.40, 0.03, 0.03)) for y in (-0.24, 0.24)]
        cv, cf = _join([seat, back, *legs, *arms])
        turn = np.array([[c, s, 0], [-s, c, 0], [0, 0, 1]])
        metal.append((cv @ turn, cf))
    wood.append(_tube(0.022, 0.022, 0.7, 2.62, 6))
    n, reach = 8, 1.35
    ang = np.linspace(0, 2 * math.pi, n, endpoint=False)
    rim = np.c_[reach * np.cos(ang), reach * np.sin(ang), np.full(n, 2.08)]
    drop = rim - [0, 0, 0.14]
    verts = np.vstack([rim, drop, [[0, 0, 2.60]]])
    faces = []
    for i in range(n):
        j = (i + 1) % n
        faces += [(i, j, 2 * n), (i + n, j + n, j), (i + n, j, i)]
    # The cloth's underside has points of its own: sharing the top's, the two sides' light
    # cancelled out and the umbrella was black.
    faces += [(a + len(verts), c + len(verts), b + len(verts)) for a, b, c in faces]
    verts = np.vstack([verts, verts])
    mv, mf = _join(metal)
    if not umbrella:
        return Asset("cafe_table", "bench", [Primitive(mv, mf, None, (0.045, 0.045, 0.045))],
                     {"source": "drawn for this project", "licence": "own work",
                      "from": "owner's walk photographs 88_49, 41_88"})
    wv, wf = _join(wood)
    return Asset("cafe_set", "bench", [Primitive(mv, mf, None, (0.045, 0.045, 0.045)),
                                       Primitive(wv, wf, None, (0.42, 0.25, 0.12)),
                                       Primitive(verts, np.array(faces), None,
                                                 (0.20, 0.26, 0.17))],
                 {"source": "drawn for this project", "licence": "own work",
                  "from": "UH Campus Environments, Sakamaki Hall courtyard"})


def hall_table(chair: tuple = (0.045, 0.156, 0.144)) -> Asset:
    """A square dark table with four plain chairs, as they stand in the open hall of UH's Campus
    Center (seen on a photograph of the hall; the sizes are those such furniture has)."""
    steel, color = [_box((0, 0, 0.735), (0.76, 0.76, 0.03)), _box((0, 0, 0.36), (0.07, 0.07, 0.72)),
                    _box((0, 0, 0.015), (0.5, 0.5, 0.03))], []
    for k in range(4):
        c, s = math.cos(k * math.pi / 2), math.sin(k * math.pi / 2)
        turn = np.array([[c, s, 0], [-s, c, 0], [0, 0, 1]])
        cv, cf = _join([_box((0.66, 0, 0.45), (0.42, 0.42, 0.03)),
                        _box((0.88, 0, 0.72), (0.03, 0.42, 0.26))])
        color.append((cv @ turn, cf))
        lv, lf = _join([_box((x, y, 0.22), (0.025, 0.025, 0.44))
                        for x in (0.48, 0.86) for y in (-0.19, 0.19)])
        steel.append((lv @ turn, lf))
    (sv, sf), (cv, cf) = _join(steel), _join(color)
    return Asset("hall_table", "bench", [Primitive(sv, sf, None, (0.03, 0.03, 0.032)),
                                         Primitive(cv, cf, None, chair)],
                 {"source": "drawn for this project", "licence": "own work",
                  "from": "a photograph of the Campus Center's hall"})


def _stone(center, size, seed: int):
    """One rounded stone: a low-poly blob, so a stack of them reads as dry masonry."""
    rng = np.random.default_rng(seed)
    # An octahedron subdivided once, pushed out to a jittered radius: 24 faces a stone.
    base = np.array([[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]],
                    dtype=float)
    faces = [(0, 2, 4), (2, 1, 4), (1, 3, 4), (3, 0, 4),
             (2, 0, 5), (1, 2, 5), (3, 1, 5), (0, 3, 5)]
    verts, out = list(base), []
    mid: dict = {}
    for a, b, c in faces:
        ab, bc, ca = sorted((a, b)), sorted((b, c)), sorted((c, a))
        ids = []
        for pair in (ab, bc, ca):
            key = tuple(pair)
            if key not in mid:
                m = (verts[key[0]] + verts[key[1]]) / 2
                mid[key] = len(verts)
                verts.append(m / max(float(np.linalg.norm(m)), 1e-9))
            ids.append(mid[key])
        ab_, bc_, ca_ = ids
        out += [(a, ab_, ca_), (ab_, b, bc_), (ca_, bc_, c), (ab_, bc_, ca_)]
    v = np.array(verts)
    v = v / np.linalg.norm(v, axis=1, keepdims=True)
    v *= rng.uniform(0.78, 1.0, (len(v), 1))                 # knock it off round
    return v * (np.asarray(size) / 2) + np.asarray(center), np.array(out)


def ahu(width: float = 2.6, depth: float = 2.0, height: float = 1.2) -> Asset:
    """An ahu: a dry-stacked basalt platform, battered, with an upright stone on top.

    UH maps three (layer 6001) and photographs each one (POI_052, POI_053, POI_054). All
    three are the same construction -- rounded dark basalt laid up without mortar, sides
    sloping in towards the top, roughly rectangular in plan -- so the shape here is read
    off those photographs. The size is the default; a courtyard ahu is larger than the
    one at Wise Field, and UH does not publish dimensions, so this is a likeness.
    """
    rng = np.random.default_rng(6001)
    course_h = 0.21
    courses = max(4, int(round(height / course_h)))
    stones = []
    for c in range(courses):
        t = c / max(courses - 1, 1)
        z = height * (c + 0.5) / courses
        w, d = width * (1 - 0.22 * t), depth * (1 - 0.22 * t)          # battered sides
        # Stones are laid shoulder to shoulder and overlap their neighbours, as a dry
        # wall does; each course is offset so the joints do not line up.
        step = 0.26
        nx, ny = max(3, int(round(w / step))), max(3, int(round(d / step)))
        ring = [(x, y) for x in np.linspace(-w / 2, w / 2, nx) for y in (-d / 2, d / 2)]
        ring += [(x, y) for y in np.linspace(-d / 2, d / 2, ny)[1:-1] for x in (-w / 2, w / 2)]
        jog = (step / 2) if c % 2 else 0.0
        for k, (x, y) in enumerate(ring):
            sz = rng.uniform(0.26, 0.40)
            # Pull the stone in towards the core so it is bedded in the wall, not stuck on.
            inset = 0.55
            px = x * (1 - inset * 0.0) + (jog if abs(y) > abs(x) else 0.0)
            py = y + (jog if abs(x) >= abs(y) else 0.0)
            stones.append(_stone((px * 0.94, py * 0.94, z + rng.uniform(-0.03, 0.03)),
                                 (sz, sz, sz * rng.uniform(0.62, 0.88)), seed=c * 97 + k))
    # The core the facing stones are laid against: just inside them, so no gap shows but
    # no flat slab reads through either.
    stones.append(_box((0, 0, height * 0.5), (width * 0.80, depth * 0.78, height * 0.99)))
    # The rubble apron at the foot, which both photographed ahu stand on.
    for k in range(int(round((width + depth) * 2 / 0.3))):
        a = 2 * math.pi * k / max(1, int(round((width + depth) * 2 / 0.3)))
        r = 0.52 * math.hypot(width, depth) * rng.uniform(0.92, 1.04)
        sz = rng.uniform(0.18, 0.28)
        stones.append(_stone((math.cos(a) * r * 0.78, math.sin(a) * r * 0.62, 0.06),
                             (sz, sz, sz * 0.6), seed=500 + k))
    stones.append(_stone((0, 0, height + 0.22), (0.26, 0.22, 0.52), seed=7))  # upright stone
    v, f = _join(stones)
    return Asset("ahu_stone", "ahu", [Primitive(v, f, None, (0.21, 0.20, 0.19))],
                 {"source": "drawn for this project", "licence": "own work",
                  "from": "UH photos POI_052, POI_053, POI_054",
                  "note": "shape from the photographs; UH publishes no dimensions"})


def bike_repair_station() -> Asset:
    """A bike repair stand: a dark green steel post with a tool head, and a pump beside it.

    UH maps four (layer 9002) and photographs them (TPOI_050, TPOI_051, TPOI_362): a
    1.3 m post on a round base plate, a wider head carrying tools on cables, two short
    arms to hang a bike from, and a separate shorter pump post with a chrome shaft. The
    green is the same as UH's bike racks in the same photographs. The number and places of
    the tools, the gauge and the hose are guesses.
    """
    green, chrome = (0.05, 0.33, 0.30), (0.72, 0.74, 0.76)
    steel = [_tube(0.17, 0.17, 0.0, 0.03, 14),              # base plate
             _tube(0.075, 0.075, 0.03, 1.15, 12),           # post
             _cbox((0, 0, 1.28), (0.17, 0.13, 0.30))]       # tool head
    for x in (-0.13, 0.13):                                 # the two short hanging arms
        steel.append(_hbox((x, 0, 1.43), (0.13, 0.045, 0.045)))
        v, f = _tube(0.038, 0.038, 1.43, 1.49, 8)
        steel.append((v + np.array([x * 1.35, 0.0, 0.0]), f))
    pump = [_tube(0.13, 0.13, 0.0, 0.025, 14), _tube(0.055, 0.055, 0.025, 0.72, 12)]
    steel += [(v + np.array([-0.34, 0.0, 0.0]), f) for v, f in pump]
    shaft = [_rod((-0.34, 0, 0.72), (-0.34, 0, 0.96), 0.022, 8),
             _rod((-0.34, -0.11, 0.97), (-0.34, 0.11, 0.97), 0.016, 8),   # T handle
             _rod((-0.34, 0.055, 0.55), (-0.34, 0.085, 0.55), 0.05, 12)]  # gauge
    black = [_rod((-0.34, 0.05, 0.12), (-0.3, 0.14, 0.5), 0.01, 5),       # hose
             _rod((-0.3, 0.14, 0.5), (-0.34, 0.07, 0.68), 0.01, 5)]
    for k, y in enumerate((-0.045, -0.015, 0.015, 0.045)):                # tools on cables
        side = 0.1 if k % 2 else -0.1
        low = 0.86 + 0.03 * k
        black.append(_rod((side * 0.85, y, 1.14), (side, y, low + 0.1), 0.004, 4))
        shaft.append(_rod((side, y, low + 0.1), (side, y, low), 0.011, 6))
    return Asset("bike_repair_station", "bike_repair", [
        Primitive(*_join(steel), None, green), Primitive(*_join(shaft), None, chrome),
        Primitive(*_join(black), None, (0.015, 0.015, 0.017))],
        {"source": "drawn for this project", "licence": "own work",
         "from": "UH photos TPOI_050, TPOI_051, TPOI_362"})
