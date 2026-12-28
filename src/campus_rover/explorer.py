"""A map you can walk through yourself, to check the model against the real campus.

`build_explorer` writes a folder that opens in any browser (and as a published page):

- the 3D world split into a few GLB files, each small enough to share,
- `data.json`: the rover's walkway network, the planned routes with the stretches a rover
  cannot use, every building's facts and sources, and a list of **things to check**: the
  places where the data is thin, the survey disagrees with itself, or a limit is assumed,
- the page itself (`index.html`, with `vendor/`).

Nothing here decides what is true. The checks list says where to look, and the page keeps
a looks-right / looks-wrong / unsure mark and a note per item for you to hand back.
"""

from __future__ import annotations

import itertools
import json
import math
import shutil
from datetime import date
from pathlib import Path

import networkx as nx

from . import lightbake, living, visitor
from .curbs import CURB_MIN_M
from .ground import CURB_HEIGHT_M
from .planner import RoutePlanner, landmark_goals, route_legs
from .surroundings import GROUP as SURROUNDINGS
from .traversal import CODE, LEVELS, slope_rule
from .world import LITE_TEXTURED_WALLS, PLANAR_GROUPS, World, export_glb

KINDS = ["walkway", "ramp", "stairs", "crosswalk"]
FLAG_GAP, FLAG_CLOSED, FLAG_CUT_UNKNOWN, FLAG_CUT_YES, FLAG_CUT_NO = 1, 2, 4, 8, 16
FLAG_TIER = {"candidate": 32, "supported": 64, "marked": 128, "confirmed": 256}
FLAG_CURB_RAMP, FLAG_ACCESS_RAMP = 512, 1024
FLAG_UNDER_SOLID = 2048     # runs under a building the model draws with no way through

# Ground classes whose geometry stands up (curbs, steps, walls); they go in their own file.
STRUCTURE_CLASSES = {"curb", "stairs", "wall", "planter"}


def _ground(key) -> bool:
    return key[0].split("/")[0] in PLANAR_GROUPS


def split_files() -> dict:
    """File name -> filter over scene part keys (group, class, material)."""
    return {
        "world_ground.glb": lambda k: _ground(k) and k[1] not in STRUCTURE_CLASSES,
        "world_structures.glb": lambda k: _ground(k) and k[1] in STRUCTURE_CLASSES,
        "world_objects.glb": lambda k: not _ground(k) and k[0] != SURROUNDINGS,
        "world_surroundings.glb": lambda k: k[0] == SURROUNDINGS,
    }


class _Frame:
    """Site coordinates to viewer coordinates (x east, y up, z south), as the GLB uses."""

    def __init__(self, origin, ground_z) -> None:
        self.ox, self.oy, self.oz = origin
        self.ground_z = ground_z

    def at(self, x: float, y: float, z: float | None = None, lift: float = 0.0) -> list:
        if z is None:
            z = float(self.ground_z(x, y))
        return [round(x - self.ox, 1), round(z - self.oz + lift, 2), round(-(y - self.oy), 1)]


PACK_MAGIC = b"CRP1"
STEP_M = 0.002                  # a vertex moves at most 1 mm; every big mesh shares the lattice
STEP_NORMAL = 1 / 511


def _step(kind: str, x, extent: float) -> float:
    """How finely a vertex attribute is kept."""
    if kind == "POSITION":
        return min(STEP_M, max(2e-4, extent / 16000))
    if kind == "NORMAL":
        return STEP_NORMAL
    if kind == "COLOR_0":
        return 1 / 255
    reach = float((x.max(axis=0) - x.min(axis=0)).max())
    if reach <= 1.01 and extent > 3.0:
        return 1 / 65536        # a picture laid over the whole site (an aerial roof)
    return 1 / 4096 if reach <= 4 else 1 / 1024


def pack_glb(raw: bytes) -> bytes:
    """A GLB rewritten so gzip can do its work; the page puts it back together before loading.

    Each vertex attribute is rounded to a step nobody can see (2 mm for a position), stored
    as the difference from the vertex before, and split into byte planes, so most of what is
    left is zeros. About a third of the size of gzipping the GLB as it is.
    """
    import struct

    import numpy as np

    n = struct.unpack("<I", raw[12:16])[0]
    doc, body = json.loads(raw[20:20 + n]), raw[28 + n:]
    kinds, extents = {}, {}
    for mesh in doc.get("meshes", []):
        for p in mesh["primitives"]:
            box = doc["accessors"][p["attributes"]["POSITION"]]
            extent = max(np.subtract(box["max"], box["min"]))
            for kind, a in [*p["attributes"].items(), ("INDEX", p.get("indices"))]:
                if a is not None:
                    kinds[a] = kind
                    extents[a] = max(extent, extents.get(a, 0.0))
    users: dict[int, list[int]] = {}
    for i, a in enumerate(doc.get("accessors", [])):
        users.setdefault(a.get("bufferView"), []).append(i)
    types = {5126: np.float32, 5125: np.uint32, 5123: np.uint16}
    width = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}
    parts, out = [], []
    for v, view in enumerate(doc["bufferViews"]):
        start = view.get("byteOffset", 0)
        blob = body[start:start + view["byteLength"]]
        who = users.get(v, [])
        a = doc["accessors"][who[0]] if len(who) == 1 else None
        if a is None or who[0] not in kinds or a["componentType"] not in types \
                or a.get("byteOffset") or "byteStride" in view:
            parts.append({"raw": len(blob)})
            out.append(blob)
            continue
        k = width[a["type"]]
        x = np.frombuffer(blob, types[a["componentType"]], a["count"] * k).reshape(-1, k)
        step = 1.0 if kinds[who[0]] == "INDEX" else _step(kinds[who[0]], x, extents[who[0]])
        q = np.rint(x.astype(np.float64) / step).astype(np.int64)
        low = q.min(axis=0) if len(q) else np.zeros(k, np.int64)
        d = np.diff(q - low, axis=0, prepend=0)
        z = ((d << 1) ^ (d >> 63)).astype(np.uint32).T.reshape(-1)
        top = int(z.max()) if len(z) else 0
        planes = 1 if top < 1 << 8 else 2 if top < 1 << 16 else 3 if top < 1 << 24 else 4
        parts.append({"n": len(x), "k": k, "t": a["componentType"], "s": step,
                      "o": [int(c) for c in low], "p": planes})
        out.append(z.astype("<u4").view(np.uint8).reshape(-1, 4)[:, :planes].T.tobytes())
    head = json.dumps({"gltf": doc, "parts": parts}, separators=(",", ":")).encode()
    return PACK_MAGIC + struct.pack("<I", len(head)) + head + b"".join(out)


def pack_text(path: Path, chunk_bytes: int = 12_000_000, plain: bool = False) -> list[Path]:
    """Replace a binary file by base64 text chunks (`name.000.txt`, ...). Page hosts that only
    serve text, images and fonts can then carry it; the page decodes the chunks back.

    A GLB is packed first (`pack_glb`) and everything is gzipped: base64 adds a third, and the
    download is what a visitor waits for. `plain` leaves a GLB as it is (`pack_glb` knows
    static meshes, not skeletons). The page tells a gzipped file by its first two
    bytes and a packed one by its first four."""
    import base64
    import gzip

    raw = path.read_bytes()
    raw = gzip.compress(pack_glb(raw) if raw[:4] == b"glTF" and not plain else raw, 9, mtime=0)
    chunk_bytes -= chunk_bytes % 3                    # whole base64 groups, so chunks just join
    out = []
    for i in range(0, len(raw), chunk_bytes):
        part = path.with_name(f"{path.stem}.{i // chunk_bytes:03d}.txt")
        part.write_text(base64.b64encode(raw[i:i + chunk_bytes]).decode("ascii"))
        out.append(part)
    path.unlink()
    return out


def pack_living(live: dict, files: dict) -> None:
    """The living campus's own files as text chunks, their names changed in `live` to match."""
    def pack(name: str, plain: bool) -> list:
        parts = pack_text(files.pop(name), plain=plain)
        files.update({p.name: p for p in parts})
        return [p.name for p in parts]

    if live.get("rigs"):
        live["rigs"]["files"] = {k: pack(n, True) for k, n in live["rigs"]["files"].items()}
    for key in ("rides", "vehicle_models"):
        if live.get(key):
            live[key] = pack(live[key], False)
    if live.get("animal_models"):
        live["animal_models"]["file"] = pack(live["animal_models"]["file"], False)


MORNING_SUN = math.radians(110.0)         # from north, clockwise: about 9:20, when the page opens


def opening_view(data: dict) -> dict | None:
    """Where the page opens: on foot on one of the routes, looking where the most is going on.

    From the air the people are specks. So every few metres of the drawn routes, in every
    direction, count who and what moves in view over a minute (nearer counts more, a wall in
    between hides them), and take the best spot that also has open ground ahead. With the sun
    behind the viewer they are lit; against it the same people are silhouettes under dark trees,
    so that direction counts less. Page metres; None when nothing moves."""
    import numpy as np
    import shapely
    from shapely.geometry import Polygon

    live, times = data.get("living") or {}, np.arange(0.0, 60.0, 5.0)

    def along(pts, s):
        cum = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(pts, axis=0).T))])
        at = np.column_stack([np.interp(s, cum, pts[:, 0]), np.interp(s, cum, pts[:, 1])])
        return at, cum[-1]

    tracks, worth = [], []
    for m in live.get("people", ()):
        pts = np.cumsum(np.reshape(m["pts"], (-1, 3)), axis=0)[:, [0, 2]] / 100
        if m.get("speed") and len(pts) > 1:
            total = along(pts, [0.0])[1]
            trip = total / m["speed"] + m["gap"]
            s = ((m["at"] / m["speed"] + times) % trip) * m["speed"]
            tracks.append(np.where((s <= total)[:, None], along(pts, s)[0], np.inf))
            worth.append(1.0)
        else:
            tracks.append(np.repeat(pts[:1], len(times), axis=0))
            worth.append(0.35)                             # they talk or sit: less to see
    for v in live.get("vehicles", ()):
        pts, t = np.asarray(v["pts"], float)[:, [0, 2]], np.asarray(v["t"], float)
        if len(t) > 1 and np.ptp(pts, axis=0).max() > 3.0:
            u = (v["at"] + times) % t[-1]
            tracks.append(np.column_stack([np.interp(u, t, pts[:, 0]), np.interp(u, t, pts[:, 1])]))
            worth.append(0.3)                              # it opens on a walk, not on a road
    if not any(w >= 1.0 for w in worth):
        return None
    tracks, worth = np.stack(tracks), np.array(worth)
    walls = shapely.union_all([Polygon(b["ring"]).buffer(0) for b in data["buildings"]
                               if len(b.get("ring") or ()) > 3])
    shapely.prepare(walls)
    best = (0.0, None)
    for route in data["routes"].values():
        for leg in route["legs"]:
            if len(leg.get("pts") or ()) < 2:
                continue
            pts = np.asarray(leg["pts"], float)[:, [0, 2]]
            for x, z in along(pts, np.arange(0.0, along(pts, [0.0])[1], 8.0))[0]:
                off = tracks - (x, z)
                far = np.hypot(off[..., 0], off[..., 1])
                i, j = np.nonzero((far > 4.0) & (far < 45.0))
                if not len(i) or shapely.contains_xy(walls, x, z):
                    continue
                rays = np.stack([np.tile((x, z), (len(i), 1)), tracks[i, j]], axis=1)
                seen = ~shapely.intersects(walls, shapely.linestrings(rays))
                i, j = i[seen], j[seen]
                bearing = np.arctan2(off[i, j, 0], -off[i, j, 1])
                gain = worth[i] * np.minimum(1.0, 12.0 / far[i, j])
                for yaw in np.radians(np.arange(0, 360, 15)):
                    aside = np.abs((bearing - yaw + np.pi) % (2 * np.pi) - np.pi)
                    score = (gain[aside < 0.6].sum() / len(times)
                             * (0.7 - 0.3 * np.cos(yaw - MORNING_SUN)))
                    if score <= best[0]:
                        continue
                    fan = [((x, z), (x + 18 * np.sin(yaw + a), z - 18 * np.cos(yaw + a)))
                           for a in (-0.35, 0.0, 0.35)]
                    if not shapely.intersects(walls, shapely.linestrings(fan)).any():
                        best = (score, (x, z, yaw))
    if best[1] is None:
        return None
    x, z, yaw = best[1]
    return {"x": round(float(x), 1), "z": round(float(z), 1), "yaw": round(float(-yaw), 3),
            "in_view": round(float(best[0]), 1)}


# A grade of 100 % is far past anything the rover can climb (the limits are 8.3 % and 15 %),
# so one byte over 0..1 leaves 0.4 % steps where the thresholds need 0.1 %, which is finer
# than the lidar resolves.
GRADE_MAX = 1.0


def bake_grade(world: World, out_path: Path, res: float = 0.5, grid: dict | None = None) -> dict:
    """Write the planner's own grade field as an image the page can sample.

    The label pass used to work grade out from the surface mesh's world normal, which
    carries every bump of the triangle it came from and knows nothing of the 1.5 m of
    unreliable lidar beside a building wall or the 1.0 m smoothing. The raster the planner
    reads knows both. They disagreed on 6.2 % of the ground over a 1,081-frame set, almost
    all of it walkway.

    `grid` is the planner's saved raster (`traversal.load_grid`), and when its corner and
    cell size line up with this world it is the one used: its `slope` plane *is* what the
    planner read, so the page and the planner cannot differ at all. Without it the field is
    worked out again from `traversal.ground_grade`, the same function, but not from the same
    building outlines -- the planner masks every footprint the campus model holds and this
    only knows the ones the world drew, which near a wall is a real difference: baking it
    afresh left a mean grade error of 0.012 against the planner's own plane, 0.237 at the
    99th percentile, concentrated along the walls. `from` in the header says which happened.

    Returns the header the page needs to sample it: the south-west corner, the metres per
    pixel, and the grade a full byte stands for. Row 0 of the image is the *north* edge,
    the way an image is drawn, while row 0 of the raster is the south.
    """
    import numpy as np
    from PIL import Image
    from shapely.geometry import Polygon

    from .traversal import ground_grade

    bbox = world.report["bbox"]
    grade, source = None, "rebuilt from the world's own outlines"
    if grid is not None:
        if abs(grid["x0"] - bbox[0]) < 1e-6 and abs(grid["y0"] - bbox[1]) < 1e-6:
            # Its cell size is the planner's, whatever this was called with: the point is
            # for the page to sample the same cells the planner read, not the same count.
            res = float(grid["res"])
            grade, source = np.asarray(grid["slope"], dtype=float), "the planner's own raster"
        else:
            source = ("rebuilt: the planner's raster covers "
                      f"({grid['x0']:.1f}, {grid['y0']:.1f}), not "
                      f"({bbox[0]:.1f}, {bbox[1]:.1f})")
    if grade is None:
        rings = [b["ring"] for b in world.report["buildings"] if b.get("ring")]
        polys = [Polygon(r) for r in rings if len(r) >= 4]
        grade = ground_grade(world.rasters, bbox, polys, res)
    px = np.clip(grade / GRADE_MAX, 0.0, 1.0) * 255.0
    Image.fromarray(np.flipud(px).round().astype(np.uint8), "L").save(out_path)
    return {"file": out_path.name, "x0": round(bbox[0], 2), "y0": round(bbox[1], 2),
            "res": res, "max": GRADE_MAX, "w": grade.shape[1], "h": grade.shape[0],
            "from": source}


def build_explorer(site, world: World, out_dir: Path, progress=lambda msg: None,
                   max_file_mb: float = 20, hosted: bool = False,
                   assets: Path | None = None, texture_px: int = 1024,
                   wall_texture: bool = True, grade_grid: dict | None = None,
                   public: bool = False) -> dict:
    """Write the explorer bundle for a built (ideally `lite`) world. Returns the files.
    A file over `max_file_mb` (the page host's limit is 20 MiB) is an error. `hosted` stores
    the 3D files as base64 text chunks, for hosts that cannot serve binary files.

    `assets` is the site's asset cache: with it the page gets the same photographed ground
    materials and leaf cards as the Isaac Sim stage, so what you check here — and what
    `build-dataset` renders training images from — is the world the rover will be trained
    on. They are shrunk to `texture_px`, because this bundle is downloaded before anyone
    can look at it. `wall_texture` keeps plaster and roof tiles on the buildings, which is
    what the camera sees when the rover passes one, at about 30 MB on the UH corridor: turn
    it off for a page you want to publish. `public` writes the page for visitors (`visitor.py`)."""
    words = visitor.load(site) if public else None
    if public and world.report.get("plans") is not False:
        raise ValueError("a page to share is built without UH's floor plans: "
                         "build_world(plans=False)")
    out_dir.mkdir(parents=True, exist_ok=True)
    files: dict[str, Path] = {}
    for name, keep in split_files().items():
        if name == "world_surroundings.glb" and not any(map(keep, world.scene.parts)):
            continue                        # a site nobody fetched the surroundings of
        progress(f"writing {name}")
        files[name] = out_dir / name
        export_glb(world.scene, files[name], lite=True, only=keep,
                   instances=name == "world_objects.glb",
                   assets=assets, max_texture_px=texture_px,
                   lite_textured=LITE_TEXTURED_WALLS if wall_texture else ("tree", "canopy"))
    sizes = {n: p.stat().st_size for n, p in files.items()}
    over = {n: s for n, s in sizes.items() if s > max_file_mb * 2**20}
    if over:
        raise RuntimeError(f"files over {max_file_mb} MiB: "
                           f"{ {n: round(s / 2**20, 1) for n, s in over.items()} }")
    agents_file = None
    if world.agents is not None:
        agents_file = f"agents_{world.agents.meta.get('scenario', 'scenario')}.glb"
        export_glb(world.agents, out_dir / agents_file, lite=True, assets=assets,
                   max_texture_px=texture_px)
        files[agents_file] = out_dir / agents_file

    files["grade.png"] = out_dir / "grade.png"
    grade = bake_grade(world, files["grade.png"], grid=grade_grid)
    progress(f"grade for the label pass: {grade['from']}")

    light = None
    if world.route is not None:
        progress("light thrown back by walls and ground")
        light = lightbake.write(world, world.route, out_dir / "light.bin")
        if light:
            files["light.bin"] = out_dir / "light.bin"
        else:
            progress("no `embreex` here: the page lights every shaded spot the same")

    progress("collecting the network, routes and checks")
    data = collect(site, world)
    data["grade"] = grade
    data["light"] = light
    data["files"] = {"ground": "world_ground.glb", "structures": "world_structures.glb",
                     "objects": "world_objects.glb", "agents": agents_file}
    if "world_surroundings.glb" in files:
        data["files"]["surroundings"] = "world_surroundings.glb"
    if world.agents is not None and world.agents.motion:
        progress("people who move")
        data["living"], moving = living.write(
            world.agents.motion, _Frame(world.report["origin"], world.rasters.ground_z), out_dir,
            assets)
        files.update(moving)
        data["opening"] = opening_view(data)
    data["sizes_mb"] = {n: round(s / 1e6, 1) for n, s in sizes.items()}
    if public:
        data = visitor.page_data(data, words)
        files.pop("grade.png").unlink()
    if hosted:
        for key, name in list(data["files"].items()):
            if name:
                parts = pack_text(files.pop(name))
                data["files"][key] = [p.name for p in parts]
                files.update({p.name: p for p in parts})
        if data.get("living"):
            pack_living(data["living"], files)
        if light:
            parts = pack_text(files.pop("light.bin"))
            light["file"] = [p.name for p in parts]
            files.update({p.name: p for p in parts})
        # The grade image is the one standalone binary in the bundle, and a host that cannot
        # serve the GLBs cannot serve it either. It is small enough to carry inline.
        import base64
        if not public:
            data["grade"]["file"] = ("data:image/png;base64,"
                                     + base64.b64encode(files.pop("grade.png").read_bytes())
                                     .decode())
    files["data.json"] = out_dir / "data.json"
    files["data.json"].write_text(json.dumps(data, separators=(",", ":")))

    viewer = Path(__file__).parent / "viewer"
    shutil.copy(viewer / "explorer.html", out_dir / "index.html")
    for part in ("lod.js", "merge.js", "frame.js"):
        shutil.copy(viewer / part, out_dir / part)
    shutil.copytree(viewer / "vendor", out_dir / "vendor", dirs_exist_ok=True)
    shutil.copytree(viewer / "living", out_dir / "living", dirs_exist_ok=True)
    files["index.html"] = out_dir / "index.html"
    if public:
        visitor.dress_page(site, words, out_dir)
    return files


# ---- the data the page reads -------------------------------------------------------------


def collect(site, world: World) -> dict:
    report = world.report
    frame = _Frame(report["origin"], world.rasters.ground_z)
    planner = RoutePlanner.from_site(site)
    g = planner.graph.g

    # Pieces are what a rover can drive between: connected over passable edges only.
    usable = nx.Graph()
    usable.add_nodes_from(g)
    usable.add_edges_from((u, v) for u, v, d in g.edges(data=True) if planner.passable(d))
    pieces = sorted(nx.connected_components(usable), key=len, reverse=True)
    piece_of = {n: i for i, comp in enumerate(pieces) for n in comp}
    why: list[str] = []
    edges = []
    # Who answers "does this run under a building": the network, if it recorded an answer
    # (`build-walknet`), otherwise the footprints and the lidar here. See `_runs_under_solid`.
    solid = (None if any(d.get("passage") for _, _, d in g.edges(data=True))
             else _solid_footprints(report["buildings"]))
    for u, v, d in g.edges(data=True):
        a, b = planner.graph.xy(u), planner.graph.xy(v)
        flags = (FLAG_GAP if d.get("gap") else 0) | (FLAG_CLOSED if d["closed"] else 0)
        if d["kind"] == "crosswalk":
            cut = d.get("curb_cut")
            flags |= FLAG_CUT_UNKNOWN if cut is None else (FLAG_CUT_YES if cut else FLAG_CUT_NO)
            flags |= FLAG_TIER.get(d.get("tier") or "marked", 0)
        if d["kind"] == "ramp":
            flags |= FLAG_CURB_RAMP if d.get("ramp_kind") == "curb" else FLAG_ACCESS_RAMP
        reason = planner.why_impassable(d)
        if reason is not None:
            reason = reason.split(" (")[0]          # "too steep"; the grade is its own column
            if reason not in why:
                why.append(reason)
        if _runs_under_solid(d, solid, world.rasters, a, b):
            flags |= FLAG_UNDER_SOLID
        lift = 0.25
        edges.append([*frame.at(*a, lift=lift), *frame.at(*b, lift=lift),
                      KINDS.index(d["kind"]), piece_of[u], round(d.get("width") or 0, 1),
                      round(d["slope"], 3), flags, -1 if reason is None else why.index(reason),
                      round(d["length"], 1)])

    goals = landmark_goals(site, planner)
    by_building = {b["id"]: b for b in report["buildings"]}
    landmarks = {}
    for k, nodes_ in goals.items():
        spec = site.landmarks[k]
        b = next((x for x in by_building.values()
                  if spec.get("building", "").lower() in x["name"].lower()), None)
        xy = b["centroid"] if b else planner.graph.xy(nodes_[0])
        counts = {}
        for n in nodes_:
            counts[piece_of[n]] = counts.get(piece_of[n], 0) + 1
        landmarks[k] = {"label": site.landmark_label(k), "pos": frame.at(*xy),
                        "piece": min(counts), "pieces": sorted(counts),
                        "access_nodes": len(nodes_)}

    routes, checks = {}, []
    for key, route in site.routes.items():
        routes[key] = {"label": route.label, "color": route.color, "drawn": bool(route.follow),
                       "alternate_of": route.alternate_of, "branch_of": route.branch_of,
                       "legs": [_leg(planner, frame, leg)
                                for leg in route_legs(site, planner, route, goals)]}
    seen = set()
    for r in routes.values():
        for leg in r["legs"]:
            if leg["id"] in seen:
                continue
            seen.add(leg["id"])
            checks.extend(_leg_checks(leg))
    checks.extend(_network_checks(planner, frame, piece_of))
    route_pts = [(p[0] - 0, p[2]) for r in routes.values() for leg in r["legs"] for p in leg["pts"]]
    checks.extend(_ramp_checks(site, world, frame, route_pts))
    buildings, building_checks = _buildings(report, frame, planner, world.rasters)
    checks.extend(building_checks)
    for c in checks:
        # Stable ids (a place, or a building), so your marks survive a rebuild of the data.
        c.setdefault("id", f"{c['cat']}-{c['building']}" if c.get("building")
                     else f"{c['cat']}-{round(c['pos'][0])}-{round(c['pos'][2])}")

    return {
        "site": report["site"], "built": date.today().isoformat(), "origin": report["origin"],
        "size_m": report["size_m"], "bbox": [round(v, 1) for v in report["bbox"]],
        "limits": {"max_slope": planner.params.max_slope,
                   "allow_stairs": planner.params.allow_stairs,
                   "min_width_m": planner.params.min_width_m,
                   "curb_height_m_assumed": CURB_HEIGHT_M,
                   "curb_edge_m": (report.get("ground") or {}).get("curb_edge_m")},
        "kinds": KINDS, "why": why, "edges": edges,
        "pieces": [{"n": len(c), "edges": g.subgraph(c).number_of_edges()} for c in pieces[:60]],
        "landmarks": landmarks, "routes": routes,
        "rover_routes": site.rover_routes, "buildings": buildings, "checks": checks,
        "levels": {"levels": LEVELS, "codes": CODE, "slope": slope_rule()},
        "sources": report.get("sources", {}), "report_checks": report.get("checks", {}),
        "trees": report.get("trees"), "props": report.get("props"),
        "surface_share": report.get("surface_share"),
        "agents": _agents(world, frame),
    }


def _agents(world: World, frame: _Frame) -> list:
    """What the scenario placed (people, bicycles, cars, animals) as [kind, x, y, z] in viewer
    coordinates, y the ground under it: `campus-rover sim-rig` checks which of them the rover's
    cameras see."""
    if world.agents is None:
        return []
    return [[p["key"], *frame.at(*p["xyz"])] for p in world.agents.placements
            if p.get("kind") == "agent"]


def _leg(planner, frame, found) -> dict:
    """One leg of a route (`planner.route_legs`): the least-blocked path between any entry of
    the two buildings, or the walkway nearest to the line somebody drew; what stops a rover on
    it, the single crossings that would fix it, and a profile of the path."""
    from .planner import STRAY_M, smooth_path

    srcs, dsts, info = found["srcs"], found["dsts"], found["info"]
    leg = {"id": found["id"], "label": found["label"], "passable": False, "length_m": None,
           "pts": [], "stretches": [], "note": None, "options": [], "profile": None}
    if info is None:
        gap = planner.closest_approach(srcs[0], dsts[0])
        leg["note"] = found["error"]
        leg["break"] = {"distance_m": round(gap["distance_m"], 1), "a": frame.at(*gap["a"]),
                        "b": frame.at(*gap["b"])}
        return leg
    leg["pts"] = [frame.at(*p, lift=0.3)
                  for p in smooth_path([planner.graph.xy(n) for n in info["path"]])]
    leg["length_m"] = round(info["length_m"], 1)
    leg["passable"] = not info["stretches"]
    for st in info["stretches"]:
        leg["stretches"].append({"reason": st["reason"], "kind": st["kind"],
                                 "from": frame.at(*st["from"], lift=0.3),
                                 "to": frame.at(*st["to"], lift=0.3),
                                 "length_m": round(st["length_m"], 1),
                                 "max_grade": round(st["max_grade"], 3)})
    if any(st["reason"] == "unverified crossing" for st in info["stretches"]):
        options = planner.connecting_options(srcs, dsts)
        # A drawn line can want a crossing that nothing hangs on (there is a long way round).
        options = options or [{**st, "road": None, "evidence": []} for st in info["stretches"]
                              if st["reason"] == "unverified crossing"]
        for o in options:
            leg["options"].append({"from": frame.at(*o["from"], lift=0.3),
                                   "to": frame.at(*o["to"], lift=0.3),
                                   "length_m": round(o["length_m"], 1), "road": o["road"],
                                   "evidence": o["evidence"], "steps_m": o.get("steps_m")})
    # where the drawing has no walkway under it, and how far off the nearest one runs
    leg["strays"] = [{"from": frame.at(*st["from"], lift=0.3), "to": frame.at(*st["to"], lift=0.3),
                      "length_m": round(st["length_m"]), "off_m": round(st["off_m"])}
                     for st in info.get("strays", ()) if st["length_m"] >= STRAY_M]
    leg["profile"] = _profile(planner, info["path"])
    for c in leg["profile"]["crossings"]:
        c["ends"] = [frame.at(*e, lift=0.3) for e in c["ends"]]
    return leg


def _profile(planner, path) -> dict:
    """What riding this path is like: surfaces, widths, grades and crossings."""
    g = planner.graph.g
    by_kind, widths, grades = {}, [], []
    crossings = []
    for u, v in itertools.pairwise(path):
        d = g.edges[u, v]
        by_kind[d["kind"]] = by_kind.get(d["kind"], 0.0) + d["length"]
        if d.get("width_min") or d.get("width"):
            widths.append(d.get("width_min") or d.get("width"))
        if d["kind"] != "crosswalk":
            grades.append((abs(d["slope"]), d["length"]))
        else:
            crossings.append({"tier": d.get("tier") or "marked", "road": d.get("road"),
                              "length_m": round(d["length"], 1), "curb_cut": d.get("curb_cut"),
                              "steps_m": d.get("curb_steps_m"),
                              "ends": [planner.graph.xy(u), planner.graph.xy(v)]})
    total = sum(by_kind.values()) or 1.0
    limit = planner.params.max_slope
    return {"by_kind_m": {k: round(v) for k, v in by_kind.items()},
            "narrowest_m": round(min(widths), 1) if widths else None,
            "steepest": round(max((g_[0] for g_ in grades), default=0), 3),
            "over_limit_m": round(sum(length for gr, length in grades if gr > limit)),
            "crossings": crossings, "length_m": round(total)}


def _mid(a, b) -> list:
    return [round((a[0] + b[0]) / 2, 1), round((a[1] + b[1]) / 2, 2), round((a[2] + b[2]) / 2, 1)]


def _steps_said(steps) -> str:
    """[0.014, None] -> "a 1 cm step and one it could not see"."""
    return " and ".join("one it could not see" if s is None else
                        "no step" if s < 0.005 else f"a {s * 100:.0f} cm step" for s in steps)


def _leg_checks(leg: dict) -> list:
    out = []
    if leg.get("break"):
        br = leg["break"]
        out.append({
            "cat": "break", "sev": 3, "pos": _mid(br["a"], br["b"]),
            "title": f"{leg['label']}: the map has a {br['distance_m']:.1f} m break",
            "why": "The surveyed walkways on the two sides never join. Is there a real path "
                   "here (a gate, a lawn path, a ramp) that the survey missed, or is it a real "
                   "break? The two ends are marked on the map.",
            "marks": [br["a"], br["b"]]})
    for i, st in enumerate(leg["stretches"]):
        if st["reason"] == "unverified crossing":
            continue
        out.append({
            "cat": "blocked", "sev": 3, "pos": _mid(st["from"], st["to"]),
            "title": f"{leg['label']}: {st['reason']}, {st['length_m']:.0f} m",
            "why": f"A rover cannot use this {st['kind']} stretch (steepest grade "
                   f"{st['max_grade']:.0%}). Does it look like this on the ground? Is there a "
                   f"way round that the map does not have?",
            "marks": [st["from"], st["to"]], "id": f"blocked-{leg['id']}-{i}"})
    for c in leg["profile"]["crossings"] if leg.get("profile") else ():
        high = max((s for s in c["steps_m"] or () if s is not None), default=0.0)
        if high >= CURB_MIN_M and c["tier"] != "candidate":     # those have a check already
            out.append({
                "cat": "curb-step", "sev": 3, "pos": _mid(*c["ends"]),
                "title": f"{leg['label']}: a {high * 100:.0f} cm curb where it crosses "
                         f"{c['road'] or 'a road'}",
                "why": f"The crossing is {c['tier']}, but the lidar measures a step at the end of "
                       f"it ({_steps_said(c['steps_m'])}). Is there a curb ramp the measurement "
                       f"missed, or one a few metres along?",
                "marks": c["ends"], "id": f"step-{c['ends'][0][0]:.0f}-{c['ends'][0][2]:.0f}"})
    if leg["options"]:
        # One check per stretch of road, not one per candidate line across it.
        zones: list[list[dict]] = []
        for o in sorted(leg["options"], key=lambda o: (o["road"] or "", o["from"][0])):
            for z in zones:
                if z[0]["road"] == o["road"] and math.dist(
                        (z[-1]["from"][0], z[-1]["from"][2]), (o["from"][0], o["from"][2])) < 40:
                    z.append(o)
                    break
            else:
                zones.append([o])
        for z in sorted(zones, key=lambda z: min(o["length_m"] for o in z)):
            best = min(z, key=lambda o: o["length_m"])
            n = len(z)
            road = best["road"] or "a road"
            out.append({
                "cat": "crossing-needed", "sev": 3, "pos": _mid(best["from"], best["to"]),
                "title": f"{leg['label']}: needs a crossing of {road}, none is mapped",
                "why": f"The two sides join only over {road} ({best['length_m']:.0f} m wide). "
                       f"The map has no crosswalk and no ramp at the curb here, so the rover "
                       f"is not allowed to use it until you check. Walk it: is there a "
                       f"crosswalk, where, and are there curb ramps at both ends? "
                       f"({n} possible line{'s' if n > 1 else ''} across, all drawn.)"
                       + (f" The lidar measures {_steps_said(best['steps_m'])} at its ends."
                          if best.get("steps_m") else ""),
                "marks": [m for o in z[:12] for m in (o["from"], o["to"])],
                "id": f"needed-{leg['id']}-{round(best['from'][0])}-{round(best['from'][2])}"})
    return out


def _ramp_checks(site, world, frame, route_pts) -> list:
    """Mapped ramps near the route: wheels need them where there are stairs or curbs."""
    from shapely.geometry import box
    from shapely.ops import unary_union

    from .walknet import _long_axis, _mean_z
    from .world import WorldConfig, load_landcover

    cfg = WorldConfig.from_site(site)
    if not cfg.landcover or not (site.root / cfg.landcover["file"]).exists():
        return []
    feats = load_landcover(site.root / cfg.landcover["file"], cfg.landcover)
    road = unary_union([g for g, c, _ in feats if c == "road"])
    region = box(*world.rasters.bounds)
    pts = [(p[0] + frame.ox, -p[1] + frame.oy) for p in route_pts]   # back to site x, y
    out = []
    for geom, cls, _ in feats:
        if cls != "ramp" or not geom.intersects(region):
            continue
        for part in getattr(geom, "geoms", [geom]):
            if part.geom_type != "Polygon" or part.area < 2.0:
                continue
            c = part.centroid
            if pts and min(math.dist((c.x, c.y), p) for p in pts) > 60:
                continue
            axis = _long_axis(part)
            if axis is None or axis[2] < 2.0:
                continue
            e1, e2, length, width = axis
            grade = abs(_mean_z(world.rasters.ground_z, e1) - _mean_z(world.rasters.ground_z, e2)
                        ) / max(length, 0.1)
            kind = "curb ramp" if part.distance(road) <= 1.5 else "ramp beside stairs or entrance"
            out.append({"cat": "ramp", "sev": 1, "pos": frame.at(c.x, c.y, lift=0.3),
                        "title": f"{kind.capitalize()}, {length:.0f} m long, {width:.1f} m wide, "
                                 f"grade {grade:.0%}",
                        "why": "UH maps a ramp here. Does it exist and can a wheel use it: is "
                               "the grade gentle, is it wide enough, is there a lip at the "
                               "street end? The grade is measured from the lidar ground."})
    return out


def _network_checks(planner, frame, piece_of) -> list:
    g = planner.graph.g
    out = []
    for u, v, d in g.edges(data=True):
        a, b = frame.at(*planner.graph.xy(u), lift=0.3), frame.at(*planner.graph.xy(v), lift=0.3)
        if d.get("gap"):
            # What is behind the link decides how hard it is worth looking. A 2 m break
            # between two pieces of the same path is a seam in the survey; a 9 m line over a
            # lawn is a claim about a route, and the planner uses both the same way.
            ev = d.get("gap_evidence") or "none"
            if ev == "on_surface":
                # Nothing crosses unmapped ground here: the link runs over UH's own surveyed
                # walkable surface from end to end and repairs a break in the skeleton, not
                # in the survey. Asking someone to go and look at it wastes the walk. On UH
                # that is 22 of the 28, which is why this check reads six and not twenty-eight.
                continue
            says = {"footway": ("OpenStreetMap / Overture draws a pedestrian way along this "
                                "line, so something is here. Is it passable on wheels?"),
                    "seam": ("The break is under 3 m and crosses nothing the survey maps, so "
                             "this is taken to be a seam between two pieces of the same path "
                             "-- an assumption. Is it one path, or two with something between "
                             "them?"),
                    "over_grass": ("Most of this line crosses mapped lawn, gravel or stepping "
                                   "stones. Is there a worn path here, and can a rover take "
                                   "it?"),
                    "none": ("Nothing is mapped along this line: no surveyed surface, no "
                             "pedestrian way. The only thing behind it is that the two ends "
                             "line up under 12 m apart with nothing blocked between them. Is "
                             "there really a connection (a worn path, a gap in a wall)?")}
            out.append({"cat": "gap", "sev": 1 if ev in ("footway", "seam") else 2,
                        "pos": _mid(a, b), "marks": [a, b],
                        "title": f"Gap link, {d['length']:.1f} m ({ev.replace('_', ' ')})",
                        "why": says[ev]})
        elif d["kind"] == "crosswalk" and d.get("tier") in ("marked", "supported", "confirmed"):
            cut = d.get("curb_cut")
            tier = d["tier"]
            how = {"marked": "OpenStreetMap draws a crosswalk here",
                   "supported": "UH maps a ramp or a gap in the curb at both ends",
                   "confirmed": "you confirmed it"}[tier]
            # A surveyed crossing is also `marked`, but on much stronger evidence: the
            # state DOT measured the paint itself. Say so instead of crediting OSM.
            if d.get("surveyed"):
                how = ("the state DOT surveyed the painted crossing here"
                       + (f", {d['paint_width_m']:.1f} m wide"
                          if d.get("paint_width_m") else ""))
            out.append({"cat": "crosswalk", "sev": 2, "pos": _mid(a, b), "marks": [a, b],
                        "title": f"{tier.capitalize()} crossing of {d.get('road') or 'a road'}, "
                                 f"{d['length']:.0f} m (curb cut "
                                 f"{'unknown' if cut is None else cut})",
                        "why": f"Why the rover may use it: {how}"
                               f"{' (' + d['evidence'] + ')' if d.get('evidence') else ''}. "
                               f"Is there a crosswalk, and are the curb ramps real at both "
                               f"ends?"})
    # Clusters of steep, non-stairs edges: where the lidar says the grade is above 15 %.
    cells: dict = {}
    for u, v, d in g.edges(data=True):
        if d["kind"] == "stairs" or abs(d["slope"]) <= 0.15:
            continue
        a, b = planner.graph.xy(u), planner.graph.xy(v)
        cell = (round((a[0] + b[0]) / 2 / 25), round((a[1] + b[1]) / 2 / 25))
        cells.setdefault(cell, []).append((a, b, d))
    ranked = sorted(cells.values(), key=lambda es: -sum(e[2]["length"] for e in es))[:12]
    for es in ranked:
        mx = sum((e[0][0] + e[1][0]) / 2 for e in es) / len(es)
        my = sum((e[0][1] + e[1][1]) / 2 for e in es) / len(es)
        steepest = max(abs(e[2]["slope"]) for e in es)
        total = sum(e[2]["length"] for e in es)
        out.append({"cat": "steep", "sev": 2, "pos": frame.at(mx, my, lift=0.3),
                    "title": f"Steep walkway: {total:.0f} m over 15 %, up to {steepest:.0%}",
                    "why": "The lidar says this walkway climbs more than a rover can. Real "
                           "slope or a measurement artefact (a wall, a bridge, a rooftop edge)? "
                           "Check how it feels walking it."})
    return out


WALK_IN_FOOTPRINT_M = 8.0   # worth asking about; shorter than this is a clipped corner
# How much of a footprint UH's own survey has to cover with a building slab before an unnamed
# footprint is treated as one of UH's buildings rather than a neighbour's. Measured over the
# 59 unnamed footprints in the UH corridor: the 7 that are UH's cover 53-100 %, and the 52
# that are not cover 0 %, with the nearest surveyed building 3.7 m away or more.
UH_SLAB_SHARE = 0.3


def _walk_index(planner):
    """Every passable edge of the surveyed network, indexed for footprint lookups."""
    from shapely.geometry import LineString
    from shapely.strtree import STRtree

    lines = [LineString([planner.graph.xy(u), planner.graph.xy(v)])
             for u, v, d in planner.graph.g.edges(data=True) if planner.passable(d)]
    return (STRtree(lines), lines) if lines else None


def _walk_inside(index, ring, rasters=None) -> tuple[float, float, float]:
    """Surveyed walkway inside a footprint: (metres under the building, metres with nothing
    standing over them, the median roof height over the first).

    A footprint with walkway through it is a building with a way under or through it: an open
    ground floor, a breezeway, a porte-cochere. Drawing it solid walls off a path UH's own
    survey says is walkable, and the dataset's depth and traversability labels then agree
    with the wall. Measured on the real campus: 5,754 m of passable network runs through 63
    of the 153 footprints. The lidar splits that into 5,182 m with a building standing over
    it -- a real passage under the building, roofs 7 to 27 m up -- and 572 m with nothing
    standing, where the outline is simply wider than the building. How much of that a
    photograph explains is what `build-walknet` prints and what moves as readings are taken:
    4,831 m of edge runs under a footprint, and of it 3,373 m is under a ground floor a
    photograph calls open, 755 m under one it calls walled in, and 703 m under a building
    nobody has photographed. Read the build for today's split. The check used to run only on
    buildings with no style sheet, so it asked about 4 of those 63."""
    import numpy as np
    from shapely.geometry import Polygon

    if index is None:
        return 0.0, 0.0, 0.0
    poly = Polygon(ring)
    if not poly.is_valid:
        poly = poly.buffer(0)
    if poly.is_empty:
        return 0.0, 0.0, 0.0
    tree, lines = index
    segs = [seg for i in tree.query(poly)
            if not (seg := lines[i].intersection(poly)).is_empty and seg.length > 0]
    total = float(sum(seg.length for seg in segs))
    if not segs or rasters is None or getattr(rasters, "dsm_bldg", None) is None:
        return total, 0.0, 0.0
    from .massing import MIN_BUILDING_HEIGHT

    over = rasters.dsm_bldg - rasters.dtm
    rows, cols = over.shape
    under, tops = 0.0, []
    for seg in segs:
        pts = np.array([seg.interpolate(t, normalized=True).coords[0]
                        for t in np.linspace(0, 1, max(2, int(seg.length / 0.25) + 1))])
        c = np.clip(((pts[:, 0] - rasters.x0) / rasters.res).astype(int), 0, cols - 1)
        r = np.clip(((pts[:, 1] - rasters.y0) / rasters.res).astype(int), 0, rows - 1)
        v = over[r, c]
        roofed = np.isfinite(v) & (v >= MIN_BUILDING_HEIGHT)
        under += seg.length * float(roofed.mean())
        tops.extend(v[roofed].tolist())
    return under, total - under, float(np.median(tops)) if tops else 0.0


def _solid_footprints(buildings: list):
    """Footprints of buildings the model draws with no way through them, indexed.

    A photograph saying `corridors: open` is the one thing that puts a walkway under a
    building, so those are left out: the camera standing in a breezeway is a real picture of a
    real place. Everything else is drawn solid, and a camera standing inside it is not. The
    index itself and the lidar test over it are `walknet`'s, so the network's own `passage`
    fact, these flags and the dataset's camera poses cannot drift apart."""
    from .walknet import passage_index

    return passage_index([(b["ring"], _ground_passage(b), b.get("name")) for b in buildings
                          if _ground_passage(b) != "open"
                          and b.get("ring") and len(b["ring"]) >= 4])


def _ground_passage(b: dict) -> str | None:
    """What a photograph says about walking under this building: open, enclosed or nothing.

    `walkway_under` is the sheet's answer to that question on its own; `corridors` answers
    about the circulation above and stands in where the ground was never read separately.
    `Style.ground_passage` is the same rule, and the report hands the style sheet on as a
    plain dict, so the two are kept in step by the test that compares them.
    """
    style = b.get("style") or {}
    under = style.get("walkway_under")
    if under == "open":
        return "open"
    if under == "blocked":
        return "enclosed"
    return style.get("corridors")


def _under_solid(index, rasters, a, b, step: float = 0.5) -> bool:
    """Does most of this edge run under a building that is drawn solid?"""
    from .walknet import passage_under

    return passage_under(index, rasters, a, b, step)[0] is not None


def _runs_under_solid(d: dict, solid, rasters, a, b) -> bool:
    """Does this stretch run under a building the model draws with no way through?

    `build-walknet` already asked, and wrote the answer onto the edge, so read that: the
    network and this map draw their footprints from different places, and a map that
    disagrees with the planner about which stretch goes through a building is worse than no
    map. `solid` is `None` when the network answered; an older network carries no such field,
    and then the question is put to the footprints and the lidar here instead. Either way
    `open` -- a photograph of a breezeway -- is not "solid": the camera standing in it is a
    real picture of a real place, which is why `_solid_footprints` leaves those buildings out.
    """
    if solid is None:
        return d.get("passage") in ("enclosed", "unknown")
    return _under_solid(solid, rasters, a, b)


def _buildings(report: dict, frame: _Frame, planner=None, rasters=None):
    buildings, checks = [], []
    walk_idx = _walk_index(planner) if planner is not None else None
    for b in report["buildings"]:
        cx, cy = b["centroid"]
        height = b["height_m"]
        ring = [[round(x - frame.ox, 1), round(-(y - frame.oy), 1)] for x, y in b["ring"]]
        pos = [round(cx - frame.ox, 1), round(b["base_z"] - frame.oz, 2),
               round(-(cy - frame.oy), 1)]
        facts = {k: b.get(k) for k in (
            "floors", "floors_source", "floor_height", "windows", "doors", "blocks", "pitched",
            "columns", "room_walls", "slab_edges", "plan_layout", "fit_iou", "qa",
            "triangles") if b.get(k) is not None}
        under_m, clear_m, roof_m = _walk_inside(walk_idx, b["ring"], rasters)
        walk_m = under_m + clear_m
        corridors = _ground_passage(b)
        buildings.append({
            "id": b["id"], "name": b["name"], "abbrev": b.get("abbrev"),
            "number": b.get("number"), "tier": b["tier"], "how": b["style_source"],
            "campus": b["campus"], "year": b.get("year"),
            "height_m": height, "footprint_m2": b["footprint_m2"], "sqft": b.get("sqft"),
            "route_m": b.get("route_distance_m"), "pos": pos, "ring": ring,
            "style": b.get("style"), "facts": facts,
            "walk_inside_m": round(walk_m, 1) if walk_m else None,
            "walk_under_m": round(under_m, 1) if under_m else None,
            "walk_roof_m": round(roof_m, 1) if under_m else None})
        title = f"{b['name'].title()} ({b.get('abbrev') or b['id']})"
        # How much of UH's own walkway network runs through this footprint, and whether a
        # photograph explains it. `open` is the explanation and needs nothing further; the
        # other two are questions, and they are asked of every building, not only the ones
        # with no style sheet at all.
        if walk_m >= WALK_IN_FOOTPRINT_M and corridors != "open":
            # The lidar says which of the two it is: a roof over the path means a real
            # passage under the building; nothing standing means the outline is wider than
            # the building and the walls are drawn in the wrong place.
            where = (f"{under_m:.0f} m of it runs under a roof the lidar measures "
                     f"{roof_m:.1f} m up" if under_m >= WALK_IN_FOOTPRINT_M else
                     f"the lidar finds nothing standing over {clear_m:.0f} m of it, so the "
                     f"outline is wider than the building")
            if corridors == "enclosed":
                checks.append({
                    "cat": "corridor-conflict", "sev": 2, "pos": pos, "building": b["id"],
                    "title": f"{title}: {walk_m:.0f} m of surveyed walkway runs through a "
                             f"footprint photographed as enclosed ({where})",
                    "why": f"Two pieces of evidence disagree, and {where}. "
                           "UH's own land-cover survey "
                           "draws walkway through this footprint, which means there is a "
                           "way under or through the building; the photograph this "
                           "building's style sheet cites says the ground is walled in. "
                           "Usually one of three things: the footprint is drawn around a "
                           "covered lanai or arcade that is outside the walls, the ground "
                           "floor has a through-passage the upper floors do not, or the "
                           "reading was taken from an upper-floor photo. The model follows "
                           "the photograph and walls it in, so the training labels call "
                           "that path blocked. Which is it?"})
            else:
                checks.append({
                    "cat": "walled-walkway", "sev": 3, "pos": pos, "building": b["id"],
                    "title": f"{title}: {walk_m:.0f} m of surveyed walkway runs through it, "
                             f"and it is drawn solid ({where})",
                    "why": f"{where.capitalize()}. "
                           "UH's own walkway survey puts a path through this footprint, so "
                           "there is a way under or through the building -- an open ground "
                           "floor, a breezeway, an arcade. Nothing says so, so the model "
                           "walls it in, and the training labels call that path blocked. "
                           "Is the ground floor open here? One photograph settles it."})
        if (b["style_source"] == "unverified" and b["tier"] != "C"
                and walk_m < WALK_IN_FOOTPRINT_M):
            if not b["campus"] and (b.get("uh_slab_share") or 0) < UH_SLAB_SHARE:
                # UH's own survey has no building here, so this is a neighbour's and there is
                # nothing to research. Say so rather than asking an unanswerable question.
                checks.append({
                    "cat": "off-campus", "sev": 1, "pos": pos, "building": b["id"],
                    "title": f"{title}: not a building UH surveys, drawn as grey massing",
                    "why": "A city or OSM footprint that UH's map does not name and that "
                           "UH's own land-cover survey puts no building slab under: a "
                           "neighbour's building just off campus. It is drawn as plain "
                           "measured massing on purpose, and needs no photograph. Only "
                           "worth a look if the shape is wrong where the route passes it."})
            else:
                checks.append({
                    "cat": "unverified", "sev": 2, "pos": pos, "building": b["id"],
                    "title": f"{title}: plain grey, not researched",
                    "why": ("UH's own land-cover survey puts a building slab under "
                            f"{b['uh_slab_share']:.0%} of this footprint, so it is one of "
                            "UH's buildings -- but its map does not name it, so "
                            if b.get("uh_slab_share") else
                            "UH's map names this building but ")
                           + "there is no photo and no style sheet, and it is grey massing "
                             "without windows or doors (by the project rule). What is this "
                             "building, and what does its ground floor look like?"})
        elif b["style_source"] == "twin":
            checks.append({
                "cat": "twin", "sev": 1 if b.get("qa") == "PASS" else 2, "pos": pos,
                "building": b["id"],
                "title": f"{title}: facade built from UH's floor plans ({b.get('qa')}, "
                         f"fit {b.get('fit_iou')})",
                "why": "The outline, the storeys and every window opening come from UH's "
                       "Space Inventory sheets fitted onto the mapped footprint and the "
                       "lidar. Does the shape match, are the floors the right height, and "
                       "is the walkway open where the model shows it open?"})
        elif b.get("plan_layout") and b["campus"]:
            checks.append({
                "cat": "plan", "sev": 2, "pos": pos, "building": b["id"],
                "title": f"{title}: floors built from UH floor plans",
                "why": "The rooms and walls were fitted from UH's floor plans onto the lidar "
                       "roof. Compare the shape, the number of floors and any open corridors "
                       "with the real building."})
        elif b["style_source"] == "sheet" and (b.get("style") or {}).get("confidence") in (
                "low", "guess", "unsure"):
            checks.append({
                "cat": "style", "sev": 1, "pos": pos, "building": b["id"],
                "title": f"{title}: low-confidence look",
                "why": "The style sheet says it is low confidence. Is the colour, window "
                       "layout and entrance right?"})
    return buildings, checks
