"""Palms by species, planted rows, and the cars."""

import io
import json

import numpy as np
import pytest
from PIL import Image
from shapely.geometry import box

from campus_rover import palms, vehicles
from campus_rover.meshkit import Scene
from campus_rover.plantings import load_plantings, row_positions
from campus_rover.vegetation import place_tree


@pytest.mark.parametrize(("name", "kind"), [
    ("Coconut Palm", "coconut"), ("Foxtail Palm", "foxtail"), ("Areca Palm", "areca"),
    ("Royal Palm", "royal"), ("Loulu, Nihoa Fan Palm", "loulu"), ("Fiji Fan Palm", "loulu"),
    ("Bismarck Palm", "bismarck"), ("Chinese Fan Palm", "fan"),
    ("Some Palm Nobody Listed", "feather"), (None, "feather")])
def test_a_palm_is_drawn_as_the_kind_uh_names(name, kind):
    assert palms.palm_kind(name) == kind


def test_a_height_the_species_never_reaches_is_not_believed():
    """A lidar cell over a clump of lady palm in a courtyard reads the roof beside it."""
    height, _, replaced = palms.believable("lady", 15.0, 1.0)
    assert replaced and height == palms.KINDS["lady"].usual_m < 5
    height, radius, replaced = palms.believable("coconut", 14.0, 3.6)
    assert (height, radius, replaced) == (14.0, 3.6, False)
    assert palms.believable("coconut", 14.0, 1.2)[1] == palms.KINDS["coconut"].crown_m[0]


@pytest.mark.parametrize("kind", [k for k, p in palms.KINDS.items() if p.canes == 1])
def test_a_crown_is_a_metre_across_its_fronds_and_arches_then_droops(kind):
    c = palms.crown(kind, 0, 0)
    v = np.vstack([p.verts for p in c.prims])
    assert np.hypot(v[:, 0], v[:, 1]).max() == pytest.approx(1.0, abs=0.12)
    assert v[:, 2].max() > 0 > v[:, 2].min()
    assert palms.crown(kind, 1, 0).triangles < c.triangles


def test_a_fan_palm_is_a_ball_of_pleated_fans_on_stalks():
    """It used to be fourteen flat cards in a ring, which from the path is a green umbrella."""
    c = palms.crown("loulu", 0, 0)
    fans, stalks = c.prims[:2]
    assert fans.alpha and fans.image and not stalks.image
    assert np.ptp(fans.verts[:, 2]) > 1.2                       # as deep as it is wide, nearly
    img = np.asarray(Image.open(io.BytesIO(palms.leaf("fan_green", 256))).convert("RGBA"))
    solid = img[..., 3] > 127
    assert 0.25 < solid.mean() < 0.75
    light = img[solid][:, :3].mean(axis=1)
    assert light.std() > 8                                      # pleats, not a disc

    scene = Scene(origin=(0, 0, 0))
    place_tree(scene, {}, 0.0, 0.0, 0.0, height=7.0, radius=2.0, trunk_d=0.3,
               species="Loulu", family="Arecaceae", habit="Palm", seed=1, lod=0)
    crown = scene.instances[0]
    assert crown.asset.startswith("palm_loulu") and crown.scale == pytest.approx(2.0)


def test_a_clump_stands_on_the_ground_with_many_canes():
    c = palms.clump("areca", 0, 0)
    v = np.vstack([p.verts for p in c.prims])
    assert -0.05 < v[:, 2].min() < 0.1 and palms.KINDS["areca"].canes > 5
    assert v[:, 2].max() == pytest.approx(c.meta["height"], rel=0.25)


def test_a_frond_is_cut_out_and_fades_to_leaf_colour_not_black():
    img = np.asarray(Image.open(io.BytesIO(palms.leaf("palm_coconut", 256))).convert("RGBA"))
    solid = img[..., 3] > 127
    assert 0.15 < solid.mean() < 0.9
    assert img[~solid][:, 1].min() > 40                    # the clear part is green, not black


ROW = {"species": "Areca Palm", "bed": [10, 1], "height_m": 4.6, "crown_radius_m": 1.4,
       "spacing_m": 2.0, "sources": ["a photograph"]}


def test_a_planted_row_runs_down_its_surveyed_bed_and_leaves_the_gap():
    bed = box(0, 0, 20, 2)
    row = row_positions(ROW, [box(50, 50, 60, 60), bed])
    assert len(row) == 10 and all(bed.contains_properly(box(x, y, x + .01, y + .01))
                                  for x, y, _ in row)
    assert all(abs(y - 1.0) < 1e-6 for _, y, _ in row)
    gap = row_positions({**ROW, "skip": [[8, 12]]}, [bed])
    assert len(gap) == 8 and not any(8 < x < 12 for x, _, _ in gap)


def test_a_row_without_a_surveyed_bed_is_not_planted():
    assert row_positions(ROW, [box(50, 50, 60, 60)]) == []


def test_a_planted_row_has_to_cite_its_photograph(tmp_path):
    path = tmp_path / "plantings.yaml"
    path.write_text(json.dumps({"rows": [{k: v for k, v in ROW.items() if k != "sources"}]}))
    with pytest.raises(ValueError, match="sources"):
        load_plantings(path)


@pytest.mark.parametrize("kind", sorted(vehicles.SHAPES))
def test_a_car_has_its_published_size_and_stands_on_its_wheels(kind):
    car = vehicles.build(kind, "blue")
    v = np.vstack([p.verts for p in car.prims])
    length, width, height, _ = vehicles.CAR_SIZE_M[kind]
    assert np.ptp(v[:, 0]) == pytest.approx(length, abs=0.06)
    assert np.ptp(v[:, 1]) == pytest.approx(width, abs=0.40)      # the mirrors stick out
    assert v[:, 2].max() == pytest.approx(height, abs=0.05) and abs(v[:, 2].min()) < 0.01
    looks = {p.color for p in car.prims}
    assert {vehicles.LOOKS[k][0] for k in ("glass", "tyre", "lamp", "tail")} <= looks


def test_a_cars_paint_faces_outwards():
    """A panel wound the wrong way is see-through in every renderer that culls back faces."""
    car = vehicles.build("sedan", "red")
    paint = next(p for p in car.prims if p.color == vehicles.PAINTS["red"][0])
    t = paint.verts[paint.faces]
    n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    out = t.mean(axis=1) - np.array([0.0, 0.0, 0.7])
    area = np.linalg.norm(n, axis=1)
    assert area[np.einsum("ij,ij->i", n, out) < 0].sum() < 0.05 * area.sum()


def test_the_fleet_shares_each_car_it_builds():
    assert sum(vehicles.KIND_SHARE.values()) == pytest.approx(1.0)
    assert sum(s for _, s in vehicles.PAINTS.values()) == pytest.approx(1.0)
    fleet, rng = vehicles.Fleet(), np.random.default_rng(3)
    cars = [fleet.pick(rng) for _ in range(60)]
    assert 6 < len({id(c) for c in cars}) == len(fleet.built) < 32


def test_a_car_far_from_the_route_is_lighter_but_the_same_size():
    near, far = vehicles.build("pickup", "grey"), vehicles.build("pickup", "grey", lod=1)
    assert far.triangles < near.triangles / 4 and far.name != near.name
    assert np.allclose(far.size, near.size, atol=0.1)


def test_gloss_survives_the_asset_cache(tmp_path):
    from campus_rover.assets import Asset

    vehicles.build("suv", "black").save(tmp_path)
    back = Asset.load(tmp_path, "car_suv_black")
    assert min(p.roughness for p in back.prims) == pytest.approx(0.08)
    scene = Scene()
    scene.place(back, "agents/cars", 0, 0, 0)
    assert scene.assets["car_suv_black"].cls == "car"


def test_a_foxtail_is_a_darker_cooler_green_than_a_coconut():
    def green(kind):
        import io

        from PIL import Image

        a = np.asarray(Image.open(io.BytesIO(palms.leaf(kind, 256))).convert("RGBA"), float)
        return a[a[..., 3] > 0][:, :3].mean(axis=0)

    fox, coco = green("palm_foxtail"), green("palm_coconut")
    assert fox.mean() < 0.85 * coco.mean() and fox[0] / fox[1] < coco[0] / coco[1]
    assert palms.KINDS["foxtail"].neck[1] < palms.SHAFT_GREEN[1]
