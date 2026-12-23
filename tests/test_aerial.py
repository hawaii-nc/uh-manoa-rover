"""The aerial photograph: lining it up, clearing the air, roofs and ground taken from it."""

import io
import json
import struct

import numpy as np
import pytest
from PIL import Image
from shapely.geometry import box

from campus_rover import aerial
from campus_rover.meshkit import Scene
from campus_rover.world import ROOF_PHOTO, export_glb, export_usd, photograph_roofs

RES = 0.6


def photo(size=(120.0, 90.0), paint=(), base=(70, 90, 60), noise=4, nir=None):
    """A picture of flat ground, with `(polygon box, colour)` painted on it. x0 = 0, y1 = 90."""
    rng = np.random.default_rng(3)
    cols, rows = int(size[0] / RES), int(size[1] / RES)
    img = np.full((rows, cols, 3), base, float) + rng.normal(0, noise, (rows, cols, 1))
    for (x0, y0, x1, y1), color in paint:
        img[int((size[1] - y1) / RES):int((size[1] - y0) / RES),
            int(x0 / RES):int(x1 / RES)] = color
    return np.clip(img, 0, 255).astype(np.uint8)


def test_colour_goes_to_light_and_back():
    v = np.arange(256, dtype=np.uint8)
    assert (aerial.to_srgb(aerial.to_linear(v)) == v).all()


def test_haze_comes_off_and_a_white_roof_is_neutral():
    img = photo(paint=[((10, 10, 40, 40), (205, 212, 220)), ((50, 10, 70, 40), (30, 45, 62))],
                noise=0)
    lin = aerial.clear_air(img)
    white, dark = lin[-30, 30], lin[-30, 100]
    assert white == pytest.approx([aerial.WHITE_ROOF] * 3, abs=0.01)
    assert dark.max() < 0.02                     # what haze added to black is gone


def test_the_lean_is_fitted_and_undone():
    rng = np.random.default_rng(1)
    xy = rng.uniform(-400, 400, (40, 2))
    h = rng.uniform(5, 35, 40)
    dx = 0.8 + 0.05 * h * xy[:, 0] / 1000
    dy = -0.12 * h
    rows = np.c_[h, dx, dy, xy]
    rows[3, 1] += 9.0                            # one roof that matched the wrong edge
    lean = aerial.fit_lean(rows, (0.0, 0.0))
    a = aerial.Aerial(photo(), 0.0, 90.0, RES, lean)
    x, y = a.on_photo(200.0, 100.0, 20.0)
    assert (x, y) == pytest.approx((200 + 0.8 + 0.2, 100 - 2.4), abs=0.1)
    assert aerial.fit_lean(rows[:3], (0, 0))["north"] == [0.0] * 4       # too few to say


def test_a_roof_finds_its_own_edges_on_the_picture():
    img = photo(paint=[((31.2, 28.2, 61.2, 48.0), (200, 200, 195))])     # 1.2 m E, 1.8 m S
    t = np.linspace(0, 1, 60)[:, None]
    c = np.array([(30, 30), (60, 30), (60, 49.8), (30, 49.8), (30, 30)], float)
    pts = np.vstack([a + t * (b - a) for a, b in zip(c[:-1], c[1:], strict=True)])
    dx, dy, clear = aerial.displaced(aerial.roof_edges(img), 0.0, 90.0, RES, pts, 12.0)
    assert dx == pytest.approx(1.2, abs=0.61) and dy == pytest.approx(-1.8, abs=0.61)
    assert clear > 1.5


def test_a_shadow_on_a_roof_is_lifted_and_a_dark_patch_is_not():
    roof = np.full((40, 60, 3), (0.5, 0.48, 0.45), np.float32)
    roof[5:15, 5:20] = (0.05, 0.07, 0.10)        # shade: lit by the blue sky
    roof[25:35, 30:50] = (0.12, 0.10, 0.08)      # old tar: dark and warm
    out = aerial.in_the_sun(roof, np.ones((40, 60), bool))
    assert out[10, 12] == pytest.approx([0.5, 0.48, 0.45], abs=0.05)
    assert out[30, 40] == pytest.approx([0.12, 0.10, 0.08], abs=0.02)


def test_leaves_over_a_roof_give_way_to_the_roof_beside_them():
    img = photo(paint=[((20, 20, 60, 50), (190, 188, 180)), ((20, 20, 30, 30), (40, 70, 35))])
    nir = np.full(img.shape[:2], 60, np.uint8)
    rows = slice(int((90 - 30) / RES), int((90 - 20) / RES))
    nir[rows, int(20 / RES):int(30 / RES)] = 170
    a = aerial.Aerial(img, 0.0, 90.0, RES, nir=nir)
    pic = a.roof_photo((20, 20, 60, 50), lambda x, y: np.zeros(np.shape(x)),
                       [(box(20, 20, 60, 50), 5.0)])
    import io

    from PIL import Image

    got = np.asarray(Image.open(io.BytesIO(pic.jpeg)))
    u, v = pic.uv([(25, 25, 5.0)])[0]
    seen = got[int((1 - v) * got.shape[0]), int(u * got.shape[1])]
    assert seen.min() > 150                      # roof, not leaf
    assert int(seen[1]) - int(seen[0]) < 12


def test_ground_takes_how_a_spot_differs_and_ignores_what_the_camera_could_not_see():
    img = photo(paint=[((60, 0, 120, 90), (100, 100, 60)),          # the dry half of the lawn
                       ((10, 60, 30, 80), (15, 25, 12))])           # a tree over the green half
    a = aerial.Aerial(img, 0.0, 90.0, RES)

    def tall(x, y):
        return np.where((x > 10) & (x < 30) & (y > 60) & (y < 80), 8.0, 0.0)

    tint = a.ground_tint([(box(0, 0, 120, 90), "grass", None),
                          (box(5, 5, 8, 8), "curb", None)], tall)
    assert tint("curb") is None and tint("asphalt") is None          # too little of it to say
    green, dry, under = tint("grass")(np.array([20.0, 90.0, 20.0]), np.array([20.0, 40.0, 70.0]))
    assert dry[0] / green[0] > 1.5                                   # redder and brighter
    assert under == pytest.approx(green, abs=0.12)                   # not a black hole


def two_roofs():
    scene = Scene(origin=(60.0, 45.0, 10.0))
    grey = scene.color_material("roof", "#8c8c88", texture="gravel", tint=True)
    for name, x in (("buildings/a", 20.0), ("buildings/b", 70.0)):
        scene.mesh(name, "roof", grey).quad((x, 20, 15), (x + 30, 20, 15), (x + 30, 50, 15),
                                            (x, 50, 15))
        scene.mesh(name, "building", scene.color_material("wall", "#cccccc")).box(
            (x + 15, 35, 10), (30, 30, 5))
    return scene


class Level:
    def ground_z(self, x, y):
        return np.full(np.shape(x), 10.0) if np.ndim(x) else 10.0


def test_the_sun_of_the_photograph_comes_off_a_sloped_roof():
    # eight hipped roofs, each its own colour, under a sun in the south-east at 40 degrees
    sun = {"azimuth": 130, "elevation": 40, "sun_over_sky": 4}
    a = aerial.Aerial(np.full((200, 200, 3), 120, np.uint8), 0.0, 200 * RES, RES)
    a.linear = np.full((200, 200, 3), 0.2, np.float32)
    tris, normals, owner = [], [], []
    for i in range(8):
        cx, cy = 14 + 26 * (i % 4), 20 + 40 * (i // 4)
        ring = [(cx - 9, cy - 9), (cx + 9, cy - 9), (cx + 9, cy + 9), (cx - 9, cy + 9)]
        for p, q in zip(ring, ring[1:] + ring[:1], strict=True):
            t = np.array([(*p, 4.0), (*q, 4.0), (cx, cy, 8.5)])
            n = np.cross(t[1] - t[0], t[2] - t[0])
            tris.append(t)
            normals.append(n / np.linalg.norm(n))
            owner.append(f"roof {i}")
            r, c = np.mgrid[:200, :200]
            x, y = (c + 0.5) * RES, 200 * RES - (r + 0.5) * RES
            inside = np.all([(b[0] - o[0]) * (y - o[1]) - (b[1] - o[1]) * (x - o[0]) >= 0
                             for o, b in zip(t, np.roll(t, -1, axis=0), strict=True)], axis=0)
            a.linear[inside] = (0.03 + 0.01 * i) * float(aerial.lit(normals[-1], sun))
    tris, normals = np.array(tris), np.array(normals)
    got = aerial.read_sun(a, tris, normals, owner)
    assert (got["azimuth"], got["elevation"], got["sun_over_sky"]) == (130, 40, 4)
    assert got["misfit"][1] < 0.1 * got["misfit"][0]
    gain = aerial.lit([[0, 0, 1]], got) / aerial.lit(normals, got)
    pic = a.roof_photo((0, 0, 110, 90), lambda x, y: 0.0, light=list(zip(tris, gain, strict=True)))
    im = np.asarray(Image.open(io.BytesIO(pic.jpeg)).convert("L")).astype(float)
    middle = [t.mean(axis=0) for t in tris[:4]]
    tones = [im[int((pic.y1 - y) / pic.h * im.shape[0]), int((x - pic.x0) / pic.w * im.shape[1])]
             for x, y, _ in middle]
    assert max(tones) - min(tones) < 6          # one roof, one colour, on all four sides
    # roofs that differ for some other reason are left as they are
    a.linear[:] = np.random.default_rng(1).uniform(0.1, 0.4, a.linear.shape)
    assert aerial.read_sun(a, tris, normals, owner) is None
    assert aerial.read_sun(a, tris[:8], normals[:8], owner[:8]) is None


def test_roofs_wear_their_photograph_in_both_exports(tmp_path):
    pytest.importorskip("pxr")
    from pxr import Usd, UsdGeom, UsdShade

    scene = two_roofs()
    a = aerial.Aerial(photo(paint=[((20, 20, 50, 50), (200, 90, 60))]), 0.0, 90.0, RES)
    assert photograph_roofs(scene, a, Level(), {"buildings/a": box(20, 20, 50, 50)}) == 1
    assert ("buildings/a", "roof", ROOF_PHOTO) in scene.parts
    assert any(k[0] == "buildings/b" and k[2] != ROOF_PHOTO for k in scene.parts)
    export_glb(scene, tmp_path / "t.glb")
    raw = (tmp_path / "t.glb").read_bytes()
    doc = json.loads(raw[20:20 + struct.unpack("<I", raw[12:16])[0]])
    mat = next(m for m in doc["materials"] if m["name"] == ROOF_PHOTO)
    image = doc["textures"][mat["pbrMetallicRoughness"]["baseColorTexture"]["index"]]["source"]
    assert doc["images"][image]["name"] == ROOF_PHOTO
    export_usd(scene, tmp_path / "t.usda")
    stage = Usd.Stage.Open(str(tmp_path / "t.usda"))
    roof = [p for p in stage.Traverse() if p.IsA(UsdGeom.Mesh) and ROOF_PHOTO in str(
        UsdShade.MaterialBindingAPI(p).GetDirectBinding().GetMaterialPath())]
    st = np.array(UsdGeom.PrimvarsAPI(roof[0]).GetPrimvar("st").Get())
    assert 0 < st.min() and st.max() < 1          # inside the picture, not a repeating tile
    assert (tmp_path / "textures" / f"{ROOF_PHOTO}.jpg").exists()


def test_a_world_without_a_photograph_still_builds(tmp_path):
    assert aerial.Aerial.load(tmp_path) is None
    scene = two_roofs()
    a = aerial.Aerial(photo(), 0.0, 90.0, RES)
    assert photograph_roofs(scene, a, Level(), {}) == 0 and not scene.photos


def test_a_saved_photograph_comes_back_with_its_infrared(tmp_path):
    from PIL import Image

    img = np.dstack([photo(), np.full((150, 200), 99, np.uint8)])
    Image.fromarray(img).save(tmp_path / "aerial.png")
    lean = {"centre": [0, 0], "east": [1, 0, 0, 0], "north": [0, 0, 0, 0]}
    (tmp_path / "aerial.json").write_text(json.dumps(
        {"file": "aerial.png", "x0": 0, "y1": 90, "res": RES, "lean": lean, "date": "2022"}))
    a = aerial.Aerial.load(tmp_path)
    assert (a.rgb == img[..., :3]).all() and (a.nir == 99).all()
    assert a.on_photo(5.0, 5.0, 30.0) == (6.0, 5.0)
    assert a.covers(60, 45) and not a.covers(130, 45)


def test_a_window_is_read_out_of_a_tiled_picture(tmp_path):
    tifffile = pytest.importorskip("tifffile")
    rng = np.random.default_rng(0)
    whole = rng.integers(0, 255, (300, 400, 4), np.uint8)
    path = tmp_path / "t.tif"
    tags = [("ModelPixelScaleTag", 12, 3, (0.6, 0.6, 0.0), True),
            ("ModelTiepointTag", 12, 6, (0.0, 0.0, 0.0, 1000.0, 2000.0, 0.0), True)]
    tags = [({"ModelPixelScaleTag": 33550, "ModelTiepointTag": 33922}[t[0]], *t[1:])
            for t in tags]
    tifffile.imwrite(path, whole, tile=(128, 128), photometric="rgb", extratags=tags,
                     planarconfig="contig")
    with open(path, "rb") as fh:
        page = tifffile.TiffFile(fh).pages[0]
        part, x0, y1 = aerial.read_window(page, fh, 1060.0, 1880.0, 1120.0, 1970.0)
        assert aerial.read_window(page, fh, 0.0, 0.0, 10.0, 10.0) is None
    assert (x0, y1) == pytest.approx((1060.0, 1970.0))
    assert (part == whole[50:200, 100:200]).all()


def test_the_site_file_names_a_free_source():
    import yaml

    from campus_rover.site import load_site

    said = yaml.safe_load((load_site("uh_manoa").root / "aerial.yaml").read_text())
    assert "public domain" in said["licence"] and said["credit"] and said["tiles"]
    assert str(said["date"]) == "2022-01-27"
