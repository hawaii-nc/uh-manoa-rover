"""The rover's camera rig: the site's camera file against the CAD, where each camera stands and
looks, projection and depth tests, and what the simulation counts (all offline, synthetic)."""

import json
import math
from pathlib import Path

import numpy as np
import pytest

from campus_rover.dataset import CameraSpec
from campus_rover.rig import (
    Mount,
    camera_matrices,
    clear_line,
    mount_view,
    mounts,
    people_near,
    project,
    reach_bins,
    rover_frame,
    sector_of,
    summarise,
    unproject,
)

ROOT = Path(__file__).resolve().parents[1]
CAMERA = ROOT / "sites" / "uh_manoa" / "camera.yaml"


def test_the_sites_camera_file_is_the_rover_as_designed():
    """sites/uh_manoa/camera.yaml carries the four D435i where the CAD puts them."""
    cad = json.loads((ROOT / "hardware" / "rover_v6" / "checks.json").read_text())["cameras"]
    spec = CameraSpec.load(CAMERA)
    assert not spec.placeholder and spec.label
    assert [m.__dict__ for m in mounts(spec)] == [
        {k: (float(v) if k != "name" else v) for k, v in c.items()} for c in cad]
    assert spec.depth_hfov_deg == 87.0 and (spec.depth_width, spec.depth_height) == (848, 480)
    k = spec.intrinsics()        # the colour stream: 69 x 42 deg (Intel) at 640 x 360
    assert math.degrees(2 * math.atan(spec.height / 2 / k["fy"])) == pytest.approx(42, abs=0.6)


def test_the_corner_cameras_watch_the_sides():
    """A person 1.5 m out beside the middle of the rover is in a corner camera's depth field
    with the corners at 70 deg, as the user asked for side vision; at the old 30 deg it is not."""
    spec = CameraSpec.load(CAMERA)
    hf = spec.depth_hfov_deg
    aspect = spec.depth_width / spec.depth_height

    def seen_by(rig, point):
        out = []
        for m in rig:
            mats = camera_matrices(mount_view(0.0, 0.0, 0.0, m), 0.0, hf, aspect)
            nx, ny, d = project(np.array([point]), mats["view"], mats["proj"])
            if abs(nx[0]) <= 1 and abs(ny[0]) <= 1 and d[0] > 0.18:
                out.append(m.name)
        return out

    left_side, right_side = (-1.5 - 0.245, 0.7, 0.0), (1.5 + 0.245, 0.7, 0.0)  # hip high; faces -z
    assert seen_by(mounts(spec), left_side) == ["left"]
    assert seen_by(mounts(spec), right_side) == ["right"]
    at30 = [Mount(m.name, m.forward_m, m.left_m, m.height_m,
                  math.copysign(30, m.yaw_deg) if m.name in ("left", "right") else m.yaw_deg,
                  m.tilt_deg) for m in mounts(spec)]
    assert seen_by(at30, left_side) == [] and seen_by(at30, right_side) == []
    ahead = (0.0, 0.3, -1.2)                                      # in the path, 0.8 m out
    assert "front" in seen_by(mounts(spec), ahead)


def test_one_camera_without_a_rig_and_no_two_cameras_share_a_name():
    single = mounts(CameraSpec(height_m=0.6, tilt_deg=-5))
    assert single == [Mount("camera", 0.0, 0.0, 0.6, 0.0, -5)]
    with pytest.raises(ValueError, match="share a name"):
        mounts(CameraSpec(rig=[{"name": "a"}, {"name": "a"}]))


def test_a_camera_stands_where_its_mount_says_and_turns_with_the_rover():
    m = Mount("left", forward_m=0.3, left_m=0.2, height_m=0.45, yaw_deg=70, tilt_deg=-8)
    v = mount_view(10.0, 5.0, 0.0, m)                 # facing -z: forward is -z, left is -x
    assert (v["x"], v["z"]) == pytest.approx((9.8, 4.7))
    assert v["yaw"] == pytest.approx(math.radians(70)) and v["eye"] == 0.45
    assert v["pitch"] == pytest.approx(math.radians(-8))
    v = mount_view(0.0, 0.0, math.pi / 2, m)          # facing -x: forward is -x, left is +z
    assert (v["x"], v["z"]) == pytest.approx((-0.3, 0.2))
    fwd, left = rover_frame(np.array([[v["x"], 0.0, v["z"]]]), 0.0, 0.0, math.pi / 2)
    assert (fwd[0], left[0]) == pytest.approx((0.3, 0.2))


def test_depth_pixels_go_back_to_the_world_and_a_wall_hides_what_is_behind_it():
    view = mount_view(0.0, 0.0, 0.0, Mount("front", height_m=1.0))
    mats = camera_matrices(view, 0.0, 87.0, 424 / 240)
    depth = np.full((240, 424), 3.0)                  # a wall 3 m ahead, square to the camera
    pts = unproject(depth, mats["world"], mats["proj"], step=8)
    assert np.allclose(pts[:, 2], -3.0, atol=1e-6)    # every pixel lands on the wall plane
    nx, ny, d = project(pts, mats["view"], mats["proj"])
    assert np.allclose(d, 3.0) and np.all(np.abs(nx) <= 1) and np.all(np.abs(ny) <= 1)
    front, behind = np.array([[0.2, 1.0, -2.0]]), np.array([[0.2, 1.0, -4.0]])
    assert clear_line(front, depth, mats["view"], mats["proj"], 0.18, 6.0)[0]
    assert not clear_line(behind, depth, mats["view"], mats["proj"], 0.18, 6.0)[0]
    assert not clear_line(np.array([[0.0, 1.0, 2.0]]), depth, mats["view"], mats["proj"],
                          0.18, 6.0)[0]                # behind the camera
    sky = np.full((240, 424), np.nan)
    assert clear_line(behind, sky, mats["view"], mats["proj"], 0.18, 6.0)[0]


def test_reach_counts_directions_round_the_rover_in_its_own_frame():
    pts = np.array([[0.0, 0.1, -2.0],                 # 2 m ahead (rover faces -z)
                    [-1.0, 0.5, 0.0],                 # 1 m to the left
                    [0.0, 3.0, 2.0],                  # behind, but 3 m up: not counted
                    [6.0, 0.0, 0.0]])                 # right, 6 m out: past the radius
    bins = reach_bins(pts, 0.0, 0.0, 0.0, 0.0, radius=4.0)
    assert bins.sum() == 2
    assert bins[180 // 5] and bins[(90 + 180) // 5]   # bearing 0 and +90 (left)


def test_people_near_the_rover_and_the_summary_by_sector():
    agents = [["person", 0.0, 0.0, -2.0], ["car", 1.0, 0.0, 0.0], ["person", -1.0, 0.0, 0.0],
              ["person", 0.0, 0.0, 0.3], ["cyclist", 0.0, 0.0, 9.0]]
    near = people_near(agents, 0.0, 0.0, 0.0, 4.0, 0.8)
    assert [(p["kind"], p["bearing"]) for p in near] == [("person", 0.0), ("person", 90.0)]
    assert sector_of(0) == "ahead" and sector_of(-90) == "side" and sector_of(180) == "behind"
    bins = np.zeros(72, bool)
    stops = [{"people": [{**near[0], "seen_by": {"a": ["front"], "b": ["front"]}},
                         {**near[1], "seen_by": {"a": [], "b": ["left"]}}],
              "reach": {"a": {"4 m": bins}, "b": {"4 m": ~bins}}}]
    out = summarise(stops, ["a", "b"])
    assert out["a"]["people_seen_share"] == 0.5 and out["b"]["people_seen_share"] == 1.0
    assert out["a"]["by_sector"]["side"] == {"seen": 0, "of": 1, "share": 0.0}
    assert out["b"]["sightings_by_camera"] == {"front": 1, "left": 1}
    assert out["a"]["reach"]["4 m"]["mean_share"] == 0
    assert out["b"]["reach"]["4 m"]["mean_share"] == 1
    assert len(out["a"]["reach"]["4 m"]["never_seen_deg"]) == 72


def test_a_rig_is_drawn_and_driven_along_the_route_in_a_browser(tmp_path):
    """Two cameras on the demo campus: the dataset draws a frame from each, and sim-rig's run
    writes its summary, figure and pictures."""
    pytest.importorskip("playwright")
    from campus_rover.dataset import DatasetSpec, build_dataset
    from campus_rover.explorer import build_explorer
    from campus_rover.rig import simulate
    from campus_rover.site import load_site
    from campus_rover.world import build_world

    site = load_site("demo_campus")
    build_explorer(site, build_world(site, lite=True), tmp_path / "x", max_file_mb=64)
    cam = CameraSpec(width=160, height=90, hfov_deg=69, depth_hfov_deg=87, depth_width=212,
                     depth_height=120, rig=[
                         {"name": "front", "forward_m": 0.34, "height_m": 0.45, "tilt_deg": -8},
                         {"name": "left", "forward_m": 0.27, "left_m": 0.23, "height_m": 0.45,
                          "yaw_deg": 70, "tilt_deg": -8}])
    try:
        summary = build_dataset(tmp_path / "x", tmp_path / "d", cam,
                                DatasetSpec(frames=2, spacing_m=5, supersample=1),
                                progress=lambda m: None)
    except Exception as e:                      # no Chromium or no WebGL on this machine
        pytest.skip(f"no usable browser: {e}")
    ids = [json.loads(line)["id"] for line in
           (tmp_path / "d" / "metadata.jsonl").read_text().splitlines() if line]
    assert summary["frames"] >= 2 and {i.split("_")[1] for i in ids} == {"front", "left"}
    out = simulate(tmp_path / "x", tmp_path / "s", {"demo": cam}, spacing_m=40.0, views=1,
                   progress=lambda m: None)
    assert out["stops"] >= 1 and out["results"]["demo"]["people"] == 0   # no scenario: no crowd
    assert out["results"]["demo"]["reach"]["4 m"]["mean_share"] > 0.2
    assert (tmp_path / "s" / "sim.png").exists() and list((tmp_path / "s" / "views").glob("*.jpg"))
