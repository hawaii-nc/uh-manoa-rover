"""The rover's main loop on the Jetson, and what it is wired to.

    while not done:
        percept = perception(latest camera frames)    # detect, track, depth points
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
on the rover with the four D435i (`D435iRig`), the GNSS receiver (`GnssReader`) and the Pi
(`UdpLink`), whose status packets also drive the odometry (`localize.WheelOdometry`). Those
three are written against the vendors' interfaces and not yet tried on the hardware.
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
from .localize import Localizer, Pose2D, WheelOdometry, parse_gga, projector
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
    """The loop against `sim.SimWorld`, on simulated time. With `odometry`, the rover's pose
    comes from its status packets through `WheelOdometry`, as on the rover; without, it is
    exact."""

    def __init__(self, world, odometry: bool = True) -> None:
        self.world = world
        self.odometry = WheelOdometry() if odometry else None
        self._status = None

    def now(self) -> float:
        return self.world.t

    def percept(self):
        self._status = self.world.status()
        if self.odometry is None:
            return self.world.percept()
        self.odometry.update(self._status, self.world.t)
        return self.world.percept(self.odometry.pose)

    def status(self):
        st, self._status = self._status, None
        return st if st is not None else self.world.status()

    def fix(self):
        return self.world.fix()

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

    def drain(self) -> list[Status]:
        """Every good, new status packet since the last call, oldest first (the odometry
        integrates them all)."""
        got = []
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
            self.last = st
            got.append(st)
        return got

    def status(self) -> Status | None:
        got = self.drain()
        return got[-1] if got else None

    def close(self) -> None:
        self.sock.close()


# ---- the rover's own sensors (written for the hardware, not yet run on it) ---------------------


class D435iRig:  # pragma: no cover - hardware
    """The rover's RealSense cameras (librealsense 2.5x and its `pyrealsense2`; the D435i needs
    none of the T265's old release). One pipeline per camera, opened by the serial number in
    camera.yaml, streaming colour (RGB8) and depth (Z16) at the profile's size and rate; depth
    is aligned to colour (`rs.align`, on the GPU when librealsense is built with CUDA).
    `latest()` gives each camera's newest frame pair; a camera that sent nothing new this cycle
    is left out rather than holding the others back."""

    def __init__(self, cams: list, profile, clock=time.monotonic) -> None:
        import pyrealsense2 as rs

        self.rs, self.clock = rs, clock
        found = [d.get_info(rs.camera_info.serial_number) for d in rs.context().query_devices()]
        serials = [c.serial for c in cams]
        if None in serials:
            if len(cams) == 1 and len(found) == 1:
                serials = found
            else:
                raise ValueError("camera.yaml: give each camera its serial number "
                                 f"(`rs-enumerate-devices -s`); connected: {found}")
        missing = [s for s in serials if s not in found]
        if missing:
            raise ValueError(f"cameras not connected: {missing}; connected: {found}")
        usb = {d.get_info(rs.camera_info.serial_number):
               d.get_info(rs.camera_info.usb_type_descriptor)
               for d in rs.context().query_devices()
               if d.supports(rs.camera_info.usb_type_descriptor)}
        self.usb = {cam.name: usb.get(serial) for cam, serial in zip(cams, serials, strict=True)}
        self.fps = profile.fps
        self.pipes = {}
        for cam, serial in zip(cams, serials, strict=True):
            cfg = rs.config()
            cfg.enable_device(serial)
            cfg.enable_stream(rs.stream.color, profile.width, profile.height, rs.format.rgb8,
                              profile.fps)
            cfg.enable_stream(rs.stream.depth, profile.width, profile.height, rs.format.z16,
                              profile.fps)
            pipe = rs.pipeline()
            started = pipe.start(cfg)
            scale = started.get_device().first_depth_sensor().get_depth_scale()
            self.pipes[cam.name] = (pipe, rs.align(rs.stream.color), scale)

    def latest(self) -> dict:
        from .perception import View

        out = {}
        for name, (pipe, align, scale) in self.pipes.items():
            fs, got = None, pipe.poll_for_frames()
            while got:                                  # keep only the newest
                fs, got = got, pipe.poll_for_frames()
            if not fs:
                continue
            fs = align.process(fs)
            color, depth = fs.get_color_frame(), fs.get_depth_frame()
            if not color or not depth:
                continue
            out[name] = View(np.asanyarray(color.get_data()).copy(),
                             np.asanyarray(depth.get_data()).astype(np.float32) * scale)
        return out

    def frame_numbers(self, seconds: float) -> dict:
        """Every frame each camera sends for `seconds`, as the camera's own colour and depth
        frame numbers (for `stream_report`): a gap in them is a frame lost on the way."""
        got = {name: {"color": [], "depth": []} for name in self.pipes}
        end = self.clock() + seconds
        while self.clock() < end:
            idle = True
            for name, (pipe, _, _) in self.pipes.items():
                fs = pipe.poll_for_frames()
                if not fs:
                    continue
                idle = False
                color, depth = fs.get_color_frame(), fs.get_depth_frame()
                if color:
                    got[name]["color"].append(color.get_frame_number())
                if depth:
                    got[name]["depth"].append(depth.get_frame_number())
            if idle:
                time.sleep(0.002)
        return got

    def close(self) -> None:
        for pipe, _, _ in self.pipes.values():
            pipe.stop()


def stream_report(numbers: dict, seconds: float, fps: float, usb: dict | None = None,
                  min_share: float = 0.95) -> list[dict]:
    """Per camera, from `D435iRig.frame_numbers`: frames a second received and frames lost
    (gaps in the camera's own numbering) for colour and depth, and whether it is fit to drive
    on: at least `min_share` of the rate asked for, and on USB 3. Four cameras share the
    Jetson's USB, so a camera that keeps up alone can still lose frames with the others on."""
    rows = []
    for name, streams in numbers.items():
        row = {"camera": name, "usb": (usb or {}).get(name)}
        problems = []
        for kind in ("color", "depth"):
            seen = sorted(set(streams.get(kind, [])))
            lost = sum(max(0, b - a - 1) for a, b in zip(seen, seen[1:], strict=False))
            rate = len(seen) / seconds if seconds > 0 else 0.0
            row[f"{kind}_fps"] = round(rate, 1)
            row[f"{kind}_lost"] = lost
            if rate < min_share * fps:
                problems.append(f"{kind} at {rate:.1f} of {fps:g} fps")
            if lost:
                problems.append(f"{lost} {kind} frames lost")
        if row["usb"] is not None and not str(row["usb"]).startswith("3"):
            problems.append(f"on USB {row['usb']}, not USB 3")
        row["ok"] = not problems
        row["problems"] = problems
        rows.append(row)
    return rows


class GnssReader:  # pragma: no cover - hardware
    """NMEA from a u-blox receiver on a serial port (the Jetson's header UART is /dev/ttyTHS1;
    a USB receiver shows as /dev/ttyACM0), read in a thread; `latest()` gives the newest fix
    once, projected to the site frame."""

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
    """The loop on the rover: the cameras through the perception, the Pi over UDP. Every
    status packet moves the odometry; the cameras' frames are placed with the odometry pose at
    their arrival. Without the Pi (--dry-run) the odometry stands still."""

    def __init__(self, rig: D435iRig, perception, link: UdpLink | None,
                 gnss: GnssReader | None = None, odometry: WheelOdometry | None = None,
                 clock=time.monotonic) -> None:
        self.rig, self.perception, self.link, self.gnss = rig, perception, link, gnss
        self.odometry = odometry or WheelOdometry()
        self.clock = clock
        self._status = None
        self.last_frame = None                  # the newest RigFrame, for FrameRecorder

    def now(self) -> float:
        return self.clock()

    def _poll(self) -> None:
        if self.link is None:
            return
        for st in self.link.drain():
            self.odometry.update(st, self.clock())
            self._status = st

    def percept(self):
        from .perception import RigFrame

        self._poll()
        views = self.rig.latest()
        if not views:
            return None
        t = self.clock()
        self.last_frame = RigFrame(t, self.odometry.pose_at(t), views)
        return self.perception(self.last_frame)

    def status(self):
        self._poll()
        st, self._status = self._status, None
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


# The errors the simulator gives the wheels, the gyro and the GNSS when asked to (assumptions,
# the same as the localizer's: 3 % on the wheels, the BNO085's half a degree a minute, a
# phone-grade GNSS fix every second).
SIM_ERRORS = {"speed_scale_err": 0.03, "speed_noise_mps": 0.01, "gyro_bias_dps": 0.5 / 60,
              "gyro_noise_dps": 0.05}
SIM_GNSS_STD_M = 3.0


def sim_world_for(setup: Setup, site, depart, seed: int = 0, crowd: bool = True,
                  obstacle_at: float | None = None, odometry_errors: bool = False,
                  gnss_std_m: float | None = None):
    """A `SimWorld` along the planned route: people on its walkways at the crowd model's
    density for `depart`, and optionally a bench-sized box across the route `obstacle_at`
    (0..1) of the way along. The cameras are the site's rig (camera.yaml), or the four
    placeholder D435i. `odometry_errors`: wheels and gyro as wrong as `SIM_ERRORS`;
    `gnss_std_m`: GNSS fixes that noisy."""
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
    kw = {"cameras": site_rig(site)} if site_rig(site) is not None else {}
    if odometry_errors:
        kw.update(SIM_ERRORS)
    return SimWorld(start, ap.vehicle, boxes, walkers, seed=seed, gnss_std_m=gnss_std_m, **kw)


def site_rig(site):
    """The cameras from the site's camera.yaml, or None when the site has none."""
    from ..dataset import CameraSpec

    path = site.root / "camera.yaml"
    return CameraSpec.load(path).rig() if path.exists() else None


class FrameRecorder:
    """Keeps a camera frame now and then for training (`drive --record` on the rover; never
    in the simulator, whose frames are not camera frames). Every `every_s` it saves each
    camera's colour image as JPEG and its depth as a 16-bit PNG in millimetres (0: no depth),
    and writes one line per image to `frames.jsonl`: the time, the camera, the odometry pose
    and where the rover thought it was on the map, so the frames can be labelled from the
    map and from where the rover drove (docs/TRAINING.md). Between frames it writes the
    odometry pose every `track_every_s` to `track.jsonl`: the path the rover's body swept,
    which `autolabel.py` turns into traversable labels.

    The frames show people on campus. They stay on this machine: the default folder is under
    the site's `cache/`, which is not in git, and the training plan says what to do with them."""

    def __init__(self, out_dir: Path, every_s: float = 2.0, jpeg_quality: int = 90,
                 run: str | None = None, track_every_s: float = 0.1) -> None:
        self.dir = Path(out_dir)
        self.every_s, self.jpeg_quality = every_s, jpeg_quality
        self.track_every_s = track_every_s
        self.run = run or dt.datetime.now().strftime("%Y%m%d_%H%M%S")
        self.last_t = -math.inf
        self.last_track_t = -math.inf
        self.saved = 0
        self._n = 0
        self._index = None
        self._track = None

    def __call__(self, frame, pose: Pose2D | None = None) -> int:
        """Save `frame` (a `perception.RigFrame`) if `every_s` has passed; images written."""
        if frame is None:
            return 0
        # 3/4 of the interval: a 10 Hz loop's ticks come about 0.1 s apart, some a little
        # under, and a strict test would drop every other one
        if frame.t - self.last_track_t >= 0.75 * self.track_every_s:
            self.dir.mkdir(parents=True, exist_ok=True)
            if self._track is None:
                self._track = (self.dir / "track.jsonl").open("a")
            self.last_track_t = frame.t
            self._track.write(json.dumps({
                "run": self.run, "t": round(frame.t, 3),
                "odom": [round(frame.odom.x, 3), round(frame.odom.y, 3),
                         round(frame.odom.yaw, 4)]}) + "\n")
        if not frame.views or frame.t - self.last_t < self.every_s:
            return 0
        from PIL import Image

        self.dir.mkdir(parents=True, exist_ok=True)
        if self._index is None:
            self._index = (self.dir / "frames.jsonl").open("a")
        self.last_t = frame.t
        self._n += 1
        wall = dt.datetime.now().isoformat(timespec="milliseconds")
        for name, view in frame.views.items():
            fid = f"{self.run}_{self._n:06d}_{name}"
            Image.fromarray(np.asarray(view.color, np.uint8)).save(
                self.dir / f"{fid}_rgb.jpg", quality=self.jpeg_quality)
            depth = None
            if view.depth is not None:
                mm = np.nan_to_num(np.asarray(view.depth, np.float64) * 1000.0, nan=0.0)
                Image.fromarray(np.clip(np.round(mm), 0, 65535).astype(np.uint16)).save(
                    self.dir / f"{fid}_depth.png")
                depth = f"{fid}_depth.png"
            row = {"id": fid, "run": self.run, "t": round(frame.t, 3), "time": wall,
                   "camera": name,
                   "rgb": f"{fid}_rgb.jpg", "depth": depth,
                   "odom": [round(frame.odom.x, 3), round(frame.odom.y, 3),
                            round(frame.odom.yaw, 4)],
                   "pose": None if pose is None else [round(pose.x, 3), round(pose.y, 3),
                                                      round(pose.yaw, 4)]}
            self._index.write(json.dumps(row) + "\n")
            self.saved += 1
        self._index.flush()
        if self._track is not None:
            self._track.flush()
        return len(frame.views)

    def close(self) -> None:
        for f in (self._index, self._track):
            if f is not None:
                f.close()
        self._index = self._track = None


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
