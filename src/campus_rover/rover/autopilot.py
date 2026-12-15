"""One decision per cycle: from what the cameras saw to the command for the Pi.

`Autopilot.step(percept, now, status, fix)` is the whole rover brain for one cycle (about
10 Hz), in this order:

1. **Stop conditions from the Pi.** A bumper ends the run (the rover touched something it did
   not see: a person checks it before it drives again). The e-stop halts it; once released
   for `resume_after_s` it drives on.
2. **Where am I.** The odometry pose of the percept, through `Localizer` (GNSS fixes correct
   it), gives the site pose; the route says how far along it the rover is. Too far off the route
   (`off_route_m`) means the position is wrong, not the route: stop and say so.
3. **What is around.** A fresh local grid from this frame's depth points (people already
   masked out, they are tracked instead), plus obstacles seen in the last `memory_s` that
   have left the cameras' view (kept in the odom frame, so they stay put as the rover
   turns). People come from the tracker, in the odom frame, and are moved into the rover
   frame with their velocities.
4. **Arc and speed** (`local_plan.choose`) towards the lookahead point on the route.
5. **Limits** (`safety.supervise`): stale perception, people, stopping distance, steering.
6. **Blocked.** No arc fits: wait. Still blocked after `give_up_s`: close the walkway for
   this run and ask for a new route from the node behind (`replan`); no route left: stop and
   say why.
7. **Counting.** Distinct confirmed people standing on the walkway the rover is driving
   (between its ends, `count_lateral_m` to the side) become a `reliability.Count` when the
   rover leaves it; the reliable planner learns from them. Someone seen ahead on the next
   walkway counts there, not here: the planner compares counts with the people expected on
   each walkway.

Every cycle returns a `Tick` (what was decided and why) and a command packet; a cycle that
returns nothing would let the Pi's watchdog stop the rover, which is the intended failure.
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np

from .link import BUMPER_L, BUMPER_R, ENABLE, ESTOP, STOP, Command, Status
from .local_plan import Decision, LocalGrid, LocalParams, Person, Vehicle, choose
from .localize import Localizer, Pose2D
from .route import RouteFollower
from .safety import SafetyLimits, Verdict, supervise

DRIVING, WAITING, ARRIVED, HALTED, LOST, STUCK, STARTING = (
    "driving", "waiting", "arrived", "halted", "lost", "stuck", "starting")


@dataclass(frozen=True)
class Seen:
    """A tracked person (or animal, or bike) on the ground, in the odom frame."""

    id: int
    kind: str
    xy: tuple[float, float]
    v: tuple[float, float]
    t: float


@dataclass
class Percept:
    """What one cycle's camera frames gave: when, where the odometry put the rover, depth
    points (rover frame at `t`, moving things masked out), tracked people, and optional
    ground labels."""

    t: float
    odom: Pose2D
    points: np.ndarray = field(default_factory=lambda: np.zeros((0, 3)))
    people: list[Seen] = field(default_factory=list)
    ground: tuple[np.ndarray, np.ndarray] | None = None     # (xy rover frame, level)
    timings: dict = field(default_factory=dict)


@dataclass
class AutopilotParams:
    lookahead_m: float = 3.0
    arrive_m: float = 1.5
    off_route_m: float = 8.0       # further than this from the route: the position is wrong
    memory_s: float = 4.0          # how long an obstacle out of view is remembered
    people_memory_s: float = 2.5   # ... and a person (moved on at their last velocity): the
    #                                camera sees 100 deg ahead, so someone passing alongside
    #                                is out of view while closest
    memory_range_m: float = 6.0
    count_lateral_m: float = 3.0   # a person counts for the walkway they stand on: between
    #                                its ends, at most this far to the side (PassCounter)
    resume_after_s: float = 3.0    # e-stop released this long: drive on
    stall_s: float = 30.0          # driving but no metre of progress along the route this
    #                                long (circling, following a wall): give up as if blocked
    max_replans: int = 5           # then stop and ask for a person
    status_stale_s: float = 1.0    # Pi status older than this: speed and e-stop unknown
    require_status: bool = True    # no fresh status from the Pi: do not drive (off for a
    #                                bench run with no Pi)


@dataclass
class Tick:
    t: float
    state: str
    reason: str
    command: Command
    pose: Pose2D | None = None
    s_m: float = 0.0
    remaining_m: float = 0.0
    goal_rover: tuple[float, float] | None = None
    decision: Decision | None = None
    verdict: Verdict | None = None
    people: int = 0
    nearest_person_m: float = math.inf
    edge: tuple[str, str] | None = None
    timings: dict = field(default_factory=dict)

    def summary(self) -> dict:
        """One line of the run log: numbers only, no images."""
        out = {"t": round(self.t, 3), "state": self.state, "reason": self.reason,
               "speed": round(self.command.speed, 3), "steer": round(self.command.steer_rad, 4),
               "s_m": round(self.s_m, 2), "remaining_m": round(self.remaining_m, 1),
               "people": self.people, "edge": list(self.edge) if self.edge else None}
        if self.pose is not None:
            out["pose"] = [round(self.pose.x, 2), round(self.pose.y, 2), round(self.pose.yaw, 3)]
        if math.isfinite(self.nearest_person_m):
            out["nearest_person_m"] = round(self.nearest_person_m, 2)
        if self.decision is not None and math.isfinite(self.decision.free_m):
            out["free_m"] = round(self.decision.free_m, 2)
        if self.verdict is not None and self.verdict.reasons:
            out["limits"] = self.verdict.reasons
        if self.timings:
            out["ms"] = {k: round(v * 1000, 1) for k, v in self.timings.items()}
        return out


class ObstacleMemory:
    """Blocked cells seen recently, kept in the odom frame."""

    def __init__(self, res: float = 0.1) -> None:
        self.res = res
        self.cells: dict[tuple[int, int], float] = {}

    def add(self, xy_odom: np.ndarray, t: float) -> None:
        for key in map(tuple, np.floor(np.asarray(xy_odom) / self.res).astype(int).tolist()):
            self.cells[key] = t

    def recall(self, t: float, near_xy, keep_s: float, range_m: float) -> np.ndarray:
        """Cell centres (odom) seen within `keep_s` and `range_m`; forgets the rest."""
        if not self.cells:
            return np.zeros((0, 2))
        keys = np.array(list(self.cells), float)
        times = np.array(list(self.cells.values()))
        xy = (keys + 0.5) * self.res
        keep = (t - times <= keep_s) & (np.hypot(*(xy - np.asarray(near_xy)).T) <= range_m)
        self.cells = {k: v for k, v, ok in zip(self.cells, times, keep, strict=True) if ok}
        return xy[keep]


Replan = Callable[[np.ndarray, tuple[str, str] | None], RouteFollower]


class Autopilot:
    def __init__(self, route: RouteFollower, localizer: Localizer, *,
                 vehicle: Vehicle | None = None, local: LocalParams | None = None,
                 limits: SafetyLimits | None = None, params: AutopilotParams | None = None,
                 replan: Replan | None = None, counter=None, on_count=None,
                 week_time: Callable[[], object] | None = None, session: int | None = None,
                 start_pose: Pose2D | None = None):
        self.route = route
        self.localizer = localizer
        self.vehicle = vehicle or Vehicle.from_spec()
        self.local = local or LocalParams()
        self.limits = limits or SafetyLimits(max_steer_rad=self.vehicle.max_steer_rad)
        self.params = params or AutopilotParams()
        self.route.lookahead_m, self.route.arrive_m = self.params.lookahead_m, self.params.arrive_m
        self.replan = replan
        self.counter = counter                 # reliability.PassCounter, or None: no counting
        self.on_count = on_count               # called with each finished Count
        self.week_time = week_time
        self.start_pose = start_pose           # site pose at the start; default: the route's
        self.memory = ObstacleMemory()
        self.people_memory: dict[int, Seen] = {}
        self.session = session if session is not None else int(time.time() * 1000) & 0xFFFFFFFF
        self.seq = 0
        self.state, self.reason = STARTING, "waiting for the first camera frame"
        self.done = False
        self.last_percept: Percept | None = None
        self.last_status: Status | None = None
        self.status_t = -math.inf
        self.curvature = 0.0
        self.speed_cmd = 0.0
        self.blocked_since: float | None = None
        self.estop_clear_since: float | None = None
        self.closed: list[tuple[str, str]] = []
        self.replans = 0
        self.best_s, self.best_t = 0.0, None

    # ---- the cycle -------------------------------------------------------------------------

    def step(self, percept: Percept | None, now: float, status: Status | None = None,
             fix: tuple[float, float, float] | None = None) -> Tick:
        """`fix` is a GNSS position already in site coordinates: (x, y, std_m)."""
        if status is not None:
            self.last_status, self.status_t = status, now
        if percept is not None:
            self.last_percept = percept
        if self.done:
            return self._stop(now, self.state, self.reason)

        halt = self._pi_says_stop(now)
        if halt is not None:
            return halt
        p = self.last_percept
        if p is None:
            return self._stop(now, STARTING, "waiting for the first camera frame")
        if not self.localizer.started:
            start = self.start_pose or Pose2D(*self.route.xy[0], self.route.heading(0))
            self.localizer.start(start, p.odom, p.t)
        if fix is not None:
            self.localizer.update_gnss(fix[:2], fix[2], p.odom)
        pose = self.localizer.site_pose(p.odom, p.t)
        off = self.route.update(pose.xy)
        tick_base = dict(pose=pose, s_m=self.route.s, remaining_m=self.route.remaining_m,
                         edge=self.route.edge, timings=dict(p.timings))
        if off > self.params.off_route_m:
            return self._stop(now, LOST, f"{off:.1f} m off the route: the position is wrong "
                              f"(GNSS fixes used {self.localizer.fixes})", **tick_base)
        if self.route.arrived(pose.xy):
            self._finish_count()
            self.done = True
            return self._stop(now, ARRIVED, "at the goal", **tick_base)

        t0 = time.perf_counter()
        grid = self._grid(p)
        people, nearest = self._people(p, now)
        goal = pose.to_local(self.route.goal())
        v_now = self._speed_now(now)
        decision = choose(grid, tuple(goal), people, v_now, self.curvature, self.vehicle,
                          self.local)
        tick_base["timings"]["plan"] = time.perf_counter() - t0
        self._count(p, now)

        if self.best_t is None or self.route.s > self.best_s + 1.0:
            self.best_s, self.best_t = self.route.s, now
        elif now - self.best_t >= self.params.stall_s and not decision.blocked:
            return self._give_up(now, pose, f"no progress along the route for "
                                 f"{now - self.best_t:.0f} s", tick_base)

        if decision.blocked:
            if self.blocked_since is None:
                self.blocked_since = now
            waited = now - self.blocked_since
            if waited >= self.local.give_up_s:
                return self._give_up(now, pose, decision.reason, tick_base)
            return self._stop(now, WAITING, f"{decision.reason} (waiting {waited:.0f} s)",
                              decision=decision, people=len(people), nearest_person_m=nearest,
                              goal_rover=tuple(goal), **tick_base)
        self.blocked_since = None

        verdict = supervise(decision.speed, decision.steer_rad, decision.free_m, nearest,
                            now - p.t, self.limits)
        # slow down so as to stop at the end of the route, not coast past it
        to_stop = max(self.route.remaining_m - self.params.arrive_m / 2, 0.0)
        v_goal = math.sqrt(2 * self.limits.brake_mps2 * to_stop)
        if verdict.speed > v_goal:
            verdict.speed = max(v_goal, min(0.2, verdict.speed))
            verdict.reasons.append("slowing for the goal")
        self.curvature = decision.curvature if verdict.speed > 0 else self.curvature
        self.speed_cmd = verdict.speed
        self.state, self.reason = DRIVING, "; ".join(verdict.reasons)
        return Tick(now, DRIVING, self.reason, self._command(now, verdict.speed,
                                                             verdict.steer_rad, ENABLE),
                    decision=decision, verdict=verdict, people=len(people),
                    nearest_person_m=nearest, goal_rover=tuple(goal), **tick_base)

    # ---- parts -----------------------------------------------------------------------------

    def _pi_says_stop(self, now: float) -> Tick | None:
        """A halt from the Pi's side, or None. Every halt restarts the wait before driving on
        (`resume_after_s` once the e-stop is released or the Pi is heard again)."""
        st = self.last_status
        why = None
        if st is None or now - self.status_t > self.params.status_stale_s:
            if self.params.require_status:
                if st is None:
                    return self._stop(now, STARTING, "no status from the Pi")
                why = f"no status from the Pi for {now - self.status_t:.1f} s"
        elif st.flags & (BUMPER_L | BUMPER_R):
            self.done = True
            side = "left" if st.flags & BUMPER_L else "right"
            return self._stop(now, HALTED, f"{side} bumper pressed: the run ends; check the "
                              f"rover and what it touched before driving again")
        elif st.flags & ESTOP:
            why = "e-stop pressed"
        if why is not None:
            self.estop_clear_since = None
            return self._stop(now, HALTED, why)
        if self.state == HALTED:
            if self.estop_clear_since is None:
                self.estop_clear_since = now
            left = self.params.resume_after_s - (now - self.estop_clear_since)
            if left > 0:
                return self._stop(now, HALTED, f"clear again: resuming in {left:.0f} s")
        self.estop_clear_since = None
        return None

    def _grid(self, p: Percept) -> LocalGrid:
        grid = LocalGrid()
        if len(p.points):
            grid.mark_points(p.points)
        if p.ground is not None:
            grid.mark_ground(*p.ground)
        # remember what is blocked now, recall what was blocked and is out of view now
        bi, bj = np.nonzero(grid.blocked)
        if len(bi):
            cen = np.stack([grid.x0 + (bi + 0.5) * grid.res, grid.y0 + (bj + 0.5) * grid.res], 1)
            self.memory.add(p.odom.apply(cen), p.t)
        old = self.memory.recall(p.t, p.odom.xy, self.params.memory_s,
                                 self.params.memory_range_m)
        if len(old):
            i, j, ok = grid.index(p.odom.to_local(old))
            grid.blocked[i[ok], j[ok]] = True
            grid._clearance = None
        return grid

    def _people(self, p: Percept, now: float) -> tuple[list[Person], float]:
        for s in p.people:
            self.people_memory[s.id] = s
        self.people_memory = {k: s for k, s in self.people_memory.items()
                              if now - s.t <= self.params.people_memory_s}
        xs, radius = self.vehicle.circles()
        out, nearest = [], math.inf
        for s in self.people_memory.values():
            xy = np.asarray(s.xy, float) + (now - s.t) * np.asarray(s.v, float)
            rel = p.odom.to_local(xy)
            vel = p.odom.inverse().rotate(np.asarray(s.v, float))
            out.append(Person((float(rel[0]), float(rel[1])), (float(vel[0]), float(vel[1]))))
            gap = min(math.hypot(rel[0] - x, rel[1]) for x in xs) - radius
            nearest = min(nearest, max(gap, 0.0))
        return out, nearest

    def _speed_now(self, now: float) -> float:
        st = self.last_status
        if st is not None and now - self.status_t <= self.params.status_stale_s:
            return max(0.0, st.speed)
        return self.speed_cmd

    def _count(self, p: Percept, now: float) -> None:
        if self.counter is None or self.week_time is None:
            return
        edge = self.route.edge
        if edge is not None:
            u, v = edge
            done = self.counter.on_edge(u, v, self.week_time(), self.route.seg_length_m)
            if done is not None and self.on_count is not None:
                self.on_count(done)
            people = [s for s in p.people if s.kind == "person"]
            if people:
                site = self.localizer.odom_to_site.apply(np.array([s.xy for s in people]))
                on = self.route.on_segment(site, lateral_m=self.params.count_lateral_m)
                self.counter.saw([s.id for s, ok in zip(people, on, strict=True) if ok])
        else:
            self._finish_count()

    def _finish_count(self) -> None:
        if self.counter is None:
            return
        done = self.counter.finish()
        if done is not None and self.on_count is not None:
            self.on_count(done)

    def _give_up(self, now: float, pose: Pose2D, why: str, base: dict) -> Tick:
        edge = self.route.edge
        self.blocked_since = None
        self.best_s, self.best_t = 0.0, None
        if self.replan is None:
            self.done = True
            return self._stop(now, STUCK, f"{why}, and no re-planning", **base)
        if self.replans >= self.params.max_replans:
            self.done = True
            return self._stop(now, STUCK, f"{why}, after {self.replans} new routes: a person "
                              f"needs to look", **base)
        if edge is not None:
            self.closed.append(edge)
        self._finish_count()
        try:
            new = self.replan(pose.xy, edge)
        except Exception as e:  # NoRouteError and friends: stop and say why
            self.done = True
            return self._stop(now, STUCK, f"{why}; no other route: {e}", **base)
        new.lookahead_m, new.arrive_m = self.params.lookahead_m, self.params.arrive_m
        self.route = new
        self.replans += 1
        closed = f"closed {edge[0]}-{edge[1]} for this run; " if edge else ""
        return self._stop(now, WAITING, f"{why}: {closed}new route of {new.length_m:.0f} m",
                          **base)

    def _command(self, now: float, speed: float, steer: float, flags: int) -> Command:
        self.seq = (self.seq + 1) & 0xFFFFFFFF
        return Command(self.seq, int(now * 1000) & 0xFFFFFFFF, float(speed), float(steer),
                       flags, self.session)

    def _stop(self, now: float, state: str, reason: str, **kw) -> Tick:
        self.state, self.reason = state, reason
        self.speed_cmd = 0.0
        if state in (HALTED, STARTING, LOST):
            self.best_t = None              # time held by the e-stop is not a stall
        return Tick(now, state, reason, self._command(now, 0.0, 0.0, ENABLE | STOP), **kw)
