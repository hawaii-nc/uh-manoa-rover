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
from .furniture import _box, _drawn, _join, _prim, _rod, _slab, _text, _tube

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
    """A green newspaper box, 0.6 m wide and 1.37 m tall, with its white name plates."""
    body = [_box((0, 0, 0.06), (0.4, 0.5, 0.12)), _box((0, 0, 0.47), (0.46, 0.56, 0.7)),
            _box((-0.02, 0, 1.09), (0.46, 0.6, 0.54)),
            _box((-0.02, 0, 1.365), (0.5, 0.62, 0.01))]
    white = [_box((0.214, 0, 1.28), (0.006, 0.42, 0.1)), _box((0.233, 0, 0.46), (0.006, 0.3, 0.4))]
    return _drawn("news_box", "mailbox",
                  [_prim("#1f8a3c", *body, rough=0.45), _prim("#e8ece6", *white),
                   _prim("#2a3a30", _box((0.214, 0, 1.03), (0.006, 0.42, 0.34)), rough=0.15),
                   _prim("#14361e", _text("KA LEO", 0.07, (0.219, 0, 1.28), 0.0))],
                  "owner's walk photographs 69_87, 172_171")


def _wheels(x: float, half: float, r: float):
    return [_rod((x, s * (half - 0.14), r), (x, s * (half + 0.02), r), r, 14) for s in (-1, 1)]


def trailer_cream() -> Asset:
    """A cream teardrop ice trailer 3 m long with a lifted hatch on +y and a band of bright
    patches under it (the rainbow print, as blobs)."""
    half = 0.85
    body = _slab([(-1.5, 0.55), (1.25, 0.55), (1.3, 1.2), (1.2, 1.9), (0.8, 2.35), (0.1, 2.5),
                  (-0.9, 2.45), (-1.35, 2.1), (-1.5, 1.6)], half)
    hatch = _box((-0.2, half + 0.34, 2.33), (1.7, 0.72, 0.04))
    stays = [_rod((x, half, 1.75), (x, half + 0.62, 2.32), 0.012, 4) for x in (-1.0, 0.6)]
    opening = _box((-0.2, half + 0.004, 1.82), (1.6, 0.012, 0.75))
    counter = _box((-0.2, half + 0.12, 1.42), (1.75, 0.24, 0.04))
    cols = ("#e2634a", "#3aa6a0", "#f0b32e", "#e47aa0", "#5a9a48")
    blobs: dict[str, list] = {c: [] for c in cols}
    for k in range(26):
        x = -1.38 + 2.52 * ((k * 0.618) % 1.0)
        z = 0.7 + 0.62 * ((k * 0.367) % 1.0)
        blobs[cols[k % 5]].append(_rod((x, half + 0.002, z), (x, half + 0.01, z),
                                       0.06 + 0.035 * (k % 3), 9))
    plate = _box((-0.2, half + 0.014, 1.12), (1.3, 0.008, 0.26))
    words = _text("PERFECT DAY", 0.14, (-0.2, half + 0.022, 1.12), math.pi / 2)
    return _drawn("trailer_cream", "car",
                  [_prim("#e9e2cc", body, hatch, plate, rough=0.4),
                   _prim("#22262a", opening), _prim("#b4b8ba", counter, *stays, rough=0.35),
                   *[_prim(c, *b) for c, b in blobs.items()], _prim("#c23c5c", words),
                   _prim("#141414", *_wheels(-0.15, half, 0.32), rough=0.9),
                   _prim("#55585a", _rod((1.25, 0, 0.6), (1.85, 0, 0.55), 0.04),
                         _rod((1.75, 0, 0.0), (1.75, 0, 0.55), 0.03))],
                  "owner's walk photographs 65_66, 67_66")


def trailer_navy() -> Asset:
    """A rounded navy coffee trailer 3 m long with its name in white and orange."""
    half = 0.88
    body = _slab([(-1.45, 0.75), (-1.25, 0.5), (1.25, 0.5), (1.45, 0.75), (1.5, 1.8),
                  (1.2, 2.45), (0.6, 2.7), (-0.6, 2.7), (-1.2, 2.45), (-1.5, 1.8)], half)
    glass = _box((0, half + 0.004, 1.85), (1.5, 0.012, 0.75))
    counter = _box((0, half + 0.12, 1.43), (1.65, 0.24, 0.04))
    return _drawn("trailer_navy", "car",
                  [_prim("#1d2c52", body, rough=0.35), _prim("#c07a34", glass, rough=0.25),
                   _prim("#b4b8ba", counter, rough=0.35),
                   _prim("#f0f0ea", _text("KOOKS", 0.26, (0, half + 0.01, 1.14), math.pi / 2)),
                   _prim("#e8862c", _text("COFFEE", 0.13, (0, half + 0.01, 0.82), math.pi / 2)),
                   _prim("#141414", *_wheels(0.0, half, 0.32), rough=0.9),
                   _prim("#55585a", _rod((1.3, 0, 0.6), (1.85, 0, 0.55), 0.04),
                         _rod((1.75, 0, 0.0), (1.75, 0, 0.55), 0.03))],
                  "owner's walk photographs 65_66, 68_66")


def event_tent() -> Asset:
    """A white peaked marquee 4 x 4 m on four poles, eaves at 2.4 m and point at 3.6 m."""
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
    poles = [_rod((x, y, 0.0), (x, y, 2.4), 0.035) for x, y in corners]
    feet = [_box((x, y, 0.05), (0.3, 0.3, 0.1)) for x, y in corners]
    return _drawn("event_tent", "column",
                  [_prim("#eef0ee", both), _prim("#a8acae", *poles, rough=0.4),
                   _prim("#4a4c4e", *feet)], "owner's walk photographs 41_88, 88_41")


def barrel() -> Asset:
    """A black 200 litre steel drum."""
    return _drawn("barrel", "mailbox",
                  [_prim("#17181a", _tube(0.29, 0.29, 0.0, 0.88, 14),
                         _tube(0.31, 0.31, 0.28, 0.32, 14), _tube(0.31, 0.31, 0.56, 0.6, 14),
                         rough=0.45)], "owner's walk photograph 41_88")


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
    """A speckled tan egg-shaped pot 1 m tall with strap leaves."""
    rings = [(0.0, 0.25), (0.25, 0.38), (0.55, 0.45), (0.8, 0.4), (1.0, 0.3)]
    pot = [_tube(a[1], b[1], a[0], b[0], 14) for a, b in zip(rings, rings[1:], strict=False)]
    leaves = []
    for k in range(9):
        c, s = math.cos(k * 2.4), math.sin(k * 2.4)
        top = (0.22 * c, 0.22 * s, 1.35 + 0.05 * (k % 4))
        leaves += [_rod((0.04 * c, 0.04 * s, 0.95), top, 0.018, 4),
                   _rod(top, (0.42 * c, 0.42 * s, 1.18), 0.014, 4)]
    speck = [_box((math.cos(a) * r, math.sin(a) * r, z), (0.035, 0.035, 0.035))
             for k in range(36) for a, z, r in [(k * 2.4, 0.25 + 0.55 * ((k * 0.618) % 1.0), 0.41)]]
    return _drawn("planter_egg", "column",
                  [_prim("#b89c76", *pot, rough=0.95), _prim("#7a6448", *speck),
                   _prim("#3f6a34", *leaves)], "owner's walk photographs 33_46, 33_34")


def notice_board() -> Asset:
    """A 1.6 m board of coloured flyers on a wedge foot; the flyers are plain colour patches."""
    frame = _box((0, 0, 1.3), (0.08, 1.7, 1.3))
    foot = _slab([(-0.35, 0.0), (0.3, 0.0), (0.04, 0.68), (-0.04, 0.68)], 0.3)
    papers: dict[str, list] = {c: [] for c in FLYERS}
    for row in range(4):
        for col in range(6):
            k = row * 6 + col
            y = -0.7 + col * 0.28 + 0.02 * (k % 3 - 1)
            z = 0.84 + row * 0.3 + 0.015 * (k % 2)
            papers[FLYERS[(k * 3 + row) % 7]].append(
                _box((0.043 + 0.001 * (k % 2), y, z), (0.004, 0.22 + 0.03 * (k % 2), 0.25)))
    return _drawn("notice_board", "bulletin_board",
                  [_prim("#b59a70", frame, foot),
                   *[_prim(c, *p) for c, p in papers.items() if p]],
                  "owner's walk photographs 189_84, 37_38")


def atm() -> Asset:
    """A cash machine in a blue lit surround, 0.8 m wide and 2 m tall."""
    return _drawn("atm", "mailbox",
                  [_prim("#1c46c0", _box((0, 0, 1.0), (0.3, 0.8, 2.0)), rough=0.35),
                   _prim("#10141c", _box((0.152, 0, 1.28), (0.006, 0.4, 0.34)), rough=0.15),
                   _prim("#b8bcc0", _box((0.17, 0, 1.0), (0.06, 0.5, 0.08)), rough=0.35),
                   _prim("#e8f0ff", _box((0.153, 0, 1.78), (0.006, 0.62, 0.14)))],
                  "owner's walk photograph 47_41")


def vending(colour: str) -> Asset:
    """A drinks machine in one colour all over, its front a light panel of bottle buttons."""
    buttons = [_box((0.437, y, z), (0.004, 0.08, 0.12))
               for y in (-0.27, -0.14, -0.01, 0.12) for z in (1.2, 1.42, 1.64)]
    return _drawn(f"vending_{colour}", "mailbox",
                  [_prim(VENDING[colour], _box((0, 0, 0.915), (0.85, 0.95, 1.83)), rough=0.35),
                   _prim("#dfe3e6", *buttons, _box((0.427, -0.07, 0.75), (0.004, 0.6, 0.05))),
                   _prim("#101216", _box((0.427, -0.07, 0.38), (0.004, 0.55, 0.2)),
                         _box((0.427, 0.33, 1.2), (0.004, 0.18, 0.4)))],
                  "owner's walk photographs 48_47, 148_149")


def hydrant() -> Asset:
    """A yellow fire hydrant 0.75 m tall."""
    return _drawn("hydrant", "column",
                  [_prim("#d9a514", _tube(0.19, 0.19, 0.0, 0.06, 12),
                         _tube(0.13, 0.13, 0.06, 0.52, 12), _tube(0.17, 0.17, 0.52, 0.58, 12),
                         _tube(0.14, 0.04, 0.58, 0.72, 12), _tube(0.035, 0.035, 0.7, 0.75, 6),
                         _rod((0, -0.2, 0.4), (0, 0.2, 0.4), 0.06, 8),
                         _rod((0, 0, 0.36), (0.2, 0, 0.36), 0.08, 10), rough=0.5)],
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
