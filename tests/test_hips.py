import numpy as np
import pytest
from shapely.geometry import Point, box
from shapely.ops import unary_union

from campus_rover.hips import hip_roofs, outline, with_hips
from campus_rover.style import Style

E0, N0 = 622600.0, 2355500.0                     # survey-sized numbers, as a sheet gives them
BAR = [E0, N0, E0 + 20, N0, 8.0]
UP = [E0 + 4, N0 - 4, E0 + 4, N0 + 16, 8.0]      # an L with BAR: both run to the outer eaves


def height(pieces, x, y):
    zs = []
    for s in pieces:
        if s["poly"].buffer(1e-6).contains(Point(E0 + x, N0 + y)):
            a, b, px, py, z = s["plane"]
            zs.append(z + a * (E0 + x - px) + b * (N0 + y - py))
    assert zs, (x, y)
    assert max(zs) - min(zs) < 1e-5              # pieces that meet agree
    return zs[0]


def whole(pieces, wings):
    want = unary_union([outline(w) for w in wings]).area
    assert sum(s["poly"].area for s in pieces) == pytest.approx(want, abs=0.01)     # no overlaps
    assert unary_union([s["poly"] for s in pieces]).area == pytest.approx(want, abs=0.01)  # no gaps


def test_one_wing_is_the_lowest_of_four_planes():
    roof = hip_roofs([BAR], 2.5, 0.5)
    whole(roof, [BAR])
    assert height(roof, 10, 0) == pytest.approx(4.5)        # ridge
    assert height(roof, 10, 3) == pytest.approx(3.0)        # side
    assert height(roof, 1, 0) == pytest.approx(3.0)         # hipped end
    assert height(roof, 20, 4) == pytest.approx(2.5)        # corner
    assert all(s["kind"] == "slope" and s["z"] > 2.5 - 1e-6 for s in roof)


def test_two_wings_in_an_l_are_the_higher_of_the_two():
    roof = hip_roofs([BAR, UP], 2.5, 0.5, gablet=1.0)
    whole(roof, [BAR, UP])
    assert height(roof, 4, 0) == pytest.approx(4.5)         # the ridges meet: a plain corner
    assert height(roof, 2, -2) == pytest.approx(3.5)        # its hip
    assert height(roof, 8, 2) == pytest.approx(3.5)         # the valley
    assert height(roof, 4, 10) == pytest.approx(4.5)


def test_a_gablet_leaves_an_upright_face_at_each_free_ridge_end():
    roof = hip_roofs([BAR], 2.5, 0.5, gablet=1.0)
    whole(roof, [BAR])
    assert height(roof, 1.9, 0) == pytest.approx(3.45)      # the end plane, to 1 m under the ridge
    assert height(roof, 2.1, 0) == pytest.approx(4.5)       # beyond it the sides reach the ridge
    assert height(roof, 17.9, 0) == pytest.approx(4.5)
    assert height(roof, 2.1, 3) == pytest.approx(3.0)


def test_hips_replace_the_lidar_roof_under_the_wings_only():
    under = outline(BAR).buffer(-1)
    away = outline([E0 + 40, N0, E0 + 50, N0, 6.0])
    roofs = [dict(kind="slope", poly=under, z=3, over=1), dict(kind="roof", poly=away, z=3, over=1),
             dict(kind="soffit", poly=under, z=3, over=1),
             dict(kind="cover", poly=under, z=1.8, over=1)]
    spec = dict(wings=[BAR], pitch=0.5, eave_m=2.5)
    out = with_hips(roofs, spec)
    assert roofs[1] in out and roofs[2] in out and roofs[3] in out and roofs[0] not in out
    assert with_hips(roofs, None) is roofs
    assert Style(id="k", hips=spec).hips == spec
    with pytest.raises(ValueError):
        Style.from_dict(dict(id="k", hips=dict(wings=[[0, 0, 1, 1]], pitch=0.5, eave_m=2.5)))


def test_a_building_from_the_lidar_alone_takes_its_sheets_hips():
    from campus_rover.hips import on_massing
    from campus_rover.massing import Block, Massing

    wing = [10.0, 5.0, 30.0, 5.0, 10.0]                    # a hipped wing beside a flat one
    hips = {"wings": [wing], "pitch": 0.5, "eave_m": 3.0}
    roof = np.zeros((40, 100))
    for r in range(40):
        for c in range(100):
            x, y = (c + 0.5) * 0.5, (r + 0.5) * 0.5
            if 11 < x < 29 and 1 < y < 9:                  # the lidar counts from lower ground
                roof[r, c] = 3.0 + 0.8 + 0.5 * min(y, 10 - y, x - 10, 30 - x)
            elif 30 < x < 45 and 1 < y < 9:
                roof[r, c] = 3.5
    got = on_massing(Massing(base_z=0.0, height=6.0, roof=roof, blocks=[
        Block(box(11, 1, 45, 9), 3.8)]), hips)
    assert got.pitched and abs(got.eave - 3.8) < 0.1       # its eave, over the lowest ground
    ridge = max(a * x + b * y + c for p, (a, b, c) in got.slopes for x, y in p.exterior.coords)
    assert abs(ridge - (3.8 + 2.5)) < 0.1
    flat = [b for b in got.blocks if b.polygon.centroid.x > 30]
    assert len(flat) == 1 and flat[0].height == 3.8
    assert on_massing(got, None) is got


def test_a_wing_may_have_eaves_of_its_own():
    pieces = hip_roofs([BAR, [*UP, 2.0]], 3.0, 0.5)
    assert height(pieces, 14, -3.9) == pytest.approx(3.05)       # the bar keeps the common one
    assert height(pieces, 0.1, 10) == pytest.approx(2.05)


def test_a_cut_leaves_no_edge_that_runs_out_and_back():
    wings = [[622181.8, 2355643.8, 622239.9, 2355642.2, 19.4],
             [622193.0, 2355642.0, 622192.9, 2355671.7, 16.0, 7.15]]          # as at Wist Hall
    for s in hip_roofs(wings, 8.1, 0.46):
        opened = s["poly"].buffer(-0.005, join_style="mitre").buffer(0.005, join_style="mitre")
        assert opened.length == pytest.approx(s["poly"].length, abs=0.05)
