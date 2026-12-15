"""From the four cameras' frames to a `Percept`: who is around, and what stands up.

Per cycle (`RigPerception.__call__`), for each camera that sent a frame:

1. **Detect.** The colour image is re-projected into the fixed view the models were trained on
   (`cameras.py`) and goes to the detector (`detect.Detector`), all the cameras due this cycle
   in one batch: the front camera every cycle, the others in turn (`side_every`), so the
   network sees two images a cycle instead of four.
2. **Track** (`track.Tracker`, one per camera). Each thing's foot is placed on the ground from
   the depth under it, or, where the depth does not reach, by casting the foot's ray onto flat
   ground through the camera's mount; then into the **odom** frame with the odometry pose, so
   a person standing still stays still while the rover drives.
3. **Depth points.** The camera's own depth image, aligned to its colour image, sampled every
   `point_step` pixels into points in the rover frame. Points inside the boxes of people,
   animals and bikes are dropped first: those move, the tracker follows them, and left in the
   grid they would block cells they have already walked out of. A camera's depth is used on
   the cycles its detector runs, so those boxes are always fresh; between them the
   autopilot's obstacle memory holds what it saw.

The four views do not overlap (64 deg each: gaps of about 26 deg at the corners), so someone
walking round the rover leaves one camera and appears in the next. A new track that appears
within `handoff_m` of where another camera last saw something of the same kind, within
`handoff_s`, keeps that one's id: the crowd count and the people memory then see one person,
not two.
"""

from __future__ import annotations

import itertools
import math
import time
from dataclasses import dataclass

import numpy as np

from .autopilot import Percept, Seen
from .localize import Pose2D
from .track import Tracker

MOVING = ("person", "animal", "wheeled")


@dataclass
class View:
    """One camera's frame: the colour image through its own lens, and its depth."""

    color: np.ndarray                    # (H, W, 3) uint8 RGB
    depth: np.ndarray | None = None      # (H, W) metres along the optical axis, aligned to
    #                                      `color` (librealsense rs.align); 0 or NaN: none


@dataclass
class RigFrame:
    t: float                             # seconds, the same clock as the drive loop
    odom: Pose2D                         # the rover in the odom frame at `t`
    views: dict[str, View]               # by camera name; a camera that sent nothing is absent


class RigPerception:
    def __init__(self, camera, detector, *, side_every: int = 3,
                 every: dict[str, int] | None = None, point_step: int = 6,
                 mask_pad: float = 0.1, foot_window_px: int = 3, handoff_m: float = 1.0,
                 handoff_s: float = 2.0, segmenter=None, seg_every: int = 2) -> None:
        """`camera` is the site's `dataset.CameraSpec` (camera.yaml); `detector` a callable
        image -> list of `detect.Detection` in that image's pixels, with an optional
        `batch(images)`. The first camera of the rig is detected every cycle, the others
        every `side_every` cycles, staggered (`every` overrides by name). `segmenter`
        (`segment.Segmenter`, optional) runs on the first camera every `seg_every` cycles
        (5 Hz in a 10 Hz loop) and gives the percept its ground labels."""
        self.camera = camera
        self.view = camera.view()
        prof = camera.camera_profile()
        self.lens = prof.lens_model() if prof is not None else self.view
        self.depth_range = (prof.depth_range_m if prof is not None and prof.depth_range_m
                            else (0.3, 6.0))
        self.rect = camera.rectifier()            # None: frames already are the view
        self.cams = camera.rig()
        self.every = {c.name: 1 if i == 0 else max(1, int(side_every))
                      for i, c in enumerate(self.cams)}
        self.every.update(every or {})
        self.phase = {c.name: i for i, c in enumerate(self.cams)}
        self.detector = detector
        self.trackers = {c.name: Tracker() for c in self.cams}
        self.mask_pad, self.foot_window_px = mask_pad, foot_window_px
        self.handoff_m, self.handoff_s = handoff_m, handoff_s
        # depth samples: every `point_step` pixels of the camera's own image, as rays with z = 1
        h, w = self.lens.height, self.lens.width
        v, u = np.mgrid[0:h:point_step, 0:w:point_step]
        u, v = u.ravel(), v.ravel()
        rays = self.lens.unproject(np.stack([u, v], 1).astype(float))
        front = rays[:, 2] > 1e-6
        self._u, self._v = u[front], v[front]
        self._rays = rays[front] / rays[front, 2:3]
        # where each sample falls in the models' view, to mask the moving things found there
        vuv, vok = self.view.project(self._rays)
        self._vin = (vok & (vuv[:, 0] >= 0) & (vuv[:, 0] < self.view.width)
                     & (vuv[:, 1] >= 0) & (vuv[:, 1] < self.view.height))
        self._vu = np.clip(vuv[:, 0], 0, self.view.width - 1).astype(int)
        self._vv = np.clip(vuv[:, 1], 0, self.view.height - 1).astype(int)
        self.frames = 0
        self.segmenter, self.seg_every, self._seg_n = segmenter, max(1, int(seg_every)), 0
        self._ids: dict[tuple[str, int], int] = {}          # (camera, track id) -> id
        self._last: dict[int, tuple] = {}                   # id -> (camera, t, xy, v, kind)
        self._next = itertools.count(1)

    # ---- pieces ----------------------------------------------------------------------------

    def due(self, names) -> list[str]:
        """The cameras whose detector runs this cycle, in rig order."""
        return [c.name for c in self.cams if c.name in names
                and (self.frames + self.phase[c.name]) % self.every[c.name] == 0]

    def to_view(self, img: np.ndarray) -> np.ndarray:
        return self.rect.apply(img) if self.rect is not None else np.asarray(img)

    def depth_at(self, feet: np.ndarray, depth: np.ndarray | None) -> np.ndarray:
        """Depth (m) just above each foot pixel of the view, NaN where there is none in range:
        the median of a small window of the camera's own depth image."""
        out = np.full(len(feet), np.nan)
        if depth is None:
            return out
        lo, hi = self.depth_range
        vh, vw = self.view.height, self.view.width
        dh, dw = depth.shape[:2]
        r = self.foot_window_px
        for i, (fu, fv) in enumerate(np.asarray(feet, float)):
            vu, vv = int(np.clip(fu, 0, vw - 1)), int(np.clip(fv, 0, vh - 1))
            if self.rect is not None:
                if not self.rect.valid[vv, vu]:
                    continue
                su, sv = float(self.rect.map_x[vv, vu]), float(self.rect.map_y[vv, vu])
            else:
                su, sv = float(vu), float(vv)
            cu, cv = int(round(su)), int(round(sv))
            win = depth[max(0, cv - 2 * r):min(dh, cv + 1), max(0, cu - r):min(dw, cu + r + 1)]
            z = win[np.isfinite(win) & (win >= lo) & (win <= hi)]
            if z.size:
                out[i] = float(np.median(z))
        return out

    def to_ground(self, cam, odom: Pose2D, depth: np.ndarray | None):
        """Foot pixels (N, 2) of the view -> (odom xy, ok, range from the camera)."""
        def f(feet: np.ndarray):
            feet = np.asarray(feet, float)
            rays = self.view.unproject(feet)
            xy, ok = cam.mount.rays_to_ground(rays)
            z = self.depth_at(feet, depth)
            good = np.isfinite(z)
            if good.any():
                pts = rays[good] / rays[good, 2:3] * z[good, None]
                xy[good] = cam.mount.to_rover(pts)[:, :2]
                ok[good] = True
            rng = np.hypot(xy[:, 0] - cam.mount.x, xy[:, 1] - cam.mount.y)
            return odom.apply(xy), ok, rng
        return f

    def mask(self, detections) -> np.ndarray:
        """True where a moving thing is in the view (its box, a little larger)."""
        m = np.zeros((self.view.height, self.view.width), bool)
        h, w = m.shape
        for d in detections:
            if d.kind not in MOVING:
                continue
            x1, y1, x2, y2 = d.box
            px, py = (x2 - x1) * self.mask_pad, (y2 - y1) * self.mask_pad
            m[max(0, int(y1 - py)):min(h, int(y2 + py) + 1),
              max(0, int(x1 - px)):min(w, int(x2 + px) + 1)] = True
        return m

    def points(self, cam, depth: np.ndarray, moving: np.ndarray | None = None) -> np.ndarray:
        """The camera's depth image -> points (N, 3) in the rover frame, moving things left
        out and only the depth worth using (`depth_range`)."""
        if depth.shape[:2] != (self.lens.height, self.lens.width):
            raise ValueError(f"{cam.name}: depth is {depth.shape[1]}x{depth.shape[0]}, the "
                             f"lens in camera.yaml is {self.lens.width}x{self.lens.height}")
        z = depth[self._v, self._u].astype(float)
        lo, hi = self.depth_range
        ok = np.isfinite(z) & (z >= lo) & (z <= hi)
        if moving is not None:
            ok &= ~(self._vin & moving[self._vv, self._vu])
        return cam.mount.to_rover(self._rays[ok] * z[ok, None])

    def _person(self, cam: str, tr, t: float) -> int:
        """One id per person across the cameras (see the module notes)."""
        xy, v = tr.ground.x[:2].copy(), tr.ground.x[2:4].copy()
        key = (cam, tr.id)
        pid = self._ids.get(key)
        if pid is None:
            best = self.handoff_m
            for other, (c, tl, pxy, pv, kind) in self._last.items():
                if c == cam or kind != tr.kind or not 0.0 < t - tl <= self.handoff_s:
                    continue
                d = math.dist(pxy + pv * (t - tl), xy)
                if d < best:
                    pid, best = other, d
            if pid is None:
                pid = next(self._next)
            self._ids[key] = pid
        if pid not in self._last or tr.ground.t >= self._last[pid][1]:
            self._last[pid] = (cam, tr.ground.t, xy, v, tr.kind)
        return pid

    def _forget(self, t: float) -> None:
        alive = {(n, tr.id) for n, trk in self.trackers.items() for tr in trk.tracks}
        self._ids = {k: v for k, v in self._ids.items() if k in alive}
        self._last = {k: v for k, v in self._last.items() if t - v[1] <= self.handoff_s}

    # ---- the cycle -------------------------------------------------------------------------

    def __call__(self, frame: RigFrame) -> Percept:
        timings: dict[str, float] = {}
        by_name = {c.name: c for c in self.cams}
        unknown = set(frame.views) - set(by_name)
        if unknown:
            raise ValueError(f"frames from cameras camera.yaml does not list: {sorted(unknown)}")
        due = self.due(frame.views)
        self.frames += 1

        t0 = time.perf_counter()
        imgs = [self.to_view(frame.views[n].color) for n in due]
        timings["rectify"] = time.perf_counter() - t0

        t0 = time.perf_counter()
        if not imgs:
            found = []
        elif hasattr(self.detector, "batch"):
            found = self.detector.batch(imgs)
        else:
            found = [self.detector(img) for img in imgs]
        dets = dict(zip(due, found, strict=True))
        timings["detect"] = time.perf_counter() - t0

        t0 = time.perf_counter()
        for n in due:
            self.trackers[n].update(dets[n], frame.t,
                                    self.to_ground(by_name[n], frame.odom, frame.views[n].depth))
        people: dict[int, Seen] = {}
        for n, trk in self.trackers.items():
            for tr in trk.tracks:
                if not (tr.confirmed and tr.ground is not None and tr.kind in MOVING):
                    continue
                pid = self._person(n, tr, tr.ground.t)
                seen = Seen(pid, tr.kind, (float(tr.ground.x[0]), float(tr.ground.x[1])),
                            (float(tr.ground.x[2]), float(tr.ground.x[3])), tr.ground.t)
                if pid not in people or seen.t > people[pid].t:
                    people[pid] = seen
        self._forget(frame.t)
        timings["track"] = time.perf_counter() - t0

        t0 = time.perf_counter()
        pts = [self.points(by_name[n], frame.views[n].depth, self.mask(dets[n]))
               for n in due if frame.views[n].depth is not None]
        timings["depth"] = time.perf_counter() - t0

        ground = None
        first = self.cams[0].name
        if self.segmenter is not None and first in due:
            self._seg_n += 1
            if (self._seg_n - 1) % self.seg_every == 0:
                from .segment import ground_points

                t0 = time.perf_counter()
                labels, conf = self.segmenter(imgs[due.index(first)])
                depth = frame.views[first].depth
                ground = ground_points(labels, conf, self.view, by_name[first].mount,
                                       None if depth is None else self.view_depth(depth))
                timings["segment"] = time.perf_counter() - t0
        return Percept(frame.t, frame.odom, np.concatenate(pts) if pts else np.zeros((0, 3)),
                       list(people.values()), ground, timings)

    def view_depth(self, depth: np.ndarray):
        """A lookup (u, v) of view pixels -> the camera's depth there (NaN where none or out
        of the depth's range), through the re-projection to the view."""
        lo, hi = self.depth_range

        def at(u, v):
            u, v = np.asarray(u, int), np.asarray(v, int)
            if self.rect is not None:
                su = np.rint(self.rect.map_x[v, u]).astype(int)
                sv = np.rint(self.rect.map_y[v, u]).astype(int)
                ok = self.rect.valid[v, u]
            else:
                su, sv, ok = u, v, np.ones(len(u), bool)
            h, w = depth.shape[:2]
            ok &= (su >= 0) & (su < w) & (sv >= 0) & (sv < h)
            z = np.full(len(u), np.nan)
            z[ok] = depth[sv[ok], su[ok]]
            return np.where((z >= lo) & (z <= hi), z, np.nan)
        return at
