"""Where each part goes when the wheels move: t = -1 hanging, 0 standing with the load on, 1 all the way up."""
import numpy as np

import drive_v6_2 as D
import front_v6_2 as F

REAR = ("drive_", "gobilda_", "wheel_", "arm_bush", "arm_washer")
AXLE = F.MOVES + ("pivot_rod", "rod_collar_")


def kind(n):
    """None: part of the frame. arm, axle: swings. foot1, foot2: shifts. rs1, rs2, fs: a spring."""
    if n.startswith("spring_rear_") or n.startswith("spring_foot_"):
        return ("rs" if "rear" in n else "foot") + n[-1]
    if n.startswith("spring_front"):
        return "fs"
    return "arm" if n.startswith(REAR) else "axle" if n.startswith(AXLE) and not n.startswith("pillow_back") else None


def downs(t):
    return D.STAND - t * (D.BUMP if t > 0 else D.DROOP), D.STAND - t * (F.BUMP_F if t > 0 else F.DROOP_F)


def matrix(n, t):
    """3 x 4 matrix on (x, z, 1) -> (x, z): rows as [xx, xz, x0], [zx, zz, z0]."""
    k = kind(n)
    dr, df = downs(t)
    if k in ("arm", "axle"):
        a = np.radians(D.angle(dr) - D.angle(D.STAND) if k == "arm" else F.tip(df) - F.tip(D.STAND))
        px, pz = D.PIV if k == "arm" else F.BACK
        c, s = np.cos(a), np.sin(a)
        return [[c, -s, px - c * px + s * pz], [s, c, pz - s * px - c * pz]]
    if k and k.startswith("foot"):
        i = int(k[-1]) - 1
        a, b = D.at(D.SEATS[i], D.AZ, D.STAND), D.at(D.SEATS[i], D.AZ, dr)
        return [[1, 0, b[0] - a[0]], [0, 1, b[1] - a[1]]]
    if k:                                                  # springs: the top stays, the foot moves, the coils share it out
        if k == "fs":
            a, b, top = F.at(190, F.TOP[1] + F.SEAT_T, D.STAND), F.at(190, F.TOP[1] + F.SEAT_T, df), F.RAIL_Z[0] - F.SEAT_T
            free = F.SPR["free"]
        else:
            i = int(k[-1]) - 1
            a, b = ((q[0], q[1] + D.SEAT_H) for q in (D.at(D.SEATS[i], D.AZ, D.STAND), D.at(D.SEATS[i], D.AZ, dr)))
            top, free = D.RAIL_Z[0] - D.SEAT_T, D.SPRING["free"]
        ln = min(top - b[1], free)                         # longer than that and it stands loose on its foot
        kz, kx = ln / (top - a[1]), (b[0] - a[0]) / (top - a[1])
        return [[1, -kx, kx * top], [0, kz, b[1] - kz * a[1]]]
    return [[1, 0, 0], [0, 1, 0]]


def move(n, v, t):
    m = np.array(matrix(n, t))
    o = v.copy()
    o[..., 0] = m[0, 0] * v[..., 0] + m[0, 1] * v[..., 2] + m[0, 2]
    o[..., 2] = m[1, 0] * v[..., 0] + m[1, 1] * v[..., 2] + m[1, 2]
    return o
