"""Can two goBILDA 5203 Yellow Jacket motors (99.5:1, 60 rpm) drive Campus Rover v6?

    python cad/drive_check_v6.py [--out drive_check.json]

No CAD libraries. A brushed DC gearmotor at a fixed supply is close to linear: speed falls and current rises in
proportion to load torque between the maker's no-load and stall points. Every motor number is from goBILDA's spec
sheets; every rover number says where it comes from; ASSUMED marks what nobody has measured yet.

The rover is rear-wheel drive (the two 5203s, one per rear wheel); the front wheels steer and roll.
"""
import argparse
import json
import math
import os

HERE = os.path.dirname(os.path.abspath(__file__))
G = 9.81

# goBILDA 5203 series at 12 V (spec sheets, gobilda.com/content/spec_sheets/5203-2402-<ratio>_spec_sheet.pdf).
# The no-load current (0.25 A) and stall current (9.2 A) are the same motor (RS-555) for every ratio.
MOTORS = {
    "5203-2402-0100": {"ratio": 99.5, "rpm": 60.0, "stall_kgcm": 133.2},   # the two you have
    "5203-2402-0071": {"ratio": 71.2, "rpm": 84.0, "stall_kgcm": 93.6},
    "5203-2402-0051": {"ratio": 50.9, "rpm": 117.0, "stall_kgcm": 68.4},
    "5203-2402-0027": {"ratio": 26.9, "rpm": 223.0, "stall_kgcm": 38.0},
    "5203-2402-0019": {"ratio": 19.2, "rpm": 312.0, "stall_kgcm": 24.3},
}
HAVE = "5203-2402-0100"
V_NOM = 12.0
I0, I_STALL = 0.25, 9.2                # A, no load and stall at 12 V
ENCODER_PPR_MOTOR = 28                 # counts per motor revolution (quadrature), spec sheet

# The rover
WHEEL_D = 0.1524                       # 6 in wheel (design_v5.WHEEL_D)
MASS = 25.0                            # ASSUMED: v5 estimate 12-13 kg empty + about 12 kg carried in the tote
REAR_SHARE = 0.55                      # ASSUMED: share of the weight on the driven rear wheels (battery at the rear)
CRR = 0.03                             # ASSUMED: rolling resistance of a hard rubber tyre on concrete / asphalt
ACCEL = 0.5                            # ASSUMED: m/s2 wanted when pulling away, also up the steepest slope
MU_DRY, MU_WET = 0.60, 0.60 * 0.65     # walkway friction, low end of the range in src/campus_rover/physics.py
                                       # (placeholders there until measured), and the wet multiplier
LIPS_MM = (6.0, 13.0)                  # ADA: 1/4 in vertical lip allowed, 1/2 in with a bevel (curb ramps, joints)
CURRENT_LIMIT = 4.5                    # A per motor, set in the RoboClaw: 2 x 4.5 = 9 A, inside the 12 V supply's
                                       # 10 A (Mean Well DDR-120C-12: 10 A rated, 15 A for 3 s)
SUPPLY_A = 10.0


def site_limits(site="uh_manoa"):
    """speed_mps and max_slope from sites/<site>/site.yaml (plain text read, no YAML library needed)."""
    path = os.path.join(HERE, "..", "..", "..", "sites", site, "site.yaml")
    out = {}
    for line in open(path):
        s = line.strip()
        for k in ("speed_mps", "max_slope"):
            if s.startswith(k + ":") and k not in out:
                out[k] = float(s.split(":", 1)[1].split("#")[0])
    return out


def motor(name):
    m = MOTORS[name]
    t_stall = m["stall_kgcm"] * G / 100.0                                  # N m
    return {"name": name, "ratio": m["ratio"], "w0": m["rpm"] * 2 * math.pi / 60, "t_stall": t_stall,
            "kt": t_stall / (I_STALL - I0)}                                # N m per A at the output shaft


def operating_point(mot, wheel_torque):
    """Speed (m/s), current (A) and share of stall for one motor giving `wheel_torque` (N m) at 12 V."""
    share = wheel_torque / mot["t_stall"]
    w = mot["w0"] * (1 - share)
    return {"torque_nm": round(wheel_torque, 3), "share_of_stall": round(share, 3),
            "speed_mps": round(max(w, 0.0) * WHEEL_D / 2, 3), "current_a": round(I0 + wheel_torque / mot["kt"], 2)}


def road_force(slope, accel=0.0, mass=MASS):
    a = math.atan(slope)
    return mass * G * (math.sin(a) + CRR * math.cos(a)) + mass * accel


def lip_torque(h_mm, mass=MASS):
    """Torque one driven rear wheel needs to roll up onto a square lip of height h (quasi-static: the wheel pivots
    on the edge), and the friction it needs at that edge."""
    r = WHEEL_D / 2 * 1000
    th = math.acos((r - h_mm) / r)
    w = mass * G * REAR_SHARE / 2
    return w * WHEEL_D / 2 * math.sin(th), math.tan(th)


def check(name=HAVE, site="uh_manoa"):
    lim = site_limits(site)
    mot = motor(name)
    r = WHEEL_D / 2
    flat = operating_point(mot, road_force(0.0) * r / 2)
    slope = operating_point(mot, road_force(lim["max_slope"]) * r / 2)
    slope_acc = operating_point(mot, road_force(lim["max_slope"], ACCEL) * r / 2)
    lips = []
    for h in LIPS_MM:
        t, mu = lip_torque(h)
        lips.append({"lip_mm": h, **operating_point(mot, t), "friction_needed": round(mu, 2),
                     "grips_dry": mu <= MU_DRY, "grips_wet": mu <= MU_WET})
    t_lim = (CURRENT_LIMIT - I0) * mot["kt"]
    traction = REAR_SHARE * MASS * G
    push_lim = 2 * t_lim / r
    out = {
        "motor": name, "gear_ratio": mot["ratio"],
        "no_load_speed_mps": round(mot["w0"] * r, 3),
        "stall_torque_nm": round(mot["t_stall"], 2),
        "assumed": {"mass_kg": MASS, "rear_share": REAR_SHARE, "rolling_resistance": CRR, "accel_mps2": ACCEL,
                    "friction_dry": MU_DRY, "friction_wet": round(MU_WET, 2)},
        "site": {"site": site, **lim},
        "flat_cruise": flat,
        "steepest_slope_cruise": slope,
        "steepest_slope_pulling_away": slope_acc,
        "lips": lips,
        "current_limit_a": CURRENT_LIMIT,
        "torque_at_current_limit_nm": round(t_lim, 2),
        "push_at_current_limit_n": round(push_lim, 1),
        "rear_wheels_slip_at_n": {"dry": round(traction * MU_DRY, 1), "wet": round(traction * MU_WET, 1)},
        "steepest_slope_at_current_limit": round(math.tan(math.asin(min(1.0, push_lim / (MASS * G) - CRR))), 3),
        # before the rear wheels slip: push = share * m g cos(a) * mu >= m g (sin a + Crr cos a)
        "steepest_slope_before_slip": {"dry": round(MU_DRY * REAR_SHARE - CRR, 3),
                                       "wet": round(MU_WET * REAR_SHARE - CRR, 3)},
        "supply_peak_a": round(2 * CURRENT_LIMIT, 1), "supply_rated_a": SUPPLY_A,
        "encoder_counts_per_wheel_rev": round(ENCODER_PPR_MOTOR * mot["ratio"], 1),
        "mm_per_count": round(math.pi * WHEEL_D * 1000 / (ENCODER_PPR_MOTOR * mot["ratio"]), 3),
    }
    # enough torque: the steepest slope while pulling away under 30 % of stall, each lip under 50 %, and all of it
    # inside the RoboClaw's current limit (above it the motor cannot give the torque)
    ok_torque = slope_acc["share_of_stall"] < 0.3 and all(x["share_of_stall"] < 0.5 for x in lips)
    in_limit = all(x["current_a"] < CURRENT_LIMIT for x in [slope_acc, *lips])
    out["can_drive_the_rover"] = bool(ok_torque and in_limit)
    out["reaches_site_speed"] = slope["speed_mps"] >= lim["speed_mps"]
    out["verdict"] = (
        f"Torque: {'yes' if out['can_drive_the_rover'] else 'no'}. Up the steepest slope the site allows "
        f"({lim['max_slope']:.1%}) while pulling away, each motor gives {slope_acc['torque_nm']:.2f} N m, "
        f"{slope_acc['share_of_stall']:.0%} of stall, at {slope_acc['current_a']:.1f} A. "
        f"Speed: {'yes' if out['reaches_site_speed'] else 'no'}. Top speed is {flat['speed_mps']:.2f} m/s on the "
        f"flat and {slope['speed_mps']:.2f} m/s up {lim['max_slope']:.1%}, against the {lim['speed_mps']:.1f} m/s "
        f"the site plans with (sites/{site}/site.yaml speed_mps).")
    return out


def compare(site="uh_manoa"):
    """The same checks for the other 5203 ratios, to show what a faster gearbox would trade."""
    rows = []
    for n in MOTORS:
        c = check(n, site)
        rows.append({"motor": n, "ratio": c["gear_ratio"], "flat_mps": c["flat_cruise"]["speed_mps"],
                     "slope_mps": c["steepest_slope_cruise"]["speed_mps"],
                     "slope_pulling_away_share_of_stall": c["steepest_slope_pulling_away"]["share_of_stall"],
                     "slope_pulling_away_a": c["steepest_slope_pulling_away"]["current_a"],
                     "lip_6mm_a": c["lips"][0]["current_a"],
                     "lip_13mm_share_of_stall": c["lips"][-1]["share_of_stall"],
                     "can_drive_the_rover": c["can_drive_the_rover"]})
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", default=os.path.join(HERE, "..", "drive_check.json"))
    ap.add_argument("--site", default="uh_manoa")
    a = ap.parse_args()
    res = check(HAVE, a.site)
    res["other_5203_ratios"] = compare(a.site)
    json.dump(res, open(a.out, "w"), indent=1)
    print(res["verdict"])
    for row in res["other_5203_ratios"]:
        print(f"  {row['motor']} {row['ratio']:5.1f}:1  flat {row['flat_mps']:.2f} m/s  slope {row['slope_mps']:.2f}"
              f" m/s  pulling away up the slope {row['slope_pulling_away_share_of_stall']:.0%} of stall"
              f" {row['slope_pulling_away_a']:.1f} A  6 mm lip {row['lip_6mm_a']:.1f} A"
              f"  {'drives it' if row['can_drive_the_rover'] else 'too weak at the current limit'}")


if __name__ == "__main__":
    main()
