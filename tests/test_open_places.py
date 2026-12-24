"""Places with no building in them: rows of seats, gates and railings, and the fences round them."""

import numpy as np
import pytest
from shapely.geometry import Point, box

from campus_rover.ground import add_fences, add_landcover, is_row
from campus_rover.lidar import Rasters
from campus_rover.meshkit import Scene
from campus_rover.site import load_site
from campus_rover.style import load_styles

BBOX = (0.0, 0.0, 40.0, 40.0)


def sloping() -> Rasters:
    """Ground rising one metre in two towards the north, from z = 100."""
    n, res = 80, 0.5
    z = np.repeat((100.0 + (np.arange(n) + 0.5) * res * 0.5)[:, None], n, axis=1)
    gone = np.full((n, n), np.nan)
    return Rasters(0.0, 0.0, res, z, gone, gone.copy(), np.full((n, n), 20000.0),
                   np.ones((n, n), dtype=np.uint16))


def test_rows_of_seats_are_level_and_step_up_and_other_paths_stay_on_the_slope():
    rows = [box(5, 10 + 0.8 * k, 25, 10 + 0.8 * (k + 1)) for k in range(4)]
    path, theatre = box(28, 5, 31, 30), box(4, 9, 26, 14)
    scene = Scene()
    report = add_landcover(scene, [(g, "walkway", None) for g in (*rows, path)], sloping(),
                           BBOX, tiers=[theatre])
    assert report["polygons"] == {"seat_row": 4, "walkway": 1}
    tops, stone = [], 0
    for (_, cls, mat), m in scene.parts.items():
        v, f = m.arrays()
        if cls == "stairs" and "rock" in mat:
            stone = len(f)
        elif cls == "stairs":
            flat = [t for t in f if np.ptp(v[t][:, 2]) < 1e-6]
            tops = sorted({round(float(v[t][0, 2]), 2) for t in flat})
    assert len(tops) == 4 and stone > 0
    assert np.diff(tops) == pytest.approx([0.4] * 3, abs=0.15)      # 0.8 m back, 0.4 m up


def test_only_a_long_narrow_strip_inside_the_outline_is_a_row():
    theatre = box(0, 0, 40, 40)
    assert is_row(box(5, 5, 25, 5.8), [theatre])
    assert not is_row(box(5, 5, 25, 5.8), [])                 # nobody said there are seats here
    assert not is_row(box(5, 5, 25, 9), [theatre])            # an aisle
    assert not is_row(box(5, 5, 9, 5.8), [theatre])           # a step


def test_fences_stand_on_posts_and_a_gate_is_its_own_class():
    lines = [([(5, 5), (17, 5)], "ChainLinkFence"), ([(5, 8), (17, 8)], "MetalFence"),
             ([(20, 5), (20, 8.2)], "Gate"), ([(1, 1), (2, 1)], "SomethingElse")]
    scene = Scene()
    assert add_fences(scene, lines, sloping(), BBOX) == 3
    seen = {cls: {m for (_, c, m) in scene.parts if c == cls} for cls in ("fence", "gate")}
    assert seen == {"fence": {"fence_chainlink", "fence_pipe", "fence_metal", "fence_bars"},
                    "gate": {"fence_chainlink", "fence_pipe"}}
    pipe = scene.parts[("props", "fence", "fence_pipe")].arrays()[0]
    assert len({round(x, 1) for x in pipe[:, 0]}) >= 5         # a post every three metres
    gate = scene.parts[("props", "gate", "fence_chainlink")].arrays()[0]
    south, north = (gate[np.abs(gate[:, 1] - y) < 0.01][:, 2] for y in (5.0, 8.2))
    assert north.min() - south.min() == pytest.approx(1.6, abs=0.3)    # it climbs with the slope


def test_the_theatre_at_uh_says_its_rows_and_its_two_gates():
    sheet = load_styles(load_site("uh_manoa").root / "buildings")["andrews_outdoor_theatre"]
    assert not sheet.solid and sheet.tiers
    gates = [f for f in sheet.fronts if any(p["kind"] == "panel" for p in f["parts"])]
    assert len(gates) == 2
    apart = Point(gates[0]["line"][:2]).distance(Point(gates[1]["line"][:2]))
    assert 40 < apart < 50
