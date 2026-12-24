"""The drawn paving tiles, and the regions that lay them."""
import numpy as np
import pytest
from shapely.geometry import box

from campus_rover import pavers
from campus_rover.ground import CLASSES, apply_paving, load_ground_colors


@pytest.mark.parametrize("name", list(pavers.TILES))
def test_a_tile_repeats_without_a_seam(name):
    """Across the edge of the tile the picture changes no more than it does inside."""
    tile, size = pavers.TILES[name](256)
    grey = tile if tile.ndim == 2 else tile.mean(axis=2)
    inside = np.abs(np.diff(grey, axis=1)).mean(axis=0)
    across = np.abs(grey[:, 0] - grey[:, -1]).mean()
    assert across <= inside.max() * 1.2
    assert 1.0 < size < 3.0


def test_the_stones_together_add_no_hue():
    tile, _ = pavers.slate(256)
    assert np.allclose(tile.mean(axis=(0, 1)), 1.0, atol=1e-6)
    assert np.ptp(tile, axis=2).max() > 0.2            # and yet each has its own


def test_a_brick_is_twice_as_long_as_wide_and_dark_joints_part_them():
    tile, size = pavers.herringbone(512)
    joint = (tile < 0.5).mean()
    assert 0.06 < joint < 0.22                         # 7 mm round a 20 x 10 cm brick: a tenth
    assert size == pytest.approx(12 * 0.1 * 2 ** 0.5)


def test_the_committed_tiles_are_the_ones_drawn_here(tmp_path):
    from PIL import Image

    from campus_rover.world import TEXTURE_DIR, texture_info

    sizes = pavers.write(tmp_path)
    info = texture_info()
    for name, size in sizes.items():
        assert info[name]["tile_m"] == pytest.approx(size)
        a = np.asarray(Image.open(tmp_path / f"{name}.jpg").convert("L"), float)
        b = np.asarray(Image.open(TEXTURE_DIR / f"{name}.jpg").convert("L"), float)
        assert np.abs(a - b).mean() < 2.0, name


def test_one_region_lays_its_paving_on_every_surface_it_names():
    features = [(box(0, 0, 10, 4), "walkway", None), (box(0, 4, 10, 8), "building_slab", None),
                (box(0, 8, 10, 12), "grass", None)]
    out = apply_paving(features, [{"polygon": [(2, 0), (6, 0), (6, 12), (2, 12)],
                                   "class": ["walkway", "building_slab"],
                                   "material": "herringbone"}])
    area = {}
    for g, cls, _ in out:
        area[cls] = area.get(cls, 0) + g.area
    assert area == pytest.approx({"walkway": 24, "walkway:herringbone": 16, "building_slab": 24,
                                  "building_slab:herringbone": 16, "grass": 40})


def test_a_material_has_one_colour_whatever_it_lies_on(tmp_path):
    path = tmp_path / "paving.yaml"
    path.write_text('colors:\n  any:slate: {hex: "#958D82", sources: [a photograph]}\n'
                    '  stairs:slate: {hex: "#807060", sources: [another]}\n')
    colors = load_ground_colors(path)
    assert colors["walkway:slate"] == colors["building_slab:slate"] == "#958D82"
    assert colors["stairs:slate"] == "#807060"
    assert CLASSES["stairs:slate"][2] == "stairs"      # drawn as steps all the same
    path.write_text('colors:\n  any:marble: {hex: "#FFFFFF", sources: [none]}\n')
    with pytest.raises(ValueError, match="marble"):
        load_ground_colors(path)


def test_every_region_of_a_site_names_its_photographs_and_a_known_material():
    from pathlib import Path

    import yaml

    for file in Path(__file__).parents[1].glob("sites/*/paving.yaml"):
        assert "e+0" not in file.read_text()       # written with `%g`, a northing loses its metres
        for r in yaml.safe_load(file.read_text())["regions"]:
            on = r.get("class", "walkway")
            for cls in [on] if isinstance(on, str) else on:
                assert f"{cls}:{r['material']}" in CLASSES, r["name"]
            assert r["sources"], r["name"]


def test_a_ring_is_laid_as_a_ring_and_the_paving_round_it_takes_the_rest():
    whole = box(0, 0, 10, 10)
    ring = dict(center=[5, 5], radius_m=2.0, inner_m=1.0, material="brick_brown")
    round_it = dict(polygon=[[0, 0], [10, 0], [10, 10], [0, 10]], material="aggregate_tan")
    got = {c: g.area for g, c, _ in apply_paving([(whole, "walkway", None)], [ring, round_it])}
    assert got["walkway:brick_brown"] == pytest.approx(np.pi * 3, rel=0.02)
    assert sum(got.values()) == pytest.approx(100, rel=1e-3) and set(got) == {
        "walkway:brick_brown", "walkway:aggregate_tan"}
