"""From one pair of camera images to a `Percept`: who is around, and what stands up.

Per frame (`CameraPerception.__call__`):

1. Re-project the left image into the fixed view the models were trained on (`cameras.py`).
2. Detect (`detect.Detector`) and track (`track.Tracker`). Each tracked thing's foot point is
   cast onto flat ground through the camera mount and placed in the **odom** frame with the
   T265 pose of the frame, so a person standing still stays still while the rover drives.
3. Stereo: disparity on the rectified pair, 3D points, then into the rover frame. Points
   inside the boxes of people, animals and bikes are dropped first: those move, the tracker
   follows them, and left in the grid they would block cells they have already walked out of.

The detector and the stereo matcher are the two costly parts (`docs/AUTONOMY.md` has the
budget); `detect_every` runs the detector on every n-th frame, the tracker coasting between.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

import numpy as np

from .autopilot import Percept, Seen
from .localize import Pose2D
from .track import Tracker

MOVING = ("person", "animal", "wheeled")


@dataclass
class Frame:
    t: float                         # seconds, the same clock as the drive loop
    left: np.ndarray                 # raw image from the left (or only) camera
    right: np.ndarray | None         # raw image from the right camera of a stereo pair
    odom: Pose2D                     # the rover in the odom frame at `t`


class CameraPerception:
    def __init__(self, camera, detector, tracker: Tracker | None = None,
                 detect_every: int = 1, point_step: int = 4, max_disp: int = 64,
                 mask_pad: float = 0.1) -> None:
        """`camera` is the site's `dataset.CameraSpec` (camera.yaml); `detector` any callable
        image -> list of `detect.Detection` in that image's pixels."""
        from .cameras import stereo_from_profile

        self.camera = camera
        self.view = camera.view()
        self.mount = camera.mount()
        self.detector = detector
        self.tracker = tracker or Tracker()
        self.detect_every = max(1, int(detect_every))
        self.point_step, self.max_disp, self.mask_pad = point_step, max_disp, mask_pad
        prof = camera.camera_profile()
        self.pair = (stereo_from_profile(prof, self.view)
                     if prof is not None and prof.stereo_baseline_m else None)
        if self.pair is not None:
            self.rect = self.pair.left_map
            self.r_rect = self.pair.r_rect                      # left camera -> rectified
            self.offset = np.array([-self.pair.baseline_m / 2, 0.0, 0.0])
        else:
            self.rect = camera.rectifier()                      # None: frames are the view
            self.r_rect = np.eye(3)
            self.offset = np.zeros(3)
        self.frames = 0
        self.last = []

    # ---- pieces ----------------------------------------------------------------------------

    def to_ground(self, odom: Pose2D):
        """Foot pixels (N, 2) of the rectified view -> (odom xy, ok, range from the camera)."""
        def f(feet: np.ndarray):
            rays = self.view.unproject(np.asarray(feet, float)) @ self.r_rect
            xy, ok = self.mount.rays_to_ground(rays)
            rng = np.hypot(xy[:, 0] - self.mount.x, xy[:, 1] - self.mount.y)
            return odom.apply(xy), ok, rng
        return f

    def mask(self, shape, detections) -> np.ndarray:
        """True where a moving thing is (its box, a little larger)."""
        m = np.zeros(shape[:2], bool)
        h, w = m.shape
        for d in detections:
            if d.kind not in MOVING:
                continue
            x1, y1, x2, y2 = d.box
            px, py = (x2 - x1) * self.mask_pad, (y2 - y1) * self.mask_pad
            m[max(0, int(y1 - py)):min(h, int(y2 + py) + 1),
              max(0, int(x1 - px)):min(w, int(x2 + px) + 1)] = True
        return m

    def points(self, disparity: np.ndarray, moving: np.ndarray) -> np.ndarray:
        """Disparity (rectified view) -> points in the rover frame, moving things left out."""
        d = np.where(moving, -1.0, disparity)
        pts = self.pair.points(d, self.point_step) + self.offset    # camera body centre
        return self.mount.to_rover(pts)

    # ---- the frame -------------------------------------------------------------------------

    def __call__(self, frame: Frame) -> Percept:
        timings: dict[str, float] = {}
        t0 = time.perf_counter()
        img = self.rect.apply(frame.left) if self.rect is not None else np.asarray(frame.left)
        timings["rectify"] = time.perf_counter() - t0

        t0 = time.perf_counter()
        if self.frames % self.detect_every == 0:
            self.last = self.detector(img)
        self.frames += 1
        dets = self.last
        timings["detect"] = time.perf_counter() - t0

        t0 = time.perf_counter()
        self.tracker.update(dets, frame.t, self.to_ground(frame.odom))
        people = [Seen(tr.id, tr.kind, (float(tr.ground.x[0]), float(tr.ground.x[1])),
                       (float(tr.ground.x[2]), float(tr.ground.x[3])), tr.ground.t)
                  for tr in self.tracker.tracks
                  if tr.confirmed and tr.ground is not None and tr.kind in MOVING]
        timings["track"] = time.perf_counter() - t0

        pts = np.zeros((0, 3))
        if self.pair is not None and frame.right is not None:
            t0 = time.perf_counter()
            disp = self.pair.disparity(frame.left, frame.right, self.max_disp)
            pts = self.points(disp, self.mask(disp.shape, dets))
            timings["stereo"] = time.perf_counter() - t0
        return Percept(frame.t, frame.odom, pts, people, None, timings)
