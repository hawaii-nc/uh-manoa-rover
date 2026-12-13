"""The Jetson-to-Pi link: small UDP packets over the Ethernet cable, and the Pi's watchdog.

The Jetson sends a `Command` (speed, steering angle) at 20-50 Hz; the Pi answers with a
`Status` (wheel speeds, battery, e-stop and bumpers). Every packet carries a sequence number
and a CRC-32, so a corrupt, repeated or out-of-order packet is dropped rather than obeyed.
Commands also carry a session number the Jetson picks at random when its program starts: its
sequence starts again from 0 after a restart, and the Pi accepts the new session once the old
one has been quiet for the watchdog timeout (never two senders at once).

The Pi obeys a command only while it is fresh: `Watchdog.timeout_s` (0.25 s) after the last
good packet it commands a stop on its own, and the RobStride's own CAN_TIMEOUT (0.2 s,
BUILD_GUIDE) stops the motors if the Pi itself goes quiet. Three layers, each sufficient.

Standard library only, so the Pi needs nothing else installed.
"""

from __future__ import annotations

import math
import struct
import zlib
from dataclasses import dataclass

CMD_MAGIC = b"CRC1"
STATUS_MAGIC = b"CRS1"
_CMD = struct.Struct("<4sIIIffB")           # magic, session, seq, t_ms, speed m/s, steer rad,
#                                             flags
_STATUS = struct.Struct("<4sIIffffffB")     # magic, seq, t_ms, wheel L, wheel R, battery V,
#                                             yaw rate rad/s, pitch deg, steer rad, flags
_CRC = struct.Struct("<I")

ENABLE = 0x01          # command: motors may move
STOP = 0x02            # command: stop now (with the gentle brake)

ESTOP = 0x01           # status: e-stop pressed (or its wire broken)
BUMPER_L = 0x02
BUMPER_R = 0x04
WATCHDOG = 0x08        # status: the Pi stopped because commands went stale
MOTORS_ON = 0x10


def _seal(body: bytes) -> bytes:
    return body + _CRC.pack(zlib.crc32(body))


def _open(data: bytes, size: int) -> bytes | None:
    if len(data) != size + _CRC.size:
        return None
    body, (crc,) = data[:size], _CRC.unpack(data[size:])
    return body if zlib.crc32(body) == crc else None


@dataclass(frozen=True)
class Command:
    seq: int
    t_ms: int
    speed: float
    steer_rad: float
    flags: int = ENABLE
    session: int = 0

    def pack(self) -> bytes:
        return _seal(_CMD.pack(CMD_MAGIC, self.session & 0xFFFFFFFF, self.seq & 0xFFFFFFFF,
                               self.t_ms & 0xFFFFFFFF, self.speed, self.steer_rad, self.flags))

    @classmethod
    def unpack(cls, data: bytes) -> Command | None:
        body = _open(data, _CMD.size)
        if body is None:
            return None
        magic, session, seq, t_ms, speed, steer, flags = _CMD.unpack(body)
        if magic != CMD_MAGIC or not (math.isfinite(speed) and math.isfinite(steer)):
            return None
        return cls(seq, t_ms, speed, steer, flags, session)


@dataclass(frozen=True)
class Status:
    seq: int
    t_ms: int
    wheel_l: float
    wheel_r: float
    battery_v: float
    yaw_rate: float
    pitch_deg: float
    steer_rad: float
    flags: int

    def pack(self) -> bytes:
        return _seal(_STATUS.pack(STATUS_MAGIC, self.seq & 0xFFFFFFFF, self.t_ms & 0xFFFFFFFF,
                                  self.wheel_l, self.wheel_r, self.battery_v, self.yaw_rate,
                                  self.pitch_deg, self.steer_rad, self.flags))

    @classmethod
    def unpack(cls, data: bytes) -> Status | None:
        body = _open(data, _STATUS.size)
        if body is None:
            return None
        magic, *rest = _STATUS.unpack(body)
        if magic != STATUS_MAGIC or not all(math.isfinite(x) for x in rest[2:8]):
            return None
        return cls(*rest)

    @property
    def speed(self) -> float:
        return (self.wheel_l + self.wheel_r) / 2


def _newer(seq: int, last: int) -> bool:
    """Sequence numbers wrap at 2^32; 'newer' means ahead by less than half the circle."""
    return 0 < (seq - last) % (1 << 32) < (1 << 31)


@dataclass
class Watchdog:
    """On the Pi: the command to obey now."""

    timeout_s: float = 0.25
    last: Command | None = None
    last_rx_s: float = -math.inf

    def feed(self, data: bytes, now_s: float) -> bool:
        """Take a packet; False if it is corrupt, old, or from a second sender."""
        cmd = Command.unpack(data)
        if cmd is None:
            return False
        if self.last is not None:
            if cmd.session != self.last.session:
                if not self.tripped(now_s):      # the old sender is still talking
                    return False
            elif not _newer(cmd.seq, self.last.seq):
                return False
        self.last, self.last_rx_s = cmd, now_s
        return True

    def tripped(self, now_s: float) -> bool:
        return self.last is None or now_s - self.last_rx_s > self.timeout_s

    def command(self, now_s: float) -> tuple[float, float, bool]:
        """(speed, steer, tripped). Stale, missing, disabled or stop-flagged: speed 0."""
        if self.tripped(now_s):
            return 0.0, 0.0, True
        c = self.last
        if not (c.flags & ENABLE) or c.flags & STOP:
            return 0.0, c.steer_rad, False
        return c.speed, c.steer_rad, False


def ackermann_angles(steer_rad: float, wheelbase_m: float = 0.44,
                     kingpin_track_m: float = 0.532,
                     inner_max_deg: float = 43.0, outer_max_deg: float = 26.5
                     ) -> tuple[float, float]:
    """Bicycle-model steering angle -> (left, right) wheel angles in radians, + left.

    Each front wheel turns about its own kingpin on a circle through the rear axle's centre
    line; the two servos are set separately (BUILD_GUIDE). A request past the stops gives the
    tightest turn they allow, both wheels still on one turn centre."""
    if abs(steer_rad) < 1e-9:
        return 0.0, 0.0
    half = kingpin_track_m / 2
    # the tightest turn the stops allow (whichever wheel reaches its stop first)
    r_min = max(wheelbase_m / math.tan(math.radians(inner_max_deg)) + half,
                wheelbase_m / math.tan(math.radians(outer_max_deg)) - half)
    r = max(wheelbase_m / math.tan(min(abs(steer_rad), math.pi / 2 - 1e-6)), r_min)
    inner = math.atan(wheelbase_m / (r - half))
    outer = math.atan(wheelbase_m / (r + half))
    if steer_rad > 0:                                    # turning left: left wheel is inside
        return inner, outer
    return -outer, -inner
