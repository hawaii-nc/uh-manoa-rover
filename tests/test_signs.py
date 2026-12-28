"""Lettering on walls (signs.py), on synthetic walls."""

from pathlib import Path

import numpy as np
import pytest
import yaml

from campus_rover import signs
from campus_rover.meshkit import Scene

# a wall running east: its outward side is south, and a reader there has east to the right
SPEC = {"text": "L", "line": [10.0, 5.0, 14.0, 5.0], "z": 3.0, "high_m": 0.5,
        "out_m": 0.06, "deep_m": 0.02}


def _letters(**over):
    scene = Scene()
    assert signs.build(scene, "buildings/x", 100.0, [{**SPEC, **over}]) == 1
    (key, mesh), = [(k, m) for k, m in scene.parts.items() if k[2].startswith("sign_e8")]
    assert key[1] == "building"
    return mesh.arrays()


def _front(verts, faces):
    """Triangles of the face a reader sees, with their normals."""
    tri = verts[faces]
    front = tri[np.isclose(tri[:, :, 1], 5.0 - 0.08).all(axis=1)]
    return front, np.cross(front[:, 1] - front[:, 0], front[:, 2] - front[:, 0])


def test_place_size_and_centring():
    verts, faces = _letters()
    lo, hi = verts.min(axis=0), verts.max(axis=0)
    assert (lo[0] + hi[0]) / 2 == pytest.approx(12.0, abs=0.01)
    assert hi[2] - lo[2] == pytest.approx(0.5, abs=0.015)
    assert (lo[2] + hi[2]) / 2 == pytest.approx(103.0, abs=0.01)
    assert (lo[1], hi[1]) == pytest.approx((4.92, 4.94))     # out from the wall, to the south
    front, normal = _front(verts, faces)
    assert len(front) and (normal[:, 1] < 0).all()


def test_reads_the_right_way_round():
    front, _ = _front(*_letters())
    mid = front.mean(axis=1)
    low, high = mid[:, 2] < 102.9, mid[:, 2] > 103.1
    pts = front.reshape(-1, 3)
    # an L: the stem is on the left (west), the foot reaches right at the bottom only
    assert pts[pts[:, 2] > 103.0, 0].max() < 12.0 < pts[pts[:, 2] < 102.9, 0].max()
    assert low.any() and high.any()


def test_sides_face_out_of_the_letter():
    verts, faces = _letters()
    tri = verts[faces]
    # a closed prism without its back: its front area equals what the sides' normals enclose
    normal = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]) / 2
    centred = tri.mean(axis=1) - [12.0, 4.94, 103.0]         # about the back plane
    volume = (centred * normal).sum() / 3
    front, n = _front(verts, faces)
    assert volume == pytest.approx(np.linalg.norm(n, axis=1).sum() / 2 * 0.02, rel=0.02)


def test_o_keeps_its_hole():
    shape, = signs.outlines("O")
    assert len(shape.interiors) == 1
    front, _ = _front(*_letters(text="O"))
    mid = front.mean(axis=1)
    assert np.hypot(mid[:, 0] - 12.0, mid[:, 2] - 103.0).min() > 0.08


def test_board_and_triangle_budget():
    scene = Scene()
    spec = {**SPEC, "text": "2555 DOLE STREET", "high_m": 0.18, "board": "#2b3a4a",
            "board_m": [2.2, 0.35]}
    assert signs.build(scene, "buildings/x", 0.0, [spec, {**spec, "text": "  "}]) == 1
    assert scene.stats()["triangles"] < 1500
    board, = [m for k, m in scene.parts.items() if k[2].startswith("sign_board")]
    verts, _ = board.arrays()
    assert np.ptp(verts, axis=0) == pytest.approx((2.2, 0.06, 0.35))
    assert verts[:, 1].max() == pytest.approx(5.0)           # from the wall outward


@pytest.mark.parametrize("name", sorted(signs.EMBLEMS))
def test_emblem_is_its_size_and_cheap(name):
    scene = Scene()
    spec = {k: v for k, v in SPEC.items() if k != "text"}
    assert signs.build(scene, "buildings/x", 0.0, [{**spec, "emblem": name, "high_m": 1.4}]) == 1
    verts = np.vstack([m.arrays()[0] for m in scene.parts.values()])
    assert np.ptp(verts[:, 2]) == pytest.approx(1.4, abs=0.03)
    assert np.ptp(verts[:, 0]) == pytest.approx(1.4, abs=0.03)
    assert scene.stats()["triangles"] < (3000 if name == "marine_sciences" else 900)


def test_words_under_an_emblem():
    scene = Scene()
    signs.build(scene, "buildings/x", 0.0, [{**SPEC, "text": "CAMPUS", "emblem": "campus_center",
                                             "high_m": 1.0}])
    verts = np.vstack([m.arrays()[0] for m in scene.parts.values()])
    assert verts[:, 2].max() == pytest.approx(3.5, abs=0.01)
    assert verts[:, 2].min() < 3.0 - 0.6


def test_spaced_vertical_serif_and_frame():
    plain, spaced = signs.outlines("HI"), signs.outlines("HI", None, 0.5)
    width = [max(p.bounds[2] for p in s) - min(p.bounds[0] for p in s) for s in (plain, spaced)]
    assert width[1] > width[0] + 0.45
    serif, = signs.outlines("I", "serif")
    assert len(serif.exterior.coords) > len(signs.outlines("I")[0].exterior.coords)
    verts, _ = _letters(text="LL", vertical=True)
    assert np.ptp(verts[:, 2]) > 1.0 > np.ptp(verts[:, 0])
    scene = Scene()
    signs.build(scene, "buildings/x", 0.0,
                [{**SPEC, "board": "#000000", "board_m": [2.0, 0.8], "frame": "#806040"}])
    frame, = [m for k, m in scene.parts.items() if k[2].startswith("sign_board_806040")]
    assert np.ptp(frame.arrays()[0][:, 0]) == pytest.approx(2.06)


@pytest.mark.parametrize("sheet", sorted(Path("sites/uh_manoa/buildings").glob("*.yaml")),
                         ids=lambda p: p.stem)
def test_every_sheet_sign_draws(sheet):
    specs = (yaml.safe_load(sheet.read_text()) or {}).get("signs") or []
    assert signs.build(Scene(), "buildings/x", 0.0, specs) == len(specs)
