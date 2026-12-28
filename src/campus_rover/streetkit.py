"""Street objects along the routes: bus and shuttle stops, outdoor vending machines, the staffed
parking kiosks, accessible-stall signs, survey benchmarks, food trucks, parked mopeds, emergency
towers, refuse and recycling containers, Biki docks and lamp-post banners. Positions come from
UH's layers; the few things no layer holds (a speed bump, its sign, two wheel stops) are read off
a photograph against the mapped walls and roads and listed in `sites/<site>/street.yaml`. Every
shape is a plain likeness, with no logos or artwork.

Each model faces +x. The class each one is labelled with is the nearest the traversal table
already knows:

- thebus_stop, shuttle_stop, accessible_sign: `bulletin_board` (a sign on a post)
- vending_machine: `mailbox` (a solid metal cabinet)
- parking_kiosk: `building` (UH's layer is "Visitor Staffed Kiosks": a booth, not a pay machine)
- food_truck: `car` (the traversal table has no `vehicle`; parked cars are `car`)
- survey_benchmark: `walkway` (a disc flush with the ground is ground)
- moped: `bicycle` (the two-wheeler the table knows)
- speed_bump: `road`; wheel_stop: `curb`; speed_sign: `bulletin_board`
- bollard, gate_post: `column`; utility_cabinet: `mailbox`
- water_barrier, hoarding (a construction fence): `fence`; pipe_rail: `rail`
- the shapes of `walkkit` (trailers, tent, parasols, banners, planters...): as they say there

A `street.yaml` entry may also say `under_roof` (it stands in a covered way, so inside a
building's outline) and `replaces_m` (UH's points of the same kind that near are this thing,
seen, and are left out). A `banner` entry names the lamp post it hangs on and its `design`.

EV chargers are already drawn by `world.add_prop`. ATMs and water refill points are left out.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Callable
from pathlib import Path

import numpy as np
import yaml

from . import furniture, walkkit
from .assets import Asset, Primitive
from .furniture import (
    _box,
    _cbox,
    _drawn,
    _hbox,
    _join,
    _panel,
    _prim,
    _rod,
    _slab,
    _text,
    _tube,
)
from .meshkit import stable_seed
from .vehicles import MOPED_PAINTS, moped

LAYERS = {
    "thebus_stops": "thebus_stop",
    "rainbow_shuttle_stops": "shuttle_stop",
    "vending_machines": "vending_machine",
    "parking_kiosks": "parking_kiosk",
    "accessible_parking": "accessible_sign",
    "survey_benchmarks": "survey_benchmark",
    "food_trucks": "food_truck",
    "moped_parking": "moped_bay",
    "visitor_moped": "moped_bay",
    "emergency_call_boxes": "emergency_call_box",
    "recycling": "recycling_bin",
    "refuse": "trash_can",
    "biki_stops": "bike_share_dock",
}
GROUND_FLOORS = {None, "", "01", "1", "GroundLevel"}
# A sign stands at the head of its stall: half a 5.5 m stall back from the surveyed point.
STALL_HALF_M = 2.75
TRUCK_L, TRUCK_W = 6.0, 2.2
# Mopeds. UH maps a bay, not its spaces: how many stand in it and how they sit are assumptions.
MOPED_PITCH_M = 1.1        # along the row
MOPED_SLOTS = 4            # where no paved pad says how long the row is
MOPED_PAD_SLOTS = 8        # most drawn in one pad
MOPED_IN_USE = 0.5         # share of spaces taken
MOPED_CRATE = 0.25         # share with a crate on the rack
MOPED_ANGLE = math.pi / 4  # to the row's line, as they stand in UH photo 1049_02
PAD_MAX_M2 = 400.0         # a paved piece this small round a bay is the bay's own pad
# Biki docks
BIKI_PITCH_M = 0.75
BIKI_IN_DOCK = 0.6         # share of docks holding a bike: an assumption
BIKI_CAPACITY = 15         # where the layer has none: its smallest
# Banners: foot and top over the ground; under the lamp head on a short pole
BANNER_TOP_UNDER_M, BANNER_TOP_M, BANNER_LOW_M = 0.45, 4.2, 2.2
DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
GUESS = ("street objects: positions are UH's, but their shapes, sizes and colours are plain "
         "likenesses no UH photo was read for; headings are towards the nearest road (stops, "
         "signs), along the food truck row, or arbitrary; an accessible sign stands 2.75 m "
         "behind its stall's point; food trucks are drawn as on the chosen weekday; mopeds "
         "fill half the spaces 1.1 m apart in each mapped bay, at 45 degrees, facing and "
         "colour arbitrary; Biki docks hold bikes in 6 of 10; bins at one point stand side by "
         "side; which shape a CONTAINERTYPE means is a reading of its name; the mapped "
         "banner cloths are plain but where a walk photograph shows the print; the things "
         "read off the walk photographs are placed to a few metres and sized by eye")

WHITE, DARK, METAL = (0.82, 0.82, 0.80), (0.06, 0.07, 0.08), (0.42, 0.44, 0.46)


def _asset(name: str, cls: str, *coloured) -> Asset:
    """One primitive per (colour, [parts])."""
    prims = []
    for colour, parts in coloured:
        v, f = _join(parts)
        prims.append(Primitive(v, f, None, colour))
    return Asset(name, cls, prims, {"source": "drawn for this project", "licence": "own work"})


def stop_sign(name: str, blade: tuple[float, float, float]) -> Asset:
    """A post with a 0.3 x 0.45 m blade, its bottom 2.1 m up, with a white band, bus wording,
    a red no-smoking panel and a small route tab below (walk photograph 72_73 for TheBus;
    the shuttle's sign is drawn alike, a guess)."""
    blade_v = [_cbox((0.18, 0, 2.325), (0.3, 0.03, 0.45), 0.004)]
    metal = [_tube(0.03, 0.03, 0.0, 2.55, 10), _tube(0.036, 0.036, 2.55 - 0.012, 2.55, 10),
             _tube(0.075, 0.075, 0.0, 0.02, 10),
             *[_box((0.03, 0, z), (0.05, 0.05, 0.03)) for z in (2.15, 2.5)]]
    band, words, red, tab = [], [], [], []
    word = "SHUTTLE" if name.startswith("shuttle") else "BUS STOP"
    for s in (-1, 1):
        face, y = s * math.pi / 2, s * 0.0158
        band.append(_panel((0.18, y, 2.4), 0.3, 0.09, face))
        words.append(_text(word, 0.042, (0.18, y * 1.06, 2.4), face))
        red.append(_panel((0.18, y, 2.21), 0.2, 0.11, face))
        band.append(_panel((0.18, y * 1.05, 2.21), 0.13, 0.014, face, 0.6))
        tab.append(_panel((0.18, y, 2.505), 0.22, 0.05, face))
    return _asset(name, "bulletin_board",
                  (METAL, metal), (blade, blade_v), (WHITE, band), (DARK, words),
                  ((0.55, 0.03, 0.03), red), ((0.03, 0.28, 0.12), tab))


def vending_machine() -> Asset:
    """0.95 m wide, 0.85 m deep, 1.83 m tall; a glass front with shelves of cans and bottles
    beside a coloured panel with screen, keys and slots, a delivery flap and feet. Where no
    photograph shows the machine, this usual snack-and-drink form is a guess."""
    back = [_cbox((-0.09, 0, 0.945), (0.67, 0.95, 1.77), 0.02)]
    door = [_hbox((0.335, 0.335, 0.945), (0.18, 0.28, 1.77)),       # the coloured column
            ]
    frame = [_hbox((0.335, -0.14, z), (0.18, 0.67, h)) for z, h in ((0.3, 0.48), (1.775, 0.11))]
    frame += [_hbox((0.335, y, 1.13), (0.18, 0.05, 1.18)) for y in (-0.45, 0.17)]
    inside = [_panel((0.2465, -0.14, 1.13), 0.57, 1.18)]
    shelves, items = [], [[], [], []]
    for row, z in enumerate((0.58, 0.81, 1.04, 1.27, 1.5)):
        shelves.append(_hbox((0.315, -0.14, z), (0.14, 0.57, 0.018)))
        for k in range(6):
            y, high = -0.38 + 0.095 * k, 0.12 + 0.045 * (row % 2)
            items[(k + row * 2) % 3].append(
                _rod((0.355, y, z + 0.009), (0.355, y, z + high), 0.03, 6))
            shelves.append(_panel((0.386, y, z), 0.05, 0.014))
    black = [_panel((0.4253, 0.335, 1.45), 0.17, 0.11), _panel((0.4253, 0.335, 1.05), 0.1, 0.014),
             _panel((0.4253, 0.335, 0.92), 0.09, 0.08), _hbox((0.423, -0.14, 0.32), (0.006, 0.5,
             0.17))]
    black += [_hbox((x, y, 0.03), (0.07, 0.07, 0.06)) for x in (-0.36, 0.36) for y in (-0.4, 0.4)]
    keys = [_panel((0.4256, 0.3 + 0.035 * c, 1.32 - 0.04 * r), 0.026, 0.028)
            for r in range(4) for c in range(3)]
    keys += [_hbox((0.424, -0.14, 0.35), (0.004, 0.46, 0.08)), _panel((0.4253, -0.14, 1.775),
             0.55, 0.06)]
    return _asset("vending_machine", "mailbox",
                  ((0.12, 0.13, 0.15), back + frame), (DARK, inside + black),
                  ((0.55, 0.12, 0.10), door + items[0]), (METAL, shelves),
                  (WHITE, keys + items[1]), ((0.05, 0.22, 0.5), items[2]))


def parking_booth() -> Asset:
    """An attendant's booth 1.5 m square and 2.5 m tall, windows all round with their frames,
    a sill, a door with its handle, a hatch ledge and a roof with a fascia. No photograph was
    read for it: the form is a guess."""
    white = [_cbox((0, 0, 0.53), (1.4, 1.4, 0.94), 0.02),
             *[_cbox((x, y, 1.6), (0.08, 0.08, 1.2)) for x in (-0.66, 0.66) for y in (-0.66, 0.66)],
             _cbox((0, 0, 2.3), (1.4, 1.4, 0.2), 0.02), _cbox((0, 0, 2.45), (1.5, 1.5, 0.1), 0.01)]
    trim = [_box((0, 0, 0.03), (1.44, 1.44, 0.06))]
    glass, frames = [], []
    for k in range(4):
        a = k * math.pi / 2
        c, s = math.cos(a), math.sin(a)

        def at(out, along, z, c=c, s=s):
            return (out * c - along * s, out * s + along * c, z)

        glass.append(_panel(at(0.655, 0, 1.6), 1.24, 1.2, a))
        for z in (1.02, 2.18):
            frames.append(_panel(at(0.6605, 0, z), 1.24, 0.045, a))
        frames.append(_panel(at(0.6605, 0.0 if k else 0.1, 1.6), 0.04, 1.2, a))
        trim.append(_panel(at(0.7012, 0, 0.99), 1.36, 0.05, a))
    door = [_panel((x, 0.7012, 0.55), 0.02, 0.92, math.pi / 2) for x in (-0.55, 0.15)]
    door += [_panel((-0.2, 0.7012, 1.0), 0.72, 0.02, math.pi / 2),
             _panel((-0.2, 0.6615, 1.6), 0.04, 1.2, math.pi / 2)]
    handle = _box((0.07, 0.725, 0.86), (0.03, 0.05, 0.12))
    ledge = _box((0.722, 0, 1.0), (0.056, 0.9, 0.035))
    return _asset("parking_booth", "building",
                  (WHITE, white), ((0.03, 0.06, 0.08), glass), (DARK, frames + door),
                  (METAL, [*trim, handle, ledge]))


def accessible_sign() -> Asset:
    """A 2.1 m post with a blue 0.3 x 0.45 m plate with a white border, a simple white
    wheelchair figure, two bolts and a small plate below (the small plate is a guess)."""
    wheel = [_box((0.031, 0.08 * math.cos(a), 1.78 + 0.08 * math.sin(a)), (0.004, 0.03, 0.03))
             for a in np.linspace(0.6, 2 * math.pi - 0.6, 11)]
    border = [_panel((0.0308, 0, z), 0.272, 0.01) for z in (1.664, 2.086)]
    border += [_panel((0.0308, y, 1.875), 0.01, 0.43) for y in (-0.132, 0.132)]
    small = _box((0.028, 0, 1.56), (0.004, 0.3, 0.14))
    bolts = [_rod((0.03, 0, z), (0.036, 0, z), 0.01, 6) for z in (2.06, 1.69)]
    return _asset("accessible_sign", "bulletin_board",
                  (METAL, [_tube(0.025, 0.025, 0.0, 2.1, 10), _tube(0.05, 0.05, 0.0, 0.015, 10),
                           *bolts]),
                  ((0.02, 0.16, 0.55), [_box((0.028, 0, 1.875), (0.004, 0.3, 0.45))]),
                  (WHITE, [_box((0.031, 0.01, 2.02), (0.004, 0.045, 0.045)),   # head
                           _box((0.031, 0.01, 1.91), (0.004, 0.03, 0.13)),     # back
                           _box((0.031, -0.035, 1.84), (0.004, 0.1, 0.03)),    # lap
                           small, *border, *wheel]),
                  (DARK, [_text("VAN", 0.06, (0.0315, 0, 1.56), 0.0)]))


def benchmark_disc() -> Asset:
    """A 9 cm brass disc, 8 mm proud so it shows above the ground."""
    disc = _asset("benchmark_disc", "walkway",
                  ((0.55, 0.42, 0.16), [_tube(0.045, 0.045, 0.0, 0.008, 16)]))
    disc.prims[0].metallic, disc.prims[0].roughness = 1.0, 0.45
    return disc


def food_truck() -> Asset:
    """6 x 2.2 x 2.9 m: a blue step van (UH photo 1163_04), the cab at +x. The serving window,
    its awning, counter and menu board on +y are how such a truck trades: the photo shows the
    van closed, so those are a guess."""
    wide = 1.06
    # The side seen from +y: a box with a raked windscreen.
    van = _slab([(-2.95, 0.45), (2.95, 0.45), (2.95, 1.3), (2.88, 1.45), (2.55, 1.6),
                 (2.15, 2.8), (1.95, 2.9), (-2.85, 2.9), (-2.95, 2.8)], wide)
    y = wide + 0.006
    glass = [_slab([(1.4, 1.62), (2.4, 1.62), (2.12, 2.5), (1.4, 2.5)], 0.004, s * y)
             for s in (-1, 1)]
    glass.append(_slab([(2.52, 1.73), (2.545, 1.73), (2.215, 2.72), (2.19, 2.72)], 0.94))
    white = [_box((-0.45, s * (wide + 0.005), 1.18), (4.9, 0.01, 0.1)) for s in (-1, 1)]
    white += [_box((-1.5, -wide - 0.006, 1.75), (1.3, 0.012, 0.8)),        # the side panel
              _box((-0.55, wide + 0.02, 2.24), (2.55, 0.03, 0.06)),        # the window's frame
              _box((-0.55, wide + 0.02, 1.36), (2.55, 0.03, 0.06)),
              *[_box((x, wide + 0.02, 1.8), (0.06, 0.03, 0.94)) for x in (-1.8, -0.55, 0.7)]]
    awning = [_box((-0.55, wide + 0.34, 2.37), (2.7, 0.68, 0.05)),
              _box((-0.55, wide + 0.67, 2.29), (2.7, 0.03, 0.14))]
    metal = [_box((-0.55, wide + 0.16, 1.31), (2.6, 0.3, 0.04)),           # counter
             _box((2.98, 0, 0.55), (0.08, 2.16, 0.22)), _box((-2.98, 0, 0.5), (0.08, 2.16, 0.16)),
             *[_box((x, wide + 0.3, 2.3), (0.03, 0.62, 0.03)) for x in (-1.85, 0.75)]]
    hatch = [_box((-0.55, wide + 0.006, 1.8), (2.45, 0.012, 0.86))]
    board = [_box((1.0, wide + 0.02, 1.75), (0.5, 0.03, 0.8))]
    lines = [_box((0.97 + 0.02 * (k % 2), wide + 0.038, 2.05 - 0.11 * k),
                  (0.32 + 0.06 * (k % 2), 0.004, 0.025)) for k in range(6)]
    vents = [_box((-2.2, -wide - 0.008, 2.45 + 0.05 * k), (0.5, 0.012, 0.022)) for k in range(4)]
    tyres = [furniture._rod((x, s * (wide - 0.2), 0.4), (x, s * (wide + 0.03), 0.4), 0.4, 16)
             for x in (-1.75, 2.0) for s in (-1, 1)]
    rims = [furniture._rod((x, s * (wide + 0.02), 0.4), (x, s * (wide + 0.045), 0.4), 0.21, 10)
            for x in (-1.75, 2.0) for s in (-1, 1)]
    lamps = [_box((2.96, s * 0.82, 0.93), (0.03, 0.24, 0.16)) for s in (-1, 1)]
    # mirrors, door seams, handles, wheel arches, bolts and a roof unit: guesses
    black = [furniture._rod((2.3, s * wide, 1.95), (2.55, s * (wide + 0.2), 1.95), 0.018, 5)
             for s in (-1, 1)]
    black += [_box((2.57, s * (wide + 0.22), 1.82), (0.06, 0.12, 0.34)) for s in (-1, 1)]
    black += [_panel((x, s * (wide + 0.0105), 1.5), 0.02, 2.0, s * math.pi / 2)
              for s in (-1, 1) for x in (1.3, 2.3)]
    black += [_box((1.45, s * (wide + 0.02), 1.45), (0.16, 0.03, 0.04)) for s in (-1, 1)]
    for x in (-1.75, 2.0):
        arc = [(x + 0.48 * math.cos(a), 0.4 + 0.48 * math.sin(a))
               for a in np.linspace(0.1, math.pi - 0.1, 7)]
        black += [furniture._rod((p[0], s * (wide + 0.015), p[1]),
                                 (q[0], s * (wide + 0.015), q[1]), 0.03, 4)
                  for s in (-1, 1) for p, q in zip(arc, arc[1:], strict=False)]
    metal += [furniture._rod((x, s * (wide + 0.04), 0.4), (x, s * (wide + 0.06), 0.4), 0.07, 8)
              for x in (-1.75, 2.0) for s in (-1, 1)]
    black += [_box((-2.99, 0, 0.62), (0.02, 0.32, 0.16))]
    tails = [_box((-2.96, s * 0.92, 0.95), (0.03, 0.12, 0.3)) for s in (-1, 1)]
    return _drawn("food_truck", "car",
                  [_prim("#2b78c4", van, rough=0.35), _prim("#eceee8", *white, *awning, *lines),
                   _prim("#1a2228", *glass, rough=0.1), _prim("#101113", *hatch, *board, *vents),
                   _prim("#a9adb0", *metal, *rims, rough=0.4),
                   _prim("#131313", *tyres, *black, rough=0.9), _prim("#e8eaee", *lamps),
                   _prim("#8c1010", *tails)], "UH photo 1163_04")


def speed_sign() -> Asset:
    """SPEED LIMIT 5 on a post, facing +x: a 0.46 x 0.61 m plate, its foot 1.36 m up (UH photo
    1049_04)."""
    black = [_box((0.044, 0, z), (0.004, 0.42, 0.012)) for z in (1.38, 1.95)]
    black += [_box((0.044, y, 1.665), (0.004, 0.012, 0.58)) for y in (-0.205, 0.205)]
    black += [_text("SPEED", 0.085, (0.046, 0, 1.87), 0.0),
              _text("LIMIT", 0.085, (0.046, 0, 1.74), 0.0),
              _text("5", 0.24, (0.046, 0, 1.53), 0.0)]
    return _drawn("speed_sign", "bulletin_board",
                  [_prim("#8d9092", _tube(0.025, 0.025, 0.0, 1.95, 8)),
                   _prim("#eceee8", _box((0.033, 0, 1.665), (0.016, 0.46, 0.61))),
                   _prim("#141414", *black)], "UH photo 1049_04")


def speed_bump() -> Asset:
    """One metre of the worn yellow hump across the road, 0.4 m wide and 6 cm high, running
    along y; laid metre by metre so it follows the road's fall (UH photo 1049_04)."""
    hump = _slab([(-0.2, 0.0), (0.2, 0.0), (0.12, 0.045), (0.04, 0.06), (-0.04, 0.06),
                  (-0.12, 0.045)], 0.5)
    return _drawn("speed_bump", "road", [_prim("#d8a83c", hump, rough=0.8)], "UH photo 1049_04")


def wheel_stop() -> Asset:
    """A yellow kerb block at the head of a stall, 1.8 x 0.15 x 0.1 m, running along y (UH
    photo 1103E_02), pinned down by two bolts (a guess)."""
    block = _slab([(-0.075, 0.0), (0.075, 0.0), (0.05, 0.1), (-0.05, 0.1)], 0.9)
    pins = [_box((0, y, 0.099), (0.05, 0.05, 0.002)) for y in (-0.6, 0.6)]
    return _drawn("wheel_stop", "curb", [_prim("#e0b63a", block), _prim("#3a352a", *pins)],
                  "UH photo 1103E_02")


# Barriers, posts and fences read off the owner's eye-level photographs. Sizes are judged from
# the same photographs against the 1.6 m eye height, so good to about 10 cm.
BOLLARDS = ("black", "concrete", "yellow", "green")
BARRIER_PAINTS = {"red": "#c8261c", "white": "#e4e6e2", "orange": "#e8641c"}
BARRIER_M = 1.8             # one plastic barrier section
RAIL_PAINTS = {"galvanised": "#9ea4a6", "white": "#e6e6e0", "yellow": "#e0b414"}
FENCE_PAINTS = {"mint": "#9db8a6", "orange": "#e0641e", "dark": "#2a2c2c"}
PANEL_M = 2.4               # the solid part of a mint hoarding; dark screen stands above it


def _cone(radius: float, z0: float, z1: float, seg: int):
    return _tube(radius, 0.004, z0, z1, seg)


def bollard(style: str) -> Asset:
    """A post that stops cars and lets people by; the campus has four looks. Base plates and
    the reflective bands of the black one are guesses."""
    if style == "concrete":     # square, exposed aggregate, a pyramid cap
        v, f = _cone(0.24, 0.92, 1.1, 4)
        turn = np.array([[1, -1, 0], [1, 1, 0], [0, 0, math.sqrt(2)]]) / math.sqrt(2)
        stones = [_panel((0.1712 * math.cos(a) - u * math.sin(a),
                          0.1712 * math.sin(a) + u * math.cos(a), z), 0.022, 0.018, a)
                  for a in np.linspace(0, 2 * math.pi, 4, endpoint=False)
                  for k in range(14)
                  for u, z in [(0.28 * ((k * 0.618) % 1.0) - 0.14, 0.05 + 0.82 * k / 14)]]
        prims = [_prim("#8f877b", furniture._hbox((0, 0, 0.46), (0.34, 0.34, 0.92)),
                       furniture._hard((v @ turn.T, f)), rough=0.95),
                 _prim("#5f584e", *stones, rough=0.95)]
    elif style == "black":
        prims = [_prim("#16171a", _tube(0.045, 0.045, 0.0, 0.95, 12), _cone(0.055, 0.95, 1.0, 12),
                       _tube(0.075, 0.075, 0.0, 0.02, 12), _tube(0.056, 0.056, 0.93, 0.95, 12)),
                 _prim("#c8ccc8", _tube(0.047, 0.047, 0.85, 0.89, 12), rough=0.25)]
    elif style == "yellow":
        prims = [_prim("#e8c012", _tube(0.06, 0.06, 0.0, 0.955, 12),
                       _tube(0.06, 0.045, 0.955, 0.985, 12), _tube(0.045, 0.012, 0.985, 1.0, 12),
                       _tube(0.085, 0.085, 0.0, 0.015, 12)),
                 _prim("#8c8a80", _tube(0.0605, 0.0605, 0.015, 0.09, 12))]     # chipped foot
    elif style == "green":
        prims = [_prim("#12685a", _tube(0.075, 0.075, 0.0, 0.98, 14),
                       _tube(0.075, 0.05, 0.98, 1.0, 14), _tube(0.095, 0.095, 0.0, 0.02, 14)),
                 _prim("#e4e6e2", _tube(0.078, 0.078, 0.84, 0.89, 14), rough=0.25)]
    else:
        raise KeyError(style)
    return _drawn(f"bollard_{style}", "column", prims, "owner's walk photographs")


def gate_post() -> Asset:
    """A tall tan stone post with a stepped cap and a wall lantern, 2.7 m, as at the Dole
    Street gateway. The mortar joints are guesses."""
    hbox, cbox = furniture._hbox, furniture._cbox
    joints = [_panel((0.3405 * math.cos(a), 0.3405 * math.sin(a), z), 0.66, 0.012, a)
              for a in np.linspace(0, 2 * math.pi, 4, endpoint=False)
              for z in (0.66, 1.05, 1.44, 1.83, 2.22)]
    lamp = [hbox((0.37, 0, 1.9), (0.06, 0.05, 0.04)), hbox((0.43, 0, 2.02), (0.16, 0.16, 0.03)),
            _cone(0.11, 2.035, 2.09, 4), hbox((0.43, 0, 1.79), (0.09, 0.09, 0.025))]
    lamp[2] = (lamp[2][0] + (0.43, 0, 0), lamp[2][1])
    return _drawn("gate_post", "column", [
        _prim("#c4a878", cbox((0, 0, 1.18), (0.68, 0.68, 2.36), 0.02), rough=0.9),
        _prim("#d6c29a", cbox((0, 0, 0.14), (0.82, 0.82, 0.28), 0.02),
              cbox((0, 0, 2.39), (0.76, 0.76, 0.06)), cbox((0, 0, 2.46), (0.88, 0.88, 0.1), 0.02),
              cbox((0, 0, 2.6), (0.6, 0.6, 0.2), 0.05)),
        _prim("#8a7654", *joints, rough=0.95), _prim("#1c1d1f", *lamp, rough=0.45),
        _prim("#e8d8a0", hbox((0.43, 0, 1.9), (0.11, 0.11, 0.2)), rough=0.2)],
        "owner's walk photograph 73_70")


def utility_cabinet() -> Asset:
    """A light grey steel cabinet on a raised concrete pad: an overhanging lid, a door with its
    seam, hinges and lock handle, stickers, and vent slots on the sides (walk photograph
    73_71; the vents and hinges are guesses)."""
    hbox, cbox = furniture._hbox, furniture._cbox
    case = [cbox((0, 0, 0.92), (0.55, 0.75, 1.58), 0.015),
            cbox((0.005, 0, 1.73), (0.58, 0.79, 0.04), 0.012),
            *[hbox((0.282, -0.33, z), (0.016, 0.025, 0.12)) for z in (0.4, 0.95, 1.5)]]
    seam = [_panel((0.2762, y, 0.92), 0.01, 1.46) for y in (-0.34, 0.34)]
    seam += [_panel((0.2762, 0, z), 0.69, 0.01) for z in (0.19, 1.65)]
    seam += [_panel((0, s * 0.3762, 0.4 + 0.05 * k), 0.3, 0.015, s * math.pi / 2)
             for s in (-1, 1) for k in range(5)]
    metal = [hbox((0.29, 0.27, 0.98), (0.028, 0.035, 0.16)),
             _rod((0.3, 0.27, 1.03), (0.315, 0.27, 1.03), 0.022, 8)]
    stickers = [_panel((0.2766, y, z), w, h) for y, z, w, h in
                ((0.18, 1.45, 0.12, 0.16), (0.19, 1.24, 0.1, 0.1), (-0.06, 1.48, 0.16, 0.07))]
    return _drawn("utility_cabinet", "mailbox", [
        _prim("#a4a8a8", *case, rough=0.5),
        _prim("#a8a49c", cbox((0, 0, 0.065), (0.7, 0.9, 0.13), 0.025)),
        _prim("#3a3c3e", *seam), _prim("#c8ccce", *metal, rough=0.3),
        _prim("#2c3f6a", *stickers)], "owner's walk photograph 73_71")


def mailbox() -> Asset:
    """A blue street collection box of the usual US form, 0.55 x 0.55 x 1.25 m (the size the
    builder already gives a mailbox): a round-topped body on four legs, a pull-down hopper
    door with its handle and a label plate. No logo. No photograph of one on this campus was
    found: the form is a guess."""
    hbox = furniture._hbox
    arc = [(0.26 * math.cos(a), 0.99 + 0.26 * math.sin(a)) for a in np.linspace(0, math.pi, 13)]
    body = furniture._slab([(-0.26, 0.3), (0.26, 0.3), *arc], 0.262)
    ribs = [hbox((0.0, s * 0.268, 0.64), (0.5, 0.014, 0.6)) for s in (-1, 1)]
    hopper = [hbox((0.265, 0, 1.03), (0.018, 0.42, 0.14))]
    legs = [hbox((x, y, 0.15), (0.06, 0.06, 0.3)) for x in (-0.21, 0.21) for y in (-0.21, 0.21)]
    pads = [hbox((x, y, 0.008), (0.1, 0.1, 0.016)) for x in (-0.21, 0.21) for y in (-0.21, 0.21)]
    dark = [_panel((0.2615, 0, 0.93), 0.44, 0.012)]
    handle = [_rod((0.29, -0.11, 1.08), (0.29, 0.11, 1.08), 0.014, 8),
              *[_rod((0.265, y, 1.08), (0.29, y, 1.08), 0.01, 6) for y in (-0.1, 0.1)]]
    label = _panel((0.262, 0, 0.7), 0.3, 0.2)
    return _drawn("mailbox", "mailbox",
                  [_prim("#1b3f8c", body, *ribs, *hopper, *legs, *pads, rough=0.4),
                   _prim("#101418", *dark), _prim("#b8bcc0", *handle, rough=0.35),
                   _prim("#e8eae6", label),
                   _prim("#1b3f8c", _text("MAIL", 0.07, (0.264, 0, 0.73), 0.0))],
                  "a likeness; no photograph")


def water_barrier(colour: str) -> Asset:
    """One water-filled plastic section, 1.8 m along y and 1.0 m tall, with slots."""
    solid = [_box((0, 0, 0.09), (0.45, BARRIER_M - 0.02, 0.18)),
             _box((0, 0, 0.5), (0.14, BARRIER_M - 0.04, 0.2)),
             _box((0, 0, 0.94), (0.14, BARRIER_M - 0.04, 0.12)),
             *[_box((0, y, 0.53), (0.13, 0.09, 0.72)) for y in np.linspace(-0.84, 0.84, 6)]]
    return _drawn(f"water_barrier_{colour}", "fence",
                  [_prim(BARRIER_PAINTS[colour], *solid, rough=0.5)],
                  "owner's walk photographs 134_146, 146_134")


def _along(line, ground_z: Callable, step: float) -> list[tuple[float, float, float]]:
    """Points on the line no more than `step` apart, on the ground, the corners kept."""
    out = []
    for (ax, ay), (bx, by) in zip(line, line[1:], strict=False):
        n = max(1, math.ceil(math.hypot(bx - ax, by - ay) / step - 1e-9))
        for k in range(n):
            x, y = ax + (bx - ax) * k / n, ay + (by - ay) * k / n
            out.append((x, y, float(ground_z(x, y))))
    x, y = line[-1]
    out.append((x, y, float(ground_z(x, y))))
    return out


def _sheet(a, b, low: float, high: float, thick: float):
    """An upright board from `a` to `b` whose foot and top follow the ground at each end."""
    d = np.subtract(b[:2], a[:2])
    n = np.array([-d[1], d[0], 0.0]) / np.linalg.norm(d) * thick / 2
    v, f = _box((0, 0, 0), (2, 2, 2))
    out = [np.add(a if x < 0 else b, n * y + np.array([0, 0, low if z < 0 else high]))
           for x, y, z in v]
    return np.array(out), f


def line_model(kind: str, attrs: dict, ground_z: Callable):
    """A rail, fence or chain of posts drawn along `attrs['line']`, as (asset, origin). It is
    one model of its own, since no two runs are alike."""
    line = [(float(x), float(y)) for x, y in attrs["line"]]
    origin = np.array([*line[0], float(ground_z(*line[0]))])
    if kind == "pipe_rail":
        colour, tall = attrs.get("color", "galvanised"), float(attrs.get("height_m", 1.0))
        pts = [np.array(p) - origin for p in _along(line, ground_z, 1.8)]
        parts = [furniture._rod(p, p + (0, 0, tall), 0.025) for p in pts]
        for a, b in zip(pts, pts[1:], strict=False):
            parts += [furniture._rod(a + (0, 0, h), b + (0, 0, h), 0.024)
                      for h in (tall - 0.025, tall * 0.55)]
        cls, prims = "rail", [_prim(RAIL_PAINTS[colour], *parts, rough=0.4)]
    elif kind == "hoarding":
        colour, tall = attrs.get("color", "dark"), float(attrs.get("height_m", 1.8))
        pts = [np.array(p) - origin for p in _along(line, ground_z, 2.4)]
        runs = list(zip(pts, pts[1:], strict=False))
        solid = min(PANEL_M, tall) if colour == "mint" else tall
        prims = [_prim(FENCE_PAINTS[colour],
                       *[_sheet(a, b, 0.05, solid, 0.05) for a, b in runs], rough=0.9)]
        if solid < tall:
            prims.append(_prim("#2e2c28", *[_sheet(a, b, solid, tall, 0.02) for a, b in runs]))
        prims.append(_prim("#8a7a5c" if colour == "mint" else "#9ea4a6",
                           *[furniture._rod(p, p + (0, 0, tall), 0.035) for p in pts]))
        cls = "fence"
    elif kind == "bollard" and attrs.get("style") == "black":      # posts with a chain between
        pts = [np.array(p) - origin for p in _along(line, ground_z, 2.2)]
        parts = [furniture._rod(p, p + (0, 0, 0.98), 0.045, 8) for p in pts]
        for a, b in zip(pts, pts[1:], strict=False):
            mid = (a + b) / 2 + (0, 0, 0.66)
            parts += [furniture._rod(a + (0, 0, 0.86), mid, 0.012, 4),
                      furniture._rod(mid, b + (0, 0, 0.86), 0.012, 4)]
        cls, prims = "column", [_prim("#16171a", *parts)]
    elif kind == "planter_wall":
        name = f"{kind}_{stable_seed(*line[0], *line[-1])}"
        pts = [np.array(p) - origin for p in _along(line, ground_z, 2.0)]
        return walkkit.planter_wall(pts, name), origin
    else:
        raise KeyError(f"{kind} cannot run along a line")
    name = f"{kind}_{stable_seed(*line[0], *line[-1])}"
    return _drawn(name, cls, prims, ", ".join(attrs.get("sources", []))), origin


def barrier_row(line) -> list[tuple[float, float, float]]:
    """(x, y, yaw) for each barrier section standing end to end along a line."""
    out = []
    for (ax, ay), (bx, by) in zip(line, line[1:], strict=False):
        long = math.hypot(bx - ax, by - ay)
        n = max(1, round(long / BARRIER_M))
        yaw = math.atan2(by - ay, bx - ax) - math.pi / 2
        out += [(ax + (bx - ax) * (k + 0.5) / n, ay + (by - ay) * (k + 0.5) / n, yaw)
                for k in range(n)]
    return out


def models() -> dict[str, Asset]:
    extra = [*[bollard(s) for s in BOLLARDS], *[water_barrier(c) for c in BARRIER_PAINTS],
             gate_post(), utility_cabinet(), mailbox()]
    return {**{a.name: a for a in extra}, **walkkit.models(),
            "thebus_stop": stop_sign("thebus_stop", (0.75, 0.50, 0.04)),
            "shuttle_stop": stop_sign("shuttle_stop", (0.03, 0.32, 0.14)),
            "vending_machine": vending_machine(), "parking_kiosk": parking_booth(),
            "accessible_sign": accessible_sign(), "survey_benchmark": benchmark_disc(),
            "food_truck": food_truck(), "emergency_call_box": furniture.call_box(),
            "speed_sign": speed_sign(), "speed_bump": speed_bump(), "wheel_stop": wheel_stop()}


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
            if geom.get("type") != "Point" or attrs.get("FLOOR", attrs.get("FLR")) \
                    not in GROUND_FLOORS:
                continue
            if attrs.get("STATUS") not in (None, "", "Active"):
                continue
            x, y = geom["coordinates"][:2]
            if x0 <= x <= x1 and y0 <= y <= y1:
                out.append((kind, float(x), float(y), None, attrs))
    listed = Path(layers_dir).parent.parent / "street.yaml"
    if listed.exists():
        seen = photo_props(listed)
        taken = [(k, x, y, a["replaces_m"]) for k, x, y, _, a in seen if "replaces_m" in a]
        out = [p for p in out if not any(p[0] == k and math.hypot(p[1] - x, p[2] - y) <= r
                                         for k, x, y, r in taken)]
        out += [p for p in seen if x0 <= p[1] <= x1 and y0 <= p[2] <= y1]
    return out


def photo_props(path) -> list[tuple]:
    """What a site's `street.yaml` places from photographs, in the same form as layer points.
    Each entry has a kind, `at: [E, N]`, `bearing` (degrees from north, the way it faces) and
    its `sources`; a speed bump also has `length_m`. A rail or fence has `line: [[E, N], ...]`
    instead, and stands in the list at the middle of it."""
    out = []
    for item in (yaml.safe_load(Path(path).read_text()) or {}).get("objects", []):
        if "line" in item:
            line = np.asarray(item["line"], float)
            steps = np.r_[0.0, np.cumsum(np.hypot(*np.diff(line, axis=0).T))]
            x, y = (np.interp(steps[-1] / 2, steps, line[:, i]) for i in (0, 1))
            out.append((item["kind"], float(x), float(y), 0.0, item))
            continue
        yaw = math.radians(90.0 - float(item["bearing"]))
        out.append((item["kind"], float(item["at"][0]), float(item["at"][1]), yaw, item))
    return out


def drawn_layers(layers_dir) -> set[str]:
    """The layers whose points are drawn here, so that the builder does not draw them too."""
    return {stem for stem in LAYERS if (Path(layers_dir) / f"{stem}.geojson").exists()}


def bin_model(kind: str, attrs: dict) -> str:
    """Which container stands for a refuse or recycling row, from UH's CONTAINERTYPE."""
    shape = str(attrs.get("CONTAINERTYPE") or "").strip().lower()
    recycling = kind == "recycling_bin"
    if shape == "2in1":
        return "drum_pair"
    if shape == "cart":
        return "cart_recycling" if recycling else "cart_refuse"
    if shape == "box":
        return "recycling_tote" if recycling else "dumpster"
    if shape == "other" and recycling:
        return "recycling_tote"
    return "recycling_drum" if recycling else "trash_can_slotted"


def bin_models() -> dict[str, Asset]:
    made = [furniture.slotted_trash_can(), furniture.slotted_trash_can(recycling=True),
            furniture.drum_pair(), furniture.wheeled_cart(), furniture.wheeled_cart(True),
            furniture.dumpster(), furniture.recycling_tote()]
    return {a.name: a for a in made}


def hang_banner(scene, attrs: dict, x: float, y: float, z: float, yaw: float,
                pole_m: float) -> bool:
    """A banner on a surveyed lamp pole whose BANNER says Y, out along the pole's ANGLE."""
    if str(attrs.get("BANNER") or "").strip().upper() != "Y":
        return False
    foot = min(pole_m - BANNER_TOP_UNDER_M, BANNER_TOP_M) - furniture.BANNER_H
    if foot < BANNER_LOW_M:
        return False
    for asset in (furniture.banner_cloth(), furniture.banner_bracket()):
        scene.place(asset, "props", x, y, z + foot, yaw)
        scene.record("prop", asset.name, x, y, z + foot, yaw, cls=asset.cls, model=asset.name)
    return True


def dress_banner(scene, design: str, x: float, y: float, z: float, yaw: float) -> None:
    """Print `design` on the lamp post at x, y: in place of the plain cloth where UH's survey
    already hung one there, else new, its foot at `z`."""
    plain = ("banner", "banner_bracket")
    for hung in list(scene.instances):
        if hung.asset in plain and math.hypot(hung.x - x, hung.y - y) < 1.0:
            x, y, z, yaw = hung.x, hung.y, hung.z, hung.yaw
            scene.instances.remove(hung)
    scene.placements[:] = [p for p in scene.placements if not (
        p["key"] in plain and math.hypot(p["xyz"][0] - x, p["xyz"][1] - y) < 1.0)]
    cloth = walkkit.banner(design)
    scene.place(cloth, "props", x, y, z, yaw)
    scene.record("prop", cloth.name, x, y, z, yaw, cls=cloth.cls, model=cloth.name)


def _roads(paved) -> tuple[Callable, Callable]:
    """`pad(x, y)`: the small piece of surveyed road round a point, or None; and
    `on_road(x, y)`."""
    from shapely import STRtree
    from shapely.geometry import Point

    roads = [p[0] for p in paved if p[1].split(":")[0] == "road"]
    tree = STRtree(roads)

    def pad(x, y):
        hits = [roads[i] for i in tree.query(Point(x, y), predicate="intersects")]
        small = [g for g in hits if g.area <= PAD_MAX_M2]
        return min(small, key=lambda g: g.area) if small else None

    def on_road(x, y):
        return len(tree.query(Point(x, y), predicate="intersects")) > 0

    return pad, on_road


def moped_row(x: float, y: float, facing_yaw: float, pad=None) -> list[tuple]:
    """(x, y, heading) of the spaces in one bay. In a pad the row runs along its long side,
    otherwise across the line to the road."""
    from shapely.geometry import Point

    axis, slots, along = facing_yaw + math.pi / 2, MOPED_SLOTS, 0.0
    if pad is not None:
        box = pad.minimum_rotated_rectangle
        ring = np.array(box.exterior.coords)[:3]
        side = max((ring[1] - ring[0], ring[2] - ring[1]), key=np.linalg.norm)
        axis = math.atan2(side[1], side[0])
        length = float(np.linalg.norm(side))
        slots = max(1, min(MOPED_PAD_SLOTS, int(length // MOPED_PITCH_M)))
        unit = np.array([math.cos(axis), math.sin(axis)])
        here = float((np.array([x, y]) - np.array(box.centroid.coords[0])) @ unit)
        room = max(length / 2 - slots * MOPED_PITCH_M / 2, 0.0)
        along = float(np.clip(here, -room, room)) - here
    out = []
    for i in range(slots):
        d = along + (i - (slots - 1) / 2) * MOPED_PITCH_M
        px, py = x + d * math.cos(axis), y + d * math.sin(axis)
        if pad is None or pad.buffer(-0.3).contains(Point(px, py)):
            out.append((px, py, axis + MOPED_ANGLE))
    return out


def _bin_spots(props: list) -> list[tuple]:
    """Refuse and recycling points gathered where they share a spot: (x, y, [(kind, model)]).
    UH lists a 2-in-1 container in both layers; it is one object."""
    spots: list = []
    for kind, x, y, _, attrs in props:
        if kind not in ("recycling_bin", "trash_can"):
            continue
        spot = next((s for s in spots if math.dist(s[:2], (x, y)) < 0.5), None)
        if spot is None:
            spot = (x, y, [])
            spots.append(spot)
        model = bin_model(kind, attrs)
        if model != "drum_pair" or all(m != model for _, m in spot[2]):
            spot[2].append(("recycling_bin" if model == "drum_pair" else kind, model))
    return spots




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


def _dock(scene, x, y, yaw, attrs, ground_z, indoors) -> int:
    """A Biki stop: CAPACITY docks in a row across `yaw`, a kiosk at one end. Returns the
    bikes standing in it."""
    docks = int(float(attrs.get("CAPACITY") or BIKI_CAPACITY))
    post, bike, kiosk = (furniture.biki_post(BIKI_PITCH_M), furniture.biki_bike(),
                         furniture.biki_kiosk())
    c, s = math.cos(yaw), math.sin(yaw)

    def put(asset, along, out, turn):
        px, py = x - s * along + c * out, y + c * along + s * out
        if indoors(px, py):
            return False
        z = float(ground_z(px, py))
        scene.place(asset, "props", px, py, z, turn)
        scene.record("prop", asset.name, px, py, z, turn, cls=asset.cls, model=asset.name)
        return True

    bikes = 0
    for i in range(docks):
        along = (i - (docks - 1) / 2) * BIKI_PITCH_M
        # the post stands ahead of the front wheel: the bike noses into it
        if put(post, along, 0.0, yaw) and stable_seed(x, y, i) % 100 < 100 * BIKI_IN_DOCK:
            bikes += put(bike, along, -0.9, yaw)
    put(kiosk, (docks / 2 + 0.5) * BIKI_PITCH_M, 0.0, yaw + math.pi)
    return bikes


def add_street(scene, props, ground_z: Callable, indoors: Callable, facing: Callable,
               day: str = "Mon", walked: Callable = lambda x, y: False, paved=(),
               front: Callable = lambda x, y: None) -> dict:
    """Place the models and return counts by kind, what was left out, and the guess line.

    `walked(x, y)`: is this a path? UH surveyed the stall, not its sign post, and a post whose
    place is worked out must not come to stand in somebody's way. `paved`: the surveyed ground
    pieces as (polygon, class, ...), for the moped pads and to report bins on asphalt.
    `front(x, y)`: the way a thing with no heading of its own is turned (`headings.py`)."""
    library = models()
    bins, mopeds = bin_models(), {}
    pad, on_road = _roads(paved)
    on_asphalt: list = []
    counts: dict = {}
    row = _row_heading([(x, y) for kind, x, y, _, _ in props if kind == "food_truck"])
    trucks: list = []

    def note(key):
        counts[key] = counts.get(key, 0) + 1

    def put(asset, key, x, y, yaw, z=None, attrs=()):
        z = float(ground_z(x, y)) if z is None else z
        # A construction thing will be gone one day; say so, and when it was seen.
        kept = {k: str(v) if k == "seen" else v for k, v in dict(attrs).items()
                if k in ("temporary", "seen")}
        scene.place(asset, "props", x, y, z, yaw)
        scene.record("prop", key, x, y, z, yaw, cls=asset.cls, model=asset.name,
                     size_m=[round(float(v), 3) for v in asset.size], **kept)

    for x, y, here in _bin_spots(props):
        yaw = front(x, y)
        yaw = facing(x, y) if yaw is None else yaw
        yaw = (stable_seed(x, y) % 8) * math.pi / 4 if yaw is None else yaw
        widths = [float(bins[m].size[1]) + 0.08 for _, m in here]
        at = -sum(widths) / 2
        for (kind, model), width in zip(here, widths, strict=True):
            px = x - math.sin(yaw) * (at + width / 2)
            py = y + math.cos(yaw) * (at + width / 2)
            at += width
            if indoors(px, py):
                note("skipped_indoors")
                continue
            if on_road(px, py):
                on_asphalt.append([round(px, 1), round(py, 1), model])
            put(bins[model], model, px, py, yaw)
            note(kind)

    for kind, x, y, heading, attrs in props:
        if kind in ("recycling_bin", "trash_can"):
            continue
        if kind == "banner":
            dress_banner(scene, attrs["design"], x, y, float(ground_z(x, y)) + 2.7, heading)
            note(kind)
            continue
        if "line" in attrs:
            if kind == "water_barrier":
                unit = library[f"water_barrier_{attrs['color']}"]
                for px, py, turn in barrier_row(attrs["line"]):
                    if indoors(px, py):
                        note("skipped_indoors")
                        continue
                    put(unit, unit.name, px, py, turn, attrs=attrs)
                    note(kind)
                continue
            asset, (px, py, pz) = line_model(kind, attrs, ground_z)
            put(asset, kind, float(px), float(py), 0.0, z=float(pz), attrs=attrs)
            note(kind)
            continue
        if kind == "food_truck" and not open_on(attrs.get("HOURS"), day):
            note("skipped_closed")
            continue
        if kind == "emergency_call_box" and str(attrs.get("TYPE")).strip().lower() == "wall":
            note("skipped_wall_unit")
            continue
        yaw = heading
        if yaw is None and kind in ("thebus_stop", "shuttle_stop", "accessible_sign",
                                    "moped_bay", "emergency_call_box", "bike_share_dock"):
            yaw = facing(x, y)
        if yaw is None:
            yaw = (row if kind == "food_truck" else 0.0 if kind == "survey_benchmark"
                   else front(x, y))
            yaw = (stable_seed(x, y) % 8) * math.pi / 4 if yaw is None else yaw
        if kind == "accessible_sign":
            x, y = x - STALL_HALF_M * math.cos(yaw), y - STALL_HALF_M * math.sin(yaw)
            if walked(x, y):
                note("skipped_on_a_path")
                continue
        if indoors(x, y) and not attrs.get("under_roof"):
            note("skipped_indoors")
            continue
        if kind == "moped_bay":
            for i, (px, py, turn) in enumerate(moped_row(x, y, yaw, pad(x, y))):
                seed = stable_seed(x, y, i)
                if seed % 100 >= 100 * MOPED_IN_USE:
                    continue
                if indoors(px, py) or walked(px, py):
                    note("skipped_moped_on_a_path" if walked(px, py) else "skipped_indoors")
                    continue
                paint = list(MOPED_PAINTS)[(seed // 100) % len(MOPED_PAINTS)]
                key = (paint, (seed // 1000) % 100 < 100 * MOPED_CRATE)
                if key not in mopeds:
                    mopeds[key] = moped(*key)
                put(mopeds[key], mopeds[key].name, px, py, turn)
                note("moped")
            continue
        if kind == "bike_share_dock":
            bikes = _dock(scene, x, y, yaw, attrs, ground_z, indoors)
            counts["biki_bike"] = counts.get("biki_bike", 0) + bikes
            note(kind)
            continue
        if kind == "speed_bump":
            pieces = max(1, round(float(attrs["length_m"])))
            for k in range(pieces):
                d = k - (pieces - 1) / 2
                put(library[kind], kind, x - d * math.sin(yaw), y + d * math.cos(yaw), yaw)
            note(kind)
            continue
        if kind == "food_truck":
            # UH's points can be closer than a truck is long; two cannot share the ground.
            c, s = math.cos(yaw), math.sin(yaw)
            if any(abs((x - u) * c + (y - v) * s) < TRUCK_L
                   and abs((y - v) * c - (x - u) * s) < TRUCK_W for u, v in trucks):
                note("skipped_overlap")
                continue
            trucks.append((x, y))
        model = (f"{kind}_{attrs['style']}" if kind == "bollard" else
                 f"{kind}_{attrs['color']}" if kind == "water_barrier" else
                 f"vending_{attrs['style']}" if kind == "vending_machine" and "style" in attrs else
                 f"parasol_{attrs['style']}" if kind == "parasol" else
                 "trailer_navy" if kind == "food_truck"
                 and "kooks" in str(attrs.get("NAME", "")).lower() else kind)
        put(library[model], model, x, y, yaw, attrs=attrs)
        if kind == "emergency_call_box":
            put(furniture.beacon(), "beacon", x, y, yaw)
        note(kind)
    if on_asphalt:
        counts["bins_on_asphalt"] = len(on_asphalt)
        counts["bins_on_asphalt_at"] = on_asphalt
    counts["guess"] = GUESS
    return counts
