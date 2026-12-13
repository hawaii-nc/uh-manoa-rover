"""
Virtual step-by-step build of rover v4.4 (rear hub-motor drive, servo-steered front wheels on a rocking axle).

For every bolt with a fixed spot it casts a line through the model to measure what the bolt clamps, picks a stock
length (checking T-nut engagement and bottoming out in the 2020 slot), and checks that a hex key can reach the head
and a nut driver can reach the nut with only the parts installed so far. Writes out/build_steps.json and prints a report.
"""
import json, math, collections
import cadquery as cq
import rover_v4 as R

P = {p["name"]: p for p in R.parts}
S = {n: (p["wp"].val() if len(p["wp"].vals()) == 1 else cq.Compound.makeCompound(p["wp"].vals())) for n, p in P.items()}
B = {n: s.BoundingBox() for n, s in S.items()}

STEPS = [
    ("Frame", ["rail_", "bracket_"], "Cut the 2020 with the printed saw guide: 2 x 640, 4 x 429 and 4 x 360 mm (deck beams). Square the ends with a file."),
    ("Rear suspension, front steering axle, bumper",
     ["pivot_bracket", "swing_arm", "hub_motor", "clamp_cap", "bumper_", "rod_support", "pivot_", "rod_collar", "front_axle_beam",
      "c_hub", "knuckle", "kingpin", "stub_axle", "front_wheel", "servo_left", "servo_right", "servo_horn", "pushrod", "roll_stop"],
     "Rear: print the axle gauge set first and set AXLE_FLATS / AXLE_ACROSS_FLAT to the one that fits your motors; two 608s per arm. "
     "Front: build the axle on the bench (beam, pivot hub with its two 6001s, C-hubs, knuckles, wheels, servos), then hang it: "
     "rod supports on the cross rails, then slide the rod in through collar, support, collar, hub, collar, support, collar. "
     "Lock the two inner collars against the hub and the two outer ones against the supports. "
     "Centre both servos (1500 us) before fitting the horns, horns pointing straight forward."),
    ("Floor sheet", ["floor_sheet", "gland_"], "Feed the hub motor cables up through the rear glands and the servo leads up through the front ones, "
     "with a slack loop under the floor so the arms and the front axle can move."),
    ("Tub corners, clips, shock towers", ["former_tub_bottom", "wall_clip_", "shock_tower", "shock_"], "Shocks go in last: lower eye to the arm, upper eye to the tower."),
    ("Bay plates and supports", ["plate_", "battery_cradle", "phone_tray", "rear_bridge", "deck_post"],
     "Plates before boards, so the hex key reaches every bolt."),
    ("Tub band", ["tub_band", "tub_splice", "former_tub_top", "tub_intake_grille", "tub_exhaust_grille", "fan_plate", "bay_fan", "fender_",
                  "usb_hub_bracket", "latch_body", "hinge_tub", "ac_inlet", "inlet_"],
     "Wrap each half round the formers, splice, then drill through sheet and print together."),
    ("Electronics", ["raspberry", "regulator", "servo_regulator", "servo_fuse", "imu", "rf_", "level", "esp32", "tracker", "motor_driver",
                     "battery_36v", "fuse", "usb_hub_4port",
                     "phone_celero"], "Wire per the wiring diagram. Tracker switch off until the ESP32 is flashed."),
    ("Cargo deck, charger, bin", ["deck_beam", "charger_42v", "bin_"],
     "Bolt the four deck beams on, slide the charger in under the rear bridge from the front, then drop the bin in. Build the bin on a table first."),
    ("Hood shell (upside down on a table)", ["hood_former", "hood_band", "hood_splice", "hood_seam", "hood_cap", "hood_lid"],
     "Caps on the band first, then lay the folded lid over them and bolt the hems."),
    ("Hood fit-out", ["hood_stereo", "hood_pod", "cam_", "hood_gps", "gps_", "hood_estop", "estop_"], "Leave a slack loop in every hood cable at the hinge side."),
    ("Hinge and close", ["hood_hinge", "keeper_"], "M5 x 40 hinge pins. Check the hood swings fully open before final tightening."),
]
step_of = {}
for i, (_, pats, _) in enumerate(STEPS):
    for n in P:
        if n not in step_of and any(n.startswith(p) for p in pats):
            step_of[n] = i
missing = [n for n in P if n not in step_of]
assert not missing, missing
HOOD_STEPS = {8, 9}


def present(step):
    """Parts in place when doing `step`. Hood steps are a sub-assembly on the table."""
    if step in HOOD_STEPS:
        return [n for n, s in step_of.items() if s in HOOD_STEPS and s <= step]
    return [n for n, s in step_of.items() if s <= step and s not in HOOD_STEPS]


def V(*a):
    return cq.Vector(*a)


def overlap(a, b):
    return not (a.xmin > b.xmax or b.xmin > a.xmax or a.ymin > b.ymax or b.ymin > a.ymax or a.zmin > b.zmax or b.zmin > a.zmax)


def cast(H, d, L, names, r=0.4):
    H, d = V(*H), V(*d).normalized()
    line = cq.Solid.makeCylinder(r, L, H - d * 0.1, d)
    lb = line.BoundingBox()
    out = []
    for n in names:
        if not overlap(lb, B[n]):
            continue
        x = S[n].intersect(line)
        for sol in x.Solids():
            v = sol.Volume()
            if v < 0.05:
                continue
            ln = v / (math.pi * r * r)
            s = (sol.Center() - H).dot(d)
            out.append((s - ln / 2, s + ln / 2, n))
    return sorted(out)


def perp(d):
    d = V(*d).normalized()
    a = V(1, 0, 0) if abs(d.x) < 0.9 else V(0, 1, 0)
    u = d.cross(a).normalized()
    return [u, d.cross(u).normalized()]


def cast_multi(H, d, L, names, off=3.5):
    """Cast four lines around the bolt hole, where the head and nut actually bear."""
    u, w = perp(d)
    out = []
    for o in (u, u * -1, w, w * -1):
        Ho = V(*H) + o * off
        out.append(cast((Ho.x, Ho.y, Ho.z), d, L, names))
    return out


def walk(hits, kind):
    end, stack = 0.0, []
    for s0, s1, n in hits:
        if s0 > end + 0.8:
            break
        if kind == "tnut" and n.startswith(("rail_", "deck_beam")):
            break
        if n.startswith(("hub_motor", "cam_", "battery_36v")):
            break
        stack.append(n)
        end = max(end, s1)
    return end, stack


def clear(H, d, L, r, names):
    H, d = V(*H), V(*d).normalized()
    cylz = cq.Solid.makeCylinder(r, L, H, d)
    cb = cylz.BoundingBox()
    hits = []
    for n in names:
        if overlap(cb, B[n]) and S[n].intersect(cylz).Volume() > 2.0:
            hits.append(n)
    return hits


STD = {"M3": [6, 8, 10, 12, 16, 20, 25], "M4": [8, 10, 12, 16, 20, 25, 30], "M5": [8, 10, 12, 14, 16, 20, 25],
       "M6": [25, 30, 35, 40, 45, 50], "M8": [20, 25, 40, 45, 50, 55, 60], "1/2in": [101.6, 108.0, 114.3, 127.0]}
NUT = {"M3": 4.0, "M4": 4.8, "M5": 5.0, "M6": 5.0, "M8": 6.5, "1/2in": 8.7}
LIP, SLOT = 1.8, 6.0                       # 2020 slot: lip thickness, deepest a screw tip can go below the face

bolts = []


def bolt(step, kind, size, H, d, label, expect=None, after=(), grip=None):
    bolts.append(dict(step=step, kind=kind, size=size, H=H, d=d, label=label, expect=expect, after=after, fixed_grip=grip))


# ---- step 2: rear suspension, front steering axle ----
for s in (1, -1):
    for sx in (-1,):
        for xx in (R.PIV_X - 18, R.PIV_X + 12):
            bolt(1, "tnut", "M5", (sx * xx, s * R.RAIL_Y, R.RAIL_BOT - 8), (0, 0, 1), "pivot bracket to long rail (before the arm)", after=("swing_arm", "hub_motor", "clamp_cap"))
        for x, y in R.THRU:
            bolt(1, "pocket", "M6", (sx * x, s * y, R.CAP_Z0 + 5.0), (0, 0, 1), "axle clamp: cap to swing arm, nut in the arm's hex pocket")
        bolt(1, "pocket", "M8", (sx * R.PIV_X, s * R.PIV_Y[0], R.PIV_Z), (0, s, 0), "pivot bolt through 2 x 608 bearings, captive nut in the outer cheek",
             grip=R.PIV_Y[3] - 6.5 - R.PIV_Y[0])
    yc = s * 150.0
    for dy in (-8, 8):
        bolt(1, "tnut", "M5", (R.FCR, yc + dy, R.RAIL_BOT - 10), (0, 0, 1), "bumper block to front cross rail")
    # front axle
    for xr in (R.CROSS_X[2], R.CROSS_X[3]):
        bolt(1, "tnut", "M5", (xr, s * 17, 114.0), (0, 0, 1), "rod support up into cross rail")
    bolt(1, "tnut", "M5", (R.BEAM_FX, s * 13, 124.0), (0, 0, -1), "pivot hub down into the axle beam (bench)")
    bolt(1, "tnut", "M5", (R.BEAM_FX, s * R.C_HUB_BOLTS[0], R.BEAM_FZ + 14), (0, 0, -1), "C-hub down into the axle beam (bench)")
    bolt(1, "tnut", "M5", (176.0, s * R.C_HUB_BOLTS[1], R.BEAM_FZ), (1, 0, 0), "C-hub into the back of the axle beam (bench)")
    bolt(1, "pocket", "M8", (R.KP_X, s * R.KP_Y, R.EAR_HI[1] - 6), (0, 0, -1), "kingpin, top: through 608 + washer, nut in the knuckle",
         grip=R.EAR_HI[1] - 6 - (87.0 + 6.8))
    bolt(1, "pocket", "M8", (R.KP_X, s * R.KP_Y, R.EAR_LO[0] + 6), (0, 0, 1), "kingpin, bottom: through 608 + washer, nut in the knuckle",
         grip=59.5 - (R.EAR_LO[0] + 6))
    bolt(1, "nut", "1/2in", (R.KP_X, s * (R.FW_Y + R.FW_HUB / 2), R.FW_Z), (0, -s, 0), "stub axle through wheel and knuckle, nylon jam nut inboard",
         grip=R.FW_Y + R.FW_HUB / 2 - R.FW_LO)
    for xx in (R.SV_X - 13.5, R.SV_X + 33.5):
        for dy in (-5, 5):
            bolt(1, "selftap", "M3", (xx, s * (R.SV_Y + dy), 70.0), (0, 0, 1), "servo ear up into the C-hub cradle", grip=2.5,
                 after=("servo_horn", "pushrod"))
# ---- step 3: formers + clips ----
for x, y in R.FORMER_BOLTS:
    bolt(3, "tnut", "M5", (x, y, R.Z0 + R.CP + R.FT), (0, 0, -1), "bottom corner former to long rail")
for nm, _, (x, y) in R.CLIPS:
    bolt(3, "tnut", "M5", (x, y, R.Z0 + R.CP + 4), (0, 0, -1), "wall clip to rail")
# ---- step 4: plates ----
zt = R.z_pl + R.PT
for (x, y) in R.plate_bolts:
    hits = min(cast_multi((x, y, zt), (0, 0, -1), 30, [n for n in P if n.startswith("rail_")]), key=lambda h: h[0][0] if h else 99)
    if hits and hits[0][0] < 12:
        bolt(4, "tnut", "M5", (x, y, zt), (0, 0, -1), "plate to cross rail")
    else:
        bolt(4, "nut", "M4", (x, y, zt), (0, 0, -1), "plate corner through the floor (fender washer underneath)")
# ---- step 5: tub band ----
for side, s in (("left", 1), ("right", -1)):
    yc = s * 90.0
    for zz in (R.ZR - 36, R.ZR - 24):
        for dy in (-14, 14):
            bolt(5, "nut", "M4", (-R.BL / 2 - 4, yc + dy, zz), (1, 0, 0), "hinge leaf to tub band")
    for zz in (R.ZR + 24, R.ZR + 38):
        for dy in (-14, 14):
            bolt(10, "nut", "M4", (-R.BL / 2 - 4, yc + dy, zz), (1, 0, 0), "hinge leaf to hood band")
    for dy in (-8, 8):
        bolt(5, "nut", "M3", (R.BL / 2 + 1.5, yc + dy, R.ZR - 31), (-1, 0, 0), "draw latch body to tub band")
        bolt(10, "nut", "M3", (R.BL / 2 + 1.5, yc + dy, R.ZR + 16), (-1, 0, 0), "draw latch keeper to hood band")
    for xx in R.FENDER_X:
        bolt(5, "nut", "M4", (-xx, s * (R.BW / 2 + 4.2), R.AXLE_Z + R.FR + 22), (0, -s, 0), "rear fender to tub band")
    for x in R.CLIP_X:
        for dz in (16, 32):
            bolt(5, "nut", "M4", (x, s * R.BW / 2, R.Z0 + R.CP + dz), (0, -s, 0), "band to wall clip (drill on assembly)")
for x in (R.HX0 + 5, R.HX0 + R.HUB[0] - 5):
    bolt(5, "nut", "M4", (x, R.BW / 2, R.HZ0 + R.HUB[2] + 9), (0, -1, 0), "USB hub bracket through band")
for sx, sy in R.CORNERS.values():
    for th in (30, 60):
        u = (math.cos(math.radians(th)) * sx, math.sin(math.radians(th)) * sy, 0)
        c = (sx * R.CX, sy * R.CY)
        for zz, st in ((R.Z0 + R.CP + R.FT + R.LIP / 2 + 2, 5), (R.ZR - R.FT - R.LIP / 2 - 2, 5), (R.ZR + R.FT + R.LIP / 2 + 2, 8)):
            bolt(st, "nut", "M4", (c[0] + 110 * u[0], c[1] + 110 * u[1], zz), (-u[0], -u[1], 0), "band to corner former lip (drill on assembly)", after=("fender_",))
for xs, nm in ((R.BL / 2, "front"), (-R.BL / 2, "rear")):
    for yy in (-18, 18):
        for zz in (R.Z0 + 60, R.ZR - 50):
            if nm == "front" and yy > 0 and zz < R.INT[2] + 40:
                continue                                    # under the intake grille: its inner bolt goes through the splice instead
            bolt(5, "nut", "M4", (xs, yy, zz), (-math.copysign(1, xs), 0, 0), f"tub band splice, {nm}")
for ys in (R.BW / 2, -R.BW / 2):
    for xx in (-18, 18):
        for zz in (R.Z0 + 60, R.ZR - 50):
            bolt(5, "nut", "M4", (xx, ys, zz), (0, -math.copysign(1, ys), 0), "tub band splice, side")
for yy in (R.INT[1] - R.VENT_W / 2 - 6, R.INT[1] + R.VENT_W / 2 + 6):
    bolt(5, "nut", "M4", (R.BL / 2 + 3, yy, R.INT[2]), (-1, 0, 0), "intake grille")
# ---- step 7: hood shell ----
for x in (-150.0, 0.0, 150.0):
    for s in (1, -1):
        bolt(8, "nut", "M4", (x + 60 if x == 0 else x, s * R.BW / 2, R.ZC - 12), (0, -s, 0), "lid hem to hood band, side")
for yy in (-80.0, 80.0):
    for xs in (R.BL / 2, -R.BL / 2):
        bolt(8, "nut", "M4", (xs, yy, R.ZC - 12), (-math.copysign(1, xs), 0, 0), "lid hem to hood band, front/rear")
for x in (-120.0, 120.0):
    for s in (1, -1):
        bolt(8, "nut", "M4", (x, s * R.BW / 2, R.ZR + 12), (0, -s, 0), "seam strip to hood band, side")
for yy in (-60.0, 60.0):
    for xs in (R.BL / 2, -R.BL / 2):
        bolt(8, "nut", "M4", (xs, yy, R.ZR + 12), (-math.copysign(1, xs), 0, 0), "seam strip to hood band, front/rear")
for sx, sy in R.CORNERS.values():
    u = (math.sqrt(0.5) * sx, math.sqrt(0.5) * sy, 0)
    c = (sx * R.CX, sy * R.CY)
    bolt(8, "nut", "M4", (c[0] + 110 * u[0], c[1] + 110 * u[1], R.ZC - 12), (-u[0], -u[1], 0), "hood band to lid cap lip")
    zf = 530.0
    bolt(8, "nut", "M4", (sx * (R.CX - 12), sy * (R.BW / 2 - (zf - R.ZC)), zf), (0, -sy * math.sqrt(0.5), -math.sqrt(0.5)), "lid flap to cap tongue, side")
    bolt(8, "nut", "M4", (sx * (R.BL / 2 - (zf - R.ZC)), sy * (R.CY - 12), zf), (-sx * math.sqrt(0.5), 0, -math.sqrt(0.5)), "lid flap to cap tongue, front/rear")
for xx in (-18, 18):
    for s in (1, -1):
        for zz in (R.ZR + 50, R.ZC - 50):
            bolt(8, "nut", "M4", (xx, s * R.BW / 2, zz), (0, -s, 0), "hood band splice, side")
for yy in (-18, 18):
    for zz in (R.ZR + 50, R.ZC - 50):
        bolt(8, "nut", "M4", (-R.BL / 2, yy, zz), (1, 0, 0), "hood band splice, rear")
# ---- step 8: hood fit-out ----
for y, z in R.S_BOLTS:
    bolt(9, "nut", "M4", (R.BL / 2 + 3, y, R.CAM_Z + z), (-1, 0, 0), "stereo bar through band and inner plate")
for nm, (sx, sy) in (("left", (1, 1)), ("right", (1, -1))):
    a = math.radians(sy * R.SIDE_YAW)
    for d_, z in ((-26.5, 0), (26.5, 0), (0, 30)):
        u = (math.cos(a + math.radians(d_)), math.sin(a + math.radians(d_)), 0)
        bolt(9, "nut", "M4", (sx * R.CX + 113 * u[0], sy * R.CY + 113 * u[1], R.CAM_Z + z), (-u[0], -u[1], 0), "side webcam pod through band")
for x, y in R.GPS_SCREWS:
    bolt(9, "selftap", "M4", (x, y, R.ZT), (0, 0, -1), "GPS tray (self-tapping into the printed wall)")

# ---- step 4: shocks and towers ----
for s in (1, -1):
    for _, sx in R.AXLES:
        for xx in (152, 192):
            bolt(3, "tnut", "M5", (sx * xx, s * R.RAIL_Y, R.Z0 + R.CP + 6), (0, 0, -1), "shock tower to long rail")
        if sx < 0:
            bolt(3, "selftap", "M3", (sx * R.SHK_L[0], s * (R.SHK_Y - 9), R.SHK_L[2]), (0, s, 0), "shock lower eye to arm clevis", grip=13.0)
            bolt(3, "selftap", "M3", (sx * R.SHK_U[0], s * (R.SHK_Y - 10), R.SHK_U[2]), (0, s, 0), "shock upper eye to tower clevis", grip=14.2)
# ---- step 5: bay plates and supports ----
for x, y in R.PT_LEGS:
    bolt(4, "nut", "M4", (x, y, R.Z0 + R.CP + 4), (0, 0, -1), "phone tray leg through the floor (fender washer underneath)")
for x, y in R.POSTS:
    for s in (1, -1):
        bolt(4, "tnut", "M5", (x, s * (y + 20), R.Z0 + R.CP + 6), (0, 0, -1), "deck post to cross rail")
        bolt(7, "tnut", "M5", (x, s * (y - 20), R.DECK_Z - 6), (0, 0, 1), "deck post to deck beam")
for s in (1, -1):
    bolt(4, "tnut", "M5", (R.CROSS_X[0], s * (R.CHG[1] / 2 + 8.5), R.Z0 + R.CP + 5), (0, 0, -1), "charger hold-down (rear bridge) to rear cross rail")
    bolt(7, "tnut", "M5", (R.BEAM_X[3], s * (R.SHK_Y - 14), 236), (0, 0, 1), "shock tower seat to front deck beam")
    bolt(7, "tnut", "M5", (R.BEAM_X[0], s * (R.SHK_Y - 14), 236), (0, 0, 1), "shock tower seat to rear deck beam")
# ---- step 6: tub band extras ----
for yy in (R.EXH[1] - R.VENT_W / 2 - 6, R.EXH[1] + R.VENT_W / 2 + 6):
    bolt(5, "nut", "M4", (-R.BL / 2 - 3, yy, R.EXH[2]), (1, 0, 0), "exhaust grille + fan plate")
for yy in (R.iy - 20, R.iy + 20):
    bolt(5, "nut", "M3", (R.XB - 3, yy, R.iz), (1, 0, 0), "AC inlet + rain hood (flap pin goes in last)", after=("inlet_flap",))
# ---- step 8: bin (built on a table, then dropped in) ----
import math as _m
for name, (sx, sy) in R.CORNERS.items():
    n_ = (-sx / _m.sqrt(2), -sy / _m.sqrt(2))
    mx = sx * (R.BIN_X - R.BIN_CH / 2 - R.CP / _m.sqrt(2))
    my = sy * (R.BIN_Y - R.BIN_CH / 2 - R.CP / _m.sqrt(2))
    bolt(7, "nut", "M4", (mx + 9 * n_[0], my + 9 * n_[1], R.BIN_Z0 + R.CP + 3), (0, 0, -1), "bin corner clip to deck")
    bolt(7, "nut", "M4", (mx + 3 * n_[0], my + 3 * n_[1], R.BIN_Z0 + R.CP + 22), (-n_[0], -n_[1], 0), "bin corner clip to wall")


def pick(size, kind, grip):
    std = STD[size]
    if kind == "tnut":
        for w in (0.0, 1.0, 2.0):                       # washers under the head if no stock length fits
            ok = [L for L in std if grip + w + LIP + 2.5 <= L <= grip + w + SLOT]
            if ok:
                return max(ok), w, ""
        return None, 0, "no stock length engages the T-nut without bottoming out"
    if kind == "pocket":
        ok = [L for L in std if L >= grip + NUT[size]]
        return (min(ok) if ok else None), 0, ""
    if kind == "selftap":
        ok = [L for L in std if L >= grip + 7]
        return (min(ok) if ok else None), 0, ""
    need = grip + 1.2 + 0.8 + NUT[size] + 1.0
    ok = [L for L in std if L >= need]
    return (min(ok) if ok else None), 0, ""


report = []
problems = []
all_names = list(P)
for b in bolts:
    names = present(b["step"])
    names = [n for n in names if not any(n.startswith(a) for a in b["after"])]
    casts = cast_multi(b["H"], b["d"], 60, all_names if b["kind"] != "tnut" else names, off={"M6": 5.0, "M8": 6.0}.get(b["size"], 3.5))
    walks = [walk(h, b["kind"]) for h in casts]
    i_best = max(range(len(walks)), key=lambda i: walks[i][0])
    end, stack = walks[i_best]
    hits = [h for c in casts for h in c]
    grip = round(end, 1)
    if b["kind"] == "selftap" and casts[i_best]:
        grip = round(casts[i_best][0][1], 1)
        stack = stack[:1]
    if b["fixed_grip"] is not None:
        grip = round(b["fixed_grip"], 1)
    L, w, note = pick(b["size"], b["kind"], grip)
    if b["kind"] == "tnut" and not any(n.startswith(("rail_", "deck_beam", "front_axle_beam")) for _, _, n in hits):
        note = "no rail found under this bolt"
    d = cq.Vector(*b["d"]).normalized()
    tool = clear(b["H"], tuple(-d), 70, 4.0, [n for n in names if n not in stack][:]) if True else []
    tool = [n for n in tool if n not in stack]
    nut = []
    if b["kind"] in ("nut",):
        Hn = cq.Vector(*b["H"]) + d * (grip + 0.3)
        nut = [n for n in clear(tuple(Hn), tuple(d), 12, 6.0, names) if n not in stack]
    rec = dict(step=b["step"], label=b["label"], size=b["size"], kind=b["kind"], grip_mm=grip, length_mm=L, washers=w,
               stack=stack, tool_blocked_by=tool, nut_blocked_by=nut, note=note, at=[round(v, 1) for v in b["H"]])
    report.append(rec)
    if L is None or note or tool or nut:
        problems.append(rec)

# summary
print(f"{len(bolts)} bolts checked across {len(STEPS)} steps")
cnt = collections.Counter()
for r in report:
    key = f"{r['size']} x {r['length_mm']}" + (" + washer" if r["washers"] else "") + (" self-tapping" if r["kind"] == "selftap" else (" into T-nut" if r["kind"] == "tnut" else ""))
    cnt[key] += 1
for k, v in sorted(cnt.items()):
    print(f"  {v:4d}  {k}")
print(f"\nPROBLEMS: {len(problems)}")
seen = set()
for p in problems:
    key = (p["label"], p["note"], tuple(p["tool_blocked_by"]), tuple(p["nut_blocked_by"]))
    if key in seen:
        continue
    seen.add(key)
    print(f"  step {p['step'] + 1} {p['label']} at {p['at']}: grip {p['grip_mm']} len {p['length_mm']} {p['note']} "
          f"tool<-{p['tool_blocked_by']} nut<-{p['nut_blocked_by']}")
by_label = collections.OrderedDict()
for r in report:
    k = (r["step"], r["label"], r["size"], r["length_mm"], r["washers"], r["kind"])
    by_label.setdefault(k, dict(count=0, grip=r["grip_mm"], stack=r["stack"]))
    by_label[k]["count"] += 1
print("\nBY JOINT")
for (st, lab, size, L, w, kind), v in by_label.items():
    print(f"  step {st + 1:2d}  {v['count']:3d} x {size}x{L}{' +washer' if w else ''}  {lab}   grip {v['grip']} [{', '.join(sorted(set(x.rsplit('_', 1)[0] for x in v['stack'])))}]")
json.dump(dict(steps=[dict(title=t, parts=sorted(n for n, s in step_of.items() if s == i), note=nt) for i, (t, _, nt) in enumerate(STEPS)],
               bolts=report, summary=dict(cnt)), open("out/build_steps.json", "w"), indent=1)
