import datetime as dt
import math
import socket
import time

import numpy as np
import pytest

from campus_rover.cli import main
from campus_rover.dataset import CameraSpec
from campus_rover.reliability import CrowdCounts, PassCounter
from campus_rover.rover.autopilot import (
    ARRIVED,
    DRIVING,
    HALTED,
    LOST,
    STARTING,
    STUCK,
    WAITING,
    Autopilot,
    AutopilotParams,
    Percept,
)
from campus_rover.rover.detect import Detection
from campus_rover.rover.drive import (
    SimIO,
    UdpLink,
    append_count,
    build_autopilot,
    run,
    sim_world_for,
    week_time_now,
)
from campus_rover.rover.link import BUMPER_R, ESTOP, MOTORS_ON, STOP, Command, Status
from campus_rover.rover.localize import (
    Localizer,
    Pose2D,
    parse_gga,
    t265_rover_pose,
)
from campus_rover.rover.perception import CameraPerception, Frame
from campus_rover.rover.route import RouteFollower
from campus_rover.rover.sim import Box, SimWorld, Walker
from campus_rover.schedule import WeekTime

# ---- poses and the T265 -------------------------------------------------------------------------


def test_pose_algebra():
    a, b = Pose2D(3.0, -1.0, 0.7), Pose2D(-0.5, 2.0, -2.0)
    ident = a.compose(a.inverse())
    assert (ident.x, ident.y, ident.yaw) == pytest.approx((0, 0, 0), abs=1e-12)
    p = np.array([[1.0, 2.0], [-3.0, 0.5]])
    assert a.to_local(a.apply(p)) == pytest.approx(p)
    assert a.compose(b).apply(p) == pytest.approx(a.apply(b.apply(p)))
    assert Pose2D(0, 0, math.pi / 2).rotate([1.0, 0.0]) == pytest.approx([0.0, 1.0])


def test_t265_pose_on_the_ground():
    assert t265_rover_pose((0, 0, 0), (1, 0, 0, 0)) == Pose2D(0.0, 0.0, 0.0)
    moved = t265_rover_pose((0.0, 0.3, -2.0), (1, 0, 0, 0))       # 2 m forward (-z)
    assert (moved.x, moved.y) == pytest.approx((2.0, 0.0))
    c = math.cos(math.pi / 4)
    left = t265_rover_pose((0, 0, 0), (c, 0.0, c, 0.0))              # +90 deg about up (+y)
    assert left.yaw == pytest.approx(math.pi / 2)
    # the camera is 0.5 m ahead of the rear axle: the rover is 0.5 m behind it
    mounted = t265_rover_pose((0, 0, 0), (1, 0, 0, 0), mount_x=0.5)
    assert (mounted.x, mounted.y) == pytest.approx((-0.5, 0.0))


# ---- GNSS and the localizer ---------------------------------------------------------------------


def _nmea(body: str) -> str:
    cs = 0
    for ch in body:
        cs ^= ord(ch)
    return f"${body}*{cs:02X}"


def test_gga_sentences():
    fix = parse_gga(_nmea("GNGGA,201530.00,2117.9400,N,15749.0200,W,1,12,0.9,30.0,M,2.0,M,,"))
    assert fix.lat == pytest.approx(21.299) and fix.lon == pytest.approx(-157.817)
    assert fix.sats == 12 and fix.std_m() == pytest.approx(1.8)
    assert parse_gga(_nmea("GPGGA,201530.00,2117.9400,N,15749.0200,W,4,12,0.9,30,M,,M,,")
                     ).std_m() == 0.05
    good = _nmea("GNGGA,201530.00,2117.9400,N,15749.0200,W,1,12,0.9,30.0,M,2.0,M,,")
    assert parse_gga(good.replace("2117", "2118")) is None                # checksum
    assert parse_gga(_nmea("GNGGA,201530.00,,,,,0,00,99.9,,,,,,")) is None  # no fix
    assert parse_gga(_nmea("GNRMC,201530.00,A,2117.94,N,15749.02,W,0,0,131226,,")) is None


def test_gnss_pulls_a_wrong_start_back():
    loc = Localizer()
    loc.start(Pose2D(100.0, 50.0, 0.0), Pose2D(0.0, 0.0, 0.0))     # really at (105, 50)
    rng = np.random.default_rng(0)
    for k in range(60):
        odom = Pose2D(float(k), 0.0, 0.0)
        loc.site_pose(odom)
        truth = np.array([105.0 + k, 50.0])
        assert loc.update_gnss(truth + rng.normal(0, 1.5, 2), 1.5, odom) or k < 3
    est = loc.site_pose(Pose2D(60.0, 0.0, 0.0))
    assert math.dist((est.x, est.y), (165.0, 50.0)) < 1.0 and abs(est.yaw) < math.radians(2)
    # a reflection 40 m off is refused ...
    odom = Pose2D(60.0, 0.0, 0.0)
    assert not loc.update_gnss((205.0, 50.0), 1.5, odom)
    # ... but if every fix says so, the filter was the one wrong and reopens
    for _ in range(4):
        loc.update_gnss((205.0, 50.0), 1.5, odom)
    assert loc.update_gnss((205.0, 50.0), 1.5, odom)
    assert loc.position_std_m() > 0


# ---- following the route ------------------------------------------------------------------------


def test_route_progress_lookahead_and_arrival():
    r = RouteFollower(["a", "b", "c"], np.array([[0, 0], [10, 0], [10, 10]]), lookahead_m=3)
    assert r.update((5.0, 0.3)) == pytest.approx(0.3) and r.s == pytest.approx(5.0)
    assert r.goal() == pytest.approx([8.0, 0.0]) and r.edge == ("a", "b")
    r.update((9.5, 0.0))
    assert r.goal() == pytest.approx([10.0, 2.5]) and r.edge == ("a", "b")
    r.update((10.2, 4.0))
    assert r.edge == ("b", "c") and not r.arrived((10.2, 4.0))
    r.update((10.0, 9.2))
    assert r.arrived((10.0, 9.2)) and r.remaining_m == pytest.approx(0.8)
    assert r.edges() == [("a", "b"), ("b", "c")]


def test_out_and_back_route_keeps_to_the_leg_it_is_on():
    r = RouteFollower(["a", "b", "a2"], np.array([[0, 0], [10, 0], [0, 0.6]]))
    for x in np.arange(0.0, 9.0, 0.5):
        r.update((x, 0.25))                     # nearer the return leg than the outbound one
        assert r.seg == 0 and r.s == pytest.approx(x, abs=0.01)
    for x in np.arange(9.5, 0.0, -0.5):
        r.update((x, 0.4))
    assert r.seg == 1 and r.remaining_m < 1.0


def test_route_from_graph_nodes_starts_where_the_rover_is(demo_planner):
    g = demo_planner.graph
    r = RouteFollower.from_nodes(g, ["eng", "mall_w"], start_xy=(g.xy("eng")[0] + 5, 0.0))
    assert r.nodes[0] is None and r.edge is None
    assert RouteFollower.from_nodes(g, ["eng", "mall_w"]).nodes == ["eng", "mall_w"]


# ---- the autopilot, closed loop -----------------------------------------------------------------


def _straight(n=3, step=8.0):
    names = [chr(ord("a") + i) for i in range(n)]
    return RouteFollower(names, np.array([[i * step, 0.0] for i in range(n)]))


def test_drives_round_an_obstacle_past_people_and_counts_them():
    counts = []
    route = _straight()
    ap = Autopilot(route, Localizer(), counter=PassCounter(), on_count=counts.append,
                   week_time=lambda: WeekTime.parse("Mon 09:00"), session=7)
    walkers = [Walker(1, np.array([4.0, 2.0]), np.zeros(2)),
               Walker(2, np.array([14.0, -1.5]), np.zeros(2)),
               Walker(3, np.array([30.0, 0.0]), np.zeros(2))]     # beyond the route's end
    world = SimWorld(Pose2D(0, 0, 0), ap.vehicle, [Box(7.5, -0.5, 8.5, 0.5)], walkers,
                     noise=False)
    last = run(ap, SimIO(world), max_s=40)
    assert last.state == ARRIVED and world.collided is None
    assert world.min_person_gap_m >= ap.local.personal_m
    assert world.watchdog.last.flags & STOP                  # the last word is a stop
    # it went round the box, and it saw each person on their walkway
    assert [(c.u, c.v) for c in counts] == [("a", "b"), ("b", "c")]
    assert [c.people for c in counts] == [1.0, 1.0] and counts[0].length_m == 8.0
    assert world.t < 30


def _empty(t, odom=None):
    return Percept(t, odom or Pose2D())


def _ok_status(flags=MOTORS_ON, speed=0.0):
    return Status(1, 0, speed, speed, 50.0, 0.0, 0.0, 0.0, flags)


def test_no_pi_no_driving_and_the_stop_buttons():
    ap = Autopilot(_straight(), Localizer())
    tick = ap.step(_empty(0.0), 0.0)
    assert tick.state == STARTING and "no status" in tick.reason and tick.command.speed == 0
    tick = ap.step(_empty(0.1), 0.1, _ok_status())
    assert tick.state == DRIVING and tick.command.speed > 0
    assert Command.unpack(tick.command.pack()).session == ap.session
    # e-stop: halted while pressed, and a few seconds after it is released
    assert ap.step(_empty(0.2), 0.2, _ok_status(ESTOP)).state == HALTED
    tick = ap.step(_empty(0.3), 0.3, _ok_status())
    assert tick.state == HALTED and "resuming" in tick.reason
    assert ap.step(_empty(3.4), 3.4, _ok_status()).state == DRIVING
    # the Pi goes quiet: stop, and wait again once it is heard
    assert ap.step(_empty(5.0), 5.0).state == HALTED
    assert ap.step(_empty(5.05), 5.05, _ok_status()).state == HALTED
    # a bumper ends the run
    tick = ap.step(_empty(5.1), 5.1, _ok_status(BUMPER_R))
    assert tick.state == HALTED and "right bumper" in tick.reason and ap.done
    assert ap.step(_empty(5.2), 5.2, _ok_status()).command.flags & STOP


def test_bench_run_without_the_pi():
    ap = Autopilot(_straight(), Localizer(), params=AutopilotParams(require_status=False))
    assert ap.step(_empty(0.0), 0.0).state == DRIVING


def test_lost_when_the_position_is_far_off_the_route():
    ap = Autopilot(_straight(), Localizer(), params=AutopilotParams(require_status=False))
    ap.step(_empty(0.0), 0.0)
    tick = ap.step(_empty(0.1, Pose2D(4.0, 20.0, 0.0)), 0.1)
    assert tick.state == LOST and tick.command.speed == 0


def _boxed_in(t):
    a = np.linspace(0, 2 * math.pi, 200)
    ring = np.stack([0.2 + 1.1 * np.cos(a), 1.1 * np.sin(a)], 1)
    pts = np.concatenate([np.c_[ring, np.full(len(ring), z)] for z in (0.0, 0.3, 0.6)])
    return Percept(t, Pose2D(), pts)


def test_blocked_waits_then_closes_the_walkway_and_replans():
    asked = []

    def replan(pos, edge):
        asked.append(edge)
        return RouteFollower([None, "z"], np.array([[0.0, 0.0], [0.0, -10.0]]))

    ap = Autopilot(_straight(), Localizer(), replan=replan,
                   params=AutopilotParams(require_status=False))
    states = [ap.step(_boxed_in(t), t).state for t in np.arange(0.0, 8.05, 0.5)]
    assert set(states[:-1]) == {WAITING} and asked == [("a", "b")]
    assert ap.closed == [("a", "b")] and ap.route.nodes == [None, "z"] and ap.replans == 1

    def no_route(pos, edge):
        raise RuntimeError("every way to c is closed")

    ap = Autopilot(_straight(), Localizer(), replan=no_route,
                   params=AutopilotParams(require_status=False))
    for t in np.arange(0.0, 8.05, 0.5):
        tick = ap.step(_boxed_in(t), t)
    assert tick.state == STUCK and ap.done and "every way" in tick.reason


def test_people_out_of_view_are_remembered():
    ap = Autopilot(_straight(), Localizer(), params=AutopilotParams(require_status=False))
    from campus_rover.rover.autopilot import Seen

    p = Percept(0.0, Pose2D(), people=[Seen(3, "person", (1.0, 1.2), (0.0, 0.0), 0.0)])
    assert ap.step(p, 0.0).nearest_person_m < 1.0
    assert ap.step(_empty(1.0), 1.0).nearest_person_m < 1.0      # walked out of view
    assert ap.step(_empty(3.0), 3.0).nearest_person_m == math.inf


# ---- the stack on demo_campus -------------------------------------------------------------------


def test_site_stack_drives_and_replans_round_a_closed_walkway(demo_site, tmp_path):
    t = WeekTime.parse("Mon 09:20")
    setup = build_autopilot(demo_site, "A", t, counts_path=tmp_path / "counts.jsonl",
                            clock_week=lambda: t)
    ap = setup.autopilot
    assert ap.route.nodes == setup.plan.chosen.nodes and setup.goal == "center"
    world = sim_world_for(setup, demo_site, t, seed=3, crowd=False)
    last = run(ap, SimIO(world), max_s=15)
    assert last.state == DRIVING and world.distance_m > 12 and "time limit" in last.reason
    # a walkway further on found blocked: closed for the run, and the new route avoids it
    ap.route.seg = 1
    edge = ap.route.edge
    new = ap.replan(np.array(setup.planner.graph.xy(edge[0])), edge)
    assert setup.planner.graph.g.edges[edge]["closed"]
    assert edge not in new.edges() and tuple(reversed(edge)) not in new.edges()
    assert new.nodes[0] == edge[0] and new.nodes[-1] == "center"
    # the only walkway out of the start blocked: there is no route, and it says where
    ap.route.seg = 0
    from campus_rover.planner import NoRouteError

    with pytest.raises(NoRouteError, match="closed"):
        ap.replan(np.array(setup.planner.graph.xy("eng")), ("eng", "j1"))


def test_counts_file_round_trip(tmp_path, demo_planner):
    from campus_rover.reliability import Count

    path = tmp_path / "c.jsonl"
    append_count(path, Count("eng", "mall_w", WeekTime.parse("Mon 09:20"), 4.0, 120.0))
    append_count(path, Count("eng", "mall_w", WeekTime.parse("Mon 09:21"), 2.0, 120.0))
    got = CrowdCounts.load(path)
    assert [c.people for c in got.counts] == [4.0, 2.0] and got.counts[0].u == "eng"


def test_week_time_from_the_clock(demo_site):
    when = dt.datetime(2026, 12, 14, 9, 20, 30)                    # a Monday
    wt = week_time_now(demo_site, when)
    assert str(wt) == "Mon 09:20" and wt.day == 0


def test_cli_drive_in_the_simulator(sites_dir, tmp_path, capsys):
    code = main(["--sites-dir", str(sites_dir), "drive", "--site", "demo_campus", "--route",
                 "B", "--sim", "--time", "Mon 11:10", "--max-s", "5",
                 "--log", str(tmp_path / "run.jsonl")])
    out = capsys.readouterr().out
    assert code == 2 and "simulator:" in out and "time limit" in out
    assert (tmp_path / "run.jsonl").read_text().count("\n") >= 40


# ---- the link and the cameras -------------------------------------------------------------------


def test_udp_link_gets_the_newest_good_status():
    pi = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    pi.bind(("127.0.0.1", 0))
    link = UdpLink(pi.getsockname(), ("127.0.0.1", 0))
    try:
        link.send(Command(1, 0, 0.5, 0.0).pack())
        assert Command.unpack(pi.recvfrom(64)[0]).speed == pytest.approx(0.5)
        to = ("127.0.0.1", link.port)
        pi.sendto(Status(5, 100, 0.4, 0.4, 50.0, 0, 0, 0, MOTORS_ON).pack(), to)
        pi.sendto(b"garbage", to)
        pi.sendto(Status(6, 200, 0.6, 0.6, 50.0, 0, 0, 0, MOTORS_ON).pack(), to)
        pi.sendto(Status(4, 150, 9.9, 9.9, 50.0, 0, 0, 0, MOTORS_ON).pack(), to)   # late
        got = None
        for _ in range(100):
            got = link.status() or got
            if got is not None and got.seq == 6:
                break
            time.sleep(0.005)
        assert got.seq == 6 and got.speed == pytest.approx(0.6)
        assert link.status() is None
    finally:
        link.close()
        pi.close()


class _FakeDetector:
    def __init__(self, boxes):
        self.boxes = boxes

    def __call__(self, img):
        return [Detection(b, 0.9, "person", "person") for b in self.boxes]


def test_camera_perception_puts_people_on_the_ground_in_the_odom_frame():
    cam = CameraSpec(height_m=0.7, hfov_deg=90, width=640, height=480, mount_x_m=0.5)
    box = (300.0, 200.0, 340.0, 300.0)                    # feet at (320, 300)
    per = CameraPerception(cam, _FakeDetector([box]))
    odom = Pose2D(10.0, 5.0, math.pi / 2)
    img = np.zeros((480, 640), np.uint8)
    per(Frame(0.0, img, None, odom))
    got = per(Frame(0.1, img, None, odom))
    rays = cam.view().unproject(np.array([[320.0, 300.0]]))
    xy, ok = cam.mount().rays_to_ground(rays)
    assert ok[0] and len(got.people) == 1
    assert got.people[0].xy == pytest.approx(tuple(odom.apply(xy[0])), abs=0.05)
    assert got.points.shape == (0, 3) and "detect" in got.timings


def test_stereo_points_skip_moving_things_and_land_in_the_rover_frame():
    cam = CameraSpec(profile="t265", hfov_deg=100, width=640, height=480, height_m=0.7,
                     mount_x_m=0.5)
    per = CameraPerception(cam, _FakeDetector([]), point_step=8)
    z = 3.0
    disp = np.full((480, 640), per.view.fx * per.pair.baseline_m / z, np.float32)
    pts = per.points(disp, np.zeros((480, 640), bool))
    assert pts[:, 0] == pytest.approx(0.5 + z, abs=0.01)          # a wall 3 m ahead
    assert pts[:, 2].min() < 0 < pts[:, 2].max()
    person = Detection((200.0, 100.0, 440.0, 470.0), 0.9, "person", "person")
    bench = Detection((0.0, 0.0, 100.0, 100.0), 0.9, "bench", "obstacle")
    masked = per.points(disp, per.mask(disp.shape, [person, bench]))
    assert 0 < len(masked) < len(pts) * 0.8
    assert len(per.points(disp, per.mask(disp.shape, [bench]))) == len(pts)
