"""The rigged crowd (`rigs.py`), on made-up arrays: no Blender, no Rocketbox checkout."""

import json
import struct

import numpy as np

from campus_rover import rigs

IDENTITY = np.array([0.0, 0.0, 0.0, 1.0])


def turns_about_z(degrees) -> np.ndarray:
    """(frames,) or (frames, joints) angles -> quaternions."""
    a = np.radians(np.asarray(degrees, float)) / 2
    return np.stack([0 * a, 0 * a, np.sin(a), np.cos(a)], -1)


def test_clip_list_and_sex():
    assert len(rigs.CLIPS) == 20 and set(rigs.MADE).isdisjoint(rigs.CLIPS)
    assert rigs.sex_of("Female_Adult_01") == "f" and rigs.sex_of("Male_Adult_02") == "m"
    assert rigs.clip_file("f", "walk_c")[1] == "f_walk_neutral_04.max.fbx"
    assert rigs.clip_file("m", "walk_c")[1] == "m_walk_neutral_03.max.fbx"
    assert rigs.clip_file("m", "walk_a")[0] == rigs.TRAVEL
    assert rigs.clip_file("f", "sit_a")[0] == rigs.STATIC
    assert len(rigs.JOINTS) == 22 and len(set(rigs.JOINTS)) == 22


def test_quaternions_round_trip():
    for m in (rigs.rot("x", 170), rigs.rot("y", -95), rigs.rot("z", 33) @ rigs.rot("x", 120)):
        q = rigs.to_quat(m)
        skel = rigs.Skeleton(np.zeros((1, 3)), [-1], ("a",))
        assert np.allclose(skel.world(q[None, :])[0], m, atol=1e-9)


def test_find_cycle_takes_whole_cycles():
    period = 20
    t = np.arange(52)
    q = turns_about_z(np.stack([30 * np.sin(2 * np.pi * t / period),
                                20 * np.cos(2 * np.pi * t / period)], 1))
    _, found, error = rigs.find_cycle(q, 12, len(q) - 1)
    assert found == 2 * period and error < 0.1


def test_pick_segment_keeps_the_busy_part():
    fps = 30
    t = np.arange(40 * fps)
    q = turns_about_z(5 * np.sin(2 * np.pi * t / (fps * 3.5)))[:, None]
    busy = np.where((t > 20 * fps) & (t < 25 * fps), 1.0, 0.0)
    start, period, error = rigs.pick_segment(q, fps, busy)
    assert 6 * fps <= period <= 8 * fps and error < 1.0
    assert start <= 20 * fps and start + period >= 25 * fps
    assert rigs.pick_segment(q[:100], fps)[:2] == (0, 99)


def test_close_loop_ends_where_it_starts():
    q = turns_about_z(np.linspace(0, 8, 30))[:, None]
    pos = np.linspace([0, 1, 0], [0, 1.1, 0], 30)
    q2, p2 = rigs.close_loop(q, pos, 10)
    assert np.allclose(q2[-1], q2[0]) and np.allclose(p2[-1], p2[0])
    assert np.allclose(q2[:19], q[:19]) and rigs.angle_deg(q2[1:], q2[:-1]).max() < 2


def test_travel_is_removed_and_its_speed_kept():
    t = np.linspace(0, 1, 37)
    pos = np.stack([1.56 * t, 0.9 + 0.02 * np.sin(4 * np.pi * t),
                    0.03 * np.sin(2 * np.pi * t)], 1)
    still, speed = rigs.remove_travel(pos, 1.2)
    assert abs(speed - 1.3) < 1e-9
    assert np.abs(still[:, 0]).max() < 1e-9 and np.allclose(still[:, 1:], pos[:, 1:])


def test_dropped_bones_give_their_weight_to_the_kept_parent():
    names = ["root", "hand", "finger", "tip", "other"]
    parents = [-1, 0, 1, 2, 0]
    w = np.array([[0.1, 0.2, 0.3, 0.4, 0.0], [0.0, 0.0, 0.0, 0.0, 0.0]])
    joints, share = rigs.reduce_weights(w, names, parents, ["root", "hand", "other"])
    assert joints[0, 0] == 1 and np.isclose(share[0, 0], 0.9) and np.isclose(share[0].sum(), 1)
    assert share[1, 0] == 1 and joints[1, 0] == 0


def test_two_bone_reaches_and_bends_to_the_pole():
    mid, end = rigs.two_bone(np.zeros(3), np.array([0.0, -0.6, 0.0]), 0.4, 0.4,
                             np.array([1.0, 0, 0]))
    assert np.allclose(end, [0, -0.6, 0]) and mid[0] > 0.2
    assert np.isclose(np.linalg.norm(mid), 0.4) and np.isclose(np.linalg.norm(end - mid), 0.4)
    _, far = rigs.two_bone(np.zeros(3), np.array([2.0, 0, 0]), 0.4, 0.4, np.array([0, 1.0, 0]))
    assert np.isclose(np.linalg.norm(far), 0.8, atol=1e-3)


def test_sheet_uv_keeps_each_skin_in_its_tile():
    uv = np.array([[[0, 0], [1, 0], [1, 1]], [[0, 0], [1, 0], [1, 1]]], float)
    out = rigs.sheet_uv(uv, np.array([0, 1])) * rigs.TEXTURE_PX
    assert out[0, :, 1].max() < 320 < out[1, :, 1].min() and out[1, :, 0].max() < 256


def test_glb_holds_the_skeleton_both_meshes_and_the_clip(tmp_path):
    skel = rigs.Skeleton(np.array([[0, 1.0, 0], [0, 1.4, 0]]), [-1, 0], ("pelvis", "spine"))
    tri = {"verts": np.array([[0, 0, 0], [0, 1, 0], [0, 1, 1.0]]),
           "normals": np.tile([1.0, 0, 0], (3, 1)), "tris": np.array([[0, 1, 2]]),
           "uv": np.zeros((1, 3, 2)), "joints": np.tile([0, 1, 0, 0], (3, 1)),
           "share": np.tile([0.6, 0.4, 0, 0], (3, 1))}
    q = np.stack([np.tile(IDENTITY, (3, 1)), turns_about_z([0, 30, 0])], 1)
    clip = {"t": np.array([0, 0.5, 1.0]), "q": q, "p": np.tile([0, 1.0, 0], (3, 1))}
    path = tmp_path / "a.glb"
    rigs.write_glb(path, "person_x", skel, {"near": tri, "far": tri}, {"walk_a": clip}, b"jpg")
    raw = path.read_bytes()
    assert raw[:4] == b"glTF" and struct.unpack("<I", raw[8:12])[0] == len(raw)
    doc = json.loads(raw[20:20 + struct.unpack("<I", raw[12:16])[0]])
    assert [m["name"] for m in doc["meshes"]] == ["near", "far"]
    assert doc["materials"][0]["name"] == "person_x"
    assert [n["name"] for n in doc["nodes"]] == ["pelvis", "spine", "near", "far"]
    anim = doc["animations"][0]
    # the pelvis never turns, so it has no rotation track; its place is always given
    assert sorted((c["target"]["node"], c["target"]["path"]) for c in anim["channels"]) == [
        (0, "translation"), (1, "rotation")]
    for a in doc["accessors"]:
        assert a["bufferView"] < len(doc["bufferViews"])


def entry(speed: float, sit: float = 0.6) -> dict:
    facts = lambda v, h: {"seconds": 1.2, "m_per_s": v, "hip_m": h,  # noqa: E731
                          "loop_error": 0.1}
    return {"file": "person_a.glb", "sex": "f",
            "clips": {"walk_a": facts(speed, 0.9), "sit_a": facts(0.0, sit),
                      "ride": facts(0.0, 1.0)}}


def test_manifest_records_only_what_differs_and_loads(tmp_path):
    data = rigs.manifest({"a": entry(1.20), "b": entry(1.21), "c": entry(0.97)})
    assert data["licence"] == "MIT" and data["clips"]["ride"]["made"]
    assert data["clips"]["walk_a"]["m_per_s"] == 1.2
    assert data["avatars"]["a"]["clips"] == {} and data["avatars"]["b"]["clips"] == {}
    assert data["avatars"]["c"]["clips"] == {"walk_a": {"m_per_s": 0.97}}
    assert rigs.clip_info(data, "c", "walk_a")["m_per_s"] == 0.97
    assert rigs.expand(data)["c"]["clips"]["walk_a"]["m_per_s"] == 0.97

    assert rigs.load(tmp_path) is None
    folder = tmp_path / "rigged"
    folder.mkdir()
    data["avatars"]["b"]["file"] = "gone.glb"
    (folder / "rigs.json").write_text(json.dumps(data))
    (folder / "person_a.glb").write_bytes(b"x")
    assert sorted(rigs.load(tmp_path)["avatars"]) == ["a", "c"]
