"""Use on the ground: soil along the edges, cracks, patched slabs, gum, bare lawn, fallen leaves.

The rover's cameras stand low, so the ground fills half of what they see, and a path in one clean
colour with a ruler-straight lawn beside it is what a drawn world looks like. Nothing maps a crack
or a leaf: where each one is and how many there are is a guess, recorded as one. What they lie on
is not. Every mark is cut against the triangles already drawn, so it lies exactly on the surveyed
ground, and it wears the surface's own material and label: a cracked walkway is still `walkway`.
"""

from __future__ import annotations

import math

import numpy as np
import shapely
from scipy.spatial import cKDTree
from shapely.affinity import rotate, translate
from shapely.geometry import LineString, Point, box

from .assets import Asset, Primitive
from .meshkit import Mesh, Scene, hex_to_linear, triangulate_polygon
from .turf import BLADE_M, lawn_patches, sheet
from .wear import noise2

REACH_M = 14.0          # how far from the route the ground is worked on
PAVED = ("walkway", "ramp", "road", "stepstone", "building_slab")
SOFT = ("grass", "planter", "dirt")
LIFT_M = 0.004          # a mark over the surface it lies on: enough not to flicker
FINE_M, COARSE_M = 0.3, 1.1             # triangles beside a border, and elsewhere
LAWN_M, PATCHED_M = 0.9, 10.0           # a lawn's triangles this near a route carry its patches
SOIL = np.array([0.42, 0.52, 0.66])     # what soil takes out of red, green and blue
EARTH = hex_to_linear("#6b5743")        # trodden soil showing through a lawn
CRACKS_PER_M, GUM_PER_M, PATCH_EVERY_M = 0.4, 1.6, 34.0        # per metre of route
LEAVES = {"#6f4f33": 0.5, "#a08045": 0.3, "#5d6a34": 0.2}       # fallen leaves, and their share
LEAVES_PER_M2, LEAF_PATCHES = 0.3, 40   # patches under a crown, and the most one tree drops
# What flowers lie under which surveyed species, first match wins: the name, the colour, how
# wide one is and how many a patch holds. Colours off UH's photographs (pink on the path, 1155_03;
# white on the lawn, 1007_04) where one shows them; which trees are in flower is a marked guess.
BLOSSOMS = (
    ("plumeria obtusa", "#eceadf", 0.062, 18), ("plumeria rubra", "#d08db8", 0.060, 14),
    ("plumeria", "#eceadf", 0.060, 14), ("tabebuia", "#d9a0c0", 0.052, 9),
    ("queen's hospital white", "#e8e4da", 0.034, 16), ("lunalilo yellow", "#e3c552", 0.034, 16),
    ("cassia", "#e0a5ad", 0.034, 16), ("roseodendron", "#dcbc3c", 0.050, 10),
)
BLOSSOMS_PER_M2, BLOSSOM_PATCHES = 0.4, 24


def borders(features, line, reach: float) -> np.ndarray:
    """Points every 15 cm where paving meets lawn or bed, within `reach` of the route."""
    near = line.buffer(reach)
    soft, hard = [], []
    for poly, cls, _ in features:
        kind = cls.split(":")[0]
        if kind in SOFT + PAVED and poly.intersects(near):
            (soft if kind in SOFT else hard).append(poly)
    if not soft or not hard:
        return np.zeros((0, 2))
    tree, out = shapely.STRtree(hard), []
    for poly in soft:
        for ring in shapely.get_rings(poly):
            n = max(2, int(ring.length / 0.15))
            pts = shapely.line_interpolate_point(ring, np.linspace(0, ring.length, n))
            hit, _ = tree.query(pts, predicate="dwithin", distance=0.3)
            out.append(shapely.get_coordinates(pts[np.unique(hit)]))
    pts = np.concatenate(out)
    return pts[shapely.contains_xy(near, pts[:, 0], pts[:, 1])]


def cut(tri: np.ndarray, limit) -> np.ndarray:
    """Halve triangles `(n, 3, k)` along their longest side until `limit(centres)` holds. New
    corners lie on the old sides, so the surface stays the one that was there."""
    done = []
    for _ in range(12):
        side = np.stack([np.linalg.norm(tri[:, i, :2] - tri[:, (i + 1) % 3, :2], axis=1)
                         for i in range(3)], axis=1)
        big = side.max(axis=1) > limit(tri[:, :, :2].mean(axis=1))
        done.append(tri[~big])
        tri, long = tri[big], side[big].argmax(axis=1)
        if not len(tri):
            break
        k = np.arange(len(tri))
        a, b, c = tri[k, long], tri[k, (long + 1) % 3], tri[k, (long + 2) % 3]
        mid = (a + b) / 2
        tri = np.concatenate([np.stack([a, mid, c], axis=1), np.stack([mid, b, c], axis=1)])
    return np.concatenate([*done, tri])


def in_strips(pts: np.ndarray, faces: np.ndarray, wide: float = 0.5) -> tuple:
    """The same surface with neighbours written next to each other, which is what lets the
    page's files pack small: strips `wide` across, each from south to north."""
    order = np.lexsort((pts[:, 1], np.floor(pts[:, 0] / wide)))
    place = np.empty(len(order), np.int64)
    place[order] = np.arange(len(order))
    faces = place[faces]
    first = faces.argmin(axis=1)                    # keep the way round, start at the lowest
    faces = faces[np.arange(len(faces))[:, None], (first[:, None] + np.arange(3)) % 3]
    return pts[order], faces[np.lexsort((faces[:, 1], faces[:, 0]))]


def paving_tone(x, y, d, shade_m) -> np.ndarray:
    """(n, 3) brightness of paving `d` metres from the nearest soil; `shade_m` is 1 at a trunk
    and 0 at the edge of its crown, where leaves lie and stain."""
    soil = np.exp(-d / (0.10 + 0.34 * noise2(x / 1.7, y / 1.7, 3))) * \
        np.clip(0.4 + 0.9 * noise2(x / 0.8, y / 0.8, 4), 0, 1)
    blot = 0.6 * noise2(x / 2.6, y / 2.6, 1) + 0.4 * noise2(x / 0.9, y / 0.9, 2) - 0.5
    tannin = shade_m * np.clip(noise2(x / 1.1, y / 1.1, 5) * 1.8 - 0.6, 0, 1)
    out = 1.0 - soil[:, None] * SOIL - 0.6 * tannin[:, None] * SOIL
    return np.clip(out * (1.0 + 0.44 * blot)[:, None], 0.2, 1.2)


def lawn_tone(x, y, d, earth) -> np.ndarray:
    """(n, 3) brightness of a lawn: trodden down to `earth` in places along the paving."""
    bare = np.exp(-d / 0.4) * np.clip(noise2(x / 3.4, y / 3.4, 7) * 2.2 - 0.75, 0, 0.9)
    return 1.0 + bare[:, None] * (np.asarray(earth) - 1.0)


def _under(pts, trees) -> np.ndarray:
    """1 at a trunk, 0 at the edge of the widest crown over each point and outside them all."""
    out = np.zeros(len(pts))
    if len(trees):
        trees = np.asarray(trees, dtype=float)
        wide = trees[:, 2].max()
        for i, near in enumerate(cKDTree(trees[:, :2]).query_ball_point(pts, wide)):
            if near:
                t = trees[near]
                out[i] = max(0.0, (1 - np.hypot(*(t[:, :2] - pts[i]).T) / t[:, 2]).max())
    return out


class Drawn:
    """The triangles already drawn for one part, to lay marks on."""

    def __init__(self, tri: np.ndarray):
        n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
        flat = n[:, 2] > 1e-6
        self.at, n = tri[flat, 0], n[flat]
        self.slope = -n[:, :2] / n[:, 2:]
        self.polys = shapely.polygons(tri[flat][:, :, :2])
        self.tree = shapely.STRtree(self.polys)

    def lay(self, mesh: Mesh, poly, tone, lift: float = LIFT_M) -> float:
        """Draw `poly` on the surface in the brightness `tone`; the area that found ground."""
        area = 0.0
        for t in self.tree.query(poly, predicate="intersects"):
            for piece in shapely.get_parts(shapely.intersection(poly, self.polys[t])):
                if piece.geom_type != "Polygon" or piece.area < 1e-7:
                    continue
                verts, faces = triangulate_polygon(piece)
                if len(faces):
                    z = self.at[t, 2] + (verts - self.at[t, :2]) @ self.slope[t] + lift
                    mesh.add(np.c_[verts, z], faces, np.tile(np.asarray(tone), (len(verts), 1)))
                    area += piece.area
        return area


def _spots(line, every: float, wide: float, rng) -> list[tuple]:
    """`(x, y, heading)` about every `every` metres of route, up to `wide` to either side."""
    out = []
    for part in getattr(line, "geoms", [line]):
        for s in rng.uniform(0, part.length, max(1, round(part.length / every))):
            a, b = part.interpolate(s), part.interpolate(min(s + 0.5, part.length))
            h = math.atan2(b.y - a.y, b.x - a.x) if a.distance(b) > 0.05 else 0.0
            off = rng.uniform(-wide, wide)
            out.append((a.x - math.sin(h) * off, a.y + math.cos(h) * off, h))
    return out


def crack(x: float, y: float, rng):
    """One crack as a sliver of a polygon: a wandering line, at times with a branch."""
    def walk(p, h, steps):
        pts, way = [p], h                       # it wanders, but keeps its general way
        for _ in range(steps):
            h = way + 0.6 * (h - way) + rng.normal(scale=0.42)
            pts.append((pts[-1][0] + 0.13 * math.cos(h), pts[-1][1] + 0.13 * math.sin(h)))
        return pts, h

    main, h = walk((x, y), rng.uniform(0, 2 * math.pi), int(rng.integers(6, 24)))
    wide = rng.uniform(0.004, 0.010)
    lines = [LineString(main).buffer(wide / 2, cap_style="flat", join_style="bevel")]
    if rng.random() < 0.35:
        side, _ = walk(main[len(main) // 2], h + rng.choice([-1.0, 1.0]), int(rng.integers(3, 9)))
        lines.append(LineString(side).buffer(wide / 3, cap_style="flat", join_style="bevel"))
    return shapely.union_all(lines)


def litter(cls: str, seed: int, leaves: int = 16, across: float = 1.3) -> Asset:
    """A few fallen leaves on z = 0, spread over `across` metres. `cls` is what they lie on:
    a leaf on a walkway does not make it anything but a walkway."""
    rng = np.random.default_rng(seed * 101 + len(cls))
    made = {c: ([], []) for c in LEAVES}
    for _ in range(leaves):
        verts, faces = made[rng.choice(list(LEAVES), p=list(LEAVES.values()))]
        long, turn = rng.uniform(0.045, 0.105), rng.uniform(0, 2 * math.pi)
        wide, curl = long * rng.uniform(0.32, 0.5), rng.uniform(0.004, 0.016)
        flat = np.array([(-long / 2, 0, 0.003), (-long * 0.12, -wide / 2, curl),
                         (long / 2, 0, 0.004), (-long * 0.12, wide / 2, curl)])
        c, s = math.cos(turn), math.sin(turn)
        at = np.clip(rng.normal(scale=across / 3.2, size=2), -across / 2, across / 2)
        k = len(verts)
        verts += [(px * c - py * s + at[0], px * s + py * c + at[1], pz) for px, py, pz in flat]
        faces += [(k, k + 1, k + 2), (k, k + 2, k + 3)]
    prims = [Primitive(np.array(v), np.array(f, np.int64), None, tuple(hex_to_linear(c)),
                       roughness=0.9) for c, (v, f) in made.items() if v]
    return Asset(f"litter_{cls}_{seed}", cls, prims, {"archetype": "litter"})


def blossom_of(species: str | None) -> tuple | None:
    """`(colour, width, count)` of the flowers a surveyed tree drops, or None."""
    name = (species or "").lower().replace("\u2019", "'")
    return next((tuple(rest) for word, *rest in BLOSSOMS if word in name), None)


def blossoms(cls: str, seed: int, color: str, wide: float, count: int,
             across: float = 1.3) -> Asset:
    """A few fallen flowers: five petals each, lying flat."""
    rng = np.random.default_rng(seed * 313 + len(cls) + sum(map(ord, color)))
    verts, faces = [], []
    for _ in range(count):
        at = np.clip(rng.normal(scale=across / 3.0, size=2), -across / 2, across / 2)
        turn, r = rng.uniform(0, 2 * math.pi), wide / 2 * rng.uniform(0.8, 1.15)
        for k in range(5):
            a = turn + k * 2 * math.pi / 5
            i = len(verts)
            verts.append((at[0], at[1], 0.008))
            verts += [(at[0] + r * math.cos(a + d), at[1] + r * math.sin(a + d), 0.012)
                      for d in (-0.48, 0.48)]
            faces.append((i, i + 1, i + 2))
    prim = Primitive(np.array(verts), np.array(faces, np.int64), None,
                     tuple(hex_to_linear(color)), roughness=0.8)
    return Asset(f"blossom_{color[1:]}_{cls}_{seed}", cls, [prim], {"archetype": "litter"})


def add_blossoms(scene: Scene, drawn: dict, flowering, line) -> int:
    """Flowers under the crowns that drop them. `flowering` is `(x, y, radius, blossom)`."""
    rng = np.random.default_rng(21)
    spots, kind = [], []
    for x, y, r, what in flowering:
        if line.distance(Point(x, y)) > REACH_M:
            continue
        for _ in range(min(BLOSSOM_PATCHES, round(BLOSSOMS_PER_M2 * math.pi * r * r))):
            a, d = rng.uniform(0, 2 * math.pi), r * math.sqrt(rng.uniform(0.01, 0.85))
            spots.append((x + d * math.cos(a), y + d * math.sin(a)))
            kind.append(what)
    if not spots:
        return 0
    spots, made, laid = np.array(spots), {}, 0
    free = np.ones(len(spots), bool)
    for cls, meshes in drawn.items():
        lies = sheet(meshes)(spots[:, 0], spots[:, 1])
        for i in np.flatnonzero(free & ~np.isnan(lies[:, 0])):
            z, *slope = lies[i]
            key = (cls, i % 2, *kind[i])
            if key not in made:
                made[key] = blossoms(cls, i % 2, *kind[i])
            up = BLADE_M * 0.7 if cls == "grass" else 0.0     # on the blades, not under them
            scene.place(made[key], "litter", round(float(spots[i, 0]), 3),
                        round(float(spots[i, 1]), 3), round(float(z) + up, 3),
                        round(float(rng.uniform(0, 2 * math.pi)), 3), 1.0)
            scene.instances[-1].slope = tuple(round(float(s), 3) for s in slope)
            free[i] = False
            laid += 1
    return laid


def add_litter(scene: Scene, drawn: dict, edge: np.ndarray, trees, line) -> int:
    """Leaves under the crowns beside the route, more of them where a border catches them."""
    rng = np.random.default_rng(20)
    spots = []
    for x, y, r in trees:
        if line.distance(Point(x, y)) > REACH_M:
            continue
        for _ in range(min(LEAF_PATCHES, round(LEAVES_PER_M2 * math.pi * r * r))):
            a, d = rng.uniform(0, 2 * math.pi), r * math.sqrt(rng.uniform(0.02, 1.0))
            spots.append((x + d * math.cos(a), y + d * math.sin(a)))
    if len(edge):
        caught = edge[_under(edge, trees) > 0.12]
        spots += [tuple(p) for p in caught[rng.random(len(caught)) < 0.12]]
    if not spots:
        return 0
    spots, laid = np.array(spots), 0
    free = np.ones(len(spots), bool)
    for cls, meshes in drawn.items():
        kinds = [litter(cls, k) for k in range(4)]
        lies = sheet(meshes)(spots[:, 0], spots[:, 1])
        for i in np.flatnonzero(free & ~np.isnan(lies[:, 0])):
            z, *slope = lies[i]
            scene.place(kinds[(i * 7) % 4], "litter", round(float(spots[i, 0]), 3),
                        round(float(spots[i, 1]), 3), round(float(z), 3),
                        round(float(rng.uniform(0, 2 * math.pi)), 3), 1.0)
            scene.instances[-1].slope = tuple(round(float(s), 3) for s in slope)
            free[i] = False
            laid += 1
    return laid


def weather_ground(scene: Scene, features, line, trees=()) -> dict:
    """Wear the ground within reach of `line`. `features` is the ground as it was drawn
    (`add_landcover`), `trees` the crowns over it as `(x, y, radius)`."""
    edge = borders(features, line, REACH_M)
    far = cKDTree(edge) if len(edge) else None
    rng = np.random.default_rng(7)
    parts, before = {}, {}
    for key, mesh in scene.parts.items():
        if key[0] == "ground" and key[1] in PAVED + ("grass",) and mesh.verts:
            v, f = mesh.arrays()
            mid = v[f].mean(axis=1)
            near = shapely.dwithin(shapely.points(mid[:, :2]), line, REACH_M + 2)
            if near.any():
                parts[key], before[key] = near, v[f[near]]

    def away(p):
        return far.query(p)[0] if far is not None else np.full(len(p), 99.0)

    cut_m2 = 0.0
    for key, near in parts.items():
        old = scene.parts[key]
        v, f = old.arrays()
        had = old.shade_array()
        had = np.ones((len(v), 3)) if had is None else \
            (had if had.ndim == 2 else np.repeat(had[:, None], 3, axis=1))
        # A lawn away from its border is left as it is; the floor under a building is seen
        # from outside, if at all.
        lawn, plain = key[1] == "grass", 2.2 if key[1] == "building_slab" else COARSE_M

        def limit(p, lawn=lawn, plain=plain):
            d = away(p)
            if not lawn:
                return np.where(d < 0.6, FINE_M, plain)
            by_route = shapely.distance(line, shapely.points(p)) < PATCHED_M
            return np.where(d < 0.6, FINE_M, np.where(by_route, LAWN_M,
                                                      np.where(d > 3.0, np.inf, plain)))

        tri = cut(np.concatenate([v, had], axis=1)[f[near]], limit)
        pts, back = np.unique(tri.reshape(-1, 6).round(4), axis=0, return_inverse=True)
        pts, back = in_strips(pts, back.reshape(-1, 3))
        x, y = pts[:, 0], pts[:, 1]
        if lawn:
            own = np.maximum(scene.materials[key[2]]["color"][:3], 0.02)
            tone = lawn_tone(x, y, away(pts[:, :2]), np.clip(np.array(EARTH) / own, 0.4, 3.0))
            # fading out before the lawn's triangles grow long: a patch on the corner of one
            # would be drawn as a wedge metres across
            here = shapely.distance(line, shapely.points(pts[:, :2]))
            near_route = np.clip((PATCHED_M - 1.0 - here) / 3.0, 0.0, 1.0)[:, None]
            tone = tone * (1.0 + near_route * (lawn_patches(x, y) - 1.0))
        else:
            tone = paving_tone(x, y, away(pts[:, :2]), _under(pts[:, :2], trees))
        new = Mesh()
        new.add(v, f[~near], had)
        new.add(pts[:, :3], back, pts[:, 3:] * tone)
        scene.parts[key] = new
        cut_m2 += float(np.abs(np.cross(tri[:, 1, :3] - tri[:, 0, :3],
                                        tri[:, 2, :3] - tri[:, 0, :3])[:, 2]).sum() / 2)

    count = {"cracks": 0, "patched_slabs": 0, "patch_seams": 0, "gum_spots": 0}
    hard = {k: Drawn(t) for k, t in before.items()
            if k[1] in ("walkway", "ramp", "road")
            and scene.materials[k[2]].get("texture") in ("concrete", "asphalt")}

    def mark(name, poly, tone, lift=LIFT_M):
        laid = sum(d.lay(scene.parts[k], poly, tone, lift) for k, d in hard.items())
        count[name] += laid > 0

    for x, y, h in _spots(line, PATCH_EVERY_M, 1.6, rng):
        long, wide = rng.uniform(0.8, 2.6), rng.uniform(0.6, 1.3)
        slab = translate(rotate(box(-long / 2, -wide / 2, long / 2, wide / 2), h,
                                origin=(0, 0), use_radians=True), x, y)
        light = rng.choice([rng.uniform(0.72, 0.86), rng.uniform(1.08, 1.2)])
        mark("patched_slabs", slab, light * np.array([1.0, 0.99, 0.97]), LIFT_M / 2)
        mark("patch_seams", slab.boundary.buffer(0.006), (0.4, 0.4, 0.4))
    for x, y, _ in _spots(line, 1 / CRACKS_PER_M, 6.0, rng):
        mark("cracks", crack(x, y, rng), (0.24, 0.23, 0.22))
    for x, y, _ in _spots(line, 1 / GUM_PER_M, 3.5, rng):
        r = rng.uniform(0.009, 0.02)
        mark("gum_spots", Point(x, y).buffer(r, quad_segs=2), np.full(3, rng.uniform(0.4, 0.7)))

    drawn: dict[str, list] = {}
    for (group, cls, _), mesh in scene.parts.items():
        if group == "ground" and cls in PAVED + SOFT and mesh.verts:
            drawn.setdefault(cls, []).append(mesh)
    laid = add_litter(scene, drawn, edge, trees, line) if drawn else 0
    flowering = [(*p["xyz"][:2], p["crown_radius_m"], what) for p in scene.placements
                 if p["kind"] == "tree" and p.get("crown_radius_m")
                 and (what := blossom_of(p.get("species")))]
    flowers = add_blossoms(scene, drawn, flowering, line) if drawn else 0
    return {"within_m": REACH_M, "ground_m2": round(cut_m2), **count, "leaf_patches": laid,
            "flower_patches": flowers,
            "guess": "where each mark, crack, patch, leaf and flower is, how many there are, "
                     "which trees are in flower, and the lawn's patches"}
