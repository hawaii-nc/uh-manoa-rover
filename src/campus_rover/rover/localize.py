"""Where the rover is: wheel odometry and the Pi's gyro, held to the site map by GNSS.

Three frames:

- **rover**: x forward, y left, origin on the ground under the middle of the rear axle
  (`local_plan.py`).
- **odom**: where the rover was when the drive started. `WheelOdometry` integrates the wheel
  speed and the yaw rate the Pi reports (RobStride encoders, BNO085 gyro) into a smooth pose
  that is good over metres but drifts: tyre size and wheel slip stretch the distance a few
  per cent, and the gyro's heading wanders about half a degree a minute.
- **site**: the site's map coordinates (`site.crs`, UTM 4N for UH), in which the walkway graph
  and the route are drawn.

`Localizer` keeps the transform from odom to site as a small Kalman filter on its three numbers
(shift x, shift y, turn). It starts from where the rover was put down (the route's first node,
facing along the first walkway, unless told otherwise); its uncertainty grows with the distance
driven and the time passed (`drift_frac`, `yaw_drift_deg_per_100m`, `yaw_drift_deg_per_min`,
assumptions until measured); each GNSS fix pulls it back. A fix far outside what the filter
expects (a reflection off a building) is refused; several refused in a row mean the filter is
the one that is wrong, and it reopens.

The cameras (four D435i) give no pose of their own. Not here yet: visual odometry from them,
and matching the pose to the surveyed walkway network (`walknet.py`), which would settle the
across-walkway error a few metres of GNSS leave.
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


# ---- wheel odometry ------------------------------------------------------------------------------


@dataclass
class WheelOdometry:
    """The rover's pose in the odom frame from the Pi's status packets (`link.Status`).

    Each packet's wheel speed (the mean of the two driven wheels) and yaw rate (BNO085 gyro,
    + to the left) are taken as the averages over the time since the Pi's previous packet,
    and the rover is moved along that arc. Below `min_speed_mps` the rover is taken to stand
    still and the gyro is ignored: it cannot turn on the spot, and a standing gyro only shows
    its bias. A gap longer than `max_gap_s` (the Pi restarted, its clock went back) is not
    bridged. `pose_at` gives the pose at a host-clock time, for camera frames that arrive
    between packets."""

    min_speed_mps: float = 0.02
    max_gap_s: float = 2.0
    keep_s: float = 2.0
    pose: Pose2D = field(default_factory=Pose2D)
    distance_m: float = 0.0
    _t: float | None = None                     # the Pi's clock at the last packet (s)
    _history: list = field(default_factory=list)   # (host time, pose), oldest first

    def update(self, status, host_t: float) -> Pose2D:
        t = status.t_ms / 1000.0
        if self._t is not None and 0.0 < t - self._t <= self.max_gap_s:
            dt = t - self._t
            v = float(status.speed)
            w = float(status.yaw_rate) if abs(v) >= self.min_speed_mps else 0.0
            ds, th = v * dt, w * dt
            if abs(th) < 1e-9:
                step = Pose2D(ds, 0.0, 0.0)
            else:
                step = Pose2D(ds * math.sin(th) / th, ds * (1 - math.cos(th)) / th, th)
            self.pose = self.pose.compose(step)
            self.distance_m += abs(ds)
        if self._t is None or t != self._t:
            self._t = t
        self._history.append((host_t, self.pose))
        while self._history and host_t - self._history[0][0] > self.keep_s:
            self._history.pop(0)
        return self.pose

    def pose_at(self, host_t: float) -> Pose2D:
        """The pose at `host_t`, between the two packets around it (the newest pose past
        them, the oldest kept before them)."""
        h = self._history
        if not h or host_t >= h[-1][0]:
            return self.pose
        if host_t <= h[0][0]:
            return h[0][1]
        for (ta, a), (tb, b) in zip(h, h[1:], strict=False):
            if ta <= host_t <= tb:
                f = (host_t - ta) / (tb - ta) if tb > ta else 1.0
                return Pose2D(a.x + f * (b.x - a.x), a.y + f * (b.y - a.y),
                              wrap(a.yaw + f * wrap(b.yaw - a.yaw)))
        return self.pose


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
    """odom -> site transform as a 3-state Kalman filter (x shift, y shift, turn).

    The odometry's error is modelled as a random walk whose spread after 100 m is
    `drift_frac` x 100 m in position and `yaw_drift_deg_per_100m` in heading, plus
    `yaw_drift_deg_per_min` of heading per minute driving or not (the gyro's bias)."""

    start_std_m: float = 1.0              # how exactly the rover was put down at the start
    start_yaw_std_deg: float = 5.0
    drift_frac: float = 0.03              # wheel odometry: 3 m off after 100 m (assumption)
    yaw_drift_deg_per_100m: float = 2.0   # heading from slip in turns (assumption)
    yaw_drift_deg_per_min: float = 0.5   # BNO085 gyro heading drift (its datasheet's figure
    #                                       for the game rotation vector; assumption here)
    gate: float = 13.8                    # chi-square, 2 dof, 99.9 %: refuse fixes beyond it
    reopen_after: int = 5                 # refused fixes in a row before the filter reopens
    antenna_xy: tuple[float, float] = (0.0, 0.0)   # GNSS antenna on the rover (rover frame)
    s: np.ndarray = field(default=None)   # (tx, ty, theta)
    p: np.ndarray = field(default=None)
    _last_odom: Pose2D | None = None
    _last_t: float | None = None
    refused: int = 0
    fixes: int = 0

    def start(self, site_pose: Pose2D, odom_pose: Pose2D, t: float | None = None) -> None:
        """The rover stands at `site_pose` (map) while the odometry says `odom_pose`."""
        th = wrap(site_pose.yaw - odom_pose.yaw)
        c, s = math.cos(th), math.sin(th)
        shift = site_pose.xy - np.array([c * odom_pose.x - s * odom_pose.y,
                                         s * odom_pose.x + c * odom_pose.y])
        self.s = np.array([shift[0], shift[1], th])
        self.p = np.diag([self.start_std_m ** 2, self.start_std_m ** 2,
                          math.radians(self.start_yaw_std_deg) ** 2])
        self._last_odom, self._last_t = odom_pose, t

    @property
    def started(self) -> bool:
        return self.s is not None

    @property
    def odom_to_site(self) -> Pose2D:
        return Pose2D(float(self.s[0]), float(self.s[1]), float(self.s[2]))

    def site_pose(self, odom_pose: Pose2D, t: float | None = None) -> Pose2D:
        """Where the rover is on the map; grows the uncertainty with the distance driven since
        the last call (and the time passed, given `t`)."""
        q, qy = 0.0, 0.0
        if self._last_odom is not None:
            d = math.dist((odom_pose.x, odom_pose.y), (self._last_odom.x, self._last_odom.y))
            q = (self.drift_frac * 100.0) ** 2 * d / 100.0
            qy = math.radians(self.yaw_drift_deg_per_100m) ** 2 * d / 100.0
        if t is not None and self._last_t is not None and t > self._last_t:
            qy += math.radians(self.yaw_drift_deg_per_min) ** 2 * (t - self._last_t) / 60.0
        if q or qy:
            self.p = self.p + np.diag([q, q, qy])
        self._last_odom = odom_pose
        if t is not None:
            self._last_t = t
        return self.odom_to_site.compose(odom_pose)

    def position_std_m(self) -> float:
        return float(math.sqrt(max(self.p[0, 0], self.p[1, 1])))

    def update_gnss(self, xy_site, std_m: float, odom_pose: Pose2D) -> bool:
        """A fix (already in site coordinates) taken while the odometry said `odom_pose`.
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
