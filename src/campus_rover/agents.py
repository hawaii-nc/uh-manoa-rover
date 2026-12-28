"""People, bikes, vehicles and animals for the 3D world.

These are simple procedural stand-ins: correct size, pose and label, random
clothes and paint. They let a perception model learn *where* things are and
how big; swap them for rigged characters (see docs) for final appearance.
They go into their own scene so one static world can host many scenarios.

How many, and where, comes from the crowd model the route planner already
uses: expected people per 100 m of walkway at the scenario's time.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from .meshkit import Mesh, Scene, stable_seed
from .rigs import RIDERS

SKIN = [(0.94, 0.80, 0.69), (0.85, 0.66, 0.50), (0.69, 0.50, 0.36), (0.50, 0.34, 0.24),
        (0.36, 0.24, 0.17)]
CLOTHES = [(0.15, 0.25, 0.45), (0.75, 0.15, 0.15), (0.92, 0.92, 0.90), (0.12, 0.12, 0.14),
           (0.10, 0.45, 0.30), (0.85, 0.70, 0.15), (0.55, 0.35, 0.65), (0.90, 0.50, 0.20),
           (0.45, 0.60, 0.80), (0.60, 0.60, 0.62)]
PANTS = [(0.15, 0.17, 0.25), (0.25, 0.25, 0.27), (0.55, 0.47, 0.35), (0.20, 0.28, 0.40),
         (0.75, 0.72, 0.65)]
CAR_PAINT = [(0.85, 0.85, 0.87), (0.10, 0.10, 0.11), (0.55, 0.56, 0.58), (0.60, 0.08, 0.08),
             (0.10, 0.20, 0.45), (0.75, 0.76, 0.78), (0.20, 0.30, 0.25)]

CAR_SIZE_M = (4.8, 1.9)      # the ground a car is given
CAR_DETAIL_M = 45.0          # beyond this from the route a car takes its plainer model


@dataclass
class Scenario:
    name: str = "class_change"
    time: str = "Mon 09:20"
    seed: int = 7
    people_scale: float = 1.0        # multiplies the crowd model's density
    min_people_per_100m: float = 0.6
    wheeled_share: float = 0.12      # share of walkers on bikes or skateboards
    wheelchair_share: float = 0.015  # share of walkers using a wheelchair
    group_share: float = 0.12        # share of walkers who are a knot of people standing still
    seated_share: float = 0.12       # share of the mapped outdoor seats in use (assumption)
    parked_share: float = 0.7        # share of parking stalls with a car in them
    moving_car_every_m: float = 90.0
    carts: int = 4
    chickens: int = 14
    cats: int = 4

    @classmethod
    def from_dict(cls, data: dict) -> Scenario:
        unknown = set(data) - set(cls.__dataclass_fields__)
        if unknown:
            raise ValueError(f"scenario: unknown fields {sorted(unknown)}")
        return cls(**data)


# ---- mesh helpers ------------------------------------------------------------------


def _mat(scene: Scene, prefix: str, rgb, **kw) -> str:
    name = f"{prefix}_{int(rgb[0] * 255):02x}{int(rgb[1] * 255):02x}{int(rgb[2] * 255):02x}"
    return scene.material(name, rgb, **kw)


def _local(x, y, yaw, dx, dy):
    """Offset (dx forward, dy left) from (x, y) facing yaw."""
    c, s = math.cos(yaw), math.sin(yaw)
    return x + dx * c - dy * s, y + dx * s + dy * c


SPOKE_D = 0.002          # 14 gauge plain-gauge spoke wire, the common commuter build


def wheel(mesh: Mesh, x, y, z, yaw, radius, width=0.08, segments=10,
          band: float | None = None, spokes: int = 0, hub_d: float = 0.05,
          spoke_mesh: Mesh | None = None) -> None:
    """Upright wheel rolling along yaw, centered at (x, y, z).

    `band` is the depth of the tyre-and-rim ring. Left at None the wheel is a solid
    disc, which is what a car wheel, a castor and a cart wheel really are. Given a
    depth, the wheel is drawn as the open ring it really is, with `spokes` spokes and
    a hub inside it -- a bicycle or a wheelchair wheel is mostly ground seen through
    it, and a solid disc hands the camera an opaque 0.68 m circle, puts the wheel in
    the depth label where the pavement is, and calls the pavement `bicycle`.

    Sizes are the common build, not a measurement of any particular wheel: a 700C
    commuter rim (622 mm bead seat) under a 28-35 mm tyre is about 45 mm of tyre and
    rim on 32 spokes; a 24 in wheelchair wheel is about 40 mm on 36."""
    ang = np.linspace(0, 2 * math.pi, segments, endpoint=False)
    c, s = math.cos(yaw), math.sin(yaw)

    def at(r, a, side):
        f = r * math.cos(a)
        return (x + f * c - side * s, y + f * s + side * c, z + r * math.sin(a))

    nseg = segments
    if band is None:
        pts = [at(radius, a, side) for side in (-width / 2, width / 2) for a in ang]
        faces = []
        for i in range(nseg):
            j = (i + 1) % nseg
            faces += [(i, j, j + nseg), (i, j + nseg, i + nseg)]          # tread
        for i in range(1, nseg - 1):
            faces += [(0, i + 1, i), (nseg, nseg + i, nseg + i + 1)]      # two flat sides
        mesh.add(pts, faces)
        return

    inner = max(radius - band, radius * 0.1)
    pts = [at(r, a, side) for r in (radius, inner)
           for side in (-width / 2, width / 2) for a in ang]
    o0, o1, i0, i1 = 0, nseg, 2 * nseg, 3 * nseg        # outer/inner ring, near/far side
    faces = []
    for k in range(nseg):
        j = (k + 1) % nseg
        faces += [(o0 + k, o0 + j, o1 + j), (o0 + k, o1 + j, o1 + k)]     # tread
        faces += [(i0 + j, i0 + k, i1 + k), (i0 + j, i1 + k, i1 + j)]     # inside the rim
        faces += [(o0 + k, i0 + k, i0 + j), (o0 + k, i0 + j, o0 + j)]     # the two faces
        faces += [(o1 + j, i1 + j, i1 + k), (o1 + j, i1 + k, o1 + k)]     #   of the ring
    mesh.add(pts, faces)
    if spokes <= 0:
        return

    sm = spoke_mesh if spoke_mesh is not None else mesh
    half, t = width / 2, SPOKE_D / 2
    for k in range(spokes):
        a = 2 * math.pi * k / spokes
        # The spoke runs out along the rim plane; it is laced to alternating flange sides.
        side = (half * 0.55) * (1 if k % 2 else -1)
        ends = []
        for r in (hub_d / 2, inner):
            for dp in (-t, t):                 # across the spoke, in the wheel's plane
                pa = a + dp / max(r, 1e-3)
                for ds in (-t, t):             # and across the axle
                    ends.append(at(r, pa, side + ds))
        sm.add(ends, [(0, 1, 3), (0, 3, 2), (4, 7, 5), (4, 6, 7),
                      (0, 2, 6), (0, 6, 4), (1, 5, 7), (1, 7, 3),
                      (0, 4, 5), (0, 5, 1), (2, 3, 7), (2, 7, 6)])
    wheel(sm, x, y, z, yaw, hub_d / 2, width * 1.5, segments=8)           # the hub shell


HAIR = [(0.06, 0.05, 0.05), (0.12, 0.08, 0.06), (0.25, 0.16, 0.10), (0.45, 0.32, 0.18),
        (0.62, 0.60, 0.58), (0.78, 0.66, 0.38)]
SHOES = [(0.08, 0.08, 0.09), (0.88, 0.88, 0.86), (0.30, 0.22, 0.16), (0.55, 0.12, 0.10),
         (0.12, 0.30, 0.50)]
# Rubber slippers ("slippahs") are the usual footwear in Hawaiʻi: a flat sole, skin above.


def _limb(mesh: Mesh, p0, p1, r0: float, r1: float, seg: int = 6, stretch: float = 1.0,
          yaw: float = 0.0) -> None:
    """A tapered tube from p0 to p1 (world x, y, z), optionally wider across the body."""
    a, b = np.asarray(p0, float), np.asarray(p1, float)
    axis = b - a
    n = np.linalg.norm(axis)
    if n < 1e-6:
        return
    axis /= n
    ref = np.array([0.0, 0.0, 1.0]) if abs(axis[2]) < 0.95 else np.array([1.0, 0.0, 0.0])
    u = np.cross(ref, axis)
    u /= np.linalg.norm(u)
    v = np.cross(axis, u)
    ang = np.linspace(0, 2 * math.pi, seg, endpoint=False)
    side = np.array([-math.sin(yaw), math.cos(yaw), 0.0])      # across the shoulders
    verts = []
    for p, r in ((a, r0), (b, r1)):
        for t in ang:
            off = (u * math.cos(t) + v * math.sin(t)) * r
            if stretch != 1.0:
                off = off + side * np.dot(off, side) * (stretch - 1.0)
            verts.append(p + off)
    i = np.arange(seg)
    j = (i + 1) % seg
    faces = np.r_[np.c_[i, j, j + seg], np.c_[i, j + seg, i + seg]]
    verts.append(b)
    faces = np.r_[faces, np.c_[i + seg, j + seg, np.full(seg, 2 * seg)]]       # close the top
    mesh.add(np.asarray(verts), faces)


def person_models(library: dict | None, pose: str) -> list:
    """The posed Rocketbox people for one pose, in a stable order."""
    return [a for name, a in sorted((library or {}).items())
            if a.cls == "person" and a.meta.get("pose") == pose]


def put_person(scene: Scene, group: str, x, y, z, yaw, rng, pose: str = "walk",
               seated: float = 0.0, library: dict | None = None) -> str:
    """One person, from a photographed rigged avatar if the library has one for this pose,
    else the procedural stand-in. Returns which was used."""
    models = person_models(library, pose)
    if models:
        scene.place(models[int(rng.integers(len(models)))], group, x, y, z, yaw)
        return "model"
    add_person(scene, group, x, y, z, yaw, rng, seated=seated)
    return "procedural"


def add_person(scene: Scene, group: str, x, y, z, yaw, rng, seated: float = 0.0) -> None:
    """A standing, walking or seated person: head with hair, neck, torso, arms with elbows, legs
    with knees, shoes, often a backpack. About 300 triangles, so a crowd stays light.
    `seated` lowers the hips (for riders)."""
    scale = float(rng.uniform(0.9, 1.08))
    skin = _mat(scene, "skin", SKIN[rng.integers(len(SKIN))])
    shirt_rgb = CLOTHES[rng.integers(len(CLOTHES))]
    shirt = _mat(scene, "cloth", shirt_rgb)
    pants_rgb = PANTS[rng.integers(len(PANTS))]
    shorts = rng.random() < 0.55                       # warm island: shorts are common
    pants = _mat(scene, "cloth", pants_rgb)
    hair = _mat(scene, "hair", HAIR[rng.integers(len(HAIR))], roughness=0.9)
    shoes = _mat(scene, "shoe", SHOES[rng.integers(len(SHOES))])
    m_skin, m_shirt = scene.mesh(group, "person", skin), scene.mesh(group, "person", shirt)
    m_pants, m_hair = scene.mesh(group, "person", pants), scene.mesh(group, "person", hair)
    m_shoe = scene.mesh(group, "person", shoes)

    def at(f, s, h):                                    # forward, left, height in the body frame
        px, py = _local(x, y, yaw, f * scale, s * scale)
        return (px, py, z + h * scale)

    walking = not seated and rng.random() < 0.7
    swing = float(rng.uniform(-1, 1)) * 0.38 if walking else 0.0          # stride, radians
    hip_h = 0.93 - seated
    if seated:
        thigh = 0.42
        for side in (0.09, -0.09):                      # thighs forward, shins down
            knee = at(thigh, side, hip_h + 0.0)
            ankle = at(thigh + 0.04, side, hip_h - 0.43)
            _limb(m_pants, at(0, side, hip_h), knee, 0.075, 0.056, 6, 1.0, yaw)
            _limb(m_skin if shorts else m_pants, knee, ankle, 0.054, 0.04, 6, 1.0, yaw)
            _limb(m_shoe, at(thigh + 0.0, side, hip_h - 0.46), at(thigh + 0.17, side, hip_h - 0.46),
                  0.045, 0.04, 5, 1.0, yaw)
    else:
        for side, sg in ((0.09, 1), (-0.09, -1)):
            a = swing * sg
            knee = at(math.sin(a) * 0.43, side, hip_h - math.cos(a) * 0.43)
            back = max(-a, 0) * 0.5                       # the trailing knee bends
            ankle = at(math.sin(a) * 0.43 - math.sin(a - back) * 0.42, side,
                       hip_h - math.cos(a) * 0.43 - math.cos(a - back) * 0.42)
            _limb(m_pants, at(0, side, hip_h), knee, 0.078, 0.057, 6, 1.0, yaw)
            _limb(m_skin if shorts else m_pants, knee, ankle, 0.054, 0.039, 6, 1.0, yaw)
            _limb(m_shoe, (ankle[0], ankle[1], ankle[2] + 0.03 * scale),
                  at(math.sin(a) * 0.43 - math.sin(a - back) * 0.42 + 0.17, side,
                     0.03 + max(0, 0.0)), 0.05, 0.042, 5, 1.0, yaw)
    shoulder_h = hip_h + 0.56
    _limb(m_shirt, at(0, 0, hip_h), at(0, 0, shoulder_h), 0.145, 0.165, 8, 1.35, yaw)    # torso
    _limb(m_pants, at(0, 0, hip_h - 0.06), at(0, 0, hip_h + 0.1), 0.15, 0.15, 8, 1.3, yaw)  # hips
    for side, sg in ((0.2, 1), (-0.2, -1)):
        a = -swing * sg * 0.9                              # arms swing against the legs
        elbow = at(math.sin(a) * 0.29, side, shoulder_h - 0.02 - math.cos(a) * 0.29)
        wrist = at(math.sin(a) * 0.29 + math.sin(a + 0.25 + max(a, 0) * 0.5) * 0.27, side,
                   shoulder_h - 0.02 - math.cos(a) * 0.29
                   - math.cos(a + 0.25 + max(a, 0) * 0.5) * 0.27)
        _limb(m_shirt, at(0, side, shoulder_h - 0.02), elbow, 0.05, 0.043, 6, 1.0, yaw)
        _limb(m_skin, elbow, wrist, 0.04, 0.032, 6, 1.0, yaw)
        m_skin.blob(wrist, (0.035 * scale,) * 3, seed=1, detail=0, wobble=0.0)
    _limb(m_skin, at(0, 0, shoulder_h), at(0.01, 0, shoulder_h + 0.09), 0.05, 0.045, 6, 1.0, yaw)
    head = at(0.015, 0, shoulder_h + 0.2)
    m_skin.blob(head, (0.095 * scale, 0.082 * scale, 0.115 * scale), seed=3, detail=1, wobble=0.0)
    cap = rng.random() < 0.18
    hr = at(0.0, 0, shoulder_h + 0.235)
    m_hair.blob(hr, (0.1 * scale, 0.088 * scale, 0.1 * scale), seed=5, detail=1, wobble=0.0)
    if cap:
        m_shirt.blob(at(0.03, 0, shoulder_h + 0.255), (0.115 * scale, 0.095 * scale, 0.05 * scale),
                     seed=7, detail=0, wobble=0.0)
    if rng.random() < 0.5:      # backpack: half the students carry one
        pack = _mat(scene, "cloth", PANTS[rng.integers(len(PANTS))])
        bx, by = _local(x, y, yaw, -0.17 * scale, 0.0)
        scene.mesh(group, "person", pack).box(
            (bx, by, z + (hip_h + 0.1) * scale), (0.15 * scale, 0.3 * scale, 0.42 * scale), yaw)


def add_bicycle(scene: Scene, group: str, x, y, z, yaw, rng, rider: bool = True) -> None:
    """A diamond-frame bicycle facing `yaw`, wheels on the ground at `z`.

    Drawn as the tubes a bicycle is made of -- top and down tube, seat tube, seat and
    chain stays, fork -- because the thing the rover has to see is mostly the gaps
    between them. The earlier version was four boxes in an H, which gave a parked
    bike twice the silhouette it has. Geometry is a 1.04 m wheelbase on 700C wheels,
    the common commuter, not a measurement of any particular bicycle."""
    frame_mat = _mat(scene, "paint", CAR_PAINT[rng.integers(len(CAR_PAINT))], roughness=0.4)
    tire = scene.material("rubber", (0.06, 0.06, 0.06))
    wheels = scene.mesh(group, "bicycle", tire)
    frame = scene.mesh(group, "bicycle", frame_mat)
    spoke = scene.mesh(group, "bicycle", scene.material("spoke", (0.72, 0.73, 0.75),
                                                        roughness=0.3, metallic=0.7))
    for d in (0.52, -0.52):
        wx, wy = _local(x, y, yaw, d, 0.0)
        wheel(wheels, wx, wy, z + 0.34, yaw, 0.34, 0.05, segments=20,
              band=0.045, spokes=32, spoke_mesh=spoke)

    def tube(mesh, a, b, r0, r1=None, dy=0.0):
        """A tube between two (forward, up) points in the bicycle's own frame."""
        ax, ay = _local(x, y, yaw, a[0], dy)
        bx, by = _local(x, y, yaw, b[0], dy)
        _limb(mesh, (ax, ay, z + a[1]), (bx, by, z + b[1]), r0, r1 if r1 else r0, 6, 1.0, yaw)

    bb, seat_top = (-0.05, 0.27), (-0.21, 0.80)          # bottom bracket, top of seat tube
    head_lo, head_hi = (0.37, 0.56), (0.44, 0.78)        # head tube
    rear, front = (-0.52, 0.34), (0.52, 0.34)            # the two hubs
    tube(frame, seat_top, head_hi, 0.014)                                 # top tube
    tube(frame, bb, head_lo, 0.018)                                       # down tube
    tube(frame, bb, seat_top, 0.016)                                      # seat tube
    tube(frame, head_lo, head_hi, 0.019)                                  # head tube
    for dy in (0.028, -0.028):
        tube(frame, seat_top, rear, 0.010, 0.008, dy)                     # seat stays
        tube(frame, bb, rear, 0.012, 0.009, dy)                           # chain stays
        tube(frame, head_lo, front, 0.014, 0.010, dy)                     # fork blades
    tube(frame, seat_top, (-0.23, 0.90), 0.014)                           # seat post
    tube(frame, head_hi, (0.45, 0.98), 0.012)                             # stem and riser
    hx, hy = _local(x, y, yaw, 0.45, 0.0)
    frame.box((hx, hy, z + 0.98), (0.04, 0.46, 0.035), yaw)               # handlebar
    sx, sy = _local(x, y, yaw, -0.23, 0.0)
    frame.box((sx, sy, z + 0.90), (0.24, 0.13, 0.055), yaw)               # saddle, on the post
    cx, cy = _local(x, y, yaw, bb[0], 0.0)
    wheel(frame, cx, cy, z + bb[1], yaw, 0.085, 0.09, segments=8)         # crank and chainring
    if rider:
        rx, ry = _local(x, y, yaw, -0.12, 0.0)
        add_person(scene, group, rx, ry, z + 0.42, yaw, rng, seated=0.28)


# Parked bicycles: (frame type, frame colour linear, steering turned deg, lean deg, front wheel
# gone, locked, share of the racks). Which bikes are on campus is not surveyed: a marked guess.
PARKED_BIKES = (
    ("road", (0.42, 0.04, 0.03), 6.0, 1.5, False, True, 0.20),
    ("mountain", (0.03, 0.03, 0.035), -3.0, -1.0, False, False, 0.22),
    ("step", (0.04, 0.22, 0.24), 6.0, 2.0, False, True, 0.20),
    ("road", (0.62, 0.63, 0.62), -5.0, -1.5, False, False, 0.17),
    ("step", (0.62, 0.52, 0.36), -6.0, 1.0, False, False, 0.15),
    ("mountain", (0.05, 0.11, 0.38), 3.0, -1.0, True, True, 0.06),
)


def parked_bicycle(n: int):
    """One of the six parked bicycles as a shared model, facing +x, standing at the origin.

    The same 1.04 m wheelbase as `add_bicycle`, with the frame's type, the bars turned as they
    were left, a lean on the rack, now and then a lock or a wheel gone."""
    from .assets import Asset, Primitive

    kind, colour, steer, lean, stripped, locked, _ = PARKED_BIKES[n]
    frame, tire, metal, fork, ftire, fmetal, lock = (Mesh() for _ in range(7))
    wide = {"road": 0.028, "mountain": 0.045, "step": 0.038}[kind]
    for d, t, m in ((-0.52, tire, metal), (0.52, ftire, fmetal)):
        if not (stripped and d > 0):
            wheel(t, d, 0.0, 0.34, 0.0, 0.34, wide, segments=22, band=0.028 + wide / 3,
                  spokes=18, spoke_mesh=m)

    def tube(mesh, a, b, r, dy=0.0):
        _limb(mesh, (a[0], dy, a[1]), (b[0], dy, b[1]), r, r, 5, 1.0, 0.0)

    bb, seat_top = (-0.05, 0.27), (-0.21, 0.80)
    head_lo, head_hi = (0.37, 0.56), (0.44, 0.78)
    rear, front = (-0.52, 0.34), (0.52, 0.34)
    thick = 0.022 if kind == "mountain" else 0.016
    if kind == "step":                                   # a low bar, swept down to the bracket
        tube(frame, (-0.12, 0.50), (0.39, 0.64), 0.015)
    else:
        tube(frame, seat_top if kind == "road" else (-0.18, 0.72), head_hi, thick - 0.003)
    tube(frame, bb, head_lo, thick + 0.002)
    tube(frame, bb, seat_top, thick)
    tube(frame, head_lo, head_hi, 0.020)
    for dy in (0.028, -0.028):
        tube(frame, seat_top, rear, 0.010, dy)
        tube(frame, bb, rear, 0.011, dy)
        tube(fork, head_lo, front, 0.013, dy)
    tube(metal, seat_top, (-0.23, 0.90), 0.013)
    frame.box((-0.23, 0.0, 0.875), (0.24, 0.10 if kind == "road" else 0.16, 0.05), 0.0)
    wheel(metal, bb[0], 0.0, bb[1], 0.0, 0.085, 0.07, segments=8)
    for side in (1, -1):                                 # cranks and pedals
        tube(metal, bb, (bb[0] + 0.13 * side, bb[1] - 0.10 * side), 0.010, 0.07 * side)
        tire.box((bb[0] + 0.13 * side, 0.10 * side, bb[1] - 0.10 * side - 0.01),
                 (0.09, 0.07, 0.02), 0.0)
    top = 0.94 if kind == "road" else 1.06 if kind == "step" else 0.98
    tube(fork, head_hi, (0.45, top), 0.012)
    half = 0.20 if kind == "road" else 0.33 if kind == "mountain" else 0.27
    _limb(fork, (0.45, -half, top), (0.45, half, top), 0.012, 0.012, 5, 1.0, 0.0)
    for side in (1, -1):
        if kind == "road":                               # drops
            _limb(tire, (0.45, side * half, top), (0.54, side * half, top - 0.03),
                  0.014, 0.014, 5, 1.0, 0.0)
            _limb(tire, (0.54, side * half, top - 0.03), (0.50, side * half, top - 0.13),
                  0.014, 0.014, 5, 1.0, 0.0)
        else:                                            # grips, swept back on a step-through
            back = 0.10 if kind == "step" else 0.0
            _limb(tire, (0.45, side * half, top), (0.45 - back, side * (half + 0.05), top),
                  0.017, 0.017, 5, 1.0, 0.0)
    if locked:                                           # a U-lock through the rear wheel
        for a, b in (((-0.30, -0.07, 0.36), (-0.30, -0.07, 0.56)),
                     ((-0.30, 0.07, 0.36), (-0.30, 0.07, 0.56)),
                     ((-0.30, -0.07, 0.56), (-0.30, 0.07, 0.56)),
                     ((-0.30, -0.07, 0.36), (-0.30, 0.07, 0.36))):
            _limb(lock, a, b, 0.011, 0.011, 5, 1.0, 0.0)

    foot = np.array([head_lo[0], 0.0, head_lo[1]])
    axis = np.array([head_hi[0] - head_lo[0], 0.0, head_hi[1] - head_lo[1]])
    axis /= np.linalg.norm(axis)
    a = math.radians(steer)
    cross = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
    turn = np.eye(3) + math.sin(a) * cross + (1 - math.cos(a)) * cross @ cross
    roll = math.radians(lean)
    over = np.array([[1, 0, 0], [0, math.cos(roll), -math.sin(roll)],
                     [0, math.sin(roll), math.cos(roll)]])
    # without its front wheel a bike tips forward on to the fork's ends
    tip = math.atan2(rear[1] - 0.02, front[0] - rear[0]) if stripped else 0.0
    hub = np.array([rear[0], 0.0, rear[1]])
    nose = np.array([[math.cos(tip), 0, math.sin(tip)], [0, 1, 0],
                     [-math.sin(tip), 0, math.cos(tip)]])
    black = (0.015, 0.015, 0.015)
    prims = []
    for mesh, steered, color, rough, metallic in (
            (frame, False, colour, 0.4, 0.0), (fork, True, colour, 0.4, 0.0),
            (tire, False, black, 0.9, 0.0), (ftire, True, black, 0.9, 0.0),
            (metal, False, (0.45, 0.46, 0.48), 0.3, 0.7), (fmetal, True, (0.45, 0.46, 0.48),
                                                          0.3, 0.7),
            (lock, False, (0.55, 0.36, 0.02), 0.5, 0.0)):
        if not mesh.verts:
            continue
        v, f = mesh.arrays()
        if steered:
            v = (v - foot) @ turn.T + foot
        v = (v - hub) @ nose.T + hub
        prims.append(Primitive(v @ over.T, f, None, color, roughness=rough, metallic=metallic))
    return Asset(f"bicycle_parked_{n}", "bicycle", prims,
                 {"archetype": "bicycle", "source": "drawn for this project",
                  "guess": "frame types, colours, locks and how each was left"})


def add_board(scene: Scene, group: str, x, y, z, yaw) -> None:
    """A skateboard: a deck 0.8 x 0.2 m with its ends turned up, on four small wheels."""
    board = scene.mesh(group, "skateboard", scene.material("board", (0.35, 0.22, 0.12)))
    board.box((x, y, z + 0.085), (0.56, 0.2, 0.012), yaw)
    wheels = scene.mesh(group, "skateboard", scene.material("board_wheel", (0.85, 0.82, 0.72)))
    for end in (1, -1):
        a, b = _local(x, y, yaw, 0.28 * end, 0.0), _local(x, y, yaw, 0.40 * end, 0.0)
        _limb(board, (*a, z + 0.085), (*b, z + 0.115), 0.012, 0.010, 6, 8.0, yaw + math.pi / 2)
        for dy in (0.075, -0.075):
            wx, wy = _local(x, y, yaw, 0.20 * end, dy)
            wheel(wheels, wx, wy, z + 0.027, yaw, 0.027, 0.03, segments=8)


def add_skateboarder(scene: Scene, group: str, x, y, z, yaw, rng) -> None:
    add_board(scene, group, x, y, z, yaw)
    add_person(scene, group, x, y, z + 0.11, yaw + math.pi / 2, rng)


def add_car(scene: Scene, group: str, x, y, z, yaw, rng) -> None:
    """One drawn car as plain triangles, for an export that has no shared models."""
    from .vehicles import Fleet

    for p in Fleet().pick(rng).prims:
        c, s = math.cos(yaw), math.sin(yaw)
        turned = p.verts @ np.array([[c, s, 0.0], [-s, c, 0.0], [0.0, 0.0, 1.0]]) + (x, y, z)
        look = _mat(scene, "car", p.color, roughness=p.roughness, metallic=p.metallic)
        scene.mesh(group, "car", look).add(turned, p.faces)


def add_wheelchair(scene: Scene, group: str, x, y, z, yaw, rng, library=None,
                   rider: bool = True) -> None:
    """A manual wheelchair with someone in it, facing `yaw`.

    A sidewalk rover has to recognise one: it is the width of two walkers, it cannot take a
    kerb the rover can, and it is the reason a ramp matters. Sizes are the common manual
    chair — 0.62 m overall width, 0.30 m rear wheels, seat 0.50 m up — not a measurement of
    any particular chair."""
    frame_mat = _mat(scene, "paint", [(0.10, 0.10, 0.12), (0.20, 0.25, 0.45),
                                      (0.45, 0.12, 0.12)][rng.integers(3)], roughness=0.45)
    frame = scene.mesh(group, "wheelchair", frame_mat)
    tire = scene.mesh(group, "wheelchair", scene.material("rubber", (0.06, 0.06, 0.06)))
    rim = scene.mesh(group, "wheelchair", scene.material("rim", (0.72, 0.73, 0.75),
                                                         roughness=0.35, metallic=0.6))
    for dy in (0.29, -0.29):                       # rear wheels, and the hand rim outside them
        wx, wy = _local(x, y, yaw, -0.10, dy)
        wheel(tire, wx, wy, z + 0.30, yaw, 0.30, 0.03, segments=20,
              band=0.040, spokes=36, spoke_mesh=rim)
        rx, ry = _local(x, y, yaw, -0.10, dy * 1.12)
        wheel(rim, rx, ry, z + 0.30, yaw, 0.25, 0.015, segments=20, band=0.02)
    for dy in (0.20, -0.20):                       # front casters
        cx, cy = _local(x, y, yaw, 0.38, dy)
        wheel(tire, cx, cy, z + 0.08, yaw, 0.08, 0.03, segments=10)
        frame.box((cx, cy, z + 0.28), (0.04, 0.04, 0.40), yaw)
    sx, sy = _local(x, y, yaw, 0.08, 0.0)
    frame.box((sx, sy, z + 0.49), (0.44, 0.46, 0.06), yaw)                  # seat
    bx, by = _local(x, y, yaw, -0.15, 0.0)
    frame.box((bx, by, z + 0.74), (0.05, 0.46, 0.46), yaw)                  # backrest
    for dy in (0.25, -0.25):
        ax, ay = _local(x, y, yaw, 0.05, dy)
        frame.box((ax, ay, z + 0.69), (0.40, 0.05, 0.05), yaw)              # armrest
        hx, hy = _local(x, y, yaw, -0.18, dy * 0.8)
        frame.box((hx, hy, z + 1.00), (0.05, 0.05, 0.14), yaw)              # push handle
        fx, fy = _local(x, y, yaw, 0.40, dy * 0.7)
        frame.box((fx, fy, z + 0.14), (0.20, 0.12, 0.03), yaw)              # footplate
    # Hips at the seat, so the thighs run forward over it and the shins drop to the plate.
    # Someone in a wheelchair is sitting in a chair, which is a pose the posed Rocketbox
    # avatars have (`sit`, the same one a bench takes), so the rover sees a person and not
    # a stand-in. A cyclist and a skateboarder have no pose in that library -- nothing in
    # Rocketbox's 400 animations rides anything -- and keep the procedural person rather
    # than wear a chair-sit on a bicycle.
    if rider:
        put_person(scene, group, sx, sy, z, yaw, rng, pose="sit", seated=0.38, library=library)


def add_cart(scene: Scene, group: str, x, y, z, yaw, rng) -> None:
    """Utility / golf cart, the kind campus staff drive on walkways."""
    from .roadmotion import add_cart_model

    add_cart_model(scene, group, x, y, z, yaw,
                   [(0.92, 0.92, 0.9), (0.1, 0.35, 0.2)][rng.integers(2)])


def add_chicken(scene: Scene, group: str, x, y, z, yaw, rng) -> None:
    colors = [(0.45, 0.22, 0.10), (0.12, 0.10, 0.09), (0.85, 0.80, 0.70), (0.60, 0.35, 0.15)]
    body = scene.mesh(group, "chicken", _mat(scene, "fur", colors[rng.integers(len(colors))]))
    body.blob((x, y, z + 0.2), (0.17, 0.11, 0.12), wobble=0.0)
    hx, hy = _local(x, y, yaw, 0.14, 0.0)
    body.blob((hx, hy, z + 0.34), (0.055, 0.05, 0.06), wobble=0.0)
    tx, ty = _local(x, y, yaw, -0.17, 0.0)
    body.blob((tx, ty, z + 0.3), (0.08, 0.03, 0.1), wobble=0.0)
    comb = scene.mesh(group, "chicken", scene.material("comb", (0.8, 0.1, 0.1)))
    comb.box((hx, hy, z + 0.39), (0.06, 0.015, 0.04), yaw)
    for dy in (0.04, -0.04):
        lx, ly = _local(x, y, yaw, 0.0, dy)
        comb.box((lx, ly, z), (0.015, 0.015, 0.1), yaw)


def add_cat(scene: Scene, group: str, x, y, z, yaw, rng) -> None:
    colors = [(0.15, 0.14, 0.13), (0.75, 0.50, 0.25), (0.55, 0.55, 0.55), (0.9, 0.88, 0.82)]
    body = scene.mesh(group, "cat", _mat(scene, "fur", colors[rng.integers(len(colors))]))
    body.blob((x, y, z + 0.2), (0.22, 0.09, 0.1), wobble=0.0)
    hx, hy = _local(x, y, yaw, 0.24, 0.0)
    body.blob((hx, hy, z + 0.27), (0.075, 0.07, 0.07), wobble=0.0)
    tx, ty = _local(x, y, yaw, -0.28, 0.0)
    body.box((tx, ty, z + 0.2), (0.04, 0.04, 0.26), yaw)
    for dx in (0.14, -0.14):
        for dy in (0.05, -0.05):
            lx, ly = _local(x, y, yaw, dx, dy)
            body.box((lx, ly, z), (0.035, 0.035, 0.14), yaw)


# ---- placement ---------------------------------------------------------------------


def populate(scene: Scene, site, graph, model, ground_z, bbox, scenario: Scenario,
             road_segments: list[dict] | None = None, surface=None, library=None,
             route=None, within=None, pavement=None, alive=None, stall_lines=None,
             indoors=None, walls=None) -> dict:
    """Fill `scene` with agents for one scenario. Returns counts per class.

    ground_z(x, y) -> elevation. `surface(x, y)` -> "grass" | "walkway" | "road" (optional).
    `route` is the line the rover drives: cars far from it are drawn with less detail.
    `within` is the ground that is drawn, a polygon: nothing is put down outside it.
    `pavement` is the surveyed road surface: a driven car stands on it with all four wheels. The
    centrelines the cars follow come from another map, which runs some of them over a walkway.
    `stall_lines` are the painted lines between stalls (`parking.py`).
    `indoors` is the floor of the open halls inside buildings, a polygon: people walk there, but
    nobody rides or drives. `walls` (`motion.Walls`) is what is drawn shut: no walk goes through it,
    and whoever the scenario has behind it is left out (`behind_walls` in the counts).
    `alive` = `{"rigs": [names of people with a skeleton], "clear": free ground or None}`: people
    then go to `scene.motion` with what they do and the walk they are on, instead of being drawn
    in one pose. It is the same crowd either way, person for person. Driven cars go there too;
    the chickens and cats are left to `wildlife.plan`, which knows where the birds are as well.
    """
    from .crowd import CrowdModel
    from .schedule import WeekTime

    rng = np.random.default_rng(scenario.seed)
    when = WeekTime.parse(scenario.time)
    crowd = CrowdModel.from_site(site, graph)
    counts = dict.fromkeys(["person", "bicycle", "skateboard", "wheelchair", "car", "cart",
                            "chicken", "cat"], 0)
    x0, y0, x1, y1 = bbox
    groups = seated = 0

    if within is not None:
        import shapely

        shapely.prepare(within)

    pen = Scene() if alive else scene       # drawn all the same, so that the dice fall alike
    dice = np.random.default_rng(scenario.seed + 1)

    def live(who, act, x, y, z, yaw, **more) -> None:
        """Someone who is animated: `act` as in docs/LIVING_CAMPUS.md."""
        if alive:
            cast = [r for r in alive["rigs"] if act not in ("ride", "skate") or r in RIDERS]
            cast = cast or alive["rigs"]
            rig = cast[int(dice.integers(len(cast)))] if cast else None
            scene.motion.append({"who": who, "act": act, "rig": rig, "yaw": round(float(yaw), 3),
                                 "xyz": [round(float(v), 3) for v in (x, y, z)], **more})

    def inside(x, y) -> bool:
        return (x0 + 2 < x < x1 - 2 and y0 + 2 < y < y1 - 2
                and (within is None or bool(shapely.contains_xy(within, x, y))))

    def z_at(x, y) -> float:
        return float(ground_z(x, y))

    def in_hall(x, y) -> bool:
        return indoors is not None and indoors.contains(Point(x, y))

    from shapely.geometry import Point

    from .assets import of_class
    from .parking import BACKED_IN, parking
    from .roadmotion import footprint, site_traffic
    from .vehicles import Fleet

    car_models = of_class(library or {}, "car")
    fleet = Fleet()

    if pavement is not None:
        import shapely

        shapely.prepare(pavement)
    taken: list = []                   # the ground each car stands on

    def room(x, y, yaw):
        """The ground a car would cover, or None where it would leave the road or hit one."""
        import shapely

        half = CAR_SIZE_M[0] / 2, CAR_SIZE_M[1] / 2
        ground = shapely.Polygon([_local(x, y, yaw, a * half[0], b * half[1])
                                  for a, b in ((1, 1), (-1, 1), (-1, -1), (1, -1))])
        if pavement is not None and not pavement.covers(ground):
            return None
        return None if any(ground.intersects(o) for o in taken) else ground

    def car(x, y, yaw, to=scene) -> None:
        """A car model from the library if it holds any, else one drawn by `vehicles`."""
        far = route is not None and route.distance(Point(x, y)) > CAR_DETAIL_M
        model = (car_models[rng.integers(len(car_models))] if car_models
                 else fleet.pick(rng, lod=int(far)))
        to.place(model, "agents/cars", x, y, z_at(x, y), yaw)

    setting_out: list = []             # walks are planned once it is known who stands where
    # People (and riders) along walkways, as many as the crowd model expects.
    for u, v, data in graph.g.edges(data=True):
        (ax, ay), (bx, by) = graph.xy(u), graph.xy(v)
        length = math.dist((ax, ay), (bx, by))
        if length < 0.5 or data.get("closed") or not (inside(ax, ay) and inside(bx, by)):
            continue
        if data.get("kind") == "crosswalk" and data.get("tier") == "candidate":
            continue                  # only a suggested line across a road: nobody walks there
        roadside = data.get("zone") == "roadside"
        density = max(crowd.density(u, v, when) * scenario.people_scale,
                      scenario.min_people_per_100m * (0.3 if roadside else 1.0))
        yaw = math.atan2(by - ay, bx - ax)
        for _ in range(rng.poisson(density * length / 100.0)):
            t = rng.uniform(0, 1)
            side = rng.uniform(-1.1, 1.1) + (3.2 if roadside else 0.0)   # roadside = sidewalk
            px, py = _local(ax + (bx - ax) * t, ay + (by - ay) * t, yaw, 0.0, side)
            turned = rng.random() < 0.5
            heading = yaw + (math.pi if turned else 0.0) + rng.normal(0, 0.15)

            def goes(who, act, x=px, y=py, face=heading, turned=turned, t=t, side=side,
                     ends=(u, v)) -> None:
                setting_out.append((who, act, x, y, face,
                                    (*ends[::-1], 1 - t, -side) if turned else (*ends, t, side)))
            # Cumulative shares over one draw, so a scenario's shares mean what they say.
            on_foot = data.get("kind") != "stairs"
            rolls = on_foot and not in_hall((ax + bx) / 2, (ay + by) / 2)
            roll = rng.random()
            bikes = scenario.wheeled_share * 0.6
            cuts = [scenario.wheelchair_share if on_foot else 0.0, scenario.group_share,
                    bikes if rolls else 0.0,
                    (scenario.wheeled_share - bikes) if rolls else 0.0]
            edge = [sum(cuts[:k + 1]) for k in range(len(cuts))]
            if roll < edge[0]:
                goes("wheelchair_user", "wheel")
                add_wheelchair(pen, "agents/wheelchairs", px, py, z_at(px, py), heading,
                               rng, library=library)
                scene.record("agent", "wheelchair_user", px, py, z_at(px, py), heading,
                             cls="wheelchair", activity="rolling", path=data.get("kind"))
                counts["wheelchair"] += 1
                counts["person"] += 1
            elif roll < edge[1]:
                # A knot of people standing still: the rover has to go round it, not through
                # it, and nobody in it faces the way the path runs.
                groups += 1
                size = int(rng.integers(2, 5))
                ring = rng.uniform(0, 2 * math.pi)
                radius = 0.45 + 0.10 * size
                for k in range(size):
                    a = ring + 2 * math.pi * k / size
                    gx, gy = px + radius * math.cos(a), py + radius * math.sin(a)
                    if not inside(gx, gy):
                        continue
                    face = a + math.pi + rng.normal(0, 0.2)     # turned in, towards the others
                    live("person", "listen" if k else "talk", gx, gy, z_at(gx, gy), face,
                         group=groups)
                    put_person(pen, "agents/people", gx, gy, z_at(gx, gy), face,
                               rng, pose="stand", library=library)
                    scene.record("agent", "person", gx, gy, z_at(gx, gy), face, cls="person",
                                 activity="standing", group=groups, path=data.get("kind"))
                    counts["person"] += 1
            elif roll < edge[2]:
                goes("cyclist", "ride")
                add_bicycle(pen, "agents/bicycles", px, py, z_at(px, py), heading, rng)
                scene.record("agent", "cyclist", px, py, z_at(px, py), heading, cls="bicycle",
                             activity="riding", path=data.get("kind"))
                counts["bicycle"] += 1
                counts["person"] += 1
            elif roll < edge[3]:
                goes("skateboarder", "skate")
                add_skateboarder(pen, "agents/skateboards", px, py, z_at(px, py), heading, rng)
                scene.record("agent", "skateboarder", px, py, z_at(px, py), heading,
                             cls="skateboard", activity="riding", path=data.get("kind"))
                counts["skateboard"] += 1
                counts["person"] += 1
            else:
                goes("walking", "walk")
                put_person(pen, "agents/people", px, py, z_at(px, py), heading, rng,
                           pose="walk", library=library)
                scene.record("agent", "person", px, py, z_at(px, py), heading, cls="person",
                             activity="walking", path=data.get("kind"))
                counts["person"] += 1

    # Seated people, only on seats the campus survey actually maps (UH's Outdoor Seating
    # layer). Where someone sits is data; that a share of seats are taken is an assumption,
    # since nothing records how busy a bench is. Skip the seats world.py did not build — a
    # mapped seat that falls inside a building footprint has no bench under it here.
    from .campus_model import inside_any_building
    from .headings import site_facing

    looks = site_facing(site, model)
    for prop in model.props if model else []:
        if prop.cls != "bench" or not inside(*prop.xy):
            continue
        if model is not None and inside_any_building(model, prop.xy):
            continue
        bx, by = prop.xy
        front = looks(bx, by)                         # the facing world.py gave it
        bench_yaw = (stable_seed(bx, by) % 8) * math.pi / 4 if front is None else front
        bench_yaw -= math.pi / 2
        table = prop.props.get("type") == "table"
        # slat bench: seat 0.45 m up, back at local -y, so a sitter faces +y. Picnic table:
        # a bench each side at local y = +/-0.62, 0.44 m up, both facing the table.
        places = [(0.62, -math.pi / 2), (-0.62, math.pi / 2)] if table else [(0.06, 0.0)]
        for offset, turn in places:
            for along in (-0.45, 0.45):
                if rng.random() >= scenario.seated_share:
                    continue
                sx, sy = _local(bx, by, bench_yaw, along, offset)
                if not inside(sx, sy):
                    continue
                face = bench_yaw + math.pi / 2 + turn
                # The bench sits at the ground under its own centre, so a sitter has to use
                # that height too: on a slope the ground under the seat is not the same.
                bz = z_at(bx, by)
                live("person", "sit", sx, sy, bz, face, seat=0.43 if not table else 0.44,
                     table=table)
                put_person(pen, "agents/people", sx, sy, bz, face, rng,
                           pose="sit", seated=0.43 if not table else 0.44, library=library)
                scene.record("agent", "person", sx, sy, bz, face, cls="person",
                             activity="seated", on="picnic_table" if table else "bench")
                counts["person"] += 1
                seated += 1

    # Parked bikes at bike racks: how many is the dice of the scenario; which bike has its own, so
    # nothing drawn after them moves. Where each stands is the rack's own (`racks.py`), as
    # world.py built it: lockers and the cage show none.
    from . import racks

    bikes_made: dict = {}
    pick = np.random.default_rng(scenario.seed + 3)
    share = np.array([b[-1] for b in PARKED_BIKES])
    stands = racks.site_stands(site, model) if model else {}
    for prop in model.props if model else []:
        if prop.cls == "bike_rack" and inside(*prop.xy):
            rng.uniform(0, math.pi)                      # the die the rack's heading was
            held = int(rng.integers(1, 5))
            stand = stands.get(prop.xy)
            for i in sorted(pick.choice(4, held, replace=False)):
                rng.integers(len(CAR_PAINT))                      # the die a frame's paint was
                if stand is None or i >= len(stand.slots):
                    continue
                px, py, face = stand.slots[i]
                n = int(pick.choice(len(share), p=share / share.sum()))
                if n not in bikes_made:
                    bikes_made[n] = parked_bicycle(n)
                scene.place(bikes_made[n], "agents/bicycles", px, py, z_at(px, py), face)
                scene.record("agent", "parked_bicycle", px, py, z_at(px, py), face,
                             cls="bicycle", activity="parked", model=bikes_made[n].name)
                counts["bicycle"] += 1

    # Cars: parked in mapped stalls, and a few driving on the roads.
    roads = [s for s in road_segments or [] if s.get("class") in
             ("service", "residential", "tertiary", "secondary", "unclassified")]

    def road_heading(x, y) -> float:
        best, best_d = 0.0, 1e9
        for seg in roads:
            for a, b in zip(seg["coords"], seg["coords"][1:], strict=False):
                d = math.dist(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), (x, y))
                if d < best_d:
                    best, best_d = math.atan2(b[1] - a[1], b[0] - a[0]), d
        return best

    parked, moving, stood = [], 0, []
    bays = [s for s in model.vehicle_spawns if s.cls != "moped_stall"] if model else []
    # `streetkit` parks the mopeds: UH's layer of the bays says how many fit.
    park = parking(stall_lines, pavement, [s.xy for s in bays],
                   lambda x, y: surface is not None and surface(x, y) == "walkway")
    for stall in bays:
        x, y = stall.xy
        if not inside(x, y):
            continue
        if rng.random() < scenario.parked_share:
            pose = park(x, y, lambda x=x, y=y: road_heading(x, y) + math.pi / 2)
            if pose is None:
                continue
            x, y, yaw = pose
            ground = footprint(x, y, yaw)
            if any(math.dist(at, (x, y)) < CAR_SIZE_M[0] and g.intersection(ground).area > 0.6
                   for at, g in stood):
                continue                             # two points in one stall, or a bent row
            stood.append(((x, y), ground))
            car(x, y, yaw + (math.pi if rng.random() < BACKED_IN else 0.0))
            parked.append(ground)
            taken.append(Point(x, y).buffer(CAR_SIZE_M[1] / 2))
            counts["car"] += 1
    for seg in roads:
        if seg.get("subclass") in ("parking_aisle", "driveway"):
            continue
        for a, b in zip(seg["coords"], seg["coords"][1:], strict=False):
            length = math.dist(a, b)
            for _ in range(rng.poisson(length / scenario.moving_car_every_m)):
                t = rng.uniform(0, 1)
                yaw = math.atan2(b[1] - a[1], b[0] - a[0])
                forward = rng.random() < 0.5
                px, py = _local(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, yaw, 0.0,
                                -1.5 if forward else 1.5)
                ground = room(px, py, yaw) if inside(px, py) else None
                if ground is not None:
                    car(px, py, yaw if forward else yaw + math.pi, pen)
                    moving += 1
                    taken.append(ground)
                    counts["car"] += 1

    # Carts on walkways, chickens on grass, cats near buildings.
    walk_edges = [(u, v) for u, v, d in graph.g.edges(data=True)
                  if d.get("kind") == "walkway" and inside(*graph.xy(u)) and inside(*graph.xy(v))
                  and not in_hall(*np.mean([graph.xy(u), graph.xy(v)], axis=0))]
    for _ in range(min(scenario.carts, len(walk_edges))):
        u, v = walk_edges[rng.integers(len(walk_edges))]
        (ax, ay), (bx, by) = graph.xy(u), graph.xy(v)
        t = rng.uniform(0.2, 0.8)
        px, py = ax + (bx - ax) * t, ay + (by - ay) * t
        setting_out.append(("cart", "drive", px, py, math.atan2(by - ay, bx - ax),
                            (u, v, t, 0.0)))
        add_cart(pen, "agents/carts", px, py, z_at(px, py), math.atan2(by - ay, bx - ax), rng)
        scene.record("agent", "cart", px, py, z_at(px, py), math.atan2(by - ay, bx - ax),
                     cls="cart")
        counts["cart"] += 1
    placed, tries = 0, 0
    while placed < scenario.chickens + scenario.cats and tries < 4000 and walk_edges:
        tries += 1
        u, v = walk_edges[rng.integers(len(walk_edges))]
        ax, ay = graph.xy(u)
        px, py = ax + rng.uniform(-9, 9), ay + rng.uniform(-9, 9)
        if not inside(px, py) or (surface and surface(px, py) != "grass"):
            continue
        yaw = rng.uniform(0, 2 * math.pi)
        if placed < scenario.chickens:
            add_chicken(pen, "agents/animals", px, py, z_at(px, py), yaw, rng)
            pen.record("agent", "chicken", px, py, z_at(px, py), yaw, cls="chicken")
            counts["chicken"] += 1
        else:
            add_cat(pen, "agents/animals", px, py, z_at(px, py), yaw, rng)
            pen.record("agent", "cat", px, py, z_at(px, py), yaw, cls="cat")
            counts["cat"] += 1
        placed += 1
    if alive:
        from .motion import Walks, round_people

        still = [m["xyz"][:2] for m in scene.motion]
        walks = Walks(graph, [e.xy for e in model.entrances] if model else [], inside, z_at,
                      round_people(alive.get("clear"), still),
                      in_hall if indoors is not None else None, walls)
        for who, act, x, y, face, start in setting_out:
            if start[:2] in walks.sealed:       # behind or in a wall that is drawn shut
                counts["behind_walls"] = counts.get("behind_walls", 0) + 1
                continue
            way = walks.walk(*start, who, dice)
            live(who, act if way else "stand", x, y, z_at(x, y), face, **(way or {}))
        scene.motion += site_traffic(site, road_segments or [], z_at, pavement, bbox, within,
                                     parked, moving, scenario.seed + 2)
    return counts
