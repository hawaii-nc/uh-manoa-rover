"""Free 3D models placed in the world as shared instances.

An asset is one real model (a bench, a street light) stored once and drawn at
many places. `ASSETS` lists where each one comes from and its licence;
`fetch_assets` downloads and prepares them into a cache folder; the world
builder then places instances wherever the map data has that kind of object.
When an asset is not in the cache the builder falls back to its simple
stand-in shape, so builds never depend on the network.

Only models whose licence allows this use are listed. Do not add Mixamo
characters (their terms forbid machine-learning use) or anything taken from
Google Maps.
"""

from __future__ import annotations

import io
import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

# name -> where it comes from. `cls` is the semantic label of every instance.
ASSETS = {
    "bench": {"source": "polyhaven", "id": "painted_wooden_bench", "cls": "bench"},
    "street_light": {"source": "polyhaven", "id": "street_lamp_01", "cls": "street_light",
                     "max_tris": 800},
}

# Scanned plants and trees (Poly Haven, CC0). `stands_for` is the UH archetype each one is
# drawn for and `match` says how close the real species is, because UH's tree survey gives the
# species but no free scan of it exists. Honest labels: "species" = the same plant, "shape" =
# a different plant of the same shape and size class, used as a stand-in. Anything with no
# honest stand-in keeps the procedural shape built in vegetation.py.
# Triangle budgets keep a few thousand instances affordable; the raw scans run to millions.
# `max_tris` is a budget for the whole downloaded file, and these files hold four to six
# plants each (see `split_specimens`), so the budget is that many times one plant's. Set it
# too low and the file is simplified, which drops the texture coordinates and leaves the
# plant a flat average colour that `vegetation.py` will not place.
PLANT_ASSETS = {
    "plant_fern": {"id": "fern_02", "stands_for": "fern", "match": "species", "max_tris": 8000,
                   "note": "four fern clumps; UH's beds are fern-heavy"},
    "plant_bush": {"id": "shrub_02", "stands_for": "bush", "match": "shape", "max_tris": 14000,
                   "note": "five low spreading ground-cover shrubs"},
    "plant_grass": {"id": "grass_medium_02", "stands_for": "grass", "match": "shape",
                    "max_tris": 9000, "note": "a row of grass tufts"},
    "plant_ti": {"id": "calathea_orbifolia_01", "stands_for": "ti", "match": "shape",
                 "max_tris": 12000,
                 "note": "broad upright strap leaves, the ti plant's silhouette"},
}
TREE_ASSETS = {
    "tree_spreading": {"id": "jacaranda_tree", "stands_for": "spreading", "match": "shape",
                       "max_tris": 9000,
                       "note": "broad open canopy; jacaranda is itself planted on campus"},
    "tree_dome": {"id": "island_tree_02", "stands_for": "dome", "match": "shape",
                  "max_tris": 9000, "note": "dense rounded canopy"},
    "tree_umbrella": {"id": "island_tree_01", "stands_for": "umbrella", "match": "shape",
                      "max_tris": 12000, "note": "wide umbrella canopy, monkeypod-like"},
    "tree_narrow": {"id": "searsia_lucida", "stands_for": "narrow", "match": "shape",
                    "max_tris": 6000, "note": "upright narrow crown"},
}
# Palms (coconut, feather, fan), plumeria and screwpine have no free scan: they keep the
# species-shaped procedural models in vegetation.py. Do not substitute a temperate tree.
for _n, _s in {**PLANT_ASSETS, **TREE_ASSETS}.items():
    ASSETS[_n] = {"source": "polyhaven", "cls": "tree", "alpha_leaves": True, **_s}
# People: Microsoft Rocketbox avatars (MIT), posed and frozen by `people.py`. They are
# registered here so the rest of the build can find them, but `fetch-assets` does not get
# them: they come from a 27 GB git checkout and need Blender, so `fetch-people` does it.
def _register_people() -> None:
    from .people import listing

    for name, what in listing().items():
        ASSETS[name] = {"source": "rocketbox", "cls": "person", "alpha_leaves": False,
                        "pose": "walk" if what["pose"].startswith("walk") else what["pose"],
                        "avatar": what["avatar"]}


PROP_ASSETS = {
    "trash_can_metal": {"id": "metal_trash_can", "cls": "trash_can", "max_tris": 3000},
    "street_seating": {"id": "modular_street_seating", "cls": "bench", "max_tris": 4000},
}
for _n, _s in PROP_ASSETS.items():
    ASSETS[_n] = {"source": "polyhaven", **_s}
_register_people()


# Photographic leaf and bark textures (Poly Haven, CC0), downloaded as the cut-out cards the
# procedural trees in vegetation.py are built from. Using the textures rather than the scanned
# meshes keeps the species-correct silhouettes that UH's tree survey gives us (palms included,
# where no free scan exists) and keeps thousands of trees affordable: the heavy scans run to
# millions of triangles each.
# kind -> (asset id, diffuse map, alpha map, crop). These sheets are scan atlases: some carry a
# strip of bark or twigs beside the leaves, which would show up as a slab on a leaf card, so
# `crop` keeps only the leafy part (left, top, right, bottom as fractions; None keeps it all).
LEAF_TEXTURES = {
    "broad": ("pachira_aquatica_01", "leaves_diff", "leaves_alpha", (0.0, 0.0, 0.88, 1.0)),
    "pale": ("island_tree_02", "leaves_diff", "leaves_alpha", None),
    "fine": ("searsia_lucida", "Diffuse", "Alpha", (0.0, 0.0, 0.52, 1.0)),
    "fine_flower": ("jacaranda_tree", "leaves_diff", "leaves_alpha", None),
    "fern": ("fern_02", "Diffuse", "Alpha", None),
    "ti": ("calathea_orbifolia_01", "Diffuse", "Alpha", (0.0, 0.0, 0.9, 1.0)),
    "strap": ("grass_medium_02", "Diffuse", "Alpha", None),
}
# Palm fronds and fan palms: no CC0 photo of a frond exists, so those keep the drawn card.
# Their trunks are the big thing in view, and a real palm bark texture does exist.
BARK_TEXTURES = {"palm": "palm_tree_bark"}


def stand_ins() -> dict:
    """archetype -> asset name, for the kinds that have a real scanned model."""
    return {spec["stands_for"]: name
            for name, spec in ASSETS.items() if "stands_for" in spec}
# Kenney's Car Kit (CC0): low-poly, toy-proportioned cars. They face +Z, so they are
# turned to face +X, and each is fitted to the published size of the kind of vehicle it
# stands for. Fitting matters: at the kit's own proportions a "sedan" is 3.3 m long, and
# UH's parking-lot lines put a stall at about 5.5 m deep (the 5-6 m population of 1,020
# segments in the basemap), so the cars sat in their stalls with 2 m to spare. Length,
# width and height are fitted separately, because the silhouette is what the rover's
# camera has to recognise and the kit is uniformly stubby.
# length x width x height in metres, from the manufacturer's published figures for a
# common example of each kind on US roads.
CAR_SIZE_M = {
    "car_sedan": (4.88, 1.84, 1.45),              # Toyota Camry
    "car_hatchback_sports": (4.33, 1.80, 1.44),   # Honda Civic hatchback
    "car_suv": (4.60, 1.86, 1.69),                # Toyota RAV4
    "car_van": (5.17, 1.99, 1.80),                # Toyota Sienna
    "car_truck": (5.39, 1.90, 1.80),              # Toyota Tacoma double cab
    "car_delivery": (5.59, 2.06, 2.54),           # Ford Transit, medium roof
}
for _car in ("sedan", "hatchback-sports", "suv", "van", "truck", "delivery"):
    _name = f"car_{_car.replace('-', '_')}"
    ASSETS[_name] = {
        "source": "kenney", "kit": "car-kit", "file": f"Models/GLB format/{_car}.glb",
        "cls": "car", "size_m": CAR_SIZE_M[_name], "turn_deg": 90.0}


@dataclass
class Primitive:
    verts: np.ndarray                 # (n, 3) meters, Z up, base at z = 0
    faces: np.ndarray                 # (m, 3)
    uv: np.ndarray | None             # (n, 2), origin bottom-left
    color: tuple[float, float, float]
    image: bytes | None = None        # JPEG, or PNG when `alpha`
    alpha: bool = False               # the image's alpha channel cuts the shape out (leaves)


@dataclass
class Asset:
    name: str
    cls: str
    prims: list[Primitive] = field(default_factory=list)
    meta: dict = field(default_factory=dict)

    @property
    def triangles(self) -> int:
        return sum(len(p.faces) for p in self.prims)

    @property
    def textured(self) -> bool:
        """Whether the scan still carries its own photograph.

        A model over `max_tris` is simplified, and simplifying drops the texture
        coordinates, so what is left is the texture's average colour. That is fine for a
        parked car; for a plant it is a smooth pale blob, and `vegetation.py` uses the
        species-shaped procedural plant instead."""
        return any(p.image is not None for p in self.prims)

    @property
    def size(self) -> np.ndarray:
        pts = np.vstack([p.verts for p in self.prims])
        return pts.max(axis=0) - pts.min(axis=0)

    def save(self, folder: Path) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        arrays = {}
        for i, p in enumerate(self.prims):
            arrays[f"v{i}"] = p.verts.astype(np.float32)
            arrays[f"f{i}"] = p.faces.astype(np.int32)
            arrays[f"c{i}"] = np.asarray(p.color, dtype=np.float32)
            arrays[f"a{i}"] = np.asarray(p.alpha)
            if p.uv is not None:
                arrays[f"uv{i}"] = p.uv.astype(np.float32)
            if p.image is not None:
                arrays[f"img{i}"] = np.frombuffer(p.image, dtype=np.uint8)
        np.savez_compressed(folder / f"{self.name}.npz", **arrays)
        (folder / f"{self.name}.json").write_text(json.dumps(
            {"name": self.name, "cls": self.cls, "prims": len(self.prims), **self.meta},
            indent=1))

    @classmethod
    def load(cls, folder: Path, name: str) -> Asset | None:
        if not (folder / f"{name}.npz").exists() or not (folder / f"{name}.json").exists():
            return None
        meta = json.loads((folder / f"{name}.json").read_text())
        data = np.load(folder / f"{name}.npz")
        prims = []
        for i in range(int(meta["prims"])):
            prims.append(Primitive(
                data[f"v{i}"].astype(float), data[f"f{i}"].astype(np.int64),
                data[f"uv{i}"].astype(float) if f"uv{i}" in data else None,
                tuple(float(v) for v in data[f"c{i}"]),
                data[f"img{i}"].tobytes() if f"img{i}" in data else None,
                bool(data[f"a{i}"]) if f"a{i}" in data else False))
        return cls(name, meta["cls"], prims, {k: v for k, v in meta.items()
                                              if k not in ("name", "cls", "prims")})


@dataclass
class Instance:
    asset: str
    group: str
    x: float
    y: float
    z: float
    yaw: float = 0.0
    scale: float | tuple = 1.0       # one number, or (sx, sy, sz) for a model stretched to fit


def of_class(library: dict, cls: str) -> list:
    """Every loaded model with that semantic class, in a stable order."""
    return [library[name] for name in sorted(library) if library[name].cls == cls]


SPLIT_MAX_TRIS = 150_000        # above this a scan is one big specimen, not a tray of them


def split_specimens(asset: Asset, gap_frac: float = 0.03,
                    min_share: float = 0.02) -> list[Asset]:
    """One Asset per plant in a scan that holds several.

    Poly Haven photographs plants a tray at a time: `shrub_02` is five shrubs in a row,
    `fern_02` four ferns in a square. Placed whole, one "bush" is five bushes, and scaling
    the tray's own height to the height the survey gives a plant multiplies its width by the
    same factor — a 1.5 m ti plant came out about 9 m across, wide enough to swallow the
    rover's camera.

    Pieces are grouped when their footprints are within `gap_frac` of the scan's width of
    each other, which separates trays laid out with air between them and leaves a single
    specimen alone. A group holding less than `min_share` of the triangles is dropped as
    debris. Returns [asset] unchanged when it does not split."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components

    pieces = []                       # (prim index, vertex ids, face ids, xy bounds)
    for pi, prim in enumerate(asset.prims):
        n = len(prim.verts)
        f = prim.faces
        rows = np.r_[f[:, 0], f[:, 1], f[:, 2]]
        cols = np.r_[f[:, 1], f[:, 2], f[:, 0]]
        g = coo_matrix((np.ones(len(rows)), (rows, cols)), shape=(n, n))
        count, label = connected_components(g, directed=False)
        for k in range(count):
            vs = np.flatnonzero(label == k)
            fs = np.flatnonzero(label[f[:, 0]] == k)
            if not len(fs):
                continue
            xy = prim.verts[vs][:, :2]
            pieces.append((pi, vs, fs, (xy[:, 0].min(), xy[:, 1].min(),
                                        xy[:, 0].max(), xy[:, 1].max())))
    if len(pieces) < 2:
        return [asset]

    # Join pieces whose footprints come within `eps` of each other. A grid of `eps` cells
    # proposes the pairs worth testing — a scanned tree is tens of thousands of separate
    # leaves, so testing every pair is out — and the exact overlap test decides.
    eps = max(gap_frac * float(max(asset.size[0], asset.size[1])), 1e-4)
    n = len(pieces)
    cells: dict = {}
    for i, (_, _, _, (x0, y0, x1, y1)) in enumerate(pieces):
        cx0, cy0 = int(np.floor((x0 - eps) / eps)), int(np.floor((y0 - eps) / eps))
        cx1, cy1 = int(np.floor((x1 + eps) / eps)), int(np.floor((y1 + eps) / eps))
        if (cx1 - cx0 + 1) * (cy1 - cy0 + 1) > 10_000:      # one sprawling piece: its centre
            cx0 = cx1 = (cx0 + cx1) // 2
            cy0 = cy1 = (cy0 + cy1) // 2
        for cx in range(cx0, cx1 + 1):
            for cy in range(cy0, cy1 + 1):
                cells.setdefault((cx, cy), []).append(i)
    pairs = set()
    for here in cells.values():
        if len(here) > 400:                 # that dense is one specimen, not a tray of them
            pairs.update((here[0], j) for j in here[1:])
            continue
        for a in range(len(here)):
            for b in range(a + 1, len(here)):
                pairs.add((here[a], here[b]))
    link_r, link_c = [], []
    for i, j in pairs:
        ax0, ay0, ax1, ay1 = pieces[i][3]
        bx0, by0, bx1, by1 = pieces[j][3]
        if ax0 - eps <= bx1 and bx0 - eps <= ax1 and ay0 - eps <= by1 and by0 - eps <= ay1:
            link_r.append(i)
            link_c.append(j)
    graph = coo_matrix((np.ones(len(link_r)), (link_r, link_c)), shape=(n, n))
    groups, which = connected_components(graph, directed=False)
    if groups < 2:
        return [asset]

    total = asset.triangles
    out = []
    for g in range(groups):
        members = [pieces[i] for i in range(n) if which[i] == g]
        if sum(len(m[2]) for m in members) < min_share * total:
            continue
        prims = []
        for pi, prim in enumerate(asset.prims):
            vs = np.unique(np.concatenate([m[1] for m in members if m[0] == pi] or [[]]))
            fs = np.unique(np.concatenate([m[2] for m in members if m[0] == pi] or [[]]))
            if not len(fs):
                continue
            vs = vs.astype(int)
            remap = np.full(len(prim.verts), -1, dtype=np.int64)
            remap[vs] = np.arange(len(vs))
            prims.append(Primitive(prim.verts[vs].copy(), remap[prim.faces[fs.astype(int)]],
                                   None if prim.uv is None else prim.uv[vs].copy(),
                                   prim.color, prim.image, prim.alpha))
        if not prims:
            continue
        pts = np.vstack([p.verts for p in prims])
        centre = np.r_[(pts[:, 0].min() + pts[:, 0].max()) / 2,
                       (pts[:, 1].min() + pts[:, 1].max()) / 2, pts[:, 2].min()]
        for p in prims:
            p.verts = p.verts - centre
        out.append(Asset(asset.name if not out else f"{asset.name}#{len(out) + 1}",
                         asset.cls, prims, {**asset.meta, "specimen": len(out) + 1,
                                            "of_specimens": None}))
    if len(out) < 2:
        return [asset]
    for a in out:
        a.meta["of_specimens"] = len(out)
    return out


def variants(library: dict, base: str) -> list:
    """The specimens a scan split into, newest naming first: `base`, `base#2`, ..."""
    if base in library:
        return [library[base]] + [library[k] for k in sorted(library)
                                  if k.startswith(f"{base}#")]
    return []


def _specimens(cache: Path, name: str) -> list[Asset]:
    """The specimens a scan was already split into, if the split has been done before."""
    first = Asset.load(cache, name)
    if first is None:
        return []
    got, k = [first], 2
    while (more := Asset.load(cache, f"{name}#{k}")) is not None:
        got.append(more)
        k += 1
    return got


def load_assets(folder: Path | None) -> dict[str, Asset]:
    """Every prepared model, with plant scans split into the specimens they hold.

    Splitting a scan takes a few seconds, so the result is kept beside it in `specimens/`
    and the work is done once. Delete that folder to redo it."""
    out: dict[str, Asset] = {}
    if folder is None or not folder.is_dir():
        return out
    cache = Path(folder) / "specimens"
    for name in ASSETS:
        done = _specimens(cache, name)
        if done:
            out.update({a.name: a for a in done})
            continue
        asset = Asset.load(folder, name)
        if asset is None:
            continue
        if asset.cls not in ("plant", "tree") or asset.triangles > SPLIT_MAX_TRIS:
            out[name] = asset
            continue
        parts = split_specimens(asset)
        out.update({a.name: a for a in parts})
        for a in parts:
            try:
                a.save(cache)            # so a scan that does not split is not retried either
            except OSError:
                pass
    return out


def from_trimesh(name: str, cls: str, meshes: list, max_tris: int | None = None,
                 texture_px: int = 512, meta: dict | None = None, scale: float = 1.0,
                 turn_deg: float = 0.0, size_m=None) -> Asset:
    """Prepare Y-up trimesh meshes: turn Z up, stand on z = 0, shrink textures.

    Over `max_tris` the model is simplified and painted with its texture's
    average colour, since simplifying drops texture coordinates. `size_m` fits the result
    to a real (length, width, height) in metres, axis by axis."""
    prims = []
    for mesh in meshes:
        verts = np.asarray(mesh.vertices, dtype=float)
        verts = np.c_[verts[:, 0], -verts[:, 2], verts[:, 1]]
        faces = np.asarray(mesh.faces)
        uv, color, image = None, (0.6, 0.6, 0.6), None
        material = getattr(mesh.visual, "material", None)
        tex = getattr(material, "baseColorTexture", None)
        factor = getattr(material, "baseColorFactor", None)
        if factor is not None:
            f = np.asarray(factor, dtype=float)
            color = tuple((f[:3] / (255.0 if f.max() > 1 else 1.0)).tolist())
        if tex is not None:
            rgb = tex.convert("RGB")
            if max_tris and len(faces) > max_tris:
                color = tuple((np.asarray(rgb.resize((32, 32)), dtype=float).reshape(-1, 3)
                               .mean(axis=0) / 255).tolist())
            else:
                rgb.thumbnail((texture_px, texture_px))
                buf = io.BytesIO()
                rgb.save(buf, "JPEG", quality=85)
                image, uv, color = buf.getvalue(), np.asarray(mesh.visual.uv, dtype=float), \
                    (1.0, 1.0, 1.0)
        if max_tris and len(faces) > max_tris:
            import trimesh

            slim = trimesh.Trimesh(verts, faces, process=False).simplify_quadric_decimation(
                face_count=max_tris)
            verts, faces, uv = np.asarray(slim.vertices), np.asarray(slim.faces), None
        prims.append(Primitive(verts, faces, uv, color, image))
    base = min(p.verts[:, 2].min() for p in prims)
    c, s = np.cos(np.radians(turn_deg)), np.sin(np.radians(turn_deg))
    for p in prims:
        p.verts[:, 2] -= base
        x, y = p.verts[:, 0].copy(), p.verts[:, 1].copy()
        p.verts[:, 0], p.verts[:, 1] = x * c - y * s, x * s + y * c     # face +X
        p.verts *= scale
    if size_m:
        # Fit the model to a real size, axis by axis. A kit model is drawn to look right,
        # not to measure right, and what the rover's camera has to recognise is the shape
        # the real thing makes.
        pts = np.vstack([p.verts for p in prims])
        span = np.maximum(pts.max(axis=0) - pts.min(axis=0), 1e-6)
        mid = (pts.max(axis=0) + pts.min(axis=0)) / 2
        mid[2] = pts[:, 2].min()
        factor = np.asarray(size_m, dtype=float) / span
        for p in prims:
            p.verts = (p.verts - mid) * factor + mid
    return Asset(name, cls, prims, meta or {})


def fetch_assets(folder: Path, force: bool = False, progress=print) -> dict:  # pragma: no cover
    """Download every asset in ASSETS and prepare it into `folder`."""
    import tempfile
    import time
    import urllib.request

    import trimesh

    def get(url: str) -> bytes:
        req = urllib.request.Request(url, headers={"User-Agent": "campus-rover/0.1"})
        for attempt in range(5):
            try:
                with urllib.request.urlopen(req, timeout=90) as resp:
                    return resp.read()
            except OSError:
                if attempt == 4:
                    raise
                time.sleep(2 + 2 * attempt)
        raise RuntimeError("unreachable")

    def kenney_kit(slug: str) -> Path:
        """Download one free Kenney kit the way its own page does: read the page, ask
        for the signed link with that page as referrer, then fetch the zip."""
        import http.cookiejar
        import re
        import zipfile

        target = Path(tempfile.mkdtemp()) / slug
        agent = {"User-Agent": "Mozilla/5.0 campus-rover/0.1 (student research)"}
        opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        page = f"https://kenney.nl/assets/{slug}"
        html = opener.open(urllib.request.Request(page, headers=agent), timeout=60).read()
        html = html.decode("utf8", "ignore")
        if "CC0" not in html:
            raise RuntimeError(f"{page} no longer says CC0; check the licence")
        ident = re.search(r"data-download-id=['\"]?([A-Za-z0-9_-]+)", html).group(1)
        link = json.load(opener.open(urllib.request.Request(
            f"https://kenney.nl/download-link/{ident}", headers={**agent, "Referer": page}),
            timeout=60))["url"]
        data = opener.open(urllib.request.Request(link, headers={**agent, "Referer": page}),
                           timeout=300).read()
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            for member in z.namelist():
                if member.startswith("Models/GLB format/"):
                    z.extract(member, target)
        return target

    def leaf_texture(pid: str, diff: str, alpha: str, crop=None) -> bytes:
        """Diffuse + alpha map combined into one RGBA PNG: the cut-out leaf card."""
        from PIL import Image

        files = json.loads(get(f"https://api.polyhaven.com/files/{pid}"))
        res = "1k" if "1k" in files[diff] else sorted(files[diff])[0]

        def one(key: str):
            entry = files[key][res]
            fmt = "png" if "png" in entry else sorted(entry)[0]
            return Image.open(io.BytesIO(get(entry[fmt]["url"])))

        rgb = one(diff).convert("RGB")
        a = one(alpha).convert("L").resize(rgb.size)
        rgba = rgb.copy()
        rgba.putalpha(a)
        if crop:
            w, h = rgba.size
            rgba = rgba.crop((int(crop[0] * w), int(crop[1] * h),
                              int(crop[2] * w), int(crop[3] * h)))
        rgba.thumbnail((1024, 1024))
        buf = io.BytesIO()
        rgba.save(buf, "PNG", optimize=True)
        return buf.getvalue()

    for kind, (pid, diff, alpha, crop) in LEAF_TEXTURES.items():
        out = folder / f"leaf_{kind}.png"
        if out.exists() and not force:
            continue
        folder.mkdir(parents=True, exist_ok=True)
        out.write_bytes(leaf_texture(pid, diff, alpha, crop))
        (folder / f"leaf_{kind}.json").write_text(json.dumps(
            {"kind": kind, "source": f"https://polyhaven.com/a/{pid}", "licence": "CC0",
             "maps": [diff, alpha]}, indent=1))
        progress(f"leaf_{kind:<16}{out.stat().st_size // 1024:>5} kB  <- {pid} (CC0)")

    done, kits = {}, {}
    said_people = False
    for name, spec in ASSETS.items():
        if (folder / f"{name}.npz").exists() and not force:
            continue
        if spec["source"] == "rocketbox":
            if not said_people:
                progress("people: run `campus-rover fetch-people` (Rocketbox checkout + bpy)")
                said_people = True
            continue
        if spec["source"] == "kenney":
            if spec["kit"] not in kits:
                kits[spec["kit"]] = kenney_kit(spec["kit"])
            scene = trimesh.load(kits[spec["kit"]] / spec["file"])
            asset = from_trimesh(name, spec["cls"], list(scene.dump(concatenate=False)),
                                 scale=spec.get("scale", 1.0),
                                 turn_deg=spec.get("turn_deg", 0.0),
                                 size_m=spec.get("size_m"), meta={
                "source": f"https://kenney.nl/assets/{spec['kit']}", "licence": "CC0",
                "authors": ["Kenney"], "note": "low-poly shape, fitted to a real size",
                "size_m": list(spec["size_m"]) if spec.get("size_m") else None})
            asset.save(folder)
            done[name] = asset.triangles
            progress(f"{name:<22}{asset.triangles:>6} triangles, "
                     f"{'x'.join(f'{v:.2f}' for v in asset.size)} m  <- Kenney {spec['kit']} (CC0)")
            continue
        pid = spec["id"]
        info = json.loads(get(f"https://api.polyhaven.com/info/{pid}"))
        files = json.loads(get(f"https://api.polyhaven.com/files/{pid}"))["gltf"]["1k"]["gltf"]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "textures").mkdir()
            (root / f"{pid}.gltf").write_bytes(get(files["url"]))
            for rel, inc in files["include"].items():
                (root / rel).write_bytes(get(inc["url"]))
            scene = trimesh.load(root / f"{pid}.gltf")
            meshes = scene.dump(concatenate=False) if hasattr(scene, "dump") else [scene]
            asset = from_trimesh(name, spec["cls"], list(meshes), spec.get("max_tris"), meta={
                "source": f"https://polyhaven.com/a/{pid}", "licence": "CC0",
                "authors": sorted((info.get("authors") or {}).keys()),
                **{k: spec[k] for k in ("stands_for", "match", "note") if k in spec}})
        asset.save(folder)
        done[name] = asset.triangles
        progress(f"{name:<14}{asset.triangles:>7} triangles, "
                 f"{'x'.join(f'{v:.2f}' for v in asset.size)} m  <- {pid} (CC0)")
    return done
