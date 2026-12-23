"""The moving crowd and traffic in the USD stage, on a two-joint person made here."""

import io
import json
import math
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

pytest.importorskip("pxr")

from pxr import Usd, UsdGeom, UsdPhysics, UsdSkel  # noqa: E402

from campus_rover import living, motion, rigs, usd_living  # noqa: E402

IDENTITY = [0.0, 0.0, 0.0, 1.0]
ORIGIN = (1000.0, 2000.0, 10.0)
PACE = 1.0               # metres the clip's foot travels in its 1 s cycle


def _jpeg() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (16, 16), (90, 100, 130)).save(out, "JPEG")
    return out.getvalue()


@pytest.fixture
def assets(tmp_path):
    """One person: a 'foot' that slides back at PACE while the body stays put, as a clip
    walking on the spot does."""
    folder = tmp_path / "assets" / living.RIGS
    folder.mkdir(parents=True)
    skel = rigs.Skeleton(np.array([[0, 0.9, 0], [0, 1.2, 0], [0, 1.5, 0]]), [-1, 0, 1],
                         ("pelvis", "spine2", "neck"))
    tri = {"verts": np.array([[0.0, 0, 0], [0, 1.7, 0.1], [0, 1.7, -0.1]]),
           "normals": np.tile([1.0, 0, 0], (3, 1)), "tris": np.array([[0, 1, 2]]),
           "uv": np.zeros((1, 3, 2)), "joints": np.zeros((3, 4), int),
           "share": np.tile([1.0, 0, 0, 0], (3, 1))}
    t = np.linspace(0, 1, 11)
    walk = {"t": t, "q": np.tile(IDENTITY, (11, 3, 1)),
            "p": np.c_[PACE * (0.5 - t), np.full(11, 0.9), np.zeros(11)]}
    still = {"t": t, "q": np.tile(IDENTITY, (11, 3, 1)), "p": np.tile([0, 0.9, 0], (11, 1))}
    rigs.write_glb(folder / "person_one.glb", "one", skel, {"near": tri, "far": tri},
                   {"walk_a": walk, "stand_a": still}, _jpeg())
    (folder / "rigs.json").write_text(json.dumps(
        {"clips": {"walk_a": {"seconds": 1.0, "m_per_s": PACE, "hip_m": 0.9}},
         "avatars": {"one": {"clips": {}}}}))
    return folder.parent


def crowd():
    at = [[1000.0, 2000.0, 10.0], [1008.0, 2000.0, 10.0]]
    walker = {"who": "walking", "act": "walk", "rig": "one", "yaw": 0.0, "xyz": at[0],
              "pts": at, "speed": 1.3, "at": 2.0, "gap": 3.0}
    stander = {"who": "person", "act": "stand", "rig": "one", "yaw": 1.0,
               "xyz": [1004.0, 2003.0, 10.0]}
    far = {**stander, "xyz": [1004.0, 2500.0, 10.0]}
    car = {"act": "car", "model": "m0", "kind": "sedan", "t": [0.0, 10.0], "loop": 14.0,
           "at": 1.0, "roll": [0.0, 0.0], "pts": [[1000.0, 2010.0, 10.0],
                                                  [1060.0, 2010.0, 10.0]]}
    return [walker, stander, far, car]


def stage_of(tmp_path, assets, **more):
    path = tmp_path / "out" / "world.usdc"
    path.parent.mkdir()
    stage = Usd.Stage.CreateNew(str(path))
    stage.SetDefaultPrim(stage.DefinePrim("/World", "Xform"))
    stage.GetRootLayer().Save()
    report = usd_living.add_living(path, crowd(), ORIGIN, assets,
                                   [[(1000.0, 2000.0), (1008.0, 2000.0)]], seconds=20.0, **more)
    return Usd.Stage.Open(str(path)), report


def skinned(prim, code):
    root = UsdSkel.Root(prim.GetChild("Look").GetChild("Skin"))
    cache = UsdSkel.Cache()
    cache.Populate(root, Usd.PrimAllPrimsPredicate)
    binding = cache.ComputeSkelBindings(root, Usd.PrimAllPrimsPredicate)[0]
    turns = cache.GetSkelQuery(binding.GetSkeleton()).ComputeSkinningTransforms(code)
    target = binding.GetSkinningTargets()[0]
    mesh = UsdGeom.Mesh(target.GetPrim())
    points = mesh.GetPointsAttr().Get()
    assert target.ComputeSkinnedPoints(turns, points, code)
    place = np.array(UsdGeom.Xformable(mesh).ComputeLocalToWorldTransform(code))
    return np.array(points) @ place[:3, :3] + place[3, :3]


@pytest.mark.parametrize("mode", usd_living.CLIP_MODES)
def test_walkers_are_where_the_page_has_them_and_their_feet_hold(tmp_path, assets, mode):
    stage, report = stage_of(tmp_path, assets, mode=mode)
    assert (report["animated"], report["still"], report["vehicles"]) == (2, 1, 1)
    assert stage.GetTimeCodesPerSecond() == usd_living.FPS
    walker = stage.GetPrimAtPath("/World/living/People/p0000")
    track = {k: crowd()[0][k] for k in ("speed", "at", "gap")}
    track["pts"] = np.array(crowd()[0]["pts"]) - ORIGIN
    held, hidden = [], 0
    for code in range(0, 600, 3):
        want = motion.where(track, code / usd_living.FPS)
        shown = UsdGeom.Imageable(walker).ComputeVisibility(code) != "invisible"
        assert shown == (want is not None)
        if want is None:
            hidden += 1
            z = UsdGeom.Xformable(walker).ComputeLocalToWorldTransform(code)[3][2]
            assert z < -50                                  # its collider is out of reach
            continue
        got = UsdGeom.Xformable(walker).ComputeLocalToWorldTransform(code).ExtractTranslation()
        assert np.allclose(got, want[:3], atol=1e-3)
        held.append((code, skinned(walker, code)[0]))
    assert hidden
    # Between two looks a tenth of a second apart the foot stands, except as a new step starts.
    moved = [np.linalg.norm(b[:2] - a[:2]) for (i, a), (j, b) in zip(held, held[1:], strict=False)
             if j - i == 3]
    assert np.mean(np.array(moved) < 0.005) > 0.8          # the clip really loops all along


def test_the_randomiser_thins_the_moving_crowd_and_brings_it_back(tmp_path, assets):
    import importlib.util
    import random
    from datetime import datetime

    path = Path(usd_living.__file__).parent / "isaac_scripts" / "randomize.py"
    spec = importlib.util.spec_from_file_location("campus_randomize", path)
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    stage, _ = stage_of(tmp_path, assets)
    people = stage.GetPrimAtPath("/World/living/People")
    everybody = len(people.GetChildren())
    site = {"latitude": 21.3, "longitude": -157.8, "utc_offset_h": -10}
    for share in (0.0, 0.5, 1.0):
        random.seed(2)
        said = script.apply(stage, {"when": datetime(2026, 3, 21, 10, 30), "overcast": False,
                                    "wet": False, "wear": 0.0, "people_share": share}, site)
        here = len(people.GetChildren())
        assert said["people_shown"] == here and said["people_hidden"] == everybody - here
        assert here == {0.0: 0, 1.0: everybody}.get(share, here)


def test_people_and_cars_can_be_bumped_into(tmp_path, assets):
    stage, _ = stage_of(tmp_path, assets)
    walker = stage.GetPrimAtPath("/World/living/People/p0000")
    assert UsdPhysics.RigidBodyAPI(walker).GetKinematicEnabledAttr().Get()
    capsule = UsdGeom.Capsule(walker.GetChild("Collider"))
    assert capsule.GetRadiusAttr().Get() == usd_living.CAPSULE_R
    tall = capsule.GetHeightAttr().Get() + 2 * usd_living.CAPSULE_R
    assert 1.6 < tall < 1.8 and capsule.GetPrim().HasAPI(UsdPhysics.CollisionAPI)
    assert walker.GetAttribute("campus:traversability").Get() == "dynamic"
    # beyond the limit: the same person, standing still and shared
    far = stage.GetPrimAtPath("/World/living/People/p0002")
    assert far.GetChild("Look").GetChild("Body").IsInstance()
    assert far.GetChild("Collider").HasAPI(UsdPhysics.CollisionAPI)
    car = stage.GetPrimAtPath("/World/living/Cars/c000")
    assert car.GetChild("Collider").HasAPI(UsdPhysics.CollisionAPI)
    # 60 m in 10 s, 1 s into its loop at time 0: 6 m along, then 6 m/s
    for t, x in ((0.0, 6.0), (5.0, 36.0)):
        got = UsdGeom.Xformable(car).ComputeLocalToWorldTransform(t * usd_living.FPS)
        assert got.ExtractTranslation()[0] == pytest.approx(x, abs=0.1)
    assert UsdGeom.Imageable(car).ComputeVisibility(11 * usd_living.FPS) == "invisible"
    spin = car.GetChild("w0").GetAttribute("xformOp:rotateY")
    turned = spin.Get(2 * usd_living.FPS) - spin.Get(usd_living.FPS)
    assert math.radians(turned) * car.GetChild("w0").GetAttribute(
        "xformOp:translate").Get()[2] == pytest.approx(6.0, abs=0.1)     # rolls, no skid


def test_a_limit_of_nobody_still_draws_everybody(tmp_path, assets):
    _, report = stage_of(tmp_path, assets, limit=0)
    assert (report["animated"], report["still"]) == (0, 3)


def test_without_rigged_people_nothing_is_added(tmp_path):
    path = tmp_path / "world.usdc"
    assert usd_living.add_living(path, [], ORIGIN, tmp_path) is None
    assert usd_living.add_living(path, [], ORIGIN, None) is None
    assert not path.with_name("living.usdc").exists()


def test_clip_times_jump_back_at_the_end_of_each_loop():
    times = usd_living.loop_times(0.5, 0.25, 30.0, 4.0)
    assert times == [(0.0, 7.5), (1.5, 30.0), (1.5, 0.0), (3.5, 30.0), (3.5, 0.0), (4.0, 7.5)]


def test_both_ways_of_playing_a_clip_give_the_same_pose(tmp_path, assets):
    poses = []
    for mode in usd_living.CLIP_MODES:
        (tmp_path / mode).mkdir()
        stage, _ = stage_of(tmp_path / mode, assets, mode=mode)
        walker = stage.GetPrimAtPath("/World/living/People/p0000")
        shown = [c for c in range(0, 600, 7)
                 if UsdGeom.Imageable(walker).ComputeVisibility(c) != "invisible"]
        poses.append(np.array([skinned(walker, c) for c in shown]))
    off = np.linalg.norm(poses[0] - poses[1], axis=2)
    assert np.median(off) < 1e-3


def test_animals_move_and_only_chickens_and_cats_can_be_hit(tmp_path, assets):
    hen = {"id": 0, "seed": 5, "sp": "hen", "act": "forage",
           "stops": [[1002.0, 2001.0, 10.0, 1.5, 0]]}
    egret = {"id": 1, "seed": 9, "sp": "egret", "act": "cross", "a": [900.0, 2000.0, 40.0],
             "b": [1100.0, 2000.0, 40.0], "speed": 8.0, "gap": 100.0}
    path = tmp_path / "world.usdc"
    stage = Usd.Stage.CreateNew(str(path))
    stage.SetDefaultPrim(stage.DefinePrim("/World", "Xform"))
    stage.GetRootLayer().Save()
    report = usd_living.add_living(path, [{"act": "animal", "animal": a} for a in (hen, egret)],
                                   ORIGIN, tmp_path, seconds=30.0)
    assert report["animals"] == 2
    stage = Usd.Stage.Open(str(path))
    bird = stage.GetPrimAtPath("/World/living/Animals/n000")
    assert bird.GetChild("Collider").HasAPI(UsdPhysics.CollisionAPI)
    assert UsdPhysics.RigidBodyAPI(bird).GetKinematicEnabledAttr().Get()
    for t in (0.0, 12.3):
        want = usd_living.animal_state(hen, t, {"cls": "chicken", "length": 0.42})
        got = UsdGeom.Xformable(bird).ComputeLocalToWorldTransform(t * usd_living.FPS)
        assert np.allclose(got.ExtractTranslation(),
                           np.subtract([want["x"], want["y"], want["z"]], ORIGIN), atol=0.06)
    flyer = stage.GetPrimAtPath("/World/living/Animals/n001")
    assert not flyer.GetChild("Collider")
    assert flyer.GetAttribute("campus:traversability").Get() == "dynamic"
    assert flyer.GetChild("Tilt").GetChild("wing_l").GetAttribute(
        "xformOp:rotateX").GetNumTimeSamples() > 100


def test_clothes_are_dyed_and_a_bag_hangs_on_the_back(assets):
    rig = usd_living.read_rig(assets / living.RIGS / "person_one.glb")
    variants = usd_living.dyes("one", rig)
    assert len(variants) == usd_living.DYES + 1 and variants[0] == (None, None)
    assert usd_living.dyes("male_adult_18", rig) == [(None, None)]
    pictures = usd_living.photographs("one", rig, variants)
    assert Image.open(io.BytesIO(pictures[1])).size == (usd_living.TEXTURE_PX,) * 2
    points, faces = usd_living.backpack(rig)
    assert points[:, 0].min() < -0.1 and faces.max() < len(points)
