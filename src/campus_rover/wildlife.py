"""The birds, chickens and cats of the Manoa campus: who they are, their shapes, where they go.

`living/animals.js` moves them. What a source says about a species (that it is there, its size,
its colours) is in `SPECIES` with the source; how many there are, where exactly and what they do
is assumed, and named as a constant below.

Python places them (`plan`), writes their shapes (`export_models`) and, once, converts
Microsoft Rocketbox's hen and rooster (MIT) to light textured meshes (`fetch_chickens`):

    python -m campus_rover.wildlife --rocketbox <checkout> --out <site>/cache/assets/wildlife
"""

from __future__ import annotations

import io
import json
import math
from datetime import date
from pathlib import Path

import numpy as np

from .meshkit import Scene, hex_to_linear

# ---- sources -----------------------------------------------------------------------

_WIKI = "https://en.wikipedia.org/wiki/"
# Named on the Manoa campus itself.
_UH_PBRC = "https://www6.pbrc.hawaii.edu/archive/birds/mynahs.html"
_UH_LIGHT = "https://www.hawaii.edu/news/2026/09/21/campus-lighting-safety-bird-protection/"
_UH_TERN = "https://www.hawaii.edu/news/2025/07/16/manu-o-ku-rescue-uh-manoa/"
_UH_CATS = "https://escholarship.org/uc/item/2566465v"
# Counted or listed in urban Honolulu.
_COUNTS = "https://files.hawaii.gov/dbedt/economic/databook/2024-individual/05/055724.pdf"
_KAPIOLANI = "https://hawaiibirdingtrails.hawaii.gov/?p=1660"
_HEN_NEWS = "https://www.yahoo.com/news/articles/hawaii-residents-sick-early-crowing-050442899.html"

# Lengths and wingspans in metres. `assumed` lists the numbers no source read for this gave.
# `share` is of the small ground flocks and is assumed: no campus count was found (the state's
# Honolulu count table has the zebra dove highest in most years, which the order follows).
SPECIES: dict[str, dict] = {
    "zebra_dove": {
        "name": "zebra dove", "length": 0.21, "span": 0.25, "share": 0.40, "flap_hz": 9.0,
        "back": "#8a7a68", "belly": "#c9a59a", "head": "#8d9aa6", "bill": "#6f7680",
        "tail": "#6b5d50", "tip": "#4a4038", "leg": "#b8766a", "bars": "#453b33",
        "habitat": "lawns, paving, under tables", "assumed": [],
        "sources": [_WIKI + "Zebra_dove", _COUNTS, _KAPIOLANI]},
    "myna": {
        "name": "common myna", "length": 0.25, "span": 0.38, "share": 0.36, "flap_hz": 6.0,
        "back": "#5a3d2b", "belly": "#5e4332", "head": "#141214", "bill": "#e8b82e",
        "tail": "#1c1816", "tip": "#201a18", "leg": "#e8b82e", "patch": "#f2f0ea",
        "mask": "#e8b82e", "habitat": "lawns, outdoor eating places",
        "assumed": ["span"], "sources": [_WIKI + "Common_myna", _UH_PBRC, _COUNTS]},
    "spotted_dove": {
        "name": "spotted dove", "length": 0.30, "span": 0.45, "share": 0.12, "flap_hz": 7.0,
        "back": "#6e5d4e", "belly": "#c49c90", "head": "#a4a0a2", "bill": "#38322f",
        "tail": "#4d423a", "tip": "#eeeae4", "leg": "#b06458", "bars": "#1d1a19",
        "habitat": "lawns, trees", "assumed": ["span"],
        "sources": [_WIKI + "Spotted_dove", _COUNTS]},
    "bulbul": {
        "name": "red-vented bulbul", "length": 0.20, "span": 0.29, "share": 0.06, "flap_hz": 8.0,
        "back": "#3b2f27", "belly": "#5c4d41", "head": "#151210", "bill": "#141212",
        "tail": "#161311", "tip": "#e8e4dc", "leg": "#201c1a", "vent": "#c4271f",
        "habitat": "trees, hedges", "assumed": ["span"],
        "sources": [_WIKI + "Red-vented_bulbul", _UH_PBRC, _COUNTS]},
    "cardinal": {
        "name": "red-crested cardinal", "length": 0.19, "span": 0.28, "share": 0.06,
        "flap_hz": 9.0, "back": "#6d7074", "belly": "#efece6", "head": "#c42b1e",
        "bill": "#d8c8b8", "tail": "#4a4d52", "tip": "#45484d", "leg": "#8a7a70",
        "crest": "#c42b1e", "habitat": "lawns, trees", "assumed": ["length", "span"],
        "sources": [_WIKI + "Red-crested_cardinal", _KAPIOLANI, _COUNTS]},
    "kolea": {                       # winter plumage; alone on its own stretch of lawn
        "name": "Pacific golden plover (kolea)", "length": 0.25, "span": 0.61, "share": 0.0,
        "flap_hz": 6.0, "back": "#7a6438", "belly": "#cdbd9c", "head": "#9c8656",
        "bill": "#1c1a18", "tail": "#5a4a2e", "tip": "#4a3d28", "leg": "#4c4a48",
        "bars": "#3c3020", "habitat": "lawns, August to April", "assumed": [],
        "sources": [_WIKI + "Pacific_golden_plover", _UH_LIGHT]},
    "white_tern": {
        "name": "white tern (manu-o-Ku)", "length": 0.28, "span": 0.76, "share": 0.0,
        "flap_hz": 3.0, "back": "#f6f6f4", "belly": "#f8f8f6", "head": "#f8f8f6",
        "bill": "#15161a", "tail": "#f4f4f2", "tip": "#e4e4e2", "leg": "#3a4a6a",
        "eye_ring": "#111114", "habitat": "nests in campus trees",
        "assumed": ["length", "span"], "sources": [_UH_TERN, _UH_LIGHT]},
    "egret": {
        "name": "cattle egret", "length": 0.50, "span": 0.92, "share": 0.0, "flap_hz": 2.5,
        "back": "#f4f2ea", "belly": "#f6f4ee", "head": "#f4f0e2", "bill": "#e4b83a",
        "tail": "#eeece4", "tip": "#e8e6de", "leg": "#9a9460",
        "habitat": "passing over", "assumed": [],
        "sources": [_WIKI + "Cattle_egret", _KAPIOLANI]},
    "hen": {
        "name": "feral chicken (hen)", "length": 0.42, "span": 0.60, "share": 0.0,
        "flap_hz": 5.0, "back": "#7a4a26", "belly": "#9a6a3c", "head": "#8a5228",
        "bill": "#d8b060", "tail": "#2a1c14", "tip": "#3a2618", "leg": "#c8a040",
        "comb": "#b8231c", "habitat": "lawns and planting", "assumed": ["length", "span"],
        "sources": [_HEN_NEWS]},
    "rooster": {
        "name": "feral chicken (rooster)", "length": 0.52, "span": 0.70, "share": 0.0,
        "flap_hz": 4.5, "back": "#8a3418", "belly": "#1c1a18", "head": "#c8781c",
        "bill": "#d8b060", "tail": "#10201a", "tip": "#142018", "leg": "#c8a040",
        "comb": "#c4231c", "habitat": "lawns and planting", "assumed": ["length", "span"],
        "sources": [_HEN_NEWS]},
}

# Domestic cats, sizes and coats assumed; that campus has them is UH's own study.
CATS: dict[str, dict] = {
    "cat_tabby": {"coat": "#6e655a", "chest": "#bdb4a6"},
    "cat_black": {"coat": "#1b1918", "chest": "#2a2725"},
    "cat_ginger": {"coat": "#b4712f", "chest": "#e6cfa8"},
}
CAT_SOURCE = _UH_CATS

# ---- assumptions: how many, how far apart -------------------------------------------

LAWN_PER_FLOCK_M2 = 700.0     # one small flock per this much lawn near the route
MAX_FLOCKS = 36
FLOCK_SIZE = {"zebra_dove": (2, 6), "myna": (2, 4), "spotted_dove": (1, 3),
              "bulbul": (2, 2), "cardinal": (2, 3)}
NEAR_ROUTE_M = 60.0
SEAT_FLOCKS = 6               # mynas and zebra doves that work the tables
KOLEA_PER_M2 = 2500.0         # a territory each
MAX_KOLEA = 14
KOLEA_APART_M = 22.0
CHICKENS = 14                 # what the frozen scene had
CATS_N = 4
TERNS = 6
EGRETS = 2
WINTER_MONTHS = {8, 9, 10, 11, 12, 1, 2, 3, 4}       # kolea, from the source above
FLY_M_PER_S = 8.0
PERCH_AT = 0.72               # of a tree's height and crown: on the outer twigs, not inside
CLEAR_M = 0.6                 # from a road or a wall


# ---- shapes ------------------------------------------------------------------------
# A part is built in the animal's own frame: origin on the ground between its feet, +x the way
# it faces, +y its left, +z up. Wings are built spread; folded ones are painted on the flanks.

def _lin(code: str) -> np.ndarray:
    return np.array(hex_to_linear(code))


class _Part:
    def __init__(self, scene: Scene, cls: str, name: str) -> None:
        mat = scene.material(name, (1.0, 1.0, 1.0), roughness=0.85)
        self.mesh = scene.mesh("agents/animals", cls, mat)

    def add(self, verts, faces, colours) -> None:
        verts = np.asarray(verts, float)
        colours = np.asarray(colours, float)
        if colours.ndim == 1:
            colours = np.tile(colours, (len(verts), 1))
        self.mesh.add(verts, faces, shade=colours)

    def loft(self, rings, colour, n: int = 7) -> None:
        """`rings`: (x, y, z, half width, half height), tail to front; `colour(i, up)` gives a
        ring's vertex colour, `up` from -1 (under) to 1 (over)."""
        a = np.linspace(0, 2 * math.pi, n, endpoint=False) + math.pi / 2
        verts, cols = [], []
        spine = np.array([r[:3] for r in rings], float)
        for i, (x, y, z, w, h) in enumerate(rings):
            # each ring lies across the spine, so an upright leg or neck stays round
            ahead = spine[min(i + 1, len(rings) - 1)] - spine[max(i - 1, 0)]
            ahead /= np.linalg.norm(ahead)
            side = np.cross((0.0, 0.0, 1.0), ahead)
            wide = np.linalg.norm(side)               # none where the spine stands upright
            side = side / wide if wide > 0.2 else np.array((0.0, 1.0, 0.0))
            over = np.cross(ahead, side)
            for t in a:
                verts.append((x, y, z) + w * math.cos(t) * side + h * math.sin(t) * over)
                cols.append(colour(i, math.sin(t)))
        faces = []
        for i in range(len(rings) - 1):
            for j in range(n):
                p, q = i * n + j, i * n + (j + 1) % n
                faces += [(p, p + n, q + n), (p, q + n, q)]
        for i, flip in ((0, False), (len(rings) - 1, True)):
            x, y, z = rings[i][:3]
            verts.append((x, y, z))
            cols.append(colour(i, 0.0))
            for j in range(n):
                p, q = i * n + j, i * n + (j + 1) % n
                faces.append((len(verts) - 1, q, p) if flip else (len(verts) - 1, p, q))
        self.add(verts, faces, cols)

    def cone(self, base, tip, radius: float, colour, n: int = 4) -> None:
        base, tip = np.asarray(base, float), np.asarray(tip, float)
        d = (tip - base) / np.linalg.norm(tip - base)
        u = np.cross(d, (0, 1, 0) if abs(d[1]) < 0.9 else (1, 0, 0))
        u /= np.linalg.norm(u)
        v = np.cross(d, u)
        a = np.linspace(0, 2 * math.pi, n, endpoint=False)
        verts = [base + radius * (math.cos(t) * u + math.sin(t) * v) for t in a] + [tip]
        self.add(verts, [(j, (j + 1) % n, n) for j in range(n)], colour)

    def sheet(self, pts, colours) -> None:
        """A flat fan seen from both sides (wing, tail)."""
        n = len(pts)
        fan = [(0, i, i + 1) for i in range(1, n - 1)]
        self.add(pts, fan, colours)
        self.add(pts, [f[::-1] for f in fan], colours)


def bird_model(scene: Scene, key: str) -> dict:
    """The parts of one species' procedural bird, and where they hinge."""
    s = SPECIES[key]
    cls = "chicken" if key in ("hen", "rooster") else "bird"
    ln = s["length"]
    c = {k: _lin(v) for k, v in s.items() if isinstance(v, str) and v.startswith("#")}
    part = {p: _Part(scene, cls, f"{key}-{p}") for p in
            ("body", "head", "legs", "wing_l", "wing_r")}
    long_legs = {"egret": 0.30, "kolea": 0.24, "hen": 0.22, "rooster": 0.25, "myna": 0.17}
    hip = ln * long_legs.get(key, 0.11)            # belly height over the ground
    half_w, half_h = ln * 0.13, ln * 0.15
    mid = hip + half_h
    erect = 0.10 * ln                              # the chest rides higher than the tail

    def body_colour(i, up):
        col = c["back"] if up > 0.15 else c["belly"]
        if "vent" in c and i <= 1 and up < -0.1:
            col = c["vent"]
        if "bars" in c and i % 2 == 0 and up > -0.5:
            col = col * 0.45 + c["bars"] * 0.55
        return col

    part["body"].loft([(x * ln, 0.0, mid + z * ln, w * half_w, h * half_h) for x, z, w, h in (
        (-0.28, -0.01, 0.25, 0.22), (-0.19, -0.01, 0.65, 0.62), (-0.07, 0.0, 0.95, 0.95),
        (0.06, 0.02, 1.0, 1.0), (0.17, 0.07, 0.78, 0.8), (0.24, 0.11, 0.45, 0.5))], body_colour)
    for side in (1, -1):                           # folded wings, a shade off the back
        part["body"].loft([(x * ln, side * half_w * y, mid + z * ln, w * ln, h * ln)
                           for x, y, z, w, h in (
                               (-0.33, 0.35, 0.03, 0.006, 0.01), (-0.16, 0.95, 0.03, 0.02, 0.06),
                               (0.02, 0.98, 0.04, 0.025, 0.085), (0.15, 0.78, 0.07, 0.012, 0.05))],
                          lambda i, up: c["tip"] if i == 0 else c["back"] * (0.85 + 0.2 * up),
                          n=6)
    # tail
    t0, z0 = -0.26 * ln, mid
    if key == "rooster":                           # the arching sickle feathers
        for side in (0.02, -0.02):
            part["body"].sheet([(t0, side, z0), (t0 - 0.22 * ln, side, z0 + 0.34 * ln),
                                (t0 - 0.42 * ln, side * 2, z0 + 0.20 * ln),
                                (t0 - 0.46 * ln, side * 2, z0 - 0.10 * ln),
                                (t0 - 0.30 * ln, side, z0 + 0.14 * ln)], c["tail"])
    else:
        rise = 0.18 if key == "hen" else -0.02
        length = 0.10 if key in ("egret", "kolea") else 0.24
        end = t0 - length * ln
        part["body"].sheet([(t0, half_w * 0.3, z0), (end, half_w * 0.65, z0 + rise * ln),
                            (end, -half_w * 0.65, z0 + rise * ln), (t0, -half_w * 0.3, z0)],
                           [c["tail"], c["tip"], c["tip"], c["tail"]])

    # head, on its neck
    neck = (0.19 * ln, 0.0, mid + erect)
    tall = {"egret": 0.34, "hen": 0.28, "rooster": 0.34}.get(key, 0.13)
    hx, hz = neck[0] + 0.09 * ln, neck[2] + tall * ln
    r = ln * (0.075 if key in ("egret", "hen", "rooster") else 0.095)
    head = part["head"]
    head.loft([(neck[0] - 0.02 * ln, 0.0, neck[2], r * 0.95, r * 0.95),
               ((neck[0] + hx) / 2, 0.0, (neck[2] + hz) / 2 - 0.01 * ln, r * 0.62, r * 0.66),
               (hx - r * 0.7, 0.0, hz, r * 0.82, r * 0.86), (hx + r * 0.15, 0.0, hz, r, r),
               (hx + r * 0.85, 0.0, hz - r * 0.1, r * 0.55, r * 0.55)],
              lambda i, up: c["belly"] if i == 0 and up < 0 else c["head"])
    bill = ln * {"egret": 0.16, "white_tern": 0.15, "myna": 0.10, "kolea": 0.11}.get(key, 0.08)
    head.cone((hx + r * 0.75, 0.0, hz - r * 0.1), (hx + r * 0.75 + bill, 0.0, hz - r * 0.35),
              r * 0.34, c["bill"])
    for side in (1, -1):                           # eyes, and the patch or ring round them
        if "mask" in c:
            head.cone((hx + r * 0.1, side * r * 0.85, hz + r * 0.05),
                      (hx - r * 0.5, side * r * 1.08, hz), r * 0.42, c["mask"], n=4)
        big = 0.3 if "eye_ring" in c else 0.17
        head.cone((hx + r * 0.35, side * r * 0.86, hz + r * 0.15),
                  (hx + r * 0.35, side * r * 1.1, hz + r * 0.15), r * big, _lin("#0c0a0a"), n=4)
    if "crest" in c:
        head.cone((hx - r * 0.1, 0.0, hz + r * 0.7), (hx - r * 0.7, 0.0, hz + r * 2.0),
                  r * 0.5, c["crest"])
    if "comb" in c:
        high = 1.9 if key == "rooster" else 1.4
        head.sheet([(hx - r * 0.6, 0.0, hz + r * 0.7), (hx - r * 0.3, 0.0, hz + r * high),
                    (hx + r * 0.2, 0.0, hz + r * (high - 0.25)), (hx + r * 0.6, 0.0, hz + r * high),
                    (hx + r * 0.85, 0.0, hz + r * 0.45)], c["comb"])
        head.cone((hx + r * 0.6, 0.0, hz - r * 0.6), (hx + r * 0.55, 0.0, hz - r * 1.7),
                  r * 0.3, c["comb"])

    # legs and toes
    thick = ln * 0.014
    for side in (1, -1):
        y = side * half_w * 0.45
        part["legs"].cone((-0.01 * ln, y, mid - half_h * 0.6), (0.02 * ln, y, 0.0), thick * 1.8,
                          c["leg"])
        for tx, ty in ((0.11, 0.035), (0.11, -0.035), (-0.06, 0.0)):
            part["legs"].sheet([(0.02 * ln, y - thick, 0.004), (0.02 * ln + tx * ln, y + ty * ln,
                                0.002), (0.02 * ln, y + thick, 0.004)], c["leg"])

    # spread wings: root leading edge, wrist, tip, trailing edge
    shoulder = (0.07 * ln, half_w * 0.7, mid + half_h * 0.45)
    half = s["span"] / 2
    chord = ln * (0.30 if key in ("white_tern", "egret", "kolea") else 0.38)
    for side, name in ((1, "wing_l"), (-1, "wing_r")):
        def at(dx, frac, side=side):
            return (shoulder[0] + dx, side * (shoulder[1] + frac * (half - shoulder[1])),
                    shoulder[2])

        inner = [at(chord * 0.35, 0.0), at(chord * 0.42, 0.45), at(-chord * 0.48, 0.45),
                 at(-chord * 0.62, 0.0)]
        outer = [at(chord * 0.42, 0.45), at(chord * 0.02, 0.9), at(-chord * 0.3, 1.0),
                 at(-chord * 0.48, 0.45)]
        part[name].sheet(inner, [c["back"], c.get("patch", c["back"]), c.get("patch", c["back"]),
                                 c["back"]])
        part[name].sheet(outer, [c.get("patch", c["tip"]), c["tip"], c["tip"],
                                 c.get("patch", c["tip"])])

    return {"cls": cls, "parts": list(part), "flap_hz": s["flap_hz"], "length": ln,
            "hip": _page(0.0, 0.0, mid), "head": _page(*neck),
            "wing_l": _page(*shoulder), "wing_r": _page(shoulder[0], -shoulder[1], shoulder[2])}


def cat_model(scene: Scene, key: str, pose: str) -> dict:
    """One cat, sitting or lying: body, head and a tail that flicks. All sizes assumed."""
    coat, chest = _lin(CATS[key]["coat"]), _lin(CATS[key]["chest"])
    name = f"{key}_{pose}"
    part = {p: _Part(scene, "cat", f"{name}-{p}") for p in ("body", "head", "tail")}
    body = part["body"]

    def fur(i, up):
        return chest if up < -0.45 else coat

    if pose == "sit":
        body.loft([(-0.11, 0, 0.055, 0.07, 0.055), (-0.07, 0, 0.11, 0.105, 0.10),
                   (0.00, 0, 0.16, 0.085, 0.10), (0.055, 0, 0.23, 0.065, 0.075),
                   (0.07, 0, 0.29, 0.045, 0.045)],
                  lambda i, up: chest if up < -0.2 and i > 1 else coat, n=8)
        for y in (0.04, -0.04):
            body.loft([(0.075, y, 0.0, 0.02, 0.008), (0.07, y, 0.06, 0.018, 0.018),
                       (0.055, y, 0.19, 0.028, 0.03)], fur, n=5)
            body.loft([(-0.10, y * 2.1, 0.04, 0.035, 0.04), (0.02, y * 2.1, 0.025, 0.02, 0.025),
                       (0.07, y * 2.1, 0.012, 0.018, 0.012)], fur, n=5)
        neck, hx, hz = (0.07, 0.0, 0.28), 0.09, 0.345
        tail = [(-0.15, 0.0, 0.035), (-0.19, 0.06, 0.022), (-0.15, 0.13, 0.02),
                (-0.05, 0.15, 0.02), (0.05, 0.14, 0.018)]
    else:
        body.loft([(-0.22, 0, 0.07, 0.05, 0.05), (-0.16, 0, 0.09, 0.11, 0.09),
                   (-0.02, 0, 0.085, 0.09, 0.085), (0.10, 0, 0.095, 0.08, 0.09),
                   (0.17, 0, 0.13, 0.05, 0.06)], fur, n=8)
        for y in (0.045, -0.045):
            body.loft([(0.11, y, 0.03, 0.025, 0.03), (0.27, y, 0.018, 0.022, 0.018)], fur, n=5)
        neck, hx, hz = (0.17, 0.0, 0.14), 0.21, 0.205
        tail = [(-0.22, 0.0, 0.06), (-0.29, 0.05, 0.022), (-0.27, 0.13, 0.02),
                (-0.18, 0.17, 0.02), (-0.07, 0.17, 0.018)]
    head = part["head"]
    head.loft([(hx - 0.055, 0, hz - 0.01, 0.035, 0.035), (hx - 0.02, 0, hz, 0.062, 0.055),
               (hx + 0.025, 0, hz - 0.003, 0.055, 0.047),
               (hx + 0.058, 0, hz - 0.018, 0.026, 0.022)],
              lambda i, up: chest if i >= 2 and up < -0.3 else coat, n=8)
    for y in (0.034, -0.034):
        head.cone((hx - 0.005, y, hz + 0.04), (hx - 0.012, y * 1.3, hz + 0.092), 0.022, coat)
        head.cone((hx + 0.045, y * 0.7, hz + 0.008), (hx + 0.062, y * 0.75, hz + 0.008), 0.008,
                  _lin("#8a9a3a"))
    part["tail"].loft([(x, y, z, 0.019, 0.019) for x, y, z in tail], lambda i, up: coat, n=5)
    return {"cls": "cat", "parts": list(part), "flap_hz": 0.0, "length": 0.46,
            "hip": [0.0, 0.0, 0.0], "head": _page(*neck), "tail": _page(*tail[0])}


def _page(x: float, y: float, z: float) -> list:
    """Model frame (z up, +y left) to the page's (y up, -z left)."""
    return [round(float(x), 4), round(float(z), 4), round(float(-y), 4)]


# ---- Rocketbox's chickens ------------------------------------------------------------

_ROCKETBOX = {"hen": ("Bird_Chicken_Brown_01", "chicken_brown_color.tga"),
              "rooster": ("Bird_Rooster_Brown_01", "rooster_brown_color.tga")}
CHICKEN_TRIS = 900
CHICKEN_TEX_PX = 256


def fetch_chickens(rocketbox: Path, out: Path) -> list:  # pragma: no cover - needs bpy
    """Rocketbox's hen and rooster, standing as they ship, cut into a body and a head that can
    peck, decimated, with a small colour texture. Cached; never committed."""
    import bpy
    from PIL import Image

    out.mkdir(parents=True, exist_ok=True)
    done = []
    for key, (folder, tga) in _ROCKETBOX.items():
        base = Path(rocketbox) / "Assets" / "Animals" / folder
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.fbx(filepath=str(base / "Export" / f"{folder}.fbx"))
        arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
        obj = next(o for o in bpy.data.objects if o.type == "MESH")
        obj.data.calc_loop_triangles()
        mod = obj.modifiers.new("lighter", "DECIMATE")
        mod.ratio = min(1.0, CHICKEN_TRIS / len(obj.data.loop_triangles))
        for m in list(obj.modifiers):
            if m.type == "ARMATURE":
                obj.modifiers.remove(m)
        mesh = obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh()
        mesh.calc_loop_triangles()
        world = obj.matrix_world
        # it faces -y as shipped; turn it to face +x
        verts = np.array([(-(world @ v.co).y, (world @ v.co).x, (world @ v.co).z)
                          for v in mesh.vertices])
        ground = verts[:, 2].min()
        verts[:, 2] -= ground
        names = [g.name for g in obj.vertex_groups]
        headness = np.array([sum(g.weight for g in v.groups
                                 if any(k in names[g.group] for k in ("Neck2", "Head", "Mouth")))
                             for v in mesh.vertices])
        neck = arm.matrix_world @ arm.data.bones[next(b.name for b in arm.data.bones
                                                      if b.name.endswith("Neck2"))].head_local
        uv = mesh.uv_layers.active.data
        pos, uvs, is_head = [], [], []
        for tri in mesh.loop_triangles:
            is_head.append(headness[list(tri.vertices)].mean())
            pos.append(verts[list(tri.vertices)])
            uvs.append([tuple(uv[i].uv) for i in tri.loops])
        np.savez_compressed(out / f"{key}.npz", pos=np.array(pos, np.float32),
                            uv=np.array(uvs, np.float32), head=np.array(is_head, np.float32),
                            neck=np.array((-neck.y, neck.x, neck.z - ground), np.float32))
        picture = Image.open(base / "Textures" / tga).convert("RGB")
        picture.resize((CHICKEN_TEX_PX, CHICKEN_TEX_PX), Image.LANCZOS).save(
            out / f"{key}.jpg", quality=88)
        (out / f"{key}.json").write_text(json.dumps({
            "source": f"Microsoft Rocketbox {folder}",
            "url": "https://github.com/microsoft/Microsoft-Rocketbox", "licence": "MIT",
            "triangles": len(pos)}, indent=2))
        done.append(key)
    return done


class _Skin:
    """A picture whose coordinates are the model's own, in the form `export_glb` takes."""

    def __init__(self, jpeg: bytes, uv: np.ndarray) -> None:
        self.jpeg, self._uv = jpeg, uv

    def uv(self, verts) -> np.ndarray:
        assert len(verts) == len(self._uv)
        return self._uv


def cached_chicken(scene: Scene, key: str, cache: Path) -> dict | None:
    """The converted Rocketbox bird as scene parts, or None when it was never fetched."""
    npz, jpg = cache / f"{key}.npz", cache / f"{key}.jpg"
    if not (npz.exists() and jpg.exists()):
        return None
    data = np.load(npz)
    jpeg = io.BytesIO(jpg.read_bytes()).getvalue()
    parts = []
    # the two overlap across the neck, so that a turned head opens no slit
    for name, mask in (("body", data["head"] < 0.85), ("head", data["head"] > 0.25)):
        if not mask.any():
            continue
        verts = data["pos"][mask].reshape(-1, 3)
        label = f"{key}-{name}"
        scene.photos[label] = _Skin(jpeg, data["uv"][mask].reshape(-1, 2))
        mat = scene.material(label, (1.0, 1.0, 1.0), photo=label)
        scene.mesh("agents/animals", "chicken", mat).add(
            verts, np.arange(len(verts)).reshape(-1, 3))
        parts.append(name)
    neck = data["neck"]
    mid = float(np.median(data["pos"][..., 2]))
    return {"cls": "chicken", "parts": parts, "flap_hz": SPECIES[key]["flap_hz"],
            "length": SPECIES[key]["length"], "hip": [0.0, round(mid, 4), 0.0],
            "head": _page(*neck)}


def models(cache: Path | None = None) -> tuple[Scene, dict]:
    """Every animal's parts as one scene, and the hinges the page needs to move them."""
    scene, meta = Scene(), {}
    for key in SPECIES:
        fetched = cached_chicken(scene, key, cache) if cache and key in _ROCKETBOX else None
        meta[key] = fetched or bird_model(scene, key)
    for key in CATS:
        for pose in ("sit", "lie"):
            meta[f"{key}_{pose}"] = cat_model(scene, key, pose)
    return scene, meta


def export_models(path: Path, cache: Path | None = None) -> dict:
    """Write the shapes as a GLB; returns `D.living.animal_models`."""
    from .world import export_glb

    scene, meta = models(cache)
    export_glb(scene, path, lite=True)
    return {"file": path.name, "species": meta}


def provenance() -> dict:
    """Species and their sources, for `world.json`."""
    out = {k: {"name": v["name"], "length_m": v["length"], "wingspan_m": v["span"],
               "assumed": v["assumed"], "sources": v["sources"]} for k, v in SPECIES.items()}
    out["cat"] = {"name": "feral cat", "assumed": ["length", "coat"], "sources": [CAT_SOURCE]}
    return out


# ---- where they are ----------------------------------------------------------------

def _scatter(area, rng, n: int, apart: float = 0.0) -> list:
    """Up to n points inside `area`, at least `apart` from each other."""
    import shapely

    if n <= 0 or area.is_empty:
        return []
    pieces = [g for g in getattr(area, "geoms", [area]) if g.area > 0.05]
    if not pieces:
        return []
    weight = np.array([g.area for g in pieces])
    out: list = []
    for i in rng.choice(len(pieces), size=n * 12, p=weight / weight.sum()):
        x0, y0, x1, y1 = pieces[i].bounds
        pts = rng.uniform((x0, y0), (x1, y1), size=(30, 2))
        hit = pts[shapely.contains_xy(pieces[i], pts[:, 0], pts[:, 1])]
        if len(hit) and all(math.dist(hit[0], p) >= apart for p in out):
            out.append((float(hit[0][0]), float(hit[0][1])))
            if len(out) == n:
                break
    return out


def for_page(animals: list, frame) -> list:
    """A plan as `D.living.animals`: page coordinates (x east, y up, z south) about `frame`."""
    def at(p) -> list:
        return [round(p[0] - frame.ox, 2), round(p[2] - frame.oz, 2), round(frame.oy - p[1], 2)]

    out = []
    for a in animals:
        one = dict(a)
        for key in ("at", "a", "b"):
            if key in one:
                one[key] = at(one[key])
        if "stops" in one:
            one["stops"] = [[*at(s), *s[3:]] for s in one["stops"]]
        out.append(one)
    return out


MONTH = 3        # the page's sun is at the equinox: March, when the plovers are still here


def plan(ground: dict, trees, seats, rng, *, ground_z, buildings=(), route=None,
         within=None, month: int | None = None) -> list:
    """Who is where, in site coordinates (`for_page` turns them for the page).

    `ground`: class -> polygons in site coordinates ("grass", "planter", "road"); `trees`: dicts
    with xyz, height_m and crown_radius_m (the scene's tree placements); `seats`: (x, y) of
    tables and benches; `route` a line the flocks keep near."""
    import shapely
    from shapely.geometry import LineString, Point

    month = month or date.today().month
    walls = shapely.union_all(list(buildings))
    hard = shapely.union_all([*ground.get("road", []), walls]).buffer(CLEAR_M)
    lawn = shapely.union_all(list(ground.get("grass", []))).difference(hard)
    beds = shapely.union_all(list(ground.get("planter", []))).difference(hard)
    if within is not None:
        lawn, beds = lawn.intersection(within), beds.intersection(within)
    if route is not None:
        near = route.buffer(NEAR_ROUTE_M)
        lawn, beds = lawn.intersection(near), beds.intersection(near)
    shapely.prepare(walls)
    shapely.prepare(hard)

    def at(x, y, z=None) -> list:
        z = float(ground_z(x, y)) if z is None else float(z)
        return [round(float(x), 2), round(float(y), 2), round(float(z), 2)]

    def clear(a, b) -> bool:
        return not walls.intersects(LineString([a, b]))

    out: list = []

    def add(**kw) -> None:
        out.append({"id": len(out), "seed": int(rng.integers(1, 2**31)), **kw})

    perches = []
    for t in trees:
        x, y, z = t["xyz"]
        h, r = float(t.get("height_m") or 0), float(t.get("crown_radius_m") or 0)
        if h >= 4 and r >= 2 and (route is None or route.distance(Point(x, y)) <= NEAR_ROUTE_M):
            perches.append((x, y, z, h, r))

    def perch(tree) -> tuple:
        """A point on the outside of one crown."""
        x, y, z, h, r = tree
        a, k = rng.uniform(0, 2 * math.pi), PERCH_AT + 0.2 * rng.uniform()
        return (x + r * k * math.cos(a), y + r * k * math.sin(a),
                z + h * (PERCH_AT - 0.1 + 0.2 * rng.uniform()))

    # small flocks: forage on one lawn, now and then fly to another or up into a tree
    inner = lawn.buffer(-1.6)
    n_flocks = min(MAX_FLOCKS, round(lawn.area / LAWN_PER_FLOCK_M2))
    centres = _scatter(inner, rng, n_flocks, apart=12.0)
    keys = [k for k, s in SPECIES.items() if s["share"] > 0]
    share = np.array([SPECIES[k]["share"] for k in keys])
    seat_free = [p for p in seats if not hard.contains(Point(p))
                 and (route is None or route.distance(Point(p)) <= NEAR_ROUTE_M)]
    pick = rng.permutation(len(seat_free))[:SEAT_FLOCKS]
    flocks = [(c, keys[int(rng.choice(len(keys), p=share / share.sum()))], inner)
              for c in centres]
    for i in pick:                                 # under and between the tables
        c = seat_free[int(i)]
        round_it = Point(c).buffer(3.0).difference(hard).difference(Point(c).buffer(0.9))
        flocks.append((c, ("myna", "zebra_dove")[int(rng.integers(2))], round_it))

    for number, (centre, key, area) in enumerate(flocks):
        stops = [("ground", centre)]
        others = [("ground", p) for p in centres if 8 < math.dist(p, centre) < 60]
        others += [("tree", t) for t in perches if 4 < math.dist(t[:2], centre) < 35]
        for i in rng.permutation(len(others)):
            kind, spot = others[int(i)]
            here = spot[:2]
            prev = stops[-1][1][:2]
            if clear(prev, here) and clear(here, centre):
                stops.append((kind, spot))
                if len(stops) == 3:
                    break
        lo, hi = FLOCK_SIZE[key]
        birds = []
        for _ in range(int(rng.integers(lo, hi + 1))):
            path = []
            for kind, spot in stops:
                if kind == "tree":
                    x, y, z = perch(spot)
                    path.append([*at(x, y, z), 0.0, 1])
                    continue
                around = Point(spot[:2]).buffer(2.5).intersection(
                    area if spot == centre else inner)
                got = _scatter(around, rng, 1)
                if not got:
                    break
                # the disk it wanders in stays on the same ground
                room = hard.distance(Point(got[0]))
                path.append([*at(*got[0]), round(float(min(1.4, room)), 2), 0])
            if len(path) == len(stops):
                birds.append(path)
        period = float(rng.uniform(35, 90))
        phase = float(rng.uniform(0, period))
        for path in birds:
            add(sp=key, act="forage", flock=number, period=round(period, 1),
                phase=round(phase, 1), stops=path)

    def singles(key, area, n, apart, radius) -> None:
        for p in _scatter(area.buffer(-min(radius, 1.0)), rng, n, apart):
            room = min(radius, hard.distance(Point(p)) if not hard.is_empty else radius)
            add(sp=key, act="forage", stops=[[*at(*p), round(float(room), 2), 0]])

    if month in WINTER_MONTHS:
        singles("kolea", lawn, min(MAX_KOLEA, round(lawn.area / KOLEA_PER_M2) or 1),
                KOLEA_APART_M, 4.0)
    by_beds = lawn.intersection(beds.buffer(6.0)) if not beds.is_empty else lawn
    if by_beds.area < 50:
        by_beds = lawn
    spots = _scatter(by_beds.buffer(-1.5), rng, 4, apart=30.0)      # chickens go about in groups
    for i in range(CHICKENS):
        if not spots:
            break
        home = Point(spots[i % len(spots)]).buffer(4.0).intersection(by_beds)
        singles("rooster" if i < len(spots) else "hen", home, 1, 0.0, 2.0)
    foot = walls.buffer(3.0).intersection(lawn.union(beds)) if not walls.is_empty else lawn
    if foot.area < 1:
        foot = lawn
    for i, p in enumerate(_scatter(foot, rng, CATS_N, apart=8.0)):
        coat = list(CATS)[i % len(CATS)]
        add(sp=f"{coat}_{('sit', 'lie')[int(rng.integers(2))]}", act="rest", at=at(*p),
            yaw=round(float(rng.uniform(0, 2 * math.pi)), 2))

    # overhead: terns round their nesting trees, egrets crossing
    tall = sorted(perches, key=lambda t: -t[3])[: max(TERNS * 3, 1)]
    for i in range(TERNS if tall else 0):
        x, y, z, h, _ = tall[(i // 2 * 5) % len(tall)]           # in pairs, as they fly
        add(sp="white_tern", act="circle", at=at(x, y, z + h + float(rng.uniform(2, 7))),
            r=round(float(rng.uniform(7, 16)), 1), speed=round(float(rng.uniform(5, 8)), 1),
            dir=1 if (i // 2) % 2 else -1)
    if not lawn.is_empty:
        x0, y0, x1, y1 = lawn.bounds
        for _ in range(EGRETS):
            a = rng.uniform(0, 2 * math.pi)
            cx, cy = rng.uniform(x0, x1), rng.uniform(y0, y1)
            half = max(x1 - x0, y1 - y0) / 2 + 60
            z = float(ground_z(cx, cy)) + rng.uniform(25, 45)
            add(sp="egret", act="cross",
                a=at(cx - half * math.cos(a), cy - half * math.sin(a), z),
                b=at(cx + half * math.cos(a), cy + half * math.sin(a), z),
                speed=FLY_M_PER_S, gap=round(float(rng.uniform(100, 500)), 1))
    return out


def main(argv=None) -> None:  # pragma: no cover - needs bpy and the checkout
    import argparse

    ap = argparse.ArgumentParser(description="Convert Rocketbox's hen and rooster")
    ap.add_argument("--rocketbox", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    a = ap.parse_args(argv)
    print("converted:", ", ".join(fetch_chickens(a.rocketbox, a.out)))


if __name__ == "__main__":  # pragma: no cover
    main()
