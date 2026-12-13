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

from build123d import (Axis, Cylinder, Plane, Pos, RectangleRounded, RegularPolygon, SlotOverall, Solid,
                       Vector, Wire, extrude)

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "rover_v5", "cad"))
from design_v5 import (AX, STRIP_T, TILE_TOP, box, cyl_x, cyl_y, cyl_z, mirror_y,  # noqa: E402,F401
                       slot_strip, slot_strip_y, xz_prism)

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

# Intel RealSense D435 / D435i: the silver cameras (the D435i is the same body with an IMU inside).
# From RealSense's own description of the camera (realsense-ros, realsense2_description: urdf/_d435.urdf.xacro and
# meshes/d435.dae, Apache-2.0), checked against Intel's spec page (90 x 25 x 25 mm, USB-C, 1/4-20 underneath, 2x M3
# on the back). Camera frame: x out of the face, y along it (+y = the camera's own left), z up, origin at the face
# centre.
DEPTH = (90.0, 25.0, 25.05)           # L x H x D (xacro d435_cam_width / height / depth)
DEPTH_END_R = 12.5                    # seen from the front, both ends are full half-rounds (mesh)
DEPTH_FACE = (84.2, 19.2)             # the black front plate, where the aluminium case rounds over (mesh)
DEPTH_LENS_Y = (-32.5, 17.5, 32.5)    # right IR imager, left IR imager, RGB. xacro: the depth origin is the left
                                      # imager, 17.5 mm left of the tripod screw; the right imager is 50 mm right
                                      # of it, the RGB 15 mm left
DEPTH_PROJECTOR_Y = 2.7               # IR projector (mesh)
DEPTH_LENS_R = (2.9, 2.9, 4.0)        # lens rings (mesh)
DEPTH_ORIGIN = 4.3                    # depth is measured from this far behind the front face (xacro: 0.1 + 4.2)
DEPTH_TRIPOD = 14.9                   # 1/4-20 under the middle, 14.9 mm behind the face (xacro, mesh)
DEPTH_TRIPOD_DEEP = 5.0               # ASSUMED thread depth: not in the description. The pod's screw goes 5 mm in
DEPTH_M3 = 45.0                       # 2x M3, 3 deep, on the back at mid height, 45 mm apart (mesh, Intel)
DEPTH_USB_X = -12.5                   # USB-C in the camera's RIGHT end (-y) only, mid height, upright (its long side
                                      # vertical), centred 12.5 mm behind the face (mesh)
DEPTH_HFOV, DEPTH_VFOV = 87.0, 58.0   # depth field of view (Intel). RGB is 69 x 42, inside it
FOV_MARGIN = 3.0                      # Intel: +-3 deg from part to part. Windows and checks use the field + this
CORNER_YAW = 30.0                     # aim out from straight ahead. At 30 the two views cover the rover's whole path
                                      # width from 0.75 m past the bumper, inside its stopping distance; at 45 the
                                      # middle of the path was never seen (coverage_v6.py --table, REVIEW.md 1.1)
CORNER_TILT = 8.0                     # look 8 deg down, as v4 (C270_TILT)
CORNER_FACE_R = BR - 6.0              # camera face 6 mm inside the corner skin: keeps the pod clear of the tote
PLUG = 14.0                           # room past the USB end for a right-angle USB-C plug, cable out of the back
                                      # (a straight plug sticks out 35 mm: RealSense's own plug model)
END_GAP = 1.0                         # room past the other end
WALL = 3.0
VISOR = 12.0                          # the housing walls run this far in front of the camera face, through the flange
LIP = 1.5                             # front lips: cover the plug room and 2 mm of the face's top and bottom edge
LENS_R = 4.5                          # view volume: from a strip this far round the lens centres
TRIPOD_D = 6.8                        # 1/4-20 clearance

# ---------------------------------------------------------------- compute
JETSON = (100.0, 79.0, 21.0)          # x, y, z. NVIDIA: 100 x 79 x 21 mm, the height incl. feet, carrier board,
                                      # module and heatsink (NVIDIA's user guide, as quoted on its forum)
JETSON_CLEAR = 35.0                   # kept free above the board (assembly_checks_v6.py), so a taller fan fits
JETSON_MODULE = (69.6, 45.0)          # Jetson Orin Nano module: 260-pin SO-DIMM size (NVIDIA module data sheet)
JETSON_HOLES = (86.0, 58.0)           # ASSUMED, not published by NVIDIA (only in the carrier design files). It is the
                                      # Jetson Nano kit's pattern, and cases are sold to fit the Nano, Xavier NX and
                                      # Orin Nano kits alike. Measure the board: the slot strips take any spacing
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


def stadium_x(L, H, x0, x1):
    """Obround L x H in the y-z plane (ends full half-rounds), from x0 to x1."""
    return extrude(Plane.YZ.offset(x0) * SlotOverall(L, H), amount=x1 - x0)


def depth_body():
    """RealSense D435 / D435i in the camera frame: the rounded aluminium case, the front plate with the two IR
    imagers, the projector and the RGB lens, the USB-C socket in the right end, the 1/4-20 underneath and the two M3
    on the back."""
    L, H, D = DEPTH
    b = stadium_x(L, H, -D, 0)
    front = b.faces().sort_by(Axis.X)[-1]
    b = b.fillet(2.9, front.edges())                              # 90 x 25 rounds over to the 84.2 x 19.2 plate
    back = b.faces().sort_by(Axis.X)[0]
    b = b.fillet(4.0, back.edges())
    for y, r in zip(DEPTH_LENS_Y, DEPTH_LENS_R):                  # lens rings, 0.4 mm under the glass
        b -= cyl_x(-0.4, 0.1, y, 0, r)
    b -= cyl_x(-0.4, 0.1, DEPTH_PROJECTOR_Y, 0, 3.0)
    b -= box(DEPTH_USB_X - 1.3, DEPTH_USB_X + 1.3, -L / 2 - 1, -L / 2 + 7, -4.2, 4.2)   # USB-C receptacle
    b -= cyl_z(-DEPTH_TRIPOD, 0, 6.35 / 2, -H / 2 - 1, -H / 2 + DEPTH_TRIPOD_DEEP)    # 1/4-20
    for y in (-DEPTH_M3 / 2, DEPTH_M3 / 2):                       # 2x M3 x 3 on the back
        b -= cyl_x(-D - 1, -D + 3, y, 0, 1.25)
    return b


def depth_plug():
    """A right-angle USB-C plug in the camera's right end, cable going back: what the pod must leave room for (head
    about 12 x 13 x 7 mm past the end). Camera frame."""
    L = DEPTH[0]
    return box(DEPTH_USB_X - 3.5, DEPTH_USB_X + 3.5, -L / 2 - 12, -L / 2, -6.5, 6.5) + \
        cyl_x(-DEPTH[2] - 10, DEPTH_USB_X, -L / 2 - 8, 0, 2.3)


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
def _pocket_span():
    """y range of the camera pocket: the camera, PLUG past its USB end (-y), END_GAP past the other."""
    L = DEPTH[0]
    return -L / 2 - PLUG, L / 2 + END_GAP


def _housing_box(grow=0.0):
    L, H, D = DEPTH
    y0, y1 = _pocket_span()
    hh = H / 2 + WALL
    return box(-D - grow, VISOR + grow, y0 - WALL - grow, y1 + WALL + grow, -hh - grow, hh + grow)


def _housing_local():
    """Camera housing in the camera frame (x out of the face, origin at the face centre). Top, bottom and end walls
    round the camera and its plug room, running VISOR mm in front of the face; front lips that the face rests on;
    open back (the camera goes in from behind, cable and air out); 1/4-20 screw up through the floor. The plug room
    is at the camera's right end only, so the left and right pods are not mirror images."""
    L, H, D = DEPTH
    y0, y1 = _pocket_span()
    s = _housing_box() - _pocket_local()
    s += box(0, LIP, y0, y1, -H / 2 - 0.3, H / 2 + 0.3) - box(-1, LIP + 1, -L / 2 - 0.3, L / 2 + 0.3, -H / 2 + 2, H / 2 - 2)
    # end stops along the bottom of the rounded ends, in the back 4 mm: the camera can't slide sideways
    r = DEPTH_END_R
    stops = box(-D, -D + 4, y0, -L / 2 + r, -H / 2 - 0.3, -H / 2 + 4) + box(-D, -D + 4, L / 2 - r, y1, -H / 2 - 0.3, -H / 2 + 4)
    s += stops - stadium_x(L + 0.6, H + 0.6, -D - 1, 1)
    s -= cyl_z(-DEPTH_TRIPOD, 0, TRIPOD_D / 2, -H / 2 - WALL - 1, -H / 2 + 1)        # 1/4-20 from below
    return s


def _pocket_local():
    L, H, D = DEPTH
    y0, y1 = _pocket_span()
    return box(-D - 1, VISOR + 1, y0, y1, -H / 2 - 0.3, H / 2 + 0.3)


def depth_view_local(depth=60.0):
    """What the depth camera's lenses see (field + FOV_MARGIN): from a strip round the lenses."""
    y0, y1 = min(DEPTH_LENS_Y) - LENS_R, max(DEPTH_LENS_Y) + LENS_R
    return Pos(0, (y0 + y1) / 2, 0) * frustum(y1 - y0, 2 * LENS_R, DEPTH_HFOV + FOV_MARGIN, DEPTH_VFOV + FOV_MARGIN,
                                              depth=depth, x0=-0.5)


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
    cut = place_cam(_housing_box(1.0), o, yaw, CORNER_TILT)
    cut += place_cam(depth_view_local(), o, yaw, CORNER_TILT)
    for p, n in corner_bolts(side):
        cut += Solid.make_cylinder(1.7, 12, plane=Plane(origin=p - n * 8, z_dir=n))
    return cut


# ---------------------------------------------------------------- Jetson Orin Nano developer kit
# The I/O row on the +y edge, left to right seen from +y: DC jack, DisplayPort, 2x USB-A, 2x USB-A, RJ45, USB-C.
# Connector sizes are the standard ones for each kind; where they sit along the edge is ASSUMED from NVIDIA's photos
# (NVIDIA's drawing could not be read from here). (name, centre from the board's -x end, width, height, depth)
JETSON_IO = (("dc_jack", 7.0, 9.0, 11.0, 14.0), ("displayport", 23.0, 19.0, 7.0, 15.0),
             ("usb_a_2x", 43.0, 14.5, 15.6, 17.0), ("usb_a_2x", 60.0, 14.5, 15.6, 17.0),
             ("rj45", 78.0, 16.0, 13.5, 21.0), ("usb_c", 93.0, 9.0, 3.3, 7.5))
JETSON_FEET = 2.0                     # ASSUMED: NVIDIA's 21 mm includes feet; the rover stands it on standoffs


def jetson_orin_nano():
    """NVIDIA Jetson Orin Nano developer kit: carrier board with its four holes, the I/O connectors on the +y edge,
    the module under its heatsink and fan, and the 40-pin header along the -y edge (ASSUMED place)."""
    x0, y0, z0 = JETSON_X0, JETSON_Y0, JETSON_Z0
    lx, ly, lz = JETSON
    top = z0 + lz - JETSON_FEET                                            # heatsink top
    j = box(x0, x0 + lx, y0, y0 + ly, z0, z0 + 1.6)                        # carrier board
    for x, y in jetson_holes():
        j -= cyl_z(x, y, 1.6, z0 - 1, z0 + 3)
    zb = z0 + 1.6
    for _, xc, w, h, d in JETSON_IO:                                       # connectors, 1 mm past the edge
        j += box(x0 + xc - w / 2, x0 + xc + w / 2, y0 + ly + 1 - d, y0 + ly + 1, zb, zb + h)
    mx, my = JETSON_MODULE
    xm, ym = x0 + (lx - mx) / 2, y0 + 8.0                                  # module, 4 mm over the board
    j += box(xm, xm + mx, ym, ym + my, zb + 4.0, zb + 5.2)
    j += box(xm + 2, xm + mx - 2, ym - 1.5, ym + 5.0, zb, zb + 4.5)                # its SO-DIMM socket
    hs = box(xm, xm + mx, ym, ym + my, zb + 5.2, top - 4.0)                # heatsink: base and fins along y
    for k in range(9):
        xf = xm + 5.0 + k * (mx - 10.0) / 8
        hs -= box(xf - 2.2, xf + 2.2, ym - 1, ym + my + 1, zb + 8.0, top)
    j += hs
    fc = (xm + mx / 2, ym + my / 2)                                        # fan, 40 x 40 on the fins
    j += box(fc[0] - 20, fc[0] + 20, fc[1] - 20, fc[1] + 20, top - 4.0, top) - cyl_z(*fc, 18.5, top - 3.5, top + 1)
    j += cyl_z(*fc, 8.0, top - 4.0, top - 0.5)
    j += box(x0 + lx / 2 - 25.4, x0 + lx / 2 + 25.4, y0 + 1.5, y0 + 6.6, zb, zb + 8.5)   # 40-pin header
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


# ---------------------------------------------------------------- bought parts that came with vendor CAD
# The repository is public, so these are drawn here from the makers' published numbers, not copied from their CAD.

def rs00(side=1):
    """RobStride RS00 drive module, placed as v5.1 (output to +y on the left, connector up). Sizes measured on
    RobStride's published model (RS00 STEP, github.com/RobStride/Product_Information) and its manual: case dia 57 x
    51.1 to the fixed-ring face; ring face r 21-28.5 with 6x M3 x 5.5 on PCD 50; output boss dia 35, 1 mm proud, 6x M3
    x 6 on PCD 27 and a dia 9.5 centre bore; 4x M3 x 4 in the back on PCD 51; 11 notches round the rear rim; the
    XT30(2+2) socket (AMASS XT30PB(2+2)-M) in a pocket at the top of the rim, power pins 5 mm apart."""
    from design_v5 import Y_MOTOR_FACE as yf
    ax, az = AX

    def ring(r, angles):
        return [(ax + r * math.cos(math.radians(a)), az + r * math.sin(math.radians(a))) for a in angles]

    s = cyl_y(ax, az, 28.5, yf - 51.1, yf)
    s -= cyl_y(ax, az, 21.0, yf - 1.0, yf + 0.1)                           # groove between ring and output
    s += cyl_y(ax, az, 17.5, yf - 1.0, yf + 1.0)                           # output boss
    s -= cyl_y(ax, az, 4.75, yf - 2.5, yf + 1.1)
    for x, z in ring(26.2, [a for a in range(0, 360, 30) if a != 90]):     # rear rim notches
        s -= cyl_y(x, z, 3.4, yf - 49.5, yf - 38.9)
    for x, z in ring(25.5, (45, 135, 225, 315)):                           # back: 4x M3
        s -= cyl_y(x, z, 1.25, yf - 51.2, yf - 47.0)
    for x, z in ring(25.0, range(30, 360, 60)):                            # fixed ring: 6x M3 on PCD 50
        s -= cyl_y(x, z, 1.25, yf - 5.5, yf + 0.1)
    for x, z in ring(13.5, range(0, 360, 60)):                             # output: 6x M3 on PCD 27
        s -= cyl_y(x, z, 1.25, yf - 5.0, yf + 1.1)
    s -= box(ax - 8.2, ax + 9.3, yf - 48.4, yf - 41.2, az + 18.3, az + 30)  # connector pocket, socket on its floor
    xt = box(ax - 7.18, ax + 8.32, yf - 47.39, yf - 42.18, az + 18.3, az + 27.1)
    for dx in (-3.68, 1.32):
        xt -= cyl_z(ax + dx, yf - 44.79, 1.0, az + 21.1, az + 27.5)
    s += xt
    return s if side > 0 else mirror_y(s)


GLAND_FLOOR = (149.06, 153.06)        # z of the bay floor's underside and top at the glands (floor_FL / floor_RL)
GLAND_HEX = 24.0                      # ASSUMED: the usual spanner size of a PG13.5 nylon gland. Measure yours


def pg13_gland(x, y):
    """PG13.5 nylon cable gland, e.g. Hammond 1427NCGPG13 (data sheet: 21 mm panel hole, 6-12 mm cable, 27 mm
    above the panel, 9 mm of thread). Thread dia 20.4 (PG13.5). Body hex and lock nut GLAND_HEX across flats, lock
    nut 5 mm (ASSUMED). Placed as v5.1, at (x, y): body and dome on the floor, lock nut under it."""
    cx, cy = x, y
    zf = GLAND_FLOOR[1]
    ft = GLAND_FLOOR[1] - GLAND_FLOOR[0]

    def hex_z(z0, z1):
        return Pos(cx, cy, z0) * extrude(RegularPolygon(GLAND_HEX / math.sqrt(3), 6), amount=z1 - z0)

    g = hex_z(zf, zf + 5.0)                                                # body
    dome = cyl_z(cx, cy, 11.5, zf + 5.0, zf + 27.0)
    dome = dome.fillet(6.0, dome.edges().sort_by(Axis.Z)[-1:])
    g += dome - cyl_z(cx, cy, 6.0, zf + 20.0, zf + 28.0)                   # sealing dome, cable bore 12
    g += cyl_z(cx, cy, 10.2, zf - 9.0, zf) - cyl_z(cx, cy, 6.0, zf - 10, zf + 1)   # thread through the floor
    g += hex_z(zf - ft - 5.0, zf - ft) - cyl_z(cx, cy, 10.2, zf - ft - 6, zf)              # lock nut
    return g


def micro_switch(bb):
    """Subminiature switch with hinge roller lever, Omron SS-5GL2 class (the size the v5.1 bumper takes). Omron SS
    data sheet: body 19.8 x 10.2 x 6.4, 2x dia 2.35 holes 9.5 mm apart. Roller dia 4.8 on a 16.5 mm lever, three
    tabs to the rear: placed as the v5.1 part, body upright, lever toward the bumper bar (+x), roller 0.5 mm off it.
    bb: the v5.1 part's box."""
    x0, x1, y0, y1, z0 = bb.min.X, bb.max.X, bb.min.Y, bb.max.Y, bb.min.Z
    yc = (y0 + y1) / 2
    xb0, xb1 = x0 + 3.5, x0 + 13.7                                         # body, behind it the tabs
    s = box(xb0, xb1, y0, y1, z0, z0 + 19.8)
    for z in (z0 + 5.15, z0 + 14.65):                                      # mounting holes
        s -= cyl_y(xb0 + 5.1, z, 2.35 / 2, y0 - 1, y1 + 1)
    for z in (z0 + 3.9, z0 + 9.9, z0 + 15.9):                              # COM / NO / NC tabs
        s += box(x0, xb0, yc - 0.25, yc + 0.25, z - 1.5, z + 1.5) - cyl_y(x0 + 1.5, z, 0.6, yc - 1, yc + 1)
    s += box(xb1, xb1 + 0.8, yc - 1.0, yc + 1.0, z0 + 8.4, z0 + 11.4)     # plunger
    hx, hz = xb1 + 0.6, z0 + 18.8                                          # lever hinge at the top end
    rx, rz = x1 - 2.4, z0 + 3.5                                            # roller axle
    nx, nz = (rz - hz), -(rx - hx)
    n = math.hypot(nx, nz)
    nx, nz = 0.25 * nx / n, 0.25 * nz / n
    s += xz_prism([(hx - nx, hz - nz), (hx + nx, hz + nz), (rx + nx, rz + nz), (rx - nx, rz - nz)], yc - 2.0, yc + 2.0)
    s += box(xb1 - 0.6, xb1 + 1.2, yc - 2.2, yc + 2.2, z0 + 17.0, z0 + 19.8)   # hinge clip
    s += cyl_y(rx, rz, 2.4, yc - 1.6, yc + 1.6)                            # roller
    return s


if __name__ == "__main__":
    for nm, s in (("t265_pod", t265_pod()), ("corner_pod_left", corner_pod(1)), ("hood cut L", hood_corner_cut(1)),
                  ("corner_pod_right", corner_pod(-1)), ("depth_camera_left", depth_camera(1)),
                  ("t265", t265_camera()), ("jetson", jetson_orin_nano()), ("rs00_left", rs00(1)),
                  ("rs00_right", rs00(-1))):
        bb = s.bounding_box()
        print(f"{nm:20s} vol {s.volume / 1000:7.1f} cm3  x {bb.min.X:7.1f}..{bb.max.X:7.1f}  y {bb.min.Y:7.1f}..{bb.max.Y:7.1f}"
              f"  z {bb.min.Z:6.1f}..{bb.max.Z:6.1f}")
    print("housing z", corner_pod_bounds(1), "face", corner_origin(1))
