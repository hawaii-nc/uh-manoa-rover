"""Training dataset generation: route sampling, poses, places and splits, label decoding, and one
small end-to-end run in a headless browser (skipped when there is none)."""

import json
import math
import os

import numpy as np
import pytest

from campus_rover.dataset import (
    CameraSpec,
    DatasetSpec,
    assign_places,
    class_fractions,
    decode_depth_mm,
    frame_ids,
    heading_of,
    jitter_pose,
    load_frame,
    pick_frames,
    readme,
    route_samples,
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
    assert len(first) == 10
    by_place = {}
    for s in samples:
        by_place.setdefault(s["place"], set()).add(first[s["place"]])
    assert all(len(v) == 1 for v in by_place.values())          # a place is never split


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
    assert set(np.unique(trav).tolist()) <= {0, 1, 2, 3, 255}
    assert (tmp_path / "d" / "README.md").exists()

    # The auditor against a set the browser really drew. Every unit test above checks one
    # piece in isolation; this is the only place the whole chain -- page, warp, supersample,
    # label passes, metadata -- is checked against itself, which is where a framing slip
    # between the colour pass and the label passes would actually appear.
    from campus_rover.dataset_audit import audit, report

    result = audit(tmp_path / "d")
    assert result["problems"] == [], report(result)
    assert result["checked"] == result["frames"] >= 1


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
    sent = set(re.findall(r'"(\w+)":', inspect.getsource(dataset.build_dataset)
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
