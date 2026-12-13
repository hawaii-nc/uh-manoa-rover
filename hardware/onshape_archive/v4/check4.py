"""Interference, bed fit, hood swing and stability checks for rover_v4."""
import itertools, json, math, time
import cadquery as cq
import rover_v4 as R

t0 = time.time()
P = R.parts
print(f"{len(P)} parts loaded in {time.time()-t0:.1f}s")


def shp(p):
    v = p["wp"].vals()
    return v[0] if len(v) == 1 else cq.Compound.makeCompound(v)


S = [shp(p) for p in P]
B = [s.BoundingBox() for s in S]


def overlap(a, b, pad=0.0):
    return not (a.xmin >= b.xmax - 1e-6 + pad or b.xmin >= a.xmax - 1e-6 + pad or a.ymin >= b.ymax - 1e-6 + pad or
                b.ymin >= a.ymax - 1e-6 + pad or a.zmin >= b.zmax - 1e-6 + pad or b.zmin >= a.zmax - 1e-6 + pad)


def clash(a, b):
    x = a.intersect(b)
    v = x.Volume()
    if v > 1.0:
        xb = x.BoundingBox()
        if min(xb.xlen, xb.ylen, xb.zlen) < 0.05:
            return 0.0
    return v


import os
hits = []
for i, j in ([] if os.environ.get('SWEEP_ONLY') else itertools.combinations(range(len(P)), 2)):
    if not overlap(B[i], B[j]):
        continue
    try:
        v = clash(S[i], S[j])
    except Exception as e:
        print("  ERR", P[i]["name"], P[j]["name"], repr(e)[:80]); v = -1
    if v > 1.0 or v < 0:
        hits.append((round(v, 1), P[i]["name"], P[j]["name"]))
hits.sort(reverse=True)
print(f"\nINTERFERENCES (> 1 mm^3): {len(hits)}")
for h in hits:
    print(f"  {h[0]:>10} mm3  {h[1]}  x  {h[2]}")

# hood swing: rotate everything on the hood about the hinge pin and look for hits with the tub side
HOOD = ("hood_", "cam_", "estop", "gps_", "keeper_")
hi = [i for i, p in enumerate(P) if p["name"].startswith(HOOD)]
lo = [i for i, p in enumerate(P) if not p["name"].startswith(HOOD)]
ax0, ax1 = cq.Vector(R.HX, 0, R.HZ), cq.Vector(R.HX, 1, R.HZ)
swing = []
for deg in ([] if os.environ.get("SWEEP_ONLY") else range(10, 111, 10)):
    for i in hi:
        if P[i]["name"].startswith("hood_hinge"):
            continue
        r = S[i].rotate(ax0, ax1, -deg)
        rb = r.BoundingBox()
        for j in lo:
            if P[j]["name"].startswith("hinge_tub"):
                continue
            if not overlap(rb, B[j]):
                continue
            v = clash(r, S[j])
            if v > 1.0:
                swing.append((deg, round(v, 1), P[i]["name"], P[j]["name"]))
print(f"\nHOOD SWING 10..110 deg: {len(swing)} hits")
for s_ in swing[:30]:
    print("  ", s_)

print("\nPRINTED PART SIZES (bed 218 x 218 x 210)")
d = json.load(open("out/parts.json"))
for p in d["parts"]:
    if p.get("print_size_mm"):
        s = p["print_size_mm"]
        ok = s[0] <= 218 and s[1] <= 218 and s[2] <= 210
        print(f"  {'OK ' if ok else 'BIG'} {p['name']:<26} {s}  x{p.get('print_qty')}  solids={p['solids']}")

tot = sum(p["mass_kg"] for p in d["parts"])
cg = [sum(p["mass_kg"] * p["cg_mm"][k] for p in d["parts"]) / tot for k in range(3)]
pr = sum(p["mass_kg"] * p.get("print_qty", 0) / max(1, 1) for p in d["parts"] if p.get("print_file"))
print(f"\nMASS {tot:.2f} kg   CG {[round(c,1) for c in cg]}   print filament (with copies) {pr:.2f} kg")

# support polygon: steered front wheels at (KP_X, +-FW_Y), rear hub wheels at (-DRIVE_X, +-TIRE_Y). It is a trapezoid.
FX, FY = R.KP_X, R.FW_Y
RX, RY = -R.DRIVE_X, R.TIRE_Y
PIV = (R.BEAM_FX, 0.0, R.ROD_Z)          # front axle pivot point (on the roll axis, above the beam)


def edge_dist(px, py, a, b):
    """distance from (px, py) to the line through a and b, in the ground plane"""
    (ax_, ay_), (bx_, by_) = a, b
    return abs((bx_ - ax_) * (ay_ - py) - (ax_ - px) * (by_ - ay_)) / math.hypot(bx_ - ax_, by_ - ay_)


CARGO = (10.0, (0.0, 0.0, 400.0))
LOADS = {}
for label, extra in (("empty", None), ("10 kg high in the bin", CARGO)):
    m, g_ = tot, list(cg)
    if extra:
        m = tot + extra[0]
        g_ = [(tot * cg[k] + extra[0] * extra[1][k]) / m for k in range(3)]
    h = g_[2]
    fshare = (g_[0] - RX) / (FX - RX)
    LOADS[label] = (m, fshare)
    print(f"  {label}: CG x {g_[0]:.0f} z {h:.0f} mm, front wheels carry {fshare * 100:.0f}% "
          f"({m * 9.81 * fshare / 2:.0f} N each), rear wheels {(1 - fshare) * 100:.0f}% ({m * 9.81 * (1 - fshare) / 2:.0f} N each)")
    side = edge_dist(g_[0], abs(g_[1]), (RX, RY), (FX, FY))
    tri = edge_dist(g_[0], abs(g_[1]), (RX, RY), (PIV[0], 0.0))
    for nm, dd in (("forward", FX - g_[0]), ("backward", g_[0] - RX), ("sideways", side)):
        print(f"    tip {nm:9s}: {math.degrees(math.atan2(dd, h)):5.1f} deg  (CG {dd:.0f} mm from the edge, {h:.0f} mm up)")
    print(f"    body leans onto the front roll stops above {tri / h:.2f} g sideways (pivot triangle, CG {tri:.0f} mm in from its edge);"
          f" past that the front axle holds it like a four-wheeler")

# static spring loads per rear corner: moment balance about the arm pivot (unsprung = hub motor + arm + clamp cap)
print("\nREAR SPRING LOADS (per corner, ride height 130 mm eye to eye = 10 mm into the stroke)")
byn = {p["name"]: p for p in d["parts"]}
px, pz = R.PIV_X, R.PIV_Z
dsh = (-math.sin(math.radians(R.SHK_TILT)), math.cos(math.radians(R.SHK_TILT)))
lx, lz = R.SHK_L[0] - px, R.SHK_L[2] - pz
lever_shock = abs(dsh[0] * lz - dsh[1] * lx)                       # perpendicular distance, pivot to shock line
lever_wheel = abs(R.DRIVE_X - px)
for label, (m, fshare) in LOADS.items():
    N = m * 9.81 * (1 - fshare) / 2
    un = [byn[f"{n}_rear_left"] for n in ("hub_motor", "swing_arm", "clamp_cap")]
    mu = sum(p["mass_kg"] for p in un)
    mom_u = sum(p["mass_kg"] * 9.81 * abs(p["cg_mm"][0] + px) for p in un)
    F = (N * lever_wheel - mom_u) / lever_shock
    print(f"  {label:22s}: wheel {N:5.1f} N ({N / 9.81:4.2f} kg), unsprung {mu:.2f} kg, spring {F:5.1f} N, "
          f"preload at 1.75 N/mm {F / 1.75 - 10:5.1f} mm, at 1.25 N/mm {F / 1.25 - 10:5.1f} mm")
print(f"  shock lever {lever_shock:.1f} mm, wheel lever {lever_wheel:.1f} mm, motion ratio about {lever_shock / lever_wheel:.2f}")

# servo load: torque about the kingpin, with the HBL380 driving the knuckle through a 1:1 parallelogram (30 mm horn, 30 mm arm)
print("\nSTEERING SERVO LOAD (per front wheel; MKS HBL380 stall torque 39 kg cm = 3.8 N m at 7.4 V)")
SERVO_NM = 3.8
for label, (m, fshare) in LOADS.items():
    N = m * 9.81 * fshare / 2
    park = 0.9 * N * 0.020 + 0.03 * N * R.FW_S / 1000      # patch twist (rubber on concrete, ~20 mm effective radius) + rolling drag on the scrub arm
    roll_ = 0.03 * N * R.FW_S / 1000 + 0.9 * N * 0.004    # rolling: drag on the scrub arm + a little patch twist
    print(f"  {label:22s}: wheel {N:4.0f} N | steering parked {park:4.2f} N m ({park / SERVO_NM * 100:3.0f}% of the servo), "
          f"rolling {roll_:4.2f} N m | 35 mm curb edge pushes back {N * 1.58:3.0f} N = {N * 1.58 * R.FW_S / 1000:4.2f} N m on the 50 mm scrub arm")

# ---------------- steering sweep: wheel lock x axle roll ----------------
import os as _os
name_ix = {p["name"]: i for i, p in enumerate(P)}
STEER_MOVE = ("knuckle", "front_wheel", "stub_axle", "kingpin")      # turn about the kingpin
AXLE_GROUP = STEER_MOVE + ("servo_horn", "pushrod", "c_hub", "servo", "roll_stop")
AXLE_COMMON = ("front_axle_beam", "pivot_hub", "pivot_bearing_rear", "pivot_bearing_front")
PAIRS_OK = {("knuckle", "kingpin"), ("c_hub", "kingpin"), ("c_hub", "servo"), ("servo_horn", "servo"), ("pushrod", "servo_horn"),
            ("pushrod", "knuckle"), ("c_hub", "front_axle_beam"), ("roll_stop", "c_hub"), ("knuckle", "stub_axle"),
            ("front_wheel", "stub_axle"), ("pivot_hub", "front_axle_beam"), ("pivot_hub", "pivot_bearing_rear"),
            ("pivot_hub", "pivot_bearing_front")}


def ok_pair(a, b):
    ka = next((k for k in AXLE_GROUP + AXLE_COMMON if a.startswith(k)), a)
    kb = next((k for k in AXLE_GROUP + AXLE_COMMON if b.startswith(k)), b)
    return (ka, kb) in PAIRS_OK or (kb, ka) in PAIRS_OK


def steer_pose(nm, s, delta, sgn):
    """move one part to steering angle delta (deg, + = steer left) on side sgn (+1 left, -1 right)"""
    if nm.startswith(STEER_MOVE):
        return s.rotate(cq.Vector(R.KP_X, sgn * R.KP_Y, 0), cq.Vector(R.KP_X, sgn * R.KP_Y, 1), delta)
    if nm.startswith("servo_horn"):
        return s.rotate(cq.Vector(R.SV_X, sgn * R.SV_Y, 0), cq.Vector(R.SV_X, sgn * R.SV_Y, 1), delta)
    if nm.startswith("pushrod"):
        a = math.radians(delta)
        return s.translate(cq.Vector(R.ARM_R * (math.cos(a) - 1), R.ARM_R * math.sin(a), 0))
    return s


print("\nSTEERING SWEEP (steer angle x front axle roll; moving parts vs everything else)")
side_parts = {sd: [f"{k}_{sd}" for k in AXLE_GROUP] for sd in ("left", "right")}
common = [n for n in name_ix if n.startswith(AXLE_COMMON)]
axle_all = set(side_parts["left"] + side_parts["right"] + common)
fixed = [i for i, p in enumerate(P) if p["name"] not in axle_all and not p["name"].startswith(("pivot_rod", "rod_collar"))]
lo_, hi_ = R.STEER_LIM[1] + 0.5, R.STEER_LIM[0] - 0.5      # left wheel range, a hair inside the horn stops
steer_hits, closest = [], {}
ANG = [lo_, lo_ / 2, 0.0, hi_ / 3, 2 * hi_ / 3, hi_]
for roll in (-R.ROLL_MAX, 0.0, R.ROLL_MAX):
    for k, dL in enumerate(ANG):
        poses = {}
        for sd, sgn in (("left", 1), ("right", -1)):
            d_ = dL if sgn > 0 else -dL                   # right side is the mirror image, so its range is mirrored
            for n in side_parts[sd]:
                poses[n] = steer_pose(n, S[name_ix[n]], d_, sgn)
        for n in common:
            poses[n] = S[name_ix[n]]
        for n in poses:                                     # whole axle rocks about the rod (x axis at y = 0, z = ROD_Z)
            poses[n] = poses[n].rotate(cq.Vector(0, 0, R.ROD_Z), cq.Vector(1, 0, R.ROD_Z), roll)
        names = list(poses)
        pb = {n: poses[n].BoundingBox() for n in names}
        for n in names:                                     # vs the frame and body
            for j in fixed:
                if not overlap(pb[n], B[j]):
                    continue
                v = clash(poses[n], S[j])
                if v > 1.0:
                    steer_hits.append((roll, round(dL, 1), n, P[j]["name"], round(v, 1)))
        for a_, b_ in itertools.combinations(names, 2):    # within the axle: wheel vs C-hub, horn vs stops, ...
            if ok_pair(a_, b_) or not overlap(pb[a_], pb[b_]):
                continue
            v = clash(poses[a_], poses[b_])
            if v > 1.0:
                steer_hits.append((roll, round(dL, 1), a_, b_, round(v, 1)))
        # closest approach of each front tire to the frame and body (bbox prefilter with 15 mm pad)
        for sd in ("left", "right"):
            w = poses[f"front_wheel_{sd}"]
            for j in fixed:
                if overlap(pb[f"front_wheel_{sd}"], B[j], pad=15):
                    dd = w.distance(S[j])
                    key = P[j]["name"]
                    if dd < closest.get(key, (1e9,))[0]:
                        closest[key] = (dd, roll, round(dL if sd == "left" else -dL, 1), sd)
print(f"  left wheel {lo_:.1f} .. {hi_:.1f} deg (right wheel mirrored), roll -{R.ROLL_MAX:.1f}/0/+{R.ROLL_MAX:.1f} deg: {len(steer_hits)} hits")
for h_ in steer_hits[:30]:
    print("   ", h_)
print("  closest tire approach:")
for k_, v_ in sorted(closest.items(), key=lambda kv: kv[1][0])[:6]:
    print(f"    {v_[0]:5.1f} mm to {k_} ({v_[3]} tire steered {v_[2]:+.1f} deg, axle rolled {v_[1]:+.1f} deg)")

# roll stop: angle at which the rubber stop meets the rail
for deg10 in range(0, 80):
    deg = deg10 / 10
    s_ = S[name_ix["roll_stop_left"]].rotate(cq.Vector(0, 0, R.ROD_Z), cq.Vector(1, 0, R.ROD_Z), deg)
    if s_.BoundingBox().zmax >= R.RAIL_BOT:
        print(f"  roll stop meets the rail at {deg:.1f} deg (sweep checked to {R.ROLL_MAX:.1f} deg)")
        break

# ---------------- rear suspension sweep ----------------
import math as _m
meta = P
BB = B
print("\nREAR SUSPENSION SWEEP (wheel travel at the axle, mm)")
ax_r = _m.hypot(R.DRIVE_X - R.PIV_X, R.AXLE_Z - R.PIV_Z)
a0 = _m.atan2(R.AXLE_Z - R.PIV_Z, R.DRIVE_X - R.PIV_X)
U = R.SHK_U
sus_hits = []
for side in ("left", "right"):
    sx = -1
    piv0, piv1 = cq.Vector(sx * R.PIV_X, 0, R.PIV_Z), cq.Vector(sx * R.PIV_X, 1, R.PIV_Z)
    moving = [f"swing_arm_rear_{side}", f"clamp_cap_rear_{side}", f"hub_motor_rear_{side}"]
    ignore = set(moving) | {f"shock_rear_{side}", f"pivot_bracket_rear_{side}"}
    others = [i for i, p in enumerate(meta) if p["name"] not in ignore]
    for dz in (-8, -4, 4, 8, 12, 16, 20, 24):
        ang = _m.asin(_m.sin(a0)) - _m.asin(_m.sin(a0) + dz / ax_r)
        deg = -_m.degrees(ang) * sx
        lx, lz = R.SHK_L[0] - R.PIV_X, R.SHK_L[2] - R.PIV_Z
        la = _m.atan2(lz, lx) + ang
        lr = _m.hypot(lx, lz)
        Lx, Lz = R.PIV_X + lr * _m.cos(la), R.PIV_Z + lr * _m.sin(la)
        slen = _m.hypot(U[0] - Lx, U[2] - Lz)
        for n in moving:
            s = S[name_ix[n]].rotate(piv0, piv1, deg)
            bb = s.BoundingBox()
            for j in others:
                b2 = BB[j]
                if bb.xmin > b2.xmax or bb.xmax < b2.xmin or bb.ymin > b2.ymax or bb.ymax < b2.ymin or bb.zmin > b2.zmax or bb.zmax < b2.zmin:
                    continue
                v = s.intersect(S[j]).Volume()
                if v > 1.0:
                    sus_hits.append((side, dz, n, meta[j]["name"], round(v, 1)))
        if side == "left":
            print(f"  {dz:+4d} mm   shock {slen:6.1f} mm  ({'OK' if R.SHK_LEN - R.SHK_STROKE - 0.5 <= slen <= R.SHK_LEN + 0.5 else 'OUT OF STROKE'})")
print(f"  hits: {len(sus_hits)}")
for h in sus_hits[:20]:
    print("   ", h)
