"""Assemble the 3D training world for a site and write it out.

    static world  = terrain (road / walkway / grass) + buildings + trees + props
    agents        = people, bikes, vehicles, animals for one scenario (separate file)

Outputs: `world.glb` (browser viewer, Blender) and `world.usdc` (Isaac Sim), plus the
same pair for the agents. Every mesh carries a semantic class.

With lidar the terrain and building shapes are measured. Without it (the demo
campus) the world is flat, buildings are boxes, and walkways are painted from
the walkway graph, so the same code runs offline in tests.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field, replace
from functools import cache
from pathlib import Path

import numpy as np

from . import dressing, palms
from .beds import Beds, tree_reach
from .buildgen import generate_building
from .curbs import Sides
from .fronts import build as build_fronts
from .furniture import (
    ahu,
    bike_repair_station,
    cafe_set,
    drum_lamp,
    hall_table,
    picnic_table,
    shoebox_lamp,
    slat_bench,
    slotted_trash_can,
)
from .innercourt import hall_seats
from .lidar import Rasters, fill_holes
from .massing import Massing, box_massing, building_massing
from .meshkit import Scene, crease, stable_seed
from .monuments import SURVEYED_HEADING, monument_for
from .overture import ROAD_WIDTH_M
from .physics import MODEL_COLLISION, collision_for, collision_stats
from .style import Style, background_style, load_styles, slug, unmatched, unverified_style
from .twin.into_world import add_to_scene as add_twin_to_scene
from .twin.into_world import built as twin_built
from .undercroft import find_undercrofts, raise_ground
from .vegetation import (
    PALMS,
    archetype_for,
    kind_for,
    place_ground_cover,
    place_tree,
    plant_kind,
)

GRASS, WALKWAY, ROAD = 0, 1, 2
SURFACE_NAMES = {GRASS: "grass", WALKWAY: "walkway", ROAD: "road"}
SURFACE_COLORS = {"grass": (0.33, 0.47, 0.22), "walkway": (0.70, 0.68, 0.63),
                  "road": (0.20, 0.20, 0.21)}
SURFACE_TEXTURES = {"grass": "grass", "walkway": "concrete", "road": "asphalt"}
INDOOR_PROPS = {"vending_machine", "water_refill"}
# What stands in a planting bed, read off UH's photos of the foot of Holmes Hall, Campus Center
# and Architecture, where UH's survey names nothing in it.
BED_MIX = {"ti": 0.35, "fern": 0.3, "grass": 0.25, "bush": 0.1}
# What the lidar finds standing in a bed is nearly always a clipped hedge along the foot of a
# building: UH photos 1024_01, 1049_02, 1068_02, 1103A_01, 1126_01 and 1172_01, and UH Campus
# Environments' of Dean and Crawford Halls.
HEDGE_MIX = {"bush": 0.82, "ti": 0.07, "fern": 0.07, "grass": 0.04}
HEDGE_WIDE_M = 1.3          # a plant a square metre closes up into one hedge
SCAN_WITHIN_M = 18.0        # of a route: past it a scanned plant is one drawn here instead


@dataclass
class WorldConfig:
    """The `world:` block of site.yaml."""

    landmarks: list[str] = field(default_factory=list)   # corridor = box around these
    pad_m: float = 150.0
    rasters: str | None = None          # lidar grids (.npz), relative to the site folder
    segments: str | None = None         # road/path segments (.json), relative to the site
    background_buildings: str | None = None   # extra footprints (.json) for off-campus buildings
    lidar_tiles: list[str] = field(default_factory=list)   # LAZ tile URLs covering the corridor
    vertical_shift_m: float = 0.0       # added to lidar heights to match official contours
    # Added to lidar positions, east and north, to lay them on the site's own survey
    # (`campus-rover check-lidar` measures it).
    horizontal_shift_m: list = field(default_factory=lambda: [0.0, 0.0])
    open_data: str | None = None        # folder of official open data (see opendata.py)
    landcover: dict | None = None       # surveyed ground polygons: file, field, classes
    assets: str | None = "cache/assets"  # prepared free models (campus-rover fetch-assets)
    light_poles: dict | None = None     # surveyed pole points: file, status_field, keep
    floor_plans: str | None = None      # URL of per-building floor-plan PDFs, with {number}
    plans: str | None = "cache/plans"   # registered floor-plan layouts (campus-rover build-plans)
    ground_lines: dict | None = None    # painted lines: file, colour_field, categories
    fences: dict | None = None          # fence and gate lines: file, type_field
    accessible_stalls: str | None = None   # surveyed accessible parking points (geojson)
    crossings: str | None = None        # crossings found by build-walknet (json)
    paving: str | None = None           # paving regions read from photos (yaml)
    plantings: str | None = None        # planted rows read from photos (yaml)
    # The city's published 3D building layer (Esri i3s): surveyed roof type and height.
    # URL of its `layers/0`; `campus-rover fetch-roofs` reads it into city_roofs.
    city_scene_layer: str | None = None
    city_roofs: str | None = None       # what fetch-roofs cached, relative to the site
    lidar_res: float = 0.5
    terrain_res: float = 1.0
    asphalt_max: float = 5500.0         # ground brightness below this = asphalt
    paved_max: float = 13500.0          # below this = paved, above = grass
    # The lidar grids over every campus building, for `campus=True` (built by `read-plans`).
    campus_rasters: str = "cache/twin/lidar_campus.npz"
    styles: str = "buildings"
    # Use the buildings `build-twin` made from UH's floor plans, where it made one.
    # Off gives the older generated massing, which is what demo_campus has.
    use_twin: bool = True
    tier_a_m: float = 45.0              # buildings this close to the route are tier A
    tier_b_m: float = 120.0

    @classmethod
    def from_site(cls, site) -> WorldConfig:
        data = dict(site.raw.get("world") or {})
        unknown = set(data) - set(cls.__dataclass_fields__)
        if unknown:
            raise ValueError(f"site.yaml world: unknown fields {sorted(unknown)}")
        return cls(**data)

    def lidar(self, path) -> Rasters:
        """Lidar grids on the site's own survey: moved over the ground, then up or down."""
        rasters = Rasters.load(path)
        rasters.shift_xy(*self.horizontal_shift_m)
        if self.vertical_shift_m:
            rasters.shift_z(self.vertical_shift_m)
        return rasters


def curb_file(rasters_path) -> Path:
    """Where `read-curbs` keeps the levels at the road edges for one set of lidar grids."""
    p = Path(rasters_path)
    return p.with_name(p.stem.replace("rasters", "curbs").replace("lidar", "curbs") + ".npz")


def bed_file(rasters_path) -> Path:
    """Where `read-beds` keeps what grows in the planting beds, for one set of lidar grids."""
    return curb_file(rasters_path).with_name(curb_file(rasters_path).name.replace("curbs", "beds"))


# ---- geometry inputs ---------------------------------------------------------------


def reviewed_footprints(root) -> list[dict]:
    """`footprints.yaml`: nameless footprints somebody has looked at, each with its source."""
    import yaml

    path = root / "footprints.yaml"
    rows = (yaml.safe_load(path.read_text()) or {}).get("footprints", []) if path.exists() else []
    for v in rows:
        if len(v.get("at") or []) != 2 or not v.get("source") \
                or sum(bool(v.get(k)) for k in ("not_a_building", "part_of", "sheet")) != 1:
            raise ValueError(f"{path}: each footprint needs `at`, a `source` and one of "
                             f"`not_a_building`, `part_of` and `sheet`: {v}")
    return rows


def is_group_outline(poly, others) -> bool:
    """Is this footprint a line drawn round several buildings that are already there?"""
    return sum(q.intersection(poly).area > 0.8 * q.area for q in others if q.area > 20) >= 2


def _slab_share(uh_slabs, poly) -> float:
    """How much of a footprint UH's own survey covers with a building slab.

    A city or OSM footprint that UH's map does not name is either one of UH's buildings
    nobody has photographed, or a neighbour's. Only UH's survey can tell them apart, and the
    answer decides what the explorer asks: of the 59 unnamed footprints in the UH corridor,
    7 sit on a surveyed slab and 52 do not.
    """
    tree, slabs = uh_slabs
    area = sum(poly.intersection(slabs[int(i)]).area for i in tree.query(poly))
    return round(area / max(poly.area, 1e-9), 3)


def building_polygon(building):
    from shapely.geometry import Polygon

    poly = Polygon(building.rings[0], building.rings[1:])
    return poly if poly.is_valid else poly.buffer(0)


def corridor_bbox(site, model, cfg: WorldConfig) -> tuple[float, float, float, float]:
    """Box around the named landmark buildings (or the whole model), padded."""
    polys = []
    for key in cfg.landmarks:
        b = model.find_building(site.landmarks[key].get("building", key))
        if b is not None:
            polys.append(building_polygon(b))
    if not polys:
        x0, y0, x1, y1 = model.bounds()
    else:
        bounds = np.array([p.bounds for p in polys])
        x0, y0 = bounds[:, 0].min(), bounds[:, 1].min()
        x1, y1 = bounds[:, 2].max(), bounds[:, 3].max()
    return (x0 - cfg.pad_m, y0 - cfg.pad_m, x1 + cfg.pad_m, y1 + cfg.pad_m)


def campus_bbox(model, pad: float = 60.0) -> tuple[float, float, float, float]:
    """Box around every mapped building, the same one `twin.terrain` grids the lidar over."""
    b = np.array([building_polygon(b).bounds for b in model.buildings])
    return (float(b[:, 0].min() - pad), float(b[:, 1].min() - pad),
            float(b[:, 2].max() + pad), float(b[:, 3].max() + pad))


def flat_rasters(bbox, res: float = 0.5) -> Rasters:
    """Stand-in grids for a site without lidar: flat ground, no roofs."""
    cols = int(math.ceil((bbox[2] - bbox[0]) / res))
    rows = int(math.ceil((bbox[3] - bbox[1]) / res))
    nan = np.full((rows, cols), np.nan)
    return Rasters(bbox[0], bbox[1], res, np.zeros((rows, cols)), nan.copy(), nan.copy(),
                   np.full((rows, cols), np.inf), np.zeros((rows, cols), dtype=np.uint16))


def paint_lines(rasters: Rasters, lines: list[tuple[list, float]]) -> np.ndarray:
    """Boolean grid: True within width/2 of any line. lines = [(coords, width_m)]."""
    from PIL import Image, ImageDraw

    rows, cols = rasters.shape
    img = Image.new("L", (cols, rows), 0)
    draw = ImageDraw.Draw(img)
    for coords, width in lines:
        px = [((x - rasters.x0) / rasters.res, (y - rasters.y0) / rasters.res) for x, y in coords]
        if len(px) >= 2:
            draw.line(px, fill=255, width=max(1, round(width / rasters.res)), joint="curve")
    return np.asarray(img) > 0


def classify_surface(rasters: Rasters, cfg: WorldConfig, road_lines, walk_lines) -> np.ndarray:
    """Per-cell ground class: grass, walkway or road.

    With lidar, brightness decides: asphalt is dark, concrete is medium and
    grass is bright in the laser's near-infrared. Mapped roads tell road from
    walkway. Without lidar, mapped lines are simply painted on grass.
    """
    from scipy import ndimage

    roads = paint_lines(rasters, road_lines)
    if not np.isfinite(rasters.intensity).any():       # no lidar
        out = np.full(rasters.shape, GRASS, dtype=np.uint8)
        out[paint_lines(rasters, walk_lines)] = WALKWAY
        out[roads] = ROAD
        return out
    bright = ndimage.median_filter(rasters.intensity, size=3)
    paved = bright < cfg.paved_max
    out = np.full(rasters.shape, GRASS, dtype=np.uint8)
    out[paved] = WALKWAY
    out[(paved & roads) | (bright < cfg.asphalt_max)] = ROAD
    return ndimage.median_filter(out, size=5)


# ---- scene pieces ------------------------------------------------------------------


def load_landcover(path: Path, cfg: dict) -> list[tuple[object, str, str | None]]:
    """Land-cover features -> [(polygon, semantic class, paint colour or None)]."""
    from shapely.geometry import shape as to_shape

    classes = cfg.get("classes") or {}
    out = []
    for f in json.loads(path.read_text()):
        props = f.get("properties") or {}
        cls = classes.get(str(props.get(cfg.get("field", "class"))))
        if cls is None or not f.get("geometry"):
            continue
        geom = to_shape(f["geometry"])
        geom = geom if geom.is_valid else geom.buffer(0)
        paint = str(props.get(cfg.get("paint_field", "")) or "").split(" ")[0].lower() or None
        if not geom.is_empty:
            out.append((geom, cls, paint))
    return out


def load_fences(path: Path, cfg: dict) -> list[tuple[list, str]]:
    """Fence and gate lines -> [(coords, type)]."""
    out = []
    for f in json.loads(path.read_text()):
        kind = str((f.get("properties") or {}).get(cfg.get("type_field", "ESRI_TYPE")))
        geom = f.get("geometry") or {}
        parts = geom.get("coordinates") or []
        if geom.get("type") == "LineString":
            parts = [parts]
        out += [([(float(p[0]), float(p[1])) for p in part], kind) for part in parts]
    return out


def fence_polygons(site, cfg: WorldConfig, half_width_m: float = 0.15):
    """Fences (not gates) as thin polygons, for the network and the traversability labels:
    [(polygon, "fence", None)]. Gates stay open: they are the places a fence can be passed."""
    from shapely.geometry import LineString

    fence_cfg = cfg.fences or {}
    path = site.root / fence_cfg.get("file", "") if fence_cfg else None
    if not path or not path.exists():
        return []
    return [(LineString(c).buffer(half_width_m, cap_style="flat"), "fence", None)
            for c, kind in load_fences(path, fence_cfg) if kind != "Gate" and len(c) >= 2]


def load_ground_lines(path: Path, cfg: dict) -> list[tuple[list, str]]:
    keep = set(cfg.get("categories") or [])
    out = []
    for f in json.loads(path.read_text()):
        props, geom = f.get("properties") or {}, f.get("geometry") or {}
        if keep and props.get(cfg.get("category_field", "")) not in keep:
            continue
        colour = str(props.get(cfg.get("colour_field", "")) or "white").lower()
        parts = geom.get("coordinates") or []
        if geom.get("type") == "LineString":
            parts = [parts]
        for part in parts:
            out.append(([(float(p[0]), float(p[1])) for p in part],
                        colour if colour != "none" else "white"))
    return out


def add_terrain(scene: Scene, rasters: Rasters, surface: np.ndarray, res: float,
                skip: np.ndarray | None = None) -> None:
    """Terrain mesh from the grids. Cells where `skip` is True are left out (they
    are covered by surveyed ground polygons)."""
    step = max(1, round(res / rasters.res))
    dtm = rasters.dtm
    rows, cols = dtm.shape
    rs = np.arange(0, rows, step)
    cs = np.arange(0, cols, step)
    # Vertex heights: the cell under each grid node.
    z = dtm[np.ix_(rs, cs)]
    gx, gy = np.meshgrid(rasters.x0 + cs * rasters.res, rasters.y0 + rs * rasters.res)
    verts = np.c_[gx.ravel(), gy.ravel(), z.ravel()]
    n_r, n_c = len(rs), len(cs)
    cell_class = surface[np.ix_(rs[:-1] + step // 2, cs[:-1] + step // 2)].astype(int)
    if skip is not None:
        cell_class[skip[np.ix_(rs[:-1] + step // 2, cs[:-1] + step // 2)]] = -1
    r, c = np.meshgrid(np.arange(n_r - 1), np.arange(n_c - 1), indexing="ij")
    a = (r * n_c + c).ravel()
    b, d, e = a + 1, a + n_c, a + n_c + 1
    flat_class = cell_class.ravel()
    for code, name in SURFACE_NAMES.items():
        pick = flat_class == code
        if not pick.any():
            continue
        faces = np.r_[np.c_[a[pick], b[pick], e[pick]], np.c_[a[pick], e[pick], d[pick]]]
        used, remap = np.unique(faces, return_inverse=True)
        mat = scene.material(name, SURFACE_COLORS[name], roughness=1.0,
                             texture=SURFACE_TEXTURES[name])
        scene.mesh("terrain", name, mat).add(verts[used], remap.reshape(-1, 3))


BED_STEP_M, BED_DROP_M = 2.0, 0.15


def add_bed(scene: Scene, rasters: Rasters, within: np.ndarray | None = None) -> None:
    """Dark earth just under everything the ground is made of.

    Surveyed paving, curbs and lawns are separate pieces that meet edge to edge, and between
    two of them there is now and then a hairline: from the path it was a row of bright dots,
    the sky seen through the ground. Real joints are dark because there is earth in them. Each
    corner takes the lowest ground round it, so the bed never shows above a surface."""
    from scipy.ndimage import minimum_filter

    from .surroundings import CLASS, slim

    step = max(1, round(BED_STEP_M / rasters.res))
    low = minimum_filter(np.where(np.isfinite(rasters.dtm), rasters.dtm, np.inf),
                         size=2 * step + 1)
    rs, cs = np.arange(0, low.shape[0], step), np.arange(0, low.shape[1], step)
    if len(rs) < 2 or len(cs) < 2:
        return
    z = low[np.ix_(rs, cs)] - BED_DROP_M
    gx, gy = np.meshgrid(rasters.x0 + (cs + 0.5) * rasters.res,
                         rasters.y0 + (rs + 0.5) * rasters.res)
    at = np.arange(z.size).reshape(z.shape)
    good = np.isfinite(z)
    keep = good[:-1, :-1] & good[1:, :-1] & good[:-1, 1:] & good[1:, 1:]
    if within is not None:
        w = within[np.ix_(rs, cs)]
        keep &= w[:-1, :-1] & w[1:, :-1] & w[:-1, 1:] & w[1:, 1:]
    a, b, c, d = at[:-1, :-1][keep], at[:-1, 1:][keep], at[1:, :-1][keep], at[1:, 1:][keep]
    faces = np.r_[np.c_[a, b, d], np.c_[a, d, c]]
    used, faces = np.unique(faces, return_inverse=True)
    if not len(used):
        return
    verts = np.c_[gx.ravel(), gy.ravel(), z.ravel()][used]
    verts, faces = slim(verts, faces.reshape(-1, 3), max(len(faces) // 6, 200))
    earth = scene.material("bed_earth", (0.035, 0.032, 0.028), roughness=1.0)
    scene.mesh("terrain", CLASS, earth).add(verts, faces)


def add_tree(scene: Scene, x, y, z, height, radius, trunk_d, family: str, habit: str,
             seed: int, max_detail: int = 2) -> None:
    bark = scene.material("bark", (0.45, 0.36, 0.27), texture="bark")
    greens = [(0.20, 0.44, 0.17), (0.27, 0.51, 0.20), (0.16, 0.37, 0.18), (0.34, 0.54, 0.22)]
    leaves = scene.material(f"leaves_{seed % 4}", greens[seed % 4], texture="grass",
                            tint=True)
    trunk = scene.mesh("trees", "tree", bark)
    crown = scene.mesh("trees", "tree", leaves)
    if "arecaceae" in family.lower() or "palm" in habit.lower():
        trunk.cylinder((x, y, z), 0.16, height * 0.9, segments=7, top_radius=0.11)
        top = z + height * 0.9
        reach = min(max(radius, 1.8), 3.2)
        for i in range(8):                       # drooping fronds, visible from both sides
            a = 2 * math.pi * i / 8 + seed
            ca, sa = math.cos(a), math.sin(a)
            side = (-sa * 0.35, ca * 0.35)
            p0 = (x + side[0], y + side[1], top)
            p1 = (x - side[0], y - side[1], top)
            mid = (x + ca * reach * 0.6, y + sa * reach * 0.6, top + 0.5)
            tip = (x + ca * reach, y + sa * reach, top - 0.9)
            crown.add([p0, p1, mid, tip], [[0, 1, 2], [1, 0, 2], [0, 2, 3], [2, 0, 3],
                                           [1, 3, 2], [3, 1, 2]])
        crown.blob((x, y, top), (0.5, 0.5, 0.45), seed=seed, wobble=0.05)
        return
    if height < 2.6 or "shrub" in habit.lower():
        r = max(min(radius, 1.6), 0.5)
        crown.blob((x, y, z + max(height, 1.0) * 0.5), (r, r, max(height, 1.0) * 0.55), seed=seed)
        return
    trunk_h = height * 0.45
    trunk.cylinder((x, y, z), min(max(trunk_d / 2, 0.09), 0.9), trunk_h + 0.4, segments=8,
                   top_radius=min(max(trunk_d / 2, 0.09), 0.9) * 0.7)
    crown.blob((x, y, z + trunk_h + (height - trunk_h) * 0.5),
               (radius, radius, (height - trunk_h) * 0.55), seed=seed,
               detail=min(2 if radius > 5 else 1, max_detail), wobble=0.14)


PROP_SHAPES = {
    # class: (colour, [(dx, dy, z, sx, sy, sz), ...]) boxes in the prop's own frame
    "bench": ((0.45, 0.32, 0.2), [(0, 0, 0.4, 1.6, 0.45, 0.07), (0, -0.2, 0.47, 1.6, 0.06, 0.45),
                                  (0.7, 0, 0, 0.08, 0.4, 0.4), (-0.7, 0, 0, 0.08, 0.4, 0.4)]),
    "emergency_call_box": ((0.1, 0.25, 0.7), [(0, 0, 0, 0.3, 0.3, 2.7),
                                              (0, 0, 2.7, 0.2, 0.2, 0.25)]),
    "bike_share_dock": ((0.1, 0.55, 0.6), [
        (0, 0, 0, 5.0, 0.5, 0.25), (-2.2, 0, 0, 0.45, 0.35, 1.9)]),
    "ev_charger": ((0.9, 0.9, 0.9), [(0, 0, 0, 0.4, 0.3, 1.5)]),
    "mailbox": ((0.1, 0.2, 0.55), [(0, 0, 0, 0.55, 0.55, 1.25)]),
    "bulletin_board": ((0.35, 0.25, 0.15), [
        (0, 0, 0.7, 1.6, 0.12, 1.3), (-0.7, 0, 0, 0.1, 0.1, 0.7), (0.7, 0, 0, 0.1, 0.1, 0.7)]),
    "art_piece": ((0.5, 0.42, 0.3), [(0, 0, 0, 1.0, 1.0, 0.4), (0, 0, 0.4, 0.5, 0.5, 1.8)]),
}
PROP_CYLINDERS = {"trash_can": ((0.3, 0.3, 0.32), 0.28, 0.95),
                  "recycling_bin": ((0.1, 0.35, 0.65), 0.28, 0.95)}


def add_prop(scene: Scene, cls: str, x, y, z, yaw: float) -> bool:
    if cls in PROP_CYLINDERS:
        color, radius, height = PROP_CYLINDERS[cls]
        scene.mesh("props", cls, scene.material(f"prop_{cls}", color)).cylinder(
            (x, y, z), radius, height, segments=10)
        return True
    if cls not in PROP_SHAPES:
        return False
    color, boxes = PROP_SHAPES[cls]
    mesh = scene.mesh("props", cls, scene.material(f"prop_{cls}", color))
    c, s = math.cos(yaw), math.sin(yaw)
    for dx, dy, dz, sx, sy, sz in boxes:
        mesh.box((x + dx * c - dy * s, y + dx * s + dy * c, z + dz), (sx, sy, sz), yaw)
    return True


def _scan_name(library: dict, kind: str) -> str | None:
    """The scanned CC0 model used for this archetype, or None when it kept its procedural shape."""
    from .assets import stand_ins

    name = stand_ins().get(kind)
    return name if name and name in library else None


_seed = stable_seed            # the same arbitrary choice for the same place


# ---- build -------------------------------------------------------------------------


@dataclass
class World:
    scene: Scene
    agents: Scene | None
    rasters: Rasters
    surface: np.ndarray
    bbox: tuple[float, float, float, float]
    report: dict
    route: object = None            # the rover's routes, as lines in site meters


def building_tags_for(model, props) -> dict:
    """Every tag UH's overlays leave on this building, by whichever key each one uses.

    The housing and PV layers identify a building by its number; the LEED layer by the
    abbreviation printed on the map. A building answers to both.
    """
    out: dict = {}
    for key in (props.get("PROP_NUM"), props.get("ABBREV1"), props.get("ABBREV2")):
        if key:
            out.update(model.building_tags.get(str(key), {}))
    return out


def _height_agreement(diffs: list[float]) -> dict:
    """How our lidar building heights compare with the city's published ones.

    Same shape as `opendata.height_check`, which does this for footprint heights:
    a count, the median signed difference, the median absolute one, and the share
    within 3 m. A positive median means our lidar reads taller than the city.
    """
    if not diffs:
        return {"matched": 0}
    d = np.asarray(diffs, dtype=float)
    return {"matched": int(d.size),
            "median_diff_m": round(float(np.median(d)), 2),
            "median_abs_diff_m": round(float(np.median(np.abs(d))), 2),
            "within_3m": round(float((np.abs(d) <= 3.0).mean()), 2)}


def mapped_facts(bid, name, tier, props, poly, dist, style, tags=None, roof=None) -> dict:
    """What UH's own map says about a building, whatever built its geometry.

    Both paths -- the twin's facades from the floor plans, and the massing generator --
    write one row per building, and the explorer, the dataset and the Unity export all
    index that row. They record it here, together, so a key cannot be added to one and
    forgotten on the other.
    """
    c = poly.centroid
    return {
        "id": bid, "name": name, "tier": tier,
        "abbrev": props.get("ABBREV2") or props.get("ABBREV1"),
        "route_distance_m": None if dist is None else round(dist, 1),
        "year": _int(props.get("YEAR_BUILT")), "footprint_m2": round(poly.area),
        "number": props.get("PROP_NUM"), "sqft": _int(props.get("SQ_FT")),
        # What UH's own overlays say about this building: student or faculty housing,
        # whether its roof carries PV. The PV array itself is not drawn -- UH maps the
        # building, not the panels -- so this is a recorded fact, not geometry.
        "tags": dict(tags or {}),
        # What the city's 3D building layer surveyed: roof type, and its own height.
        # `restricted_parts` counts parts whose source licence we do not build from.
        "city_roof": dict(roof or {}),
        "centroid": [round(c.x, 1), round(c.y, 1)],
        "ring": [[round(x, 1), round(y, 1)] for x, y in poly.simplify(0.8).exterior.coords],
        # `walkway_under` travels with `corridors` because the page decides what runs under
        # a building from both: one is about the circulation above, the other about the
        # ground UH surveyed. Leaving it out would silently fall back to the corridors.
        "style": None if style is None else {
            "confidence": style.confidence, "corridors": style.corridors,
            "walkway_under": style.walkway_under,
            # which walls that photograph shows standing open, where it said; the page
            # only reads the ground from `walkway_under`, but the record is the sheet's
            "open_ground_faces": list(style.open_ground_faces or []),
            "windows": style.windows, "wall": style.wall,
            "notes": (style.notes or "")[:500], "sources": list(style.sources)},
    }


def build_world(site, scenario=None, route_key: str | None = None,
                progress=lambda msg: None, lite: bool = False,
                focus_m: float | None = None, campus: bool = False,
                alive: bool = False, plans: bool = True) -> World:
    """Build the world. `plans=False` never opens UH's floor plans or anything read off them, for
    a copy to share: UH asks that they are not passed on (`dressing.py`).

    `lite` makes a lighter copy for sharing: simpler tree crowns and no
    painted ground lines (the same ground, buildings and data). `focus_m` keeps only what lies
    within that many meters of the route: the page host's 64 MiB goes to the ground a rover
    drives on instead of far-away lawns. `campus` builds the whole campus and not only the
    corridor round the route's landmarks."""
    from shapely.geometry import LineString

    cfg = WorldConfig.from_site(site)
    if not plans:
        cfg = replace(cfg, use_twin=False, plans=None)
    model = site.load_model()
    if model is None:
        raise ValueError(f"site {site.name!r} has no layers.yaml, so there is nothing to build")
    try:
        graph = site.load_graph()
    except FileNotFoundError:
        graph = None
    bbox = campus_bbox(model) if campus else corridor_bbox(site, model, cfg)

    raster_path = site.root / cfg.rasters if cfg.rasters else None
    if campus and (site.root / cfg.campus_rasters).exists():
        raster_path = site.root / cfg.campus_rasters
    has_lidar = bool(raster_path and raster_path.exists())
    rasters = cfg.lidar(raster_path) if has_lidar else flat_rasters(bbox)
    if has_lidar:
        sides = Sides.load(curb_file(raster_path))
        # measured against these very grids: moved since, they say nothing
        if sides and abs(sides.x0 - rasters.x0) + abs(sides.y0 - rasters.y0) < 0.01:
            rasters.sides = sides
    bbox = rasters.bounds
    x0, y0, x1, y1 = bbox
    from .aerial import Aerial

    aerial = Aerial.load(site.root / "cache" / "aerial")
    if aerial is not None and not aerial.covers((x0 + x1) / 2, (y0 + y1) / 2):
        aerial = None
    roof_outlines: dict[str, object] = {}        # building group -> its footprint

    def inside(x, y, pad=0.0) -> bool:
        return x0 + pad <= x <= x1 - pad and y0 + pad <= y <= y1 - pad

    # The planned routes decide which buildings matter most: the one asked for, or every line
    # the owner drew for the rover.
    route_line, route_blocked, routes_xy = None, False, {}
    route_stretches: list[dict] = []
    route_keys = [route_key] if route_key else site.rover_routes
    if graph is not None and all(k in site.routes for k in route_keys):
        try:
            from shapely.geometry import MultiLineString

            from .planner import RoutePlanner, route_legs

            planner = RoutePlanner.from_site(site)
            # A building is reached anywhere along its walls. The least-blocked path says where
            # a rover cannot go; with no blocked stretch it is a route a rover can drive.
            for key in route_keys:
                xy = routes_xy.setdefault(key, [])
                for leg in route_legs(site, planner, site.routes[key]):
                    info = leg["info"]
                    if info is None:
                        route_stretches.append({"route": key, "leg": leg["ends"],
                                                "reason": leg["error"]})
                        continue
                    # Saying a route is not passable is not enough: the rule is to say why
                    # and where. Each stretch of the least-blocked path a rover cannot use
                    # goes into world.json, with the place to go and look.
                    for st in info["stretches"]:
                        route_stretches.append({"route": key, "leg": leg["ends"], **st})
                    part = [planner.graph.xy(n) for n in info["path"]]
                    xy += part if not xy else part[1:]
            route_blocked = bool(route_stretches)
            if route_blocked:
                progress("a route needs ground a rover cannot use; "
                         "showing the least-blocked path")
            lines = [xy for xy in routes_xy.values() if len(xy) >= 2]
            if lines:
                route_line = MultiLineString(lines) if len(lines) > 1 else LineString(lines[0])
        except Exception as e:   # a missing route must not block building the world
            progress(f"no route ({e}); every building is treated as background")

    focus = None
    if focus_m and route_line is not None:
        import shapely

        focus = route_line.buffer(focus_m)
        shapely.prepare(focus)
        inside_box = inside

        def inside(x, y, pad=0.0) -> bool:          # noqa: F811 - the box, narrowed to the focus
            return inside_box(x, y, pad) and bool(shapely.contains_xy(focus, x, y))

    segments = []
    if cfg.segments and (site.root / cfg.segments).exists():
        segments = json.loads((site.root / cfg.segments).read_text())
    road_lines = [(s["coords"], ROAD_WIDTH_M[s["class"]]) for s in segments
                  if s.get("class") in ROAD_WIDTH_M]
    walk_lines = []
    if graph is not None:
        walk_lines = [([graph.xy(u), graph.xy(v)], 3.0) for u, v, d in graph.g.edges(data=True)
                      if d.get("zone") != "roadside" and d.get("tier") != "candidate"]
        if not segments:
            road_lines = [([graph.xy(u), graph.xy(v)], 6.0)
                          for u, v, d in graph.g.edges(data=True) if d.get("zone") == "roadside"]

    progress("ground surfaces")
    surface = classify_surface(rasters, cfg, road_lines, walk_lines)
    scene = Scene(origin=((x0 + x1) / 2, (y0 + y1) / 2, float(np.nanmin(rasters.dtm))))
    scene.meta = {"site": site.name, "crs": site.crs, "bbox": [float(v) for v in bbox],
                  "lidar": has_lidar}
    ground_report, paved, stall_lines = {}, [], []
    covered = None
    planter_polys: list = []
    styles = load_styles(site.root / cfg.styles)
    if not plans:
        styles = {k: dressing.plain(s) for k, s in styles.items()}
    unused = unmatched(styles, [b.name for b in model.buildings],
                       [v.get("sheet") or v.get("part_of") for v in reviewed_footprints(site.root)])
    if unused:
        progress(f"sheets no building asks for: {', '.join(unused)}")
    crofts: list = []
    roofs = rasters
    # UH surveys its own buildings' slabs in the land-cover layer (SURFACE_TYPE "Buildings").
    # That is the only evidence available for whether a city or OSM footprint UH's map does
    # not name is one of UH's buildings at all, and it decides what the explorer asks about:
    # a UH building with no photograph is worth one, a neighbour's house is not.
    uh_slabs = None
    # UH's surveyed walking surface, for `openground`: where a photograph says a building's
    # ground floor is open but does not say which wall, this is what names the wall.
    walk_surface = None
    features: list = []
    if cfg.landcover and (site.root / cfg.landcover["file"]).exists():
        progress("ground detail: surfaces, curbs, stairs, walls")
        from .ground import add_landcover, add_painted_lines, coarse_grid

        features = load_landcover(site.root / cfg.landcover["file"], cfg.landcover)
        # Before any --focus clip: whether a footprint is UH's building does not depend on
        # how much of the campus this build happens to draw.
        from shapely.ops import unary_union as _union

        from .traversal import GROUND_SURFACES

        walking = [g for g, c, _ in features if c in GROUND_SURFACES]
        walk_surface = _union(walking) if walking else None
        slabs = [g for g, c, _ in features if c == "building_slab"]
        if slabs:
            from shapely.strtree import STRtree

            uh_slabs = (STRtree(slabs), slabs)
        if has_lidar:
            crofts = find_undercrofts([(slug(b.name or ""), building_polygon(b))
                                       for b in model.buildings], styles, features, rasters)
        # The roofs are measured over the ground the lidar saw, not over a terrace under them.
        roofs = replace(rasters)
        if crofts:
            moved = raise_ground(rasters, crofts)
            progress(f"terraces under buildings: {', '.join(c.building for c in crofts)}"
                     f" ({moved:,} ground cells put at their own level)")
        if focus is not None:
            features = [(g.intersection(focus), c, p) for g, c, p in features
                        if g.intersects(focus)]
            features = [f for f in features if not f[0].is_empty]
        from .arcade import without_seats

        features = without_seats(features, [s.fronts for s in styles.values() if s.fronts])
        planter_polys = [g for g, c, _ in features if c == "planter"]
        grid, covered = coarse_grid(features, rasters)
        surface = np.where(covered, grid, surface).astype(np.uint8)
        from .ground import apply_paving, load_ground_colors, load_paving

        paving = site.root / cfg.paving if cfg.paving else None
        paved = apply_paving(features, load_paving(paving))
        ground_colors = load_ground_colors(paving)
        tint_for = aerial and aerial.ground_tint(
            paved, lambda x, y: rasters.height_above_ground(x, y),
            [building_polygon(b) for b in model.buildings])
        ground_report = add_landcover(scene, paved, rasters, bbox, colors=ground_colors,
                                      crofts=crofts, tint_for=tint_for,
                                      tiers=[building_polygon(b) for b in model.buildings
                                             if slug(b.name or "") in styles
                                             and styles[slug(b.name or "")].tiers])
        if route_line is not None and ground_colors.get("grass"):
            from .meshkit import hex_to_linear
            from .turf import add_turf

            ground_report["turf"] = add_turf(
                scene, [g for g, c, paint in paved if c == "grass" and not paint], route_line,
                hex_to_linear(ground_colors["grass"]),
                tint=tint_for and tint_for("grass"),
                taken=[building_polygon(b) for b in model.buildings])
            progress(f"grass: {ground_report['turf']['patches']:,} patches along the routes")
        if ground_colors:
            ground_report["measured_colors"] = ground_colors
        shaded = ground_report.get("shaded") or {}
        if shaded:
            progress(("ground colour: the aerial photograph over " if aerial else
                      "ground shading: the lidar's own return strength over ")
                     + ", ".join(sorted(shaded)))
        rail_buildings = [building_polygon(b) for b in model.buildings
                          if any(k in (b.name or "").lower() for k in ("campus center",
                                                                       "architecture"))]
        from .ground import add_stair_rails

        ground_report["stair_rails"] = add_stair_rails(
            scene, [g for g, c, _ in features if c == "stairs"], rail_buildings, rasters, bbox)
        lines_cfg = cfg.ground_lines or {}
        if lines_cfg and (site.root / lines_cfg["file"]).exists():
            stall_lines = load_ground_lines(site.root / lines_cfg["file"], lines_cfg)
            if focus is not None:
                stall_lines = [ln for ln in stall_lines if all(inside(*p) for p in ln[0])]
            if not lite:
                ground_report["painted_line_segments"] = add_painted_lines(
                    scene, stall_lines, rasters, bbox)
        from .ground import add_accessible_stalls, add_crosswalk_paint, add_fences

        stalls = site.root / cfg.accessible_stalls if cfg.accessible_stalls else None
        if stalls and stalls.exists():
            pts = [tuple(f["geometry"]["coordinates"][:2])
                   for f in json.loads(stalls.read_text()).get("features", [])
                   if (f.get("geometry") or {}).get("type") == "Point"]
            pts = [p for p in pts if inside(*p)]
            ground_report["accessible_stalls"] = add_accessible_stalls(
                scene, pts, rasters, bbox, stall_lines)
        marked = site.root / cfg.crossings if cfg.crossings else None
        if marked and marked.exists():
            found = [c for c in json.loads(marked.read_text())
                     if c["tier"] in ("marked", "confirmed") and inside(*c["a"])]
            # Where HDOT surveyed the paint, its measured width is used; the rest keep the
            # assumed 3 m. Both counts go into world.json so the mix is visible.
            widths = [c.get("paint_width_m") for c in found]
            ground_report["crosswalk_paint"] = add_crosswalk_paint(
                scene, [(c["a"], c["b"]) for c in found], rasters, bbox, widths=widths)
            ground_report["crosswalk_width"] = {
                "surveyed": sum(1 for w in widths if w),
                "assumed_3m": sum(1 for w in widths if not w)}
        fence_cfg = cfg.fences or {}
        if fence_cfg and (site.root / fence_cfg["file"]).exists():
            ground_report["fence_segments"] = add_fences(
                scene, load_fences(site.root / fence_cfg["file"], fence_cfg), rasters, bbox)
    if focus is not None:                      # no terrain outside the focus either
        import shapely

        rows, cols = rasters.shape
        gx, gy = np.meshgrid(rasters.x0 + (np.arange(cols) + 0.5) * rasters.res,
                             rasters.y0 + (np.arange(rows) + 0.5) * rasters.res)
        outside = ~shapely.contains_xy(focus, gx, gy)
        covered = outside if covered is None else (covered | outside)
    # Lidar-classified terrain fills whatever the land-cover layer does not cover.
    add_terrain(scene, rasters, surface, cfg.terrain_res, skip=covered)
    add_bed(scene, rasters, None if focus is None else ~outside)

    progress("buildings")
    roof_scale = None
    if has_lidar and rasters.roof_intensity is not None:
        roof_scale = float(np.nanpercentile(rasters.roof_intensity, 97))
    doors = [e.xy for e in model.entrances if e.cls == "automatic_door"]
    buildings_report, used_ids, open_areas = [], set(), []
    umbrella_areas: list = []          # buildings whose court tables are umbrella sets
    model.open_ground = []

    # Buildings `build-twin` has already made from UH's floor plans. Those are built in
    # Blender with real window openings and welded, angle-shaded normals, so they are
    # used as they are rather than generated again here.
    twin_dir = site.root / "cache" / "twin"
    twin_models = twin_built(twin_dir) if cfg.use_twin else {}
    if twin_models:
        print(f"twin       {len(twin_models):>6} buildings from UH's floor plans")

    def near_route(poly) -> float | None:
        return None if route_line is None else float(route_line.distance(poly))

    # What the city's 3D building layer says each roof is (campus-rover fetch-roofs).
    # The lidar still measures the shape; this only moves the bar for calling a roof
    # pitched, and every disagreement is counted into world.json rather than hidden.
    from .scenelayer import usable_roof_type

    city_roofs: dict[str, dict] = {}
    if cfg.city_roofs and (site.root / cfg.city_roofs).exists():
        city_roofs = json.loads((site.root / cfg.city_roofs).read_text()).get("buildings", {})
        print(f"city roofs {len(city_roofs):>6} buildings with a surveyed roof type")
    roof_said = {"agrees": 0, "differs": 0, "complex": 0, "unstated": 0, "not_this_building": 0}
    roof_rejected: list[dict] = []
    city_height_diff: list[float] = []
    no_building_here: list[dict] = []

    def add_building(poly, bid, name, default_height, props, campus: bool) -> None:
        style = styles.get(bid)
        if style is not None and not style.solid:
            # courts, amphitheatres: the terrain already has them, but for gates and railings
            open_areas.append(bid)
            for f in style.fronts:
                x, y = (f["line"][0] + f["line"][2]) / 2, (f["line"][1] + f["line"][3]) / 2
                build_fronts(scene, f"buildings/{bid}", float(rasters.ground_z(x, y)), [f],
                             {"glass": style.glass, "trim": style.trim, "wall": style.wall,
                              "frame": style.frame or "#4a4a48"}, rasters.ground_z)
            return
        roof_outlines[f"buildings/{bid}"] = poly
        c = poly.centroid
        said = dict(city_roofs.get(bid, {})) if campus else {}
        why = ""
        if has_lidar:
            # Measure the roof from the lidar first, then ask whether the city's
            # classification is even about this building: the check needs the height
            # we just measured, and the only thing the roof type changes is the bar
            # for calling that shape pitched.
            form = styles[bid].roof_form if bid in styles else None
            massing = building_massing(poly, roofs, default_height=default_height, form=form)
            roof_type, why = usable_roof_type(said, massing.height, props.get("YEAR_BUILT"))
            if roof_type:
                massing = building_massing(poly, roofs, default_height=default_height,
                                           roof_type=roof_type, form=form)
            elif why:
                roof_rejected.append({"id": bid, "name": name,
                                      "roof_type": said.get("roof_type"), "why": why})
                # the row still carries what the city said, and now also why it was
                # not used, so nothing reading the record mistakes it for evidence
                said["not_this_building"] = why
            if not massing.blocks:
                # A footprint the lidar covers and finds open ground under. Drawing it
                # would put a wall where nothing stands -- and the ones this caught stood
                # on surveyed lawn, surveyed street, a surveyed parking lot and 174 m of
                # UH's own surveyed walkway. Recorded, not drawn.
                no_building_here.append({
                    "id": bid, "name": name, "footprint_m2": round(poly.area, 1),
                    "solid_share": massing.solid_share,
                    "would_have_been_m": round(default_height, 1),
                    "route_m": None if near_route(poly) is None else round(near_route(poly), 1)})
                return
        else:
            massing = box_massing(poly, float(rasters.ground_z(c.x, c.y)), default_height)
        # one bucket per building: a roof type we could not use is not "unstated"
        if why:
            roof_said["not_this_building"] += 1
        elif massing.roof_type_agrees is True:
            roof_said["agrees"] += 1
        elif massing.roof_type_agrees is False:
            roof_said["differs"] += 1
        elif massing.roof_type:
            roof_said["complex"] += 1
        elif campus:
            roof_said["unstated"] += 1
        if said.get("height_m") and massing.height > 0:
            city_height_diff.append(massing.height - float(said["height_m"]))
        dist = near_route(poly)
        tier = "C" if dist is None else "A" if dist <= cfg.tier_a_m else \
            "B" if dist <= cfg.tier_b_m else "C"
        number = str(props.get("PROP_NUM") or "")
        plan, by_photo, ground_rooms = None, False, None
        if campus and cfg.use_twin and has_lidar and style is not None and style.corridors:
            # Read off UH's floor plan line by line: every wall, window, door and railing
            # where it is drawn (`campus-rover read-plans`).
            plan, by_photo = plan_of(twin_dir / number, style)
            if by_photo:                 # its rooms still say what stands behind a covered walk
                ground_rooms = plan["floors"][1].solid if 1 in plan["floors"] else None
                plan = None
        if plan is not None:
            from shapely.geometry import Polygon as _Polygon
            from shapely.ops import unary_union

            from .drawnbuild import build_drawn

            group = f"buildings/{bid}"
            low = min(plan["floors"])
            rooms = unary_union([_Polygon(r).buffer(0) for r, _ in plan["floors"][low].solid
                                 if _Polygon(r).exterior.is_ccw])
            for part in getattr(poly.difference(rooms), "geoms", [poly.difference(rooms)]):
                if part.geom_type == "Polygon" and part.area > 6.0:
                    model.open_ground.append(
                        [[(x, y) for x, y in ring.coords] for ring in
                         (part.exterior, *part.interiors)])
            if style.tables:
                umbrella_areas.append(poly)
            info = build_drawn(scene, group, plan, style, rasters.ground_z,
                               roof_grey(poly, rasters, roof_scale))
            buildings_report.append({
                **mapped_facts(bid, name, tier, props, poly, dist, style,
                               building_tags_for(model, props), said),
                "style_source": "sheet", "campus": True, "floors_source": "plan",
                "number": number, "plan_drawn": True, "pitched": False,
                "height_m": round(massing.height, 1), "base_z": round(plan["grade"], 1),
                **info})
            used_ids.add(bid)
            return
        if campus and number in twin_models and not by_photo:
            group = f"buildings/{bid}"
            qa = twin_models[number]
            info = add_twin_to_scene(scene, group, twin_dir, number)
            info.update(number=number, qa=qa.get("status"), floors=qa.get("levels"),
                        doors=qa.get("doors"), floor_height=qa.get("heights", {}).get(
                            "floor_to_floor"), fit_iou=qa.get("fit_iou"))
            # A twin building is still one of UH's mapped buildings: it carries the same
            # surveyed facts as every other entry, so the explorer, the dataset and the
            # Unity export read one shape of record. Its height and grade come from the
            # twin's own storey fit (in `info`), not from the lidar massing it replaced.
            buildings_report.append({
                **mapped_facts(bid, name, tier, props, poly, dist, style,
                               building_tags_for(model, props), said),
                "style_source": "twin", "campus": True, "floors_source": "plan", **info})
            used_ids.add(bid)
            return
        if style is not None:
            source = "sheet"
        elif tier == "C" or route_line is None:
            # Far from the route: generic background is allowed.
            style, source = background_style(bid, name, poly.area, massing.height), "procedural"
        else:
            # In the rover's corridor nothing is guessed: plain measured shape.
            style, source = unverified_style(bid, name), "unverified"
        uh_slab_share = None if campus or uh_slabs is None else _slab_share(uh_slabs, poly)
        group = f"buildings/{bid}" if campus else "buildings/background"
        near = [d for d in doors if poly.distance(_point(d)) <= 8.0] if source == "sheet" else []
        layout = (_layout_for(site, cfg, props, style.corridors)
                  if campus and source == "sheet" and style.corridors else None)
        if layout is not None and has_lidar:
            from .planbuild import generate_from_plan

            main = max(massing.blocks, key=lambda k: k.polygon.area).height
            info = generate_from_plan(
                scene, group, layout, style, rasters.ground_z,
                massing.base_z + main, massing.base_z + massing.height,
                flat_roof=not massing.pitched)
            if massing.pitched and massing.roof is not None:
                from .buildgen import _pitched_roof

                roof_tint = style.roof or roof_grey(poly, rasters, roof_scale) or "#8c8c88"
                _pitched_roof(scene.mesh(group, "roof", scene.color_material(
                    "roof", roof_tint, roughness=0.95, texture="roof_tiles",
                    tint=True)), massing)
            info.update(floors=info["levels"], blocks=len(layout.levels), windows=info["windows"],
                        doors=0, pitched=False, floor_height=info["floor_height"],
                        plan_layout=layout.quality)
        else:
            # A photograph said this ground floor is open; `open_ground_faces` says which
            # wall, and where it does not, UH's survey of where people walk does.
            faces = list(style.open_ground_faces or [])
            if not faces and style.walkway_under == "open" and walk_surface is not None:
                from .openground import faces_from_survey, geom_reader

                faces = faces_from_survey(poly, geom_reader(walk_surface))
            croft = next((c for c in crofts if c.building == bid), None)
            if croft is not None:       # what UH maps on the terrace stands in the open
                model.open_ground += [
                    [[(x, y) for x, y in ring.coords] for ring in (p.exterior, *p.interiors)]
                    for f in croft.floors for p in getattr(f.region, "geoms", [f.region])]
            info = generate_building(scene, group, massing, style, door_points=near,
                                     roof_color=roof_grey(poly, rasters, roof_scale),
                                     open_faces=faces,
                                     open_depth=style.open_ground_depth_m,
                                     open_region=walk_surface,
                                     croft=croft,
                                     ground_z=rasters.ground_z, ground_rooms=ground_rooms)
        buildings_report.append({
            **mapped_facts(bid, name, tier, props, poly, dist, style,
                           building_tags_for(model, props), said),
            "style_source": source, "campus": campus,
            "floors_source": "plan" if any("/planning/" in u for u in style.sources) else
            "photo" if style.floors else "height",
            "height_m": round(massing.height, 1), "base_z": round(massing.base_z, 1),
            **({} if uh_slab_share is None else {"uh_slab_share": uh_slab_share}),
            **info,
        })

    campus_polys = []
    for b in model.buildings:
        poly = building_polygon(b)
        c = poly.centroid
        if poly.area < 6 or not inside(c.x, c.y, 3.0):
            continue
        bid = slug(b.name or f"building_{len(buildings_report)}")
        while bid in used_ids:
            bid += "_b"
        used_ids.add(bid)
        before = len(buildings_report)
        add_building(poly, bid, b.name or "", b.height_m, b.props, campus=True)
        if len(buildings_report) > before:
            campus_polys.append(poly)

    # Buildings the campus map doesn't cover: official city footprints first, then
    # OpenStreetMap ones the city layer lacks. Their shapes are measured like the rest.
    from shapely import STRtree
    from shapely.geometry import Point, Polygon
    from shapely.geometry import shape as to_shape

    extra: list[tuple[object, str, float]] = []
    cch_path = site.root / cfg.open_data / "cch_footprints.json" if cfg.open_data else None
    cch_heights: list[tuple[object, float]] = []
    if cch_path and cch_path.exists():
        from .opendata import footprint_height

        for f in json.loads(cch_path.read_text()):
            if not f.get("geometry"):
                continue
            geom = to_shape(f["geometry"]).buffer(0)
            height = footprint_height(f.get("properties") or {})
            if height:
                cch_heights.append((geom, height))
            for poly in getattr(geom, "geoms", [geom]):
                extra.append((poly, "cch", height or 6.0))
    extra_path = site.root / cfg.background_buildings if cfg.background_buildings else None
    if extra_path and extra_path.exists():
        for item in json.loads(extra_path.read_text()):
            poly = Polygon(item["rings"][0], item["rings"][1:])
            extra.append((poly if poly.is_valid else poly.buffer(0), "osm",
                          item.get("height") or 6.0))
    n_background = 0
    looked_at = reviewed_footprints(site.root)
    placed = list(campus_polys)
    for i, (poly, origin, height) in enumerate(extra):
        c = poly.centroid
        if poly.geom_type != "Polygon" or poly.area < 12 or not inside(c.x, c.y, 3.0):
            continue
        tree = STRtree(placed)
        beside = [placed[int(k)] for k in tree.query(poly)]
        if any(q.intersection(poly).area > 0.2 * poly.area for q in beside):
            continue
        bid = f"{origin}_{i}"
        seen = next((v for v in looked_at if poly.contains(Point(v["at"]))), {})
        why = seen.get("not_a_building") or (
            "an outline drawn round several buildings" if is_group_outline(poly, beside) else "")
        if why:
            no_building_here.append({
                "id": bid, "name": "", "footprint_m2": round(poly.area, 1),
                "would_have_been_m": round(height, 1), "what": why,
                "route_m": None if near_route(poly) is None else round(near_route(poly), 1),
                **({"source": seen["source"]} if seen else {})})
            if seen.get("tables") == "umbrella":
                umbrella_areas.append(poly)
            continue
        whose = seen.get("part_of") or seen.get("sheet")
        if whose in styles:
            styles[bid] = replace(styles[whose], id=bid)
        placed.append(poly)
        add_building(poly, bid, "", height, {}, campus=False)
        n_background += 1

    # What stands round the model, and the wider lidar it stands on (see surroundings.py).
    around, wide = None, None
    if has_lidar:
        from .surroundings import Surroundings

        around = Surroundings.load(site.root / "cache" / "surroundings")
    if around is not None:
        wide, wide_path = rasters, site.root / cfg.campus_rasters
        if not campus and wide_path.exists():
            wide = cfg.lidar(wide_path)
    beyond: list = []                  # UH's surveyed trees past the model's edge: (x, y, radius)

    progress("trees and props")
    from .assets import load_assets
    from .vegetation import photo_leaf_sources, use_photo_leaves

    asset_dir = site.root / cfg.assets if cfg.assets else None
    library = load_assets(asset_dir)
    n_photo_leaves = use_photo_leaves(asset_dir)
    n_trees = 0
    veg_cache: dict = {}
    tree_shapes: dict = {}
    n_plants = 0
    # Where each tree's height came from. `species_usual` counts the palms whose reading was
    # something taller standing over them, on top of whichever of the others they are in.
    tree_size = {"surveyed": 0, "lidar": 0, "default": 0, "species_usual": 0}
    plant_labels: dict[str, int] = {}   # UH's own headings: native, lei, dedicated, ...
    crown_size = {"measured": 0, "from_height": 0}          # and where its crown width came from
    # Whether each crown is high enough that the rover drives under it (`canopy`, overhead)
    # or low enough to hit (`tree`, blocked). See vegetation.CANOPY_CLEARANCE_M.
    crown_reach: dict = {}
    for t in model.trees:
        x, y = t.xy
        here, grids = inside(x, y, 1.0), rasters
        if not here:
            if wide is None or not (wide.bounds[0] + 4 < x < wide.bounds[2] - 4
                                    and wide.bounds[1] + 4 < y < wide.bounds[3] - 4):
                continue
            grids = wide
        p = t.props
        z = float(grids.ground_z(x, y))
        height = p.get("height_m")
        tree_size["surveyed" if height else "lidar" if has_lidar else "default"] += 1
        if not height and has_lidar:
            r, c = grids.cell(x, y)
            top = grids.dsm_veg[max(r - 2, 0):r + 3, max(c - 2, 0):c + 3]
            height = float(np.nanmax(top) - z) if np.isfinite(top).any() else None
        height = float(min(max(height or 6.0, 1.0), 40.0))
        # UH measures a crown for 3414 of its 3617 trees (`CANOPY_DIAMETER_M`). Use it;
        # only fall back to a share of the lidar height where the survey has no reading.
        # The ceiling is the widest crown UH records, 21.1 m, not the old 14 m, which
        # cut every big monkeypod and banyan short.
        measured = p.get("canopy_radius_m")
        crown_size["measured" if measured else "from_height"] += 1
        radius = float(min(max(measured or height * 0.3, 0.6), 21.5))
        crown_from = p.get("canopy_source") or "height"
        if archetype_for(p.get("species"), str(p.get("family") or "")) in PALMS:
            # A palm's own shape says what a reading over it can mean: see `palms.believable`.
            seen = palms.crown_radius(grids, x, y, height) if has_lidar else None
            if seen and seen > radius:
                radius, crown_from = seen, "lidar"
            height, radius, replaced = palms.believable(
                palms.palm_kind(p.get("species")), height, radius)
            tree_size["species_usual"] += replaced
        near = route_line is None or route_line.distance(Point(x, y)) <= 110
        arch = place_tree(scene, veg_cache, x, y, z, height, radius,
                          float(p.get("trunk_diameter_m") or 0.3), p.get("species"),
                          str(p.get("family") or ""), str(p.get("habit") or ""),
                          _seed(round(x, 1), round(y, 1)), lod=0 if near else 1,
                          library=library, report=crown_reach)
        tags = model.plant_tags.get(str(p.get("uhcp_id") or ""), [])
        for label in tags:
            plant_labels[label] = plant_labels.get(label, 0) + 1
        scene.record("tree", arch, x, y, z, (_seed(round(x, 1), round(y, 1)) % 360) * math.pi / 180,
                     model=_scan_name(library, arch), tags=tags,
                     species=p.get("species"), family=p.get("family"), habit=p.get("habit"),
                     height_m=round(height, 2), crown_radius_m=round(radius, 2),
                     trunk_diameter_m=float(p.get("trunk_diameter_m") or 0.3),
                     size_from=("surveyed" if p.get("height_m") else "lidar" if has_lidar
                                else "default"),
                     crown_from=crown_from)
        if not here:
            beyond.append((x, y, radius))
            continue
        tree_shapes[arch] = tree_shapes.get(arch, 0) + 1
        n_trees += 1

    # UH's surveyed shrubs, ground cover and ferns, each at the position and the width the
    # survey gives it. These stand at the rover's camera height along the walkway, so they
    # are placed before the procedural beds below and those beds then leave them alone.
    from .campus_model import inside_any_building

    plant_kinds: dict[str, int] = {}
    plant_size = {"measured": 0, "clamped": 0, "jittered": 0,
                  "scan_measured": 0, "scan": 0}
    surveyed_plants = []
    for pl in model.plants:
        x, y = pl.xy
        if not inside(x, y, 1.0):
            continue
        q = pl.props
        z = float(rasters.ground_z(x, y))
        near = route_line is None or route_line.distance(Point(x, y)) <= 110
        kind = plant_kind(q.get("species"), str(q.get("family") or ""),
                          str(q.get("habit") or ""))
        seed = _seed(round(x, 1), round(y, 1))
        tall = None
        if kind == "bamboo" and has_lidar:         # a clump is as tall as the lidar says
            r, c = rasters.cell(x, y)
            top = rasters.dsm_veg[max(r - 3, 0):r + 4, max(c - 3, 0):c + 4]
            if np.isfinite(top).any():
                tall = float(np.clip(np.nanpercentile(top, 80) - z, 2.0, 12.0))
        # a scanned plant is thousands of triangles: only where a camera on a route is close
        close = route_line is None or route_line.distance(Point(x, y)) <= SCAN_WITHIN_M
        how = place_ground_cover(scene, veg_cache, kind, x, y, z, seed,
                                 lod=0 if near else 1, library=library if close else None,
                                 radius=q.get("canopy_radius_m"), height_m=tall)
        tags = model.plant_tags.get(str(q.get("uhcp_id") or ""), [])
        for label in tags:
            plant_labels[label] = plant_labels.get(label, 0) + 1
        scene.record("plant", kind, x, y, z, (seed % 360) * math.pi / 180,
                     model=_scan_name(library, kind), tags=tags, species=q.get("species"),
                     family=q.get("family"), habit=q.get("habit"),
                     crown_radius_m=(None if not q.get("canopy_radius_m")
                                     else round(float(q["canopy_radius_m"]), 2)),
                     size_from=how, source="UH campus map, All Plants layer")
        plant_kinds[kind] = plant_kinds.get(kind, 0) + 1
        plant_size[how] = plant_size.get(how, 0) + 1
        surveyed_plants.append((x, y, kind, float(q.get("canopy_radius_m") or 0.5)))
        n_plants += 1

    # Rows a photograph shows and the survey does not: UH maps the bed, and one plant of it.
    planted = 0
    if cfg.plantings and (site.root / cfg.plantings).exists():
        from .plantings import load_plantings, row_positions

        for row in load_plantings(site.root / cfg.plantings):
            for x, y, seed in row_positions(row, planter_polys):
                if not inside(x, y, 1.0) or inside_any_building(model, (x, y)):
                    continue
                z, wob = float(rasters.ground_z(x, y)), np.random.default_rng(seed)
                height = row["height_m"] * float(wob.uniform(0.85, 1.12))
                radius = row["crown_radius_m"] * float(wob.uniform(0.9, 1.15))
                near = route_line is None or route_line.distance(Point(x, y)) <= 110
                arch = place_tree(scene, veg_cache, x, y, z, height, radius, 0.1,
                                  row["species"], row.get("family") or "", "Tree", seed,
                                  lod=0 if near else 1, library=library, report=crown_reach)
                scene.record("tree", arch, x, y, z, 0.0, species=row["species"],
                             height_m=round(height, 2), crown_radius_m=round(radius, 2),
                             size_from="photo", crown_from="photo", source=row["sources"][0])
                planted += 1

    beds_read = {"beds": 0, "plants": 0}
    # Ground cover in the surveyed planter beds near the route: ti plants, ferns, grass tufts and
    # low bushes, the mix UH's photos show at the base of Holmes Hall, Campus Center and
    # Architecture. Positions are the planter polygons; the mix is read off those photos.
    if planter_polys and route_line is not None:
        import shapely

        prng = np.random.default_rng(11)
        in_beds = Beds.load(bed_file(raster_path)) if has_lidar else None
        trunks = [(*p["xyz"][:2], tree_reach(p.get("height_m"), p.get("crown_radius_m")))
                  for p in scene.placements if p["kind"] == "tree"]
        walls = shapely.union_all([building_polygon(b) for b in model.buildings])
        shapely.prepare(walls)
        for part in (q for g in planter_polys for q in getattr(g, "geoms", [g])):
            d_route = route_line.distance(part)
            if part.geom_type != "Polygon" or d_route > 100 or part.area < 1.0:
                continue
            here = [p for p in surveyed_plants if part.covers(Point(p[0], p[1]))]
            # What the laser found standing in it, at the height it found.
            found = in_beds.plants(part, trunks) if in_beds else None
            if found is not None:
                beds_read["beds"] += 1
                # The photos' hedges, and as often the kinds UH marks in this very bed
                own = {p[2] for p in here if p[2] in HEDGE_MIX}
                mix = {k: v + (k in own) / max(len(own), 1) for k, v in HEDGE_MIX.items()}
                for x, y, tall in found:
                    if any(math.hypot(x - p[0], y - p[1]) < p[3] for p in here) \
                            or shapely.contains_xy(walls, x, y):
                        continue
                    seed = _seed(round(x, 1), round(y, 1))
                    z, d = float(rasters.ground_z(x, y)), route_line.distance(Point(x, y))
                    kind = kind_for(tall, mix, np.random.default_rng(seed))
                    how = place_ground_cover(
                        scene, veg_cache, kind, x, y, z, seed, lod=0 if d < 45 else 1,
                        library=library if d < SCAN_WITHIN_M and kind != "bush" else None,
                        height_m=tall)
                    if kind == "bush":
                        # clipped where the bed ends: it does not lean out over the path
                        half = min(HEDGE_WIDE_M / 2 * max(1.0, 0.8 * tall),
                                   part.exterior.distance(Point(x, y)) + 0.12)
                        last = scene.instances[-1]
                        own = scene.assets[last.asset].size
                        last.scale = (*(round(2 * max(half, 0.3) / float(own[i]), 3)
                                        for i in (0, 1)), last.scale[2])
                    scene.record("plant", kind, x, y, z, (seed % 360) * math.pi / 180,
                                 model=_scan_name(library, kind), height_m=round(tall, 2),
                                 size_from=how, source="planter bed, plant and height from "
                                 "lidar; kind a guess from the bed's mix")
                    beds_read["plants"] += 1
                    n_plants += 1
                continue
            # A bed UH has surveyed is planted with what UH recorded, not with a mix.
            if here:
                continue
            want = int(min(part.area * (0.9 if d_route < 50 else 0.35), 70))
            xs0, ys0, xs1, ys1 = part.bounds
            px = prng.uniform(xs0, xs1, want * 3)
            py = prng.uniform(ys0, ys1, want * 3)
            keep = shapely.contains_xy(part.buffer(-0.2), px, py)
            for x, y in list(zip(px[keep], py[keep], strict=True))[:want]:
                kind = prng.choice(list(BED_MIX), p=list(BED_MIX.values()))
                place_ground_cover(scene, veg_cache, str(kind), float(x), float(y),
                                   float(rasters.ground_z(x, y)), _seed(round(x, 1), round(y, 1)),
                                   lod=0 if d_route < 45 else 1, library=library)
                scene.record("plant", str(kind), x, y, float(rasters.ground_z(x, y)),
                             (_seed(round(x, 1), round(y, 1)) % 360) * math.pi / 180,
                             model=_scan_name(library, str(kind)),
                             source="planter bed, mix from UH photos")
                n_plants += 1

    n_props: dict[str, int] = {}
    n_models: dict[str, int] = {}
    no_model: dict[str, int] = {}     # mapped by UH, but this project has no shape for it
    prop_models = {a.cls: a for a in library.values() if a.cls not in ("car", "street_light")}
    prop_models.setdefault("trash_can", slotted_trash_can())
    prop_models["bench"] = slat_bench()              # UH's seating layer says bench or table
    prop_models["ahu"] = ahu()                       # drawn from UH's photos of all three
    prop_models["bike_repair"] = bike_repair_station()
    table_model, cafe_model, monument_cache = picnic_table(), cafe_set(), {}
    hall_model, plain_model = hall_table(), cafe_set(umbrella=False)
    from .headings import site_facing
    from .streetkit import mailbox, street_props
    from .walkkit import notice_board

    on_street = [p for p in street_props(site.root / "cache" / "layers", bbox)
                 if inside(p[1], p[2])]
    parasols = [p[1:3] for p in on_street if p[0] == "parasol"]
    for croft in crofts:                # the tables of an open hall under its roof
        for x, y, yaw in hall_seats(croft, styles[croft.building].undercroft, graph):
            z = croft.z
            if not inside(x, y, 1.0):
                continue
            scene.place(hall_model, "props", x, y, z, yaw)
            scene.record("prop", "hall_table", x, y, z, yaw, cls="bench", model=hall_model.name,
                         size_m=[round(float(v), 2) for v in hall_model.size], placed="guess")
            n_props["hall_table"] = n_props.get("hall_table", 0) + 1
    from .streetkit import drawn_layers, hang_banner
    drawn_here = drawn_layers(site.root / "cache" / "layers")
    from . import racks
    rack_stands = racks.site_stands(site, model)    # agents.py puts the bikes by the same
    looks = site_facing(site, model)                # and the people on the benches by this

    def turned(x, y) -> float:
        front = looks(x, y)
        return (_seed(x, y) % 8) * math.pi / 4 if front is None else front

    for kind, made in (("mailbox", mailbox()), ("bulletin_board", notice_board())):
        prop_models.setdefault(kind, made)
    for prop in model.props:
        if prop.layer in drawn_here:
            continue
        x, y = prop.xy
        if prop.cls in INDOOR_PROPS or not inside(x, y, 1.0) or inside_any_building(model, (x, y)):
            continue
        z = float(rasters.ground_z(x, y))
        if prop.cls == "art_piece":        # a sculpture drawn from UH's photo of it, else nothing
            piece = monument_for(prop.name, monument_cache)
            if piece is not None:
                yaw = 0.0 if piece.name in SURVEYED_HEADING else turned(x, y)
                scene.place(piece, "props", x, y, z, yaw)
                scene.record("art", piece.name, x, y, z, yaw,
                             title=prop.name, size_m=[round(float(v), 2) for v in piece.size])
                n_props["art_piece"] = n_props.get("art_piece", 0) + 1
                n_models["monuments"] = n_models.get("monuments", 0) + 1
                if "varney" in (prop.name or "").lower():       # the fountain's round hedge
                    for k in range(36):
                        a = 2 * math.pi * k / 36
                        hx, hy = x + 7.4 * math.cos(a), y + 7.4 * math.sin(a)
                        place_ground_cover(scene, veg_cache, "bush", hx, hy,
                                           float(rasters.ground_z(hx, hy)), k, lod=0,
                                           library=library)
                        scene.record("plant", "bush", hx, hy, float(rasters.ground_z(hx, hy)),
                                     a, source="Varney fountain hedge, UH photo")
            continue
        if prop.cls == "bench" and prop.props.get("type") == "table":
            shade = any(p.contains(Point(x, y)) for p in umbrella_areas)
            table, label = (cafe_model, "cafe_set") if shade else (table_model, "picnic_table")
            if any(math.dist((x, y), at) < 0.8 for at in parasols) or \
                    any(c.region.buffer(0.5).contains(Point(x, y)) for c in crofts):
                table, label = plain_model, "cafe_table"
            yaw = turned(x, y) - math.pi / 2
            scene.place(table, "props", x, y, z, yaw)
            scene.record("prop", label, x, y, z, yaw, placed_facing="guess",
                         cls="bench", model=table.name,
                         size_m=[round(float(v), 2) for v in table.size])
            n_props[label] = n_props.get(label, 0) + 1
            continue
        if prop.cls in ("bike_rack", "skateboard_rack"):
            stand = rack_stands[prop.xy]
            made = racks.asset(stand.kind, stand.size)
            z = float(rasters.ground_z(stand.x, stand.y))
            scene.place(made, "props", stand.x, stand.y, z, stand.yaw)
            scene.record("prop", prop.cls, stand.x, stand.y, z, stand.yaw, cls=prop.cls,
                         model=made.name, size_m=[round(float(v), 2) for v in made.size])
            n_props[prop.cls] = n_props.get(prop.cls, 0) + 1
            continue
        if prop.cls in prop_models:        # a real model exists for this kind of object
            # a bench looks along its own +y, everything else along +x
            yaw = turned(x, y) - (math.pi / 2 if prop.cls == "bench" else 0.0)
            scene.place(prop_models[prop.cls], "props", x, y, z, yaw)
            scene.record("prop", prop.cls, x, y, z, yaw, placed_facing="guess",
                         cls=prop.cls, model=prop_models[prop.cls].name,
                         size_m=[round(float(v), 2) for v in prop_models[prop.cls].size])
            n_models[prop.cls] = n_models.get(prop.cls, 0) + 1
            n_props[prop.cls] = n_props.get(prop.cls, 0) + 1
        elif add_prop(scene, prop.cls, x, y, z, turned(x, y)):
            scene.record("prop", prop.cls, x, y, z, turned(x, y), cls=prop.cls)
            n_props[prop.cls] = n_props.get(prop.cls, 0) + 1
        else:
            # UH maps one of these here but nothing in the project knows its shape, and
            # no photograph has said. Counted so the gap is visible rather than silent.
            no_model[prop.cls] = no_model.get(prop.cls, 0) + 1
    # Street lights only where the campus surveyed one, and only with a real model.
    poles = cfg.light_poles or {}
    if poles and (site.root / poles["file"]).exists():
        shapes = {"drum": drum_lamp(), "shoebox": shoebox_lamp()}
        # The survey's own lamp type (`TYPE`: "Square C-1") says which head a pole carries
        # wherever a photograph has shown that type; every other type keeps the drum.
        by_type = poles.get("shapes") or {}
        keep = set(poles.get("keep") or [])
        type_field = poles.get("type_field", "TYPE")
        surveyed = json.loads((site.root / poles["file"]).read_text())
        usual = _usual_heights(surveyed, type_field, by_type, rasters) if has_lidar else {}
        for f in surveyed:
            props, geom = f.get("properties") or {}, f.get("geometry") or {}
            if geom.get("type") != "Point" or (keep and props.get(
                    poles.get("status_field", "STATUS")) not in keep):
                continue
            if "floor" in str(props.get(poles.get("notes_field", "NOTES")) or "").lower():
                continue                # mounted on an upper deck of a parking structure
            x, y = geom["coordinates"][:2]
            if not inside(x, y, 1.0) or inside_any_building(model, (x, y)):
                continue
            # The survey gives the position; the lidar gives the height. A pole the lidar
            # did not see as 2-12 m tall (bollard lights, wall lights) is not drawn.
            # The exception is a type a photograph shows standing on a full-height pole: one
            # of those the lidar missed takes the median height of the ones it caught.
            kind = str(props.get(type_field) or "")
            height, height_from = (pole_height(rasters, x, y) if has_lidar else None), "lidar"
            if height is None and kind in usual:
                height, height_from = usual[kind], "lidar median of its type"
            if height is None:
                n_models["street_light_skipped"] = n_models.get("street_light_skipped", 0) + 1
                continue
            angle = props.get(poles.get("angle_field", "ANGLE")) or 0.0
            lamp = shapes[(by_type.get(kind) or {}).get("shape", "drum")]
            scene.place(lamp, "props", x, y, float(rasters.ground_z(x, y)),
                        math.radians(90.0 - float(angle)), scale=height / float(lamp.size[2]))
            scene.record("prop", "street_light", x, y, float(rasters.ground_z(x, y)),
                         math.radians(90.0 - float(angle)), cls="street_light",
                         model=lamp.name, height_m=round(float(height), 2),
                         size_from=height_from)
            n_models["street_light"] = n_models.get("street_light", 0) + 1
            if hang_banner(scene, props, x, y, float(rasters.ground_z(x, y)),
                           math.radians(90.0 - float(angle)), float(height)):
                n_models["banner"] = n_models.get("banner", 0) + 1

    from shapely import STRtree
    from shapely.geometry import Point as At

    from .streetkit import add_street, facing_roads

    paths = STRtree([g for g, c, _ in paved if c.split(":")[0] in ("walkway", "ramp", "stairs")])
    street = add_street(
        scene, on_street, rasters.ground_z, lambda x, y: inside_any_building(model, (x, y)),
        facing_roads(road_lines), paved=paved, front=looks,
        walked=lambda x, y: len(paths.query(At(x, y), predicate="dwithin", distance=0.4)) > 0)
    no_model.pop("parking_kiosk", None)

    roofs_photographed = crowns_tinted = 0
    if aerial is not None:
        roofs_photographed = photograph_roofs(scene, aerial, rasters, roof_outlines)
        progress(f"roofs: the aerial photograph on {roofs_photographed} buildings")
        crowns_tinted = tint_crowns(scene, aerial, rasters)

    worn = {}
    if route_line is not None:              # only where somebody walks: it is fine work
        # A palm drops fronds, which are cleared away; other crowns drop leaves.
        from .groundwear import weather_ground
        from .wear import weather

        worn = {"walls": weather(scene, rasters.ground_z,
                                 {k: st.wear for k, st in styles.items()}, route_line),
                "ground": weather_ground(
                    scene, paved, route_line,
                    [(*p["xyz"][:2], p["crown_radius_m"]) for p in scene.placements
                     if p["kind"] == "tree" and p.get("crown_radius_m")
                     and p["key"] not in PALMS]) if paved else {}}
        progress(f"wear: {worn['walls']['wall_m2']:,} m2 of wall stained, "
                 f"{worn['ground'].get('cracks', 0)} cracks and "
                 f"{worn['ground'].get('leaf_patches', 0):,} patches of fallen leaves")

    if around is not None:
        import shapely

        from .surroundings import add_surroundings

        progress("surroundings")
        within = drawn_area(bbox, focus)
        around.report = add_surroundings(
            scene, around, within, rasters, wide, aerial,
            shapely.union_all([p.buffer(1.5) for p in roof_outlines.values()])
            if roof_outlines else None,
            footprints=footprints_beyond(model, styles, extra, within, wide.bounds,
                                         list(roof_outlines.values()),
                                         twin_dir if cfg.use_twin else None), planted=beyond)
        around.report["surveyed_trees"] = len(beyond)

    agents_scene, agent_counts = None, {}
    if scenario is not None and graph is not None:
        progress("people, bikes and vehicles")
        from . import living, motion, wildlife
        from .agents import populate

        agents_scene = Scene(origin=scene.origin, meta={**scene.meta, "scenario": scenario.name,
                                                        "time": scenario.time})

        def surface_at(x, y):
            r, c = rasters.cell(x, y)
            return SURFACE_NAMES[int(surface[r, c])]

        agent_box = tuple(focus.bounds) if focus is not None else bbox
        import shapely

        from .roadmotion import road_surface

        pavement = road_surface(features, segments) if features else None
        life = living.alive_from(site, asset_dir) if alive else None
        halls = shapely.union_all([c.region for c in crofts]) if crofts else None
        agent_counts = populate(agents_scene, site, graph, model, rasters.ground_z, agent_box,
                                scenario,
                                road_segments=segments, surface=surface_at, library=library,
                                route=route_line, within=focus, pavement=pavement,
                                alive=life, stall_lines=stall_lines, indoors=halls,
                                walls=motion.Walls.of(scene, rasters.ground_z) if life else None)
        if life:
            ground_of = {}
            for geom, cls, _ in features or []:
                ground_of.setdefault(cls.split(":")[0], []).append(geom)
            fauna = wildlife.plan(
                ground_of, [p for p in scene.placements if p["kind"] == "tree"],
                [p["xyz"][:2] for p in scene.placements if p.get("cls") == "bench"],
                np.random.default_rng(scenario.seed), ground_z=rasters.ground_z,
                buildings=[building_polygon(b) for b in model.buildings], route=route_line,
                within=focus if focus is not None else shapely.box(*bbox),
                month=wildlife.MONTH)
            agents_scene.motion += [{"act": "animal", "animal": a} for a in fauna]
            agent_counts |= {"chicken": 0, "cat": 0}
            for a in fauna:
                agent_counts[a["sp"]] = agent_counts.get(a["sp"], 0) + 1

    share = {name: round(float((surface == code).mean()), 3)
             for code, name in SURFACE_NAMES.items()}
    report = {
        **scene.meta, "origin": [float(v) for v in scene.origin], "plans": plans,
        "size_m": [round(x1 - x0), round(y1 - y0)],
        "elevation_m": [round(float(np.nanmin(rasters.dtm)), 1),
                        round(float(np.nanmax(rasters.dtm)), 1)],
        "surface_share": share, "background_buildings": n_background, "trees": n_trees,
        "tree_shapes": tree_shapes, "ground_cover": n_plants, "planted_from_photos": planted,
        "leaf_cards": ("photographed (CC0)" if n_photo_leaves else "drawn"),
        "leaf_sources": photo_leaf_sources(asset_dir),
        "tree_height_source": tree_size, "tree_crown_source": crown_size,
        "tree_crown_reach": crown_reach,
        "plant_kinds": plant_kinds, "plant_size_source": plant_size,
        "planted_from_lidar": beds_read,
        "props_not_modelled": no_model, "plant_labels": plant_labels,
        # The city surveyed each roof as Flat, Pitched or Complex; the lidar measures
        # the surface. `differs` is where they disagree -- a real finding, not an error
        # to bury: the lidar wins, and the building is worth a look.
        "city_roof_vs_lidar": roof_said,
        "city_roof_not_this_building": roof_rejected,
        "city_height_vs_lidar": _height_agreement(city_height_diff),
        # Footprints the lidar covers and finds open ground under: a polygon in a footprint
        # layer with nothing standing on it. Not drawn, because a box here is a wall the
        # measurement denies. `solid_share` is the share of the footprint with something
        # over MIN_BUILDING_HEIGHT on it, and `would_have_been_m` the height it used to be
        # given. Worth walking past: the polygon came from somewhere.
        "footprint_with_no_building": sorted(
            no_building_here, key=lambda b: -(b["footprint_m2"] or 0)),
        # The traditional land divisions the site covers, from UH's own boundary layer.
        # Recorded only: nothing is built from them.
        "ili_aina": sorted({a.reason for a in model.regions
                            if a.layer == "ili_aina" and a.reason
                            and any(inside(px, py, 1.0) for ring in a.rings for px, py in ring)}),
        "ground": ground_report, "models": n_models,
        "model_sources": {name: {"cls": a.cls, **a.meta} for name, a in {
            **scene.assets, **(agents_scene.assets if agents_scene else {})}.items()},
        "props": n_props, "agents": agent_counts,
        "route": {"key": route_keys[0] if route_keys else None,
                  "passable": not route_blocked and route_line is not None,
                  "length_m": round(route_line.length) if route_line else None,
                  "blocked": route_stretches,
                  "xy": [[round(x, 2), round(y, 2)]
                         for x, y in next(iter(routes_xy.values()), [])]},
        "routes": {k: {"label": site.routes[k].label, "color": site.routes[k].color,
                       "alternate_of": site.routes[k].alternate_of,
                       "xy": [[round(x, 2), round(y, 2)] for x, y in xy]}
                   for k, xy in routes_xy.items()},
        "open_areas": open_areas,
        "sheets_unmatched": unused,
        "checks": _checks(site, cfg, rasters, buildings_report, campus_polys, cch_heights),
        "sources": _sources(site, cfg, has_lidar, aerial, around),
        "street": street, "wear": worn,
        "roofs_photographed": roofs_photographed, "crowns_tinted": crowns_tinted,
        "surroundings": around.report if around is not None else None,
        "buildings": sorted(buildings_report,
                            key=lambda r: (r["tier"], r["route_distance_m"] or 0)),
        "mesh": scene.stats(),
    }
    return World(scene, agents_scene, rasters, surface, bbox, report, route_line)


def _layout_for(site, cfg, props: dict, corridors: str | None = None):
    """The registered floor-plan layout of a building, if one is cached and good enough."""
    number = str(props.get("PROP_NUM") or "")
    if not cfg.plans or not number:
        return None
    path = site.root / cfg.plans / f"{number}.json"
    if not path.exists():
        return None
    from .plans import Layout, layout_ok

    layout = Layout.from_json(json.loads(path.read_text()))
    return layout if layout_ok(layout.quality, corridors) else None


def _usual_heights(surveyed: list, type_field: str, by_type: dict, rasters: Rasters) -> dict:
    """The median lidar height of each photographed lamp type, from three readings up."""
    seen: dict[str, list] = {}
    for f in surveyed:
        kind = str((f.get("properties") or {}).get(type_field) or "")
        geom = f.get("geometry") or {}
        if kind in by_type and geom.get("type") == "Point":
            x, y = geom["coordinates"][:2]
            r, c = rasters.cell(x, y)
            if 0 <= r < rasters.shape[0] and 0 <= c < rasters.shape[1]:
                h = pole_height(rasters, x, y)
                if h:
                    seen.setdefault(kind, []).append(h)
    return {k: float(np.median(v)) for k, v in seen.items() if len(v) >= 3}


def pole_height(rasters: Rasters, x: float, y: float) -> float | None:
    """Height of a pole at (x, y): the lowest solid lidar returns around it, above the
    ground. Returns None when the lidar shows nothing 2-12 m tall there."""
    if rasters.dsm_low is None:
        return None
    r, c = rasters.cell(x, y)
    near = slice(max(r - 1, 0), r + 2), slice(max(c - 1, 0), c + 2)
    window = rasters.dsm_low[near] - rasters.dtm[near]
    values = window[np.isfinite(window) & (window >= 2.0) & (window <= 12.0)]
    return float(np.median(values)) if len(values) else None


def _point(xy):
    from shapely.geometry import Point

    return Point(xy)


ROOF_PHOTO = "roof_aerial"       # the material of every roof that wears its own photograph


def tint_crowns(scene: Scene, aerial, rasters: Rasters) -> int:
    """Give each tree the colour its own crown has on the aerial photograph.

    A species' leaf photograph is one green; from the air no two crowns are. What is kept is
    how this crown differs from the campus's middle one, held to a third either way, so a leaf
    stays the colour of its species and the picture's own exposure drops out."""
    crowns = [i for i in scene.instances if i.group.split("/")[0] == "trees"
              and scene.assets[i.asset].cls in ("canopy", "tree")]
    leaves = aerial.leaves()
    if not crowns or leaves is None:
        return 0
    turn = np.linspace(0, 2 * np.pi, 9)[:-1]
    ring = np.r_[[(0.0, 0.0)], np.c_[np.cos(turn), np.sin(turn)] * 0.35,
                 np.c_[np.cos(turn + 0.4), np.sin(turn + 0.4)] * 0.65]
    sizes = {name: np.asarray(scene.assets[name].size) for name in {i.asset for i in crowns}}
    seen, colours = [], []
    for inst in crowns:
        size = sizes[inst.asset] * np.asarray(inst.scale)
        x, y = (np.array([inst.x, inst.y]) + ring * max(size[:2].max() / 2, 0.8)).T
        up = float(inst.z + size[2] * 0.8 - rasters.ground_z(inst.x, inst.y))
        cells = aerial.cells(*aerial.on_photo(x, y, max(up, 0.0)))
        green = leaves[cells]
        if green.sum() >= 5:
            seen.append(inst)
            colours.append(np.median(aerial.linear[cells][green], axis=0))
    if len(seen) < 20:
        return 0
    ratio = np.clip(colours / np.median(colours, axis=0), 0.67, 1.5)
    for inst, tint in zip(seen, ratio, strict=True):
        inst.tint = [round(float(t), 2) for t in tint]
    return len(seen)


def plan_of(folder: Path, style: Style) -> tuple[dict | None, bool]:
    """UH's plan of a building as it was read, and whether its sheet is the closer building:
    piers, bands and panes measured off photographs, and a plan that draws none of it."""
    from .drawnbuild import windows_missing
    from .twin.drawn import load

    plan = load(folder / "drawn.json")
    by_photo = plan is not None and (style.lidar_shape or (
        style.windows == "framed" and windows_missing(plan, style)))
    return plan, by_photo


def drawn_area(bbox, focus=None):
    """Where the detailed model has ground: the part of `focus` the survey box reaches.

    The rings of ground beyond are cut to this. Cut to the whole focus they left out what lies
    past the box as well, and from the air there was a wedge of sky beside the tennis courts."""
    from shapely.geometry import box

    return box(*bbox) if focus is None else focus.intersection(box(*bbox))


def footprints_beyond(model, styles: dict, extra, inner, bounds, drawn,
                      plans: Path | None = None) -> list:
    """`[(footprint, style, plan)]` of the buildings outside `inner`: UH's own, in the look their
    style sheet gives them and from their plan where one in the folder `plans` was read, then the
    city's in the plain background look."""
    from shapely import STRtree
    from shapely.geometry import box

    reach = box(*bounds).buffer(-6.0)
    out, placed = [], list(drawn)
    mine = [(building_polygon(b), styles.get(slug(b.name or str(b.id))),
             str(b.props.get("PROP_NUM") or "")) for b in model.buildings]
    # a building's plan draws it whole, whatever number of outlines UH maps it with
    whole = {n for p, _, n in mine if n and inner.covers(p.centroid)}
    for poly, style, number in [*mine, *((p, None, "") for p, *_ in extra)]:
        if poly.geom_type != "Polygon" or poly.area < 12 or not reach.covers(poly) \
                or inner.covers(poly.centroid) or (style is not None and not style.solid):
            continue
        tree = STRtree(placed)
        if any(placed[int(k)].intersection(poly).area > 0.2 * poly.area
               for k in tree.query(poly)):
            continue
        placed.append(poly)
        plan, by_photo = None, False
        if plans is not None and number and style is not None and style.corridors:
            plan, by_photo = plan_of(plans / number, style)
        if plan is not None and not by_photo:
            if number in whole:
                continue
            whole.add(number)
        out.append((poly, style or background_style(f"beyond_{len(out)}", "", poly.area),
                    None if by_photo else plan))
    return out


def photograph_roofs(scene: Scene, aerial, rasters: Rasters, outlines: dict) -> int:
    """Give every roof in `outlines` (building group -> footprint) its own aerial photograph.

    Changes the material only: the shape stays what the lidar and the plans made it. The sun
    of the photograph comes off the sloped sides, or the model's own sun would light them twice.
    """
    from .aerial import lit, read_sun

    keys = [k for k in scene.parts if k[1] == "roof" and k[0] in outlines
            and scene.parts[k].verts]
    if not keys:
        return 0
    # One picture reaches about 1.2 km at the size a graphics card takes, so a whole campus
    # is a few of them, each building on the one its middle falls in.
    reach = aerial.picture_reach()
    middles = {g: outlines[g].centroid for g in {k[0] for k in keys}}
    x0, y0 = (min(getattr(c, a) for c in middles.values()) for a in "xy")
    x1, y1 = (max(getattr(c, a) for c in middles.values()) for a in "xy")
    nx, ny = (max(1, math.ceil((b - a) / (reach - 200))) for a, b in ((x0, x1), (y0, y1)))
    tris, normals, owner = _roof_triangles(scene, keys, rasters)
    aerial.sun = read_sun(aerial, tris, normals, owner) if len(tris) else None
    gain = np.ones(len(tris))
    if aerial.sun:
        gain = np.clip(lit([[0.0, 0.0, 1.0]], aerial.sun) / lit(normals, aerial.sun), 0.4, 2.5)
    sheets: dict[tuple, list] = {}
    for key in keys:
        c = middles[key[0]]
        spot = (min(int((c.x - x0) / max(x1 - x0, 1e-6) * nx), nx - 1),
                min(int((c.y - y0) / max(y1 - y0, 1e-6) * ny), ny - 1))
        sheets.setdefault(spot, []).append(key)
    for spot, mine in sorted(sheets.items()):
        lids, box = {}, [np.inf, np.inf, -np.inf, -np.inf]
        for key in mine:
            v = np.vstack(scene.parts[key].verts)
            box = [*np.minimum(box[:2], v[:, :2].min(axis=0)),
                   *np.maximum(box[2:], v[:, :2].max(axis=0))]
            c = middles[key[0]]
            up = float(np.median(v[:, 2]) - rasters.ground_z(c.x, c.y))
            lids[key[0]] = max(up, lids.get(key[0], 0.0))
        name = ROOF_PHOTO if len(sheets) == 1 else f"{ROOF_PHOTO}_{spot[0]}{spot[1]}"
        turned = np.isin(owner, list(lids)) & (np.abs(gain - 1.0) > 0.03)
        scene.photos[name] = aerial.roof_photo(
            box, rasters.ground_z, [(outlines[g].buffer(1.0), h) for g, h in lids.items()],
            light=list(zip(tris[turned], gain[turned], strict=True)))
        scene.material(name, (0.5, 0.5, 0.48), roughness=0.95, photo=name)
        for key in mine:
            old = scene.parts.pop(key)
            new = scene.mesh(key[0], "roof", name)
            for v, f in zip(old.verts, _own_faces(old), strict=True):
                new.add(v, f)
    return len(middles)


def _roof_triangles(scene: Scene, keys, rasters: Rasters):
    """The upward faces of the roofs as x, y, height above ground; their normals and buildings."""
    tris, owner = [np.zeros((0, 3, 3))], []
    for key in keys:
        old = scene.parts[key]
        for v, f in zip(old.verts, _own_faces(old), strict=True):
            t = np.asarray(v, float)[np.asarray(f)[:, :3]]
            tris.append(t)
            owner += [key[0]] * len(t)
    tris, owner = np.concatenate(tris), np.array(owner)
    n = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    size = np.linalg.norm(n, axis=1)
    up = n[:, 2] > 0.5 * np.maximum(size, 1e-9)
    tris, n, owner = tris[up].copy(), n[up] / size[up, None], owner[up]
    if len(tris):
        tris[..., 2] -= np.asarray(rasters.ground_z(tris[..., 0], tris[..., 1]))
    return tris, n, owner


def _own_faces(mesh) -> list:
    """A mesh's faces per chunk, counted from that chunk's own first vertex."""
    out, start = [], 0
    for v, f in zip(mesh.verts, mesh.faces, strict=True):
        out.append(f - start)
        start += len(v)
    return out


def roof_grey(poly, rasters: Rasters, scale: float | None) -> str | None:
    """Neutral grey whose lightness is the measured brightness of the roof's lidar
    returns. Hue is not measured, so none is invented."""
    import shapely

    if scale is None or rasters.roof_intensity is None:
        return None
    minx, miny, maxx, maxy = poly.bounds
    r0, c0 = rasters.cell(minx, miny)
    r1, c1 = rasters.cell(maxx, maxy)
    window = rasters.roof_intensity[r0:r1 + 1, c0:c1 + 1]
    xs = rasters.x0 + (np.arange(c0, c1 + 1) + 0.5) * rasters.res
    ys = rasters.y0 + (np.arange(r0, r1 + 1) + 0.5) * rasters.res
    gx, gy = np.meshgrid(xs, ys)
    values = window[shapely.contains_xy(poly, gx, gy) & np.isfinite(window)]
    if len(values) < 4:
        return None
    level = 0.25 + 0.55 * float(np.clip(np.median(values) / scale, 0, 1))
    v = round(level * 255)
    return f"#{v:02x}{v:02x}{v:02x}"


def _checks(site, cfg, rasters, report, polys, cch_heights) -> dict:
    """Compare the world with official data it was not built from."""
    folder = site.root / cfg.open_data if cfg.open_data else None
    if folder is None or not folder.exists():
        return {}
    from .opendata import FT, contour_check, contour_lines, height_check

    out = {"vertical_shift_applied_m": cfg.vertical_shift_m,
           "horizontal_shift_applied_m": list(cfg.horizontal_shift_m)}
    for key, fld in (("cch_contours_5ft", "ELEVATION"), ("state_contours_100ft", "contour")):
        path = folder / f"{key}.json"
        if path.exists():
            out[key] = contour_check(rasters, contour_lines(json.loads(path.read_text()), fld, FT))
    campus = [r for r in report if r["campus"]]
    out["heights_vs_cch"] = height_check(
        [(p, r["height_m"]) for p, r in zip(polys, campus, strict=False)], cch_heights)
    from .opendata import region_summary

    out["region"] = region_summary(folder)
    return out


def _sources(site, cfg, has_lidar: bool, aerial=None, around=None) -> dict:
    """Where every part of the world came from."""
    out = {}
    folder = site.root / cfg.open_data if cfg.open_data else None
    if folder is not None and (folder / "provenance.json").exists():
        out.update(json.loads((folder / "provenance.json").read_text()))
    if has_lidar:
        out["lidar"] = {"title": "Airborne lidar point cloud", "tiles": cfg.lidar_tiles}
    if around is not None:
        out["terrain_round"] = {**around.meta["ground"], "retrieved": around.meta["retrieved"],
                                "used_for": "the ridges, the city and the sea round the campus"}
        out["picture_round"] = {"title": around.meta["picture"]["source"],
                                **{k: around.meta["picture"][k]
                                   for k in ("url", "licence", "credit")},
                                "retrieved": around.meta["retrieved"],
                                "used_for": "the same ground, seen from above"}
    if aerial is not None:
        out["aerial"] = {"title": aerial.meta.get("source"), "used_for": "roofs, ground colour",
                         "sun_taken_off_the_roofs": aerial.sun,
                         **{k: aerial.meta.get(k) for k in
                            ("url", "date", "licence", "credit", "retrieved", "lean")}}
    out["campus_map"] = {"title": "Campus map layers (buildings, trees, props, doors)",
                         "file": "layers.yaml"}
    out["style_sheets"] = {"title": "Building style sheets, one cited photo each",
                           "folder": cfg.styles}
    return out


def _int(value) -> int | None:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


# ---- exporters ---------------------------------------------------------------------


TEXTURE_DIR = Path(__file__).parent / "textures"
PLANAR_GROUPS = ("ground", "terrain")     # textured straight down; everything else per face
VERTICAL_CLASSES = ("curb", "wall", "stairs")   # mostly upright faces: a top-down texture streaks
# Classes that keep their texture in a `lite` world even though `lite` means "drop them".
# A trunk is one of the things the rover's camera is nearest to and has to recognise, and a
# smooth grey one does not read as a tree; bark is a single shared image.
LITE_TEXTURED = ("tree", "canopy", "rail", "fence", "gate")
# Walls and roofs as well, for a world the camera works in rather than one to share: at
# close range flat colour does not read as plaster. It is not the default because a
# textured face cannot share its vertices with its neighbours, which on the UH corridor
# costs about 30 MB — most of what `lite` saves.
# Garden walls and steps too: they stand at the edge of the path the rover drives.
LITE_TEXTURED_WALLS = (*LITE_TEXTURED, "building", "roof", "wall", "stairs")


def texture_info() -> dict:
    return json.loads((TEXTURE_DIR / "textures.json").read_text())


def texture_file(name: str, tiles: dict | None = None) -> Path:
    """The committed image behind a texture name: a JPEG tile, or a PNG for a cut-out."""
    tiles = tiles or texture_info()
    return TEXTURE_DIR / tiles.get(name, {}).get("file", f"{name}.jpg")


@cache
def tile_mean(name: str) -> float:
    """Linear mean of a committed greyscale tile: what it multiplies a colour down by.

    The tiles average about 0.7, so without the photographed sets a measured wall came out
    30 % under its measurement. A `tint` material is raised by this to cancel it."""
    from PIL import Image

    from .pbr import _to_linear

    with Image.open(TEXTURE_DIR / f"{name}.jpg") as im:
        return float(_to_linear(np.asarray(im.convert("L"))).mean())


def _raised(color, gain: float) -> list[float]:
    """`color` times `gain`, held at 1, which is as bright as a base colour may be."""
    return [min(float(c) * gain, 1.0) for c in color]


def part_arrays(scene: Scene, key, tiles: dict, textured: bool = True):
    """(positions, faces, uv or None, shade or None) for one part, in local Z-up meters.

    Ground parts keep their vertices and get top-down texture coordinates. Other
    textured parts get one vertex per face corner, mapped along the face, so a
    wall's texture runs along the wall and up it. `shade` is the per-vertex brightness the
    part carries (`Mesh.shades`), lined up with the positions handed back."""
    group, _, material = key
    verts, faces = scene.parts[key].arrays()
    shade = scene.parts[key].shade_array()
    local = verts - np.asarray(scene.origin)
    texture = scene.materials[material].get("texture")
    photo = scene.photos.get(scene.materials[material].get("photo"))
    if photo is not None and len(faces):
        return local, faces, photo.uv(verts), shade
    if texture is None or len(faces) == 0 or not textured:
        return local, faces, None, shade
    tile = float(tiles[texture]["tile_m"])
    if group.split("/")[0] in PLANAR_GROUPS and key[1] not in VERTICAL_CLASSES:
        return local, faces, local[:, :2] / tile, shade
    if group.split("/")[0] == "trees":       # rounded shapes: wrap around, keep vertices shared
        return local, faces, np.c_[(local[:, 0] + local[:, 1]) * 0.7, local[:, 2]] / tile, shade
    tri = local[faces]                                         # (m, 3, 3)
    normal = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    normal /= np.linalg.norm(normal, axis=1, keepdims=True) + 1e-12
    flat = np.abs(normal[:, 2]) >= 0.7
    tangent = np.c_[-normal[:, 1], normal[:, 0]]
    tangent /= np.linalg.norm(tangent, axis=1, keepdims=True) + 1e-12
    along = tri[:, :, 0] * tangent[:, None, 0] + tri[:, :, 1] * tangent[:, None, 1]
    u = np.where(flat[:, None], tri[:, :, 0], along)
    v = np.where(flat[:, None], tri[:, :, 1], tri[:, :, 2])
    uv = np.stack([u, v], axis=-1).reshape(-1, 2) / tile
    pos, corners = tri.reshape(-1, 3), np.arange(len(tri) * 3).reshape(-1, 3)
    if shade is None:
        return pos, corners, uv, None
    # A stained wall is cut fine: corners that agree in everything are written once.
    shade = shade[faces.ravel()]
    same = np.c_[pos, uv, np.repeat(normal, 3, axis=0), shade]
    _, first, back = np.unique(same.round(3), axis=0, return_index=True, return_inverse=True)
    return pos[first], back.reshape(-1, 3), uv[first], shade[first]


def shade_groups(shade: np.ndarray, faces: np.ndarray, most: int = 12) -> list:
    """`[(rgb, face indices)]`: a part's faces sorted into at most `most` tones.

    USD's preview material cannot multiply a colour per vertex into a texture, so a surface
    whose colour drifts wears a few shades of its material instead of one. The tones are the
    median cut of what is there, on steps of 0.04: enough that a lawn does not show the seams,
    few enough that materials are shared between parts."""
    if shade.ndim == 1:
        shade = np.repeat(shade[:, None], 3, axis=1)
    tone = shade[faces].mean(axis=1)
    boxes = [np.arange(len(tone))]
    while len(boxes) < most:
        spread = [np.ptp(tone[b], axis=0).max() * (len(b) > 1) for b in boxes]
        k = int(np.argmax(spread))
        if spread[k] < 0.08:
            break
        b = boxes.pop(k)
        axis = int(np.argmax(np.ptp(tone[b], axis=0)))
        cut = (tone[b, axis].min() + tone[b, axis].max()) / 2
        low = tone[b, axis] <= cut
        boxes += [b[low], b[~low]]
    out: dict = {}
    for b in boxes:
        rgb = tuple((np.round(tone[b].mean(axis=0) / 0.04) * 0.04).round(2).tolist())
        out.setdefault(rgb, []).append(b)
    return [(rgb, np.concatenate(bs)) for rgb, bs in sorted(out.items())]


def _glb_scale(scale) -> list:
    """Node scale in glTF's Y-up axes from a world scale (one number or (sx, sy, sz))."""
    sx, sy, sz = (scale, scale, scale) if np.isscalar(scale) else scale
    return [float(sx), float(sz), float(sy)]


def shrink(data: bytes, max_px: int | None, alpha: bool = False) -> bytes:
    """The same image, no wider or taller than `max_px`. Tiling textures halve cleanly, so
    the material keeps its scale and joints; only the detail the viewer cannot resolve goes.
    A cut-out card (`alpha`) stays a PNG, because its transparency is what shapes it."""
    if not max_px:
        return data
    import io

    from PIL import Image

    img = Image.open(io.BytesIO(data))
    if max(img.size) <= max_px:
        return data
    scale = max_px / max(img.size)
    size = (max(1, round(img.width * scale)), max(1, round(img.height * scale)))
    if alpha:
        # colour and cut-out apart: resized together, the clear part's colour is thrown away,
        # and a leaf seen from afar is averaged with the black that is left there
        whole = img.convert("RGBA")
        img = whole.convert("RGB").resize(size, Image.LANCZOS)
        img.putalpha(whole.getchannel("A").resize(size, Image.LANCZOS))
    else:
        img = img.convert("RGB").resize(size, Image.LANCZOS)
    out = io.BytesIO()
    if alpha:
        img.save(out, "PNG", optimize=True)
    else:
        img.save(out, "JPEG", quality=85, optimize=True)
    return out.getvalue()


def gltf_normals(pos: np.ndarray, faces: np.ndarray) -> np.ndarray:
    """One normal per vertex, in glTF's Y-up axes, leaving the index buffer alone.

    For what is large and has its edges drawn apart already (the ground) or is all curve (a
    crown): splitting corners more than doubled the UH objects file, because a scanned tree is
    mostly disconnected triangles. What is built is shaded by `edged` instead."""
    from .isaac import smooth_normals

    n = smooth_normals(np.asarray(pos, dtype=float), faces)[0]
    return np.c_[n[:, 0], n[:, 2], -n[:, 1]].astype(np.float32)


# Whose shading is taken as it lies: ground in its own pieces, and leaves.
SOFT_GROUPS = {"ground", "terrain", "trees", "plants", "turf", "litter", "surroundings"}
SOFT_CLASSES = {"tree", "canopy", "grass", "planter", "background"}


def edged(pos, faces, *more):
    """A mesh with its edges sharp and its curves round, for glTF, whose vertices have one normal
    each: (positions, normals in glTF's axes, faces, whatever `more` held for each vertex).

    `Mesh.box` shares its eight corners among six faces. One normal for each of those turned every
    window frame, bin and vending machine into a pillow."""
    source, n, faces = crease(pos, faces)
    return (np.asarray(pos)[source], np.c_[n[:, 0], n[:, 2], -n[:, 1]].astype(np.float32), faces,
            *[None if m is None else np.asarray(m)[source] for m in more])


def export_glb(scene: Scene, path: Path, lite: bool = False, only=None,
               instances: bool = True, assets: Path | None = None,
               max_texture_px: int | None = None, lite_textured=LITE_TEXTURED) -> None:
    """Binary glTF with embedded textures. glTF is Y-up, so (x, y, z) is written as
    (x, z, -y). Node names are "group|class|material", which the viewer reads back.

    `lite` keeps textures on the ground only (walls and roofs become flat colour, which
    also lets their vertices be shared: the file is far smaller). `only(key)` keeps just
    the parts whose (group, class, material) key it accepts; `instances=False` leaves out
    shared models. `max_texture_px` shrinks the photographed maps to that longest side, for
    a file that has to be downloaded before anyone can look at it. `lite_textured` names the
    classes that keep their texture anyway."""
    import struct

    from .pbr import ensure_tint, load_pbr

    tiles = texture_info()
    pbr_sets = load_pbr(assets)          # colour + relief, when fetch-pbr has run
    blob = bytearray()
    views, accessors, meshes, nodes, materials, images, textures = [], [], [], [], [], [], []
    material_index: dict[str, int] = {}
    texture_index: dict[str, int] = {}

    def view(data: bytes, target: int | None = None) -> int:
        while len(blob) % 4:
            blob.append(0)
        entry = {"buffer": 0, "byteOffset": len(blob), "byteLength": len(data)}
        if target:
            entry["target"] = target
        blob.extend(data)
        views.append(entry)
        return len(views) - 1

    def accessor(array: np.ndarray, kind: str, component: int, target: int,
                 bounds: bool = False) -> int:
        entry = {"bufferView": view(array.tobytes(), target), "componentType": component,
                 "count": int(len(array)), "type": kind}
        if bounds:
            entry["min"] = [float(v) for v in array.min(axis=0)]
            entry["max"] = [float(v) for v in array.max(axis=0)]
        accessors.append(entry)
        return len(accessors) - 1

    def material_id(name: str, textured: bool = True) -> int:
        key = (name, textured)
        if key in material_index:
            return material_index[key]
        m = scene.materials[name]
        pbr = {"baseColorFactor": [*m["color"], m["opacity"]],
               "roughnessFactor": m["roughness"], "metallicFactor": m["metallic"]}
        entry = {"name": name, "pbrMetallicRoughness": pbr}
        if m.get("cutout"):
            entry.update(alphaMode="BLEND", doubleSided=True)
        if m.get("photo") in scene.photos:
            label = hashlib.sha1(scene.photos[m["photo"]].jpeg).hexdigest()[:12]
            if label not in texture_index:
                images.append({"bufferView": view(scene.photos[m["photo"]].jpeg),
                               "mimeType": "image/jpeg", "name": m["photo"]})
                textures.append({"source": len(images) - 1, "sampler": 0})
                texture_index[label] = len(textures) - 1
            pbr["baseColorFactor"] = [1.0, 1.0, 1.0, m["opacity"]]
            pbr["baseColorTexture"] = {"index": texture_index[label]}
        elif m.get("texture") and textured:
            tex = m["texture"]

            def image_for(label: str, data: bytes, mime: str = "image/jpeg") -> int:
                if label not in texture_index:
                    images.append({"bufferView": view(data if mime == "image/png"
                                                      else shrink(data, max_texture_px)),
                                   "mimeType": mime, "name": label})
                    textures.append({"source": len(images) - 1, "sampler": 0})
                    texture_index[label] = len(textures) - 1
                return texture_index[label]

            photo = pbr_sets.get(tex)
            # Paint covers the surface's colour but not its relief: it keeps its own flat
            # colour and takes only the normal map, so white road paint stays white instead
            # of being multiplied down by the asphalt under it. Everything else takes the
            # photographed colour, which already carries what the tint stood in for. glTF
            # has a normal map slot but no ambient occlusion/roughness packing like USD's,
            # so the relief is what crosses over.
            if m.get("cutout"):
                pbr["baseColorTexture"] = {"index": image_for(
                    tex, texture_file(tex, tiles).read_bytes(), "image/png")}
            elif m.get("paint"):
                pass
            elif photo and m.get("tint") and (rec := ensure_tint(photo)):
                # The colour here was measured -- a wall off UH's photograph, a leaf, a
                # roof -- so the photograph supplies the variation and nothing else. The
                # headroom is what the normalised map leaves above its own mean, and the
                # colour is raised by it so the two multiply back to the measurement.
                gain = float(rec["headroom"])
                pbr["baseColorFactor"] = [*_raised(m["color"], gain), m["opacity"]]
                pbr["baseColorTexture"] = {"index": image_for(
                    f"{tex}_tint", photo["files"]["tint"].read_bytes())}
            elif photo and "albedo" in photo["files"]:
                pbr["baseColorFactor"] = [1.0, 1.0, 1.0, m["opacity"]]
                pbr["baseColorTexture"] = {"index": image_for(
                    f"{tex}_albedo", photo["files"]["albedo"].read_bytes())}
            else:
                if m.get("tint"):
                    pbr["baseColorFactor"] = [*_raised(m["color"], 1.0 / tile_mean(tex)),
                                              m["opacity"]]
                pbr["baseColorTexture"] = {
                    "index": image_for(tex, (TEXTURE_DIR / f"{tex}.jpg").read_bytes())}
            if photo and "normal" in photo["files"]:
                entry["normalTexture"] = {
                    "index": image_for(f"{tex}_normal",
                                       photo["files"]["normal"].read_bytes())}
        materials.append(entry)
        material_index[key] = len(materials) - 1
        return material_index[key]

    for key in sorted(scene.parts):
        if only is not None and not only(key):
            continue
        textured = (not lite) or key[1] in lite_textured or (
            key[0].split("/")[0] in PLANAR_GROUPS and key[1] not in VERTICAL_CLASSES)
        pos, faces, uv, shade = part_arrays(scene, key, tiles, textured)
        if len(faces) == 0:
            continue
        if key[0].split("/")[0] in SOFT_GROUPS or key[1] in SOFT_CLASSES:
            normals = gltf_normals(pos, faces)
        else:
            pos, normals, faces, uv, shade = edged(pos, faces, uv, shade)
        yup = np.c_[pos[:, 0], pos[:, 2], -pos[:, 1]].astype(np.float32)
        attributes = {"POSITION": accessor(yup, "VEC3", 5126, 34962, bounds=True),
                      "NORMAL": accessor(normals, "VEC3", 5126, 34962)}
        if uv is not None:
            if scene.materials[key[2]].get("photo") in scene.photos:
                uv = np.c_[uv[:, 0], 1.0 - uv[:, 1]]           # glTF counts v from the top
            attributes["TEXCOORD_0"] = accessor(uv.astype(np.float32), "VEC2", 5126, 34962)
        if shade is not None:
            # glTF multiplies COLOR_0 into the base colour, so a grey carries brightness and
            # nothing else, and three numbers say how this spot's colour differs from its
            # class: the material still says what colour the surface is.
            if shade.ndim == 1:
                shade = np.repeat(shade[:, None], 3, axis=1)
            attributes["COLOR_0"] = accessor(shade.astype(np.float32), "VEC3", 5126, 34962)
        indices = accessor(faces.astype(np.uint32).ravel(), "SCALAR", 5125, 34963)
        name = "|".join(key)
        meshes.append({"name": name, "primitives": [{
            "attributes": attributes, "indices": indices,
            "material": material_id(key[2], textured)}]})
        nodes.append({"name": name, "mesh": len(meshes) - 1})

    # Shared models: each written once, then one node per placement.
    ox, oy, oz = scene.origin
    asset_mesh: dict[str, int] = {}
    shared_tex: dict[str, int] = {}
    for inst in (scene.instances if instances else []):
        asset = scene.assets[inst.asset]
        if inst.asset not in asset_mesh:
            prims = []
            for i, p in enumerate(asset.prims):
                verts, tris, p_uv = p.verts, p.faces, p.uv
                if p.normals is not None:
                    normals = np.c_[p.normals[:, 0], p.normals[:, 2],
                                    -p.normals[:, 1]].astype(np.float32)
                elif asset.cls in SOFT_CLASSES or p.image is not None:
                    normals = gltf_normals(verts, tris)
                else:
                    verts, normals, tris, p_uv = edged(verts, tris, p_uv)
                yup = np.c_[verts[:, 0], verts[:, 2], -verts[:, 1]].astype(np.float32)
                attributes = {"POSITION": accessor(yup, "VEC3", 5126, 34962, bounds=True),
                              "NORMAL": accessor(normals, "VEC3", 5126, 34962)}
                pbr = {"baseColorFactor": [*p.color, 1.0], "roughnessFactor": p.roughness,
                       "metallicFactor": p.metallic}
                extra = {}
                if p_uv is not None and p.image is not None:
                    uv = np.c_[p_uv[:, 0], 1.0 - p_uv[:, 1]].astype(np.float32)
                    attributes["TEXCOORD_0"] = accessor(uv, "VEC2", 5126, 34962)
                    key = hashlib.sha1(p.image).hexdigest()      # one copy of a shared texture
                    if key not in shared_tex:
                        images.append({"bufferView": view(shrink(p.image, max_texture_px,
                                                                 p.alpha)),
                                       "name": key[:8],
                                       "mimeType": "image/png" if p.alpha else "image/jpeg"})
                        textures.append({"source": len(images) - 1, "sampler": 0})
                        shared_tex[key] = len(textures) - 1
                    pbr["baseColorTexture"] = {"index": shared_tex[key]}
                    if p.alpha:
                        extra = {"alphaMode": "MASK", "alphaCutoff": 0.5, "doubleSided": True}
                materials.append({"name": f"{asset.name}_{i}", "pbrMetallicRoughness": pbr,
                                  **extra})
                prims.append({"attributes": attributes, "material": len(materials) - 1,
                              "indices": accessor(tris.astype(np.uint32).ravel(), "SCALAR",
                                                  5125, 34963)})
            meshes.append({"name": f"asset|{asset.cls}|{asset.name}", "primitives": prims})
            asset_mesh[inst.asset] = len(meshes) - 1
        qw, qx, qy, qz = inst.turn()
        extras = {"extras": {"tint": inst.tint}} if inst.tint else {}
        nodes.append({**extras, "name": f"{inst.group}|{asset.cls}|{asset.name}",
                      "mesh": asset_mesh[inst.asset],
                      "translation": [inst.x - ox, inst.z - oz, -(inst.y - oy)],
                      "rotation": [qx, qz, -qy, qw],
                      "scale": _glb_scale(inst.scale)})

    doc = {"asset": {"version": "2.0", "generator": "campus-rover"}, "scene": 0,
           "scenes": [{"nodes": list(range(len(nodes)))}], "nodes": nodes, "meshes": meshes,
           "materials": materials, "accessors": accessors, "bufferViews": views,
           "buffers": [{"byteLength": len(blob)}]}
    if textures:
        doc.update(textures=textures, images=images,
                   samplers=[{"magFilter": 9729, "minFilter": 9987, "wrapS": 10497,
                              "wrapT": 10497}])
    text = json.dumps(doc, separators=(",", ":")).encode()
    text += b" " * (-len(text) % 4)
    while len(blob) % 4:
        blob.append(0)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as f:
        f.write(struct.pack("<4sII", b"glTF", 2, 12 + 8 + len(text) + 8 + len(blob)))
        f.write(struct.pack("<I4s", len(text), b"JSON") + text)
        f.write(struct.pack("<I4s", len(blob), b"BIN\x00") + bytes(blob))


def export_usd(scene: Scene, path: Path, collision: bool = True, assets: Path | None = None,
               when=None, sky: str = "partly_cloudy", smooth_deg: float = 45.0,
               camera=None, camera_start=None) -> dict:
    """OpenUSD for Isaac Sim: Z up, meters, a semantic label and a material on every mesh,
    collision on the static world, a physics scene, and a sky and sun over Manoa.

    `assets` is the site's asset cache. When it holds material sets fetched by `fetch-pbr`
    they replace the flat tinted tiles with colour, relief and roughness, and a sky image
    fetched by `fetch-sky` lights the scene. Without them the export is what it always was.
    Returns a note of what was used, for the build report."""
    import shutil

    from . import isaac
    from .pbr import ensure_tint, load_pbr
    from .usd_export import _require_usd

    Gf, Sdf, Usd, UsdGeom, UsdPhysics, UsdSemantics, Vt = _require_usd()
    from pxr import UsdLux, UsdShade

    pbr_sets = load_pbr(assets)
    copied_maps: set = set()
    used_pbr: list[str] = []

    tiles = texture_info()
    path.parent.mkdir(parents=True, exist_ok=True)
    stage = Usd.Stage.CreateNew(str(path))
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
    UsdGeom.SetStageMetersPerUnit(stage, 1.0)
    world = UsdGeom.Xform.Define(stage, "/World")
    stage.SetDefaultPrim(world.GetPrim())
    isaac.add_physics_scene(stage, UsdPhysics, Gf)
    if when is None:
        import datetime as _dt

        when = _dt.datetime(2026, 3, 21, 10, 30)      # equinox mid-morning: a neutral default
    hdri = isaac.hdri_for(assets, sky)
    if hdri is not None:
        (path.parent / "skies").mkdir(parents=True, exist_ok=True)
        shutil.copy(hdri, path.parent / "skies" / hdri.name)
    lighting = isaac.add_sky(stage, UsdLux, UsdGeom, Gf, Sdf, when, sky, hdri)
    cam_info = (isaac.add_camera(stage, UsdGeom, Gf, Sdf, camera, camera_start)
                if camera is not None else None)
    ox, oy, oz = scene.origin
    stage.GetRootLayer().customLayerData = {
        "campus:site": str(scene.meta.get("site", "")),
        "campus:crs": str(scene.meta.get("crs", "")),
        "campus:originOffset": Gf.Vec3d(ox, oy, oz),
        "campus:note": "world xyz = CRS xyz - originOffset; Z up; meters",
    }
    looks = {}

    def look(name: str, shade=(1.0, 1.0, 1.0), suffix: str = ""):
        """The material `name`, or that material a shade lighter, darker or greener."""
        m = scene.materials[name]
        base = f"/World/Looks/{_usd_name(name)}{suffix}"
        mat = UsdShade.Material.Define(stage, base)
        pbr = pbr_sets.get(m.get("texture") or "")
        if pbr and m.get("tint"):
            ensure_tint(pbr)
        if pbr and isaac.bind_pbr(stage, base, pbr, m["color"], path.parent, UsdShade, Sdf, Gf,
                                  copied_maps, paint=bool(m.get("paint")),
                                  as_tint=bool(m.get("tint")), shade=shade):
            used_pbr.append(m["texture"])
            return mat
        shader = UsdShade.Shader.Define(stage, f"{base}/Shader")
        shader.CreateIdAttr("UsdPreviewSurface")
        diffuse = shader.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f)
        shader.CreateInput("roughness", Sdf.ValueTypeNames.Float).Set(m["roughness"])
        shader.CreateInput("metallic", Sdf.ValueTypeNames.Float).Set(m["metallic"])
        if m.get("ior"):
            shader.CreateInput("ior", Sdf.ValueTypeNames.Float).Set(m["ior"])
        photo = scene.photos.get(m.get("photo"))
        if m.get("texture") or photo:
            (path.parent / "textures").mkdir(exist_ok=True)
            if photo:
                image = path.parent / "textures" / f"{_usd_name(m['photo'])}.jpg"
                image.write_bytes(photo.jpeg)
            else:
                image = texture_file(m["texture"], tiles)
                shutil.copy(image, path.parent / "textures")
            reader = UsdShade.Shader.Define(stage, f"{base}/st")
            reader.CreateIdAttr("UsdPrimvarReader_float2")
            reader.CreateInput("varname", Sdf.ValueTypeNames.Token).Set("st")
            tex = UsdShade.Shader.Define(stage, f"{base}/Texture")
            tex.CreateIdAttr("UsdUVTexture")
            tex.CreateInput("file", Sdf.ValueTypeNames.Asset).Set(f"./textures/{image.name}")
            tex.CreateInput("wrapS", Sdf.ValueTypeNames.Token).Set("repeat")
            tex.CreateInput("wrapT", Sdf.ValueTypeNames.Token).Set("repeat")
            gain = 1.0 / tile_mean(m["texture"]) if m.get("tint") and not photo else 1.0
            tex.CreateInput("scale", Sdf.ValueTypeNames.Float4).Set(
                Gf.Vec4f(*map(float, shade), 1.0) if photo
                else Gf.Vec4f(*_raised([c * float(k) for c, k in zip(m["color"], shade,
                                                                     strict=True)], gain), 1.0))
            tex.CreateInput("st", Sdf.ValueTypeNames.Float2).ConnectToSource(
                reader.ConnectableAPI(), "result")
            tex.CreateOutput("rgb", Sdf.ValueTypeNames.Float3)
            diffuse.ConnectToSource(tex.ConnectableAPI(), "rgb")
            if m.get("cutout"):                 # the bars of a railing: the mask's alpha
                tex.CreateOutput("a", Sdf.ValueTypeNames.Float)
                opacity = shader.CreateInput("opacity", Sdf.ValueTypeNames.Float)
                opacity.ConnectToSource(tex.ConnectableAPI(), "a")
                shader.CreateInput("opacityThreshold", Sdf.ValueTypeNames.Float).Set(0.5)
        else:
            diffuse.Set(Gf.Vec3f(*(float(c * k) for c, k in zip(m["color"], shade, strict=True))))
        mat.CreateSurfaceOutput().ConnectToSource(shader.ConnectableAPI(), "surface")
        return mat

    for name in scene.materials:
        looks[name] = look(name)
    for key in sorted(scene.parts):
        group, cls, material = key
        local, faces, uv, shade = part_arrays(scene, key, tiles)
        if len(faces) == 0:
            continue
        prim_path = "/World/" + "/".join(_usd_name(p) for p in group.split("/"))
        for depth in range(2, prim_path.count("/") + 1):
            UsdGeom.Xform.Define(stage, "/".join(prim_path.split("/")[:depth + 1]))
        m = UsdGeom.Mesh.Define(stage, f"{prim_path}/{_usd_name(cls)}__{_usd_name(material)}")
        local = local.astype(np.float32)
        m.CreatePointsAttr(Vt.Vec3fArray.FromNumpy(local))
        m.CreateFaceVertexCountsAttr(Vt.IntArray.FromNumpy(np.full(len(faces), 3, dtype=np.int32)))
        m.CreateFaceVertexIndicesAttr(Vt.IntArray.FromNumpy(faces.astype(np.int32).ravel()))
        m.CreateSubdivisionSchemeAttr().Set(UsdGeom.Tokens.none)
        m.CreateDoubleSidedAttr().Set(cls in ("tree", "canopy")
                                      or bool(scene.materials[material].get("cutout")))
        if smooth_deg:
            m.CreateNormalsAttr(Vt.Vec3fArray.FromNumpy(
                isaac.vertex_normals(local, faces, smooth_deg).astype(np.float32)))
            m.SetNormalsInterpolation(UsdGeom.Tokens.faceVarying)
        m.CreateDisplayColorPrimvar().Set(
            Vt.Vec3fArray([Gf.Vec3f(*scene.materials[material]["color"])]))
        m.CreateExtentAttr(Vt.Vec3fArray([Gf.Vec3f(*local.min(axis=0).tolist()),
                                          Gf.Vec3f(*local.max(axis=0).tolist())]))
        if uv is not None:
            st = UsdGeom.PrimvarsAPI(m.GetPrim()).CreatePrimvar(
                "st", Sdf.ValueTypeNames.TexCoord2fArray, UsdGeom.Tokens.vertex)
            st.Set(Vt.Vec2fArray.FromNumpy(uv.astype(np.float32)))
        UsdSemantics.LabelsAPI.Apply(m.GetPrim(), "class").CreateLabelsAttr().Set([cls])
        UsdShade.MaterialBindingAPI.Apply(m.GetPrim()).Bind(looks[material])
        if shade is not None:                    # what COLOR_0 carries in the GLB
            binding = UsdShade.MaterialBindingAPI(m.GetPrim())
            for i, (tone, mine) in enumerate(shade_groups(shade, faces)):
                label = "_" + "_".join(f"{round(v * 100):03d}" for v in tone)
                if material + label not in looks:
                    looks[material + label] = look(material, tone, label)
                part = binding.CreateMaterialBindSubset(
                    f"shade_{i}", Vt.IntArray.FromNumpy(mine.astype(np.int32)))
                UsdShade.MaterialBindingAPI.Apply(part.GetPrim()).Bind(looks[material + label])
        _tag_traversability(m.GetPrim(), cls, Sdf)
        approx = collision_for(cls, material) if collision else None
        if approx:
            UsdPhysics.CollisionAPI.Apply(m.GetPrim())
            UsdPhysics.MeshCollisionAPI.Apply(m.GetPrim()).CreateApproximationAttr().Set(approx)
            _bind_friction(stage, m.GetPrim(), cls, UsdShade, UsdPhysics)
    # Shared models: one prototype each, referenced by every placement.
    for name, asset in scene.assets.items():
        proto = f"/World/Prototypes/{_usd_name(name)}"
        UsdGeom.Xform.Define(stage, "/World/Prototypes")
        UsdGeom.Xform.Define(stage, proto)
        for i, p in enumerate(asset.prims):
            m = UsdGeom.Mesh.Define(stage, f"{proto}/part_{i}")
            pts = p.verts.astype(np.float32)
            m.CreatePointsAttr(Vt.Vec3fArray.FromNumpy(pts))
            m.CreateFaceVertexCountsAttr(
                Vt.IntArray.FromNumpy(np.full(len(p.faces), 3, dtype=np.int32)))
            m.CreateFaceVertexIndicesAttr(Vt.IntArray.FromNumpy(p.faces.astype(np.int32).ravel()))
            m.CreateSubdivisionSchemeAttr().Set(UsdGeom.Tokens.none)
            m.CreateDisplayColorPrimvar().Set(Vt.Vec3fArray([Gf.Vec3f(*p.color)]))
            m.CreateExtentAttr(Vt.Vec3fArray([Gf.Vec3f(*pts.min(axis=0).tolist()),
                                              Gf.Vec3f(*pts.max(axis=0).tolist())]))
            if smooth_deg:
                m.CreateNormalsAttr(Vt.Vec3fArray.FromNumpy(
                    isaac.vertex_normals(p.verts, p.faces, smooth_deg).astype(np.float32)))
                m.SetNormalsInterpolation(UsdGeom.Tokens.faceVarying)
            UsdSemantics.LabelsAPI.Apply(m.GetPrim(), "class").CreateLabelsAttr().Set([asset.cls])
            mat = UsdShade.Material.Define(stage, f"{proto}/Looks/part_{i}")
            shader = UsdShade.Shader.Define(stage, f"{proto}/Looks/part_{i}/Shader")
            shader.CreateIdAttr("UsdPreviewSurface")
            diffuse = shader.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f)
            shader.CreateInput("roughness", Sdf.ValueTypeNames.Float).Set(float(p.roughness))
            shader.CreateInput("metallic", Sdf.ValueTypeNames.Float).Set(float(p.metallic))
            if p.uv is not None and p.image is not None:
                (path.parent / "textures").mkdir(exist_ok=True)
                tex_name = f"{hashlib.sha1(p.image).hexdigest()[:12]}.{'png' if p.alpha else 'jpg'}"
                (path.parent / "textures" / tex_name).write_bytes(p.image)
                st = UsdGeom.PrimvarsAPI(m.GetPrim()).CreatePrimvar(
                    "st", Sdf.ValueTypeNames.TexCoord2fArray, UsdGeom.Tokens.vertex)
                st.Set(Vt.Vec2fArray.FromNumpy(p.uv.astype(np.float32)))
                reader = UsdShade.Shader.Define(stage, f"{proto}/Looks/part_{i}/st")
                reader.CreateIdAttr("UsdPrimvarReader_float2")
                reader.CreateInput("varname", Sdf.ValueTypeNames.Token).Set("st")
                tex = UsdShade.Shader.Define(stage, f"{proto}/Looks/part_{i}/Texture")
                tex.CreateIdAttr("UsdUVTexture")
                tex.CreateInput("file", Sdf.ValueTypeNames.Asset).Set(f"./textures/{tex_name}")
                if tuple(p.color) != (1.0, 1.0, 1.0):       # as `baseColorFactor` in the GLB
                    tex.CreateInput("scale", Sdf.ValueTypeNames.Float4).Set(
                        Gf.Vec4f(*map(float, p.color), 1.0))
                tex.CreateInput("st", Sdf.ValueTypeNames.Float2).ConnectToSource(
                    reader.ConnectableAPI(), "result")
                tex.CreateOutput("rgb", Sdf.ValueTypeNames.Float3)
                diffuse.ConnectToSource(tex.ConnectableAPI(), "rgb")
                if p.alpha:                      # leaves: the texture's alpha cuts the shape out
                    tex.CreateOutput("a", Sdf.ValueTypeNames.Float)
                    shader.CreateInput("opacity", Sdf.ValueTypeNames.Float).ConnectToSource(
                        tex.ConnectableAPI(), "a")
                    shader.CreateInput("opacityThreshold", Sdf.ValueTypeNames.Float).Set(0.5)
            else:
                diffuse.Set(Gf.Vec3f(*p.color))
            mat.CreateSurfaceOutput().ConnectToSource(shader.ConnectableAPI(), "surface")
            UsdShade.MaterialBindingAPI.Apply(m.GetPrim()).Bind(mat)
            if collision and asset.cls in MODEL_COLLISION:
                UsdPhysics.CollisionAPI.Apply(m.GetPrim())
                UsdPhysics.MeshCollisionAPI.Apply(m.GetPrim()).CreateApproximationAttr().Set(
                    MODEL_COLLISION[asset.cls])
        UsdGeom.Imageable(stage.GetPrimAtPath(proto)).MakeInvisible()
    # Thousands of plants and props: one UsdGeomPointInstancer per (group, prototype) rather
    # than a prim each. That is how a renderer wants to be given a crowd of identical things,
    # and it keeps the stage small enough to open. The per-instance `ids` survive into
    # Replicator, so instance segmentation still tells one tree from the next.
    by_group: dict[tuple, list] = {}
    for n, inst in enumerate(scene.instances):
        by_group.setdefault((inst.group, inst.asset), []).append((n, inst))
    instancer_count = 0
    for (group, asset_name), items in sorted(by_group.items()):
        asset = scene.assets[asset_name]
        parent = "/World/" + "/".join(_usd_name(p) for p in group.split("/"))
        for depth in range(2, parent.count("/") + 1):
            UsdGeom.Xform.Define(stage, "/".join(parent.split("/")[:depth + 1]))
        pi_path = f"{parent}/{_usd_name(asset_name)}_group"
        pi = UsdGeom.PointInstancer.Define(stage, pi_path)
        # The prototype is a child of the instancer that references the shared geometry under
        # /World/Prototypes. A PointInstancer's children are not drawn on their own, so the
        # model does not also appear sitting at the origin; and because it is a reference, the
        # mesh is still stored once however many instancers use it. Visibility is set back to
        # inherited here: the shared original is hidden, and an invisible prototype would make
        # every instance invisible too.
        #
        # A crown, a bush or a patch of lawn has its own colour (`Instance.tint`: the aerial
        # photograph's, for a crown). An instancer cannot dye one copy, so the colours are
        # sorted into a few tones and each is a prototype that refers to the same shape and
        # says only what colour its leaves are.
        dyed = np.array([inst.tint or (1.0, 1.0, 1.0) for _, inst in items], dtype=float)
        which = np.zeros(len(items), dtype=int)
        leafy = [i for i, p in enumerate(asset.prims) if p.alpha and p.image is not None]
        tones = shade_groups(dyed, np.arange(len(items))[:, None], most=8) if leafy else \
            [((1.0, 1.0, 1.0), np.arange(len(items)))]
        for k, (tone, mine) in enumerate(tones):
            which[mine] = k
            proto_path = f"{pi_path}/Proto" + (f"_{k}" if k else "")
            proto = UsdGeom.Xform.Define(stage, proto_path)
            proto.GetPrim().GetReferences().AddInternalReference(
                f"/World/Prototypes/{_usd_name(asset_name)}")
            UsdGeom.Imageable(proto.GetPrim()).MakeVisible()
            pi.CreatePrototypesRel().AddTarget(proto_path)
            for i in leafy if tone != (1.0, 1.0, 1.0) else ():
                leaf = UsdShade.Shader(stage.OverridePrim(f"{proto_path}/Looks/part_{i}/Texture"))
                leaf.CreateInput("scale", Sdf.ValueTypeNames.Float4).Set(Gf.Vec4f(
                    *(float(c) * t for c, t in zip(asset.prims[i].color, tone, strict=True)),
                    1.0))
        positions, orients, scales, ids = [], [], [], []
        for n, inst in items:
            positions.append(Gf.Vec3f(float(inst.x - ox), float(inst.y - oy),
                                      float(inst.z - oz)))
            orients.append(Gf.Quath(*(float(q) for q in inst.turn())))
            sx, sy, sz = (inst.scale,) * 3 if np.isscalar(inst.scale) else inst.scale
            scales.append(Gf.Vec3f(float(sx), float(sy), float(sz)))
            ids.append(n)
        pi.CreateProtoIndicesAttr(Vt.IntArray(which.tolist()))
        pi.CreatePositionsAttr(Vt.Vec3fArray(positions))
        pi.CreateOrientationsAttr(Vt.QuathArray(orients))
        pi.CreateScalesAttr(Vt.Vec3fArray(scales))
        pi.CreateIdsAttr(Vt.Int64Array(ids))
        prim = pi.GetPrim()
        UsdSemantics.LabelsAPI.Apply(prim, "class").CreateLabelsAttr().Set([asset.cls])
        _tag_traversability(prim, asset.cls, Sdf)
        instancer_count += 1
    stage.GetRootLayer().Save()
    return {"lighting": lighting, "physics_scene": "/World/PhysicsScene",
            "point_instancers": instancer_count, "instances": len(scene.instances),
            "camera": cam_info,
            "gravity_m_s2": isaac.GRAVITY, "smooth_normals_deg": smooth_deg,
            "pbr_materials": sorted(set(used_pbr)),
            "pbr_sources": {k: {kk: v.get(kk) for kk in ("source", "licence", "authors",
                                                         "measured_size_m")}
                            for k, v in pbr_sets.items() if k in set(used_pbr)}}


def _tag_traversability(prim, cls: str, Sdf) -> None:
    """Record the class's traversability level on the prim, for per-pixel label export."""
    from .traversal import level_of

    prim.CreateAttribute("campus:traversability", Sdf.ValueTypeNames.Token).Set(level_of(cls))


def _bind_friction(stage, prim, cls: str, UsdShade, UsdPhysics) -> None:
    """Bind a physics material (friction) to a collider, one shared material per class."""
    from .physics import friction_for

    path = f"/World/PhysicsMaterials/{_usd_name(cls)}"
    if not stage.GetPrimAtPath(path).IsValid():
        mat = UsdShade.Material.Define(stage, path)
        api = UsdPhysics.MaterialAPI.Apply(mat.GetPrim())
        static, dynamic = friction_for(cls)
        api.CreateStaticFrictionAttr(static)
        api.CreateDynamicFrictionAttr(dynamic)
        api.CreateRestitutionAttr(0.0)
    material = UsdShade.Material(stage.GetPrimAtPath(path))
    UsdShade.MaterialBindingAPI.Apply(prim).Bind(
        material, UsdShade.Tokens.weakerThanDescendants, "physics")


def _usd_name(text: str) -> str:
    import re

    name = re.sub(r"[^A-Za-z0-9_]", "_", text)
    return name if name and not name[0].isdigit() else f"_{name}"


def write_world(world: World, out_dir: Path, usd: bool = True, assets: Path | None = None,
                when=None, sky: str = "partly_cloudy", camera=None) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    files = {"world.glb": out_dir / "world.glb"}
    export_glb(world.scene, files["world.glb"], assets=assets)
    if usd:
        files["world.usd"] = out_dir / "world.usdc"
        route_xy = (world.report.get("route") or {}).get("xy") or []
        start = None
        if route_xy:
            rx, ry = route_xy[0]
            ox, oy, oz = world.scene.origin
            start = (rx - ox, ry - oy, float(world.rasters.ground_z(rx, ry)) - oz)
        world.report["isaac"] = export_usd(world.scene, files["world.usd"], assets=assets,
                                           when=when, sky=sky, camera=camera,
                                           camera_start=start)
    if world.agents is not None:
        name = world.agents.meta.get("scenario", "scenario")
        files["agents.glb"] = out_dir / f"agents_{name}.glb"
        export_glb(world.agents, files["agents.glb"], assets=assets)
        if usd:
            files["agents.usd"] = out_dir / f"agents_{name}.usdc"
            export_usd(world.agents, files["agents.usd"], collision=False, assets=assets,
                       when=when, sky=sky)
    if "agents.glb" in files:
        world.report["agents_file"] = files["agents.glb"].name
    from .traversal import save_lut

    save_lut(out_dir / "traversability.json")
    world.report["physics"] = collision_stats(world.scene.parts)
    files["world.json"] = out_dir / "world.json"
    files["world.json"].write_text(json.dumps(world.report, indent=1))
    # The browser viewer sits next to the files it shows.
    import shutil

    viewer = Path(__file__).parent / "viewer"
    shutil.copy(viewer / "index.html", out_dir / "index.html")
    shutil.copytree(viewer / "vendor", out_dir / "vendor", dirs_exist_ok=True)
    files["viewer"] = out_dir / "index.html"
    return files


__all__ = ["World", "WorldConfig", "build_world", "write_world", "export_glb", "export_usd",
           "classify_surface", "corridor_bbox", "flat_rasters", "fill_holes", "Massing", "Style"]
