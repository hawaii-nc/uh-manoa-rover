"""Parked cars lie in their stalls: by the painted line, by the row, by the road, in that order."""

import math

import pytest
from shapely.geometry import box

from campus_rover.parking import BESIDE_M, parking


def turned(yaw: float) -> float:
    """A heading as a line: nose in or backed in is the same stall."""
    return round(math.degrees(yaw) % 180.0, 1) % 180.0


def never():
    raise AssertionError("the road was asked although something nearer answers")


def test_a_car_stands_between_the_painted_lines_nose_to_the_kerb():
    lot = box(0, 0, 30, 9)                                     # the aisle is y > 5
    lines = [([(x, 0.2), (x, 5.2)], "white") for x in (5.0, 7.5, 10.0)]
    x, y, yaw = parking(lines, lot)(6.25, 3.4, never)
    assert turned(yaw) == 90.0 and x == pytest.approx(6.25)
    assert y == pytest.approx(2.7)                             # slid along to the lines' middle
    assert math.sin(yaw) < 0                                   # the way out is behind it


def test_a_row_without_lines_says_how_its_stalls_lie():
    stalls = [(0.0, 0.0), (2.5, 0.0), (5.0, 0.0)]
    assert turned(parking([], None, stalls)(2.5, 0.0, never)[2]) == 90.0
    lines = [([(2.5 + BESIDE_M + 0.1, -2.5), (4.5, 2.5)], "white")]     # somebody else's line
    assert turned(parking(lines, None, stalls)(2.5, 0.0, never)[2]) == 90.0


def test_a_lone_stall_goes_by_the_road_whichever_way_keeps_it_off_the_walk():
    kerbside = box(-20, -1.1, 20, 1.1)
    assert turned(parking([], kerbside)(0.0, 0.0, lambda: math.pi / 2)[2]) == 0.0
    assert parking([], box(-1.2, -1.2, 1.2, 1.2))(0.0, 0.0, lambda: 0.0) is None


def test_off_the_survey_a_car_may_stand_but_never_on_a_walkway():
    """Inside a parking structure no pavement is mapped; on a walkway nobody parks."""
    far = box(100, 100, 200, 200)
    assert parking([], far)(0.0, 0.0, lambda: 0.3) is not None
    assert parking([], far, walked=lambda x, y: True)(0.0, 0.0, lambda: 0.3) is None
