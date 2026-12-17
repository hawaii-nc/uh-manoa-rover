"""The lid's metal: two stainless hinges at the back, two stainless draw latches at the front, two straps that stop it.

v6.1 printed the hinges. These are bought. Sizes are read off McMaster's drawings, 2026-12-16:
1586A24 hinge   304 stainless, 2.01 x 2.01 in open, 0.06 in leaves, holes 1.40 in apart along the pin and 1.21 in across it, no. 8
6082A12 latch   304 stainless, body 1.004 in with two holes 0.500 in apart, strike 0.512 in with two holes 0.531 in apart, M3
The body is a 1.2 mm skin there, so a solid pad goes behind every screw and a wide washer under every nut.
"""
import math
import os
import sys

from build123d import Axis, Polyline, Pos, RegularPolygon, extrude, make_face, Plane

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "..", "rover_v6", "cad"), os.path.join(HERE, "..", "..", "rover_v5", "cad")]

from design_v5 import cyl_x  # noqa: E402
from drive_v6_2 import box, cyl_y, mirror_y  # noqa: E402

SEAM = 355.0                          # tub top and lid bottom, z
WALL = 345.0                          # outside of the front and rear walls, |x|
LY = 90.0                             # hinges and latches, |y|
HINGE_R = 3.05
AXIS = (-WALL - HINGE_R, SEAM)        # hinge pin, x and z
H_LEN, H_HALF, H_T = 51.0, 25.6, 1.5
H_DY, H_DZ = 1.40 * 25.4 / 2, 1.21 * 25.4 / 2
TUB_IN, HOOD_IN = -341.0, -339.3      # inside faces of the hinge pads
L_GAP = 1.691 * 25.4 - (0.512 + 1.004) * 25.4
L_STRIKE, L_BODY = 0.512 * 25.4, 1.004 * 25.4
L_Z0 = SEAM - L_GAP / 2                                              # top of the latch body
L_BODY_Z = (L_Z0 - 7.8, L_Z0 - 7.8 - 12.7)
L_STRIKE_Z, L_STRIKE_DY = SEAM + L_GAP / 2 + 6.5, 0.531 * 25.4 / 2
LT_IN, LH_IN = 338.8, 336.0           # inside faces of the latch pads, tub and lid
STAY = (-232.0, 334.0, 377.0)         # strap ends: x, z on the tub, z on the lid
STAY_OPEN = 100.0                     # the lid stops here, degrees


def stay_length(deg=STAY_OPEN):
    """Between the two bolts with the lid open by deg."""
    x, zt, zh = STAY
    a, b = (x - AXIS[0], zt - AXIS[1]), (x - AXIS[0], zh - AXIS[1])
    t = math.radians(deg)
    b = (b[0] * math.cos(t) - b[1] * math.sin(t), b[0] * math.sin(t) + b[1] * math.cos(t))
    return math.dist(a, b)


def _pad(wall, inner, y0, y1, z0, z1, slope):
    """A block behind the wall with a 45 degree slope at one end ('low' or 'high'), so it prints without a shelf."""
    wall -= math.copysign(0.1, wall)
    d = abs(inner - wall)
    pts = [(wall, z0 - d), (inner, z0), (inner, z1), (wall, z1)] if slope == "low" else [(wall, z0), (inner, z0), (inner, z1), (wall, z1 + d)]
    f = make_face(Polyline(*pts, close=True).edges())
    s = extrude(Plane.XZ * f, amount=(y1 - y0) / 2, both=True)
    return s.translate((0, (y0 + y1) / 2, 0))


def nut_x(x, y, z, af, t, bore, s):
    n = Pos(0, 0, 0) * extrude(RegularPolygon(af / 3 ** 0.5, 6), amount=t)
    n = n.rotate(Axis.Y, 90 * s)
    return n.translate((x, y, z)) - cyl_x(x - 20, x + 20, y, z, bore / 2)


def bolt_x(x0, length, y, z, d, head_d, head_t, s):
    """Head outside at x0, pointing along s."""
    return cyl_x(*sorted((x0, x0 + s * length)), y, z, d / 2) + cyl_x(*sorted((x0, x0 - s * head_t)), y, z, head_d / 2)


def washer_x(x, t, y, z, od, bore, s):
    a, b = sorted((x, x + s * t))
    return cyl_x(a, b, y, z, od / 2) - cyl_x(a - 1, b + 1, y, z, bore / 2)


def hinge(y):
    ax, az = AXIS
    low = box(-WALL - H_T, -WALL, y - H_LEN / 2, y + H_LEN / 2, az - H_HALF, az - 1.0) + cyl_y(ax, az, HINGE_R, y - H_LEN / 2, y + H_LEN / 2)
    top = box(-WALL - H_T, -WALL, y - H_LEN / 2, y + H_LEN / 2, az + 1.0, az + H_HALF) - cyl_y(ax, az, HINGE_R, y - 40, y + 40)
    for dy in (-H_DY, H_DY):
        low -= cyl_x(-360, -340, y + dy, az - H_DZ, 2.2)
        top -= cyl_x(-360, -340, y + dy, az + H_DZ, 2.2)
    return low, top


def latch(y):
    w = 0.6 * 25.4
    body = box(WALL, WALL + 1.0, y - w / 2, y + w / 2, L_Z0 - L_BODY, L_Z0) + box(WALL + 3.6, WALL + 9.5, y - w / 2, y + w / 2, L_Z0 - 12, L_Z0)
    body += box(WALL + 3.6, WALL + 5.0, y - w / 2, y + w / 2, L_Z0 - L_BODY - 3, L_Z0 - 12)
    for q in (-1, 1):
        body += box(WALL, WALL + 9.5, y + q * (w / 2 + 0.5) - 0.5, y + q * (w / 2 + 0.5) + 0.5, L_Z0 - 10, L_Z0)
        body += box(WALL + 3.2, WALL + 5.2, y + q * 9.4 - 1.0, y + q * 9.4 + 1.0, L_Z0 - 6, SEAM + L_GAP / 2 + 3.6)
    body += box(WALL + 3.2, WALL + 5.2, y - 10.4, y + 10.4, SEAM + L_GAP / 2 + 2.6, SEAM + L_GAP / 2 + 4.6)
    for z in L_BODY_Z:
        body -= cyl_x(WALL - 2, WALL + 3.6, y, z, 1.6)
    z0 = SEAM + L_GAP / 2
    strike = box(WALL, WALL + 1.0, y - 10.3, y + 10.3, z0, z0 + L_STRIKE) + box(WALL, WALL + 6.5, y - 5, y + 5, z0, z0 + 1.0)
    for q in (-1, 1):
        strike -= cyl_x(WALL - 2, WALL + 3, y + q * L_STRIKE_DY, L_STRIKE_Z, 1.6)
    return body, strike


def join(part, make):
    """Fuse a pad onto a part. The kernel can drop or turn a result inside out when faces nearly meet: try a hair's breadth more,
    and take only an answer whose volume adds up (part + pad - what they share)."""
    v0 = part.volume
    for e in (0.0, 0.07, 0.13, 0.22, 0.31, 0.43):
        for f in (0.0, 0.9, 1.7, 2.6):
            q = make(e, f)
            shared = sum(k.volume for k in (part & q).solids()) if (part & q) else 0.0
            s = (part + q).solids()
            if len(s) == 1 and s[0].is_valid and abs(s[0].volume - (v0 + q.volume - shared)) < 1.0:
                return s[0]
    raise RuntimeError("could not join a pad")


def pads(p):
    """Solid plastic behind the screws, old holes gone, new holes drilled. Both sides."""
    for s in (1, -1):
        n = "L" if s > 0 else "R"
        ys = sorted((s * 60.3, s * 119.6))
        yl = sorted((s * 73.0, s * 107.0))
        y = s * LY
        t, h = p[f"tub_R{n}"], p[f"hood_R{n}"]
        t = join(t, lambda e, f: _pad(-WALL, TUB_IN + e, ys[0] + f, ys[1] - f, 318.3 + e, 348.7 - e, "low"))
        h = join(h, lambda e, f: _pad(-WALL, HOOD_IN + e, ys[0] + f, ys[1] - f, 356.3 + e, 401.7 - e, "high"))
        h -= box(HOOD_IN, HOOD_IN + 12, *ys, AXIS[1] + H_DZ - 6.6, 403)
        tf, hf = p[f"tub_F{n}"], p[f"hood_F{n}"]
        tf = join(tf, lambda e, f: _pad(WALL, LT_IN - e, yl[0] + f, yl[1] - f, 316.3 + e, 348.4 - e, "low"))
        hf = join(hf, lambda e, f: _pad(WALL, LH_IN - e, yl[0] + f, yl[1] - f, 356.3 + e, 378.3 - e, "high"))
        hf -= box(LH_IN - 12, LH_IN, *yl, L_STRIKE_Z - 4.0, 379)
        for dy in (-H_DY, H_DY):
            t -= cyl_x(-350, -335, y + dy, AXIS[1] - H_DZ, 2.2)
            h -= cyl_x(-350, -335, y + dy, AXIS[1] + H_DZ, 2.2)
        for z in L_BODY_Z:
            tf -= cyl_x(330, 350, y, z, 1.7)
        for q in (-1, 1):
            hf -= cyl_x(330, 350, y + q * L_STRIKE_DY, L_STRIKE_Z, 1.7)
        x, zt, zh = STAY                                             # strap bolts, through the side walls
        for q, z in ((0, zt), (1, zh)):
            def pad(e, f, z=z, s=s):
                return cyl_y(x, z, 9.0 + f, *sorted((s * (240.8 + e), s * 244.9)))
            hole = cyl_y(x, z, 2.2, *sorted((s * 230, s * 250)))
            if q:
                h = join(h, pad) - hole
            else:
                t = join(t, pad) - hole
        for k, v in ((f"tub_R{n}", t), (f"hood_R{n}", h), (f"tub_F{n}", tf), (f"hood_F{n}", hf)):
            big = max(v.solids(), key=lambda q: q.volume)
            assert abs(big.volume - p[k].volume) < 12000 and big.is_valid, (k, big.volume, p[k].volume)
            p[k] = big


def screws(y, nm):
    """Bolt, washer and nut for every hole. 'lid_' ones swing with the lid."""
    o = {}
    for i, dy in enumerate((-H_DY, H_DY), 1):
        for pre, z, xi in (("hinge", AXIS[1] - H_DZ, TUB_IN), ("lid_hinge", AXIS[1] + H_DZ, HOOD_IN)):
            o[f"{pre}_screw_{nm}_{i}"] = cyl_x(-WALL - H_T, -WALL - H_T + 16, y + dy, z, 1.98)
            o[f"{pre}_washer_{nm}_{i}"] = washer_x(xi, 1.0, y + dy, z, 12, 4.3, 1)
            o[f"{pre}_nut_{nm}_{i}"] = nut_x(xi + 1.0, y + dy, z, 7, 4.7, 4.0, 1)
    for i, z in enumerate(L_BODY_Z, 1):
        o[f"latch_screw_{nm}_{i}"] = bolt_x(WALL + 1.0, 12, y, z, 2.96, 5.5, 1.7, -1)
        o[f"latch_washer_{nm}_{i}"] = washer_x(LT_IN, 0.5, y, z, 7, 3.2, -1)
        o[f"latch_nut_{nm}_{i}"] = nut_x(LT_IN - 0.5, y, z, 5.5, 4.0, 3.0, -1)
    for i, q in enumerate((-1, 1), 1):
        yy = y + q * L_STRIKE_DY
        o[f"lid_latch_screw_{nm}_{i}"] = bolt_x(WALL + 1.0, 16, yy, L_STRIKE_Z, 2.96, 5.5, 1.7, -1)
        o[f"lid_latch_washer_{nm}_{i}"] = washer_x(LH_IN, 0.5, yy, L_STRIKE_Z, 7, 3.2, -1)
        o[f"lid_latch_nut_{nm}_{i}"] = nut_x(LH_IN - 0.5, yy, L_STRIKE_Z, 5.5, 4.0, 3.0, -1)
    return o


def apply(p):
    for k in [k for k in p if k.startswith(("hinge_tub_", "hood_hinge_", "latch_body_", "keeper_", "screw_m5_1", "screw_m5_2", "nut_m5_hinge"))]:
        del p[k]
    pads(p)
    low, top = hinge(LY)
    body, strike = latch(LY)
    for nm, f in (("left", lambda q: q), ("right", mirror_y)):
        p[f"hinge_body_{nm}"], p[f"lid_hinge_{nm}"] = f(low), f(top)
        p[f"latch_body_{nm}"], p[f"lid_latch_{nm}"] = f(body), f(strike)
        for k, v in screws(LY, nm).items():
            p[k] = f(v)
        x, zt, zh = STAY
        for pre, z in (("strap_bolt", zt), ("lid_strap_bolt", zh)):
            p[f"{pre}_{nm}"] = f(cyl_y(x, z, 1.98, 229.0, 245.0) + cyl_y(x, z, 3.8, 245.0, 247.2))


if __name__ == "__main__":
    print("strap", round(stay_length()), "mm between bolts; closed", round(STAY[2] - STAY[1]), "latch body holes z", L_BODY_Z, "strike z", round(L_STRIKE_Z, 1))
