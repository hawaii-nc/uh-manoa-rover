"""What grows in the planting beds, off synthetic laser returns."""

import numpy as np
import pytest
from shapely.geometry import box

from campus_rover.beds import Beds, measure, tree_reach
from campus_rover.meshkit import Scene
from campus_rover.vegetation import GROUND_COVER_HEIGHT_M, kind_for, place_ground_cover
from campus_rover.world import HEDGE_MIX

BOUNDS = (100.0, 200.0, 110.0, 206.0)


def returns():
    """A 10 x 6 m bed under a tree: hedge along its south half, bare soil in the north, and a
    corner the laser never got into."""
    rng = np.random.default_rng(3)
    x, y = rng.uniform(100, 110, 3000), rng.uniform(200, 206, 3000)
    k = ~((x > 108) & (y > 204))
    x, y = x[k], y[k]
    h = np.where(rng.random(len(x)) < 0.5, 9.0, rng.normal(0, 0.02, len(x)))    # crown or soil
    hedge = (y < 203) & (h < 1) & (rng.random(len(x)) < 0.7)
    return x, y, np.where(hedge, rng.uniform(0.9, 1.2, len(x)), h)


def test_a_square_metre_is_planted_bare_or_not_seen():
    beds = measure(*returns(), BOUNDS)
    assert beds.tall.shape == (6, 10)
    assert (beds.tall[:3] > 0.9).all() and (beds.tall[:3] < 1.25).all()
    assert (beds.tall[3:, :8] == 0).all()
    assert np.isnan(beds.tall[4:, 8:]).all()


def test_plants_stand_where_the_laser_found_them(tmp_path):
    measure(*returns(), BOUNDS).save(tmp_path / "beds.npz")
    beds = Beds.load(tmp_path / "beds.npz")
    bed = box(*BOUNDS)
    got = beds.plants(bed)
    assert 25 <= len(got) <= 30
    assert all(y < 203.4 and 0.9 < h < 1.25 for _, y, h in got)
    trunk = beds.plants(bed, trunks=[(105.5, 201.5, tree_reach(12.0, 6.0))])
    assert all(np.hypot(x - 105.5, y - 201.5) > 0.6 for x, y, _ in trunk)
    low = beds.plants(bed, trunks=[(105.5, 201.5, tree_reach(3.0, 2.5))])        # its own boughs
    assert 0 < len(low) < len(trunk) - 8
    assert all(np.hypot(x - 105.5, y - 201.5) > 2.5 for x, y, _ in low)
    assert beds.plants(box(108.1, 204.1, 110, 206)) is None          # nobody knows
    assert beds.plants(box(300, 300, 302, 302)) is None
    assert Beds.load(tmp_path / "none.npz") is None


def test_a_plant_is_as_tall_as_measured_and_of_a_kind_that_grows_to_it():
    scene = Scene()
    for h in (0.4, 1.0, 1.7):
        assert place_ground_cover(scene, {}, "bush", 0, 0, 0, 4, 0, height_m=h) == "measured"
        i = scene.instances[-1]
        assert i.scale[2] * scene.assets[i.asset].size[2] == pytest.approx(h)
    rng = np.random.default_rng(0)
    mix = {"ti": 0.35, "fern": 0.3, "grass": 0.25, "bush": 0.1}
    tall = [kind_for(1.7, mix, rng) for _ in range(200)]
    low = [kind_for(0.35, mix, rng) for _ in range(200)]
    assert tall.count("ti") > 150 and "grass" not in tall
    assert low.count("grass") > 100 and "ti" not in low
    assert set(mix) == set(GROUND_COVER_HEIGHT_M) == set(HEDGE_MIX)
    assert kind_for(0.3, {"ti": 1.0}, rng) == "ti"                   # what UH's point names
