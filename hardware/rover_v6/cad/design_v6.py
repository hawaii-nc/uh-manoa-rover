"""Campus Rover v6: Jetson Orin Nano, four RealSense D435i, goBILDA 5203 rear drive, no Raspberry Pi, no phone.

v6 keeps v5.1 (bay grid, adjustable battery cradle, printed body and hood, drive arms) and changes:

- Compute: an NVIDIA Jetson Orin Nano developer kit replaces the Raspberry Pi 5. It runs perception and navigation.
- Cameras: four Intel RealSense D435i, one in each of the two front corners (aimed 70 deg out, to the sides), one in the middle of
  the hood front and one in the middle of the hood's rear wall. They replace the four Logitech C270 webcams.
- Drive (v6.1): two goBILDA 5203 Yellow Jacket gearmotors (99.5:1, 60 rpm at 12 V) replace the RobStride RS00s, run
  by a RoboClaw 2x15A from a 48 V -> 12 V converter. CAN is gone.

Frame: x forward, y left, z up, mm, ground z = 0 (the same as v4.4 and v5.1).
Every number says where it came from. ASSUMED marks the ones nobody has measured yet.
"""
import math
import os
import sys

from build123d import (Axis, Box, Circle, Cylinder, Plane, Pos, RectangleRounded, RegularPolygon, SlotOverall,
                       Solid, Vector, Wire, extrude)

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "rover_v5", "cad"))
from design_v5 import (AX, HEX_AF, RING_HOLES, RING_USED, STRIP_T, TILE_TOP, Y_MOTOR_FACE, box,  # noqa: E402,F401
                       cyl_x, cyl_y, cyl_z, hex_y, mirror_y, slot_strip, slot_strip_y, xz_prism)

# ---------------------------------------------------------------- body (rover_v4.py, checked on the v5.1 export)
BL, BW, BR = 690.0, 490.0, 110.0      # body length, width, plan corner radius (rover_v4.py)
CX, CY = BL / 2 - BR, BW / 2 - BR     # front-left corner centre (235, 135)
FRONT_X = BL / 2                      # hood front skin, outer face (hood_FL: skin x 343.8..345.0)
SKIN = 1.2                            # hood skin (hood_FL corner: r 108.8..110.0)
HINGE = (-357.0, 355.0)               # hood hinge pin axis (x, z), along y (hood_hinge_left: bore r 2.75)
BUMPER_X = 372.0                      # front face of the bumper bar (v5.1 bumper_bar_left)
CAM_Z = 450.0                         # camera height above the ground, as v4 (rover_v4.py CAM_Z)
# The v4 stereo bar's opening and bolts in the hood front (rover_v4.py), reused as they are by the front pod. The
# rear pod gets the same opening and bolts in the hood's rear wall.
S_OPEN = (97.5, -26.0, 26.5)          # half width, bottom, top, about (FRONT_X, 0, CAM_Z)
S_BOLTS = [(y, z) for y in (101.0, -101.0) for z in (-15.0, 15.0)]
S_FLANGE = (105.0, -26.0, 34.0)       # half width, bottom, top of the v4 bar's flange

# ---------------------------------------------------------------- cameras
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
CORNER_YAW = 70.0                     # aim out from straight ahead: the corners watch the sides. Each sees 26.5..113.5
                                      # deg from ahead, 17 deg into the front camera's field, which alone covers the
                                      # path width from 0.35 m past the bumper. Abeam the middle of the rover they see
                                      # from 0.61 m out (at 30: never). coverage_v6.py --sides, REVIEW.md 1.1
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


def camera_rig(corner_yaw=None):
    """The four cameras as the campus simulator places them (sites/<site>/camera.yaml `rig`): face centre in m
    from the rover's middle (x forward, y left, z up from the ground), yaw + to the left, tilt + up. Another
    `corner_yaw` gives the rig the corners would make at that aim (coverage_v6.py --rig)."""
    cy = CORNER_YAW if corner_yaw is None else corner_yaw
    rows = [("front", end_origin(1), 0.0, END_TILT)]
    for side, nm in ((1, "left"), (-1, "right")):
        a = math.radians(side * cy)
        rows.append((nm, Vector(CX + CORNER_FACE_R * math.cos(a), side * CY + CORNER_FACE_R * math.sin(a), CAM_Z),
                     side * cy, CORNER_TILT))
    rows.append(("rear", end_origin(-1), 180.0, END_TILT))
    return [{"name": nm, "forward_m": round(o.X / 1000, 3), "left_m": round(o.Y / 1000, 3),
             "height_m": round(o.Z / 1000, 3), "yaw_deg": float(yaw), "tilt_deg": -float(tilt)}
            for nm, o, yaw, tilt in rows]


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


def depth_camera(side=1):
    return place_cam(depth_body(), corner_origin(side), side * CORNER_YAW, CORNER_TILT)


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


# ---------------------------------------------------------------- end pods (hood front middle and rear wall middle)
END_FACE_IN = 6.0                     # camera face this far inside the skin, as in the corners (CORNER_FACE_R)
END_TILT = 8.0                        # look 8 deg down, as the corners
REAR_SKIN_IN = -FRONT_X + SKIN        # inner face of the hood's rear wall (hood_RL probe: skin x -345.0..-343.8)
REAR_RIB_TO = -329.0                  # the middle rib reaches x -329.8 (probe), notched to here
REAR_NOTCH = (-32.5, 32.5)            # z of the notch about CAM_Z: the back plate's height (418..482) and 0.5 more


def end_origin(end=1):
    """Camera face centre in the middle of the hood front (end +1) or of its rear wall (end -1)."""
    return Vector(end * (FRONT_X - END_FACE_IN), 0, CAM_Z)


def end_yaw(end=1):
    return 0.0 if end > 0 else 180.0


def end_camera(end=1):
    return place_cam(depth_body(), end_origin(end), end_yaw(end), END_TILT)


def end_pod(end=1):
    """One printed part at each end of the hood: the v4 stereo bar's flange (3 mm, on the outside of the skin, the
    same 4x M4 bolts) and the corner pods' camera housing through it. At the front it bolts into the existing
    opening with the existing back plate (hood_stereo_back_plate); at the rear into the same opening cut in the rear
    wall, with a second back plate (hood_rear_back_plate)."""
    hw, zb, zt = S_FLANGE
    o, yaw = end_origin(end), end_yaw(end)
    x0, x1 = sorted((end * FRONT_X, end * (FRONT_X + WALL)))
    flange = box(x0, x1, -hw, hw, CAM_Z + zb, CAM_Z + zt)
    flange -= place_cam(_pocket_local(), o, yaw, END_TILT)
    pod = flange + place_cam(_housing_local(), o, yaw, END_TILT)
    pod -= place_cam(depth_view_local(), o, yaw, END_TILT)
    for y, z in S_BOLTS:
        pod -= cyl_x(x0 - 1, x1 + 1, y, CAM_Z + z, 2.2)
    return pod


def hood_rear_cut():
    """What comes out of hood_RL / hood_RR: the v4 stereo opening and its 4x M4 holes, mirrored to the rear wall,
    and a notch in the rib that joins the two halves down the middle (y 0..+-3, 13 mm deep) where the camera and the
    back plate sit. The back plate's four bolts then tie the halves together there."""
    hw, zb, zt = S_OPEN
    x0, x1 = -FRONT_X - 2, REAR_SKIN_IN + 1
    cut = box(x0, x1, -hw, hw, CAM_Z + zb, CAM_Z + zt)
    for y, z in S_BOLTS:
        cut += cyl_x(x0, x1, y, CAM_Z + z, 2.2)
    cut += box(REAR_SKIN_IN, REAR_RIB_TO, -3.5, 3.5, CAM_Z + REAR_NOTCH[0], CAM_Z + REAR_NOTCH[1])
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


# ---------------------------------------------------------------- rear drive: goBILDA 5203 Yellow Jacket (v6.1)
# 5203-2402-0100: 99.5:1, 60 rpm no load at 12 V (goBILDA spec sheet). Sizes from goBILDA's drawing (125.1 long,
# dia 36, 8 mm REX shaft 23.5 long, 4x M4 x 10 deep on a 16 mm square in the face) with the lengths along the axis
# checked on goBILDA's own model (measured only; the model is not in this repository). Distances behind the face:
GB_FACE_Y = 158.0                     # motor face (left side; the right mirrors): MOUNT_T in front of the arm plate
MOUNT_T = Y_MOTOR_FACE - GB_FACE_Y    # 7 mm printed plate between the motor face and the arm's motor plate
GB_SHAFT = 23.5                       # REX shaft past the face
GB_REX_AF, GB_REX_D = 7.0, 8.0        # 8 mm REX: a 7 mm hex rounded to dia 8
GB_FACE_PLATE = (17.1, 36.0, 31.9)    # length, dia, across its two flats (the flats' direction is ASSUMED)
GB_GEARBOX = (50.3, 35.96)            # length (from the face), dia
GB_CAN = (45.5, 106.95, 35.6)         # motor can: from, to, dia
GB_LABEL = (55.8, 89.95, 37.5)        # yellow label band
GB_CAP = (106.95, 125.25, 36.9)       # encoder cap, to the back end
GB_CONN = (111.4, 118.6)              # encoder connector along the cap (goBILDA's model), turned to the top here
GB_HOLE_SQ = 16.0                     # 4x M4 x 10 deep on a 16 mm square
GB_HOLE_PAIR = 24.0                   # 2 more M4 on a line through the axis, 24 apart
GB_CONN_TO_HOLE = 167.2               # angle from the encoder connector to the first face hole (goBILDA's model)
GB_CONN_ANGLE = 90.0                  # connector straight up, toward the floor gland
GB_MASS = 0.486                       # kg (spec sheet)
# goBILDA 1311-0016-4008 Thru-Hole Sonic Hub (8 mm REX bore) bolted to a 1310-0016-2500 Hyper Hub (1/2 in hex
# bore) with 4x M4 x 16: the motor's REX shaft drives the wheel's 1/2 in hex shaft through two aluminium hubs. The
# Sonic Hub's holes are plain, so the screws go in from its motor side into the Hyper Hub's threads. The Hyper Hub
# also takes the place of the inner shaft collar. Sizes measured on goBILDA's models.
SONIC = (32.0, 25.4, 8.0, 14.0, 2.0)  # dia, across the flats, body length, boss dia, boss height (14 g)
HYPER = (27.0, 20.0)                  # body dia, length (25 g); lobes r 4 round each of the 4x M4 (16 mm square)
HUB_Y0 = 173.2                        # Sonic Hub body: 173.2..181.2 (boss 171.2..173.2, screw heads 169.2..173.2)
HYPER_Y = (181.2, 201.2)              # Hyper Hub, against the existing inner hex spacer (201.2..204.4)
SHAFT_Y0 = 182.0                      # the 1/2 in hex shaft now starts here (v5.1: 167.0); 0.5 past the REX tip
M4_HEAD = (7.0, 4.0)                  # ISO 4762 M4 socket head: dia, height


def _pol(r, deg):
    ax, az = AX
    return ax + r * math.cos(math.radians(deg)), az + r * math.sin(math.radians(deg))


def gb_face_holes():
    """The 4 face holes on the 16 mm square, as placed (x, z)."""
    a0 = GB_CONN_ANGLE + GB_CONN_TO_HOLE
    return [_pol(GB_HOLE_SQ / math.sqrt(2), a0 + 90 * k) for k in range(4)]


def rex_y(y0, y1, grow=0.0):
    """8 mm REX shaft (or bore, with grow) along y on the axle."""
    ax, az = AX
    f = RegularPolygon((GB_REX_AF + grow) / math.sqrt(3), 6) & Circle(GB_REX_D / 2 + grow / 2)
    return Pos(ax, y0, az) * extrude(f, amount=y1 - y0).rotate(Axis.X, -90)


def gobilda_5203(side=1):
    """goBILDA 5203-2402-0100 on the rear axle, output to the wheel (+y on the left), encoder connector up."""
    ax, az = AX
    f = GB_FACE_Y

    def seg(r, a, b):                                                   # a..b mm behind the face
        return cyl_y(ax, az, r, f - b, f - a)
    L, D, flats = GB_FACE_PLATE
    rot = GB_CONN_ANGLE + GB_CONN_TO_HOLE - 45.0                        # the square's own turn
    plate = seg(D / 2, 0, L) & Pos(ax, f - L / 2, az) * Box(60, L + 2, flats).rotate(Axis.Y, -rot)
    m = plate + seg(GB_GEARBOX[1] / 2, L - 0.1, GB_GEARBOX[0])
    m += seg(GB_CAN[2] / 2, GB_CAN[0], GB_CAN[1]) + seg(GB_LABEL[2] / 2, GB_LABEL[0], GB_LABEL[1])
    m += seg(GB_CAP[2] / 2, GB_CAP[0], GB_CAP[1])
    cx, cz = _pol(GB_CAP[2] / 2 - 1.5, GB_CONN_ANGLE)                   # encoder connector (JST-PH class)
    m += Pos(cx, f - sum(GB_CONN) / 2, cz) * Box(10.0, GB_CONN[1] - GB_CONN[0], 6.0).rotate(Axis.Y, 90 - GB_CONN_ANGLE)
    m -= seg(8.5, -0.1, 4.0)                                            # bearing recess in the face
    for x, z in gb_face_holes():
        m -= cyl_y(x, z, 1.65, f - 10.0, f + 0.1)
    for a in (0.0, 180.0):
        x, z = _pol(GB_HOLE_PAIR / 2, rot + a)
        m -= cyl_y(x, z, 1.65, f - 10.0, f + 0.1)
    m += rex_y(f - 4.0, f + GB_SHAFT)
    return m if side > 0 else mirror_y(m)


def motor_mount(side=1):
    """Printed, one per side. A 7 mm plate between the motor face and the drive arm's motor plate, bolted to the
    arm with the 5 M3 the RS00 used (M3 x 18 from the arm's outboard face into nuts in pockets on this plate's
    motor side), the motor bolted to it with 4x M4 x 10 (heads sunk from the arm side), and a half-shell cradle
    under the motor that doubles as a skid. Two cable ties round the motor through the cradle's slots."""
    ax, az = AX
    y0, y1 = GB_FACE_Y, Y_MOTOR_FACE
    plate = cyl_y(ax, az, 31.0, y0, y1)
    cy0 = y0 - (GB_CAP[0] - 3.0)                                        # cradle: from the encoder cap to the plate
    r_in, r_out = GB_LABEL[2] / 2 + 0.25, GB_LABEL[2] / 2 + 2.85
    cradle = (cyl_y(ax, az, r_out, cy0, y0 + 0.5) - cyl_y(ax, az, r_in, cy0 - 1, y0 + 1)) & \
        box(ax - 30, ax + 30, cy0 - 1, y0 + 1, az - 30, az)
    m = plate + cradle
    for yc in (cy0 + 14.0, y0 - 40.0):                                  # cable tie slots, both sides of the cradle
        for sx in (-1, 1):
            m -= box(ax + sx * (r_in - 1) - 3, ax + sx * (r_in - 1) + 3, yc - 2.5, yc + 2.5, az - 9, az - 4)
    m -= cyl_y(ax, az, 5.0, y0 - 1, y1 + 1)                             # REX shaft through
    for x, z in gb_face_holes():                                        # 4x M4 x 10, heads sunk 4.2
        m -= cyl_y(x, z, 2.2, y0 - 1, y1 + 1)
        m -= cyl_y(x, z, 3.8, y1 - 4.2, y1 + 1)
    nut = RegularPolygon(5.6 / math.sqrt(3), 6)                         # M3 nut, 5.5 AF + 0.1
    for i in RING_USED:
        x, z = RING_HOLES[i]
        m -= cyl_y(x, z, 1.7, y0 - 1, y1 + 1)
        m -= Pos(x, y0 - 1, z) * extrude(nut, amount=1 + 2.6).rotate(Axis.X, -90)
    return m if side > 0 else mirror_y(m)


def sonic_hub(side=1):
    """goBILDA 1311-0016-4008 Thru-Hole Sonic Hub (8 mm REX), boss toward the motor."""
    ax, az = AX
    d, flats, t, bd, bh = SONIC
    y0 = HUB_Y0
    h = cyl_y(ax, az, d / 2, y0, y0 + t) & box(ax - flats / 2, ax + flats / 2, y0 - 1, y0 + t + 1, az - d, az + d)
    h += cyl_y(ax, az, bd / 2, y0 - bh, y0)
    h -= rex_y(y0 - bh - 1, y0 + t + 1, grow=0.1)
    for x, z in hub_holes():
        h -= cyl_y(x, z, 2.15, y0 - 1, y0 + t + 1)
    h -= box(ax - 0.5, ax + 0.5, y0 - 1, y0 + t + 1, az - d, az - 3.5)  # clamp slit
    h += cyl_x(ax - 6.0, ax + 6.0, y0 + t / 2, az - 11.0, 2.8) - cyl_x(ax - 7, ax + 7, y0 + t / 2, az - 11.0, 1.5)
    return h if side > 0 else mirror_y(h)


def hyper_hub(side=1, hex_deg=0.0):
    """goBILDA 1310-0016-2500 Hyper Hub (1/2 in hex bore), on the wheel shaft against the inner hex spacer. The bore
    is turned `hex_deg` about the axle to meet the shaft as v5.1 draws it (assemble_v6 measures it)."""
    ax, az = AX
    y0, y1 = HYPER_Y
    h = cyl_y(ax, az, HYPER[0] / 2, y0, y1)
    for x, z in hub_holes():
        h += cyl_y(x, z, 4.0, y0, y1)
        h -= cyl_y(x, z, 2.0, y0 - 1, y1 + 1)                           # M4 tapped, drawn at the screw's size
    h -= hex_y(ax, az, HEX_AF + 0.05, y0 - 1, y1 + 1).rotate(Axis((ax, 0, az), (0, 1, 0)), -hex_deg)
    for ys, sx in ((y0 + 5.0, 1), (y1 - 5.0, -1)):                      # two clamp slits, one from each end
        h -= box(ax - 20 if sx < 0 else ax, ax + 20 if sx > 0 else ax, ys - 0.5, ys + 0.5, az - 20, az + 20)
    return h if side > 0 else mirror_y(h)


def hub_holes():
    """The hubs' 16 mm square (x, z); the hubs turn with the wheel, drawn square to the axes."""
    ax, az = AX
    return [(ax + sx * GB_HOLE_SQ / 2, az + sz * GB_HOLE_SQ / 2) for sx in (-1, 1) for sz in (-1, 1)]


def hub_screws(side=1):
    """4x M4 x 16 socket head from the Sonic Hub's motor side into the Hyper Hub, one solid each."""
    out = []
    for x, z in hub_holes():
        sc = cyl_y(x, z, M4_HEAD[0] / 2, HUB_Y0 - M4_HEAD[1], HUB_Y0) + cyl_y(x, z, 1.9, HUB_Y0, HUB_Y0 + 16.0)
        sc -= cyl_y(x, z, 1.5, HUB_Y0 - M4_HEAD[1] - 1, HUB_Y0 - M4_HEAD[1] + 2.5)    # hex socket (round here)
        out.append(sc if side > 0 else mirror_y(sc))
    return out


# ---------------------------------------------------------------- motor power (v6.1)
# RoboClaw 2x15A (Basicmicro, Pololu #3683): 2.1 x 2.9 x 0.9 in, 6-34 V, 15 A per channel, encoder inputs,
# USB + TTL serial. Pololu VClamp (#3597): 1.885 x 1.455 x 0.62 in, takes the regenerative energy into an external
# resistor because a DC-DC converter cannot. Mean Well DDR-120C-12 (data sheet): 33.6-67.2 V in, 12 V 10 A out,
# 32 x 125.2 x 102 mm (W x H x D), DIN rail clip on its back.
ROBOCLAW = (73.7, 53.3, 22.9)         # x, y, z as placed: the 2.9 in side along x
ROBOCLAW_XY = (0.5, -37.0)            # board corner on tile T2, ahead of the battery's front stop, between the fuses
                                      # (y <= -48) and the IMU (y >= 29)
VCLAMP = (37.0, 47.9, 15.7)           # the 1.885 in side along y
VCLAMP_XY = (-33.5, 38.0)             # beside the RoboClaw, left of the battery stop, clear of the converter tray
STRIP_PAST = 10.0                     # the strips run this far past each board end so its holes land in the slot
DDR = (125.2, 102.0, 32.0)            # lying on its side: H along x, D along y, W up
DDR_XY = (-100.0, 104.0)             # on the bay floor beside tile T2, under the tote's edge, DIN clip to the wall
BOARD_STANDOFF = 6.0
HOLES_INSET = 3.8                     # ASSUMED corner hole inset for both boards: measure yours, the strips take any


def _board(x0, y0, size):
    """A board on standoffs: PCB, a component block, terminal blocks along its -x edge (which edge is ASSUMED)."""
    lx, ly, lz = size
    z0 = TILE_TOP + STRIP_T + BOARD_STANDOFF
    b = box(x0, x0 + lx, y0, y0 + ly, z0, z0 + 1.6)
    for x, y in board_holes(x0, y0, size):
        b -= cyl_z(x, y, 1.6, z0 - 1, z0 + 3)
    b += box(x0 + 12, x0 + lx - 6, y0 + 6, y0 + ly - 6, z0 + 1.6, z0 + lz * 0.55)
    b += box(x0 + 1, x0 + 11, y0 + 8, y0 + ly - 8, z0 + 1.6, z0 + lz)   # screw terminals
    return b


def board_holes(x0, y0, size):
    lx, ly, _ = size
    i = HOLES_INSET
    return [(x0 + i, y0 + i), (x0 + lx - i, y0 + i), (x0 + i, y0 + ly - i), (x0 + lx - i, y0 + ly - i)]


def roboclaw():
    return _board(*ROBOCLAW_XY, ROBOCLAW)


def vclamp():
    return _board(*VCLAMP_XY, VCLAMP)


def board_strips():
    """Slot strips along y under each board's two hole rows (the v5 universal strips): the slot stops 12 mm short
    of each strip end, so a strip runs STRIP_PAST beyond the board for the corner holes to land in it."""
    out = {}
    for nm, (x0, y0), (lx, ly, _) in (("roboclaw", ROBOCLAW_XY, ROBOCLAW), ("vclamp", VCLAMP_XY, VCLAMP)):
        for k, x in (("a", x0 + HOLES_INSET), ("b", x0 + lx - HOLES_INSET)):
            out[f"strip_{nm}_{k}"] = slot_strip_y(y0 - STRIP_PAST, y0 + ly + STRIP_PAST, x)
    return out


DDR_TRAY_T = 3.0                      # printed tray on the floor: 3 mm base, corner posts
DDR_TRAY_END = 12.0                   # tray margin at each end (x) for the M5 screws and the strap slot


def ddr_120c_12():
    """Mean Well DDR-120C-12 lying on its side in its tray: case, DIN clip on its back (+y, toward the tub wall),
    the input and output terminal blocks at the two ends, screws reached from its front (-y). Where the terminals
    sit along the ends is ASSUMED."""
    lx, ly, lz = DDR
    x0, y0 = DDR_XY
    z0 = 153.1 + DDR_TRAY_T
    d = box(x0, x0 + lx, y0, y0 + ly, z0, z0 + lz)
    d -= box(x0 - 1, x0 + 6, y0 + 10, y0 + 40, z0 + 4, z0 + lz - 4)    # terminal blocks at the ends
    d -= box(x0 + lx - 6, x0 + lx + 1, y0 + 10, y0 + 40, z0 + 4, z0 + lz - 4)
    d += box(x0 + lx / 2 - 20, x0 + lx / 2 + 20, y0 + ly, y0 + ly + 6, z0 + 4, z0 + lz - 4)   # DIN clip
    return d


def ddr_tray():
    """Printed tray for the converter: 3 mm base, an L post at each corner, 4x M5 through the floor (nylon nuts
    underneath), and a slot at each end for one hook-and-loop strap over the converter, clear of the terminals."""
    lx, ly, lz = DDR
    x0, y0 = DDR_XY
    z0 = 153.1
    e = DDR_TRAY_END
    t = box(x0 - e, x0 + lx + e, y0 - 3, y0 + ly + 6.5, z0, z0 + DDR_TRAY_T)
    zt = z0 + DDR_TRAY_T + 10
    for xa, xb in ((x0 - 3, x0), (x0 + lx, x0 + lx + 3)):                 # posts at the ends, the corners only
        for ya, yb in ((y0 - 3, y0 + 8), (y0 + ly - 8, y0 + ly + 3)):
            t += box(xa, xb, ya, yb, z0, zt)
    for xa, xb in ((x0 - 3, x0 + 12), (x0 + lx - 12, x0 + lx + 3)):       # and along the long sides
        for ya, yb in ((y0 - 3, y0), (y0 + ly, y0 + ly + 3)):
            t += box(xa, xb, ya, yb, z0, zt)
    for xs in (x0 - e / 2, x0 + lx + e / 2):
        t -= box(xs - 1.5, xs + 1.5, y0 + 44, y0 + 70, z0 - 1, z0 + 10)    # strap slot
        for ys in (y0 + 12, y0 + ly - 12):
            t -= cyl_z(xs, ys, 2.75, z0 - 1, z0 + 10)                   # M5
    return t


# ---------------------------------------------------------------- bought parts that came with vendor CAD
# The repository is public, so these are drawn here from the makers' published numbers, not copied from their CAD.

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
    for nm, s in (("end_pod_front", end_pod(1)), ("end_pod_rear", end_pod(-1)), ("corner_pod_left", corner_pod(1)),
                  ("hood cut L", hood_corner_cut(1)), ("hood rear cut", hood_rear_cut()),
                  ("depth_cam_front", end_camera(1)), ("depth_cam_rear", end_camera(-1)),
                  ("jetson", jetson_orin_nano()), ("gobilda_5203_left", gobilda_5203(1)),
                  ("gobilda_5203_right", gobilda_5203(-1)), ("motor_mount_left", motor_mount(1)),
                  ("sonic_hub_left", sonic_hub(1)), ("hyper_hub_left", hyper_hub(1)), ("hub_screw", hub_screws(1)[0]),
                  ("roboclaw", roboclaw()), ("vclamp", vclamp()), ("ddr", ddr_120c_12()), ("ddr_tray", ddr_tray())):
        bb = s.bounding_box()
        print(f"{nm:20s} vol {s.volume / 1000:7.1f} cm3  x {bb.min.X:7.1f}..{bb.max.X:7.1f}  y {bb.min.Y:7.1f}..{bb.max.Y:7.1f}"
              f"  z {bb.min.Z:6.1f}..{bb.max.Z:6.1f}  solids {len(s.solids())}")
    print("housing z", corner_pod_bounds(1), "face", corner_origin(1))
