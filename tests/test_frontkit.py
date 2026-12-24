"""Arches, corner stones, trellises, rails, steps and skylights in a sheet's `fronts`."""

import numpy as np
import pytest

from campus_rover import fronts
from campus_rover.meshkit import Scene

COLORS = {"glass": "#334455", "frame": "#222222", "trim": "#888888"}
SOUTH = [0, 0, 20, 0]                                   # outward is towards smaller y


def drawn(part, ground=lambda x, y: 0.0):
    front = {"line": SOUTH, "keep": True, "parts": [part]}
    assert fronts.check(front) is None
    scene = Scene()
    panes = fronts.build(scene, "buildings/x", 0.0, [front], COLORS, ground)
    return scene, panes


def corners(scene, word=""):
    return np.vstack([m.arrays()[0] for (_, _, name), m in scene.parts.items() if word in name])


def facing(scene, word, way):
    """The area of what faces `way`, less what faces away from it."""
    total = 0.0
    for (_, _, name), m in scene.parts.items():
        if word in name:
            v, f = m.arrays()
            n = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]) / 2
            total += float((n @ np.asarray(way, float)).sum())
    return total


def test_a_column_is_round_and_stands_on_its_block():
    part = dict(kind="column", at=[5.0], wide_m=0.8, z=[0, 3.0], out_m=0.5, foot=[1.0, 0.4],
                foot_color="#998877")
    v = corners(drawn(part)[0])
    shaft, middle = v[v[:, 2] > 0.41], np.array([5.4, -0.5])
    assert np.allclose(np.hypot(*(shaft[:, :2] - middle).T)[shaft[:, 2] < 2.9], 0.4)
    foot = v[v[:, 2] < 0.39]
    assert np.ptp(foot[:, 0]) == pytest.approx(1.0) and shaft[:, 2].max() == pytest.approx(3.0)
    bare = {k: v for k, v in part.items() if k != "out_m"}
    assert "out_m" in fronts.check({"line": SOUTH, "keep": True, "parts": [bare]})


def test_an_arch_has_a_round_head_a_band_and_glass_behind_its_face():
    part = dict(kind="arch", at=[6.0], wide_m=2.0, z=[0, 3.5], out_m=0.3, deep_m=0.25, bar_m=0.3)
    scene, panes = drawn(part)
    stone, glass = corners(scene, "panel"), corners(scene, "glass")
    assert stone[:, 2].max() == pytest.approx(3.8) and stone[:, 1].min() == pytest.approx(-0.3)
    assert (stone[:, 0].min(), stone[:, 0].max()) == pytest.approx((4.7, 7.3))
    assert glass[:, 1].min() == pytest.approx(-0.05, abs=0.02)          # 0.25 behind the face
    top = glass[glass[:, 2] > 2.6]
    assert top[:, 2].max() < 3.51 and np.hypot(top[:, 0] - 6, top[:, 2] - 2.5).max() < 1.01
    assert facing(scene, "panel", (0, -1, 0)) > 0 and facing(scene, "glass", (0, -1, 0)) > 0
    assert panes >= 2
    assert drawn({**part, "fill": "open"})[1] == 0


def test_corner_stones_are_long_and_short_by_turns_and_flush_at_the_corner():
    for s, edge in (([0, 1.0], 0.0), ([19.0, 20.0], 20.0)):
        scene, _ = drawn(dict(kind="quoins", s=s, z=[0, 4], every_m=0.5))
        v = corners(scene).reshape(-1, 8, 3) if len(corners(scene)) % 8 == 0 else None
        pts = corners(scene)
        assert np.isclose(pts[:, 0], edge).sum() >= 8 * 2
        assert {round(abs(x - edge), 2) for x in pts[:, 0]} == {0.0, 0.62, 1.0}
        assert v is None or len(v) >= 8


def test_a_trellis_is_open_and_stands_on_the_ground():
    scene, _ = drawn(dict(kind="trellis", z=[2.6, 2.8], out_m=3.0, every_m=1.0, posts=3),
                     lambda x, y: -0.4)
    beams, posts = corners(scene, "soffit"), corners(scene, "metal")
    assert beams[:, 1].min() == pytest.approx(-3.0) and beams[:, 2].max() == pytest.approx(2.8)
    assert posts[:, 2].min() == pytest.approx(-0.6)
    down = sum(np.abs(np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])[:, 2]).sum()
               for v, f in (m.arrays() for m in scene.parts.values())) / 4
    assert down < 0.35 * 20 * 3                         # most of the sky is still there


def test_a_rail_follows_a_ramp():
    scene, _ = drawn(dict(kind="rail", z=[0, 0.95], out_m=1.5, bar_m=0.2),
                     lambda x, y: x * 0.08)
    v = corners(scene)
    for x in (0.0, 20.0):
        near = v[np.abs(v[:, 0] - x) < 0.03]
        assert near[:, 2].max() == pytest.approx(0.95 + 0.08 * x, abs=0.02)
    assert v[:, 1].min() == pytest.approx(-1.525, abs=0.01)
    assert facing(scene, "metal", (0, -1, 0)) == pytest.approx(0, abs=1e-6)     # closed all round


def test_steps_come_down_from_a_landing():
    scene, _ = drawn(dict(kind="steps", s=[2, 6], z=[-0.6, 0.0], out_m=3.0, deep_m=1.5, count=4))
    v = corners(scene, "step")
    tops = sorted({round(z, 2) for z in v[:, 2]} - {-0.9})
    assert tops == [-0.45, -0.3, -0.15, 0.0]
    assert v[np.isclose(v[:, 2], 0.0)][:, 1].min() == pytest.approx(-1.5)
    assert v[np.isclose(v[:, 2], -0.45)][:, 1].min() == pytest.approx(-3.0)


def test_a_skylight_is_a_ridge_behind_the_wall():
    scene, _ = drawn(dict(kind="skylight", s=[3, 6], z=[4.0, 4.8], out_m=-2.0, deep_m=1.6))
    v = corners(scene, "glass")
    assert (v[:, 1].min(), v[:, 1].max()) == pytest.approx((2.0, 3.6))
    assert v[v[:, 2] > 4.7][:, 1] == pytest.approx(2.8)
    assert facing(scene, "glass", (0, 0, 1)) == pytest.approx(3 * 1.6)


def test_what_a_part_needs_is_asked_for():
    for part, word in ((dict(kind="arch", z=[0, 3]), "wide_m"),
                       (dict(kind="steps", z=[0, 1], out_m=2), "count"),
                       (dict(kind="arch", z=[0, 3], at=[2], wide_m=1, fill="paper"), "filled")):
        assert word in fronts.check(dict(line=SOUTH, parts=[part]))
