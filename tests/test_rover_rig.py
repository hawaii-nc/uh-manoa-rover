"""The four-camera rover: wheel odometry in place of the T265, perception over the D435i rig
(depth from the cameras, batched and staggered detection, one id per person across cameras),
and the simulator with odometry errors and GNSS."""

import math
from pathlib import Path

import numpy as np
import pytest

from campus_rover.dataset import CameraSpec
from campus_rover.rover.autopilot import ARRIVED, Autopilot
from campus_rover.rover.detect import Detection
from campus_rover.rover.drive import SimIO, run
from campus_rover.rover.link import MOTORS_ON, Command, Status
from campus_rover.rover.localize import Localizer, Pose2D, WheelOdometry
from campus_rover.rover.perception import RigFrame, RigPerception, View
from campus_rover.rover.route import RouteFollower
from campus_rover.rover.sim import SimWorld

# ---- wheel odometry -----------------------------------------------------------------------------


def _st(t_s, speed, yaw_rate=0.0, seq=1):
    return Status(seq, round(t_s * 1000), speed, speed, 50.0, yaw_rate, 0.0, 0.0, MOTORS_ON)


def test_wheel_odometry_follows_straight_lines_and_arcs():
    odo = WheelOdometry()
    for k in range(51):                                    # 1 m/s for 1 s, packets at 50 Hz
        odo.update(_st(k * 0.02, 1.0), k * 0.02)
    assert (odo.pose.x, odo.pose.y, odo.pose.yaw) == pytest.approx((1.0, 0.0, 0.0), abs=1e-9)
    odo = WheelOdometry()
    for k in range(101):                                   # 1 m/s turning 0.5 rad/s for 2 s
        odo.update(_st(k * 0.02, 1.0, 0.5), k * 0.02)
    assert (odo.pose.x, odo.pose.y) == pytest.approx((math.sin(1) / 0.5,
                                                      (1 - math.cos(1)) / 0.5), abs=1e-6)
    assert odo.pose.yaw == pytest.approx(1.0) and odo.distance_m == pytest.approx(2.0)


def test_a_standing_rover_does_not_turn_and_a_gap_is_not_bridged():
    odo = WheelOdometry()
    for k in range(200):                                   # gyro bias while standing
        odo.update(_st(k * 0.05, 0.0, 0.01), k * 0.05)
    assert odo.pose == Pose2D()
    odo.update(_st(20.0, 1.0), 20.0)                       # the Pi was gone for 10 s
    odo.update(_st(1.0, 1.0), 20.1)                        # ... and restarted its clock
    assert odo.pose == Pose2D()
    odo.update(_st(1.1, 1.0), 20.2)
    assert odo.pose.x == pytest.approx(0.1)


def test_frames_between_packets_get_the_pose_at_their_time():
    odo = WheelOdometry()
    odo.update(_st(0.0, 1.0), 10.0)
    odo.update(_st(0.1, 1.0), 10.1)
    odo.update(_st(0.2, 1.0), 10.2)
    assert odo.pose_at(10.15).x == pytest.approx(0.15)
    assert odo.pose_at(11.0).x == pytest.approx(0.2) and odo.pose_at(9.0).x == 0.0


def test_the_heading_grows_less_certain_with_time_even_standing():
    loc = Localizer()
    loc.start(Pose2D(), Pose2D(), t=0.0)
    p0 = loc.p.copy()
    loc.site_pose(Pose2D(), t=120.0)                       # two minutes, not a metre moved
    assert loc.p[2, 2] - p0[2, 2] == pytest.approx(2 * math.radians(0.5) ** 2)
    assert loc.p[0, 0] == p0[0, 0]
    loc.site_pose(Pose2D(100.0, 0.0), t=120.0)             # then 100 m in no time
    assert math.sqrt(loc.p[0, 0] - p0[0, 0]) == pytest.approx(3.0)      # 3 % of 100 m


# ---- perception over the rig --------------------------------------------------------------------


class _Det:
    """A detector that answers by camera: each test image is filled with its camera's code."""

    def __init__(self, boxes=None):
        self.boxes = boxes or {}
        self.calls: list[int] = []
        self.seen: list[int] = []

    def __call__(self, img):
        code = int(np.asarray(img).reshape(-1)[0])
        self.seen.append(code)
        return [Detection(b, 0.9, "person", "person") for b in self.boxes.get(code, [])]

    def batch(self, imgs):
        self.calls.append(len(imgs))
        return [self(i) for i in imgs]


def _d435i_front():
    return CameraSpec(profile="d435i", hfov_deg=64, width=640, height=360, height_m=0.7,
                      tilt_deg=0.0, cameras=[{"name": "front", "mount_x_m": 0.5}])


def test_people_are_placed_from_the_depth_under_their_feet():
    cam = _d435i_front()
    box = (300.0, 120.0, 340.0, 260.0)                    # feet at (320, 260) of the view
    per = RigPerception(cam, _Det({0: [box]}), point_step=8)
    wall = np.full((480, 848), 3.0, np.float32)            # everything 3 m ahead
    color = np.zeros((480, 848, 3), np.uint8)
    odom = Pose2D(10.0, 5.0, math.pi / 2)
    got = per(RigFrame(0.0, odom, {"front": View(color, wall)}))
    assert len(got.people) == 1
    # 3 m in front of a camera 0.5 m ahead of the rear axle; flat ground would say about 5 m
    assert got.people[0].xy == pytest.approx(tuple(odom.apply([3.5, 0.0])), abs=0.02)
    # the depth becomes points on that wall, less the person's box
    assert got.points[:, 0] == pytest.approx(3.5, abs=0.01)
    whole = per.points(cam.rig()[0], wall)
    assert 0 < len(got.points) < len(whole)
    assert set(got.timings) >= {"rectify", "detect", "track", "depth"}


def test_without_depth_the_feet_are_cast_onto_flat_ground():
    cam = _d435i_front()
    per = RigPerception(cam, _Det({0: [(300.0, 120.0, 340.0, 260.0)]}))
    color = np.zeros((480, 848, 3), np.uint8)
    got = per(RigFrame(0.0, Pose2D(), {"front": View(color, np.zeros((480, 848)))}))
    rays = cam.view().unproject(np.array([[320.0, 260.0]]))
    xy, ok = cam.rig()[0].mount.rays_to_ground(rays)
    assert ok[0] and got.people[0].xy == pytest.approx(tuple(xy[0]), abs=0.02)
    assert len(got.points) == 0                            # no depth in range, no points


class _Seg:
    """A segmenter that calls the lower half of the view blocked, sure of it."""

    def __init__(self):
        self.shapes: list[tuple] = []

    def __call__(self, img):
        self.shapes.append(img.shape)
        h, w = img.shape[:2]
        labels = np.full((h, w), 2, np.uint8)
        labels[h // 2:] = 0
        return labels, np.ones((h, w), np.float32)


def test_the_segmenter_marks_ground_from_the_front_camera_every_other_cycle():
    cam = _d435i_front()
    seg = _Seg()
    per = RigPerception(cam, _Det(), segmenter=seg, seg_every=2)
    color = np.zeros((480, 848, 3), np.uint8)
    none = np.zeros((480, 848), np.float32)
    got = [per(RigFrame(k * 0.1, Pose2D(), {"front": View(color, none)})) for k in range(4)]
    assert [g.ground is not None for g in got] == [True, False, True, False]
    assert seg.shapes == [(360, 640, 3)] * 2               # the rectified view, not the raw frame
    xy, level = got[0].ground
    assert len(xy) > 50 and set(level.tolist()) == {0}
    assert "segment" in got[0].timings and "segment" not in got[1].timings
    # without depth every blocked pixel is cast onto flat ground ahead of the camera
    assert (xy[:, 0] > 0.5).all() and np.hypot(xy[:, 0] - 0.5, xy[:, 1]).max() <= 8.0 + 1e-6
    # a wall 3 m ahead: pixels whose flat ground would lie beyond it see the wall, not ground
    wall = np.full((480, 848), 3.0, np.float32)
    per = RigPerception(cam, _Det(), segmenter=_Seg())
    near, _ = per(RigFrame(0.0, Pose2D(), {"front": View(color, wall)})).ground
    assert 0 < len(near) < len(xy)
    assert near[:, 0].max() <= 0.5 + 3.0 / 0.85 + 0.05


def _four(hfov=90):
    return CameraSpec(hfov_deg=hfov, width=640, height=480, height_m=0.7, cameras=[
        {"name": "front", "mount_x_m": 0.5}, {"name": "back", "yaw_deg": 180},
        {"name": "left", "yaw_deg": 90}, {"name": "right", "yaw_deg": -90}])


def _views(codes):
    return {n: View(np.full((480, 640, 3), c, np.uint8)) for n, c in codes.items()}


def test_the_front_camera_is_detected_every_cycle_and_the_others_in_turn():
    det = _Det()
    per = RigPerception(_four(), det)
    codes = {"front": 1, "back": 2, "left": 3, "right": 4}
    for k in range(6):
        per(RigFrame(k * 0.1, Pose2D(), _views(codes)))
    assert det.calls == [2] * 6                            # two images a cycle, one batch
    assert [det.seen.count(c) for c in (1, 2, 3, 4)] == [6, 2, 2, 2]
    # a camera that sent nothing this cycle is skipped
    det.calls.clear()
    per(RigFrame(0.6, Pose2D(), _views({"back": 2})))
    assert det.calls in ([], [1])


def _pixel(cam_spec, rig_cam, ground_xy):
    """Where a point on the ground appears in a camera's view (u, v)."""
    m = rig_cam.mount
    p = np.array([ground_xy[0] - m.x, ground_xy[1] - m.y, -m.z]) @ m.rotation()
    uv, ok = cam_spec.view().project(p[None])
    assert ok[0]
    return uv[0]


def test_someone_walking_from_one_camera_into_the_next_keeps_their_id():
    spec = CameraSpec(hfov_deg=100, width=640, height=480, height_m=0.7, cameras=[
        {"name": "front", "mount_x_m": 0.5}, {"name": "left", "mount_x_m": 0.5, "yaw_deg": 90}])
    front, left = spec.rig()
    corner = (0.5 + 1.5 * math.cos(math.pi / 4), 1.5 * math.sin(math.pi / 4))   # both see it
    other = (0.5, 3.0)                                                          # left only

    def box(uv):
        return (uv[0] - 20.0, uv[1] - 120.0, uv[0] + 20.0, uv[1])

    det = _Det({1: [box(_pixel(spec, front, corner))]})
    per = RigPerception(spec, det, every={"left": 1})
    views = _views({"front": 1, "left": 2})
    first = per(RigFrame(0.0, Pose2D(), views))
    per(RigFrame(0.1, Pose2D(), views))
    assert len(first.people) == 1
    pid = first.people[0].id
    # the front camera loses them; the left one finds them, and someone else further off
    det.boxes = {2: [box(_pixel(spec, left, corner)), box(_pixel(spec, left, other))]}
    per(RigFrame(0.2, Pose2D(), views))
    got = per(RigFrame(0.3, Pose2D(), views))
    ids = {s.id: s for s in got.people}
    assert len(ids) == 2 and pid in ids
    assert ids[pid].xy == pytest.approx(corner, abs=0.05)
    assert [s for s in got.people if s.id != pid][0].xy == pytest.approx(other, abs=0.05)


def test_batched_detection_matches_one_at_a_time():
    from campus_rover.rover.detect import COCO80, Detector

    path = Path("cache/models/dfine_s.onnx")
    if not path.exists():
        pytest.skip("D-FINE-S not fetched (campus-rover fetch-models dfine_s)")
    det = Detector.load("dfine_s", Path("cache/models"), score_threshold=0.02,
                          keep={n: n for n in COCO80})
    rng = np.random.default_rng(0)
    imgs = [rng.integers(0, 255, (360, 640, 3), dtype=np.uint8) for _ in range(3)]
    imgs[1][100:300, 300:340] = 40                         # something box-like

    def table(found):
        return [(d.name, round(d.score, 3), tuple(np.round(d.box, 1))) for d in found]

    one = [table(det(i)) for i in imgs]
    assert sum(map(len, one)) > 0
    assert [table(found) for found in det.batch(imgs)] == one


# ---- the simulator's odometry and GNSS ----------------------------------------------------------


def test_the_simulated_pi_reports_what_the_odometry_needs():
    world = SimWorld(Pose2D(2.0, 3.0, 0.4), noise=False)
    odo = WheelOdometry()
    odo.update(world.status(), world.t)
    for k in range(60):
        world.send(Command(k + 1, round(world.t * 1000), 1.0, 0.25).pack())
        world.advance(0.1)
        odo.update(world.status(), world.t)
    truth = world.odom_from_site.compose(world.pose)
    assert (odo.pose.x, odo.pose.y, odo.pose.yaw) == pytest.approx(
        (truth.x, truth.y, truth.yaw), abs=1e-6)
    # with a wheel that reads 10 % long, the odometry runs 10 % ahead
    world = SimWorld(Pose2D(), noise=False, speed_scale_err=0.1)
    odo = WheelOdometry()
    odo.update(world.status(), world.t)
    for k in range(60):
        world.send(Command(k + 1, round(world.t * 1000), 1.0, 0.0).pack())
        world.advance(0.1)
        odo.update(world.status(), world.t)
    assert odo.distance_m == pytest.approx(1.1 * world.distance_m)


def _l_route():
    return RouteFollower(["a", "b", "c"], np.array([[0.0, 0.0], [30.0, 0.0], [30.0, 30.0]]))


def _drive(gnss_std_m):
    ap = Autopilot(_l_route(), Localizer(), session=3)
    world = SimWorld(Pose2D(0, 0, 0), ap.vehicle, noise=False, speed_scale_err=0.1,
                     gyro_bias_dps=0.05, gnss_std_m=gnss_std_m, seed=4)
    last = run(ap, SimIO(world), max_s=120)
    return last, world, ap


def test_gnss_holds_drifting_odometry_to_the_map():
    # a wheel that reads 10 % long and a gyro bias of 3 deg a minute, over 60 m with a turn
    last, world, ap = _drive(None)
    assert last.state == ARRIVED                        # it thinks so...
    off_alone = math.dist(world.pose.xy, (30.0, 30.0))
    assert off_alone > 4.0                              # ... but stopped well off
    assert math.dist(world.pose.xy, last.pose.xy) > 3.0
    # with a 3 m fix once a second (6 seeds gave 0.5-1.9 m off in its own place at the end)
    last, world, ap = _drive(3.0)
    assert last.state == ARRIVED and ap.localizer.fixes > 20
    assert math.dist(world.pose.xy, last.pose.xy) < 2.0
    assert math.dist(world.pose.xy, (30.0, 30.0)) < off_alone


# ---- the camera stream check (check-cameras) ----------------------------------------------------


def test_the_stream_check_counts_lost_frames_and_slow_or_usb2_cameras():
    from campus_rover.rover.drive import stream_report

    full = list(range(1, 151))                             # 150 frames in 10 s at 15 fps
    numbers = {
        "front": {"color": full, "depth": full},
        "back": {"color": [n for n in full if n % 10], "depth": full},     # every 10th lost
        "left": {"color": full[:100], "depth": full[:100]},                # stopped at 6.7 s
        "right": {"color": full + full[-3:], "depth": full},               # repeats are fine
    }
    usb = {"front": "3.2", "back": "3.2", "left": "3.2", "right": "2.1"}
    rows = {r["camera"]: r for r in stream_report(numbers, 10.0, 15, usb)}
    assert rows["front"]["ok"] and rows["front"]["color_fps"] == 15.0
    assert rows["back"]["color_lost"] == 14 and not rows["back"]["ok"]   # 150 is past the end
    assert rows["left"]["color_fps"] == 10.0 and not rows["left"]["ok"]
    assert rows["right"]["color_lost"] == 0
    assert rows["right"]["problems"] == ["on USB 2.1, not USB 3"]


# ---- keeping frames for training (drive --record) ----------------------------------------------


def test_recorded_frames_keep_colour_depth_and_where_the_rover_was(tmp_path):
    import json

    from PIL import Image

    from campus_rover.rover.drive import FrameRecorder

    rec = FrameRecorder(tmp_path / "frames", every_s=2.0, run="r1")
    color = np.zeros((48, 64, 3), np.uint8)
    color[:, :, 0] = 200
    depth = np.full((48, 64), 2.5, np.float32)
    depth[0, 0] = np.nan                                   # no depth there
    views = {"front": View(color, depth), "left": View(color)}
    assert rec(RigFrame(10.0, Pose2D(1.0, 2.0, 0.5), views), Pose2D(500.0, 20.0, 1.0)) == 2
    assert rec(RigFrame(11.0, Pose2D(), views)) == 0       # not yet 2 s later
    assert rec(RigFrame(12.5, Pose2D(), {"back": View(color)})) == 1
    rec.close()
    rows = [json.loads(line) for line in (tmp_path / "frames" / "frames.jsonl").open()]
    assert [r["camera"] for r in rows] == ["front", "left", "back"]
    assert rows[0]["odom"] == [1.0, 2.0, 0.5] and rows[0]["pose"] == [500.0, 20.0, 1.0]
    assert rows[1]["depth"] is None and rows[2]["pose"] is None
    mm = np.asarray(Image.open(tmp_path / "frames" / rows[0]["depth"]))
    assert mm.dtype == np.uint16 and mm[0, 0] == 0 and mm[10, 10] == 2500
    rgb = np.asarray(Image.open(tmp_path / "frames" / rows[0]["rgb"]))
    assert rgb.shape == (48, 64, 3) and abs(int(rgb[5, 5, 0]) - 200) < 4
    assert rec.saved == 3
    assert {r["run"] for r in rows} == {"r1"}
    # between frames, the odometry track for the footprint labels (autolabel.py)
    track = [json.loads(line) for line in (tmp_path / "frames" / "track.jsonl").open()]
    assert [t["t"] for t in track] == [10.0, 11.0, 12.5]
    assert track[0] == {"run": "r1", "t": 10.0, "odom": [1.0, 2.0, 0.5]}


def test_the_track_is_kept_even_on_cycles_without_a_frame(tmp_path):
    import json

    from campus_rover.rover.drive import FrameRecorder

    rec = FrameRecorder(tmp_path, every_s=2.0, run="r2", track_every_s=0.1)
    for k in range(25):                                    # 10 Hz for 2.4 s, no images
        rec(RigFrame(k * 0.1, Pose2D(k * 0.1, 0.0, 0.0), {}))
    rec.close()
    track = [json.loads(line) for line in (tmp_path / "track.jsonl").open()]
    assert len(track) >= 20 and track[-1]["odom"][0] == pytest.approx(2.4)
    assert not (tmp_path / "frames.jsonl").exists()
