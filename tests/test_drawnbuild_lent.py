"""A plan that draws no windows takes them from the photograph's style sheet."""

from types import SimpleNamespace

import pytest

from campus_rover.drawnbuild import glass_share, photo_windows, windows_missing
from campus_rover.style import Style


def plan(kind):
    ring = [(0, 0), (30, 0), (30, 12), (0, 12)]
    sides = [30, 12, 30, 12]
    runs = [[("wall", 0.0, s * 0.7, []), (kind, s * 0.7, float(s), [])] for s in sides]
    court = ring[::-1]                              # clockwise: a hole, never an outside wall
    glass = [[("glass", 0.0, float(s), [])] for s in (12, 30, 12, 30)]
    return {"floors": {0: SimpleNamespace(solid=[(ring, runs), (court, glass)])}}


def sheet(**kw):
    return Style(id="b", name="b", tier="A", **kw)


def test_only_a_plan_without_windows_borrows_them():
    assert glass_share(plan("wall")) == 0 and glass_share(plan("glass")) == pytest.approx(0.3)
    assert windows_missing(plan("wall"), sheet(windows="grid"))
    assert not windows_missing(plan("glass"), sheet(windows="grid"))
    assert not windows_missing(plan("wall"), sheet(windows="none"))     # a hall with no windows


@pytest.mark.parametrize("windows", ["grid", "slit", "ribbon", "curtain"])
def test_borrowed_windows_fill_wall_and_leave_doors_alone(windows):
    runs = [("wall", 0.0, 20.0, []), ("door", 20.0, 21.0, []), ("wall", 21.0, 22.0, [])]
    got = photo_windows(runs, sheet(windows=windows, bay_m=4.0, window_ratio=0.5))
    assert ("door", 20.0, 21.0, []) in got and got[-1] == ("wall", 21.0, 22.0, [])
    assert got[0][1] == 0.0
    assert all(a[2] == pytest.approx(b[1]) for a, b in zip(got[:-1], got[1:], strict=True))
    glass = [b - a for k, a, b, _ in got if k == "glass"]
    if windows == "grid":
        assert glass == pytest.approx([2.0] * 5)
    else:
        assert glass == pytest.approx([0.7] * 5 if windows == "slit" else [19.2])
