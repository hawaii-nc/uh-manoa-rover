"""Read a city's published 3D building layer (an Esri i3s "scene layer").

Honolulu publishes every building on Oʻahu as a 3D-object scene layer: real
multipatch roof geometry, plus a surveyed roof type and a top and base elevation
for each building. That answers two questions the rest of the project is not
allowed to guess:

- **roof type** -- `CLAUDE.md` forbids deriving a roof from the year built, and a
  floor plan does not draw one. Until now roof form came only from the lidar
  gradient. This layer states it: `Flat`, `Pitched`, `Complex`.
- **building height** -- an independent figure to check the lidar massing against,
  the same way `contour_check` checks the terrain.

The layer carries no facade imagery (no texture sets), so it says nothing about
walls, windows or doors. It is roofs and heights only.

**Why the roof triangles are read but not built.** The pipeline calls
`fetch_buildings(..., keep_roof=False)`. The city's mesh averages about 27 triangles
a building; the lidar is a 0.5 m grid, so it resolves the same roof far better, and
every building inside the corridor has lidar over it. Using the city's geometry in
place of that would be a downgrade. What the city has and the lidar does not is the
*classification* -- a surveyor's judgement that a roof is flat, pitched or complex --
and an independently derived height to check ours against. Those are what we take.
`keep_roof=True` still returns the triangles, for a caller that wants to look at them.

An i3s layer is a tree of nodes, each with an oriented bounding box (`obb`) and a
binary mesh. The tree is walked down to the nodes whose box covers the site, then
their geometry and per-feature attributes are decoded. Everything here except
`read_layer`, `nodes_over_bbox` and `fetch_buildings` is a pure function over
bytes, so it is tested offline against blobs built in the test.

Coordinates in the published layer are Web Mercator (EPSG:3857) with vertex
positions given relative to the node's `obb.center`, and Z in metres above the
layer's own vertical datum. `fetch_buildings` returns both the raw Z and the
mercator position; the caller reprojects and applies the site's vertical shift.
"""

from __future__ import annotations

import gzip
import json
import math
import re
import struct
import urllib.request
from dataclasses import dataclass, field

MERCATOR_R = 20037508.342789244
USER_AGENT = "campus-rover/0.1"
TIMEOUT_S = 90

# A source we may not build from. CyberCity3D is a commercial vendor; its buildings
# ride along inside the City's layer. Treated like the Maxar imagery: recorded, never
# used. Everything else in the layer is NGA or the City's own survey.
RESTRICTED_SOURCES = ("cybercity",)

# How much of our own measured height the city's model has to cover before its roof
# type is taken as being about the same building.
#
# ASSUMPTION, read off the join over UH Manoa (61 buildings carrying both heights).
# The city serves clean multipatch roofs, so a gabled building's Z_Max is its ridge
# while our massing height is measured to the lidar surface: a pitched roof the two
# agree about still comes out short, down to 0.63 of our height in this data. Below
# 0.6 every case was the city modelling one wing or an outbuilding inside the
# footprint rather than the mass we measured. It is a guard, not a tuning knob -- no
# roof in the current build is decided by it -- and raising it would start throwing
# away honest gables.
MIN_HEIGHT_SHARE = 0.6

# The year named in the layer's own `Source` string: NGA2011 -> 2011. `CyberCity` and
# the ArcGIS Urban additions name none, and an undated source cannot be shown to
# predate anything.
_SURVEY_YEAR = re.compile(r"(?:19|20)\d{2}")

_TYPES = {"UInt8": ("B", 1), "UInt16": ("H", 2), "UInt32": ("I", 4), "UInt64": ("Q", 8),
          "Int16": ("h", 2), "Int32": ("i", 4), "Int64": ("q", 8),
          "Float32": ("f", 4), "Float64": ("d", 8)}


def lonlat_to_mercator(lon: float, lat: float) -> tuple[float, float]:
    """WGS84 degrees -> Web Mercator metres."""
    x = lon * MERCATOR_R / 180.0
    y = math.log(math.tan((90.0 + lat) * math.pi / 360.0)) / (math.pi / 180.0)
    return x, y * MERCATOR_R / 180.0


def mercator_to_lonlat(x: float, y: float) -> tuple[float, float]:
    """Web Mercator metres -> WGS84 degrees."""
    lon = x / MERCATOR_R * 180.0
    lat = math.degrees(2.0 * math.atan(math.exp(y / MERCATOR_R * math.pi)) - math.pi / 2.0)
    return lon, lat


# ---- binary decoding (pure) --------------------------------------------------------


@dataclass
class NodeMesh:
    """One node's decoded mesh. Positions are relative to the node's `obb.center`."""

    vertices: list[tuple[float, float, float]]
    normals: list[tuple[float, float, float]]
    feature_ids: list[int]
    face_ranges: list[tuple[int, int]]   # inclusive triangle index range per feature

    @property
    def triangles(self) -> int:
        return len(self.vertices) // 3


def _read_header(blob: bytes, header: list[dict], offset: int = 0) -> tuple[dict, int]:
    """Read a buffer's header fields in order.

    The published layer spells the value type `type` in a geometry header and
    `valueType` in an attribute header. Both are accepted; a header item naming
    neither is a layer this reader does not understand.
    """
    out: dict = {}
    for item in header:
        kind = item.get("valueType") or item.get("type")
        if kind not in _TYPES:
            raise ValueError(f"unsupported i3s header field: {item!r}")
        fmt, size = _TYPES[kind]
        out[item["property"]] = struct.unpack_from("<" + fmt, blob, offset)[0]
        offset += size
    return out, offset


def decode_geometry(blob: bytes, schema: dict) -> NodeMesh:
    """Decode one `PerAttributeArray` geometry buffer using the layer's schema.

    The buffer is a header, then every vertex attribute as a separate array in
    `schema["ordering"]`, then the per-feature arrays in `featureAttributeOrder`.
    Only `position` and `normal` are kept; uv and vertex colour are skipped,
    because the layer ships no textures and its colours are a flat white.
    """
    if schema.get("topology") != "PerAttributeArray":
        raise ValueError(f"unsupported i3s topology: {schema.get('topology')!r}")
    head, off = _read_header(blob, schema.get("header", []))
    vcount = int(head.get("vertexCount", 0))
    fcount = int(head.get("featureCount", 0))

    attrs = schema.get("vertexAttributes", {})
    kept: dict[str, list] = {}
    for name in schema.get("ordering", []):
        spec = attrs.get(name)
        if spec is None:
            continue
        fmt, size = _TYPES[spec["valueType"]]
        per = int(spec.get("valuesPerElement", 1))
        n = vcount * per
        if name in ("position", "normal"):
            flat = struct.unpack_from(f"<{n}{fmt}", blob, off)
            kept[name] = [tuple(flat[i * per:i * per + per]) for i in range(vcount)]
        off += n * size

    ids: list[int] = []
    ranges: list[tuple[int, int]] = []
    fattrs = schema.get("featureAttributes", {})
    for name in schema.get("featureAttributeOrder", []):
        spec = fattrs.get(name)
        if spec is None:
            continue
        fmt, size = _TYPES[spec["valueType"]]
        per = int(spec.get("valuesPerElement", 1))
        n = fcount * per
        flat = struct.unpack_from(f"<{n}{fmt}", blob, off)
        if name == "id":
            ids = list(flat)
        elif name == "faceRange":
            ranges = [(flat[i * 2], flat[i * 2 + 1]) for i in range(fcount)]
        off += n * size

    return NodeMesh(vertices=kept.get("position", []), normals=kept.get("normal", []),
                    feature_ids=ids, face_ranges=ranges)


def decode_attribute(blob: bytes, spec: dict) -> list:
    """Decode one per-feature attribute buffer (`attributeStorageInfo` entry).

    Strings carry a byte count each and are NUL-terminated; numbers are a plain
    array. Both follow the header, aligned to the value size.
    """
    head, off = _read_header(blob, spec.get("header", []))
    count = int(head.get("count", 0))
    if "attributeByteCounts" in spec:
        fmt, size = _TYPES[spec["attributeByteCounts"]["valueType"]]
        off = -(-off // size) * size
        counts = struct.unpack_from(f"<{count}{fmt}", blob, off)
        off += count * size
        out: list = []
        for n in counts:
            out.append(blob[off:off + n].split(b"\x00")[0].decode("utf8", "replace"))
            off += n
        return out
    values = spec.get("attributeValues")
    if values is None:
        return []
    fmt, size = _TYPES[values["valueType"]]
    off = -(-off // size) * size
    return list(struct.unpack_from(f"<{count}{fmt}", blob, off))


def obb_contains(obb: dict, x: float, y: float, pad_m: float = 0.0) -> bool:
    """Is (x, y) inside a node's oriented bounding box, in plan, with a margin?

    The box is given as a centre, half sizes and a quaternion. The point is moved
    into the box's own frame by the inverse rotation, then compared per axis. Only
    the two horizontal axes are tested: a site is a map extent, not a height band.
    """
    cx, cy = obb["center"][0], obb["center"][1]
    half = obb["halfSize"]
    qx, qy, qz, qw = obb["quaternion"]

    def mul(a, b):
        ax, ay, az, aw = a
        bx, by, bz, bw = b
        return (aw * bx + ax * bw + ay * bz - az * by,
                aw * by - ax * bz + ay * bw + az * bx,
                aw * bz + ax * by - ay * bx + az * bw,
                aw * bw - ax * bx - ay * by - az * bz)

    local = mul(mul((-qx, -qy, -qz, qw), (x - cx, y - cy, 0.0, 0.0)), (qx, qy, qz, qw))
    return all(abs(local[i]) <= half[i] + pad_m for i in (0, 1))


# ---- one building ------------------------------------------------------------------


@dataclass
class CityBuilding:
    """One building as the city publishes it."""

    feature_id: int
    x: float                     # Web Mercator metres
    y: float
    roof_type: str = ""          # Flat / Pitched / Complex, "" when the city left it blank
    base_z: float | None = None  # metres, the layer's own vertical datum
    top_z: float | None = None
    source: str = ""             # NGA2011, CyberCity, ...
    triangles: int = 0
    roof: list[tuple[tuple[float, float, float], ...]] = field(default_factory=list)

    @property
    def restricted(self) -> bool:
        """True when the licence of this building's source does not let us build it."""
        return any(word in self.source.lower() for word in RESTRICTED_SOURCES)

    @property
    def height_m(self) -> float | None:
        if self.base_z is None or self.top_z is None:
            return None
        return round(self.top_z - self.base_z, 2)

    def lonlat(self) -> tuple[float, float]:
        return mercator_to_lonlat(self.x, self.y)


def buildings_from_node(mesh: NodeMesh, centre: tuple[float, float, float],
                        attrs: dict[str, list], keep_roof: bool = True) -> list[CityBuilding]:
    """Split one node's mesh into buildings and attach the node's attributes.

    `attrs` maps an attribute name to the decoded list, one value per feature in
    the same order as `mesh.feature_ids`. Vertex positions are offset by `centre`,
    so the result is in the layer's own coordinate system.
    """
    cx, cy, cz = centre
    out: list[CityBuilding] = []
    for i, fid in enumerate(mesh.feature_ids):
        lo, hi = mesh.face_ranges[i] if i < len(mesh.face_ranges) else (0, -1)
        tris = []
        xs: list[float] = []
        ys: list[float] = []
        for tri in range(lo, hi + 1):
            v = []
            for k in range(3):
                idx = tri * 3 + k
                if idx >= len(mesh.vertices):
                    break
                px, py, pz = mesh.vertices[idx]
                v.append((px + cx, py + cy, pz + cz))
                xs.append(px + cx)
                ys.append(py + cy)
            if len(v) == 3:
                tris.append(tuple(v))
        if not xs:
            continue
        b = CityBuilding(feature_id=int(fid), x=sum(xs) / len(xs), y=sum(ys) / len(ys),
                         triangles=len(tris))
        for name, key in (("ROOFTYPE", "roof_type"), ("Source", "source")):
            values = attrs.get(name) or []
            if i < len(values):
                setattr(b, key, str(values[i]).strip())
        for name, key in (("Z_Min", "base_z"), ("Z_Max", "top_z"),
                          ("BaseElev3d", "base_z"), ("TopElev3d", "top_z")):
            values = attrs.get(name) or []
            if i < len(values) and getattr(b, key) is None:
                setattr(b, key, float(values[i]))
        if keep_roof:
            b.roof = tris
        out.append(b)
    return out


CITATION = ("City and County of Honolulu, Honolulu_Building_Multipatch_Updates "
            "(3D building scene layer, ROOFTYPE / Z_Min / Z_Max)")


def roof_evidence(buildings: list[CityBuilding], footprints, transform=None,
                  use_restricted: bool = False) -> dict[str, dict]:
    """What the city's 3D layer says about each of our buildings.

    `footprints` is `[(key, shapely polygon)]` in the site's CRS. `transform` maps a
    city building's (x, y) into that CRS; the default assumes they already match.

    A building often covers several city parts -- a wing, a stair core, a plant
    room -- each with its own roof type. The reported `roof_type` is the one
    covering the most roof *area* (triangle count), not the most parts, so a small
    shed does not outvote the main roof. Parts whose source licence does not let us
    build them are counted and otherwise left out, unless `use_restricted` is set.
    """
    from shapely import STRtree
    from shapely.geometry import Point

    if not buildings or not footprints:
        return {}
    keys = [k for k, _ in footprints]
    polys = [p for _, p in footprints]
    tree = STRtree(polys)
    out: dict[str, dict] = {}
    for b in buildings:
        x, y = transform(b.x, b.y) if transform else (b.x, b.y)
        point = Point(x, y)
        for j in tree.query(point):
            if not polys[int(j)].covers(point):
                continue
            rec = out.setdefault(keys[int(j)], {"parts": 0, "restricted_parts": 0,
                                                "roof_types": {}, "sources": [],
                                                "source": CITATION})
            if b.restricted and not use_restricted:
                rec["restricted_parts"] += 1
                continue
            rec["parts"] += 1
            if b.roof_type:
                rec["roof_types"][b.roof_type] = (rec["roof_types"].get(b.roof_type, 0)
                                                  + max(b.triangles, 1))
            if b.source and b.source not in rec["sources"]:
                rec["sources"].append(b.source)
            if b.base_z is not None:
                rec["base_z_m"] = min(rec.get("base_z_m", b.base_z), b.base_z)
            if b.top_z is not None:
                rec["top_z_m"] = max(rec.get("top_z_m", b.top_z), b.top_z)
            break
    for rec in out.values():
        if rec["roof_types"]:
            rec["roof_type"] = max(rec["roof_types"], key=lambda k: rec["roof_types"][k])
        if "base_z_m" in rec and "top_z_m" in rec:
            rec["height_m"] = round(rec["top_z_m"] - rec["base_z_m"], 2)
    return {k: v for k, v in out.items() if v["parts"] or v["restricted_parts"]}


def roof_summary(buildings: list[CityBuilding]) -> dict:
    """What came back, for `world.json`: counts by roof type, source and licence."""
    kinds: dict[str, int] = {}
    sources: dict[str, int] = {}
    for b in buildings:
        kinds[b.roof_type or "unstated"] = kinds.get(b.roof_type or "unstated", 0) + 1
        sources[b.source or "unstated"] = sources.get(b.source or "unstated", 0) + 1
    heights = sorted(b.height_m for b in buildings if b.height_m is not None)
    out = {"buildings": len(buildings), "roof_type": kinds, "source": sources,
           "restricted": sum(1 for b in buildings if b.restricted),
           "triangles": sum(b.triangles for b in buildings)}
    if heights:
        out["height_m"] = {"min": heights[0], "median": heights[len(heights) // 2],
                           "max": heights[-1]}
    return out


# ---- network ----------------------------------------------------------------------


def _get(url: str) -> bytes:  # pragma: no cover - network
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT,
                                               "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
        body = resp.read()
        if resp.headers.get("Content-Encoding") == "gzip":
            body = gzip.decompress(body)
    return body


def read_layer(url: str) -> dict:  # pragma: no cover - network
    """The scene layer's description: geometry schema, attribute storage, node pages."""
    return json.loads(_get(f"{url.rstrip('/')}?f=json"))


def probes(x0: float, y0: float, x1: float, y1: float, pad_m: float) -> list[tuple]:
    """Points close enough together that a node box over the site holds one of them.

    The corners and the middle alone are not: a leaf node is about 200 m across, and on a
    2 km campus everything between those five points was skipped."""
    def along(a, b):
        n = max(1, math.ceil((b - a) / (pad_m * 1.4)))
        return [a + (b - a) * i / n for i in range(n + 1)]

    return [(x, y) for x in along(x0, x1) for y in along(y0, y1)]


def nodes_over_bbox(url: str, layer: dict, bbox_lonlat, pad_m: float = 60.0,
                    max_depth: int = 24,
                    progress=None) -> list[dict]:  # pragma: no cover - network
    """Walk the node tree down to the leaf nodes whose box covers the bbox.

    `bbox_lonlat` is (min_lon, min_lat, max_lon, max_lat). A node is kept when its
    box overlaps the bbox; a leaf (no children) that does is returned.
    """
    base = url.rstrip("/")
    per_page = int(layer.get("nodePages", {}).get("nodesPerPage", 64))
    pages: dict[int, list] = {}

    def node(index: int) -> dict:
        page = index // per_page
        if page not in pages:
            pages[page] = json.loads(_get(f"{base}/nodepages/{page}?f=json"))["nodes"]
        return pages[page][index % per_page]

    x0, y0 = lonlat_to_mercator(bbox_lonlat[0], bbox_lonlat[1])
    x1, y1 = lonlat_to_mercator(bbox_lonlat[2], bbox_lonlat[3])
    corners = probes(x0, y0, x1, y1, pad_m)

    current, leaves, depth = [0], [], 0
    while current and depth < max_depth:
        nxt: list[int] = []
        for index in current:
            item = node(index)
            if not any(obb_contains(item["obb"], px, py, pad_m) for px, py in corners):
                continue
            children = item.get("children") or []
            if children:
                nxt += children
            else:
                leaves.append(item)
        if progress:
            progress(f"depth {depth}: {len(nxt)} nodes over the site, {len(leaves)} leaves")
        current, depth = nxt, depth + 1
    return leaves


def fetch_buildings(url: str, bbox_lonlat, wanted=("ROOFTYPE", "Source", "Z_Min", "Z_Max"),
                    keep_roof: bool = True,
                    progress=None) -> list[CityBuilding]:  # pragma: no cover - network
    """Every building the city publishes over the bbox, with its roof and attributes."""
    base = url.rstrip("/")
    layer = read_layer(url)
    schema = layer["store"]["defaultGeometrySchema"]
    storage = {a["name"]: a for a in layer.get("attributeStorageInfo", [])}
    out: list[CityBuilding] = []
    for item in nodes_over_bbox(url, layer, bbox_lonlat, progress=progress):
        res = item.get("mesh", {}).get("geometry", {}).get("resource")
        if res is None:
            continue
        mesh = decode_geometry(_get(f"{base}/nodes/{res}/geometries/0"), schema)
        attrs = {}
        for name in wanted:
            spec = storage.get(name)
            if spec is None:
                continue
            try:
                attrs[name] = decode_attribute(_get(f"{base}/nodes/{res}/attributes/"
                                                    f"{spec['key']}/0"), spec)
            except (OSError, ValueError, struct.error):
                continue
        found = buildings_from_node(mesh, tuple(item["obb"]["center"]), attrs,
                                    keep_roof=keep_roof)
        out += found
        if progress:
            progress(f"node {res}: {len(found)} buildings, {mesh.triangles} triangles")
    return out


def survey_year(sources) -> int | None:
    """The latest year the city's own `Source` strings name, e.g. `NGA2011` -> 2011.

    `None` when no source names one. That is not a licence to distrust the record;
    it only means the source cannot be shown to predate a particular building.
    """
    years = [int(m.group(0)) for s in sources or ()
             for m in [_SURVEY_YEAR.search(str(s))] if m]
    return max(years) if years else None


def usable_roof_type(said: dict | None, height_m: float,
                     year_built=None) -> tuple[str, str]:
    """The city's roof type for a building, or `""` and why it is about something else.

    Two provenance checks, both made against the city's own record:

    * **A survey cannot classify a building that did not exist when it was flown.**
      Most of this layer is NGA 2011 geometry, so for anything built since, the parts
      inside the footprint are whatever stood there before. This reads `YEAR_BUILT`
      only to date the *source* against the building; it never infers a roof from the
      year, which the project's sourcing rule forbids.
    * **The city has to have modelled the mass we measured.** Where its height is a
      small share of the lidar's (`MIN_HEIGHT_SHARE`), its parts cover a wing or an
      outbuilding inside the footprint, so the roof type its triangles voted for is
      not this building's roof.

    The reason is returned rather than logged so the caller can put it in the record:
    a rejected roof type is a fact about the data, not a silent miss.
    """
    roof = (said or {}).get("roof_type") or ""
    if not roof:
        return "", ""
    flown = survey_year((said or {}).get("sources"))
    try:
        built = int(str(year_built)[:4]) if year_built else None
    except (TypeError, ValueError):
        built = None
    if flown and built and built > flown:
        return "", f"surveyed {flown}, built {built}"
    stated = (said or {}).get("height_m")
    if stated and height_m > 0:
        share = float(stated) / float(height_m)
        if share < MIN_HEIGHT_SHARE:
            return "", (f"the city models {share:.0%} of the {height_m:.0f} m"
                        " the lidar measured")
    return roof, ""
