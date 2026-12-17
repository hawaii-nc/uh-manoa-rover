"""Air tyres on bumpy ground, and the loop that steps the rover.

Tyre: the tread is a fan of small springs that push towards the hub (a "radial spring" tyre), so a lip pushes back as well as up.
Grip: a brush model (LuGre with rolling, Canudas de Wit and others): the rubber first bends, then slides at grip x load.
Rolling drag: share of the load, from the surface table. Ground: a grid of heights, read between its points.

Numbers that are guesses until measured on the real rover: STIFF, CORNER, every grip and drag in surfaces.py.
"""
import math
import os

import mujoco
import numba as nb
import numpy as np

import rover_mjcf as R

STIFF = float(os.environ.get("TYRE_STIFF", 80000))                        # N/m for one tyre near 110 N, from the earlier study, air at about 25 psi
DAMP = 0.0019                          # s, damping over stiffness
CORNER = 15.0                          # N of grip per N of load per unit slip, before it slides
PATCH = 0.030                          # m, how far the tyre rolls before the rubber in contact is new
NA, NW = 33, 3
TOP_V = 0.45                           # m/s, the most we ever ask of the motors
ANG = np.linspace(-math.radians(80), math.radians(80), NA)


def _unit():
    """Spring rate of one tread piece so the whole tyre squashes 110 N / STIFF on flat ground."""
    q = 110 / STIFF
    # few pieces touch on flat ground, so average over where the pieces happen to sit
    tot = np.mean([np.sum(np.maximum(0, R.WHEEL_R - (R.WHEEL_R - q) / np.cos(ANG + o)) * np.cos(ANG + o)) for o in np.linspace(0, ANG[1] - ANG[0], 40)])
    return 110 / (tot * NW)


K1 = _unit()


@nb.njit(cache=True, fastmath=True)
def height(H, x0, y0, c, x, y):
    i, j = (x - x0) / c, (y - y0) / c
    n, m = H.shape
    i = min(max(i, 0.0), n - 1.001)
    j = min(max(j, 0.0), m - 1.001)
    a, b = int(i), int(j)
    u, v = i - a, j - b
    return H[a, b] * (1 - u) * (1 - v) + H[a + 1, b] * u * (1 - v) + H[a, b + 1] * (1 - u) * v + H[a + 1, b + 1] * u * v


@nb.njit(cache=True, fastmath=True)
def tyres(pos, axis, vel, omg, spin, roll, H, x0, y0, c, mu, crr, dt, z, out, rad, half, k1, damp, corner, patch, ang):
    """For each wheel: force at the hub (3), torque at the hub (3), load, slip speed, drag torque. z keeps the bent rubber."""
    for w in range(4):
        ax = axis[w]
        # forward and up, square to the axle
        fx, fy, fz = ax[1], -ax[0], 0.0
        n = math.sqrt(fx * fx + fy * fy)
        fx /= n
        fy /= n
        ux, uy, uz = fy * ax[2] - fz * ax[1], fz * ax[0] - fx * ax[2], fx * ax[1] - fy * ax[0]
        if uz < 0:
            ux, uy, uz, fx, fy = -ux, -uy, -uz, -fx, -fy
        F0 = F1 = F2 = T0 = T1 = T2 = L = 0.0
        for s in range(3):
            q = (s - 1) * half * 0.8
            bx, by, bz = pos[w, 0] + ax[0] * q, pos[w, 1] + ax[1] * q, pos[w, 2] + ax[2] * q
            for a in ang:
                sa, ca = math.sin(a), math.cos(a)
                dx, dy, dz = fx * sa - ux * ca, fy * sa - uy * ca, -uz * ca
                px, py, pz = bx + dx * rad, by + dy * rad, bz + dz * rad
                g = height(H, x0, y0, c, px, py) - pz
                if g <= 0:
                    continue
                # how far along the spoke the ground is: walk in until above it
                lo, hi = 0.0, rad * 0.6
                for _ in range(17):
                    m = 0.5 * (lo + hi)
                    if height(H, x0, y0, c, px - dx * m, py - dy * m) > pz - dz * m:
                        lo = m
                    else:
                        hi = m
                p = hi
                rx, ry, rz = px - dx * p - pos[w, 0], py - dy * p - pos[w, 1], pz - dz * p - pos[w, 2]
                vn = (vel[w, 0] * dx + vel[w, 1] * dy + vel[w, 2] * dz)          # hub moving towards the ground along the spoke
                f = k1 * p * (1 + 8 * p / rad) * (1 + min(max(damp * vn / max(p, 1e-3), -0.9), 2.0))
                F0 -= f * dx
                F1 -= f * dy
                F2 -= f * dz
                T0 += -f * (ry * dz - rz * dy)
                T1 += -f * (rz * dx - rx * dz)
                T2 += -f * (rx * dy - ry * dx)
                L += f
        N = math.sqrt(F0 * F0 + F1 * F1 + F2 * F2)
        if N < 1e-6:
            z[w, :] = 0.0
            out[w, :] = 0.0
            continue
        nx, ny, nz = F0 / N, F1 / N, F2 / N
        # along the ground: forward (square to the axle) and sideways
        tx, ty, tz = ax[1] * nz - ax[2] * ny, ax[2] * nx - ax[0] * nz, ax[0] * ny - ax[1] * nx
        n = math.sqrt(tx * tx + ty * ty + tz * tz)
        tx, ty, tz = tx / n, ty / n, tz / n
        if tx * fx + ty * fy + tz * 0.0 < 0:
            tx, ty, tz = -tx, -ty, -tz
        sx, sy, sz = ny * tz - nz * ty, nz * tx - nx * tz, nx * ty - ny * tx
        r = rad - 110 / 80000.0
        cx, cy, cz = -nx * r, -ny * r, -nz * r
        # speed of the rubber over the ground at the contact
        ox, oy, oz = omg[w, 0], omg[w, 1], omg[w, 2]
        vx = vel[w, 0] + oy * cz - oz * cy
        vy = vel[w, 1] + oz * cx - ox * cz
        vz = vel[w, 2] + ox * cy - oy * cx
        vt, vs = vx * tx + vy * ty + vz * tz, vx * sx + vy * sy + vz * sz
        s0 = corner * N / patch
        grip = mu[w] * N
        sp = math.sqrt(vt * vt + vs * vs)
        lose = s0 * sp / max(grip, 1e-6) + abs(spin[w]) * rad / patch
        z[w, 0] = (z[w, 0] + dt * vt) / (1 + dt * lose)
        z[w, 1] = (z[w, 1] + dt * vs) / (1 + dt * lose)
        s1 = 0.5 * N                                                              # N s/m, a little damping so it does not ring
        ft, fs = -s0 * z[w, 0] - s1 * vt, -s0 * z[w, 1] - s1 * vs
        q = math.sqrt(ft * ft + fs * fs)
        if q > grip:
            ft *= grip / q
            fs *= grip / q
        gx, gy, gz = ft * tx + fs * sx, ft * ty + fs * sy, ft * tz + fs * sz
        yaw = ox * nx + oy * ny + oz * nz
        g = mu[w] * N * 0.011                                                     # twisting the patch on the spot
        k = g / 0.05
        z[w, 2] = (z[w, 2] + dt * yaw) / (1 + dt * (k * abs(yaw) / max(g, 1e-6) + abs(spin[w]) * rad / patch))
        tw = -k * z[w, 2] - 0.02 * yaw
        out[w, 0], out[w, 1], out[w, 2] = F0 + gx, F1 + gy, F2 + gz
        out[w, 3] = T0 + cy * gz - cz * gy + tw * nx
        out[w, 4] = T1 + cz * gx - cx * gz + tw * ny
        out[w, 5] = T2 + cx * gy - cy * gx + tw * nz
        out[w, 6], out[w, 7], out[w, 8], out[w, 9] = N, vt, vs, crr[w] * N * rad


class Ground:
    """Heights on a grid, and which surface is where."""

    def __init__(self, H, x0, y0, cell, mu=0.8, crr=0.025, kinds=None, kind_map=None):
        self.H, self.x0, self.y0, self.c = np.ascontiguousarray(H, dtype=np.float64), x0, y0, cell
        self.mu, self.crr, self.kinds, self.kind_map = mu, crr, kinds, kind_map

    def at(self, x, y):
        return height(self.H, self.x0, self.y0, self.c, float(x), float(y))

    def grip(self, p):
        if self.kind_map is None:
            return np.full(4, self.mu), np.full(4, self.crr)
        i = np.clip(((p[:, 0] - self.x0) / self.c).astype(int), 0, self.kind_map.shape[0] - 1)
        j = np.clip(((p[:, 1] - self.y0) / self.c).astype(int), 0, self.kind_map.shape[1] - 1)
        k = self.kind_map[i, j]
        return self.kinds[k, 0].copy(), self.kinds[k, 1].copy()


WHEELS = ("rwL", "rwR", "fwL", "fwR")


class Rover:
    """The rover, its motor and steering electronics, and the ground. Ask for a speed and a curve; it does the rest."""

    def __init__(self, ground, payload_kg=20.0, pos=(0, 0, None), yaw=0.0, dt=0.001, world_xml="", battery_v=None, **k):
        self.g, self.dt = ground, dt
        if pos[2] is None:
            c, s = math.cos(yaw), math.sin(yaw)
            z = max(ground.at(pos[0] + c * x - s * y, pos[1] + s * x + c * y) for x in (-0.213, 0.219) for y in (-0.30, 0.30))
            pos = (pos[0], pos[1], z + 0.003)
        self.m = m = mujoco.MjModel.from_xml_string(R.world(world_xml, payload_kg=payload_kg, pos=pos, yaw=yaw, timestep=dt, **k))
        self.d = d = mujoco.MjData(m)
        self.wb = np.array([m.body(w).id for w in WHEELS])
        self.wd = np.array([m.joint(w).dofadr[0] for w in WHEELS])
        self.sq = np.array([m.joint("steer" + s).qposadr[0] for s in "LR"])
        self.ad = [m.actuator(n).id for n in ("driveL", "driveR", "servoL", "servoR")]
        self.ten = {n: m.tendon(n).id for n in ("rubber_rL", "rubber_rR", "rubber_fL", "rubber_fR")}
        self.full = np.array([2.1e-3 + 1.5e-3] * 2 + [1.1e-3 + 1.5e-3] * 2)
        self.base = m.body("base").id
        self.z, self.out = np.zeros((4, 3)), np.zeros((4, 10))
        self.vel = np.zeros((4, 6))
        self.want_v = self.want_c = self.v_ramp = self.c_ramp = 0.0
        self.integ, self.duty, self.amps = np.zeros(2), np.zeros(2), np.zeros(2)
        self.volts0 = R.BATTERY_V if battery_v is None else battery_v
        self.volts, self.batt_a, self.estop, self.tick, self.t = self.volts0, 0.0, False, 0, 0.0
        self.acc_max, self.house_w = 0.6, 50.0                                    # m/s2 asked of the motors; W for computer and cameras
        mujoco.mj_forward(m, d)

    # ---- what the driver (or the planner) calls
    def command(self, v, curve):
        self.want_v, self.want_c = float(v), float(np.clip(curve, -R.MAX_CURVE, R.MAX_CURVE))

    @property
    def pose(self):
        q = self.d.qpos
        yaw = math.atan2(2 * (q[3] * q[6] + q[4] * q[5]), 1 - 2 * (q[5] ** 2 + q[6] ** 2))
        return np.array([q[0], q[1], yaw])

    @property
    def speed(self):
        x = self.pose
        return float(self.d.qvel[0] * math.cos(x[2]) + self.d.qvel[1] * math.sin(x[2]))

    def _control(self):
        """100 times a second, as on the RoboClaw and the servo board."""
        h = 0.01
        self.c_ramp += np.clip(self.want_c - self.c_ramp, -4.0 * h, 4.0 * h)
        top = TOP_V / (1 + abs(self.c_ramp) * R.REAR_TRACK / 2)                   # slow down in a turn, or the outside motor cannot keep up
        v = np.clip(self.want_v, -top, top)
        self.v_ramp += np.clip(v - self.v_ramp, -self.acc_max * h, self.acc_max * h)
        a, b = R.ackermann(self.c_ramp)
        self.d.ctrl[self.ad[2]], self.d.ctrl[self.ad[3]] = a, b
        w = self.d.qvel[self.wd[:2]]
        tgt = self.v_ramp * np.array([1 - self.c_ramp * R.REAR_TRACK / 2, 1 + self.c_ramp * R.REAR_TRACK / 2]) / (R.WHEEL_R - 0.0014)
        err = tgt - w
        ff = R.KE * tgt / self.volts
        raw = ff + 0.10 * err + self.integ
        self.duty = np.clip(raw, -1, 1)
        self.integ += np.where(np.abs(raw) < 1, 0.35 * err * h, 0)
        if self.want_v == 0 and abs(self.v_ramp) < 1e-6 and np.abs(w).max() < 0.05:
            self.integ *= 0.98

    def step(self):
        m, d = self.m, self.d
        mujoco.mj_step1(m, d)                                                     # places and speeds as they are now
        if self.tick % 10 == 0:
            self._control()
        w = d.qvel[self.wd[:2]]
        if self.estop:                                                            # relays open, each motor shorted through 1 ohm
            self.amps = -R.KE * w / (R.R_OHM + R.BRAKE_OHM)
            self.batt_a = self.house_w / self.volts
        else:
            self.amps = np.clip((self.duty * self.volts - R.KE * w) / R.R_OHM, -R.LIMIT_A, R.LIMIT_A)
            self.batt_a = float(np.sum(np.maximum(self.duty * self.amps, 0))) + self.house_w / self.volts
        self.volts = self.volts0 - self.batt_a * R.BATTERY_OHM
        d.ctrl[self.ad[0]], d.ctrl[self.ad[1]] = R.KT * self.amps
        # tyres
        pos, axis = d.xpos[self.wb], d.xmat[self.wb][:, [1, 4, 7]]
        for i, b in enumerate(self.wb):
            mujoco.mj_objectVelocity(m, d, mujoco.mjtObj.mjOBJ_XBODY, b, self.vel[i], 0)
        mu, crr = self.g.grip(pos)
        tyres(pos, axis, self.vel[:, 3:], self.vel[:, :3], d.qvel[self.wd], None, self.g.H, self.g.x0, self.g.y0, self.g.c, mu, crr, self.dt, self.z, self.out,
              R.WHEEL_R, R.TREAD / 2, K1, DAMP, CORNER, PATCH, ANG)
        F = self.out[:, :3]
        arm = pos - d.xipos[self.wb]
        d.xfrc_applied[self.wb, :3] = F
        d.xfrc_applied[self.wb, 3:] = self.out[:, 3:6] + np.cross(arm, F)
        m.dof_frictionloss[self.wd] = self.out[:, 9] + np.array([R.GEAR_NM, R.GEAR_NM, 0.01, 0.01])
        mujoco.mj_step2(m, d)
        self.tick += 1
        self.t = d.time

    @property
    def loads(self):
        return self.out[:, 6]

    @property
    def travel_left(self):
        """mm each wheel can still move up before its rubber stop starts to squash (minus: squashing), rear L R, front L R."""
        L = self.d.ten_length
        return np.array([L[self.ten[n]] * 1000 - 15.5 for n in self.ten])
