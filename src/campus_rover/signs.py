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
"""

from __future__ import annotations

import math
from functools import lru_cache

import numpy as np
from shapely.geometry import Polygon

from .meshkit import polygon_rings, triangulate_polygon, wall_normal

FONT_PX = 200
SIMPLIFY = 0.012             # of the capital height; more would show in a round letter


@lru_cache(maxsize=64)
def outlines(text: str) -> tuple[Polygon, ...]:
    """The text's letters as polygons with their holes, in capital heights: x from the middle
    of the lettering, y up from the middle of a capital."""
    import cv2
    from PIL import Image, ImageDraw, ImageFont

    font = ImageFont.load_default(size=FONT_PX)
    _, top, _, bottom = font.getbbox("H", anchor="ls")
    cap = bottom - top
    left, up, right, down = font.getbbox(text, anchor="ls")
    pad = 4
    img = Image.new("L", (math.ceil(right - left) + 2 * pad, math.ceil(down - up) + 2 * pad))
    ImageDraw.Draw(img).text((pad - left, pad - up), text, fill=255, font=font, anchor="ls")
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


def _sign(scene, group: str, grade: float, spec: dict) -> bool:
    a, b = spec["line"][:2], spec["line"][2:]
    length = math.dist(a, b)
    u = ((b[0] - a[0]) / length, (b[1] - a[1]) / length)
    n = wall_normal(a, b)                    # a reader outside has u to the right
    mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    z, high = grade + spec["z"], spec["high_m"]
    back = spec.get("out_m", 0.04)
    front = back + spec.get("deep_m", 0.015)
    shapes = outlines(str(spec["text"]))
    if not shapes:
        return False

    def mesh(prefix, color):
        return scene.mesh(group, "building",
                          scene.color_material(prefix, color, roughness=0.6))

    def at(s, y, out):
        return (mid[0] + u[0] * s * high + n[0] * out,
                mid[1] + u[1] * s * high + n[1] * out, z + y * high)

    if "board" in spec:
        wide, tall = spec["board_m"]
        mesh("sign_board", spec["board"]).box(
            (mid[0] + n[0] * back / 2, mid[1] + n[1] * back / 2, z - tall / 2),
            (wide, back, tall), math.atan2(u[1], u[0]))
    letters = mesh("sign", spec.get("color", "#e8e6df"))
    for shape in shapes:
        verts, faces = triangulate_polygon(shape)
        letters.add([at(s, y, front) for s, y in verts], faces)
        for ring in polygon_rings(shape):
            for p, q in zip(ring, ring[1:] + ring[:1], strict=True):
                letters.quad(at(*p, back), at(*q, back), at(*q, front), at(*p, front))
    return True


def build(scene, group: str, grade: float, specs) -> int:
    """Draw every sign of a sheet. Returns how many were drawn."""
    return sum(_sign(scene, group, grade, spec) for spec in specs or ())
