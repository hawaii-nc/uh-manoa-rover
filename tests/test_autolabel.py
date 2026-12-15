"""Labels from what the rover measured: depth, where it drove, the map, the detector."""

import json
import math

import numpy as np
import pytest

from campus_rover.autolabel import (
    BLOCKED,
    CONDITIONAL,
    DYNAMIC,
    TRAVERSABLE,
    UNKNOWN,
    LabelParams,
    MapLevels,
    Recording,
    ViewMaker,
    footprint,
    grow_with_masks,
    label_frame,
    label_recording,
    place_of,
    prompt_points,
    split_places,
)
from campus_rover.dataset import CameraSpec
from campus_rover.rover.detect import Detection
from campus_rover.rover.local_plan import Vehicle

FRONT = [{"name": "front", "mount_x_m": 0.565, "mount_y_m": 0.0, "yaw_deg": 0.0}]


def spec(profile=None, **kw):
    base = {"height_m": 0.7, "tilt_deg": -15.0, "hfov_deg": 64.0, "width": 160, "height": 90}
    return CameraSpec(profile=profile, cameras=FRONT, **{**base, **kw})


def render_depth(lens, mount, boxes=()):
    """Depth along the camera axis for every pixel of `lens`: flat ground at z = 0 and
    axis-aligned boxes (x0, x1, y0, y1, z1) in the rover frame. NaN where nothing is hit."""
    h, w = lens.height, lens.width
    v, u = np.mgrid[0:h, 0:w]
    rays = lens.unproject(np.stack([u.ravel(), v.ravel()], 1).astype(float))
    rays = rays / rays[:, 2:3]
    d = rays @ mount.rotation().T
    o = np.array([mount.x, mount.y, mount.z])
    t = np.full(len(d), np.inf)
    down = d[:, 2] < -1e-9
    t[down] = -o[2] / d[down, 2]
    for x0, x1, y0, y1, z1 in boxes:
        lo = np.array([x0, y0, 0.0])
        hi = np.array([x1, y1, z1])
        with np.errstate(divide="ignore", invalid="ignore"):
            ta = (lo - o) / d
            tb = (hi - o) / d
        tmin = np.nanmax(np.minimum(ta, tb), axis=1)
        tmax = np.nanmin(np.maximum(ta, tb), axis=1)
        hit = (tmax >= tmin) & (tmin > 0)
        t = np.where(hit & (tmin < t), tmin, t)
    return np.where(np.isfinite(t), t, np.nan).reshape(h, w).astype(np.float32)


BOX = (3.0, 3.4, 0.8, 1.4, 1.0)       # a bin beside the path, left of it


def straight_track(speed=1.0, t_end=20.0):
    ts = np.arange(0.0, t_end + 1e-9, 0.1)
    return np.stack([ts, ts * speed, np.zeros_like(ts), np.zeros_like(ts)], 1)


def one_frame(cam, boxes=(BOX,), map_levels=None, pose=None, detections=(), moving=True,
              params=None):
    vm = ViewMaker(cam)
    mount = cam.rig()[0].mount
    depth = vm.depth(render_depth(vm.view, mount, boxes))
    row = {"id": "r_000001_front", "camera": "front", "t": 10.0, "pose": pose}
    tr = straight_track(1.0 if moving else 0.0)
    window = tr[(tr[:, 0] >= 0) & (tr[:, 0] <= 20), 1:]
    now = np.array([10.0 if moving else 0.0, 0.0, 0.0])
    img = np.zeros((*vm.shape, 3), np.uint8)
    fl = label_frame(vm, row, img, depth, window, now, params or LabelParams(), Vehicle(),
                     detections, map_levels)
    pts = vm.points("front", np.nan_to_num(depth, nan=0.0))
    return fl, pts, depth


def test_the_rovers_path_is_traversable_and_the_bin_beside_it_blocked():
    fl, pts, depth = one_frame(spec())
    lab = fl.label
    ok = np.isfinite(depth)
    on_path = ok & (np.abs(pts[..., 1]) < 0.15) & (pts[..., 2] < 0.02) & (pts[..., 0] < 4.5)
    off_path = ok & (np.abs(pts[..., 1]) > 0.5) & (pts[..., 2] < 0.02)
    bin_px = ok & (pts[..., 2] > 0.3)
    assert on_path.sum() > 50 and bin_px.sum() > 20
    assert (lab[on_path] == TRAVERSABLE).mean() > 0.95
    assert (lab[bin_px] == BLOCKED).mean() > 0.95
    # ground the rover did not drive on, with no map, is unknown: never guessed
    assert (lab[off_path] == UNKNOWN).all()
    assert (lab[~ok] == UNKNOWN).all()
    assert fl.stats["moving"] and fl.stats["footprint_px"] > 0


def test_standing_still_gives_no_footprint_labels():
    fl, _, _ = one_frame(spec(), moving=False)
    assert not fl.stats["moving"]
    assert not (fl.label == TRAVERSABLE).any()
    assert (fl.label == BLOCKED).any()                     # the depth still sees the bin


def lawn_and_walkway(res=0.25):
    """A walkway 6 m wide along x (y in -3..3), lawn either side, in the site frame with the
    rover at (100, 50) heading east."""
    ys = 50 - 20 + (np.arange(160) + 0.5) * res
    level = np.where(np.abs(ys - 50) <= 3.0, TRAVERSABLE, CONDITIONAL).astype(np.uint8)
    level = np.repeat(level[:, None], 160, axis=1)
    return {"level": level, "x0": 90.0, "y0": 30.0, "res": res}


def test_the_map_labels_ground_well_inside_its_regions_only():
    ml = MapLevels.from_grid(lawn_and_walkway())
    params = LabelParams(pose_err_m=0.5)
    fl, pts, depth = one_frame(spec(hfov_deg=90.0, height=120), boxes=(), map_levels=ml,
                               pose=[100.0, 50.0, 0.0], moving=False, params=params)
    lab = fl.label
    g = np.isfinite(depth) & (pts[..., 2] < 0.02) & (depth <= LabelParams().ground_range_m)
    ry = np.abs(pts[..., 1])
    rng_m = np.hypot(pts[..., 0], pts[..., 1])
    margin = params.pose_err_m + rng_m * math.radians(params.yaw_err_deg)
    deep_walk = g & (ry < 3.0 - margin - 0.3)
    edge = g & (np.abs(ry - 3.0) < margin - 0.3)
    assert deep_walk.sum() > 30
    assert (lab[deep_walk] == TRAVERSABLE).all()
    assert (lab[edge] == UNKNOWN).all()                     # the pose could be either side
    deep_lawn = g & (ry > 3.0 + margin + 0.3)
    assert deep_lawn.sum() > 5
    assert (lab[deep_lawn] == CONDITIONAL).all()


def test_the_rover_driving_over_mapped_blocked_ground_is_a_conflict_left_unknown():
    grid = lawn_and_walkway()
    grid["level"][:] = BLOCKED                             # the map says: all blocked
    ml = MapLevels.from_grid(grid)
    fl, _, _ = one_frame(spec(), boxes=(), map_levels=ml, pose=[100.0, 50.0, 0.0])
    assert fl.stats["conflict_px"] > 0
    assert not (fl.label == TRAVERSABLE).any()


def test_a_person_in_front_of_a_wall_is_dynamic_and_the_wall_stays_blocked():
    person = (2.5, 2.8, -0.25, 0.25, 1.7)
    wall = (4.5, 4.8, -2.0, 2.0, 2.0)
    cam = spec()
    vm = ViewMaker(cam)
    mount = cam.rig()[0].mount
    depth = vm.depth(render_depth(vm.view, mount, [person, wall]))
    pts = vm.points("front", np.nan_to_num(depth, nan=0.0))
    near = np.isfinite(depth) & (np.abs(pts[..., 0] - 2.5) < 0.05) & (pts[..., 2] > 0.2)
    ys, xs = np.nonzero(near)
    box = (xs.min() - 4.0, ys.min() - 4.0, xs.max() + 4.0, ys.max() + 4.0)
    det = Detection(box, 0.9, "person", "person")
    fl, _, _ = one_frame(cam, boxes=[person, wall], detections=[det])
    lab = fl.label
    assert (lab[near] == DYNAMIC).mean() > 0.9
    wall_px = np.isfinite(depth) & (pts[..., 0] > 4.4) & (pts[..., 2] > 0.3)
    in_box = np.zeros_like(wall_px)
    in_box[max(0, int(box[1])):int(box[3]), max(0, int(box[0])):int(box[2])] = True
    assert (wall_px & in_box).any()
    assert (lab[wall_px & in_box] == BLOCKED).all()


def test_footprint_sweeps_the_body_along_the_poses():
    v = Vehicle()
    poses = np.stack([np.arange(0.0, 2.01, 0.1), np.zeros(21), np.zeros(21)], 1)
    pts = np.array([[1.5, 0.0], [1.5, v.half_width_m - 0.05], [1.5, v.half_width_m + 0.05],
                    [-1.0, 0.0], [2.4, 0.0]])
    got = footprint(pts, poses, v, margin_m=0.10)
    assert got.tolist() == [True, False, False, False, True]


def test_sam_masks_grow_a_surface_but_not_across_two_or_into_people():
    label = np.full((40, 40), UNKNOWN, np.uint8)
    label[30:, 10:20] = TRAVERSABLE                         # seeds on the walkway
    label[30:, 25:35] = CONDITIONAL                         # and on the lawn
    label[5:10, 5:10] = DYNAMIC
    walk = np.zeros((40, 40), bool)
    walk[15:, 8:22] = True
    both = np.zeros((40, 40), bool)
    both[12:, :] = True
    person = np.zeros((40, 40), bool)
    person[2:14, 2:14] = True
    filled = grow_with_masks(label, [both, walk, person], min_seed_px=20)
    assert filled > 0
    assert (label[15:30, 8:22] == TRAVERSABLE).all()       # the walkway mask grew
    assert (label[12:15, 23:40] == UNKNOWN).all()          # the mask over both did not
    assert (label[2:5, 2:14] == UNKNOWN).all()             # people never grow


def test_prompts_fall_inside_their_own_patch_with_negatives_elsewhere():
    label = np.full((60, 60), UNKNOWN, np.uint8)
    label[30:, :30] = TRAVERSABLE
    label[30:, 30:] = CONDITIONAL
    out = prompt_points(label, TRAVERSABLE, np.random.default_rng(0), min_seed_px=20)
    assert len(out) == 1
    coords, labels = out[0]
    pos, neg = coords[labels == 1].astype(int), coords[labels == 0].astype(int)
    assert len(pos) == 3 and len(neg) == 2
    assert (label[pos[:, 1], pos[:, 0]] == TRAVERSABLE).all()
    assert (label[neg[:, 1], neg[:, 0]] == CONDITIONAL).all()


def test_places_hold_out_whole_squares_and_runs_without_a_pose_by_the_minute():
    assert place_of({"pose": [161.0, -5.0, 0.0]}, 80) == "2_-1"
    assert place_of({"id": "20261215_101500_000003_front", "t": 130.0, "pose": None}, 80) == \
        "20261215_101500_m2"
    sp = split_places([f"p{i}" for i in range(20)], seed=1)
    assert sorted(set(sp.values())) == ["test", "train", "val"]
    assert sum(v == "train" for v in sp.values()) == 14


def write_recording(root, cam, frames=6, profile_lens=None):
    """A recording as `drive --record` writes it: driving straight at 1 m/s, a bin by the path,
    a frame every 2 s, the track at 10 Hz."""
    from PIL import Image

    root.mkdir(parents=True, exist_ok=True)
    lens = profile_lens or cam.view()
    mount = cam.rig()[0].mount
    depth = render_depth(lens, mount, [BOX])
    mm = np.nan_to_num(depth * 1000.0, nan=0.0).clip(0, 65535).astype(np.uint16)
    rgb = np.full((lens.height, lens.width, 3), 120, np.uint8)
    run = "20261215_101500"
    with open(root / "frames.jsonl", "w") as f:
        for n in range(frames):
            t = 4.0 + 2.0 * n
            fid = f"{run}_{n + 1:06d}_front"
            Image.fromarray(rgb).save(root / f"{fid}_rgb.jpg")
            Image.fromarray(mm).save(root / f"{fid}_depth.png")
            f.write(json.dumps({"id": fid, "run": run, "t": t, "camera": "front",
                                "rgb": f"{fid}_rgb.jpg", "depth": f"{fid}_depth.png",
                                "odom": [t, 0.0, 0.0],
                                "pose": [1000.0 + 30.0 * n, 500.0, 0.0]}) + "\n")
    with open(root / "track.jsonl", "w") as f:
        for t in np.arange(0.0, 20.0, 0.1):
            f.write(json.dumps({"run": run, "t": round(float(t), 2),
                                "odom": [round(float(t), 3), 0.0, 0.0]}) + "\n")


def test_a_recording_becomes_a_dataset_the_trainer_reads(tmp_path):
    from PIL import Image

    cam = spec()
    write_recording(tmp_path / "rec", cam)
    rec = Recording.load(tmp_path / "rec")
    assert len(rec.rows) == 6 and len(rec.tracks["20261215_101500"]) == 200
    summary = label_recording(tmp_path / "rec", cam, tmp_path / "out", check=2)
    assert summary["frames"] == 6 and summary["moving_frames"] == 6
    meta = [json.loads(x) for x in (tmp_path / "out" / "metadata.jsonl").read_text().split("\n")
            if x]
    assert {m["split"] for m in meta} <= {"train", "val", "test"}
    fid = meta[0]["id"]
    trav = np.asarray(Image.open(tmp_path / "out" / "frames" / f"{fid}_trav.png"))
    assert trav.shape == (90, 160)
    assert set(np.unique(trav)) <= {BLOCKED, TRAVERSABLE, UNKNOWN}
    assert (trav == TRAVERSABLE).any() and (trav == BLOCKED).any()
    depth = np.asarray(Image.open(tmp_path / "out" / "frames" / f"{fid}_depth.png"))
    assert depth.dtype == np.uint16 and (depth == 65535).any()
    assert "People are in these images" in (tmp_path / "out" / "README.md").read_text()
    tests = [m["id"] for m in meta if m["split"] == "test"]
    for t in tests:
        assert (tmp_path / "out" / "check" / f"{t}.jpg").exists()


def test_frames_from_the_d435i_lens_are_reprojected_into_the_view(tmp_path):
    """The recording holds the D435i's own 848 x 480 frames; the labels come out in the
    640 x 360 view, with the depth moved pixel for pixel (never blended across an edge)."""
    from campus_rover.rover.cameras import get_profile

    cam = CameraSpec(height_m=0.7, tilt_deg=-15.0, hfov_deg=64.0, width=640, height=360,
                     profile="d435i", cameras=FRONT)
    write_recording(tmp_path / "rec", cam, frames=2,
                    profile_lens=get_profile("d435i").lens_model())
    label_recording(tmp_path / "rec", cam, tmp_path / "out", check=0)
    from PIL import Image

    meta = (tmp_path / "out" / "metadata.jsonl").read_text().split("\n")[0]
    fid = json.loads(meta)["id"]
    trav = np.asarray(Image.open(tmp_path / "out" / "frames" / f"{fid}_trav.png"))
    assert trav.shape == (360, 640)
    assert (trav == TRAVERSABLE).mean() > 0.02 and (trav == BLOCKED).mean() > 0.005


def test_a_camera_the_rig_does_not_have_is_refused():
    vm = ViewMaker(spec())
    with pytest.raises(ValueError, match="not in camera.yaml"):
        vm.points("roof", np.ones(vm.shape, np.float32))


def test_cli_label_frames_uses_the_map_when_there_is_one(bare_sites_dir, tmp_path, capsys):
    import yaml

    from campus_rover.cli import main
    from campus_rover.traversal import save_grid

    site = bare_sites_dir / "demo_campus"
    (site / "camera.yaml").write_text(yaml.safe_dump(
        {"height_m": 0.7, "tilt_deg": -15.0, "hfov_deg": 64.0, "width": 160, "height": 90,
         "cameras": FRONT}))
    (site / "cache").mkdir(exist_ok=True)
    level = np.full((400, 600), TRAVERSABLE, np.uint8)     # all walkway around the drive
    save_grid({"level": level, "slope": np.zeros(level.shape, np.float32),
               "cost": np.zeros(level.shape, np.float32), "cls": np.zeros(level.shape, np.uint8),
               "names": ["walkway"], "x0": 900.0, "y0": 400.0, "res": 0.5},
              site / "cache" / "traversability.npz")
    write_recording(tmp_path / "rec", spec())
    out = tmp_path / "labels"
    assert main(["--sites-dir", str(bare_sites_dir), "label-frames", "--site", "demo_campus",
                 "--frames", str(tmp_path / "rec"), "--out", str(out), "--no-detector"]) == 0
    printed = capsys.readouterr().out
    assert "6 frames (6 moving)" in printed and "check" in printed
    summary = json.loads((out / "summary.json").read_text())
    assert summary["map"] is True and summary["detector"] is None
    meta = [json.loads(x) for x in (out / "metadata.jsonl").read_text().split("\n") if x]
    assert all(m["map_px"] > 0 for m in meta)


def test_cli_label_frames_says_what_is_missing(bare_sites_dir, tmp_path, capsys):
    from campus_rover.cli import main

    assert main(["--sites-dir", str(bare_sites_dir), "label-frames", "--site", "demo_campus",
                 "--frames", str(tmp_path / "none"), "--out", str(tmp_path / "o"),
                 "--no-detector"]) == 1
    assert "frames.jsonl is missing" in capsys.readouterr().err
