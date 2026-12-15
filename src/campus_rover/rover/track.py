"""Follow detections from frame to frame, and on the ground.

Two layers:

1. **In the image**, ByteTrack's idea (Zhang et al. 2022; MIT): match the confident detections
   to tracks first, then use the weak ones only to keep existing tracks alive, which is what a
   person half hidden behind another looks like. Matching is by IoU against each track's
   Kalman-predicted box, solved as an assignment problem, and only within one rover class.
2. **On the ground**: each track's foot point goes through the camera mount to flat ground and,
   with the rover's pose, into the site frame, where a constant-velocity Kalman filter gives
   position and velocity. The local planner predicts people from that.

Ground position from one camera is rough: a 1.5 deg pitch error moves a point 5 m away by about
a metre at 0.7 m camera height. The measurement noise grows with range squared for that reason
(`GroundKalman.range_std`). Where the D435i's depth reaches the person's feet, the perception
places them from the depth instead (`perception.RigPerception`).
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field

import numpy as np

from .detect import Detection, iou

# ---- the box filter (ByteTrack / DeepSORT form) -----------------------------------------------


def _xyah(box) -> np.ndarray:
    x1, y1, x2, y2 = box
    w, h = max(x2 - x1, 1e-3), max(y2 - y1, 1e-3)
    return np.array([(x1 + x2) / 2, (y1 + y2) / 2, w / h, h])


class BoxKalman:
    """Box centre, aspect ratio and height, with their velocities, in pixels per frame."""

    std_pos, std_vel = 1 / 20, 1 / 160

    def __init__(self, box) -> None:
        z = _xyah(box)
        self.x = np.r_[z, np.zeros(4)]
        h = z[3]
        std = [2 * self.std_pos * h, 2 * self.std_pos * h, 1e-2, 2 * self.std_pos * h,
               10 * self.std_vel * h, 10 * self.std_vel * h, 1e-5, 10 * self.std_vel * h]
        self.p = np.diag(np.square(std))
        self.f = np.eye(8)
        self.f[:4, 4:] = np.eye(4)
        self.hm = np.eye(4, 8)

    def predict(self) -> None:
        h = self.x[3]
        q = np.square([self.std_pos * h, self.std_pos * h, 1e-2, self.std_pos * h,
                       self.std_vel * h, self.std_vel * h, 1e-5, self.std_vel * h])
        self.x = self.f @ self.x
        self.p = self.f @ self.p @ self.f.T + np.diag(q)

    def update(self, box) -> None:
        z = _xyah(box)
        h = self.x[3]
        r = np.diag(np.square([self.std_pos * h, self.std_pos * h, 1e-1, self.std_pos * h]))
        s = self.hm @ self.p @ self.hm.T + r
        k = self.p @ self.hm.T @ np.linalg.inv(s)
        self.x = self.x + k @ (z - self.hm @ self.x)
        self.p = (np.eye(8) - k @ self.hm) @ self.p

    @property
    def box(self) -> tuple[float, float, float, float]:
        cx, cy, a, h = self.x[:4]
        w = a * h
        return (cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)


# ---- the ground filter -------------------------------------------------------------------------


class GroundKalman:
    """Position and velocity on the ground (metres, seconds), constant velocity with random
    acceleration. `accel_std` is how sharply people change pace: an assumption until fitted
    to tracks from real footage."""

    accel_std = 1.0

    def __init__(self, xy, std: float, t: float) -> None:
        self.x = np.array([xy[0], xy[1], 0.0, 0.0])
        self.p = np.diag([std ** 2, std ** 2, 1.5 ** 2, 1.5 ** 2])   # walking pace unknown
        self.t = t

    @staticmethod
    def range_std(range_m: float) -> float:
        """Measurement error of a flat-ground point: 0.1 m plus 0.03 m per metre squared of
        range (about 1.5 deg of pitch error at 0.7 m height). Assumption, to be measured."""
        return 0.1 + 0.03 * range_m * range_m

    def _f_q(self, dt: float) -> tuple[np.ndarray, np.ndarray]:
        f = np.eye(4)
        f[0, 2] = f[1, 3] = dt
        g = np.array([[dt * dt / 2, 0], [0, dt * dt / 2], [dt, 0], [0, dt]])
        return f, g @ g.T * self.accel_std ** 2

    def predict_to(self, t: float) -> None:
        dt = max(t - self.t, 0.0)
        f, q = self._f_q(dt)
        self.x = f @ self.x
        self.p = f @ self.p @ f.T + q
        self.t = t

    def update(self, xy, std: float) -> None:
        hm = np.eye(2, 4)
        s = hm @ self.p @ hm.T + np.eye(2) * std ** 2
        k = self.p @ hm.T @ np.linalg.inv(s)
        self.x = self.x + k @ (np.asarray(xy, float) - hm @ self.x)
        self.p = (np.eye(4) - k @ hm) @ self.p

    def at(self, dt: float) -> tuple[np.ndarray, np.ndarray]:
        """Predicted position `dt` seconds ahead and its 2x2 covariance."""
        f, q = self._f_q(dt)
        p = f @ self.p @ f.T + q
        return (f @ self.x)[:2], p[:2, :2]

    @property
    def velocity(self) -> np.ndarray:
        return self.x[2:]


# ---- tracks ------------------------------------------------------------------------------------


@dataclass
class Track:
    id: int
    kind: str
    kf: BoxKalman
    score: float
    t: float
    hits: int = 1
    misses: int = 0
    confirmed: bool = False
    ground: GroundKalman | None = None

    @property
    def box(self) -> tuple[float, float, float, float]:
        return self.kf.box


@dataclass
class Tracker:
    """`update(detections, t)` once per frame; returns the confirmed tracks seen this frame.

    `to_ground(feet) -> (xy (N, 2), ok (N,), range_m (N,))` turns foot pixels into site
    coordinates (camera mount + rover pose). Without it tracks stay in the image.
    """

    high: float = 0.5          # a confident detection
    low: float = 0.1           # weak, only used to keep a track alive
    new: float = 0.6           # score needed to start a track
    min_iou: float = 0.2       # weakest overlap that still counts as the same object
    min_iou_low: float = 0.4   # ... for a weak detection
    max_lost_s: float = 1.0    # drop a track not seen for this long
    confirm_hits: int = 2      # frames before a new track is trusted
    tracks: list[Track] = field(default_factory=list)
    frames: int = 0
    _ids: itertools.count = field(default_factory=lambda: itertools.count(1))

    def update(self, detections: list[Detection], t: float, to_ground=None) -> list[Track]:
        first_frame = self.frames == 0
        self.frames += 1
        for tr in self.tracks:
            tr.kf.predict()
        high = [d for d in detections if d.score >= self.high]
        low = [d for d in detections if self.low <= d.score < self.high]
        seen: set[int] = set()

        pool = list(self.tracks)
        pairs, rest_tracks, rest_high = self._match(pool, high, self.min_iou)
        recent = [tr for tr in rest_tracks if tr.misses == 0]
        pairs_low, _, _ = self._match(recent, low, self.min_iou_low)
        for tr, det in pairs + pairs_low:
            tr.kf.update(det.box)
            tr.score, tr.t, tr.misses = det.score, t, 0
            tr.hits += 1
            tr.confirmed = tr.confirmed or tr.hits >= self.confirm_hits
            seen.add(tr.id)
        for tr in self.tracks:
            if tr.id not in seen:
                tr.misses += 1
        for det in rest_high:
            if det.score >= self.new:
                tr = Track(next(self._ids), det.kind, BoxKalman(det.box), det.score, t,
                           confirmed=first_frame)    # nothing to compare with yet: trust it
                self.tracks.append(tr)
                seen.add(tr.id)
        self.tracks = [tr for tr in self.tracks if t - tr.t <= self.max_lost_s]
        current = [tr for tr in self.tracks if tr.id in seen]
        if to_ground is not None and current:
            self._ground(current, t, to_ground)
        return [tr for tr in current if tr.confirmed]

    def _match(self, tracks: list[Track], dets: list[Detection], min_iou: float):
        if not tracks or not dets:
            return [], tracks, dets
        overlap = iou(np.array([tr.box for tr in tracks]), np.array([d.box for d in dets]))
        same = np.array([[tr.kind == d.kind for d in dets] for tr in tracks])
        ok = (overlap >= min_iou) & same
        cost = np.where(ok, 1.0 - overlap, 1e6)
        rows, cols = _assign(cost)
        pairs = [(tracks[r], dets[c]) for r, c in zip(rows, cols, strict=True) if ok[r, c]]
        used_t = {id(tr) for tr, _ in pairs}
        used_d = {id(d) for _, d in pairs}
        return (pairs, [tr for tr in tracks if id(tr) not in used_t],
                [d for d in dets if id(d) not in used_d])

    @staticmethod
    def _ground(tracks: list[Track], t: float, to_ground) -> None:
        feet = np.array([((tr.box[0] + tr.box[2]) / 2, tr.box[3]) for tr in tracks])
        xy, ok, rng = to_ground(feet)
        for tr, p, good, r in zip(tracks, xy, ok, rng, strict=True):
            if not good:
                continue
            std = GroundKalman.range_std(float(r))
            if tr.ground is None:
                tr.ground = GroundKalman(p, std, t)
            else:
                tr.ground.predict_to(t)
                tr.ground.update(p, std)


def _assign(cost: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Minimum-cost assignment (Hungarian, via SciPy)."""
    from scipy.optimize import linear_sum_assignment

    return linear_sum_assignment(cost)
