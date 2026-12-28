"""Small mesh-building toolkit for the 3D world.

A `Scene` holds triangle meshes grouped by (group, class, material):

- `group`     where it sits in the scene tree, e.g. "buildings/holmes_hall"
- `class`     the semantic label a perception model learns, e.g. "window"
- `material`  a name in `Scene.materials` (colour, roughness, metalness, texture)

Coordinates are meters, Z up. Faces are counter-clockwise seen from outside.
Only NumPy is needed here; polygon capping uses `mapbox_earcut`.
"""

from __future__ import annotations

import math
import zlib
from dataclasses import dataclass, field

import numpy as np


def stable_seed(*parts) -> int:
    """A repeatable number from any values, usually a position: the same place
    gets the same arbitrary choice (a prop's facing, a tree's shape) in every
    build and in every exporter."""
    return zlib.crc32("|".join(str(p) for p in parts).encode())


@dataclass
class Mesh:
    verts: list = field(default_factory=list)   # list of (k, 3) arrays
    faces: list = field(default_factory=list)   # list of (m, 3) int arrays, already offset
    count: int = 0
    # Optional per-vertex brightness, 1.0 being the material's own colour: one number, or
    # three for red, green and blue. The ground uses it to carry how the aerial photograph
    # (or the lidar's measured return strength) says a lawn varies, at a scale a 3 m texture
    # tile cannot. Stays None until something supplies one, so a mesh that does not care
    # costs nothing.
    shades: list | None = None

    def add(self, verts, faces, shade=None) -> None:
        verts = np.asarray(verts, dtype=np.float64).reshape(-1, 3)
        faces = np.asarray(faces, dtype=np.int64).reshape(-1, 3)
        if len(faces) == 0:
            return
        if shade is not None and self.shades is None:
            # first one: everything added before it was at full brightness
            self.shades = [np.ones(len(v)) for v in self.verts]
        if self.shades is not None:
            shade = np.ones(len(verts)) if shade is None else np.asarray(shade, dtype=np.float64)
            self.shades.append(shade if shade.ndim == 2 else shade.reshape(-1))
            if len(self.shades[-1]) != len(verts):
                raise ValueError(f"shade has {len(self.shades[-1])} values for "
                                 f"{len(verts)} vertices")
        self.verts.append(verts)
        self.faces.append(faces + self.count)
        self.count += len(verts)

    def arrays(self) -> tuple[np.ndarray, np.ndarray]:
        if not self.verts:
            return np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int64)
        return np.vstack(self.verts), np.vstack(self.faces)

    def shade_array(self) -> np.ndarray | None:
        """Per-vertex brightness, or None when nothing ever supplied one."""
        if self.shades is None or not self.shades:
            return None
        if any(s.ndim == 2 for s in self.shades):
            return np.concatenate([s if s.ndim == 2 else np.repeat(s[:, None], 3, axis=1)
                                   for s in self.shades])
        return np.concatenate(self.shades)

    # ---- primitives --------------------------------------------------------------

    def quad(self, a, b, c, d) -> None:
        """Corners in counter-clockwise order seen from the front."""
        self.add([a, b, c, d], [[0, 1, 2], [0, 2, 3]])

    def wall(self, p, q, z0: float, z1: float, offset: float = 0.0) -> None:
        """Vertical rectangle from p to q (xy). Faces right of the p->q direction,
        which is outward for a counter-clockwise footprint ring. `offset` pushes
        it outward."""
        nx, ny = wall_normal(p, q)
        px, py = p[0] + nx * offset, p[1] + ny * offset
        qx, qy = q[0] + nx * offset, q[1] + ny * offset
        self.quad((px, py, z0), (qx, qy, z0), (qx, qy, z1), (px, py, z1))

    def box(self, center, size, yaw: float = 0.0) -> None:
        """Box with its base center at `center` (x, y, z) and size (sx, sy, sz)."""
        sx, sy, sz = size[0] / 2, size[1] / 2, size[2]
        c, s = math.cos(yaw), math.sin(yaw)
        pts = []
        for z in (0.0, sz):
            for dx, dy in ((-sx, -sy), (sx, -sy), (sx, sy), (-sx, sy)):
                pts.append((center[0] + dx * c - dy * s, center[1] + dx * s + dy * c,
                            center[2] + z))
        self.add(pts, _BOX_FACES)

    def cylinder(self, base, radius: float, height: float, segments: int = 10,
                 top_radius: float | None = None, cap: bool = True) -> None:
        top_radius = radius if top_radius is None else top_radius
        ang = np.linspace(0, 2 * math.pi, segments, endpoint=False)
        ring0 = np.c_[base[0] + radius * np.cos(ang), base[1] + radius * np.sin(ang),
                      np.full(segments, base[2])]
        ring1 = np.c_[base[0] + top_radius * np.cos(ang), base[1] + top_radius * np.sin(ang),
                      np.full(segments, base[2] + height)]
        i = np.arange(segments)
        j = (i + 1) % segments
        faces = np.r_[np.c_[i, j, j + segments], np.c_[i, j + segments, i + segments]]
        verts = np.vstack([ring0, ring1])
        if cap:
            verts = np.vstack([verts, [[base[0], base[1], base[2] + height]]])
            faces = np.r_[faces, np.c_[i + segments, j + segments,
                                       np.full(segments, 2 * segments)]]
        self.add(verts, faces)

    def blob(self, center, radii, seed: int = 0, detail: int = 1, wobble: float = 0.12) -> None:
        """Lumpy ellipsoid (tree canopies, bushes, heads)."""
        verts, faces = _icosphere(detail)
        rng = np.random.default_rng(seed)
        scale = 1.0 + wobble * rng.standard_normal(len(verts))
        v = verts * scale[:, None] * np.asarray(radii) + np.asarray(center)
        self.add(v, faces)

    def polygon_cap(self, polygon, z: float, up: bool = True) -> None:
        """Flat fill of a shapely Polygon (holes respected) at height z."""
        verts, faces = triangulate_polygon(polygon)
        if len(faces) == 0:
            return
        if not up:
            faces = faces[:, ::-1]
        self.add(np.c_[verts, np.full(len(verts), z)], faces)

    def sloped_wall(self, p, q, zp0: float, zp1: float, zq0: float, zq1: float) -> None:
        """Wall from p to q whose bottom and top follow the ground: different heights
        at each end. Faces right of p -> q."""
        self.quad((p[0], p[1], zp0), (q[0], q[1], zq0), (q[0], q[1], zq1), (p[0], p[1], zp1))

    def prism_walls(self, polygon, z0: float, z1: float) -> None:
        for ring in polygon_rings(polygon):
            for p, q in zip(ring, ring[1:] + ring[:1], strict=True):
                self.wall(p, q, z0, z1)


_BOX_FACES = np.array([
    [0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7],          # bottom, top
    [0, 1, 5], [0, 5, 4], [1, 2, 6], [1, 6, 5],
    [2, 3, 7], [2, 7, 6], [3, 0, 4], [3, 4, 7],
])


CREASE_DEG = 40.0         # a sharper edge than this is an edge; a gentler one is a curve


def crease(verts, faces, angle_deg: float = CREASE_DEG):
    """Shading that keeps an edge an edge and a curve a curve: (which vertex each new vertex is
    a copy of, one normal for each, the faces among the new vertices).

    A corner's normal is the mean of the faces that meet at that place and turn less than
    `angle_deg` from its own, each by the angle it takes up there. Places are compared, not vertex
    numbers: a box drawn with eight shared corners gets its edges, and a pole drawn face by face
    is round."""
    verts, faces = np.asarray(verts, float), np.asarray(faces, np.int64)
    if not len(faces):
        return np.arange(len(verts)), np.tile([0.0, 0.0, 1.0], (len(verts), 1)), faces
    tri = verts[faces]
    normal = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    size = np.linalg.norm(normal, axis=1, keepdims=True)
    normal = np.divide(normal, size, out=np.zeros_like(normal), where=size > 0)
    turn = np.empty((len(faces), 3))
    for k in range(3):
        a, b = tri[:, (k + 1) % 3] - tri[:, k], tri[:, (k + 2) % 3] - tri[:, k]
        long = np.linalg.norm(a, axis=1) * np.linalg.norm(b, axis=1)
        turn[:, k] = np.arccos(np.clip(np.divide((a * b).sum(1), long, out=np.ones(len(a)),
                                                 where=long > 0), -1.0, 1.0))
    _, place = np.unique(np.round(verts * 5000).astype(np.int64), axis=0, return_inverse=True)
    corner_at = place.ravel()[faces].ravel()               # the place of every face corner
    of = np.repeat(np.arange(len(faces)), 3)
    order = np.argsort(corner_at, kind="stable")
    start = np.flatnonzero(np.r_[True, np.diff(corner_at[order]) > 0])
    many = np.diff(np.r_[start, len(order)])
    total, limit = np.zeros((len(order), 3)), math.cos(math.radians(angle_deg))
    for m in np.unique(many):                              # places with as many corners each
        at = order[start[many == m][:, None] + np.arange(m)]
        for part in np.array_split(at, max(1, len(at) * m * m // 4_000_000)):
            n = normal[of[part]]
            near = np.einsum("pic,pjc->pij", n, n) > limit
            total[part] = np.einsum("pij,pj,pjc->pic", near, turn.ravel()[part], n)
    size = np.linalg.norm(total, axis=1, keepdims=True)
    total = np.where(size > 1e-9, total / np.maximum(size, 1e-9), normal[of])
    # one vertex for every vertex and way it faces
    key = np.c_[faces.ravel(), np.round(total * 500).astype(np.int64)]
    _, first, back = np.unique(key, axis=0, return_index=True, return_inverse=True)
    return faces.ravel()[first], total[first], back.reshape(-1, 3)


def wall_normal(p, q) -> tuple[float, float]:
    """Unit normal pointing right of the direction p -> q."""
    dx, dy = q[0] - p[0], q[1] - p[1]
    length = math.hypot(dx, dy) or 1.0
    return dy / length, -dx / length


def polygon_rings(polygon) -> list[list[tuple[float, float]]]:
    """Exterior ring counter-clockwise, holes clockwise, without the closing point.
    With that winding, `wall()` always faces away from the solid."""
    from shapely.geometry.polygon import orient

    poly = orient(polygon, 1.0)
    return [list(r.coords)[:-1] for r in [poly.exterior, *poly.interiors]]


def triangulate_polygon(polygon) -> tuple[np.ndarray, np.ndarray]:
    import mapbox_earcut as earcut

    rings = polygon_rings(polygon)
    verts = np.array([p for ring in rings for p in ring], dtype=np.float64).reshape(-1, 2)
    ends = np.cumsum([len(r) for r in rings]).astype(np.uint32)
    if len(verts) < 3:
        return verts, np.zeros((0, 3), dtype=np.int64)
    tris = earcut.triangulate_float64(verts, ends).reshape(-1, 3).astype(np.int64)
    # earcut does not promise a winding; make every triangle counter-clockwise.
    a, b, c = verts[tris[:, 0]], verts[tris[:, 1]], verts[tris[:, 2]]
    cross = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
    tris[cross < 0] = tris[cross < 0][:, ::-1]
    return verts, tris[np.abs(cross) > 1e-9]


def _icosphere(detail: int) -> tuple[np.ndarray, np.ndarray]:
    if detail in _ICO_CACHE:
        return _ICO_CACHE[detail]
    t = (1 + 5 ** 0.5) / 2
    v = [(-1, t, 0), (1, t, 0), (-1, -t, 0), (1, -t, 0), (0, -1, t), (0, 1, t),
         (0, -1, -t), (0, 1, -t), (t, 0, -1), (t, 0, 1), (-t, 0, -1), (-t, 0, 1)]
    f = [(0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11), (1, 5, 9), (5, 11, 4),
         (11, 10, 2), (10, 7, 6), (7, 1, 8), (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8),
         (3, 8, 9), (4, 9, 5), (2, 4, 11), (6, 2, 10), (8, 6, 7), (9, 8, 1)]
    verts = [np.array(p, dtype=float) / np.linalg.norm(p) for p in v]
    for _ in range(detail):
        cache: dict = {}
        out = []

        def mid(i, j, cache=cache):
            key = (min(i, j), max(i, j))
            if key not in cache:
                m = verts[i] + verts[j]
                verts.append(m / np.linalg.norm(m))
                cache[key] = len(verts) - 1
            return cache[key]

        for a, b, c in f:
            ab, bc, ca = mid(a, b), mid(b, c), mid(c, a)
            out += [(a, ab, ca), (b, bc, ab), (c, ca, bc), (ab, bc, ca)]
        f = out
    _ICO_CACHE[detail] = (np.array(verts), np.array(f, dtype=np.int64))
    return _ICO_CACHE[detail]


_ICO_CACHE: dict = {}


@dataclass
class Scene:
    """Meshes keyed by (group, semantic class, material), plus the material table."""

    parts: dict[tuple[str, str, str], Mesh] = field(default_factory=dict)
    materials: dict[str, dict] = field(default_factory=dict)
    origin: tuple[float, float, float] = (0.0, 0.0, 0.0)   # subtracted on export
    meta: dict = field(default_factory=dict)
    assets: dict = field(default_factory=dict)       # name -> assets.Asset, stored once
    instances: list = field(default_factory=list)    # assets.Instance, one per placement
    # What stands where, by meaning rather than mesh: one dict per tree, plant, prop or
    # sculpture (kind, key, x, y, z, yaw and sizes). Simulators that dress the world with their
    # own models (unity_export) read this instead of the meshes.
    placements: list = field(default_factory=list)
    # The people, vehicles and animals that move, for whoever can animate them (`motion.py`).
    motion: list = field(default_factory=list)
    # Pictures laid over the site (`aerial.Photo`), for materials that name one in `photo`.
    photos: dict = field(default_factory=dict)

    def place(self, asset, group: str, x: float, y: float, z: float, yaw: float = 0.0,
              scale: float = 1.0) -> None:
        """Put one copy of a shared model in the scene."""
        from .assets import Instance

        self.assets[asset.name] = asset
        self.instances.append(Instance(asset.name, group, x, y, z, yaw, scale))

    def record(self, kind: str, key: str, x: float, y: float, z: float, yaw: float = 0.0,
               **attrs) -> None:
        """Note one placed thing by meaning (see `placements`)."""
        self.placements.append({"kind": kind, "key": key,
                                "xyz": [round(float(x), 3), round(float(y), 3), round(float(z), 3)],
                                "yaw": round(float(yaw), 4), **attrs})

    def mesh(self, group: str, cls: str, material: str) -> Mesh:
        if material not in self.materials:
            raise KeyError(f"unknown material {material!r}")
        return self.parts.setdefault((group, cls, material), Mesh())

    def material(self, name: str, color, roughness: float = 0.9, metallic: float = 0.0,
                 opacity: float = 1.0, texture: str | None = None, paint: bool = False,
                 tint: bool = False, cutout: bool = False, photo: str | None = None,
                 ior: float | None = None) -> str:
        """`texture` names a tiling detail map in campus_rover/textures; `color` tints it.

        `paint` says the colour is paint over that surface, not a stand-in for its own
        colour: a red kerb is painted concrete and keeps concrete's grain and relief, so
        the tint is kept even once a photographed material carries the real colour.

        `tint` says the same of a surface that still wants the photograph's variation: a
        wall colour read off UH's photograph, a leaf, a roof. It takes the photographed
        material's tint map -- its luminance over its own mean -- instead of its colour,
        which would otherwise replace the measurement with a stock photo's grey.

        `cutout` says the texture is a mask: its alpha cuts the shape out (the bars of a
        railing) and the material is seen from both sides.

        `photo` names a picture in `Scene.photos` that is laid over the site from above
        instead of a repeating tile: a roof wears its own aerial photograph.

        `ior` is how strongly a clear surface mirrors at a square look; None leaves the
        renderer's own 1.5. A window pane has two faces, so it throws back twice that.

        `color` is linear light, which is what both exports write it as. A colour read off
        a photograph as `#rrggbb` goes through `color_material` or `hex_to_linear`."""
        self.materials.setdefault(name, {
            "color": tuple(float(c) for c in color), "roughness": roughness,
            "metallic": metallic, "opacity": opacity, "texture": texture, "paint": paint,
            "tint": tint, "cutout": cutout, "photo": photo, "ior": ior,
        })
        return name

    def color_material(self, prefix: str, hex_color: str, **kw) -> str:
        """Material named after its colour, e.g. wall_cfc6b4. Reused when repeated.

        A `#rrggbb` is read off a photograph, so it is sRGB; the renderers want linear."""
        rgb = hex_to_linear(hex_color)
        return self.material(f"{prefix}_{hex_color.lstrip('#').lower()}", rgb, **kw)

    def stats(self) -> dict:
        by_class: dict[str, int] = {}
        for (_, cls, _), mesh in self.parts.items():
            by_class[cls] = by_class.get(cls, 0) + sum(len(f) for f in mesh.faces)
        for inst in self.instances:
            asset = self.assets[inst.asset]
            by_class[asset.cls] = by_class.get(asset.cls, 0) + asset.triangles
        return {"parts": len(self.parts), "triangles": sum(by_class.values()),
                "instances": len(self.instances), "by_class": dict(sorted(by_class.items()))}


def hex_to_rgb(text: str) -> tuple[float, float, float]:
    text = text.lstrip("#")
    if len(text) != 6:
        raise ValueError(f"colour must look like #rrggbb, got {text!r}")
    return tuple(int(text[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def hex_to_linear(text: str) -> tuple[float, float, float]:
    """`#rrggbb` as the linear light glTF's baseColorFactor and USD's diffuseColor take.

    A colour picked off a photograph is sRGB-encoded. Written into those slots as it
    stands, #a89f8c renders 1.7x too bright, and the lighter walls all clip to white."""
    return tuple(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
                 for c in hex_to_rgb(text))
