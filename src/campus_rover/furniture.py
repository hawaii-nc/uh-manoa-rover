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


def drum_lamp(height: float = 5.0) -> Asset:
    """A pole with a flat drum shade, 5 m tall (scale it to the surveyed height)."""
    pole = _join([_tube(0.09, 0.09, 0.0, 0.25), _tube(0.065, 0.045, 0.25, height - 0.25)])
    shade_v, shade_f = _join([_tube(0.38, 0.36, height - 0.3, height - 0.08, 12)])
    glow_v, glow_f = _tube(0.33, 0.33, height - 0.305, height - 0.30, 12)
    prims = [Primitive(pole[0], pole[1], None, (0.13, 0.11, 0.10)),
             Primitive(shade_v, shade_f, None, (0.10, 0.09, 0.09)),
             Primitive(glow_v, glow_f, None, (0.95, 0.93, 0.80))]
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
    glow = square(0.22, 0.22, height - 0.265, height - 0.258)
    return Asset("lamp_shoebox", "street_light",
                 [Primitive(pole[0], pole[1], None, white),
                  Primitive(base[0], base[1], None, stub),
                  Primitive(glow[0], glow[1], None, (0.80, 0.78, 0.70))],
                 {"source": "drawn for this project", "licence": "own work",
                  "from": "UH photos 1162_02, 1162_04, 1163_04"})


def slotted_trash_can() -> Asset:
    """A white drum with dark slots, 0.95 m tall (UH photo 1055_03)."""
    body = _tube(0.30, 0.30, 0.0, 0.95, 12)
    cap = _tube(0.31, 0.31, 0.95, 1.0, 12)
    slots = []
    for k in range(6):
        a = 2 * math.pi * k / 6
        for z in (0.35, 0.55, 0.75):
            c, s = math.cos(a), math.sin(a)
            slots.append((np.array([[0.305 * c - 0.04 * s, 0.305 * s + 0.04 * c, z],
                                    [0.305 * c + 0.04 * s, 0.305 * s - 0.04 * c, z],
                                    [0.305 * c + 0.04 * s, 0.305 * s - 0.04 * c, z + 0.12],
                                    [0.305 * c - 0.04 * s, 0.305 * s + 0.04 * c, z + 0.12]]),
                          np.array([[0, 1, 2], [0, 2, 3]])))
    sv, sf = _join(slots)
    white = _join([body, cap])
    return Asset("trash_can_slotted", "trash_can",
                 [Primitive(white[0], white[1], None, (0.86, 0.87, 0.86)),
                  Primitive(sv, sf, None, (0.15, 0.16, 0.16))],
                 {"source": "drawn for this project", "licence": "own work",
                  "from": "UH photo 1055_03"})


def _box(center, size):
    sx, sy, sz = (v / 2 for v in size)
    v = np.array([[x * sx, y * sy, z * sz] for z in (-1, 1) for y in (-1, 1) for x in (-1, 1)])
    f = [(0, 2, 1), (1, 2, 3), (4, 5, 6), (5, 7, 6), (0, 1, 4), (1, 5, 4), (2, 6, 3), (3, 6, 7),
         (0, 4, 2), (2, 4, 6), (1, 3, 5), (3, 7, 5)]
    return v + np.asarray(center), np.array(f)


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


def cafe_set() -> Asset:
    """A small metal table with four mesh chairs under a sage-green market umbrella: the sets
    in Sakamaki Hall's courts (UH Campus Environments, 29 May 2026; UH News, December 2016)."""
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
    wv, wf = _join(wood)
    return Asset("cafe_set", "bench", [Primitive(mv, mf, None, (0.045, 0.045, 0.045)),
                                       Primitive(wv, wf, None, (0.42, 0.25, 0.12)),
                                       Primitive(verts, np.array(faces), None,
                                                 (0.20, 0.26, 0.17))],
                 {"source": "drawn for this project", "licence": "own work",
                  "from": "UH Campus Environments, Sakamaki Hall courtyard"})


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
    green is the same as UH's bike racks in the same photographs.
    """
    green, chrome = (0.05, 0.33, 0.30), (0.72, 0.74, 0.76)
    steel = [_tube(0.17, 0.17, 0.0, 0.03, 12),              # base plate
             _tube(0.075, 0.075, 0.03, 1.15, 10),           # post
             _box((0, 0, 1.28), (0.17, 0.13, 0.30))]        # tool head
    for x in (-0.13, 0.13):                                 # the two short hanging arms
        steel.append(_box((x, 0, 1.43), (0.13, 0.045, 0.045)))
        steel.append((_tube(0.038, 0.038, 1.43, 1.49, 8)[0] + np.array([x * 1.35, 0.0, 0.0]),
                      _tube(0.038, 0.038, 1.43, 1.49, 8)[1]))
    pump = [_tube(0.13, 0.13, 0.0, 0.025, 12), _tube(0.055, 0.055, 0.025, 0.72, 10)]
    pump = [(v + np.array([-0.34, 0.0, 0.0]), f) for v, f in pump]
    shaft, sf = _tube(0.022, 0.022, 0.72, 0.98, 8)
    sv, sfaces = _join([(shaft + np.array([-0.34, 0.0, 0.0]), sf)])
    gv, gf = _join(steel + pump)
    return Asset("bike_repair_station", "bike_repair", [
        Primitive(gv, gf, None, green), Primitive(sv, sfaces, None, chrome)],
        {"source": "drawn for this project", "licence": "own work",
         "from": "UH photos TPOI_050, TPOI_051, TPOI_362"})
