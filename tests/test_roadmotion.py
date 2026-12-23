"""Cars that drive the mapped roads, on a small made-up crossroads."""

import math
from types import SimpleNamespace

import numpy as np
import pytest

shapely = pytest.importorskip("shapely")
pytest.importorskip("networkx")

from campus_rover import roadmotion as rm  # noqa: E402

BBOX = (-200.0, -200.0, 200.0, 200.0)


def road(coords, cls="residential", **more):
    return {"coords": coords, "class": cls, "subclass": None, "name": None, **more}


ROADS = [road([(-200, 0), (200, 0)]), road([(0, -200), (0, 200)], "service")]
PAVEMENT = shapely.union_all([shapely.LineString(r["coords"]).buffer(4.0) for r in ROADS])
CROSSINGS = [{"a": (60, -4), "b": (60, 4), "tier": "marked"},
             {"a": (-4, 70), "b": (4, 70), "tier": "marked"}]


def ground(x, y):
    return 0.01 * x


def plan(**more):
    args = dict(count=8, stops=(), parked=())
    args.update(more)
    return rm.plan(ROADS, CROSSINGS, ground, PAVEMENT, BBOX, np.random.default_rng(3), **args)


@pytest.fixture(scope="module")
def tracks():
    return plan()


def poses(tracks, clock):
    """(track, xy, yaw, speed) of every car on the road at a clock time."""
    for tr in tracks:
        phase = (clock + tr["at"]) % tr["loop"]
        if phase <= tr["t"][-1]:
            xy, yaw, v = rm.sample(tr, np.array([phase]))
            yield tr, xy[0], float(yaw[0]), float(v[0])


def test_the_same_dice_give_the_same_traffic(tracks):
    assert plan() == tracks


def test_cars_come_and_go_at_the_edge(tracks):
    assert tracks
    for tr in tracks:
        assert all(b > a for a, b in zip(tr["t"], tr["t"][1:], strict=False))
        for x, y, _ in (tr["pts"][0], tr["pts"][-1]):
            assert max(abs(x), abs(y)) > 180


def test_as_many_on_the_road_as_asked(tracks):
    on = [len(list(poses(tracks, c))) for c in np.arange(0, rm.LOOP_S, 2.0)]
    assert max(on) <= 8
    assert np.mean(on) > 7.3


def test_keeps_right_and_on_the_pavement(tracks):
    paved = PAVEMENT.buffer(0.1)
    for tr in tracks:
        for x, y, _ in tr["pts"]:
            if max(abs(x), abs(y)) < 30:          # the turn itself
                continue
            off = y if abs(x) > abs(y) else x
            assert 1.0 < abs(off) < 2.0
    for clock in np.arange(0, rm.LOOP_S, 1.0):
        for _, (x, y), yaw, _ in poses(tracks, clock):
            assert paved.covers(rm.footprint(x, y, yaw, 4.8, 1.9))
            if max(abs(x), abs(y)) > 30:
                right = x * math.sin(yaw) - y * math.cos(yaw)   # of the centreline, going
                assert right > 0.5


def test_no_two_cars_ever_touch(tracks):
    for clock in np.arange(0, rm.LOOP_S, 0.5):
        cars = [rm.footprint(x, y, yaw, 4.3, 1.8) for _, (x, y), yaw, _ in poses(tracks, clock)]
        for i, a in enumerate(cars):
            assert not any(a.intersects(b) for b in cars[i + 1:]), clock


def test_speeds_stay_within_the_limits(tracks):
    for tr in tracks:
        p, t = np.array(tr["pts"]), np.array(tr["t"])
        v = np.hypot(*np.diff(p[:, :2], axis=0).T) / np.diff(t)
        assert v.max() <= rm.PUBLIC_MPH * rm.MPH + 0.1
        assert tr["pts"][0][2] == pytest.approx(0.01 * p[0, 0])


def test_slows_at_a_crossing(tracks):
    seen = 0
    for tr in tracks:
        for clock in np.arange(0, rm.LOOP_S, 0.25):
            for _, (x, y), _, v in poses([tr], clock):
                if abs(x - 60) < 1 and abs(y) < 3:
                    seen += 1
                    assert v < rm.CROSS_MS + 0.5
    assert seen


def test_a_one_way_road_is_driven_one_way():
    roads = [road([(-200, 0), (200, 0)], oneway="forward")]
    tracks = rm.plan(roads, [], ground, None, BBOX, np.random.default_rng(1), count=3)
    assert tracks and all(tr["pts"][-1][0] > tr["pts"][0][0] for tr in tracks)


def test_nobody_drives_through_a_parked_car():
    parked = [rm.footprint(100, -1.5, 0.0), rm.footprint(100, 1.5, 0.0)]
    tracks = plan(parked=parked)
    assert tracks
    there = shapely.union_all(parked)
    for clock in np.arange(0, rm.LOOP_S, 0.5):
        for _, (x, y), yaw, _ in poses(tracks, clock):
            assert not rm.footprint(x, y, yaw, 4.8, 1.9).intersects(there)


def test_a_bus_waits_at_its_stop():
    tracks = plan(stops=[{"xy": (100.0, -5.0), "kind": "bus"}])
    buses = [t for t in tracks if t["kind"] == "bus"]
    assert buses
    for tr in buses:
        waits = [(b - a, p) for a, b, p, q in zip(tr["t"], tr["t"][1:], tr["pts"],
                                                  tr["pts"][1:], strict=False) if p == q]
        long, at = max(waits)
        assert long >= rm.DWELL_S - 0.1 and math.dist(at[:2], (100, -1.5)) < 2


def test_wheels_are_apart_from_bodies(tracks):
    scene, table = rm.models(np.random.default_rng(0))
    groups = {key[0].rsplit("/", 1)[1] for key in scene.parts}
    assert groups == set(table) | {"wl", "wr"}
    for (group, cls, _), mesh in scene.parts.items():
        assert cls == "car"
        verts, _ = mesh.arrays()
        if group.endswith(("wl", "wr")):
            assert np.abs(verts[:, [0, 2]]).max() <= rm.WHEEL_R + 1e-6
    assert all(len(table[k]["axles"]) == 2 for k in table)
    page = rm.for_page(tracks, SimpleNamespace(ox=10.0, oy=20.0, oz=1.0))
    x, y, z = tracks[0]["pts"][0]
    assert page[0]["pts"][0] == [round(x - 10, 2), round(z - 1, 2), round(20 - y, 2)]


def test_the_cart_is_its_size_and_faces_outward():
    asset = rm.cart_model((0.8, 0.8, 0.78))
    verts = np.vstack([p.verts for p in asset.prims])
    size = verts.max(axis=0) - verts.min(axis=0)
    assert size == pytest.approx((2.4, 1.2, 1.8), abs=0.03)
    assert verts[:, 2].min() == pytest.approx(0.0, abs=1e-6)
    from campus_rover.meshkit import Scene

    parts = rm.vehicles._Parts()
    rm._bar(parts, "dark", (0, 0, 0), (1, 0, 1), 0.1)        # "dark" sorts before "lamp"
    rm._box(parts, "lamp", 0, 1, 0, 2, 0, 3)
    for prim, volume in zip(parts.primitives((0, 0, 0)), (0.04 * math.sqrt(2), 6.0),
                            strict=True):
        t = prim.verts[prim.faces]
        signed = np.einsum("ij,ij->i", t[:, 0], np.cross(t[:, 1], t[:, 2])).sum() / 6
        assert signed == pytest.approx(volume, rel=0.01)     # outward: positive
    scene = Scene()
    rm.add_cart_model(scene, "g", 10, 20, 1, math.pi / 2, (0.8, 0.8, 0.78))
    turned = np.vstack([m.arrays()[0] for m in scene.parts.values()])
    assert np.ptp(turned[:, 1]) == pytest.approx(2.4, abs=0.03)


def test_a_wheel_is_closed_on_its_inner_side():
    for asset, inward in zip(rm._wheel_assets(), (-1, 1), strict=True):
        t = np.vstack([p.verts[p.faces] for p in asset.prims])
        normal = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
        cap = (np.abs(t[:, :, 1] - inward * 0.215) < 1e-6).all(axis=1)
        assert cap.sum() >= 20 and (normal[cap][:, 1] * inward > 0).all()


def test_a_raised_crosswalk_is_road_but_a_pavement_alongside_is_not():
    box = shapely.box
    features = [(box(-200, -4, 40, 4), "road", None), (box(46, -4, 200, 4), "road", None),
                (box(40, -6, 46, 6), "walkway", None), (box(-200, 4, 40, 7), "walkway", None)]
    paved = rm.road_surface(features, ROADS[:1])
    assert paved.covers(shapely.LineString([(30, 0), (60, 0)]))
    assert not paved.covers(shapely.Point(0, 5.5))


def test_a_car_moves_over_for_a_notch_in_the_road():
    notch = PAVEMENT.difference(shapely.box(-90, -4, -82, -2.2))     # in the eastbound lane
    tracks = rm.plan(ROADS[:1], [], ground, notch, BBOX, np.random.default_rng(3), count=2)
    assert any(tr["pts"][-1][0] > tr["pts"][0][0] for tr in tracks)
    for clock in np.arange(0, rm.LOOP_S, 0.5):
        for _, (x, y), yaw, _ in poses(tracks, clock):
            assert notch.buffer(0.1).covers(rm.footprint(x, y, yaw, 4.8, 1.9))


def test_no_vehicle_corner_is_left_without_a_normal():
    from campus_rover.world import gltf_normals

    scene, _ = rm.models(np.random.default_rng(0))
    for key, mesh in scene.parts.items():
        normals = gltf_normals(*mesh.arrays())
        assert np.linalg.norm(normals, axis=1).min() > 0.5, key


def test_no_corner_of_a_car_faces_nowhere():
    """The lining of a wheel arch has a front and a back in one place. Welded together their
    directions cancelled, and such a corner is lit at random: specks round every parked wheel."""
    from campus_rover import vehicles

    for kind in ("sedan", "suv", "pickup"):
        for part in vehicles.build(kind).prims:
            v, f = np.asarray(part.verts), np.asarray(part.faces)
            across = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
            total, size = np.zeros_like(v), np.zeros(len(v))
            for corner in range(3):
                np.add.at(total, f[:, corner], across)
                np.add.at(size, f[:, corner], np.linalg.norm(across, axis=1))
            used = size > 0
            assert (np.linalg.norm(total, axis=1)[used] > 1e-3 * size[used]).all(), kind
