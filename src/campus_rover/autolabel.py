"""Labels for the rover's own camera frames, made from what the rover measured, not drawn.

`campus-rover drive --record` keeps each camera's colour image (through its own lens) with its
depth aligned to it, and writes the time, the odometry pose and where the rover thought it was
on the map to `frames.jsonl`; `track.jsonl` holds the odometry pose ten times a second. This
module turns those into training frames in the layout `build-dataset` writes (`dataset.py`):
the image re-projected into the fixed view the models see, and a label per pixel with the same
codes as the simulated frames:

    0 blocked, 1 conditional, 2 traversable, 3 people and vehicles, 255 unknown

255 is not trained on, so a pixel no cue can vouch for costs nothing. Every label needs the
camera's depth to say what is ground and what stands up; beyond the depth's range the image
stays 255, unless SAM 2 grows a surface out to its real edge (`grow_with_masks`). The cues,
strongest first:

1. **People and vehicles** (3): the detector's boxes, on the pixels inside a box that stand up
   at the box's own distance. The rest of a box keeps what the depth says.
2. **Things that stand up** (0): depth points more than a step (10 cm, plus the depth's own
   error at that range) above the lowest ground within half a metre: the rover's own rule
   (`LocalGrid.mark_points`).
3. **Where the rover drove** (2): its body, 10 cm smaller all round, swept along the odometry
   track a few seconds either side of the frame, on pixels the depth calls ground. Wheel
   odometry drifts little over seconds. A recording where the rover stood still (`--dry-run`
   has no wheel odometry) gives none.
4. **The map** (`traversability.npz` from `build-traversal`): the surveyed level under each
   depth-ground pixel, through the site pose recorded with the frame, and only well inside a
   region: the pose is off by a metre or two, and further at range from the heading error.

Where the rover drove over ground the map calls blocked, the two disagree and the pixel stays
unknown; each frame's record counts such pixels (`conflict_px`). A road the rover crossed stays
conditional, as in the simulated labels.

The frames show people. What this writes goes under `out/` or the site's `cache/`, which are not
in git; keep it on your own machines (docs/TRAINING.md).
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from .traversal import CODE, UNKNOWN_CODE

BLOCKED, CONDITIONAL, TRAVERSABLE = CODE["blocked"], CODE["conditional"], CODE["traversable"]
DYNAMIC = 3
UNKNOWN = UNKNOWN_CODE
NAMES = {BLOCKED: "blocked", CONDITIONAL: "conditional", TRAVERSABLE: "traversable",
         DYNAMIC: "dynamic", UNKNOWN: "unknown"}
MOVING_KINDS = ("person", "wheeled", "vehicle", "animal")
COLOURS = {BLOCKED: (220, 50, 40), CONDITIONAL: (240, 170, 30), TRAVERSABLE: (40, 170, 70),
           DYNAMIC: (60, 110, 230)}


@dataclass
class LabelParams:
    """Each number is an assumption, named so it can be changed and recorded with the labels."""

    step_m: float = 0.10              # rises more than this above the ground: stands up
    ground_tol_m: float = 0.04        # within this of the ground: ground
    # The D435i's depth error grows with the distance squared: about 3 cm at 3 m and 13 cm at
    # 6 m (cameras.py, d435i notes). Thresholds widen by `err_k` such errors.
    depth_err_per_m2: float = 0.0036
    err_k: float = 2.0
    cell_m: float = 0.1               # ground model: mean height per cell ...
    ground_window_m: float = 0.5      # ... and the lowest cell within this
    ground_range_m: float = 5.0       # depth calls ground no further than this
    track_before_s: float = 10.0      # the swept body: this long before the frame ...
    track_after_s: float = 10.0       # ... and after it
    body_margin_m: float = 0.10       # the body shrunk by this all round (odometry drift)
    min_travel_m: float = 0.5         # less travel than this in the window: no footprint
    pose_err_m: float = 1.5           # the recorded site pose is off by up to this ...
    yaw_err_deg: float = 3.0          # ... and its heading by this
    person_depth_m: float = 0.6       # a person's pixels: within this of the box's distance
    det_threshold: float = 0.4


# ---- reading a recording -------------------------------------------------------------------------


def run_of(row: dict) -> str:
    """The run a frame belongs to (older recordings name it only in the id)."""
    return str(row["run"]) if row.get("run") else str(row["id"]).rsplit("_", 2)[0]


@dataclass
class Recording:
    """A folder `drive --record` wrote: `frames.jsonl`, the images, and `track.jsonl`."""

    root: Path
    rows: list
    tracks: dict                       # run -> (N, 4): t, x, y, yaw (unwrapped), odom frame

    @classmethod
    def load(cls, root: Path) -> Recording:
        root = Path(root)
        index = root / "frames.jsonl"
        if not index.exists():
            raise FileNotFoundError(f"{index} is missing: record frames with `campus-rover "
                                    f"drive ... --record` first")
        rows = [json.loads(line) for line in index.read_text().splitlines() if line.strip()]
        samples: dict[str, dict[float, tuple]] = {}
        track = root / "track.jsonl"
        if track.exists():
            for line in track.read_text().splitlines():
                if line.strip():
                    r = json.loads(line)
                    samples.setdefault(str(r["run"]), {})[float(r["t"])] = tuple(r["odom"])
        for r in rows:                 # an older recording has only the frames' own poses
            samples.setdefault(run_of(r), {}).setdefault(float(r["t"]), tuple(r["odom"]))
        tracks = {}
        for run, d in samples.items():
            ts = sorted(d)
            arr = np.array([[t, *d[t]] for t in ts], float).reshape(-1, 4)
            arr[:, 3] = np.unwrap(arr[:, 3])
            tracks[run] = arr
        return cls(root, rows, tracks)

    def pose_at(self, row: dict) -> np.ndarray | None:
        """The odometry pose (x, y, yaw) at the frame's time."""
        w = self.window(row, 0.0, 0.0)
        return w[0] if len(w) else None

    def window(self, row: dict, before_s: float, after_s: float,
               step_s: float = 0.1) -> np.ndarray:
        """Odometry poses (K, 3) from `before_s` before the frame to `after_s` after it, every
        `step_s`, interpolated along the track."""
        tr = self.tracks.get(run_of(row))
        if tr is None or not len(tr):
            return np.zeros((0, 3))
        t = float(row["t"])
        lo, hi = max(t - before_s, tr[0, 0]), min(t + after_s, tr[-1, 0])
        if hi < lo:
            return np.zeros((0, 3))
        ts = np.arange(lo, hi + 1e-9, step_s) if hi > lo else np.array([lo])
        return np.stack([np.interp(ts, tr[:, 0], tr[:, k]) for k in (1, 2, 3)], 1)

    def images(self, row: dict) -> tuple[np.ndarray, np.ndarray | None]:
        """Colour (H, W, 3) uint8 and depth (H, W) metres, NaN where none, as recorded."""
        from PIL import Image

        rgb = np.asarray(Image.open(self.root / row["rgb"]).convert("RGB"))
        depth = None
        if row.get("depth"):
            mm = np.asarray(Image.open(self.root / row["depth"])).astype(np.float32)
            depth = np.where(mm > 0, mm / 1000.0, np.nan).astype(np.float32)
        return rgb, depth


# ---- the view and its points ---------------------------------------------------------------------


class ViewMaker:
    """Recorded frames -> the fixed view the models see (`camera.yaml`), and each pixel of the
    view -> a point in the rover frame through that camera's mount."""

    def __init__(self, camera) -> None:
        from .dataset import to_mono

        self._mono = to_mono
        self.camera = camera
        self.view = camera.view()
        self.rect = camera.rectifier()
        self.mono = camera.is_mono()
        prof = camera.camera_profile()
        self.depth_range = (prof.depth_range_m if prof is not None and prof.depth_range_m
                            else (0.3, 6.0))
        self.mounts = {c.name: c.mount for c in camera.rig()}
        h, w = self.view.height, self.view.width
        v, u = np.mgrid[0:h, 0:w]
        rays = self.view.unproject(np.stack([u.ravel(), v.ravel()], 1).astype(float))
        self.rays = (rays / rays[:, 2:3]).reshape(h, w, 3)     # z = 1: times depth = point

    @property
    def shape(self) -> tuple[int, int]:
        return self.view.height, self.view.width

    def image(self, rgb: np.ndarray) -> np.ndarray:
        img = self.rect.apply(rgb) if self.rect is not None else np.asarray(rgb)
        if img.shape[:2] != self.shape:
            raise ValueError(f"a {img.shape[1]}x{img.shape[0]} frame for a {self.shape[1]}x"
                             f"{self.shape[0]} view: is camera.yaml the one it was recorded with?")
        return self._mono(img).astype(np.uint8) if self.mono else img.astype(np.uint8)

    def depth(self, depth: np.ndarray | None) -> np.ndarray | None:
        """Depth in the view (nearest pixel, never blended), NaN outside the depth's range."""
        if depth is None:
            return None
        d = np.nan_to_num(np.asarray(depth, np.float32), nan=0.0)
        if self.rect is not None:
            d = self.rect.apply(d, nearest=True)
        lo, hi = self.depth_range
        return np.where((d >= lo) & (d <= hi), d, np.nan).astype(np.float32)

    def points(self, camera_name: str, depth_view: np.ndarray) -> np.ndarray:
        """(H, W, 3) rover-frame points, NaN where there is no depth."""
        if camera_name not in self.mounts:
            raise ValueError(f"camera {camera_name!r} is not in camera.yaml "
                             f"({sorted(self.mounts)})")
        pc = self.rays * depth_view[..., None]
        return self.mounts[camera_name].to_rover(pc.reshape(-1, 3)).reshape(pc.shape)


# ---- the cues ------------------------------------------------------------------------------------


def ground_and_standing(pts: np.ndarray, z_cam: np.ndarray, p: LabelParams
                        ) -> tuple[np.ndarray, np.ndarray]:
    """Which pixels are ground and which stand up, from their rover-frame points (H, W, 3) and
    their distance along the camera axis (H, W, NaN where none). The ground is the lowest
    cell-mean height within `ground_window_m`: the mean shrugs off a single bad depth sample,
    the lowest cell finds the ground beside a wall or a curb."""
    from scipy.ndimage import minimum_filter

    ground = np.zeros(z_cam.shape, bool)
    stand = np.zeros(z_cam.shape, bool)
    ok = np.isfinite(z_cam)
    if not ok.any():
        return ground, stand
    P, zc = pts[ok], z_cam[ok]
    ij = np.floor(P[:, :2] / p.cell_m).astype(int)
    ij -= ij.min(0)
    shape = tuple(ij.max(0) + 1)
    total, count = np.zeros(shape), np.zeros(shape)
    np.add.at(total, (ij[:, 0], ij[:, 1]), P[:, 2])
    np.add.at(count, (ij[:, 0], ij[:, 1]), 1)
    mean = np.where(count > 0, total / np.maximum(count, 1), np.inf)
    r = max(1, int(round(p.ground_window_m / p.cell_m)))
    ref = minimum_filter(mean, size=2 * r + 1, mode="constant", cval=np.inf)[ij[:, 0], ij[:, 1]]
    rise = P[:, 2] - ref
    err = p.err_k * p.depth_err_per_m2 * zc ** 2
    stand[ok] = rise > p.step_m + err
    ground[ok] = (rise <= p.ground_tol_m + err) & (zc <= p.ground_range_m)
    return ground, stand


def relative_poses(poses: np.ndarray, at: np.ndarray) -> np.ndarray:
    """Odometry poses (K, 3) -> the same poses in the rover frame at pose `at` (3,)."""
    dx, dy = poses[:, 0] - at[0], poses[:, 1] - at[1]
    c, s = math.cos(at[2]), math.sin(at[2])
    return np.stack([c * dx + s * dy, -s * dx + c * dy, poses[:, 2] - at[2]], 1)


def travelled_m(poses: np.ndarray) -> float:
    if len(poses) < 2:
        return 0.0
    return float(np.hypot(*np.diff(poses[:, :2], axis=0).T).sum())


def footprint(xy: np.ndarray, poses: np.ndarray, vehicle, margin_m: float,
              res: float = 0.05) -> np.ndarray:
    """Which points (N, 2) lie under the rover's body, shrunk by `margin_m`, swept along
    `poses` (K, 3), all in one frame."""
    from PIL import Image, ImageDraw

    out = np.zeros(len(xy), bool)
    if not len(poses) or not len(xy):
        return out
    x_lo, x_hi = -vehicle.rear_overhang_m + margin_m, vehicle.front_reach_m - margin_m
    hw = vehicle.half_width_m - margin_m
    if x_hi <= x_lo or hw <= 0:
        return out
    body = np.array([[x_lo, -hw], [x_hi, -hw], [x_hi, hw], [x_lo, hw]])
    c, s = np.cos(poses[:, 2]), np.sin(poses[:, 2])
    cx = poses[:, None, 0] + c[:, None] * body[:, 0] - s[:, None] * body[:, 1]
    cy = poses[:, None, 1] + s[:, None] * body[:, 0] + c[:, None] * body[:, 1]
    x0, y0 = cx.min() - res, cy.min() - res
    w = int(math.ceil((cx.max() + res - x0) / res)) + 1
    h = int(math.ceil((cy.max() + res - y0) / res)) + 1
    img = Image.new("1", (w, h), 0)
    draw = ImageDraw.Draw(img)
    for k in range(len(poses)):
        draw.polygon([((cx[k, n] - x0) / res, (cy[k, n] - y0) / res) for n in range(4)], fill=1)
    grid = np.asarray(img, bool)
    col = np.floor((xy[:, 0] - x0) / res).astype(int)
    row = np.floor((xy[:, 1] - y0) / res).astype(int)
    inside = (col >= 0) & (col < w) & (row >= 0) & (row < h)
    out[inside] = grid[row[inside], col[inside]]
    return out


@dataclass
class MapLevels:
    """The surveyed ground's levels (`traversal.build_traversability`), with each cell's
    distance to the nearest cell of another level: a label is taken only that deep inside."""

    level: np.ndarray                 # (rows, cols), row 0 = south
    x0: float
    y0: float
    res: float
    depth_m: np.ndarray               # distance to the nearest other level, metres

    @classmethod
    def from_grid(cls, grid: dict, bbox: tuple | None = None) -> MapLevels:
        """`bbox` (x0, y0, x1, y1) crops a campus-wide grid to where the frames were taken."""
        from scipy.ndimage import distance_transform_edt

        level, x0, y0, res = grid["level"], float(grid["x0"]), float(grid["y0"]), \
            float(grid["res"])
        if bbox is not None:
            c0 = max(0, int((bbox[0] - x0) // res))
            r0 = max(0, int((bbox[1] - y0) // res))
            c1 = min(level.shape[1], int(math.ceil((bbox[2] - x0) / res)) + 1)
            r1 = min(level.shape[0], int(math.ceil((bbox[3] - y0) / res)) + 1)
            if c1 <= c0 or r1 <= r0:
                raise ValueError("the recorded poses are all outside the traversability map")
            level = level[r0:r1, c0:c1]
            x0, y0 = x0 + c0 * res, y0 + r0 * res
        level = np.asarray(level, np.uint8)
        depth = np.zeros(level.shape, np.float32)
        for code in (BLOCKED, CONDITIONAL, TRAVERSABLE):
            m = level == code
            if m.any():
                depth[m] = (distance_transform_edt(m) * res)[m]
        return cls(level, x0, y0, res, depth)

    @classmethod
    def load(cls, path: Path, bbox: tuple | None = None) -> MapLevels:
        from .traversal import load_grid

        return cls.from_grid(load_grid(path), bbox)

    def lookup(self, xy: np.ndarray, margin_m: np.ndarray | float) -> np.ndarray:
        """Levels (N,) of site points (N, 2), UNKNOWN where the map has none or the point is
        within `margin_m` of another level."""
        xy = np.asarray(xy, float).reshape(-1, 2)
        col = np.floor((xy[:, 0] - self.x0) / self.res).astype(int)
        row = np.floor((xy[:, 1] - self.y0) / self.res).astype(int)
        inside = (col >= 0) & (col < self.level.shape[1]) & (row >= 0) & \
            (row < self.level.shape[0])
        out = np.full(len(xy), UNKNOWN, np.uint8)
        r, c = row[inside], col[inside]
        lev = self.level[r, c]
        deep = self.depth_m[r, c] >= np.broadcast_to(margin_m, len(xy))[inside]
        out[inside] = np.where((lev <= TRAVERSABLE) & deep, lev, UNKNOWN)
        return out


def to_site(xy_rover: np.ndarray, pose) -> np.ndarray:
    """Rover-frame points (N, 2) -> the site frame through a pose (x, y, yaw)."""
    c, s = math.cos(pose[2]), math.sin(pose[2])
    return np.stack([pose[0] + c * xy_rover[:, 0] - s * xy_rover[:, 1],
                     pose[1] + s * xy_rover[:, 0] + c * xy_rover[:, 1]], 1)


def dynamic_pixels(stand: np.ndarray, z_cam: np.ndarray, box, person_depth_m: float
                   ) -> np.ndarray:
    """The pixels of a person (or bike, car, animal) inside its box: those that stand up at
    the box's own distance, the median over the middle third of the box. The wall behind
    them is further away and stays blocked."""
    h, w = stand.shape
    x1, y1, x2, y2 = (int(round(v)) for v in box)
    x1, x2 = max(0, x1), min(w, x2)
    y1, y2 = max(0, y1), min(h, y2)
    out = np.zeros(stand.shape, bool)
    if x2 <= x1 or y2 <= y1:
        return out
    third = max(1, (x2 - x1) // 3)
    mid = (slice(y1, y2), slice(x1 + third, max(x1 + third + 1, x2 - third)))
    zs = z_cam[mid][stand[mid] & np.isfinite(z_cam[mid])]
    if not zs.size:
        return out
    near = np.abs(z_cam[y1:y2, x1:x2] - float(np.median(zs))) <= person_depth_m
    out[y1:y2, x1:x2] = stand[y1:y2, x1:x2] & near
    return out


def grow_with_masks(label: np.ndarray, masks, min_seed_px: int = 150,
                    agree: float = 0.95) -> int:
    """Spread the labels to the real edges of each surface: a mask (from SAM 2) whose labelled
    pixels are at least `agree` one class takes that class on its unlabelled pixels. A mask
    that spans two surfaces (walkway and lawn) disagrees with itself and is skipped. Larger
    masks first; a pixel is filled once. People and vehicles never grow: they come from their
    own boxes. Returns the pixels filled (in place)."""
    filled = 0
    open_ = label == UNKNOWN
    for m in sorted((np.asarray(m, bool) for m in masks), key=lambda m: -int(m.sum())):
        seeds = label[m & (label != UNKNOWN)]
        if seeds.size < min_seed_px:
            continue
        counts = np.bincount(seeds, minlength=256)
        top = int(np.argmax(counts))
        if top == DYNAMIC or counts[top] < agree * seeds.size:
            continue
        sel = m & open_
        label[sel] = top
        open_ &= ~sel
        filled += int(sel.sum())
    return filled


def prompt_points(label: np.ndarray, code: int, rng, points: int = 3, negatives: int = 2,
                  min_seed_px: int = 150, max_regions: int = 4) -> list:
    """Point prompts for each large patch of one class: `points` inside it (positive) and
    `negatives` on other labelled classes. [(coords (K, 2) x, y; labels (K,) 1/0)]."""
    from scipy import ndimage

    seeds = ndimage.binary_erosion(label == code, iterations=2)
    lab, n = ndimage.label(seeds)
    if not n:
        return []
    sizes = ndimage.sum(seeds, lab, range(1, n + 1))
    oy, ox = np.nonzero((label != code) & (label != UNKNOWN))
    out = []
    for k in np.argsort(-sizes)[:max_regions]:
        if sizes[k] < min_seed_px:
            break
        ys, xs = np.nonzero(lab == k + 1)
        pick = rng.choice(len(xs), size=min(points, len(xs)), replace=False)
        coords = [np.stack([xs[pick], ys[pick]], 1)]
        if len(ox) and negatives:
            neg = rng.choice(len(ox), size=min(negatives, len(ox)), replace=False)
            coords.append(np.stack([ox[neg], oy[neg]], 1))
        c = np.concatenate(coords).astype(np.float32)
        out.append((c, np.array([1] * len(pick) + [0] * (len(c) - len(pick)), np.int32)))
    return out


class Sam2Masker:  # pragma: no cover - needs PyTorch, SAM 2 and its weights
    """Masks from SAM 2.1 (Apache-2.0, code and weights: github.com/facebookresearch/sam2),
    prompted with the cues' own labels: a box around each person or vehicle, and a few points
    inside each large labelled patch of ground. Install it from Meta's repository
    (`pip install "git+https://github.com/facebookresearch/sam2.git"`: the `sam2` on PyPI is
    someone else's upload); the weights come from Hugging Face on first use. The small model
    fits a 6 GB card easily. On cards older than the RTX 30 series it runs in float32: they
    have no native bfloat16, and float16 can overflow in its attention."""

    def __init__(self, model_id: str = "facebook/sam2.1-hiera-small", device: str | None = None,
                 seed: int = 0) -> None:
        import torch
        from sam2.sam2_image_predictor import SAM2ImagePredictor

        self.torch = torch
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        self.predictor = SAM2ImagePredictor.from_pretrained(model_id, device=self.device)
        self.rng = np.random.default_rng(seed)

    def __call__(self, img: np.ndarray, label: np.ndarray, boxes) -> tuple[list, list]:
        ground, dynamic = [], []
        with self.torch.inference_mode():
            self.predictor.set_image(np.asarray(img))
            for box in boxes:
                masks, _, _ = self.predictor.predict(box=np.asarray(box, np.float32),
                                                     multimask_output=False)
                dynamic.append(np.asarray(masks[0]) > 0)
            for code in (BLOCKED, CONDITIONAL, TRAVERSABLE):
                for coords, labels in prompt_points(label, code, self.rng):
                    masks, _, _ = self.predictor.predict(point_coords=coords,
                                                         point_labels=labels,
                                                         multimask_output=True)
                    ground += [np.asarray(m) > 0 for m in masks]
        return ground, dynamic


# ---- one frame -----------------------------------------------------------------------------------


@dataclass
class FrameLabels:
    label: np.ndarray                  # (H, W) uint8 codes
    stats: dict


def label_frame(vm: ViewMaker, row: dict, img: np.ndarray, depth_view: np.ndarray | None,
                odom_window: np.ndarray, odom_now: np.ndarray | None, p: LabelParams,
                vehicle, detections=(), map_levels: MapLevels | None = None,
                masker=None) -> FrameLabels:
    """The label for one recorded frame, already in the view (`img`, `depth_view`)."""
    h, w = vm.shape
    label = np.full((h, w), UNKNOWN, np.uint8)
    stats = {"depth_px": 0, "footprint_px": 0, "map_px": 0, "dynamic_px": 0, "grown_px": 0,
             "conflict_px": 0, "moving": False}
    if depth_view is None:
        stats["note"] = "no depth"
        return FrameLabels(label, stats)
    pts = vm.points(row["camera"], depth_view)
    ground, stand = ground_and_standing(pts, depth_view, p)
    stats["depth_px"] = int(ground.sum() + stand.sum())
    label[stand] = BLOCKED

    gy, gx = np.nonzero(ground)
    gxy = pts[gy, gx, :2]
    from_map = np.full(len(gxy), UNKNOWN, np.uint8)
    if map_levels is not None and row.get("pose") is not None:
        rng_m = np.hypot(gxy[:, 0], gxy[:, 1])
        margin = p.pose_err_m + rng_m * math.radians(p.yaw_err_deg)
        from_map = map_levels.lookup(to_site(gxy, row["pose"]), margin)
    under = np.zeros(len(gxy), bool)
    if odom_now is not None and len(odom_window):
        rel = relative_poses(odom_window, odom_now)
        stats["moving"] = travelled_m(rel) >= p.min_travel_m
        if stats["moving"]:
            under = footprint(gxy, rel, vehicle, p.body_margin_m)
    lab = from_map.copy()
    lab[under & (from_map == UNKNOWN)] = TRAVERSABLE
    conflict = under & (from_map == BLOCKED)
    lab[conflict] = UNKNOWN
    label[gy, gx] = lab
    stats["map_px"] = int((from_map != UNKNOWN).sum())
    stats["footprint_px"] = int(under.sum())
    stats["conflict_px"] = int(conflict.sum())

    boxes = []
    for d in detections:
        if d.kind in MOVING_KINDS:
            boxes.append(d.box)
            mask = dynamic_pixels(stand, depth_view, d.box, p.person_depth_m)
            label[mask] = DYNAMIC
    if masker is not None:
        ground_masks, dyn_masks = masker(img, label, boxes)
        for m in dyn_masks:
            sel = np.asarray(m, bool) & ((label == UNKNOWN) | (label == BLOCKED))
            label[sel] = DYNAMIC
        stats["grown_px"] = grow_with_masks(label, ground_masks)
    stats["dynamic_px"] = int((label == DYNAMIC).sum())
    stats["shares"] = {NAMES[c]: round(float((label == c).mean()), 4) for c in NAMES}
    return FrameLabels(label, stats)


def overlay(img: np.ndarray, label: np.ndarray, alpha: float = 0.45) -> np.ndarray:
    """The image with each labelled class tinted, for a person to check (unknown: untinted)."""
    out = img.astype(np.float32).copy()
    for code, colour in COLOURS.items():
        m = label == code
        out[m] = (1 - alpha) * out[m] + alpha * np.array(colour, np.float32)
    return out.clip(0, 255).astype(np.uint8)


# ---- splits --------------------------------------------------------------------------------------


def place_of(row: dict, place_m: float) -> str:
    """Frames are held out by place, as in `build-dataset`: a square of the site `place_m`
    wide, or, with no site pose, a minute of one run's driving."""
    pose = row.get("pose")
    if pose is not None:
        return f"{math.floor(pose[0] / place_m)}_{math.floor(pose[1] / place_m)}"
    return f"{run_of(row)}_m{math.floor(float(row['t']) / 60)}"


def split_places(places, split=(0.7, 0.15, 0.15), seed: int = 0) -> dict:
    uniq = sorted(set(places))
    n = len(uniq)
    order = [uniq[i] for i in np.random.default_rng(seed).permutation(n)]
    n_val = max(1, round(split[1] * n)) if n >= 3 else 0
    n_test = max(1, round(split[2] * n)) if n >= 3 else 0
    return {pl: "test" if i < n_test else "val" if i < n_test + n_val else "train"
            for i, pl in enumerate(order)}


# ---- a whole recording ---------------------------------------------------------------------------


def pose_bbox(rows: list, pad_m: float = 40.0) -> tuple | None:
    xy = np.array([r["pose"][:2] for r in rows if r.get("pose") is not None], float)
    if not len(xy):
        return None
    return (float(xy[:, 0].min() - pad_m), float(xy[:, 1].min() - pad_m),
            float(xy[:, 0].max() + pad_m), float(xy[:, 1].max() + pad_m))


def label_recording(rec_dir: Path, camera, out_dir: Path, params: LabelParams | None = None,
                    detector=None, map_levels: MapLevels | None = None, masker=None,
                    vehicle=None, check: int = 40, place_m: float = 80.0,
                    split=(0.7, 0.15, 0.15), seed: int = 0, limit: int | None = None,
                    progress=None) -> dict:
    """Label every frame of a recording into `out_dir` (the `build-dataset` layout):
    `frames/<id>_rgb.jpg` (the view), `_trav.png`, `_depth.png` (millimetres, 65535 none),
    `metadata.jsonl`, `splits.json`, `README.md`, and `check/<id>.jpg` overlays of every test
    frame and `check` others, for a person to look over."""
    from PIL import Image

    from .rover.local_plan import Vehicle

    p = params or LabelParams()
    vehicle = vehicle or Vehicle()
    rec = Recording.load(rec_dir)
    vm = ViewMaker(camera)
    rows = rec.rows[:limit] if limit else rec.rows
    out_dir = Path(out_dir)
    (out_dir / "frames").mkdir(parents=True, exist_ok=True)
    (out_dir / "check").mkdir(exist_ok=True)
    places = {r["id"]: place_of(r, place_m) for r in rows}
    splits = split_places(places.values(), split, seed)
    every = max(1, len(rows) // max(check, 1)) if check else 0
    meta, totals = [], {"frames": 0, "moving": 0, "conflict_px": 0}
    with open(out_dir / "metadata.jsonl", "w") as f:
        for k, row in enumerate(rows):
            rgb, depth = rec.images(row)
            img, dv = vm.image(rgb), vm.depth(depth)
            dets = detector(img) if detector is not None else []
            fl = label_frame(vm, row, img, dv,
                             rec.window(row, p.track_before_s, p.track_after_s),
                             rec.pose_at(row), p, vehicle, dets, map_levels, masker)
            fid = row["id"]
            Image.fromarray(img).save(out_dir / "frames" / f"{fid}_rgb.jpg", quality=92)
            Image.fromarray(fl.label).save(out_dir / "frames" / f"{fid}_trav.png")
            mm = np.full(vm.shape, 65535, np.uint16)
            if dv is not None:
                ok = np.isfinite(dv)
                mm[ok] = np.clip(np.round(dv[ok] * 1000), 0, 65534).astype(np.uint16)
            Image.fromarray(mm).save(out_dir / "frames" / f"{fid}_depth.png")
            sp = splits[places[fid]]
            if sp == "test" or (every and k % every == 0):
                Image.fromarray(overlay(img, fl.label)).save(out_dir / "check" / f"{fid}.jpg",
                                                             quality=85)
            rec_row = {"id": fid, "source": "real", "run": run_of(row),
                       "camera": row["camera"], "t": row["t"], "time": row.get("time"),
                       "odom": row.get("odom"), "pose": row.get("pose"),
                       "place": places[fid], "split": sp,
                       "detections": len([d for d in dets if d.kind in MOVING_KINDS]),
                       **fl.stats}
            f.write(json.dumps(rec_row) + "\n")
            meta.append(rec_row)
            totals["frames"] += 1
            totals["moving"] += int(fl.stats["moving"])
            totals["conflict_px"] += fl.stats["conflict_px"]
            if progress is not None and (k + 1) % 50 == 0:
                progress(f"  {k + 1} / {len(rows)} frames")
    by_split = {s: [m["id"] for m in meta if m["split"] == s] for s in ("train", "val", "test")}
    (out_dir / "splits.json").write_text(json.dumps({
        "by": f"place: a square {place_m:g} m wide (or a minute of driving with no site pose)",
        "places": splits, **by_split}, indent=1))
    (out_dir / "labels.json").write_text(json.dumps({str(k): v for k, v in NAMES.items()}))
    mean = {name: round(float(np.mean([m["shares"][name] for m in meta if "shares" in m]))
                        if meta else 0.0, 4) for name in NAMES.values()}
    summary = {"source": str(rec_dir), "frames": totals["frames"],
               "moving_frames": totals["moving"], "conflict_px": totals["conflict_px"],
               "split_counts": {s: len(v) for s, v in by_split.items()},
               "mean_shares": mean, "map": map_levels is not None,
               "detector": getattr(getattr(detector, "model", None), "key", None)
               if detector is not None else None,
               "sam2": masker is not None, "params": asdict(p)}
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=1))
    (out_dir / "README.md").write_text(readme(summary))
    return summary


def readme(s: dict) -> str:
    sh = s["mean_shares"]
    return f"""# Labelled rover frames (made, not drawn)

**People are in these images.** Keep this folder on your own machines: never in git, never
anywhere public. Blur faces in anything you show others.

Made by `campus-rover label-frames` (`src/campus_rover/autolabel.py`) from {s['source']}:
{s['frames']} frames, {s['moving_frames']} taken while the rover was moving (only those get
labels from where it drove). Splits by place: {s['split_counts']}.

| File | Content |
|---|---|
| `frames/<id>_rgb.jpg` | the camera's image in the fixed view the models see |
| `frames/<id>_trav.png` | 0 blocked, 1 conditional, 2 traversable, 3 people and vehicles, 255 unknown (not trained on) |
| `frames/<id>_depth.png` | the camera's depth in the view, millimetres, 65535 where none |
| `metadata.jsonl` | per frame: camera, poses, place, split, and how many pixels each cue labelled |
| `check/<id>.jpg` | the labels over the image (red blocked, amber conditional, green traversable, blue people and vehicles): every test frame and a sample of the rest |

Mean shares: {sh['traversable']:.1%} traversable, {sh['conditional']:.1%} conditional,
{sh['blocked']:.1%} blocked, {sh['dynamic']:.1%} people and vehicles, {sh['unknown']:.1%}
unknown. Map used: {s['map']}. Detector: {s['detector']}. SAM 2: {s['sam2']}.
Pixels where the rover drove over ground the map calls blocked (left unknown):
{s['conflict_px']}.

## Before training on it

- Look through `check/`. Every **test** frame is there: fix or drop the wrong ones (edit the
  `_trav.png` in any paint program that keeps the exact values, or delete the frame's line
  from `metadata.jsonl`). The test score is only worth what these labels are.
- The labels near the rover come from its depth, so they are measured; beyond the depth's
  range only SAM 2 adds labels. The map is used only well inside each region, because the
  recorded pose is off by `pose_err_m` ({s['params']['pose_err_m']} m).
- The numbers behind every rule are in `summary.json` (`params`).
"""  # noqa: E501
