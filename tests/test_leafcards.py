"""Leaf cards made of a scan's texture sheet, and the grass along the routes."""

import io
import math

import numpy as np
import pytest
from PIL import Image, ImageDraw
from shapely.geometry import LineString, Point, box

from campus_rover import leafcards, turf, vegetation
from campus_rover.meshkit import Scene

GREEN, BARK, SCRAP = (70, 110, 40, 255), (120, 96, 60, 255), (240, 240, 240, 255)


def sheet():
    """Three leaves, a strip of bark, a white scrap and a leaf the edge cuts, as on a scan's."""
    img = Image.new("RGBA", (400, 400), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for x in (40, 130, 220):
        d.ellipse([x, 40, x + 50, 180], fill=GREEN)
    d.rectangle([20, 230, 300, 260], fill=BARK)
    d.rectangle([330, 40, 380, 120], fill=SCRAP)
    d.ellipse([360, 250, 430, 380], fill=GREEN)
    return img


def png(img) -> bytes:
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


def opened(data):
    return np.asarray(Image.open(io.BytesIO(data)).convert("RGBA"))


def test_only_the_whole_leaves_are_cut_out():
    leaves = leafcards.leaves_in(np.asarray(sheet()))
    assert len(leaves) == 3
    assert all(p.shape[:2] == pytest.approx((141, 51), abs=3) for p in leaves)


def test_a_spray_is_leaves_of_the_right_size_and_nothing_else():
    card = opened(leafcards.card("fine", png(sheet())))
    on = card[..., 3] > 0
    assert 0.3 < on.mean() < 0.7                             # a bough, not a plate
    r, g, b = (card[..., k][on].astype(int) for k in range(3))
    assert (g > r).mean() > 0.97, "the bark stayed on the sheet"
    assert not ((r > 200) & (b > 200)).any(), "and so did the scrap"
    assert not on[:3].any() and not on[:, :3].any()          # no leaf is cut by the card's edge
    # the clear part carries the leaves' colour, so a far tree has no black edge
    assert card[~on][:, 1].min() > 40


def test_every_sheet_ends_up_about_as_bright():
    def light(rgb):
        img = np.zeros((8, 8, 4), np.uint8)
        img[2:6, 2:6] = (*rgb, 255)
        v = leafcards.even_light(img)[3, 3, :3] / 255.0
        return float(((v + 0.055) / 1.055) ** 2.4 @ (0.2126, 0.7152, 0.0722))

    dark, bright = light((40, 70, 25)), light((150, 165, 90))
    assert 0.08 < dark < leafcards.LEAF_LIGHT < bright < 0.17


def test_a_plant_drawn_leaf_by_leaf_gets_one_leaf():
    card = opened(leafcards.card("ti", png(sheet())))
    on = card[..., 3] > 0
    assert card.shape[:2] == (512, 256) and on.mean() > 0.6
    assert on[5:-5].any(axis=1).all()                        # it stands the whole height
    blade = opened(leafcards.card("strap", png(sheet())))[..., 3] > 0
    wide = blade.sum(axis=1)
    assert wide[10] < 0.4 * wide[-10]                        # a point at the top, a foot below


def test_a_sheet_without_a_leaf_leaves_the_card_to_be_drawn(tmp_path):
    bare = Image.new("RGBA", (200, 200), (0, 0, 0, 0))
    ImageDraw.Draw(bare).rectangle([20, 20, 180, 60], fill=BARK)
    assert leafcards.card("fine", png(bare)) is None
    drawn = vegetation.texture("fine")
    (tmp_path / "leaf_fine.png").write_bytes(png(bare))
    vegetation.use_photo_leaves(tmp_path)
    assert vegetation.texture("fine") == drawn
    vegetation.use_photo_leaves(None)


def test_a_small_tree_has_small_boughs_and_a_crown_is_lit_as_one_mass():
    small, big = (vegetation.crown("spreading", r, 0, 0).prims[0] for r in (2.0, 11.0))

    def widest(p):
        first = p.verts[p.faces[:4].ravel()]
        return np.ptp(first, axis=0).max()

    assert widest(small) < 1.7 < widest(big)
    n = small.normals
    assert np.allclose(np.linalg.norm(n, axis=1), 1.0)
    side = small.verts[:, 0] > 1.0
    assert n[side, 0].mean() > 0.4 and n[~side & (small.verts[:, 0] < -1.0), 0].mean() < -0.4


# ------------------------------------------------------------------------------- the grass


ROUTE = LineString([(0, 0), (30, 0)])
LAWNS = [box(0, 1, 14, 9), box(14, 1, 30, 9)]                # one lawn, surveyed in two pieces


def test_grass_stands_on_the_lawn_and_only_near_the_route():
    spots = turf.lay(LAWNS, ROUTE, taken=[box(5, 1, 8, 3)])
    lawn = box(0, 1, 30, 9).difference(box(5, 1, 8, 3)).buffer(0.05)
    assert all(lawn.covers(Point(x, y)) for _, x, y, _, _ in spots)
    assert all(ROUTE.distance(Point(x, y)) <= turf.REACH_M + 0.3 for _, x, y, _, _ in spots)
    strips = [s for s in spots if s[0] == "strip"]
    assert not any(abs(x - 14) < 0.3 and 1.5 < y < 4 for _, x, y, _, _ in strips), "a seam"
    assert sum(abs(y - 1) < 0.05 for _, _, y, _, _ in strips) >= 48       # the path's edge
    for _, x, y, a, _ in strips:                             # each runs with the lawn to its left
        assert lawn.covers(Point(x - 0.06 * math.sin(a), y + 0.06 * math.cos(a)))


def test_a_strip_keeps_to_its_lawn_but_for_the_lean_of_its_blades():
    p = turf.patch("strip", 1, (0.1, 0.2, 0.05), 72).prims[0]
    foot = p.verts[:, 2] < 0
    assert p.verts[foot, 1].min() > 0
    assert p.verts[~foot, 1].min() > -0.03
    assert p.verts[:, 2].max() < 0.06
    assert p.normals[:, 2].min() > 0.8                       # lit like the ground it stands on


def ground(slope=0.0):
    """A scene with the lawns' ground in it, rising to the north."""
    scene = Scene()
    scene.material("ground_grass", (0.2, 0.3, 0.1))
    scene.mesh("ground", "grass", "ground_grass").add(
        [(x, y, 3.0 + slope * y) for x, y in ((0, 0.98), (30, 0.98), (30, 9), (0, 9))],
        [(0, 1, 2), (0, 2, 3)])
    return scene


def test_grass_lies_along_the_ground_that_is_drawn():
    scene = ground(slope=0.1)
    turf.add_turf(scene, LAWNS, ROUTE, (0.18, 0.2, 0.044))
    for i in scene.instances:
        assert i.z == pytest.approx(3.0 + 0.1 * i.y, abs=0.002)
        w, *v = i.turn()
        v = np.array(v)

        def turned(p, w=w, v=v):
            t = 2 * np.cross(v, p)
            return np.asarray(p) + w * t + np.cross(v, t)

        for p in ((0.2, 0.0, 0.0), (0.0, 0.25, 0.0)):         # the patch's own ground stays on it
            q = turned(p)
            assert q[2] == pytest.approx(0.1 * q[1], abs=1e-3)
        flat = turned((1.0, 0.0, 0.0))
        assert math.remainder(math.atan2(flat[1], flat[0]) - i.yaw, math.tau) == pytest.approx(
            0.0, abs=0.01)


def test_grass_is_labelled_grass_and_takes_the_lawns_colour():
    scene = ground()
    lawn = (0.18, 0.2, 0.044)
    report = turf.add_turf(scene, LAWNS, ROUTE, lawn,
                           tint=lambda x, y: np.full((len(x), 3), 0.8))
    assert report["patches"] == len(scene.instances) > 100 and report["guess"]
    assert {scene.assets[i.asset].cls for i in scene.instances} == {"grass"}
    assert all(i.z == 3.0 for i in scene.instances)
    xy = np.array([(i.x, i.y) for i in scene.instances]).T      # the tint, in the lawn's patches
    assert np.allclose([i.tint for i in scene.instances], 0.8 * turf.lawn_patches(*xy), atol=0.02)
    leaf = next(iter(scene.assets.values())).prims[0]
    img = opened(leaf.image) / 255.0
    img = img[:int(0.65 * len(img))]                         # the part of a blade one sees
    seen = (((img[..., :3][img[..., 3] > 0.5] + 0.055) / 1.055) ** 2.4).mean(axis=0) * leaf.color
    assert seen == pytest.approx(lawn, rel=0.12)
    assert turf.add_turf(ground(), LAWNS, LineString([(0, 90), (9, 90)]), lawn) == {"patches": 0}
    assert turf.add_turf(Scene(), LAWNS, ROUTE, lawn) == {"patches": 0}


def test_no_piece_of_furniture_has_two_sides_whose_light_cancels():
    """A thin sheet drawn from both sides needs points for each: the café umbrellas shared
    theirs, and came out black."""
    from campus_rover import furniture
    from campus_rover.world import gltf_normals

    for made in (furniture.cafe_set(), furniture.drum_lamp()):
        for p in made.prims:
            tri = p.verts[p.faces]
            n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
            area = np.linalg.norm(n, axis=1)
            big = area > 0.02
            seen = gltf_normals(p.verts, p.faces)
            seen = np.c_[seen[:, 0], -seen[:, 2], seen[:, 1]][p.faces[big]]
            along = (seen * (n[big] / area[big][:, None])[:, None]).sum(axis=2)
            assert (along.max(axis=1) > 0.3).all(), made.name


def test_parked_bicycles_are_six_shared_models_that_differ():
    from campus_rover.agents import PARKED_BIKES, parked_bicycle

    made = [parked_bicycle(n) for n in range(len(PARKED_BIKES))]
    assert len({a.name for a in made}) == 6 and {a.cls for a in made} == {"bicycle"}
    for a, (*_, stripped, _locked, _share) in zip(made, PARKED_BIKES, strict=True):
        v = np.concatenate([p.verts for p in a.prims])
        assert -0.06 < v[:, 2].min() < 0.03 and 0.85 < v[:, 2].max() < 1.2      # on the ground
        assert 1.35 < np.ptp(v[:, 0]) < 1.8 or stripped
