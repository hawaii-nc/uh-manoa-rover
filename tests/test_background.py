"""What a building nobody has looked up is drawn with (`buildgen._Generic`)."""

from dataclasses import replace

import numpy as np
from shapely.geometry import box

from campus_rover.buildgen import generate_building
from campus_rover.massing import box_massing
from campus_rover.meshkit import Scene
from campus_rover.style import background_style, unverified_style


def built(style, w=30.0, d=20.0, high=13.0):
    scene = Scene()
    info = generate_building(scene, "buildings/x", box_massing(box(0, 0, w, d), 0.0, high), style)
    parts = {(cls, material): mesh for (_, cls, material), mesh in scene.parts.items()
             if mesh.verts}
    return info, parts


def triangles(parts):
    return sum(len(mesh.arrays()[1]) for mesh in parts.values())


def test_unverified_has_an_edge_and_floor_lines_but_no_facade():
    info, parts = built(unverified_style("x"))
    assert info["windows"] == 0 and not any(c in ("window", "door") for c, _ in parts)
    out = np.vstack([mesh.arrays()[0] for mesh in parts.values()])
    assert -0.2 < out[:, 0].min() < -0.05 and 30.05 < out[:, 0].max() < 30.2   # cap, floor lines


def test_background_windows_are_one_pane_each_in_a_surround_and_repeat_by_id():
    info, parts = built(background_style("cch_1", area_m2=600.0, height_m=13.0))
    glass = next(m for (c, n), m in parts.items() if n.startswith("glass"))
    frame = next(m for (c, n), m in parts.items() if n.startswith("frame"))
    assert info["windows"] > 0
    assert len(glass.arrays()[1]) == 2 * info["windows"]
    assert len(frame.arrays()[1]) == 10 * info["windows"]
    assert not any(n.startswith("blind") for _, n in parts)
    again = built(background_style("cch_1", area_m2=600.0, height_m=13.0))
    assert triangles(again[1]) == triangles(parts)


def test_beyond_the_campus_a_floor_is_one_strip_of_glass():
    near = background_style("cch_2", area_m2=600.0, height_m=13.0)
    info, parts = built(replace(near, generic="far"))
    assert triangles(parts) < 0.5 * triangles(built(near)[1])
    assert info["windows"] == 4 * info["floors"]
    assert not any(n.startswith("frame") for _, n in parts)
