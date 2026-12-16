"""Campus Rover v6: Jetson AGX Xavier, four RealSense D435i, goBILDA 5203 rear drive, no Raspberry Pi, no phone.

v6 keeps v5.1 (bay grid, adjustable battery cradle, printed body and hood, drive arms) and changes:

- Compute (v6.1): an NVIDIA Jetson AGX Xavier developer kit replaces the Raspberry Pi 5 (v6 drew an Orin Nano). It
  runs perception and navigation. A powered 4-port USB hub under the hood roof takes the four cameras.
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

from build123d import (Axis, Box, Circle, Face, Plane, Pos, RectangleRounded, RegularPolygon,
                       SlotOverall, Solid, Vector, Wire, extrude)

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
PLUG = 18.0                           # room past the USB end for a right-angle USB-C plug, cable going back. Such
                                      # a head stands 7 to 15 mm out of the port: Lindy's 90 deg USB-C cables, heads
                                      # 6.5 x 23.7 x 10.9 and 7 x 24 x 6.8 mm; Delock 65914, a 90 deg USB-C adapter
                                      # (10 Gbps), 26.3 x 14.15 x 14.78 mm (makers' listings). A straight plug sticks
                                      # out 35 mm (RealSense's own plug model): at the corners its end would be 12 mm
                                      # outside the hood, because the camera lies along the curve of the corner
PLUG_HEAD = (15.0, 15.0, 6.0, 20.0)   # the plug the pods are checked with (depth_plug): out from the camera's end,
                                      # tall, and from this far in front of the port's centre to this far behind it
PLUG_CABLE = 5.0                      # ASSUMED: a USB 3 cable's usual diameter
END_GAP = 1.0                         # room past the other end
WALL = 3.0
VISOR = 12.0                          # the housing walls run this far in front of the camera face, through the flange
LIP = 1.5                             # front lips: cover the plug room and 2 mm of the face's top and bottom edge
LENS_R = 4.5                          # view volume: from a strip this far round the lens centres
TRIPOD_D = 6.8                        # 1/4-20 clearance

# ---------------------------------------------------------------- compute (v6.1: Jetson AGX Xavier developer kit)
AGX = (105.0, 105.0, 65.0)            # x, y, z. NVIDIA's spec page: 105 x 105 x 65 mm, the whole kit (carrier board,
                                      # module and its heatsink and fan)
AGX_BASE_H = 22.0                     # ASSUMED: the carrier board's housing, under the module's heatsink
AGX_FAN_D = 60.0                      # ASSUMED: the fan opening in the middle of the top
AGX_X0, AGX_Y0 = -104.0, -208.5       # on the bay floor beside tile T2, right side: the mirror of the 12 V converter's
                                      # tray, between the deck posts at x -118 and 48. Tile T3 has no 105 x 105 left
AGX_TRAY_T = 5.0                      # printed tray: 5 mm base with a 2 mm groove underneath for each strap
AGX_TRAY_END = 12.0                   # tray margin at each end (x) for the M5 screws
AGX_POST_H = 25.0                     # corner posts above the base, 0.5 mm clear of the kit
AGX_STRAPS = (17.0, 88.0)             # strap centres from the kit's -x face: 20 mm hook-and-loop straps over the top
                                      # near each end, clear of the fan, down the kit's two plain faces (+-y)
AGX_Z0 = 153.1 + AGX_TRAY_T           # 153.1: the top of the bay floor (floor_CR)
JETSON_CLEAR = 35.0                   # kept free above the kit for the fan's intake (assembly_checks_v6.py)
# The connectors. NVIDIA's layout page could not be read from here, so the face each is on and where it sits along
# it are ASSUMED (from photos of the kit); that the kit has a DC jack, HDMI, RJ45, an eSATAp port that takes a USB-A
# plug, two USB-C (J512, J513) and a micro-USB is from NVIDIA's user guide. Most of them on the rear face, turned to
# +x where the bay is open to the front deck post; the flashing USB-C (J512) and the buttons on the front face (-x).
# (name, centre along the face from its -y end, centre above the kit's base, width, height); standard sizes
AGX_IO_REAR = (("dc_jack", 13.0, 10.0, 9.0, 11.0), ("hdmi", 28.0, 9.0, 15.0, 6.0), ("rj45", 47.0, 11.0, 16.0, 13.5),
               ("esatap_usb_a", 66.0, 10.0, 15.0, 9.0), ("usb_c_j513", 81.0, 8.0, 9.0, 3.3),
               ("micro_usb", 92.0, 8.0, 8.0, 3.0))
AGX_IO_FRONT = (("usb_c_j512", 30.0, 8.0, 9.0, 3.3), ("buttons", 70.0, 12.0, 30.0, 5.0))
AGX_USED = ("dc_jack", "esatap_usb_a", "usb_c_j513")   # 12 V in, the gamepad's receiver, the hub's cable
REG5_DY = 27.0                        # the hub's 5 V regulator, a Pololu D42V55F5 (the D42V55F12's family and size),
                                      # sits this far +y of the 12 V one on tile T3, on a copy of its slot strip

# ---------------------------------------------------------------- USB hub (v6.1): the AGX has 3 USB ports, the rover 5
USB_HUB = (42.0, 87.0, 21.0)          # x, y, z as placed (long side along y). ASSUMED: a UK retailer's size for
                                      # RSHTECH's powered 4-port USB 3.0 hub (3.43 x 1.65 x 0.83 in); listings disagree
USB_HUB_X0, USB_HUB_Y0 = -21.0, 16.0  # in the middle of the hood roof (hood_ML), between its ribs at x -40 and +40
USB_HUB_PORTS = (15.0, 34.0, 53.0, 72.0)   # ASSUMED: the 4 USB-A along the +x side (toward the three front cameras),
                                      # from the -y end; the upstream port and the 5 V jack on the -y end
ROOF_Z = 550.8                        # underside of the hood roof's 1.2 mm skin over hood_ML (measured on the v5.1 part)
RIB_Z = 515.8                         # bottom of hood_ML's 36 mm ribs: at x -40, +40 and the edges, y 0 and 118
USB_HUB_PORT_Z = RIB_Z - 6.0          # the ports' centre: the plugs (8 mm tall) pass under the ribs
USB_HUB_Z0 = USB_HUB_PORT_Z - USB_HUB[2] / 2   # the hub's underside, ports at half its height (ASSUMED)
USB_HUB_PLATE = (-33.0, 33.0, 6.0, 114.0)   # x0, x1, y0, y1 of the bracket's roof plate, inside the rib cell
USB_HUB_PLATE_T = 3.0
USB_HUB_WALL = 3.0                    # the cradle: floor, back wall (-x) and end walls (+-y), 0.5 mm round the hub
USB_HUB_BOLTS = ((-29.0, 10.0), (29.0, 10.0), (-29.0, 110.0), (29.0, 110.0))   # 4x M3 through the roof, nuts inside
USB_HUB_TIES = (USB_HUB_Y0 + 4.0, USB_HUB_Y0 + 83.0)   # 2 cable ties round the hub and the floor, beside the ports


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
    """A right-angle USB-C plug in the camera's right end, cable going back: the head (PLUG_HEAD, an envelope round
    the makers' sizes) and 15 mm of cable. What each pod must leave room for. Camera frame."""
    L = DEPTH[0]
    out, tall, ahead, behind = PLUG_HEAD
    head = box(DEPTH_USB_X - behind, DEPTH_USB_X + ahead, -L / 2 - out, -L / 2, -tall / 2, tall / 2)
    x0, y0, z0 = plug_cable_start()
    return head + cyl_x(x0, DEPTH_USB_X - behind, y0, z0, PLUG_CABLE / 2)


def plug_cable_start():
    """Where the cable leaves the plug (camera frame): the start of the USB run to the hub."""
    return (DEPTH_USB_X - PLUG_HEAD[3] - 15.0, -DEPTH[0] / 2 - PLUG_HEAD[0] / 2, 0.0)


def depth_camera(side=1):
    return place_cam(depth_body(), corner_origin(side), side * CORNER_YAW, CORNER_TILT)


# ---------------------------------------------------------------- camera housing (the same in all four pods)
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
    # end stops along the bottom of the rounded ends, in the back 4 mm: the camera can't slide sideways. The one at
    # the USB end stops 1 mm past the camera, so the plug room's floor is clear for the plug
    r = DEPTH_END_R
    stops = box(-D, -D + 4, -L / 2 - 1, -L / 2 + r, -H / 2 - 0.3, -H / 2 + 4) + \
        box(-D, -D + 4, L / 2 - r, y1, -H / 2 - 0.3, -H / 2 + 4)
    s += stops - stadium_x(L + 0.6, H + 0.6, -D - 1, 1)
    s -= cyl_z(-DEPTH_TRIPOD, 0, TRIPOD_D / 2, -H / 2 - WALL - 1, -H / 2 + 1)        # 1/4-20 from below
    for yb, up in zip(RET_BOSS_Y, (1, -1)):                                          # the retainer's two bosses
        s += _retainer_boss(yb, up)
    for yb, up in zip(RET_BOSS_Y, (1, -1)):
        s -= _retainer_boss_cut(yb, up)
    return s


# ---------------------------------------------------------------- camera retainer (the same in all four pods)
# The camera goes in from behind, its face against the front lips, and the 1/4-20 from below holds it. With the lid
# open the front and corner cameras face up, so with that screw loose a camera would drop out of the open back. The
# retainer closes the back: a printed 3 mm plate RET_GAP behind the camera, screwed to two bosses on the housing (one
# on top, one underneath, diagonally apart), each with an M3 x 12 into a nut slid into the boss. Either the tripod
# screw or the retainer alone keeps the camera in its housing. A lug at the plate's USB end takes a cable tie round
# the USB cable just behind the plug, so a pull on the cable doesn't lever the plug in its port.
RET_T = 3.0                           # plate thickness
RET_GAP = 0.2                         # camera back to plate: all the camera can move backward
RET_BOSS = (9.0, 9.0, 8.0)            # a boss: along the camera's axis from the housing's back edge, wide, tall.
                                      # Its front face slopes at 45 deg, so it prints (face down) without support
RET_BOSS_Y = (-22.0, 22.0)            # top boss, bottom boss (camera y). The bottom one is clear of the 1/4-20's
                                      # head and the key that drives it (under the middle)
RET_HOLE_Z = 4.2                      # the screw's axis this far outside the housing's wall
RET_NUT_AT = 3.5                      # the nut slot starts this far into the boss from its back face
M3_NUT = (5.5, 2.4)                   # ISO 4032 M3 nut: across flats, thickness
RET_Y0 = -DEPTH[0] / 2 + 2.0          # the plate stops 2 mm short of the camera's USB end: the plug's head is there
RET_LUG = (12.0, 6.0, 12.0)           # cable tie lug: out of the plate's back, wide (from RET_Y0), tall
TIE_SLOT = (4.5, 2.0)                 # a slot through the lug for a 3.6 mm cable tie (along the camera's axis, wide)
RET_WINDOW = (28.0, 14.0)             # an opening in the plate's middle, so the camera's back still breathes


def _prism_xz(pts, y0, y1):
    """A prism from y0 to y1 whose section in the x-z plane is the polygon pts [(x, z), ...]."""
    face = Face(Wire.make_polygon([Vector(x, y0, z) for x, z in pts], close=True))
    return extrude(face, amount=y1 - y0, dir=(0, 1, 0))


def _retainer_boss(yb, up):
    """A boss on the housing's top (up +1) or bottom (-1) wall at its back edge, camera frame."""
    D, H = DEPTH[2], DEPTH[1]
    hh = H / 2 + WALL
    deep, wide, tall = RET_BOSS
    pts = [(-D - RET_GAP, hh - 0.5), (-D + deep + tall + 0.5, hh - 0.5), (-D + deep, hh + tall), (-D - RET_GAP, hh + tall)]
    pts = [(x, up * z) for x, z in pts]
    return _prism_xz(pts, yb - wide / 2, yb + wide / 2)


def _retainer_boss_cut(yb, up):
    """The M3 hole along the camera's axis through a boss, and the slot the nut slides into from outside."""
    D, H = DEPTH[2], DEPTH[1]
    hh = H / 2 + WALL
    deep, wide, tall = RET_BOSS
    zh = up * (hh + RET_HOLE_Z)
    af, t = M3_NUT
    corners = af / math.cos(math.radians(30))
    hole = cyl_x(-D - RET_GAP - 1, -D + deep + 0.5, yb, zh, POD_BOLT_D / 2)
    z_in, z_out = sorted((zh - up * (corners / 2 + 0.2), up * (hh + tall + 1)))
    slot = box(-D + RET_NUT_AT, -D + RET_NUT_AT + t + 0.3, yb - (af + 0.4) / 2, yb + (af + 0.4) / 2, z_in, z_out)
    return hole + slot


def _boss_pass(grow=1.0):
    """Room in the hood for the two bosses to pass through when the pod is pushed in from outside: a notch in the
    opening's top and bottom edge at each boss, grow mm clear, along the camera's axis. Camera frame. The flange covers
    it (POD_RIM)."""
    D, H = DEPTH[2], DEPTH[1]
    hh = H / 2 + WALL
    deep, wide, tall = RET_BOSS
    s = None
    for yb, up in zip(RET_BOSS_Y, (1, -1)):
        z0, z1 = sorted((0.0, up * (hh + tall + grow)))
        b = box(-D - grow, VISOR + grow, yb - wide / 2 - grow, yb + wide / 2 + grow, z0, z1)
        s = b if s is None else s + b
    return s


def retainer_screws_local():
    """The two retainer screws: (head end on the plate's back, axis into the boss), camera frame."""
    D, H = DEPTH[2], DEPTH[1]
    hh = H / 2 + WALL
    return [((-D - RET_GAP - RET_T, yb, up * (hh + RET_HOLE_Z)), (1.0, 0.0, 0.0))
            for yb, up in zip(RET_BOSS_Y, (1, -1))]


def _retainer_local():
    """The retainer in the camera frame: the plate over the camera's back and the housing's back edge, a tab up to
    each boss, the two M3 holes and the cable tie lug at the USB end."""
    L, H, D = DEPTH
    hh = H / 2 + WALL
    deep, wide, tall = RET_BOSS
    x0, x1 = -D - RET_GAP - RET_T, -D - RET_GAP
    y1 = _pocket_span()[1] + WALL
    s = box(x0, x1, RET_Y0, y1, -hh, hh)
    for yb, up in zip(RET_BOSS_Y, (1, -1)):
        z0, z1 = sorted((0.0, up * (hh + tall)))
        s += box(x0, x1, yb - wide / 2 - 1, yb + wide / 2 + 1, z0, z1)
    lx, lw, lt = RET_LUG
    sl, sw = TIE_SLOT
    lug = box(x0 - lx, x0 + 0.5, RET_Y0, RET_Y0 + lw, -lt / 2, lt / 2)
    lug -= box(x0 - lx + 3.0, x0 - lx + 3.0 + sl, RET_Y0 + 1.8, RET_Y0 + 1.8 + sw, -lt, lt)
    s += lug
    s -= box(x0 - 1, x1 + 1, -RET_WINDOW[0] / 2, RET_WINDOW[0] / 2, -RET_WINDOW[1] / 2, RET_WINDOW[1] / 2)
    for (_, y, z), _d in retainer_screws_local():
        s -= cyl_x(x0 - 1, x1 + 1, y, z, POD_BOLT_D / 2)
    return s


def retainer(name):
    """The camera retainer of a pod (name: front, left, right, rear), in the world."""
    return place_cam(_retainer_local(), *pod_poses()[name])


def retainer_screws(name):
    """The retainer's two screws in the world: (point on the plate's back face, axis into the boss)."""
    o, yaw, tilt = pod_poses()[name]
    return [(o + cam_vec(p, yaw, tilt), cam_vec(d, yaw, tilt)) for p, d in retainer_screws_local()]


def _pocket_local():
    L, H, D = DEPTH
    y0, y1 = _pocket_span()
    return box(-D - 1, VISOR + 1, y0, y1, -H / 2 - 0.3, H / 2 + 0.3)


def depth_view_local(depth=60.0):
    """What the depth camera's lenses see (field + FOV_MARGIN): from a strip round the lenses."""
    y0, y1 = min(DEPTH_LENS_Y) - LENS_R, max(DEPTH_LENS_Y) + LENS_R
    return Pos(0, (y0 + y1) / 2, 0) * frustum(y1 - y0, 2 * LENS_R, DEPTH_HFOV + FOV_MARGIN, DEPTH_VFOV + FOV_MARGIN,
                                              depth=depth, x0=-0.5)


# ---------------------------------------------------------------- camera pods (all four: one design)
# A pod is the camera housing and a small flange round it where it passes through the hood skin: 3 mm thick,
# following the skin, POD_RIM above and below the housing and POD_END past its ends. 4x M3 above and below the
# housing, square to the skin, with the nuts inside on a 3 mm pad. v6.1's first pods were larger only because of what
# they covered: the corner flanges wrapped the whole corner over v5.1's webcam opening, and the front pod reused the
# v4 stereo bar's 210 mm flange and back plate. The reprinted hood front sections fill both openings instead.
POD_RIM = 14.5                        # flange above and below the housing: room for the bolts and their washers
POD_END = 4.0                         # flange past the housing's end walls
POD_BOLT_Z = 9.0                      # bolt axes this far above and below the housing's walls: a nut driver inside
                                      # clears the housing, which rises toward its back (8 deg tilt)
POD_BOLT_IN = 10.0                    # and this far in from the housing's ends
POD_BOLT_D = 3.4                      # M3 clearance
PAD = 3.0                             # pad inside the skin under each flange: the skin alone (1.2 mm) is too thin to
                                      # clamp. The nuts sit on 4.2 mm with a flat inner face
END_FACE_IN = 6.0                     # end cameras' face this far inside the skin, as in the corners (CORNER_FACE_R)
END_TILT = 8.0                        # look 8 deg down, as the corners
REAR_SKIN_IN = -FRONT_X + SKIN        # inner face of the hood's rear wall (hood_RL probe: skin x -345.0..-343.8)
REAR_RIB_TO = -329.0                  # the middle rib reaches x -329.8 (probe), notched to here


def end_origin(end=1):
    """Camera face centre in the middle of the hood front (end +1) or of its rear wall (end -1)."""
    return Vector(end * (FRONT_X - END_FACE_IN), 0, CAM_Z)


def end_yaw(end=1):
    return 0.0 if end > 0 else 180.0


def end_camera(end=1):
    return place_cam(depth_body(), end_origin(end), end_yaw(end), END_TILT)


def pod_poses():
    """name -> (camera face centre, yaw, tilt) for the four pods."""
    return {"front": (end_origin(1), 0.0, END_TILT), "left": (corner_origin(1), CORNER_YAW, CORNER_TILT),
            "right": (corner_origin(-1), -CORNER_YAW, CORNER_TILT), "rear": (end_origin(-1), 180.0, END_TILT)}


def cam_vec(v, yaw, tilt):
    """A vector in a camera's frame, in the world (as place_cam turns shapes)."""
    return Vector(*v).rotate(Axis.Y, tilt).rotate(Axis.Z, yaw)


def outline_sdf(x, y):
    """Signed distance in plan from the body outline (690 x 490, corner R110), + outside: the skin's outer face."""
    qx, qy = abs(x) - (BL / 2 - BR), abs(y) - (BW / 2 - BR)
    return math.hypot(max(qx, 0.0), max(qy, 0.0)) + min(max(qx, qy), 0.0) - BR


def outline_normal(x, y):
    """Outward normal of the body outline nearest (x, y): radial on the corner arcs, square on the flat walls."""
    qx, qy = abs(x) - (BL / 2 - BR), abs(y) - (BW / 2 - BR)
    if qx > 0 and qy > 0:
        r = math.hypot(qx, qy)
        return Vector(math.copysign(qx / r, x), math.copysign(qy / r, y), 0)
    return Vector(math.copysign(1, x), 0, 0) if qx > qy else Vector(0, math.copysign(1, y), 0)


def to_skin(p, d):
    """Where the line p + t d (d pointing out of the hood) crosses the skin's outer face."""
    lo, hi = -100.0, 100.0
    for _ in range(50):
        mid = (lo + hi) / 2
        q = p + d * mid
        lo, hi = (lo, mid) if outline_sdf(q.X, q.Y) > 0 else (mid, hi)
    return p + d * ((lo + hi) / 2)


def _pod_extent():
    """Camera-frame y range and half height of a housing's outside."""
    y0, y1 = _pocket_span()
    return y0 - WALL, y1 + WALL, DEPTH[1] / 2 + WALL


def _flange_region(o, yaw, tilt):
    """The prism, along the camera's axis, that a pod's flange (outside the skin) and pad (inside it) fill."""
    y0, y1, hh = _pod_extent()
    return place_cam(box(-70, 40, y0 - POD_END, y1 + POD_END, -hh - POD_RIM, hh + POD_RIM), o, yaw, tilt)


def _skin_patch(r_in, r_out, o, yaw, tilt):
    """The band round the body outline from r_in to r_out (radius at the corners) inside a pod's flange region."""
    reg = _flange_region(o, yaw, tilt)
    bb = reg.bounding_box()
    return body_band(r_in, r_out, bb.min.Z - 1, bb.max.Z + 1) & reg


def pod_bolts(o, yaw, tilt):
    """4x M3 through a pod's flange, the skin and the pad (or the rear back plate): (point on the skin's outer face,
    outward normal). Above and below the housing, POD_BOLT_IN from its ends, each square to the skin where it passes."""
    y0, y1, hh = _pod_extent()
    ax = cam_vec((1, 0, 0), yaw, tilt)
    out = []
    for y in (y0 + POD_BOLT_IN, y1 - POD_BOLT_IN):
        for z in (-hh - POD_BOLT_Z, hh + POD_BOLT_Z):
            p = to_skin(o + cam_vec((0, y, z), yaw, tilt), ax)
            out.append((p, outline_normal(p.X, p.Y)))
    return out


def pod(o, yaw, tilt):
    """One printed part per camera: the housing, and a 3 mm flange on the outside of the skin round it."""
    flange = _skin_patch(BR, BR + WALL, o, yaw, tilt) - place_cam(_pocket_local(), o, yaw, tilt)
    s = flange + place_cam(_housing_local(), o, yaw, tilt)
    s -= place_cam(depth_view_local(), o, yaw, tilt)
    lim = BUMPER_X - 1 - FRONT_X                # keep it 1 mm behind the bumper line (and as far out at the side)
    s &= box(-BL, FRONT_X + lim, -BW / 2 - lim, BW / 2 + lim, 0, 1000)
    # nothing in front of the visor's front edge (the 8 deg tilt brings a corner of the flange 1.2 mm past it), so
    # the pod prints face down, on the visor (make_files_v6.py)
    s &= place_cam(box(-200, VISOR, -200, 200, -200, 200), o, yaw, tilt)
    for p, n in pod_bolts(o, yaw, tilt):
        s -= Solid.make_cylinder(POD_BOLT_D / 2, 10, plane=Plane(origin=p - n * 2, z_dir=n))
    return s


def pod_pad(o, yaw, tilt):
    """PAD mm inside the skin under a pod's flange. It overlaps the skin by 0.6 mm, so the union is one solid."""
    return _skin_patch(BR - SKIN - PAD, BR - SKIN + 0.6, o, yaw, tilt)


def pod_cut(o, yaw, tilt):
    """What comes out of the hood for a pod: room for the housing (1 mm clear all round) and the retainer's two
    bosses to pass through, the camera's view, and the four M3 holes."""
    cut = place_cam(_housing_box(1.0) + _boss_pass(1.0), o, yaw, tilt) + place_cam(depth_view_local(), o, yaw, tilt)
    for p, n in pod_bolts(o, yaw, tilt):
        cut += Solid.make_cylinder(POD_BOLT_D / 2, 12, plane=Plane(origin=p - n * 8, z_dir=n))
    return cut


def pod_pose_of(part):
    """The pose of the pod a part name belongs to (end_pod_front, corner_pod_left, camera_retainer_left, ...),
    or None."""
    for key, pre in (("front", "end_pod_front"), ("rear", "end_pod_rear"), ("left", "corner_pod_left"),
                     ("right", "corner_pod_right"), ("front", "camera_retainer_front"),
                     ("rear", "camera_retainer_rear"), ("left", "camera_retainer_left"),
                     ("right", "camera_retainer_right")):
        if part.startswith(pre):
            return pod_poses()[key]
    return None


def corner_pod(side=1):
    return pod(*pod_poses()["left" if side > 0 else "right"])


def end_pod(end=1):
    return pod(*pod_poses()["front" if end > 0 else "rear"])


def usb_plug(name):
    """The right-angle USB-C plug in a pod (name: front, left, right, rear), in the world."""
    return place_cam(depth_plug(), *pod_poses()[name])


def _wedge(side, a0, a1, z0, z1):
    """The part of a front corner between angles a0 and a1 (deg, from straight ahead round to the side)."""
    pts = [Vector(CX, side * CY, z0)] + [Vector(CX + 400 * math.cos(math.radians(a)),
                                                side * (CY + 400 * math.sin(math.radians(a))), z0) for a in (a0, a1)]
    return extrude(Face(Wire.make_polygon(pts, close=True)), amount=z1 - z0, dir=(0, 0, 1))


def hood_front_fill(side=1):
    """The v5.1 openings that hood_FL / hood_FR no longer use, filled in the reprint (hood_FL probe):
    - the webcam opening in the corner (23..67 deg round it, z 422..478), its 2.8 mm pad (r 106..110, 20..70 deg,
      z 418..487) and three small holes beside it (at 18, 45 and 72 deg);
    - this half of the v4 stereo bar's opening in the hood front (y 0..97.5, z 424..476.5) and its two M4 holes
      (y 101, z 435 and 465), in a 4 mm frame."""
    fill = body_band(BR - SKIN, BR, 416, 490) & _wedge(side, 12, 78, 416, 490)
    fill += body_band(BR - SKIN - 2.8, BR, 418, 487) & _wedge(side, 20, 70, 418, 487)
    y0, y1 = sorted((0.0, side * 99.5))
    fill += box(FRONT_X - SKIN, FRONT_X, y0, y1, 421, 479.5)
    for dz in (-15.0, 15.0):
        fill += cyl_x(FRONT_X - 4.2, FRONT_X, side * 101.0, CAM_Z + dz, 2.6)
    return fill


def _half(side):
    y0, y1 = (0, BW) if side > 0 else (-BW, 0)
    return box(-BL, BL, y0, y1, 0, 1000)


def hood_front_add(side=1):
    """What goes onto hood_FL / hood_FR before the cuts: the old openings filled, the corner pod's pad and this half of
    the front pod's pad."""
    poses = pod_poses()
    return hood_front_fill(side) + pod_pad(*poses["left" if side > 0 else "right"]) + \
        (pod_pad(*poses["front"]) & _half(side))


def hood_front_cut(side=1):
    """What comes out of hood_FL / hood_FR: the corner pod's opening and holes, and the front pod's."""
    poses = pod_poses()
    return pod_cut(*poses["left" if side > 0 else "right"]) + pod_cut(*poses["front"])


def rear_back_plate():
    """hood_rear_back_plate: a 3 mm printed frame inside the rear wall, the flange's outline (the wall is the bare
    1.2 mm skin, and the rear sections can be cut from v5.1 prints, so the pad is a separate part). It takes the four
    M3 nuts, is the template for cutting the opening, and spans the seam, so its bolts tie hood_RL and hood_RR together
    where their rib is notched."""
    o, yaw, tilt = pod_poses()["rear"]
    return _skin_patch(BR - SKIN - PAD, BR - SKIN, o, yaw, tilt) - pod_cut(o, yaw, tilt)


def hood_rear_cut():
    """What comes out of hood_RL / hood_RR: the rear pod's opening and holes, and a notch in the rib that joins the two
    halves down the middle (y 0..+-3, 15 mm deep) as tall as the back plate."""
    o, yaw, tilt = pod_poses()["rear"]
    bb = rear_back_plate().bounding_box()
    return pod_cut(o, yaw, tilt) + box(REAR_SKIN_IN, REAR_RIB_TO, -3.5, 3.5, bb.min.Z - 0.5, bb.max.Z + 0.5)


# ---------------------------------------------------------------- Jetson AGX Xavier developer kit (v6.1)
def _face_box(x_face, outward, y0, c, zc, w, h, depth=14.0, proud=1.0):
    """A connector on a face at x = x_face (outward +1 or -1): `depth` into the kit, `proud` out of it."""
    xa, xb = sorted((x_face - outward * depth, x_face + outward * proud))
    return box(xa, xb, y0 + c - w / 2, y0 + c + w / 2, zc - h / 2, zc + h / 2)


def jetson_agx_xavier():
    """NVIDIA Jetson AGX Xavier developer kit: the carrier board's housing, the module's heatsink over it with fins
    along x (ASSUMED) and the fan in the middle of the top, the connectors on the rear (+x) and front (-x) faces."""
    x0, y0, z0 = AGX_X0, AGX_Y0, AGX_Z0
    lx, ly, lz = AGX
    zb, top = z0 + AGX_BASE_H, z0 + lz
    j = box(x0, x0 + lx, y0, y0 + ly, z0, zb)                              # carrier housing
    hs = box(x0, x0 + lx, y0, y0 + ly, zb, top)                            # heatsink
    for k in range(14):                                                    # fins along x
        yf = y0 + 5.5 + k * (ly - 11.0) / 13
        hs -= box(x0 - 1, x0 + lx + 1, yf - 1.6, yf + 1.6, zb + 8.0, top + 1)
    fc = (x0 + lx / 2, y0 + ly / 2)
    hs -= cyl_z(*fc, AGX_FAN_D / 2, top - 14.0, top + 1)                   # fan in its opening
    hs += cyl_z(*fc, AGX_FAN_D / 2 - 1.5, top - 14.0, top - 4.0) - cyl_z(*fc, 12.0, top - 5.0, top - 3.0)
    j += hs
    for _, c, zc, w, h in AGX_IO_REAR:
        j += _face_box(x0 + lx, 1, y0, c, z0 + zc, w, h)
    for _, c, zc, w, h in AGX_IO_FRONT:
        j += _face_box(x0, -1, y0, c, z0 + zc, w, h)
    return j


def agx_io(face="rear"):
    """(name, centre point on the face) of each connector, for the plug and cable checks."""
    rows = AGX_IO_REAR if face == "rear" else AGX_IO_FRONT
    xf = AGX_X0 + AGX[0] if face == "rear" else AGX_X0
    return [(n, (xf, AGX_Y0 + c, AGX_Z0 + zc), w, h) for n, c, zc, w, h in rows]


def agx_tray():
    """Printed tray for the AGX: a 5 mm base on the bay floor, an L post at each corner 0.5 mm clear of the kit, 4x M5
    through the floor in the end margins (nylon nuts underneath), and for each strap a slot at both of the kit's
    plain faces and a 2 mm groove under the base between them: the strap goes over the kit, down both faces and
    under the base, so it holds the kit to the tray."""
    lx, ly, _ = AGX
    x0, y0, z0 = AGX_X0, AGX_Y0, 153.1
    e, c, w = AGX_TRAY_END, 0.5, 2.5
    zt = z0 + AGX_TRAY_T
    t = box(x0 - e, x0 + lx + e, y0 - c - w, y0 + ly + c + w, z0, zt)
    for sx in (-1, 1):                                                       # posts: an L at each corner
        xo = (x0 - c - w, x0 - c) if sx < 0 else (x0 + lx + c, x0 + lx + c + w)        # outside the x face
        xa = (x0 - c - w, x0 + 5.0) if sx < 0 else (x0 + lx - 5.0, x0 + lx + c + w)    # 5 mm along the y face
        for sy in (-1, 1):
            yo = (y0 - c - w, y0 - c) if sy < 0 else (y0 + ly + c, y0 + ly + c + w)
            ya = (y0 - c - w, y0 + 5.0) if sy < 0 else (y0 + ly - 5.0, y0 + ly + c + w)
            t += box(*xo, *ya, zt, zt + AGX_POST_H) + box(*xa, *yo, zt, zt + AGX_POST_H)
    for xs in AGX_STRAPS:
        xa, xb = x0 + xs - 11.0, x0 + xs + 11.0
        t -= box(xa, xb, y0 - c - w - 1, y0 + ly + c + w + 1, z0 - 1, z0 + 2.0)   # groove under the base
        for ya, yb in ((y0 - 2.0, y0 + 1.0), (y0 + ly - 1.0, y0 + ly + 2.0)):       # slots at the two faces
            t -= box(xa, xb, ya, yb, z0 - 1, zt + 1)
    for xs in (x0 - e / 2, x0 + lx + e / 2):
        for ys in (y0 + 35.0, y0 + ly - 35.0):
            t -= cyl_z(xs, ys, 2.75, z0 - 1, zt + 1)                            # M5
    return t


def usb_hub():
    """Powered 4-port USB 3.0 hub, lying on its base in the cradle: the 4 USB-A on its +x side, a switch by each port
    on the top, the upstream port and the 5 V jack on the -y end (all ASSUMED; check yours)."""
    lx, ly, lz = USB_HUB
    x0, y0, z0 = USB_HUB_X0, USB_HUB_Y0, USB_HUB_Z0
    z1, zm = z0 + lz, USB_HUB_PORT_Z
    h = box(x0, x0 + lx, y0, y0 + ly, z0, z1)
    for yc in USB_HUB_PORTS:
        h -= box(x0 + lx - 9.0, x0 + lx + 1, y0 + yc - 6.25, y0 + yc + 6.25, zm - 2.6, zm + 2.6)   # USB-A socket
        h += box(x0 + lx - 16.0, x0 + lx - 10.0, y0 + yc - 3.0, y0 + yc + 3.0, z1, z1 + 1.5)       # its switch
    h -= box(x0 + 10.0, x0 + 19.0, y0 - 1, y0 + 7.0, zm - 1.65, zm + 1.65)                         # upstream
    h -= cyl_y(x0 + 30.0, zm, 3.2, y0 - 1, y0 + 9.0)                                              # 5 V jack
    return h


def hub_bracket():
    """Printed hanger for the hub: a plate bolted under the hood roof (4x M3 through the 1.2 mm skin, a washer and a
    dab of silicone outside, a nut inside; drill the roof through the plate's holes) and a cradle hanging from it,
    the floor, the back wall and the two end walls round the hub, open on the ports' side. A window in the -y end
    wall for the upstream cable and the 5 V plug. Two cable ties keep it in: each goes through a slot in the back
    wall just over the hub, over the hub, down its port side and under the floor."""
    zt, zp = ROOF_Z, ROOF_Z - USB_HUB_PLATE_T
    xa, xb, ya, yb = USB_HUB_PLATE
    lx, ly, lz = USB_HUB
    x0, y0, z0 = USB_HUB_X0, USB_HUB_Y0, USB_HUB_Z0
    c, w = 0.5, USB_HUB_WALL
    zf = z0 - w                                                              # under the floor
    b = box(xa, xb, ya, yb, zp, zt)
    b += box(x0 - c - w, x0 + lx, y0 - c - w, y0 + ly + c + w, zf, z0)        # floor
    b += box(x0 - c - w, x0 - c, y0 - c - w, y0 + ly + c + w, zf, zp)        # back wall
    for ya_, yb_ in ((y0 - c - w, y0 - c), (y0 + ly + c, y0 + ly + c + w)):  # end walls
        b += box(x0 - c - w, x0 + lx, ya_, yb_, zf, zp)
    b -= box(x0 + 4.0, x0 + 36.0, y0 - c - w - 1, y0 - c + 1, z0 + 2.0, z0 + lz - 2.0)    # the -y window
    for ty in USB_HUB_TIES:  # a slot through the back wall just over the hub, for each tie: up the back wall's outside,
        # through the slot, over the hub, down its port side, under the floor
        b -= box(x0 - c - w - 1, x0 - c + 1, ty - 2.25, ty + 2.25, z0 + lz + 0.5, z0 + lz + 3.0)
    for x, y in USB_HUB_BOLTS:
        b -= cyl_z(x, y, 1.7, zp - 1, zt + 1)
    return b


def hub_ports():
    """(port, its centre on the hub) for the cable runs: the four USB-A on the +x side, the upstream port, the 5 V jack."""
    lx, _, _ = USB_HUB
    x0, y0, zm = USB_HUB_X0, USB_HUB_Y0, USB_HUB_PORT_Z
    out = [(f"usb_a_{k + 1}", (x0 + lx, y0 + yc, zm)) for k, yc in enumerate(USB_HUB_PORTS)]
    return out + [("upstream", (x0 + 14.5, y0, zm)), ("power", (x0 + 30.0, y0, zm))]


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
                  ("corner_pod_right", corner_pod(-1)), ("hood front add L", hood_front_add(1)),
                  ("hood front cut L", hood_front_cut(1)), ("hood rear cut", hood_rear_cut()),
                  ("rear back plate", rear_back_plate()), ("usb plug left", usb_plug("left")),
                  ("depth_cam_front", end_camera(1)), ("depth_cam_rear", end_camera(-1)),
                  ("jetson", jetson_agx_xavier()), ("agx_tray", agx_tray()),
                  ("usb_hub", usb_hub()), ("hub_bracket", hub_bracket()), ("gobilda_5203_left", gobilda_5203(1)),
                  ("gobilda_5203_right", gobilda_5203(-1)), ("motor_mount_left", motor_mount(1)),
                  ("sonic_hub_left", sonic_hub(1)), ("hyper_hub_left", hyper_hub(1)), ("hub_screw", hub_screws(1)[0]),
                  ("roboclaw", roboclaw()), ("vclamp", vclamp()), ("ddr", ddr_120c_12()), ("ddr_tray", ddr_tray())):
        bb = s.bounding_box()
        print(f"{nm:20s} vol {s.volume / 1000:7.1f} cm3  x {bb.min.X:7.1f}..{bb.max.X:7.1f}  y {bb.min.Y:7.1f}..{bb.max.Y:7.1f}"
              f"  z {bb.min.Z:6.1f}..{bb.max.Z:6.1f}  solids {len(s.solids())}")
    for nm, (o, yaw, tilt) in pod_poses().items():
        print(nm, [(round(p.X, 1), round(p.Y, 1), round(p.Z, 1), round(n.X, 2), round(n.Y, 2))
                   for p, n in pod_bolts(o, yaw, tilt)])
