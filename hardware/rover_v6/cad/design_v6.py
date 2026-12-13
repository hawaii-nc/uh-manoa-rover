"""Campus Rover v6: Jetson Orin Nano, three cameras, no Raspberry Pi, no phone.

v6 keeps v5.1 (RS00 rear drive, bay grid, adjustable battery cradle, printed body and hood) and changes the
compute and the cameras:

- Compute: an NVIDIA Jetson Orin Nano developer kit replaces the Raspberry Pi 5. It runs perception and navigation.
- Cameras: one Intel RealSense T265 in the middle of the hood front, and two depth cameras ("the silver cameras")
  in the two front corners, aimed 30 deg out. They replace the four Logitech C270 webcams and their pods.

Frame: x forward, y left, z up, mm, ground z = 0 (the same as v4.4 and v5.1).
Every number says where it came from. ASSUMED marks the ones nobody has measured yet.
"""
import math
import os
import sys

from build123d import Axis, Cylinder, Plane, Pos, RectangleRounded, Solid, Vector, Wire, extrude

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "rover_v5", "cad"))
from design_v5 import (AX, STRIP_T, TILE_TOP, box, cyl_x, cyl_y, cyl_z, mirror_y,  # noqa: E402,F401
                       slot_strip, slot_strip_y)

# ---------------------------------------------------------------- body (rover_v4.py, checked on the v5.1 export)
BL, BW, BR = 690.0, 490.0, 110.0      # body length, width, plan corner radius (rover_v4.py)
CX, CY = BL / 2 - BR, BW / 2 - BR     # front-left corner centre (235, 135)
FRONT_X = BL / 2                      # hood front skin, outer face (hood_FL: skin x 343.8..345.0)
SKIN = 1.2                            # hood skin (hood_FL corner: r 108.8..110.0)
HINGE = (-357.0, 355.0)               # hood hinge pin axis (x, z), along y (hood_hinge_left: bore r 2.75)
BUMPER_X = 372.0                      # front face of the bumper bar (v5.1 bumper_bar_left)
CAM_Z = 450.0                         # camera height above the ground, as v4 (rover_v4.py CAM_Z)
# The v4 stereo bar's opening and bolts in the hood front (rover_v4.py), reused as they are by the T265 pod.
S_OPEN = (97.5, -26.0, 26.5)          # half width, bottom, top, about (FRONT_X, 0, CAM_Z)
S_BOLTS = [(y, z) for y in (101.0, -101.0) for z in (-15.0, 15.0)]
S_FLANGE = (105.0, -26.0, 34.0)       # half width, bottom, top of the v4 bar's flange

# ---------------------------------------------------------------- cameras
# Intel RealSense T265 (tracking camera: two fisheyes + IMU, gives pose, no depth map)
T265 = (108.0, 24.5, 12.5)            # L x H x D, Intel ARK
T265_SCREWS = 50.0                    # 2x M3 on the back, 50 mm apart (Intel datasheet, quoted by CNX Software)
T265_BASELINE = 64.0                  # fisheye baseline (Intel datasheet)
T265_TILT = 0.0                       # level: the tracker keeps the horizon in view
T265_HFOV, T265_VFOV = 140.0, 120.0   # ASSUMED usable fisheye field for the checks (163 +-5 deg diagonal, Intel)

# The silver depth camera. ASSUMED: the model isn't known yet. 124 x 29 x 27 is the large class
# (RealSense D455 / Orbbec Gemini 335L size), so a smaller one (RealSense D435, Gemini 335: 90 x 25 x 25-30) fits too.
# The camera is held by the 1/4-20 tripod thread under its middle, which all of these have.
DEPTH = (124.0, 29.0, 27.0)           # L x H x D
DEPTH_HFOV, DEPTH_VFOV = 90.0, 65.0   # ASSUMED, a little wider than D4xx (87 x 58) so the windows never clip
DEPTH_LENS_Y = (-47.5, 0.0, 47.5)     # where the lenses sit along the face, for the field-of-view checks
CORNER_YAW = 30.0                     # aim out from straight ahead. At 30 the two views cover the rover's whole path
                                      # width from 0.75 m past the bumper, inside its stopping distance; at 45 the
                                      # middle of the path was never seen (coverage_v6.py --table, REVIEW.md 1.1)
CORNER_TILT = 8.0                     # look 8 deg down, as v4 (C270_TILT)
CORNER_FACE_R = BR - 6.0              # camera face 6 mm inside the corner skin: keeps the pod clear of the tote
PLUG = 13.0                           # room at each end of the camera for a right-angle USB-C plug
WALL = 3.0
VISOR = 12.0                          # the housing walls run this far in front of the camera face, through the flange
LIP = 1.5                             # front lips: cover the plug room and 2 mm of the face's top and bottom edge
LENS_R = 6.0                          # ASSUMED lens aperture radius, for the view volume
TRIPOD_D = 6.8                        # 1/4-20 clearance

# ---------------------------------------------------------------- compute
JETSON = (100.0, 79.0, 35.0)          # x, y, z envelope. NVIDIA: 100 x 79 x 21 mm incl. feet and heatsink;
                                      # 35 mm is used so a taller fan still fits
JETSON_HOLES = (86.0, 58.0)           # ASSUMED (Jetson Nano dev kit pattern): the slot strips take any spacing
JETSON_X0, JETSON_Y0 = 86.0, 10.0     # board corner on tile T3, where the Pi 5 was. The I/O edge (DC jack,
                                      # 4x USB-A, RJ45, DP) faces +y, where the bay is open up to the shock tower
JETSON_STANDOFF = 6.0
JETSON_Z0 = TILE_TOP + STRIP_T + JETSON_STANDOFF


# ---------------------------------------------------------------- helpers
def corner_origin(side=1):
    """Camera face centre in a front corner (side +1 left, -1 right)."""
    a = math.radians(side * CORNER_YAW)
    return Vector(CX + CORNER_FACE_R * math.cos(a), side * CY + CORNER_FACE_R * math.sin(a), CAM_Z)


def place_cam(shape, origin, yaw, tilt):
    """Camera frame -> world. Camera frame: x out of the face, y along the face (left), z up; origin at the face centre."""
    return shape.rotate(Axis.Y, tilt).rotate(Axis.Z, yaw).translate(origin)


def frustum(w0, h0, hfov, vfov, depth=60.0, x0=-0.5):
    """The volume a camera sees, from a w0 x h0 face to `depth` out, in the camera frame."""
    def rect(x, w, h):
        return Wire.make_polygon([Vector(x, -w / 2, -h / 2), Vector(x, w / 2, -h / 2), Vector(x, w / 2, h / 2),
                                  Vector(x, -w / 2, h / 2)], close=True)
    w1 = w0 + 2 * (depth - x0) * math.tan(math.radians(hfov / 2))
    h1 = h0 + 2 * (depth - x0) * math.tan(math.radians(vfov / 2))
    return Solid.loft([rect(x0, w0, h0), rect(depth, w1, h1)], ruled=True)


def body_band(r_in, r_out, z0, z1):
    """A band round the body outline (690 x 490, corner R110) from offset r_in - BR to r_out - BR."""
    def rr(r):
        d = r - BR
        return extrude(RectangleRounded(BL + 2 * d, BW + 2 * d, r), amount=z1 - z0)
    return Pos(0, 0, z0) * (rr(r_out) - rr(r_in))


# ---------------------------------------------------------------- camera bodies (outside sizes only)
def t265_body():
    L, H, D = T265
    b = box(-D, 0, -L / 2, L / 2, -H / 2, H / 2)
    for y in (-T265_BASELINE / 2, T265_BASELINE / 2):                 # fisheye domes
        b += Pos(0.6, y, 0) * Cylinder(6.0, 1.2).rotate(Axis.Y, 90)
    return b


def depth_body():
    L, H, D = DEPTH
    b = box(-D, 0, -L / 2, L / 2, -H / 2, H / 2)
    for y in DEPTH_LENS_Y:
        b += Pos(0.4, y, 0) * Cylinder(4.5, 0.8).rotate(Axis.Y, 90)
    return b


def t265_camera():
    return Pos(FRONT_X, 0, CAM_Z) * t265_body().rotate(Axis.Y, T265_TILT)


def depth_camera(side=1):
    return place_cam(depth_body(), corner_origin(side), side * CORNER_YAW, CORNER_TILT)


# ---------------------------------------------------------------- T265 pod (hood front, middle)
def t265_pod():
    """Bolts into the v4 stereo bar's opening with its four M4 bolts and the existing back plate, so the middle
    of the hood stays as it is. The T265 face sits in the skin plane: its micro-USB plug then clears the flange,
    and the 3 mm flange is chamfered at 45 deg round the window so the fisheyes see past it.
    Local frame: (FRONT_X, 0, CAM_Z), x forward."""
    L, H, D = T265
    hw, zb, zt = S_FLANGE
    pod = box(0, 3, -hw, hw, zb, zt)                                         # flange, as the v4 bar
    back = -D                                                                # T265 back face
    cradle = box(back - 3, 0, -L / 2 - 3, L / 2 + 3, -H / 2 - 3, H / 2 + 3)
    cradle -= box(back, 0.5, -L / 2 - 4, L / 2 + 4, -H / 2 - 0.3, H / 2 + 0.3)   # open at both ends for the plug
    pod += cradle
    pod -= frustum(L + 0.6, H + 0.6, 90, 90, depth=4.0, x0=-0.01)           # 45 deg chamfered window
    pod -= box(-0.6, 0.5, -L / 2 - 0.3, L / 2 + 0.3, -H / 2 - 0.3, H / 2 + 0.3)
    for y in (-T265_SCREWS / 2, T265_SCREWS / 2):                            # 2x M3 into the T265
        pod -= cyl_x(back - 4, back + 0.5, y, 0, 1.7)
        pod -= cyl_x(back - 4, back - 1.5, y, 0, 3.1)                        # head counterbore
    for y, z in S_BOLTS:                                                     # the bar's 4x M4
        pod -= cyl_x(-1, 4, y, z, 2.2)
    return Pos(FRONT_X, 0, CAM_Z) * pod


# ---------------------------------------------------------------- corner pods (hood front corners)
def _housing_local():
    """Camera housing in the camera frame (x out of the face, origin at the face centre). Top, bottom and end walls
    round the camera and its plug room, running VISOR mm in front of the face; front lips that the face rests on;
    open back (the camera goes in from behind, cable and air out); 1/4-20 screw up through the floor."""
    L, H, D = DEPTH
    hl, hh = L / 2 + PLUG + WALL, H / 2 + WALL
    s = box(-D, VISOR, -hl, hl, -hh, hh) - _pocket_local()
    s += box(0, LIP, -L / 2 - PLUG, L / 2 + PLUG, -H / 2 - 0.3, H / 2 + 0.3) - \
        box(-1, LIP + 1, -L / 2 - 0.3, L / 2 + 0.3, -H / 2 + 2, H / 2 - 2)
    s += box(-D, -D + 4, -L / 2 - PLUG, -L / 2 - 0.3, -H / 2 - 0.3, -H / 2 + 3)   # end stops: the camera
    s += box(-D, -D + 4, L / 2 + 0.3, L / 2 + PLUG, -H / 2 - 0.3, -H / 2 + 3)     # can't slide sideways
    s -= cyl_z(-D / 2, 0, TRIPOD_D / 2, -hh - 1, -H / 2 + 1)                       # 1/4-20 from below
    return s


def _pocket_local():
    L, H, D = DEPTH
    return box(-D - 1, VISOR + 1, -L / 2 - PLUG, L / 2 + PLUG, -H / 2 - 0.3, H / 2 + 0.3)


def depth_view_local(depth=60.0):
    """What the depth camera's lenses see, at the assumed field of view: from a strip round the lenses."""
    span = max(abs(y) for y in DEPTH_LENS_Y) + LENS_R
    return frustum(2 * span, 2 * LENS_R, DEPTH_HFOV, DEPTH_VFOV, depth=depth, x0=-0.5)


def corner_pod_bounds(side=1):
    """z range of the camera housing (world), from the tilted housing."""
    hb = place_cam(_housing_local(), corner_origin(side), side * CORNER_YAW, CORNER_TILT).bounding_box()
    return math.floor(hb.min.Z), math.ceil(hb.max.Z)


# The flange covers the old v4 pod opening and its 3.8 mm pad (hood_FL probe: pad r 106.0..110 between about 20 and
# 70 deg, z 418..487). The skin there is r 108.8..110, so the flange sits on r 110.
FLANGE_Z = (404.0, 498.0)
FLANGE_END = 16.0                     # how far the flange runs onto the flat front and side walls past the arc
# The skin alone (1.2 mm) is too thin to clamp, and the old pad's edge left a 2.8 mm step under the upper corner nut.
# So hood_FL / hood_FR get a pad inside the skin under the whole flange: the nuts sit on 4.2 mm with a flat inner
# face, and the old pad is buried in it. The skin is plain from z 400 to 502 there (hood_FL probe), so the pad fits.
PAD = 3.0


def corner_bolts(side=1):
    """6x M3 through the flange and the skin: (point on the skin's outer face, outward normal). Two on the flat front
    wall, two on the flat side wall (clear of the housing, which reaches the arc ends), two at 45 deg above and below
    the old opening."""
    out = []
    for z in (425.0, 477.0):
        out.append((Vector(FRONT_X, side * (CY - 10), z), Vector(1, 0, 0)))
        out.append((Vector(CX - 10, side * BW / 2, z), Vector(0, side, 0)))
    d = Vector(math.cos(math.radians(45)), side * math.sin(math.radians(45)), 0)
    for z in (412.0, 490.0):
        out.append((Vector(CX, side * CY, z) + d * BR, d))
    return out


def corner_pod(side=1):
    """One printed part per corner: a 3 mm flange on the outside of the skin, round the corner and 16 mm onto the
    flat walls, and the camera housing through it. Bolted with 6x M3 (nut and washer inside)."""
    o = corner_origin(side)
    yaw = side * CORNER_YAW
    flange = body_band(BR, BR + WALL, *FLANGE_Z) & _flange_region(side)
    flange -= place_cam(_pocket_local(), o, yaw, CORNER_TILT)
    pod = flange + place_cam(_housing_local(), o, yaw, CORNER_TILT)
    pod -= place_cam(depth_view_local(), o, yaw, CORNER_TILT)
    # keep the visor ends 1 mm behind the bumper line (and as far out at the side)
    lim = BUMPER_X - 1 - FRONT_X
    pod &= box(-BL, FRONT_X + lim, -BW / 2 - lim, BW / 2 + lim, 0, 1000)
    for p, n in corner_bolts(side):
        pod -= Solid.make_cylinder(1.7, 10, plane=Plane(origin=p - n * 2, z_dir=n))
    return pod


def _flange_region(side):
    """The corner the flange (outside the skin) and the pad (inside it) cover: the arc and FLANGE_END onto each wall."""
    y0, y1 = (0, BW / 2 + 10) if side > 0 else (-BW / 2 - 10, 0)
    return box(CX - FLANGE_END, FRONT_X + 10, y0, y1, FLANGE_Z[0] - 1, FLANGE_Z[1] + 1) & _quadrant(side)


def hood_corner_pad(side=1):
    """What goes onto hood_FL / hood_FR before the corner cut: PAD mm inside the skin, under the whole flange. It
    overlaps the skin by 0.6 mm so the union is one solid."""
    return body_band(BR - SKIN - PAD, BR - SKIN + 0.6, *FLANGE_Z) & _flange_region(side)


def _quadrant(side):
    """Keep the flange off the straight walls beyond FLANGE_END (x >= CX - FLANGE_END and |y| >= CY - FLANGE_END)."""
    y0, y1 = (CY - FLANGE_END, BW) if side > 0 else (-BW, -(CY - FLANGE_END))
    return box(CX - FLANGE_END, BL, y0, y1, 0, 1000)


def hood_corner_cut(side=1):
    """What comes out of hood_FL / hood_FR: room for the housing (1 mm clear all round), the camera's view, and
    the six M3 holes."""
    o = corner_origin(side)
    yaw = side * CORNER_YAW
    L, H, D = DEPTH
    hl, hh = L / 2 + PLUG + WALL, H / 2 + WALL
    cut = place_cam(box(-D - 1, VISOR + 1, -hl - 1, hl + 1, -hh - 1, hh + 1), o, yaw, CORNER_TILT)
    cut += place_cam(depth_view_local(), o, yaw, CORNER_TILT)
    for p, n in corner_bolts(side):
        cut += Solid.make_cylinder(1.7, 12, plane=Plane(origin=p - n * 8, z_dir=n))
    return cut


# ---------------------------------------------------------------- Jetson Orin Nano developer kit (envelope)
def jetson_orin_nano():
    """Outside sizes only: carrier board, the I/O row on the +y edge, module + heatsink + fan block."""
    x0, y0, z0 = JETSON_X0, JETSON_Y0, JETSON_Z0
    lx, ly, lz = JETSON
    j = box(x0, x0 + lx, y0, y0 + ly, z0, z0 + 1.6)                                  # carrier board
    j += box(x0 + 4, x0 + lx - 4, y0 + ly - 22, y0 + ly, z0 + 1.6, z0 + 17)          # USB, RJ45, DP, DC jack
    j += box(x0 + 14, x0 + lx - 14, y0 + 6, y0 + ly - 24, z0 + 1.6, z0 + lz)         # module, heatsink, fan
    return j


def jetson_holes():
    hx, hy = JETSON_HOLES
    xc, yc = JETSON_X0 + JETSON[0] / 2, JETSON_Y0 + JETSON[1] / 2
    return [(xc + sx * hx / 2, yc + sy * hy / 2) for sx in (-1, 1) for sy in (-1, 1)]


def jetson_strips():
    """Two slot strips along x under the two hole rows (the v5 universal strips)."""
    hx, hy = JETSON_HOLES
    xc, yc = JETSON_X0 + JETSON[0] / 2, JETSON_Y0 + JETSON[1] / 2
    x0, x1 = xc - hx / 2 - 10, xc + hx / 2 + 10
    return {"strip_jetson_a": slot_strip(x0, x1, yc - hy / 2), "strip_jetson_b": slot_strip(x0, x1, yc + hy / 2)}


# ---------------------------------------------------------------- envelopes for bought parts with vendor CAD
def rs00_envelope(side=1):
    """RobStride RS00, outside sizes (RS00 manual: dia 57 x 52.1, output boss 1 mm proud of the ring face)."""
    from design_v5 import Y_MOTOR_FACE, RS_OD, RS_BOSS_D
    ax, az = AX
    s = cyl_y(ax, az, RS_OD / 2, Y_MOTOR_FACE - 51.1, Y_MOTOR_FACE)
    s += cyl_y(ax, az, RS_BOSS_D / 2, Y_MOTOR_FACE, Y_MOTOR_FACE + 1.0)
    s += box(ax - 8, ax + 8, Y_MOTOR_FACE - 48, Y_MOTOR_FACE - 36, az + RS_OD / 2 - 4, az + RS_OD / 2 + 3)  # XT30 socket
    return s if side > 0 else mirror_y(s)


def gland_envelope(bb):
    """PG13.5 cable gland, outside size from the v5.1 part's box: lock nut under the floor, dome above."""
    cx, cy = (bb.min.X + bb.max.X) / 2, (bb.min.Y + bb.max.Y) / 2
    r = (bb.max.X - bb.min.X) / 2
    z0, z1 = bb.min.Z, bb.max.Z
    return cyl_z(cx, cy, r, z0, z0 + 4.0) + cyl_z(cx, cy, r * 0.82, z0 + 4.0, z1)


if __name__ == "__main__":
    for nm, s in (("t265_pod", t265_pod()), ("corner_pod_left", corner_pod(1)), ("hood cut L", hood_corner_cut(1)),
                  ("depth_camera_left", depth_camera(1)), ("t265", t265_camera()), ("jetson", jetson_orin_nano())):
        bb = s.bounding_box()
        print(f"{nm:20s} vol {s.volume / 1000:7.1f} cm3  x {bb.min.X:7.1f}..{bb.max.X:7.1f}  y {bb.min.Y:7.1f}..{bb.max.Y:7.1f}"
              f"  z {bb.min.Z:6.1f}..{bb.max.Z:6.1f}")
    print("housing z", corner_pod_bounds(1), "face", corner_origin(1))
