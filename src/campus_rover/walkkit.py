"""Free-standing things seen on the owner's walk photographs that no map layer holds: a
newspaper box, coffee and ice trailers, an event tent and its barrels, parasols, planters,
notice boards, a cash machine, hydrants and printed banners. `sites/<site>/street.yaml` places
them; `streetkit.add_street` puts them into the scene.

Each model faces +x with its foot at z = 0 (a banner: its cloth runs out along +x from the
pole). Printed pictures and posters are only patches of their main colours, never the artwork.
"""

from __future__ import annotations

import math

import numpy as np

from . import furniture
from .assets import Asset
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

PARASOLS = {"light_green": "#86a83e", "grey_green": "#4c574a", "dark_green": "#1f4a3a",
            "olive": "#4a5030"}
VENDING = {"blue": "#14398c", "red": "#b01c22"}
# Banner cloths: (cloth, what is drawn on it, the drawing's colour, any second colour)
BANNERS = {"h_green": ("#1d4a3a", "h", "#e8ebe6", None),
           "h_white": ("#eeeee8", "h", "#1d5c42", None),
           "seal_green": ("#1d4a3a", "seal", "#e8ebe6", "#1d4a3a"),
           "seal_white": ("#eeeee8", "seal", "#22303a", "#eeeee8"),
           "sea_grant": ("#1c3f8a", "wave", "#eef0f2", "#2f8fb8")}
FLYERS = ("#e8e4d8", "#d8c23a", "#c8463a", "#3a78b8", "#4a9a5a", "#e07a2a", "#b85a9a")


def _disc(y: float, z: float, r: float, x: float, seg: int = 14):
    """A thin upright disc facing +x (and -x)."""
    return _rod((x - 0.004, y, z), (x + 0.004, y, z), r, seg)


def news_box() -> Asset:
    """A green newspaper box, 0.6 m wide and 1.37 m tall: a foot, a lower cabinet with a
    label plate, an upper one with a framed window over the stack of papers, a handle and
    white name plates on its front and sides (photographs 69_87, 172_171)."""
    body = [_cbox((0, 0, 0.06), (0.4, 0.5, 0.12)), _cbox((0, 0, 0.47), (0.46, 0.56, 0.7), 0.025),
            _cbox((-0.02, 0, 1.09), (0.46, 0.6, 0.54), 0.03),
            _cbox((-0.02, 0, 1.365), (0.5, 0.62, 0.01))]
    frame = [_hbox((0.216, 0, z), (0.02, 0.5, 0.035)) for z in (0.855, 1.205)]
    frame += [_hbox((0.216, y, 1.03), (0.02, 0.035, 0.385)) for y in (-0.232, 0.232)]
    frame += [_hbox((0.242, 0, z), (0.018, 0.34, 0.025)) for z in (0.24, 0.68)]
    white = [_panel((0.214, 0, 1.28), 0.42, 0.1), _panel((0.233, 0, 0.46), 0.3, 0.4),
             _panel((0.213, 0.01, 0.975), 0.34, 0.2)]
    white += [_panel((-0.02, s * 0.302, 1.12), 0.32, 0.2, s * math.pi / 2) for s in (-1, 1)]
    dark = [_panel((0.2115, 0, 1.03), 0.43, 0.32)]
    black = [_panel((0.214, 0, 1.04 - 0.035 * k), 0.26 - 0.03 * (k % 2), 0.012)
             for k in range(3)]
    black = [(v + (0.001, 0, 0), f) for v, f in black]
    return _drawn("news_box", "mailbox",
                  [_prim("#1f8a3c", *body, *frame, rough=0.45), _prim("#e8ece6", *white),
                   _prim("#2a3a30", *dark, rough=0.15),
                   _prim("#14361e", _text("KA LEO", 0.07, (0.219, 0, 1.28), 0.0),
                         _text("KA LEO", 0.06, (0.236, 0, 0.55), 0.0), *black),
                   _prim("#b4b8ba", _rod((0.245, -0.07, 0.83), (0.245, 0.07, 0.83), 0.012, 8),
                         rough=0.35)],
                  "owner's walk photographs 69_87, 172_171")


def _wheels(x: float, half: float, r: float):
    return [_rod((x, s * (half - 0.14), r), (x, s * (half + 0.02), r), r, 16) for s in (-1, 1)]


def _running_gear(x: float, half: float, r: float):
    """(dark parts, bright parts): arched mudguards, hubs, corner jacks and the tow bar."""
    bright = [_rod((x, s * (half + 0.02), r), (x, s * (half + 0.035), r), r * 0.55, 12)
              for s in (-1, 1)]
    bright += [_rod((1.25, s * 0.35, 0.56), (1.85, 0, 0.55), 0.03, 8) for s in (-1, 1)]
    bright += [_rod((1.75, 0, 0.06), (1.75, 0, 0.55), 0.03, 8),
               _rod((1.7, 0, 0.06), (1.8, 0, 0.06), 0.06, 10)]
    dark = [_rod((x, s * (half + 0.035), r), (x, s * (half + 0.05), r), r * 0.17, 8)
            for s in (-1, 1)]
    for s in (-1, 1):
        for xx in (-1.2, 0.95):
            dark += [_rod((xx, s * (half - 0.1), 0.03), (xx, s * (half - 0.1), 0.56), 0.022, 6),
                     _hbox((xx, s * (half - 0.1), 0.015), (0.14, 0.14, 0.03))]
        arc = [(x + (r + 0.07) * math.cos(a), r + (r + 0.07) * math.sin(a))
               for a in np.linspace(0.1, math.pi - 0.1, 7)]
        dark += [_rod((p[0], s * (half + 0.03), p[1]), (q[0], s * (half + 0.03), q[1]), 0.028, 6)
                 for p, q in zip(arc, arc[1:], strict=False)]
    return dark, bright


def trailer_cream() -> Asset:
    """A cream teardrop ice trailer 3 m long with a lifted hatch on +y, a framed serving
    window with a counter and tubs, a band of bright patches under it (the rainbow print,
    as blobs), a rounded end door with its window, mudguards, jacks and a tow bar
    (photographs 65_66, 67_66). The tubs, lamps and roof vent are guesses."""
    half = 0.85
    body = _slab([(-1.5, 0.55), (1.25, 0.55), (1.3, 1.2), (1.2, 1.9), (0.8, 2.35), (0.1, 2.5),
                  (-0.9, 2.45), (-1.35, 2.1), (-1.5, 1.6)], half)
    hatch = _slab([(-1.05, 2.3), (0.65, 2.3), (0.65, 2.345), (-1.05, 2.345)], 0.36, half + 0.34)
    stays = [_rod((x, half, 1.75), (x, half + 0.62, 2.3), 0.012, 6) for x in (-1.0, 0.6)]
    opening = _panel((-0.2, half + 0.006, 1.82), 1.6, 0.75, math.pi / 2)
    rim = [_hbox((-0.2, half + 0.012, z), (1.66, 0.024, 0.04)) for z in (1.44, 2.21)]
    rim += [_hbox((x, half + 0.012, 1.82), (0.04, 0.024, 0.8)) for x in (-1.01, -0.2, 0.61)]
    counter = _hbox((-0.2, half + 0.12, 1.42), (1.75, 0.24, 0.04))
    tubs = [_rod((-0.9 + 0.17 * k, half + 0.1, 1.44), (-0.9 + 0.17 * k, half + 0.1,
                 1.56 + 0.04 * (k % 2)), 0.055, 8) for k in (0, 1, 2, 5, 6)]
    door = [_panel((0.98, half + 0.006, z), 0.42, 0.02, math.pi / 2) for z in (0.7, 2.0)]
    door += [_panel((x, half + 0.006, 1.35), 0.02, 1.3, math.pi / 2) for x in (0.77, 1.19)]
    port = [_rod((0.98, half, 1.72), (0.98, half + 0.012, 1.72), 0.13, 14)]
    cols = ("#e2634a", "#3aa6a0", "#f0b32e", "#e47aa0", "#5a9a48")
    blobs: dict[str, list] = {c: [] for c in cols}
    for k in range(40):
        x = -1.38 + 2.0 * ((k * 0.618) % 1.0)
        z = 0.72 + 0.6 * ((k * 0.367) % 1.0)
        r = 0.055 + 0.03 * (k % 3)
        ring = [(x + r * math.cos(a), half + 0.004 + 0.0002 * k, z + r * math.sin(a))
                for a in np.linspace(0, 2 * math.pi, 7)[:-1]]
        fan = np.array([(0, i + 1, i) for i in range(1, 5)])     # turned to face +y
        blobs[cols[k % 5]].append((np.array(ring), fan))
    plate = _panel((-0.38, half + 0.014, 1.12), 1.34, 0.26, math.pi / 2)
    words = _text("PERFECT DAY", 0.14, (-0.38, half + 0.022, 1.12), math.pi / 2)
    dark, bright = _running_gear(-0.15, half, 0.32)
    vent = _cbox((-0.4, 0, 2.52), (0.45, 0.45, 0.09), 0.04)
    lamps = [_hbox((-1.51, s * 0.62, 0.85), (0.03, 0.12, 0.2)) for s in (-1, 1)]
    return _drawn("trailer_cream", "car",
                  [_prim("#e9e2cc", body, hatch, plate, vent, rough=0.4),
                   _prim("#22262a", opening, *door, *port, rough=0.2),
                   _prim("#b4b8ba", counter, *rim, *stays, *tubs, *bright, rough=0.35),
                   *[_prim(c, *b) for c, b in blobs.items()],
                   _prim("#c23c5c", words, *lamps),
                   _prim("#141414", *_wheels(-0.15, half, 0.32), *dark, rough=0.9)],
                  "owner's walk photographs 65_66, 67_66")


def trailer_navy() -> Asset:
    """A rounded navy coffee trailer 3 m long with its name in white and orange, a framed
    serving window with a raised flap and counter, mudguards, jacks and a tow bar
    (photographs 65_66, 68_66, where it is mostly hidden: the end door, vent, flap and tail
    lamps are guesses)."""
    half = 0.88
    body = _slab([(-1.45, 0.75), (-1.25, 0.5), (1.25, 0.5), (1.45, 0.75), (1.5, 1.8),
                  (1.2, 2.45), (0.6, 2.7), (-0.6, 2.7), (-1.2, 2.45), (-1.5, 1.8)], half)
    glass = _panel((0, half + 0.006, 1.85), 1.5, 0.75, math.pi / 2)
    rim = [_hbox((0, half + 0.012, z), (1.56, 0.024, 0.04)) for z in (1.47, 2.24)]
    rim += [_hbox((x, half + 0.012, 1.85), (0.04, 0.024, 0.8)) for x in (-0.76, 0, 0.76)]
    counter = _hbox((0, half + 0.12, 1.43), (1.65, 0.24, 0.04))
    flap = _slab([(-0.78, 2.28), (0.78, 2.28), (0.78, 2.32), (-0.78, 2.32)], 0.27, half + 0.26)
    stays = [_rod((x, half, 1.95), (x, half + 0.45, 2.28), 0.012, 6) for x in (-0.74, 0.74)]
    door = [_panel((1.08, half + 0.006, z), 0.46, 0.015, math.pi / 2) for z in (0.62, 2.15)]
    door += [_panel((x, half + 0.006, 1.385), 0.015, 1.53, math.pi / 2) for x in (0.85, 1.31)]
    handle = _rod((0.9, half + 0.03, 1.3), (0.9, half + 0.03, 1.45), 0.012, 6)
    cups = [_rod((-0.6 + 0.13 * k, half + 0.11, 1.45), (-0.6 + 0.13 * k, half + 0.11, 1.57),
                 0.035, 8) for k in range(3)]
    dark, bright = _running_gear(0.0, half, 0.32)
    vent = _cbox((-0.2, 0, 2.72), (0.5, 0.45, 0.07), 0.04)
    lamps = [_hbox((-1.49, s * 0.66, 1.0), (0.03, 0.1, 0.24)) for s in (-1, 1)]
    return _drawn("trailer_navy", "car",
                  [_prim("#1d2c52", body, flap, vent, rough=0.35),
                   _prim("#c07a34", glass, rough=0.25),
                   _prim("#b4b8ba", counter, *rim, *stays, handle, *bright, rough=0.35),
                   _prim("#f0f0ea", _text("KOOKS", 0.26, (0, half + 0.01, 1.14), math.pi / 2),
                         *cups, *door),
                   _prim("#e8862c", _text("COFFEE", 0.13, (0, half + 0.01, 0.82), math.pi / 2),
                         *lamps),
                   _prim("#141414", *_wheels(0.0, half, 0.32), *dark, rough=0.9)],
                  "owner's walk photographs 65_66, 68_66")


def event_tent() -> Asset:
    """A white peaked marquee 4 x 4 m on four poles, eaves at 2.4 m and point at 3.6 m, with
    a hanging valance, a frame under the eaves, struts to the point and weighted feet."""
    h = 2.0
    corners = [(-h, -h), (h, -h), (h, h), (-h, h)]
    verts = np.array([(x, y, 2.4) for x, y in corners] + [(x, y, 2.15) for x, y in corners]
                     + [(0, 0, 3.6)])
    faces = []
    for i in range(4):
        j = (i + 1) % 4
        faces += [(i, j, 8), (i + 4, j + 4, j), (i + 4, j, i)]
    faces = np.array(faces)
    both = (np.vstack([verts, verts - (0, 0, 0.012)]), np.vstack([faces, faces[:, ::-1] + 9]))
    corner = [np.array([x, y, 0.0]) for x, y in corners]
    poles = [_rod((x, y, 0.0), (x, y, 2.4), 0.035, 8) for x, y in corners]
    frame = [_rod(a + (0, 0, 2.38), b + (0, 0, 2.38), 0.02, 5)
             for a, b in zip(corner, corner[1:] + corner[:1], strict=True)]
    frame += [_rod(a * 0.98 + (0, 0, 2.36), (0, 0, 3.52), 0.018, 5) for a in corner]
    finial = _tube(0.05, 0.008, 3.55, 3.6, 8)
    feet = [_cbox((x, y, 0.05), (0.3, 0.3, 0.1), 0.04) for x, y in corners]
    return _drawn("event_tent", "column",
                  [_prim("#eef0ee", both, finial),
                   _prim("#a8acae", *poles, *frame, rough=0.4),
                   _prim("#4a4c4e", *feet)], "owner's walk photographs 41_88, 88_41")


def barrel() -> Asset:
    """A black 200 litre steel drum, with its two rolling hoops, rims and lid bungs."""
    lid = [_tube(0.272, 0.272, 0.86, 0.866, 16)]
    bungs = []
    for y, r in ((0.17, 0.045), (-0.17, 0.028)):
        v, f = _tube(r, r, 0.866, 0.882, 10)
        bungs.append((v + (0, y, 0), f))
    rims = []
    for z0, z1 in ((0.0, 0.025), (0.855, 0.88)):
        v, f = _tube(0.305, 0.305, z0, z1, 16)
        rims.append((v, f[:32]))        # open: the lid lies inside the rim
    return _drawn("barrel", "mailbox",
                  [_prim("#17181a", _tube(0.29, 0.29, 0.0, 0.866, 16), *rims,
                         _tube(0.31, 0.31, 0.28, 0.32, 16), _tube(0.31, 0.31, 0.56, 0.6, 16),
                         *lid, rough=0.45),
                   _prim("#5a5e60", *bungs, rough=0.4)], "owner's walk photograph 41_88")


def parasol(colour: str) -> Asset:
    """A market umbrella alone, 2.7 m across, to stand in the middle of a table."""
    n, reach = 8, 1.35
    ang = np.linspace(0, 2 * math.pi, n, endpoint=False)
    rim = np.c_[reach * np.cos(ang), reach * np.sin(ang), np.full(n, 2.14)]
    verts = np.vstack([rim, rim - (0, 0, 0.14), [[0, 0, 2.6]]])
    faces = []
    for i in range(n):
        j = (i + 1) % n
        faces += [(i, j, 2 * n), (i + n, j + n, j), (i + n, j, i)]
    faces = np.array(faces)
    both = (np.vstack([verts, verts - (0, 0, 0.012)]),
            np.vstack([faces, faces[:, ::-1] + len(verts)]))
    return _drawn(f"parasol_{colour}", "column",
                  [_prim(PARASOLS[colour], both),
                   _prim("#8a6a48", _tube(0.025, 0.025, 0.0, 2.62, 6))],
                  "owner's walk photographs 88_49, 12_4, 139_140, 191_203, 190_34")


def planter_egg() -> Asset:
    """A speckled tan egg-shaped pot 1 m tall with a rolled rim, dark soil, a band of small
    openings and strap leaves (photographs 33_46, 33_34)."""
    rings = [(0.0, 0.25), (0.1, 0.33), (0.25, 0.4), (0.55, 0.45), (0.8, 0.4), (0.92, 0.35),
             (1.0, 0.3)]
    pot = [_tube(a[1], b[1], a[0], b[0], 18) for a, b in zip(rings, rings[1:], strict=False)]
    rim = _tube(0.32, 0.32, 0.98, 1.02, 18)
    soil = _tube(0.28, 0.28, 1.02, 1.024, 14)
    leaves = []
    for k in range(13):
        c, s = math.cos(k * 2.4), math.sin(k * 2.4)
        top = (0.2 * c, 0.2 * s, 1.34 + 0.06 * (k % 4))
        leaves += [_rod((0.04 * c, 0.04 * s, 1.0), top, 0.02, 3),
                   _rod(top, (0.42 * c, 0.42 * s, 1.18), 0.012, 3)]
    speck = [_panel((0.452 * math.cos(a), 0.452 * math.sin(a), z), 0.025, 0.025, a)
             for k in range(30) for a, z in [(k * 2.4, 0.42 + 0.24 * ((k * 0.618) % 1.0))]]
    holes = [_panel((0.458 * math.cos(a), 0.458 * math.sin(a), 0.5), 0.04, 0.055, a)
             for a in np.linspace(0, 2 * math.pi, 16, endpoint=False)]
    return _drawn("planter_egg", "column",
                  [_prim("#b89c76", *pot, rim, rough=0.95),
                   _prim("#5a4632", soil, *speck, *holes, rough=0.95),
                   _prim("#3f6a34", *leaves)], "owner's walk photographs 33_46, 33_34")


def notice_board() -> Asset:
    """A 1.7 m cork board in a wooden frame on a wedge-shaped concrete foot, crowded with
    overlapping sheets of coloured paper (photographs 189_84, 37_38, 118_132). The sheets
    carry only bars of "print", never words; what is on the back is a guess."""
    cork = _cbox((0, 0, 1.3), (0.066, 1.66, 1.26), 0.006)
    frame = [_cbox((0, 0, z), (0.09, 1.7, 0.05)) for z in (0.675, 1.925)]
    frame += [_cbox((0, y, 1.3), (0.09, 0.05, 1.2)) for y in (-0.825, 0.825)]
    foot = _slab([(-0.35, 0.0), (0.3, 0.0), (0.04, 0.66), (-0.04, 0.66)], 0.3)
    papers: dict[str, list] = {c: [] for c in FLYERS}
    ink, pins = [], []
    for side, facing, count in ((1, 0.0, 30), (-1, math.pi, 18)):
        cols = 6 if side > 0 else 5
        for k in range(count):
            row, col = divmod(k, cols)
            high = math.ceil(count / cols)
            w = 0.19 + 0.08 * ((k * 0.618) % 1.0)
            h = 0.22 + 0.1 * ((k * 0.367) % 1.0)
            y = (col - (cols - 1) / 2) * (1.36 / (cols - 1)) + 0.04 * (k % 3 - 1)
            z = 0.87 + row * (0.87 / (high - 1)) + 0.025 * (k % 2)
            x = side * (0.035 + 0.0022 * (k % 4))
            tilt = 0.09 * ((k * 0.754) % 1.0 - 0.5)
            colour = FLYERS[0] if k % 3 == 0 else FLYERS[(k * 3 + row) % 7]
            papers[colour].append(_panel((x, y, z), w, h, facing, tilt))
            front = x + side * 0.0008
            ink.append(_panel((front, y, z + h * 0.27), w * 0.72, h * 0.13, facing, tilt))
            if k % 2:
                ink.append(_panel((front, y, z - h * 0.06), w * 0.6, h * 0.28, facing, tilt))
            pins.append(_panel((front + side * 0.0004, y, z + h * 0.43), 0.018, 0.018, facing))
    return _drawn("notice_board", "bulletin_board",
                  [_prim("#8a6440", *frame), _prim("#b59a70", cork, rough=0.95),
                   _prim("#8f8674", foot, rough=0.95),
                   _prim("#2c3038", *ink, *pins),
                   *[_prim(c, *p) for c, p in papers.items() if p]],
                  "owner's walk photographs 189_84, 37_38, 118_132")


def atm() -> Asset:
    """A cash machine 0.8 m wide and 2 m tall: a grey cabinet with a blue lit face, a lit
    name panel, a hooded screen, a sloping keypad shelf, card, receipt and cash slots
    (photograph 47_41). The small slots and keys are guesses."""
    case = [_cbox((-0.015, 0, 1.0), (0.27, 0.8, 2.0), 0.012)]
    face = [_cbox((0.135, 0, 1.22), (0.03, 0.68, 1.36), 0.006)]
    header = _panel((0.1515, 0, 1.79), 0.6, 0.13)
    hood = [_hbox((0.168, y, 1.34), (0.036, 0.03, 0.44)) for y in (-0.235, 0.235)]
    hood += [_hbox((0.168, 0, 1.575), (0.036, 0.5, 0.03))]
    screen = _panel((0.1515, 0, 1.34), 0.42, 0.34)
    shown = [_panel((0.1525, 0, 1.42), 0.24, 0.045), _panel((0.1525, 0, 1.34), 0.3, 0.02),
             *[_panel((0.1525, s * 0.13, z), 0.09, 0.03) for s in (-1, 1) for z in (1.27, 1.22)]]
    shelf = _slab([(0.12, 0.9), (0.2, 0.93), (0.2, 0.955), (0.12, 1.06)], 0.25)
    tilt = np.array([-0.08, 0, 0.105]) / 0.132
    up = np.array([tilt[2], 0, -tilt[0]])
    keys = []
    for r in range(4):
        for c in range(3):
            mid = np.array([0.2, (c - 1) * 0.05 - 0.04, 0.955]) + tilt * (0.022 + 0.028 * r)
            mid = mid + up * 0.002
            v = np.array([mid + np.array([0, dy, 0]) + tilt * dt for dy, dt in
                          ((-0.018, -0.01), (0.018, -0.01), (0.018, 0.01), (-0.018, 0.01))])
            keys.append((v, np.array([(0, 1, 2), (0, 2, 3)])))
    slots = [_hbox((0.155, 0.2, 1.08), (0.01, 0.12, 0.035)),
             _panel((0.151, -0.2, 1.09), 0.1, 0.012), _panel((0.151, 0, 0.78), 0.36, 0.055)]
    bezel = [_hbox((0.155, 0, z), (0.012, 0.42, 0.014)) for z in (0.74, 0.82)]
    return _drawn("atm", "mailbox",
                  [_prim("#8c9094", *case, rough=0.45), _prim("#1c46c0", *face, rough=0.35),
                   _prim("#10141c", screen, *slots, rough=0.15),
                   _prim("#b8bcc0", *hood, shelf, *bezel, rough=0.35),
                   _prim("#e8f0ff", header, *shown),
                   _prim("#33363c", *keys),
                   _prim("#14256a", _text("ATM", 0.08, (0.153, 0, 1.79), 0.0))],
                  "owner's walk photograph 47_41")


def vending(colour: str) -> Asset:
    """A drinks machine in one colour all over: a rounded door with its seam, two rows of
    five bottle pictures in white ovals with a price button under each, a white band, a coin
    and note column, a delivery flap, a dark plinth and feet (photographs 48_47, 148_149).
    No brand is drawn."""
    case = [_cbox((0, 0, 0.955), (0.85, 0.95, 1.75), 0.03)]
    plinth = [_hbox((-0.01, 0, 0.06), (0.8, 0.91, 0.04))]
    plinth += [_hbox((x, y, 0.02), (0.08, 0.08, 0.04))
               for x in (-0.33, 0.33) for y in (-0.38, 0.38)]
    front = 0.4262
    pods, bottles, caps, buttons = [], [], [], []
    for row, z in enumerate((1.56, 1.25)):
        for k in range(5):
            y = -0.355 + 0.13 * k
            pods.append(_rod((front - 0.004, y, z + 0.06), (front + 0.003, y, z + 0.06), 0.05, 10))
            pods.append(_rod((front - 0.004, y, z - 0.06), (front + 0.003, y, z - 0.06), 0.05, 10))
            pods.append(_panel((front + 0.003, y, z), 0.1, 0.12))
            drink = _panel((front + 0.005, y, z - 0.015), 0.048, 0.14)
            (bottles if (k + row) % 2 else caps).append(drink)
            bottles.append(_panel((front + 0.005, y, z + 0.072), 0.022, 0.034))
            buttons.append(_hbox((front + 0.004, y, z - 0.138), (0.012, 0.075, 0.028)))
    seam = [_panel((front, 0.215, 0.99), 0.008, 1.62), _panel((front, -0.11, 1.8), 0.66, 0.006)]
    column = [_hbox((0.43, 0.34, 1.22), (0.014, 0.17, 0.56))]
    black = [_panel((0.4385, 0.34, 1.42), 0.11, 0.07), _panel((0.4385, 0.34, 1.29), 0.09, 0.012),
             _panel((0.4385, 0.34, 1.21), 0.012, 0.05), _panel((0.4385, 0.34, 1.06), 0.09, 0.07),
             _hbox((0.429, -0.1, 0.36), (0.012, 0.56, 0.2))]
    flap = [_hbox((0.437, -0.1, 0.385), (0.008, 0.5, 0.1)),
            _rod((0.438, 0.4, 0.96), (0.438, 0.4, 1.0), 0.022, 8)]
    band = [_panel((front + 0.001, -0.095, 0.79), 0.56, 0.16),
            _panel((front + 0.001, -0.095, 0.63), 0.56, 0.03)]
    word = "DRINKS" if colour == "red" else "WATER"
    return _drawn(f"vending_{colour}", "mailbox",
                  [_prim(VENDING[colour], *case,
                         _text(word, 0.09, (front + 0.003, -0.095, 0.79), 0.0), rough=0.35),
                   _prim("#dfe3e6", *pods, *band, *buttons, *flap),
                   _prim("#101216", *plinth, *seam, *black, rough=0.3),
                   _prim("#c87a24", *caps), _prim("#3f86b4", *bottles),
                   _prim("#9ea4a8", *column, rough=0.35)],
                  "owner's walk photographs 48_47, 148_149")


def hydrant() -> Asset:
    """A yellow fire hydrant 0.75 m tall: a bolted flange, barrel, bonnet with its nut, two
    side nozzles and a front pumper cap."""
    bolts = []
    for z, r in ((0.06, 0.165), (0.58, 0.15)):
        for a in np.linspace(0, 2 * math.pi, 8, endpoint=False):
            v, f = _tube(0.016, 0.016, z, z + 0.022, 6)
            bolts.append((v + (r * math.cos(a), r * math.sin(a), 0), f))
    caps = [_rod((0, s * 0.2, 0.4), (0, s * 0.225, 0.4), 0.072, 8) for s in (-1, 1)]
    caps += [_rod((0, s * 0.225, 0.4), (0, s * 0.245, 0.4), 0.022, 5) for s in (-1, 1)]
    caps += [_rod((0.19, 0, 0.36), (0.22, 0, 0.36), 0.095, 10),
             _rod((0.22, 0, 0.36), (0.24, 0, 0.36), 0.028, 5)]
    return _drawn("hydrant", "column",
                  [_prim("#d9a514", _tube(0.19, 0.19, 0.0, 0.06, 14),
                         _tube(0.13, 0.13, 0.06, 0.52, 14), _tube(0.17, 0.17, 0.52, 0.58, 14),
                         _tube(0.14, 0.04, 0.58, 0.72, 14), _tube(0.035, 0.035, 0.7, 0.75, 5),
                         _rod((0, -0.2, 0.4), (0, 0.2, 0.4), 0.06, 10),
                         _rod((0, 0, 0.36), (0.19, 0, 0.36), 0.08, 12), *caps, *bolts,
                         rough=0.5)],
                  "owner's walk photographs 39_50, 75_77, 196_197")


def build_panels() -> Asset:
    """Three picture boards on a construction wall, each a few patches of sky blue, white and
    green: the renderings themselves are not copied."""
    board, sky, green, stone = [], [], [], []
    for k in range(3):
        y = (k - 1) * 2.4
        board.append(_box((0.03, y, 1.8), (0.02, 1.8, 1.4)))
        sky.append(_box((0.043, y, 2.13), (0.004, 1.68, 0.62)))
        green.append(_box((0.043, y - 0.3 + 0.3 * k, 1.36), (0.006, 0.8, 0.36)))
        stone.append(_box((0.045, y + 0.25 - 0.2 * k, 1.75), (0.006, 0.7, 0.34)))
    return _drawn("build_panels", "fence",
                  [_prim("#eceee8", *board), _prim("#7fb4dc", *sky), _prim("#5c8a44", *green),
                   _prim("#d8cfba", *stone)], "owner's walk photographs 123_130, 130_123")


def welcome_banner() -> Asset:
    """A 5 x 1 m green banner on two posts, a picture patch at one end and its two words."""
    cloth = _box((0, 0, 1.4), (0.02, 5.0, 1.0))
    picture = [_box((0.012, -1.85, 1.4), (0.004, 1.2, 0.9))]
    posts = [_rod((-0.03, s * 2.45, 0.0), (-0.03, s * 2.45, 1.95), 0.04) for s in (-1, 1)]
    return _drawn("welcome_banner", "bulletin_board",
                  [_prim("#1d5c42", cloth), _prim("#8fb0c4", *picture),
                   _prim("#f0f2ec", _text("DISCOVER", 0.28, (0.015, 0.6, 1.62), 0.0),
                         _text("UH MANOA", 0.34, (0.015, 0.6, 1.16), 0.0)),
                   _prim("#8a8e90", *posts)], "owner's walk photograph 73_70")


def _emblem(kind: str, colour: str, ground: str | None, face: float):
    """The drawing on one face of a banner: an H, a ringed seal, or waves in a disc."""
    y, x = face * 0.008, furniture.BANNER_OUT + furniture.BANNER_W / 2
    turn = face * math.pi / 2

    def box(dx, z, w, h, lift=0.0):
        return _box((x + dx, y + face * lift, z), (w, 0.006, h))

    def disc(z, r, lift=0.0):
        return _rod((x, y + face * lift - 0.003, z), (x, y + face * lift + 0.003, z), r, 16)

    if kind == "h":
        return [_prim(colour, box(-0.13, 0.95, 0.1, 0.5), box(0.13, 0.95, 0.1, 0.5),
                      box(0, 0.95, 0.18, 0.1)),
                _prim(colour, _text("HAWAII", 0.07, (x, y, 0.45), turn))]
    if kind == "seal":
        return [_prim(colour, disc(1.1, 0.21)), _prim(ground, disc(1.1, 0.15, 0.004)),
                _prim(colour, disc(1.1, 0.08, 0.008)),
                _prim(colour, _text("HAWAII", 0.08, (x, y, 0.68), turn),
                      *[box(0, z, 0.4, 0.015) for z in (0.45, 0.38, 0.31)])]
    waves = [_rod((x - 0.19 + 0.076 * k, y + face * 0.006, z + 0.035 * math.sin(k * 2.1)),
                  (x - 0.114 + 0.076 * k, y + face * 0.006, z + 0.035 * math.sin(2.1 * k + 2.1)),
                  0.012, 4) for z in (0.34, 0.45, 0.56) for k in range(5)]
    return [_prim(ground, disc(0.45, 0.24)), _prim(colour, *waves),
            _prim(colour, _text("SEA GRANT", 0.055, (x, y, 1.3), turn),
                  _text("50", 0.2, (x, y, 0.95), turn))]


def banner(design: str) -> Asset:
    """A printed lamp-post banner, 0.6 x 1.5 m, the same size and place on its pole as the
    plain one `furniture.banner_cloth` draws."""
    cloth, kind, colour, ground = BANNERS[design]
    w, h = furniture.BANNER_W, furniture.BANNER_H
    mid = furniture.BANNER_OUT + w / 2
    arms = [_rod((0.0, 0, z), (furniture.BANNER_OUT + w + 0.03, 0, z), 0.015)
            for z in (-0.015, h + 0.015)]
    return _drawn(f"banner_{design}", "street_light",
                  [_prim(cloth, _box((mid, 0, h / 2), (w, 0.008, h))),
                   *_emblem(kind, colour, ground, 1.0), *_emblem(kind, colour, ground, -1.0),
                   _prim("#2a2c2e", *arms)], "owner's walk photographs")


def planter_wall(pts: list, name: str) -> Asset:
    """A low pale-green concrete planter along `pts` (metres from its origin, on the ground),
    0.5 m wide and 0.45 m high, with strap-leaf tufts."""
    wall, soil, leaves = [], [], []
    for a, b in zip(pts, pts[1:], strict=False):
        d = np.subtract(b[:2], a[:2])
        long = float(np.linalg.norm(d))
        turn = np.array([[d[0], -d[1], 0], [d[1], d[0], 0], [0, 0, long]]) / long
        for out, size, z in ((wall, (long, 0.5, 0.45), 0.225), (soil, (long - 0.12, 0.36, 0.02),
                                                                0.455)):
            v, f = _box((long / 2, 0, z), size)
            out.append((v @ turn.T + a, f))
        for k in range(int(long / 0.35)):
            foot = np.asarray(a) + turn @ (0.25 + 0.35 * k, 0.06 * (k % 3 - 1), 0.46)
            for j in range(7):
                c, s = math.cos(j * 0.9 + k), math.sin(j * 0.9 + k)
                leaves.append(_rod(foot, foot + (0.2 * c, 0.2 * s, 0.32 + 0.04 * (j % 3)), 0.012,
                                   4))
    return _drawn(name, "curb", [_prim("#a9c4a6", _join(wall)), _prim("#4a3a2a", _join(soil)),
                                 _prim("#44683a", _join(leaves))],
                  "owner's walk photograph 167_168")


def models() -> dict[str, Asset]:
    made = [news_box(), trailer_cream(), trailer_navy(), event_tent(), barrel(), planter_egg(),
            notice_board(), atm(), hydrant(), build_panels(), welcome_banner(),
            *[parasol(c) for c in PARASOLS], *[vending(c) for c in VENDING],
            *[banner(d) for d in BANNERS]]
    return {a.name: a for a in made}
