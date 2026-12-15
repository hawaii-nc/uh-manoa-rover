import math

import numpy as np
import pytest

from campus_rover.dataset import CameraSpec, to_mono
from campus_rover.rover.cameras import (
    PROFILES,
    KannalaBrandt,
    Mount,
    Pinhole,
    Rectifier,
    StereoPair,
    get_profile,
    stereo_from_profile,
)

T265 = get_profile("t265")
VIEW = Pinhole.from_hfov(100, 640, 480)


def test_pinhole_round_trip_and_fov():
    cam = Pinhole.from_hfov(90, 640, 480)
    assert cam.fx == pytest.approx(320)
    uv = np.array([[0.0, 0.0], [320, 240], [639, 479]])
    back, ok = cam.project(cam.unproject(uv) * 5.0)
    assert ok.all() and back == pytest.approx(uv)
    assert cam.project(np.array([[0.0, 0.0, -1.0]]))[1].tolist() == [False]


def test_fisheye_round_trip_and_sees_past_80_degrees():
    lens = T265.lens_model()
    assert isinstance(lens, KannalaBrandt)
    u, v = np.meshgrid(np.linspace(40, 808, 9), np.linspace(40, 760, 9))
    uv = np.stack([u.ravel(), v.ravel()], 1)
    back, ok = lens.project(lens.unproject(uv))
    assert ok.all() and np.abs(back - uv).max() < 1e-6
    # a point 85 degrees to the right still lands on the 848 px sensor
    a = math.radians(85)
    uv, ok = lens.project(np.array([[math.sin(a), 0.0, math.cos(a)]]))
    assert ok[0] and T265.cx < uv[0, 0] < T265.width


def test_profiles_build_and_take_a_units_own_calibration():
    for prof in PROFILES.values():
        prof.lens_model()
        assert prof.sources
    mine = T265.with_lens({"fx": 285.1, "k": [0.0, 0.04, -0.04, 0.007]})
    assert mine.fx == 285.1 and mine.k == (0.0, 0.04, -0.04, 0.007) and not mine.nominal
    with pytest.raises(ValueError, match="unknown fields"):
        T265.with_lens({"focal": 1})
    with pytest.raises(ValueError, match="four numbers"):
        T265.with_lens({"k": [0.1]})
    with pytest.raises(ValueError, match="unknown camera profile"):
        get_profile("t266")


def test_rectifier_puts_a_point_where_the_virtual_pinhole_would_see_it():
    lens = T265.lens_model()
    point = np.array([[0.8, -0.3, 2.0]])                 # right, a little up, 2 m ahead
    (su, sv), _ = lens.project(point)[0][0], None
    yy, xx = np.mgrid[0:lens.height, 0:lens.width]
    src = (255 * np.exp(-((xx - su) ** 2 + (yy - sv) ** 2) / (2 * 2.0 ** 2))).astype(np.uint8)
    rect = Rectifier(lens, VIEW)
    assert rect.coverage == pytest.approx(1.0)
    out = rect.apply(src).astype(float)
    (pu, pv), _ = VIEW.project(point)[0][0], None
    peak = np.unravel_index(out.argmax(), out.shape)
    assert abs(peak[1] - pu) <= 1.5 and abs(peak[0] - pv) <= 1.5


def test_a_view_wider_than_the_lens_is_refused(tmp_path):
    path = tmp_path / "camera.yaml"
    path.write_text("profile: usb_webcam\nhfov_deg: 100\nwidth: 640\nheight: 480\n")
    with pytest.raises(ValueError, match="wider than the usb_webcam lens"):
        CameraSpec.load(path)
    path.write_text("profile: usb_webcam\nhfov_deg: 60\nwidth: 640\nheight: 480\n")
    assert CameraSpec.load(path).rectifier().coverage == pytest.approx(1.0)


def test_the_uh_rover_has_four_d435i_in_colour_seen_through_a_16_9_view(sites_dir):
    cam = CameraSpec.load(sites_dir / "uh_manoa" / "camera.yaml")
    assert cam.profile == "d435i" and not cam.is_mono() and cam.placeholder
    assert cam.rectifier().coverage >= 0.99
    k = cam.intrinsics()
    assert k["camera"] == "d435i" and k["mono"] is False
    rig = cam.rig()
    assert [c.name for c in rig] == ["front", "back", "left", "right"]
    assert [c.mount.yaw_deg for c in rig] == [0.0, 180.0, 90.0, -90.0]
    assert all(c.mount.z == cam.height_m and c.mount.tilt_deg == cam.tilt_deg for c in rig)
    assert get_profile("d435i").depth and get_profile("d435i").depth_range_m[0] >= 0.28
    # a 4:3 view is taller than the D435i's 42 deg colour image
    assert CameraSpec(profile="d435i", hfov_deg=64).rectifier().coverage < 0.99
    # the T265 stays in the library: swapping back is the one line
    assert CameraSpec(profile="t265", hfov_deg=100).is_mono()


def test_the_rig_entries_are_checked_and_take_what_they_leave_out_from_the_file(tmp_path):
    path = tmp_path / "camera.yaml"
    path.write_text("height_m: 0.6\ntilt_deg: -10\nmount_x_m: 0.4\ncameras:\n"
                    "  - {name: front, serial: 123622270123}\n"
                    "  - {name: back, mount_x_m: -0.1, yaw_deg: 180, height_m: 0.5}\n")
    front, back = CameraSpec.load(path).rig()
    assert front.serial == "123622270123" and back.serial is None
    assert front.mount == Mount(0.4, 0.0, 0.6, 0.0, -10.0)
    assert back.mount == Mount(-0.1, 0.0, 0.5, 180.0, -10.0)
    assert [c.name for c in CameraSpec().rig()] == ["front"]          # no list: one camera
    path.write_text("cameras:\n  - {name: front, yaw: 0}\n")
    with pytest.raises(ValueError, match="unknown fields"):
        CameraSpec.load(path)
    path.write_text("cameras:\n  - {name: a}\n  - {name: a}\n")
    with pytest.raises(ValueError, match="repeat"):
        CameraSpec.load(path)


def test_mono_frames_are_the_same_grey_in_every_channel():
    rgb = np.array([[[255, 0, 0], [0, 255, 0], [10, 20, 30]]], float)
    out = to_mono(rgb)
    assert out.shape == rgb.shape and (out[..., 0] == out[..., 2]).all()
    assert out[0, 0, 0] == pytest.approx(255 * 0.299) and out[0, 1, 0] == pytest.approx(
        255 * 0.587)


def test_ground_projection_from_the_mount():
    level = Mount(x=0.5, z=0.7)
    # the bottom row of a 100 deg 4:3 view looks 41.8 deg down
    xy, ok = level.rays_to_ground(VIEW.unproject(np.array([[320.0, 479.5], [320.0, 100.0]])))
    assert ok.tolist() == [True, False]                  # the second ray is above the horizon
    assert xy[0, 0] == pytest.approx(0.5 + 0.7 / math.tan(math.atan(239.5 / VIEW.fy)), abs=1e-6)
    assert xy[0, 1] == pytest.approx(0.0, abs=1e-9)
    down = Mount(z=0.7, tilt_deg=-10)
    xy, ok = down.rays_to_ground(VIEW.unproject(np.array([[320.0, 240.0]])))
    assert ok[0] and xy[0, 0] == pytest.approx(0.7 / math.tan(math.radians(10)))
    # a pixel left of centre lands left of the rover (y > 0), turned left more so
    xy, _ = down.rays_to_ground(VIEW.unproject(np.array([[100.0, 400.0]])))
    xy2, _ = Mount(z=0.7, tilt_deg=-10, yaw_deg=20).rays_to_ground(
        VIEW.unproject(np.array([[100.0, 400.0]])))
    assert xy[0, 1] > 0 and xy2[0, 1] > xy[0, 1]


def test_the_t265_pair_rectifies_to_level_rows_and_gives_distance():
    pair = stereo_from_profile(T265, VIEW)
    assert pair.baseline_m == pytest.approx(0.064)
    point_l = np.array([0.3, 0.2, 3.0])                  # in the left camera frame
    centre_r = np.array([0.064, 0.0, 0.0])
    (ul, vl), _ = VIEW.project((pair.r_rect @ point_l)[None])[0][0], None
    (ur, vr), _ = VIEW.project((pair.r_rect @ (point_l - centre_r))[None])[0][0], None
    assert vl == pytest.approx(vr)
    z = (pair.r_rect @ point_l)[2]
    assert pair.depth_from_disparity(np.array([ul - ur]))[0] == pytest.approx(z)
    # the maps read that pixel from where each lens actually sees the point
    lens = T265.lens_model()
    want_l = lens.project(point_l[None])[0][0]
    il, jl = int(round(vl)), int(round(ul))
    assert np.hypot(pair.left_map.map_x[il, jl] - want_l[0],
                    pair.left_map.map_y[il, jl] - want_l[1]) < 1.5
    want_r = lens.project((point_l - centre_r)[None])[0][0]
    ir, jr = int(round(vr)), int(round(ur))
    assert np.hypot(pair.right_map.map_x[ir, jr] - want_r[0],
                    pair.right_map.map_y[ir, jr] - want_r[1]) < 1.5
    # and a disparity image turns back into the point
    disp = np.full((VIEW.height, VIEW.width), -1.0)
    disp[il, jl] = ul - ur
    pts = pair.points(disp, step=1)
    assert len(pts) == 1 and np.abs(pts[0] - point_l).max() < 0.08


def test_stereo_range_is_short_on_a_64_mm_pair():
    pair = StereoPair(T265.lens_model(), T265.lens_model(), np.eye(3),
                      np.array([-0.064, 0, 0]), VIEW)
    assert pair.depth_error_m(2.0) < 0.15 < pair.depth_error_m(4.0) < 0.6
    with pytest.raises(ValueError, match="not a stereo camera"):
        stereo_from_profile(get_profile("usb_webcam"), VIEW)
