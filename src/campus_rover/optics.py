"""The camera between the world and the image: a lens and a sensor, not a pinhole.

The dataset's frames were a perfect pinhole -- straight lines dead straight to the corner,
even brightness across the frame, one colour per ray, and the same Gaussian noise on a black
pixel as on a white one. No camera does any of that, and the gap is one of the better
documented ways a policy trained in simulation fails on hardware: it learns to read a world
whose geometry and shading are cleaner than anything its own camera will hand it.

So the frame now goes through a lens and a sensor:

- **Radial distortion**, the OpenCV Brown-Conrady model. Recorded in the intrinsics with the
  usual coefficient names, so `cv2.undistort` with those exact numbers undoes it. A frame is
  rendered on a larger sensor at the same focal length and then warped down, because a barrel
  -distorted corner is fed by a ray that falls outside the pinhole frame: without the margin
  the corners would be invented. `padded_sensor` works out how much margin the coefficients
  need rather than guessing one.
- **Lateral chromatic aberration**: red and blue sampled at slightly different radii, so an
  edge near the corner fringes. The three channels are warped separately.
- **Vignetting**: `cos**4` is the natural falloff of an off-axis ray, and at this field of
  view it is brutal -- 85 % down at the corner -- which is why every real camera corrects
  most of it. `vignette` is the share of that law left uncorrected.
- **Noise with a floor and a slope**: read noise does not care about the signal and shot
  noise goes as its square root, so a shadow is noisier in relative terms than a highlight.
  One flat sigma makes the dark half of the frame too clean and the bright half too dirty.

EVERY NUMBER IN `LensSpec` IS A PLACEHOLDER. They are plausible for a cheap wide-angle
module, not measurements of the rover's camera, which nobody has pointed at a chart yet.
`placeholder` stays True until they are measured, it is written into every frame's metadata
and into the dataset README, and the same warning as `camera.yaml` applies: a model trained
on these expects a lens that does not exist. Measuring them is a chequerboard, twenty
photographs and one call to `cv2.calibrateCamera`.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass

import numpy as np


@dataclass
class LensSpec:
    """The lens and sensor in front of the pinhole. PLACEHOLDERS until measured."""

    # Brown-Conrady radial terms, in the OpenCV sense: undistorted -> distorted, on
    # normalised coordinates. Negative k1 is barrel, which is what a wide module does.
    k1: float = -0.28
    k2: float = 0.09
    # The share of the cos**4 off-axis falloff left uncorrected. 0 is a perfectly shaded
    # frame, 1 is the raw physical law (85 % down in the corner of a 90 deg frame).
    vignette: float = 0.35
    # Lateral chromatic aberration at the image corner, in pixels of channel separation.
    chroma_px: float = 0.6
    # Sensor noise, in 8-bit levels. read is signal-independent; shot is the sigma at
    # mid-grey and scales with the square root of the signal.
    read_noise: float = 1.4
    shot_noise: float = 0.9
    placeholder: bool = True

    @property
    def ideal(self) -> bool:
        """A lens that does nothing: the old perfect pinhole, and the fast path."""
        return not (self.k1 or self.k2 or self.vignette or self.chroma_px)

    def to_dict(self) -> dict:
        """The lens as metadata. `placeholder` is dropped once it is False, so the word does
        not appear anywhere in a measured camera's record -- a reader grepping a dataset for
        "placeholder" should find nothing when there is nothing left to measure."""
        out = asdict(self)
        if not self.placeholder:
            out.pop("placeholder")
        return out


def focal_px(width: int, hfov_deg: float) -> float:
    """Focal length in pixels from a horizontal field of view."""
    return width / 2.0 / math.tan(math.radians(hfov_deg) / 2.0)


def undistort_radius(r_d: np.ndarray, k1: float, k2: float, rounds: int = 12) -> np.ndarray:
    """The undistorted radius whose distorted image is `r_d`.

    Inverts r_d = r (1 + k1 r^2 + k2 r^4) by Newton's method. There is no closed form, and
    the series approximations people use instead drift exactly where it matters, out at the
    corner where the distortion is largest.
    """
    r = np.array(r_d, dtype=np.float64, copy=True)
    for _ in range(rounds):
        r2 = r * r
        f = r * (1.0 + k1 * r2 + k2 * r2 * r2) - r_d
        df = 1.0 + 3.0 * k1 * r2 + 5.0 * k2 * r2 * r2
        step = np.where(np.abs(df) < 1e-9, 0.0, f / df)
        r -= step
        if np.max(np.abs(step)) < 1e-12:
            break
    return np.maximum(r, 0.0)


def _chroma_fraction(width: int, height: int, lens: LensSpec) -> float:
    """Chromatic separation as a fraction of image radius.

    `chroma_px` is the red-to-blue separation measured at the corner of the finished image,
    which is where you would measure it on a photograph. Red reads at output radius
    `r(1 - c)` and blue at `r(1 + c)`, so one feature lands `2 c r` apart between them, and
    `c = chroma_px / (2 r_corner)` makes that come to `chroma_px` at the corner. Scaling the
    *source* radius instead -- the obvious way round -- gets amplified by the distortion on
    the way out, so the number in the spec would not be the number in the picture.
    """
    corner = math.hypot(width / 2.0, height / 2.0)
    return lens.chroma_px / (2.0 * corner) if corner else 0.0


def padded_sensor(width: int, height: int, hfov_deg: float, lens: LensSpec) -> dict:
    """How large a pinhole frame the distorted one has to be cut out of.

    Same focal length, more pixels: a bigger sensor behind the same lens. That keeps the
    output's intrinsics exactly what `CameraSpec.intrinsics` reports, which a padded *field
    of view* at the output size would not.

    The size is worked out once, independent of supersampling, and deliberately so: the
    colour pass is drawn supersampled and the label passes are not, and if rounding gave
    them sensors a pixel apart the labels would be framed a hair differently from the image
    they label. Ask for the maps separately, per supersample, with `source_maps`.
    """
    fx = focal_px(width, hfov_deg)
    # Normalised coordinates of the output frame's own border, and the radii that feed them.
    us = np.linspace(-width / 2.0, width / 2.0, 2 * width + 1) / fx
    vs = np.linspace(-height / 2.0, height / 2.0, 2 * height + 1) / fx
    bx = np.concatenate([us, us, np.full_like(vs, us[0]), np.full_like(vs, us[-1])])
    by = np.concatenate([np.full_like(us, vs[0]), np.full_like(us, vs[-1]), vs, vs])
    r_d = np.hypot(bx, by)
    scale = np.where(r_d > 1e-12, undistort_radius(r_d, lens.k1, lens.k2) / r_d, 1.0)
    # The widest chroma radius too, or the red channel samples off the edge.
    scale = scale * (1.0 + abs(_chroma_fraction(width, height, lens)))
    pad_w = max(width, 2 * int(math.ceil(float(np.max(np.abs(bx * scale))) * fx)))
    pad_h = max(height, 2 * int(math.ceil(float(np.max(np.abs(by * scale))) * fx)))
    return {
        "render_w": pad_w, "render_h": pad_h,
        "hfov_deg": math.degrees(2.0 * math.atan(pad_w / 2.0 / fx)),
        "aspect": pad_w / pad_h,
        "grew_by": round(pad_w / width, 4),
    }


def source_maps(width: int, height: int, hfov_deg: float, lens: LensSpec,
                pad: dict, ss: int = 1) -> list:
    """For each output pixel and channel, where to read the pinhole render.

    `ss` is the renderer's pixel ratio: both the output and the render are that many times
    larger in each direction, and the focal length with them, so the geometry is identical
    and only the sampling is finer.
    """
    fx = focal_px(width, hfov_deg) * ss
    out_w, out_h = width * ss, height * ss
    pad_w, pad_h = pad["render_w"] * ss, pad["render_h"] * ss
    u = (np.arange(out_w, dtype=np.float64) + 0.5 - out_w / 2.0) / fx
    v = (np.arange(out_h, dtype=np.float64) + 0.5 - out_h / 2.0) / fx
    xd, yd = np.meshgrid(u, v)
    chroma = _chroma_fraction(out_w, out_h, lens)
    maps = []
    for shift in (1.0 - chroma, 1.0, 1.0 + chroma):          # R, G, B
        x, y = xd * shift, yd * shift
        r_d = np.hypot(x, y)
        s = np.where(r_d > 1e-12, undistort_radius(r_d, lens.k1, lens.k2) / r_d, 1.0)
        maps.append((np.asarray(x * s * fx + pad_w / 2.0, dtype=np.float32),
                     np.asarray(y * s * fx + pad_h / 2.0, dtype=np.float32)))
    return maps


def _clamp(idx: np.ndarray, n: int) -> np.ndarray:
    return np.clip(idx, 0, n - 1)


def warp_bilinear(src: np.ndarray, maps: list) -> np.ndarray:
    """Warp a colour image, each channel through its own map. Float in, float out."""
    h, w = src.shape[:2]
    out = np.empty((maps[0][0].shape[0], maps[0][0].shape[1], 3), dtype=np.float32)
    for c, (sx, sy) in enumerate(maps):
        x0 = np.floor(sx).astype(np.int32)
        y0 = np.floor(sy).astype(np.int32)
        fx_, fy_ = sx - x0, sy - y0
        x0c, x1c = _clamp(x0, w), _clamp(x0 + 1, w)
        y0c, y1c = _clamp(y0, h), _clamp(y0 + 1, h)
        band = src[..., c] if src.ndim == 3 else src
        out[..., c] = ((band[y0c, x0c] * (1 - fx_) + band[y0c, x1c] * fx_) * (1 - fy_)
                       + (band[y1c, x0c] * (1 - fx_) + band[y1c, x1c] * fx_) * fy_)
    return out


def warp_nearest(src: np.ndarray, maps: list) -> np.ndarray:
    """Warp a label or depth image. Nearest only: the mean of class 3 and class 9 is not a
    class, and the mean of 1.2 m and 40 m is a depth at neither the railing nor the wall
    behind it. The green channel's map is the geometric one; colour fringing is the lens,
    not the scene."""
    sx, sy = maps[1]
    h, w = src.shape[:2]
    xs = _clamp(np.rint(sx).astype(np.int32), w)
    ys = _clamp(np.rint(sy).astype(np.int32), h)
    return src[ys, xs]


def vignette_gain(width: int, height: int, hfov_deg: float, lens: LensSpec) -> np.ndarray:
    """Per-pixel brightness of the lens, 1 on axis. `cos**4` scaled by what is left
    uncorrected: a real module corrects most of the law in firmware."""
    fx = focal_px(width, hfov_deg)
    u = (np.arange(width, dtype=np.float64) + 0.5 - width / 2.0) / fx
    v = (np.arange(height, dtype=np.float64) + 0.5 - height / 2.0) / fx
    x, y = np.meshgrid(u, v)
    cos_t = 1.0 / np.sqrt(1.0 + x * x + y * y)
    return (1.0 - lens.vignette * (1.0 - cos_t ** 4)).astype(np.float32)


def add_noise(arr: np.ndarray, lens: LensSpec, rng) -> np.ndarray:
    """Read noise plus shot noise, in 8-bit levels. Shot noise is the sigma at mid-grey and
    grows with the square root of the signal, so a shadow comes out relatively noisier than
    a highlight -- which is the way round a camera actually behaves."""
    if not (lens.read_noise or lens.shot_noise):
        return arr
    signal = np.clip(arr, 0.0, 255.0)
    sigma = np.sqrt(lens.read_noise ** 2
                    + (lens.shot_noise ** 2) * (signal / 127.5))
    return arr + rng.normal(0.0, 1.0, arr.shape) * sigma


def distortion_dict(lens: LensSpec) -> dict | None:
    """The intrinsics' distortion block, named the way OpenCV names it so that
    `cv2.undistort(img, K, numpy.array([k1, k2, p1, p2, k3]))` undoes exactly this."""
    if not (lens.k1 or lens.k2):
        return None
    out = {"model": "opencv_brown_conrady", "k1": lens.k1, "k2": lens.k2,
           "p1": 0.0, "p2": 0.0, "k3": 0.0}
    if lens.placeholder:
        out["placeholder"] = True
    return out
