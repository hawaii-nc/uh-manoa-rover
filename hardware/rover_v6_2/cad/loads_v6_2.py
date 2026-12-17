"""Hand check of v6.2 as it is now: springs at all four wheels, bought lid hinges, plywood board, leaning corner posts.

    python cad/loads_v6_2.py      writes research/loads_v6_2.json and prints the table

20 kg of groceries, 45 kg in all: 107 N on each front wheel and 113 N on each rear one, standing (research/structure.md).
3 g bump = three times that. Curb drop = 503 N on one wheel (structure.md). Hit = 300 N straight back on one front wheel (estimate).
Safety factor = limit / number. These are beam and plate sums by hand, not a lab test and not a finite element run.
"""
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import drive_v6_2 as D  # noqa: E402
import front_v6_2 as F  # noqa: E402

G = 9.81
WF, WR = 107.0, 113.0                      # N per wheel, standing, 45 kg
WF0, WR0 = 58.0, 64.0                      # the same, no groceries
CASES = [("3 g bump", 3 * WF, 3 * WR), ("35 mm curb drop", 503.0, 503.0)]
HIT = 300.0
Y_W, HALF = F.WHEEL_Y, F.BL / 2                # front wheel centre, beam end
AL_PLATE, AL_BEAM, AL_RAIL = 276.0, 205.0, 145.0          # 6061-T6; MISUMI 2040 (catalogue); 6063-T5
ROD, SCREW = 400.0, 450.0                  # hardened shaft, its softer middle, at least; A2-70 stainless yield
ALONG, ACROSS = 34.0, 23.0                 # printed PETG along and across the layers (Bambu PETG HF sheet)
TNUT = 1500.0                              # M5 T-nut pull, N, estimate
W_ROD = math.pi * 12 ** 3 / 32
I_BEAM, C_BEAM, W_2020 = 51300.0, 20.0, 740.0
rows = []


def row(part, case, number, unit, limit, what):
    rows.append(dict(part=part, case=case, number=round(number, 1), unit=unit, limit=limit, limit_is=what, sf=round(limit / number, 2)))


ride = {}
for k, wf, wr in (("loaded", WF, WR), ("empty", WF0, WR0)):
    f, r = F.loads(wf), D.loads(wr)
    ride[k] = dict(front_mm_left=round(f[0], 1), rear_mm_left=round(r[0], 1), front_spring_N=round(f[1]), rear_springs_N=[round(v) for v in r[1]])

# ---------------------------------------------------------------- springs, squashed as far as the rubber stops let them
top_f = F.SPR["rate"] * (F.SPR["free"] - F.spring_len(F.STAND - F.BUMP_F))
row("front springs", "wheel all the way up", top_f, "N", F.SPR["most"], "maker's highest load")
row("rear springs", "wheel all the way up", max(D.SPRING["rate"] * (D.SPRING["free"] - D.spring_len(i, 0)) for i in (0, 1)), "N", D.SPRING["most"], "maker's highest load")

# ---------------------------------------------------------------- the rubber has to touch before a spring is at its shortest
def touch(peg_top):
    """mm the wheel moves up from standing before the rubber (bottom at RAIL_Z - 15.5) is touched."""
    for k in range(0, 3000):
        if peg_top(D.STAND - k / 100) >= D.RAIL_Z[0] - F.BUMPER[1]:
            return k / 100
    return None


up_f = touch(lambda d: F.at(190, F.TOP[1] + F.SEAT_T + F.PEG, d)[1])
up_r = touch(lambda d: D.at(D.AX, 112.0, d)[1] + D.SP_OD / 2)
ride["rubber_touches_mm_up"] = dict(front=round(up_f, 1), rear=round(up_r, 1), full_front=F.BUMP_F, full_rear=D.BUMP)
assert up_f < F.BUMP_F - 2 and F.spring_len(D.STAND - up_f) > F.SPR["least"] + 2, "front rubber too late"
assert up_r < D.BUMP - 2 and min(D.spring_len(i, D.STAND - up_r) for i in (0, 1)) > D.SPRING["least"] + 2, "rear rubber too late"

# ---------------------------------------------------------------- front axle: hangs on two springs and tips about the back block
for case, f, r in CASES:
    s = f * (F.KX - F.BACK[0]) / (190 - F.BACK[0])                    # spring plus rubber stop, each side
    back = 2 * (s - f)
    row("front beam, 2040 upright", case, f * (Y_W - F.SPR_Y) * C_BEAM / I_BEAM * 1.1, "MPa", AL_BEAM, "yield, 10 % added for bolt holes")
    row("kingpin plate, 1/4 in", case, f * (F.KY - HALF) / (50 * F.T ** 2 / 6), "MPa", AL_PLATE, "6061-T6 yield")
    row("kingpin bearings, side load", case, f * (Y_W - F.KY) / 48.0, "N", 1370.0, "static rating")
    row("knuckle body (print)", case, f * (Y_W - F.KY) / (30 * 40 ** 2 / 6 * 0.6), "MPa", ACROSS, "PETG across the layers, solid")
    row("front pivot rod, 12 mm", case, back * (F.KP_X[0] - F.BACK[0]) / W_ROD, "MPa", ROD, "hardened shaft")
    row("side rail over the front spring", case, s * 60 / W_2020, "MPa", AL_RAIL, "6063-T5 yield; spring to corner post or cross rail, 60 mm")

# one front wheel hits: the rod turns in the plan view until the kingpin plate meets the axle stop
free = 2.7                                                            # mm, at the plate's back edge, y 211
EI = 210000 * math.pi * 12 ** 4 / 64
a, b, span = F.KP_X[0] - F.BACK[0], F.KP_X[1] - F.KP_X[0], F.GUIDE_X[0] + 3 - F.BACK[0]
yaw_per_N = a ** 2 * (a + b) / (3 * EI) / span                        # radians per N at the back block
rb = min(HIT * Y_W / span, (free / 211.0) / yaw_per_N)
row("front pivot rod, 12 mm", "one front wheel hits, 300 N", rb * a / W_ROD, "MPa", ROD, "hardened shaft; the axle stop takes the rest")
stop = (HIT * Y_W - rb * span) / 211.0
row("axle stop, 1/4 in", "one front wheel hits, 300 N", max(stop, 1) * 80 / (F.T * 60 ** 2 / 6), "MPa", AL_PLATE, "6061-T6 yield")
row("axle stop screws, M5 T-nuts", "one front wheel hits, 300 N", max(stop, 1) * 80 / 38.0, "N", TNUT, "T-nut pull, estimate")
row("guide plate, 1/4 in", "one front wheel hits, 300 N", rb * 30 / (24 * F.T ** 2 / 6) / 4, "MPa", AL_PLATE, "6061-T6 yield")
t = HIT * Y_W
row("pillow blocks", "one front wheel hits, 300 N", t / b, "N", 2400.0, "static rating")
row("pivot plate, 1/4 in", "one front wheel hits, 300 N", t / b * 60 / (F.T * 78 ** 2 / 6), "MPa", AL_PLATE, "6061-T6 yield")
for case, tq in (("servo flat out, 5.4 N m", 5400 * 30 / 20), ("one front wheel hits, 300 N", HIT * (Y_W - F.KY))):
    n = tq / F.STOP_R
    w = 2 * (11.5 - (14 - 8) / (18.5 - 8) * (11.5 - F.LUG_W / 2))
    row("stop lug on knuckle (print)", case, n * 8 / (6.6 * w ** 2 / 6), "MPa", ALONG, "PETG along the layers, solid")
    row("steering stop screw, M5", case, n * 3.0 / (math.pi * 4.13 ** 3 / 32), "MPa", SCREW, "A2-70 stainless yield")
push = 5400 / 20
row("servo bracket (print)", "servo flat out, 5.4 N m", push * 40 / 2 / (37 * 9 ** 2 / 6), "MPa", ALONG, "along the layers, solid")
row("steering servo, 5.4 N m", "13 mm lip taken square", 3.62, "N m", 5.4, "stall torque at 7.4 V")

# ---------------------------------------------------------------- rear arm
lever, reach = D.PIV[0] - D.AX, D.WHEEL_CY - D.SK_Y[1]
apart = D.SK_Y[1] - D.SK_Y[0]
h = 60.0
for case, f, r in CASES:
    s = sum(D.loads(r)[1]) if D.loads(r) else r * 1.15
    pull = r * reach / apart + abs(s - r) / 2                          # worst shaft support
    row("rear arm plates, 1/4 in", case, r * reach / 76.0 * lever / (D.T * h ** 2 / 6) + r * lever / 4 / (D.T * h ** 2 / 6), "MPa", AL_PLATE, "6061-T6 yield")
    row("rear arm rod, 12 mm", case, pull * 20 / W_ROD, "MPa", ROD, "hardened shaft")
    row("rear arm bushes", case, pull / (12 * 10), "MPa", 20.0, "a fifth of igus G's 80 to 100 MPa static limit (estimate)")
    row("shaft support screws, 2 x M5", case, pull / 2, "N", TNUT, "T-nut pull, estimate")
    row("short rail of the rear arm", case, pull * 25 * 145 / 170 / W_2020, "MPa", AL_RAIL, "6063-T5 yield")
    row("rear hex bearings (am-2986)", case, r * (D.WHEEL_CY - (D.IN_Y[0] + 4)) / (D.OUT_Y[1] - D.IN_Y[0] - 8), "N", 2220.0, "maker static rating")
    row("side rail at the rear arm", case, (pull * 35 + s * 0.5 * 34) / W_2020, "MPa", AL_RAIL, "6063-T5 yield")

# ---------------------------------------------------------------- crate, posts, lid, battery
p = 20 * G * 3 / 2 / 2
row("corner post (print)", "3 g, half the crate on one beam", p * 59 / (20 * 27 ** 2 / 6), "MPa", ALONG, "along the layers; hinge at the rail, stiff at the beam")
row("corner post screws, 2 x M5", "3 g, half the crate on one beam", p * 59 / 45 / 2, "N", TNUT, "T-nut pull, estimate")
row("deck post (print)", "3 g, half the crate on one beam", 3.4, "MPa", ALONG, "structure.md, unchanged part")
row("deck beam, 2020", "3 g, half the crate as one point", p * 2 * 290 / 4 / W_2020, "MPa", AL_RAIL, "6063-T5 yield")
row("battery straps, 2", "3 g straight up", 3.5 * G * 3 / 2, "N", 2224.0, "500 lb working load each")
row("wood screws in the battery strips, 8", "3 g straight up", 3.5 * G * 3 / 8, "N", 220.0, "no. 10 x 1/2 in in plywood (estimate)")
row("lid hinge screws, 4 at the body", "open lid pushed, 50 N at its edge", 50 * 200 / 30 / 4, "N", 400.0, "12 mm washer on 4 mm of PETG (estimate)")
row("lid latches, 2", "lid lifted by its edge, 200 N", 100, "N", 578.0, "130 lb each, maker")
json.dump(dict(ride=ride, rows=rows), open(os.path.join(HERE, "..", "research", "loads_v6_2.json"), "w"), indent=1)
if __name__ == "__main__":
    print(json.dumps(ride))
    for r in sorted(rows, key=lambda r: r["sf"]):
        print(f"{r['part']:38s}{r['case']:36s}{r['number']:8} {r['unit']:4s} limit {r['limit']:<7} SF {r['sf']}")
