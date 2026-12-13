"""A small closed-loop world to drive the autopilot in, without cameras or motors.

It stands in for three things at once:

- **the Pi**: commands go through the same `link.Watchdog` the Pi runs, the speed ramps at
  the gentle-brake rate, steering is clamped to the stops, and a status packet comes back;
- **the rover**: a kinematic bicycle (wheelbase, steering limit from `Vehicle`);
- **perception**: obstacles are boxes whose faces become stereo points (only within the
  stereo range and the view's field of view), people are walkers reported as tracked
  positions and velocities with range-dependent noise (`GroundKalman.range_std`).

Walkers walk straight at their pace and stop when the rover is just ahead of them, as people
mostly do; they do not dodge. A footprint disc touching a box or a walker counts as a
collision and presses the bumper, which ends the run. This is a test bench for the loop
and the planner's logic, not a substitute for Isaac Sim: no slopes, no walkway edges, no
lighting, perfect odometry.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from .autopilot import Percept, Seen
from .cameras import Mount
from .link import BUMPER_L, MOTORS_ON, WATCHDOG, Status, Watchdog
from .local_plan import Vehicle
from .localize import Pose2D
from .track import GroundKalman


@dataclass
class Box:
    """An obstacle, axis-aligned in the site frame."""

    x0: float
    y0: float
    x1: float
    y1: float
    h: float = 0.9

    def face_points(self, step: float = 0.05, dz: float = 0.1) -> np.ndarray:
        corners = [(self.x0, self.y0), (self.x1, self.y0), (self.x1, self.y1),
                   (self.x0, self.y1), (self.x0, self.y0)]
        zs = np.arange(0.0, self.h + 1e-9, dz)
        out = []
        for (ax, ay), (bx, by) in zip(corners, corners[1:], strict=False):
            n = max(2, int(math.hypot(bx - ax, by - ay) / step) + 1)
            t = np.linspace(0, 1, n)
            xy = np.stack([ax + t * (bx - ax), ay + t * (by - ay)], 1)
            out.append(np.concatenate([np.repeat(xy, len(zs), 0),
                                       np.tile(zs, len(xy))[:, None]], 1))
        return np.concatenate(out)

    def distance(self, xy) -> float:
        dx = max(self.x0 - xy[0], 0.0, xy[0] - self.x1)
        dy = max(self.y0 - xy[1], 0.0, xy[1] - self.y1)
        return math.hypot(dx, dy)


@dataclass
class Walker:
    id: int
    xy: np.ndarray
    v: np.ndarray
    radius: float = 0.25
    kind: str = "person"


@dataclass
class SimWorld:
    start: Pose2D
    vehicle: Vehicle = field(default_factory=Vehicle.from_spec)
    boxes: list[Box] = field(default_factory=list)
    walkers: list[Walker] = field(default_factory=list)
    mount: Mount = field(default_factory=lambda: Mount(0.5, 0.0, 0.7))
    hfov_deg: float = 100.0
    stereo_range_m: float = 4.0
    see_range_m: float = 15.0
    noise: bool = True
    seed: int = 0
    decel: float = 0.5
    accel: float = 0.5

    def __post_init__(self) -> None:
        self.pose = self.start
        self.odom_from_site = self.start.inverse()     # odom starts where the rover starts
        self.t = 0.0
        self.v = 0.0
        self.steer = 0.0
        self.watchdog = Watchdog()
        self.rng = np.random.default_rng(self.seed)
        self._faces = [b.face_points() for b in self.boxes]
        self.collided: str | None = None
        self.min_person_gap_m = math.inf
        self.distance_m = 0.0
        self.seq = 0

    # ---- the Pi's side of the link ---------------------------------------------------------

    def send(self, data: bytes) -> None:
        self.watchdog.feed(data, self.t)

    def status(self) -> Status:
        self.seq += 1
        flags = MOTORS_ON
        if self.watchdog.tripped(self.t) and self.watchdog.last is not None:
            flags |= WATCHDOG
        if self.collided:
            flags |= BUMPER_L
        yaw_rate = self.v * math.tan(self.steer) / self.vehicle.wheelbase_m
        return Status(self.seq, int(self.t * 1000), self.v, self.v, 50.0, yaw_rate, 0.0,
                      self.steer, flags)

    # ---- what the cameras would see --------------------------------------------------------

    def _cam(self) -> Pose2D:
        return self.pose.compose(Pose2D(self.mount.x, self.mount.y,
                                        math.radians(self.mount.yaw_deg)))

    def _in_view(self, xy_site: np.ndarray, max_range: float) -> np.ndarray:
        rel = self._cam().to_local(xy_site)
        ang = np.degrees(np.abs(np.arctan2(rel[:, 1], rel[:, 0])))
        return (rel[:, 0] > 0) & (ang <= self.hfov_deg / 2) & (np.hypot(*rel.T) <= max_range)

    def percept(self) -> Percept:
        odom = self.odom_from_site.compose(self.pose)
        pts = []
        for f in self._faces:
            vis = self._in_view(f[:, :2], self.stereo_range_m)
            if vis.any():
                p = f[vis].copy()
                p[:, :2] = self.pose.to_local(p[:, :2])
                if self.noise:
                    p += self.rng.normal(0, 0.01, p.shape)
                pts.append(p)
        people = []
        if self.walkers:
            xy = np.array([w.xy for w in self.walkers])
            vis = self._in_view(xy, self.see_range_m)
            for w, ok in zip(self.walkers, vis, strict=True):
                if not ok:
                    continue
                pos = w.xy.copy()
                if self.noise:
                    rng = float(np.hypot(*self._cam().to_local(pos)))
                    pos = pos + self.rng.normal(0, GroundKalman.range_std(rng) / 3, 2)
                o = self.odom_from_site.apply(pos)
                v = self.odom_from_site.rotate(w.v)
                people.append(Seen(w.id, w.kind, (float(o[0]), float(o[1])),
                                   (float(v[0]), float(v[1])), self.t))
        points = np.concatenate(pts) if pts else np.zeros((0, 3))
        return Percept(self.t, odom, points, people)

    # ---- time ------------------------------------------------------------------------------

    def advance(self, dt: float) -> None:
        speed, steer, _ = self.watchdog.command(self.t)
        lim = self.vehicle.max_steer_rad
        self.steer = float(np.clip(steer, -lim, lim))
        self.v += float(np.clip(max(speed, 0.0) - self.v, -self.decel * dt, self.accel * dt))
        k = math.tan(self.steer) / self.vehicle.wheelbase_m
        ds = self.v * dt
        if abs(k) < 1e-9:
            step = Pose2D(ds, 0.0, 0.0)
        else:
            th = ds * k
            step = Pose2D(math.sin(th) / k, (1 - math.cos(th)) / k, th)
        self.pose = self.pose.compose(step)
        self.distance_m += ds
        self._walk(dt)
        self.t += dt
        self._contacts()

    def _discs(self) -> tuple[np.ndarray, float]:
        xs, r = self.vehicle.circles()
        return self.pose.apply(np.stack([xs, np.zeros_like(xs)], 1)), r

    def _walk(self, dt: float) -> None:
        discs, r = self._discs()
        for w in self.walkers:
            ahead = discs - w.xy
            near = np.hypot(*ahead.T) - r - w.radius
            facing = ahead @ w.v > 0
            if (facing & (near < 0.8)).any():
                continue                                  # wait for the rover to pass
            nxt = w.xy + w.v * dt
            gap = float((np.hypot(*(discs - nxt).T) - r - w.radius).min())
            if gap < 0.4 and gap < near.min():
                continue                                  # do not brush past it either
            w.xy = nxt

    def _contacts(self) -> None:
        discs, r = self._discs()
        for w in self.walkers:
            gap = float((np.hypot(*(discs - w.xy).T) - r - w.radius).min())
            self.min_person_gap_m = min(self.min_person_gap_m, gap)
            if gap < 0 and self.collided is None:
                self.collided = f"walker {w.id}"
        for b in self.boxes:
            if min(b.distance(d) for d in discs) < r and self.collided is None:
                self.collided = "obstacle"


def walkers_along(graph, edges, densities, rng, offset_m: float = 1.0,
                  speed=(1.0, 1.5)) -> list[Walker]:
    """People on the route's walkways at the crowd model's density (people per 100 m), each
    walking along its walkway one way or the other, a little to one side."""
    out: list[Walker] = []
    for (u, v), dens in zip(edges, densities, strict=True):
        a, b = np.array(graph.xy(u), float), np.array(graph.xy(v), float)
        length = float(np.linalg.norm(b - a))
        if length < 1:
            continue
        d = (b - a) / length
        side = np.array([-d[1], d[0]])
        for _ in range(int(rng.poisson(max(dens, 0.0) * length / 100.0))):
            pos = a + d * rng.uniform(0, length) + side * rng.uniform(-offset_m, offset_m)
            sign = 1.0 if rng.random() < 0.5 else -1.0
            out.append(Walker(len(out) + 1, pos, d * sign * rng.uniform(*speed)))
    return out
