"""The limits no plan may break, checked on the Jetson just before a command goes to the Pi.

The Pi enforces its own (e-stop, bumpers, watchdog: `link.py`), so a crashed Jetson still
stops the rover. This layer is about what only the Jetson knows: how much clear space the
cameras see ahead, where people are, and whether the perception is fresh.

- **Stopping distance.** At speed v the rover needs v * react_s + v^2 / (2 * brake) + margin
  to stop. The speed is capped so that fits inside the clear distance along the chosen arc.
  `brake_mps2` is the BUILD_GUIDE's "brake gently" figure (0.5 m/s^2, set for steep downhills);
  `react_s` covers camera, detection and the link (an assumption until timed on the rover).
  At 1.2 m/s that is about 2.1 m, inside the 4 m the local grid uses of the D435i's depth.
- **People.** Slower near people (`people_m`), and never faster than a walk among them.
- **Stale data.** No fresh perception for `stale_s` means stop: an old picture of the path is
  not a picture of the path.
- **Steering.** Clamped to the stops.
"""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass
class SafetyLimits:
    v_cruise: float = 1.2
    v_people: float = 0.6
    people_m: float = 2.5
    brake_mps2: float = 0.5
    react_s: float = 0.3
    margin_m: float = 0.3
    stale_s: float = 0.3
    # bicycle-model angle at the inner horn stop (local_plan.Vehicle.from_spec)
    max_steer_rad: float = math.atan(0.44 / (0.44 / math.tan(math.radians(43.0)) + 0.266))


def stopping_distance(v: float, lim: SafetyLimits) -> float:
    v = abs(v)
    return v * lim.react_s + v * v / (2 * lim.brake_mps2) + lim.margin_m


def max_safe_speed(free_m: float, lim: SafetyLimits) -> float:
    """The highest speed whose stopping distance fits in `free_m`."""
    room = free_m - lim.margin_m
    if room <= 0:
        return 0.0
    a, r = lim.brake_mps2, lim.react_s
    return a * (-r + math.sqrt(r * r + 2 * room / a))


@dataclass
class Verdict:
    speed: float
    steer_rad: float
    reasons: list[str]

    @property
    def limited(self) -> bool:
        return bool(self.reasons)


def supervise(speed: float, steer_rad: float, free_m: float, nearest_person_m: float,
              perception_age_s: float, lim: SafetyLimits | None = None) -> Verdict:
    lim = lim or SafetyLimits()
    reasons = []
    v = max(0.0, speed)                 # no reversing in this version
    if speed < 0:
        reasons.append("reverse not allowed")
    if perception_age_s > lim.stale_s:
        return Verdict(0.0, 0.0, reasons + [f"perception is {perception_age_s:.2f} s old"])
    if v > lim.v_cruise:
        v = lim.v_cruise
        reasons.append("cruise limit")
    if nearest_person_m < lim.people_m and v > lim.v_people:
        v = lim.v_people
        reasons.append(f"person within {lim.people_m:g} m")
    cap = max_safe_speed(free_m, lim)
    if v > cap:
        v = cap
        reasons.append(f"only {free_m:.1f} m clear")
    steer = max(-lim.max_steer_rad, min(lim.max_steer_rad, steer_rad))
    if steer != steer_rad:
        reasons.append("steering stop")
    return Verdict(v, steer, reasons)
