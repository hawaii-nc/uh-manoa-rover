"""The ground beyond the model: rings of measured terrain, and windows that differ."""

import io
import json

import numpy as np
import pytest
from PIL import Image
from shapely.geometry import Point, box

from campus_rover import glazing
from campus_rover.lidar import Rasters
from campus_rover.meshkit import Scene
from campus_rover.surroundings import (
    CLASS,
    GROUP,
    Surroundings,
    add_far_trees,
    add_surroundings,
    calm_sea,
    grid_mesh,
    lidar_trees,
    quads,
    slim,
)
from campus_rover.traversal import BLOCKED, LEVELS
from campus_rover.world import export_glb, export_usd, shade_groups


def jpeg(size=16):
    out = io.BytesIO()
    Image.fromarray(np.full((size, size, 3), 90, np.uint8)).save(out, "JPEG")
    return out.getvalue()


def saved(folder, middle=(1000.0, 2000.0), up=5.0):
    """What `fetch` leaves behind, for a plain that rises 0.1 to the east."""
    rings = {}
    for name, half, step in (("near", 400.0, 10.0), ("far", 2000.0, 40.0)):
        n = round(2 * half / step) + 1
        x0, y1 = middle[0] - half, middle[1] + half
        x = x0 + np.arange(n) * step
        z = np.repeat(((x - middle[0]) * 0.1 + up)[None], n, axis=0)
        np.savez_compressed(folder / f"{name}.npz", z=z.astype(np.float32))
        (folder / f"{name}.jpg").write_bytes(jpeg())
        rings[name] = {"heights": f"{name}.npz", "picture": f"{name}.jpg", "x0": x0, "y1": y1,
                       "step": step, "side": 2 * half}
    meta = {"rings": rings, "retrieved": "2026-12-22", "ground": {"title": "t"},
            "picture": {"source": "s", "url": "u", "licence": "l", "credit": "c"}}
    (folder / "surroundings.json").write_text(json.dumps(meta))
    return Surroundings.load(folder)


def lidar(half=150.0, middle=(1000.0, 2000.0), res=1.0):
    n = int(2 * half / res)
    x = middle[0] - half + (np.arange(n) + 0.5) * res
    dtm = np.repeat(((x - middle[0]) * 0.1)[None], n, axis=0)
    roofs = np.full((n, n), np.nan)
    roofs[20:40, 20:40] = 12.0
    return Rasters(middle[0] - half, middle[1] - half, res, dtm, roofs, np.full((n, n), np.nan),
                   np.full((n, n), np.inf), np.zeros((n, n), np.uint16))


def test_rings_go_round_the_model_and_never_into_it(tmp_path):
    around, scene, rasters = saved(tmp_path), Scene(origin=(1000.0, 2000.0, 0.0)), lidar()
    inner = Point(1000, 2000).buffer(60)
    got = add_surroundings(scene, around, inner, rasters)
    assert got["height_reference_shift_m"] == pytest.approx(-5.0, abs=0.6)
    rings = [(GROUP, CLASS, f"{GROUP}_{n}") for n in ("lidar", "near", "far")]
    assert set(rings) <= set(scene.parts) and {k[:2] for k in scene.parts} == {(GROUP, CLASS)}
    for mesh in map(scene.parts.get, rings):
        v, f = mesh.arrays()
        mid = v[f].mean(axis=1)
        inside = np.hypot(mid[:, 0] - 1000, mid[:, 1] - 2000) < 50
        ground = (mid[:, 0] - 1000) * 0.1
        assert not (inside & (mid[:, 2] > ground - 0.5)).any()     # only the lip, under it
    far = scene.parts[(GROUP, CLASS, f"{GROUP}_far")].arrays()[0]
    assert np.ptp(far[:, 0]) == pytest.approx(4000, abs=1)


def test_a_building_no_map_lists_still_stands_and_a_modelled_one_is_not_drawn_twice(tmp_path):
    around, rasters = saved(tmp_path), lidar()
    inner, there = Point(1000, 2000).buffer(60), box(868, 1868, 892, 1892)
    for modelled, count in ((None, 1), (there, 0)):
        scene = Scene(origin=(1000.0, 2000.0, 0.0))
        got = add_surroundings(scene, around, inner, rasters, modelled=modelled)
        assert got["town"]["buildings"] == got["town"]["from_lidar_only"] == count
        ground = scene.parts[(GROUP, CLASS, f"{GROUP}_lidar")].arrays()[0]
        assert ground[:, 2].max() < 16                      # bare ground: no lump for a roof
        roofs = scene.parts.get((GROUP, CLASS, f"{GROUP}_town"))
        assert (roofs is not None) == bool(count)
        if count:
            v = roofs.arrays()[0]
            assert v[:, 2].max() == pytest.approx(12.0, abs=0.5)
            assert np.ptp(v[:, 0]) == pytest.approx(20.0, abs=2.5)


def test_a_tree_for_every_crown_the_lidar_saw():
    rasters = lidar()
    y, x = np.mgrid[0:300, 0:300]
    for cx, cy, r, h in ((60, 200, 6, 12.0), (200, 60, 4, 8.0), (150, 150, 6, 15.0)):
        d = np.hypot(x - cx, y - cy)
        up = h * (1 - (d / r) ** 2 * 0.5)
        rasters.dsm_veg = np.where(d <= r, rasters.dtm + up, rasters.dsm_veg)
    rasters.dsm_veg[100:140, 250] = rasters.dtm[100:140, 250] + 20.0         # a wire
    trees = lidar_trees(rasters, Point(1000, 2000).buffer(40))              # the third is inside
    assert len(trees) == 2
    big = trees[np.argmax(trees[:, 3])]
    assert big[:2] == pytest.approx([910.5, 2050.5], abs=1.5)
    assert big[3] == pytest.approx(12.0, abs=0.6) and big[4] == pytest.approx(6.0, abs=0.8)
    assert big[2] == pytest.approx((big[0] - 1000) * 0.1, abs=0.3)          # stands on the ground

    scene = Scene(origin=(1000.0, 2000.0, 0.0))

    def colour(x, y, h):
        return np.where((x < 1000)[:, None], (0.05, 0.1, 0.04), (0.1, 0.1, 0.05))

    assert add_far_trees(scene, trees, colour, lambda x, y: x < 1000) == 2
    assert sum(name.endswith("_fine") for name in scene.assets) == 1
    for inst in scene.instances:
        crown = scene.assets[inst.asset].prims[0]
        assert crown.verts[:, 2].max() == pytest.approx(1.0) and crown.image
        assert np.abs(crown.verts[:, :2]).max() == pytest.approx(1.0)


def test_grid_mesh_faces_up_and_slims():
    z = np.zeros((41, 41))
    z[20:, :] = 3.0
    v, f = grid_mesh(z, 0.0, 40.0, 1.0, np.ones((40, 40), bool))
    n = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
    assert (n[:, 2] > 0).all() and len(f) == 3200
    v2, f2 = slim(v, f, 400)
    assert len(f2) <= 3200 and v2[:, 2].max() == pytest.approx(3.0, abs=0.2)


def test_quads_are_numbered_as_naip_names_them():
    # m_2115742_se covers the campus: 21.25-21.375 N, 157.875-157.75 W
    assert quads(21.296, -157.82, 21.298, -157.81) == {"2115742"}
    assert len(quads(21.2, -157.95, 21.4, -157.7)) == 9


def test_open_sea_is_one_measured_colour():
    z = np.where(np.arange(100) < 20, 10.0, 0.0)[None].repeat(100, 0)
    rgb = np.full((400, 400, 3), 60, np.uint8)
    rgb[:, 80:] = (10, 60, 110)                 # water
    rgb[:, 300:] = (90, 130, 70)                # a stretched, green filler far out
    out = calm_sea(rgb, z)
    assert (out[:, 380] == (10, 60, 110)).all() and (out[:, 40] == 60).all()


def test_scenery_is_never_a_surface_to_drive_on():
    assert LEVELS[CLASS] == BLOCKED


# ---- windows


def test_windows_differ_and_are_the_same_every_build():
    def build():
        scene = Scene(origin=(0.0, 0.0, 0.0))
        g, b = glazing.glass(scene, "b", "#334455"), glazing.blind(scene, "b")
        for i in range(60):
            glazing.glaze(lambda s, z, out=0.0: (s, -out, z), g, b, i * 3.0, i * 3 + 2.4,
                          1.0, 2.5, 0.0, [i * 3 + 1.2])
        return g, b

    (g, b), (g2, b2) = build(), build()
    assert np.array_equal(g.shade_array(), g2.shade_array())
    assert len(np.vstack(g.faces)) == 60 * 2 * 2                  # a sheet per pane
    assert 0.15 < len(b.faces) / 120 < 0.6 and len(b.faces) == len(b2.faces)
    rooms = g.shade_array().reshape(-1, 4)
    assert (rooms[:, 0] > rooms[:, 2]).all() and np.ptp(rooms[:, 0]) > 0.3


def test_shades_reach_isaac_as_a_few_materials(tmp_path):
    Usd = pytest.importorskip("pxr.Usd")
    from pxr import UsdGeom, UsdShade

    scene = Scene(origin=(0.0, 0.0, 0.0))
    g, b = glazing.glass(scene, "b", "#334455"), glazing.blind(scene, "b")
    for i in range(80):
        glazing.glaze(lambda s, z, out=0.0: (s, -out, z), g, b, i * 3.0, i * 3 + 2.4, 1, 2.5, 0)
    export_glb(scene, tmp_path / "w.glb")
    assert b"COLOR_0" in (tmp_path / "w.glb").read_bytes()
    export_usd(scene, tmp_path / "w.usda", collision=False)
    stage = Usd.Stage.Open(str(tmp_path / "w.usda"))
    mesh = next(p for p in stage.Traverse() if p.IsA(UsdGeom.Mesh) and "glass" in p.GetName())
    parts = UsdShade.MaterialBindingAPI(mesh).GetMaterialBindSubsets()
    assert 3 <= len(parts) <= 12
    faces = np.concatenate([np.array(p.GetIndicesAttr().Get()) for p in parts])
    assert sorted(faces) == list(range(len(np.vstack(g.faces))))
    for p in parts:
        assert UsdShade.MaterialBindingAPI(p.GetPrim()).ComputeBoundMaterial()[0]


def test_shade_groups_cover_every_face_once():
    rng = np.random.default_rng(1)
    shade, faces = rng.uniform(0.5, 1.4, (300, 3)), rng.integers(0, 300, (500, 3))
    got = shade_groups(shade, faces)
    assert len(got) <= 12 and sorted(np.concatenate([i for _, i in got])) == list(range(500))
    assert shade_groups(np.ones(300), faces) == [((1.0, 1.0, 1.0), pytest.approx(np.arange(500)))]


def test_a_small_flat_roof_keeps_its_area_when_the_town_is_slimmed():
    pytest.importorskip("fast_simplification")
    rng, verts, faces = np.random.default_rng(4), [], []
    for k in range(60):                         # flat roofs, each cut finer than it needs
        z = np.full((7, 9), 10.0 + k % 5) + (rng.uniform(-0.2, 0.2, (7, 9)) if k % 3 == 0 else 0)
        v, f = grid_mesh(z, 40.0 * (k % 10), 40.0 * (k // 10), 2.0, np.ones((6, 8), bool))
        faces.append(f + sum(map(len, verts)))
        verts.append(v)
    v, f = np.vstack(verts), np.vstack(faces)

    def area(v, f):
        return np.abs(np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])[:, 2]).sum() / 2

    v2, f2 = slim(v, f, len(f) // 3, hold_edge=True)
    assert len(f2) < 0.4 * len(f)
    assert area(v2, f2) == pytest.approx(area(v, f), rel=0.01)
    assert v2[:, 2].min() > 9.0                 # the skirts it hung on them are gone again
    assert area(*slim(v, f, len(f) // 3)) < 0.8 * area(v, f)        # what it did without them


def test_the_town_stands_upright_on_its_footprints(tmp_path):
    from campus_rover.style import background_style
    from campus_rover.surroundings import add_town, weld

    around, rasters = saved(tmp_path), lidar()
    scene = Scene(origin=(1000.0, 2000.0, 0.0))
    house, lawn = box(872, 1872, 888, 1888), box(1050, 2050, 1066, 2066)
    rasters.dsm_bldg[195:220, 195:220] = rasters.dtm[195:220, 195:220]
    got = add_town(scene, [(p, background_style("x", "", p.area), None) for p in (house, lawn)],
                   rasters, around.rings["near"]["photo"])
    assert got["buildings"] == 1                        # nothing stands on the lawn
    assert {k[:2] for k in scene.parts} == {(GROUP, CLASS)}
    roof = scene.parts[(GROUP, CLASS, f"{GROUP}_town")].arrays()[0]
    assert roof[:, 2].max() == pytest.approx(12.0, abs=0.5)
    v, f = weld(np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [1, 0, 0.001], [1, 1, 0], [0, 1, 0]]),
                np.array([[0, 1, 2], [3, 4, 5]]))
    assert len(v) == 4 and len(f) == 2


def test_a_far_building_uh_has_a_plan_of_is_drawn_from_it_once(tmp_path):
    from types import SimpleNamespace

    from test_trimwork import hall, style

    from campus_rover.surroundings import add_town
    from campus_rover.world import footprints_beyond

    (tmp_path / "9").mkdir()
    hall(tmp_path / "9")
    outlines = [box(0, 0, 30, 12), box(40, 0, 46, 5), box(60, 0, 80, 20), box(-60, 0, -40, 9)]
    model = SimpleNamespace(buildings=[
        SimpleNamespace(name=name, id=k, props={"PROP_NUM": number},
                        rings=[list(p.exterior.coords)])
        for k, (name, number, p) in enumerate(zip("aabc", ("9", "9", "10", "11"), outlines,
                                                  strict=True))])
    styles = {k: style() for k in "abc"}
    near = Point(-50, 5).buffer(15)
    got = footprints_beyond(model, styles, [], near, (-500, -500, 500, 500), [], tmp_path)
    assert [(p.area, plan is not None) for p, _, plan in got] == [(360, True), (400, False)]
    scene = Scene()
    ground = SimpleNamespace(ground_z=lambda x, y: np.zeros(np.shape(x)) if np.ndim(x) else 0.0)
    around = saved(tmp_path)
    assert add_town(scene, got[:1], ground, around.rings["near"]["photo"])["buildings"] == 1
    assert {k[:2] for k in scene.parts} == {(GROUP, CLASS)}
    assert any(k[2].startswith("glass") for k in scene.parts)
    # inside the model already: its second outline out here is the same plan again
    assert len(footprints_beyond(model, styles, [], box(-5, -5, 35, 20), (-500, -500, 500, 500),
                                 [], tmp_path)) == 2


def test_a_crown_takes_its_colour_from_the_photograph():
    from campus_rover.assets import Asset, Primitive
    from campus_rover.world import tint_crowns

    class Sky:
        linear = np.full((100, 100, 3), 0.1)
        def leaves(self): return np.ones((100, 100), bool)
        def on_photo(self, x, y, h): return x, y
        def cells(self, x, y): return np.asarray(y).astype(int), np.asarray(x).astype(int)

    sky = Sky()
    sky.linear[:, 60:] = (0.2, 0.05, 0.1)
    crown = Asset("crown", "canopy", [Primitive(np.array([[-1, -1, 0], [1, 1, 0], [1, -1, 2.0]]),
                                           np.array([[0, 1, 2]]), None, (0.1, 0.2, 0.1))])
    scene = Scene(origin=(0.0, 0.0, 0.0))
    for i in range(30):
        scene.place(crown, "trees", 80.0 if i == 0 else 20.0 + i % 5, 30.0 + i, 0.0)
    flat = type("R", (), {"ground_z": staticmethod(lambda x, y: 0.0)})
    assert tint_crowns(scene, sky, flat) == 30
    assert scene.instances[0].tint == [1.5, 0.67, 1.0] and scene.instances[1].tint == [1, 1, 1]


def test_no_sky_is_left_between_the_drawn_ground_and_the_rings():
    """A focus that reaches past the survey box: the rings start where the drawn ground stops."""
    from shapely.geometry import LineString, box

    from campus_rover.world import drawn_area

    survey, focus = (0.0, 0.0, 200.0, 100.0), LineString([(40, 30), (160, 30)]).buffer(60)
    inner = drawn_area(survey, focus)
    assert focus.bounds[1] < 0 and inner.bounds[1] == 0       # nothing is drawn south of the box
    assert inner.equals(focus.intersection(box(*survey)))
    assert drawn_area(survey).equals(box(*survey))
