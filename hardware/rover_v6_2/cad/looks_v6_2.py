"""What the bought parts really look like: the boxes of the model drawn as the parts on the makers' pages.

    python cad/looks_v6_2.py            after assemble_v6_2.py; writes WORK/looks/<part>@<k>.brep and looks.json

The model's checks (overlaps, travel, lid) use a plain solid per part, as big as the maker says. Here each of those gets
its terminals, fins, plugs and colours, for the 3D page, the pictures and the STEP file. Every look has to stay inside
its plain solid's box (+0.6 mm), so a clearance that was checked stays true; a wire or plug that sticks out of it is
listed in OUTSIDE. Sizes are the makers'; where a screw or chip sits is read off their photos, about +-2 mm.

Photos used: AndyMark am-4189, Pololu 3683 (RoboClaw), Bioenno BLF-1220AS, Waveshare 27837, AutomationDirect 784-4C-SKT-1
and GCX3131, Fisheries Supply 5025, Walmart CleverMade 32 L. The rest from the makers' drawings and from memory of the part.
"""
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "..", "rover_v5", "cad")]
from build123d import (Align, Axis, Box, Circle, Compound, Cone, Cylinder, FontStyle, Plane, Pos, RectangleRounded, RegularPolygon, Sphere, Text,  # noqa: E402
                       Torus, Vector, extrude, mirror)

import bay_v6_2 as B  # noqa: E402
import drive_v6_2 as D  # noqa: E402
import front_v6_2 as F  # noqa: E402

WORK = os.environ.get("ROVER_V6_2_WORK", os.path.expanduser("~/rover_v6_2_work"))
BLACK, DARK, GREY, SILVER, STEEL, BRASS, GOLD = "#1c1e21", "#2e3236", "#8f959b", "#c9cdd2", "#aab0b6", "#c9a54b", "#d6b24a"
WHITE, RED, GREEN, BLUE, PCB_B, PCB_G, PCB_R = "#f1f1ee", "#c62f26", "#3c9a4d", "#2c5fb3", "#1f4e9c", "#1f5b39", "#b3261e"
FUSE = {3: "#8a5bb0", 5: "#cfa66b", 7.5: "#8a5a34", 10: "#d23b30", 15: "#3f86d6", 20: "#e8c93a", 30: "#57a65a"}
OUTSIDE = {}


def box(x0, x1, y0, y1, z0, z1):
    return Pos((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2) * Box(x1 - x0, y1 - y0, z1 - z0)


def rbox(x0, x1, y0, y1, z0, z1, r=2.0):
    return Pos((x0 + x1) / 2, (y0 + y1) / 2, z0) * extrude(RectangleRounded(x1 - x0, y1 - y0, r), amount=z1 - z0)


def cz(x, y, r, z0, z1):
    return Pos(x, y, (z0 + z1) / 2) * Cylinder(r, z1 - z0)


def cx(y, z, r, x0, x1):
    return Pos((x0 + x1) / 2, y, z) * Cylinder(r, x1 - x0).rotate(Axis.Y, 90)


def cy(x, z, r, y0, y1):
    return Pos(x, (y0 + y1) / 2, z) * Cylinder(r, y1 - y0).rotate(Axis.X, -90)


def words(t, size, x, y, z, turn=0.0, h=0.25, bold=True):
    """Raised letters on a flat top, centred on x, y."""
    f = Text(t, font_size=size, font="Arial", font_style=FontStyle.BOLD if bold else FontStyle.REGULAR, align=(Align.CENTER, Align.CENTER))
    return Pos(x, y, z) * extrude(f, amount=h).rotate(Axis.Z, turn)


def screw(x, y, z, r=3.2, h=2.2):
    """Slotted screw head, top at z + h."""
    return cz(x, y, r, z, z + h) - box(x - r, x + r, y - 0.45, y + 0.45, z + h - 0.9, z + h + 1)


def many(shapes):
    s = [q for q in shapes]
    return Compound(children=[q for q in s]) if len(s) > 1 else s[0]


# ---------------------------------------------------------------- on the plywood board: local corner at 0, 0, 0
def fuse_block(q):
    """Blue Sea 5025 with its clear cover: six fuses in two rows of three, ground bar down one side, plus stud at one end."""
    lx, ly, h = q
    amp = [15, 10, 7.5, 3, 3, 10]                                             # C1 to C6 as used here
    a = [(rbox(0, lx, 0, ly, 0, 12, 4), BLACK), (rbox(4, lx - 4, 22, ly - 3, 12, 15, 3), DARK)]
    f, t, n = [], [], []
    for k in range(6):
        x, y = 30 + 31 * (k % 3), 42 if k < 3 else 64
        a.append((box(x - 9.5, x + 9.5, y - 2.6, y + 2.6, 15, 27), FUSE[amp[k]]))
        a.append((words(f"{amp[k]:g}", 4.2, x, y, 27, 0, .2), WHITE))
        t.append(screw(x, 30 if k < 3 else 76, 15))
        f.append(box(x - 13, x + 13, y - 4.2, y + 4.2, 15, 18))
    for k in range(6):
        n.append(screw(22 + 16 * k, 10, 13.5))
    a += [(many(f), DARK), (many(t + n), SILVER), (box(12, lx - 10, 5, 15, 12, 13.5), BRASS)]
    a += [(many([cz(10, 53, 5, 15, 17), cz(10, 53, 2.4, 17, 29)]), BRASS), (cz(10, 53, 4.4, 17.2, 20.5), SILVER)]
    cover = rbox(5, lx - 5, 23, ly - 4, 15, h, 4) - rbox(6.5, lx - 6.5, 24.5, ly - 5.5, 14, h - 1.5, 3)
    return a + [(cover, "#dfeef2", .28)]


def motor_controller(q):
    """RoboClaw 2x15A: red board, finned heatsink set across it, six screw terminals, capacitors, pin headers, micro USB."""
    lx, ly, h = q
    a = [(rbox(0, lx, 0, ly, 4, 5.6, 2) - many([cz(x, y, 1.6, 3, 7) for x in (3.5, lx - 3.5) for y in (3.5, ly - 3.5)]), PCB_R)]
    a += [(many([cz(x, y, 2.6, 0, 4) for x in (3.5, lx - 3.5) for y in (3.5, ly - 3.5)]), BRASS)]
    tb = box(1.5, 10.5, 4.5, ly - 4.5, 5.6, 16)
    for k in range(6):
        tb -= cz(6, 9.2 + 6.7 * k, 2.3, 14, 17) + box(0, 4, 7.2 + 6.7 * k, 11.2 + 6.7 * k, 7, 11.5)
    a += [(tb, BLACK), (many([screw(6, 9.2 + 6.7 * k, 12.6, 2.1, 1.6) for k in range(6)]), SILVER)]
    for y in (8, 18, 34, 44):
        a += [(cz(17.5, y, 4.0, 5.6, 17), DARK), (cz(17.5, y, 3.6, 17, 17.3), SILVER)]
    fins = box(24, 54, 3, ly - 3, 5.6, 8.5)
    for k in range(8):
        fins += box(24.4 + 4.0 * k, 25.8 + 4.0 * k, 3, ly - 3, 8, h)
    a.append((fins, SILVER))
    pins, base = [], []
    for k in range(10):
        for j in range(3):
            pins.append(box(57.2 + 2.54 * j, 57.8 + 2.54 * j, 11.2 + 2.54 * k, 11.8 + 2.54 * k, 5.6, 14.3))
    base.append(box(56.2, 63.9, 10, 35.4, 5.6, 8.1))
    for k in range(2):
        for j in range(4):
            pins.append(box(67.2, 67.8, 12 + 2.54 * j + 13 * k, 12.6 + 2.54 * j + 13 * k, 5.6, 14.3))
        base.append(box(66.2, 68.8, 11 + 13 * k, 21.2 + 13 * k, 5.6, 8.1))
    a += [(many(base), BLACK), (many(pins), GOLD), (box(lx - 5.5, lx + .4, 40, 47.5, 5.6, 8.4), SILVER)]
    a += [(box(58, 65, 39, 46, 5.6, 6.8), BLACK), (words("RoboClaw 2x15A", 3.0, 62, 5.6, 5.6, 0, .2), WHITE)]
    return a


def main_relay(q):
    """Panasonic CB1-M: black cube, metal ear with a screw hole, five blades (30, 85, 86, 87, 87a)."""
    lx, ly, h = q
    a = [(rbox(0, lx, 0, ly, 0, 24.5, 1.5), BLACK), (box(3, lx - 3, 4, ly - 4, 24.5, 25.1), DARK)]
    bl = [box(x - 3.15, x + 3.15, y - .4, y + .4, 25, h) for x, y in ((lx / 2, 4.5), (lx / 2, 11), (lx / 2, ly - 4))]
    bl += [box(x - .4, x + .4, 7.8, 14.1, 25, h) for x in (4.5, lx - 4.5)]
    return a + [(many(bl), BRASS), (words("K1  12 V 40 A", 2.6, lx / 2, 7.8, 24.95, 0, .3), WHITE)]


def brake_resistor(q):
    """Ohmite HS25: gold finned aluminium body on two ears, a lug at each end."""
    lx, ly, h = q
    c = ly / 2
    s = box(0, lx, 0, ly, 0, 2.4) - many([cz(x, y, 1.7, -1, 4) for x, y in ((4.5, 3.2), (lx - 4.5, ly - 3.2))])
    s += box(0, lx, c - 7.1, c + 7.1, 2, h - 4) + cx(c, h - 7, 7, 0, lx)
    for z in (5, 7.6, 10.2):
        s -= box(-1, lx + 1, c - 8, c - 5.7, z, z + 1.2) + box(-1, lx + 1, c + 5.7, c + 8, z, z + 1.2)
    return [(s & box(-1, lx + 1, -1, ly + 1, 0, h), GOLD), (many([cx(c, h - 7, 3, .0, .4), cx(c, h - 7, 3, lx - .4, lx)]), WHITE)]


def stop_relay(q):
    """784-4C relay in its grey socket: two tiers of screws at each end, clear cube with the four contacts showing."""
    lx, ly, h = q
    a = [(rbox(2, lx - 2, 0, ly, 0, 22, 2), "#b9bcbd"), (rbox(2, lx - 2, 10, ly - 10, 20, 31, 2), "#b9bcbd")]
    sc, hol = [], []
    for k in range(4):
        x = 9.5 + 10.2 * k
        for y, z in ((5, 22), (ly - 5, 22), (15.5, 31), (ly - 15.5, 31)):
            sc.append(screw(x, y, z - .4, 3.1, 1.6))
            hol.append(box(x - 2.4, x + 2.4, y - 2, y + 2, z - 3, z))
    rel = rbox(11, lx - 11, 25.6, ly - 25.6, 31, h, 1.5)
    a += [(many(sc), SILVER), (box(13, lx - 13, 28, ly - 28, 31.5, 36), DARK), (many([box(14.5 + 5.6 * k, 16 + 5.6 * k, 31, ly - 31, 36, 52) for k in range(4)]), BRASS),
          (cy(lx / 2, 60, 5.2, 31, ly - 31), "#b5552c"), (rel, "#d7e6ea", .33), (words("K2", 6, lx / 2, 39.6, h, 90, .2), DARK)]
    return a


def jetson(q):
    """AGX Xavier developer kit: black board on feet, sockets round the edge, 40 pin header, silver heatsink on top."""
    lx, ly, h = q
    a = [(many([cz(x, y, 5, 0, 4) for x in (8, lx - 8) for y in (8, ly - 8)]), DARK), (rbox(0, lx, 0, ly, 4, 6, 3), "#15181b")]
    a.append((rbox(2, lx - 2, 12, ly - 12, 6, 20, 3), DARK))                  # module and its shroud
    a.append((many([box(6, 21, -.2, 8, 6, 19.5), box(25, 34.5, -.2, 8, 6, 9.4), box(38, 53, -.2, 8, 6, 12), box(57, 66.5, -.2, 8, 6, 9.4)]), SILVER))     # RJ45, USB-C, HDMI, USB-C
    a += [(box(8, 19, -.3, 2, 7.5, 18), BLACK), (box(39.5, 51.5, -.3, 2, 7.2, 10.8), BLACK), (box(71, 80, -.2, 12, 6, 17), BLACK), (cy(75.5, 11.5, 3.2, -.3, 4), SILVER)]
    a.append((box(22, 74, ly - 8.5, ly - 3.2, 6, 14.5), BLACK))               # 40 pin header
    a.append((many([box(23.1 + 2.54 * k, 23.7 + 2.54 * k, ly - 7.6 + 2.54 * j, ly - 7.0 + 2.54 * j, 14.5, 15.1) for k in range(20) for j in (0, 1)]), GOLD))
    a.append((box(84, 99, ly - 9, ly + .2, 6, 13), SILVER))                   # USB-A and eSATA, stacked
    s = rbox(3, lx - 3, 9, ly - 9, 20, 24, 2)
    for k in range(19):
        s += box(5 + 5.1 * k, 6.5 + 5.1 * k, 10, ly - 10, 23, h - 3)
    a += [(s, GREY), (rbox(14, lx - 14, 22, ly - 22, h - 6, h - .3, 5), BLACK)]
    return a + [(words("JETSON", 10.5, lx / 2, ly / 2 + 7, h - .3, 180, .3), SILVER), (words("AGX XAVIER", 6.5, lx / 2, ly / 2 - 7, h - .3, 180, .3), SILVER)]


def usb_hub(q):
    """Waveshare USB3.2-Gen1-HUB-4U: black metal case with ears, green labels, four blue USB 3 sockets."""
    lx, ly, h = q
    c = rbox(9, lx - 9, 0, ly, 0, h, 1.5)
    ears = rbox(0, lx, 8, ly - 8, 0, 2, 4) - many([cz(x, y, 2.2, -1, 3) for x in (4.5, lx - 4.5) for y in (18, ly - 18)])
    a = [(c, BLACK), (ears, BLACK)]
    for k in range(4):
        x = 18 + 16 * k
        a += [(box(x, x + 6.6, ly - 2, ly + .3, 6, 20), SILVER), (box(x + 1, x + 5.6, ly, ly + .45, 7.2, 18.8), BLUE), (box(x - 2.4, x + 9, ly - 13, ly - 4, h, h + .2), "#7ab82e")]
    a += [(box(x, x + 13, 4, 13, h, h + .2), "#7ab82e") for x in (15, 42, 70)]
    a += [(cx(0, 0, 4.2, 0, .5).rotate(Axis.Z, 90).translate((22, .2, 13)), SILVER), (box(43, 53, -.3, 2, 9, 14), SILVER), (box(70, 84, -.4, 4, 7, 17), GREEN)]
    return a + [(words("USB 3.2 HUB", 8, lx / 2, 29, h, 0, .2), WHITE)]


def pca9685(q):
    """Adafruit 815: blue board, sixteen 3 pin servo headers, green power terminal in the middle, six pin header each end."""
    lx, ly, h = q
    a = [(rbox(0, lx, 0, ly, 0, 1.6, 2.5) - many([cz(x, y, 1.3, -1, 3) for x in (2.9, lx - 2.9) for y in (3.2, ly - 3.2)]), PCB_B)]
    col = {0: BLACK, 1: "#b7362b", 2: "#e2c22f"}
    for j in range(3):
        a.append((many([box(6.5 + 12.9 * g, 16.7 + 12.9 * g, 1.8 + 2.54 * j, 4.2 + 2.54 * j, 1.6, 4.1) for g in range(4)]), col[j]))
    a.append((many([box(7.5 + 12.9 * g + 2.54 * k, 8.1 + 12.9 * g + 2.54 * k, 2.7 + 2.54 * j, 3.3 + 2.54 * j, 1.6, 10.2) for g in range(4) for k in range(4) for j in range(3)]), GOLD))
    tb = box(26, 36.5, 15.5, 23.6, 1.6, 11.4) - cz(28.6, 19, 1.8, 10, 12) - cz(33.9, 19, 1.8, 10, 12)
    a += [(tb, GREEN), (many([screw(28.6, 19, 8.6, 1.7, 1.6), screw(33.9, 19, 8.6, 1.7, 1.6)]), SILVER), (box(13, 20, 14, 19, 1.6, 2.8), BLACK)]
    return a + [(many([box(x - 1.2, x + 1.2, 5, 20.4, 1.6, 4.1) for x in (2.6, lx - 2.6)]), BLACK), (cz(44, 18.5, 3.2, 1.6, 8), DARK)]


def buffer_board(q):
    """SN74HCT125N, 14 legs, in a socket on a bit of perfboard, with pin rows for the jumper wires."""
    lx, ly, h = q
    holes = many([cz(3.3 + 2.54 * i, 2.5 + 2.54 * j, .55, -1, 3) for i in range(18) for j in range(11) if (i + j) % 2 == 0])
    a = [(box(0, lx, 0, ly, 0, 1.6) - holes, "#b98a3a"), (box(14, 33.5, 11, 17.4, 2.2, 5.6) - cx(0, 0, .01, 0, .01), BLACK), (cz(15.8, 14.2, .8, 5.6, 5.7), WHITE)]
    a.append((many([box(15.4 + 2.54 * k, 16 + 2.54 * k, y, y + .4, .8, 4) for k in range(7) for y in (10.3, 17.7)]), SILVER))
    a.append((many([box(7, 43, y - 1.2, y + 1.2, 1.6, 4.1) for y in (4, 25.5)]), BLACK))
    return a + [(many([box(8 + 2.54 * k, 8.6 + 2.54 * k, y - .3, y + .3, 1.6, h - .2) for k in range(14) for y in (4, 25.5)]), GOLD)]


def imu(q):
    """Adafruit BNO085: small black board, two white plugs for the STEMMA cable."""
    lx, ly, h = q
    a = [(rbox(0, lx, 0, ly, 0, 1.6, 2.5) - many([cz(x, y, 1.3, -1, 3) for x in (2.8, lx - 2.8) for y in (2.8, ly - 2.8)]), BLACK)]
    return a + [(many([box(.2, 5, 8, 14.6, 1.6, 4.5), box(lx - 5, lx - .2, 8, 14.6, 1.6, 4.5)]), WHITE), (box(10.8, 15.8, 9.6, 13.4, 1.6, 2.7), DARK)]


def servo_supply(q):
    """Spektrum SPMX-1016: finned black brick in shrink wrap, leads at both ends."""
    lx, ly, h = q
    s = rbox(4, lx - 4, 1, ly - 1, 0, h - 2, 3)
    s += many([box(8 + 3.6 * k, 9.6 + 3.6 * k, 3, ly - 3, h - 3, h) for k in range(11)])
    a = [(s, DARK)]
    for x0, x1 in ((0, 4.5), (lx - 4.5, lx)):
        a += [(cx(ly / 2 - 4, 8, 1.7, x0, x1), RED), (cx(ly / 2 + 4, 8, 1.7, x0, x1), BLACK)]
    return a


def terminal_strip(q):
    """Barrier strip: black, seven pairs of screws."""
    lx, ly, h = q
    s = box(0, lx, 0, ly, 0, 8)
    for k in range(8):
        s += box(5.2 + 7.0 * k, 6.6 + 7.0 * k, 1, ly - 1, 7, h)
    s -= many([cz(x, ly / 2, 1.9, -1, 20) for x in (2.4, lx - 2.4)])
    return [(s, BLACK), (many([screw(9.4 + 7.0 * k, y, 8, 2.5, 1.8) for k in range(7) for y in (5.5, ly - 5.5)]), SILVER),
            (many([box(7 + 7.0 * k, 11.8 + 7.0 * k, 2, ly - 2, 7.8, 8.3) for k in range(7)]), BRASS)]


LOCAL = {"fuse_block": fuse_block, "motor_controller": motor_controller, "main_relay": main_relay, "brake_resistor_1": brake_resistor, "brake_resistor_2": brake_resistor,
         "stop_relay": stop_relay, "jetson_xavier": jetson, "usb_hub": usb_hub, "pca9685_servo_board": pca9685, "buffer_board": buffer_board, "imu_bno085": imu,
         "servo_supply": servo_supply, "terminal_strip": terminal_strip}


# ---------------------------------------------------------------- drawn where they sit
def battery():
    """Bioenno BLF-1220AS on its back: terminals face forward, label up, lid seam near the front."""
    x0, (lx, ly, lz), z0 = B.BAT_X0, B.BAT, B.FT
    x1, y1, z1 = x0 + lx, ly / 2, z0 + lz
    case = box(x0, x1 - 18, -y1, y1, z0, z1) + box(x1 - 17.2, x1, -y1, y1, z0, z1) + box(x0 + 2, x1 - 1, -y1 + 1, y1 - 1, z0 + 1, z1 - 1)
    for s in (1, -1):
        case -= box(x1 - 9, x1 + 1, *sorted((s * (y1 - 27), s * (y1 - 4))), z0 + lz / 2 - 13, z0 + lz / 2 + 13)
    a = [(case, "#26282b")]
    a += [(box(x1 - 148, x1 - 30, -62, 62, z1, z1 + .25), "#3f9a52"), (box(x1 - 148, x1 - 100, -62, 62, z1, z1 + .35), "#dfe6e8"), (box(x1 - 98, x1 - 93, -62, 62, z1, z1 + .35), WHITE)]
    # lettering in the gaps the two straps leave (straps at x -240 and -170, 25 mm wide), or the pictures hide it
    a += [(words("12.8 V  20 Ah", 15, x1 - 90, 0, z1 + .2, 90, .3), WHITE), (words("LiFePO4", 11, x1 - 71, 0, z1 + .2, 90, .3), WHITE), (words("BLF-1220AS", 9, x1 - 138, 0, z1 + .3, 90, .3), DARK)]
    for s, c in ((1, RED), (-1, BLACK)):
        y, z = s * 65, z0 + 38
        a += [(cx(y, z, 5.2, x1 - 9, x1 - 4), BRASS), (cx(y, z, 4.6, x1 - 4, x1 + 1.5), SILVER), (cx(y, z, 2.4, x1 + 1, x1 + 9.5), SILVER),
              (box(x1 - 9, x1 - 3, *sorted((s * (y1 - 26), s * (y1 - 5))), z + 8, z + 13), c)]
    return a


def main_key():
    """XT90-S: yellow plug with the green spark ring, a loop of red 12 AWG wire to pull on."""
    a = [(box(299.6, 316.4, -10.4, 10.4, 241, 258) & box(296, 312, -10.5, 10.5, 241, 290), "#e6b422")]
    a += [(box(296.2, 311.8, -10.4, 10.4, 258.2, 272), "#e6b422"), (box(296, 312, -10.5, 10.5, 256.8, 258.2), GREEN)]
    loop = Pos(304, 0, 281) * Torus(9.0, 2.3).rotate(Axis.X, 90).rotate(Axis.Z, 90)
    a += [(many([cz(304, y, 3.4, 272, 276) for y in (-6, 6)]), DARK), (loop & box(296, 312, -14, 14, 272, 295), RED)]
    return a


def charge_socket(box_):
    """Neutrik NL4MP: black square flange, round socket with the keyway, four tabs behind."""
    (x0, y0, z0), (x1, y1, z1) = box_
    yc, zc = (y0 + y1) / 2, (z0 + z1) / 2
    f = box(x0, x0 + 2, y0, y1, z0, z1) - many([cx(y, z, 1.7, x0 - 1, x0 + 3) for y, z in ((y0 + 3.2, z1 - 3.2), (y1 - 3.2, z0 + 3.2))])
    s = f + cx(yc, zc, 11.9, x0, x1 - 6) - cx(yc, zc, 10.2, x0 - 1, x0 + 18)
    core = cx(yc, zc, 6.2, x0 + 1, x0 + 19) - cx(yc, zc, 3.4, x0, x0 + 12)
    for t in (0, 90, 180, 270):
        s += box(x0 + 2, x0 + 16, yc - 1.4, yc + 1.4, zc + 8.4, zc + 10.6).rotate(Axis((0, yc, zc), (1, 0, 0)), t)
    tabs = many([box(x1 - 6, x1, yc + a - 2.4, yc + a + 2.4, zc + b - .4, zc + b + .4) for a, b in ((-5, 5), (5, 5), (-5, -5), (5, -5))])
    return [(s, BLACK), (core, "#2a5db0"), (tabs, SILVER)]


def fan(box_):
    """Noctua NF-A4x10: beige frame, brown rubber corners, seven brown blades."""
    (x0, y0, z0), (x1, y1, z1) = box_
    yc, zc = (y0 + y1) / 2, (z0 + z1) / 2
    fr = box(x0, x1, y0, y1, z0, z1) - cx(yc, zc, 18.6, x0 - 1, x1 + 1)
    cs = [box(x0, x0 + 2.2, *sorted((yc + s * 13.5, yc + s * 20)), *sorted((zc + t * 13.5, zc + t * 20))) for s in (1, -1) for t in (1, -1)]
    hol = many([cx(yc + s * 16, zc + t * 16, 1.9, x0 - 1, x1 + 1) for s in (1, -1) for t in (1, -1)])
    hub = cx(yc, zc, 8.2, x0 + 1.5, x1 - .5)
    bl = []
    for k in range(7):
        b = Pos(0, 0, 12.6) * Box(1.0, 9.0, 10.4).rotate(Axis.Z, 38)
        bl.append(b.rotate(Axis.X, 360 / 7 * k).translate(((x0 + x1) / 2, yc, zc)))
    arms = many([box(x1 - 1.6, x1 - .2, yc - 1, yc + 1, zc + 7, zc + 19).rotate(Axis((0, yc, zc), (1, 0, 0)), t) for t in (45, 135, 225, 315)])
    return [(fr - hol - many(cs), "#d8c8a8"), (many([c - hol for c in cs]), "#6e4128"), (many(bl), "#8a5a3c"), (hub, "#8a5a3c"), (arms, "#d8c8a8")]


def stop_button(box_):
    """GCX3131: red 40 mm mushroom on a black collar, yellow ring under it so it is seen."""
    (x0, y0, z0), (x1, y1, z1) = box_
    x, y, r = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2
    cap = cz(x, y, r, z0 + 7.5, z0 + 13) + (Pos(x, y, z0 + 13 + 5.6 - 41.4) * Sphere(41.4) & cz(x, y, r, z0 + 12.5, z1))
    cap = cap + Pos(x, y, z0 + 5.2) * Cone(11.5, r, 4.8) - many([box(x - .7, x + .7, y + 9, y + 16, z1 - 3, z1 + 1).rotate(Axis((x, y, 0), (0, 0, 1)), t) for t in (0, 120, 240)])
    return [(cap & cz(x, y, r, z0, z1), RED), (cz(x, y, 11.5, z0, z0 + 5), BLACK), (cz(x, y, r - .2, z0, z0 + .8), "#f0c21e")]


def contact_block(box_):
    (x0, y0, z0), (x1, y1, z1) = box_
    x, y = (x0 + x1) / 2, (y0 + y1) / 2
    a = [(box(x0 + 1, x1 - 1, y0, y1, z0 + 12, z1), BLACK), (box(x0 + 6, x1 - 6, y0 + 4, y1 - 4, z0, z0 + 12), "#c5463a")]
    return a + [(many([cy(x + s * 6, z0 + 6, 2.6, y0 + 2.6, y0 + 4.2) for s in (1, -1)]), SILVER), (cy(x, z0 + 20, 3, y0 - .2, y0 + 1), WHITE)]


def camera(n, shape):
    """D435i: silver body, black glass front with the two IR eyes, the dot projector and the colour lens."""
    f = max((g for g in shape.faces() if abs(g.normal_at(g.center()).Z + .139) < .02 and g.area > 1200), key=lambda g: g.area)
    nm = f.normal_at(f.center())
    c = Plane(origin=f.center(), x_dir=nm.cross(Vector(0, 0, 1)), z_dir=nm)                           # x to the camera's own right
    glass = extrude(RectangleRounded(80, 14.5, 7), amount=.35)
    a = [(shape, SILVER), (c * glass, "#14161a")]
    for u, r, col in ((-32.5, 4.1, "#33445c"), (-17.5, 3.6, "#2b3140"), (8, 3.0, "#4a2f33"), (32.5, 3.6, "#2b3140")):
        a += [(c * Pos(u, 0, .35) * Cylinder(r, .3), col), (c * Pos(u, 0, .5) * Cylinder(r * .45, .3), BLACK)]
    return a


def crate(box_):
    """CleverMade 32 L: grey folding crate, two rows of slots, open hand grips, darker rim."""
    (x0, y0, z0), (x1, y1, z1) = box_
    g = box(x0, x1, y0, y1, z0, z1 - 22) - box(x0 + 3, x1 - 3, y0 + 3, y1 - 3, z0 + 3, z1 + 1)
    nx, ny = 16, 11
    wx, wy = (x1 - x0 - 40) / nx, (y1 - y0 - 40) / ny
    cut = []
    for za, zb in ((z0 + 16, z0 + 98), (z0 + 112, z1 - 30)):
        cut += [box(x0 + 20 + wx * i + 3, x0 + 20 + wx * (i + 1) - 3, y0 - 1, y1 + 1, za, zb) for i in range(nx)]
        cut += [box(x0 - 1, x1 + 1, y0 + 20 + wy * i + 3, y0 + 20 + wy * (i + 1) - 3, za, zb) for i in range(ny) if not (zb > z1 - 40 and 3 <= i <= 7)]
    g = g - cut
    rim = box(x0, x1, y0, y1, z1 - 22, z1) - box(x0 + 3, x1 - 3, y0 + 3, y1 - 3, z1 - 30, z1 + 1) - box(x0 - 1, x1 + 1, -52, 52, z1 - 17, z1 - 7)
    floor = box(x0 + 3, x1 - 3, y0 + 3, y1 - 3, z0 + 3, z0 + 5)
    return [(g, "#55595e"), (rim, "#8b8f93"), (floor, "#4a4e53")]


def servo():
    """Standard 40 x 20 servo, upside down: black case, silver middle, brass spline below, four screw ears, the cable."""
    x0, x1, y0, y1, z0, z1 = 210, 250, 194, 214, 62, 102.5
    a = [(rbox(x0, x1, y0, y1, 71.5, 89, 1.2), "#8a9096"), (rbox(x0, x1, y0, y1, 89.3, z1, 1.2), BLACK), (rbox(x0, x1, y0, y1, 64.2, 71.2, 1.2), BLACK)]
    ears = box(202.75, 257.25, y0, y1, 73.8, 76.4) - box(x0 + 1, x1 - 1, y0 - 1, y1 + 1, 70, 80)
    for x in (205.25, 254.75):
        for y in (199.0, 209.0):
            ears -= cz(x, y, 2.2, 70, 80)
    a += [(ears, "#8a9096"), (cz(219.5, 204, 6.5, 62.4, 64.2), BLACK), (cz(219.5, 204, 3.0, z0, 62.6), BRASS), (box(x1 - .6, x1 + 3, 201, 207, 92, 94.5), BLACK)]
    return [(F.pose(s, D.STAND), *r) for s, *r in a]


def motor():
    """goBILDA 5203 Yellow Jacket: steel gearbox, yellow sleeve, black encoder cap with its plug."""
    f, x, z = D.Y_FACE, D.AX, D.AZ
    g = cy(x, z, 18.0, f - 50.3, f)
    for qx, qz in D.MOTOR_HOLES:
        g -= cy(qx, qz, 1.7, f - 10, f + .1)
    ring = many([cy(x, z, 18.05, f - k, f - k + .5) for k in (12, 24, 36)])
    can = cy(x, z, 17.8, f - 55.8, f - 50.2) + cy(x, z, 17.8, f - 107, f - 90)
    rex = extrude(RegularPolygon(7.0 / math.sqrt(3), 6) & Circle(4.0), amount=D.GB_SHAFT + 4).rotate(Axis.X, -90)
    a = [(g, STEEL), (ring, DARK), (can, SILVER), (cy(x, z, 18.75, f - 90, f - 55.8), "#f2c11c"), (cy(x, z, 18.45, f - 125.1, f - 106.9), BLACK),
         (box(x - 5, x + 5, f - 118.6, f - 111.4, z + 14, z + 21), WHITE), (Pos(x, f - 4, z) * rex, STEEL)]
    return [(D.pose(s, D.STAND), *r) for s, *r in a]


COLOUR = [  # parts that already have their shape: the colour the real thing has
    (("rail_", "front_axle_beam", "deck_beam_"), "#b4bac0"), (("bracket_",), "#9aa1a8"), (("drive_plate_", "kingpin_plate", "kingpin_shim", "pivot_plate", "pivot_strap", "axle_guide", "axle_stop"), "#c4c9ce"),
    (("wheel_tyre", "front_wheel_tyre"), "#6b7075"), (("wheel_rim", "front_wheel_rim"), "#1f2124"), (("wheel_valve", "front_wheel_valve"), BRASS),
    (("spring_rear", "spring_front"), "#b9bec4"), (("bump_stop_",), "#1b1c1e"), (("gland_",), "#26282b"), (("usb_c_plug_",), "#1f2124"), (("strap_battery",), "#202225"),
    (("drive_tie", "drive_heel", "drive_motor_screw", "wheel_bolt", "kingpin_bolt", "kingpin_screw", "pivot_bolt"), "#33363a"), (("drive_bearing", "wheel_bearing", "front_wheel_bearing", "kingpin_bearing"), "#d3d7da"),
    (("stub_axle",), "#c3b98f"), (("arm_bush",), "#4a4a3c"), (("servo_horn",), "#b3392d"), (("roller_switch",), "#202225"), (("hood_", "tub_", "fender", "inlet", "bumper_b", "bumper_s"), "#e6e4dc"), (("floor_",), "#c9c8c1"),
]


def looks(name, shape, bb):
    """[(solid, colour, alpha)] for one part, or None: it is drawn as it is."""
    if name in LOCAL:
        lo, hi = bb
        return [(s.translate(tuple(lo)), *r) for s, *r in LOCAL[name]([b - a for a, b in zip(lo, hi)])]
    if name == "battery_12v":
        return battery()
    if name == "main_key_xt90s":
        return main_key()
    if name == "charge_socket":
        return charge_socket(bb)
    if name.startswith("bay_fan"):
        return fan(bb)
    if name == "estop_button":
        return stop_button(bb)
    if name.startswith("estop_contact"):
        return contact_block(bb)
    if name.startswith("depth_cam"):
        return camera(name, shape)
    if name == "tote_crate":
        return crate(bb)
    if name.startswith(("servo_left", "servo_right")):
        return [(s if "left" in name else mirror(s, about=Plane.XZ), *r) for s, *r in servo()]
    if name.startswith("gobilda"):
        return [(s if "left" in name else mirror(s, about=Plane.XZ), *r) for s, *r in motor()]
    return None


def colour_of(name, default):
    return next((c for pre, c in COLOUR if name.startswith(pre)), default)


def main():
    from build123d import export_stl
    from OCP.BRepTools import BRepTools

    from export_v6_2 import read_brep
    out = os.path.join(WORK, "looks")
    os.makedirs(out, exist_ok=True)
    for f in os.listdir(out):
        os.remove(os.path.join(out, f))
    for f in [f for f in os.listdir(os.path.join(WORK, "stl")) if "@" in f]:
        os.remove(os.path.join(WORK, "stl", f))
    table, bad = {}, []
    for m in json.load(open(os.path.join(WORK, "parts.json"))):
        n = m["name"]
        bb = (m["min"], m["max"])
        ps = looks(n, read_brep(n), bb)
        if not ps:
            table[n] = [[None, colour_of(n, m["color"]), 1.0]]
            continue
        rows = []
        for k, (s, c, *al) in enumerate(ps):
            b = s.bounding_box()
            over = max(max(l - v for l, v in zip(m["min"], b.min)), max(v - h for h, v in zip(m["max"], b.max)))
            if over > .6:
                bad.append((n, k, round(over, 2)))
            BRepTools.Write_s(s.wrapped, os.path.join(out, f"{n}@{k}.brep"))
            export_stl(s, os.path.join(WORK, "stl", f"{n}@{k}.stl"), tolerance=.08, angular_tolerance=.3)
            rows.append([k, c, al[0] if al else 1.0])
        table[n] = rows
    json.dump(table, open(os.path.join(WORK, "looks.json"), "w"))
    print("looks", sum(r[0][0] is not None for r in table.values()), "parts,", sum(len(r) for r in table.values() if r[0][0] is not None), "pieces")
    print("outside the checked box:", bad)


if __name__ == "__main__":
    main()
