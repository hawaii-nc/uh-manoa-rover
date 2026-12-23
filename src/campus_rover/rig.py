"""The rover's cameras in the campus model: where each one sits, and what the rig sees.

`sites/<site>/camera.yaml` lists the cameras under `rig`, each a `Mount`: how far ahead of and to
the left of the rover's middle (half way between the axles) it sits, how high, and which way it
looks. For rover v6.1 these are its four RealSense D435i, taken from the CAD
(`hardware/rover_v6/checks.json`, `cameras`); a test keeps the two equal.

`simulate` drives the rig along the route of a built explorer and draws each camera's depth
image as the D435i makes it (its depth field, `MIN_DEPTH_M` to `far_m`). At every stop it asks:

- which people within `radius_m` each camera has a clear line to: three points on the person
  (knee, waist, shoulder height) projected into the depth image, seen when nothing nearer stands
  in front of them;
- which directions round the rover the depth images reach at all within `radius_m`, from the
  ground to 2 m up, in 5 degree steps of bearing (the rover's own frame).

Several camera files run over the same stops, so two aims can be compared on the same campus.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

# The D435's nearest depth at 848 x 480: focal length (px) x 50 mm baseline / its 126 px disparity
# search (Intel's D4xx tuning guide), 0.18 m. The same number as hardware/rover_v6 coverage_v6.py.
MIN_DEPTH_M = 0.18
# People are the scenario's agents of these kinds; the rest (cars, carts, animals) are not counted
PEOPLE = ("person", "wheelchair_user", "cyclist", "skateboarder")
DRIVE_MPS = 1.2                               # assumption: a walking pace, for when it passes
BODY_POINTS_M = (0.5, 0.9, 1.3)               # knee, waist and shoulder height on a person
# Bearings round the rover, measured from straight ahead, left or right alike
SECTORS = (("ahead", 0, 30), ("front corner", 30, 75), ("side", 75, 105),
           ("rear corner", 105, 150), ("behind", 150, 181))
BIN_DEG = 5


@dataclass(frozen=True)
class Mount:
    """One camera on the rover. Rover frame: forward and left of its middle, height above the
    ground; yaw turns left, tilt looks up."""

    name: str
    forward_m: float = 0.0
    left_m: float = 0.0
    height_m: float = 0.7
    yaw_deg: float = 0.0
    tilt_deg: float = 0.0


def mounts(camera) -> list[Mount]:
    """The cameras of a `dataset.CameraSpec`: its `rig`, or the one camera its own fields give."""
    if not camera.rig:
        return [Mount("camera", 0.0, 0.0, camera.height_m, 0.0, camera.tilt_deg)]
    out = [Mount(**m) for m in camera.rig]
    names = [m.name for m in out]
    if len(set(names)) != len(names):
        raise ValueError(f"camera rig: two cameras share a name in {names}")
    return out


def mount_view(x: float, z: float, heading: float, mount: Mount) -> dict:
    """Where one camera is, for a rover standing at viewer (x, z) facing `heading` (the viewer's
    convention: 0 faces -z, turning left is +)."""
    fx, fz = -math.sin(heading), -math.cos(heading)
    lx, lz = -math.cos(heading), math.sin(heading)
    return {"x": x + fx * mount.forward_m + lx * mount.left_m,
            "z": z + fz * mount.forward_m + lz * mount.left_m,
            "yaw": heading + math.radians(mount.yaw_deg),
            "pitch": math.radians(mount.tilt_deg), "eye": mount.height_m}


def rover_frame(points: np.ndarray, x: float, z: float, heading: float):
    """Viewer points (n, 3) -> forward and left of a rover at (x, z) facing `heading` (m)."""
    dx, dz = points[:, 0] - x, points[:, 2] - z
    s, c = math.sin(heading), math.cos(heading)
    return -dx * s - dz * c, -dx * c + dz * s


def bearing_deg(forward, left):
    """Bearing from straight ahead, + to the left, in (-180, 180]."""
    return np.degrees(np.arctan2(left, forward))


def sector_of(bearing: float) -> str:
    b = abs(float(bearing))
    return next(name for name, lo, hi in SECTORS if lo <= b < hi)


def camera_matrices(view: dict, foot: float, hfov_deg: float, aspect: float, near: float = 0.05,
                    far: float = 2000.0) -> dict:
    """The matrices the explorer gives a camera `mount_view` placed with its feet at `foot`
    (three.js: rotation order YXZ, looking down its own -z), column-major as three.js keeps them.
    For checking a rig without a browser; `simulate` reads them from the page."""
    cy, sy = math.cos(view["yaw"]), math.sin(view["yaw"])
    cp, sp = math.cos(view["pitch"]), math.sin(view["pitch"])
    rot = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]]) @ np.array([[1, 0, 0], [0, cp, -sp],
                                                                        [0, sp, cp]])
    world = np.eye(4)
    world[:3, :3] = rot
    world[:3, 3] = (view["x"], foot + view["eye"], view["z"])
    f = 1 / math.tan(math.atan(math.tan(math.radians(hfov_deg) / 2) / aspect))
    proj = np.array([[f / aspect, 0, 0, 0], [0, f, 0, 0],
                     [0, 0, (far + near) / (near - far), 2 * far * near / (near - far)],
                     [0, 0, -1, 0]])
    col = lambda m: m.flatten(order="F").tolist()  # noqa: E731
    return {"world": col(world), "view": col(np.linalg.inv(world)), "proj": col(proj),
            "pos": world[:3, 3].tolist()}


def _mat(elements) -> np.ndarray:
    return np.asarray(elements, dtype=np.float64).reshape(4, 4).T      # three.js is column-major


def project(points: np.ndarray, view, proj):
    """World points (n, 3) -> normalised image x, y (-1..1) and distance along the camera axis."""
    hom = np.c_[points, np.ones(len(points))]
    cam = hom @ _mat(view).T
    clip = cam @ _mat(proj).T
    w = np.where(np.abs(clip[:, 3]) < 1e-9, 1e-9, clip[:, 3])
    return clip[:, 0] / w, clip[:, 1] / w, -cam[:, 2]


def clear_line(points: np.ndarray, depth_m: np.ndarray, view, proj, near: float, far: float,
               tol: float = 0.3) -> np.ndarray:
    """For each world point: is it in the image, within the depth range, and is nothing drawn more
    than `tol` in front of it? `depth_m` is the camera's depth image (NaN = nothing there)."""
    nx, ny, d = project(points, view, proj)
    h, w = depth_m.shape
    inside = (np.abs(nx) <= 1) & (np.abs(ny) <= 1) & (d >= near) & (d <= far)
    u = np.clip(((nx + 1) / 2 * w).astype(int), 0, w - 1)
    v = np.clip(((1 - ny) / 2 * h).astype(int), 0, h - 1)
    drawn = np.nan_to_num(depth_m[v, u], nan=np.inf)
    return inside & (drawn >= d - tol)


def unproject(depth_m: np.ndarray, world, proj, step: int = 4, far: float = np.inf) -> np.ndarray:
    """World points for every `step`-th pixel of a depth image that holds something nearer than
    `far` (a plain perspective camera, as the explorer draws)."""
    h, w = depth_m.shape
    vs, us = np.mgrid[step // 2:h:step, step // 2:w:step]
    d = depth_m[vs, us]
    ok = np.isfinite(d) & (d <= far)
    vs, us, d = vs[ok], us[ok], d[ok]
    p = np.asarray(proj, dtype=np.float64)
    nx, ny = (us + 0.5) / w * 2 - 1, 1 - (vs + 0.5) / h * 2
    cam = np.c_[nx * d / p[0], ny * d / p[5], -d, np.ones(len(d))]
    return (cam @ _mat(world).T)[:, :3]


def reach_bins(points: np.ndarray, x: float, z: float, heading: float, foot: float,
               radius: float, top: float = 2.0) -> np.ndarray:
    """Which `BIN_DEG` bearing bins round the rover hold a seen point within `radius` of its
    middle, between the ground and `top` above it. Bin 0 starts at -180 deg."""
    fwd, left = rover_frame(points, x, z, heading)
    up = points[:, 1] - foot
    keep = (np.hypot(fwd, left) <= radius) & (up >= -0.3) & (up <= top)
    bins = ((bearing_deg(fwd[keep], left[keep]) + 180) // BIN_DEG).astype(int) % (360 // BIN_DEG)
    out = np.zeros(360 // BIN_DEG, bool)
    out[bins] = True
    return out


def people_near(agents: list, x: float, z: float, heading: float, radius: float,
                too_close: float) -> list[dict]:
    """The people of the scenario between `too_close` and `radius` of the rover's middle."""
    out = []
    for kind, ax, ay, az in agents:
        if kind not in PEOPLE:
            continue
        f, left = rover_frame(np.array([[ax, ay, az]]), x, z, heading)
        dist = float(math.hypot(f[0], left[0]))
        if too_close <= dist <= radius:
            out.append({"kind": kind, "pos": (ax, ay, az), "dist": round(dist, 2),
                        "bearing": round(float(bearing_deg(f, left)[0]), 1)})
    return out


def summarise(stops: list[dict], rig_names: list[str]) -> dict:
    """Per rig: people seen by sector, and how much of the circle round the rover was looked at.
    Each stop holds `people` (each with `seen_by`: {rig: [cameras]}) and `reach`
    ({rig: {band: bins}})."""
    out = {}
    for rig in rig_names:
        by = {name: [0, 0] for name, _, _ in SECTORS}
        cams: dict[str, int] = {}
        for s in stops:
            for p in s["people"]:
                row = by[sector_of(p["bearing"])]
                row[1] += 1
                seen = p["seen_by"].get(rig, [])
                row[0] += bool(seen)
                for c in seen:
                    cams[c] = cams.get(c, 0) + 1
        total = sum(v[1] for v in by.values())
        seen_n = sum(v[0] for v in by.values())
        reach = {}
        for band in (stops[0]["reach"][rig] if stops else {}):
            share = np.mean([s["reach"][rig][band] for s in stops], axis=0)
            reach[band] = {"mean_share": round(float(share.mean()), 3),
                           "never_seen_deg": [(-180 + i * BIN_DEG, -180 + (i + 1) * BIN_DEG)
                                              for i, v in enumerate(share) if v == 0],
                           "by_bin": [round(float(v), 3) for v in share]}
        out[rig] = {"people": total, "people_seen": seen_n,
                    "people_seen_share": round(seen_n / total, 3) if total else None,
                    "by_sector": {k: {"seen": v[0], "of": v[1],
                                      "share": round(v[0] / v[1], 3) if v[1] else None}
                                  for k, v in by.items()},
                    "sightings_by_camera": dict(sorted(cams.items())),
                    "reach": reach}
    return out


# ---- the run (drives a browser) --------------------------------------------------------------


def simulate(explorer_dir: Path, out_dir: Path, rigs: dict, spacing_m: float = 8.0,
             radius_m: float = 4.0, far_m: float = 6.0, scale: float = 0.5, views: int = 4,
             too_close_m: float = 0.8, only: set[int] | None = None,
             progress=print) -> dict:  # pragma: no cover - browser
    """Run each rig (label -> `dataset.CameraSpec`) along the route of a built explorer. Writes
    `sim.json`, `sim.png` (where people were seen round the rover) and, at `views` stops, what
    each camera saw (`views/`). `scale` shrinks the depth image (0.5: 424 x 240, a D435 mode).
    `only` runs just those stops (their numbers in `stops.jsonl`) and saves the views at each."""
    from .dataset import (
        HOLD_CLOCK,
        decode_depth_mm,
        explorer_page,
        png_array,
        route_samples,
        rover_legs,
    )

    data = json.loads((explorer_dir / "data.json").read_text())
    if "agents" not in data:
        raise SystemExit("this explorer folder is from an older build: run build-explorer again")
    agents = data["agents"]
    stops = route_samples(rover_legs(data), spacing_m)
    if not stops:
        raise SystemExit("the route has no drivable points to place the rover on")
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "views").mkdir(exist_ok=True)
    # one draw per distinct camera: rigs that share a camera (the front, the rear) share its draw
    cams = {}
    for label, spec in rigs.items():
        w = round((spec.depth_width or spec.width) * scale)
        h = round((spec.depth_height or spec.height) * scale)
        hfov = spec.depth_hfov_deg or spec.hfov_deg
        for m in mounts(spec):
            key = (m.forward_m, m.left_m, m.height_m, m.yaw_deg, m.tilt_deg, hfov, w, h)
            cams.setdefault(key, {"mount": m, "w": w, "h": h, "hfov": hfov, "rigs": []})
            cams[key]["rigs"].append((label, m.name))
    if only is not None:
        show = set(only)
    else:
        show = set(np.linspace(0, len(stops) - 1, views).round().astype(int).tolist()) \
            if views else set()
    log, skipped = [], 0
    w0 = max(c["w"] for c in cams.values())
    h0 = max(c["h"] for c in cams.values())
    with explorer_page(explorer_dir, w0, h0) as page:
        page.evaluate("(l) => window.__dataset.setLook(l)",
                      {"hour": 12.0, "wet": False, "exposure": 1.0, "agents": True})
        for n, stop in enumerate(stops):
            if only is not None and n not in only:
                continue
            x, z, hd = stop["x"], stop["z"], stop["heading"]
            foot = page.evaluate("(a) => window.__dataset.groundAt(a.x, a.z)", {"x": x, "z": z})
            # The rover drives on while they walk: its own time of passing here. It is put in
            # place first, for they step aside for it.
            page.evaluate("(a) => window.__dataset.setView(a)", {
                "x": x, "z": z, "yaw": 0.0, "pitch": 0.0, "eye": 1.0, "foot": foot,
                "hfov": 60.0, "aspect": 1.5})
            page.evaluate(HOLD_CLOCK, stop["s"] / DRIVE_MPS)
            now = page.evaluate("() => window.__dataset.people && window.__dataset.people()")
            people = people_near(agents if now is None else now, x, z, hd, radius_m, 0.0)
            if foot is None or any(p["dist"] < too_close_m for p in people):
                skipped += 1                  # off the ground, or someone stands where the rover is
                continue
            people = [p for p in people if p["dist"] >= too_close_m]
            for p in people:
                p["seen_by"] = {label: [] for label in rigs}
            reach = {label: {"1.5 m": np.zeros(360 // BIN_DEG, bool),
                             f"{radius_m:g} m": np.zeros(360 // BIN_DEG, bool)} for label in rigs}
            shots = {}
            for cam in cams.values():
                m, w, h = cam["mount"], cam["w"], cam["h"]
                view = mount_view(x, z, hd, m)
                if not page.evaluate("(a) => window.__dataset.setView(a)",
                                     {**view, "foot": foot, "hfov": cam["hfov"], "aspect": w / h}):
                    continue
                page.evaluate(HOLD_CLOCK, stop["s"] / DRIVE_MPS)
                page.evaluate("() => window.__dataset.pass('depth')")
                depth = decode_depth_mm(png_array(page.evaluate(
                    f"window.__dataset.render({w}, {h}, 1)"))).astype(np.float64)
                mats = page.evaluate(f"window.__dataset.cameraNow({w}, {h})")
                depth_m = np.where(depth >= 65535, np.nan, depth / 1000.0)
                pts = unproject(depth_m, mats["world"], mats["proj"], step=2, far=far_m)
                pts = pts[np.linalg.norm(pts - np.array(mats["pos"]), axis=1) >= MIN_DEPTH_M]
                near_bins = reach_bins(pts, x, z, hd, foot, 1.5)
                far_bins = reach_bins(pts, x, z, hd, foot, radius_m)
                for p in people:
                    body = np.array([[p["pos"][0], p["pos"][1] + t, p["pos"][2]]
                                     for t in BODY_POINTS_M])
                    if clear_line(body, depth_m, mats["view"], mats["proj"], MIN_DEPTH_M,
                                  far_m).any():
                        for label, name in cam["rigs"]:
                            p["seen_by"][label].append(name)
                for label, _ in cam["rigs"]:
                    reach[label]["1.5 m"] |= near_bins
                    reach[label][f"{radius_m:g} m"] |= far_bins
                if n in show:
                    page.evaluate("() => window.__dataset.pass('real')")
                    img = png_array(page.evaluate(f"window.__dataset.render({w}, {h}, 2)"))
                    for label, name in cam["rigs"]:
                        shots[(label, name)] = img
            page.evaluate("() => window.__dataset.pass('real')")
            log.append({"stop": n, "s_m": round(stop["s"], 1), "x": round(x, 2), "z": round(z, 2),
                        "heading_deg": round(math.degrees(hd), 1),
                        "people": [{k: v for k, v in p.items() if k != "pos"} for p in people],
                        "reach": {r: {b: v.tolist() for b, v in d.items()}
                                  for r, d in reach.items()}})
            if shots:
                _contact_sheet(shots, list(rigs), out_dir / "views" / f"stop_{n:03d}.jpg")
            if (n + 1) % 10 == 0 or n + 1 == len(stops):
                progress(f"  stop {n + 1}/{len(stops)} ({len(log)} kept)")
    summary = {"rigs": {label: {"camera": asdict(spec), "cameras": [asdict(m) for m in
                                                                     mounts(spec)]}
                        for label, spec in rigs.items()},
               "settings": {"spacing_m": spacing_m, "radius_m": radius_m, "far_m": far_m,
                            "min_depth_m": MIN_DEPTH_M, "too_close_m": too_close_m,
                            "body_points_m": BODY_POINTS_M, "bin_deg": BIN_DEG,
                            "sectors": SECTORS},
               "stops": len(log), "skipped": skipped,
               "results": summarise(log, list(rigs))}
    (out_dir / "sim.json").write_text(json.dumps(summary, indent=1))
    (out_dir / "stops.jsonl").write_text("\n".join(json.dumps(s) for s in log) + "\n")
    plot(summary, log, out_dir / "sim.png")
    return summary


def _contact_sheet(shots: dict, labels: list, path: Path) -> None:  # pragma: no cover
    """One stop: a row per rig, its cameras left to right as they sit (left, front, right, rear;
    others after)."""
    from PIL import Image, ImageDraw, ImageFont

    order = {"left": 0, "front": 1, "right": 2, "rear": 3}
    rows = [sorted([(name, img) for (lab, name), img in shots.items() if lab == label],
                   key=lambda t: (order.get(t[0], 9), t[0])) for label in labels]
    h, w = next(iter(shots.values())).shape[:2]
    cols = max(len(r) for r in rows)
    bar = 30
    sheet = Image.new("RGB", (cols * w, len(rows) * (h + bar)), (235, 233, 229))
    pen = ImageDraw.Draw(sheet)
    font = ImageFont.load_default(size=18)
    for j, (label, row) in enumerate(zip(labels, rows, strict=True)):
        for i, (name, img) in enumerate(row):
            sheet.paste(Image.fromarray(img), (i * w, j * (h + bar) + bar))
            pen.text((i * w + 8, j * (h + bar) + 5), f"{label}: {name}", fill=(25, 25, 25),
                     font=font)
    sheet.save(path, quality=88)


def plot(summary: dict, stops: list, path: Path) -> None:  # pragma: no cover - figure
    """Top view per rig: every person near the rover at every stop, seen (filled) or missed
    (ring), in the rover's frame; and the share of stops each direction was looked at."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    rigs = list(summary["results"])
    fig, axes = plt.subplots(1, len(rigs), figsize=(6.2 * len(rigs), 6.6), dpi=130,
                             squeeze=False)
    r = summary["settings"]["radius_m"]
    band = f"{r:g} m"
    for ax, rig in zip(axes[0], rigs, strict=True):
        res = summary["results"][rig]
        share = np.array(res["reach"][band]["by_bin"]) if res["reach"] else None
        if share is not None:
            for i, v in enumerate(share):
                a0 = math.radians(-180 + i * BIN_DEG)
                a1 = math.radians(-180 + (i + 1) * BIN_DEG)
                xs = [0, -r * math.sin(a0), -r * math.sin(a1)]
                ys = [0, r * math.cos(a0), r * math.cos(a1)]
                ax.fill(xs, ys, color="#257de0", alpha=0.05 + 0.25 * v, lw=0)
        for s in stops:
            for p in s["people"]:
                b = math.radians(p["bearing"])
                px, py = -p["dist"] * math.sin(b), p["dist"] * math.cos(b)
                if p["seen_by"].get(rig):
                    ax.plot(px, py, "o", ms=3.2, color="#1a7f37", alpha=0.6, mec="none")
                else:
                    ax.plot(px, py, "o", ms=4.2, mfc="none", mec="#cf222e", mew=0.9)
        ax.add_patch(plt.Rectangle((-0.357, -0.384), 0.714, 0.756, fc="#d9d9d9", ec="#666"))
        ax.annotate("", (0, 0.55), (0, 0.1), arrowprops={"arrowstyle": "->", "color": "#333"})
        ax.set_xlim(-r - 0.3, r + 0.3)
        ax.set_ylim(-r - 0.3, r + 0.3)
        ax.set_aspect("equal")
        ax.grid(color="#e6e6e6", lw=0.6)
        ax.set_xlabel("to the right (m)")
        ax.set_ylabel("ahead (m)")
        cams = summary["rigs"][rig]["cameras"]
        yaws = ", ".join(f"{c['name']} {c['yaw_deg']:g}°" for c in cams)
        ax.set_title(f"{rig}: people seen {res['people_seen']}/{res['people']} "
                     f"({100 * (res['people_seen_share'] or 0):.0f} %)\n{yaws}", fontsize=9.5,
                     loc="left")
    fig.suptitle("Rover cameras along the route: people within "
                 f"{r:g} m seen (green) or missed (red ring); blue = share of stops each "
                 "direction was in a depth image", fontsize=10)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
