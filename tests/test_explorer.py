"""The explorer bundle: data the page reads, and the split into shareable files."""

import io
import json
import pathlib
import struct

import pytest

from campus_rover import lightbake
from campus_rover.explorer import KINDS, build_explorer, collect, split_files
from campus_rover.site import load_site
from campus_rover.world import build_world, export_glb


@pytest.fixture(scope="module", autouse=True)
def one_light():
    """The bounced light is worked out once for the pages built here, with few rays: these tests
    look at how it is packed, `test_lightbake.py` at the numbers."""
    real, kept = lightbake.write, {}

    def write(world, line, out, **kw):
        if id(world) not in kept:
            kept[id(world)] = real(world, line, out, n_rays=16), out.read_bytes() if \
                out.exists() else b""
        meta, data = kept[id(world)]
        if meta:
            out.write_bytes(data)
        return meta and {**meta, "file": out.name}

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(lightbake, "write", write)
        yield


@pytest.fixture(scope="module")
def demo():
    site = load_site("demo_campus")
    return site, build_world(site, lite=True)


def test_every_scene_part_goes_in_exactly_one_file(demo):
    _, world = demo
    filters = split_files()
    for key in world.scene.parts:
        assert sum(bool(keep(key)) for keep in filters.values()) == 1, key


def test_lite_export_is_smaller_and_keeps_ground_textures(demo, tmp_path):
    _, world = demo
    full, lite = tmp_path / "full.glb", tmp_path / "lite.glb"
    export_glb(world.scene, full)
    export_glb(world.scene, lite, lite=True)
    assert lite.stat().st_size < full.stat().st_size

    def textured(path):
        raw = path.read_bytes()
        meta = json.loads(raw[20:20 + struct.unpack("<I", raw[12:16])[0]])
        return {m["name"] for m in meta["materials"]
                if "baseColorTexture" in m["pbrMetallicRoughness"]
                and not m["name"].startswith(("crown_", "shrub_", "palm_"))}  # shared plant models

    assert textured(lite) <= textured(full)
    # The ground keeps its texture, and so does bark: a trunk is one of the things the
    # rover's camera is nearest to, and a smooth grey one does not read as a tree.
    assert all(name.startswith(("ground_", "walkway", "road", "grass", "bark_"))
               or "ground" in name for name in textured(lite))
    assert any(name.startswith("bark_") for name in textured(lite))
    # ...but an upright wall does not: a texture laid on straight down would streak it.
    assert not any(name.startswith(("wall_", "ground_curb", "ground_wall"))
                   for name in textured(lite))


def test_data_describes_the_network_routes_and_checks(demo):
    site, world = demo
    data = collect(site, world)
    json.dumps(data)                                  # the page reads it as JSON
    assert data["edges"] and all(len(e) == 13 for e in data["edges"])
    assert all(0 <= e[6] < len(KINDS) for e in data["edges"])
    ids = [c["id"] for c in data["checks"]]
    assert len(ids) == len(set(ids)), "check ids must be unique so marks do not collide"
    assert set(data["routes"]) == set(site.routes)
    for route in data["routes"].values():
        for leg in route["legs"]:
            assert leg["passable"] == (not leg["stretches"] and bool(leg["pts"]))
    for b in data["buildings"]:
        assert len(b["ring"]) >= 3 and b["how"] in ("sheet", "unverified", "procedural")
    for c in data["checks"]:
        assert c["title"] and c["why"] and len(c["pos"]) == 3


def test_check_ids_are_stable_between_builds(demo):
    site, world = demo
    first = [c["id"] for c in collect(site, world)["checks"]]
    second = [c["id"] for c in collect(site, world)["checks"]]
    assert first == second


def test_bundle_has_the_page_the_data_and_small_files(demo, tmp_path):
    site, world = demo
    # The demo ground is one dense raster mesh, so allow it more than a real site's ground.
    with pytest.raises(RuntimeError, match="over 1 MiB"):
        build_explorer(site, world, tmp_path / "small", max_file_mb=1)
    files = build_explorer(site, world, tmp_path / "x", max_file_mb=64)
    for name in ("index.html", "data.json", "world_ground.glb", "world_structures.glb",
                 "world_objects.glb"):
        assert files[name].exists()
    assert (tmp_path / "x" / "vendor" / "three.module.min.js").exists()
    assert (tmp_path / "x" / "lod.js").exists()             # the page imports it as it loads
    data = json.loads(files["data.json"].read_text())
    assert set(data["files"]) == {"ground", "structures", "objects", "agents"}


def test_a_crossing_nobody_mapped_becomes_one_check_per_stretch_of_road():
    from campus_rover.explorer import _leg_checks

    def option(x, road):
        return {"from": [x, 20.0, 0.0], "to": [x, 20.0, 9.0], "length_m": 9.0, "road": road,
                "evidence": []}

    leg = {"id": "a>b", "label": "A → B", "stretches": [
        {"reason": "unverified crossing", "kind": "crosswalk", "from": [0, 0, 0], "to": [0, 0, 9],
         "length_m": 9.0, "max_grade": 0.01}],
        "options": [option(0, "Campus Rd"), option(8, "Campus Rd"), option(300, "Campus Rd"),
                    option(5, "Farrington Rd")]}
    checks = _leg_checks(leg)
    assert [c["cat"] for c in checks] == ["crossing-needed"] * 3      # not a "blocked" stretch
    assert sorted(c["title"].split("crossing of ")[1].split(",")[0] for c in checks) == [
        "Campus Rd", "Campus Rd", "Farrington Rd"]
    assert all(c["sev"] == 3 and c["marks"] for c in checks)


def _fake_pbr(folder, name="concrete", px=256):
    """A tiny stand-in for what `fetch-pbr` downloads, so the binding can be tested offline."""
    import json as _json

    from PIL import Image

    out = folder / "pbr"
    out.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (px, px), (160, 150, 140)).save(out / f"{name}_albedo.jpg")
    Image.new("RGB", (px, px), (128, 128, 255)).save(out / f"{name}_normal.jpg")
    (out / f"{name}.json").write_text(_json.dumps(
        {"name": name, "source": "https://example.invalid", "licence": "CC0", "tile_m": 3.0,
         "maps": {"albedo": f"{name}_albedo.jpg", "normal": f"{name}_normal.jpg"}}))
    return folder


def _materials(path):
    raw = path.read_bytes()
    return json.loads(raw[20:20 + struct.unpack("<I", raw[12:16])[0]])


def test_explorer_gets_the_photographed_materials_and_shrinks_them(demo, tmp_path):
    """The page the owner checks the model on — and that `build-dataset` renders training
    images through — must show the same materials as the Isaac stage, not the old tiles."""
    from PIL import Image

    site, world = demo
    assets = _fake_pbr(tmp_path / "assets", px=512)
    files = build_explorer(site, world, tmp_path / "x", max_file_mb=64, assets=assets,
                           texture_px=128)
    meta = _materials(files["world_ground.glb"])
    photo = [m for m in meta["materials"] if "normalTexture" in m]
    assert photo, "the fetched set did not reach the explorer"
    for m in photo:
        assert m["pbrMetallicRoughness"]["baseColorFactor"][:3] == [1.0, 1.0, 1.0]
    for image in meta["images"]:
        view = meta["bufferViews"][image["bufferView"]]
        start = 20 + struct.unpack("<I", files["world_ground.glb"].read_bytes()[12:16])[0] + 8
        raw = files["world_ground.glb"].read_bytes()
        data = raw[start + view["byteOffset"]:start + view["byteOffset"] + view["byteLength"]]
        assert max(Image.open(io.BytesIO(data)).size) <= 128


def test_paint_keeps_its_own_colour_over_the_surface_relief(demo, tmp_path):
    """A red kerb is painted concrete: the paint colour, not concrete's, but concrete's
    relief. Multiplying the paint by the surface photo would darken white road paint."""
    from campus_rover.meshkit import Scene

    _, world = demo
    scene = Scene()
    mat = scene.material("paint_white_concrete", (0.93, 0.93, 0.90), texture="concrete",
                         paint=True)
    mesh = scene.mesh("ground", "road_marking", mat)
    mesh.quad((0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0))
    out = tmp_path / "paint.glb"
    export_glb(scene, out, assets=_fake_pbr(tmp_path / "assets"))
    m = _materials(out)["materials"][0]
    assert "baseColorTexture" not in m["pbrMetallicRoughness"]
    assert m["pbrMetallicRoughness"]["baseColorFactor"][:3] == pytest.approx([0.93, 0.93, 0.90])
    assert "normalTexture" in m, "paint should still take the surface's relief"


def test_a_twin_building_carries_the_same_mapped_facts_as_a_generated_one():
    """`build-twin` and the massing generator each append a row to the same report, and
    the explorer indexes `height_m`, `centroid`, `ring`, `base_z` and `footprint_m2` on
    every row without asking which built it. The first real campus run died on a
    KeyError because the twin's row was missing them; `mapped_facts` is why it cannot
    happen again, and this is the contract it keeps."""
    from shapely.geometry import box

    from campus_rover.explorer import _buildings, _Frame
    from campus_rover.world import mapped_facts

    props = {"PROP_NUM": "1020", "ABBREV1": "QLC", "YEAR_BUILT": "1995", "SQ_FT": "70000"}
    poly = box(622100, 2355000, 622140, 2355030)
    twin = {**mapped_facts("b1", "QUEEN LILI`UOKALANI CENTER", "A", props, poly, 12.0, None),
            "style_source": "twin", "campus": True, "floors_source": "plan",
            "source": "twin", "triangles": 35556, "qa": "PASS", "floors": 4,
            "doors": 3, "fit_iou": 0.792, "base_z": 28.6, "height_m": 18.4}

    frame = _Frame((622000, 2354900, 0.0), lambda x, y: 0.0)
    built, checks = _buildings({"buildings": [twin]}, frame)
    assert built[0]["height_m"] == 18.4
    assert built[0]["pos"] == [120.0, 28.6, -115.0], "placed by its own grade, not the lidar's"
    assert built[0]["ring"], "the mapped outline reaches the page"
    assert built[0]["facts"]["floors"] == 4
    assert [c for c in checks if c["cat"] == "twin"], "a twin building is offered for checking"


def test_every_building_path_records_the_same_mapped_facts():
    """A key added to one branch and forgotten on the other is the bug this guards."""
    import inspect

    from campus_rover import world

    src = inspect.getsource(world.build_world)
    assert src.count("mapped_facts(") == 3, (
        "every buildings_report row must come through mapped_facts, so the three paths "
        "cannot drift apart")


def test_the_page_has_a_colour_for_every_check_it_is_given(demo, tmp_path):
    """`CAT[c.cat][0]` is read while the page is still building its markers, so a
    category the table has no entry for throws before `__ready` is ever set and the
    whole viewer stays blank. Adding the twin check did exactly that."""
    import re

    import campus_rover
    from campus_rover.explorer import collect

    page = (pathlib.Path(campus_rover.__file__).parent
            / "viewer" / "explorer.html").read_text()
    table = page.split("const CAT = {", 1)[1].split("};", 1)[0]
    known = set(re.findall(r"[{,\s]'?([A-Za-z-]+)'?\s*:\s*\[", table))

    site, world = demo
    data = collect(site, world)
    used = {c["cat"] for c in data["checks"]}
    assert used <= known, f"no colour in explorer.html for {sorted(used - known)}"


def _frame_at_origin():
    """An explorer frame that does not move anything: the check is about site coordinates."""
    from campus_rover.explorer import _Frame

    return _Frame(origin=(0.0, 0.0, 0.0), ground_z=lambda x, y: 0.0)


def test_a_building_drawn_over_a_surveyed_walkway_is_flagged():
    """A footprint with UH's own walkway running through it has a way under or through the
    building. With no photo saying so the model draws it solid, the training labels call
    that path blocked, and nobody notices. Measured on the real campus before the check
    existed: 385 m of surveyed network ran through buildings drawn solid, four of which
    turned out not to be buildings at all."""
    import networkx as nx

    from campus_rover.explorer import WALK_IN_FOOTPRINT_M, _buildings
    from campus_rover.graph import CampusGraph

    class FakePlanner:
        def __init__(self, pts):
            g = nx.Graph()
            for i, (x, y) in enumerate(pts):
                g.add_node(str(i), x=x, y=y)
                if i:
                    g.add_edge(str(i - 1), str(i), kind="walkway", length=2.0)
            self.graph = CampusGraph(g)

        def passable(self, d):
            return True

    # a 40 m walkway straight through a 30 x 30 m footprint
    through = FakePlanner([(100.0 + t, 115.0) for t in range(0, 41, 2)])
    beside = FakePlanner([(100.0 + t, 180.0) for t in range(0, 41, 2)])
    row = {"id": "cch_9", "name": "SOMETHING", "number": None, "tier": "A",
           "style_source": "unverified", "campus": True, "height_m": 10.0,
           "footprint_m2": 900.0, "centroid": [115.0, 115.0], "base_z": 0.0,
           "ring": [[100, 100], [130, 100], [130, 130], [100, 130], [100, 100]]}
    frame = _frame_at_origin()

    _, flagged = _buildings({"buildings": [dict(row)]}, frame, through)
    cats = {c["cat"] for c in flagged}
    assert "walled-walkway" in cats, cats
    hit = [c for c in flagged if c["cat"] == "walled-walkway"][0]
    assert hit["sev"] == 3                                  # ahead of a plain grey building
    assert "m of surveyed walkway" in hit["title"]

    _, plain = _buildings({"buildings": [dict(row)]}, frame, beside)
    assert {c["cat"] for c in plain} == {"unverified"}      # nothing runs through it

    _, none = _buildings({"buildings": [dict(row)]}, frame, None)
    assert {c["cat"] for c in none} == {"unverified"}       # no network to check against
    assert WALK_IN_FOOTPRINT_M > 0

    # The question is asked of researched buildings too. It used to run only where there was
    # no style sheet at all, which on the real campus asked about 4 of the 63 footprints with
    # walkway through them.
    photographed = dict(row, style_source="sheet",
                        style={"corridors": "enclosed", "wall": "#ccc"})
    _, conflict = _buildings({"buildings": [photographed]}, frame, through)
    assert [c["cat"] for c in conflict] == ["corridor-conflict"]
    assert conflict[0]["sev"] == 2
    assert "photographed as enclosed" in conflict[0]["title"]

    # `corridors: open` is the explanation, so there is nothing to ask.
    rows, open_ = _buildings(
        {"buildings": [dict(row, style_source="sheet", style={"corridors": "open"})]},
        frame, through)
    assert [c["cat"] for c in open_] == []
    assert rows[0]["walk_inside_m"] > WALK_IN_FOOTPRINT_M   # still measured and shown

    # And `walkway_under` answers the ground on its own, whatever the corridors above do.
    # The Art Building has enclosed galleries over a wing standing on piers: the photograph
    # of the piers settles the walkway, and the question stops being asked.
    _, settled = _buildings(
        {"buildings": [dict(row, style_source="sheet",
                            style={"corridors": "enclosed", "walkway_under": "open"})]},
        frame, through)
    assert [c["cat"] for c in settled] == []

    # A photograph can settle it the other way too -- the Maintenance Shops' open side is
    # work bays under a canopy, not a way through -- and then it is a conflict, not a blank.
    _, shut = _buildings(
        {"buildings": [dict(row, style_source="sheet", style={"walkway_under": "blocked"})]},
        frame, through)
    assert [c["cat"] for c in shut] == ["corridor-conflict"]


def test_the_sheet_and_the_page_read_the_ground_by_the_same_rule():
    """The report hands the style sheet on as a plain dict, so the page works the answer out
    again from the fields instead of calling `Style.ground_passage`. Two copies of a rule
    drift; this is the test that says they have not."""
    from campus_rover.explorer import _ground_passage
    from campus_rover.style import Style

    for corridors in (None, "open", "enclosed"):
        for under in (None, "open", "blocked"):
            style = Style(id="x", corridors=corridors, walkway_under=under)
            style.validate()
            assert _ground_passage({"style": {"corridors": corridors, "walkway_under": under}}) \
                == style.ground_passage(), (corridors, under)
    assert _ground_passage({}) is None                      # no sheet at all is not a no


def test_the_lidar_says_whether_the_path_runs_under_the_building_or_beside_it():
    """Two different faults look the same in the footprint: a real passage under the
    building, and an outline drawn wider than the building it describes. The first needs a
    photograph of the ground floor, the second needs the footprint fixed, and the lidar
    tells them apart -- is there a roof over the path or is there nothing standing?"""
    import networkx as nx
    import numpy as np

    from campus_rover.explorer import _buildings
    from campus_rover.graph import CampusGraph
    from campus_rover.lidar import Rasters

    class FakePlanner:
        def __init__(self, pts):
            g = nx.Graph()
            for i, (x, y) in enumerate(pts):
                g.add_node(str(i), x=x, y=y)
                if i:
                    g.add_edge(str(i - 1), str(i), kind="walkway", length=2.0)
            self.graph = CampusGraph(g)

        def passable(self, d):
            return True

    def rasters(roof: float | None) -> Rasters:
        n, res = 400, 0.5
        nan = np.full((n, n), np.nan)
        bld = nan.copy()
        if roof is not None:
            bld[:] = roof
        return Rasters(0.0, 0.0, res, np.zeros((n, n)), bld, nan.copy(),
                       np.full((n, n), np.inf), np.ones((n, n), dtype=np.uint16))

    through = FakePlanner([(100.0 + t, 115.0) for t in range(0, 41, 2)])
    row = {"id": "cch_9", "name": "SOMETHING", "number": None, "tier": "A",
           "style_source": "sheet", "campus": True, "height_m": 10.0, "style": {},
           "footprint_m2": 900.0, "centroid": [115.0, 115.0], "base_z": 0.0,
           "ring": [[100, 100], [130, 100], [130, 130], [100, 130], [100, 100]]}
    frame = _frame_at_origin()

    roofed, ck = _buildings({"buildings": [dict(row)]}, frame, through, rasters(11.5))
    assert [c["cat"] for c in ck] == ["walled-walkway"]
    assert "under a roof the lidar measures 11.5 m up" in ck[0]["title"]
    assert roofed[0]["walk_under_m"] > 25 and roofed[0]["walk_roof_m"] == 11.5

    bare, ck2 = _buildings({"buildings": [dict(row)]}, frame, through, rasters(None))
    assert [c["cat"] for c in ck2] == ["walled-walkway"]
    assert "nothing standing over" in ck2[0]["title"]
    assert not bare[0]["walk_under_m"]

    # With no lidar to ask, the question is still asked -- it just cannot say which it is.
    _, ck3 = _buildings({"buildings": [dict(row)]}, frame, through, None)
    assert [c["cat"] for c in ck3] == ["walled-walkway"]


def test_an_unknown_category_does_not_blank_the_page():
    """Belt as well as braces: the lookup falls back instead of throwing."""
    import campus_rover

    page = (pathlib.Path(campus_rover.__file__).parent
            / "viewer" / "explorer.html").read_text()
    assert "CAT[c.cat][" not in page, "every category lookup goes through catOf"
    assert "CAT_FALLBACK" in page


def test_a_surveyed_crossing_credits_the_survey_not_openstreetmap():
    """The explorer tells you why the rover may use a crossing. For a crossing the state
    DOT surveyed, that reason is the survey and its measured width -- not OSM, which may
    have drawn nothing there."""
    from campus_rover.crowd import CrowdModel
    from campus_rover.explorer import _Frame, _network_checks
    from campus_rover.graph import CampusGraph
    from campus_rover.planner import RoutePlanner
    from campus_rover.schedule import ClassSchedule
    from campus_rover.site import PlannerParams

    def graph_with(**extra):
        g = CampusGraph.from_dict({
            "nodes": {"a": {"xy": [0.0, 0.0]}, "b": {"xy": [0.0, 12.0]}},
            "edges": [{"u": "a", "v": "b", "kind": "crosswalk", "tier": "marked",
                       "road": "Dole St", "curb_cut": True, **extra}]})
        return RoutePlanner(g, CrowdModel(g, ClassSchedule([]), [], {}), PlannerParams())

    frame = _Frame((0.0, 0.0, 0.0), lambda x, y: 0.0)
    plain = _network_checks(graph_with(), frame, {"a": 0, "b": 0})
    assert "OpenStreetMap draws a crosswalk here" in plain[0]["why"]

    surveyed = _network_checks(graph_with(surveyed=True, paint_width_m=3.6), frame,
                               {"a": 0, "b": 0})
    why = surveyed[0]["why"]
    assert "state DOT surveyed the painted crossing here" in why
    assert "3.6 m wide" in why
    assert "OpenStreetMap" not in why

    no_width = _network_checks(graph_with(surveyed=True), frame, {"a": 0, "b": 0})
    assert "state DOT surveyed" in no_width[0]["why"]
    assert "m wide" not in no_width[0]["why"], "no width claimed when none was measured"


def test_every_module_the_page_imports_is_actually_vendored():
    """The page is one ES module graph. A file that is imported and not there does not
    degrade: the browser refuses the whole module, `__ready` is never set, and the viewer
    is a blank screen with one line in a console nobody is reading. Walk the graph from
    `explorer.html` and check every hop lands on a file.

    `three` itself is the import map's job, not a file on this path."""
    import re

    import campus_rover

    viewer = pathlib.Path(campus_rover.__file__).parent / "viewer"
    page = (viewer / "explorer.html").read_text()
    # Only real static imports: `.convertFrom('srgb-linear')` and a URL in a doc comment
    # both match a bare from-quote pattern, and neither is a module.
    imports = re.compile(r"""^\s*import\s(?:[^;]*?\sfrom\s)?['"](\.[^'"]+)['"]""",
                         re.MULTILINE)
    seen, queue, missing = set(), [], []
    for spec in imports.findall(page):
        if spec != "three":
            queue.append((viewer, spec))
    assert queue, "the page imports nothing: the regex stopped matching"
    while queue:
        base, spec = queue.pop()
        if spec == "three":
            continue
        target = (base / spec).resolve()
        if (target, ) in seen:
            continue
        seen.add((target, ))
        if not target.exists():
            missing.append(str(target.relative_to(viewer.parent)))
            continue
        for nxt in imports.findall(target.read_text()):
            queue.append((target.parent, nxt))
    assert not missing, f"imported but not vendored: {sorted(missing)}"
    assert len(seen) >= 12, f"only walked {len(seen)} modules; the graph looks truncated"


def test_every_vendored_file_says_where_it_came_from():
    """CLAUDE.md: anything built into this repo carries its source and its licence. A file
    that appears in `vendor/` without a line in SOURCES.md is a file nobody can audit."""
    import campus_rover

    vendor = pathlib.Path(campus_rover.__file__).parent / "viewer" / "vendor"
    assert "MIT" in (vendor / "THREE_LICENSE").read_text()
    listed = (vendor / "SOURCES.md").read_text()
    assert "MIT" in listed and "three.js" in listed
    for f in sorted(vendor.rglob("*.js")):
        rel = f.relative_to(vendor).as_posix()
        assert rel in listed, f"vendor/{rel} is not in vendor/SOURCES.md"


def test_a_label_pass_is_never_ambient_occluded():
    """Ambient occlusion darkens a corner. On a class-id image that changes the id, so every
    darkened pixel is relabelled to whatever class happens to sit at the darker value."""
    import campus_rover

    page = (pathlib.Path(campus_rover.__file__).parent
            / "viewer" / "explorer.html").read_text()
    assert "aoThisPass = kind === 'real'" in page
    assert "if (aoOn && aoThisPass && composer) composer.render();" in page
    # and nothing draws behind draw()'s back
    import re
    direct = [m for m in re.findall(r"\n\s*(renderer\.render\([^)]*\))", page)]
    assert len(direct) == 1, f"draws that bypass draw(): {direct}"


def test_a_neighbours_building_is_not_a_question_for_the_owner():
    """A city or OSM footprint UH's map does not name is either one of UH's buildings nobody
    has photographed or a neighbour's. UH's own land-cover survey is the only thing that can
    tell them apart, and the explorer should not ask about the ones that are not UH's."""
    from campus_rover.explorer import UH_SLAB_SHARE, _buildings

    row = {"id": "cch_5", "name": "", "number": None, "tier": "B",
           "style_source": "unverified", "campus": False, "height_m": 8.7,
           "footprint_m2": 264.0, "centroid": [115.0, 115.0], "base_z": 0.0,
           "ring": [[100, 100], [130, 100], [130, 130], [100, 130], [100, 100]]}
    frame = _frame_at_origin()

    _, theirs = _buildings({"buildings": [dict(row, uh_slab_share=0.0)]}, frame, None)
    assert [c["cat"] for c in theirs] == ["off-campus"]
    assert theirs[0]["sev"] == 1 and "needs no photograph" in theirs[0]["why"]

    _, ours = _buildings({"buildings": [dict(row, uh_slab_share=0.53)]}, frame, None)
    assert [c["cat"] for c in ours] == ["unverified"]
    assert "53% of this footprint" in ours[0]["why"]
    assert 0.0 < UH_SLAB_SHARE < 0.53

    # a building UH's map does name, with no slab share recorded, is still a question
    _, named = _buildings({"buildings": [dict(row, campus=True)]}, frame, None)
    assert [c["cat"] for c in named] == ["unverified"]


def test_the_map_takes_the_network_s_word_for_what_runs_under_a_building():
    """`build-walknet` already walked every edge against the footprints and the lidar and
    wrote the answer onto it. The map must read that rather than ask again from the world
    report: the two draw their footprints from different places, and a map that disagrees
    with the planner about which stretch goes through a building is worse than no map."""
    from campus_rover.explorer import _runs_under_solid

    def boom(*a, **k):                       # the geometric fallback must not be reached
        raise AssertionError("asked again instead of reading the network's answer")

    # `solid is None` is how `collect` says "the network answered".
    assert _runs_under_solid({"passage": "enclosed"}, None, boom, (0, 0), (1, 0)) is True
    assert _runs_under_solid({"passage": "unknown"}, None, boom, (0, 0), (1, 0)) is True
    # A photograph of a breezeway: the rover drives through, the camera sees a real place.
    assert _runs_under_solid({"passage": "open"}, None, boom, (0, 0), (1, 0)) is False
    # Open air. Most edges are this.
    assert _runs_under_solid({}, None, boom, (0, 0), (1, 0)) is False


def test_an_older_network_with_no_answer_is_measured_here_instead():
    """A network built before `passage` existed carries no field at all. Falling back to
    "open air" would quietly let the dataset put a camera inside a building, so the
    footprints and the lidar are asked here instead."""
    import numpy as np

    from campus_rover.explorer import _runs_under_solid, _solid_footprints
    from campus_rover.lidar import Rasters

    ring = [[0, 0], [40, 0], [40, 20], [0, 20], [0, 0]]
    solid = _solid_footprints([{"id": "cch_1", "name": "WALLED", "ring": ring, "style": {}}])
    n, res = 200, 0.5
    nan = np.full((n, n), np.nan)
    rasters = Rasters(0.0, 0.0, res, np.zeros((n, n)), np.full((n, n), 9.0), nan.copy(),
                      np.full((n, n), np.inf), np.ones((n, n), dtype=np.uint16))

    # No `passage` key anywhere, so `collect` hands over an index and the geometry decides.
    assert _runs_under_solid({}, solid, rasters, (5.0, 10.0), (35.0, 10.0)) is True
    assert _runs_under_solid({}, solid, rasters, (5.0, 60.0), (35.0, 60.0)) is False


def test_the_page_reads_grade_from_the_planner_s_own_ground(demo, tmp_path):
    """The label pass used to work grade out from the surface mesh's own normal, which
    carries every bump of its triangle and knows nothing of the 1.5 m of unreliable lidar
    beside a wall or the 1.0 m the planner smooths over. Over a 1,081-frame set at UH that
    read 6.2 % of the ground steeper or flatter than the planner does, nearly all of it
    walkway. The build now bakes the planner's own grade field, through the very function
    that grades its raster, into an image the page samples by world position."""
    import numpy as np
    from PIL import Image

    from campus_rover.explorer import GRADE_MAX, bake_grade, build_explorer
    from campus_rover.traversal import ground_grade

    site, world = demo
    out = tmp_path / "grade.png"
    head = bake_grade(world, out, res=0.5)
    bbox = world.report["bbox"]
    assert (head["x0"], head["y0"]) == (round(bbox[0], 2), round(bbox[1], 2))

    # the same numbers the raster is graded with, to within a byte of the scale
    from shapely.geometry import Polygon
    polys = [Polygon(b["ring"]) for b in world.report["buildings"]
             if b.get("ring") and len(b["ring"]) >= 4]
    want = ground_grade(world.rasters, bbox, polys, 0.5)
    got = np.flipud(np.asarray(Image.open(out)).astype(np.float64)) / 255.0 * GRADE_MAX
    assert got.shape == want.shape == (head["h"], head["w"])
    clipped = np.clip(want, 0, GRADE_MAX)
    assert np.abs(got - clipped).max() <= GRADE_MAX / 255.0 / 2 + 1e-9

    # and it reaches the bundle, with the header the page needs to place it
    files = build_explorer(site, world, tmp_path / "b", max_file_mb=64, wall_texture=False)
    assert files["grade.png"].exists()
    data = json.loads(files["data.json"].read_text())
    assert data["grade"]["file"] == "grade.png"
    assert set(data["grade"]) == {"file", "x0", "y0", "res", "max", "w", "h", "from"}


def test_a_host_that_cannot_serve_binaries_gets_the_grade_inline(demo, tmp_path):
    """`--hosted` exists for hosts that will not serve binary files; the grade image is the
    only standalone binary in the bundle, so it travels in the data instead."""
    from campus_rover.explorer import build_explorer

    site, world = demo
    files = build_explorer(site, world, tmp_path / "h", hosted=True,
                           max_file_mb=64, wall_texture=False)
    assert "grade.png" not in files
    data = json.loads(files["data.json"].read_text())
    assert data["grade"]["file"].startswith("data:image/png;base64,")


def test_the_hosted_chunks_join_back_into_the_same_file(tmp_path):
    """The page tells a gzipped file by its first two bytes, so both ends have to agree."""
    import base64
    import gzip

    import campus_rover
    from campus_rover.explorer import pack_text

    raw = b"some" + bytes(range(256)) * 400
    (tmp_path / "w.glb").write_bytes(raw)
    parts = pack_text(tmp_path / "w.glb", chunk_bytes=100)
    assert len(parts) > 1 and not (tmp_path / "w.glb").exists()
    joined = b"".join(base64.b64decode(p.read_text()) for p in parts)
    assert joined[:2] == b"\x1f\x8b" and gzip.decompress(joined) == raw
    page = (pathlib.Path(campus_rover.__file__).parent / "viewer" / "explorer.html").read_text()
    assert "0x1f" in page and "DecompressionStream('gzip')" in page


def test_a_packed_file_opens_in_the_page_as_it_was(tmp_path):
    """The page's own decoder puts the vertices back within a millimetre, and is smaller."""
    import gzip
    import re
    import shutil
    import struct
    import subprocess

    import numpy as np

    import campus_rover
    from campus_rover.explorer import PACK_MAGIC, pack_glb
    from campus_rover.meshkit import Scene
    from campus_rover.world import export_glb

    scene = Scene(origin=(1000.0, 2000.0, 5.0))
    rng = np.random.default_rng(0)
    grass = scene.color_material("lawn", "#446633", texture="grass")
    side = np.arange(40) * 0.7
    X, Y = np.meshgrid(side, side)
    v = np.c_[X.ravel() + 1000, Y.ravel() + 2000, 5 + rng.uniform(0, 0.2, X.size)]
    f = [(i, i + 1, i + 41) for i in range(39 * 40) if i % 40 != 39]
    scene.mesh("ground", "grass", grass).add(v, f, shade=rng.uniform(0.5, 1.5, (len(v), 3)))
    export_glb(scene, tmp_path / "w.glb", lite=True)
    raw = (tmp_path / "w.glb").read_bytes()
    packed = pack_glb(raw)
    assert packed[:4] == PACK_MAGIC and len(gzip.compress(packed)) < len(gzip.compress(raw))
    node = shutil.which("node")
    if node is None:
        pytest.skip("no node to run the page's decoder")
    page = (pathlib.Path(campus_rover.__file__).parent / "viewer" / "explorer.html").read_text()
    code = re.search(r"^function unpackGlb.*?^}", page, re.S | re.M).group(0)
    (tmp_path / "w.pack").write_bytes(packed)
    (tmp_path / "t.js").write_text(
        code + "\nconst fs = require('fs'), d = process.argv[2];"
        "fs.writeFileSync(d + '/out.glb', Buffer.from(unpackGlb(new Uint8Array("
        "fs.readFileSync(d + '/w.pack')))));")
    subprocess.run([node, str(tmp_path / "t.js"), str(tmp_path)], check=True)

    def read(data):
        n = struct.unpack("<I", data[12:16])[0]
        doc, body = json.loads(data[20:20 + n]), data[28 + n:]
        out = {}
        for i, a in enumerate(doc["accessors"]):
            view = doc["bufferViews"][a["bufferView"]]
            kind = {5126: np.float32, 5125: np.uint32, 5123: np.uint16}[a["componentType"]]
            k = {"SCALAR": 1, "VEC2": 2, "VEC3": 3}[a["type"]]
            out[i] = np.frombuffer(body, kind, a["count"] * k, view.get("byteOffset", 0))
        return doc, out

    (before, a), (after, b) = read(raw), read((tmp_path / "out.glb").read_bytes())
    assert before["materials"] == after["materials"]
    prim = before["meshes"][0]["primitives"][0]
    for kind, slack in (("POSITION", 1.01e-3), ("NORMAL", 2e-3), ("TEXCOORD_0", 1e-3),
                        ("COLOR_0", 3e-3)):
        i = prim["attributes"][kind]
        assert np.abs(a[i] - b[i]).max() <= slack, kind
    assert (a[prim["indices"]] == b[prim["indices"]]).all()


def test_the_grade_comes_straight_off_the_planner_s_raster_when_it_lines_up(demo, tmp_path):
    """Grading the field again here is not quite grading it there: the planner masks every
    footprint the campus model holds, this only knows the ones the world drew, and near a
    wall that is a real difference -- at UH the rebuilt field was off the planner's own plane
    by 0.012 on average and 0.237 at the 99th percentile, along the walls. So when the saved
    raster lines up with the world, its `slope` plane is the one that gets baked."""
    import numpy as np
    from PIL import Image

    from campus_rover.explorer import GRADE_MAX, bake_grade

    _, world = demo
    bbox = world.report["bbox"]
    rows = int(round((bbox[3] - bbox[1]) / 0.5)), int(round((bbox[2] - bbox[0]) / 0.5))
    # a plane the mesh cannot possibly agree with, so there is no mistaking which was used
    slope = np.full((rows[0], rows[1]), 0.6)
    grid = {"slope": slope, "x0": bbox[0], "y0": bbox[1], "res": 0.5}
    head = bake_grade(world, tmp_path / "g.png", res=0.5, grid=grid)
    assert head["from"] == "the planner's own raster"
    got = np.asarray(Image.open(tmp_path / "g.png")).astype(float) / 255.0 * GRADE_MAX
    assert abs(got.mean() - 0.6) <= GRADE_MAX / 255.0


def test_a_raster_that_does_not_line_up_is_refused_and_says_so(demo, tmp_path):
    """A stale raster of another corner or another cell size would put the grade field
    metres away from the ground it grades. It is not used, and the header says why, so a
    build that silently fell back can be told from one that matched."""
    import numpy as np

    from campus_rover.explorer import bake_grade

    _, world = demo
    bbox = world.report["bbox"]
    grid = {"slope": np.zeros((4, 4)), "x0": bbox[0] + 25.0, "y0": bbox[1], "res": 0.5}
    head = bake_grade(world, tmp_path / "g.png", res=0.5, grid=grid)
    assert head["from"].startswith("rebuilt:") and "not" in head["from"]
    assert (head["w"], head["h"]) != (4, 4)


def test_the_page_takes_the_planner_s_cell_size_whatever_it_was_called_with(demo, tmp_path):
    """The page has to sample the cells the planner read. A finer raster is the whole
    point of `build-traversal --res`, so the bake follows it rather than refusing it."""
    import numpy as np

    from campus_rover.explorer import bake_grade

    _, world = demo
    bbox = world.report["bbox"]
    grid = {"slope": np.full((6, 8), 0.05), "x0": bbox[0], "y0": bbox[1], "res": 0.25}
    head = bake_grade(world, tmp_path / "g.png", res=0.5, grid=grid)
    assert head["from"] == "the planner's own raster"
    assert head["res"] == 0.25 and (head["w"], head["h"]) == (8, 6)


def test_the_realistic_view_smooths_its_edges():
    """The composer draws into its own targets, which ignore the canvas's antialiasing."""
    import campus_rover

    page = (pathlib.Path(campus_rover.__file__).parent / "viewer" / "explorer.html").read_text()
    build = page[page.index("function buildComposer"):page.index("function sizeComposer")]
    assert ".samples = 4" in build
    assert "renderTarget1" in build and "renderTarget2" in build


def test_the_page_carries_its_moving_parts(tmp_path):
    """`living/` is copied beside the page, and the page asks for no module that is not listed."""
    import pathlib
    import re

    import campus_rover

    viewer = pathlib.Path(campus_rover.__file__).parent / "viewer"
    page = (viewer / "explorer.html").read_text()
    names = re.findall(r"'(\w+)'", re.search(r"const LIVING = \[(.*?)\]", page).group(1))
    assert names == ["wind", "crowd", "traffic", "animals", "sound"]
    for f in (viewer / "living").glob("*.js"):
        assert f.stem in names or f.stem.startswith("_"), f"{f.name} is never loaded"
        if f.stem in names:
            assert "export async function start(" in f.read_text()


def test_the_curve_from_light_to_picture_does_what_the_photographs_do():
    """Fitted to the owner's photographs of the walks (docs/WORLD.md): a lawn's shade has 0.23 to
    0.34 of the light of its sun there, a walk's 0.21 to 0.43. White walls are white.
    The page's own GLSL is read here, so the curve and its reasons cannot part."""
    import re

    import campus_rover

    page = (pathlib.Path(campus_rover.__file__).parent / "viewer" / "explorer.html").read_text()
    body = re.search(r"vec3 photoCurve\(vec3 x\) \{(.*?)\}", page).group(1)
    gain = float(re.search(r"o = ([\d.]+) \*", body).group(1))
    slope = float(re.search(r"pow\(x, vec3\(([\d.]+)\)\)", body).group(1))
    toe = float(re.search(r"\(x \+ ([\d.]+)\)", body).group(1))
    white = float(re.search(r"o / ([\d.]+)\)", body).group(1))

    def curve(x):
        o = gain * x ** slope * x / (x + toe)
        return o * (1 + o / white) / (1 + o)

    # what the light of the scene puts on a lawn and on a walk, in the shade and in the sun
    assert 0.23 < curve(0.0384) / curve(0.19) < 0.34
    assert 0.20 < curve(0.0592) / curve(0.398) < 0.43
    assert curve(0.004) < 0.004 and curve(3.0) > 0.9         # black stays black, white is white
    lit = [curve(0.01 * 1.3 ** k) for k in range(24)]
    assert lit == sorted(lit)


def test_nothing_pale_lies_behind_the_picture():
    """A leaf's smoothed edge is part see-through; the page's sky blue shone through every one."""
    import re

    import campus_rover

    page = (pathlib.Path(campus_rover.__file__).parent / "viewer" / "explorer.html").read_text()
    assert "background:#000" in re.search(r"canvas#view \{(.*?)\}", page).group(1)


def test_a_low_sun_loses_blue_before_green_and_a_high_one_keeps_its_colour(tmp_path):
    """The two lines that redden the sun, lifted out of the page and run at three heights."""
    import shutil
    import subprocess

    import campus_rover

    node = shutil.which("node")
    if node is None:
        pytest.skip("no node to run the page's sun")
    page = (pathlib.Path(campus_rover.__file__).parent / "viewer" / "explorer.html").read_text()
    start = page.index("  const past = Math.max(0, 1 / (Math.sin(e)")
    lines = page[start:page.index("\n", page.index("sun.color.b *=", start))]
    (tmp_path / "sun.js").write_text(
        "console.log(JSON.stringify([0.04, 0.17, 1.2].map((e) => {"
        " const sun = { color: { r: 1, g: 1, b: 1 } };\n" + lines
        + "\nreturn [sun.color.g, sun.color.b]; })))")
    out = subprocess.run([node, str(tmp_path / "sun.js")], check=True, capture_output=True)
    dusk, low, noon = json.loads(out.stdout)
    assert noon == [1, 1]                                   # over 30 degrees nothing changes
    assert low[0] > low[1] and dusk[0] > dusk[1]            # blue goes first
    assert dusk[0] < low[0] < 1 and 0.1 < dusk[1] < low[1]  # more so lower down, never to nothing


def test_the_haze_goes_down_with_the_sun(tmp_path):
    """The line that colours the haze, run on its own: blue by day, warm and dark at dusk."""
    import shutil
    import subprocess

    import campus_rover

    node = shutil.which("node")
    if node is None:
        pytest.skip("no node to run the page's haze")
    page = (pathlib.Path(campus_rover.__file__).parent / "viewer" / "explorer.html").read_text()
    day = page[page.index("  const day = Math.min(1, Math.sin(e)"):]
    fog = page[page.index("  for (const fog of [edgeFog, haze])"):]
    lines = day[:day.index("\n")] + "\n" + fog[:fog.index("\n")]
    (tmp_path / "haze.js").write_text("""
class C { constructor(...v) { this.v = v; }
  copy(o) { this.v = [...o.v]; return this; }
  lerp(o, k) { this.v = this.v.map((x, i) => x + (o.v[i] - x) * k); return this; }
  multiplyScalar(k) { this.v = this.v.map((x) => x * k); return this; } }
console.log(JSON.stringify([0.06, 1.2].map((e) => {
  const skyColor = new C(0.5, 0.65, 0.8), sun = { color: new C(1, 0.7, 0.3) };
  const edgeFog = { color: new C(0, 0, 0) }, haze = { color: new C(0, 0, 0) };
""" + lines + """
  return [haze.color.v, edgeFog.color.v]; })))""")
    out = subprocess.run([node, str(tmp_path / "haze.js")], check=True, capture_output=True)
    (dusk, edge), (noon, _) = json.loads(out.stdout)
    assert noon == pytest.approx([0.5, 0.65, 0.8])          # a high sun leaves the sky's own colour
    assert dusk[0] > dusk[2] and sum(dusk) < 0.6 * sum(noon) and dusk == edge
