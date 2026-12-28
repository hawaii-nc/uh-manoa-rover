import numpy as np
import pytest

from campus_rover import vehicles


@pytest.mark.parametrize("kind", sorted(vehicles.SHAPES))
def test_a_car_stays_within_its_triangles_and_six_materials(kind):
    near, far = vehicles.build(kind, "red"), vehicles.build(kind, "red", lod=1)
    assert near.triangles <= 4500 and far.triangles <= 700
    assert len(near.prims) <= 6 and len(far.prims) <= 6
    # the same materials far off, so that swapping one for the other is not noticed
    def looks(car):
        return {(p.color, p.roughness, p.metallic) for p in car.prims}

    assert looks(near) == looks(far)
    assert np.allclose(near.size, far.size, atol=0.1)


@pytest.mark.parametrize("kind", sorted(vehicles.SHAPES))
def test_a_car_keeps_hard_edges_sharp(kind):
    """The page averages the triangles that share a vertex: none may turn far from another."""
    for part in vehicles.build(kind).prims:
        t = part.verts[part.faces]
        n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
        first: dict[int, np.ndarray] = {}
        for face, normal in zip(part.faces, n, strict=True):
            for vertex in face:
                assert first.setdefault(int(vertex), normal) @ normal > 0.17     # < 80 degrees


@pytest.mark.parametrize("paint", sorted(vehicles.MOPED_PAINTS))
def test_a_moped_is_light_and_stands_on_its_wheels(paint):
    for crate in (False, True):
        bike = vehicles.moped(paint, crate)
        v = np.vstack([p.verts for p in bike.prims])
        assert bike.triangles <= 1600
        assert abs(v[:, 2].min()) < 0.01 and 1.6 < np.ptp(v[:, 0]) < 1.9
