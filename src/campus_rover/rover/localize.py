"""Where the rover is: the T265's own pose, held to the site map by GNSS.

Three frames:

- **rover**: x forward, y left, origin on the ground under the middle of the rear axle
  (`local_plan.py`).
- **odom**: where the T265 started tracking, gravity-aligned. Its visual-inertial pose is smooth
  and good over metres, but drifts over hundreds of metres (and a little in heading).
- **site**: the site's map coordinates (`site.crs`, UTM 4N for UH), in which the walkway graph
  and the route are drawn.

`Localizer` keeps the transform from odom to site as a small Kalman filter on its three numbers
(shift x, shift y, turn). It starts from where the rover was put down (the route's first node,
facing along the first walkway, unless told otherwise); its uncertainty grows with the distance
driven (`drift_frac`, `yaw_drift_deg_per_100m`, assumptions until measured); each GNSS fix
pulls it back. A fix far outside what the filter expects (a reflection off a building) is
refused; several refused in a row mean the filter is the one that is wrong, and it reopens.

Not here yet: matching the pose to the surveyed walkway network (`walknet.py`), which would
settle the across-walkway error a few metres of GNSS leave.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np


def wrap(a: float) -> float:
    return (a + math.pi) % (2 * math.pi) - math.pi


@dataclass(frozen=True)
class Pose2D:
    """A pose on the ground: position and heading (yaw, + counter-clockwise) of a child frame
    in a parent frame."""

    x: float = 0.0
    y: float = 0.0
    yaw: float = 0.0

    @property
    def xy(self) -> np.ndarray:
        return np.array([self.x, self.y])

    def compose(self, other: Pose2D) -> Pose2D:
        """`other` (given in this pose's frame) in the parent frame."""
        c, s = math.cos(self.yaw), math.sin(self.yaw)
        return Pose2D(self.x + c * other.x - s * other.y, self.y + s * other.x + c * other.y,
                      wrap(self.yaw + other.yaw))

    def inverse(self) -> Pose2D:
        c, s = math.cos(self.yaw), math.sin(self.yaw)
        return Pose2D(-(c * self.x + s * self.y), s * self.x - c * self.y, wrap(-self.yaw))

    def apply(self, pts) -> np.ndarray:
        """Points (N, 2) or (2,) in this pose's frame -> parent frame."""
        p = np.asarray(pts, float)
        return self.rotate(p) + self.xy

    def to_local(self, pts) -> np.ndarray:
        """Points in the parent frame -> this pose's frame."""
        p = np.asarray(pts, float) - self.xy
        c, s = math.cos(self.yaw), math.sin(self.yaw)
        return p @ np.array([[c, -s], [s, c]])

    def rotate(self, vecs) -> np.ndarray:
        """Directions (velocities) in this pose's frame -> parent frame."""
        v = np.asarray(vecs, float)
        c, s = math.cos(self.yaw), math.sin(self.yaw)
        return v @ np.array([[c, s], [-s, c]])


# ---- the T265 ----------------------------------------------------------------------------------


def quat_matrix(w: float, x: float, y: float, z: float) -> np.ndarray:
    n = math.sqrt(w * w + x * x + y * y + z * z)
    w, x, y, z = w / n, x / n, y / n, z / n
    return np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)],
        [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
        [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)],
    ])


def t265_rover_pose(translation, rotation_wxyz, mount_x: float = 0.0, mount_y: float = 0.0,
                    mount_yaw_deg: float = 0.0) -> Pose2D:
    """The rover's pose in the odom frame from a T265 pose sample.

    The T265 reports its own body in a gravity-aligned frame fixed where tracking started, with
    librealsense's axes: x right, y up, z backwards (the cameras look along -z). On the ground
    that is: forward = -z, left = -x. The camera sits at (`mount_x`, `mount_y`) on the rover,
    turned `mount_yaw_deg` to the left (camera.yaml), so the rover is that much behind it."""
    tx, _, tz = (float(v) for v in translation)
    r = quat_matrix(*rotation_wxyz)
    look = r @ np.array([0.0, 0.0, -1.0])            # the cameras' axis in the world frame
    cam = Pose2D(-tz, -tx, math.atan2(-look[0], -look[2]))
    return cam.compose(Pose2D(mount_x, mount_y, math.radians(mount_yaw_deg)).inverse())


# ---- GNSS --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class GnssFix:
    lat: float
    lon: float
    quality: int          # 0 none, 1 GPS, 2 DGPS/SBAS, 4 RTK fixed, 5 RTK float
    sats: int
    hdop: float

    def std_m(self, uere_m: float = 2.0) -> float:
        """Horizontal error (1 sigma) of the fix: HDOP x the receiver's range error. `uere_m`
        is an assumption (a u-blox M10 states about 1.5 m CEP in the open); multipath next
        to buildings and under trees is worse than any HDOP says."""
        if self.quality == 4:
            return 0.05
        if self.quality == 5:
            return 0.5
        return max(1.0, self.hdop * uere_m)


def nmea_ok(sentence: str) -> bool:
    s = sentence.strip()
    if not s.startswith("$") or "*" not in s:
        return False
    body, _, check = s[1:].partition("*")
    calc = 0
    for ch in body:
        calc ^= ord(ch)
    try:
        return calc == int(check[:2], 16)
    except ValueError:
        return False


def parse_gga(sentence: str) -> GnssFix | None:
    """A GGA sentence (any talker: GP, GN, ...) -> a fix, or None (bad checksum, no fix)."""
    if not nmea_ok(sentence):
        return None
    f = sentence.strip()[1:].split("*")[0].split(",")
    if len(f) < 9 or not f[0].endswith("GGA") or not f[2] or not f[4]:
        return None
    try:
        quality, sats, hdop = int(f[6] or 0), int(f[7] or 0), float(f[8] or 99)
        lat = int(f[2][:2]) + float(f[2][2:]) / 60.0
        lon = int(f[4][:3]) + float(f[4][3:]) / 60.0
    except ValueError:
        return None
    if quality == 0:
        return None
    return GnssFix(lat if f[3] == "N" else -lat, lon if f[5] == "E" else -lon, quality, sats,
                   hdop)


def projector(crs: str):
    """lon/lat -> site coordinates. Needs pyproj and a real CRS (not a 'local' demo site)."""
    if not crs or crs == "local":
        raise ValueError("this site has no map projection (crs: local): GNSS cannot be used")
    from pyproj import Transformer

    tf = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
    return lambda lon, lat: tf.transform(lon, lat)


# ---- odom -> site ------------------------------------------------------------------------------


@dataclass
class Localizer:
    """odom -> site transform as a 3-state Kalman filter (x shift, y shift, turn)."""

    start_std_m: float = 1.0              # how exactly the rover was put down at the start
    start_yaw_std_deg: float = 5.0
    drift_frac: float = 0.02              # T265 position drift per metre driven (assumption)
    yaw_drift_deg_per_100m: float = 2.0   # ... and heading drift (assumption)
    gate: float = 13.8                    # chi-square, 2 dof, 99.9 %: refuse fixes beyond it
    reopen_after: int = 5                 # refused fixes in a row before the filter reopens
    antenna_xy: tuple[float, float] = (0.0, 0.0)   # GNSS antenna on the rover (rover frame)
    s: np.ndarray = field(default=None)   # (tx, ty, theta)
    p: np.ndarray = field(default=None)
    _last_odom: Pose2D | None = None
    refused: int = 0
    fixes: int = 0

    def start(self, site_pose: Pose2D, odom_pose: Pose2D) -> None:
        """The rover stands at `site_pose` (map) while the T265 says `odom_pose`."""
        th = wrap(site_pose.yaw - odom_pose.yaw)
        c, s = math.cos(th), math.sin(th)
        t = site_pose.xy - np.array([c * odom_pose.x - s * odom_pose.y,
                                     s * odom_pose.x + c * odom_pose.y])
        self.s = np.array([t[0], t[1], th])
        self.p = np.diag([self.start_std_m ** 2, self.start_std_m ** 2,
                          math.radians(self.start_yaw_std_deg) ** 2])
        self._last_odom = odom_pose

    @property
    def started(self) -> bool:
        return self.s is not None

    @property
    def odom_to_site(self) -> Pose2D:
        return Pose2D(float(self.s[0]), float(self.s[1]), float(self.s[2]))

    def site_pose(self, odom_pose: Pose2D) -> Pose2D:
        """Where the rover is on the map; grows the uncertainty with the distance driven."""
        if self._last_odom is not None:
            d = math.dist((odom_pose.x, odom_pose.y), (self._last_odom.x, self._last_odom.y))
            if d > 0:
                q = (self.drift_frac * d) ** 2
                qy = (math.radians(self.yaw_drift_deg_per_100m) * d / 100) ** 2
                self.p = self.p + np.diag([q, q, qy])
        self._last_odom = odom_pose
        return self.odom_to_site.compose(odom_pose)

    def position_std_m(self) -> float:
        return float(math.sqrt(max(self.p[0, 0], self.p[1, 1])))

    def update_gnss(self, xy_site, std_m: float, odom_pose: Pose2D) -> bool:
        """A fix (already in site coordinates) taken while the T265 said `odom_pose`.
        Returns False when the fix is refused."""
        a = odom_pose.apply(np.asarray(self.antenna_xy, float))   # antenna in odom
        tx, ty, th = self.s
        c, s = math.cos(th), math.sin(th)
        pred = np.array([tx + c * a[0] - s * a[1], ty + s * a[0] + c * a[1]])
        h = np.array([[1.0, 0.0, -s * a[0] - c * a[1]],
                      [0.0, 1.0, c * a[0] - s * a[1]]])
        r = np.eye(2) * std_m ** 2
        innov = np.asarray(xy_site, float) - pred
        sm = h @ self.p @ h.T + r
        if float(innov @ np.linalg.solve(sm, innov)) > self.gate:
            self.refused += 1
            if self.refused >= self.reopen_after:
                # the filter is the one that is wrong: let the next fixes pull it back
                self.p = self.p + np.diag([innov @ innov, innov @ innov, math.radians(20) ** 2])
                self.refused = 0
            return False
        k = self.p @ h.T @ np.linalg.inv(sm)
        self.s = self.s + k @ innov
        self.s[2] = wrap(float(self.s[2]))
        self.p = (np.eye(3) - k @ h) @ self.p
        self.refused = 0
        self.fixes += 1
        return True
