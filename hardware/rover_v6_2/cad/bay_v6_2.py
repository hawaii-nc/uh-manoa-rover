"""The bay of v6.2: a plywood board with the fuses, relays, motor controller and the Jetson Xavier, and one 12.8 V battery.

v6.1 had four printed grid sheets with printed strips on top. Now it is one board of 1/2 in plywood, 436 x 200 mm: put a
thing where it goes, drive wood screws. Its top is exactly where the strips' tops were, so no board or box moved. The
battery sits on the floor between three strips of the same plywood, tied down with two straps.

Board sizes are the makers'; (EST) marks one that no page gave. The drawn Jetson is the AGX Xavier kit, the bigger of
the two; the Xavier NX kit sits inside the same space.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "..", "rover_v5", "cad")]
from build123d import Cone, Pos, extrude  # noqa: E402

import design_v5 as V5  # noqa: E402
from drive_v6_2 import box, cyl_y  # noqa: E402

PLY = 12.0                            # "1/2 in" plywood is 11.9 to 12.7 mm
FT = V5.FLOOR_TOP                     # 153.1
ST = FT + PLY                         # top of the board
TT = ST
OUT = ("battery_", "batt_stop_", "strap_", "ddr_", "strip_", "pololu_", "vclamp", "ssr_", "wago_", "fuse_", "roboclaw",
       "jetson_", "servo_fuse", "xt90", "pca9685", "level_shifters", "imu_", "tile_T")

# ---------------------------------------------------------------- battery, lying on its back, terminals forward
BAT = (171.0, 182.0, 77.0)            # Bioenno BLF-1220AS: x (its height), y (its length), z (its width)
BAT_X0 = -295.0
BOARD = (BAT_X0 + BAT[0] + 10.6, 322.6, -100.0, 100.0)                  # x0, x1, y0, y1. Its back edge stops the battery
RAIL_SCREWS = [(60.0, 82.0), (60.0, -82.0), (305.0, 72.0), (305.0, -72.0)]          # M5 x 20 flat head into T-nuts
FLOOR_SCREWS = [(-43.0, 92.0), (-43.0, -92.0)]                                      # M5 x 25 flat head, nut under the floor
STRIP_W = 22.0
STRIP_Y = BAT[1] / 2 + 0.6 + STRIP_W / 2
STRIP_SCREWS = [(x, s * STRIP_Y) for x in (-280.0, -130.0) for s in (1, -1)]        # into cross rails 1 and 2
BACK_SCREWS = [(BAT_X0 - 0.6 - STRIP_W / 2, y) for y in (60.0, -60.0)]
FLOOR_HOLES = RAIL_SCREWS + FLOOR_SCREWS + STRIP_SCREWS + BACK_SCREWS
STRAPS = (-240.0, -170.0)             # 1 in straps over the battery, each through two footman loops


def _screwed(s, pts):
    """Countersunk M5 holes: the heads end 1 mm below the wood."""
    for x, y in pts:
        s -= V5.cyl_z(x, y, 2.75, FT - 1, ST + 1) + Pos(x, y, ST - 1 - 1.5) * Cone(2.75, 5.0, 3.0) + V5.cyl_z(x, y, 5.0, ST - 1, ST + 1)
    return s


def electronics_board():
    x0, x1, y0, y1 = BOARD
    return _screwed(box(x0, x1, y0, y1, FT, ST), RAIL_SCREWS + FLOOR_SCREWS)


def battery_strips():
    x0, x1 = BAT_X0 - 0.6, BOARD[0] - 0.4
    y = BAT[1] / 2 + 0.6
    out = {}
    for n, s in (("left", 1), ("right", -1)):
        a, b = sorted((s * y, s * (y + STRIP_W)))
        out[f"battery_strip_{n}"] = _screwed(box(x0, x1, a, b, FT, ST), [q for q in STRIP_SCREWS if q[1] * s > 0])
    out["battery_strip_back"] = _screwed(box(x0 - STRIP_W, x0, -y - STRIP_W, y + STRIP_W, FT, ST), BACK_SCREWS)
    return out


def battery():
    b = box(BAT_X0, BAT_X0 + BAT[0], -BAT[1] / 2, BAT[1] / 2, FT, FT + BAT[2])
    for y in (-65, 65):
        b += V5.cyl_x(BAT_X0 + BAT[0] - 1, BAT_X0 + BAT[0] + 10, y, FT + 38, 7)
    return b


def strap(x):
    y, zt = BAT[1] / 2 + 5.0, FT + BAT[2]
    o = box(x - 12.5, x + 12.5, -y - 1.6, y + 1.6, ST + 8.1, zt + 1.7)
    return o - box(x - 13, x + 13, -y, y, ST, zt + 0.1)


def strap_loop(x, s):
    """McMaster 8030T111 footman loop, 18-8 stainless, two wood screws into the battery strip."""
    y = s * (BAT[1] / 2 + 9.5)
    b = box(x - 31.75, x + 31.75, y - 6.35, y + 6.35, ST, ST + 8) - box(x - 14, x + 14, y - 7, y + 7, ST + 1.2, ST + 5.5)
    b -= box(x - 33, x - 16, y - 7, y + 7, ST + 2, ST + 9) + box(x + 16, x + 33, y - 7, y + 7, ST + 2, ST + 9)
    for q in (-24.2, 24.2):
        b -= V5.cyl_z(x + q, y, 2.8, ST - 1, ST + 3)
    return b


def flat_screw(x, y, length):
    return Pos(x, y, ST - 1 - 1.4) * Cone(2.48, 4.6, 2.8) + V5.cyl_z(x, y, 2.48, ST - 1 - length, ST - 2)


def board(x, y, lx, ly, h, z=ST + 5):
    return box(x, x + lx, y, y + ly, z, z + h)


def key_post():
    """Holds the XT90-S main key at the front of the bay, where a hand reaches it with the lid open and the crate in."""
    s = box(282, 326, -29, 29, TT, TT + 5) + box(296, 320, -17, 17, TT, 262)
    s -= box(299.5, 316.5, -11, 11, 240, 263)                                # the fixed half of the connector drops in
    s -= box(295, 321, -3, 3, 214, 241)                                      # wires out, front and back
    s -= box(295, 321, -14.5, -12.5, 248, 254) + box(295, 321, 12.5, 14.5, 248, 254)      # cable tie
    for y in (-22.5, 22.5):                                                   # no. 6 wood screws
        for x in (289, 319):
            s -= V5.cyl_z(x, y, 1.9, TT - 1, TT + 6)
    return s.translate((-4.0, 0, 0))


def xavier():
    """AGX Xavier developer kit, 105 x 105 x 65 with its heatsink."""
    x, y, z = 92.0, -8.0, ST + 5
    s = box(x, x + 105, y, y + 105, z, z + 18) + box(x + 2, x + 103, y + 2, y + 103, z + 18, z + 26)
    for i in range(15):
        s += box(x + 4 + i * 6.8, x + 7 + i * 6.8, y + 3, y + 102, z + 25, z + 65)
    return s


def front_nut(x, y):
    z = FT - V5.FLOOR_T if hasattr(V5, "FLOOR_T") else FT - 4.0
    return Pos(x, y, z - 6) * extrude(V5.RegularPolygon(8 / 3 ** 0.5, 6), amount=5) - V5.cyl_z(x, y, 2.5, z - 7, z)


def apply(p):
    for n in [n for n in p if n.startswith(OUT)]:
        p.pop(n)
    p["battery_12v"], p["board_electronics"] = battery(), electronics_board()
    p.update(battery_strips())
    for i, x in enumerate(STRAPS, 1):
        p[f"strap_battery_{i}"] = strap(x)
        for nm, s in (("left", 1), ("right", -1)):
            p[f"footman_loop_{nm}_{i}"] = strap_loop(x, s)
    for i, (x, y) in enumerate(RAIL_SCREWS + STRIP_SCREWS, 1):
        p[f"board_screw_rail_{i}"] = flat_screw(x, y, 20)
    for i, (x, y) in enumerate(FLOOR_SCREWS + BACK_SCREWS, 1):
        p[f"board_screw_floor_{i}"] = flat_screw(x, y, 25)
        p[f"board_nut_{i}"] = front_nut(x, y)
    # just ahead of the battery: power. Nothing may cover a screw of the board: it goes in last, with everything on it
    p["fuse_block"] = board(-85, 1, 124.3, 84.2, 38, ST)                     # Blue Sea 5025
    p["motor_controller"] = board(-84, -58, 74, 52, 23)                      # RoboClaw 2x15A
    p["main_relay"] = box(-84, -58, -94, -72, TT, TT + 32)                   # K1, with its bracket
    for i, x in enumerate((-36.5, -4.0), 1)  :                                # RB1, RB2
        p[f"brake_resistor_{i}"] = box(x, x + 27.3, -96, -68, TT, TT + 3) + box(x, x + 27.3, -89.1, -74.9, TT, TT + 14.8)
    p["stop_relay"] = box(40, 89.8, -76, 3.2, ST, ST + 69)                 # K2 in its socket
    # the middle: the Jetson and the small boards
    p["jetson_xavier"] = xavier()
    p["usb_hub"] = board(92, -92, 100, 62, 28, ST)                           # EST: the maker's page gives no size
    p["pca9685_servo_board"] = board(207, 33, 62.5, 25.4, 12)
    p["buffer_board"] = board(207, 62, 50, 30, 8)                            # SN74HCT125N on a bit of perfboard
    p["imu_bno085"] = board(212, -14, 25.6, 22.7, 5)
    p["servo_supply"] = box(207, 262, -58, -24, ST, ST + 20)                 # SPMX-1016, EST
    p["terminal_strip"] = box(207, 267, -94, -74, TT, TT + 16)
    for n in ("fuse_block", "motor_controller", "main_relay", "brake_resistor_1", "brake_resistor_2", "stop_relay", "jetson_xavier", "usb_hub", "pca9685_servo_board",
              "buffer_board", "imu_bno085", "servo_supply", "terminal_strip"):
        b = p[n].bounding_box()
        for x, y in RAIL_SCREWS + FLOOR_SCREWS:
            assert not (b.min.X - 5 < x < b.max.X + 5 and b.min.Y - 5 < y < b.max.Y + 5), (n, "covers the board screw at", x, y)
    # the front: the key
    p["key_post"] = key_post()
    p["main_key_xt90s"] = box(296, 312, -10.5, 10.5, 241, 290) + cyl_y(304, 300, 14, -3, 3) - cyl_y(304, 300, 9, -4, 4)
    return p
