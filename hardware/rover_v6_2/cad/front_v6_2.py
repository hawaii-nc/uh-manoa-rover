"""Front axle for rover v6.2: v6.1's wheels, knuckles, servos and pushrods on a metal axle that rides on two springs.

  beam       2040 extrusion standing up, 472 mm
  kingpins   1/4 in 6061 plates over and under each beam end, two M5 x 70 right through. The gap between them is the
             beam plus a 1/8 in shim each side, 46.35 mm: just what the knuckle, two washers and two flanged 608
             bearings take up
  rocking    a 1/4 in plate on top of the beam with two 12 mm pillow blocks 120 mm apart, turning on a 12 mm steel rod
             that runs front to back. One wheel can go up while the other goes down
  up, down   the rod's back end sits in a third pillow block under cross rail 2, whose bearing can tilt. Its front end
             slides up and down in a slotted plate on cross rail 4, which holds the axle sideways
  springs    one coil spring over each end of the beam, between the kingpin plate and the side rail, with a rubber stop
             inside it
  stops      two M5 screws in the top plate, hit by a lug on the knuckle: steel, at the kingpin, not at the servo
  servo      its own printed bracket on the front of the beam

Everything that moves is drawn level with the axle up, then pose() tips it: down = how far the wheels have dropped, the
same measure as in drive_v6_2.py. apply(p) changes p = {name: solid} in place. Left side drawn, right mirrored.
"""
import math
import os
import sys

from build123d import Axis, Circle, Cylinder, Polyline, Pos, Rectangle, extrude, fillet, make_face, make_hull

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "..", "rover_v5", "cad")]
import design_v5 as V5  # noqa: E402
import wheel_v6_2 as W  # noqa: E402
from drive_v6_2 import AX, AZ, RAIL_Y, RAIL_Z, SLOT_Z, STAND, bolt_up, box, coil, cyl_y, mirror_y  # noqa: E402, F401

cyl_z, cyl_x = V5.cyl_z, V5.cyl_x
KX, KY = 220.0, 266.0                 # kingpin
BX = (180.0, 200.0)                   # beam
BZ = (57.0, 97.0)
BL = 472.0
T, SH = 6.35, 3.175                   # 1/4 in plate, 1/8 in shim
TOP = (BZ[1] + SH, BZ[1] + SH + T)    # upper kingpin plate
BOT = (BZ[0] - SH - T, BZ[0] - SH)
BOLT_Y = (186.0, 224.0)               # M5 x 70 through plate, shim, beam, shim, plate
D5, D6 = 5.5, 6.6
BRG608 = (22.0, 25.0, 1.5, 7.0)       # F608ZZ: OD, flange dia, flange, width
BRG_HOLE = 22.0
STOP_R, LUG_A = 22.0, -98.0           # stop screws' circle, where the knuckle's lug points when straight
STEER = (-26.5, 43.0)                 # v6.1's limits, left side
LUG_W, STOP_D = 12.0, 5.0             # lug: straight sided where the screws meet it
PLATE_Z = (BZ[1], BZ[1] + T)          # T plate
T_BOLTS = [(190.0, y) for y in (-50.0, -22.0, 22.0, 50.0)]
KP = dict(h=19.0, span=56.0, length=71.0, width=16.0, foot=6.0, od=38.0)     # KP001 pillow block, for M6
KP_X = (130.0, 250.0)
ROD_Z = PLATE_Z[1] + KP["h"]
ROD_X = (-150.0, 300.0)               # 450 mm
BACK_SHIM = 3.2                       # two M6 washers over each screw of the back block: splits its tilt up and down
BACK = (-130.0, RAIL_Z[0] - BACK_SHIM - KP["h"])  # third pillow block, under cross rail 2: the axle tips about this
GUIDE_X = (295.0 - T, 295.0)          # slotted plate on the back face of cross rail 4
STOP_X, AXLE_STOP_BOLTS = 165.2, (112.0, 150.0)
BUMP_F, DROOP_F = 19.0, 12.0          # front wheel travel from standing
SPR = dict(od=37.1, wire=3.43, free=50.8, rate=9.98, coils=5.6, least=20.3, most=316.0)      # Century 72801CS, one per wheel
SPR_Y = BOLT_Y[1]                     # over the outer kingpin bolt, under the side rail
SEAT_T = 2.5
PEG = 11.0                            # the seat's peg meets the rubber stop 16 mm up, before the spring is at its shortest
BUMPER = (19.05, 15.5)
KN_Y = (252.0, 284.25)                # knuckle, inner and outer face
WHEEL_Y = KN_Y[1] + W.GAP_IN + W.WIDTH / 2                                    # front wheel's middle: 313.7
AXLE_BOLT = 101.6                     # 1/2-13 x 4 in. 4-1/2 would hit the beam's end at full lock


def stop_points():
    half = math.degrees(math.asin((LUG_W / 2 + STOP_D / 2 + 0.1) / STOP_R))
    return [(KX + STOP_R * math.cos(math.radians(a)), KY + STOP_R * math.sin(math.radians(a)))
            for a in (LUG_A + STEER[1] + half, LUG_A + STEER[0] - half)]


# ---------------------------------------------------------------- how the axle moves
def tip(down):
    """Degrees the axle group is tipped, nose up, with the wheels `down` mm below their highest point."""
    x, z = KX - BACK[0], AZ - ROD_Z
    return math.degrees(math.asin((AZ - down - BACK[1]) / math.hypot(x, z)) - math.atan2(z, x))


def pose(s, down, roll=0.0):
    """A part of the axle: rolled about the rod (left side up is +), then tipped about the back bearing."""
    if roll:
        s = s.rotate(Axis((0, 0, ROD_Z), (1, 0, 0)), roll)
    return s.translate((0, 0, BACK[1] - ROD_Z)).rotate(Axis((BACK[0], 0, BACK[1]), (0, 1, 0)), -tip(down))


def at(x, z, down):
    a = math.radians(tip(down))
    dx, dz = x - BACK[0], z - ROD_Z
    return BACK[0] + dx * math.cos(a) - dz * math.sin(a), BACK[1] + dx * math.sin(a) + dz * math.cos(a)


def rod_at(x, down):
    """Rod centre at frame position x."""
    return x, BACK[1] + (x - BACK[0]) * math.tan(math.radians(tip(down)))


MOVES = ("front_axle_beam", "kingpin_", "pivot_plate", "pivot_strap", "pivot_bolt", "pillow_", "steer_stop", "servo_left", "servo_right",
         "servo_bracket", "servo_horn", "pushrod_", "rod_collar_1", "rod_collar_2", "knuckle_", "front_wheel_", "stub_axle_", "spring_seat_")


# ---------------------------------------------------------------- plate shapes, plan view x-y, left side
def _hull(pts):
    s = Pos(*pts[0][:2]) * Circle(pts[0][2])
    for x, y, r in pts[1:]:
        s += Pos(x, y) * Circle(r)
    return make_hull(s.edges())


def _holes(f, hs):
    for x, y, d in hs:
        f -= Pos(x, y) * Circle(d / 2)
    return f


BASE = [(174.0, 181.0, 5.0), (198.0, 181.0, 5.0), (174.0, 231.0, 5.0)]


def kingpin_top_face():
    s = stop_points()
    f = _hull(BASE + [(KX, KY, 17.0)] + [(198.0, 236.0, 5.0)]) + _hull([(x, y, 8.0) for x, y in s] + [(KX, KY, 17.0), (204, 244, 5)])
    f = f.faces()[0] - Pos(232, 200) * Rectangle(45.6, 31)                    # clear of the servo's back
    f = f.faces()[0]
    return _holes(f, [(KX, KY, BRG_HOLE)] + [(190, y, D5) for y in BOLT_Y] + [(x, y, D5) for x, y in s])


def kingpin_bottom_face():
    f = _hull(BASE + [(198.0, 236.0, 5.0), (KX, KY, 17.0)])
    return _holes(f, [(KX, KY, BRG_HOLE)] + [(190, y, D5) for y in BOLT_Y])


def shim_face():
    f = fillet(make_face(Polyline((180, 176), (200, 176), (200, 236), (180, 236), close=True)).vertices(), 2)
    return _holes(f, [(190, y, D5) for y in BOLT_Y])


def pivot_plate_face():
    a = fillet(make_face(Polyline((116, -39), (264, -39), (264, 39), (116, 39), close=True)).vertices(), 6)
    b = fillet(make_face(Polyline((176, -62), (204, -62), (204, 62), (176, 62), close=True)).vertices(), 5)
    return _holes((a + b).faces()[0], [(x, y, D5) for x, y in T_BOLTS]
                  + [(x, s * KP["span"] / 2, D6) for x in KP_X for s in (-1, 1)])


def guide_face():
    """y-z outline. The slot is 12.4 wide for the 12 mm rod."""
    lo = rod_at(GUIDE_X[0], STAND + DROOP_F)[1] - 6.6
    hi = rod_at(GUIDE_X[1], STAND - BUMP_F)[1] + 6.6
    f = fillet(make_face(Polyline((-33, lo - 12), (33, lo - 12), (33, 147.0), (-33, 147.0), close=True)).vertices(), 5)
    f -= Pos(0, (lo + hi) / 2) * Rectangle(12.4, hi - lo)
    return _holes(f, [(y, SLOT_Z, D5) for y in (-24.0, 24.0)])


def axle_stop_face():
    """Hangs from the side rail 3 mm behind the kingpin plates. If a front wheel hits something hard the plates land on it, so the
    side rails take the hit and not the pivot rod. Outline in x-z."""
    f = make_face(Polyline((96, 148), (STOP_X, 148), (STOP_X, 40), (141, 40), (96, 126), close=True))
    return _holes(fillet(f.vertices(), 3).faces()[0], [(x, SLOT_Z, D5) for x in AXLE_STOP_BOLTS])


def strap_face():
    f = fillet(make_face(Polyline((181, -60), (199, -60), (199, 60), (181, 60), close=True)).vertices(), 2)
    return _holes(f, [(x, y, D5) for x, y in T_BOLTS])


FACES = {"kingpin_plate_top": (kingpin_top_face, T, 2), "kingpin_plate_bottom": (kingpin_bottom_face, T, 2),
         "kingpin_shim": (shim_face, SH, 4), "pivot_plate": (pivot_plate_face, T, 1), "pivot_strap": (strap_face, SH, 1),
         "axle_guide": (guide_face, T, 1), "axle_stop": (axle_stop_face, T, 2)}


def up(face, z, t):
    return Pos(0, 0, z) * extrude(face, amount=t)


# ---------------------------------------------------------------- solids
def beam():
    b = box(*BX, -BL / 2, BL / 2, *BZ)
    xc = sum(BX) / 2
    for zc in (BZ[0] + 10, BZ[0] + 30):
        for x0, x1 in ((BX[0] - 1, BX[0] + 6), (BX[1] - 6, BX[1] + 1)):
            b -= box(x0, x1, -BL, BL, zc - 3, zc + 3)
        b -= V5.cyl_y(xc, zc, 2.1, -BL, BL)
    for z0, z1 in ((BZ[0] - 1, BZ[0] + 6), (BZ[1] - 6, BZ[1] + 1)):
        b -= box(xc - 3, xc + 3, -BL, BL, z0, z1)
    for y in [s * v for v in BOLT_Y for s in (-1, 1)] + [y for _, y in T_BOLTS]:
        b -= cyl_z(xc, y, D5 / 2, 50, 110)
    return b


def bolt_z(x, y, d, z_head, length, hd, hh):
    """Socket head screw pointing down, head resting at z_head."""
    return cyl_z(x, y, hd / 2, z_head, z_head + hh) + cyl_z(x, y, d / 2 - 0.02, z_head - length, z_head)


def nut_z(x, y, af, d, z0, z1):
    n = Pos(x, y, z0) * extrude(V5.RegularPolygon(af / math.sqrt(3), 6), amount=z1 - z0)
    return n - cyl_z(x, y, d / 2, z0 - 1, z1 + 1)


def bearing608(top):
    od, fd, ft, w = BRG608
    z = TOP[0] if top else BOT[1]                     # plate's inner face: the flange is inside, toward the knuckle
    s = -1 if top else 1
    fl = sorted((z, z + s * ft))
    bd = sorted((z, z - s * (w - ft)))
    return (cyl_z(KX, KY, od / 2 - 0.02, *bd) + cyl_z(KX, KY, fd / 2, *fl)) - cyl_z(KX, KY, 4.02, 40, 115)


def knuckle(k):
    """v6.1's knuckle, 0.4 mm off each end (it was drawn 40.8 tall) and a stop lug near the top."""
    k = k & box(150, 300, 200, 320, BZ[0], BZ[1])
    a = math.radians(LUG_A)
    u, v = (math.cos(a), math.sin(a)), (-math.sin(a), math.cos(a))

    def pt(r, t):
        return KX + u[0] * r + v[0] * t, KY + u[1] * r + v[1] * t
    lug = make_face(Polyline(pt(8, 11.5), pt(18.5, LUG_W / 2), pt(25, LUG_W / 2), pt(25, -LUG_W / 2), pt(18.5, -LUG_W / 2),
                             pt(8, -11.5), close=True))
    k = k + up(lug, 88.2, 6.6) - cyl_z(KX, KY, 4.25, 82, 98) - box(206.2, KX, KY - 6.6, KY + 6.6, 87.0, 93.8)
    return k


SB_Y = (164.0, 228.5)
SRV_UP = 3.9                          # A 40 x 20 x 40.5 servo's case is about 3.9 mm longer past its tabs than the HBL380's: lift it, so
#                                       the arm and pushrod stay level. MEASURE YOURS before printing


def servo_bracket():
    """Printed. Four M5 x 12 into the beam's two front slots, the servo in a tray level with the knuckle's arm."""
    z0, z1 = 72.5 + SRV_UP, 82.0 + SRV_UP
    s = box(200, 209, 156, 236, 59, 96)                  # on the beam, past both sides of the tray so it cannot peel
    s += box(200, 262, 186.5, 193.4, 66, 96) + box(200.3, 262, 186.5, 221, z0, z1)     # side wall and tray
    s += box(200.3, 262, 214.8, 221, z0, z1 + 8)
    s -= box(209.6, 250.4, 193.6, 214.4, 60, 110)
    s -= box(201.8, 258.2, 193.4, 214.6, 60, z0)                                    # the tabs come up from below
    for y in SB_Y:
        for z in (67.0, 87.0):
            s -= cyl_x(199, 208, y, z, D5 / 2)
            s -= cyl_x(207, 263, y, z, 5.2)
    for x in (205.25, 254.75):
        for y in (199.0, 209.0):
            s -= cyl_z(x, y, 1.25, z0 - 1, z1 + 9)
    return s


def pillow_block(x):
    k = KP
    z = PLATE_Z[1]
    s = box(x - k["width"] / 2, x + k["width"] / 2, -k["length"] / 2, k["length"] / 2, z, z + k["foot"])
    s += cyl_x(x - k["width"] / 2, x + k["width"] / 2, 0, z + k["h"], k["od"] / 2)
    s += box(x - 8, x + 8, -14, 14, z, z + k["h"])
    s += cyl_x(x - 8, x + 11, 0, z + k["h"], 10.5)
    for sy in (-1, 1):
        s -= cyl_z(x, sy * k["span"] / 2, 3.5, z - 1, z + 9) + cyl_z(x, sy * k["span"] / 2, 6.2, z + k["foot"], z + 25)
    return s - cyl_x(x - 20, x + 20, 0, z + k["h"], 6.02)


def back_block():
    """The third pillow block, upside down under cross rail 2."""
    s = pillow_block(0.0).translate((0, 0, -PLATE_Z[1]))
    s = s.rotate(Axis.X, 180) - cyl_x(-20, 20, 0, -KP["h"], 7.5)      # the insert tilts with the rod: drawn as a wider hole
    return s.translate((BACK[0], 0, RAIL_Z[0] - BACK_SHIM))


def spring_seat():
    """Printed. Clamped under the outer kingpin bolt's head; keeps the spring in place."""
    z, idr = TOP[1], SPR["od"] / 2 - SPR["wire"]
    s = cyl_z(190, SPR_Y, SPR["od"] / 2 + 1.0, z, z + SEAT_T) + cyl_z(190, SPR_Y, idr - 0.6, z, z + SEAT_T + PEG)
    return s - cyl_z(190, SPR_Y, D5 / 2, z - 1, z + 20) - cyl_z(190, SPR_Y, 5.6, z + SEAT_T, z + 20)


def spring_ring(x):
    """Printed. Spreads the spring's top coil over the rail, round the rubber stop."""
    z, y = RAIL_Z[0], SPR_Y
    return cyl_z(x, y, SPR["od"] / 2 + 1.0, z - SEAT_T, z) - cyl_z(x, y, BUMPER[0] / 2 + 0.3, z - 5, z + 1)


def ring_x():
    return at(190, TOP[1], STAND - BUMP_F / 2)[0]


def spring_len(down):
    return RAIL_Z[0] - SEAT_T - at(190, TOP[1] + SEAT_T, down)[1]


def spring(down):
    x, z = at(190, TOP[1] + SEAT_T, down)
    return coil((x, SPR_Y, z), (ring_x(), SPR_Y, z + min(spring_len(down), SPR["free"])), SPR["od"], SPR["wire"], SPR["coils"])


def front_wheel():
    """The same air wheel as the back, on two ball bearings round a 1/2 in bolt, name -> solid, level."""
    at0 = Pos(KX, WHEEL_Y, AZ)
    p = {"front_wheel_tyre": at0 * W.tyre(), "front_wheel_rim": at0 * W.hub(), "front_wheel_valve": at0 * W.valve()}
    p.update({f"front_wheel_{n}": at0 * s for n, s in W.front_stack().items()})
    y1, y0 = KN_Y[1] + W.GRIP, KN_Y[0] - 1.6                                  # under the head; washer's inner face
    bolt = Pos(KX, 0, AZ) * (W.hexa(19.05, y1, y1 + 7.94) + W.cyl(6.33, y1 - AXLE_BOLT, y1))
    p["stub_axle"] = bolt
    p["stub_axle_washer"] = Pos(KX, 0, AZ) * (W.cyl(11.1, y0, KN_Y[0]) - W.cyl(6.55, y0 - 1, KN_Y[0] + 1))
    p["stub_axle_nut"] = Pos(KX, 0, AZ) * (W.hexa(19.05, y0 - 8.5, y0) - W.cyl(6.35, y0 - 9, y0 + 1))
    return p


def fixed(down):
    """What stays on the frame, and the two springs at this height."""
    d, h = BUMPER
    x = ring_x()
    p = {"pillow_back": back_block()}
    g = extrude(guide_face(), amount=T)                                             # y-z outline to the plate
    p["axle_guide"] = Pos(GUIDE_X[0], 0, 0) * g.rotate(Axis.X, 90).rotate(Axis.Z, 90)
    for j, y in enumerate((-KP["span"] / 2, KP["span"] / 2), 1):
        p[f"pillow_back_screw_{j}"] = bolt_up(BACK[0], y, RAIL_Z[0] - BACK_SHIM - KP["foot"] - 1, 16)
        w = cyl_z(BACK[0], y, 6.0, RAIL_Z[0] - BACK_SHIM, RAIL_Z[0]) - cyl_z(BACK[0], y, 3.2, RAIL_Z[0] - 9, RAIL_Z[0] + 1)
        p[f"pillow_back_washer_{j}"] = w
    for j, y in enumerate((-24.0, 24.0), 1):
        p[f"axle_guide_screw_{j}"] = cyl_x(GUIDE_X[0] - 5, GUIDE_X[0], y, SLOT_Z, 4.25) + cyl_x(GUIDE_X[0], GUIDE_X[0] + 12, y, SLOT_Z, 2.48)
    L = {"spring_front": spring(down), "spring_ring": spring_ring(x),
         "bump_stop_front": Pos(x, SPR_Y, RAIL_Z[0] - h / 2) * (Cylinder(d / 2, h) - Cylinder(2.6, h + 2)
                                                                   - Pos(0, 0, -h / 2) * Cylinder(5, 2 * (h - 5))),
         "bump_stop_front_screw": bolt_up(x, SPR_Y, RAIL_Z[0] - 5, 10, 9.5, 2.75),
         "axle_stop": Pos(0, RAIL_Y[0], 0) * extrude(axle_stop_face(), amount=T).rotate(Axis.X, 90)}
    for j, bx in enumerate(AXLE_STOP_BOLTS, 1):
        L[f"axle_stop_screw_{j}"] = cyl_y(bx, SLOT_Z, 4.25, RAIL_Y[0] - T - 5, RAIL_Y[0] - T) + cyl_y(bx, SLOT_Z, 2.48, RAIL_Y[0] - T, RAIL_Y[0] - T + 12)
    for n, s in L.items():
        p[n + "_left"], p[n + "_right"] = s, mirror_y(s)
    return p


def loads(wheel):
    """(mm below fully up, spring force N) for a load on each front wheel, N."""
    for k in range(0, 4500):
        d = k / 100
        f = SPR["rate"] * max(0.0, SPR["free"] - spring_len(d))
        if f * (190 - BACK[0]) <= wheel * (KX - BACK[0]):
            return d, f
    return None


def apply(p, keep=None):
    """keep: a dict that gets the moving parts as drawn, level, for the travel check."""
    servo_old = {n: p[n] for n in ("servo_left", "servo_horn_left", "pushrod_left", "stub_axle_left", "knuckle_left")}
    for n in [n for n in p if n.startswith(("c_hub_", "pivot_hub", "pivot_bearing", "pivot_rod", "rod_support", "rod_collar",
                                            "front_wheel", "stub_axle", "608zz", "washer_m8", "screw_m8", "nut_m8", "roll_stop", "knuckle_", "servo_left",
                                            "servo_right"))]:
        p.pop(n)
    p["front_axle_beam"] = beam()
    L = {"kingpin_plate_top": up(kingpin_top_face(), TOP[0], T), "kingpin_plate_bottom": up(kingpin_bottom_face(), BOT[0], T),
         "kingpin_shim_top": up(shim_face(), BZ[1], SH), "kingpin_shim_bottom": up(shim_face(), BZ[0] - SH, SH),
         "kingpin_bearing_top": bearing608(True), "kingpin_bearing_bottom": bearing608(False),
         "knuckle": knuckle(servo_old["knuckle_left"]), "servo_bracket": servo_bracket(),
         "servo": box(210, 250, 194, 214, 62, 102.5) + box(202.75, 257.25, 194, 214, 73.8, 76.4)}
    for s, nm in ((1, "top"), (-1, "bottom")):
        zb = TOP[0] + BRG608[3] - BRG608[2] if s > 0 else BOT[1] - BRG608[3] + BRG608[2]      # bearing's outer face
        zk = BZ[1] if s > 0 else BZ[0]
        wz = sorted((zk, zk + s * 1.6))
        L[f"kingpin_washer_{nm}"] = cyl_z(KX, KY, 8, *wz) - cyl_z(KX, KY, 4.2, wz[0] - 1, wz[1] + 1)
        hz, sz = sorted((zb, zb + s * 8)), sorted((zb, zb - s * 20))
        L[f"kingpin_screw_{nm}"] = cyl_z(KX, KY, 6.5, *hz) + cyl_z(KX, KY, 3.98, *sz)
        nz = (87.0, 93.8) if s > 0 else (59.5, 66.3)
        L[f"kingpin_nut_{nm}"] = nut_z(KX, KY, 12.9, 8, nz[0] + 0.05, nz[1] - 0.05)
    for i, y in enumerate(BOLT_Y, 1):
        L[f"kingpin_bolt_{i}"] = bolt_z(190, y, 5, TOP[1] + 1 + (SEAT_T if y == SPR_Y else 0), 70, 8.5, 5)
        L[f"kingpin_bolt_nut_{i}"] = nut_z(190, y, 8, 5, BOT[0] - 6, BOT[0] - 1)
    for i, (x, y) in enumerate(stop_points(), 1):
        L[f"steer_stop_{i}"] = bolt_z(x, y, 5, TOP[1], 16, 8.5, 5)
        L[f"steer_stop_nut_{i}"] = nut_z(x, y, 8, 5, TOP[0] - 4.7, TOP[0])
    for i, (y, z) in enumerate([(y, z) for z in (67, 87) for y in SB_Y], 1):
        L[f"servo_bracket_screw_{i}"] = cyl_x(207, 212, y, z, 4.25) + cyl_x(198, 207, y, z, 2.48)
    L.update(front_wheel())
    for n, s in L.items():
        b, _, i = n.rpartition("_")
        a, c = (f"{b}_left_{i}", f"{b}_right_{i}") if i.isdigit() else (n + "_left", n + "_right")
        p[a], p[c] = s, mirror_y(s)
    p["pivot_plate"], p["pivot_strap"] = up(pivot_plate_face(), PLATE_Z[0], T), up(strap_face(), BZ[0] - SH, SH)
    for i, (x, y) in enumerate(T_BOLTS, 1):
        p[f"pivot_bolt_{i}"] = bolt_z(x, y, 5, PLATE_Z[1] + 1, 60, 8.5, 5)
        p[f"pivot_bolt_nut_{i}"] = nut_z(x, y, 8, 5, BZ[0] - SH - 6, BZ[0] - SH - 1)
    for i, x in enumerate(KP_X, 1):
        p[f"pillow_block_{i}"] = pillow_block(x)
        for j, s in enumerate((-1, 1), 1):
            y = s * KP["span"] / 2
            p[f"pillow_bolt_{i}_{j}"] = bolt_z(x, y, 6, PLATE_Z[1] + KP["foot"] + 1.6, 25, 10, 6)
            p[f"pillow_nut_{i}_{j}"] = nut_z(x, y, 10, 6, PLATE_Z[0] - 7.6, PLATE_Z[0] - 1.6)
    p["pivot_rod"] = cyl_x(*ROD_X, 0, ROD_Z, 6.0)
    seat = spring_seat()
    p["spring_seat_left"], p["spring_seat_right"] = seat, mirror_y(seat)
    for n, x in ((1, KP_X[1] + 11.5), (2, KP_X[0] - 18.5), (3, BACK[0] + 13.0), (4, BACK[0] - 20.0)):
        p[f"rod_collar_{n}"] = cyl_x(x, x + 10, 0, ROD_Z, 15) - cyl_x(x - 1, x + 11, 0, ROD_Z, 6.02)
    level = {n: p[n] for n in p if n.startswith(MOVES + ("pivot_rod", "rod_collar_"))}
    if keep is not None:
        keep.update(level)
    for n, s in level.items():
        p[n] = pose(s, STAND)
    p.update(fixed(STAND))
    return p


if __name__ == "__main__":
    for d in (STAND - BUMP_F, STAND, STAND + DROOP_F):
        print(d, "tip", round(tip(d), 2), "spring", round(spring_len(d), 1), "rod at guide", round(rod_at(292, d)[1], 1), "at 300", round(rod_at(300, d)[1] + 6, 1))
    for w in (58, 83, 107, 132, 250, 321):
        print(w, "N:", loads(w))
