"""The dataset auditor. Each test breaks a good dataset in one way and checks the audit
notices -- a check that cannot fail is not a check."""

import json

import numpy as np
import pytest
from PIL import Image

from campus_rover.dataset_audit import audit, report

# sky, walkway (traversable), grass (conditional), person (dynamic)
SEM = {"0": "sky", "3": "walkway", "8": "grass", "40": "person"}
LEVEL = {"walkway": "traversable", "grass": "conditional", "person": "dynamic"}
TRAV_OF = {0: 255, 3: 2, 8: 1, 40: 3}
H, W = 24, 32


def _sem_image(frame: int) -> np.ndarray:
    """Sky on top, then grass, then walkway, with a person standing in the middle."""
    sem = np.zeros((H, W), np.uint8)
    sem[8:14] = 8
    sem[14:] = 3
    sem[10:20, 12 + (frame % 4): 18 + (frame % 4)] = 40
    return sem


def build(tmp_path, frames=6, places=3):
    """A dataset that passes every check, to break one piece at a time."""
    root = tmp_path / "ds"
    (root / "frames").mkdir(parents=True)
    rows = []
    for n in range(frames):
        fid = f"{n:05d}"
        sem = _sem_image(n)
        trav = np.vectorize(TRAV_OF.get)(sem).astype(np.uint8)
        depth = np.full((H, W), 4000, np.uint16)
        depth[sem == 0] = 65535
        rgb = np.dstack([sem * 3 + 40] * 3).astype(np.uint8)
        Image.fromarray(rgb).save(root / "frames" / f"{fid}_rgb.jpg", quality=98)
        Image.fromarray(sem).save(root / "frames" / f"{fid}_sem.png")
        Image.fromarray(trav).save(root / "frames" / f"{fid}_trav.png")
        Image.fromarray(depth).save(root / "frames" / f"{fid}_depth.png")
        place = n % places
        split = ("train" if place < int(places * 0.6)
                 else "val" if place < int(places * 0.8) else "test")
        total = float(sem.size)
        shares = {SEM[str(int(i))]: round(int(c) / total, 4)
                  for i, c in zip(*np.unique(sem, return_counts=True), strict=True)}
        rows.append({"id": fid, "place": place, "split": split,
                     "hour": 9.33 + place % 3, "wet": bool(n % 2), "overcast": bool(n % 3 == 0),
                     "agents": True, "classes": shares, "traversable_share": 0.4})
    (root / "metadata.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    (root / "classes.json").write_text(json.dumps({
        "sem": SEM, "sem_level": LEVEL, "sem_graded": ["grass", "walkway"],
        "slope_rule": {"free_slope": 0.083, "blocked_slope": 0.15,
                       "surfaces": ["grass", "walkway"]},
        "trav": {"0": "blocked", "1": "conditional", "2": "traversable", "3": "dynamic",
                 "255": "sky"}, "depth": "uint16 mm"}))
    (root / "dataset.json").write_text(json.dumps({"intrinsics": {"lens": {}}}))
    return root


def checks(result) -> set:
    return {p["check"] for p in result["problems"]}


def test_a_sound_dataset_passes_every_check(tmp_path):
    r = audit(build(tmp_path, frames=24, places=12))
    assert r["problems"] == [], report(r)
    assert r["frames"] == 24 and r["checked"] == 24
    assert r["splits"]["train"]["places"] >= 2
    assert "walkway" in r["class_share"]
    assert "every check passed" in report(r)


def test_a_label_pass_framed_one_pixel_off_is_caught(tmp_path):
    """The failure this whole module exists for. Shift the label pass by a pixel against the
    colour pass -- what a sensor sized per supersample, or a warp applied to one pass and not
    another, would do -- and nothing crashes, nothing looks wrong, and every silhouette in
    the dataset is a pixel out."""
    root = build(tmp_path)
    f = root / "frames" / "00002_trav.png"
    trav = np.asarray(Image.open(f))
    Image.fromarray(np.roll(trav, 1, axis=0)).save(f)
    r = audit(root)
    assert "trav is sem put through the level table" in checks(r)
    bad = [p for p in r["problems"] if p["frame"] == "00002"][0]
    assert "grass" in bad["detail"] or "walkway" in bad["detail"], bad["detail"]
    assert r["counts"]["trav_mismatch_frames"] == 1


def test_a_class_the_page_draws_but_does_not_name_is_caught(tmp_path):
    """An id in the image with no row in classes.json: the model trains on a class nobody
    can name, and every report of it silently calls it by its number."""
    root = build(tmp_path)
    f = root / "frames" / "00001_sem.png"
    sem = np.asarray(Image.open(f)).copy()
    sem[0:3, 0:3] = 77
    Image.fromarray(sem).save(f)
    r = audit(root)
    assert "every class id is in classes.json" in checks(r)
    assert "77" in [p for p in r["problems"] if "class id" in p["check"]][0]["detail"]


def test_sky_that_the_depth_pass_drew_close_is_caught(tmp_path):
    """Sem and depth are two renders of one scene. Sky in one and four metres away in the
    other means the passes disagree about the world, and the depth labels are not safe."""
    root = build(tmp_path)
    f = root / "frames" / "00003_depth.png"
    depth = np.asarray(Image.open(f)).copy()
    depth[0:6, :] = 2500
    Image.fromarray(depth).save(f)
    r = audit(root)
    assert "sky in sem is far in depth" in checks(r)


def test_far_geometry_reading_as_far_is_not_called_a_problem(tmp_path):
    """The other direction is legitimate: a wall 80 m off is beyond the depth range and is
    not sky. Flagging it would bury the real disagreements in noise."""
    root = build(tmp_path)
    f = root / "frames" / "00004_depth.png"
    depth = np.asarray(Image.open(f)).copy()
    depth[20:, :] = 65535                       # the far end of the walkway
    Image.fromarray(depth).save(f)
    r = audit(root)
    assert "sky in sem is far in depth" not in checks(r)
    assert r["counts"]["sky_only_in_depth_px"] > 0


def test_a_place_in_two_splits_is_caught(tmp_path):
    """Whole places are held out so a test score measures new ground. One place on both
    sides turns that score into a memory score, and the number still looks respectable."""
    root = build(tmp_path)
    rows = [json.loads(line) for line in (root / "metadata.jsonl").read_text().splitlines()]
    rows[1]["split"] = "train"                  # place 1 now in train as well as val
    (root / "metadata.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    r = audit(root)
    assert "a place belongs to one split" in checks(r)
    assert "memory" in [p for p in r["problems"] if "split" in p["check"]][0]["detail"]


def test_a_held_out_split_drawn_from_one_place_is_caught(tmp_path):
    """val and test exist to measure new ground. Each from a single place gives a number with
    no spread -- it still looks like a score, which is why it needs saying out loud."""
    root = build(tmp_path, frames=6, places=3)          # val and test get one place each
    r = audit(root)
    assert "each held-out split spans more than one place" in checks(r)
    said = [p for p in r["problems"] if "span" in p["check"]]
    assert {"val", "test"} == {w for p in said for w in ("val", "test") if w in p["detail"]}
    assert not any("train is" in p["detail"] for p in said)   # train is meant to be narrow


def test_splits_spread_over_several_places_pass(tmp_path):
    root = build(tmp_path, frames=24, places=12)
    r = audit(root)
    assert "each held-out split spans more than one place" not in checks(r)


def test_a_metadata_row_describing_another_frame_is_caught(tmp_path):
    """The class shares were computed in memory while the frame was written. If they no
    longer match the file, the rows and the images have come apart."""
    root = build(tmp_path)
    rows = [json.loads(line) for line in (root / "metadata.jsonl").read_text().splitlines()]
    rows[0]["classes"] = {"walkway": 0.9, "sky": 0.1}
    (root / "metadata.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    r = audit(root)
    assert "the metadata row describes this frame" in checks(r)


def test_a_frame_with_no_row_and_a_row_with_no_frame_are_both_caught(tmp_path):
    root = build(tmp_path)
    rows = [json.loads(line) for line in (root / "metadata.jsonl").read_text().splitlines()]
    rows[-1]["id"] = "09999"
    (root / "metadata.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    r = audit(root)
    assert "every frame has a metadata row" in checks(r)
    assert "every metadata row has a frame" in checks(r)


def test_passes_of_different_sizes_are_caught_before_anything_else(tmp_path):
    """A size mismatch would make every later check raise instead of report, so it has to be
    found first and the frame skipped."""
    root = build(tmp_path)
    Image.fromarray(np.zeros((H + 4, W, 3), np.uint8)).save(
        root / "frames" / "00000_rgb.jpg", quality=98)
    r = audit(root)
    assert "the four passes are one size" in checks(r)
    assert r["checked"] == 6                     # it reported rather than raised


def test_a_sample_spans_the_set_instead_of_its_first_frames(tmp_path):
    """Checking the first three frames of two hundred checks one stretch of one route. The
    sample has to be spread, or a problem that starts halfway along is invisible."""
    root = build(tmp_path, frames=12, places=4)
    f = root / "frames" / "00011_trav.png"
    Image.fromarray(np.roll(np.asarray(Image.open(f)), 1, axis=0)).save(f)
    r = audit(root, sample=4)
    assert r["checked"] == 4
    assert "trav is sem put through the level table" in checks(r)


def test_an_empty_folder_says_so_rather_than_raising(tmp_path):
    (tmp_path / "frames").mkdir(parents=True)
    r = audit(tmp_path)
    assert r["frames"] == 0
    assert "frames exist" in checks(r)
    assert "no *_rgb.jpg" in r["problems"][0]["detail"]


def test_the_report_counts_the_weather_the_set_was_drawn_in(tmp_path):
    """A dataset that is 100 % clear noon is a dataset with one lighting condition, and the
    report should say so before anyone trains on it."""
    r = audit(build(tmp_path, frames=6, places=3))
    assert 0.0 < r["weather"]["overcast"] < 1.0
    assert 0.0 < r["weather"]["wet"] < 1.0
    assert len(r["weather"]["hours"]) == 3
    assert "overcast" in report(r)


def test_a_placeholder_camera_is_said_out_loud(tmp_path):
    root = build(tmp_path)
    (root / "dataset.json").write_text(json.dumps(
        {"intrinsics": {"lens": {"placeholder": True}}}))
    assert audit(root)["placeholder_camera"] is True
    assert "placeholder" in report(audit(root))


@pytest.mark.parametrize("share", [0.99, 0.5])
def test_a_frame_that_is_almost_all_one_class_is_counted(tmp_path, share):
    root = build(tmp_path)
    f = root / "frames" / "00005_sem.png"
    sem = np.asarray(Image.open(f)).copy()
    cut = int(H * share)
    sem[:cut] = 3
    Image.fromarray(sem).save(f)
    trav = np.vectorize(TRAV_OF.get)(sem).astype(np.uint8)
    Image.fromarray(trav).save(root / "frames" / "00005_trav.png")
    depth = np.asarray(Image.open(root / "frames" / "00005_depth.png")).copy()
    depth[sem != 0] = 4000
    Image.fromarray(depth).save(root / "frames" / "00005_depth.png")
    r = audit(root)
    assert r["counts"].get("degenerate_frames", 0) == (1 if share > 0.95 else 0)


# ---- the grade may lower a surface's level, and nothing else -----------------------------


def _retrav(root, fid, fn):
    """Rewrite one frame's trav image through `fn(sem, trav)`."""
    sem = np.asarray(Image.open(root / "frames" / f"{fid}_sem.png"))
    trav = np.asarray(Image.open(root / "frames" / f"{fid}_trav.png")).copy()
    Image.fromarray(fn(sem, trav)).save(root / "frames" / f"{fid}_trav.png")


def test_a_steep_walkway_labelled_conditional_is_not_a_mistake(tmp_path):
    """The whole point of the slope rule: a walkway may read below its class level."""
    root = build(tmp_path, frames=24, places=12)

    def steep(sem, trav):
        trav[(sem == 3) & (np.arange(H)[:, None] > 18)] = 1       # the near half is steep
        trav[(sem == 8)] = 0                                      # a grass bank past 15 %
        return trav

    _retrav(root, "00002", steep)
    r = audit(root)
    assert r["problems"] == [], report(r)
    assert "ground the grade moved off its class level" in r["counts"]


def test_a_walkway_labelled_more_drivable_than_its_class_is_a_mistake(tmp_path):
    root = build(tmp_path)
    _retrav(root, "00002", lambda sem, trav: np.where(sem == 8, 2, trav).astype(np.uint8))
    assert "trav is sem put through the level table" in checks(audit(root))


def test_the_grade_cannot_be_blamed_for_a_building_or_a_person(tmp_path):
    """Only a surface the rover stands on is graded. A person who reads as blocked is a bug."""
    root = build(tmp_path)
    _retrav(root, "00003", lambda sem, trav: np.where(sem == 40, 0, trav).astype(np.uint8))
    assert "trav is sem put through the level table" in checks(audit(root))


def test_a_set_with_no_slope_rule_still_demands_the_class_level_exactly(tmp_path):
    """An older set has no `sem_graded`, so nothing may move at all."""
    root = build(tmp_path)
    c = json.loads((root / "classes.json").read_text())
    del c["sem_graded"]
    (root / "classes.json").write_text(json.dumps(c))
    _retrav(root, "00002", lambda sem, trav: np.where(sem == 3, 1, trav).astype(np.uint8))
    assert "trav is sem put through the level table" in checks(audit(root))


def test_a_canopy_pixel_is_overhead_and_a_trunk_pixel_is_blocked(tmp_path):
    """The two halves of a tree carry different levels, and neither may take the other's."""
    root = build(tmp_path, frames=24, places=12)
    c = json.loads((root / "classes.json").read_text())
    c["sem"]["50"] = "canopy"
    c["sem_level"]["canopy"] = "overhead"
    c["sem_level"]["tree"] = "blocked"
    c["sem"]["51"] = "tree"
    (root / "classes.json").write_text(json.dumps(c))

    def two_trees(sem, trav):
        sem = sem.copy()
        sem[0:6, 0:8] = 50                      # a crown high in the frame
        sem[14:, 0:3] = 51                      # the trunk, reaching the ground
        trav[0:6, 0:8] = 4
        trav[14:, 0:3] = 0
        Image.fromarray(sem).save(root / "frames" / "00002_sem.png")
        return trav

    _retrav(root, "00002", two_trees)
    row = [json.loads(line) for line in (root / "metadata.jsonl").read_text().splitlines()]
    sem = np.asarray(Image.open(root / "frames" / "00002_sem.png"))
    for r in row:                               # keep the metadata honest about the change
        if r["id"] == "00002":
            r["classes"] = {c["sem"][str(int(i))]: round(int(n) / sem.size, 4)
                            for i, n in zip(*np.unique(sem, return_counts=True), strict=True)}
    (root / "metadata.jsonl").write_text("\n".join(json.dumps(r) for r in row) + "\n")
    r = audit(root)
    assert r["problems"] == [], report(r)

    # and a crown labelled blocked is now a mistake, not the old default
    _retrav(root, "00002", lambda sem, trav: np.where(sem == 50, 0, trav).astype(np.uint8))
    assert "trav is sem put through the level table" in checks(audit(root))


def _flat_set(tmp_path, raster_level, h=1.0, n=120, raster_cls=None,
              names=("unknown",), camera_level=None, camera_cls=None):
    """A frame looking north over flat ground, with a depth pass worked out by hand.

    The camera is at the origin of a 1 m grid, yaw 0 (viewer forward -z, site north), pitch 0.
    For a pixel below the horizon the ground is at world y = -h, so the depth along the axis
    is h * fy / (v - cy) and the point lands h * fy / (v - cy) metres north of the camera.
    """
    import json

    import numpy as np
    from PIL import Image

    from campus_rover.traversal import save_grid

    fx = fy = 100.0
    cx = cy = n / 2.0
    root = tmp_path / "set"
    (root / "frames").mkdir(parents=True)
    ys, xs = np.mgrid[0:n, 0:n]
    below = ys > cy + 2
    dz = np.zeros((n, n))
    dz[below] = h * fy / (ys[below] - cy)
    depth = np.clip(dz * 1000.0, 0, 65000).astype(np.uint16)
    north = np.where(below, dz, 0.0)                      # metres north of the camera
    drawn = camera_level(north) if camera_level else np.where(north < 10.0, 2, 0)
    trav = np.where(below, drawn, 3).astype(np.uint8)
    Image.fromarray(depth).save(root / "frames" / "00000_depth.png")
    Image.fromarray(trav).save(root / "frames" / "00000_trav.png")
    if camera_cls is not None:
        ids, sem_names = camera_cls
        Image.fromarray(np.where(below, ids(north), 0).astype(np.uint8)).save(
            root / "frames" / "00000_sem.png")
        (root / "classes.json").write_text(json.dumps(
            {"sem": {str(i): n for i, n in enumerate(sem_names)}}))
    (root / "dataset.json").write_text(json.dumps(
        {"intrinsics": {"fx": fx, "fy": fy, "cx": cx, "cy": cy}}))
    (root / "metadata.jsonl").write_text(json.dumps(
        {"id": "00000", "site_xy": [500.0, 500.0], "yaw_deg": 0.0, "pitch_deg": 0.0,
         "camera_height_m": h}) + "\n")

    cells = 200
    lvl = np.zeros((cells, cells), np.uint8)
    for r in range(cells):           # row r covers y0 + r*res, i.e. r*0.5 m north of y0
        lvl[r, :] = raster_level(r * 0.5)
    cl = np.zeros((cells, cells), np.uint8)
    if raster_cls is not None:
        for r in range(cells):
            cl[r, :] = raster_cls(r * 0.5)
    grid = {"level": lvl, "slope": np.zeros((cells, cells), np.float32),
            "cost": np.zeros((cells, cells), np.float32),
            "cls": cl, "names": list(names),
            "x0": 500.0 - cells * 0.25, "y0": 500.0, "res": 0.5}
    save_grid(grid, tmp_path / "trav.npz")
    return root, tmp_path / "trav.npz"


def test_unprojecting_the_depth_pass_lands_where_the_raster_says_it_should():
    """The camera and the raster are built by different code over different structures, so
    this is the one check that can catch either of them being wrong about the same ground."""
    import tempfile
    from pathlib import Path

    from campus_rover.dataset_audit import compare_raster

    with tempfile.TemporaryDirectory() as td:
        root, grid = _flat_set(Path(td), lambda north: 2 if north < 10.0 else 0)
        out = compare_raster(root, grid, radius_m=25.0, band_m=0.25)
    assert out["frames"] == 1 and out["ground_px"] > 2000
    assert out["agree"] > 0.99, out["pairs"]
    assert not out["no_raster_px"]


def test_a_cell_with_no_land_cover_is_not_the_camera_being_wrong():
    """255 means the raster has no polygon there, not that the picture disagrees. Counting it
    as a disagreement would put a floor under the number that no fix could lift."""
    import tempfile
    from pathlib import Path

    from campus_rover.dataset_audit import compare_raster

    with tempfile.TemporaryDirectory() as td:
        root, grid = _flat_set(Path(td), lambda north: 2 if north < 10.0 else 255)
        out = compare_raster(root, grid, radius_m=25.0, band_m=0.25)
    assert out["agree"] > 0.99, out["pairs"]          # the mapped half still agrees
    assert out["no_raster_px"] > 0
    assert all(p["raster"] != "unknown" for p in out["pairs"])


def test_a_disagreement_names_the_land_cover_the_raster_has_under_it():
    """Knowing that 4 % of the ground is "raster traversable, camera conditional" says a fix
    is needed. Knowing that nearly all of it sits on one land-cover class says which fix, so
    the matrix carries the classes the raster has under each cell of disagreement.

    Here the near ground is drawn conditional by the camera and traversable by the raster,
    and the raster calls that ground `curb` -- which is the answer: look at the curbs.
    """
    import tempfile
    from pathlib import Path

    from campus_rover.dataset_audit import compare_raster, report

    with tempfile.TemporaryDirectory() as td:
        root, grid = _flat_set(Path(td), lambda north: 2,
                               raster_cls=lambda north: 1 if north < 10.0 else 2,
                               names=("unknown", "curb", "walkway"))
        out = compare_raster(root, grid, radius_m=25.0, band_m=0.25)
    bad = [p for p in out["pairs"] if p["raster"] != p["camera"]]
    assert bad, out["pairs"]
    # the camera calls everything past 10 m blocked, and out there the raster says walkway
    assert bad[0]["raster"] == "traversable" and bad[0]["camera"] == "blocked"
    assert [c["cls"] for c in bad[0]["land_cover"]] == ["walkway"]
    assert bad[0]["land_cover"][0]["share"] > 0.9
    # an agreeing cell is not given a breakdown: there is nothing to look into
    agree = [p for p in out["pairs"] if p["raster"] == p["camera"]]
    assert agree and all(p["land_cover"] == [] for p in agree)
    assert "on walkway" in report({"frames": 1, "checked": 1, "splits": {}, "problems": [],
                                  "vs_raster": out})


def test_a_disagreement_at_a_cell_boundary_is_told_from_a_real_conflict(tmp_path):
    """A 0.5 m cell holding a 0.2 m curb is blocked for the planner and mostly pavement in
    the picture: a pixel a few centimetres over the line is the grid, not the two models
    differing. So each disagreement says how much of it touches a cell the camera's own
    answer would have been right about -- nearly all of it means resolution, little of it
    means something is actually wrong."""
    from campus_rover.dataset_audit import compare_raster

    def blocked_at(lo, hi):
        return lambda y: 0 if lo <= y < hi else 2

    def row(res, raster, camera):
        for p in res["pairs"]:
            if p["raster"] == raster and p["camera"] == camera:
                return p
        raise AssertionError(f"no {raster} -> {camera} pair in {res['pairs']}")

    # one cell of blocked in a field of traversable: every pixel of it is against the edge
    thin = compare_raster(*_flat_set(tmp_path / "thin", blocked_at(4.0, 4.5)))
    assert row(thin, "blocked", "traversable")["edge"] == 1.0

    # six metres of it: the middle is nowhere near a cell the camera agrees with
    wide = compare_raster(*_flat_set(tmp_path / "wide", blocked_at(2.0, 8.0)))
    assert row(wide, "blocked", "traversable")["edge"] < 0.5

    # and agreement itself is not given an edge share: there is nothing to explain
    assert all(p["edge"] is None for p in wide["pairs"] if p["raster"] == p["camera"])
    # nor is an answer the raster cannot give: no cell of it is `dynamic`, so there is no
    # edge of one to be near, and 0 % would read as a conflict that is not there
    crowd = compare_raster(*_flat_set(tmp_path / "crowd", blocked_at(2.0, 8.0),
                                      camera_level=lambda north: np.where(north < 5.0, 3, 2)))
    assert row(crowd, "blocked", "dynamic")["edge"] is None
    assert row(crowd, "blocked", "traversable")["edge"] is not None


def test_a_disagreement_also_names_what_the_camera_drew_there(tmp_path):
    """Half a row is what the raster has under it; the other half is what the camera drew.
    "the raster has a building, the camera drew walkway" is a footprint laid over a surveyed
    path; "the raster has a building, the camera drew a building slab" is the same ground
    called by two names. Without both, a row says a fix is needed but not which."""
    from campus_rover.dataset_audit import compare_raster

    res = compare_raster(*_flat_set(
        tmp_path,
        lambda y: 0 if y < 5.0 else 2,                       # the raster blocks the near half
        camera_level=lambda north: np.full(north.shape, 2),  # the camera calls it all open
        camera_cls=(lambda north: np.where(north < 5.0, 1, 2), ("sky", "walkway", "grass"))))
    row = next(p for p in res["pairs"]
               if p["raster"] == "blocked" and p["camera"] == "traversable")
    assert [c["cls"] for c in row["drawn"]] == ["walkway"]
    assert row["drawn"][0]["share"] == 1.0
    # and the agreeing half is not given one: there is nothing to explain
    same = next(p for p in res["pairs"] if p["raster"] == p["camera"])
    assert same["drawn"] == []


def test_a_set_with_no_class_pass_simply_has_nothing_to_say_about_it(tmp_path):
    """An older set, or one whose class pass failed, still gets the rest of the audit."""
    from campus_rover.dataset_audit import compare_raster

    res = compare_raster(*_flat_set(tmp_path, lambda y: 0 if y < 5.0 else 2))
    assert res["ground_px"] > 0
    assert all(p["drawn"] == [] for p in res["pairs"])
