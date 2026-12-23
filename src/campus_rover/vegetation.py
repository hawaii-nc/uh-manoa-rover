"""Trees and plants that look like plants: species-shaped trunks and crowns of leaf cards.

The old trees were low-poly blobs. These are built from what the UH tree layer says (species,
height, crown radius, trunk width) and what UH's photos of the route show: tall coconut palms
along Holmes Hall, a huge flat-topped monkeypod over the Campus Center lawn, ti plants and
ferns at building bases.

Everything here is drawn by this module (leaf textures included, so there is nothing to
license). A tree is a trunk in the scene (so it still collides like before) plus a crown that
is a shared prototype placed as an instance: a few dozen prototypes cover thousands of trees.

Shapes are archetypes (`archetype_for`): species names map to a shape, anything unknown gets a
neutral spreading crown. Leaf colours and flower flecks are an artist's reading of the photos,
not measurements.
"""

from __future__ import annotations

import functools
import io
import math
import re

import numpy as np

from . import palms
from .assets import Asset, Primitive

# Drawn leaves have as much red to their green as the photographed ones do (0.6 of it for broad
# leaves, 0.75 to 0.85 for small ones, in linear light): with less they glow like neon.
GREENS = {
    "broad": [(46, 64, 30), (60, 80, 36), (76, 100, 44), (96, 122, 54), (112, 136, 60)],
    "pale": [(70, 104, 56), (88, 124, 66), (108, 140, 78), (126, 152, 90), (96, 120, 72)],
    "fine": [(78, 98, 42), (92, 114, 48), (106, 128, 56), (122, 142, 66), (84, 104, 46)],
}

# species keyword -> archetype, first match wins
SPECIES = [
    (("niu", "coconut"), "coconut"),
    (("loulu", "fan palm", "nihoa", "washingtonia", "bismarck"), "fan_palm"),
    (("palm",), "feather_palm"),
    (("monkeypod", "rain tree", "albizia", "samanea"), "umbrella"),
    (("banyan", "bo tree", "kukui", "candlenut", "mango", "false olive", "breadfruit", "ficus",
      "kou", "mahogany"), "dome"),
    (("plumeria", "frangipani", "pua kenikeni"), "plumeria"),
    (("pūhala", "puhala", "screwpine", "pandan", "hala"), "screwpine"),
    (("paperbark", "melaleuca", "eucalyptus", "ironwood", "norfolk"), "narrow"),
]
# A plant that is not a tree: which of the four ground-cover shapes stands in for it.
# `PLHABIT` on UH's plant layer says Shrub, GroundCover, Fern or Other, and the species
# name is read first because the biggest single group, 235 of the 416 marked Other, is
# ti -- a shape this module already draws. First match wins, as in SPECIES above.
PLANT_SPECIES = [
    (("fern", "palapalai", "kupukupu", "lauaʻe", "laua'e", "ʻamaʻu", "amau",
      "laukahi", "ladder brake"), "fern"),
    (("ti", "kī", "ki", "lāʻī", "la'i", "cordyline"), "ti"),
    (("grass", "lily turf", "mondo", "ʻukiʻuki", "ukiuki", "sedge", "puʻukaʻa",
      "puukaa", "makaloa", "liriope"), "grass"),
]
PLANT_HABITS = {"fern": "fern", "groundcover": "grass", "shrub": "bush", "other": "bush"}
# How far a ground-cover prototype may be stretched to match a measured canopy. UH
# records a few readings over 10 m: those are hedge rows and beds entered as one point,
# and stretching one bush mesh that far would be inventing a shape the survey does not
# describe. Such a plant is drawn at the top of this band and counted as clamped.
PLANT_SCALE_BAND = (0.35, 3.0)


def plant_kind(species: str | None, family: str | None = "", habit: str | None = "") -> str:
    """Which ground-cover shape stands in for a plant UH did not record as a tree."""
    name = (species or "").lower()
    for words, kind in PLANT_SPECIES:
        # Whole words only. These names are short -- "ti", "ki", "lai" -- and plain
        # substring matching reads "Palapalai", a fern, as a ti plant.
        if any(re.search(rf"(?<!\w){re.escape(w)}(?!\w)", name) for w in words):
            return kind
    if (family or "").strip().lower() == "poaceae" and re.search(
            r"bamb|phyllostachys|schizostachyum|gigantochloa|dendrocalamus|ʻohe", name):
        return "bamboo"
    if "polypodiaceae" in (family or "").lower() or "fern" in (family or "").lower():
        return "fern"
    return PLANT_HABITS.get((habit or "").strip().lower().replace(" ", ""), "bush")


# Prototype crown radii to snap to, so one mesh serves many trees. The spread of each
# list is UH's own measurement: `CANOPY_DIAMETER_M` on the arboretum layer, halved, over
# the 3414 trees that carry it, grouped by the archetype `archetype_for` picks. The old
# lists stopped at 8.5 m for a dome and 2.6 m for a narrow tree, where UH measures 21.0 m
# and 11.2 m, so the biggest monkeypods and paperbarks were pinned at the clamp.
CROWN_CLASSES = {"umbrella": (5.0, 8.0, 11.5, 16.0), "dome": (2.0, 4.0, 7.0, 11.0, 17.0),
                 "spreading": (1.0, 2.0, 3.5, 6.5, 11.0), "plumeria": (1.2, 2.0, 3.0, 5.0),
                 "narrow": (1.8, 3.0, 5.0, 8.0), "screwpine": (1.0, 1.6, 2.5, 4.5)}
# The radius each archetype's leaf-card count is quoted for. Kept as its own table so the
# class lists above can follow the survey without changing how dense a crown looks.
CROWN_REF = {"umbrella": 10.0, "dome": 5.5, "spreading": 4.5, "plumeria": 2.8,
             "narrow": 2.6, "screwpine": 2.4}
# The archetypes `palms.py` draws, each split there into the kinds of palm UH grows.
PALMS = ("coconut", "feather_palm", "fan_palm")


BARK = {"default": (0.36, 0.29, 0.22), "umbrella": (0.28, 0.22, 0.17), "narrow": (0.78, 0.73, 0.63),
        "plumeria": (0.5, 0.46, 0.4), "screwpine": (0.45, 0.38, 0.3)}


def archetype_for(species: str | None, family: str | None = "", habit: str | None = "") -> str:
    name = (species or "").lower()
    for words, arch in SPECIES:
        if any(w in name for w in words):
            return arch
    if "arecaceae" in (family or "").lower():
        return "feather_palm"
    if "pandanaceae" in (family or "").lower():
        return "screwpine"
    if "moraceae" in (family or "").lower():
        return "dome"
    return "spreading"


# ---- leaf textures -----------------------------------------------------------------------


def _ellipse(cx, cy, length, width, angle, n=14):
    t = np.linspace(0, 2 * math.pi, n, endpoint=False)
    # a leaf is pointed at both ends: squeeze the width toward the tips
    x = np.cos(t) * length / 2
    y = np.sin(t) * width / 2 * (0.55 + 0.45 * np.abs(np.sin(t)))
    c, s = math.cos(angle), math.sin(angle)
    return [(cx + x[i] * c - y[i] * s, cy + x[i] * s + y[i] * c) for i in range(n)]


def _png(img) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue()


_PHOTO_DIR: list = []            # set by use_photo_leaves(); a list so the cache key stays simple


def use_photo_leaves(folder=None) -> int:
    """Use the photographed CC0 leaf cards in `folder` (written by `fetch-assets`) instead of
    the drawn ones. Returns how many kinds were found; 0 leaves everything drawn."""
    texture.cache_clear()
    _PHOTO_DIR.clear()
    if folder is None or not folder.is_dir():
        return 0
    found = sorted(p.stem[5:] for p in folder.glob("leaf_*.png"))
    if found:
        _PHOTO_DIR.append(folder)
    return len(found)


def photo_leaf_sources(folder=None) -> dict:
    """kind -> {source, licence} for every photographed leaf card in use."""
    import json as _json

    folder = folder or (_PHOTO_DIR[0] if _PHOTO_DIR else None)
    if folder is None:
        return {}
    out = {}
    for meta in sorted(folder.glob("leaf_*.json")):
        d = _json.loads(meta.read_text())
        out[d["kind"]] = {"source": d["source"], "licence": d["licence"]}
    return out


@functools.cache
def texture(kind: str, size: int = 384) -> bytes:
    """An RGBA leaf texture. Cut-outs are hard-edged (alpha-tested), so the edges stay clean at
    any distance. When a sheet of photographed CC0 leaves was fetched for this kind
    (`use_photo_leaves`) the card is made of those (`leafcards.py`), otherwise it is drawn."""
    from PIL import Image, ImageDraw

    if _PHOTO_DIR:
        shot = _PHOTO_DIR[0] / f"leaf_{kind}.png"
        if shot.exists():
            from .leafcards import card

            png = shot.read_bytes()
            try:
                made = card(kind, png)
            except OSError:                          # not a picture this can read
                return png
            if made:
                return made

    rng = np.random.default_rng(sum(map(ord, kind)))
    s = size * 2                                    # draw big, shrink for smooth edges
    w, h = (s // 2, s) if kind.startswith(("fern", "strap", "ti")) else (s, s)
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    def shade(pal, k=None):
        c = pal[rng.integers(len(pal))] if k is None else pal[k]
        j = rng.integers(-8, 9)
        return (max(c[0] + j, 0), max(c[1] + j, 0), max(c[2] + j, 0), 255)

    if kind in ("broad", "pale"):
        pal = GREENS[kind]
        for _ in range(70):
            r = math.sqrt(rng.random()) * s * 0.42
            a = rng.random() * 2 * math.pi
            cx, cy = s / 2 + math.cos(a) * r, s / 2 + math.sin(a) * r
            ln, wd = s * rng.uniform(0.17, 0.26), s * rng.uniform(0.07, 0.11)
            ang = rng.random() * math.pi
            d.polygon(_ellipse(cx, cy, ln, wd, ang), fill=shade(pal))
            dx, dy = math.cos(ang) * ln * 0.45, math.sin(ang) * ln * 0.45
            d.line([(cx - dx, cy - dy), (cx + dx, cy + dy)], fill=(30, 60, 30, 255), width=3)
    elif kind in ("fine", "fine_flower"):
        pal = GREENS["fine"]
        for _ in range(26):                          # feathery twigs radiating from the middle
            a = rng.random() * 2 * math.pi
            length = s * rng.uniform(0.25, 0.46)
            for k in range(14):
                f = (k + 1) / 14
                px, py = s / 2 + math.cos(a) * length * f, s / 2 + math.sin(a) * length * f
                for side in (-1, 1):
                    ang = a + side * 1.05
                    d.polygon(_ellipse(px + math.cos(ang) * 6, py + math.sin(ang) * 6,
                                       s * 0.075, s * 0.026, ang, 8), fill=shade(pal))
        if kind == "fine_flower":                     # pale pink flecks (monkeypod, shower trees)
            for _ in range(70):
                r = math.sqrt(rng.random()) * s * 0.4
                a = rng.random() * 2 * math.pi
                cx, cy = s / 2 + math.cos(a) * r, s / 2 + math.sin(a) * r
                d.ellipse([cx - 9, cy - 9, cx + 9, cy + 9],
                          fill=(236, 170 + int(rng.integers(40)), 178, 255))
    elif kind == "bamboo":                           # a spray of narrow, hanging leaves
        for _ in range(46):
            a = rng.uniform(-1.0, 1.0) + math.pi / 2
            cx, cy = s * rng.uniform(0.2, 0.8), s * rng.uniform(0.15, 0.85)
            d.polygon(_ellipse(cx, cy, s * rng.uniform(0.18, 0.28), s * 0.028, a, 8),
                      fill=shade(GREENS["fine"]))
        for _ in range(4):
            x0, x1 = s * rng.uniform(0.2, 0.8), s * rng.uniform(0.2, 0.8)
            d.line([(x0, s * 0.05), (x1, s * 0.95)], fill=(96, 118, 52, 255), width=4)
    elif kind == "fan":
        cx, cy = w / 2, h / 2
        for k in range(18):
            a = 2 * math.pi * k / 18
            tip = (cx + math.cos(a) * w * 0.46, cy + math.sin(a) * h * 0.46)
            lo = (cx + math.cos(a - 0.17) * w * 0.40, cy + math.sin(a - 0.17) * h * 0.40)
            hi = (cx + math.cos(a + 0.17) * w * 0.40, cy + math.sin(a + 0.17) * h * 0.40)
            d.polygon([(cx, cy), lo, tip, hi], fill=shade(GREENS["fine"]))
    elif kind in ("ti", "strap"):
        mid = w / 2
        red = kind == "ti"
        pts = [(mid, h * 0.99)]
        n = 20
        half = [(w * 0.34 * math.sin(math.pi * (i / n) ** 0.8) + 2, h * (0.99 - 0.97 * i / n))
                for i in range(1, n + 1)]
        left = [(mid - dx, y) for dx, y in half]
        right = [(mid + dx, y) for dx, y in half]
        base = (84, 104, 46, 255) if not red else (64, 104, 40, 255)
        d.polygon(pts + left + right[::-1], fill=base)
        if red:                                      # ti leaves blush red-purple toward the edge
            k = n // 2 + 6
            d.polygon(pts + left[:k] + [(mid - w * 0.12, h * 0.30)] + right[:k][::-1],
                      fill=(132, 70, 52, 255))
            core = [(mid - w * 0.17, h * 0.75), (mid, h * 0.08), (mid + w * 0.17, h * 0.75)]
            d.polygon(pts + core, fill=(70, 112, 46, 255))
        d.line([(mid, h * 0.99), (mid, h * 0.02)], fill=(110, 140, 70, 255), width=5)
    elif kind == "fern":
        mid = w / 2
        d.line([(mid, h), (mid, 6)], fill=(60, 96, 44, 255), width=6)
        for k in range(30):
            f = k / 30
            y = h * (0.97 - 0.9 * f)
            length = w * 0.46 * (1 - 0.7 * f ** 1.3)
            for side in (-1, 1):
                d.polygon(_ellipse(mid + side * length / 2, y - length * 0.18, length, 11,
                                   -side * 0.35, 8), fill=shade(GREENS["fine"]))
    out = img.resize((w // 2, h // 2), Image.LANCZOS)
    a = np.asarray(out)[..., 3]
    out.putalpha(Image.fromarray(np.where(a > 70, 255, 0).astype(np.uint8)))   # hard cut-out
    return _png(out)


# ---- geometry helpers ----------------------------------------------------------------------


class _Builder:
    def __init__(self) -> None:
        self.v: list = []
        self.f: list = []
        self.uv: list = []

    def card(self, c, u, v, uvs=((0, 0), (1, 0), (1, 1), (0, 1))) -> None:
        """A quad centred at c spanned by half-vectors u and v."""
        i = len(self.v)
        for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            self.v.append(tuple(np.asarray(c) + sx * np.asarray(u) + sy * np.asarray(v)))
        self.uv += list(uvs)
        self.f += [(i, i + 1, i + 2), (i, i + 2, i + 3)]

    def bough(self, c, u, v, sag: float) -> None:
        """A card bent along its middle, its two sides hanging by `sag` of its half-width: a flat
        one gives itself away as a line whenever it is seen edge on."""
        i, c, u, v = len(self.v), *(np.asarray(q, float) for q in (c, u, v))
        down = -np.cross(u, v)
        down *= sag * np.linalg.norm(u) / max(np.linalg.norm(down), 1e-9)
        for sy in (-1, 1):
            self.v += [tuple(c + sx * u + sy * v + (down if sx else 0.0)) for sx in (-1, 0, 1)]
            self.uv += [(0.5 + 0.5 * sx, 0.5 + 0.5 * sy) for sx in (-1, 0, 1)]
        self.f += [(i, i + 1, i + 4), (i, i + 4, i + 3), (i + 1, i + 2, i + 5),
                   (i + 1, i + 5, i + 4)]

    def strip(self, pts, widths, side) -> None:
        """A ribbon along a polyline; texture runs from the first point (v = 0) to the last."""
        i0 = len(self.v)
        for k, (p, w) in enumerate(zip(pts, widths, strict=True)):
            self.v.append(tuple(np.asarray(p) - side * w / 2))
            self.v.append(tuple(np.asarray(p) + side * w / 2))
            t = k / (len(pts) - 1)
            self.uv += [(0, t), (1, t)]
            if k:
                a = i0 + 2 * (k - 1)
                self.f += [(a, a + 1, a + 3), (a, a + 3, a + 2)]

    def primitive(self, png: bytes) -> Primitive:
        return Primitive(np.asarray(self.v, float), np.asarray(self.f, np.int64),
                         np.asarray(self.uv, float), (1.0, 1.0, 1.0), png, alpha=True)


def _unit(a):
    a = np.asarray(a, float)
    n = np.linalg.norm(a)
    return a / n if n > 1e-9 else a


def _frame(normal, roll):
    """Two perpendicular unit vectors spanning the plane with this normal."""
    n = _unit(normal)
    ref = np.array([0.0, 0.0, 1.0]) if abs(n[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
    a = _unit(np.cross(ref, n))
    b = np.cross(n, a)
    c, s = math.cos(roll), math.sin(roll)
    return a * c + b * s, -a * s + b * c


def _crown_cards(b: _Builder, rng, radius, thickness, count, size, flat=0.0, hollow=0.55,
                 lift=0.0) -> None:
    """Leaf cards over the shell of an oblate spheroid (the crown)."""
    for _ in range(count):
        while True:
            p = rng.normal(size=3)
            p /= max(np.linalg.norm(p), 1e-9)
            if p[2] > -0.35:                         # crowns are domes: little under the middle
                break
        shell = hollow + (1 - hollow) * rng.random() ** 0.5
        c = np.array([p[0] * radius, p[1] * radius, p[2] * thickness / 2]) * shell
        c[2] += thickness / 2 + lift
        out = _unit([p[0], p[1], p[2] * (1.2 - flat)])
        normal = _unit(out * 0.55 + np.array([0, 0, 0.9]) + rng.normal(scale=0.25, size=3))
        u, v = _frame(normal, rng.random() * 2 * math.pi)
        if u @ np.cross(v, normal) < 0:              # the bend hangs down, not up
            u = -u
        sz = size * rng.uniform(0.85, 1.15)
        b.bough(c, u * sz, v * sz, rng.uniform(0.15, 0.5))


def _rounded(verts, thickness: float) -> np.ndarray:
    """Normals that point out of the crown's middle. A crown is lit as a mass: its sunny side is
    bright and its far side dark. Each card's own normal, pointing anywhere, made it a salt and
    pepper of light and dark plates instead."""
    out = np.asarray(verts, float) - np.array([0.0, 0.0, 0.3 * thickness])
    out[:, 2] = out[:, 2] * 1.3 + 0.15 * thickness
    return out / np.maximum(np.linalg.norm(out, axis=1), 1e-9)[:, None]


BOUGH_SHARE = 0.34          # half a leaf card's side, at most this much of its crown's radius


# ---- prototypes ---------------------------------------------------------------------------


def crown(archetype: str, radius: float, lod: int, seed: int, cls: str = "canopy") -> Asset:
    """A crown prototype with its base on z = 0 and the trunk top at the origin.

    `cls` is "canopy" for a crown the rover drives under and "tree" for one low enough to
    hit: the two are the same geometry labelled differently, which is the whole point.
    """
    rng = np.random.default_rng(seed * 7919 + int(radius * 10))
    b = _Builder()
    counts = {"umbrella": 520, "dome": 380, "spreading": 340, "plumeria": 120, "narrow": 200,
              "screwpine": 0}[archetype]
    counts = int(counts * (radius / CROWN_REF[archetype]) ** 1.2)
    counts = max(18, counts // (1 if lod == 0 else 3))
    size = {"umbrella": 1.1, "dome": 1.35, "spreading": 1.2, "plumeria": 0.9,
            "narrow": 0.8, "screwpine": 1.0}[archetype] * (1.0 if lod == 0 else 1.7)
    # A small tree has small boughs: a 2.4 m card on a 2 m crown was most of the crown.
    held = min(size, BOUGH_SHARE * radius)
    counts, size = min(int(counts * (size / held) ** 1.6), 5 * counts), held
    thickness = {"umbrella": radius * 0.55, "dome": radius * 1.3, "spreading": radius * 1.0,
                 "plumeria": radius * 0.9, "narrow": radius * 3.2, "screwpine": 0.5}[archetype]
    if archetype == "screwpine":
        n = 12 if lod == 0 else 7
        for i in range(n):
            a = 2 * math.pi * i / n + rng.uniform(-0.2, 0.2)
            d_ = np.array([math.cos(a), math.sin(a), 0.0])
            side = np.array([-math.sin(a), math.cos(a), 0.0])
            pts = [d_ * radius * 1.4 * t + np.array([0, 0, radius * (0.9 * t - 0.8 * t * t)])
                   for t in np.linspace(0, 1, 5)]
            b.strip(pts, [0.35 * radius * (1 - 0.8 * t) for t in np.linspace(0, 1, 5)], side)
        tex, height = "strap", radius
    else:
        _crown_cards(b, rng, radius, thickness, counts, size,
                     flat=0.5 if archetype == "umbrella" else 0.0)
        tex = {"umbrella": "fine_flower", "dome": "pale" if seed % 2 else "broad",
               "spreading": "fine_flower" if seed % 2 else "fine", "plumeria": "broad",
               "narrow": "fine"}[archetype]
        height = thickness
    leaves = b.primitive(texture(tex))
    if archetype != "screwpine":
        leaves.normals = _rounded(leaves.verts, thickness)
    asset = Asset(f"crown_{archetype}_{int(radius)}_{lod}_{seed}_{cls}", cls, [leaves],
                  {"archetype": archetype, "height": float(height), "radius": float(radius)})
    return asset


def shrub(kind: str, lod: int, seed: int) -> Asset:
    """Ground cover: ti plant, fern, grass tuft, low bush. Base on z = 0, about a metre across."""
    rng = np.random.default_rng(seed * 104729 + sum(map(ord, kind)))
    b = _Builder()
    n = {"ti": 14, "fern": 11, "grass": 16, "bush": 0}[kind] // (1 if lod == 0 else 2)
    tall = {"ti": 1.0, "fern": 0.7, "grass": 0.45, "bush": 0.9}[kind]
    for i in range(n):
        a = 2 * math.pi * i / max(n, 1) + rng.uniform(-0.25, 0.25)
        d_ = np.array([math.cos(a), math.sin(a), 0.0])
        side = np.array([-math.sin(a), math.cos(a), 0.0])
        out = rng.uniform(0.2, 0.6)
        lift = tall * rng.uniform(0.7, 1.0) * 1.6
        pts = [d_ * out * t + np.array([0, 0, lift * (1 - 0.55 * t * t) * t])
               for t in np.linspace(0, 1, 4)]
        wd = {"ti": 0.22, "fern": 0.34, "grass": 0.07, "bush": 0.0}[kind]
        b.strip(pts, [wd * (1 - 0.5 * t) for t in np.linspace(0, 1, 4)], side)
    if kind == "bush":
        _crown_cards(b, rng, 0.55, 0.9, 24 // (1 if lod == 0 else 2), 0.42, hollow=0.3)
        b.v = [(x, y, max(z, 0.0)) for x, y, z in b.v]
    tex = {"ti": "ti", "fern": "fern", "grass": "strap",
           "bush": ("pale", "fine", "pale")[seed % 3]}[kind]
    leaves = b.primitive(texture(tex, 256))
    if kind == "bush":
        leaves.normals = _rounded(leaves.verts, 0.9)
    return Asset(f"shrub_{kind}_{lod}_{seed}", "tree", [leaves], {"archetype": kind})


def bamboo_clump(lod: int, seed: int) -> Asset:
    """A clump of tall canes that lean out as they rise, leafy from a third of the way up, one
    metre high: Weaver's bamboo as it stands in Sakamaki Hall's courts (UH News, December
    2016). `place_ground_cover` scales it to the height the lidar measured."""
    rng = np.random.default_rng(seed * 7919 + 41)
    leaf, wood_v, wood_f, at = _Builder(), [], [], 0
    for _ in range(26 if lod == 0 else 13):
        a, base = rng.uniform(0, 2 * math.pi), rng.uniform(0.01, 0.075)
        out = np.array([math.cos(a), math.sin(a), 0.0])
        lean, tall = rng.uniform(0.04, 0.26), rng.uniform(0.72, 1.0)
        pts = [out * (base + lean * t ** 2.4) + np.array([0, 0, tall * (t - 0.10 * t ** 4)])
               for t in np.linspace(0, 1, 5 if lod == 0 else 4)]
        v, f = trunk_tube(pts, np.linspace(0.0045, 0.0015, len(pts)), 5 if lod == 0 else 3)
        wood_v.append(v)
        wood_f.append(np.asarray(f) + at)
        at += len(v)
        for t in rng.uniform(0.32, 1.0, 9 if lod == 0 else 6):
            k = min(int(t * (len(pts) - 1)), len(pts) - 2)
            u = t * (len(pts) - 1) - k
            p = pts[k] * (1 - u) + pts[k + 1] * u + rng.normal(scale=0.02, size=3)
            n = _unit(rng.normal(size=3) * [1, 1, 0.6] + [0, 0, 0.5])
            x, y = _frame(n, rng.uniform(0, 6.283))
            size = rng.uniform(0.05, 0.085)
            leaf.card(p, x * size, y * size)
    wood = Primitive(np.vstack(wood_v), np.vstack(wood_f), None, (0.16, 0.20, 0.09))
    return Asset(f"bamboo_{lod}_{seed}", "tree", [wood, leaf.primitive(texture("bamboo", 256))],
                 {"archetype": "bamboo"})


def trunk_tube(points, radii, segments: int = 8):
    """Vertices and faces of a tube along a polyline (bottom open, top capped by taper)."""
    pts = [np.asarray(p, float) for p in points]
    verts, faces = [], []
    for k, (p, r) in enumerate(zip(pts, radii, strict=True)):
        a = pts[min(k + 1, len(pts) - 1)] - pts[max(k - 1, 0)]
        u, v = _frame(a, 0.0)
        for j in range(segments):
            t = 2 * math.pi * j / segments
            verts.append(tuple(p + (u * math.cos(t) + v * math.sin(t)) * r))
        if k:
            base = (k - 1) * segments
            for j in range(segments):
                j2 = (j + 1) % segments
                faces += [(base + j, base + j2, base + segments + j2),
                          (base + j, base + segments + j2, base + segments + j)]
    return np.asarray(verts, float), np.asarray(faces, np.int64)


def trunk_shape(archetype: str, height: float, radius: float, trunk_r: float, rng):
    """Trunk and limbs as [(points, radii)]: where the crown starts and what holds it up."""
    tubes = []
    if archetype == "screwpine":
        top = max(height * 0.5, 1.0)
        pts = [np.array([0, 0, top * k / 3]) for k in range(4)]
        tubes.append((pts, [trunk_r * (1.4 - 0.4 * k / 3) for k in range(4)]))
        return tubes, pts[-1]
    split = {"umbrella": 0.42, "dome": 0.4, "spreading": 0.45, "plumeria": 0.3,
             "narrow": 0.5}[archetype]
    top = height * split
    pts = [np.array([0, 0, top * k / 3]) for k in range(4)]
    tubes.append((pts, [trunk_r * (1.2 - 0.3 * k / 3) for k in range(4)]))
    n_limbs = {"umbrella": 5, "dome": 4, "spreading": 3, "plumeria": 4, "narrow": 2}[archetype]
    reach = radius * {"umbrella": 0.6, "dome": 0.5, "spreading": 0.5, "plumeria": 0.55,
                      "narrow": 0.2}[archetype]
    for i in range(n_limbs):
        a = 2 * math.pi * i / n_limbs + rng.uniform(-0.4, 0.4)
        end = np.array([math.cos(a) * reach, math.sin(a) * reach,
                        top + (height - top) * rng.uniform(0.35, 0.7)])
        mid = (np.array([0, 0, top]) + end) / 2 + np.array([0, 0, 0.1 * radius])
        tubes.append(([np.array([0, 0, top]), mid, end],
                      [trunk_r * 0.62, trunk_r * 0.45, trunk_r * 0.18]))
    return tubes, np.array([0, 0, top])


def scaled_model(scene, asset, group: str, x, y, z, yaw: float, height: float,
                 radius: float | None = None) -> None:
    """Place a scanned model stretched to the size the survey recorded for this plant:
    its own height, and its own crown width when the survey gives one."""
    size = asset.size
    sv = float(height) / max(float(size[2]), 1e-3)
    if radius:
        sh = (2.0 * float(radius)) / max(float(max(size[0], size[1])), 1e-3)
        sh = min(max(sh, sv * 0.45), sv * 2.2)        # keep it a plant, not a pancake
    else:
        sh = sv
    scene.place(asset, group, x, y, z, yaw, scale=(sh, sh, sv))


# How high a crown has to start before the rover drives under it rather than into it. The
# rover's tallest point is the camera mast at 0.7 m; 0.4 m of margin covers the pitch of the
# ground and a frond hanging below the crown's own base.
CANOPY_CLEARANCE_M = 1.1


def place_tree(scene, cache: dict, x, y, z, height, radius, trunk_d, species, family, habit,
               seed: int, lod: int, library: dict | None = None,
               report: dict | None = None, clearance_m: float = CANOPY_CLEARANCE_M) -> str:
    """A tree of the right shape: trunk and limbs in the scene, the crown a shared prototype.
    With `library`, a scanned CC0 model is used for the archetypes that have an honest
    stand-in (see assets.PLANT_ASSETS / TREE_ASSETS); the rest keep the procedural shape.
    Returns the archetype used."""
    arch = archetype_for(species, family, habit)
    if library:
        from .assets import stand_ins, variants

        # A scan simplified past its texture is a smooth pale blob at the range the rover's
        # camera works at; the species-shaped procedural tree with photographed leaf cards
        # is the honest stand-in there.
        got = [a for a in variants(library, stand_ins().get(arch, "")) if a.textured]
        if got:
            rng = np.random.default_rng(seed)
            asset = got[int(rng.integers(len(got)))]     # one specimen, not the whole tray
            scaled_model(scene, asset, "trees", x, y, z, rng.uniform(0, 6.283),
                         max(float(height), 2.0), radius)
            # A scan is one mesh: its trunk and its leaves cannot be told apart, so it stays
            # `tree` and the whole thing is blocked. Counted, so world.json says how many.
            if report is not None:
                report["scan_not_split"] = report.get("scan_not_split", 0) + 1
            return arch
    if arch in PALMS:
        kind = "coconut" if arch == "coconut" else palms.palm_kind(species)
        if arch == "fan_palm" and kind == "feather":
            kind = "fan"
        got_cls = palms.place(scene, cache, kind, x, y, z, max(height, 1.2), radius, trunk_d,
                              seed, lod, clearance_m)
        if report is not None:
            key_r = "crown_overhead" if got_cls == "canopy" else "crown_within_reach"
            report[key_r] = report.get(key_r, 0) + 1
        return arch
    rng = np.random.default_rng(seed)
    trunk_r = min(max(trunk_d / 2, 0.08), 1.1)
    height = max(height, 2.0)
    tubes, top = trunk_shape(arch, height, radius, trunk_r, rng)
    tint = BARK.get(arch, BARK["default"])
    bark = scene.material(f"bark_{arch}", tint, texture="bark")
    mesh = scene.mesh("trees", "tree", bark)
    for k, (pts, radii) in enumerate(tubes):
        if lod and k:
            continue                                # far trees: the trunk alone, no limbs
        if lod:
            pts, radii = [pts[0], pts[-1]], [radii[0], radii[-1]]
        v, f = trunk_tube([p + np.array([x, y, z]) for p in pts], radii, 10 if not lod else 5)
        mesh.add([tuple(r) for r in v], [list(r) for r in f])
    # The crown sits on the trunk top, so where that is says whether the rover goes under it.
    crown_cls = "canopy" if float(top[2]) >= clearance_m else "tree"
    if report is not None:
        key_r = "crown_overhead" if crown_cls == "canopy" else "crown_within_reach"
        report[key_r] = report.get(key_r, 0) + 1
    classes = CROWN_CLASSES[arch]
    cls = min(classes, key=lambda c: abs(c - radius))
    key = (arch, cls, lod, seed % 2, crown_cls)
    if key not in cache:
        cache[key] = crown(arch, cls, lod, seed % 2, crown_cls)
    asset = cache[key]
    sh = min(max(radius / cls, 0.6), 1.5)
    sv = min(max((height - top[2]) / max(asset.meta["height"], 0.5), 0.55), 1.7)
    scene.place(asset, "trees", x, y, z + top[2], rng.uniform(0, 6.283), scale=(sh, sh, sv))
    return arch


# Typical heights of the planted ground cover at UH, from the route photos (docs/ROUTE_PHOTOS.md).
GROUND_COVER_HEIGHT_M = {"ti": 1.5, "fern": 0.7, "grass": 0.4, "bush": 0.9}


# How far a scan may be scaled to reach the height this kind of ground cover should be.
# Outside it the scan is the wrong plant for the job and the species-shaped procedural one
# is used instead: stretching a 0.4 m potted calathea to a 1.5 m ti plant widens it to match,
# and a bed of them then swallows a camera 0.7 m off the ground.
SCAN_SCALE_BAND = (0.6, 1.4)


def kind_for(height: float, mix: dict[str, float], rng) -> str:
    """One of the kinds in `mix`, each as likely as the mix says and as it is to grow to
    `height`: a fern is not head high and a ti plant is not a ground cover."""
    kinds = list(mix)
    fits = np.array([mix[k] * math.exp(-(math.log(height / GROUND_COVER_HEIGHT_M[k]) / 0.45) ** 2)
                     for k in kinds])
    return str(rng.choice(kinds, p=fits / fits.sum()))


def place_ground_cover(scene, cache: dict, kind: str, x, y, z, seed: int, lod: int,
                       library: dict | None = None, radius: float | None = None,
                       height_m: float | None = None) -> str:
    """Place one ground-cover plant. With `radius` -- a canopy the survey measured -- the
    prototype is scaled to that width instead of jittered, and with `height_m`, which the
    lidar measured, to that height; returns "measured", "clamped" or "jittered" so the build
    can say which it did."""
    if library and kind != "bamboo":
        from .assets import stand_ins, variants

        rng = np.random.default_rng(seed)
        height = height_m or GROUND_COVER_HEIGHT_M.get(kind, 0.8) * rng.uniform(0.75, 1.3)
        got = [a for a in variants(library, stand_ins().get(kind, "")) if a.textured]
        if got:
            asset = got[int(rng.integers(len(got)))]
            want = height / max(float(asset.size[2]), 1e-3)
            if SCAN_SCALE_BAND[0] <= want <= SCAN_SCALE_BAND[1]:
                # The scan carries the measured width too, when the survey gives one;
                # `scaled_model` keeps it in proportion so it stays a plant.
                scaled_model(scene, asset, "plants", x, y, z, rng.uniform(0, 6.283),
                             height, radius)
                return "scan_measured" if radius or height_m else "scan"
    if kind == "bamboo":
        key = (kind, lod, seed % 3)
        if key not in cache:
            cache[key] = bamboo_clump(lod, seed % 3)
        rng = np.random.default_rng(seed)
        tall = float(height_m or 6.0)
        scene.place(cache[key], "plants", x, y, z, rng.uniform(0, 6.283),
                    scale=(tall, tall, tall))
        return "measured" if height_m else "jittered"
    key = (kind, lod, seed % 3)
    if key not in cache:
        cache[key] = shrub(kind, lod, seed % 3)
    rng = np.random.default_rng(seed)
    asset = cache[key]
    how = "jittered"
    if radius:
        # The prototype is about a metre across; scale it so it is as wide as the survey
        # measured, rather than at a random size near its drawn one.
        own = max(float(asset.size[0]), float(asset.size[1])) / 2.0
        want = float(radius) / max(own, 1e-3)
        s = min(max(want, PLANT_SCALE_BAND[0]), PLANT_SCALE_BAND[1])
        how = "measured" if s == want else "clamped"
    elif height_m:
        s, how = float(height_m) / float(asset.size[2]), "measured"
    else:
        s = rng.uniform(0.8, 1.35)
    scene.place(asset, "plants", x, y, z, rng.uniform(0, 6.283), scale=(s, s, s))
    return how
