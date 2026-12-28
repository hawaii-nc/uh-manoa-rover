"""Lettering on a wall, as real geometry: a building's own name where UH's photo shows it.

A style sheet's `signs` lists them:

    signs:
    - {text: HEMENWAY HALL, line: [E, N, E, N], z: 3.5, high_m: 0.18, color: '#e8e6df',
       board: '#2b3a4a', board_m: [2.2, 0.35], out_m: 0.06, deep_m: 0.02}

`line` is the stretch of wall the sign is centred on, outward to the right of its direction.
`z` is the middle of the capitals over the grade and `high_m` their height. `board` is a flat
plate from the wall out to `out_m`, `board_m` wide and high; the letters stand `deep_m` off it.

The letters are the outlines of the font that ships inside Pillow, so no system font decides
what a build looks like. It is a stand-in for the sign's own typeface.

More keys, each only where a photograph shows it:

- `font_style: serif` draws with the DejaVu Serif that ships inside matplotlib (Bitstream Vera
  licence); without matplotlib the default font is used.
- `spaced: 0.3` adds that many capital heights between letters.
- `vertical: true` stands the letters one above another, `z` the middle of the column.
- `frame: '#...'` puts a 3 cm rim of that colour round the board.
- `emblem: <name>` draws a simple likeness of a logo (see `EMBLEMS`), `high_m` across and `z`
  its middle. With `text` too, the words run under it, `text_m` high (default 0.14 of `high_m`).
  `marine_sciences` brings its own colours; the others are `color`.
"""

from __future__ import annotations

import math
from functools import lru_cache

import numpy as np
from shapely.affinity import scale, translate
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union

from .meshkit import polygon_rings, triangulate_polygon, wall_normal

FONT_PX = 200
SIMPLIFY = 0.012             # of the capital height; more would show in a round letter
FRAME_M = 0.03
STYLES = (None, "serif")


def _font(style: str | None):
    from PIL import ImageFont

    if style == "serif":
        try:
            import matplotlib
        except ImportError:          # pragma: no cover - the default font stands in
            pass
        else:
            path = f"{matplotlib.get_data_path()}/fonts/ttf/DejaVuSerif.ttf"
            return ImageFont.truetype(path, FONT_PX)
    return ImageFont.load_default(size=FONT_PX)


@lru_cache(maxsize=128)
def outlines(text: str, style: str | None = None, spaced: float = 0.0) -> tuple[Polygon, ...]:
    """The text's letters as polygons with their holes, in capital heights: x from the middle
    of the lettering, y up from the middle of a capital."""
    import cv2
    from PIL import Image, ImageDraw

    font = _font(style)
    _, top, _, bottom = font.getbbox("H", anchor="ls")
    cap = bottom - top
    # one run keeps the font's own kerning; spaced letters are set one by one
    runs, x = [], 0.0
    for piece in (list(text) if spaced else [text]):
        runs.append((x, piece))
        x += font.getlength(piece) + spaced * cap
    boxes = [(x + f[0], f[1], x + f[2], f[3])
             for x, f in ((x, font.getbbox(t, anchor="ls")) for x, t in runs)]
    left, up = min(q[0] for q in boxes), min(q[1] for q in boxes)
    right, down = max(q[2] for q in boxes), max(q[3] for q in boxes)
    pad = 4
    img = Image.new("L", (math.ceil(right - left) + 2 * pad, math.ceil(down - up) + 2 * pad))
    for x, piece in runs:
        ImageDraw.Draw(img).text((pad - left + x, pad - up), piece, fill=255, font=font,
                                 anchor="ls")
    ink = img.getbbox()
    if ink is None:
        return ()
    found, tree = cv2.findContours((np.asarray(img) > 127).astype(np.uint8), cv2.RETR_CCOMP,
                                   cv2.CHAIN_APPROX_SIMPLE)
    cx, cy = (ink[0] + ink[2] - 1) / 2, pad - up + (top + bottom) / 2

    def ring(i):
        pts = cv2.approxPolyDP(found[i], SIMPLIFY * cap, True).reshape(-1, 2)
        return [((x - cx) / cap, (cy - y) / cap) for x, y in pts]

    out = []
    for i, (_, _, child, parent) in enumerate(tree[0]):
        if parent >= 0 or len(shell := ring(i)) < 3:
            continue
        holes = []
        while child >= 0:
            if len(hole := ring(child)) >= 3:
                holes.append(hole)
            child = tree[0][child][0]
        shape = Polygon(shell, holes)
        if not shape.is_valid:
            shape = shape.buffer(0)
        out += [p for p in getattr(shape, "geoms", [shape]) if p.area > 0]
    return tuple(out)


def _polys(shape) -> list[Polygon]:
    return [p for p in getattr(shape, "geoms", [shape]) if p.geom_type == "Polygon" and p.area > 0]


def _disc(r: float) -> Polygon:
    return Point(0, 0).buffer(r, quad_segs=8)


def _ring_and_tree():
    """A round ring, an arch inside it and a tree: trunk, a bud and two pairs of curled boughs."""
    arch = _disc(0.36).difference(_disc(0.30)).intersection(box(-0.5, -0.1, 0.5, 0.5))
    trunk = Polygon([(-0.14, -0.45), (-0.05, -0.33), (-0.035, -0.08), (-0.06, 0.03),
                     (0.06, 0.03), (0.035, -0.08), (0.05, -0.33), (0.14, -0.45)])
    boughs = [LineString([(0, -0.06), (0, 0.17)]).buffer(0.032, quad_segs=3)]
    for side in (-1, 1):
        for line, w in (([(0, -0.02), (0.08, 0.12), (0.18, 0.13), (0.25, 0.03)], 0.038),
                        ([(0, -0.14), (0.09, -0.05), (0.17, -0.08), (0.20, -0.17)], 0.032)):
            boughs.append(LineString([(side * x, y) for x, y in line]).buffer(w, quad_segs=3))
    ring = _disc(0.5).difference(_disc(0.43))
    shape = unary_union([ring, arch, trunk, *boughs]).simplify(0.006)
    return [(None, _polys(shape), 0.0)]


def _uh_seal():
    """Two rings, an open book and a torch; no lettering."""
    rings = [_disc(0.5).difference(_disc(0.45)), _disc(0.37).difference(_disc(0.34))]
    page = Polygon([(0.015, -0.22), (0.23, -0.17), (0.23, -0.02), (0.015, -0.08)])
    torch = [box(-0.025, -0.06, 0.025, 0.1),
             Polygon([(-0.06, 0.12), (0.0, 0.29), (0.06, 0.12), (0.0, 0.09)])]
    shape = unary_union([*rings, page, scale(page, -1, 1, origin=(0, 0)), *torch])
    return [(None, _polys(shape), 0.0)]


def _marine_sciences():
    """A disc in green, blue and navy bands with three words in white (photograph 21_22)."""
    disc = _disc(0.5)
    layers = [(color, _polys(disc.intersection(box(-0.5, lo, 0.5, hi))), 0.0)
              for color, lo, hi in (("#3f7a55", 0.19, 0.5), ("#2f78a8", -0.2, 0.19),
                                    ("#243a63", -0.5, -0.2))]
    words = []
    for word, y in (("marine", 0.18), ("sciences", -0.01), ("building", -0.2)):
        words += [translate(scale(p, 0.13, 0.13, origin=(0, 0)), 0, y) for p in outlines(word)]
    return [*layers, ("#f4f6f4", words, 0.004)]


EMBLEMS = {"campus_center": _ring_and_tree, "warrior_rec": _ring_and_tree,
           "uh_seal": _uh_seal, "marine_sciences": _marine_sciences}


def _sign(scene, group: str, grade: float, spec: dict) -> bool:
    a, b = spec["line"][:2], spec["line"][2:]
    length = math.dist(a, b)
    u = ((b[0] - a[0]) / length, (b[1] - a[1]) / length)
    n = wall_normal(a, b)                    # a reader outside has u to the right
    mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    z, high = grade + spec["z"], spec["high_m"]
    back = spec.get("out_m", 0.04)
    front = back + spec.get("deep_m", 0.015)
    style, spaced = spec.get("font_style"), spec.get("spaced", 0.0)
    color = spec.get("color", "#e8e6df")
    text = str(spec.get("text", ""))

    # each layer: colour, shapes, their unit in metres, their middle over z, how far in front
    layers = []
    if "emblem" in spec:
        layers = [(c or color, shapes, high, 0.0, lift)
                  for c, shapes, lift in EMBLEMS[spec["emblem"]]()]
        if text.strip():
            small = spec.get("text_m", 0.14 * high)
            layers.append((color, outlines(text, style, spaced), small,
                           -high / 2 - 1.1 * small, 0.0))
    elif spec.get("vertical"):
        letters = list(text)
        step = high * (1.25 + spaced)
        for i, char in enumerate(letters):
            layers.append((color, outlines(char, style), high,
                           ((len(letters) - 1) / 2 - i) * step, 0.0))
    else:
        layers = [(color, outlines(text, style, spaced), high, 0.0, 0.0)]
    if not any(shapes for _, shapes, *_ in layers):
        return False

    def mesh(prefix, tint):
        return scene.mesh(group, "building",
                          scene.color_material(prefix, tint, roughness=0.6))

    def plate(wide, tall, deep, tint):
        mesh("sign_board", tint).box(
            (mid[0] + n[0] * deep / 2, mid[1] + n[1] * deep / 2, z - tall / 2),
            (wide, deep, tall), math.atan2(u[1], u[0]))

    if "board" in spec:
        wide, tall = spec["board_m"]
        plate(wide, tall, back, spec["board"])
        if "frame" in spec:
            plate(wide + 2 * FRAME_M, tall + 2 * FRAME_M, back - 0.008, spec["frame"])
    for tint, shapes, unit, dz, lift in layers:
        if not shapes:
            continue
        letters = mesh("sign", tint)

        def at(s, y, out, unit=unit, dz=dz):
            return (mid[0] + u[0] * s * unit + n[0] * out,
                    mid[1] + u[1] * s * unit + n[1] * out, z + dz + y * unit)

        for shape in shapes:
            verts, faces = triangulate_polygon(shape)
            letters.add([at(s, y, front + lift) for s, y in verts], faces)
            for ring in polygon_rings(shape):
                for p, q in zip(ring, ring[1:] + ring[:1], strict=True):
                    letters.quad(at(*p, back), at(*q, back), at(*q, front + lift),
                                 at(*p, front + lift))
    return True


def build(scene, group: str, grade: float, specs) -> int:
    """Draw every sign of a sheet. Returns how many were drawn."""
    return sum(_sign(scene, group, grade, spec) for spec in specs or ())
