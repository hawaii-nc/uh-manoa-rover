import math
import struct

import numpy as np
import pytest

from campus_rover.rover.link import (
    ENABLE,
    ESTOP,
    STOP,
    Command,
    Status,
    Watchdog,
    ackermann_angles,
)
from campus_rover.rover.local_plan import (
    LocalGrid,
    LocalParams,
    Person,
    Vehicle,
    _free_along,
    choose,
)
from campus_rover.rover.safety import (
    SafetyLimits,
    max_safe_speed,
    stopping_distance,
    supervise,
)

# ---- the vehicle --------------------------------------------------------------------------------


def test_vehicle_geometry_comes_from_the_v5_measurements():
    v = Vehicle.from_spec()
    assert math.degrees(v.max_steer_rad) == pytest.approx(30.81, abs=0.02)
    assert v.min_radius_m == pytest.approx(0.738, abs=0.002)    # inner horn stop binds
    assert v.half_width_m == pytest.approx(0.3414, abs=1e-3)
    assert (v.rear_overhang_m, v.front_reach_m) == pytest.approx((0.125, 0.565))
    xs, r = v.circles()
    assert xs == pytest.approx([-0.01, 0.22, 0.45]) and r == pytest.approx(0.360, abs=1e-3)
    # the defaults are the same rover
    d = Vehicle()
    assert d.max_steer_rad == pytest.approx(v.max_steer_rad, abs=1e-3)
    assert d.half_width_m == pytest.approx(v.half_width_m, abs=1e-3)
    assert SafetyLimits().max_steer_rad == pytest.approx(v.max_steer_rad, abs=1e-3)


def test_ackermann_wheel_angles_share_one_turn_centre():
    lim = Vehicle.from_spec().max_steer_rad
    left, right = ackermann_angles(lim)
    assert math.degrees(left) == pytest.approx(43.0, abs=0.05)   # the inner stop
    assert math.degrees(right) == pytest.approx(23.67, abs=0.05)
    assert ackermann_angles(-lim) == pytest.approx((-right, -left))
    assert ackermann_angles(0.0) == (0.0, 0.0)
    s = math.radians(15)
    a, b = ackermann_angles(s)
    r = 0.44 / math.tan(s)
    assert 0.44 / math.tan(a) == pytest.approx(r - 0.266)
    assert 0.44 / math.tan(b) == pytest.approx(r + 0.266)
    # asked past the stops, the wheels stop at them
    a, b = ackermann_angles(math.radians(60))
    assert math.degrees(a) == pytest.approx(43.0) and math.degrees(b) <= 26.5


# ---- the local planner --------------------------------------------------------------------------


def _block(grid, x0, x1, y0, y1):
    xs = np.arange(x0, x1, grid.res / 2)
    ys = np.arange(y0, y1, grid.res / 2)
    xy = np.stack(np.meshgrid(xs, ys, indexing="ij"), -1).reshape(-1, 2)
    i, j, ok = grid.index(xy)
    grid.blocked[i[ok], j[ok]] = True
    grid._clearance = None


def test_open_ground_goes_straight_at_cruise():
    d = choose(LocalGrid(), (5.0, 0.0))
    assert not d.blocked and d.speed == max(LocalParams().speeds)
    assert abs(d.curvature) < 1e-6 and d.free_m == math.inf
    assert d.path[-1, 0] > 1.5 and abs(d.path[-1, 1]) < 1e-9


def test_goal_to_the_left_turns_left():
    d = choose(LocalGrid(), (2.0, 2.0))
    assert d.curvature > 0 and d.steer_rad > 0


def test_a_wall_ahead_is_driven_around_and_its_distance_reported():
    grid = LocalGrid()
    _block(grid, 1.6, 1.8, -0.8, 0.8)
    d = choose(grid, (5.0, 0.0))
    assert not d.blocked and abs(d.curvature) > 0
    clear = grid.clearance()
    fp_ok = True
    for x, y, th in d.path:
        for cx in Vehicle().circles()[0]:
            i, j, ok = grid.index(np.array([x + cx * math.cos(th), y + cx * math.sin(th)]))
            fp_ok &= (not ok) or clear[i, j] >= Vehicle().circles()[1]
    assert fp_ok
    free = _free_along(grid, Vehicle(), 0.0)
    assert 0.6 < free < 0.9                      # 1.6 m wall - 0.81 m to the front of the disc


def test_boxed_in_stops_and_says_so():
    grid = LocalGrid()
    xy = np.stack(np.meshgrid(np.arange(-2, 10, 0.05), np.arange(-6, 6, 0.05), indexing="ij"),
                  -1).reshape(-1, 2)
    r = np.hypot(xy[:, 0] - 0.2, xy[:, 1])
    ring = xy[(r > 1.0) & (r < 1.2)]
    i, j, ok = grid.index(ring)
    grid.blocked[i[ok], j[ok]] = True
    d = choose(grid, (5.0, 0.0), v_now=0.0)
    assert d.blocked and d.speed == 0.0 and "runs into" in d.reason


def test_people_are_given_room():
    alone = choose(LocalGrid(), (5.0, 0.0))
    d = choose(LocalGrid(), (5.0, 0.0), [Person((2.0, 0.0))])
    assert abs(d.curvature) > abs(alone.curvature)
    xs, r = Vehicle().circles()
    for x, y, th in d.path:                      # the whole arc, not only the hard horizon
        gaps = [math.hypot(x + c * math.cos(th) - 2.0, y + c * math.sin(th)) - r for c in xs]
        assert min(gaps) >= LocalParams().personal_m
    # someone crossing well ahead does not make the rover swerve
    d = choose(LocalGrid(), (5.0, 0.0), [Person((3.0, 2.0), (0.0, -1.2))])
    assert abs(d.curvature) < 1e-6 and d.speed == 1.2
    # someone right in front of the rover: no arc keeps the personal distance, so it waits
    d = choose(LocalGrid(), (5.0, 0.0), [Person((1.0, 0.0))])
    assert d.blocked and "person" in d.reason


def test_stereo_points_block_a_curb_but_not_a_ramp():
    xs, ys = np.meshgrid(np.arange(0.0, 4.0, 0.04), np.arange(-1.0, 1.0, 0.04), indexing="ij")
    xs, ys = xs.ravel(), ys.ravel()

    def grid_for(z, extra=None):
        pts = np.stack([xs, ys, z], 1)
        if extra is not None:
            pts = np.vstack([pts, extra])
        g = LocalGrid()
        g.mark_points(pts)
        return g

    def blocked(g, x, y=0.0):
        i, j, _ = g.index(np.array([x, y]))
        return bool(g.blocked[i, j])

    curb = grid_for(np.where(xs >= 2.0, 0.15, 0.0))      # a 15 cm curb at x = 2 m
    assert blocked(curb, 2.05) and not blocked(curb, 1.0) and not blocked(curb, 2.6)
    ramp = grid_for(np.clip(xs - 1.0, 0, None) * 0.083)  # a 1:12 ramp (8.3 %)
    assert not ramp.blocked.any()
    wall_far = grid_for(np.zeros_like(xs), np.array([[4.5, 0.0, 1.0]]))  # beyond stereo range
    assert not wall_far.blocked.any()
    sign = grid_for(np.zeros_like(xs), np.array([[1.5, 0.0, 2.2]]))      # overhead, clear
    assert not sign.blocked.any()


def test_ground_labels_block_and_cost():
    g = LocalGrid()
    g.mark_ground(np.array([[1.0, 0.0], [1.5, 0.5], [50.0, 0.0]]), np.array([0, 1, 0]))
    i, j, _ = g.index(np.array([[1.0, 0.0], [1.5, 0.5]]))
    assert g.blocked[i[0], j[0]] and not g.blocked[i[1], j[1]]
    assert g.cost[i[1], j[1]] == pytest.approx(0.6)
    assert g.blocked.sum() == 1                          # the far point is off the grid
    assert g.clearance()[i[0], j[0]] == 0.0


# ---- the safety supervisor ----------------------------------------------------------------------


def test_stopping_distance_and_safe_speed_agree():
    lim = SafetyLimits()
    assert stopping_distance(1.2, lim) == pytest.approx(0.36 + 1.44 + 0.3)
    for free in (0.5, 1.0, 2.1, 4.0):
        assert stopping_distance(max_safe_speed(free, lim), lim) == pytest.approx(free)
    assert max_safe_speed(0.2, lim) == 0.0
    assert max_safe_speed(2.1, lim) == pytest.approx(1.2)


def test_supervisor_limits():
    ok = supervise(1.0, 0.1, math.inf, math.inf, 0.05)
    assert (ok.speed, ok.steer_rad, ok.limited) == (1.0, 0.1, False)
    assert supervise(1.0, 0.1, math.inf, math.inf, 0.5).speed == 0.0       # stale
    assert supervise(2.0, 0.0, math.inf, math.inf, 0.0).speed == 1.2       # cruise
    near = supervise(1.2, 0.0, math.inf, 1.5, 0.0)
    assert near.speed == 0.6 and "person" in near.reasons[0]
    short = supervise(1.2, 0.0, 1.0, math.inf, 0.0)
    assert short.speed == pytest.approx(max_safe_speed(1.0, SafetyLimits()))
    assert supervise(1.0, 0.0, 0.25, math.inf, 0.0).speed == 0.0
    back = supervise(-0.5, 0.0, math.inf, math.inf, 0.0)
    assert back.speed == 0.0 and back.reasons == ["reverse not allowed"]
    turn = supervise(0.5, 1.0, math.inf, math.inf, 0.0)
    assert turn.steer_rad == pytest.approx(SafetyLimits().max_steer_rad)
    assert "steering stop" in turn.reasons


# ---- the link -----------------------------------------------------------------------------------


def test_packets_round_trip_and_reject_damage():
    c = Command(7, 1234, 0.8, -0.2, ENABLE, session=99)
    data = c.pack()
    back = Command.unpack(data)
    assert back.seq == 7 and back.session == 99 and back.flags == ENABLE
    assert back.speed == pytest.approx(0.8) and back.steer_rad == pytest.approx(-0.2)
    bad = bytearray(data)
    bad[14] ^= 0x01
    assert Command.unpack(bytes(bad)) is None
    assert Command.unpack(data[:-1]) is None
    assert Command.unpack(Command(1, 0, float("nan"), 0.0).pack()) is None
    s = Status(3, 10, 0.5, 0.7, 50.1, 0.01, -2.0, 0.1, ESTOP)
    got = Status.unpack(s.pack())
    assert got.flags & ESTOP and got.speed == pytest.approx(0.6)
    assert Command.unpack(s.pack()) is None and Status.unpack(data) is None
    assert Status.unpack(Status(3, 10, float("inf"), 0, 0, 0, 0, 0, 0).pack()) is None
    assert struct.calcsize("<4sIIIffB") + 4 == len(data)


def test_watchdog_obeys_only_fresh_newer_commands():
    w = Watchdog()
    assert w.command(0.0) == (0.0, 0.0, True)                  # nothing heard yet
    assert w.feed(Command(10, 0, 1.0, 0.1).pack(), 0.00)
    assert w.command(0.10) == (pytest.approx(1.0), pytest.approx(0.1), False)
    assert not w.feed(Command(10, 0, 1.0, 0.1).pack(), 0.05)   # repeat
    assert not w.feed(Command(9, 0, 2.0, 0.1).pack(), 0.05)    # late, out of order
    assert w.command(0.30) == (0.0, 0.0, True)                 # 0.3 s quiet: stop
    assert w.feed(Command(11, 0, 0.5, 0.0, ENABLE | STOP).pack(), 0.31)
    assert w.command(0.32)[0] == 0.0
    assert w.feed(Command(12, 0, 0.5, 0.0, 0).pack(), 0.33)    # not enabled
    assert w.command(0.34)[0] == 0.0


def test_sequence_wraps_and_a_restarted_jetson_is_heard():
    w = Watchdog()
    assert w.feed(Command(2**32 - 1, 0, 0.3, 0.0, session=1).pack(), 0.0)
    assert w.feed(Command(0, 0, 0.3, 0.0, session=1).pack(), 0.05)      # wrapped
    # a second sender while the first is still talking is refused ...
    assert not w.feed(Command(0, 0, 1.0, 0.0, session=2).pack(), 0.10)
    assert w.command(0.12)[0] == pytest.approx(0.3)
    # ... but after a restart (the old session quiet past the timeout) the new one takes over
    assert w.feed(Command(0, 0, 0.4, 0.0, session=2).pack(), 0.40)
    assert w.command(0.41)[0] == pytest.approx(0.4)
    assert not w.feed(Command(5, 0, 1.0, 0.0, session=1).pack(), 0.42)
