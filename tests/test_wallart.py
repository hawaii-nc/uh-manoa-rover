import numpy as np

from campus_rover import fronts, wallart
from campus_rover.meshkit import Scene

COLORS = {"glass": "#334455", "trim": "#998877", "wall": "#aaaaaa", "frame": "#444444"}
LINE = [0.0, 0.0, 8.0, 0.0]                    # outside is south (to the right of +E)
PARTS = [
    {"kind": "mural", "s": [0, 4], "z": [1, 4], "colors": ["#c8763a", "#e8dcc0"], "cells": 200},
    {"kind": "stained", "z": [3, 13], "bay_m": 0.55, "rows": 14, "colors": ["#2244aa", "#aa2222"]},
    {"kind": "relief", "s": [1, 3], "z": [3, 8], "count": 10, "out_m": 0.2},
    {"kind": "boards", "s": [0, 7], "z": [1, 2.5], "count": 3, "colors": ["#88bbee", "#ffffff"]},
    {"kind": "strips", "z": [0, 0], "out_m": 12, "color": "#2c2c2e"},
]


def _draw(part):
    scene = Scene()
    fronts.build(scene, "buildings/x", 0.0, [{"line": LINE, "keep": True, "parts": [part]}],
                 COLORS, lambda x, y: 0.5)
    points = [m.arrays()[0] for m in scene.parts.values()]
    return scene, np.concatenate(points)


def test_sheet_accepts_each_kind_and_refuses_a_mural_without_colors():
    assert fronts.check({"line": LINE, "keep": True, "parts": PARTS}) is None
    bad = {"line": LINE, "parts": [{"kind": "mural", "z": [0, 2]}]}
    assert "colors" in fronts.check(bad)


def test_each_kind_is_small_outside_the_wall_and_repeatable():
    for part in PARTS:
        scene, points = _draw(part)
        assert 0 < scene.stats()["triangles"] <= 600, part["kind"]
        assert points[:, 1].max() <= 1e-6, part["kind"]        # never behind the wall
        assert np.allclose(points, _draw(part)[1])
        assert len(part.get("colors", [])) <= wallart.MAX_COLORS


def test_strips_lie_on_the_ground_as_walkway():
    scene, points = _draw(PARTS[-1])
    assert np.allclose(points[:, 2], 0.53)
    assert set(scene.stats()["by_class"]) == {"walkway"}
    assert points[:, 1].min() > -12.3
