"""Repairs to v6.1 parts that stay: each one is a fault found in the v6.2 review (research/audit.md, chassis_parts.md).

    apply(p)   p = {name: solid}, changed in place
"""
import math
import os
import sys

from build123d import Axis, Plane, Polyline, Pos, RegularPolygon, extrude, make_face

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "..", "rover_v5", "cad")]
import bay_v6_2  # noqa: E402
import design_v5 as V5  # noqa: E402
from drive_v6_2 import box, cyl_y, hex_y, mirror_y  # noqa: E402

FLOOR_TOP, SHEET = 153.1, 4.0
TOTE = (473.0, 349.0, 235.0)          # CleverMade 32 L crate, listed size. MEASURE YOURS, then print the guides
DECK_Z = 262.0


def cyl_z(x, y, r, z0, z1):
    return V5.cyl_z(x, y, r, z0, z1)


def cyl_x(x0, x1, y, z, r):
    return V5.cyl_x(x0, x1, y, z, r)


# ---------------------------------------------------------------- A1: deck posts that can be bolted down
POST_Y = (126.0, 170.0)               # both foot screws and both top screws, clear of the column between them


def deck_post(x):
    """20 wide, like the beam. v6.1's gusset stood over its own screw holes; here the column is between the screws, so a hex key
    has 72 mm of open height over each foot screw and under each top screw."""
    z0, z1 = FLOOR_TOP, 242.0
    c = sum(POST_Y) / 2
    s = box(x - 10, x + 10, c - 32, c + 32, z0, z0 + 7) + box(x - 10, x + 10, c - 32, c + 32, z1 - 7.5, z1)
    s += box(x - 10, x + 10, c - 13, c + 13, z0, z1)
    for y in POST_Y:
        s -= cyl_z(x, y, 2.75, z0 - 1, z0 + 10) + cyl_z(x, y, 2.75, z1 - 9, z1 + 1)
    return s


# ---------------------------------------------------------------- corner posts: beams 1 and 4 end 35 mm short of the side rails
CP_FEET = (168.0, 186.0)              # x of the two foot screws, front left. y is the side rail's slot
CP_TOP = (127.0, 141.0)               # y of the two screws up into the beam
RAIL_Y = 224.5


def corner_post():
    """Front left. A leaning leg 20 mm wide from the side rail to the end of beam 4, printed on its side so every layer runs the
    whole way. It takes the place of v6.1's shock tower, whose shock is gone."""
    z0, z1 = FLOOR_TOP, 242.0
    pts = [(239, z0), (239, z0 + 14), (183, z1 - 4), (183, z1), (149, z1), (149, z1 - 12), (209, z0 + 9), (209, z0)]
    leg = extrude(Plane.YZ * make_face(Polyline(*pts, close=True).edges()), amount=20).translate((200, 0, 0))
    s = leg + box(200, 220, 117, 183, z1 - 8, z1) + box(158, 220, 209, 239, z0, z0 + 7)
    for x in CP_FEET:
        s -= cyl_z(x, RAIL_Y, 2.75, z0 - 1, z0 + 20)
    for y in CP_TOP:
        s -= cyl_z(210, y, 2.75, z1 - 10, z1 + 1)
    return s


# ---------------------------------------------------------------- A5: the front floor panels, in two
SPLIT_X = 204.0
SEAM_Y = (30.0, 100.0, 170.0)         # M4 x 16 through the two ribs


def split_floor(f):
    """Two pieces that fit a 256 bed, bolted through a pair of ribs under the sheet. Left side."""
    b = f.bounding_box()
    rib = box(SPLIT_X - 3, SPLIT_X + 3, 3.0, 206.0, 136.0, FLOOR_TOP - SHEET + 0.5)
    f = f + rib
    for y in SEAM_Y:
        f -= cyl_x(SPLIT_X - 4, SPLIT_X + 4, y, 141.5, 2.25)
        f -= box(SPLIT_X - 12, SPLIT_X - 3, y - 6, y + 6, 135, FLOOR_TOP - SHEET)      # room for head and nut
        f -= box(SPLIT_X + 3, SPLIT_X + 12, y - 6, y + 6, 135, FLOOR_TOP - SHEET)
    a = f & box(b.min.X - 1, SPLIT_X, b.min.Y - 1, b.max.Y + 1, 100, 200)
    c = f & box(SPLIT_X, b.max.X + 1, b.min.Y - 1, b.max.Y + 1, 100, 200)
    return a, c


def biggest(s):
    """Booleans can leave a sliver: keep the part itself."""
    v = sorted(s.solids(), key=lambda k: -k.volume)
    return v[0]


# ---------------------------------------------------------------- A6: a charge socket that comes out
SOCK = (75.0, 225.0)                  # y, z, under the rain hood


def charge_panel(p):
    y, z = SOCK
    win = (y - 16, y + 16, z - 19, z + 19)
    hood = p["inlet_rain_hood"]
    hood = hood + hood.translate((2, 0, 0))                       # B6: it floated 2 mm off the wall
    p["inlet_rain_hood"] = biggest(hood - box(-353, -344, *win))
    p["tub_RL"] = biggest(p["tub_RL"] - box(-346, -335, *win))
    pl = box(-341, -338, y - 27, y + 27, z - 23, z + 23)
    pl -= cyl_x(-342, -337, y, z, 12.1)
    for dy, dz in ((-9.5, 12.0), (9.5, -12.0)):                   # D-size panel pattern, 19 x 24
        pl -= cyl_x(-342, -337, y + dy, z + dz, 1.65)
    for dy in (-20, 20):
        pl -= cyl_x(-342, -337, y + dy, z, 1.7)
    p["charge_socket_plate"] = pl
    s = box(-343, -341, y - 13, y + 13, z - 15.5, z + 15.5) + cyl_x(-342, -311, y, z, 11.9)
    p["charge_socket"] = s - cyl_x(-344, -320, y, z, 8.5)


# ---------------------------------------------------------------- tote guides: two screws each, sized from TOTE
def tote_guide(sx, sy):
    """Corner stop on the outer face of deck beam 1 or 4. Two M5 so it cannot turn (v6.1's had one)."""
    hx, hy = TOTE[0] / 2 + 1.5, TOTE[1] / 2 + 1.5
    s = box(220, 225, 140, 180, 243, 261)                         # on the beam's face
    s += box(220, hx + 5, 146, hy + 5, 255, 261)                  # arm, under the crate's floor
    s += box(hx, hx + 5, 140, hy + 5, 243, 300)                   # end stop
    s += box(204, hx + 5, hy, hy + 5, 262.2, 300)                 # side stop
    s += box(220.2, hx + 5, hy, hy + 5, 243, 262.5)
    for y in (149.0, 171.0):
        s -= cyl_x(219, 226, y, 252, 2.75)
        s -= box(hx - 1, hx + 6, y - 5, y + 5, 247, 257)          # key access through the end stop
    if sx < 0:
        s = s.rotate(Axis.Z, 180)
        s = mirror_y(s)
    return s if sy > 0 else mirror_y(s)


def apply(p):
    # A1 deck posts, and floor holes for them
    for n, x in (("mid", -130.0), ("front", 60.0)):
        p[f"deck_post_{n}_left"] = deck_post(x)
        p[f"deck_post_{n}_right"] = mirror_y(deck_post(x))
    holes = [(x, y) for x in (-130.0, 60.0) for y in POST_Y]
    for k in [k for k in p if k.startswith("shock_tower_")]:
        del p[k]
    cp = corner_post()
    p["corner_post_front_left"], p["corner_post_front_right"] = cp, mirror_y(cp)
    p["corner_post_rear_right"] = cp.rotate(Axis.Z, 180)
    p["corner_post_rear_left"] = mirror_y(p["corner_post_rear_right"])
    for n in ("RL", "CL", "FL"):
        f = p[f"floor_{n}"]
        bb = f.bounding_box()
        for x, y in holes:                                        # solid down to the rail under each post, then its holes
            if bb.min.X - 3 < x < bb.max.X + 3:
                f += box(max(x - 10, bb.min.X), min(x + 10, bb.max.X), y - 10, y + 10, FLOOR_TOP - SHEET, FLOOR_TOP - 0.5)
        for x, y in holes:
            if bb.min.X - 3 < x < bb.max.X + 3:
                f -= cyl_z(x, y, 2.75, 148, 154)
        for x, y in bay_v6_2.FLOOR_SCREWS + bay_v6_2.BACK_SCREWS:                        # room for the nuts below
            f -= cyl_z(x, y, 9.0, 130, FLOOR_TOP - SHEET)
        sg = {"FL": 1, "RL": -1}.get(n)
        if sg:                                                    # solid under a corner post; the shock tower's old holes go
            f += box(*sorted((sg * 140.0, sg * 231.0)), 214.5, 234.5, FLOOR_TOP - SHEET, FLOOR_TOP)
            for x in CP_FEET:
                f -= cyl_z(sg * x, RAIL_Y, 2.75, 148, 154)
        if n == "CL":                                             # room for the short rail of the rear arm and its brackets
            f -= box(-122, 52, 134.5, 155.5, 130, FLOOR_TOP - SHEET) + box(-122, -98, 114, 176, 130, FLOOR_TOP - SHEET)
            f -= box(28, 61, 114, 176, 130, FLOOR_TOP - SHEET)
        if n == "FL":                                             # room for the front axle's guide plate
            f -= box(281, 296, -1, 34, 130, FLOOR_TOP - SHEET)
            f -= box(93, 168, 201, 214.5, 130, FLOOR_TOP - SHEET)        # and for the axle stop
        for x, y in bay_v6_2.FLOOR_HOLES:                         # plywood board and battery strips
            if bb.min.X - 3 < x < bb.max.X + 3:
                f -= cyl_z(x, y, 2.75, 148, 154)
        if n == "RL":                                             # B5: the old shock opening, beside the wheel
            fill = box(-229, -163, 149, 201, FLOOR_TOP - SHEET, FLOOR_TOP)
            f = f + fill
            for x, y in ((-228.0, 152.0), (-150.0, 152.0)):
                f -= cyl_z(x, y, 2.75, 148, 154)
        p[f"floor_{n}"] = biggest(f)
    # right side floors are the left ones mirrored in v6.1 too; holes that differ are listed in the audit as unused
    p["floor_RR"], p["floor_CR"] = mirror_y(p["floor_RL"]), mirror_y(p["floor_CL"])
    a, c = split_floor(p.pop("floor_FL"))
    p.pop("floor_FR")
    p["floor_FL1"], p["floor_FL2"] = biggest(a), biggest(c)
    p["floor_FR1"], p["floor_FR2"] = mirror_y(p["floor_FL1"]), mirror_y(p["floor_FL2"])
    # two corner brackets past the ends of the side rails
    for n in ("bracket_13", "bracket_15"):
        p.pop(n)
    # B4 four open holes in the hood roof, over the electronics
    for n in ("hood_RL", "hood_RR"):
        for x in (-273.0, -217.0):
            for y in (15.0, 79.0):
                yy = y if n.endswith("L") else -y
                p[n] = p[n] + cyl_z(x, yy, 2.4, 548.2, 551.9)
        p[n] = biggest(p[n])
    charge_panel(p)
    # tote and its guides
    for n in [k for k in p if k.startswith("tote_")]:
        p.pop(n)
    x, y, z = TOTE
    t = box(-x / 2, x / 2, -y / 2, y / 2, DECK_Z, DECK_Z + z) - box(-x / 2 + 3, x / 2 - 3, -y / 2 + 3, y / 2 - 3, DECK_Z + 3, DECK_Z + z + 1)
    p["tote_crate"] = t
    for nm, sx, sy in (("FL", 1, 1), ("FR", 1, -1), ("RL", -1, 1), ("RR", -1, -1)):
        p[f"tote_guide_{nm}"] = tote_guide(sx, sy)
    return p


# kept for make-your-own parts
def hexagon(af, h):
    return extrude(RegularPolygon(af / math.sqrt(3), 6), amount=h)


def at(x, y, z, s):
    return Pos(x, y, z) * s
