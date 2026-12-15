"""Pick a steering arc and a speed for the next fraction of a second.

The rover steers like a car: servos turn the front wheels, the RobStrides drive the rear
(wheelbase 0.44 m, kingpins 0.532 m apart, steering stops 43 deg inside / 26.5 deg outside:
the inner stop binds, so the tightest turn is about 0.74 m at the rear axle; `Vehicle.from_spec`
works it out from `rover_usd.RoverSpec`). It
cannot turn on the spot, so the planner samples arcs of constant curvature at a few speeds, as a
car-like dynamic window does, drives each forward a few seconds, and scores it against:

- the local grid of what the cameras see (`LocalGrid`): depth points that stand above the
  ground around them (a curb, a wall, a bench), and the traversability of what segmentation
  calls the ground. Any blocked cell under the rover's footprint discards the arc.
- people, predicted forward at their tracked velocity (`track.GroundKalman`). An arc that
  comes within `personal_m` of someone in the next `hard_s` seconds is discarded; nearer than
  `comfort_m` it costs.
- progress towards a lookahead point on the route, the heading there, smoothness (change of
  curvature) and speed. Progress is measured on a cost-to-go field (`LocalGrid.cost_to_go`: a
  shortest-path search over the grid, around blocked cells and the space people stand in),
  not as a straight line: three seconds of arcs cannot see round a wall or a person, and
  straight-line progress would drive up to the wall and stall there. The grid outside its
  edge is treated as open.

If no moving arc fits, the rover stops and waits (`Decision.blocked`); after `give_up_s` the
route planner should treat the walkway as blocked and re-plan. Reversing and three-point turns
are not in this first version.

Rover frame: x forward, y left, origin on the ground under the middle of the rear axle.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np


@dataclass(frozen=True)
class Vehicle:
    wheelbase_m: float = 0.44
    max_steer_rad: float = math.atan(0.44 / (0.44 / math.tan(math.radians(43.0)) + 0.266))
    rear_overhang_m: float = 0.125              # body behind the rear axle
    front_reach_m: float = 0.565                # body ahead of the rear axle
    half_width_m: float = 0.341                 # outside of the front tyres
    v_max: float = 1.2                          # cruise (BUILD_GUIDE)
    accel: float = 0.5
    decel: float = 0.5                          # "brake gently" (BUILD_GUIDE)

    @classmethod
    def from_spec(cls, spec=None) -> Vehicle:
        """From the v5 measurements. The tightest turn is where the first steering stop is
        reached: the inner wheel turns about a circle half the kingpin track inside the rear
        axle's, the outer one half outside (Ackermann)."""
        from ..rover_usd import RoverSpec

        s = spec or RoverSpec()
        half_kp = s.kingpin_track_m / 2
        r_min = max(s.wheelbase_m / math.tan(math.radians(s.steer_inner_max_deg)) + half_kp,
                    s.wheelbase_m / math.tan(math.radians(s.steer_outer_max_deg)) - half_kp)
        half_len = s.body_length_m / 2
        return cls(wheelbase_m=s.wheelbase_m, max_steer_rad=math.atan(s.wheelbase_m / r_min),
                   rear_overhang_m=half_len + s.rear_axle_x_m,
                   front_reach_m=half_len - s.rear_axle_x_m,
                   half_width_m=max(s.front_track_m + s.front_wheel_width_m,
                                    s.rear_track_m + s.rear_wheel_width_m,
                                    s.body_width_m) / 2)

    @property
    def max_curvature(self) -> float:
        return math.tan(self.max_steer_rad) / self.wheelbase_m

    @property
    def min_radius_m(self) -> float:
        return 1 / self.max_curvature

    def steer_for(self, curvature: float) -> float:
        return math.atan(self.wheelbase_m * curvature)

    def circles(self) -> tuple[np.ndarray, float]:
        """Three discs that cover the footprint: centres along x, and their radius."""
        length = self.front_reach_m + self.rear_overhang_m
        step = length / 3
        xs = -self.rear_overhang_m + step * (np.arange(3) + 0.5)
        return xs, math.hypot(step / 2, self.half_width_m)


# ---- what the cameras see, on a grid around the rover ------------------------------------------


@dataclass
class LocalGrid:
    """A square of cells around the rover. `blocked` cells may not be under the rover; `cost`
    (0..1) is how much a cell is avoided (lawn, unknown ground)."""

    res: float = 0.1
    x0: float = -2.0
    y0: float = -6.0
    nx: int = 120
    ny: int = 120
    blocked: np.ndarray = field(default=None)
    cost: np.ndarray = field(default=None)

    def __post_init__(self) -> None:
        if self.blocked is None:
            self.blocked = np.zeros((self.nx, self.ny), bool)
        if self.cost is None:
            self.cost = np.zeros((self.nx, self.ny))
        self._clearance = None

    def index(self, xy: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        xy = np.asarray(xy, float)
        i = np.floor((xy[..., 0] - self.x0) / self.res).astype(int)
        j = np.floor((xy[..., 1] - self.y0) / self.res).astype(int)
        ok = (i >= 0) & (i < self.nx) & (j >= 0) & (j < self.ny)
        return np.clip(i, 0, self.nx - 1), np.clip(j, 0, self.ny - 1), ok

    def mark_points(self, pts: np.ndarray, step_m: float = 0.10, max_h_m: float = 1.8,
                    max_range_m: float = 4.0) -> None:
        """Depth points (N, 3) in the rover frame. A cell is blocked where its highest point
        stands more than `step_m` above the lowest ground in the 5x5 cells around it: a curb
        or a wall. A smooth ramp rises far less than that per cell and stays open. Points
        beyond `max_range_m` (where the depth error passes about 5 cm) and overhangs higher than
        `max_h_m` above that ground are ignored."""
        pts = np.asarray(pts, float)
        if len(pts) == 0:
            return
        pts = pts[np.hypot(pts[:, 0], pts[:, 1]) <= max_range_m]
        i, j, ok = self.index(pts[:, :2])
        i, j, z = i[ok], j[ok], pts[ok, 2]
        low = np.full((self.nx, self.ny), np.inf)
        np.minimum.at(low, (i, j), z)
        ground = low.copy()
        pad = np.pad(low, 2, constant_values=np.inf)
        for di in range(5):
            for dj in range(5):
                ground = np.minimum(ground, pad[di:di + self.nx, dj:dj + self.ny])
        ref = ground[i, j]
        rise = z - ref
        hit = (rise > step_m) & (rise < max_h_m)
        self.blocked[i[hit], j[hit]] = True
        self._clearance = None

    def mark_ground(self, xy: np.ndarray, level: np.ndarray,
                    conditional_cost: float = 0.6) -> None:
        """Ground points (N, 2) with traversability levels (traversal.py: 0 blocked,
        1 conditional, 2 traversable), e.g. segmentation projected through the camera mount."""
        i, j, ok = self.index(xy)
        level = np.asarray(level)
        self.blocked[i[ok & (level == 0)], j[ok & (level == 0)]] = True
        sel = ok & (level == 1)
        self.cost[i[sel], j[sel]] = np.maximum(self.cost[i[sel], j[sel]], conditional_cost)
        self._clearance = None

    def clearance(self) -> np.ndarray:
        """Distance from each cell to the nearest blocked one, in metres."""
        if self._clearance is None:
            if not self.blocked.any():
                self._clearance = np.full(self.blocked.shape, np.inf)
            else:
                from scipy.ndimage import distance_transform_edt

                self._clearance = distance_transform_edt(~self.blocked) * self.res
        return self._clearance

    def centres(self) -> np.ndarray:
        i, j = np.meshgrid(np.arange(self.nx), np.arange(self.ny), indexing="ij")
        return np.stack([self.x0 + (i + 0.5) * self.res, self.y0 + (j + 0.5) * self.res], -1)

    def cost_to_go(self, goal_xy, inflate_m: float, extra: np.ndarray | None = None,
                   closed: np.ndarray | None = None, w_cost: float = 1.0) -> np.ndarray:
        """Metres of travel from each cell to the goal for a point of the rover's half
        width: around blocked cells (inflated by `inflate_m`) and `closed` cells, each metre
        weighted by 1 + w_cost * cost + extra. Inf where the goal cannot be reached. A goal
        off the grid (or in a blocked cell) is reached through the grid's edge (or the open
        cells near it), the rest of the way counted as a straight line."""
        from scipy.sparse import coo_matrix
        from scipy.sparse.csgraph import dijkstra

        nx_, ny_ = self.nx, self.ny
        free = self.clearance() >= inflate_m
        if closed is not None:
            free &= ~closed
        weight = 1.0 + w_cost * self.cost + (0.0 if extra is None else extra)
        idx = np.arange(nx_ * ny_).reshape(nx_, ny_)
        rows, cols, vals = [], [], []
        for di, dj in ((1, 0), (0, 1), (1, 1), (1, -1)):
            j0, j1 = max(0, -dj), ny_ - max(0, dj)
            a = (slice(0, nx_ - di), slice(j0, j1))
            b = (slice(di, nx_), slice(j0 + dj, j1 + dj))
            ok = free[a] & free[b]
            step = self.res * math.hypot(di, dj)
            rows.append(idx[a][ok])
            cols.append(idx[b][ok])
            vals.append(step * (weight[a][ok] + weight[b][ok]) / 2)
        # a virtual source joined to the cells the goal is reached from
        goal = np.asarray(goal_xy, float)
        cen = self.centres()
        dist = np.hypot(cen[..., 0] - goal[0], cen[..., 1] - goal[1])
        edge = np.zeros_like(free)
        edge[0, :] = edge[-1, :] = edge[:, 0] = edge[:, -1] = True
        seeds = free & (edge | (dist <= 1.0))
        gi, gj, inside = self.index(goal)
        if inside and free[gi, gj]:
            seeds[gi, gj] = True
        src = nx_ * ny_
        rows.append(np.full(int(seeds.sum()), src))
        cols.append(idx[seeds])
        vals.append(np.maximum(dist[seeds], 1e-6))
        n = src + 1
        g = coo_matrix((np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))),
                       shape=(n, n)).tocsr()
        out = dijkstra(g, directed=False, indices=src)[:src]
        return out.reshape(nx_, ny_)


# ---- the planner ------------------------------------------------------------------------------


@dataclass(frozen=True)
class Person:
    xy: tuple[float, float]          # rover frame, now
    v: tuple[float, float] = (0.0, 0.0)


@dataclass
class LocalParams:
    horizon_s: float = 3.0
    dt: float = 0.1
    n_curvatures: int = 21
    speeds: tuple[float, ...] = (0.3, 0.6, 0.9, 1.2)
    personal_m: float = 0.4          # never closer than this to a person (beyond the footprint)
    comfort_m: float = 1.2           # closer than this costs
    hard_s: float = 1.5              # predictions trusted this far ahead for the hard limit
    w_people_field: float = 2.0      # how much longer a metre next to a person counts
    w_progress: float = 1.0
    w_heading: float = 0.3
    w_cost: float = 0.8
    w_people: float = 1.5
    w_smooth: float = 0.15
    w_speed: float = 0.1
    give_up_s: float = 8.0


@dataclass
class Decision:
    speed: float
    curvature: float
    steer_rad: float
    path: np.ndarray                 # (T, 3): x, y, heading
    score: float
    blocked: bool = False
    reason: str = ""
    free_m: float = math.inf         # how far the chosen arc is clear


def rollout(vehicle: Vehicle, v0: float, v_target: float, curvature: float,
            params: LocalParams) -> tuple[np.ndarray, np.ndarray]:
    """Poses (T, 3) and speeds (T,) along an arc, speed ramped at the vehicle's limits."""
    n = int(round(params.horizon_s / params.dt))
    v = np.empty(n)
    cur = v0
    for k in range(n):
        rate = vehicle.accel if v_target > cur else vehicle.decel
        cur = cur + float(np.clip(v_target - cur, -rate * params.dt, rate * params.dt))
        v[k] = cur
    s = np.cumsum(v * params.dt)
    if abs(curvature) < 1e-6:
        return np.stack([s, np.zeros(n), np.zeros(n)], 1), v
    th = s * curvature
    return np.stack([np.sin(th) / curvature, (1 - np.cos(th)) / curvature, th], 1), v


def _footprint_xy(path: np.ndarray, vehicle: Vehicle) -> tuple[np.ndarray, float]:
    xs, radius = vehicle.circles()
    c, s = np.cos(path[:, 2]), np.sin(path[:, 2])
    px = path[:, 0:1] + c[:, None] * xs[None, :]
    py = path[:, 1:2] + s[:, None] * xs[None, :]
    return np.stack([px, py], -1), radius            # (T, 3, 2)


def people_field(grid: LocalGrid, people, vehicle: Vehicle, params: LocalParams
                 ) -> tuple[np.ndarray, np.ndarray]:
    """(extra cost per metre, closed cells) for the cost-to-go: a soft ring of `comfort_m`
    around where each person is and will be in a second, and the space within `personal_m`
    (plus the rover's half width) of where they stand now closed."""
    extra = np.zeros((grid.nx, grid.ny))
    closed = np.zeros((grid.nx, grid.ny), bool)
    if not people:
        return extra, closed
    cen = grid.centres()
    sigma = params.comfort_m / 2
    for p in people:
        now = np.asarray(p.xy, float)
        for t in (0.0, 1.0):
            at = now + t * np.asarray(p.v, float)
            d2 = (cen[..., 0] - at[0]) ** 2 + (cen[..., 1] - at[1]) ** 2
            extra = np.maximum(extra, params.w_people_field * np.exp(-d2 / (2 * sigma ** 2)))
        d = np.hypot(cen[..., 0] - now[0], cen[..., 1] - now[1])
        closed |= d < params.personal_m + vehicle.half_width_m
    return extra, closed


def choose(grid: LocalGrid, goal_xy: tuple[float, float], people: list[Person] = (),
           v_now: float = 0.0, curvature_now: float = 0.0, vehicle: Vehicle | None = None,
           params: LocalParams | None = None) -> Decision:
    vehicle = vehicle or Vehicle()
    params = params or LocalParams()
    clear = grid.clearance()
    goal = np.asarray(goal_xy, float)
    xs, _ = vehicle.circles()
    ref = float(xs[1])                                # progress is measured at the middle disc
    extra, closed = people_field(grid, people, vehicle, params)
    ctg = grid.cost_to_go(goal, vehicle.half_width_m, extra, closed, params.w_cost)
    i0, j0, in0 = grid.index(np.array([ref, 0.0]))
    c0 = float(ctg[i0, j0]) if in0 else math.inf
    use_ctg = math.isfinite(c0)                       # else: wedged in; straight-line progress
    d0 = c0 if use_ctg else float(np.hypot(goal[0] - ref, goal[1]))
    reach = max(vehicle.v_max * params.horizon_s, 1e-6)
    sigma = params.comfort_m / 2
    kmax = vehicle.max_curvature
    best: Decision | None = None
    worst_reason = "every arc runs into something"
    t = (np.arange(int(round(params.horizon_s / params.dt))) + 1) * params.dt
    for kappa in np.linspace(-kmax, kmax, params.n_curvatures):
        for v_t in params.speeds:
            if v_t > vehicle.v_max + 1e-9:
                continue
            path, v = rollout(vehicle, v_now, v_t, float(kappa), params)
            fp, radius = _footprint_xy(path, vehicle)
            i, j, inside = grid.index(fp)
            room = np.where(inside, clear[i, j], np.inf) - radius
            if (room < 0).any():
                continue
            cell_cost = float(np.where(inside, grid.cost[i, j], 0.3).mean())
            people_cost = 0.0
            hard_hit = False
            for p in people:
                pos = np.asarray(p.xy) + t[:, None] * np.asarray(p.v)
                gap = np.linalg.norm(fp - pos[:, None, :], axis=-1).min(1) - radius
                if (gap[t <= params.hard_s] < params.personal_m).any():
                    hard_hit = True
                    break
                people_cost += float(np.exp(-np.clip(gap, 0, None) ** 2
                                            / (2 * sigma ** 2)).max())
            if hard_hit:
                worst_reason = "a person is in the way"
                continue
            end = path[-1]
            # progress: the closest the arc gets to the goal (so a fast arc that would carry
            # past the lookahead point is not marked down for it; the point moves on anyway)
            mids = path[:, :2] + ref * np.stack([np.cos(path[:, 2]), np.sin(path[:, 2])], 1)
            if use_ctg:
                ie, je, ine = grid.index(mids)
                d_on = np.where(ine, ctg[ie, je], np.hypot(*(goal - mids).T) + c0)
                d1 = float(d_on.min())
                progress = (d0 - d1) / reach if math.isfinite(d1) else -1.0
            else:
                progress = (d0 - float(np.hypot(*(goal - mids).T).min())) / reach
            reached = float(np.hypot(*(goal - mids).T).min()) < 0.5
            # facing the goal at the end; an arc that reaches it should face on the way it came
            bearing = (math.atan2(goal[1], goal[0]) if reached
                       else math.atan2(goal[1] - end[1], goal[0] - end[0]))
            heading_err = abs(math.atan2(math.sin(bearing - end[2]), math.cos(bearing - end[2])))
            score = (params.w_progress * progress - params.w_heading * heading_err / math.pi
                     - params.w_cost * cell_cost - params.w_people * people_cost
                     - params.w_smooth * abs(kappa - curvature_now) / (2 * kmax)
                     + params.w_speed * v_t / vehicle.v_max)
            if best is None or score > best.score:
                best = Decision(v_t, float(kappa), vehicle.steer_for(float(kappa)), path, score,
                                free_m=_free_along(grid, vehicle, float(kappa)))
    if best is None:
        return Decision(0.0, curvature_now, vehicle.steer_for(curvature_now),
                        np.zeros((0, 3)), -math.inf, blocked=True, reason=worst_reason)
    return best


def _free_along(grid: LocalGrid, vehicle: Vehicle, curvature: float, max_m: float = 6.0,
                step_m: float = 0.05) -> float:
    """How far the rover could drive along this arc before its footprint touches a blocked
    cell: what the safety supervisor checks the stopping distance against."""
    clear = grid.clearance()
    s = np.arange(step_m, max_m + step_m, step_m)
    if abs(curvature) < 1e-6:
        path = np.stack([s, np.zeros_like(s), np.zeros_like(s)], 1)
    else:
        th = s * curvature
        path = np.stack([np.sin(th) / curvature, (1 - np.cos(th)) / curvature, th], 1)
    fp, radius = _footprint_xy(path, vehicle)
    i, j, inside = grid.index(fp)
    room = np.where(inside, clear[i, j], np.inf) - radius
    hit = np.nonzero((room < 0).any(1))[0]
    return float(s[hit[0]] - step_m) if len(hit) else math.inf
