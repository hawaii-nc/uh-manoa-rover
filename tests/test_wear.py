"""Weather on walls and use on the ground: guesses in place, measured things left alone."""

import numpy as np
import pytest
from shapely.geometry import LineString, box

from campus_rover import groundwear, wear
from campus_rover.meshkit import Scene
from campus_rover.turf import lawn_patches
from campus_rover.world import part_arrays


def flat(x, y):
    return np.zeros(np.shape(x))


def walled(texture="plaster"):
    scene = Scene()
    m = scene.mesh("buildings/b", "building", scene.material("w", (0.7, 0.7, 0.7),
                                                             texture=texture))
    m.wall((0, 0), (12, 0), 0.0, 3.0)
    m.wall((0, 0), (12, 0), 3.0, 6.0)               # the same wall, one storey up
    return scene


def test_a_wall_is_dark_under_its_top_and_at_the_ground():
    scene = walled()
    said = wear.weather(scene, flat, {"b": 1.0})
    mesh = scene.parts["buildings/b", "building", "w"]
    v, f = mesh.arrays()
    tone = mesh.shade_array().mean(axis=1)

    def at(z):
        return tone[np.abs(v[:, 2] - z) < 0.02].mean()

    assert said["wall_m2"] == 72 and said["wear_read_off_photographs"] == 1
    assert at(6.0) < 0.9 and at(0.0) < 0.75
    assert at(3.0) > 0.95                            # a floor line in one wall is no edge
    tri = v[f]
    area = np.linalg.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1) / 2
    assert area.sum() == pytest.approx(72.0)         # the wall itself is what it was
    assert (np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])[:, 1] < 0).all()


@pytest.mark.parametrize("scene, said, line", [
    (walled(), {"b": 0.0}, None),                                       # just painted
    (walled("roof_tiles"), {"b": 1.0}, None),                           # not a wall's surface
    (walled(), {"b": 1.0}, LineString([(0, 200), (50, 200)])),          # nobody comes by
])
def test_what_is_not_stained(scene, said, line):
    before = scene.parts["buildings/b", "building", "w"].count
    assert wear.weather(scene, flat, said, line)["wall_m2"] == 0
    assert scene.parts["buildings/b", "building", "w"].count == before


def test_shade_follows_the_corners_the_export_rebuilds():
    scene = walled()
    wear.weather(scene, flat, {"b": 1.0})
    key = ("buildings/b", "building", "w")
    pos, faces, uv, shade = part_arrays(scene, key, {"plaster": {"tile_m": 3.0}})
    assert len(pos) == len(uv) == len(shade) and faces.max() < len(pos)
    v, _ = scene.parts[key].arrays()
    tone = scene.parts[key].shade_array()
    for i in range(0, len(pos), 97):
        here = np.linalg.norm(v - pos[i], axis=1) < 2e-3
        assert np.abs(tone[here] - shade[i]).max(axis=1).min() < 1e-6


@pytest.fixture
def path():
    """A concrete path 3 m wide on a slope, with a lawn along one side of it."""
    scene = Scene()
    features = [(box(0, 0, 30, 3), "walkway", None), (box(0, 3, 30, 9), "grass", None)]
    for poly, cls, _ in features:
        tex = {"walkway": "concrete", "grass": "grass"}[cls]
        m = scene.mesh("ground", cls, scene.material(f"ground_{cls}", (0.3, 0.35, 0.2),
                                                     texture=tex))
        x0, y0, x1, y1 = poly.bounds
        m.quad(*((x, y, 0.05 * x) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))))
    return scene, features, LineString([(0, 1.5), (30, 1.5)])


def test_ground_wears_without_moving(path):
    scene, features, line = path
    said = groundwear.weather_ground(scene, features, line, [(15.0, 5.0, 4.0)])
    assert said["cracks"] and said["gum_spots"] and said["patched_slabs"] and said["leaf_patches"]
    mesh = scene.parts["ground", "walkway", "ground_walkway"]
    v, _ = mesh.arrays()
    over = v[:, 2] - 0.05 * v[:, 0]
    assert over.min() > -1e-3 and over.max() < 0.006             # on the surveyed surface
    assert v[:, 1].min() > -1e-6 and v[:, 1].max() < 3 + 1e-6    # and never past its edge
    tone = mesh.shade_array().mean(axis=1)
    on = over < 1e-3
    assert tone[on & (v[:, 1] > 2.95)].mean() < tone[on & (v[:, 1] < 1.0)].mean() - 0.1
    for inst in scene.instances:                 # a leaf keeps the label under it
        if abs(inst.y - 3) < 0.01:               # on the line itself either will do
            continue
        assert scene.assets[inst.asset].cls == ("walkway" if inst.y < 3 else "grass")
        assert abs(inst.z - 0.05 * inst.x) < 2e-3


def test_flowers_lie_under_the_species_that_drop_them(path):
    scene, features, line = path
    for x, species in ((8.0, "Plumeria rubra"), (22.0, "Ficus microcarpa")):
        scene.record("tree", "plumeria", x, 4.0, 0.0, species=species, crown_radius_m=3.0)
    said = groundwear.weather_ground(scene, features, line)
    flowers = [i for i in scene.instances if i.asset.startswith("blossom_")]
    assert said["flower_patches"] == len(flowers) > 0
    assert all(abs(i.x - 8.0) <= 3.0 for i in flowers)
    assert {scene.assets[i.asset].cls for i in flowers} <= {"walkway", "grass"}
    assert groundwear.blossom_of("Cassia x nealiae 'Queen\u2019s Hospital White'")[0] == "#e8e4da"


def test_a_lawn_is_patchy_but_keeps_its_colour():
    x, y = np.meshgrid(np.arange(0, 80, 0.5), np.arange(0, 80, 0.5))
    tone = lawn_patches(x.ravel(), y.ravel())
    light = tone.mean(axis=1)
    assert 0.9 < np.median(light) < 1.1
    low, high = np.percentile(light, [10, 90]) ** (1 / 2.2)     # as a photograph would read it
    assert 0.8 < low < 0.95 and 1.07 < high < 1.22


def test_bare_soil_only_where_people_cut_the_corner():
    x = np.linspace(0, 60, 400)
    earth = np.array([1.8, 0.7, 0.8])
    near = groundwear.lawn_tone(x, x * 0, np.zeros(400), earth)
    assert np.allclose(groundwear.lawn_tone(x, x * 0, np.full(400, 5.0), earth), 1.0, atol=1e-4)
    assert near[:, 0].max() > 1.3 and near[:, 0].min() == pytest.approx(1.0)
