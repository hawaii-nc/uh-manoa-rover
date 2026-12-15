"""The rover's cameras: lens models, a library of camera profiles, and the view the models see.

Swapping the camera is one line: `profile:` in `sites/<site>/camera.yaml` names an entry in
`PROFILES`, and an optional `lens:` block there overrides the profile's typical numbers with
the unit's own calibration. Everything downstream (the dataset renderer, the detector, the
ground projection) works on one *virtual pinhole view*, set in the same file by `hfov_deg`,
`width` and `height`. The rover makes that view by re-projecting whatever its real lens sees
(`Rectifier`), so a new camera changes the re-projection, not the models.

The rover carries several cameras of the same profile (`cameras:` in camera.yaml, one
`RigCamera` each: four D435i facing front, back, left and right). They share the lens and the
view; each has its own mount and serial number.

Frames:

- camera: x right, y down, z forward (OpenCV)
- rover: x forward, y left, z up, origin on the ground under the middle of the rear axle
  (the point a car-steered rover turns about)

Numbers marked `nominal` are typical values for that model of camera, not this unit's
calibration. RealSense cameras store their own; `rs-enumerate-devices -c` prints it.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace

import numpy as np

# ---- lens models -----------------------------------------------------------------------------


@dataclass(frozen=True)
class Pinhole:
    """A distortion-free camera: what the models see."""

    fx: float
    fy: float
    cx: float
    cy: float
    width: int
    height: int

    @classmethod
    def from_hfov(cls, hfov_deg: float, width: int, height: int) -> Pinhole:
        f = width / 2 / math.tan(math.radians(hfov_deg) / 2)
        return cls(f, f, width / 2, height / 2, width, height)

    @property
    def vfov_deg(self) -> float:
        return math.degrees(2 * math.atan(self.height / 2 / self.fy))

    def project(self, pts: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Camera-frame points (N, 3) -> pixels (N, 2) and a mask of points in front."""
        pts = np.asarray(pts, float)
        z = pts[:, 2]
        ok = z > 1e-9
        zs = np.where(ok, z, 1.0)
        uv = np.stack([self.fx * pts[:, 0] / zs + self.cx, self.fy * pts[:, 1] / zs + self.cy], 1)
        return uv, ok

    def unproject(self, uv: np.ndarray) -> np.ndarray:
        """Pixels (N, 2) -> unit rays (N, 3) in the camera frame."""
        uv = np.asarray(uv, float)
        rays = np.stack([(uv[:, 0] - self.cx) / self.fx, (uv[:, 1] - self.cy) / self.fy,
                         np.ones(len(uv))], 1)
        return rays / np.linalg.norm(rays, axis=1, keepdims=True)


@dataclass(frozen=True)
class KannalaBrandt:
    """The equidistant fisheye model with four terms (OpenCV `fisheye`, librealsense
    `KANNALA_BRANDT4`): the image radius grows with the angle off the axis, not its tangent,
    so it reaches past 90 degrees."""

    fx: float
    fy: float
    cx: float
    cy: float
    width: int
    height: int
    k: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)

    def _theta_d(self, theta: np.ndarray) -> np.ndarray:
        t2 = theta * theta
        k1, k2, k3, k4 = self.k
        return theta * (1 + t2 * (k1 + t2 * (k2 + t2 * (k3 + t2 * k4))))

    def max_theta(self) -> float:
        """The largest off-axis angle where the lens polynomial still grows (beyond it the
        model folds back on itself and means nothing)."""
        theta = np.linspace(0, math.pi, 2000)
        grow = np.diff(self._theta_d(theta)) > 0
        return float(theta[np.argmin(grow)] if not grow.all() else theta[-1])

    def project(self, pts: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        pts = np.asarray(pts, float)
        rho = np.hypot(pts[:, 0], pts[:, 1])
        theta = np.arctan2(rho, pts[:, 2])
        scale = np.where(rho > 1e-12, self._theta_d(theta) / np.where(rho > 1e-12, rho, 1), 0.0)
        uv = np.stack([self.fx * pts[:, 0] * scale + self.cx,
                       self.fy * pts[:, 1] * scale + self.cy], 1)
        return uv, theta <= self.max_theta()

    def unproject(self, uv: np.ndarray) -> np.ndarray:
        uv = np.asarray(uv, float)
        x = (uv[:, 0] - self.cx) / self.fx
        y = (uv[:, 1] - self.cy) / self.fy
        theta_d = np.hypot(x, y)
        theta = theta_d.copy()
        k1, k2, k3, k4 = self.k
        for _ in range(12):                      # Newton on theta_d(theta) = measured
            t2 = theta * theta
            f = self._theta_d(theta) - theta_d
            df = 1 + t2 * (3 * k1 + t2 * (5 * k2 + t2 * (7 * k3 + t2 * 9 * k4)))
            theta = theta - f / df
        s = np.where(theta_d > 1e-12, np.sin(theta) / np.where(theta_d > 1e-12, theta_d, 1), 0)
        return np.stack([x * s, y * s, np.cos(theta)], 1)


# ---- camera profiles ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CameraProfile:
    """One make of camera: lens, sensor and how the rover talks to it."""

    name: str
    label: str
    lens: str                       # "pinhole" or "kb4"
    width: int
    height: int
    fx: float
    fy: float
    cx: float
    cy: float
    k: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)
    fps: int = 30
    mono: bool = False              # black-and-white sensor
    global_shutter: bool = False
    stereo_baseline_m: float | None = None   # a synced pair: distance between the two lenses
    depth: bool = False             # the camera itself outputs depth
    depth_range_m: tuple[float, float] | None = None   # depth worth using: nearest, farthest
    imu: bool = False
    tracking: bool = False          # the camera itself outputs its pose (visual-inertial)
    driver: str = "v4l2"            # "realsense-t265", "realsense", "v4l2"
    nominal: bool = True            # lens numbers are typical, not this unit's calibration
    sources: tuple[str, ...] = ()
    notes: str = ""

    def lens_model(self) -> Pinhole | KannalaBrandt:
        if self.lens == "kb4":
            return KannalaBrandt(self.fx, self.fy, self.cx, self.cy, self.width, self.height,
                                 tuple(self.k))
        if self.lens == "pinhole":
            return Pinhole(self.fx, self.fy, self.cx, self.cy, self.width, self.height)
        raise ValueError(f"unknown lens model {self.lens!r}")

    def with_lens(self, overrides: dict | None) -> CameraProfile:
        """This profile with the unit's own calibration (`lens:` in camera.yaml)."""
        if not overrides:
            return self
        allowed = {"fx", "fy", "cx", "cy", "k", "width", "height", "stereo_baseline_m"}
        unknown = set(overrides) - allowed
        if unknown:
            raise ValueError(f"camera.yaml lens: unknown fields {sorted(unknown)}")
        vals = dict(overrides)
        if "k" in vals:
            vals["k"] = tuple(float(x) for x in vals["k"])
            if len(vals["k"]) != 4:
                raise ValueError("camera.yaml lens: k needs four numbers (k1..k4)")
        return replace(self, nominal=False, **vals)


def _pinhole_profile(name, label, width, height, hfov_deg, **kw) -> CameraProfile:
    f = width / 2 / math.tan(math.radians(hfov_deg) / 2)
    return CameraProfile(name=name, label=label, lens="pinhole", width=width, height=height,
                         fx=f, fy=f, cx=width / 2, cy=height / 2, **kw)


PROFILES: dict[str, CameraProfile] = {
    # The rover's cameras: four of them, facing front, back, left and right (camera.yaml).
    # The models see the colour camera re-projected to the view in camera.yaml. Depth comes from
    # the camera's own chip, aligned to the colour image by librealsense (rs.align), so the
    # Jetson computes no stereo. 848 x 480 at 15 fps keeps four cameras' colour (RGB8) and depth
    # (Z16) to about 120 MB/s of USB.
    "d435i": _pinhole_profile(
        "d435i", "Intel RealSense D435i (colour camera, aligned depth)", 848, 480, 69.4,
        fps=15, depth=True, depth_range_m=(0.3, 6.0), imu=True, driver="realsense",
        sources=("Intel product specifications, RealSense Depth Camera D435i (ark 190004) and "
                 "the Intel store page: depth 87 x 58 deg, global shutter, min-Z about 28 cm "
                 "at full resolution, ideal range 0.3-3 m; RGB 69 x 42 deg (69.4 x 42.5, "
                 "+/- 3 deg from unit to unit), rolling shutter, 1920 x 1080; BMI055 IMU",
                 "librealsense rs.align: depth re-projected into the colour camera's pixels"),
        notes="Colour, so the models see colour again. The depth error grows with distance "
              "squared (50 mm baseline): with the 0.08 px subpixel figure Intel quotes as "
              "typical, about 3 cm at 3 m and 13 cm at 6 m, where depth stops being used "
              "(worse in direct sun). Nothing closer than about 0.3 m: the bumpers cover that. "
              "The IMU is not used; the Pi's BNO085 gives the yaw rate."),
    # The rover's first camera, kept for the record (and for a stereo pair of fisheyes). Intel
    # discontinued it, and librealsense dropped it after v2.53.1. Lens numbers below are
    # typical of published T265 calibrations; each unit carries its own.
    "t265": CameraProfile(
        name="t265", label="Intel RealSense T265 (left fisheye)", lens="kb4",
        width=848, height=800, fx=286.0, fy=286.0, cx=424.0, cy=400.0,
        k=(-0.0065, 0.0415, -0.0385, 0.0066), fps=30, mono=True, global_shutter=True,
        stereo_baseline_m=0.064, imu=True, tracking=True, driver="realsense-t265",
        sources=("Intel RealSense Tracking Camera T265 datasheet, rev 004 (2019): two OV9282 "
                 "global-shutter monochrome sensors, 848 x 800, 30 fps, 163 +/- 5 deg fisheye, "
                 "BMI055 IMU, Movidius Myriad 2 VPU running visual-inertial tracking",
                 "librealsense: fisheye streams use the KANNALA_BRANDT4 model"),
        notes="No colour. Its tracking runs on its own chip and costs the Jetson nothing; it "
              "takes wheel odometry as an input. Stereo depth from the 64 mm pair is useful "
              "to about 4 m."),
    "d435_color": _pinhole_profile(
        "d435_color", "Intel RealSense D435/D435i (colour camera)", 1280, 720, 69.0,
        fps=30, depth=True, driver="realsense",
        sources=("Intel RealSense D400 series datasheet: RGB 1920 x 1080, 69 x 42 deg; depth "
                 "from a 50 mm IR stereo pair",),
        notes="Rolling-shutter colour; depth comes aligned from the IR pair."),
    "usb_webcam": _pinhole_profile(
        "usb_webcam", "Generic USB webcam", 640, 480, 70.0, fps=30, driver="v4l2",
        sources=("typical 1080p webcam with a 78 deg diagonal lens",),
        notes="Rolling shutter: blurs in turns. Calibrate it (OpenCV checkerboard) and put "
              "the numbers under lens: in camera.yaml."),
}


def get_profile(name: str) -> CameraProfile:
    try:
        return PROFILES[name]
    except KeyError:
        raise ValueError(f"unknown camera profile {name!r}; choose from {sorted(PROFILES)}") \
            from None


# ---- where the camera sits on the rover ------------------------------------------------------


@dataclass(frozen=True)
class Mount:
    """The camera's place on the rover: position in the rover frame, then yaw (+ left) and
    tilt (+ up). Placeholders until measured on the real rover."""

    x: float = 0.0
    y: float = 0.0
    z: float = 0.7
    yaw_deg: float = 0.0
    tilt_deg: float = 0.0

    def rotation(self) -> np.ndarray:
        """Camera frame -> rover frame."""
        level = np.array([[0.0, 0.0, 1.0], [-1.0, 0.0, 0.0], [0.0, -1.0, 0.0]])
        t, p = math.radians(self.tilt_deg), math.radians(self.yaw_deg)
        tilt = np.array([[math.cos(t), 0, -math.sin(t)], [0, 1, 0], [math.sin(t), 0, math.cos(t)]])
        yaw = np.array([[math.cos(p), -math.sin(p), 0], [math.sin(p), math.cos(p), 0], [0, 0, 1]])
        return yaw @ tilt @ level

    def to_rover(self, pts_cam: np.ndarray) -> np.ndarray:
        return np.asarray(pts_cam, float) @ self.rotation().T + [self.x, self.y, self.z]

    def rays_to_ground(self, rays_cam: np.ndarray, max_range_m: float = 50.0
                       ) -> tuple[np.ndarray, np.ndarray]:
        """Where camera rays meet flat ground (z = 0) in the rover frame. Returns (N, 2) points
        and a mask: rays that point at or above the horizon, or land beyond `max_range_m`,
        do not meet it. Flat ground is an assumption: on a slope the point is off by about
        range x slope; the camera's depth replaces it where it reaches."""
        d = np.asarray(rays_cam, float) @ self.rotation().T
        down = -d[:, 2]
        ok = down > 1e-6
        t = np.where(ok, self.z / np.where(ok, down, 1.0), 0.0)
        xy = np.stack([self.x + t * d[:, 0], self.y + t * d[:, 1]], 1)
        ok &= np.hypot(xy[:, 0] - self.x, xy[:, 1] - self.y) <= max_range_m
        return xy, ok


@dataclass(frozen=True)
class RigCamera:
    """One camera of the rover's rig: its name, where it sits, and the unit's serial number
    (librealsense opens the device by it; `rs-enumerate-devices -s` lists them)."""

    name: str
    mount: Mount
    serial: str | None = None


# ---- re-projection to the virtual view ----------------------------------------------------------


@dataclass
class Rectifier:
    """Re-project a source camera's image into a virtual pinhole view.

    `rotation` turns virtual-view rays into source-camera rays (identity: same orientation).
    The map is built once; `apply` is a lookup per frame (cv2.remap when OpenCV is there).
    """

    source: Pinhole | KannalaBrandt
    target: Pinhole
    rotation: np.ndarray = field(default_factory=lambda: np.eye(3))

    def __post_init__(self) -> None:
        h, w = self.target.height, self.target.width
        u, v = np.meshgrid(np.arange(w, dtype=float), np.arange(h, dtype=float))
        rays = self.target.unproject(np.stack([u.ravel(), v.ravel()], 1)) @ np.asarray(
            self.rotation, float).T
        uv, ok = self.source.project(rays)
        ok &= ((uv[:, 0] >= 0) & (uv[:, 0] <= self.source.width - 1)
               & (uv[:, 1] >= 0) & (uv[:, 1] <= self.source.height - 1))
        self.map_x = uv[:, 0].reshape(h, w).astype(np.float32)
        self.map_y = uv[:, 1].reshape(h, w).astype(np.float32)
        self.valid = ok.reshape(h, w)

    @property
    def coverage(self) -> float:
        """Share of the virtual view the real lens can fill. Below 1 means the virtual view
        is wider than the lens (black edges the models never saw in training)."""
        return float(self.valid.mean())

    def apply(self, img: np.ndarray, nearest: bool = False) -> np.ndarray:
        """`nearest` for depth and labels: blending two depths across an edge invents a
        surface between them, and blending two class codes invents a third class."""
        img = np.asarray(img)
        try:
            import cv2

            out = cv2.remap(img, self.map_x, self.map_y,
                            cv2.INTER_NEAREST if nearest else cv2.INTER_LINEAR,
                            borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        except ImportError:  # pragma: no cover - numpy path for machines without OpenCV
            if nearest:
                h, w = img.shape[:2]
                out = img[np.clip(np.rint(self.map_y).astype(int), 0, h - 1),
                          np.clip(np.rint(self.map_x).astype(int), 0, w - 1)].copy()
            else:
                out = _bilinear(img, self.map_x, self.map_y)
        out[~self.valid] = 0
        return out


def _bilinear(img: np.ndarray, mx: np.ndarray, my: np.ndarray) -> np.ndarray:
    h, w = img.shape[:2]
    x0 = np.clip(np.floor(mx).astype(int), 0, w - 1)
    y0 = np.clip(np.floor(my).astype(int), 0, h - 1)
    x1, y1 = np.clip(x0 + 1, 0, w - 1), np.clip(y0 + 1, 0, h - 1)
    fx, fy = np.clip(mx - x0, 0, 1), np.clip(my - y0, 0, 1)
    if img.ndim == 3:
        fx, fy = fx[..., None], fy[..., None]
    top = img[y0, x0] * (1 - fx) + img[y0, x1] * fx
    bot = img[y1, x0] * (1 - fx) + img[y1, x1] * fx
    return (top * (1 - fy) + bot * fy).astype(img.dtype)


# ---- a stereo pair ------------------------------------------------------------------------------


@dataclass
class StereoPair:
    """Two cameras (the T265's fisheyes) rectified into a pinhole pair with level rows, so a
    point's disparity gives its distance: Z = f * B / d.

    `r_rl`, `t_rl` take left-camera coordinates to right-camera ones (X_r = R X_l + t), as the
    camera's extrinsics give them. For an ideal side-by-side pair, t = (-B, 0, 0)."""

    left: Pinhole | KannalaBrandt
    right: Pinhole | KannalaBrandt
    r_rl: np.ndarray
    t_rl: np.ndarray
    view: Pinhole

    def __post_init__(self) -> None:
        r_rl, t_rl = np.asarray(self.r_rl, float), np.asarray(self.t_rl, float)
        centre_r = -r_rl.T @ t_rl                 # right camera centre in left coordinates
        self.baseline_m = float(np.linalg.norm(centre_r))
        e1 = centre_r / self.baseline_m
        e2 = np.cross([0.0, 0.0, 1.0], e1)
        e2 /= np.linalg.norm(e2)
        e3 = np.cross(e1, e2)
        self.r_rect = np.stack([e1, e2, e3])      # left camera -> rectified frame
        self.left_map = Rectifier(self.left, self.view, self.r_rect.T)
        self.right_map = Rectifier(self.right, self.view, r_rl @ self.r_rect.T)

    def depth_from_disparity(self, disparity: np.ndarray) -> np.ndarray:
        """Disparity in pixels -> distance along the rectified axis in metres (NaN where none)."""
        d = np.asarray(disparity, float)
        with np.errstate(divide="ignore", invalid="ignore"):
            z = self.view.fx * self.baseline_m / d
        return np.where(d > 0, z, np.nan)

    def depth_error_m(self, z_m: float, disparity_err_px: float = 0.5) -> float:
        """How far off a stereo distance is at `z_m` for a given disparity error."""
        return z_m * z_m * disparity_err_px / (self.view.fx * self.baseline_m)

    def points(self, disparity: np.ndarray, step: int = 4) -> np.ndarray:
        """Disparity image -> 3D points (N, 3) in the left camera frame, every `step` pixels."""
        z = self.depth_from_disparity(disparity)[::step, ::step]
        h, w = z.shape
        u, v = np.meshgrid(np.arange(w) * step, np.arange(h) * step)
        ok = np.isfinite(z)
        uv = np.stack([u[ok], v[ok]], 1).astype(float)
        rays = self.view.unproject(uv)
        pts_rect = rays / rays[:, 2:3] * z[ok][:, None]
        return pts_rect @ self.r_rect             # back to left-camera axes

    def disparity(self, left_img: np.ndarray, right_img: np.ndarray,
                  max_disp: int = 64) -> np.ndarray:  # pragma: no cover - needs OpenCV's SGBM
        """Semi-global matching on the rectified pair (OpenCV). On the Jetson's CPU, run it at
        half resolution and 10 Hz: near-field obstacles do not need more."""
        import cv2

        left, right = self.left_map.apply(left_img), self.right_map.apply(right_img)
        sgbm = cv2.StereoSGBM_create(minDisparity=0, numDisparities=max_disp, blockSize=5,
                                     P1=8 * 25, P2=32 * 25, uniquenessRatio=10,
                                     speckleWindowSize=50, speckleRange=2,
                                     mode=cv2.STEREO_SGBM_MODE_SGBM_3WAY)
        disp = sgbm.compute(left, right).astype(np.float32) / 16.0
        disp[~(self.left_map.valid & self.right_map.valid)] = -1
        return disp


def stereo_from_profile(profile: CameraProfile, view: Pinhole) -> StereoPair:
    """An ideal pair from a stereo profile (both lenses alike, side by side). Replace with the
    camera's own extrinsics once read from it."""
    if not profile.stereo_baseline_m:
        raise ValueError(f"{profile.name} is not a stereo camera")
    lens = profile.lens_model()
    return StereoPair(lens, lens, np.eye(3), np.array([-profile.stereo_baseline_m, 0, 0]), view)
