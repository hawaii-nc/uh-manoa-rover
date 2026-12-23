"""A training dataset from the campus model: images along the route with their labels.

For each frame the rover's camera is placed on the route (with the small errors a real rover
makes) and the scene is drawn four ways from that one camera:

- `rgb`    what the camera sees, in a random time of day, clear or overcast, wet or dry
           pavement, exposure, with or without people
- `sem`    a class id per pixel (0 = sky; the ids are in `classes.json`)
- `trav`   0 blocked, 1 conditional, 2 traversable, 3 people and vehicles, 4 overhead
           (a tree crown the rover drives under), 255 sky; the same table `traversal.py`
           uses everywhere, and the same slope rule, so a steep walkway is labelled the way
           the planner reads it rather than as flat ground
- `depth`  distance along the camera axis in millimetres, 16-bit (65535 = farther than 65 m)

Each frame also records the pose, the camera intrinsics, the lighting, and where the route runs
relative to the camera (heading error and sideways offset), for a planner that follows the
segmentation. Frames are grouped into *places* (stretches of the route) and whole places are held
out for validation and test, so a test score measures transfer to new ground, not memory of
neighbouring frames.

The camera is `sites/<site>/camera.yaml`. Until the real rover's numbers are in it, the file says
so, and so does the dataset's README.

The browser does the drawing (the explorer page, with a flat-colour pass for each label), so any
machine with Chromium works; a GPU makes it fast. `pip install playwright` for the driver.
"""

from __future__ import annotations

import base64
import concurrent.futures
import contextlib
import functools
import http.server
import io
import json
import math
import multiprocessing
import os
import threading
from collections import Counter
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

import numpy as np
import yaml

from .optics import (
    LensSpec,
    add_noise,
    distortion_dict,
    padded_sensor,
    source_maps,
    vignette_gain,
    warp_bilinear,
    warp_nearest,
)


@dataclass
class CameraSpec:
    """The rover's camera. Values here are PLACEHOLDERS until `placeholder: false`."""

    height_m: float = 0.7              # lens above the ground
    tilt_deg: float = 0.0              # + looks up
    hfov_deg: float = 90.0             # horizontal field of view
    width: int = 640
    height: int = 480
    height_jitter_m: float = 0.04      # the body rocks on uneven ground
    tilt_jitter_deg: float = 3.0
    yaw_jitter_deg: float = 20.0       # heading error against the route
    lateral_jitter_m: float = 0.5      # sideways error on the path
    lens: LensSpec = field(default_factory=LensSpec)
    placeholder: bool = True
    note: str = ""
    # Cameras on the rover (`rig.Mount`: name, forward_m, left_m, height_m, yaw_deg, tilt_deg).
    # Empty means one camera, `height_m` up and `tilt_deg`, at the middle of the rover.
    rig: list = field(default_factory=list)
    # The depth stream where it differs from the image above (a RealSense draws depth wider than
    # colour). `campus-rover sim-rig` checks what the rover sees with it.
    depth_hfov_deg: float | None = None
    depth_width: int | None = None
    depth_height: int | None = None
    label: str = ""

    @classmethod
    def load(cls, path: Path | None) -> CameraSpec:
        if path is None or not Path(path).exists():
            return cls()
        data = dict(yaml.safe_load(Path(path).read_text()) or {})
        unknown = set(data) - set(cls.__dataclass_fields__)
        if unknown:
            raise ValueError(f"camera.yaml: unknown fields {sorted(unknown)}")
        lens = data.get("lens")
        if isinstance(lens, dict):
            strange = set(lens) - set(LensSpec.__dataclass_fields__)
            if strange:
                raise ValueError(f"camera.yaml: unknown lens fields {sorted(strange)}")
            data["lens"] = LensSpec(**lens)
        return cls(**data)

    def intrinsics(self) -> dict:
        """Intrinsics in pixels, for the image as it is written: the pinhole matrix and the
        lens applied on top of it. `distortion` is named the way OpenCV names it, so
        `cv2.undistort` with those five numbers undoes exactly what was done here."""
        fx = self.width / 2 / math.tan(math.radians(self.hfov_deg) / 2)
        return {"fx": round(fx, 3), "fy": round(fx, 3), "cx": self.width / 2, "cy": self.height / 2,
                "width": self.width, "height": self.height,
                "distortion": distortion_dict(self.lens), "lens": self.lens.to_dict()}


GUARD_M = 12.0          # how far a held-out frame keeps away from a frame of another split


@dataclass
class DatasetSpec:
    frames: int = 120
    spacing_m: float = 3.0             # candidate camera positions along the route
    hours: list = field(default_factory=lambda: [7.5, 9.33, 12.0, 15.5, 17.75])
    # Weather is drawn the way an Isaac episode draws it (`isaac_scripts/randomize.py`):
    # cloud first, then wet conditional on it, because Manoa's showers arrive with the
    # cloud. A test pins both numbers to that file so the two training sources -- the
    # browser renderer here and Isaac's RTX renderer there -- cannot drift apart and
    # teach a model two different climates.
    overcast_share: float = 0.35
    wet_share: tuple = (0.15, 0.45)    # (clear, overcast)
    exposure: tuple = (0.8, 1.2)       # a stop over or under: a bias on the camera's meter
    people_share: float = 0.8          # share of frames with people and vehicles drawn
    # Where the poses come from. "network": every passable edge of the surveyed walkway
    # network, which is the ground the rover can actually drive (40.8 km at UH, 73 places).
    # "route": the site's rover routes only, which at UH was 546 m and 7 places when it was one
    # planned route -- too few to hold any out, and one corridor is not a campus. "auto": the
    # rover routes where the owner has drawn them (what the rover is for), else the network.
    coverage: str = "auto"
    both_ways: bool = True             # face each way along a walkway, not just one
    place_m: float = 80.0              # a place is a square of ground this far across
    split: tuple = (0.7, 0.15, 0.15)   # train, validation, test (by place)
    guard_m: float = GUARD_M           # held-out frames keep this far from another split
    supersample: int = 2               # the real image is drawn at this multiple, then shrunk
    jpeg_quality: int = 92             # sensor noise lives on the camera's lens, not here
    occlusion: bool = True             # ambient occlusion on the colour pass (~60% slower)
    workers: int = 0                   # browsers at once; 0 = from cores and memory
    seed: int = 7


HIDE_PAGE_UI = (
    "() => { for (const id of ['top', 'side', 'mini', 'hud', 'ask', 'pad', 'help', 'loading']) "
    "{ const e = document.getElementById(id); if (e) e.style.display = 'none'; } }")

# The page draws itself continuously for a person looking at it. Nobody is, and on a machine
# with no GPU one of those frames takes minutes, so every call here queues behind one and the
# build crawls. This runs before the page's own script, so its draw loop never starts and the
# dataset's render() calls are the only draws. The page sets window.__ready on its own.
STOP_PAGE_ANIMATION = "window.requestAnimationFrame = () => 0;"


# ---- pure parts (tested offline) -----------------------------------------------------------


def rover_keys(data: dict) -> list[str]:
    """The routes an explorer folder says the rover is for (its last one, in older folders)."""
    return data.get("rover_routes") or [next(reversed(data["routes"]))]


def default_coverage(data: dict) -> str:
    """Where to train when nobody said: the routes somebody drew, else the whole network."""
    return "route" if any(r.get("drawn") for r in data["routes"].values()) else "network"


def rover_legs(data: dict) -> list[list]:
    """The polylines of those routes: the main ones, then the other ways round."""
    return [leg["pts"] for key in rover_keys(data) for leg in data["routes"][key]["legs"]
            if leg["pts"]]


def route_samples(legs: list[list], spacing: float) -> list[dict]:
    """Points every `spacing` m along each route polyline (viewer coordinates x, y, z), with the
    heading of the route there and the distance travelled from the start of the route."""
    out, travelled = [], 0.0
    for pts in legs:
        if len(pts) < 2:
            continue
        seg = [math.hypot(b[0] - a[0], b[2] - a[2]) for a, b in zip(pts, pts[1:], strict=False)]
        total, start = sum(seg), 0.0
        for d in np.arange(0.0, total, spacing):
            while start + seg[0] < d and len(seg) > 1:      # step to the segment holding d
                start += seg.pop(0)
                pts = pts[1:]
            a, b = pts[0], pts[1]
            t = (d - start) / seg[0] if seg[0] else 0.0
            out.append({"x": a[0] + (b[0] - a[0]) * t, "z": a[2] + (b[2] - a[2]) * t,
                        "heading": heading_of(a, b), "s": travelled + float(d)})
        travelled += total
    return out


# Columns of an explorer edge record (`explorer.py`): the two ends, then the kind, the
# connected piece, width, slope, flags, the impassable reason (-1 = passable) and length.
E_PIECE, E_FLAGS, E_WHY = 7, 10, 11


def network_samples(edges: list, spacing: float, piece: int | None = None,
                    both_ways: bool = True, skip_flags: int = 0) -> list[dict]:
    """Camera poses every `spacing` m along every passable edge of the surveyed network.

    A planned route is one corridor. The rover has to work everywhere it can drive, and the
    explorer already carries the whole network, so a dataset drawn from one route trains on a
    few hundred metres of a campus with forty kilometres of walkway. Poses are taken from the
    largest connected passable piece -- the ground a rover can reach without being carried
    over something -- and, unless `both_ways` is off, facing each way along it, because a
    corridor looking back down itself is a different picture of the same place.

    `skip_flags` drops edges carrying any of those flag bits. `FLAG_UNDER_SOLID` is the one
    that matters: UH's survey draws walkway under 63 of the campus's footprints, and where no
    photograph says the ground floor is open the model walls it in. A camera standing there
    is inside the geometry, and because a wall is drawn one-sided it renders a view out
    through walls that are not there -- a picture of a place that does not exist, with
    labels that agree with it, so no other check catches it. Measured on a 539-frame set
    before this: 49 frames, 9 %, stood inside a building drawn solid.
    """
    usable = [e for e in edges if e[E_WHY] == -1
              and not (skip_flags and int(e[E_FLAGS]) & skip_flags)]
    if not usable:
        return []
    if piece is None:
        piece = Counter(e[E_PIECE] for e in usable).most_common(1)[0][0]
    usable = [e for e in usable if e[E_PIECE] == piece]
    half = max(spacing / 2.0, 0.01)
    seen, out, travelled = set(), [], 0.0
    for e in sorted(usable, key=lambda e: (e[0], e[2], e[3], e[5])):   # a stable order
        a, b = (e[0], e[1], e[2]), (e[3], e[4], e[5])
        span = math.hypot(b[0] - a[0], b[2] - a[2])
        if span < 1e-6:
            continue
        ends = ((a, b), (b, a)) if both_ways else ((a, b),)
        for p, q in ends:
            head = heading_of(p, q)
            for d in np.arange(0.0, span, spacing):
                t = float(d) / span
                x, z = p[0] + (q[0] - p[0]) * t, p[2] + (q[2] - p[2]) * t
                # Edges meet at their ends, so without this every junction would be sampled
                # once per edge arriving at it. The heading is part of the key: the same spot
                # looking two ways is two pictures, the same spot looking one way is one.
                key = (round(x / half), round(z / half), round(head / (math.pi / 4)) % 8)
                if key in seen:
                    continue
                seen.add(key)
                travelled += spacing
                out.append({"x": x, "z": z, "heading": head, "s": travelled})
    return out


def heading_of(a, b) -> float:
    """Yaw of the direction a -> b in the viewer's convention (0 faces -z, turning left is +)."""
    return math.atan2(-(b[0] - a[0]), -(b[2] - a[2]))


def assign_places(samples: list[dict], place_m: float, split: tuple, seed: int) -> dict:
    """Place id for every sample, and a split (train / val / test) for every place.

    Whole places are held out, never single frames, and places are dealt out at random so that
    held-out stretches come from the whole route, not just one end.

    A place is a square of ground `place_m` across, not a stretch of route. Measured on route
    AB, which passes Campus Center twice: by distance travelled, places 1 and 5 are 350 m
    apart along the route and 2.9 m apart on the ground. Holding out one of them held out
    nothing -- the same courtyard was still in training, from a step away."""
    cells: dict[tuple, int] = {}
    for s in samples:
        cell = (int(math.floor(s["x"] / place_m)), int(math.floor(s["z"] / place_m)))
        s["place"] = cells.setdefault(cell, len(cells))
    places = sorted({s["place"] for s in samples})
    rng = np.random.default_rng(seed)
    order = list(rng.permutation(places))
    n = len(order)
    n_val = max(1, round(split[1] * n)) if n >= 3 else 0
    n_test = max(1, round(split[2] * n)) if n >= 3 else 0
    assignment = {}
    for i, place in enumerate(order):
        assignment[int(place)] = "test" if i < n_test else "val" if i < n_test + n_val else "train"
    return assignment


def drop_leaks(samples: list[dict], assignment: dict, guard_m: float = GUARD_M) -> list[dict]:
    """Drop held-out samples that stand within `guard_m` of a sample in another split.

    Places are squares, and squares touch. Two frames either side of a boundary are a metre
    or two apart and see the same wall, the same tree, the same doorway -- so a test score
    computed over them is partly a score for remembering the training set. Measured on route
    AB with 80 m places: the nearest train/test pair stood 3.0 m apart.

    Only held-out frames are dropped, never training ones: the point is a clean score, and
    training on ground near the boundary costs nothing. Test is cleared of training frames
    first, then validation of both, so the final number is the best protected."""
    if not samples:
        return []
    xy = np.array([[s["x"], s["z"]] for s in samples], float)
    split = np.array([assignment.get(s["place"], "train") for s in samples])
    keep = np.ones(len(samples), bool)
    for held, against in (("test", ("train",)), ("val", ("train", "test"))):
        mine = np.flatnonzero((split == held) & keep)
        theirs = np.flatnonzero(np.isin(split, against) & keep)
        if not len(mine) or not len(theirs):
            continue
        near = np.linalg.norm(xy[mine][:, None, :] - xy[theirs][None, :, :], axis=2)
        keep[mine[near.min(axis=1) < guard_m]] = False
    return [s for s, k in zip(samples, keep.tolist(), strict=True) if k]


def pick_frames(samples: list[dict], frames: int) -> list[dict]:
    """At most `frames` samples, spread evenly along the route."""
    if len(samples) <= frames:
        return list(samples)
    idx = np.linspace(0, len(samples) - 1, frames).round().astype(int)
    return [samples[i] for i in sorted(set(idx.tolist()))]


def jitter_pose(sample: dict, camera: CameraSpec, rng) -> dict:
    """The camera pose for a sample: the route point, shifted sideways and turned a little."""
    h = sample["heading"]
    side = float(rng.uniform(-camera.lateral_jitter_m, camera.lateral_jitter_m))
    left = (-math.cos(h), math.sin(h))          # a heading h faces (-sin h, -cos h) in the viewer
    yaw_err = float(rng.uniform(-camera.yaw_jitter_deg, camera.yaw_jitter_deg))
    return {"x": sample["x"] + left[0] * side, "z": sample["z"] + left[1] * side,
            "yaw": h + math.radians(yaw_err), "yaw_error_deg": yaw_err, "side_m": side,
            "pitch": math.radians(camera.tilt_deg + float(rng.uniform(-camera.tilt_jitter_deg,
                                                                      camera.tilt_jitter_deg))),
            "eye": camera.height_m + float(rng.uniform(-camera.height_jitter_m,
                                                       camera.height_jitter_m))}


def decode_depth_mm(rgb: np.ndarray) -> np.ndarray:
    """uint16 millimetres from the depth pass (red = high byte, green = low byte)."""
    return (rgb[..., 0].astype(np.uint16) << 8) | rgb[..., 1].astype(np.uint16)


def class_fractions(sem: np.ndarray, names: dict) -> dict:
    ids, counts = np.unique(sem, return_counts=True)
    total = float(sem.size)
    return {names.get(int(i), "sky" if i == 0 else str(i)): round(c / total, 4)
            for i, c in zip(ids, counts, strict=True)}


def png_array(data_url: str) -> np.ndarray:
    from PIL import Image

    raw = base64.b64decode(data_url.split(",", 1)[1])
    return np.asarray(Image.open(io.BytesIO(raw)).convert("RGB"))


# ---- the run (drives a browser) --------------------------------------------------------------


class NoBrowser(RuntimeError):
    """No usable Chromium. Carries the line to print; an exception rather than a `SystemExit`
    so a caller that can go on without pictures (a test, a notebook) can catch it."""


def find_chromium() -> list[Path]:
    """Chromium binaries already on this machine, newest-looking first.

    Playwright pins the browser build to the library version, so upgrading the Python
    package silently orphans the browser the image was built with: a machine that has a
    working Chromium is told to run `playwright install`, which on a container with no
    network is advice it cannot take.
    """
    import glob

    roots = [os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or "", "/opt/pw-browsers",
             str(Path.home() / ".cache" / "ms-playwright")]
    found, seen = [], set()
    for root in roots:
        if not root:
            continue
        for pattern in ("chromium*/chrome-linux*/chrome", "chromium*/chrome-linux*/headless_shell",
                        "chromium_headless_shell*/chrome-headless-shell-linux*/"
                        "chrome-headless-shell", "chromium", "chromium_headless_shell"):
            for hit in sorted(glob.glob(str(Path(root) / pattern)), reverse=True):
                real = Path(hit).resolve()
                if real.is_file() and os.access(real, os.X_OK) and real not in seen:
                    seen.add(real)
                    found.append(Path(hit))
    return found


def browser_hint(error: Exception, chromium: str | None) -> str:
    """Turn playwright's "run playwright install" wall into one line this repo can act on."""
    if chromium:
        return (f"CAMPUS_ROVER_CHROMIUM points at {chromium!r}, which would not start:\n"
                f"  {error}")
    here = find_chromium()
    if here:
        return ("playwright cannot find the browser build it was pinned to, but this machine "
                "already has Chromium. Point at it and run again:\n"
                + "\n".join(f"  CAMPUS_ROVER_CHROMIUM={p} campus-rover build-dataset ..."
                             for p in here[:3])
                + f"\n\nplaywright said:\n  {error}")
    return ("no Chromium to draw the frames with. Either `playwright install chromium`, or "
            "set CAMPUS_ROVER_CHROMIUM to one already on this machine.\n\n"
            f"playwright said:\n  {error}")


def _page_for(pw, explorer_dir: Path, camera: CameraSpec, spec: DatasetSpec):
    # pragma: no cover - browser
    """A browser on a private server over the explorer folder, with the page ready to draw."""
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args, **kwargs) -> None:
            pass

    handler = functools.partial(Quiet, directory=str(explorer_dir))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    # A machine that already has a Chromium (a container image, a CI runner) can point at it
    # with CAMPUS_ROVER_CHROMIUM instead of downloading playwright's own copy.
    chromium = os.environ.get("CAMPUS_ROVER_CHROMIUM")
    try:
        browser = pw.chromium.launch(args=["--use-gl=angle", "--use-angle=swiftshader",
                                           "--enable-unsafe-swiftshader",
                                           "--ignore-gpu-blocklist",
                                           "--no-sandbox", "--disable-dev-shm-usage"],
                                     executable_path=chromium or None)
    except Exception as e:
        server.shutdown()
        raise NoBrowser(browser_hint(e, chromium)) from e
    page = browser.new_page(viewport={"width": camera.width, "height": camera.height})
    page.set_default_timeout(600_000)
    page.add_init_script(STOP_PAGE_ANIMATION)
    page.goto(f"http://127.0.0.1:{server.server_address[1]}/index.html"
              "?shot=1&aa=0&shadows=1&mirror=0")        # windows mirror the sky, not the street:
    #                                       a fresh street picture per frame doubles its time
    # polling by the clock, not by animation frame: STOP_PAGE_ANIMATION took the
    # frames away, and playwright's default polling waits for one of them.
    page.wait_for_function("window.__ready === true", polling=200)
    if not page.evaluate("!!window.__dataset"):
        raise SystemExit("this explorer folder is from an older build: run build-explorer again")
    page.evaluate(HIDE_PAGE_UI)
    if not spec.occlusion:
        page.evaluate("() => window.__dataset.occlusion && window.__dataset.occlusion(false)")
    return server, browser, page


@contextlib.contextmanager
def explorer_page(explorer_dir: Path, width: int, height: int):  # pragma: no cover - browser
    """The explorer page of a built folder, served locally and opened in headless Chromium with
    its own draw loop stopped. Yields the Playwright page once `window.__dataset` is ready."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as e:
        raise SystemExit("this drives a browser: pip install playwright") from e
    with sync_playwright() as pw:
        server, browser, page = _page_for(pw, explorer_dir, CameraSpec(width=width, height=height),
                                          DatasetSpec())
        try:
            yield page
        finally:
            browser.close()
            server.shutdown()


# A frame's moment is drawn from this many seconds of campus life: longer than any walk or round
# of the traffic takes, so that nobody turns up twice in the same spot by design.
CLOCK_S = 3600.0
HOLD_CLOCK = "(t) => window.__dataset.clock && window.__dataset.clock(t)"


def frame_rng(seed: int, index: int):
    """The random draws for one frame, from its own number.

    Not one stream for the whole run: a shared stream would make every frame depend on how
    many frames came before it in the same process, so a set drawn by four workers would not
    be the set drawn by one. This way frame 57 gets the same weather, the same jitter and the
    same grain whatever else is being drawn."""
    return np.random.default_rng([seed, index])


def _render_shard(job: dict) -> dict:  # pragma: no cover - browser
    """Draw one worker's frames. Returns its rows, its skips and the page's class table."""
    from PIL import Image
    from playwright.sync_api import sync_playwright

    from .rig import mount_view, mounts

    explorer_dir, out_dir = Path(job["explorer_dir"]), Path(job["out_dir"])
    camera, spec, places = job["camera"], job["spec"], job["places"]
    ox, oy, oz = job["origin"]
    tag = job["tag"]
    rows, skipped = [], 0
    rig = mounts(camera)
    ss = spec.supersample
    # A barrel-distorted corner is fed by a ray that lands outside the pinhole frame, so
    # every pass is drawn on a wider sensor at the same focal length and warped down to
    # the output. Sized once, so the colour pass and the label passes are framed alike.
    lens = camera.lens
    pad = padded_sensor(camera.width, camera.height, camera.hfov_deg, lens)
    maps_rgb = None if lens.ideal else source_maps(
        camera.width, camera.height, camera.hfov_deg, lens, pad, ss=ss)
    maps_lbl = None if lens.ideal else source_maps(
        camera.width, camera.height, camera.hfov_deg, lens, pad, ss=1)
    vignette = vignette_gain(camera.width, camera.height, camera.hfov_deg, lens)
    aspect = pad["aspect"]

    with sync_playwright() as pw:
        server, browser, page = _page_for(pw, explorer_dir, camera, spec)
        classes = page.evaluate("window.__dataset.classes()")
        slope_rule = page.evaluate("window.__dataset.slopeRule ? "
                                   "window.__dataset.slopeRule() : null")
        names = {c["id"]: c["name"] for c in classes}
        for done, (n, sample) in enumerate(job["frames"]):
            rng = frame_rng(spec.seed, n)
            pose = jitter_pose(sample, camera, rng)
            cloud = bool(rng.random() < spec.overcast_share)
            look = {"hour": float(rng.choice(spec.hours)),
                    "overcast": cloud,
                    "wet": bool(rng.random() < spec.wet_share[int(cloud)]),
                    "exposure": float(rng.uniform(*spec.exposure)),
                    "agents": bool(rng.random() < spec.people_share)}
            # The campus moves: each frame is a moment of its own, one for all its cameras.
            moment = round(float(frame_rng(spec.seed + 1, n).uniform(0.0, CLOCK_S)), 2)
            # the body's rock (pitch and height error) is shared by every camera on it
            rock = pose["pitch"] - math.radians(camera.tilt_deg)
            lift = pose["eye"] - camera.height_m
            foot = page.evaluate("(a) => window.__dataset.groundAt(a.x, a.z)",
                                 {"x": pose["x"], "z": pose["z"]})
            if foot is None:
                skipped += len(rig)
                continue
            page.evaluate("(l) => window.__dataset.setLook(l)", look)
            for mount in rig:
                view = mount_view(pose["x"], pose["z"], pose["yaw"], mount)
                placed = page.evaluate("(a) => window.__dataset.setView(a)", {
                    **view, "pitch": view["pitch"] + rock, "eye": view["eye"] + lift,
                    "foot": foot, "hfov": pad["hfov_deg"], "aspect": aspect})
                if not placed:
                    skipped += 1
                    continue
                page.evaluate(HOLD_CLOCK, moment)
                page.evaluate("() => window.__dataset.pass('real')")
                drawn = png_array(page.evaluate(
                    f"window.__dataset.render({pad['render_w']}, {pad['render_h']}, {ss})"))
                if maps_rgb is None:
                    shrunk = Image.fromarray(drawn)
                else:
                    # Distort at the supersampled size, then shrink: warping the small image
                    # would alias the corners, where the lens moves pixels furthest.
                    shrunk = Image.fromarray(np.clip(
                        warp_bilinear(drawn.astype(np.float32), maps_rgb), 0, 255).astype(np.uint8))
                rgb = shrunk.resize((camera.width, camera.height), Image.LANCZOS)
                passes = {}
                for kind in ("sem", "trav", "depth"):
                    page.evaluate(f"() => window.__dataset.pass('{kind}')")
                    raw = png_array(page.evaluate(
                        f"window.__dataset.render({pad['render_w']}, {pad['render_h']}, 1)"))
                    passes[kind] = raw if maps_lbl is None else warp_nearest(raw, maps_lbl)
                page.evaluate("() => window.__dataset.pass('real')")
                sem, trav = passes["sem"][..., 0], passes["trav"][..., 0]
                depth = decode_depth_mm(passes["depth"])
                near = depth[(depth < 65535)]
                if near.size == 0 or np.median(near) < 300:
                    skipped += 1                       # pressed against a wall or inside a crown
                    continue
                # The lens darkens the corners, then the sensor adds its own grain on top.
                arr = np.asarray(rgb).astype(np.float32) * vignette[..., None]
                arr = add_noise(arr, lens, rng)
                fid = f"{n:05d}" if not camera.rig else f"{n:05d}_{mount.name}"
                Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).save(
                    out_dir / "frames" / f"{fid}_rgb.jpg", quality=spec.jpeg_quality)
                frames = out_dir / "frames"
                Image.fromarray(sem.astype(np.uint8)).save(frames / f"{fid}_sem.png")
                Image.fromarray(trav.astype(np.uint8)).save(frames / f"{fid}_trav.png")
                Image.fromarray(depth.astype(np.uint16)).save(frames / f"{fid}_depth.png")
                rows.append({
                    "id": fid, "camera": mount.name, "place": sample["place"],
                    "split": places[sample["place"]],
                    "site_xy": [round(ox + placed["x"], 2), round(oy - placed["z"], 2)],
                    "ground_m": round(placed["foot"] + oz, 2),
                    "yaw_deg": round(math.degrees(view["yaw"]), 2),
                    "pitch_deg": round(math.degrees(view["pitch"] + rock), 2),
                    "camera_height_m": round(view["eye"] + lift, 3),
                    "route_heading_error_deg": round(-pose["yaw_error_deg"], 2),
                    "route_side_offset_m": round(-pose["side_m"], 3),
                    "route_s_m": round(sample["s"], 1), "clock_s": moment, **look,
                    "classes": class_fractions(sem, names),
                    "traversable_share": round(float((trav == 2).mean()), 4),
                    "blocked_share": round(float((trav == 0).mean()), 4)})
            if (done + 1) % 5 == 0 or done + 1 == len(job["frames"]):
                print(f"  {tag} {done + 1}/{len(job['frames'])} ({len(rows)} kept)", flush=True)
        browser.close()
    server.shutdown()
    return {"rows": rows, "skipped": skipped, "classes": classes, "slope_rule": slope_rule}


def worker_count(asked: int, frames: int) -> int:
    """How many browsers to run at once.

    Measured on this container: one Chromium on SwiftShader pins a single core at 100 % and
    leaves the other three idle -- the renderer is software and single-threaded, so the way to
    use the machine is more browsers, not a faster one. Each browser holds the whole campus in
    memory (about 1.8 GB for the 250 MB explorer), so the cap is memory as much as cores."""
    if asked > 0:
        return max(1, min(asked, frames))
    # 0, or anything nonsensical, means read the machine.
    cores = os.cpu_count() or 1
    free_gb = None
    try:                                            # Linux: what is actually available now
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemAvailable:"):
                free_gb = int(line.split()[1]) / (1024 * 1024)
    except OSError:
        pass
    by_memory = max(1, int((free_gb or 4.0) / 2.2)) if free_gb else 2
    return max(1, min(cores, by_memory, frames))


def build_dataset(explorer_dir: Path, out_dir: Path, camera: CameraSpec, spec: DatasetSpec,
                  progress=print) -> dict:  # pragma: no cover - browser
    """Draw the dataset from a built explorer folder (`campus-rover build-explorer`, not
    `--hosted`). Returns the summary written to `dataset.json`. With a camera rig every
    position is drawn from each camera on the rover (frame `<n>_<camera>`)."""
    try:
        import playwright.sync_api  # noqa: F401
    except ImportError as e:
        raise SystemExit("build-dataset drives a browser: pip install playwright") from e

    data = json.loads((explorer_dir / "data.json").read_text())
    if not isinstance(data["files"]["ground"], str):
        raise SystemExit("this explorer folder was built with --hosted (text chunks); build one "
                         "without it for the dataset")
    if spec.coverage == "auto":
        spec = replace(spec, coverage=default_coverage(data))
    if spec.coverage == "network":
        from .explorer import FLAG_UNDER_SOLID

        samples = network_samples(data["edges"], spec.spacing_m, both_ways=spec.both_ways,
                                  skip_flags=FLAG_UNDER_SOLID)
        walled = network_samples(data["edges"], spec.spacing_m, both_ways=spec.both_ways)
        where = f"the drivable network ({len(samples)} poses)"
        if len(walled) > len(samples):
            progress(f"  {len(walled) - len(samples)} poses skipped for standing inside a "
                     f"building the model draws with no way through")
    elif spec.coverage == "route":
        samples = route_samples(rover_legs(data), spec.spacing_m)
        where = f"route {', '.join(rover_keys(data))} ({len(samples)} poses)"
    else:
        raise SystemExit(f"coverage must be 'auto', 'network' or 'route', not {spec.coverage!r}")
    if not samples:
        raise SystemExit("no drivable points to place the camera on")
    progress(f"  poses from {where}")
    places = assign_places(samples, spec.place_m, spec.split, spec.seed)
    kept = drop_leaks(samples, places, spec.guard_m)
    if len(kept) < len(samples):
        progress(f"  {len(samples) - len(kept)} held-out poses dropped for standing within "
                 f"{spec.guard_m:.0f} m of another split")
    chosen = list(enumerate(pick_frames(kept, spec.frames)))
    (out_dir / "frames").mkdir(parents=True, exist_ok=True)
    lens = camera.lens
    if not lens.ideal:
        pad = padded_sensor(camera.width, camera.height, camera.hfov_deg, lens)
        progress(f"  lens: k1={lens.k1} k2={lens.k2}, drawn on a"
                 f" {pad['render_w']}x{pad['render_h']} sensor ({pad['grew_by']:.2f}x)"
                 f" at {pad['hfov_deg']:.1f} deg and warped down")

    n_workers = worker_count(spec.workers, len(chosen))
    # Interleaved, not sliced: every worker then covers the whole campus, so a run stopped
    # half way has frames from everywhere rather than from one end of the network.
    jobs = [{"explorer_dir": str(explorer_dir), "out_dir": str(out_dir), "camera": camera,
             "spec": spec, "places": places, "origin": data["origin"],
             "frames": chosen[k::n_workers], "tag": f"w{k}" if n_workers > 1 else "frame"}
            for k in range(n_workers) if chosen[k::n_workers]]
    progress(f"  {len(chosen)} frames over {len(jobs)} browser(s)")
    if len(jobs) == 1:
        results = [_render_shard(jobs[0])]
    else:
        ctx = multiprocessing.get_context("spawn")
        with concurrent.futures.ProcessPoolExecutor(len(jobs), mp_context=ctx) as pool:
            results = list(pool.map(_render_shard, jobs))

    rows = sorted((r for res in results for r in res["rows"]), key=lambda r: r["id"])
    skipped = sum(res["skipped"] for res in results)
    classes = results[0]["classes"]
    return write_outputs(out_dir, rows, classes, camera, spec, skipped, places,
                         results[0].get("slope_rule"))


def write_outputs(out_dir: Path, rows: list, classes: list, camera: CameraSpec, spec: DatasetSpec,
                  skipped: int, places: dict, slope_rule: dict | None = None) -> dict:
    (out_dir / "metadata.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    (out_dir / "classes.json").write_text(json.dumps({
        "sem": {"0": "sky", **{str(c["id"]): c["name"] for c in classes}},
        "sem_level": {c["name"]: c["level"] for c in classes},
        # The classes whose level the grade can move, and by how much. A walkway is
        # `traversable` in the table above and `conditional` or `blocked` in `trav` where it
        # is steep, because that is what the planner does with the same piece of ground.
        "sem_graded": sorted(c["name"] for c in classes if c.get("graded")),
        "slope_rule": slope_rule,
        "trav": {"0": "blocked", "1": "conditional", "2": "traversable", "3": "dynamic",
                 "4": "overhead", "255": "sky"},
        "depth": "uint16 millimetres along the camera axis; 65535 = farther than 65 m"}, indent=1))
    splits = {s: [r["id"] for r in rows if r["split"] == s] for s in ("train", "val", "test")}
    (out_dir / "splits.json").write_text(json.dumps({
        "by": f"place (a {spec.place_m:g} m square of ground); whole places are held out, and "
              f"a held-out frame standing within {spec.guard_m:g} m of another split was "
              f"dropped, because frames either side of a boundary see the same thing",
        "place_m": spec.place_m, "guard_m": spec.guard_m, "coverage": spec.coverage,
        "places": {str(k): v for k, v in places.items()}, **splits},
        indent=1))
    summary = {"frames": len(rows), "skipped": skipped, "camera": asdict(camera),
               "intrinsics": camera.intrinsics(), "spec": asdict(spec),
               "split_counts": {k: len(v) for k, v in splits.items()},
               "mean_traversable_share": round(float(np.mean(
                   [r["traversable_share"] for r in rows])), 4) if rows else None}
    (out_dir / "dataset.json").write_text(json.dumps(summary, indent=1))
    (out_dir / "README.md").write_text(readme(summary, camera))
    return summary


PLACEHOLDER_WARNING = """> **The camera in this dataset is a placeholder.** Its height, tilt, field of view and resolution are guesses, and so are its lens distortion, vignetting, colour fringing and noise, until the real rover's numbers go in `camera.yaml` and the dataset is built again. A model trained on it will expect this camera. The pose values come off a tape measure; the lens values come off a chequerboard and one call to `cv2.calibrateCamera`.

"""  # noqa: E501

README_TEMPLATE = """# UH Mānoa route dataset

{warning}{frames} frames along Holmes Hall → Campus Center → Architecture ({train} train, {val} validation, {test} test). Built by `campus-rover build-dataset` from the 3D campus model; `docs/WORLD.md` says where every part of the model comes from and what is assumed.

Per frame, `frames/<id>_*`:

| File | Content |
|---|---|
| `_rgb.jpg` | camera image ({width} x {height}): random time of day, clear or overcast sky, wet or dry pavement, exposure, people or not, sensor noise |
| `_sem.png` | class id per pixel (8-bit); `classes.json` maps ids to names; 0 = sky |
| `_trav.png` | 0 blocked, 1 conditional (grass, road, gravel), 2 traversable (walkway, ramp), 3 people and vehicles, 4 overhead (a tree crown the rover drives under), 255 sky. A surface the rover stands on is graded: past 8.3 % it is conditional, past 15 % blocked, the planner's own rule |
| `_depth.png` | 16-bit, millimetres along the camera axis; 65535 = farther than 65 m |

`metadata.jsonl` has one record per frame: site position (EPSG:32604), heading, camera height, the route's heading error and sideways offset from the camera (positive = to the left), lighting, and the share of each class. `splits.json` lists the frames of each split. **Splits are by place**: whole stretches of the route are held out, so a score on `test` measures how well a model handles ground it has not seen.

## What the labels are, and what they are not

- The labels are exact for the model, not for the real campus. Where the model is wrong (a ramp that is not there, a missing curb cut) the label is wrong the same way. The explorer lists the places to check.
- Traversability follows `traversal.py`: walkways and ramps are traversable; grass, road and gravel are conditional; stairs, curbs, walls, fences, buildings, trees and furniture are blocked; people and vehicles are their own class. The 8.3 % slope limit is the ADA figure, not your rover's.
- The images are rendered, not photographed. Expect a domain gap: measure it against real footage before trusting a model trained only on this.
- Intrinsics are an ideal pinhole: no lens distortion, no rolling shutter.

Camera: {intrinsics}
"""  # noqa: E501


def readme(summary: dict, camera: CameraSpec) -> str:
    c = summary["split_counts"]
    return README_TEMPLATE.format(
        # The lens is as much the camera as the tripod height is: either one still being a
        # guess means a model trained here expects hardware that does not exist.
        warning=(PLACEHOLDER_WARNING if camera.placeholder or camera.lens.placeholder else ""),
        frames=summary["frames"],
        train=c["train"], val=c["val"], test=c["test"], width=camera.width, height=camera.height,
        intrinsics=json.dumps(summary["intrinsics"]))


# ---- reading a dataset back -------------------------------------------------------------------


def frame_ids(root: Path, split: str) -> list[str]:
    """Frame ids of one split ("train", "val" or "test")."""
    return json.loads((Path(root) / "splits.json").read_text())[split]


def load_frame(root: Path, frame_id: str) -> dict:
    """One frame as arrays: `rgb` (H, W, 3 uint8), `sem` (H, W uint8 class ids), `trav` (H, W
    uint8), `depth_m` (H, W float32 meters, NaN beyond 65 m) and `meta` (the metadata record)."""
    from PIL import Image

    root = Path(root)
    frames = root / "frames"
    depth = np.asarray(Image.open(frames / f"{frame_id}_depth.png")).astype(np.float32)
    depth_m = np.where(depth >= 65535, np.nan, depth / 1000.0).astype(np.float32)
    meta = next(json.loads(line) for line in (root / "metadata.jsonl").read_text().splitlines()
                if json.loads(line)["id"] == frame_id)
    return {"rgb": np.asarray(Image.open(frames / f"{frame_id}_rgb.jpg").convert("RGB")),
            "sem": np.asarray(Image.open(frames / f"{frame_id}_sem.png")),
            "trav": np.asarray(Image.open(frames / f"{frame_id}_trav.png")),
            "depth_m": depth_m, "meta": meta}
