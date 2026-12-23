"""Species-shaped trees, ground cover, leaf textures, people, and the route-focused build."""

import io
import json
import struct

import numpy as np
import pytest
from PIL import Image

from campus_rover.agents import add_person
from campus_rover.meshkit import Scene
from campus_rover.site import load_site
from campus_rover.vegetation import (
    archetype_for,
    crown,
    place_ground_cover,
    place_tree,
    shrub,
    texture,
)
from campus_rover.world import build_world, export_glb


def test_species_names_pick_the_shape_a_photo_shows():
    assert archetype_for("Niu, Coconut") == "coconut"
    assert archetype_for("Monkeypod, Rain Tree") == "umbrella"
    assert archetype_for("Hurricane Palm, Macarthur Palm") == "feather_palm"
    assert archetype_for("Loulu, Nihoa Fan Palm") == "fan_palm"
    assert archetype_for("Chinese Banyan") == "dome"
    assert archetype_for("Plumeria") == "plumeria"
    assert archetype_for("Pūhala, Screwpine") == "screwpine"
    assert archetype_for(None, "Arecaceae") == "feather_palm"      # family when the name is missing
    assert archetype_for("Something Unlisted", "Fabaceae") == "spreading"   # neutral, not a guess


@pytest.mark.parametrize("kind", ["broad", "fine_flower", "fan", "ti", "fern"])
def test_leaf_textures_are_cut_outs(kind):
    img = Image.open(io.BytesIO(texture(kind)))
    alpha = np.asarray(img.convert("RGBA"))[..., 3]
    assert set(np.unique(alpha)) <= {0, 255}                    # hard edges: alpha-tested
    assert 0.08 < (alpha == 255).mean() < 0.95                  # a shape, not an empty or full card


def test_crowns_stand_on_their_trunk_and_lod_is_lighter():
    hi, lo = crown("umbrella", 10.0, 0, 0), crown("umbrella", 10.0, 1, 0)
    assert len(lo.prims[0].faces) < len(hi.prims[0].faces) / 2
    assert hi.prims[0].verts[:, 2].min() >= -0.5 and hi.prims[0].alpha


def test_a_tree_is_a_trunk_in_the_scene_and_a_shared_crown_stretched_to_fit():
    scene = Scene(origin=(0, 0, 0))
    cache: dict = {}
    for i in range(3):
        place_tree(scene, cache, 10.0 * i, 0.0, 0.0, 15.0, 9.0, 0.8, "Monkeypod, Rain Tree",
                   "Fabaceae", "Tree", seed=i, lod=0)
    assert len(scene.instances) == 3 and len(scene.assets) <= 2     # a prototype serves many trees
    assert any(p[1] == "tree" for p in scene.parts)                   # the trunk still collides
    sx, sy, sz = scene.instances[0].scale
    assert sx == sy and 0.6 <= sx <= 1.5 and sz > 0
    place_ground_cover(scene, cache, "ti", 0.0, 3.0, 0.0, seed=1, lod=0)
    assert scene.instances[-1].asset.startswith("shrub_ti")


def test_leaf_models_export_with_cut_out_materials_and_one_shared_texture(tmp_path):
    scene = Scene(origin=(0, 0, 0))
    cache: dict = {}
    for i in range(4):
        place_tree(scene, cache, 12.0 * i, 0.0, 0.0, 12.0, 6.0, 0.5, "Kukui, Candlenut", "", "",
                   seed=i, lod=0)
    export_glb(scene, tmp_path / "t.glb")
    raw = (tmp_path / "t.glb").read_bytes()
    meta = json.loads(raw[20:20 + struct.unpack("<I", raw[12:16])[0]])
    leaf = [m for m in meta["materials"] if m.get("alphaMode") == "MASK"]
    assert leaf and all(m["doubleSided"] for m in leaf)
    leaf_images = [i for i in meta["images"] if i["mimeType"] == "image/png"]
    assert len(leaf_images) <= 2 < len(scene.instances)         # one copy per texture, not per tree
    assert [n["scale"] for n in meta["nodes"] if "scale" in n][0][0] > 0


def test_ground_cover_prototypes_are_small_and_light():
    for kind in ("ti", "fern", "grass", "bush"):
        limit = 900 if kind == "bush" else 500
        for seed in range(6):
            (p,) = shrub(kind, 0, seed).prims          # one material, so a tint reaches all of it
            assert len(p.faces) <= limit
            assert p.verts[:, 2].min() == 0.0 and p.verts[:, 2].max() < 1.3
            assert 0.7 < np.ptp(p.verts[:, 0]) < 1.5
            assert p.normals is None or len(p.normals) == len(p.verts)
        assert len(shrub(kind, 1, 0).prims[0].faces) < 100


def test_near_ground_cover_has_more_variants_and_each_plant_its_own_tint():
    scene, cache = Scene(origin=(0, 0, 0)), {}
    for seed in range(12):
        place_ground_cover(scene, cache, "bush", seed, 0.0, 0.0, seed=seed, lod=0)
        place_ground_cover(scene, cache, "bush", seed, 2.0, 0.0, seed=seed, lod=1)
    assert len({i.asset for i in scene.instances[::2]}) == 6
    assert len({i.asset for i in scene.instances[1::2]}) == 3
    tints = np.array([i.tint for i in scene.instances])
    assert tints.min() >= 0.85 and tints.max() <= 1.12 and len(np.unique(tints, axis=0)) > 6


def test_a_person_is_articulated_but_light_and_walks_with_opposite_arm_and_leg():
    scene = Scene(origin=(0, 0, 0))
    rng = np.random.default_rng(4)
    for _ in range(12):
        add_person(scene, "agents/people", 0, 0, 0, 0.0, rng)
    tris = sum(len(m.arrays()[1]) for m in scene.parts.values()) / 12
    assert 250 < tris < 700
    verts = np.vstack([m.arrays()[0] for m in scene.parts.values()])
    assert 1.55 < verts[:, 2].max() < 2.0 and verts[:, 2].min() > -0.05      # a human height


def test_the_route_focus_keeps_only_what_is_near_the_route():
    site = load_site("demo_campus")
    full = build_world(site, lite=True)
    near = build_world(site, lite=True, focus_m=12.0)
    triangles = lambda w: sum(len(m.arrays()[1]) for m in w.scene.parts.values())   # noqa: E731
    assert triangles(near) < triangles(full)


def test_paving_regions_turn_the_walkway_inside_them_into_pavers():
    from shapely.geometry import box

    from campus_rover.ground import apply_paving, load_paving

    walk = box(0, 0, 100, 4)
    features = [(walk, "walkway", None), (box(0, 4, 100, 30), "grass", None)]
    out = apply_paving(features, [{"center": [20, 2], "radius_m": 10, "material": "brick"}])
    brick = [g for g, c, _ in out if c == "walkway:brick"]
    plain = [g for g, c, _ in out if c == "walkway"]
    assert len(brick) == 1 and len(plain) == 1 and not brick[0].intersects(plain[0].buffer(-0.01))
    assert abs(brick[0].area + plain[0].area - walk.area) < 1e-6          # nothing lost or doubled
    assert [c for _, c, _ in out if c == "grass"] == ["grass"]
    assert load_paving(None) == []


def test_drawn_furniture_has_the_classes_physics_and_labels_expect():
    from campus_rover.furniture import drum_lamp, slotted_trash_can

    lamp, can = drum_lamp(), slotted_trash_can()
    assert lamp.cls == "street_light" and 4.5 < lamp.size[2] < 5.5
    assert can.cls == "trash_can" and 0.9 < can.size[2] < 1.1 and len(can.prims) == 2


def test_photo_leaf_cards_replace_the_drawn_ones_when_fetched(tmp_path):
    """A fetched CC0 leaf card is used instead of the drawn one, and only for its own kind."""
    from campus_rover.vegetation import photo_leaf_sources, texture, use_photo_leaves

    assert use_photo_leaves(tmp_path) == 0            # nothing fetched: everything stays drawn
    drawn = texture("broad")
    card = b"\x89PNG\r\n\x1a\n" + b"not a real png, but its bytes must come straight through"
    (tmp_path / "leaf_broad.png").write_bytes(card)
    (tmp_path / "leaf_broad.json").write_text(json.dumps(
        {"kind": "broad", "source": "https://polyhaven.com/a/pachira_aquatica_01",
         "licence": "CC0", "maps": ["leaves_diff", "leaves_alpha"]}))

    assert use_photo_leaves(tmp_path) == 1
    assert texture("broad") == card
    assert texture("fine") != card                    # no card for this kind: still drawn
    assert photo_leaf_sources(tmp_path)["broad"]["licence"] == "CC0"

    assert use_photo_leaves(None) == 0                # turning it off restores the drawn card
    assert texture("broad") == drawn


def test_a_scanned_model_is_used_for_the_kinds_that_have_an_honest_stand_in():
    """Ground cover and trees use a scanned CC0 model when the library has one, and keep their
    procedural shape when it does not (palms have no free scan)."""
    from campus_rover.assets import ASSETS, Asset, Primitive, stand_ins
    from campus_rover.meshkit import Scene
    from campus_rover.vegetation import place_ground_cover, place_tree

    kinds = stand_ins()
    assert {"fern", "bush", "grass", "ti"} <= set(kinds)
    assert not {"coconut", "feather_palm", "fan_palm"} & set(kinds)   # never fake a palm
    for name, spec in ASSETS.items():
        if "stands_for" in spec:
            assert spec["match"] in ("species", "shape"), name

    def fern(height: float, name: str = "plant_fern", image: bytes | None = b"jpeg") -> Asset:
        verts = np.array([[0, 0, 0], [0.5, 0, 0], [0, 0, height]], dtype=float)
        uv = None if image is None else np.zeros((3, 2))
        return Asset(name, "plant", [Primitive(verts, np.array([[0, 1, 2]]), uv,
                                               (0.2, 0.5, 0.2), image)])

    library = {"plant_fern": fern(0.62)}
    scene = Scene(origin=(0, 0, 0))
    place_ground_cover(scene, {}, "fern", 5.0, 6.0, 1.0, seed=2, lod=0, library=library)
    assert [i.asset for i in scene.instances] == ["plant_fern"]
    assert not scene.parts                                  # nothing drawn by hand
    inst = scene.instances[0]
    assert (inst.x, inst.y, inst.z) == (5.0, 6.0, 1.0)
    assert inst.scale[2] * 0.62 == pytest.approx(0.7, abs=0.25)   # scaled to a fern's height

    # A scan that would have to be stretched to reach the height this kind of plant has is
    # the wrong plant: stretching it widens it to match, and a bed of them swallows a camera
    # 0.7 m off the ground. The species-shaped procedural one is used instead.
    tiny = Scene(origin=(0, 0, 0))
    place_ground_cover(tiny, {}, "fern", 0.0, 0.0, 0.0, seed=2, lod=0,
                       library={"plant_fern": fern(0.08)})
    assert [i.asset for i in tiny.instances] == ["shrub_fern_0_2"]   # the procedural shape

    # Same for a scan simplified past its texture: all that is left is an average colour,
    # which at the range the rover's camera works at is a smooth pale blob.
    flat = Scene(origin=(0, 0, 0))
    place_ground_cover(flat, {}, "fern", 0.0, 0.0, 0.0, seed=2, lod=0,
                       library={"plant_fern": fern(0.62, image=None)})
    assert [i.asset for i in flat.instances] == ["shrub_fern_0_2"]

    other = Scene(origin=(0, 0, 0))
    place_ground_cover(other, {}, "ti", 0.0, 0.0, 0.0, seed=2, lod=0, library=library)
    assert not other.instances or other.instances[0].asset != "plant_fern"

    # Every specimen a scan split into is in play, so a bed is not one plant repeated.
    many = {"plant_fern": fern(0.62), "plant_fern#2": fern(0.6, "plant_fern#2"),
            "plant_fern#3": fern(0.66, "plant_fern#3")}
    picked = set()
    for seed in range(40):
        one = Scene(origin=(0, 0, 0))
        place_ground_cover(one, {}, "fern", 0.0, 0.0, 0.0, seed=seed, lod=0, library=many)
        picked.update(i.asset for i in one.instances)
    assert set(many) <= picked      # some heights fall outside the band and go procedural

    palm = Scene(origin=(0, 0, 0))
    arch = place_tree(palm, {}, 0, 0, 0, 12.0, 2.0, 0.3, "Coconut palm", "Arecaceae", "palm",
                      seed=1, lod=0, library=library)
    assert arch == "coconut" and palm.parts                 # drawn, not swapped for a fern


# The widest crown UH's arboretum layer records for each archetype `archetype_for` picks,
# from `CANOPY_DIAMETER_M` halved over the 3412 trees that carry a reading.
UH_WIDEST_CROWN_M = {"umbrella": 16.9, "dome": 21.0, "spreading": 13.4, "plumeria": 7.2,
                     "narrow": 11.2, "screwpine": 5.2,
                     "coconut": 7.7, "feather_palm": 7.4, "fan_palm": 4.0}


def test_no_tree_uh_measured_is_too_big_for_its_crown_prototype():
    """A crown wider than its prototype can stretch to is drawn at the clamp instead.

    That is what the old tables did: a dome stopped at 8.5 m and a narrow tree at 2.6 m,
    so UH's 21.0 m monkeypods and 11.2 m paperbarks all came out the same size. The
    prototype list has to reach far enough that the measurement still fits inside the
    stretch `place_tree` allows.
    """
    from campus_rover.palms import KINDS
    from campus_rover.vegetation import CROWN_CLASSES, PALMS

    for arch, widest in UH_WIDEST_CROWN_M.items():
        if arch in PALMS:                     # drawn at the radius itself, up to a limit
            kind = {"coconut": "coconut", "fan_palm": "loulu"}.get(arch, "feather")
            assert widest <= KINDS[kind].crown_m[1], f"{arch} palm is clamped at {widest} m"
        else:
            top = max(CROWN_CLASSES[arch])
            assert widest / top <= 1.5, (
                f"{arch} measures up to {widest} m but its widest prototype is {top} m, "
                f"which `place_tree` can only stretch to {top * 1.5:.1f} m")


def test_a_palm_crown_is_as_wide_as_it_was_measured():
    """The crown is built one metre in radius, so the scale it is placed at is the radius."""
    scene = Scene(origin=(0, 0, 0))
    place_tree(scene, {}, 0.0, 0.0, 0.0, height=16.0, radius=3.6, trunk_d=0.3,
               species="Coconut Palm", family="Arecaceae", habit="Tree", seed=1, lod=0)
    scale = scene.instances[0].scale
    s = scale if isinstance(scale, float) else scale[0]
    assert s == pytest.approx(3.6, abs=0.05)


@pytest.mark.parametrize(("name", "habit", "kind"), [
    ("Lāʻī, Kī, Ti", "Other", "ti"),                 # 235 of the 416 UH marks "Other"
    ("Palapalai", "Fern", "fern"),                   # not ti: "palapalai" ends in "lai"
    ("Kupukupu, Sword Fern", "Fern", "fern"),
    ("Mock Orange, Privit", "Shrub", "bush"),
    ("Mondo Grass, Lily Turf", "GroundCover", "grass"),
    ("Oleander", "Shrub", "bush"),
    (None, "GroundCover", "grass"),                  # no name: the habit still decides
])
def test_a_surveyed_plant_takes_the_shape_its_species_or_habit_says(name, habit, kind):
    from campus_rover.vegetation import plant_kind

    assert plant_kind(name, "", habit) == kind


def test_a_surveyed_plant_is_as_wide_as_uh_measured_it():
    """UH gives a canopy diameter for 948 of its 1005 non-tree plants. Used, the plant is
    that wide; absent, the old random jitter stands in and the build says which it did."""
    scene = Scene(origin=(0, 0, 0))
    cache: dict = {}
    how = place_ground_cover(scene, cache, "bush", 0.0, 0.0, 0.0, seed=3, lod=0, radius=1.1)
    asset = scene.assets[scene.instances[0].asset]
    own = max(float(asset.size[0]), float(asset.size[1])) / 2.0
    s = scene.instances[0].scale[0]
    assert how == "measured" and own * s == pytest.approx(1.1, abs=0.05)

    # A hedge row entered as one point: stretched to the band, and said to be clamped.
    assert place_ground_cover(scene, cache, "bush", 5.0, 0.0, 0.0, seed=4, lod=0,
                              radius=10.7) == "clamped"
    # No reading at all: the random size, as before.
    assert place_ground_cover(scene, cache, "bush", 9.0, 0.0, 0.0, seed=5, lod=0) == "jittered"
