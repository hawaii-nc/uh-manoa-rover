"""Which wall of a building the survey puts the walking surface behind."""

from __future__ import annotations

import numpy as np
from shapely.geometry import Polygon

from campus_rover.openground import faces_from_survey, mask_reader, wall_faces


def square(size: float = 40.0) -> Polygon:
    return Polygon([(0, 0), (size, 0), (size, size), (0, size)])


def test_a_walkway_along_one_wall_names_that_wall_and_no_other():
    # surveyed surface in a 4 m band just inside the west wall
    def inside(x, y):
        return x <= 4.0

    shares = wall_faces(square(), inside)
    assert shares["w"] == 1.0
    assert faces_from_survey(square(), inside) == ["w"]
    assert set(shares) == {"n", "s", "e", "w"}
    assert shares["n"] <= 0.2 and shares["s"] <= 0.2 and shares["e"] == 0.0


def test_a_wall_the_survey_barely_touches_is_not_a_face():
    # 8 m of walking surface behind a 40 m wall: a door mat, not a portico
    def inside(x, y):
        return y <= 4.0 and 16.0 <= x <= 24.0

    shares = wall_faces(square(), inside)
    assert 0.1 <= shares["s"] <= 0.3
    assert faces_from_survey(square(), inside) == []


def test_the_ring_round_a_court_names_every_wall_and_a_portico_names_one():
    # Bachman's failure mode in miniature: a corridor ring touches all four walls, so the
    # survey alone would open the lot. It is the share threshold that has to carry this,
    # and a ring really does score on every face -- which is why the depth bound exists.
    def ring(x, y):
        return min(x, y, 40 - x, 40 - y) <= 4.0

    assert set(faces_from_survey(square(), ring)) == {"n", "s", "e", "w"}

    def portico(x, y):
        return x <= 5.0

    assert faces_from_survey(square(), portico) == ["w"]


def test_a_mask_is_read_in_the_raster_s_own_frame():
    mask = np.zeros((10, 10), bool)
    mask[0:2, :] = True            # row 0 is the south edge
    inside = mask_reader(mask, x0=100.0, y0=200.0, res=1.0)
    assert inside(105.0, 200.5) is True
    assert inside(105.0, 208.5) is False
    assert inside(5.0, 200.5) is False      # off the raster


def test_a_chamfer_is_not_a_face():
    # a 2 m corner cut should not become a "nw" face of its own
    poly = Polygon([(0, 0), (40, 0), (40, 40), (2, 40), (0, 38)])

    def inside(x, y):
        return True

    assert "nw" not in wall_faces(poly, inside)


def test_the_faces_come_back_strongest_first():
    def inside(x, y):
        return x <= 4.0 or (y <= 4.0 and x <= 30.0)

    assert faces_from_survey(square(), inside) == ["w", "s"]
