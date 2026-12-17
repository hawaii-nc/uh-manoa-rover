"""Hand the simulator what it needs from the CAD: sim/geometry.json.

    python cad/cad_to_sim.py            after assemble_v6_2.py

Points are where they sit standing with 20 kg aboard, mm. The simulator and the training code read this file only.
"""
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import drive_v6_2 as D  # noqa: E402
import front_v6_2 as F  # noqa: E402

WORK = os.environ.get("ROVER_V6_2_WORK", os.path.expanduser("~/rover_v6_2_work"))


def main():
    parts = [{k: m[k] for k in ("name", "how", "min", "max", "vol_cm3")} for m in json.load(open(os.path.join(WORK, "parts.json")))]
    st, ym = D.STAND, sum(D.RAIL_Y) / 2
    P = {"rear_pivot": (D.PIV[0], ym, D.PIV[1])}
    x, z = D.at(D.AX, D.AZ, st)
    P["rear_axle"] = (x, D.WHEEL_CY, z)
    for i in (0, 1):
        x, z = D.at(D.SEATS[i], D.AZ, st)
        P[f"rear_foot_{i + 1}"] = (x, ym, z)
        P[f"rear_cap_{i + 1}"] = (D.seat_x(i), ym, D.RAIL_Z[0] - D.SEAT_T - D.SEAT_H)
    x, z = D.at(D.AX, 112.0, st)                                                # the spacer that meets the rubber
    P["rear_rubber_low"] = (x, ym, z + D.SP_OD / 2)
    P["rear_rubber_top"] = (D.AX + 2, ym, D.RAIL_Z[0])
    rot = lambda d: math.radians(D.angle(d) - D.angle(st))                      # noqa: E731
    arm = [-math.degrees(rot(st + D.DROOP)), -math.degrees(rot(st - D.BUMP - 1.5))]            # + is up
    tip0 = F.tip(st)
    P["front_pivot"] = (F.BACK[0], 0, F.BACK[1])
    for n, (x, y, z) in {"beam_mid": (190, 0, 77), "kingpin": (F.KX, F.KY, D.AZ), "kingpin_low": (F.KX, F.KY, 44), "front_wheel": (F.KX, F.WHEEL_Y, D.AZ), "front_seat": (190, F.SPR_Y, F.TOP[1] + F.SEAT_T),
                         "front_peg": (190, F.SPR_Y, F.TOP[1] + F.SEAT_T + F.PEG)}.items():
        a = F.at(x, z, st)
        P[n] = (a[0], y, a[1])
    P["front_cap"] = (F.ring_x(), F.SPR_Y, D.RAIL_Z[0] - F.SEAT_T)
    P["front_rubber_top"] = (F.ring_x(), F.SPR_Y, D.RAIL_Z[0])
    a = math.radians(tip0)
    Rt = np.array([[math.cos(a), 0, math.sin(a)], [0, 1, 0], [-math.sin(a), 0, math.cos(a)]])             # frame vector -> axle body, rod along x
    cams = {n: (p, q) for n, p, q in (("cam_front", (339.0, 0, 450), (.9903, 0, -.1392)), ("cam_left", (271.4, 232.4, 450), (.3387, .9306, -.1392)),
                                      ("cam_right", (271.4, -232.4, 450), (.3387, -.9306, -.1392)), ("cam_rear", (-339.0, 0, 450), (-.9903, 0, -.1392)))}
    g = dict(parts=parts, points={k: [round(float(v), 4) for v in p] for k, p in P.items()}, arm_range=[round(v, 4) for v in arm],
             tip_range=[round(-(F.tip(st) - F.tip(st + F.DROOP_F)), 4), round(F.tip(st - F.BUMP_F - 1.5) - F.tip(st), 4)], axle_tip_deg=tip0, axle_rot=Rt.tolist(),
             rear_free=D.SPRING["free"], front_free=F.SPR["free"], rear_rubber_len=D.BUMPER[1], front_rubber_len=F.BUMPER[1], cameras=cams)
    json.dump(g, open(os.path.join(HERE, "..", "sim", "geometry.json"), "w"))
    print({k: v for k, v in g.items() if k not in ("parts", "cameras")})


if __name__ == "__main__":
    main()
