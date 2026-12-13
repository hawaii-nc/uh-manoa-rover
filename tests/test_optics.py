"""The lens and sensor in front of the pinhole: distortion, its inverse, the sensor margin
a distorted corner needs, vignetting and noise. All offline and synthetic."""

import math

import numpy as np
import pytest

from campus_rover.optics import (
    LensSpec,
    add_noise,
    distortion_dict,
    focal_px,
    padded_sensor,
    source_maps,
    undistort_radius,
    vignette_gain,
    warp_bilinear,
    warp_nearest,
)


def _forward(r, k1, k2):
    return r * (1.0 + k1 * r**2 + k2 * r**4)


def test_the_inverse_distortion_really_inverts_the_forward_one():
    """The whole warp hangs off this. There is no closed form, and the series approximation
    people reach for instead drifts worst out at the corner, which is the one place the
    distortion is large enough to matter."""
    lens = LensSpec()
    r = np.linspace(0.0, 1.3, 400)
    back = undistort_radius(_forward(r, lens.k1, lens.k2), lens.k1, lens.k2)
    assert np.max(np.abs(back - r)) < 1e-9


def test_a_barrel_corner_needs_a_bigger_sensor_than_the_output():
    """Barrel distortion pulls the image in, so the distorted corner is fed by a ray that
    falls outside the pinhole frame. Render at the output size and the corners are invented
    from whatever the clamp happens to find at the edge."""
    pad = padded_sensor(640, 480, 90.0, LensSpec())
    assert pad["render_w"] > 640 and pad["render_h"] > 480
    assert pad["grew_by"] > 1.2
    assert pad["hfov_deg"] > 90.0
    # the margin is enough: every source coordinate lands inside the rendered frame
    for ss in (1, 2, 3):
        for sx, sy in source_maps(640, 480, 90.0, LensSpec(), pad, ss=ss):
            assert sx.min() >= 0 and sx.max() <= pad["render_w"] * ss
            assert sy.min() >= 0 and sy.max() <= pad["render_h"] * ss


def test_every_pass_is_framed_on_the_same_sensor():
    """The colour pass is drawn supersampled and the label passes are not. If the sensor
    size were worked out per supersample, rounding would put them a pixel apart and the
    labels would be framed a hair differently from the image they label -- a mislabelling
    along every edge in the frame, and nothing would look wrong."""
    a = padded_sensor(640, 480, 90.0, LensSpec())
    b = padded_sensor(640, 480, 90.0, LensSpec())
    assert (a["render_w"], a["render_h"], a["hfov_deg"]) == (b["render_w"], b["render_h"],
                                                             b["hfov_deg"])
    lens = LensSpec()
    one = source_maps(640, 480, 90.0, lens, a, ss=1)[1]
    two = source_maps(640, 480, 90.0, lens, a, ss=2)[1]
    # the same geometry, sampled twice as finely: the centres of the ss=2 quads agree
    mid = (two[0][0::2, 0::2] + two[0][1::2, 1::2]) / 2.0 / 2.0
    assert np.abs(mid - one[0]).max() < 0.01


def test_a_straight_line_bows_and_bows_symmetrically():
    """The point of the exercise. A line across the frame has to come out curved, the same
    amount each side, and curving towards the centre because the lens is barrel."""
    lens = LensSpec()
    pad = padded_sensor(640, 480, 90.0, lens)
    maps = source_maps(640, 480, 90.0, lens, pad, ss=1)
    src = np.zeros((pad["render_h"], pad["render_w"], 3), np.float32)
    src[int(pad["render_h"] * 0.25):int(pad["render_h"] * 0.25) + 2, :, :] = 255.0
    out = warp_bilinear(src, maps)[..., 1]

    def row_of(col):
        lit = np.nonzero(out[:, col] > 20)[0]
        assert lit.size, f"the line vanished at column {col}"
        return float(lit.mean())

    centre, left, right = row_of(320), row_of(0), row_of(639)
    assert left == pytest.approx(right, abs=0.6)          # symmetric about the axis
    assert left - centre > 10.0                           # and bowed, by pixels not noise
    assert row_of(160) > centre and row_of(160) < left    # monotone out from the centre


def test_an_ideal_lens_leaves_the_frame_exactly_alone():
    """The old perfect pinhole has to stay reachable: it is the fast path, and the demo
    site's tests run through it."""
    lens = LensSpec(k1=0.0, k2=0.0, vignette=0.0, chroma_px=0.0)
    assert lens.ideal
    pad = padded_sensor(64, 48, 90.0, lens)
    assert (pad["render_w"], pad["render_h"]) == (64, 48)
    assert pad["hfov_deg"] == pytest.approx(90.0)
    assert distortion_dict(lens) is None
    assert np.all(vignette_gain(64, 48, 90.0, lens) == 1.0)


def test_the_colours_are_sampled_at_different_radii():
    """Lateral chromatic aberration: red and blue come off the lens at slightly different
    radii, so an edge out towards the corner fringes. `chroma_px` is that separation
    measured in the finished image, which is where you would measure it on a photograph, so
    measure it there: put a hard edge through the warp and find each channel's crossing.
    """
    lens = LensSpec()
    pad = padded_sensor(640, 480, 90.0, lens)
    maps = source_maps(640, 480, 90.0, lens, pad, ss=1)
    red, green, blue = maps
    assert red[0][240, 320] == pytest.approx(green[0][240, 320], abs=0.01)   # nothing on axis

    # Put the edge where green reads it at output column 20 -- well out towards the corner,
    # where the fringe is largest and the measurement is not swamped by rounding.
    col = 20
    src = np.zeros((pad["render_h"], pad["render_w"], 3), np.float32)
    src[:, : int(round(green[0][240, col]))] = 255.0
    out = warp_bilinear(src, maps)

    def crossing(band):
        row = out[240, :, band]
        i = int(np.argmax(row < 127.5))
        lo, hi = row[i - 1], row[i]
        return (i - 1) + (lo - 127.5) / (lo - hi)      # sub-pixel, linear through the edge

    # separation grows with image radius: chroma_px is its value at the corner
    r_here = math.hypot(320.0 - col, 0.0)
    r_corner = math.hypot(320.0, 240.0)
    want = lens.chroma_px * r_here / r_corner
    spread = abs(crossing(2) - crossing(0))
    assert spread == pytest.approx(want, abs=0.1), (spread, want)
    # green sits between them, not exactly halfway: the distortion derivative differs a
    # little between the two radii, which is itself part of what a real lens does
    assert crossing(1) == pytest.approx((crossing(0) + crossing(2)) / 2, abs=0.2)


def test_a_label_is_never_interpolated():
    """The mean of class 3 and class 9 is not a class, and the mean of 1.2 m and 40 m is a
    depth at neither the railing nor the wall behind it. Every value out of a label warp has
    to be a value that was in it."""
    lens = LensSpec()
    pad = padded_sensor(64, 48, 90.0, lens)
    maps = source_maps(64, 48, 90.0, lens, pad, ss=1)
    rng = np.random.default_rng(0)
    ids = rng.choice([0, 3, 9, 17, 255], size=(pad["render_h"], pad["render_w"])).astype(np.uint16)
    out = warp_nearest(ids, maps)
    assert out.shape == (48, 64)
    assert set(np.unique(out)) <= set(np.unique(ids))
    assert out.dtype == ids.dtype


def test_a_three_channel_label_pass_keeps_its_channels():
    """The depth pass arrives as RGB and is decoded afterwards, so the warp has to carry all
    three bands through, not flatten them."""
    lens = LensSpec()
    pad = padded_sensor(32, 24, 90.0, lens)
    maps = source_maps(32, 24, 90.0, lens, pad, ss=1)
    src = np.zeros((pad["render_h"], pad["render_w"], 3), np.uint8)
    src[..., 0], src[..., 1], src[..., 2] = 10, 20, 30
    out = warp_nearest(src, maps)
    assert out.shape == (24, 32, 3)
    assert (out[..., 0] == 10).all() and (out[..., 2] == 30).all()


def test_the_corners_are_darker_than_the_middle_but_not_by_the_raw_law():
    """`cos**4` at this field of view takes 85 % of the light out of the corner, which is why
    every real module corrects most of it in firmware. Shipping the raw law would be as
    wrong as shipping none of it."""
    lens = LensSpec()
    g = vignette_gain(640, 480, 90.0, lens)
    assert g[240, 320] == pytest.approx(1.0, abs=1e-4)   # half a pixel off the axis
    assert 0.55 < g[0, 0] < 0.85, g[0, 0]
    raw = 1.0 / (1.0 + (320 / focal_px(640, 90.0)) ** 2 + (240 / focal_px(640, 90.0)) ** 2) ** 2
    assert g[0, 0] > raw * 2                              # nothing like the uncorrected law
    assert g[0, 0] < g[120, 160] < g[240, 320]            # and monotone out from the axis


def test_noise_grows_with_the_signal_instead_of_sitting_flat():
    """Read noise does not care about the signal and shot noise goes as its square root. One
    flat sigma, which is what this used to be, leaves the dark half of every frame too clean
    and the bright half too dirty -- and a rover drives in the dark half."""
    lens = LensSpec()
    rng = np.random.default_rng(3)
    dark = add_noise(np.full((400, 400, 3), 8.0, np.float32), lens, rng)
    bright = add_noise(np.full((400, 400, 3), 240.0, np.float32), lens, rng)
    s_dark, s_bright = float(dark.std()), float(bright.std())
    assert s_bright > s_dark * 1.2, (s_dark, s_bright)
    assert s_dark > lens.read_noise * 0.8                 # the floor is still there
    # and relative noise goes the other way: a shadow is the grainier part of the picture
    assert s_dark / 8.0 > s_bright / 240.0


def test_a_sensor_with_no_noise_is_left_untouched():
    quiet = LensSpec(read_noise=0.0, shot_noise=0.0)
    arr = np.full((4, 4, 3), 100.0, np.float32)
    assert np.array_equal(add_noise(arr, quiet, np.random.default_rng(0)), arr)
