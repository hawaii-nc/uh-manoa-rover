"""Rear wheels for rover v6.2: each motor, its wheel and their bearings on a swinging arm of three flat plates.

One side, from the wheel in:

    wheel + hex hub - outer plate (bearing) - side rail above - inner plate (bearing) - coupler - motor plate - 5203 motor

The three plates are one block, tied by four M5 x 90 bolts with plain round spacers. The block swings on a 12 mm steel
rod ahead of the wheel. Two shaft supports (SK12) hold the rod: one under the side rail, between the outer and inner
plates, and one under a short rail further in. The two are 80 mm apart, so the wheel cannot lean. Two coil springs
stand between the outer and inner plates, one each side of the axle, right under the side rail.

Drawn with the arm all the way UP (springs squashed). pose(shape, down) swings it: down = how far the wheel has dropped
from there, mm. STAND is where it sits with 20 kg of groceries aboard.

Frame: x forward, y left, z up, mm, fixed to the rover's frame. The ground is at z = -STAND. The left side is drawn; the
right is its mirror. The plates are flat, so a left plate turned over is a right plate: three shapes, two of each.
Sizes of bought parts are the makers' (links in PARTS_LIST.xlsx); SCALED marks ones read off a drawing with no number.
"""
import math

from build123d import (Axis, Box, Circle, Cone, Cylinder, Helix, Plane, Pos, RegularPolygon, Vector, extrude,
                       make_hull, mirror, sweep)

import wheel_v6_2 as W

# ---------------------------------------------------------------- the rover this hangs from (v6.1 model)
AX, AZ = -220.0, 76.2                 # rear axle: same place as v6.1, 6 in wheel on z = 0
RAIL_Y = (214.5, 234.5)               # long rail, side faces
RAIL_Z = (129.06, 149.06)
SLOT_Z = 139.06                       # centre of the rail's side slots
STAND, BUMP, DROOP = 22.0, 22.0, 12.0  # wheel travel: 22 up from standing loaded, 12 down from there

# ---------------------------------------------------------------- plates: 1/4 in 6061-T6
T = 6.35
GAP = 40.0                            # inner plate to motor plate. 36 leaves no room for the M4 heads and the coupler
OUT_Y = (RAIL_Y[1], RAIL_Y[1] + T)
IN_Y = (RAIL_Y[0] - T, RAIL_Y[0])
MOT_Y = (IN_Y[0] - GAP - T, IN_Y[0] - GAP)
SK = dict(h=23.0, w=42.0, l=14.0, foot=6.0, up=20.0, tall=37.5, span=32.0)      # SK12 shaft support, hung upside down
PIV = (-95.0, RAIL_Z[0] - SK["h"])    # the rod the arm swings on
SP_OD = 10.0                          # spacers: 10 mm OD, M5 clearance, 20 and 40 mm long
SEATS = (-254.0, -186.0)              # spring bolts, 34 mm each side of the axle: the bolt heads clear the turning hub
TIE_BOLTS = [(SEATS[0], AZ), (SEATS[1], AZ), (AX, 112.0), (-132.0, 96.0)]
HEEL = (-62.0, 115.0)                 # its spacer meets the rail when the wheel hangs: the droop stop
D_M5, D_M4 = 5.5, 4.5
BRG_BORE = 28.55                      # drawn bore for the 28.575 bearing: sand or ream to a push fit
MOT_HOLE = 14.0
BUSH = dict(od=14.0, fl=20.0, ft=1.0, l=10.0)         # igus GFM-1214-10: plastic sleeve, needs no oil
SHIM = (22.2, 13.1, 1.6)              # NAS1149F0863P washer: with the flange it fills 2.6 of the 3 mm beside each support
ROD_R, ROD_Y = 6.0, (134.0, 244.0)    # 110 mm
SK_Y = (145.0, sum(RAIL_Y) / 2)       # inner and outer shaft support
SUB_Y = (135.0, 155.0)                # the short rail the inner one hangs from
SUB_X = (-120.0, 50.0)
SPRING = dict(od=18.29, wire=2.16, free=76.2, rate=4.90, coils=11, least=38.3, most=187.0)   # McMaster 9657K437, two per wheel. N/mm, mm, N
SEAT_H, SEAT_T = 9.0, 3.0             # spring foot above its bolt; thickness of the disc under the rail
BUMPER = (19.05, 15.5)                # rubber stop over the axle: diameter, height

# ---------------------------------------------------------------- bought parts
HEX_AF = 12.7
BRG = (28.575, 31.12, 1.60, 7.95)     # am-2986: OD, flange dia, flange, total width
GB_SHAFT = 23.5                       # 5203: REX shaft past the face
COUPLER = (30.0, 31.2)                # goBILDA 4007-2500-4008: dia, length. SCALED, +-0.3
SHAFT_L = 127.0                       # REV-21-2817, 5.0 in, no cutting
HEX_SPACER = (18.3, 3.2)              # REV-21-2004
COLLAR = (31.75, 6.35)                # am-1635
WHEEL = dict(od=W.OD, tyre_w=W.TYRE_W, hub_w=W.WIDTH)                                          # am-4189, wheel_v6_2.py
HUB = dict(fl_d=58.7, fl_out=7.94, barrel=22.35, length=25.4, pcd=47.625)                      # am-4124
WHEEL_BOLT = 63.5                     # #10-32 x 2-1/2 in, six per wheel

# ---------------------------------------------------------------- layout along y (left side)
Y_FACE = MOT_Y[0]                     # motor face = inboard face of the motor plate
Y_REX = Y_FACE + GB_SHAFT
Y_CPL = (IN_Y[0] - BRG[2] - COUPLER[1], IN_Y[0] - BRG[2])
Y_SHAFT = (191.5, 191.5 + SHAFT_L)
Y_HUB0 = OUT_Y[1] + BRG[2] + HEX_SPACER[1]      # the wheel's hex hub starts here
Y_WHEEL = (Y_HUB0 + HUB["fl_out"], Y_HUB0 + HUB["fl_out"] + WHEEL["hub_w"])
Y_COLLAR = (Y_WHEEL[1] + BRG[2], Y_WHEEL[1] + BRG[2] + COLLAR[1])
WHEEL_CY = sum(Y_WHEEL) / 2


def box(x0, x1, y0, y1, z0, z1):
    return Pos((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2) * Box(x1 - x0, y1 - y0, z1 - z0)


def cyl_y(x, z, r, y0, y1):
    return Pos(x, (y0 + y1) / 2, z) * Cylinder(r, y1 - y0).rotate(Axis.X, -90)


def hex_y(x, z, af, y0, y1):
    f = RegularPolygon(af / math.sqrt(3), 6)
    return Pos(x, y0, z) * extrude(f, amount=y1 - y0).rotate(Axis.X, -90)


def mirror_y(s):
    return mirror(s, about=Plane.XZ)


# ---------------------------------------------------------------- the three plate shapes (x-z outlines)
def _plate_face(circles, holes):
    f = None
    for x, z, r in circles:
        c = Pos(x, z) * Circle(r)
        f = c if f is None else f + c
    f = make_hull(f.edges())
    for x, z, d in holes:
        f -= Pos(x, z) * Circle(d / 2)
    return f


def _bolts():
    return [(x, z, D_M5) for x, z in TIE_BOLTS]


MOTOR_HOLES = [(AX + sx * 8.0, AZ + sz * 8.0) for sx in (-1, 1) for sz in (-1, 1)]
BODY = [(AX, AZ, 24.0), (*TIE_BOLTS[0], 9.5), (*TIE_BOLTS[2], 9.0), (*PIV, 15.0)]


def outer_face():
    return _plate_face(BODY + [(*HEEL, 8.5)], [(AX, AZ, BRG_BORE), (*PIV, BUSH["od"]), (*HEEL, D_M5)] + _bolts())


inner_face = outer_face               # the same plate: four of one shape


def motor_face():
    return _plate_face(BODY, [(AX, AZ, MOT_HOLE), (*PIV, BUSH["od"])] + _bolts() + [(x, z, D_M4) for x, z in MOTOR_HOLES])


FACES = {"outer": (outer_face, OUT_Y[0]), "inner": (inner_face, IN_Y[0]), "motor": (motor_face, MOT_Y[0])}


def plate(kind):
    f, y0 = FACES[kind]
    return Pos(0, y0 + T, 0) * extrude(f(), amount=T).rotate(Axis.X, 90)


# ---------------------------------------------------------------- bought parts, left side
def bearing(y_flange, outward):
    """Flange on the side away from the rail: outward=+1 the flange faces the wheel, -1 the motor."""
    od, fd, ft, w = BRG
    fl = (y_flange, y_flange + ft) if outward > 0 else (y_flange - ft, y_flange)
    bd = (y_flange - (w - ft), y_flange) if outward > 0 else (y_flange, y_flange + (w - ft))
    b = cyl_y(AX, AZ, od / 2 - 0.02, *bd) + cyl_y(AX, AZ, fd / 2, *fl)
    return b - hex_y(AX, AZ, HEX_AF + 0.03, min(bd[0], fl[0]) - 1, max(bd[1], fl[1]) + 1)


def motor():
    """goBILDA 5203-2402-0100, encoder plug up."""
    f = Y_FACE
    m = cyl_y(AX, AZ, 18.0, f - 50.3, f) + cyl_y(AX, AZ, 17.8, f - 107.0, f - 50.2)
    m += cyl_y(AX, AZ, 18.75, f - 90.0, f - 55.8) + cyl_y(AX, AZ, 18.45, f - 125.1, f - 106.9)
    m += box(AX - 5, AX + 5, f - 118.6, f - 111.4, AZ + 14, AZ + 21)
    for x, z in MOTOR_HOLES:
        m -= cyl_y(x, z, 1.7, f - 10.0, f + 0.1)
    rex = extrude(RegularPolygon(7.0 / math.sqrt(3), 6) & Circle(4.0), amount=GB_SHAFT + 4).rotate(Axis.X, -90)
    return m + Pos(AX, f - 4, AZ) * rex


def coupler():
    y0, y1 = Y_CPL
    c = cyl_y(AX, AZ, COUPLER[0] / 2, y0 + 0.6, y1 - 0.6) + cyl_y(AX, AZ, 5.35, y0, y0 + 0.6)
    c += cyl_y(AX, AZ, 9.15, y1 - 0.6, y1)
    c -= cyl_y(AX, AZ, 4.05, y0 - 1, Y_SHAFT[0] - 0.4)
    c -= hex_y(AX, AZ, HEX_AF + 0.05, Y_SHAFT[0] - 0.5, y1 + 1)
    ym = (y0 + y1) / 2
    for a, b in ((y0 - 1, ym - 2), (ym + 2, y1 + 1)):                   # the two clamp slits
        c -= box(AX - 0.5, AX + 0.5, a, b, AZ, AZ + 20)
    return c


def shaft():
    return hex_y(AX, AZ, HEX_AF, *Y_SHAFT)


def hex_spacer(y0):
    return cyl_y(AX, AZ, HEX_SPACER[0] / 2, y0, y0 + HEX_SPACER[1]) - hex_y(AX, AZ, HEX_AF + 0.05, y0 - 1, y0 + 5)


def collar():
    return cyl_y(AX, AZ, COLLAR[0] / 2, *Y_COLLAR) - hex_y(AX, AZ, HEX_AF + 0.05, Y_COLLAR[0] - 1, Y_COLLAR[1] + 1)


def wheel_holes():
    return [(AX + HUB["pcd"] / 2 * math.cos(math.radians(60 * k + 30)),
             AZ + HUB["pcd"] / 2 * math.sin(math.radians(60 * k + 30))) for k in range(6)]


def tyre():
    return Pos(AX, WHEEL_CY, AZ) * W.tyre()


def rim():
    """The wheel's black plastic hub with its brass valve. Same wheel as the front: wheel_v6_2.py."""
    return Pos(AX, WHEEL_CY, AZ) * W.hub()


def wheel_nut(x, z):
    """Nylon lock nut in the hub's hex pocket."""
    y = Y_WHEEL[1]
    return hex_y(x, z, 9.5, y - 6.0, y) - cyl_y(x, z, 2.42, y - 9, y + 1)


def wheel_hub():
    """am-4124 bolt-on 1/2 in hex hub, flange toward the rover."""
    y0 = Y_HUB0
    h = cyl_y(AX, AZ, 14.2, y0, Y_WHEEL[0]) + cyl_y(AX, AZ, HUB["fl_d"] / 2, Y_WHEEL[0] - 4.76, Y_WHEEL[0])
    h += cyl_y(AX, AZ, HUB["barrel"] / 2, y0, y0 + HUB["length"])
    h -= hex_y(AX, AZ, HEX_AF + 0.05, y0 - 1, y0 + HUB["length"] + 1)
    for x, z in wheel_holes():
        h -= cyl_y(x, z, 2.55, y0 - 1, Y_WHEEL[0] + 1)
    return h


def wheel_bearing():
    od, fd, ft, w = BRG
    y = Y_WHEEL[1]
    b = cyl_y(AX, AZ, od / 2 - 0.02, y - (w - ft), y) + cyl_y(AX, AZ, fd / 2, y, y + ft)
    return b - hex_y(AX, AZ, HEX_AF + 0.03, y - w - 1, y + ft + 1)


def spacer(x, z, y0, y1):
    return cyl_y(x, z, SP_OD / 2, y0, y1) - cyl_y(x, z, 2.65, y0 - 1, y1 + 1)


def bolt(x, z, d, y_head, length, head_d, head_h, inward=True):
    """Socket head screw along y, head at y_head, pointing inboard (-y) or outboard."""
    s = -1 if inward else 1
    a = sorted((y_head, y_head - s * head_h))
    b = sorted((y_head, y_head + s * length))
    return cyl_y(x, z, head_d / 2, *a) + cyl_y(x, z, d / 2 - 0.02, *b)


def nut(x, z, af, d, y0, y1):
    return hex_y(x, z, af, y0, y1) - cyl_y(x, z, d / 2, y0 - 1, y1 + 1)


# ---------------------------------------------------------------- the swing
def angle(down):
    """Arm angle, degrees, when the wheel is `down` mm below its highest point."""
    vx, vz = AX - PIV[0], AZ - PIV[1]
    r, a0 = math.hypot(vx, vz), math.asin(-vz / math.hypot(vx, vz))
    return math.degrees(math.asin((-vz + down) / r) - a0)


def pose(s, down):
    """A part of the arm, swung down."""
    return s.rotate(Axis((PIV[0], 0, PIV[1]), (0, 1, 0)), -angle(down))


def at(x, z, down):
    """Where a point of the arm goes."""
    a = math.radians(angle(down))
    dx, dz = x - PIV[0], z - PIV[1]
    return PIV[0] + dx * math.cos(a) - dz * math.sin(a), PIV[1] + dx * math.sin(a) + dz * math.cos(a)


def seat_x(i):
    """The upper spring seats sit over the middle of the lower ones' path, so a spring never leans more than 4 mm."""
    return at(SEATS[i], AZ, STAND / 2)[0]


def coil(p0, p1, od, wire, coils):
    """A spring from p0 up to p1."""
    v = Vector(*p1) - Vector(*p0)
    h = v.length - wire
    r = (od - wire) / 2
    n = coils - 1
    w = Helix(pitch=h / n, height=h, radius=r)
    s = sweep(Plane(origin=w @ 0, z_dir=w % 0) * Circle(wire / 2), path=w)
    return Plane(origin=Vector(*p0) + v.normalized() * (wire / 2), z_dir=v) * s


def spring_len(i, down):
    z = at(SEATS[i], AZ, down)[1] + SEAT_H
    return RAIL_Z[0] - SEAT_T - z


def springs(down):
    y, out = sum(RAIL_Y) / 2, {}
    for i in (0, 1):
        x, z = at(SEATS[i], AZ, down)
        length = min(spring_len(i, down), SPRING["free"])
        out[f"spring_rear_{i + 1}"] = coil((x, y, z + SEAT_H), (seat_x(i), y, z + SEAT_H + length), SPRING["od"], SPRING["wire"], SPRING["coils"])
    return out


SP_ID = SPRING["od"] - 2 * SPRING["wire"]


def spring_foot():
    """Printed. Sits over the 20 mm spacer between the plates and turns on it, so the spring stays straight."""
    y0, y1 = RAIL_Y[0] + 0.25, RAIL_Y[1] - 0.25
    ym = sum(RAIL_Y) / 2
    s = box(-8.6, 8.6, y0, y1, -7.5, SEAT_H)
    s += Pos(0, ym, SEAT_H + 5.0) * Cone(SP_ID / 2 - 0.6, SP_ID / 2 - 3.0, 10.0)
    return s - cyl_y(0, 0, SP_OD / 2 + 0.15, y0 - 1, y1 + 1)


def spring_cap():
    """Printed. Screwed up under the rail with an M5 x 8 button head; the spring's top coil goes round it."""
    z1 = RAIL_Z[0]
    s = Pos(0, 0, z1 - SEAT_T / 2) * Cylinder(SPRING["od"] / 2, SEAT_T) + Pos(0, 0, z1 - SEAT_T - 3.5) * Cone(SP_ID / 2 - 1.6, SP_ID / 2 - 0.9, 7.0)
    return s - Pos(0, 0, z1 - 5) * Cylinder(2.75, 12) - Pos(0, 0, z1 - SEAT_T - 6) * Cylinder(5.0, 12)


def support(x, y, rod_z=None):
    """SK12 hung under a rail, 12 mm rod along y."""
    k, z1 = SK, RAIL_Z[0]
    y0, y1 = y - k["l"] / 2, y + k["l"] / 2
    s = box(x - k["w"] / 2, x + k["w"] / 2, y0, y1, z1 - k["foot"], z1) + box(x - k["up"] / 2, x + k["up"] / 2, y0, y1, z1 - k["tall"], z1)
    s -= cyl_y(x, z1 - k["h"], ROD_R + 0.01, y0 - 1, y1 + 1) + box(x - 0.6, x + 0.6, y0 - 1, y1 + 1, z1 - k["tall"] - 1, z1 - k["h"])
    for sx in (-1, 1):
        s -= Pos(x + sx * k["span"] / 2, y, z1) * Cylinder(2.75, 30)
    return s


def bolt_up(x, y, z_head, length, hd=8.5, hh=5.0):
    """Screw pointing up, its head hanging below z_head."""
    return Pos(x, y, z_head - hh / 2) * Cylinder(hd / 2, hh) + Pos(x, y, z_head + length / 2) * Cylinder(2.48, length)


def bush(y_face, s):
    """Sleeve in a plate. The flange is on the face at y_face and points along s."""
    b = BUSH
    fl, bd = sorted((y_face, y_face + s * b["ft"])), sorted((y_face, y_face - s * (b["l"] - b["ft"])))
    return cyl_y(*PIV, b["fl"] / 2, *fl) + cyl_y(*PIV, b["od"] / 2 - 0.02, *bd) - cyl_y(*PIV, ROD_R + 0.02, fl[0] - 20, fl[1] + 20)


def sub_rail():
    """Short 2020 along x between cross rails 2 and 3."""
    (x0, x1), (y0, y1), (z0, z1) = SUB_X, SUB_Y, RAIL_Z
    yc, zc = (y0 + y1) / 2, (z0 + z1) / 2
    b = box(x0, x1, y0, y1, z0, z1)
    for a in (box(x0 - 1, x1 + 1, y0 - 1, y0 + 6, zc - 3, zc + 3), box(x0 - 1, x1 + 1, y1 - 6, y1 + 1, zc - 3, zc + 3),
              box(x0 - 1, x1 + 1, yc - 3, yc + 3, z0 - 1, z0 + 6), box(x0 - 1, x1 + 1, yc - 3, yc + 3, z1 - 6, z1 + 1)):
        b -= a
    return b


# ---------------------------------------------------------------- everything, left side
def arm():
    """What swings: name -> solid, arm up."""
    p = {f"drive_plate_{k}": plate(k) for k in FACES}
    p["drive_bearing_out"] = bearing(OUT_Y[1], 1)
    p["drive_bearing_in"] = bearing(IN_Y[0], -1)
    p["gobilda_5203"] = motor()
    p["drive_coupler"] = coupler()
    p["drive_shaft"] = shaft()
    p["drive_hex_spacer"] = hex_spacer(OUT_Y[1] + BRG[2])
    p["wheel_tyre"], p["wheel_rim"], p["wheel_hub"] = tyre(), rim(), wheel_hub()
    p["wheel_valve"] = Pos(AX, WHEEL_CY, AZ) * W.valve()
    p["wheel_bearing"], p["wheel_collar"] = wheel_bearing(), collar()
    p["arm_bush_1"], p["arm_bush_2"], p["arm_bush_3"] = bush(OUT_Y[0], -1), bush(IN_Y[1], 1), bush(MOT_Y[0], -1)
    for i, y in enumerate((OUT_Y[0] - BUSH["ft"] - SHIM[2], IN_Y[1] + BUSH["ft"]), 1):
        p[f"arm_washer_{i}"] = cyl_y(*PIV, SHIM[0] / 2, y, y + SHIM[2]) - cyl_y(*PIV, SHIM[1] / 2, y - 1, y + 5)
    for i, (x, z) in enumerate(TIE_BOLTS, 1):
        p[f"drive_spacer20_{i}"] = spacer(x, z, *RAIL_Y)
        p[f"drive_spacer40_{i}"] = spacer(x, z, MOT_Y[1], IN_Y[0])
        p[f"drive_tie_bolt_{i}"] = bolt(x, z, 5, OUT_Y[1] + 1, 90, 8.5, 5)
        p[f"drive_tie_nut_{i}"] = nut(x, z, 8, 5, MOT_Y[0] - 6, MOT_Y[0] - 1)
    p["drive_spacer20_5"] = spacer(*HEEL, *RAIL_Y)
    p["drive_heel_bolt"], p["drive_heel_nut"] = bolt(*HEEL, 5, OUT_Y[1] + 1, 45, 8.5, 5), nut(*HEEL, 8, 5, IN_Y[0] - 6, IN_Y[0] - 1)
    for i, (x, z) in enumerate(MOTOR_HOLES, 1):
        p[f"drive_motor_screw_{i}"] = bolt(x, z, 3.4, MOT_Y[1], 14, 7, 4)
    for i, (x, z) in enumerate(wheel_holes(), 1):
        p[f"wheel_bolt_{i}"] = bolt(x, z, 4.8, Y_WHEEL[0] - 4.76, WHEEL_BOLT, 7.9, 4.8, inward=False)
        p[f"wheel_nut_{i}"] = wheel_nut(x, z)
    return p


def fixed(down):
    """What stays on the frame, plus the springs and their feet at this height."""
    ym = sum(RAIL_Y) / 2
    p = {"arm_rod": cyl_y(*PIV, ROD_R, *ROD_Y), "rail_sub": sub_rail()}
    for i, y in enumerate(SK_Y, 1):
        p[f"arm_support_{i}"] = support(PIV[0], y)
        for j, sx in enumerate((-1, 1), 1):
            p[f"arm_support_screw_{(i - 1) * 2 + j}"] = bolt_up(PIV[0] + sx * SK["span"] / 2, y, RAIL_Z[0] - SK["foot"], 12)
    for i in (0, 1):
        x, z = at(SEATS[i], AZ, down)
        p[f"spring_foot_{i + 1}"] = Pos(x, 0, z) * spring_foot()
        p[f"spring_cap_{i + 1}"] = Pos(seat_x(i), ym, 0) * spring_cap()
        p[f"spring_cap_screw_{i + 1}"] = bolt_up(seat_x(i), ym, RAIL_Z[0] - SEAT_T, 8, 9.5, 2.75)
    d, h = BUMPER
    p["bump_stop_rear"] = Pos(AX + 2, ym, RAIL_Z[0] - h / 2) * (Cylinder(d / 2, h) - Pos(0, 0, -h / 2) * Cylinder(5, 2 * (h - 5)) - Cylinder(2.6, h + 2))
    p["bump_stop_rear_screw"] = bolt_up(AX + 2, ym, RAIL_Z[0] - 5, 10, 9.5, 2.75)
    p.update(springs(down))
    return p


def module(side=1, down=STAND):
    s = "left" if side > 0 else "right"
    out = {}
    for n, shp in {**{k: pose(v, down) for k, v in arm().items()}, **fixed(down)}.items():
        base, _, num = n.rpartition("_")
        name = f"{base}_{s}_{num}" if len(num) == 1 and num.isdigit() else f"{n}_{s}"
        out[name] = shp if side > 0 else mirror_y(shp)
    return out


def loads(wheel):
    """Ride height from the two springs: (mm below fully up, spring force each N) for a wheel load in N."""
    for k in range(0, 4000):
        d = k / 100
        f = [SPRING["rate"] * max(0.0, SPRING["free"] - spring_len(i, d)) for i in (0, 1)]
        m = sum(f[i] * (PIV[0] - at(SEATS[i], AZ, d)[0]) for i in (0, 1))
        if m <= wheel * (PIV[0] - at(AX, AZ, d)[0]):
            return d, f
    return None


if __name__ == "__main__":
    for d in (0, STAND, STAND + DROOP):
        print(d, "angle", round(angle(d), 2), "spring lengths", [round(spring_len(i, d), 1) for i in (0, 1)], "heel", at(*HEEL, d)[1] + 5, "rail", RAIL_Z[0])
    for w in (64, 89, 113, 138, 250, 339):
        print(w, "N:", loads(w))
