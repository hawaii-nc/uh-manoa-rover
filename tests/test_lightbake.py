"""Bounced light worked out ahead of time for the page."""

import numpy as np
import pytest
from shapely.geometry import LineString

from campus_rover import lightbake
from campus_rover.meshkit import Scene


def test_the_sun_stands_where_the_page_puts_it():
    noon, morning = lightbake.sun_direction(12.5), lightbake.sun_direction(8.0)
    assert np.degrees(np.arcsin(noon[2])) == pytest.approx(68.5, abs=1.5)      # equinox, 21.3 N
    assert morning[0] > 0.7 and lightbake.sun_direction(16.5)[0] < -0.7        # east, then west


def test_shade_red_walls_and_open_ground():
    pytest.importorskip("embreex")
    scene = Scene()
    ground = scene.mesh("ground", "walkway", scene.material("g", (0.36, 0.36, 0.34)))
    ground.quad((-60, -60, 0), (60, -60, 0), (60, 60, 0), (-60, 60, 0))
    scene.mesh("buildings/a", "building", scene.material("red", (0.6, 0.1, 0.1))).box(
        (0, 20, 0), (60, 10, 12))
    scene.mesh("buildings/b", "building", scene.material("grey", (0.5, 0.5, 0.5))).box(
        (0, -20, 3), (40, 16, 0.3))
    meta, data = lightbake.bake(scene, LineString([(-20, 0), (20, 0)]),
                                lambda x, y: np.zeros(np.shape(x)), hours=(12.0,), reach=30)
    nx, ny, nz = meta["nx"], meta["ny"], meta["nz"]
    assert len(data) == nx * nz * 3 + nx * ny * nz * 8
    raw = np.frombuffer(data, np.uint8)[nx * nz * 3:].reshape(2, ny, nz, nx, 4) / 255

    def at(x, y, layer):
        i, j = round((x - meta["x0"]) / meta["step"]), round((-y - meta["z0"]) / meta["step"])
        sky, bounce = raw[0, layer, j, i], raw[1, layer, j, i]
        return sky[0] + 2 * (sky[2] - 0.5), bounce[:3] ** 2 * meta["bounce_max"]

    open_sky, open_light = at(-20, 0, 1)
    wall_sky, wall_light = at(0, 12.5, 2)
    roofed, roofed_light = at(0, -20, 2)
    assert open_sky > 0.85 and wall_sky < open_sky - 0.1 and roofed < 0.3
    assert wall_light[0] / wall_light[1] > open_light[0] / open_light[1] + 0.2   # its red
    assert roofed_light.mean() < 0.5 * open_light.mean()
    assert meta["shut_in"] > 0                      # points inside the red block are filled in


def test_a_closed_rooms_dark_does_not_show_on_its_wall_outside():
    """Its walls face inward, so no ray meets a back: only that none gets out tells it is shut."""
    pytest.importorskip("embreex")
    scene = Scene()
    ground = scene.mesh("ground", "walkway", scene.material("g", (0.36, 0.36, 0.34)))
    ground.quad((-60, -60, 0), (60, -60, 0), (60, 60, 0), (-60, 60, 0))
    room = scene.mesh("buildings/a", "building", scene.material("w", (0.6, 0.6, 0.6)))
    a, b, c, d = (-4, 6), (4, 6), (4, 14), (-4, 14)
    for (px, py), (qx, qy) in ((b, a), (c, b), (d, c), (a, d)):          # seen from inside
        room.quad((px, py, 0), (qx, qy, 0), (qx, qy, 4), (px, py, 4))
    room.quad((*a, 4), (*d, 4), (*c, 4), (*b, 4))
    rays = lightbake.Rays(*lightbake.surfaces(scene, LineString([(-20, 0), (20, 0)]), 80),
                          lightbake.domes(scene, LineString([(-20, 0), (20, 0)]), 40))
    sky, _, inside = lightbake.gather(rays, np.array([(0.0, 10, 2), (0.0, 0, 2)]),
                                      [lightbake.sun_direction(12.0)])
    assert inside[0] == 1.0 and sky[0, 0] == 0
    assert inside[1] < 0.2 and sky[1, 0] > 0.3


def test_a_room_with_a_gap_is_walled_off_and_the_back_of_a_covered_walk_is_not():
    pytest.importorskip("embreex")
    scene = Scene()
    ground = scene.mesh("ground", "walkway", scene.material("g", (0.36, 0.36, 0.34)))
    ground.quad((-60, -60, 0), (60, -60, 0), (60, 60, 0), (-60, 60, 0))
    house = scene.mesh("buildings/a", "building", scene.material("w", (0.6, 0.6, 0.6)))
    for at, size in (((0, 1.1, 0), (18, 0.2, 4)), ((9, 5, 0), (0.2, 8, 4)),
                     ((-9, 5, 0), (0.2, 8, 4)), ((-1, 9, 0), (16, 0.2, 4)),      # a gap at the back
                     ((0, 5, 4), (18.4, 8.4, 0.2)),
                     ((0, -6, 4), (18, 6, 0.2)), ((0, -9, 0), (18, 0.2, 4))):
        house.box(at, size)                              # and a covered walk, open to y = 0
    line = LineString([(-20, 0), (20, 0)])
    rays = lightbake.Rays(*lightbake.surfaces(scene, line, 80), lightbake.domes(scene, line, 40))
    ys, xs = np.array([5.0, 2.5, 0.0, -2.5, -5.0, -7.5]), np.arange(-2.5, 3, 2.5)
    j, i = (v.ravel() for v in np.meshgrid(range(6), range(3), indexing="ij"))
    points = np.c_[xs[i], ys[j], np.full(len(i), 2.0)]
    at = (np.zeros(len(i), int), j, i)
    sky, _, inside = lightbake.gather(rays, points, [lightbake.sun_direction(12.0)])
    off = lightbake.walled_off(rays, points, at, (1, 6, 3), sky[:, 0], inside < 0.2)
    room = slice(3, 6)                                   # against the front wall, inside
    assert (inside[room] < 0.2).any() and (off[room] | (inside[room] >= 0.2)).all()
    assert not off.reshape(6, 3)[2:].any()               # the open, and all of the covered walk
