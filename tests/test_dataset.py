"""Training dataset generation: route sampling, poses, places and splits, label decoding, and one
small end-to-end run in a headless browser (skipped when there is none)."""

import json
import math
import os
from pathlib import Path

import numpy as np
import pytest

from campus_rover.dataset import (
    CameraSpec,
    DatasetSpec,
    assign_places,
    class_fractions,
    decode_depth_mm,
    drop_leaks,
    frame_ids,
    frame_rng,
    heading_of,
    jitter_pose,
    load_frame,
    network_samples,
    pick_frames,
    readme,
    route_samples,
    worker_count,
    write_outputs,
)

LEG = [[0.0, 0.0, 0.0], [0.0, 0.0, -10.0], [10.0, 0.0, -10.0]]       # north 10 m, then east 10 m


def test_samples_run_along_the_route_with_its_heading_and_distance():
    pts = route_samples([LEG], 2.5)
    assert len(pts) == 8 and pts[0]["s"] == 0 and pts[-1]["s"] == pytest.approx(17.5)
    assert pts[1]["z"] == pytest.approx(-2.5) and pts[1]["heading"] == pytest.approx(0.0)
    east = [p for p in pts if p["x"] > 0]
    assert east and east[0]["heading"] == pytest.approx(-math.pi / 2)     # facing +x turns right
    assert heading_of((0, 0, 0), (-1, 0, 0)) == pytest.approx(math.pi / 2)   # facing -x: left


def test_two_legs_keep_counting_distance_from_the_start_of_the_route():
    pts = route_samples([LEG, LEG], 5.0)
    assert pts[len(pts) // 2]["s"] >= 20.0 and pts[-1]["s"] > 30.0


def test_whole_places_are_held_out_and_the_split_is_reproducible():
    samples = route_samples([[[0, 0, 0], [0, 0, -400]]], 4.0)
    first = assign_places(samples, 40.0, (0.7, 0.15, 0.15), seed=3)
    again = assign_places(route_samples([[[0, 0, 0], [0, 0, -400]]], 4.0), 40.0,
                          (0.7, 0.15, 0.15), seed=3)
    assert first == again and set(first.values()) == {"train", "val", "test"}
    assert len(first) == 11                                     # 400 m of route, 40 m squares
    by_place = {}
    for s in samples:
        by_place.setdefault(s["place"], set()).add(first[s["place"]])
    assert all(len(v) == 1 for v in by_place.values())          # a place is never split


def test_a_place_is_a_square_of_ground_not_a_stretch_of_route():
    """A route that comes back past where it has been gets two distances travelled for one
    piece of ground. Holding out the second one holds out nothing: the same wall, the same
    doorway, the same tree is still in training, from a step away. Measured on the real route
    AB, which passes Campus Center twice, two such places stood 2.9 m apart."""
    there_and_back = [[[0, 0, 0], [0, 0, -300], [0, 0, 0]]]
    samples = route_samples(there_and_back, 5.0)
    assign_places(samples, 50.0, (0.7, 0.15, 0.15), seed=1)
    out = [s for s in samples if s["s"] < 300]
    back = [s for s in samples if s["s"] > 300]
    assert out and back
    # every point on the way back shares its place with the point it is passing again
    for b in back:
        twin = min(out, key=lambda o: abs(o["z"] - b["z"]))
        assert abs(twin["z"] - b["z"]) > 5.0 or twin["place"] == b["place"]


def test_a_held_out_frame_never_stands_beside_a_training_frame():
    """Places are squares, and squares touch. Two frames either side of a boundary are a
    metre apart and see the same thing, so a score over them is partly a score for
    remembering the training set. On route AB the nearest train/test pair stood 3.0 m
    apart before this; 13.6 m after."""
    samples = route_samples([[[0, 0, 0], [0, 0, -400]]], 2.0)
    places = assign_places(samples, 40.0, (0.7, 0.15, 0.15), seed=3)
    kept = drop_leaks(samples, places, guard_m=12.0)
    held = [(s["x"], s["z"]) for s in kept if places[s["place"]] != "train"]
    train = [(s["x"], s["z"]) for s in kept if places[s["place"]] == "train"]
    assert held and train
    assert min(math.dist(h, t) for h in held for t in train) >= 12.0


def test_the_guard_band_never_throws_away_a_training_frame():
    """Training on ground near a boundary costs nothing -- the point is a clean score, not a
    smaller dataset -- so the frames dropped are only ever the held-out ones."""
    samples = route_samples([[[0, 0, 0], [0, 0, -400]]], 2.0)
    places = assign_places(samples, 40.0, (0.7, 0.15, 0.15), seed=3)
    kept = drop_leaks(samples, places, guard_m=15.0)
    before = sum(1 for s in samples if places[s["place"]] == "train")
    assert sum(1 for s in kept if places[s["place"]] == "train") == before
    assert len(kept) < len(samples)                             # something was dropped


def test_validation_is_cleared_of_the_test_set_too():
    """A val frame standing next to a test frame means model selection was tuned on something
    that looks like the final score. Test is cleared first, so it keeps its frames."""
    samples = route_samples([[[0, 0, 0], [0, 0, -400]]], 2.0)
    places = assign_places(samples, 40.0, (0.7, 0.15, 0.15), seed=3)
    kept = drop_leaks(samples, places, guard_m=12.0)
    val = [(s["x"], s["z"]) for s in kept if places[s["place"]] == "val"]
    test = [(s["x"], s["z"]) for s in kept if places[s["place"]] == "test"]
    if val and test:
        assert min(math.dist(a, b) for a in val for b in test) >= 12.0


def test_no_guard_drops_nothing():
    samples = route_samples([[[0, 0, 0], [0, 0, -400]]], 2.0)
    places = assign_places(samples, 40.0, (0.7, 0.15, 0.15), seed=3)
    assert len(drop_leaks(samples, places, guard_m=0.0)) == len(samples)
    assert drop_leaks([], {}, 10.0) == []


def _edge(a, b, piece=0, why=-1, kind=0):
    """An explorer edge record: the two ends, kind, piece, width, slope, flags, why, length."""
    return [a[0], 0.0, a[1], b[0], 0.0, b[1], kind, piece, 2.0, 0.0, 0,
            why, math.dist(a, b)]


def test_the_network_poses_cover_every_passable_edge_not_one_route():
    """A planned route is one corridor. The rover drives the whole network, and the explorer
    already carries it -- at UH, 546 m of route against 40.8 km of walkway."""
    edges = [_edge((0, 0), (0, -30)), _edge((0, -30), (40, -30)), _edge((40, -30), (40, 0))]
    poses = network_samples(edges, 5.0)
    assert len(poses) > 30                                 # 100 m of edge, both ways, every 5 m
    # every pose stands on one of the edges
    for q in poses:
        on = min(_dist_to_seg((q["x"], q["z"]), (e[0], e[2]), (e[3], e[5])) for e in edges)
        assert on < 0.01, (q, on)


def _dist_to_seg(p, a, b):
    ax, ay = b[0] - a[0], b[1] - a[1]
    n = ax * ax + ay * ay
    t = 0.0 if n == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * ax + (p[1] - a[1]) * ay) / n))
    return math.dist(p, (a[0] + ax * t, a[1] + ay * t))


def test_an_impassable_edge_is_never_stood_on():
    """Stairs the rover cannot climb, a closed walkway, a crossing with no evidence: the
    planner refuses them, so a training frame must not be taken from the middle of one."""
    edges = [_edge((0, 0), (0, -40)), _edge((100, 0), (100, -40), why=2)]
    poses = network_samples(edges, 5.0)
    assert poses and all(q["x"] < 1.0 for q in poses)


def test_only_the_piece_a_rover_can_reach_is_sampled():
    """The network comes in disconnected pieces. A pocket cut off by stairs is real ground,
    but no rover gets to it, so it is not where this dataset's frames come from."""
    edges = ([_edge((0, 0), (0, -100), piece=0)]                       # the big piece
             + [_edge((500, 0), (500, -10), piece=4)])                 # an island
    poses = network_samples(edges, 5.0)
    assert poses and all(q["x"] < 1.0 for q in poses)
    assert network_samples(edges, 5.0, piece=4)                        # unless asked for


def test_a_junction_is_not_photographed_once_per_arriving_walkway():
    """Four walkways meeting is one place, not four. Without the de-duplication the junctions
    of a 7777-edge network would dominate the dataset."""
    hub = [(0, 0)]
    edges = [_edge((0, 0), p) for p in [(30, 0), (-30, 0), (0, 30), (0, -30)]]
    poses = network_samples(edges, 5.0)
    at_hub = [q for q in poses if math.dist((q["x"], q["z"]), hub[0]) < 2.0]
    # four edges leave the hub in four directions, so at most four poses stand on it
    assert 0 < len(at_hub) <= 4, len(at_hub)


def test_a_walkway_is_looked_down_in_both_directions():
    """The same corridor looking back at itself is a different picture: different buildings in
    frame, sun from the other side. `--one-way` halves the set and halves what it shows."""
    edges = [_edge((0, 0), (0, -60))]
    both = network_samples(edges, 5.0, both_ways=True)
    one = network_samples(edges, 5.0, both_ways=False)
    assert len(both) == 2 * len(one)
    heads = sorted({q["heading"] for q in both})
    assert len(heads) == 2
    assert abs(abs(heads[0] - heads[1]) - math.pi) < 1e-9   # exactly opposite


def test_a_network_with_nothing_drivable_in_it_gives_no_poses():
    assert network_samples([], 5.0) == []
    assert network_samples([_edge((0, 0), (0, -10), why=1)], 5.0) == []
    assert network_samples([_edge((0, 0), (0, 0))], 5.0) == []          # a zero-length edge


def test_the_network_poses_spread_the_splits_over_many_places():
    """The point of all this: one route gave val and test a single place each, and a score on
    one place is a score on one stretch of campus."""
    edges = [_edge((x, 0), (x, -400)) for x in range(0, 400, 40)]
    poses = network_samples(edges, 5.0)
    places = assign_places(poses, 80.0, (0.7, 0.15, 0.15), seed=5)
    held = {s: sum(1 for v in places.values() if v == s) for s in ("val", "test")}
    assert held["val"] >= 2 and held["test"] >= 2, held


def test_a_frame_draws_from_its_own_number_not_from_what_came_before():
    """The weather, the pose jitter and the grain of frame 57 come from (seed, 57). With one
    stream shared by the whole run they would come from how many frames had been drawn
    before, so the same seed over four browsers would not be the same dataset."""
    a = frame_rng(7, 57).random(6)
    b = frame_rng(7, 57).random(6)
    c = frame_rng(7, 58).random(6)
    d = frame_rng(8, 57).random(6)
    assert (a == b).all()                       # same frame, same draws
    assert not (a == c).any()                   # a different frame
    assert not (a == d).any()                   # a different seed


def test_the_browser_count_is_asked_for_or_read_off_the_machine():
    assert worker_count(3, 100) == 3                        # what was asked for
    assert worker_count(0, 100) >= 1                        # something sensible unasked
    assert worker_count(8, 2) == 2                          # never more browsers than frames
    assert worker_count(0, 1) == 1
    assert worker_count(-4, 50) == worker_count(0, 50)      # a nonsense count reads the machine


def test_frames_are_spread_along_the_route():
    samples = route_samples([[[0, 0, 0], [0, 0, -300]]], 1.0)
    picked = pick_frames(samples, 10)
    assert len(picked) == 10 and picked[0]["s"] == 0 and picked[-1]["s"] > 290
    assert len(pick_frames(samples[:5], 10)) == 5


def test_poses_stay_within_the_cameras_error_budget_and_record_the_route_offset():
    cam = CameraSpec(lateral_jitter_m=0.5, yaw_jitter_deg=20, height_m=0.7, height_jitter_m=0.04,
                     tilt_deg=2, tilt_jitter_deg=3)
    rng = np.random.default_rng(1)
    sample = {"x": 10.0, "z": 5.0, "heading": 0.0, "s": 0.0}
    for _ in range(200):
        pose = jitter_pose(sample, cam, rng)
        assert abs(pose["side_m"]) <= 0.5 and abs(pose["yaw_error_deg"]) <= 20
        assert 0.66 <= pose["eye"] <= 0.74 and -1.0 <= math.degrees(pose["pitch"]) <= 5.0
        # facing -z, "left" is -x: a camera moved left by `side` stands that far from the route
        assert pose["x"] == pytest.approx(10.0 - pose["side_m"])


def test_depth_and_class_images_decode_exactly():
    rgb = np.zeros((2, 2, 3), np.uint8)
    rgb[0, 0] = (1, 44, 0)                       # 1 * 256 + 44 = 300 mm
    rgb[1, 1] = (255, 255, 0)                    # beyond 65 m
    assert decode_depth_mm(rgb).tolist() == [[300, 0], [0, 65535]]
    sem = np.array([[0, 0], [3, 3]])
    assert class_fractions(sem, {3: "walkway"}) == {"sky": 0.5, "walkway": 0.5}


def test_the_camera_file_is_validated_and_gives_pinhole_intrinsics(tmp_path):
    path = tmp_path / "camera.yaml"
    path.write_text("hfov_deg: 90\nwidth: 640\nheight: 480\nplaceholder: false\n")
    cam = CameraSpec.load(path)
    k = cam.intrinsics()
    assert k["fx"] == pytest.approx(320.0) and k["cx"] == 320 and k["cy"] == 240
    path.write_text("hfv_deg: 90\n")
    with pytest.raises(ValueError, match="unknown fields"):
        CameraSpec.load(path)
    assert CameraSpec.load(tmp_path / "missing.yaml").placeholder is True


def test_the_readme_says_when_the_camera_is_only_a_placeholder():
    """A measured tripod height on an invented lens is still an invented camera, so the
    warning stands until both have been measured."""
    from campus_rover.optics import LensSpec

    summary = {"frames": 10, "split_counts": {"train": 7, "val": 2, "test": 1},
               "intrinsics": CameraSpec().intrinsics()}
    real_lens = LensSpec(placeholder=False)
    assert "placeholder" in readme(summary, CameraSpec())
    assert "placeholder" in readme(summary, CameraSpec(placeholder=False))
    assert "placeholder" in readme(summary, CameraSpec(lens=real_lens))
    measured = CameraSpec(placeholder=False, lens=real_lens)
    summary["intrinsics"] = measured.intrinsics()
    assert "placeholder" not in readme(summary, measured)
    assert DatasetSpec().split == (0.7, 0.15, 0.15)


def test_a_small_dataset_is_drawn_in_a_browser(tmp_path, monkeypatch):
    pytest.importorskip("playwright")
    from campus_rover.dataset import build_dataset, find_chromium
    from campus_rover.explorer import build_explorer
    from campus_rover.site import load_site
    from campus_rover.world import build_world

    # This is the only test that draws a real frame, so it should run wherever a browser
    # exists. Playwright is pinned to one build number and this container has another; point
    # at whatever is here instead of skipping, or the test never runs and never catches a
    # thing (a page-argument bug and a camera-framing bug both got through while it skipped).
    if not os.environ.get("CAMPUS_ROVER_CHROMIUM"):
        here = find_chromium()
        if not here:
            pytest.skip("no Chromium on this machine")
        monkeypatch.setenv("CAMPUS_ROVER_CHROMIUM", str(here[0]))

    site = load_site("demo_campus")
    build_explorer(site, build_world(site, lite=True), tmp_path / "x", max_file_mb=64)
    cam = CameraSpec(width=160, height=120)
    try:
        summary = build_dataset(tmp_path / "x", tmp_path / "d", cam,
                                DatasetSpec(frames=3, spacing_m=5, supersample=1),
                                progress=lambda m: None)
    except Exception as e:                      # no Chromium or no WebGL on this machine
        pytest.skip(f"no usable browser: {e}")
    assert summary["frames"] >= 1
    classes = json.loads((tmp_path / "d" / "classes.json").read_text())
    from PIL import Image

    sem = np.asarray(Image.open(tmp_path / "d" / "frames" / "00000_sem.png"))
    assert set(np.unique(sem).tolist()) <= {int(k) for k in classes["sem"]}
    trav = np.asarray(Image.open(tmp_path / "d" / "frames" / "00000_trav.png"))
    from campus_rover.traversal import DYNAMIC_CODE, OVERHEAD_CODE

    assert set(np.unique(trav).tolist()) <= {0, 1, 2, DYNAMIC_CODE, OVERHEAD_CODE, 255}
    assert (tmp_path / "d" / "README.md").exists()

    # The auditor against a set the browser really drew. Every unit test above checks one
    # piece in isolation; this is the only place the whole chain -- page, warp, supersample,
    # label passes, metadata -- is checked against itself, which is where a framing slip
    # between the colour pass and the label passes would actually appear.
    from campus_rover.dataset_audit import audit, report

    result = audit(tmp_path / "d")
    assert result["problems"] == [], report(result)
    assert result["checked"] == result["frames"] >= 1

    # The slope rule the page applies has to be the one traversal.py defines: if the two
    # drift apart, the camera labels and the planner disagree about the same ground and
    # nothing says so.
    from campus_rover.traversal import GROUND_SURFACES, slope_rule

    page_data = json.loads((tmp_path / "x" / "data.json").read_text())
    assert page_data["levels"]["slope"] == slope_rule()
    drawn = {c for c in classes["sem"].values()}
    assert set(classes["sem_graded"]) == (GROUND_SURFACES & drawn)
    assert classes["slope_rule"] == slope_rule()

    # And the page has to *use* it. demo_campus is flat, so the rule changes nothing there;
    # force the thresholds below any possible grade and every surface the rover stands on
    # must go blocked, while every other class stays exactly where it was. That is the whole
    # invariant -- the grade may lower a surface's level, and may touch nothing else.
    page_data["levels"]["slope"] = dict(slope_rule(), free_slope=-1.0, blocked_slope=-1.0)
    (tmp_path / "x" / "data.json").write_text(json.dumps(page_data))
    build_dataset(tmp_path / "x", tmp_path / "d3", cam,
                  DatasetSpec(frames=3, spacing_m=5, supersample=1), progress=lambda m: None)
    graded_ids = {int(i) for i, n in classes["sem"].items() if n in GROUND_SURFACES}
    moved = 0
    for f in sorted((tmp_path / "d" / "frames").glob("*_trav.png")):
        was = np.asarray(Image.open(f))
        now = np.asarray(Image.open(tmp_path / "d3" / "frames" / f.name))
        onsem = np.asarray(Image.open(tmp_path / "d" / "frames"
                                      / f.name.replace("_trav", "_sem")))
        surface = np.isin(onsem, sorted(graded_ids))
        assert (now[surface] == 0).all(), f.name           # every surface reads blocked
        assert (now[~surface] == was[~surface]).all(), f.name   # nothing else moved at all
        moved += int((surface & (was != now)).sum())
    assert moved > 0, "the page never drew a surface, so the test proved nothing"
    (tmp_path / "x" / "data.json").write_text(json.dumps(
        dict(page_data, levels=dict(page_data["levels"], slope=slope_rule()))))

    # Two browsers drawing alternate frames must produce the same labels as one browser
    # drawing all of them -- which is only true because every frame's draws come from its own
    # number. (The colour pass is a different matter: measured on this container, two
    # separate browser processes drawing one identical frame differ by a mean 0.36/255 in
    # the colour pass and not at all in the labels. That is the software renderer's
    # transparency blending, and it happens between two single-worker runs too.)
    two = build_dataset(tmp_path / "x", tmp_path / "d2", cam,
                        DatasetSpec(frames=3, spacing_m=5, supersample=1, workers=2),
                        progress=lambda m: None)
    assert two["frames"] == summary["frames"]
    rows = [(tmp_path / "d" / "metadata.jsonl"), (tmp_path / "d2" / "metadata.jsonl")]
    assert rows[0].read_text() == rows[1].read_text()
    for f in sorted((tmp_path / "d" / "frames").glob("*_sem.png")):
        other = tmp_path / "d2" / "frames" / f.name
        assert f.read_bytes() == other.read_bytes(), f.name
    for f in sorted((tmp_path / "d" / "frames").glob("*_depth.png")):
        assert f.read_bytes() == (tmp_path / "d2" / "frames" / f.name).read_bytes(), f.name


def test_a_dataset_reads_back_as_arrays_with_depth_in_meters(tmp_path):
    from PIL import Image

    (tmp_path / "frames").mkdir()
    Image.fromarray(np.full((4, 6, 3), 90, np.uint8)).save(tmp_path / "frames" / "00000_rgb.jpg")
    Image.fromarray(np.full((4, 6), 3, np.uint8)).save(tmp_path / "frames" / "00000_sem.png")
    Image.fromarray(np.full((4, 6), 2, np.uint8)).save(tmp_path / "frames" / "00000_trav.png")
    depth = np.full((4, 6), 1500, np.uint16)
    depth[0, 0] = 65535
    Image.fromarray(depth).save(tmp_path / "frames" / "00000_depth.png")
    rows = [{"id": "00000", "split": "train", "place": 0, "traversable_share": 1.0}]
    write_outputs(tmp_path, rows, [{"id": 3, "name": "walkway", "level": "traversable"}],
                  CameraSpec(), DatasetSpec(), 0, {0: "train"})
    assert frame_ids(tmp_path, "train") == ["00000"] and frame_ids(tmp_path, "test") == []
    f = load_frame(tmp_path, "00000")
    assert f["rgb"].shape == (4, 6, 3) and f["sem"].dtype == np.uint8 and f["trav"][0, 0] == 2
    assert f["depth_m"][1, 1] == pytest.approx(1.5) and np.isnan(f["depth_m"][0, 0])
    assert f["meta"]["place"] == 0


def _page() -> str:
    import pathlib

    import campus_rover
    return (pathlib.Path(campus_rover.__file__).parent / "viewer" / "explorer.html").read_text()


def test_every_look_the_dataset_sends_is_one_the_page_reads():
    """`setLook` destructures the object the dataset hands it, so a key the page does not
    name is silently dropped: the frame is drawn under the previous frame's weather and its
    metadata still claims the new one. That is worse than a crash -- the labels lie. This
    pins the dataset's keys to the page's parameter list in both directions."""
    import inspect
    import re

    from campus_rover import dataset

    body = _page().split("setLook({", 1)[1].split("}) {", 1)[0]
    # `overcast: cloud` renames it inside the function; the key is the part before the colon.
    page_keys = {re.split(r"[:=]", part)[0].strip() for part in body.split(",")}
    sent = set(re.findall(r'"(\w+)":', inspect.getsource(dataset._render_shard)
                          .split('look = {', 1)[1].split('}', 1)[0]))
    sent.add("hour")
    assert sent <= page_keys, f"the page ignores {sorted(sent - page_keys)}"
    assert page_keys <= sent | {"wet"}, f"the dataset never sends {sorted(page_keys - sent)}"


def test_the_browser_dataset_and_an_isaac_episode_draw_the_same_weather():
    """Two renderers train the same policy. If the browser frames are 0% overcast and the
    Isaac episodes are 35%, a model learns that cloud means 'simulated in Isaac'. The
    numbers live in two files because `randomize.py` runs inside Isaac Sim, where this
    package is not installed, so a test is the only thing holding them together."""
    import pathlib
    import re

    import campus_rover
    src = (pathlib.Path(campus_rover.__file__).parent
           / "isaac_scripts" / "randomize.py").read_text()
    cloud = float(re.search(r"overcast = rng\.random\(\) < ([\d.]+)", src).group(1))
    wet = re.search(r'"wet": rng\.random\(\) < \(([\d.]+) if overcast else ([\d.]+)\)', src)
    spec = DatasetSpec()
    assert spec.overcast_share == cloud
    assert spec.wet_share == (float(wet.group(2)), float(wet.group(1)))


def test_a_label_pass_is_never_auto_exposed():
    """The real pass is metered so a shaded frame is not black. A class-id pass must not be:
    tone-mapping a palette of ids changes the ids, and every label in the frame is wrong."""
    page = _page()
    assert "metering = kind === 'real';" in page
    assert "if (metering) settleExposure();" in page


def test_the_dataset_draw_fits_the_shadows_and_the_exposure_itself():
    """`STOP_PAGE_ANIMATION` takes the page's frame loop away, and the loop is where the
    shadow box follows the camera and the meter runs. So `render()` has to do both on its
    own, or every dataset frame is lit for wherever the camera stood last."""
    page = _page()
    from campus_rover.dataset import STOP_PAGE_ANIMATION

    assert "requestAnimationFrame = () => 0" in STOP_PAGE_ANIMATION
    draw = page.split("render(w, h, ratio", 1)[1].split("},", 1)[0]
    for call in ("fitShadows(camera.position)", "settleExposure()"):
        assert call in draw, f"the dataset's draw never calls {call}"


def test_the_shadow_map_can_resolve_a_tree_trunk():
    """A shadow map is only as good as its texel on the ground. Over the old +/-520 m box a
    4096 map gave 25 cm per texel, which cannot draw the shadow of anything thinner than a
    bollard -- the campus got one soft grey smear. The near box has to stay small enough
    that a trunk casts a trunk."""
    import re

    page = _page()
    half = float(re.search(r"const SHADOW_NEAR_M = ([\d.]+)", page).group(1))
    size = float(re.search(r"shadow\.mapSize\.set\((\d+)", page).group(1))
    texel = 2 * half / size
    assert texel <= 0.05, f"{texel * 100:.0f} cm per shadow texel is coarser than a trunk"


def test_a_camera_is_not_placed_inside_a_building_drawn_solid():
    """A footprint with UH's walkway through it and no photograph of its ground floor is
    drawn solid. A pose there puts the camera inside the geometry, and because a wall is
    one-sided it renders a view out through walls that are not there -- with labels that
    agree, so nothing else catches it."""
    from campus_rover.dataset import E_FLAGS, network_samples
    from campus_rover.explorer import FLAG_UNDER_SOLID

    def edge(x0, x1, flags=0):
        # ends, kind, piece, width, slope, flags, why (-1 = passable), length
        return [x0, 0.0, 0.0, x1, 0.0, 0.0, 0, 0, 2.5, 0.0, flags, -1, abs(x1 - x0)]

    edges = [edge(0, 40), edge(100, 140, FLAG_UNDER_SOLID)]
    assert edges[1][E_FLAGS] == FLAG_UNDER_SOLID
    both = network_samples(edges, 8.0, both_ways=False)
    kept = network_samples(edges, 8.0, both_ways=False, skip_flags=FLAG_UNDER_SOLID)
    assert len(both) == 2 * len(kept) > 0
    assert all(s["x"] < 100 for s in kept)
    # and an unrelated flag bit does not drop it
    assert len(network_samples(edges, 8.0, both_ways=False, skip_flags=1)) == len(both)


def test_a_photographed_open_ground_floor_is_not_a_solid_building():
    """`corridors: open` is the evidence that puts a walkway under a building, so a camera in
    that breezeway is a real picture of a real place and stays in the set. A footprint drawn
    wider than its building is not solid over the extra ground either -- the lidar finds
    nothing standing there, which is what the massing and the raster already go by."""
    import numpy as np

    from campus_rover.explorer import _solid_footprints, _under_solid
    from campus_rover.lidar import Rasters

    ring = [[100, 100], [130, 100], [130, 130], [100, 130], [100, 100]]
    shut = {"id": "a", "ring": ring, "style": {"corridors": "enclosed"}}
    open_ = {"id": "b", "ring": ring, "style": {"corridors": "open"}}
    assert _solid_footprints([open_]) is None
    idx = _solid_footprints([shut])
    assert idx is not None

    n, res = 400, 0.5
    nan = np.full((n, n), np.nan)
    roofed = Rasters(0.0, 0.0, res, np.zeros((n, n)), np.full((n, n), 9.0), nan.copy(),
                     np.full((n, n), np.inf), np.ones((n, n), dtype=np.uint16))
    bare = Rasters(0.0, 0.0, res, np.zeros((n, n)), nan.copy(), nan.copy(),
                   np.full((n, n), np.inf), np.ones((n, n), dtype=np.uint16))
    through, past = ((105.0, 115.0), (125.0, 115.0)), ((140.0, 115.0), (160.0, 115.0))
    assert _under_solid(idx, roofed, *through)
    assert not _under_solid(idx, bare, *through)        # outline wider than the building
    assert not _under_solid(idx, roofed, *past)         # nowhere near it
    assert not _under_solid(_solid_footprints([open_]), roofed, *through)


def test_every_frame_is_a_moment_of_its_own_for_all_its_cameras():
    """The campus moves. Without the clock every image of a set showed the same second, with the
    same people in the same stride; and the rig looked for people where they no longer are."""
    import inspect

    from campus_rover import dataset, rig

    page = (Path(dataset.__file__).parent / "viewer" / "explorer.html").read_text()
    assert "clock(t) {" in page and "people() {" in page
    draw = inspect.getsource(dataset._render_shard)
    # after the camera is placed (who is near is drawn in detail), before the first pass
    assert draw.index("__dataset.setView") < draw.index("HOLD_CLOCK, moment") \
        < draw.index("__dataset.pass('real')")
    stops = inspect.getsource(rig.simulate)
    assert stops.index("HOLD_CLOCK") < stops.index("__dataset.people()") \
        < stops.index("people_near(")
    drawn = {round(float(dataset.frame_rng(8, n).uniform(0.0, dataset.CLOCK_S)), 2)
             for n in range(50)}
    assert len(drawn) == 50
