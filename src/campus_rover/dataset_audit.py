"""Check a built dataset before anything trains on it.

A dataset fails quietly. If the colour pass and the label passes are framed a pixel apart,
or a class the page drew is missing from the table, or the depth pass disagrees with the
segmentation about where the sky is, nothing crashes and nothing looks wrong -- a model just
learns something slightly untrue and nobody finds out until it is on the rover. These are
the checks that would catch it, run over every frame on disk.

Each check is a question about two files that were written by different code paths and must
agree. The point is the disagreement, not the individual value:

- `sem` and `trav` are two renders of the same geometry through two different shaders. Put
  each `sem` id through the class table's own level and it has to come out as the `trav`
  value at that pixel. This is the check that catches a framing or warp mismatch: shift one
  pass by a pixel and every silhouette in the frame disagrees.
- `sem` and `depth` are two more. Sky is class 0 and sky is "farther than 65 m"; a pixel
  that is one and not the other is a pixel where the two passes drew different worlds.
- The metadata's class shares were computed from the `sem` array in memory; recomputing them
  from the file on disk has to give the same answer, or the row belongs to another frame.
- Places are the unit of the split. A place that appears in two splits means a model is
  tested on ground it trained on, and the score is a memory score.

Nothing here opens a browser or needs the site: it reads a finished dataset folder.
"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import numpy as np

SKY_ID = 0
SKY_TRAV = 255
DEPTH_FAR = 65535
TRAV_DYNAMIC = 3
TRAV_OVERHEAD = 4    # a tree crown the rover drives under: not on its way, not in it
# A frame that is 95 % one class carries almost no signal and skews the class balance of
# everything around it. Not an error -- a camera really can be pressed against a wall -- but
# worth counting, because a run full of them means the route sampling went wrong.
DEGENERATE_SHARE = 0.95


class Problem(dict):
    """One failed check: `check`, `frame` (or None for a whole-set check), `detail`."""


def _frames(root: Path) -> list[str]:
    return sorted(p.name[: -len("_rgb.jpg")] for p in (root / "frames").glob("*_rgb.jpg"))


def audit(root: Path, sample: int | None = None, rng_seed: int = 0) -> dict:
    """Read a dataset folder and report what does not hold together.

    `sample` limits the per-pixel checks to that many frames (chosen evenly across the set,
    so the sample spans the whole route rather than its first stretch); the whole-set checks
    always read every row.
    """
    from PIL import Image

    root = Path(root)
    ids = _frames(root)
    problems: list[Problem] = []
    if not ids:
        return {"frames": 0, "checked": 0, "problems": [
            Problem(check="frames exist", frame=None, detail=f"no *_rgb.jpg under {root}")],
            "counts": {}, "weather": {}, "splits": {}}

    # The tables are written after the last frame, so a folder with frames and no tables is
    # most likely a build still running -- or one that died partway. Either way, say which it
    # is and carry on with the checks that do not need them, instead of raising.
    unfinished = [n for n in ("classes.json", "metadata.jsonl") if not (root / n).exists()]
    if unfinished:
        problems.append(Problem(
            check="the set finished writing", frame=None,
            detail=f"{len(ids)} frames but no {', '.join(unfinished)} -- the tables are "
                   "written last, so this build is either still running or stopped partway"))
    classes = json.loads((root / "classes.json").read_text()) \
        if (root / "classes.json").exists() else {"sem": {}, "sem_level": {}}
    sem_names = {int(k): v for k, v in classes["sem"].items()}
    levels = classes["sem_level"]
    codes = {"blocked": 0, "conditional": 1, "traversable": 2, "dynamic": TRAV_DYNAMIC,
             "overhead": TRAV_OVERHEAD}
    # A surface the rover stands on may read lower than its class because of the grade: a
    # steep walkway is conditional or blocked. Nothing may ever read *higher* than its class,
    # and nothing that is not a surface may move at all -- a building pixel is blocked, full
    # stop. So each class gets the set of codes it is allowed, not one code.
    graded = set(classes.get("sem_graded") or [])
    allowed = {}
    for name, lvl in levels.items():
        code = codes.get(lvl, 0)
        allowed[name] = ({0, 1, 2} if code == 2 else {0, 1}) if name in graded and code in (1, 2) \
            else {code}
    rows = [json.loads(line) for line in
            (root / "metadata.jsonl").read_text().splitlines() if line.strip()] \
        if (root / "metadata.jsonl").exists() else []
    by_id = {r["id"]: r for r in rows}

    # ---- whole-set checks ----------------------------------------------------------
    missing = [] if not rows else [i for i in ids if i not in by_id]
    if missing:
        problems.append(Problem(check="every frame has a metadata row", frame=None,
                                detail=f"{len(missing)} without one: {missing[:5]}"))
    orphan = [r["id"] for r in rows if r["id"] not in set(ids)]
    if orphan:
        problems.append(Problem(check="every metadata row has a frame", frame=None,
                                detail=f"{len(orphan)} without one: {orphan[:5]}"))

    splits: dict[str, set] = {}
    for r in rows:
        splits.setdefault(r["split"], set()).add(r["place"])
    for a, b in (("train", "val"), ("train", "test"), ("val", "test")):
        shared = splits.get(a, set()) & splits.get(b, set())
        if shared:
            problems.append(Problem(
                check="a place belongs to one split", frame=None,
                detail=f"places {sorted(shared)[:6]} are in both {a} and {b}: a score on "
                       f"{b} measures memory of {a}, not transfer"))

    # A split drawn from one place is one stretch of campus under one set of conditions. The
    # number it produces is a real number, but it has no spread: a model that happens to suit
    # that courtyard scores well and nobody learns anything about the rest of the route.
    for name, places in splits.items():
        if name != "train" and len(places) < 2:
            problems.append(Problem(
                check="each held-out split spans more than one place", frame=None,
                detail=f"{name} is {sum(1 for r in rows if r['split'] == name)} frames from "
                       f"place {sorted(places)} alone -- a score on it measures one stretch "
                       f"of route, not the campus. More frames, or a smaller place_m, spread "
                       f"it over more."))

    intr = json.loads((root / "summary.json").read_text())["intrinsics"] \
        if (root / "summary.json").exists() else None
    if intr is None:
        for name in ("camera.json", "dataset.json"):
            if (root / name).exists():
                intr = json.loads((root / name).read_text()).get("intrinsics")
                break

    # ---- per-frame checks ----------------------------------------------------------
    chosen = ids
    if sample and sample < len(ids):
        # Both ends included: the last frames of a run are where a drift shows up, and a
        # stride that starts at 0 and stops short of the end would never look at them.
        span = (len(ids) - 1) / (sample - 1) if sample > 1 else 0.0
        chosen = sorted({ids[round(i * span)] for i in range(sample)})

    counts: Counter = Counter()
    class_px: Counter = Counter()
    for fid in chosen:
        absent = [k for k in ("sem", "trav", "depth")
                  if not (root / "frames" / f"{fid}_{k}.png").exists()]
        if absent:
            problems.append(Problem(check="every frame has all four passes", frame=fid,
                                    detail=f"no {', '.join(absent)} pass"))
            continue
        sem = np.asarray(Image.open(root / "frames" / f"{fid}_sem.png"))
        trav = np.asarray(Image.open(root / "frames" / f"{fid}_trav.png"))
        depth = np.asarray(Image.open(root / "frames" / f"{fid}_depth.png"))
        rgb = np.asarray(Image.open(root / "frames" / f"{fid}_rgb.jpg").convert("RGB"))
        if not (sem.shape == trav.shape == depth.shape == rgb.shape[:2]):
            problems.append(Problem(check="the four passes are one size", frame=fid,
                                    detail=f"sem {sem.shape} trav {trav.shape} "
                                           f"depth {depth.shape} rgb {rgb.shape[:2]}"))
            continue

        seen = set(np.unique(sem).tolist())
        unknown = sorted(i for i in seen if i not in sem_names) if sem_names else []
        if unknown:
            problems.append(Problem(
                check="every class id is in classes.json", frame=fid,
                detail=f"ids {unknown} are drawn but unnamed"))

        # sem -> level -> trav, pixel for pixel. The one check that catches a framing slip.
        # A ground surface may be downgraded for its grade; nothing may be upgraded, and
        # nothing else may move at all.
        trav16 = trav.astype(np.int16)
        wrong = np.zeros(sem.shape, bool)
        downgraded = 0
        for cid in seen:
            name = "sky" if cid == SKY_ID else sem_names.get(int(cid))
            if name is None:
                continue
            here = sem == cid
            ok = {SKY_TRAV} if cid == SKY_ID else allowed.get(name)
            if ok is None:
                continue
            wrong |= here & ~np.isin(trav16, sorted(ok))
            if name in graded:
                downgraded += int((here & (trav16 < codes.get(levels[name], 0))).sum())
        counts["graded_down_px"] += downgraded
        counts["graded_px"] += int(np.isin(sem, [c for c, n in sem_names.items()
                                                 if n in graded]).sum())
        if wrong.any():
            share = float(wrong.mean())
            # which classes disagree, so the report names the thing rather than a number
            bad = Counter(sem_names.get(int(c), str(c))
                          for c in sem[wrong][:20000].tolist())
            problems.append(Problem(
                check="trav is sem put through the level table", frame=fid,
                detail=f"{share:.2%} of pixels hold a level their class cannot have -- a "
                       f"ground surface may read lower for its grade, nothing may read "
                       f"higher; mostly {dict(bad.most_common(4))}"))
            counts["trav_mismatch_frames"] += 1

        sky_sem = sem == SKY_ID
        sky_depth = depth >= DEPTH_FAR
        only_sem = sky_sem & ~sky_depth
        only_depth = sky_depth & ~sky_sem
        # Far geometry legitimately reads as "farther than 65 m" without being sky, so only
        # the other direction is a real disagreement: sky that the depth pass drew close.
        if only_sem.mean() > 0.001:
            problems.append(Problem(
                check="sky in sem is far in depth", frame=fid,
                detail=f"{only_sem.mean():.2%} of pixels are sky in sem but nearer than "
                       f"65 m in depth: the two passes drew different worlds"))
        counts["sky_only_in_depth_px"] += int(only_depth.sum())

        row = by_id.get(fid)
        if row is not None and "classes" in row:
            total = float(sem.size)
            now = {sem_names.get(int(i), str(i)): round(int(c) / total, 4)
                   for i, c in zip(*np.unique(sem, return_counts=True), strict=True)}
            drift = {k: (row["classes"].get(k), v) for k, v in now.items()
                     if abs(row["classes"].get(k, 0.0) - v) > 0.01}
            if drift:
                problems.append(Problem(
                    check="the metadata row describes this frame", frame=fid,
                    detail=f"class shares differ: {dict(list(drift.items())[:4])}"))

        shares = np.bincount(sem.ravel(), minlength=256) / sem.size
        if shares.max() > DEGENERATE_SHARE:
            counts["degenerate_frames"] += 1
        for cid, n in zip(*np.unique(sem, return_counts=True), strict=True):
            class_px[sem_names.get(int(cid), str(cid))] += int(n)
        if (trav == TRAV_DYNAMIC).any():
            counts["frames_with_people_or_vehicles"] += 1

    # With no metadata there is nothing to say about the weather, and reporting 0% overcast
    # would read as "every frame was clear" rather than "nobody has written it down yet".
    weather = {} if not rows else {
        "overcast": round(sum(bool(r.get("overcast")) for r in rows) / max(len(rows), 1), 3),
        "wet": round(sum(bool(r.get("wet")) for r in rows) / max(len(rows), 1), 3),
        "with_people": round(sum(bool(r.get("agents")) for r in rows) / max(len(rows), 1), 3),
        "hours": dict(Counter(round(float(r["hour"]), 2) for r in rows if "hour" in r)),
    }
    total_px = sum(class_px.values()) or 1
    return {
        "frames": len(ids),
        "checked": len(chosen),
        "problems": problems,
        "counts": _readable(counts),
        "weather": weather,
        "splits": {k: {"places": len(v), "frames": sum(1 for r in rows if r["split"] == k)}
                   for k, v in sorted(splits.items())},
        "class_share": {k: round(v / total_px, 4)
                        for k, v in class_px.most_common(14)},
        "placeholder_camera": bool((intr or {}).get("lens", {}).get("placeholder")
                                   or (intr or {}).get("distortion", {}).get("placeholder")),
    }


# ---- against the planner's own raster -----------------------------------------------------

LEVEL_NAMES = {0: "blocked", 1: "conditional", 2: "traversable", TRAV_DYNAMIC: "dynamic",
               TRAV_OVERHEAD: "overhead", 255: "unknown"}


def compare_raster(root: Path, grid_path: Path, sample: int | None = None,
                   radius_m: float = 25.0, band_m: float = 0.25) -> dict:
    """Does the camera call the ground what the planner's raster calls it?

    The strongest check there is, because the two come from different code over different
    data structures: the raster is `build_traversability` rasterizing land-cover polygons,
    the image is the 3D world drawn through a shader. Every pixel with a depth is unprojected
    with the frame's own pose and intrinsics; the ones that land within `band_m` of the
    ground and `radius_m` of the camera are looked up in the raster and compared.

    Perfect agreement is not the target and never will be: the raster blocks a disc of ground
    round every trunk and prop, which in a photograph is still visible pavement beside the
    trunk, and a curb or a low wall is a mesh edge rather than a whole cell. What matters is
    the shape of the disagreement, so the result is the whole matrix, not one number.

    Each disagreement also carries `edge`: the share of its pixels whose raster cell touches
    a cell the camera's own answer would have been right about. A 0.5 m cell holding a 0.2 m
    curb is blocked for the planner and mostly pavement in the picture, and a pixel a few
    centimetres over the line is not the two disagreeing -- it is the grid. A disagreement
    that is nearly all edge is the resolution; one that is not is a real conflict.

    `land_cover` is what the raster has under the disagreement and `drawn` is what the camera
    drew there. Both are needed to read a row: "the raster has a building, the camera drew
    walkway" is a footprint over a surveyed path, while "the raster has a building, the camera
    drew a building slab" is the same ground called by two different names.
    """
    import math

    from PIL import Image
    from scipy import ndimage

    from .traversal import UNKNOWN_CODE, load_grid

    grid = load_grid(grid_path)
    lvl, res, gx0, gy0 = grid["level"], grid["res"], grid["x0"], grid["y0"]
    cls, names = grid["cls"], grid["names"]
    # One cell out, in any direction, for each level the camera can answer with.
    touches = {int(v): ndimage.binary_dilation(lvl == v, np.ones((3, 3), bool))
               for v in np.unique(lvl)}
    sem_names = (json.loads((root / "classes.json").read_text()).get("sem") or {}) \
        if (root / "classes.json").exists() else {}
    cam = json.loads((root / "dataset.json").read_text())["intrinsics"]
    fx, fy, cx, cy = cam["fx"], cam["fy"], cam["cx"], cam["cy"]
    rows = {r["id"]: r for r in (json.loads(line) for line in
            (root / "metadata.jsonl").read_text().splitlines() if line.strip())}
    ids = sorted(rows)
    if sample and sample < len(ids):
        span = (len(ids) - 1) / (sample - 1) if sample > 1 else 0.0
        ids = sorted({ids[round(i * span)] for i in range(sample)})

    pairs: Counter = Counter()
    # What the raster thinks is *there* behind each disagreement. Knowing that 4 % of the
    # ground is "raster traversable, camera conditional" says a fix is needed; knowing it is
    # almost all one land-cover class says which fix.
    behind: Counter = Counter()
    # Of each disagreement, how much sits one cell from ground the camera would have been
    # right about: the grid's own resolution rather than the two models differing.
    edging: Counter = Counter()
    # And what the camera actually drew there, the other half of reading a row.
    drawn: Counter = Counter()
    # And how much of it sits on a cell a barrier narrower than the cell only clips. The
    # raster calls such a cell a curb because a curb crosses it; a camera standing there is
    # looking mostly at the walkway it crosses. Neither is wrong, so the share is named
    # rather than counted as the two models disagreeing about what is on the ground.
    clips: Counter = Counter()
    clipped = grid.get("clipped")
    # And how much sits on surveyed walking surface a building footprint would have blocked
    # and the evidence handed back. The raster hands back every cell UH surveyed under a
    # footprint; the 3D world opens a photographed-open ground floor only one bay in from
    # the walls a photograph read. So a wall drawn where the raster has walkway is often
    # that assumption, not a fault, and the share says which.
    given: Counter = Counter()
    handed = grid.get("handed_back")
    checked = 0
    for fid in ids:
        f_depth = root / "frames" / f"{fid}_depth.png"
        f_trav = root / "frames" / f"{fid}_trav.png"
        if not (f_depth.exists() and f_trav.exists()):
            continue
        depth = np.asarray(Image.open(f_depth)).astype(np.float64)
        trav = np.asarray(Image.open(f_trav))
        if depth.shape != trav.shape:
            continue
        f_sem = root / "frames" / f"{fid}_sem.png"
        sem = np.asarray(Image.open(f_sem)) if f_sem.exists() else None
        if sem is not None and sem.shape != depth.shape:
            sem = None
        r = rows[fid]
        yaw, pitch = math.radians(r["yaw_deg"]), math.radians(r["pitch_deg"])
        h, w = depth.shape
        ys, xs = np.mgrid[0:h, 0:w]
        # The depth pass stores distance along the camera axis, not along the ray, so the
        # camera-space point is (x/fx, -y/fy, -1) times that distance directly.
        dz = depth / 1000.0
        ray = np.stack([(xs - cx) / fx * dz, -(ys - cy) / fy * dz, -dz], -1)
        cp, sp, cw, sw = math.cos(pitch), math.sin(pitch), math.cos(yaw), math.sin(yaw)
        rot = (np.array([[cw, 0, sw], [0, 1, 0], [-sw, 0, cw]])
               @ np.array([[1, 0, 0], [0, cp, -sp], [0, sp, cp]]))     # the viewer's YXZ
        world = ray @ rot.T
        # Viewer axes to the site CRS: x east, -z north, y up from the camera.
        sx = r["site_xy"][0] + world[..., 0]
        sy = r["site_xy"][1] - world[..., 2]
        off_ground = np.abs(r["camera_height_m"] + world[..., 1])
        near = ((depth > 0) & (depth < DEPTH_FAR) & (off_ground < band_m)
                & (np.hypot(world[..., 0], world[..., 2]) < radius_m))
        if not near.any():
            continue
        rr = ((sy[near] - gy0) / res).astype(np.int64)
        cc = ((sx[near] - gx0) / res).astype(np.int64)
        on = (rr >= 0) & (rr < lvl.shape[0]) & (cc >= 0) & (cc < lvl.shape[1])
        if not on.any():
            continue
        ar, ac = rr[on], cc[on]
        a, b = lvl[ar, ac].tolist(), trav[near][on].tolist()
        pairs.update(zip(a, b, strict=True))
        behind.update(zip(a, b, cls[ar, ac].tolist(), strict=True))
        at_edge = np.zeros(ar.shape, bool)
        for v, mask in touches.items():
            where = np.asarray(b) == v
            if where.any():
                at_edge[where] = mask[ar[where], ac[where]]
        edging.update(zip(a, b, at_edge.tolist(), strict=True))
        if sem is not None:
            drawn.update(zip(a, b, sem[near][on].tolist(), strict=True))
        if clipped is not None:
            clips.update(zip(a, b, clipped[ar, ac].tolist(), strict=True))
        if handed is not None:
            given.update(zip(a, b, handed[ar, ac].tolist(), strict=True))
        checked += 1
    # A cell the raster has no land-cover polygon for is not the camera being wrong: the
    # raster has nothing to say there. It is reported on its own rather than counted as a
    # disagreement, which would put a floor under the number that no fix could lift.
    blank = sum(n for (a, _), n in pairs.items() if a == UNKNOWN_CODE)
    known = Counter({k: n for k, n in pairs.items() if k[0] != UNKNOWN_CODE})
    total = sum(known.values())
    same = sum(n for (a, b), n in known.items() if a == b)
    def land_cover(a: int, b: int, n: int) -> list:
        """The land-cover classes the raster has under one cell of the matrix, biggest first."""
        got = Counter({c: k for (ra, rb, c), k in behind.items() if ra == a and rb == b})
        return [{"cls": names[c] if 0 <= c < len(names) else str(c),
                 "share": round(k / n, 3)} for c, k in got.most_common(3) if k / n >= 0.05]

    def edge_share(a: int, b: int, n: int) -> float | None:
        """How much of this disagreement is a cell boundary rather than a real conflict.

        `None` when the camera's answer is not one the raster can give -- a person or a car
        is `dynamic` and no cell of the raster is, so there is no edge to be near.
        """
        if not n or b not in touches:
            return None
        return round(edging.get((a, b, True), 0) / n, 3)

    def clip_share(a: int, b: int, n: int) -> float | None:
        """How much of this disagreement is a cell a sub-cell barrier only clips."""
        if not n or clipped is None:
            return None
        return round(clips.get((a, b, True), 0) / n, 3)

    def handed_share(a: int, b: int, n: int) -> dict | None:
        """How much of this disagreement is walkway a footprint would have taken away."""
        if not n or handed is None:
            return None
        nothing = given.get((a, b, 1), 0) + given.get((a, b, 3), 0)
        photo = given.get((a, b, 2), 0) + given.get((a, b, 3), 0)
        share = (nothing + photo - given.get((a, b, 3), 0)) / n
        if share < 0.02:
            return None
        return {"share": round(share, 3), "photographed_open": round(photo / n, 3),
                "no_building_standing": round(nothing / n, 3)}

    def camera_drew(a: int, b: int, n: int) -> list:
        """The classes the camera drew over one cell of the matrix, biggest first."""
        got = Counter({c: k for (ra, rb, c), k in drawn.items() if ra == a and rb == b})
        return [{"cls": sem_names.get(str(c), str(c)), "share": round(k / n, 3)}
                for c, k in got.most_common(3) if k / n >= 0.05]

    return {"frames": checked, "ground_px": total, "no_raster_px": blank,
            "agree": round(same / total, 4) if total else 0.0,
            "pairs": [{"raster": LEVEL_NAMES.get(a, str(a)),
                       "camera": LEVEL_NAMES.get(b, str(b)), "px": n,
                       "share": round(n / total, 4),
                       "land_cover": land_cover(a, b, n) if a != b else [],
                       "drawn": camera_drew(a, b, n) if a != b else [],
                       "edge": edge_share(a, b, n) if a != b else None,
                       "clipped": clip_share(a, b, n) if a != b else None,
                       "handed_back": handed_share(a, b, n) if a != b else None}
                      for (a, b), n in known.most_common(12)] if total else []}


def _readable(counts: Counter) -> dict:
    """The raw tallies, with the grade one turned into the share it is really saying."""
    out = dict(counts)
    down, total = out.pop("graded_down_px", 0), out.pop("graded_px", 0)
    if total:
        out["ground the grade moved off its class level"] = f"{down / total:.1%} of surface px"
    return out


def report(result: dict) -> str:
    """The audit as something to read in a terminal."""
    out = [f"{result['frames']} frames, {result['checked']} checked pixel by pixel"]
    if result["splits"]:
        out.append("  splits: " + ", ".join(
            f"{k} {v['frames']} frames over {v['places']} places"
            for k, v in result["splits"].items()))
    w = result.get("weather") or {}
    if w:
        out.append(f"  drawn: {w.get('overcast', 0):.0%} overcast, {w.get('wet', 0):.0%} wet, "
                   f"{w.get('with_people', 0):.0%} with people, "
                   f"{len(w.get('hours') or {})} times of day")
    if result.get("class_share"):
        out.append("  pixels: " + ", ".join(f"{k} {v:.1%}"
                                            for k, v in result["class_share"].items()))
    for k, v in (result.get("counts") or {}).items():
        out.append(f"  {k.replace('_', ' ')}: {v}")
    if result.get("placeholder_camera"):
        out.append("  NOTE: the camera that drew this is still a placeholder")
    vs = result.get("vs_raster")
    if vs:
        blank = vs.get("no_raster_px") or 0
        out.append(f"\n  against the planner's raster: {vs['ground_px']:,} ground pixels over "
                   f"{vs['frames']} frames, {vs['agree']:.1%} agree"
                   + (f" (plus {blank:,} px the raster has no land cover for)" if blank else ""))
        for p in vs["pairs"]:
            mark = " " if p["raster"] == p["camera"] else "!"
            where = ", ".join(f"{c['cls']} {c['share']:.0%}" for c in p.get("land_cover") or [])
            drew = ", ".join(f"{c['cls']} {c['share']:.0%}" for c in p.get("drawn") or [])
            edge = ("" if p.get("edge") is None
                    else f"   {p['edge']:.0%} on a cell edge")
            edge += ("" if not p.get("clipped")
                     else f", {p['clipped']:.0%} where a thin barrier clips the cell")
            hb = p.get("handed_back")
            edge += ("" if not hb else
                     f"; {hb['share']:.0%} surveyed walkway inside a footprint "
                     f"({hb['photographed_open']:.0%} under a ground floor photographed open)")
            out.append(f"   {mark} raster {p['raster']:<12s} camera {p['camera']:<12s} "
                       f"{p['share']:6.1%}" + (f"   on {where}" if where else "")
                       + (f"   drew {drew}" if drew else "") + edge)
    problems = result["problems"]
    if not problems:
        out.append("\nevery check passed")
        return "\n".join(out)
    out.append(f"\n{len(problems)} problem(s):")
    for p in problems[:40]:
        where = f" [{p['frame']}]" if p.get("frame") else ""
        out.append(f"  {p['check']}{where}\n      {p['detail']}")
    if len(problems) > 40:
        out.append(f"  ... and {len(problems) - 40} more")
    return "\n".join(out)
