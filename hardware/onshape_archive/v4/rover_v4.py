"""
Campus rover v4: plastic-sheet body on printed corners (CadQuery).

v4.4: car-style steering. The two hub motors drive the back wheels on the sprung arms from v4.3 (the front corner's
suspension turned around). The front wheels are light 6 x 2 in caster wheels on steering knuckles, each turned by its
own MKS HBL380 servo through a short pushrod. Both knuckles hang off one front axle beam (a 2020 bar) that rocks
side to side on a 12 mm steel rod under the frame, so all four wheels stay on the ground over bumps.

What changed from v3: the big printed shell is gone. The body is 4 mm corrugated plastic (Coroplast) cut from one
4 x 8 ft sheet: a wrap-around band for the tub, a wrap-around band for the hood, a folded lid with 45 deg flaps and
a floor. Printing is only what plastic sheet can't do: 12 identical corner formers that hold the round corners,
4 identical lid corner caps (the cone-shaped 45 deg corners), wall clips, camera pods and the v3 drive parts.
Cameras are 4 Logitech C270 webcams: a front stereo pair on one rigid printed bar plus a left and right camera in
the front corners, aimed 45 deg out. GPS (BN-220) under the lid, ESP32 Find My tracker on the compute plate.

x = forward, y = left, z = up, origin on the ground under the body center. Units: mm.
Run: python3 rover_v4.py -> out/rover_v4.step, out/stl/*.stl, out/print/*.stl, out/parts.json
"""
import json
import math
import os

import cadquery as cq

HERE = os.path.dirname(os.path.abspath(__file__))
REF = os.path.join(HERE, "ref")
OUT = os.path.join(HERE, "out")
IN = 25.4

# ======================================================================
# PARAMETERS
# ======================================================================
WHEEL_D, WHEEL_W = 158.7, 55.0          # hoverboard 6.5 in hub motor
AXLE_D, AXLE_ACROSS_FLAT = 16.0, 13.0
AXLE_FIT = 0.15
AXLE_FLATS = 1                          # 1 = one flat (D), 2 = two flats (double-D). Pick with the printed gauge set
AXLE_Z = WHEEL_D / 2

EXT = 20.0
RAIL_BOT = 129.0625                     # frame height above the ground, set by the suspension geometry (unchanged from v4.2)
RAIL_TOP = RAIL_BOT + EXT               # 149.06: the floor sheet sits here
RAIL_Y = 224.5
LONG_L = 640.0
CROSS_X = [-280.0, -130.0, 60.0, 305.0]  # rear clips + charger hold-down, compute plate, battery, drive plate + bumper
CROSS_L = 2 * (RAIL_Y - EXT / 2)

DRIVE_X, TIRE_Y = 220.0, 278.0          # front axle; the rear axle is at -DRIVE_X
AXLES = (("front", 1), ("rear", -1))     # front = steered wheels, rear = hub motors (the v4.2 front corner turned around)

# body: same Serve-style outline as v3
BL, BW, BR = 690.0, 490.0, 110.0
CP = 4.0                                # 4 mm corrugated plastic
Z0, ZR, ZT = RAIL_TOP, 355.0, 552.0     # tub bottom, hood seam, lid top
CHAMF = 45.0
ZC = ZT - CHAMF                         # 507: where the lid's 45 deg flap meets the hood band
CX, CY = BL / 2 - BR, BW / 2 - BR       # corner centers (235, 135)
RI = BR - CP                            # 106: inside of the band at the corners

FL_R0, FT, LIP, TAN = 60.0, 3.0, 20.0, 20.0   # corner former: flange inner radius, flange, lip height, straight run

# cameras: Logitech C270 with its clip removed (measure yours, the pocket has 1.5 mm slack + foam)
C270 = (73.0, 32.0, 30.0)               # face width, face height, body depth
C270_TILT = 8.0                         # look 8 deg down
STEREO_B = 110.0                        # stereo baseline
CAM_Z = 450.0
SIDE_YAW = 45.0                         # side cameras aim 45 deg out from straight ahead

GPS_X = 70.0
ES = (-250.0, 110.0)                    # e-stop on the lid

PLA_PART = 1.24 * 0.55                  # ~40 % infill + walls
PLA_THIN = 1.24 * 0.85                  # thin parts are nearly solid
CORO = 0.16                             # 4 mm Coroplast is about 0.65 kg/m2
EXT_KG_PER_M = 0.5
parts = []


def add(name, wp, rgba, group, kind, mass=None, dens=None, src=""):
    parts.append(dict(name=name, wp=wp, rgba=rgba, group=group, kind=kind, mass=mass, dens=dens, src=src))


def bx(x0, x1, y0, y1, z0, z1):
    return cq.Workplane("XY").box(x1 - x0, y1 - y0, z1 - z0).translate(((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2))


def cyl(r, h, base, d):
    return cq.Workplane("XY").add(cq.Solid.makeCylinder(r, h, cq.Vector(*base), cq.Vector(*d)))


def step(name):
    return cq.importers.importStep(os.path.join(REF, name))


def bbox(wp):
    vals = wp.vals()
    return (vals[0] if len(vals) == 1 else cq.Compound.makeCompound(vals)).BoundingBox()


def holes_z(wp, pts, d, z0, z1):
    for x, y in pts:
        wp = wp.cut(cyl(d / 2, z1 - z0 + 2, (x, y, z0 - 1), (0, 0, 1)))
    return wp


def rr(l, w, r, z0, z1):
    return cq.Workplane("XY").workplane(offset=z0).rect(l, w).extrude(z1 - z0).edges("|Z").fillet(r)


WHITE = (0.93, 0.94, 0.95, 1); CORO_C = (0.95, 0.955, 0.96, 1); CHAR = (0.20, 0.21, 0.23, 1)
ALU = (0.72, 0.74, 0.77, 1); TIRE = (0.12, 0.12, 0.13, 1); PRINT = (0.10, 0.55, 0.42, 1)
PCB = (0.10, 0.42, 0.25, 1); DARK = (0.15, 0.16, 0.18, 1); BATT = (0.16, 0.26, 0.55, 1)
RED = (0.85, 0.15, 0.12, 1); STEEL = (0.55, 0.56, 0.58, 1); BLUE = (0.10, 0.30, 0.65, 1)

# ======================================================================
# LADDER FRAME (unchanged from v3)
# ======================================================================
_profile_face = step("2020x50_v_slot_profile.step").faces(">Y").val()


def extrusion(L, start, axis):
    wp = cq.Workplane("XY").add(cq.Solid.extrudeLinear(_profile_face, cq.Vector(0, L, 0)))
    if axis == "x":
        wp = wp.rotate((0, 0, 0), (0, 0, 1), -90)
    return wp.translate(start)


zc = RAIL_BOT + EXT / 2
for side, s in (("left", 1), ("right", -1)):
    add(f"rail_long_{side}", extrusion(LONG_L, (-LONG_L / 2, s * RAIL_Y, zc), "x"), ALU, "frame", "stock",
        mass=EXT_KG_PER_M * LONG_L / 1000, src="2020 extrusion, cut 640 mm")
for i, x in enumerate(CROSS_X):
    add(f"rail_cross_{i + 1}", extrusion(CROSS_L, (x, -CROSS_L / 2, zc), "y"), ALU, "frame", "stock",
        mass=EXT_KG_PER_M * CROSS_L / 1000, src="2020 extrusion, cut 429 mm")


def lbracket(name, corner, d1, d2):
    L, t = 20.0, 3.5
    b = bx(0, L, 0, t, -10, 10).union(bx(0, t, 0, L, -10, 10))
    g = (cq.Workplane("XY").polyline([(t, t), (L - 2, t), (t, L - 2)]).close().extrude(3).translate((0, 0, -1.5)))
    b = b.union(g)
    dw = (d1[1] * d2[2] - d1[2] * d2[1], d1[2] * d2[0] - d1[0] * d2[2], d1[0] * d2[1] - d1[1] * d2[0])
    from OCP.gp import gp_Trsf
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
    tr = gp_Trsf()
    tr.SetValues(float(d1[0]), float(d2[0]), float(dw[0]), float(corner[0]),
                 float(d1[1]), float(d2[1]), float(dw[1]), float(corner[1]),
                 float(d1[2]), float(d2[2]), float(dw[2]), float(corner[2]))
    shp = cq.Shape.cast(BRepBuilderAPI_Transform(b.val().wrapped, tr, True).Shape())
    add(name, cq.Workplane("XY").add(shp), STEEL, "frame", "bought", mass=0.02, src="2020 corner bracket kit")


n = 0
for x in CROSS_X:
    for s in (1, -1):
        for sx in (1, -1):
            n += 1
            lbracket(f"bracket_{n}", (x + sx * 10, s * (RAIL_Y - 10), zc), (sx, 0, 0), (0, -s, 0))

# ======================================================================
# DRIVE (unchanged from v3)
# ======================================================================
_motor = step("hoverboard_motor_reference.step")
CL_X0, CL_X1 = DRIVE_X - 48, DRIVE_X + 48
CAP_X0, CAP_X1 = DRIVE_X - 30, DRIVE_X + 30
CL_Y0, CL_Y1 = TIRE_Y - 73.0, TIRE_Y - 34.0
CAP_Z0 = AXLE_Z - AXLE_D / 2 - 10
SPLIT_GAP = 0.5
THRU = [(DRIVE_X - 19, CL_Y0 + 7), (DRIVE_X + 19, CL_Y0 + 7), (DRIVE_X - 19, CL_Y1 - 7), (DRIVE_X + 19, CL_Y1 - 7)]


def axle_d_solid(clear, y0, y1, flats=None, across=None):
    flats = AXLE_FLATS if flats is None else flats
    across = AXLE_ACROSS_FLAT if across is None else across
    r = AXLE_D / 2 + clear
    c = cyl(r, y1 - y0, (DRIVE_X, y0, AXLE_Z), (0, 1, 0))
    if flats == 1:
        z0, z1 = AXLE_Z - 20, AXLE_Z - AXLE_D / 2 + across + clear
    else:
        z0, z1 = AXLE_Z - across / 2 - clear, AXLE_Z + across / 2 + clear
    return c.intersect(bx(DRIVE_X - 20, DRIVE_X + 20, y0 - 1, y1 + 1, z0, z1))


def hexprism(af, h, base):
    r = af / math.sqrt(3)
    return cq.Workplane("XY").workplane(offset=base[2]).center(base[0], base[1]).polygon(6, 2 * r).extrude(h)


# ---------- front suspension: trailing arm per hub motor + 1/8-scale RC coil-over ----------
# The arm pivots ahead of the wheel (bumps push the wheel up and back), on two 608 bearings and an M8 bolt.
# The shock stands just inboard of the long rail and goes up through the floor into a printed tower.
PIV_X, PIV_Z = 290.0, 102.0              # pivot axis (along y), under the long rail
PIV_Y = (196.0, 204.0, 238.0, 246.0)     # inner cheek | arm | outer cheek (captive M8 nut, nothing sticks out toward the tire)
ARM_TOP = 96.0                           # top of the clamp block; the shock bottoms out before this reaches the rail
SHK_LEN, SHK_STROKE = 140.0, 40.0        # 1/8 buggy rear shock, eye to eye fully extended
SHK_RIDE = SHK_LEN - 10.0                # 10 mm into the stroke at ride height (set with the preload collar)
SHK_Y = 186.0
SHK_L = (195.0, SHK_Y, 85.0)             # lower eye on the arm
SHK_TILT = 10.0                          # top leans back
SHK_U = (SHK_L[0] - SHK_RIDE * math.sin(math.radians(SHK_TILT)), SHK_Y, SHK_L[2] + SHK_RIDE * math.cos(math.radians(SHK_TILT)))
CLAMP_X0, CLAMP_X1 = DRIVE_X - 30, DRIVE_X + 30


def arm_body():
    y0, y1 = PIV_Y[1], PIV_Y[2]
    prof = (cq.Workplane("XZ").polyline([(CLAMP_X0, AXLE_Z), (CLAMP_X1, AXLE_Z), (PIV_X + 4, PIV_Z - 16), (PIV_X + 14, PIV_Z),
                                         (PIV_X, PIV_Z + 16), (CLAMP_X1, ARM_TOP), (CLAMP_X0, ARM_TOP)]).close()
            .extrude(-(y1 - y0)).translate((0, y0, 0)))
    a = prof.union(cyl(16, y1 - y0, (PIV_X, y0, PIV_Z), (0, 1, 0)))
    a = a.union(bx(CLAMP_X0, CLAMP_X1, CL_Y0, CL_Y1, AXLE_Z, ARM_TOP).edges("|Z").fillet(4))      # clamp block, full axle width
    # shock clevis, inboard of the arm (y 177..205), eye pin along y at SHK_L
    lug = bx(SHK_L[0] - 12, SHK_L[0] + 12, SHK_Y - 9, PIV_Y[1] + 0.5, SHK_L[2] - 10, SHK_L[2] + 7)
    lug = lug.cut(bx(SHK_L[0] - 9, SHK_L[0] + 9, SHK_Y - 4, SHK_Y + 4, SHK_L[2] - 6, SHK_L[2] + 8))
    lug = lug.cut(cyl(1.7, 30, (SHK_L[0], SHK_Y - 15, SHK_L[2]), (0, 1, 0)))
    a = a.union(lug)
    a = a.cut(axle_d_solid(AXLE_FIT, CL_Y0 - 1, CL_Y1 + 1))
    a = holes_z(a, THRU, 6.6, AXLE_Z - 1, ARM_TOP)
    for x, y in THRU:
        a = a.cut(hexprism(10.3, 6.5, (x, y, ARM_TOP - 6)))
    a = a.cut(cyl(4.25, 60, (PIV_X, y0 - 5, PIV_Z), (0, 1, 0)))                  # M8 clearance
    for yb in (y0 - 0.1, y1 - 7):                                                 # 608 bearing seats, both ends
        a = a.cut(cyl(11.05, 7.1, (PIV_X, yb, PIV_Z), (0, 1, 0)))
    return a


def pivot_bracket():
    yi0, yi1, yo0, yo1 = PIV_Y[0], PIV_Y[1] - 0.5, PIV_Y[2] + 0.5, PIV_Y[3]
    top = bx(PIV_X - 28, PIV_X + 22, yi0, yo1, RAIL_BOT - 8, RAIL_BOT)
    b = top
    for c0, c1 in ((yi0, yi1), (yo0, yo1)):
        b = b.union(bx(PIV_X - 20, PIV_X + 20, c0, c1, PIV_Z - 18, RAIL_BOT).edges("|Y and <Z").fillet(10))
    b = b.cut(cyl(4.25, 60, (PIV_X, yi0 - 5, PIV_Z), (0, 1, 0)))
    b = b.cut(hexprism(13.2, 7.0, (0, 0, 0)).rotate((0, 0, 0), (1, 0, 0), -90).translate((PIV_X, yo1 - 6.5, PIV_Z)))  # captive M8 nut
    for xx in (PIV_X - 18, PIV_X + 12):                                          # M5 up into the rail's bottom slot
        b = b.cut(cyl(2.75, 20, (xx, RAIL_Y, RAIL_BOT - 15), (0, 0, 1)))
    return b


def shock(at_len):
    """Envelope of a 1/8 RC coil-over between SHK_L and the upper eye, at length at_len."""
    d = (-math.sin(math.radians(SHK_TILT)), 0, math.cos(math.radians(SHK_TILT)))
    s = cyl(13, at_len - 18, (SHK_L[0] + 9 * d[0], SHK_Y, SHK_L[2] + 9 * d[2]), d)
    for (px, pz) in ((SHK_L[0], SHK_L[2]), (SHK_L[0] + at_len * d[0], SHK_L[2] + at_len * d[2])):
        s = s.union(cyl(5, 7.6, (px, SHK_Y - 3.8, pz), (0, 1, 0)))
    return s


def shock_tower():
    ux, uz = SHK_U[0], SHK_U[2]
    t = bx(140, 205, SHK_Y + 15, BW / 2 - CP - 1, Z0 + CP, Z0 + CP + 6)                         # foot over the long rail
    t = t.union(bx(140, 205, SHK_Y + 15, SHK_Y + 21, Z0 + CP, 242))                           # outer wall
    t = t.union(bx(140, 205, SHK_Y - 21, SHK_Y - 15, Z0 + CP + 30, 242))                       # inner wall
    t = t.union(bx(140, 146, SHK_Y - 21, SHK_Y + 21, Z0 + CP + 30, 242))                       # back
    t = t.union(bx(140, 230, SHK_Y - 21, SHK_Y + 21, 236, 242))                                # deck-beam seat
    for c0, c1 in ((SHK_Y - 10, SHK_Y - 4.2), (SHK_Y + 4.2, SHK_Y + 15)):                     # upper eye clevis
        t = t.union(bx(ux - 12, ux + 12, c0, c1, uz - 5.5, 242))
    t = t.cut(cyl(1.7, 50, (ux, SHK_Y - 25, uz), (0, 1, 0)))
    for xx in (152, 192):
        t = t.cut(cyl(2.75, 20, (xx, RAIL_Y, Z0), (0, 0, 1)))
    t = t.cut(cyl(2.75, 20, (210, SHK_Y - 14, 230), (0, 0, 1)))                               # M5 up into the deck beam
    t = t.cut(cyl(5.0, 12, (ux, SHK_Y - 24, uz), (0, 1, 0)))                                  # hex-key access to the upper eye screw
    return t


arm, pvb, twr = arm_body(), pivot_bracket(), shock_tower()
cap = None
c = bx(CAP_X0, CAP_X1, CL_Y0, CL_Y1, CAP_Z0, AXLE_Z - SPLIT_GAP).edges("|Z").fillet(4)
c = c.cut(axle_d_solid(AXLE_FIT, CL_Y0 - 1, CL_Y1 + 1))
c = holes_z(c, THRU, 6.6, CAP_Z0, AXLE_Z)
for x, y in THRU:
    c = c.cut(cyl(5.75, 6, (x, y, CAP_Z0 - 1), (0, 0, 1)))
cap = c
for side, s in (("left", 1), ("right", -1)):
    mtr = _motor.translate((DRIVE_X, TIRE_Y, 0))
    base = [mtr, arm, cap, pvb, shock(SHK_RIDE), twr]
    if s < 0:
        base = [p.mirror("XZ") for p in base]
    # Rear drive corner = the v4.2 front corner turned around (mirrored front to back). The arm pivots behind its
    # wheel, and every printed part is the same shape as the opposite front corner's would be.
    mtr_, a_, c_, b_, sh_, tw_ = [p.mirror("YZ") for p in base]
    add(f"hub_motor_rear_{side}", mtr_, TIRE, "drive", "bought", mass=2.2, src="6.5 in hoverboard hub motor")
    add(f"swing_arm_rear_{side}", a_, CHAR, "drive", "printed", dens=PLA_PART * 1.25)
    add(f"clamp_cap_rear_{side}", c_, CHAR, "drive", "printed", dens=PLA_PART)
    add(f"pivot_bracket_rear_{side}", b_, CHAR, "drive", "printed", dens=PLA_PART)
    add(f"shock_rear_{side}", sh_, (0.78, 0.20, 0.16, 1), "drive", "bought", mass=0.06, src="1/8 buggy rear coil-over, 140 mm")
    add(f"shock_tower_rear_{side}", tw_, PRINT, "drive", "printed", dens=PLA_PART)
    # The front tower stays, empty, as the seat for the front deck beam (same print as the rear tower on the other side)
    add(f"shock_tower_front_{side}", base[5], PRINT, "cargo", "printed", dens=PLA_PART)

# ---------- front: car-style steering on a rocking axle beam (v4.4) ----------
# Left side is built, the right side is its mirror image. Everything here hangs below the frame rails.
FW_D, FW_W, FW_HUB = 152.4, 50.8, 63.5        # 6 x 2 in solid rubber wheel, 1/2 in ball bearings, 2-1/2 in centred hub
AX_R = 6.35                                   # 1/2-13 hex bolt as the stub axle
FW_Z = FW_D / 2                               # front axle height: frame stays level
KP_X, KP_Y = DRIVE_X, 266.0                   # kingpin axis, vertical. Wheel centre is right below it in x (no trail)
FW_S = 50.0                                   # kingpin to wheel centre
FW_Y = KP_Y + FW_S                            # 316
KN_Z = (56.6, 97.4)                           # knuckle between the two ears (an M8 washer, 1.6 mm, each side)
EAR_LO, EAR_HI = (42.0, 55.0), (99.0, 112.0)  # C-hub ears, each with a 608 bearing
BEAM_FX, BEAM_FZ, BEAM_FL = 190.0, 95.0, 472.0    # front axle beam: 2020 along y, x 180..200, z 85..105
ROD_Z, ROD_X = 118.0, (36.0, 329.0)           # roll axis: 12 mm steel rod along x at y = 0
ROLL_MAX = 3.5                                # rubber stops on the C-hubs meet the long rails just past this
SV_X, SV_Y, SV_Z0 = KP_X, 204.0, 62.0         # servo output axis; case bottom (spline end, servo hangs upside down)
SV_L, SV_W, SV_H = 40.0, 20.0, 38.5           # MKS HBL380 case
ARM_R = 30.0                                  # knuckle steering arm = servo horn length, both point forward: a parallelogram
LINK_Z = 51.0                                 # pushrod height (ball studs point down from the horn and the arm)
STEER_LIM = (43.0, -26.5)                     # left wheel, + = steer left. Right wheel is the mirror.
FW_LO = KP_Y - 14.0                           # knuckle inboard face
C_HUB_BOLTS = (204.0, 226.0)                  # M5 into T-nuts: one down into the beam's top slot, one forward into its back slot
STOP_AT = (184.5, RAIL_Y, 112.0)              # rubber roll stop on top of the C-hub web, right under the long rail


def knuckle():
    z0, z1 = KN_Z
    k = cyl(14, z1 - z0, (KP_X, KP_Y, z0), (0, 0, 1))
    k = k.union(bx(KP_X - 12, KP_X + 12, KP_Y, FW_Y - FW_HUB / 2, z0, z1).edges("|Z").fillet(4))      # out to the wheel hub
    arm_ = bx(KP_X, KP_X + ARM_R, KP_Y - 6, KP_Y + 6, z0, z0 + 8).union(cyl(6, 8, (KP_X + ARM_R, KP_Y, z0), (0, 0, 1)))
    k = k.union(arm_)
    k = k.cut(cyl(1.6, 20, (KP_X + ARM_R, KP_Y, z0 - 5), (0, 0, 1)))                                  # M3 ball stud
    k = k.cut(cyl(AX_R + 0.2, 80, (KP_X, FW_LO - 10, FW_Z), (0, 1, 0)))                               # 1/2 in stub axle
    # kingpin screws come in from the top and bottom into captive M8 nuts (the stub axle runs between them).
    # Each nut slides in sideways through its own slot: the top one from the front, the bottom one from behind.
    k = k.cut(cyl(4.25, z1 - 82.0 + 1, (KP_X, KP_Y, 82.0), (0, 0, 1))).cut(cyl(4.25, 69.5 - z0 + 1, (KP_X, KP_Y, z0 - 1), (0, 0, 1)))
    for zn, dx in ((87.0, 1), (59.5, -1)):
        k = k.cut(hexprism(13.4, 6.8, (KP_X, KP_Y, zn)))
        k = k.cut(bx(min(KP_X, KP_X + 30 * dx), max(KP_X, KP_X + 30 * dx), KP_Y - 6.7, KP_Y + 6.7, zn, zn + 6.8))
    return k


def c_hub():
    """Fixed to the beam end: both kingpin ears, the servo cradle and its horn stops in one print."""
    lo, hi = EAR_LO, EAR_HI
    h = None
    for z0, z1 in (lo, hi):
        # neck kept back to x 200 next to the servo, so a screwdriver reaches the servo's rear mounting screws from below
        neck = cq.Workplane("XY").polyline([(176, 198), (200, 198), (200, 240), (206, 250), (204, 270), (176, 252)]).close()
        plate_ = neck.extrude(z1 - z0).translate((0, 0, z0)).union(cyl(18, z1 - z0, (KP_X, KP_Y, z0), (0, 0, 1)))
        h = plate_ if h is None else h.union(plate_)
    h = h.union(bx(176, 193, 198, 252, lo[0], hi[1]))                                                 # web behind the knuckle
    cl = bx(176, 204, 198, BEAM_FL / 2 + 2, BEAM_FZ - 14, BEAM_FZ + 14)                              # clamp on the beam end
    h = h.union(cl)
    # servo cradle: hangs in front of the clamp, the servo's ears screw up into it
    h = h.union(bx(202, 208, 186, 226, 72.5, BEAM_FZ + 14))
    h = h.union(bx(202, 262, 186, 226, 72.5, 78.5))
    h = h.cut(bx(SV_X - 10.4, SV_X + 30.4, SV_Y - 10.4, SV_Y + 10.4, 60, 79))
    for xx in (SV_X - 13.5, SV_X + 33.5):
        for dy in (-5, 5):
            h = h.cut(cyl(1.25, 12, (xx, SV_Y + dy, 70), (0, 0, 1)))                                  # M3 self-tap into the cradle
    # horn stops: two posts the horn arm hits at full lock (the servo gears never take the end-stop load)
    for ang in (STEER_LIM[0] + 21.8, STEER_LIM[1] - 21.8):
        px, py = SV_X + 20 * math.cos(math.radians(ang)), SV_Y + 20 * math.sin(math.radians(ang))
        h = h.union(cyl(3, 78.5 - 57, (px, py, 57), (0, 0, 1)))
    h = h.cut(bx(BEAM_FX - 10.2, BEAM_FX + 10.2, 190, BEAM_FL / 2 + 0.2, BEAM_FZ - 10.2, BEAM_FZ + 10.2))  # beam pocket
    h = h.cut(cyl(2.75, 10, (BEAM_FX, C_HUB_BOLTS[0], BEAM_FZ + 6), (0, 0, 1)))                       # M5 down into the top slot
    h = h.cut(cyl(2.75, 10, (172.0, C_HUB_BOLTS[1], BEAM_FZ), (1, 0, 0)))                                # M5 forward into the back slot
    # ears: 608 bearing seats facing the knuckle, counterbores for the kingpin screw heads facing out
    h = h.cut(cyl(4.5, 200, (KP_X, KP_Y, 0), (0, 0, 1)))
    h = h.cut(cyl(11.05, 7.1, (KP_X, KP_Y, lo[1] - 7.0), (0, 0, 1))).cut(cyl(8.0, 7, (KP_X, KP_Y, lo[0] - 1), (0, 0, 1)))
    h = h.cut(cyl(11.05, 7.1, (KP_X, KP_Y, hi[0] - 0.1), (0, 0, 1))).cut(cyl(8.0, 7, (KP_X, KP_Y, hi[1] - 6), (0, 0, 1)))
    return h


def servo_body():
    sv = bx(SV_X - 10, SV_X + 30, SV_Y - 10, SV_Y + 10, SV_Z0, SV_Z0 + SV_H)
    sv = sv.union(bx(SV_X - 17, SV_X + 37, SV_Y - 10, SV_Y + 10, 70.0, 72.5))                       # mounting ears
    return sv


def horn(delta):
    a = math.radians(delta)
    hz0, hz1 = SV_Z0 - 5, SV_Z0
    hrn = cyl(8, hz1 - hz0, (SV_X, SV_Y, hz0), (0, 0, 1))
    tip = (SV_X + ARM_R * math.cos(a), SV_Y + ARM_R * math.sin(a))
    bar = (cq.Workplane("XY").polyline([(0, -5), (ARM_R, -4), (ARM_R, 4), (0, 5)]).close().extrude(3.5)
           .rotate((0, 0, 0), (0, 0, 1), delta).translate((SV_X, SV_Y, hz0)))
    hrn = hrn.union(bar).union(cyl(4, 3.5, (tip[0], tip[1], hz0), (0, 0, 1)))
    return hrn


def pushrod(delta):
    a = math.radians(delta)
    x = KP_X + ARM_R * math.cos(a)
    y0, y1 = SV_Y + ARM_R * math.sin(a), KP_Y + ARM_R * math.sin(a)
    r = cyl(1.5, y1 - y0, (x, y0, LINK_Z), (0, 1, 0))
    for yy in (y0, y1):
        r = r.union(cyl(5.5, 9, (x, yy, LINK_Z - 4.5), (0, 0, 1)))                                     # ball link body
        r = r.union(cyl(1.5, 56 - LINK_Z + 1 if yy == y1 else 57 - LINK_Z, (x, yy, LINK_Z), (0, 0, 1)))  # ball stud
    return r


def front_wheel():
    w = cyl(FW_D / 2, FW_W, (KP_X, FW_Y - FW_W / 2, FW_Z), (0, 1, 0))
    w = w.union(cyl(25, FW_HUB, (KP_X, FW_Y - FW_HUB / 2, FW_Z), (0, 1, 0)))
    return w.cut(cyl(AX_R + 0.1, FW_HUB + 2, (KP_X, FW_Y - FW_HUB / 2 - 1, FW_Z), (0, 1, 0)))


def stub_axle():
    y_in, y_out = FW_LO, FW_Y + FW_HUB / 2
    b = cyl(AX_R, (y_out + 1.6) - (y_in - 11.0), (KP_X, y_in - 11.0, FW_Z), (0, 1, 0))                 # 1/2-13 x 4-1/2 in
    b = b.union(cyl(10.9, 7.9, (KP_X, y_out + 1.6, FW_Z), (0, 1, 0)))                                 # 3/4 in hex head, outboard
    b = b.union(cyl(11, 1.6, (KP_X, y_out, FW_Z), (0, 1, 0)))
    b = b.union(cyl(11, 1.6, (KP_X, y_in - 1.6, FW_Z), (0, 1, 0))).union(cyl(10.9, 8.7, (KP_X, y_in - 10.3, FW_Z), (0, 1, 0)))  # nylon jam nut
    return b


def kingpin_screws():
    b = cyl(4, 20, (KP_X, KP_Y, EAR_HI[1] - 6), (0, 0, -1)).union(cyl(6.5, 8, (KP_X, KP_Y, EAR_HI[1] - 6), (0, 0, 1)))
    b = b.union(cyl(4, 20, (KP_X, KP_Y, EAR_LO[0] + 6), (0, 0, 1))).union(cyl(6.5, 8, (KP_X, KP_Y, EAR_LO[0] - 2), (0, 0, 1)))
    for zc_ in (EAR_LO[1] - 7.0, EAR_HI[0]):
        b = b.union(cyl(11, 7, (KP_X, KP_Y, zc_), (0, 0, 1)).cut(cyl(4.01, 9, (KP_X, KP_Y, zc_ - 1), (0, 0, 1))))   # 608 bearings
    for zc_ in (EAR_LO[1], KN_Z[1]):
        b = b.union(cyl(8, 1.6, (KP_X, KP_Y, zc_), (0, 0, 1)).cut(cyl(4.01, 3, (KP_X, KP_Y, zc_ - 1), (0, 0, 1))))   # M8 washers
    return b


def steer_left(wp, delta):
    return wp.rotate((KP_X, KP_Y, 0), (KP_X, KP_Y, 1), delta)


def pivot_hub():
    hb = bx(156, 224, -22, 22, 100, 136).union(bx(176, 204, -22, 22, BEAM_FZ - 14, 100))
    hb = hb.cut(bx(BEAM_FX - 10.2, BEAM_FX + 10.2, -30, 30, BEAM_FZ - 10.2, BEAM_FZ + 10.2))
    hb = hb.cut(cyl(6.6, 80, (150, 0, ROD_Z), (1, 0, 0)))
    for x0 in (155.9, 216.0):
        hb = hb.cut(cyl(14.05, 8.1, (x0, 0, ROD_Z), (1, 0, 0)))                                       # 6001 bearings
    for yy in (-13.0, 13.0):
        hb = hb.cut(cyl(2.75, 40, (BEAM_FX, yy, BEAM_FZ), (0, 0, 1)))                                  # M5 x 35 into the beam
        hb = hb.cut(cyl(4.8, 20, (BEAM_FX, yy, 124), (0, 0, 1)))
    return hb


def rod_support(xr):
    sp = bx(xr - 14, xr + 14, -24, 24, 104, RAIL_BOT).edges("|X and <Z").fillet(6)
    sp = sp.cut(cyl(6.1, 40, (xr - 20, 0, ROD_Z), (1, 0, 0)))                                         # slip fit: the rod may turn here
    for yy in (-17.0, 17.0):
        sp = sp.cut(cyl(2.75, 40, (xr, yy, 100), (0, 0, 1))).cut(cyl(4.8, 11, (xr, yy, 103), (0, 0, 1)))  # M5 x 20 up into the rail
    return sp


SV_LEFT = [("knuckle_left", knuckle(), CHAR, "printed", None, PLA_PART * 1.3, ""),
           ("front_wheel_left", front_wheel(), TIRE, "bought", 0.45, None, "6 x 2 in solid rubber wheel, 1/2 in ball bearings, 2-1/2 in hub"),
           ("stub_axle_left", stub_axle(), STEEL, "bought", 0.13, None, "1/2-13 x 4-1/2 in hex bolt, 2 washers, nylon-insert jam nut"),
           ("kingpin_left", kingpin_screws(), STEEL, "bought", 0.05, None, "2 x M8 x 20 socket head, 2 x 608ZZ, 2 M8 nuts, 2 M8 washers")]
C_HUB, SERVO = c_hub(), servo_body()
for side, s in (("left", 1), ("right", -1)):
    mir = (lambda w: w) if s > 0 else (lambda w: w.mirror("XZ"))
    for nm, wp, col, kind, m, dn, src in SV_LEFT:
        add(nm.replace("_left", "_" + side), mir(wp), col, "steering", kind, mass=m, dens=dn, src=src)
    add(f"c_hub_{side}", mir(C_HUB), CHAR, "steering", "printed", dens=PLA_PART * 1.2)
    add(f"servo_{side}", mir(SERVO), (0.55, 0.12, 0.12, 1), "steering", "bought", mass=0.073, src="MKS HBL380 (you have 2)")
    add(f"servo_horn_{side}", mir(horn(0.0)), ALU, "steering", "bought", mass=0.01, src="MKS X8 aluminium servo arm")
    add(f"pushrod_{side}", mir(pushrod(0.0)), STEEL, "steering", "bought", mass=0.01, src="M3 rod + 2 ball links")
    add(f"roll_stop_{side}", cyl(4, 2.2, (STOP_AT[0], s * STOP_AT[1], STOP_AT[2]), (0, 0, 1)),
        DARK, "steering", "bought", mass=0.001, src="stick-on rubber bumper, 8 mm x 2.2 mm (3M Bumpon SJ5302 or similar)")
add("front_axle_beam", extrusion(BEAM_FL, (BEAM_FX, -BEAM_FL / 2, BEAM_FZ), "y"), ALU, "steering", "stock",
    mass=EXT_KG_PER_M * BEAM_FL / 1000, src="2020 extrusion, cut 472 mm")
add("pivot_hub", pivot_hub(), CHAR, "steering", "printed", dens=PLA_PART * 1.2)
add("pivot_rod", cyl(6, ROD_X[1] - ROD_X[0], (ROD_X[0], 0, ROD_Z), (1, 0, 0)), STEEL, "steering", "bought",
    mass=7.85e-6 * math.pi * 36 * (ROD_X[1] - ROD_X[0]), src=f"12 mm steel rod, cut {ROD_X[1] - ROD_X[0]:.0f} mm")
for nm, xr in (("rear", CROSS_X[2]), ("front", CROSS_X[3])):
    add(f"rod_support_{nm}", rod_support(xr), CHAR, "steering", "printed", dens=PLA_PART * 1.2)
# collars: the inner pair keeps the pivot hub centred, the outer pair keeps the rod from sliding out of the supports
for nm, x0 in (("rear", 147.0), ("front", 225.0), ("rear_outer", CROSS_X[2] - 14 - 8.5), ("front_outer", CROSS_X[3] + 14 + 1.5)):
    add(f"rod_collar_{nm}", cyl(11, 7, (x0, 0, ROD_Z), (1, 0, 0)).cut(cyl(6.01, 9, (x0 - 1, 0, ROD_Z), (1, 0, 0))), STEEL,
        "steering", "bought", mass=0.02, src="12 mm shaft collar")
for nm, x0 in (("rear", 156.0), ("front", 216.0)):
    add(f"pivot_bearing_{nm}", cyl(14, 8, (x0, 0, ROD_Z), (1, 0, 0)).cut(cyl(6.01, 10, (x0 - 1, 0, ROD_Z), (1, 0, 0))), STEEL,
        "steering", "bought", mass=0.02, src="6001-2RS bearing (12 x 28 x 8)")

# ======================================================================
# BODY: plastic sheet + printed corners
# ======================================================================


def rr_loft(l0, w0, r0, z0, l1, w1, r1, z1):
    s0 = cq.Sketch().rect(l0, w0).vertices().fillet(r0)
    s1 = cq.Sketch().rect(l1, w1).vertices().fillet(r1).moved(cq.Location(cq.Vector(0, 0, z1 - z0)))
    return cq.Workplane("XY").workplane(offset=z0).placeSketch(s0, s1).loft()


def ring(r0, r1, z0, z1):
    """Ring around the front-left corner center, z0..z1."""
    return cyl(r1, z1 - z0, (CX, CY, z0), (0, 0, 1)).cut(cyl(r0, z1 - z0 + 2, (CX, CY, z0 - 1), (0, 0, 1)))


def quad(z0, z1):
    """Everything beyond the front-left corner center (the round part of that corner)."""
    return bx(CX, CX + 200, CY, CY + 200, z0, z1)


def corner_band(r0, r1, z0, z1, tan):
    """A ring segment in the front-left corner plus straight runs of length tan on both sides."""
    a = ring(r0, r1, z0, z1).intersect(quad(z0 - 1, z1 + 1))
    a = a.union(bx(CX - tan, CX + 0.01, CY + r0, CY + r1, z0, z1))
    a = a.union(bx(CX + r0, CX + r1, CY - tan, CY + 0.01, z0, z1))
    return a


CORNERS = {"fl": (1, 1), "fr": (1, -1), "rl": (-1, 1), "rr": (-1, -1)}


def at_corner(wp, sx, sy):
    if sx < 0:
        wp = wp.mirror("YZ")
    if sy < 0:
        wp = wp.mirror("XZ")
    return wp


# --- tub band: one wrap-around strip in two halves (joints at front and rear center) ---
tub_band = rr(BL, BW, BR, Z0, ZR).cut(rr(BL - 2 * CP, BW - 2 * CP, BR - CP, Z0 - 1, ZR + 1))
floor = rr(BL - 2 * CP - 1, BW - 2 * CP - 1, BR - CP - 0.5, Z0, Z0 + CP)

# --- hood: band + folded lid, cut from one shell so every piece meets the next ---
hood_out = rr(BL, BW, BR, ZR, ZT).faces(">Z").edges().chamfer(CHAMF)
s1 = hood_out.faces("<Z").shell(-CP)
layer = hood_out.faces("<Z").shell(-(CP + 2.5)).cut(s1)          # the 2.5 mm just inside the sheet: tongues, ledges
hood_band = s1.intersect(bx(-999, 999, -999, 999, ZR - 1, ZC))
lid_raw = s1.intersect(bx(-999, 999, -999, 999, ZC, ZT + 1))
cap_zone = quad(ZC - 30, ZT + 5).cut(cyl(65.0, 100, (CX, CY, ZC - 40), (0, 0, 1)))
lid = lid_raw
for sx, sy in CORNERS.values():
    lid = lid.cut(at_corner(cap_zone, sx, sy))
# hem: the flap folds down again 25 mm inside the band, so the lid rivets to the band along every straight
hem = rr(BL - 2 * CP, BW - 2 * CP, BR - CP, ZC - 25, ZC).cut(rr(BL - 16, BW - 16, BR - 8, ZC - 26, ZC + 1))
hem = hem.intersect(bx(-CX, CX, -400, 400, ZC - 30, ZC + 1).union(bx(-400, 400, -CY, CY, ZC - 30, ZC + 1))).cut(s1)
lid = lid.union(hem)

# --- lid corner cap (printed x4): the cone corner of the 45 deg flap ---
cap = lid_raw.intersect(cap_zone)
cap = cap.union(ring(RI - 4, RI, ZC - 25, ZC + 1).intersect(quad(ZC - 30, ZC + 2)).cut(hood_band))   # band lip
cap = cap.union(layer.intersect(quad(ZT - CP - 3, ZT)).intersect(ring(45, 70, ZT - 20, ZT + 1)))     # lid corner ledge
cap = cap.union(layer.intersect(bx(CX - 25, CX + 5, 190, 400, ZC, ZT + 1)))                          # tongue under the side flap
cap = cap.union(layer.intersect(bx(290, 400, CY - 25, CY + 5, ZC, ZT + 1)))                          # tongue under the front flap
for name, (sx, sy) in CORNERS.items():
    add(f"hood_cap_{name}", at_corner(cap, sx, sy), CHAR, "body", "printed", dens=PLA_THIN)


# --- corner former (printed x12, all the same part): holds the band round at every corner edge ---
def former(z0, upward=True):
    f = corner_band(FL_R0, RI, 0, FT, TAN).union(corner_band(RI - 4, RI, 0, FT + LIP, TAN))
    f = holes_z(f, [(CX + a, CY + b) for a, b in ((5, 89.5), (35, 89.5), (89.5, 5), (89.5, 35))], 5.5, 0, FT)
    if not upward:
        f = f.mirror("XY")
    return f.translate((0, 0, z0))


FORMER_BOLTS = []
for name, (sx, sy) in CORNERS.items():
    add(f"former_tub_bottom_{name}", at_corner(former(Z0 + CP), sx, sy), PRINT, "body", "printed", dens=PLA_PART)
    add(f"former_tub_top_{name}", at_corner(former(ZR, False), sx, sy), PRINT, "body", "printed", dens=PLA_PART)
    add(f"hood_former_{name}", at_corner(former(ZR), sx, sy), PRINT, "body", "printed", dens=PLA_PART)
    FORMER_BOLTS += [(sx * (CX + 5), sy * RAIL_Y), (sx * (CX + 35), sy * RAIL_Y)]   # into the long rails


# --- wall clips (printed x10, one part): band to frame along the straights ---
def wall_clip():
    """Local: wall inner face at x = 0, inward +x, along the wall = y, floor top at z = 0."""
    c = bx(0, 74, -15, 15, 0, 4).union(bx(0, 4, -15, 15, 0, 40))
    for y0 in (-15, 12):
        g = cq.Workplane("XZ").polyline([(4, 4), (26, 4), (4, 26)]).close().extrude(3)
        g = g.translate((0, y0 - bbox(g).ymin, 0))
        c = c.union(g)
    return c.cut(bx(12, 66, -2.75, 2.75, -1, 5))


CLIP_Z = Z0 + CP
CLIP_X = (-100.0, -65.0, 110.0)          # clear of the shock towers (both ends), deck posts and side splices
clip_spots = [("left", x, 1) for x in CLIP_X] + [("right", x, -1) for x in CLIP_X]
CLIPS = []
for i, (side, x, s) in enumerate(clip_spots):
    CLIPS.append((f"wall_clip_{side}_{i % 3 + 1}", wall_clip().rotate((0, 0, 0), (0, 0, 1), -90 * s).translate((x, s * (BW / 2 - CP), CLIP_Z)),
                  (x, s * RAIL_Y)))
for s, nm in ((1, "left"), (-1, "right")):
    CLIPS.append((f"wall_clip_front_{nm}", wall_clip().rotate((0, 0, 0), (0, 0, 1), 180).translate((BL / 2 - CP, s * 97, CLIP_Z)), (CROSS_X[3], s * 97)))
    CLIPS.append((f"wall_clip_rear_{nm}", wall_clip().translate((-BL / 2 + CP, s * 97, CLIP_Z)), (CROSS_X[0], s * 97)))
for nm, wp, _ in CLIPS:
    add(nm, wp, PRINT, "body", "printed", dens=PLA_PART)

# --- seam strips (sheet scraps) riveted inside the hood band; they drop 12 mm into the tub to locate the hood ---
STRIPS = {"hood_seam_strip_left": bx(-205, 205, BW / 2 - 2 * CP, BW / 2 - CP, ZR - 12, ZR + 25),
          "hood_seam_strip_right": bx(-205, 205, -BW / 2 + CP, -BW / 2 + 2 * CP, ZR - 12, ZR + 25),
          "hood_seam_strip_front": bx(BL / 2 - 2 * CP, BL / 2 - CP, -105, 105, ZR - 12, ZR + 25),
          "hood_seam_strip_rear": bx(-BL / 2 + CP, -BL / 2 + 2 * CP, -105, 105, ZR - 12, ZR + 25)}
SPLICES = {"tub_splice_front": bx(BL / 2 - 2 * CP, BL / 2 - CP, -30, 30, Z0 + 30, ZR - 20),
           "tub_splice_rear": bx(-BL / 2 + CP, -BL / 2 + 2 * CP, -30, 30, Z0 + 30, ZR - 20),
           "hood_splice_rear": bx(-BL / 2 + CP, -BL / 2 + 2 * CP, -30, 30, ZR + 30, ZC - 30),
           # side splices: needed only if you cut the bands from 24 x 36 in sheets, but they also stiffen the long sides
           "tub_splice_left": bx(-30, 30, BW / 2 - 2 * CP, BW / 2 - CP, Z0 + 30, ZR - 20),
           "tub_splice_right": bx(-30, 30, -BW / 2 + CP, -BW / 2 + 2 * CP, Z0 + 30, ZR - 20),
           "hood_splice_left": bx(-30, 30, BW / 2 - 2 * CP, BW / 2 - CP, ZR + 30, ZC - 30),
           "hood_splice_right": bx(-30, 30, -BW / 2 + CP, -BW / 2 + 2 * CP, ZR + 30, ZC - 30)}

# ======================================================================
# ELECTRONICS PLATES on the floor sheet, bolted through it into the cross rails
# ======================================================================
PT = 4.0
z_pl = Z0 + CP
plate_bolts = []


def plate(x0, x1, y0, y1, m5, m4):
    """m5: M5 into a rail T-nut. m4: M4 with a fender washer under the floor sheet."""
    p = bx(x0, x1, y0, y1, z_pl, z_pl + PT).edges("|Z").fillet(5)
    p = holes_z(p, m5, 5.5, z_pl, z_pl + PT)
    p = holes_z(p, m4, 4.5, z_pl, z_pl + PT)
    plate_bolts.extend(m5 + m4)
    return p


def bosses(p, pts, od, idia, h):
    for x, y in pts:
        p = p.union(cyl(od / 2, h, (x, y, z_pl + PT), (0, 0, 1)))
        p = p.cut(cyl(idia / 2, h + PT + 2, (x, y, z_pl - 1), (0, 0, 1)))
    return p


def slots(p, pts, w=3.5, l=12):
    for x, y in pts:
        p = p.cut(bx(x - w / 2, x + w / 2, y - l / 2, y + l / 2, z_pl - 1, z_pl + PT + 1))
    return p


cp = plate(-235.0, -35.0, -100.0, 100.0, [(-130, 90), (-130, -90)], [(-227, 92), (-227, -92), (-43, 92), (-43, -92)])
PI_X, PI_Y = -150.0, 45.0
pi_holes = [(PI_X - 42.5 + 3.5 + dx, PI_Y - 28 + 3.5 + dy) for dx in (0, 58) for dy in (0, 49)]
cp = bosses(cp, pi_holes, 6.5, 2.2, 6.0)
PICO_X, PICO_Y = -150.0, -30.0
cp = bosses(cp, [(PICO_X + a * 23.5, PICO_Y + b * 5.7) for a in (-1, 1) for b in (-1, 1)], 5.0, 1.7, 4.0)
REG_X, REG_Y = -75.0, 60.0
cp = bosses(cp, [(REG_X - 10.541, REG_Y - 10.541), (REG_X - 10.541, REG_Y + 10.541), (REG_X + 10.541, REG_Y + 10.541)], 5.0, 1.7, 5.0)
cp = slots(cp, [(-225, -70), (-175, -70), (-60, -60), (-90, -60), (-100, 15), (-40, 15)])
add("plate_compute", cp, PRINT, "electronics", "printed", dens=PLA_PART)
pi = step("raspberry_pi_5.step").rotate((0, 0, 0), (1, 0, 0), 90).translate((PI_X, PI_Y, z_pl + PT + 6.0 - 0.1))
add("raspberry_pi_5", pi, PCB, "electronics", "bought", mass=0.046, src="Raspberry Pi 5")
pico = step("raspberry_pi_pico.step").rotate((0, 0, 0), (1, 0, 0), 90).rotate((0, 0, 0), (0, 0, 1), 90)
bbp = bbox(pico)
pico = pico.translate((PICO_X + 25.5, PICO_Y - 10.5, z_pl + PT + 4.0 - bbp.zmin))
add("raspberry_pi_pico", pico, PCB, "electronics", "bought", mass=0.003, src="Raspberry Pi Pico")
add("regulator_d36v50f5", bx(REG_X - 12.7, REG_X + 12.7, REG_Y - 12.7, REG_Y + 12.7, z_pl + PT + 5, z_pl + PT + 14.5),
    PCB, "electronics", "bought", mass=0.01, src="Pololu D36V50F5")
add("imu_bno085", bx(-95 - 12.8, -95 + 12.8, -30 - 11.35, -30 + 11.35, z_pl + PT, z_pl + PT + 4.6), PCB,
    "electronics", "bought", mass=0.003, src="Adafruit 4754")
add("rf_kill_receiver", bx(-220, -180, -90, -50, z_pl + PT, z_pl + PT + 25), DARK, "electronics", "bought", mass=0.03)
add("level_shifters", bx(-82, -38, -80, -44, z_pl + PT, z_pl + PT + 3), PCB, "electronics", "bought", mass=0.008,
    src="2 x Adafruit 757 (BSS138) + 1 x Adafruit 1787 (74AHCT125) for the servo signals")
add("esp32_tracker", bx(-96, -44, 1, 29, z_pl + PT, z_pl + PT + 13), BLUE, "electronics", "bought", mass=0.01,
    src="ESP32 dev board (you have one)")
add("tracker_regulator_d36v6f5", bx(-56, -44, -32, -20, z_pl + PT, z_pl + PT + 4), PCB, "electronics", "bought",
    mass=0.002, src="Pololu D36V6F5")

# front plate (v4.4): servo power. One 7.5 V regulator per steering servo, so a stalled wheel can't brown out the other
# one, and an inline blade fuse between them. The servo leads drop through the front glands right beside it.
dp = plate(255.0, 335.0, -80.0, 80.0, [(305, 72), (305, -72)], [(263, 72), (263, -72), (327, 72), (327, -72)])
for yc in (-40.0, 40.0):
    rx = 295.0
    dp = bosses(dp, [(rx - 10.541, yc - 10.541), (rx - 10.541, yc + 10.541), (rx + 10.541, yc + 10.541)], 5.0, 1.7, 5.0)
    add(f"servo_regulator_{'left' if yc > 0 else 'right'}", bx(rx - 12.7, rx + 12.7, yc - 12.7, yc + 12.7, z_pl + PT + 5, z_pl + PT + 14.5),
        PCB, "electronics", "bought", mass=0.01, src="Pololu D36V50F7 (7.5 V, 5 A)")
add("servo_fuse", bx(278, 312, -7, 7, z_pl + PT, z_pl + PT + 12), RED, "electronics", "bought", mass=0.01,
    src="inline ATO blade fuse holder + 5 A fuse")
dp = slots(dp, [(272, 0), (318, 0)], w=3.5, l=12)
add("plate_servo_power", dp, PRINT, "electronics", "printed", dens=PLA_PART)

# drivers for the two rear hub motors: one small plate per side, between the compute plate and the rear shock tower, close to the rear glands.
# Same cradle as the front plate. M4 through the floor at the ends (fender washers underneath), beside the cradle walls.
RDP_X = (-232.0, -146.0)
RDP_Y = (103.0, 161.0)
for side, s in (("left", 1), ("right", -1)):
    y0p, y1p = (RDP_Y[0], RDP_Y[1]) if s > 0 else (-RDP_Y[1], -RDP_Y[0])
    xc, yc = (RDP_X[0] + RDP_X[1]) / 2, (y0p + y1p) / 2
    rp = plate(RDP_X[0], RDP_X[1], y0p, y1p, [], [(xc + a * 39, yc + b * 20) for a in (-1, 1) for b in (-1, 1)])
    x0, x1, y0, y1 = xc - 33, xc + 33, yc - 23.5, yc + 23.5
    wall = bx(x0 - 2, x1 + 2, y0 - 2, y1 + 2, z_pl + PT, z_pl + PT + 8).cut(bx(x0, x1, y0, y1, z_pl, z_pl + PT + 9))
    wall = wall.cut(bx(x0 - 3, x1 + 3, yc - 15, yc + 15, z_pl + PT, z_pl + PT + 9))
    add(f"plate_drive_rear_{side}", rp.union(wall), PRINT, "electronics", "printed", dens=PLA_PART)
    add(f"motor_driver_rear_{side}", bx(x0 + 1.5, x1 - 1.5, y0 + 0.5, y1 - 0.5, z_pl + PT, z_pl + PT + 31),
        DARK, "electronics", "bought", mass=0.08, src="ZS-X11H")

BAT = (85.0, 135.0, 60.0)              # x, y, z. Common 36 V hoverboard packs are about 135 x 85 x 60 mm: measure yours
BCX = 65.0
bx0, bx1, by = BCX - BAT[0] / 2, BCX + BAT[0] / 2, BAT[1] / 2
bc = plate(10.0, 120.0, -88.0, 88.0, [(60, 82), (60, -82)], [(13, 60), (13, -60), (116, 60), (116, -60)])
for sx_ in (-1, 1):                       # four L-shaped corner posts, 1 mm clear of the pack
    for sy_ in (-1, 1):
        cxp, cyp = BCX + sx_ * (BAT[0] / 2 + 1), sy_ * (by + 1)
        a = bx(min(cxp, cxp + sx_ * 3), max(cxp, cxp + sx_ * 3), min(cyp - sy_ * 25, cyp + sy_ * 3), max(cyp - sy_ * 25, cyp + sy_ * 3), z_pl + PT, z_pl + PT + 30)
        b_ = bx(min(cxp - sx_ * 25, cxp + sx_ * 3), max(cxp - sx_ * 25, cxp + sx_ * 3), min(cyp, cyp + sy_ * 3), max(cyp, cyp + sy_ * 3), z_pl + PT, z_pl + PT + 30)
        bc = bc.union(a).union(b_)
bc = slots(bc, [(BCX, -(by + 7.5)), (BCX, by + 7.5)], w=28, l=4)
add("battery_cradle", bc, PRINT, "electronics", "printed", dens=PLA_PART)
add("battery_36v", bx(bx0, bx1, -by, by, z_pl + PT, z_pl + PT + BAT[2]),
    BATT, "electronics", "bought", mass=0.97, src="36 V 10S2P Li-ion pack, 4.4 Ah or more (158 Wh+)")
add("fuse_and_xt90", bx(15, 55, 112, 142, Z0 + CP, Z0 + CP + 25), RED, "electronics", "bought", mass=0.05)

# ======================================================================
# CARGO BAY: a lift-out bin over the electronics. Its floor rests on four 2020 deck beams (leftover extrusion).
# ======================================================================
EXTRA_FLOOR_BOLTS = [(sx * x, s * RAIL_Y) for x in (152, 192) for s in (1, -1) for sx in (1, -1)]   # shock towers into the long rails
DECK_Z = 242.0                             # bottom of the deck beams
BIN_Z0 = DECK_Z + EXT                      # 262: bin floor
BIN_TOP = 488.0
BIN_X, BIN_Y, BIN_CH = 272.0, 188.0, 55.0  # outer half-sizes and the 45 deg corner chamfer (front kept clear of the hood's swing)
BEAM_X = [-210.0, -130.0, 60.0, 210.0]     # the front and rear ones sit on the shock towers
BEAM_HALF = 180.0                          # 4 x 360 mm: fits the leftover 2020 with room for saw cuts
for i, x in enumerate(BEAM_X):
    add(f"deck_beam_{i + 1}", extrusion(2 * BEAM_HALF, (x, -BEAM_HALF, DECK_Z + EXT / 2), "y"), ALU, "frame", "stock",
        mass=EXT_KG_PER_M * 2 * BEAM_HALF / 1000, src=f"2020 extrusion, cut {2 * BEAM_HALF:.0f} mm (leftover stock)")

POSTS = [(-130.0, 150.0), (60.0, 160.0)]    # on the compute and battery cross rails; end beams sit on the shock towers


def deck_post(x, y):
    """Printed post from a cross rail (through the floor) up to a deck beam. Bolt holes sit beside the column so a
    hex key reaches them: foot bolt on the outboard side, top bolt on the inboard side."""
    s = 1 if y > 0 else -1
    zf = Z0 + CP
    p = bx(x - 12, x + 12, y - 12, y + 12, zf, DECK_Z).edges("|Z").fillet(3)
    p = p.cut(bx(x - 7, x + 7, y - 7, y + 7, zf + 8, DECK_Z - 8))                         # hollow column
    p = p.union(bx(x - 12, x + 12, min(y, y + s * 28), max(y, y + s * 28), zf, zf + 6))
    p = p.union(bx(x - 12, x + 12, min(y, y - s * 28), max(y, y - s * 28), DECK_Z - 6, DECK_Z))
    p = p.union(bx(x - 2, x + 2, min(y, y + s * 28), max(y, y + s * 28), zf + 6, zf + 28))    # gusset
    p = p.union(bx(x - 2, x + 2, min(y, y - s * 28), max(y, y - s * 28), DECK_Z - 28, DECK_Z - 6))
    p = p.cut(cyl(2.75, 10, (x, y + s * 20, zf - 1), (0, 0, 1)))
    p = p.cut(cyl(2.75, 10, (x, y - s * 20, DECK_Z - 8), (0, 0, 1)))
    EXTRA_FLOOR_BOLTS.append((x, y + s * 20))
    return p


for x, y in POSTS:
    for s, nm in ((1, "left"), (-1, "right")):
        add(f"deck_post_{'mid' if x < 0 else 'front'}_{nm}", deck_post(x, s * y), PRINT, "cargo", "printed", dens=PLA_PART)


def chamfer_rect(hx, hy, ch, z0, z1):
    pts = [(hx, -hy + ch), (hx, hy - ch), (hx - ch, hy), (-hx + ch, hy), (-hx, hy - ch), (-hx, -hy + ch), (-hx + ch, -hy), (hx - ch, -hy)]
    return cq.Workplane("XY").workplane(offset=z0).polyline(pts).close().extrude(z1 - z0)


bin_wall = chamfer_rect(BIN_X, BIN_Y, BIN_CH, BIN_Z0, BIN_TOP).cut(
    chamfer_rect(BIN_X - CP, BIN_Y - CP, BIN_CH - CP * (2 - math.sqrt(2)), BIN_Z0 - 1, BIN_TOP + 1))
for s in (1, -1):                                                                     # hand holds
    bin_wall = bin_wall.cut(bx(-55, 55, s * BIN_Y - 10, s * BIN_Y + 10, BIN_TOP - 50, BIN_TOP - 22).edges("|Y").fillet(12))
bin_deck = chamfer_rect(BIN_X - CP, BIN_Y - CP, BIN_CH - CP * (2 - math.sqrt(2)), BIN_Z0, BIN_Z0 + CP)


def bin_clip():
    """Corner clip inside the bin at the front-left chamfer: one leg on the deck, one up the chamfer panel."""
    base = bx(-22, 22, -16, 0, 0, 3).union(bx(-22, 22, -3, 0, 0, 34))
    for k in (-1, 1):
        base = base.union(cq.Workplane("YZ").polyline([(-3, 3), (-14, 3), (-3, 14)]).close().extrude(2.5).translate((k * 18 - 1.25, 0, 0)))
    base = base.cut(cyl(2.2, 10, (0, -9, -1), (0, 0, 1))).cut(cyl(2.2, 10, (0, 1, 22), (0, -1, 0)))
    mx = BIN_X - BIN_CH / 2 - CP / math.sqrt(2)
    my = BIN_Y - BIN_CH / 2 - CP / math.sqrt(2)
    return base.rotate((0, 0, 0), (0, 0, 1), -45).translate((mx, my, BIN_Z0 + CP))


bc_ = bin_clip()
for name, (sx, sy) in CORNERS.items():
    add(f"bin_clip_{name}", at_corner(bc_, sx, sy), CHAR, "cargo", "printed", dens=PLA_PART)

# ======================================================================
# BAY COOLING: phone low in the front of the bay, fan behind the exhaust grille at the rear
# ======================================================================
PH = (166.0, 75.2, 8.9)                   # Boost Celero5G (2024), lying flat, long side across the rover
PH_XC, PH_Z0 = 197.0, Z0 + CP + 18.0      # phone bottom face 18 mm above the floor so air passes under it
phl, phw = PH[0] / 2, PH[1] / 2
add("phone_celero5g", bx(PH_XC - phw, PH_XC + phw, -phl, phl, PH_Z0, PH_Z0 + PH[2]).edges("|Z").fillet(8), DARK, "compute", "bought",
    mass=0.205, src="Boost Celero5G (2024), you have it")
pt_ = bx(PH_XC - phw - 4, PH_XC + phw + 4, -phl - 4, phl + 4, PH_Z0 - 3, PH_Z0)
pt_ = pt_.cut(bx(PH_XC - phw + 10, PH_XC + phw - 10, -phl + 12, phl - 12, PH_Z0 - 4, PH_Z0 + 1))         # open middle for air
for sy_ in (-1, 1):
    pt_ = pt_.union(bx(PH_XC - phw - 4, PH_XC + phw + 4, min(sy_ * (phl + 1), sy_ * (phl + 4)), max(sy_ * (phl + 1), sy_ * (phl + 4)), PH_Z0, PH_Z0 + 6))
    pt_ = pt_.cut(bx(PH_XC - 9, PH_XC + 9, min(sy_ * phl, sy_ * (phl + 5)), max(sy_ * phl, sy_ * (phl + 5)), PH_Z0 + 1, PH_Z0 + 7))  # USB-C / button gaps
for sx_ in (-1, 1):
    pt_ = pt_.union(bx(min(PH_XC + sx_ * (phw + 1), PH_XC + sx_ * (phw + 4)), max(PH_XC + sx_ * (phw + 1), PH_XC + sx_ * (phw + 4)), -phl - 4, phl + 4, PH_Z0, PH_Z0 + 4))
PT_LEGS = [(PH_XC + a * (phw - 2), b * (phl - 10)) for a in (-1, 1) for b in (-1, 1)]
for x, y in PT_LEGS:
    pt_ = pt_.union(bx(x - 6, x + 6, y - 6, y + 6, Z0 + CP, PH_Z0 - 3))
    pt_ = pt_.union(bx(x - 9, x + 9, y - 9, y + 9, Z0 + CP, Z0 + CP + 4))
    pt_ = pt_.cut(cyl(2.25, PH_Z0, (x, y, Z0), (0, 0, 1)))
EXTRA_M4_FLOOR = list(PT_LEGS)
add("phone_tray", pt_, PRINT, "compute", "printed", dens=PLA_PART)


# ======================================================================
# ONBOARD CHARGER: wall cord -> C14 inlet on the rear wall -> 1 ft C14-to-outlet adapter -> charger's own plug
# ======================================================================
CHG = (60.0, 135.0, 38.0)                 # typical 42 V 2 A hoverboard charger brick (measure yours)
CHG_X0 = -322.0
add("charger_42v", bx(CHG_X0, CHG_X0 + CHG[0], -CHG[1] / 2, CHG[1] / 2, Z0 + CP, Z0 + CP + CHG[2]).edges("|Y").fillet(5), DARK,
    "power", "bought", mass=0.35, src="42 V 2 A hoverboard charger")
sx0, sx1 = CROSS_X[0] - 12, CROSS_X[0] + 12
zc_top = Z0 + CP + CHG[2]
# v4.3: the rear deck beam moved onto the rear shock towers, so the bridge is just the charger hold-down now
br = bx(sx0, sx1, -CHG[1] / 2 - 4.5, CHG[1] / 2 + 4.5, zc_top + 0.5, zc_top + 5)                        # hold-down bar
for sy_ in (-1, 1):
    y_in, y_out = sy_ * (CHG[1] / 2 + 0.5), sy_ * (CHG[1] / 2 + 4.5)
    br = br.union(bx(sx0, sx1, min(y_in, y_out), max(y_in, y_out), Z0 + CP, zc_top + 5))                   # legs
    br = br.union(bx(sx0, sx1, min(y_in, sy_ * (CHG[1] / 2 + 12)), max(y_in, sy_ * (CHG[1] / 2 + 12)), Z0 + CP, Z0 + CP + 5))
    br = br.cut(cyl(2.75, 10, (CROSS_X[0], sy_ * (CHG[1] / 2 + 8.5), Z0), (0, 0, 1)))
    EXTRA_FLOOR_BOLTS.append((CROSS_X[0], sy_ * (CHG[1] / 2 + 8.5)))
add("rear_bridge", br, PRINT, "cargo", "printed", dens=PLA_PART)

INLET = (-BL / 2, 75.0, 225.0)            # C14 inlet, rear wall, left of center (opposite the exhaust)
iy, iz = INLET[1], INLET[2]
add("ac_inlet_c14", bx(-BL / 2 - 2, -BL / 2, iy - 27, iy + 27, iz - 15, iz + 15).union(
    bx(-BL / 2 + CP, -BL / 2 + CP + 32, iy - 13.5, iy + 13.5, iz - 10, iz + 10)), DARK, "power", "bought", mass=0.08,
    src="panel-mount C14 to C13 extension, 1 ft")
tub_band = tub_band.cut(bx(-BL / 2 - 6, -BL / 2 + 2, iy - 14.5, iy + 14.5, iz - 10.5, iz + 10.5))
for yy in (iy - 20, iy + 20):
    tub_band = tub_band.cut(cyl(1.7, 14, (-BL / 2 - 8, yy, iz), (1, 0, 0)))
# printed rain hood with a drop-down flap: lift the flap, plug in, the cord holds it up
HD = 34.0
XB = -BL / 2 - 2                          # outside face of the inlet flange
rh = bx(XB - 3, XB, iy - 33, iy + 33, iz - 26, iz + 28).cut(bx(XB - 4, XB + 1, iy - 15, iy + 15, iz - 11, iz + 11))
rh = rh.union(bx(XB - 3 - HD, XB - 3, iy - 33, iy + 33, iz + 25, iz + 28))
for y0_ in (iy - 33, iy + 30):
    rh = rh.union(bx(XB - 3 - HD, XB - 3, y0_, y0_ + 3, iz - 26, iz + 28))
for yy in (iy - 20, iy + 20):
    rh = rh.cut(cyl(1.7, 14, (XB - 8, yy, iz), (1, 0, 0)))
PINX, PINZ = XB - 3 - HD + 4, iz + 20
rh = rh.cut(cyl(1.7, 80, (PINX, iy - 40, PINZ), (0, 1, 0)))
add("inlet_rain_hood", rh, CHAR, "power", "printed", dens=PLA_PART)
flap = bx(PINX - 4, PINX - 1, iy - 29.5, iy + 29.5, iz - 25, PINZ).union(cyl(3.5, 59, (PINX, iy - 29.5, PINZ), (0, 1, 0)))
flap = flap.cut(cyl(1.7, 80, (PINX, iy - 40, PINZ), (0, 1, 0)))
add("inlet_flap", flap, CHAR, "power", "printed", dens=PLA_PART)

# floor holes: plates, clips, formers, glands
floor = holes_z(floor, plate_bolts + [b for _, _, b in CLIPS] + FORMER_BOLTS, 5.5, Z0, Z0 + CP)
_pg13 = step("cable_gland_body_pg13p5.step")
GLAND_X = {"front": 258.0, "rear": -250.0}    # rear one 8 mm further in, so its nut under the floor clears the rear cross rail
GLAND_Y = 160.0
for side, s in (("left", 1), ("right", -1)):
    for ax, sx in AXLES:
        gx = GLAND_X[ax]
        g = _pg13.translate((gx, s * GLAND_Y, Z0 + CP + 3))
        # front glands carry the servo leads, rear ones the hub motor phase and hall wires
        add(f"gland_{'servo' if sx > 0 else 'motor_rear'}_{side}", g, DARK, "body", "bought", mass=0.01, src="PG13.5 nylon gland")
        floor = floor.cut(g).cut(cyl(10.25, CP + 2, (gx, s * GLAND_Y, Z0 - 1), (0, 0, 1)))
    # slot for the rear shock to pass up through the floor into its tower (the front towers have no shock now)
    floor = floor.cut(bx(-207, -163, s * SHK_Y - 14, s * SHK_Y + 14, Z0 - 1, Z0 + CP + 1))


# ======================================================================
# CAMERAS: Logitech C270 in printed pods. Pods print standing up, no supports.
# ======================================================================


def stad(x0, x1, w, h, r, yc=0.0, zc=0.0):
    return bx(x0, x1, yc - w / 2, yc + w / 2, zc - h / 2, zc + h / 2).edges("|X").fillet(r)


def tilt(wp, yc):
    return wp.rotate((0, yc, 0), (0, yc + 1, 0), C270_TILT)


CAM_SET = 2.0                              # camera face sits 2 mm behind the pod face, so the tilted wall stays >= 2.8 mm


def c270(yc):
    w, h, d = C270
    b = stad(-d - CAM_SET, -CAM_SET, w, h, h / 2 - 0.5, yc).union(cyl(7.0, 1.0, (-CAM_SET, yc, 0), (1, 0, 0)))
    return tilt(b, yc)


SL_X0, SL_Z0, SL_Z1 = -36.0, -26.0, 26.0   # sleeve: back face, bottom (rests on the band's cut edge), top


def pod(cams, hw, extra=None):
    """Local frame: band outer face at x = 0, camera looks +x. Sleeve through the band, camera slides in from the back.
    extra: the flange, joined before the camera pockets are cut so nothing fills them."""
    p = bx(SL_X0, 3, -hw, hw, SL_Z0, SL_Z1).edges("|Z").fillet(4)
    if extra is not None:
        p = p.union(extra)
    for yc in cams:
        p = p.cut(tilt(stad(-50, -CAM_SET, C270[0] + 1.5, C270[1] + 1.5, (C270[1] + 1.5) / 2 - 0.5, yc), yc))
        p = p.cut(tilt(stad(-4, 12, 34, 24, 11.5, yc), yc))
    return p


def back_cap(cams, hw, screws):
    c = bx(SL_X0 - 3, SL_X0, -hw, hw, SL_Z0, SL_Z1).edges("|X").fillet(3)
    for yc in cams:
        c = c.cut(bx(SL_X0 - 4, SL_X0 + 1, yc - 6, yc + 6, SL_Z0 - 1, SL_Z0 + 12))       # USB cable notch
    for y, z in screws:
        c = c.cut(cyl(1.7, 6, (SL_X0 - 5, y, z), (1, 0, 0)))
    return c


def place(wp, at, yaw):
    return wp.rotate((0, 0, 0), (0, 0, 1), yaw).translate(at)


# --- front stereo pair: two C270s in one rigid bar, 110 mm baseline ---
SCAMS = (STEREO_B / 2, -STEREO_B / 2)
S_HW = STEREO_B / 2 + C270[0] / 2 + 5                       # 96.5
s_screws = [(0, -21), (80, -21), (-80, -21)]
st = pod(SCAMS, S_HW, bx(0, 3, -105, 105, SL_Z0, 34).edges("|X and >Z").fillet(8))   # flat flange, flush at the bottom
st = st.cut(bx(SL_X0 - 1, -6, -14, 14, -16, 21))            # hollow between the two cameras (back cap closes it)
for y, z in s_screws:
    st = st.cut(cyl(1.25, 10, (SL_X0 - 1, y, z), (1, 0, 0)))
S_BOLTS = [(y, z) for y in (101, -101) for z in (-15, 15)]
for y, z in S_BOLTS:
    st = st.cut(cyl(2.2, 20, (-10, y, z), (1, 0, 0)))
S_AT = (BL / 2, 0, CAM_Z)
add("hood_stereo_pod", place(st, S_AT, 0), CHAR, "cameras", "printed", dens=PLA_PART)
add("hood_stereo_back_cap", place(back_cap(SCAMS, S_HW, s_screws), S_AT, 0), CHAR, "cameras", "printed", dens=PLA_THIN)
bp = bx(-2 * CP, -CP, -105, 105, -32, 32).cut(bx(-10, 1, -S_HW - 0.5, S_HW + 0.5, SL_Z0, SL_Z1 + 0.5))
for y, z in S_BOLTS:
    bp = bp.cut(cyl(2.2, 20, (-10, y, z), (1, 0, 0)))
add("hood_stereo_back_plate", place(bp, S_AT, 0), CHAR, "cameras", "printed", dens=PLA_PART)
for yc, nm in ((STEREO_B / 2, "cam_front_left"), (-STEREO_B / 2, "cam_front_right")):
    add(nm, place(c270(yc), S_AT, 0), DARK, "cameras", "bought", mass=0.065, src="Logitech C270 (clip removed)")
hood_band = hood_band.cut(place(bx(-10, 5, -S_HW - 0.5, S_HW + 0.5, SL_Z0, SL_Z1 + 0.5), S_AT, 0))
for y, z in S_BOLTS:
    hood_band = hood_band.cut(place(cyl(2.2, 20, (-10, y, z), (1, 0, 0)), S_AT, 0))

# --- side cameras in the two front corners, aimed 45 deg out ---
P_HW = C270[0] / 2 + 4.5                                     # 41
p_screws = [(25, -21), (-25, -21)]
for nm, (sx, sy) in (("left", (1, 1)), ("right", (1, -1))):
    a = math.radians(sy * SIDE_YAW)
    ccx, ccy = sx * CX, sy * CY
    at = (ccx + BR * math.cos(a), ccy + BR * math.sin(a), CAM_Z)
    yaw = math.degrees(a)
    # curved flange: a 3 mm patch of the R110 corner, flush with the sleeve bottom
    wedge = (cq.Workplane("XY").workplane(offset=CAM_Z + SL_Z0)
             .polyline([(ccx, ccy)] + [(ccx + 300 * math.cos(a + math.radians(d)), ccy + 300 * math.sin(a + math.radians(d))) for d in (-31, -15, 0, 15, 31)])
             .close().extrude(34 - SL_Z0))
    fl = cyl(BR + 3, 34 - SL_Z0, (ccx, ccy, CAM_Z + SL_Z0), (0, 0, 1)).cut(cyl(BR, 80, (ccx, ccy, CAM_Z - 40), (0, 0, 1))).intersect(wedge)
    fl_local = fl.translate((-at[0], -at[1], -at[2])).rotate((0, 0, 0), (0, 0, 1), -yaw)
    sp = place(pod((0.0,), P_HW, fl_local), at, yaw)
    bolts = [(math.radians(d), z) for d, z in ((-26.5, 0), (26.5, 0), (0, 30))]
    for da, z in bolts:
        dvec = (math.cos(a + da), math.sin(a + da), 0)
        h = cyl(2.2, 24, (ccx + 98 * dvec[0], ccy + 98 * dvec[1], CAM_Z + z), dvec)
        sp = sp.cut(h)
        hood_band = hood_band.cut(h)
    for y, z in p_screws:
        sp = sp.cut(place(cyl(1.25, 10, (SL_X0 - 1, y, z), (1, 0, 0)), at, yaw))
    add(f"hood_pod_{nm}", sp, CHAR, "cameras", "printed", dens=PLA_PART)
    add(f"hood_pod_cap_{nm}", place(back_cap((0.0,), P_HW, p_screws), at, yaw), CHAR, "cameras", "printed", dens=PLA_THIN)
    add(f"cam_{nm}", place(c270(0.0), at, yaw), DARK, "cameras", "bought", mass=0.065, src="Logitech C270 (clip removed)")
    hood_band = hood_band.cut(place(bx(-16, 5, -P_HW - 0.5, P_HW + 0.5, SL_Z0, SL_Z1 + 0.5), at, yaw))

# ======================================================================
# GPS under the lid, e-stop, hinges, latches, fenders, bumper
# ======================================================================
gt = bx(GPS_X - 40, GPS_X + 40, -35, 35, ZT - CP - 12, ZT - CP - 10)
for y0 in (29, -35):
    gt = gt.union(bx(GPS_X - 40, GPS_X + 40, y0, y0 + 6, ZT - CP - 12, ZT - CP))
GPS_SCREWS = [(GPS_X + dx, sy * 32) for dx in (-28, 28) for sy in (1, -1)]
for x, y in GPS_SCREWS:
    gt = gt.cut(cyl(1.7, 10, (x, y, ZT - CP - 9), (0, 0, 1)))
    lid = lid.cut(cyl(2.2, 10, (x, y, ZT - 6), (0, 0, 1)))
add("hood_gps_tray", gt, CHAR, "nav", "printed", dens=PLA_PART)
add("gps_bn220", bx(GPS_X - 11, GPS_X + 11, -10, 10, ZT - CP - 9.9, ZT - CP - 3.9), PCB, "nav", "bought", mass=0.006,
    src="Beitian BN-220 GNSS")
add("gps_ground_plane", bx(GPS_X - 35, GPS_X + 35, -28, 28, ZT - CP - 10, ZT - CP - 9.9), STEEL, "nav", "bought",
    mass=0.001, src="aluminum tape on the tray")

def grille(w, h, depth=10.0, frame=10.0, n=3):
    """Louvered vent. Local: band outer face at x = 0, outside is +x, slats shed rain downward. Hole is w (y) x h (z)."""
    g = bx(0, 3, -w / 2 - frame, w / 2 + frame, -h / 2 - frame, h / 2 + frame).cut(bx(-1, 4, -w / 2, w / 2, -h / 2, h / 2))
    g = g.union(bx(0, depth, -w / 2 - 2, -w / 2, -h / 2, h / 2)).union(bx(0, depth, w / 2, w / 2 + 2, -h / 2, h / 2))
    for k in range(n):
        zc_ = -h / 2 + h * (k + 1) / (n + 1) + 4
        slat = (cq.Workplane("XZ").polyline([(0, zc_ + 2.5), (0, zc_ - 0.5), (depth, zc_ - depth - 0.5), (depth, zc_ - depth + 2.5)])
                .close().extrude(w / 2, both=True))
        g = g.union(slat)
    for yy in (-w / 2 - 6, w / 2 + 6):                  # bolts outside the slat cheeks so a driver reaches them
        g = g.cut(cyl(2.2, 10, (-5, yy, 0), (1, 0, 0)))
    return g


VENT_W, VENT_H = 56.0, 40.0
EXH = (-BL / 2, -75.0, 225.0)             # exhaust, low on the tub's rear wall (the hood is cargo space now)
INT = (BL / 2, 56.0, 216.0)               # intake, low on the tub's front band
add("tub_exhaust_grille", place(grille(VENT_W, VENT_H), EXH, 180), CHAR, "body", "printed", dens=PLA_PART)
add("tub_intake_grille", place(grille(VENT_W, VENT_H), INT, 0), CHAR, "body", "printed", dens=PLA_PART)
tub_band = tub_band.cut(place(bx(-6, 2, -VENT_W / 2, VENT_W / 2, -VENT_H / 2, VENT_H / 2), EXH, 180))
tub_band = tub_band.cut(place(bx(-6, 2, -VENT_W / 2, VENT_W / 2, -VENT_H / 2, VENT_H / 2), INT, 0))
for yy in (-VENT_W / 2 - 6, VENT_W / 2 + 6):
    tub_band = tub_band.cut(place(cyl(2.2, 14, (-8, yy, 0), (1, 0, 0)), EXH, 180))
    tub_band = tub_band.cut(place(cyl(2.2, 14, (-8, yy, 0), (1, 0, 0)), INT, 0))
SPLICES["tub_splice_front"] = SPLICES["tub_splice_front"].cut(place(cyl(2.2, 14, (-8, -VENT_W / 2 - 6, 0), (1, 0, 0)), INT, 0))

# 40 mm fan right behind the exhaust grille; its plate shares the grille's two bolts
FAN_Y = EXH[1]
add("bay_fan_40mm", bx(-BL / 2 + CP + 3, -BL / 2 + CP + 13, FAN_Y - 20, FAN_Y + 20, EXH[2] - 20, EXH[2] + 20).cut(
    cyl(18, 12, (-BL / 2, FAN_Y, EXH[2]), (1, 0, 0))), DARK, "compute", "bought", mass=0.02, src="40 x 40 x 10 mm 5 V fan, blowing out")
fp = bx(-BL / 2 + CP, -BL / 2 + CP + 3, FAN_Y - VENT_W / 2 - 12, FAN_Y + VENT_W / 2 + 12, EXH[2] - 22, EXH[2] + 22)
fp = fp.cut(cyl(18.5, 6, (-BL / 2, FAN_Y, EXH[2]), (1, 0, 0)))
for yy in (FAN_Y - 16, FAN_Y + 16):
    for zz in (EXH[2] - 16, EXH[2] + 16):
        fp = fp.cut(cyl(1.7, 6, (-BL / 2, yy, zz), (1, 0, 0)))
for yy in (FAN_Y - VENT_W / 2 - 6, FAN_Y + VENT_W / 2 + 6):
    fp = fp.cut(cyl(2.2, 6, (-BL / 2, yy, EXH[2]), (1, 0, 0)))
add("fan_plate", fp, PRINT, "compute", "printed", dens=PLA_PART)

# ---------- powered USB hub on the inside of the left tub wall ----------
HUB = (90.0, 25.0, 50.0)                  # Waveshare USB-HUB-4U envelope (check yours), standing on its long edge
HX0, HZ0 = -130.0, Z0 + CP + 45          # v4.3: moved forward, the rear shock tower took its old spot
add("usb_hub_4port", bx(HX0, HX0 + HUB[0], BW / 2 - CP - 3 - HUB[1], BW / 2 - CP - 3, HZ0 + 4, HZ0 + 4 + HUB[2]), STEEL, "compute", "bought",
    mass=0.12, src="Waveshare USB-HUB-4U, 5 V DC jack")
hb = bx(HX0 - 5, HX0 + HUB[0] + 5, BW / 2 - CP - 3, BW / 2 - CP, HZ0, HZ0 + HUB[2] + 14)
hb = hb.union(bx(HX0 - 5, HX0 + HUB[0] + 5, BW / 2 - CP - HUB[1] - 6, BW / 2 - CP, HZ0, HZ0 + 4))
for xx in (HX0 + 20, HX0 + HUB[0] - 20):
    hb = hb.cut(bx(xx - 2, xx + 2, BW / 2 - CP - 4, BW / 2 - CP + 1, HZ0 + 12, HZ0 + 40))          # zip-tie slots
for xx in (HX0 + 5, HX0 + HUB[0] - 5):
    h_ = cyl(2.2, 14, (xx, BW / 2 - CP - 8, HZ0 + HUB[2] + 9), (0, 1, 0))
    hb = hb.cut(h_); tub_band = tub_band.cut(h_)
add("usb_hub_bracket", hb, PRINT, "compute", "printed", dens=PLA_PART)

lid = lid.cut(cyl(11.15, 12, (ES[0], ES[1], ZT - 8), (0, 0, 1)))
lid = lid.cut(bx(ES[0] - 1.6, ES[0] + 1.6, ES[1] + 11, ES[1] + 13.2, ZT - 8, ZT + 1))
eb = cyl(20, 2.0, (ES[0], ES[1], ZT - CP - 2.0), (0, 0, 1)).cut(cyl(11.15, 4, (ES[0], ES[1], ZT - 8), (0, 0, 1)))
eb = eb.cut(bx(ES[0] - 1.6, ES[0] + 1.6, ES[1] + 11, ES[1] + 13.2, ZT - 8, ZT + 1))
add("hood_estop_backer", eb, CHAR, "safety", "printed", dens=PLA_THIN)
add("estop_button", cyl(20, 18, (ES[0], ES[1], ZT), (0, 0, 1)).union(cyl(10.9, 6.4, (ES[0], ES[1], ZT - 6.4), (0, 0, 1))),
    RED, "safety", "bought", mass=0.08, src="Dayton 30G257 22 mm e-stop, 1NC")
add("estop_contact_block", bx(ES[0] - 15, ES[0] + 15, ES[1] - 15, ES[1] + 15, ZT - 6.4 - 38, ZT - 6.5), DARK,
    "safety", "bought", mass=0.03)

# hinges at the rear seam (v3 leaves), axis behind the rear band, M5 x 40 pin
HX, HZ = -BL / 2 - 12.0, ZR
for side, s in (("left", 1), ("right", -1)):
    yc = s * 90.0
    lo = bx(-BL / 2 - 4, -BL / 2, yc - 22, yc + 22, ZR - 46, ZR - 2).union(
        cyl(7, 14, (HX, yc - 7, HZ), (0, 1, 0))).union(bx(HX, -BL / 2 - 2, yc - 7, yc + 7, ZR - 16, HZ))
    lo = lo.cut(cyl(2.75, 50, (HX, yc - 25, HZ), (0, 1, 0)))
    hi = (bx(-BL / 2 - 4, -BL / 2, yc - 22, yc + 22, ZR + 2, ZR + 46)
          .union(cyl(7, 14, (HX, yc - 22, HZ), (0, 1, 0))).union(cyl(7, 14, (HX, yc + 8, HZ), (0, 1, 0)))
          .union(bx(HX, -BL / 2 - 2, yc - 22, yc - 8, HZ, ZR + 16)).union(bx(HX, -BL / 2 - 2, yc + 8, yc + 22, HZ, ZR + 16)))
    hi = hi.cut(cyl(2.75, 50, (HX, yc - 25, HZ), (0, 1, 0)))
    for zz, which in ((ZR - 36, "lo"), (ZR - 24, "lo"), (ZR + 24, "hi"), (ZR + 38, "hi")):      # hood leaf bolts above the knuckles, so a driver reaches them
        for dy in (-14, 14):
            h = cyl(2.2, 20, (-BL / 2 - 10, yc + dy, zz), (1, 0, 0))
            if which == "lo":
                lo = lo.cut(h); tub_band = tub_band.cut(h)
            else:
                hi = hi.cut(h); hood_band = hood_band.cut(h)
                STRIPS["hood_seam_strip_rear"] = STRIPS["hood_seam_strip_rear"].cut(h)
    add(f"hinge_tub_{side}", lo, CHAR, "body", "printed", dens=PLA_PART)
    add(f"hood_hinge_{side}", hi, CHAR, "body", "printed", dens=PLA_PART)

for side, s in (("left", 1), ("right", -1)):
    yc = s * 90.0
    # bought draw latch: 1.5 mm base plates, holes at the ends so a driver clears the lever and hook
    add(f"latch_body_{side}", bx(BL / 2, BL / 2 + 1.5, yc - 13, yc + 13, ZR - 36, ZR - 4).union(
        bx(BL / 2 + 1.5, BL / 2 + 10, yc - 7, yc + 7, ZR - 25, ZR - 3)), STEEL, "body", "bought", mass=0.02,
        src="40 mm stainless draw latch (body + keeper)")
    add(f"keeper_{side}", bx(BL / 2, BL / 2 + 1.5, yc - 12, yc + 12, ZR + 6, ZR + 22).union(
        bx(BL / 2 + 1.5, BL / 2 + 6, yc - 4, yc + 4, ZR + 6, ZR + 10)), STEEL, "body", "bought", mass=0.01,
        src="keeper, comes with the latch")
    for dy in (-8, 8):
        tub_band = tub_band.cut(cyl(1.7, 12, (BL / 2 - 6, yc + dy, ZR - 31), (1, 0, 0)))
        h = cyl(1.7, 14, (BL / 2 - 9, yc + dy, ZR + 16), (1, 0, 0))
        hood_band = hood_band.cut(h)
        STRIPS["hood_seam_strip_front"] = STRIPS["hood_seam_strip_front"].cut(h)

# fenders over the rear hub wheels (v3 part, turned around). The steered front wheels run outside the body without fenders.
FR = WHEEL_D / 2 + 12.5 + 24.0          # 24 mm more for suspension bump travel
FENDER_X = (DRIVE_X - 60, DRIVE_X - 20, CX - 7)      # all on the flat part of the band


def fender(s):
    y0, y1 = (BW / 2 + 0.2, TIRE_Y + 34) if s > 0 else (-TIRE_Y - 34, -BW / 2 - 0.2)
    arc = (cyl(FR + 3, y1 - y0, (DRIVE_X, y0, AXLE_Z), (0, 1, 0)).cut(cyl(FR, y1 - y0 + 2, (DRIVE_X, y0 - 1, AXLE_Z), (0, 1, 0))))
    keep = cq.Workplane("XZ").polyline([(DRIVE_X, AXLE_Z), (DRIVE_X + 400 * math.cos(math.radians(27)), AXLE_Z + 400 * math.sin(math.radians(27))),
                                        (DRIVE_X, AXLE_Z + 400), (DRIVE_X - 400 * math.cos(math.radians(27)), AXLE_Z + 400 * math.sin(math.radians(27)))]).close().extrude(-1000, both=True)
    arc = arc.intersect(keep)
    fy0, fy1 = (BW / 2 + 0.2, BW / 2 + 4.2) if s > 0 else (-BW / 2 - 4.2, -BW / 2 - 0.2)
    flange = bx(DRIVE_X - 80, CX + 6, fy0, fy1, WHEEL_D + 3.5, AXLE_Z + FR + 36).edges("|Y").fillet(8)   # flat tab only where the band is flat
    f = arc.union(flange)
    for xx in FENDER_X:
        f = f.cut(cyl(2.2, 20, (xx, -s * 10 + s * BW / 2, AXLE_Z + FR + 22), (0, s, 0)))
    return f


for side, s in (("left", 1), ("right", -1)):
    add(f"fender_rear_{side}", fender(s).mirror("YZ"), CHAR, "body", "printed", dens=PLA_PART)
    for xx in FENDER_X:
        tub_band = tub_band.cut(cyl(2.2, 20, (-xx, s * (BW / 2 - 10), AXLE_Z + FR + 22), (0, s, 0)))

# bumper (v3)
BUMP_X0, BUMP_Z = 352.0, 100.0
_zip = step("adafruit_817_micro_switch_zippy.step")
FCR = CROSS_X[-1]


def bumper_block(yc):
    x0, x1 = 298.0, 340.0
    b = bx(x0, x1, yc - 15, yc + 15, BUMP_Z - 15, RAIL_BOT).edges("|X").fillet(3)
    b = b.cut(cyl(2.9, 50, (x0 - 2, yc, BUMP_Z), (1, 0, 0)))
    pts = [(FCR, yc - 8), (FCR, yc + 8)]
    b = holes_z(b, pts, 5.5, BUMP_Z - 15, RAIL_BOT)
    for x, y in pts:
        b = b.cut(cyl(5.2, RAIL_BOT - 10 - (BUMP_Z - 15) + 1, (x, y, BUMP_Z - 16), (0, 0, 1)))
    return b


for side, s in (("left", 1), ("right", -1)):
    yc = s * 150.0
    add(f"bumper_block_{side}", bumper_block(yc), CHAR, "safety", "printed", dens=PLA_PART)
    blk_i = len(parts) - 1
    add(f"bumper_rod_{side}", cyl(2.5, 62, (BUMP_X0 - 54, yc, BUMP_Z), (1, 0, 0)), STEEL, "safety", "bought",
        mass=0.01, src="M5 x 70 bolt as guide rod")
    sw = _zip.rotate((0, 0, 0), (1, 0, 0), 90)
    sb = bbox(sw)
    y_target = yc + 15 if s > 0 else yc - 15 - sb.ylen
    sw = sw.translate((BUMP_X0 - 0.5 - sb.xmax, y_target - sb.ymin, BUMP_Z - (sb.zmin + sb.zmax) / 2))
    add(f"bumper_switch_{side}", sw, DARK, "safety", "bought", mass=0.005, src="Adafruit 817 micro switch")
    for f in sw.faces().vals():
        if f.geomType() == "CYLINDER":
            try:
                r = f._geomAdaptor().Cylinder().Radius()
            except Exception:
                continue
            if 0.9 <= r <= 1.4:
                c = f.Center()
                for t in (1, -1):
                    parts[blk_i]["wp"] = parts[blk_i]["wp"].cut(cyl(0.9, 11, (c.x, yc + t * 16, c.z), (0, -t, 0)))


def bumper_half(s):
    y0, y1 = (0.0, 210.0) if s > 0 else (-210.0, 0.0)
    b = bx(BUMP_X0, BUMP_X0 + 20, y0, y1, BUMP_Z - 12.5, BUMP_Z + 12.5)
    b = b.edges("|Y and >X").fillet(6)
    yc = s * 150.0
    b = b.cut(cyl(2.75, 13, (BUMP_X0 - 1, yc, BUMP_Z), (1, 0, 0)))
    b = b.cut(hexprism(8.2, 20, (BUMP_X0 + 8, yc, BUMP_Z - 10)).union(bx(BUMP_X0 + 4.2, BUMP_X0 + 11.8, yc - 4.1, yc + 4.1, BUMP_Z, BUMP_Z + 13)))
    for yy in (s * 12, s * 30):
        b = b.cut(cyl(2.2, 30, (BUMP_X0 - 5, yy, BUMP_Z), (1, 0, 0)))
    return b


splice = bx(BUMP_X0 - 6, BUMP_X0, -40, 40, BUMP_Z - 10, BUMP_Z + 10)
for yy in (12, 30, -12, -30):
    splice = splice.cut(cyl(2.2, 30, (BUMP_X0 - 15, yy, BUMP_Z), (1, 0, 0)))
for side, s in (("left", 1), ("right", -1)):
    add(f"bumper_bar_{side}", bumper_half(s), CHAR, "safety", "printed", dens=PLA_PART)
add("bumper_splice", splice, CHAR, "safety", "printed", dens=PLA_PART)

floor = holes_z(floor, EXTRA_FLOOR_BOLTS, 5.5, Z0, Z0 + CP)
floor = holes_z(floor, EXTRA_M4_FLOOR, 4.5, Z0, Z0 + CP)

# ======================================================================
# SHEET PARTS (added last so every hole above is in them)
# ======================================================================
for nm, half in (("left", bx(-999, 999, 0, 999, -999, 999)), ("right", bx(-999, 999, -999, 0, -999, 999))):
    add(f"tub_band_{nm}", tub_band.intersect(half), CORO_C, "body", "sheet", dens=CORO)
    add(f"hood_band_{nm}", hood_band.intersect(half), CORO_C, "body", "sheet", dens=CORO)
add("hood_lid", lid, CORO_C, "body", "sheet", dens=CORO)
add("floor_sheet", floor, (0.30, 0.31, 0.33, 1), "body", "sheet", dens=CORO)
add("bin_wall", bin_wall, CORO_C, "cargo", "sheet", dens=CORO)
add("bin_deck", bin_deck, (0.82, 0.84, 0.86, 1), "cargo", "sheet", dens=CORO)
for nm, wp in list(STRIPS.items()) + list(SPLICES.items()):
    add(nm, wp, CORO_C, "body", "sheet", dens=CORO)

HALF_LEN = (BL - 2 * BR) + (BW - 2 * BR) + math.pi * BR      # 1085.6
FLAP = CHAMF * math.sqrt(2)
CUT_LIST = [
    dict(part="tub band half", qty=2, size_mm=[round(HALF_LEN + 4), round(ZR - Z0)], flutes="across the length (they end up vertical)",
         note="wraps the corners; joins at front and rear center on a 60 mm splice"),
    dict(part="hood band half", qty=2, size_mm=[round(HALF_LEN + 4), round(ZC - ZR)], flutes="across the length (vertical)",
         note="same as the tub band, shorter; camera holes at the front"),
    dict(part="lid (cross shape)", qty=1, size_mm=[round(BL - 2 * CHAMF + 2 * (FLAP + 25)), round(BW - 2 * CHAMF + 2 * (FLAP + 25))],
         flutes="along the length", note=f"top {BL - 2 * CHAMF:.0f} x {BW - 2 * CHAMF:.0f} R65, four flaps {FLAP:.1f} + 25 mm hem, corners cut out"),
    dict(part="floor", qty=1, size_mm=[round(BL - 2 * CP - 1), round(BW - 2 * CP - 1)], flutes="either", note="R105 corners"),
    dict(part="seam strip, sides", qty=2, size_mm=[410, 37], flutes="along the length", note="rivet inside the hood band bottom edge"),
    dict(part="seam strip, front/rear", qty=2, size_mm=[210, 37], flutes="along the length", note=""),
    dict(part="tub splice", qty=2, size_mm=[60, round(ZR - 20 - Z0 - 30)], flutes="vertical", note="front and rear center"),
    dict(part="hood splice", qty=1, size_mm=[60, round(ZC - 30 - ZR - 30)], flutes="vertical", note="rear center (front is the stereo back plate)"),
]

PRINT_ONLY = {}
GAUGES = [(1, 13.0), (2, 12.0), (2, 13.0)]   # 1, 2 and 3 notches on top
gauge = None
for i, (fl, ac) in enumerate(GAUGES):
    g = bx(-15, 15, 0, 10, -15, 12).cut(axle_d_solid(AXLE_FIT, -1, 11, fl, ac).translate((-DRIVE_X, 0, -AXLE_Z)))
    for k in range(i + 1):
        g = g.cut(bx(-12 + 5 * k, -9 + 5 * k, -1, 11, 9, 13))
    g = g.translate((36 * i, 0, 0))
    gauge = g if gauge is None else gauge.union(g)
PRINT_ONLY["axle_gauge_set"] = gauge
saw = bx(-30, 30, -16.2, 16.2, 0, 26.2).cut(bx(-31, 31, -10.2, 10.2, 6, 27)).cut(bx(-0.75, 0.75, -17, 17, 6, 27))
PRINT_ONLY["saw_guide_2020"] = saw

# ======================================================================
# EXPORT
# ======================================================================
ORIENT = {"hood_cap_": [((1, 0, 0), 180)], "swing_arm": [((1, 0, 0), 90)], "pivot_bracket": [((1, 0, 0), 180)],
          "bumper_block": [((1, 0, 0), 180)],
          "fender_rear_left": [((1, 0, 0), 90)], "fender_rear_right": [((1, 0, 0), -90)],
          "c_hub_": [((0, 1, 0), -90)], "pivot_hub": [((1, 0, 0), 180)], "rod_support": [((1, 0, 0), 180)],
          "hinge_tub": [((0, 1, 0), -90)], "hood_hinge": [((0, 1, 0), -90)], "bumper_bar": [((0, 1, 0), -90)],
          "bumper_splice": [((0, 1, 0), 90)], "axle_gauge_set": [((1, 0, 0), 90)],
          "tub_intake_grille": [((0, 1, 0), -90)], "usb_hub_bracket": [((1, 0, 0), -90)],
          "rear_bridge": [((0, 1, 0), 90)], "fan_plate": [((0, 1, 0), 90)], "inlet_rain_hood": [((0, 1, 0), 90)],
          "inlet_flap": [((0, 1, 0), 90)],
          "hood_pod_left": [((0, 0, 1), -SIDE_YAW)], "hood_pod_cap_left": [((0, 0, 1), -SIDE_YAW), ((0, 1, 0), 90)],
          "hood_stereo_back_cap": [((0, 1, 0), 90)], "hood_stereo_back_plate": [((0, 1, 0), 90)]}
# Rear corner parts are one print per side (left and right are mirror images). The four shock towers come in two
# shapes: front-left = rear-right turned around, front-right = rear-left. The clamp cap is symmetric.
SAME = {"clamp_cap_rear_left": 2, "bumper_block_left": 2,
        "hinge_tub_left": 2, "hood_hinge_left": 2, "hood_cap_fl": 4, "former_tub_bottom_fl": 12,
        "wall_clip_left_1": 10, "hood_pod_left": 2, "hood_pod_cap_left": 2, "tub_intake_grille": 2,
        "deck_post_mid_left": 4, "bin_clip_fl": 4, "plate_drive_rear_left": 2,
        "shock_tower_front_left": 2, "shock_tower_front_right": 2, "rod_support_front": 2}
SKIP = {"bumper_block_right",
        "hinge_tub_right", "hood_hinge_right", "hood_pod_right", "hood_pod_cap_right", "tub_exhaust_grille",
        "deck_post_mid_right", "deck_post_front_left", "deck_post_front_right", "plate_drive_rear_right",
        "clamp_cap_rear_right", "shock_tower_rear_left", "shock_tower_rear_right", "rod_support_rear"}
SKIP |= {f"hood_cap_{c}" for c in CORNERS if c != "fl"} | {f"bin_clip_{c}" for c in CORNERS if c != "fl"}
SKIP |= {f"former_tub_bottom_{c}" for c in CORNERS if c != "fl"} | {f"former_tub_top_{c}" for c in CORNERS} | {f"hood_former_{c}" for c in CORNERS}
SKIP |= {nm for nm, _, _ in CLIPS if nm != "wall_clip_left_1"}
NICE = {"clamp_cap_rear_left": "axle_clamp_cap", "plate_servo_power": "servo_power_plate", "plate_drive_rear_left": "drive_plate_rear",
        "shock_tower_front_left": "shock_tower_FL_and_RR", "shock_tower_front_right": "shock_tower_FR_and_RL",
        "rod_support_front": "pivot_rod_support", "pivot_hub": "axle_pivot_hub",
        "bumper_block_left": "bumper_block", "hinge_tub_left": "hinge_tub_leaf",
        "hood_hinge_left": "hinge_hood_leaf", "hood_cap_fl": "lid_corner_cap", "former_tub_bottom_fl": "corner_former",
        "wall_clip_left_1": "wall_clip", "hood_pod_left": "side_cam_pod", "hood_pod_cap_left": "side_cam_back_cap",
        "hood_stereo_pod": "stereo_cam_bar", "hood_stereo_back_cap": "stereo_back_cap", "hood_stereo_back_plate": "stereo_inner_plate",
        "hood_gps_tray": "gps_tray", "hood_estop_backer": "estop_backer", "tub_intake_grille": "vent_grille",
        "usb_hub_bracket": "usb_hub_bracket", "deck_post_mid_left": "deck_post", "bin_clip_fl": "bin_corner_clip"}
NICE |= {f"{c}_rear_{sd}": f"{c}_rear_{sd}" for c in ("swing_arm", "pivot_bracket", "fender") for sd in ("left", "right")}


def to_bed(wp, rots):
    for ax, a in rots:
        wp = wp.rotate((0, 0, 0), ax, a)
    bb = bbox(wp)
    return wp.translate((-(bb.xmin + bb.xmax) / 2, -(bb.ymin + bb.ymax) / 2, -bb.zmin)), bb


if __name__ == "__main__":
    os.makedirs(os.path.join(OUT, "stl"), exist_ok=True)
    os.makedirs(os.path.join(OUT, "print"), exist_ok=True)
    for f in os.listdir(os.path.join(OUT, "print")):
        os.remove(os.path.join(OUT, "print", f))
    assy = cq.Assembly(name="campus_rover_v4")
    meta = []
    for p in parts:
        wp = p["wp"]
        shp = wp.val() if len(wp.vals()) == 1 else cq.Compound.makeCompound(wp.vals())
        vol = shp.Volume() / 1000.0
        mass = p["mass"] if p["mass"] is not None else vol * p["dens"] / 1000.0
        c = shp.Center()
        b = shp.BoundingBox()
        m = dict(name=p["name"], group=p["group"], kind=p["kind"], rgba=p["rgba"], mass_kg=round(mass, 4),
                 cg_mm=[round(c.x, 1), round(c.y, 1), round(c.z, 1)], src=p["src"], solids=len(shp.Solids()),
                 bbox_mm=[round(v, 1) for v in (b.xmin, b.ymin, b.zmin, b.xmax, b.ymax, b.zmax)], volume_cm3=round(vol, 1))
        cq.exporters.export(wp, os.path.join(OUT, "stl", p["name"] + ".stl"), tolerance=0.2, angularTolerance=0.15)
        assy.add(wp, name=p["name"], color=cq.Color(*p["rgba"]))
        if p["kind"] == "printed" and p["name"] not in SKIP:
            key = next((k for k in ORIENT if p["name"].startswith(k)), None)
            flat, _ = to_bed(wp, ORIENT.get(key, []))
            fb = bbox(flat)
            qty = SAME.get(p["name"], 1)
            fname = f"{NICE.get(p['name'], p['name'])}_x{qty}.stl"
            cq.exporters.export(flat, os.path.join(OUT, "print", fname), tolerance=0.05, angularTolerance=0.1)
            m["print_size_mm"] = [round(fb.xlen, 1), round(fb.ylen, 1), round(fb.zlen, 1)]
            m["print_file"] = fname
            m["print_qty"] = qty
        meta.append(m)
    for n_, wp in PRINT_ONLY.items():
        flat, _ = to_bed(wp, ORIENT.get(n_, []))
        cq.exporters.export(flat, os.path.join(OUT, "print", n_ + "_x1_PRINT_FIRST.stl"), tolerance=0.05, angularTolerance=0.1)
    assy.export(os.path.join(OUT, "rover_v4.step"))
    json.dump(dict(parts=meta, cut_list=CUT_LIST,
                   wheel_contact=[[KP_X, s * FW_Y] for s in (1, -1)] + [[-DRIVE_X, s * TIRE_Y] for s in (1, -1)],
                   steering=dict(kingpin=[KP_X, KP_Y], wheel_y=FW_Y, wheel_d=FW_D, wheel_w=FW_W, roll_axis_z=ROD_Z,
                                 roll_max_deg=ROLL_MAX, steer_limits_deg=list(STEER_LIM), arm_mm=ARM_R),
                   hinge_axis=[HX, HZ]),
              open(os.path.join(OUT, "parts.json"), "w"), indent=1)
    pr = [m for m in meta if m["kind"] == "printed"]
    print(f"{len(parts)} parts; printed {sum(m['mass_kg'] for m in pr):.2f} kg in {len(pr)} parts; "
          f"sheet {sum(m['mass_kg'] for m in meta if m['kind'] == 'sheet'):.2f} kg; total {sum(m['mass_kg'] for m in meta):.2f} kg")
