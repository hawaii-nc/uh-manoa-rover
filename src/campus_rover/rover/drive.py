"""The rover's main loop on the Jetson, and what it is wired to.

    while not done:
        percept = perception(latest camera frame)     # detect, track, stereo
        tick    = autopilot.step(percept, now, pi_status, gnss_fix)
        send(tick.command)                            # UDP to the Pi
        wait for the next cycle (period_s)

One thread, one command per cycle (10 Hz by default). If a cycle overruns the Pi's watchdog
(0.25 s), the Pi stops the rover on its own: a slow brain stops the rover rather than
steering it on old information. A run ends when the rover arrives, a bumper is pressed, no
route is left, or `max_s` passes; the last command is always a stop.

`build_autopilot` makes the whole stack from a site: the reliable route through the route's
landmarks, the localizer, re-planning that closes a blocked walkway, and crowd counting into
`sites/<site>/cache/crowd_counts.jsonl` (never from the simulator, whose people are made up).

The I/O is a small object (`now`, `percept`, `status`, `fix`, `send`, `wait`):
`SimIO` runs the loop against `sim.SimWorld` as fast as the computer allows; `RoverIO` runs it
on the rover with the T265 (`T265Source`), the GNSS receiver (`GnssReader`) and the Pi
(`UdpLink`). Those three are written against the vendors' interfaces and not yet tried on
the hardware.
"""

from __future__ import annotations

import datetime as dt
import json
import math
import socket
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .autopilot import ARRIVED, Autopilot, AutopilotParams, Tick
from .link import ENABLE, STOP, Command, Status, _newer
from .localize import Localizer, Pose2D, parse_gga, projector, t265_rover_pose
from .route import RouteFollower

DEFAULT_PI = ("192.168.50.2", 9100)       # the Pi on the Ethernet cable (set on both sides)
STATUS_PORT = 9101                        # where the Jetson listens for the Pi's status


# ---- the loop ----------------------------------------------------------------------------------


def run(autopilot: Autopilot, io, period_s: float = 0.1, max_s: float | None = None,
        on_tick: Callable[[Tick], None] | None = None) -> Tick:
    """Drive until the autopilot is done or `max_s` passes. Returns the last tick."""
    start = io.now()
    tick = None
    while True:
        t0 = io.now()
        tick = autopilot.step(io.percept(), t0, io.status(), io.fix())
        io.send(tick.command.pack())
        if on_tick is not None:
            on_tick(tick)
        if autopilot.done or (max_s is not None and t0 - start >= max_s):
            break
        io.wait(t0 + period_s)
    final = Command(autopilot.seq + 1, int(io.now() * 1000) & 0xFFFFFFFF, 0.0, 0.0,
                    ENABLE | STOP, autopilot.session)
    io.send(final.pack())
    if not autopilot.done:
        tick.reason = f"time limit ({max_s:g} s): {tick.reason}".rstrip(": ")
    return tick


class SimIO:
    """The loop against `sim.SimWorld`, on simulated time."""

    def __init__(self, world) -> None:
        self.world = world

    def now(self) -> float:
        return self.world.t

    def percept(self):
        return self.world.percept()

    def status(self):
        return self.world.status()

    def fix(self):
        return None

    def send(self, data: bytes) -> None:
        self.world.send(data)

    def wait(self, until: float) -> None:
        self.world.advance(max(until - self.world.t, 1e-3))


# ---- the link to the Pi ------------------------------------------------------------------------


class UdpLink:
    """Commands to the Pi, status back, over UDP. Non-blocking: `status()` returns the newest
    good packet that arrived since the last call, or None."""

    def __init__(self, pi: tuple[str, int] = DEFAULT_PI,
                 listen: tuple[str, int] = ("", STATUS_PORT)) -> None:
        self.pi = pi
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(listen)
        self.sock.setblocking(False)
        self.last: Status | None = None

    @property
    def port(self) -> int:
        return self.sock.getsockname()[1]

    def send(self, data: bytes) -> None:
        try:
            self.sock.sendto(data, self.pi)
        except OSError:      # cable out: the Pi's watchdog stops the rover
            pass

    def status(self) -> Status | None:
        newest = None
        while True:
            try:
                data, _ = self.sock.recvfrom(256)
            except (BlockingIOError, InterruptedError):
                break
            except OSError:
                break
            st = Status.unpack(data)
            if st is None:
                continue
            if self.last is not None and not _newer(st.seq, self.last.seq) \
                    and abs(st.t_ms - self.last.t_ms) < 5000:
                continue     # repeated or late (a restarted Pi starts its count again)
            self.last = newest = st
        return newest

    def close(self) -> None:
        self.sock.close()


# ---- the rover's own sensors (written for the hardware, not yet run on it) ---------------------


class T265Source:  # pragma: no cover - hardware
    """Both fisheye images and the pose of an Intel RealSense T265 (librealsense 2.53.1, the
    last release that supports it: docs/AUTONOMY.md). Keeps only the newest frame pair, with
    the newest pose and the host clock at arrival.

    `wheel_config`: the T265's wheel-odometry calibration JSON. With it, the Pi's wheel speed
    is passed to the T265's own tracking (`send_wheel_speed`), which cuts drift on long
    straight walkways. The velocity is given along the odometer frame the JSON defines; with
    an identity extrinsic that frame has the T265's axes, forward being -z."""

    def __init__(self, mount_x: float, mount_y: float, mount_yaw_deg: float,
                 wheel_config: Path | None = None, clock=time.monotonic) -> None:
        import pyrealsense2 as rs

        self.rs, self.clock = rs, clock
        self.mount = (mount_x, mount_y, mount_yaw_deg)
        self.lock = threading.Lock()
        self.pose = None
        self.frame = None
        self.fresh = False
        self.wheel = None
        self.frames_sent = 0
        cfg = rs.config()
        cfg.enable_stream(rs.stream.fisheye, 1)
        cfg.enable_stream(rs.stream.fisheye, 2)
        cfg.enable_stream(rs.stream.pose)
        self.pipe = rs.pipeline()
        if wheel_config is not None:
            dev = cfg.resolve(self.pipe).get_device()
            self.wheel = dev.first_pose_sensor().as_wheel_odometer()
            self.wheel.load_wheel_odometery_config(list(Path(wheel_config).read_bytes()))
        self.pipe.start(cfg, self._on_frame)

    def _on_frame(self, f) -> None:
        now = self.clock()
        if f.is_pose_frame():
            d = f.as_pose_frame().get_pose_data()
            pose = t265_rover_pose((d.translation.x, d.translation.y, d.translation.z),
                                   (d.rotation.w, d.rotation.x, d.rotation.y, d.rotation.z),
                                   *self.mount)
            with self.lock:
                self.pose = pose
        elif f.is_frameset():
            fs = f.as_frameset()
            left = np.array(fs.get_fisheye_frame(1).get_data(), copy=True)
            right = np.array(fs.get_fisheye_frame(2).get_data(), copy=True)
            with self.lock:
                if self.pose is not None:
                    self.frame = (now, left, right, self.pose)
                    self.fresh = True

    def latest(self):
        from .perception import Frame

        with self.lock:
            if not self.fresh:
                return None
            self.fresh = False
            t, left, right, pose = self.frame
        return Frame(t, left, right, pose)

    def send_wheel_speed(self, speed_mps: float) -> None:
        if self.wheel is None:
            return
        self.frames_sent += 1
        self.wheel.send_wheel_odometry(0, self.frames_sent, self.rs.vector(0.0, 0.0, -speed_mps))

    def close(self) -> None:
        self.pipe.stop()


class GnssReader:  # pragma: no cover - hardware
    """NMEA from a u-blox receiver on a serial port (USB shows it as /dev/ttyACM0), read in a
    thread; `latest()` gives the newest fix once, projected to the site frame."""

    def __init__(self, port: str, crs: str, baud: int = 38400, clock=time.monotonic) -> None:
        import serial

        self.project = projector(crs)
        self.ser = serial.Serial(port, baud, timeout=1.0)
        self.clock = clock
        self.lock = threading.Lock()
        self.fix = None
        self.running = True
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        while self.running:
            line = self.ser.readline().decode("ascii", "replace")
            fix = parse_gga(line)
            if fix is not None:
                x, y = self.project(fix.lon, fix.lat)
                with self.lock:
                    self.fix = (x, y, fix.std_m())

    def latest(self):
        with self.lock:
            out, self.fix = self.fix, None
        return out

    def close(self) -> None:
        self.running = False
        self.ser.close()


class RoverIO:  # pragma: no cover - hardware
    """The loop on the rover: T265 frames through the perception, the Pi over UDP."""

    def __init__(self, source: T265Source, perception, link: UdpLink | None,
                 gnss: GnssReader | None = None, clock=time.monotonic) -> None:
        self.source, self.perception, self.link, self.gnss = source, perception, link, gnss
        self.clock = clock

    def now(self) -> float:
        return self.clock()

    def percept(self):
        frame = self.source.latest()
        return None if frame is None else self.perception(frame)

    def status(self):
        st = self.link.status() if self.link is not None else None
        if st is not None:
            self.source.send_wheel_speed(st.speed)
        return st

    def fix(self):
        return self.gnss.latest() if self.gnss is not None else None

    def send(self, data: bytes) -> None:
        if self.link is not None:
            self.link.send(data)

    def wait(self, until: float) -> None:
        time.sleep(max(0.0, until - self.clock()))


# ---- the stack from a site ---------------------------------------------------------------------


def week_time_now(site, now: dt.datetime | None = None):
    """The site's week time from the clock, in the site's time zone (`timezone:` in
    site.yaml, else the computer's)."""
    from ..schedule import WeekTime

    tz_name = site.raw.get("timezone")
    if now is None:
        if tz_name:
            from zoneinfo import ZoneInfo

            now = dt.datetime.now(ZoneInfo(tz_name))
        else:
            now = dt.datetime.now()
    return WeekTime.at(now.weekday(), now.hour * 60 + now.minute + now.second / 60)


@dataclass
class Setup:
    autopilot: Autopilot
    planner: object
    plan: object             # reliability.ReliablePlan
    goal: str
    counts_path: Path | None


def build_autopilot(site, route_key: str, depart, *, counts_path: Path | None = None,
                    unc=None, params: AutopilotParams | None = None, local=None,
                    start_pose: Pose2D | None = None, clock_week=None) -> Setup:
    """The reliable route through the site's route `route_key` from `depart`, and an
    autopilot that follows it. `counts_path` None: nothing is counted (a simulation)."""
    from ..planner import RoutePlanner
    from ..reliability import CrowdCounts, PassCounter, Uncertainty, plan_reliable

    planner = RoutePlanner.from_site(site)
    if route_key not in site.routes:
        raise ValueError(f"unknown route {route_key!r}; choose from {sorted(site.routes)}")
    names = site.landmark_nodes(planner.graph)
    waypoints = [names[w] for w in site.routes[route_key].waypoints]
    unc = unc or Uncertainty.from_site(site)
    counts = CrowdCounts.load(counts_path)
    rp = plan_reliable(planner, waypoints, depart, unc, counts)
    goal = waypoints[-1]
    clock_week = clock_week or (lambda: week_time_now(site))

    def replan(pos, edge):
        if edge is not None:
            data = planner.graph.g.edges[edge]
            data["closed"], data["closed_reason"] = True, "blocked when the rover got there"
        start = edge[0] if edge is not None else planner.graph.nearest_node(*pos)
        # the landmarks the current route has still to pass, in order
        upcoming = ap.route.nodes[ap.route.seg + 1:]
        ahead = [w for w in waypoints[1:] if w in upcoming and w != start] or [goal]
        new = plan_reliable(planner, [start] + ahead, clock_week(), unc,
                            CrowdCounts.load(counts_path))
        return RouteFollower.from_nodes(planner.graph, new.chosen.nodes, start_xy=pos)

    counter, on_count = None, None
    if counts_path is not None:
        counter = PassCounter()

        def on_count(c):
            append_count(counts_path, c)

    route = RouteFollower.from_nodes(planner.graph, rp.chosen.nodes)
    ap = Autopilot(route, Localizer(), params=params, local=local, replan=replan,
                   counter=counter, on_count=on_count, week_time=clock_week,
                   start_pose=start_pose)
    return Setup(ap, planner, rp, goal, counts_path)


def append_count(path: Path, c) -> None:
    """Add one walkway count to the site's counts file (the format `CrowdCounts.load` reads)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as f:
        f.write(json.dumps({"edge": [c.u, c.v], "week_min": round(c.t.minutes, 2),
                            "time": str(c.t), "people": c.people,
                            "length_m": round(c.length_m, 2)}) + "\n")


def sim_world_for(setup: Setup, site, depart, seed: int = 0, crowd: bool = True,
                  obstacle_at: float | None = None):
    """A `SimWorld` along the planned route: people on its walkways at the crowd model's
    density for `depart`, and optionally a bench-sized box across the route `obstacle_at`
    (0..1) of the way along."""
    from .sim import Box, SimWorld, walkers_along

    ap = setup.autopilot
    route = ap.route
    start = ap.start_pose or Pose2D(*route.xy[0], route.heading(0))
    rng = np.random.default_rng(seed)
    walkers = []
    if crowd:
        edges = route.edges()
        dens = [setup.planner.crowd.density(u, v, depart) for u, v in edges]
        walkers = walkers_along(setup.planner.graph, edges, dens, rng)
        walkers = [w for w in walkers if math.dist(w.xy, start.xy) > 4.0]
    boxes = []
    if obstacle_at is not None:
        c = route.point_at(obstacle_at * route.length_m)
        boxes.append(Box(c[0] - 0.5, c[1] - 0.5, c[0] + 0.5, c[1] + 0.5, 0.9))
    kw = {"mount": site_mount(site)} if site_mount(site) is not None else {}
    return SimWorld(start, ap.vehicle, boxes, walkers, seed=seed, **kw)


def site_mount(site):
    """The camera mount from the site's camera.yaml, or None when the site has none."""
    from ..dataset import CameraSpec

    path = site.root / "camera.yaml"
    return CameraSpec.load(path).mount() if path.exists() else None


def tick_logger(path: Path | None, every: int = 1, echo: Callable[[str], None] | None = None,
                echo_every_s: float = 10.0):
    """`on_tick` that writes one JSON line per cycle and, now and then, a progress line."""
    f = None
    if path is not None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        f = Path(path).open("w")
    state = {"n": 0, "last_echo": -math.inf, "last_state": None}

    def on_tick(tick: Tick) -> None:
        state["n"] += 1
        if f is not None and state["n"] % every == 0:
            f.write(json.dumps(tick.summary()) + "\n")
            f.flush()
        if echo is not None and (tick.t - state["last_echo"] >= echo_every_s
                                 or tick.state != state["last_state"]
                                 or tick.state == ARRIVED):
            state["last_echo"], state["last_state"] = tick.t, tick.state
            echo(f"{tick.t:7.1f} s  {tick.state:<8} {tick.command.speed:4.2f} m/s  "
                 f"{tick.remaining_m:6.0f} m to go  {tick.reason}")

    on_tick.close = lambda: f.close() if f is not None else None
    return on_tick
