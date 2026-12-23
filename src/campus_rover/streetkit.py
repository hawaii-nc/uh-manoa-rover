"""Street objects UH's map layers hold and the model did not draw: bus and shuttle stops,
outdoor vending machines, the staffed parking kiosks, accessible-stall signs, survey benchmarks
and the food trucks. Positions come from the layers; every shape and colour here is a plain,
marked likeness at a usual published size, with no logos or artwork.

Each model faces +x. The class each one is labelled with is the nearest the traversal table
already knows:

- thebus_stop, shuttle_stop, accessible_sign: `bulletin_board` (a sign on a post)
- vending_machine: `mailbox` (a solid metal cabinet)
- parking_kiosk: `building` (UH's layer is "Visitor Staffed Kiosks": a booth, not a pay machine)
- food_truck: `car` (the traversal table has no `vehicle`; parked cars are `car`)
- survey_benchmark: `walkway` (a disc flush with the ground is ground)

EV chargers are already drawn by `world.add_prop`. ATMs and water refill points are left out.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Callable
from pathlib import Path

import numpy as np

from .assets import Asset, Primitive
from .furniture import _box, _join, _tube
from .meshkit import stable_seed

LAYERS = {
    "thebus_stops": "thebus_stop",
    "rainbow_shuttle_stops": "shuttle_stop",
    "vending_machines": "vending_machine",
    "parking_kiosks": "parking_kiosk",
    "accessible_parking": "accessible_sign",
    "survey_benchmarks": "survey_benchmark",
    "food_trucks": "food_truck",
}
GROUND_FLOORS = {None, "", "01", "1", "GroundLevel"}
# A sign stands at the head of its stall: half a 5.5 m stall back from the surveyed point.
STALL_HALF_M = 2.75
TRUCK_L, TRUCK_W = 6.0, 2.2
DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
GUESS = ("street objects: positions are UH's, but their shapes, sizes and colours are plain "
         "likenesses no UH photo was read for; headings are towards the nearest road (stops, "
         "signs), along the food truck row, or arbitrary; an accessible sign stands 2.75 m "
         "behind its stall's point; food trucks are drawn as on the chosen weekday")

WHITE, DARK, METAL = (0.82, 0.82, 0.80), (0.06, 0.07, 0.08), (0.42, 0.44, 0.46)


def _asset(name: str, cls: str, *coloured) -> Asset:
    """One primitive per (colour, [parts])."""
    prims = []
    for colour, parts in coloured:
        v, f = _join(parts)
        prims.append(Primitive(v, f, None, colour))
    return Asset(name, cls, prims, {"source": "drawn for this project", "licence": "own work"})


def stop_sign(name: str, blade: tuple[float, float, float]) -> Asset:
    """A post with a 0.3 x 0.45 m blade, its bottom 2.1 m up, with a white band."""
    return _asset(name, "bulletin_board",
                  (METAL, [_tube(0.03, 0.03, 0.0, 2.55, 8)]),
                  (blade, [_box((0.18, 0, 2.325), (0.3, 0.03, 0.45))]),
                  (WHITE, [_box((0.18, 0, 2.38), (0.3, 0.036, 0.09))]))


def vending_machine() -> Asset:
    """0.95 m wide, 0.85 m deep, 1.83 m tall; glass front beside a coloured panel."""
    return _asset("vending_machine", "mailbox",
                  ((0.12, 0.13, 0.15), [_box((-0.01, 0, 0.915), (0.83, 0.95, 1.83))]),
                  (DARK, [_box((0.415, -0.12, 1.1), (0.02, 0.62, 1.25))]),
                  ((0.55, 0.12, 0.10), [_box((0.415, 0.32, 1.1), (0.02, 0.22, 1.25))]))


def parking_booth() -> Asset:
    """An attendant's booth 1.5 m square and 2.5 m tall, windows all round."""
    return _asset("parking_booth", "building",
                  (WHITE, [_box((0, 0, 0.5), (1.4, 1.4, 1.0)),
                           *[_box((x, y, 1.6), (0.08, 0.08, 1.2))
                             for x in (-0.66, 0.66) for y in (-0.66, 0.66)],
                           _box((0, 0, 2.35), (1.5, 1.5, 0.3))]),
                  (DARK, [_box((0, 0, 1.6), (1.3, 1.3, 1.2))]))


def accessible_sign() -> Asset:
    """A 2.1 m post with a blue 0.3 x 0.45 m plate and a simple white wheelchair figure."""
    wheel = [_box((0.031, 0.08 * math.cos(a), 1.78 + 0.08 * math.sin(a)), (0.004, 0.03, 0.03))
             for a in np.linspace(0.6, 2 * math.pi - 0.6, 9)]
    return _asset("accessible_sign", "bulletin_board",
                  (METAL, [_tube(0.025, 0.025, 0.0, 2.08, 8)]),
                  ((0.02, 0.16, 0.55), [_box((0.028, 0, 1.875), (0.004, 0.3, 0.45))]),
                  (WHITE, [_box((0.031, 0.01, 2.02), (0.004, 0.045, 0.045)),   # head
                           _box((0.031, 0.01, 1.91), (0.004, 0.03, 0.13)),     # back
                           _box((0.031, -0.035, 1.84), (0.004, 0.1, 0.03)),    # lap
                           *wheel]))


def benchmark_disc() -> Asset:
    """A 9 cm brass disc, 8 mm proud so it shows above the ground."""
    disc = _asset("benchmark_disc", "walkway",
                  ((0.55, 0.42, 0.16), [_tube(0.045, 0.045, 0.0, 0.008, 16)]))
    disc.prims[0].metallic, disc.prims[0].roughness = 1.0, 0.45
    return disc


def food_truck() -> Asset:
    """6 x 2.2 x 2.9 m: a step van, its serving hatch and awning on +y, the cab at +x."""
    from .vehicles import _Parts, _wheel

    parts, wide = _Parts(), 1.06
    # The side seen from +y, clockwise from the back of the sill: a box with a raked windscreen.
    side = [(-2.95, 0.45), (-2.95, 2.8), (-2.85, 2.9), (1.95, 2.9), (2.15, 2.8), (2.55, 1.6),
            (2.88, 1.45), (2.95, 1.3), (2.95, 0.45)]
    parts.both_sides("paint", [[(x, wide, z) for x, z in (side[0], side[k], side[k + 1])]
                               for k in range(1, len(side) - 1)])
    for (x0, z0), (x1, z1) in zip(side[:-1], side[1:], strict=True):
        parts.quad("paint", (x0, wide, z0), (x0, -wide, z0), (x1, -wide, z1), (x1, wide, z1))
    parts.quad("dark", (-2.95, -wide, 0.45), (-2.95, wide, 0.45), (2.95, wide, 0.45),
               (2.95, -wide, 0.45))
    # The windscreen lies on the rake, 1 cm proud of it; a side window follows the same line.
    a, b = (2.194 + 0.01, 2.68), (2.517 + 0.01, 1.71)
    parts.quad("glass", (b[0], -0.94, b[1]), (b[0], 0.94, b[1]), (a[0], 0.94, a[1]),
               (a[0], -0.94, a[1]))
    y = wide + 0.008
    parts.both_sides("glass", [[(1.4, y, 1.62), (1.4, y, 2.5), (2.12, y, 2.5)],
                               [(1.4, y, 1.62), (2.12, y, 2.5), (2.4, y, 1.62)]])
    parts.both_sides("lamp", [[(2.96, 0.95, 0.85), (2.96, 0.7, 0.85), (2.96, 0.7, 1.02)][::-1],
                              [(2.96, 0.95, 0.85), (2.96, 0.7, 1.02), (2.96, 0.95, 1.02)][::-1]])
    parts.both_sides("tail", [[(-2.96, 0.98, 0.8), (-2.96, 0.86, 0.8), (-2.96, 0.86, 1.1)],
                              [(-2.96, 0.98, 0.8), (-2.96, 0.86, 1.1), (-2.96, 0.98, 1.1)]])
    for x in (-1.75, 2.0):
        _wheel(parts, x, wide + 0.02, 0.4, seg=20)
    prims = parts.primitives(WHITE)
    # The hatch: a dark opening, its shelf, the awning on two stays, the bumpers.
    hatch = [(-0.9, 1.075, 1.75), (2.4, 0.03, 0.9)]
    for colour, boxes in ((DARK, [hatch]),
                          (METAL, [[(-0.9, 1.2, 1.27), (2.5, 0.28, 0.04)],
                                   [(2.97, 0, 0.55), (0.06, 2.1, 0.2)],
                                   [(-2.97, 0, 0.5), (0.06, 2.1, 0.14)]]),
                          ((0.55, 0.12, 0.10), [[(-0.9, 1.4, 2.26), (2.7, 0.66, 0.05)]])):
        v, f = _join([_box(*b) for b in boxes])
        prims.append(Primitive(v, f, None, colour))
    return Asset("food_truck", "car", prims,
                 {"source": "drawn for this project", "licence": "own work"})


def models() -> dict[str, Asset]:
    return {"thebus_stop": stop_sign("thebus_stop", (0.75, 0.50, 0.04)),
            "shuttle_stop": stop_sign("shuttle_stop", (0.03, 0.32, 0.14)),
            "vending_machine": vending_machine(), "parking_kiosk": parking_booth(),
            "accessible_sign": accessible_sign(), "survey_benchmark": benchmark_disc(),
            "food_truck": food_truck()}


def street_props(layers_dir, bbox) -> list[tuple]:
    """(kind, x, y, heading, attrs) for each drawable point in the box. The layers give no
    heading, so it is None. Points UH puts on an upper floor, or retired, are left out."""
    x0, y0, x1, y1 = bbox
    out = []
    for stem, kind in LAYERS.items():
        path = Path(layers_dir) / f"{stem}.geojson"
        if not path.exists():
            continue
        for f in json.loads(path.read_text()).get("features", []):
            geom, attrs = f.get("geometry") or {}, f.get("properties") or {}
            if geom.get("type") != "Point" or attrs.get("FLOOR") not in GROUND_FLOORS:
                continue
            if attrs.get("STATUS") not in (None, "", "Active"):
                continue
            x, y = geom["coordinates"][:2]
            if x0 <= x <= x1 and y0 <= y <= y1:
                out.append((kind, float(x), float(y), None, attrs))
    return out


def open_on(hours, day: str) -> bool:
    """Whether UH's `HOURS` ("Tue- Fri: 10 am- 2 pm") includes the day; unstated counts."""
    head = str(hours or "").split(":")[0]
    found = False
    for a, b in re.findall(r"(Mon|Tue|Wed|Thu|Fri|Sat|Sun)\w*(?:\s*-\s*(Mon|Tue|Wed|Thu|Fri"
                           r"|Sat|Sun))?", head):
        found = True
        if DAYS.index(a) <= DAYS.index(day) <= DAYS.index(b or a):
            return True
    return not found


def facing_roads(lines) -> Callable:
    """`facing(x, y)`: the heading from a point to the nearest road line, or None without one.
    `lines` are coordinate lists, or (coords, width) pairs as `build_world` holds them."""
    segs = []
    for line in lines:
        coords = line[0] if isinstance(line, tuple) else line
        segs += [(p[:2], q[:2]) for p, q in zip(coords, coords[1:], strict=False)]
    ab = np.array(segs, float).reshape(-1, 2, 2)

    def facing(x, y):
        if not len(ab):
            return None
        a, d = ab[:, 0], ab[:, 1] - ab[:, 0]
        t = np.clip(((np.array([x, y]) - a) * d).sum(1) / np.maximum((d * d).sum(1), 1e-9), 0, 1)
        off = a + d * t[:, None] - (x, y)
        dx, dy = off[np.argmin((off * off).sum(1))]
        return math.atan2(dy, dx)

    return facing


def _row_heading(points: list) -> float:
    """The way a row of trucks runs: each one's line to its nearest neighbour, averaged as
    directions without a sense (doubled angles)."""
    if len(points) < 2:
        return 0.0
    sx = sy = 0.0
    for p in points:
        q = min((q for q in points if q != p), key=lambda q: math.dist(p, q), default=p)
        a = 2 * math.atan2(q[1] - p[1], q[0] - p[0])
        sx, sy = sx + math.cos(a), sy + math.sin(a)
    return math.atan2(sy, sx) / 2


def add_street(scene, props, ground_z: Callable, indoors: Callable, facing: Callable,
               day: str = "Mon", walked: Callable = lambda x, y: False) -> dict:
    """Place the models and return counts by kind, what was left out, and the guess line.

    `walked(x, y)`: is this a path? UH surveyed the stall, not its sign post, and a post whose
    place is worked out must not come to stand in somebody's way."""
    library = models()
    counts: dict = {}
    row = _row_heading([(x, y) for kind, x, y, _, _ in props if kind == "food_truck"])
    trucks: list = []

    def note(key):
        counts[key] = counts.get(key, 0) + 1

    for kind, x, y, heading, attrs in props:
        if kind == "food_truck" and not open_on(attrs.get("HOURS"), day):
            note("skipped_closed")
            continue
        yaw = heading
        if yaw is None and kind in ("thebus_stop", "shuttle_stop", "accessible_sign"):
            yaw = facing(x, y)
        if yaw is None:
            yaw = (row if kind == "food_truck" else 0.0 if kind == "survey_benchmark"
                   else (stable_seed(x, y) % 8) * math.pi / 4)
        if kind == "accessible_sign":
            x, y = x - STALL_HALF_M * math.cos(yaw), y - STALL_HALF_M * math.sin(yaw)
            if walked(x, y):
                note("skipped_on_a_path")
                continue
        if indoors(x, y):
            note("skipped_indoors")
            continue
        if kind == "food_truck":
            # UH's points can be closer than a truck is long; two cannot share the ground.
            c, s = math.cos(yaw), math.sin(yaw)
            if any(abs((x - u) * c + (y - v) * s) < TRUCK_L
                   and abs((y - v) * c - (x - u) * s) < TRUCK_W for u, v in trucks):
                note("skipped_overlap")
                continue
            trucks.append((x, y))
        asset, z = library[kind], float(ground_z(x, y))
        scene.place(asset, "props", x, y, z, yaw)
        scene.record("prop", kind, x, y, z, yaw, cls=asset.cls, model=asset.name,
                     size_m=[round(float(v), 3) for v in asset.size])
        note(kind)
    counts["guess"] = GUESS
    return counts
