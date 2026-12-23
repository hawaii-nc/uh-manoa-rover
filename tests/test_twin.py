"""The twin's geometry stages, on synthetic plans rather than UH's own.

Nothing here touches the network, the lidar cache or Blender: the stages under test are
the ones that turn a placed floor plate into surfaces, which is where the mistakes that
reach the camera are made. Stage 5b (Blender) is exercised by building the spec it is
handed and checking the spec, because `bpy` is an optional install.
"""

from __future__ import annotations

import math

import numpy as np
import pytest
from shapely import affinity
from shapely.geometry import Point, Polygon, box

from campus_rover.twin import facade, storeys
from campus_rover.twin.config import DEFAULTS, merge


class FakeGrids:
    """A flat site with one block of roof over part of it, at a known height."""

    def __init__(self, grade=10.0, roofs=()):
        self.grade = grade
        self.roofs = list(roofs)       # (polygon, height above grade)

    def grade_values(self):
        return self.grade

    # the interface storeys.heights() uses
    def grade(self, footprint):        # noqa: F811 - replaced below
        raise NotImplementedError

    def values(self, region, which):
        if region.is_empty:
            return np.array([])
        for poly, h in self.roofs:
            if region.intersection(poly).area > region.area * 0.5:
                return np.full(60, self._grade + h, dtype=np.float32)
        return np.array([])


def make_grids(grade=10.0, roofs=()):
    g = FakeGrids.__new__(FakeGrids)
    g._grade = grade
    g.roofs = list(roofs)
    g.grade = lambda footprint: (grade, grade - 0.4, grade + 0.4)
    g.values = lambda region, which: FakeGrids.values(g, region, which)
    return g


def names():
    """What the builders take: kind -> material name, as build.py hands them over.

    `material_table` returns kind -> how it is shaded; the builders only carry the name.
    """
    return {k: k for k in facade.material_table(DEFAULTS)}


def cfg(**facade_over):
    out = merge(DEFAULTS, {"facade": facade_over}) if facade_over else DEFAULTS
    return out


# --------------------------------------------------------------------------- stage 4


def test_small_region_does_not_borrow_the_tall_roof_next_door():
    """A sliver where one floor oversails the next must not take the main roof height.

    This is the bug that built a 20 m blade of wall on Holmes: level 1 stuck out past
    level 2 by a few centimetres, the eroded region survived as 6 m2, and the lidar over
    it read the roof of the five-storey part above.
    """
    main = box(0, 0, 40, 30)
    levels = {"1": main.buffer(0.08), "2": main, "3": main, "4": main, "5": main}
    grids = make_grids(grade=10.0, roofs=[(main, 20.0)])
    out = storeys.heights("t", _tmp(), DEFAULTS, grids, main, levels)

    assert out["regions"]["1"]["area"] == pytest.approx(0.0)
    assert out["regions"]["1"]["roof"] is None
    # the floor is roofed at its own nominal top, not 20 m up
    assert out["regions"]["1"]["roof_used"] < out["floor_to_floor_m"] * 1.6


def test_a_real_lower_roof_is_still_measured():
    """The sanity check must not throw away a genuine single-storey wing."""
    tower = box(0, 0, 20, 30)
    wing = box(20, 0, 50, 30)
    both = tower.union(wing)
    levels = {"1": both, "2": tower, "3": tower}
    grids = make_grids(grade=10.0, roofs=[(wing, 4.6), (tower, 13.5)])
    out = storeys.heights("t", _tmp(), DEFAULTS, grids, both, levels)

    assert out["regions"]["1"]["area"] > 500           # the wing, not a sliver
    assert out["regions"]["1"]["roof_used"] == pytest.approx(4.6, abs=0.1)
    assert "roof_rejected" not in out["regions"]["1"]


# --------------------------------------------------------------------------- stage 5


def test_bays_fit_the_segment_they_are_laid_on():
    """n openings and n+1 piers must add up to the wall, and stay inside it."""
    pier, module = 3.0 * facade.FT, 10.0 * facade.FT
    for length in (2.0, 7.3, 12.0, 41.7):
        spans = facade.segment_bays((0, 0), (length, 0), pier, module)
        if not spans:
            continue
        assert spans[0][0] >= pier - 1e-6
        assert spans[-1][1] <= length - pier + 1e-6
        for (a0, a1), (b0, _) in zip(spans, spans[1:], strict=False):
            assert a1 < b0
            assert b0 - a1 >= pier - 1e-6
            assert a1 - a0 >= facade.MIN_OPENING_M


def test_every_opening_is_backed_so_it_is_never_a_hole():
    """Glass with nothing behind it renders as a black void from outside."""
    spec = facade.Spec()
    mats = names()
    facade.opening(spec, (0, 0), (10, 0), 2.0, 4.0, 1.0, 3.4, 0.22, mats, back=0.6)

    kinds = spec.counts()
    assert kinds[facade.GLASS] == kinds[facade.INTERIOR]
    assert kinds[facade.REVEAL] >= 4                 # jambs, head, sill
    assert kinds[facade.FRAME] >= 8                  # the ring and its returns


def test_the_backing_sits_behind_the_glass_not_in_front():
    spec = facade.Spec()
    mats = names()
    # a wall running east, so "out" is -y and depth goes +y
    facade.opening(spec, (0, 0), (10, 0), 2.0, 4.0, 1.0, 3.4, 0.22, mats, back=0.6)
    depth = {}
    for mesh in spec.meshes.values():
        if mesh.kind in (facade.GLASS, facade.INTERIOR):
            depth[mesh.kind] = float(np.asarray(mesh.verts)[:, 1].mean())
    assert depth[facade.INTERIOR] > depth[facade.GLASS] + 0.4


def test_a_gallery_is_only_found_where_the_plan_marks_one():
    plate = box(0, 0, 40, 20)
    assert facade.gallery_bands(plate, None, 2.4).is_empty
    assert facade.gallery_bands(plate, Polygon(), 2.4).is_empty
    # a corridor down the middle is not a gallery: it does not touch the facade
    middle = box(0, 9, 40, 11)
    assert facade.gallery_bands(plate, middle, 2.4).is_empty
    # a walkway along the south wall is
    walk = box(0, 0, 40, 2.0)
    band = facade.gallery_bands(plate, walk, 2.4)
    assert band.area == pytest.approx(80.0, rel=0.02)
    assert band.distance(plate.exterior) < 1e-6


def test_a_tiny_patch_touching_the_edge_is_not_a_gallery():
    plate = box(0, 0, 40, 20)
    lobby = box(0, 0, 2.0, 2.0)                      # 4 m2, under MIN_GALLERY_M2
    assert facade.gallery_bands(plate, lobby, 2.4).is_empty


def test_the_gallery_pushes_the_glazing_back_behind_the_walkway():
    plate = box(0, 0, 40, 20)
    walk = box(0, 0, 40, 2.0)
    mats = names()
    levels = {"1": plate, "2": plate}
    stor = dict(grade=0.0, ground_low=0.0, floor_z={"1": 0.0, "2": 4.0},
                regions={"1": dict(roof_used=4.0), "2": dict(roof_used=8.0)})

    plain = facade.plan_building(levels, stor, plate, {}, (), cfg(), mats)
    galler = facade.plan_building(levels, stor, plate, {"1": walk, "2": walk},
                                  (), cfg(gallery=True, gallery_depth_m=2.4), mats)

    def south_glass(spec):
        """How far in the upper floor's south glazing sits. The ground floor has no
        gallery here, so its glass would mask the difference."""
        out = []
        for m in spec.meshes.values():
            if m.kind != facade.GLASS:
                continue
            v = np.asarray(m.verts)
            v = v[v[:, 2] > 4.5]
            if len(v):
                out.append(float(v[:, 1].min()))
        return min(out)

    assert south_glass(galler) > south_glass(plain) + 1.5
    assert any(m.kind == facade.BALUSTRADE for m in galler.meshes.values())
    assert any(m.kind == facade.DECK for m in galler.meshes.values())


def test_a_floor_read_as_all_walkway_is_not_believed():
    """If the NON fill swallows the floor, build it as a normal wall instead."""
    plate = box(0, 0, 10, 6)
    mats = names()
    levels = {"1": plate, "2": plate}
    stor = dict(grade=0.0, ground_low=0.0, floor_z={"1": 0.0, "2": 4.0},
                regions={"1": dict(roof_used=4.0), "2": dict(roof_used=8.0)})
    spec = facade.plan_building(levels, stor, plate, {"1": plate, "2": plate}, (),
                                cfg(gallery=True, gallery_depth_m=2.4), mats)
    assert any(m.kind == facade.GLASS for m in spec.meshes.values())


def test_buried_prism_caps_are_not_emitted():
    spec = facade.Spec()
    mats = names()
    square = box(0, 0, 4, 4)
    spec.prism("wall", mats["wall"], square, 0.0, 3.0, cap="both")
    both = spec.counts()["wall"]
    spec2 = facade.Spec()
    spec2.prism("wall", mats["wall"], square, 0.0, 3.0, cap="none")
    assert spec2.counts()["wall"] < both


def test_material_table_covers_every_kind_the_builder_emits():
    table = facade.material_table(DEFAULTS)
    mats = names()
    plate = box(0, 0, 30, 18)
    walk = box(0, 0, 30, 2.0)
    levels = {"1": plate, "2": plate, "3": plate}
    stor = dict(grade=0.0, ground_low=0.0,
                floor_z={"1": 0.0, "2": 4.0, "3": 8.0},
                regions={L: dict(roof_used=4.0 * int(L)) for L in "123"})
    spec = facade.plan_building(levels, stor, plate, {L: walk for L in "123"}, (),
                                cfg(gallery=True, open_ground_from_non=True), mats)
    for mesh in spec.meshes.values():
        assert mesh.kind in table, f"{mesh.kind} has no material"
        assert table[mesh.kind].get("base"), f"{mesh.kind} has no colour"


def test_glass_is_smooth_enough_to_reflect():
    """At the old 0.35 a pane scattered the sky away and read as a hole."""
    assert DEFAULTS["materials"]["glass_rough"] <= 0.2


def test_window_bays_are_not_a_curtain_wall_by_default():
    f = DEFAULTS["facade"]
    opening_m = (f["module_ft"] - f["pier_ft"]) * facade.FT
    pier_m = f["pier_ft"] * facade.FT
    assert pier_m >= 0.6, "a pier thinner than this is a mullion, not a pier"
    assert opening_m / f["module_ft"] / facade.FT < 0.8


def _tmp():
    import tempfile
    from pathlib import Path
    return Path(tempfile.mkdtemp())


def test_triangulate_keeps_holes_open():
    ring = box(0, 0, 10, 10)
    hole = box(3, 3, 7, 7)
    tris = facade.triangulate(ring.difference(hole))
    area = sum(abs((b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1])) / 2
               for a, b, c in tris)
    assert area == pytest.approx(100 - 16, rel=0.02)


def test_turns_only_where_the_wall_changes_direction():
    ring = [(0, 0), (5, 0), (10, 0), (10, 8), (0, 8), (0, 0)]
    assert not facade._turns(ring, (5, 0), (10, 0))     # mid-run, straight on
    assert facade._turns(ring, (10, 0), (10, 8))        # the corner


def test_segment_bays_refuses_a_wall_too_short_for_a_window():
    pier, module = 3.0 * facade.FT, 10.0 * facade.FT
    assert facade.segment_bays((0, 0), (0.6, 0), pier, module) == []
    assert math.isclose(facade.FT, 0.3048)


# ------------------------------------------------------- stage 5 into build-world


def test_glb_coordinates_come_back_to_the_site_crs():
    """glTF is Y-up about a shared origin; the world is site metres, Z up."""
    from campus_rover.twin.into_world import site_from_glb

    origin = [622000.0, 2354900.0, 0.0]
    # a point the twin wrote for site (622738.4, 2355449.3, 20.4)
    glb = np.array([[738.4, 20.4, -549.3]])
    out = site_from_glb(glb, origin)
    assert out[0] == pytest.approx([622738.4, 2355449.3, 20.4])


def test_the_round_trip_is_exact_both_ways():
    from campus_rover.twin.into_world import site_from_glb

    origin = [622000.0, 2354900.0, 3.5]
    site = np.array([[622_741.25, 2_355_480.75, 31.5], [622_800.0, 2_355_400.0, 0.0]])
    glb = np.column_stack([site[:, 0] - origin[0],
                           site[:, 2] - origin[2],
                           -(site[:, 1] - origin[1])])
    assert site_from_glb(glb, origin) == pytest.approx(site)


def test_every_surface_the_facade_emits_has_a_world_class():
    """A kind with no entry would be silently labelled `building` in the training data."""
    from campus_rover.twin.into_world import CLASS

    kinds = set(facade.material_table(DEFAULTS))
    assert kinds <= set(CLASS), f"no class for {sorted(kinds - set(CLASS))}"
    assert set(CLASS.values()) == {"building", "window", "door", "roof"}


def test_only_models_that_passed_qa_are_offered_to_the_world(tmp_path):
    from campus_rover.twin.into_world import built

    for number, status in (("1", "PASS"), ("2", "REVIEW"), ("3", "FALLBACK"),
                           ("4", "FAIL"), ("5", "PASS")):
        d = tmp_path / number
        d.mkdir()
        (d / "status.json").write_text(f'{{"status": "{status}"}}')
        if number != "5":                       # 5 passed QA but has no model on disk
            (d / f"{number}.glb").write_bytes(b"glTF")
    found = built(tmp_path)
    assert sorted(found) == ["1", "2"]


def test_unreadable_status_does_not_stop_the_world_build(tmp_path):
    from campus_rover.twin.into_world import built

    good = tmp_path / "1163"
    good.mkdir()
    (good / "status.json").write_text('{"status": "PASS"}')
    (good / "1163.glb").write_bytes(b"glTF")
    bad = tmp_path / "9999"
    bad.mkdir()
    (bad / "status.json").write_text("{ not json")
    assert sorted(built(tmp_path)) == ["1163"]


def test_glb_reader_counts_indices_not_floats(tmp_path):
    """A glTF accessor's `count` is its own elements: a SCALAR one counts indices.

    Reading it as triples of triples made three times the triangles and ran off the end
    of the buffer view into the next one.
    """
    import json as _json
    import struct

    from campus_rover.twin.into_world import read_glb

    verts = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]], dtype=np.float32)
    idx = np.array([0, 1, 2, 0, 2, 3], dtype=np.uint16)
    blob = verts.tobytes() + idx.tobytes()
    blob += b"\x00" * (-len(blob) % 4)
    doc = {
        "asset": {"version": "2.0"},
        "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0, "name": "wall_wall"}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1,
                                    "material": 0}]}],
        "materials": [{"name": "wall"}],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": 4, "type": "VEC3"},
            {"bufferView": 1, "componentType": 5123, "count": 6, "type": "SCALAR"}],
        "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": verts.nbytes},
                        {"buffer": 0, "byteOffset": verts.nbytes,
                         "byteLength": idx.nbytes}],
        "buffers": [{"byteLength": len(blob)}],
    }
    js = _json.dumps(doc).encode()
    js += b" " * (-len(js) % 4)
    glb = (b"glTF" + struct.pack("<II", 2, 12 + 8 + len(js) + 8 + len(blob))
           + struct.pack("<I", len(js)) + b"JSON" + js
           + struct.pack("<I", len(blob)) + b"BIN\x00" + blob)
    path = tmp_path / "t.glb"
    path.write_bytes(glb)

    got = read_glb(path)
    assert len(got) == 1
    name, v, f = got[0]
    assert name == "wall"
    assert v.shape == (4, 3)
    assert f.shape == (2, 3)                       # two triangles, not six
    assert f.tolist() == [[0, 1, 2], [0, 2, 3]]


def _tiny_glb(path, material: str) -> None:
    """One triangle in `material`, laid out the way Blender writes a building."""
    import json as _json
    import struct

    verts = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0]], dtype=np.float32).tobytes()
    doc = {"asset": {"version": "2.0"}, "nodes": [{"mesh": 0}],
           "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "material": 0}]}],
           "materials": [{"name": material}],
           "accessors": [{"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3"}],
           "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": len(verts)}],
           "buffers": [{"byteLength": len(verts)}]}
    js = _json.dumps(doc).encode()
    js += b" " * (-len(js) % 4)
    path.write_bytes(b"glTF" + struct.pack("<II", 2, 28 + len(js) + len(verts))
                     + struct.pack("<I", len(js)) + b"JSON" + js
                     + struct.pack("<I", len(verts)) + b"BIN\x00" + verts)


def test_each_twin_building_keeps_its_own_colour(tmp_path):
    """A scene keeps one material per name. Named by surface kind alone, the first
    building in gave its walls to every other one: 131 measured colours became one."""
    import json as _json

    from campus_rover.meshkit import Scene, hex_to_linear
    from campus_rover.twin.into_world import add_to_scene

    scene = Scene()
    walls = {"1": "#e2dccf", "2": "#8a5a44"}
    for number, colour in walls.items():
        (tmp_path / number).mkdir()
        _tiny_glb(tmp_path / number / f"{number}.glb", "wall")
        (tmp_path / number / "spec.json").write_text(_json.dumps(
            {"meta": {"origin": [0, 0, 0]}, "notes": {"guesses": ["door pulls"]},
             "materials": {"wall": {"base": colour, "texture": "plaster", "tint": True}}}))
        info = add_to_scene(scene, f"buildings/{number}", tmp_path, number)
        assert info["guesses"] == ["door pulls"], "a guess has to be named in the world"
    used = {group: scene.materials[mat] for group, _, mat in scene.parts}
    for number, colour in walls.items():
        mat = used[f"buildings/{number}"]
        assert mat["color"] == pytest.approx(hex_to_linear(colour))
        assert mat["tint"], "a measured wall takes the photograph's variation, not its colour"


def test_glb_reader_refuses_a_file_that_is_not_one(tmp_path):
    from campus_rover.twin.into_world import read_glb

    path = tmp_path / "no.glb"
    path.write_bytes(b"not a gltf file at all")
    with pytest.raises(ValueError, match="not a GLB"):
        read_glb(path)


# ------------------------------------------------------------------- the QA gates


def _gate(containment, coverage, fit, lidar, lidar_h):
    """The accept rule in pipeline.run_one, as a function of the evidence alone."""
    from campus_rover.twin import pipeline as pl

    strong = fit >= pl.STRONG_FIT_IOU
    held = containment >= pl.MIN_CONTAINMENT or (
        containment >= pl.SOFT_CONTAINMENT and strong)
    fills = coverage >= pl.MIN_COVERAGE
    low = lidar_h < pl.LOW_BUILDING_M
    agrees = lidar >= pl.MIN_LIDAR_IOU or strong or low
    return held and fills and agrees


def test_a_plainly_good_fit_passes():
    assert _gate(0.98, 0.95, 0.97, 0.83, 20.4)          # Holmes Hall


def test_a_plainly_bad_fit_is_refused():
    assert not _gate(0.45, 0.29, 0.20, 0.19, 8.0)       # Krauss Hall PRI
    assert not _gate(0.69, 0.37, 0.31, 0.27, 7.0)       # Music Complex Phase I


def test_a_hairline_containment_miss_is_rescued_only_by_a_strong_fit():
    assert _gate(0.79, 0.72, 0.77, 0.77, 9.0)           # Krauss Annex 7
    # the same containment with a weak fit stays refused
    assert not _gate(0.79, 0.72, 0.60, 0.77, 9.0)
    # and a containment well under the soft bar is never rescued
    assert not _gate(0.64, 0.67, 0.90, 0.90, 9.0)


def test_lidar_cannot_veto_a_building_it_cannot_resolve():
    """The mask is nDSM > 2.5 m, so a low building scores badly however well it sits."""
    assert _gate(0.98, 1.00, 0.73, 0.48, 4.2)           # one storey, under canopy
    # the same numbers on something tall enough to judge are refused
    assert not _gate(0.98, 1.00, 0.73, 0.48, 18.0)


def test_coverage_is_never_waived():
    """Containment alone passes a plan that fitted a corner of the footprint."""
    assert not _gate(1.00, 0.20, 0.95, 0.95, 20.0)


# ---------------------------------------------------------------- roofs from lidar


class _Grid:
    """A small north-up grid with one bright roof patch and a dark one beside it."""

    x0, y1, res = 0.0, 40.0, 0.5

    def __init__(self):
        rows, cols = 80, 80
        self.ndsm = np.zeros((rows, cols), np.float32)
        self.ndsm[20:60, 20:60] = 9.0
        self.roof_i = np.full((rows, cols), np.nan, np.float32)
        self.roof_i[20:60, 20:40] = 40000.0            # a bright roof half
        self.roof_i[20:60, 40:60] = 9000.0             # and a dark one
        self.dtm = np.zeros((rows, cols), np.float32)

    @property
    def shape(self):
        return self.ndsm.shape

    def window(self, x0, y0, x1, y1):
        from campus_rover.twin.data import Grids
        return Grids.window(self, x0, y0, x1, y1)

    def roof_mask(self, geom, min_h=2.5):
        return self.ndsm > min_h


def test_a_roof_texture_comes_out_of_the_lidar_when_there_is_no_aerial():
    from campus_rover.twin.build import lidar_roof_crop

    img, bbox = lidar_roof_crop(box(10, 10, 30, 30), _Grid(), pad=2.0, upscale=1)
    assert img is not None and img.ndim == 3 and img.shape[2] == 3
    x0, y0, x1, y1 = bbox
    assert x0 <= 8.0 and x1 >= 32.0 and y0 <= 8.0 and y1 >= 32.0
    # the two roof materials must stay apart, and the whole image must sit inside a
    # real roof's albedo rather than reading as snow in sunlight
    assert img.min() > 0 and img.max() < 255
    assert int(img.max()) - int(img.min()) > 20
    assert img.max() <= 0.36 * 255, "a roof that bright blows out in direct sun"
    assert img.min() >= 0.08 * 255


def test_no_roof_texture_without_lidar_roof_returns():
    from campus_rover.twin.build import lidar_roof_crop

    grid = _Grid()
    grid.roof_i = None
    assert lidar_roof_crop(box(10, 10, 30, 30), grid) == (None, None)

    blank = _Grid()
    blank.roof_i = np.full(blank.shape, np.nan, np.float32)
    assert lidar_roof_crop(box(10, 10, 30, 30), blank) == (None, None)


def test_grids_carry_roof_intensity_when_the_rasters_have_it():
    from campus_rover.twin.data import Grids

    class Fake:
        x0, y0, res = 0.0, 0.0, 0.5
        dtm = np.zeros((4, 4), np.float32)
        dsm_bldg = np.ones((4, 4), np.float32)
        roof_intensity = np.arange(16, dtype=np.float32).reshape(4, 4)

    g = Grids.from_rasters(Fake())
    assert g.roof_i is not None
    # flipped north-up like the rest, so the raster's last row is the grid's first
    assert g.roof_i[0].tolist() == [12.0, 13.0, 14.0, 15.0]

    class NoIntensity(Fake):
        roof_intensity = None

    assert Grids.from_rasters(NoIntensity()).roof_i is None


def _winding_z(spec, kind):
    """Mean z-component of the face normals of one kind: + faces up, - faces down."""
    out = []
    for mesh in spec.meshes.values():
        if mesh.kind != kind:
            continue
        v = np.asarray(mesh.verts)
        for tri in mesh.faces:
            a, b, c = v[tri[0]], v[tri[1]], v[tri[2]]
            n = np.cross(b - a, c - a)
            if np.linalg.norm(n):
                out.append(n[2] / np.linalg.norm(n))
    return float(np.mean(out)) if out else 0.0


def test_a_soffit_faces_the_person_standing_under_it():
    """Wound upward it is a hole in the ceiling wherever back faces are culled."""
    spec = facade.Spec()
    mats = names()
    square = box(0, 0, 10, 10)
    spec.flat(facade.ROOF, mats[facade.ROOF], square, 4.0)
    spec.flat(facade.SOFFIT, mats[facade.SOFFIT], square, 4.0, up=False)
    assert _winding_z(spec, facade.ROOF) > 0.9
    assert _winding_z(spec, facade.SOFFIT) < -0.9


def test_the_gallery_ceiling_is_wound_downward():
    spec = facade.Spec()
    mats = names()
    plate = box(0, 0, 40, 20)
    facade.gallery(spec, box(0, 0, 40, 2.0), plate, 4.0, 8.0,
                   cfg(gallery=True)["facade"], mats)
    assert _winding_z(spec, facade.SOFFIT) < -0.3


# --------------------------------------------------------------- photo evidence + gate

def _sheet(**over):
    base = dict(id="x", name="X", sources=["https://map.hawaii.edu/images/MA/"
                                           "building_images/1234_01.jpg"])
    base.update(over)
    return base


def test_evidence_resolves_the_building_number_from_a_cited_url():
    from campus_rover.twin import evidence
    assert evidence.number_of(_sheet()) == "1234"
    assert evidence.number_of(_sheet(sources=[
        "https://manoa.hawaii.edu/planning/Public/PDF/1046U.pdf"])) == "1046U"
    # several photographs of the SAME building still name one building
    assert evidence.number_of(_sheet(sources=[
        "https://map.hawaii.edu/images/MA/building_images/1163_01.jpg",
        "https://map.hawaii.edu/images/MA/building_images/1163_04.jpg"])) == "1163"


def test_evidence_refuses_a_sheet_that_names_no_single_building():
    from campus_rover.twin import evidence
    assert evidence.number_of(_sheet(sources=[])) is None
    assert evidence.number_of(_sheet(sources=["UH campus map"])) is None
    assert evidence.number_of(_sheet(sources=[
        "https://manoa.hawaii.edu/planning/Public/PDF/1016.pdf",
        "https://manoa.hawaii.edu/planning/Public/PDF/1049.pdf"])) is None


def test_open_corridors_turn_the_gallery_on_and_enclosed_leave_it_off():
    from campus_rover.twin import evidence
    assert evidence.read_sheet(_sheet(corridors="open"))["gallery"] is True
    assert evidence.read_sheet(_sheet(corridors="enclosed"))["gallery"] is False
    # anything that is not one of the two answers is no evidence at all
    for bad in (None, "", "unknown", "partly", True):
        assert "corridors" not in evidence.read_sheet(_sheet(corridors=bad))


def test_a_measured_bay_becomes_an_opening_and_a_pier_in_feet():
    from campus_rover.twin import evidence
    got = evidence.read_sheet(_sheet(bay_m=3.0, window_ratio=0.5))["facade"]
    # a bay is one opening plus one pier, so they add back up to the bay
    assert got["module_ft"] + got["pier_ft"] == pytest.approx(3.0 / 0.3048, rel=1e-3)
    assert got["module_ft"] == pytest.approx(got["pier_ft"], rel=1e-3)
    assert got["bay_source"] == "photo"
    # a ratio outside 5-95% would make a pier or an opening of nothing
    wide = evidence.read_sheet(_sheet(bay_m=3.0, window_ratio=1.0))["facade"]
    assert wide["pier_ft"] > 0.0


def test_a_sheet_with_no_measured_bay_leaves_the_named_assumption_alone():
    from campus_rover.twin import evidence
    assert "facade" not in evidence.read_sheet(_sheet())
    assert "facade" not in evidence.read_sheet(_sheet(bay_m=0, window_ratio=0.5))


def test_only_six_figure_hex_colours_are_taken_as_measured():
    from campus_rover.twin import evidence
    got = evidence.read_sheet(_sheet(wall="#aabbcc", glass="teal", trim="#123456"))
    assert got["materials"]["wall"] == "#AABBCC"
    assert "glass" not in got["materials"]
    assert got["materials"]["roof_parapet"] == "#123456"


def test_corridors_known_is_what_the_pipeline_gates_on(tmp_path):
    from campus_rover.twin import config, evidence
    assert not evidence.corridors_known(config.DEFAULTS)
    for answer, expect in (("open", True), ("enclosed", True), (None, False)):
        cfg = config.merge(config.DEFAULTS, {"facade": {"corridors": answer}})
        assert evidence.corridors_known(cfg) is expect


def test_the_twin_sheet_outranks_the_photo_sheet_but_not_the_other_way(tmp_path):
    import yaml

    from campus_rover.twin import config
    styles = tmp_path / "buildings"
    styles.mkdir()
    (styles / "a.yaml").write_text(yaml.safe_dump(_sheet(
        wall="#111111", glass="#222222", bay_m=3.0, window_ratio=0.5, corridors="open")))
    twin = tmp_path / "twin"
    twin.mkdir()
    (twin / "1234.yaml").write_text(yaml.safe_dump(
        {"materials": {"wall": "#999999"}, "facade": {"module_ft": 7.5}}))

    cfg = config.load("1234", twin, buildings=styles)
    assert cfg["materials"]["wall"] == "#999999"      # the twin sheet corrects the colour
    assert cfg["materials"]["glass"] == "#222222"     # and leaves the rest of the photo's
    assert cfg["facade"]["module_ft"] == 7.5          # the twin sheet's bay wins
    assert cfg["facade"]["corridors"] == "open"       # the photo still answers the gate
    # a building with no sheet at all keeps the defaults, and fails the gate
    plain = config.load("9999", twin, buildings=styles)
    assert plain["materials"]["wall"] == config.DEFAULTS["materials"]["wall"]
    assert "corridors" not in plain.get("facade", {})


def test_no_uh_sheet_describes_glazing_on_a_wall_it_says_has_none():
    """A sheet's prose has to match its own fields.

    The corridor readings were written from UH's photographs in bulk, and the sentence
    that records one says where the glazing sits. On a wall the same sheet says carries
    no windows, that sentence would be inventing them - which is the thing the data rule
    exists to stop. Cheap to check, so check it.
    """
    from campus_rover.site import load_site
    from campus_rover.style import load_styles

    styles = load_styles(load_site("uh_manoa").root / "buildings")
    blank = [s for s in styles.values() if s.windows == "none"]
    assert blank, "expected some UH buildings with no windows on the photographed face"
    # "glazing" only ever appears in these sheets as an assertion that there is some;
    # "windowless" says the opposite and is fine, so match on the one word.
    bad = [s.id for s in blank if "glazing" in s.notes.lower()]
    assert not bad, f"these sheets say windows: none but describe glazing: {bad}"


def test_every_uh_building_with_a_plan_has_been_looked_at():
    """The gate only lets a plan through once a photograph has answered the corridors
    question, so every building UH publishes a plan for needs that answer recorded."""
    from campus_rover.site import load_site
    from campus_rover.style import load_styles
    from campus_rover.twin import evidence

    site = load_site("uh_manoa")
    styles = load_styles(site.root / "buildings")
    by_number = {}
    for s in styles.values():
        n = evidence.number_of({"sources": s.sources})
        if n:
            by_number[n] = s
    plans = {p.stem for p in (site.root / "cache" / "floorplans").glob("*.pdf")}
    if not plans:                      # the plans are cached, not committed
        pytest.skip("no floor plans cached")
    # `solid: false` marks something that is not a building at all - a court, an
    # amphitheatre. The terrain already has its shape and no plan is used, so there is
    # no corridor to read.
    missing = sorted(n for n in plans
                     if n not in by_number
                     or (by_number[n].solid and not by_number[n].corridors))
    assert not missing, f"no corridor reading for: {missing}"


# ------------------------------------------------------------------ UH's photographs

def test_photo_cache_paths_follow_uh_numbering(tmp_path):
    from campus_rover import photos
    assert photos.url("1163", "01").endswith("/building_images/1163_01.jpg")
    assert photos.path(tmp_path, "1046U", "03").name == "1046U_03.jpg"
    assert photos.folder(tmp_path) == tmp_path / "cache" / "photos"


def test_cached_lists_only_real_photos_in_uh_order(tmp_path):
    from campus_rover import photos
    d = photos.folder(tmp_path)
    d.mkdir(parents=True)
    (d / "1163_02.jpg").write_bytes(b"jpeg")
    (d / "1163_01.jpg").write_bytes(b"jpeg")
    (d / "1163_04.jpg").write_bytes(b"")          # a failed download, kept at zero bytes
    (d / "9999_01.jpg").write_bytes(b"jpeg")      # another building
    got = [p.name for p in photos.cached(tmp_path, "1163")]
    assert got == ["1163_01.jpg", "1163_02.jpg"]
    assert photos.cached(tmp_path, "1111") == []


def test_a_face_the_sheet_says_has_no_windows_gets_none_cut_into_it():
    """`windows: none` is a photograph saying there is nothing to cut.

    Without this the generator laid the default bay rhythm onto a parking deck and gave
    it glazed windows with frames and reveals.
    """
    from campus_rover.twin import config

    plate = box(0, 0, 20, 12)
    mats = names()

    def build(**over):
        cfg = config.merge(config.DEFAULTS, {"facade": over})
        spec = facade.Spec()
        facade.wall(spec, plate, 0.0, 0.0, 4.0, cfg, mats, facade.WALL)
        return {m.kind for m in spec.meshes.values() if m.faces}

    glazed = build()
    assert {facade.GLASS, facade.FRAME, facade.REVEAL} <= glazed

    solid = build(blank=True)
    assert facade.GLASS not in solid, "a blank face must carry no glass"
    assert facade.FRAME not in solid and facade.REVEAL not in solid
    assert facade.WALL in solid, "a blank enclosed face is a solid wall"

    deck = build(blank=True, gallery=True)
    assert facade.GLASS not in deck and facade.WALL not in deck, \
        "an open deck is a spandrel beam with nothing above it"
    assert facade.BAND in deck, "the spandrel is still built"


def test_two_sheets_for_one_building_pick_the_fuller_one(tmp_path):
    """UH's footprint layer splits some buildings into several polygons sharing a number,
    and each polygon has its own sheet. They describe one building, so take the fuller."""
    import yaml

    from campus_rover.twin import evidence

    d = tmp_path / "buildings"
    d.mkdir()
    (d / "a_thin.yaml").write_text(yaml.safe_dump(_sheet(
        sources=["https://manoa.hawaii.edu/planning/Public/PDF/1192.pdf"])))
    (d / "b_full.yaml").write_text(yaml.safe_dump(_sheet(
        corridors="open", wall="#abcdef",
        sources=["https://manoa.hawaii.edu/planning/Public/PDF/1192.pdf"])))
    got = evidence.load(d)
    assert got["1192"]["sheet"] == "b_full.yaml"
    assert got["1192"]["corridors"] == "open"


def test_two_sheets_that_disagree_about_the_corridors_are_refused(tmp_path):
    """Picking one at random would build a facade metres from where it belongs."""
    import yaml

    from campus_rover.twin import evidence

    d = tmp_path / "buildings"
    d.mkdir()
    for stem, answer in (("a", "open"), ("b", "enclosed")):
        (d / f"{stem}.yaml").write_text(yaml.safe_dump(_sheet(
            corridors=answer,
            sources=["https://manoa.hawaii.edu/planning/Public/PDF/1192.pdf"])))
    with pytest.raises(ValueError, match="disagree"):
        evidence.load(d)


def test_the_sites_own_sheets_do_not_contradict_each_other():
    from campus_rover.site import load_site
    from campus_rover.twin import evidence

    evidence._CACHE.clear()
    got = evidence.load(load_site("uh_manoa").root / "buildings")
    assert len(got) > 140


def test_a_measured_roof_colour_tints_the_lidar_crop_but_replaces_an_aerial_one():
    """The lidar's roof image is return strength, not colour.

    So where a photograph measured a roof colour, the crop multiplies it: the lidar
    gives the vents, seams and parapets, the sheet gives the colour. An aerial crop
    already is the colour and must not be tinted. With no measured colour, nothing
    changes - which is every UH building today.
    """
    from campus_rover.twin import config, evidence, facade

    plain = facade.material_table(config.DEFAULTS)[facade.ROOF]
    assert plain["base"] == "#9A9A96" and plain["image_grey"] is False

    cfg = config.merge(config.DEFAULTS, {"materials": {"roof": "#9B6259"}})
    lidar = facade.material_table(cfg, roof_image="roof.jpg", roof_grey=True)[facade.ROOF]
    assert lidar["base"] == "#9B6259" and lidar["image_grey"] is True
    aerial = facade.material_table(cfg, roof_image="roof.jpg", roof_grey=False)[facade.ROOF]
    assert aerial["image_grey"] is False

    # with no image at all there is nothing to tint, whatever the flag says
    none = facade.material_table(cfg, roof_image=None, roof_grey=True)[facade.ROOF]
    assert none["image_grey"] is False

    assert evidence.read_sheet(_sheet(roof="#9b6259"))["materials"]["roof"] == "#9B6259"
    assert "roof" not in evidence.read_sheet(_sheet(roof=None)).get("materials", {})


# --------------------------------------------------------------- stage 3: lidar nudge

class SnapGrids:
    """A plain nDSM raster: everything over 2.5 m counts as built."""

    def __init__(self, tall, x0=-20.0, y1=60.0, res=0.5, shape=(160, 160)):
        from campus_rover.twin.data import raster_poly
        self.x0, self.y1, self.res, self.shape = x0, y1, res, shape
        self.ndsm = np.where(
            raster_poly(tall, x0, y1, res, shape).astype(bool), 6.0, 0.0
        ).astype(np.float32)


def test_the_lidar_nudge_may_not_walk_the_plan_off_its_mapped_footprint():
    """The nDSM's built mask holds the neighbours too, so it alone is not enough.

    Here the plan already sits exactly on UH's footprint, but the tall cells are 4 m
    east of it -- the neighbour next door. Chasing them maximises lidar overlap and
    abandons the surveyed footprint, so the nudge has to refuse.
    """
    from campus_rover.twin import place

    footprint = box(10, 10, 20, 20)
    plan = box(10, 10, 20, 20)                 # a perfect fit at the identity pose
    grids = SnapGrids(box(14, 10, 24, 20))     # ... but the lidar is 4 m east
    pose = [0.0, 0.0, 0.0, 1.0]

    free, before, after = place._snap_to_lidar(plan, pose, grids, 4.0, footprint=None)
    assert free is not None, "with no footprint to protect, the nudge chases the lidar"
    assert free[1] > 2.0 and after > before

    held, before2, after2 = place._snap_to_lidar(plan, pose, grids, 4.0,
                                                 footprint=footprint)
    assert held is None, "the nudge must not give up the surveyed footprint for lidar"
    assert after2 == pytest.approx(before2)


def test_the_lidar_nudge_still_corrects_a_drift_small_against_the_building():
    """Refusing the big move must not refuse the real correction the nudge is for.

    The allowance is in IoU, so it is relative: half a metre off a 60 m block is
    within it and gets corrected, while the same half metre off a 10 m hut is not.
    That is the conservative way round -- UH's footprint is the surveyed number.
    """
    from campus_rover.twin import place

    footprint = box(0, 0, 60, 30)
    plan = box(0, 0, 60, 30)
    grids = SnapGrids(box(0.5, 0, 60.5, 30),       # half a metre out, as drift goes
                      x0=-30.0, y1=70.0, res=0.5, shape=(240, 240))
    pose = [0.0, 0.0, 0.0, 1.0]

    moved, before, after = place._snap_to_lidar(plan, pose, grids, 4.0,
                                                footprint=footprint)
    assert moved is not None and after > before
    assert 0.0 < moved[1] <= 1.0


# ------------------------------------------------------------ stage 5a: sun shading

def _shaded_spec(shading, **over):
    """One glazed storey of a square building, with the given shading."""
    cfg = merge(DEFAULTS, {"facade": dict(shading=shading, **over)})
    spec = facade.Spec()
    facade.wall(spec, box(0, 0, 20, 12), 0.0, 0.0, 4.0, cfg, names(), facade.WALL)
    return spec


def test_a_photographed_eyebrow_becomes_a_slab_over_every_window_head():
    spec = _shaded_spec("eyebrows")
    shades = [m for (k, _), m in spec.meshes.items() if k == facade.SHADE]
    assert shades and sum(len(m.faces) for m in shades) > 0

    z = [v[2] for m in shades for v in m.verts]
    head = 4.0 - DEFAULTS["facade"]["head_ft"] * 0.3048
    assert min(z) == pytest.approx(head, abs=0.02), "an eyebrow sits at the window head"
    assert max(z) > head, "and has thickness"


def test_a_photographed_fin_runs_the_full_height_of_the_opening():
    spec = _shaded_spec("fins")
    shades = [m for (k, _), m in spec.meshes.items() if k == facade.SHADE]
    z = [v[2] for m in shades for v in m.verts]
    sill = DEFAULTS["facade"]["sill_ft"] * 0.3048
    head = 4.0 - DEFAULTS["facade"]["head_ft"] * 0.3048
    assert min(z) == pytest.approx(sill, abs=0.02)
    assert max(z) == pytest.approx(head, abs=0.02)


def test_sun_shading_stands_out_from_the_wall_rather_than_cutting_into_it():
    """It has to project, or it is a stripe of paint and throws no shadow."""
    plate = box(0, 0, 20, 12)
    for shading in ("eyebrows", "fins"):
        spec = _shaded_spec(shading)
        out = 0.0
        for (k, _), m in spec.meshes.items():
            if k != facade.SHADE:
                continue
            for v in m.verts:
                out = max(out, Point(v[0], v[1]).distance(plate) if not
                          plate.contains(Point(v[0], v[1])) else 0.0)
        assert out > 0.2, f"{shading} must project past the wall face"


def test_no_shading_is_built_where_no_photograph_recorded_any():
    for shading in ("none", "lanai"):
        spec = _shaded_spec(shading)
        assert not [m for (k, _), m in spec.meshes.items()
                    if k == facade.SHADE and m.faces], \
            f"{shading!r} must not invent eyebrows or fins"


def test_a_sheet_passes_only_shading_the_twin_can_actually_build():
    """`lanai` is read off the plan's NON fill, so the sheet must not force one."""
    from campus_rover.twin import evidence

    for word, expected in (("fins", "fins"), ("eyebrows", "eyebrows"),
                           ("lanai", None), ("none", None)):
        got = evidence.read_sheet(_sheet(shading=word))
        assert (got.get("facade") or {}).get("shading") == expected


# ------------------------------------------- stage 3: squaring the plan to the footprint

def test_the_footprint_axis_is_its_longest_run_of_wall_not_its_first_edge():
    from shapely import affinity

    from campus_rover.twin import place

    assert place.footprint_axis(box(0, 0, 60, 20)) == pytest.approx(0.0, abs=0.6)
    turned = affinity.rotate(box(0, 0, 60, 20), 30.0, origin=(0, 0))
    assert place.footprint_axis(turned) == pytest.approx(30.0, abs=0.6)
    # one short jog must not outvote a long elevation
    jogged = Polygon([(0, 0), (60, 0), (60, 20), (58, 21.5), (0, 20)])
    assert place.footprint_axis(jogged) == pytest.approx(0.0, abs=0.6)


def test_a_plan_squares_to_the_footprint_even_when_the_north_arrow_disagrees():
    """UH's footprint is surveyed; the arrow is a mark read off a drawing.

    Here the plan belongs at 90 deg -- the footprint says so and the overlap says so --
    but the sheet's arrow claims 0 deg. The arrow must not hold the plan at a pose that
    puts the building across its own outline.
    """
    from campus_rover.twin import place

    footprint = box(0, 0, 60, 20)                       # long east-west
    plan = box(0, 0, 20 / place.FT, 60 / place.FT)      # drawn long north-south, in feet
    axis = place.footprint_axis(footprint)
    aligned = tuple((axis + k * 90.0) % 360.0 for k in range(4))

    blind = place.fit(plan, footprint, 2, False, prior=0.0, window=60)
    with_axis = place.fit(plan, footprint, 2, False, prior=0.0, window=60,
                          aligned=aligned)
    assert with_axis, "an axis-aligned pose must survive the north-arrow window"
    assert with_axis[0][0] > 0.95, "squared to the footprint it is very nearly exact"
    assert with_axis[0][0] > blind[0][0] + 0.2 if blind else True


def test_squaring_to_the_footprint_never_loses_a_fit_the_arrow_already_had():
    """Extra starts may only find a better optimum, never a worse one."""
    from campus_rover.twin import place

    footprint = box(0, 0, 40, 25)
    plan = box(0, 0, 40 / place.FT, 25 / place.FT)
    axis = place.footprint_axis(footprint)
    aligned = tuple((axis + k * 90.0) % 360.0 for k in range(4))
    plain = place.fit(plan, footprint, 2, False, prior=0.0, window=60)
    extra = place.fit(plan, footprint, 2, False, prior=0.0, window=60, aligned=aligned)
    assert extra[0][0] >= plain[0][0] - 1e-6


def test_the_lidar_abstains_on_a_plan_whose_floor_count_is_flat():
    """The tie-break correlates the plan's floor count with measured height. A plan that
    covers the whole footprint at one level has a constant floor count, so there is nothing
    to correlate and the lidar has nothing to say about which way round the plan goes.

    It must say so by abstaining, not by voting on something else. Comparing the plan's
    outline with the cells where the lidar found a building standing was tried: it fires on
    14 of UH's 259 buildings and separates the candidate poses on none of them -- a plan
    that covers every cell covers them the same way round or turned -- while putting an
    overlap on the same scale as a correlation, which turned Krauss Annex 7 half round and
    cost 0.066 of agreement with the measured roof.
    """
    from campus_rover.twin import place

    # the plan covers the footprint completely, and the lidar measures a building there
    footprint = box(0, 0, 20, 20)
    plate = box(-1, -1, 21, 21)
    grids = SnapGrids(plate, x0=-10.0, y1=30.0, res=0.5, shape=(80, 80))
    flat = {"1": affinity.scale(plate, 1 / place.FT, 1 / place.FT, origin=(0, 0))}
    assert place.lidar_score(flat, (0.0, 0.0, 0.0), grids, footprint) == 0.0
    assert place.lidar_score(flat, (180.0, 0.0, 0.0), grids, footprint) == 0.0


def test_the_lidar_does_vote_when_the_plan_stacks():
    """Where the plan's floors do stack, the correlation is defined and the lidar decides:
    a wing drawn over the tall part of the roof beats the same wing drawn over the low part.
    """
    from campus_rover.twin import place

    # an L, so the half-turn covers the footprint but not the building the lidar measured
    ell = Polygon([(0, 0), (20, 0), (20, 8), (8, 8), (8, 20), (0, 20)])
    footprint = box(0, 0, 20, 20)
    grids = SnapGrids(ell, x0=-10.0, y1=30.0, res=0.5, shape=(80, 80))

    def in_feet(g):                       # the levels a plan carries are drawn in feet
        return affinity.scale(g, 1 / place.FT, 1 / place.FT, origin=(0, 0))

    right = place.lidar_score({"1": in_feet(ell)}, (0.0, 0.0, 0.0), grids, footprint)
    turned = affinity.rotate(ell, 180.0, origin=footprint.centroid)
    wrong = place.lidar_score({"1": in_feet(turned)}, (0.0, 0.0, 0.0), grids, footprint)
    assert right > 0.5, "the plan sits on the building the lidar measured"
    assert right > wrong + 0.2, "and the half-turn does not; the lidar can say so"


def test_the_north_arrow_picks_which_quarter_turn_of_the_footprint_axis_to_use():
    """The footprint picks the axis; only the arrow can pick the way round.

    A rectangle and the same rectangle turned 180 degrees cover each other exactly, so
    the overlap score cannot separate them and the lidar cannot either -- a roof is the
    same roof upside down. The sheet's north arrow is the only evidence that says which
    end of the building faces the road, and with it every window, wing and door goes to
    the right side. Before this rule an aligned pose paid nothing, so a half-turn came
    out first on a hair of noise.
    """
    from campus_rover.twin import place

    aligned = (0.0, 90.0, 180.0, 270.0)
    # the half-turn even scores a shade better on overlap, as rasterised noise goes
    cands = [(0.903, [180.0, 0.0, 0.0, 1.0]), (0.900, [0.0, 0.0, 0.0, 1.0])]
    out = place.prefer_arrow(cands, prior=0.0, aligned=aligned, pen=0.003, tie=0.03)
    assert out[0][1][0] == 0.0, "the arrow says 0 deg, and the shape cannot say otherwise"
    assert out[0][2] == 0.900, "and the raw overlap comes back beside it, unpenalised"


def test_the_arrow_may_not_overturn_a_quarter_turn_the_surveyed_shape_prefers():
    """Capped at `tie`, so the arrow only ever breaks a tie.

    UH's PE complex is the real case: turned to face its own arrow it loses 0.03 of
    footprint overlap and 0.09 of lidar agreement. A drawing's arrow is read by eye off
    a scan; the footprint is surveyed. Where the shape genuinely prefers one way round,
    it keeps it.
    """
    from campus_rover.twin import place

    aligned = (0.0, 90.0, 180.0, 270.0)
    cands = [(0.70, [180.0, 0.0, 0.0, 1.0]), (0.60, [0.0, 0.0, 0.0, 1.0])]
    out = place.prefer_arrow(cands, prior=0.0, aligned=aligned, pen=0.003, tie=0.03)
    assert out[0][1][0] == 180.0, "0.10 of overlap outvotes the arrow; the cap is 0.03"
    assert out[0][0] == pytest.approx(0.70 - 0.03), "and it paid the full cap to win"


def test_the_arrow_breaks_a_tie_and_does_not_decide_who_is_in_it():
    """It must not shift a rival out of the tie window before the lidar has voted.

    The caller takes its tie window from the raw overlap, so this function's job is only to
    order what is in it. UH's Waikolu 3 is why: squared to its arrow the plan gains 0.009 of
    footprint overlap and loses 0.142 of agreement with the measured roof. Both half-turns
    are a tie on shape, so the roof -- a measurement -- gets to decide, and a penalty large
    enough to drop one of them from the window would have silenced it.
    """
    from campus_rover.twin import place

    aligned = (0.0, 90.0, 180.0, 270.0)
    cands = [(0.916, [180.0, 0.0, 0.0, 1.0]), (0.907, [0.0, 0.0, 0.0, 1.0])]
    out = place.prefer_arrow(cands, prior=180.0, aligned=aligned, pen=0.003, tie=0.03)
    raw = [c[2] for c in out]
    assert max(raw) - min(raw) < 0.03, "the shape calls these two a tie"
    assert min(raw) >= max(raw) - 0.03, "so both have to survive into the caller's window"
    assert {round(r, 3) for r in raw} == {0.916, 0.907}, "raw overlaps come back untouched"


def test_squaring_to_the_footprint_still_beats_any_angle_that_does_not():
    """The best quarter-turn pays nothing, so the fix cannot cost the axis rule.

    The arrow here sits 40 deg off the footprint's axis, which is what a hand-drawn
    arrow on a scanned sheet looks like. The unsquared pose is nearer the arrow in
    degrees and must still lose: the footprint is the surveyed number.
    """
    from campus_rover.twin import place

    aligned = (0.0, 90.0, 180.0, 270.0)
    cands = [(0.80, [0.0, 0.0, 0.0, 1.0]),      # squared, 40 deg from the arrow
             (0.80, [40.0, 0.0, 0.0, 1.0])]     # on the arrow, across its own outline
    out = place.prefer_arrow(cands, prior=40.0, aligned=aligned, pen=0.003, tie=0.03)
    assert out[0][1][0] == 0.0
    assert out[0][0] == pytest.approx(0.80), "the best quarter-turn pays no penalty"


def test_every_surface_the_twin_emits_survives_the_trip_into_the_world():
    """`into_world.add_to_scene` drops any kind the spec's material table has no entry
    for, so a kind that is built but not tabled renders in the preview and then
    vanishes from the explorer, Isaac, Unity and the dataset alike."""
    cfg = merge(DEFAULTS, {"facade": {"shading": "eyebrows", "gallery": True}})
    spec = facade.Spec()
    facade.wall(spec, box(0, 0, 20, 12), 0.0, 0.0, 4.0, cfg, names(), facade.WALL)
    emitted = {kind for (kind, _), m in spec.meshes.items() if m.faces}
    missing = sorted(emitted - set(facade.material_table(cfg)))
    assert not missing, f"built but not in the material table, so dropped: {missing}"


def test_every_surface_the_twin_can_emit_is_classed_for_the_world():
    """An unclassed kind falls through to "building", which silently mislabels a
    window or a door. The map has to name every kind the facade builder emits."""
    from campus_rover.twin.into_world import CLASS

    cfg = merge(DEFAULTS, {"facade": {"shading": "fins", "gallery": True}})
    spec = facade.Spec()
    facade.wall(spec, box(0, 0, 20, 12), 0.0, 0.0, 4.0, cfg, names(), facade.WALL,
                doors=[{"x": 10.0, "y": 0.0, "angle": 0.0}])
    emitted = {kind for (kind, _), m in spec.meshes.items() if m.faces}
    emitted |= set(facade.material_table(DEFAULTS))
    missing = sorted(emitted - set(CLASS))
    assert not missing, f"no world class for {missing}"


# --------------------------------------- stage 2: sheet parts that tile, not stack

def _levels_out(parts_by_level):
    """The shape of what `stack.run` writes, enough for the stacked-part check."""
    from shapely.ops import unary_union
    out = {}
    for level, parts in parts_by_level.items():
        whole = unary_union(list(parts.values()))
        out[str(level)] = dict(plate_wkt=whole.wkt, non_wkt=whole.wkt,
                               parts={k: v.wkt for k, v in parts.items()},
                               part_names=list(parts), area_sf=round(whole.area))
    return out


def test_sheet_parts_that_tile_are_all_kept():
    """Two wings meeting at a match line overlap barely at all."""
    from campus_rover.twin.stack import stacked_parts

    levels = _levels_out({1: {"A": box(0, 0, 50, 40), "B": box(50, 0, 100, 40)}})
    groups = {"A": {1: 0}, "B": {1: 1}}
    assert stacked_parts(["A", "B"], groups, levels, [], 0.35) == []


def test_a_sheet_part_landing_on_the_one_before_it_is_placed_by_footprint():
    """A near-zero match-line offset stacks a wing instead of failing, and no later
    stage can tell six wings in one place from one small building."""
    from campus_rover.twin.stack import stacked_parts

    levels = _levels_out({1: {"A": box(0, 0, 50, 40),
                              "B": box(2, 1, 52, 41),        # landed on top of A
                              "C": box(50, 0, 100, 40)}})     # tiles properly
    groups = {"A": {1: 0}, "B": {1: 1}, "C": {1: 2}}
    assert stacked_parts(["A", "B", "C"], groups, levels, [], 0.35) == ["B"]


def test_the_reference_part_is_never_the_one_blamed():
    from campus_rover.twin.stack import stacked_parts

    levels = _levels_out({1: {"A": box(0, 0, 50, 40), "B": box(0, 0, 50, 40)}})
    out = stacked_parts(["A", "B"], {"A": {1: 0}, "B": {1: 1}}, levels, [], 0.35)
    assert out == ["B"], "the first part placed is the frame the others join to"


def test_every_registration_entry_is_the_shape_the_pipeline_reads():
    """`pipeline` does `v.get("overlap", 1)` on each one, so a bare number crashes it."""
    from campus_rover.twin import stack

    levels = _levels_out({1: {"A": box(0, 0, 50, 40), "B": box(2, 1, 52, 41)}})
    report: dict = {}
    for part, over in stack.stacked_parts(["A", "B"], {"A": {1: 0}, "B": {1: 1}},
                                          levels, [], 0.35, with_scores=True):
        report[f"{part}:stacked"] = dict(overlap=round(1.0 - over, 3),
                                         stacked_over=round(over, 3))
    assert report, "the stacked part must be reported"
    for key, value in report.items():
        assert hasattr(value, "get"), f"{key} is {type(value).__name__}, not a mapping"
        assert 0.0 <= value.get("overlap", 1) <= 1.0


# ------------------------------ the corridors travel with the part that drew them

def _twin_dir(tmp_path, levels, georef):
    """A stage-2 and stage-3 cache, enough for `placed_non` and `placed_levels`."""
    from campus_rover.twin.data import jsave

    jsave(dict(levels=levels), tmp_path / "levels.json")
    jsave(georef, tmp_path / "georef.json")
    return tmp_path


def test_an_unjoined_part_takes_its_corridors_with_it(tmp_path):
    """Stage 3 slides a part with no match line into the footprint on its own. Its
    plate moves; before this its NON fill did not, so the open gallery was cut out of
    the wall the part used to stand on."""
    from campus_rover.twin.place import placed_non

    levels = {"1": dict(
        plate_wkt=box(0, 0, 100, 40).wkt,
        non_wkt=box(0, 0, 100, 10).union(box(200, 0, 300, 10)).wkt,
        parts={"A": box(0, 0, 100, 40).wkt, "B": box(200, 0, 300, 40).wkt},
        non_parts={"A": box(0, 0, 100, 10).wkt, "B": box(200, 0, 300, 10).wkt},
        part_names=["A", "B"], area_sf=8000)}
    georef = dict(theta_deg=0.0, tx=0.0, ty=0.0, scale_m_per_ft=1.0,
                  group_place={"B": dict(shift_ft=[-100.0, 0.0], fill=0.9)})
    out = placed_non(_twin_dir(tmp_path, levels, georef), "1")
    assert out.bounds[2] == pytest.approx(200.0), (
        "B's corridors must follow B's 100 ft slide, not stay at 300")
    assert out.area == pytest.approx(2000.0), "both parts' corridors are still there"


def test_a_level_nudged_in_the_world_takes_its_corridors_too(tmp_path):
    from campus_rover.twin.place import placed_non

    levels = {"1": dict(plate_wkt=box(0, 0, 100, 40).wkt, non_wkt=box(0, 0, 100, 10).wkt,
                        parts={"": box(0, 0, 100, 40).wkt},
                        non_parts={"": box(0, 0, 100, 10).wkt},
                        part_names=[""], area_sf=4000)}
    georef = dict(theta_deg=0.0, tx=0.0, ty=0.0, scale_m_per_ft=1.0,
                  level_shift_m={"1": [5.0, -2.0]})
    out = placed_non(_twin_dir(tmp_path, levels, georef), "1")
    assert out.bounds[0] == pytest.approx(5.0)
    assert out.bounds[1] == pytest.approx(-2.0)


def test_a_cache_written_before_the_split_still_reads(tmp_path):
    """`non_parts` is new; a levels.json without it falls back to the whole fill."""
    from campus_rover.twin.place import placed_non

    levels = {"1": dict(plate_wkt=box(0, 0, 100, 40).wkt, non_wkt=box(0, 0, 100, 10).wkt,
                        parts={"": box(0, 0, 100, 40).wkt}, part_names=[""], area_sf=4000)}
    out = placed_non(_twin_dir(tmp_path, levels, dict(
        theta_deg=0.0, tx=0.0, ty=0.0, scale_m_per_ft=1.0)), "1")
    assert out.area == pytest.approx(1000.0)


# ------------------------------------- mapped doors on a building with no usable plan

def test_a_mapped_door_is_cut_into_a_massed_building_too():
    """Half of UH's mapped automatic doors sit on buildings whose plan did not fit.
    Those walls are still the surveyed footprint and still panelised, so the door
    point and the wall plane are both measured and the door belongs in the model."""
    region = box(0, 0, 30, 18)
    spec = facade.massing_building([(region, 12.0)], region, DEFAULTS, names(), 0.0,
                                   doors=[{"x": 15.0, "y": 0.0, "angle": 0.0}])
    assert spec.notes.get("doors_placed") == 1
    assert spec.counts().get("door"), "the door is real geometry, not a note"


def test_a_massed_building_with_no_mapped_door_gets_none():
    region = box(0, 0, 30, 18)
    spec = facade.massing_building([(region, 12.0)], region, DEFAULTS, names(), 0.0)
    assert not spec.counts().get("door")
    assert not spec.notes.get("doors_placed")


def test_a_door_is_only_cut_on_the_ground_floor():
    """A door on the third storey would be an opening onto thin air."""
    region = box(0, 0, 30, 18)
    spec = facade.massing_building([(region, 12.0)], region, DEFAULTS, names(), 0.0,
                                   doors=[{"x": 15.0, "y": 0.0, "angle": 0.0}])
    assert spec.notes["doors_placed"] == 1, "once, however many storeys were built"


def test_a_door_the_facade_could_not_place_is_reported_as_not_placed():
    """A point far from any wall is dropped by `_door_bays`; the count has to say so
    rather than claim a door the model has not got."""
    region = box(0, 0, 30, 18)
    spec = facade.massing_building([(region, 12.0)], region, DEFAULTS, names(), 0.0,
                                   doors=[{"x": 15.0, "y": -40.0, "angle": 0.0}])
    assert not spec.notes.get("doors_placed")


def test_a_mapped_door_is_cut_into_one_volume_not_every_step():
    """Lidar massing is several stepped volumes. Handing the door list to each of them
    cut the same surveyed door into all of them: UH's four doors on Business
    Administration came back as ten."""
    low, high = box(0, 0, 30, 18), box(30, 0, 50, 18)
    spec = facade.massing_building([(low, 8.0), (high, 16.0)], low.union(high),
                                   DEFAULTS, names(), 0.0,
                                   doors=[{"x": 15.0, "y": 0.0, "angle": 0.0}])
    assert spec.notes["doors_placed"] == 1, "one mapped door, one opening"


def test_each_door_lands_on_the_volume_it_stands_against():
    low, high = box(0, 0, 30, 18), box(30, 0, 50, 18)
    spec = facade.massing_building([(low, 8.0), (high, 16.0)], low.union(high),
                                   DEFAULTS, names(), 0.0,
                                   doors=[{"x": 15.0, "y": 0.0, "angle": 0.0},
                                          {"x": 40.0, "y": 0.0, "angle": 0.0}])
    assert spec.notes["doors_placed"] == 2


# --------------------------- no windows reach the world without a photograph behind them

def _twin_model(tmp_path, number, **status):
    import json

    d = tmp_path / number
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{number}.glb").write_bytes(b"glTF")
    (d / "status.json").write_text(json.dumps(dict(number=number, **status)))
    return tmp_path


def test_a_glazed_facade_with_no_photograph_behind_it_is_refused(tmp_path):
    """Lidar massing is built for any footprint, with or without a style sheet. Where
    there is none the bay rhythm and window ratio are the twin's defaults -- a guess by
    the project's own rule, which may not reach the rover's corridor."""
    from campus_rover.twin.into_world import built

    _twin_model(tmp_path, "9001", status="PASS", glazed=True, evidence_backed=True)
    _twin_model(tmp_path, "9002", status="PASS", glazed=True, evidence_backed=False)
    _twin_model(tmp_path, "9003", status="PASS", glazed=False, evidence_backed=False)
    assert sorted(built(tmp_path)) == ["9001", "9003"], (
        "the photographed facade and the plain massing go in; the guessed one does not")


def test_a_model_the_twin_did_not_pass_never_reaches_the_world(tmp_path):
    from campus_rover.twin.into_world import built

    _twin_model(tmp_path, "9004", status="FALLBACK-B", glazed=True, evidence_backed=True)
    _twin_model(tmp_path, "9005", status="REVIEW", glazed=True, evidence_backed=True)
    assert sorted(built(tmp_path)) == ["9005"]


def test_a_status_written_before_the_flags_still_reads(tmp_path):
    """`glazed` and `evidence_backed` are new; an older cache has neither."""
    from campus_rover.twin.into_world import built

    _twin_model(tmp_path, "9006", status="PASS")
    assert sorted(built(tmp_path)) == ["9006"]


def test_a_plan_alone_cannot_open_a_ground_floor_but_a_photograph_and_the_survey_can(tmp_path):
    """The twin's piloti ground floor opens the plan's ground-floor NON areas that reach an
    outside wall. The plan cannot say that a corridor is outdoors, and on its own it is
    wrong: gated on `walkway_under` and built, Bachman Hall opened 824 m2, 41 % of its
    ground plate -- the corridor ring round its court -- against a photograph showing a
    portico on one face. So two more things have to hold. A photograph says the ground is
    open (`walkway_under: open`), and something says *which* wall it is open behind: the
    sheet's own `open_ground_faces`, or else UH's survey, which `pipeline` asks. With the
    faces the opening is bounded to a band one bay deep, and Bachman's comes out at 51 m2.
    """
    import yaml

    from campus_rover.twin.config import DEFAULTS, load
    from campus_rover.twin.evidence import overlay

    sheets = tmp_path / "buildings"
    sheets.mkdir()

    def sheet(name, number, **extra):
        (sheets / f"{name}.yaml").write_text(yaml.safe_dump(dict(
            {"id": name, "name": name,
             "sources": [f"https://manoa.hawaii.edu/planning/Public/PDF/{number}.pdf"]},
            **extra)))

    sheet("piers", "2001", walkway_under="open", ground_floor="arcade")
    sheet("colonnade", "2002", ground_floor="arcade")
    sheet("open_corridors", "2003", corridors="open")
    sheet("read_faces", "2004", walkway_under="open", open_ground_faces=["w"],
          open_ground_depth_m=4.5)

    # a facade reading and an open corridor above say nothing about the ground
    for number in ("2002", "2003"):
        facade = (overlay(number, sheets).get("facade") or {})
        assert "open_ground_from_non" not in facade
        assert load(number, None, buildings=sheets)["facade"]["open_ground_from_non"] \
            == DEFAULTS["facade"]["open_ground_from_non"] is False
    # the ground read open turns it on, but names no face: `pipeline` asks the survey
    got = overlay("2001", sheets)["facade"]
    assert got["open_ground_from_non"] is True
    assert "open_ground_faces" not in got
    assert "open_ground" not in got, "the key the facade never reads is gone"
    # a sheet that read the faces off its own photograph keeps them, depth and all
    got = overlay("2004", sheets)["facade"]
    assert got["open_ground_faces"] == ["w"] and got["open_ground_depth_m"] == 4.5
    # the gallery above, which the plan's NON *can* answer, still comes off the photograph
    assert load("2003", None, buildings=sheets)["facade"]["gallery"] is True
    assert load("2002", None, buildings=sheets)["facade"]["gallery"] is False


def test_the_opening_reaches_only_in_from_the_faces_a_photograph_read():
    """`face_apron` is what bounds the piloti floor, so it has to name the right walls."""
    from shapely.geometry import Polygon

    from campus_rover.twin.facade import face_apron

    plate = Polygon([(0, 0), (40, 0), (40, 40), (0, 40)])
    west = face_apron(plate, ["w"], 4.0)
    assert west is not None
    assert west.area == pytest.approx(40 * 4.0, abs=1.0)
    assert west.bounds[2] == pytest.approx(4.0, abs=0.1)      # only the west strip
    both = face_apron(plate, ["w", "e"], 4.0)
    assert both.area == pytest.approx(2 * 40 * 4.0, abs=2.0)
    assert face_apron(plate, [], 4.0) is None                 # no face read: no opening
    assert face_apron(plate, ["w"], 0.0) is None
    # a 45 degree wall counts under both bearings it sits between, and neither opposite
    angled = Polygon([(0, 0), (40, 0), (40, 30), (30, 40), (0, 40)])
    assert face_apron(angled, ["ne"], 3.0) is not None
    assert face_apron(angled, ["sw"], 3.0).intersection(
        Polygon([(30, 30), (40, 30), (40, 40), (30, 40)])).area == pytest.approx(0, abs=0.1)


def test_with_no_face_read_the_ground_floor_is_left_closed():
    """A plan's NON fill with nothing bounding it is the mistake, so it is refused."""
    from shapely.geometry import Polygon

    from campus_rover.twin.facade import _open_ground

    plate = Polygon([(0, 0), (40, 0), (40, 40), (0, 40)])
    ring = plate.difference(Polygon([(4, 4), (36, 4), (36, 36), (4, 36)]))
    solid, columns = _open_ground(plate, ring, {}, apron=None)
    assert solid.equals(plate) and columns == []
    # with a face read, only the strip behind that face opens
    from campus_rover.twin.facade import face_apron

    solid, columns = _open_ground(plate, ring, {"column_spacing_ft": 20},
                                  apron=face_apron(plate, ["w"], 4.0))
    opened = plate.area - solid.area
    assert 100 < opened < 250, opened       # one wall's strip, not the whole ring
    assert columns, "an opened ground floor stands on something"


def test_a_nameless_neighbours_sheet_is_not_the_named_buildings_evidence(tmp_path):
    """It cites the named building's photograph, because that is where it can be seen."""
    from campus_rover.twin import evidence

    folder = tmp_path / "buildings"
    folder.mkdir()
    url = "https://map.hawaii.edu/images/MA/building_images/1125_03.jpg"
    (folder / "annex.yaml").write_text(f"id: annex\ncorridors: open\nsources: ['{url}']\n")
    (folder / "low_block.yaml").write_text(
        f"id: low_block\ncorridors: enclosed\nsources: ['{url}']\n")
    evidence._CACHE.clear()
    with pytest.raises(ValueError):
        evidence.load(folder)
    (tmp_path / "footprints.yaml").write_text(
        "footprints:\n- {at: [1, 2], sheet: low_block, source: a photo}\n")
    assert evidence.load(folder)["1125"]["corridors"] == "open"


def test_a_mezzanine_does_not_stand_on_the_roof_it_is_under(tmp_path):
    """Level 2 of a flat 6.6 m shed is a floor inside it, not a storey on top."""
    shed, loft = box(0, 0, 40, 30), box(0, 0, 14, 30)

    class Flat:
        def grade(self, _):
            return 10.0, 10.0, 10.0

        def values(self, _region, _name):
            return np.full(200, 16.6)

    got = storeys.heights("9", tmp_path, DEFAULTS, Flat(), shed, {"1": shed, "2": loft})
    assert got["floor_z"]["2"] == pytest.approx(3.3)
    assert got["regions"]["2"]["roof_used"] == pytest.approx(6.6)
