"""How benches, bins and machines are turned."""

import math

import pytest
from shapely.geometry import box

from campus_rover import agents, headings
from campus_rover.meshkit import Scene
from campus_rover.rigs import RIDERS


def _near(a, b):
    return abs((a - b + math.pi) % (2 * math.pi) - math.pi) < 0.02


def test_a_thing_near_a_wall_has_its_back_to_it():
    facing = headings.Facing([box(0, 0, 20, 10)], [box(-5, -8, 25, 0)])
    assert _near(facing(8, -1.0), -math.pi / 2)
    assert _near(facing(8, -0.0 + 0.4), -math.pi / 2)       # mapped a little inside its line


def test_on_a_walk_it_looks_across_and_beside_one_onto_it():
    # two surveyed pieces with a seam between them: the seam is no edge
    facing = headings.Facing([], [box(0, 0, 10, 4), box(10, 0, 20, 4)])
    assert _near(facing(10.0, 0.5), math.pi / 2) and _near(facing(10.0, 3.5), -math.pi / 2)
    assert _near(facing(6, -3), math.pi / 2)


def test_with_nothing_near_there_is_no_heading():
    assert headings.Facing()(0, 0) is None
    assert headings.Facing([box(0, 0, 5, 5)])(300, 300) is None


@pytest.mark.parametrize("act", ["ride", "skate"])
def test_nobody_rides_in_a_skirt_and_heels(act):
    assert not RIDERS & {f"female_adult_{n:02d}" for n in (2, 4, 10, 15)}
    assert len(RIDERS) >= 8 and agents.RIDERS is RIDERS


def test_a_mailbox_is_a_model_and_not_a_box():
    from campus_rover.streetkit import mailbox

    made = mailbox()
    assert made.cls == "mailbox" and len(made.prims) >= 3
    s = Scene()
    s.place(made, "props", 0, 0, 0, 0.0)
    assert s.instances[0].asset == made.name
