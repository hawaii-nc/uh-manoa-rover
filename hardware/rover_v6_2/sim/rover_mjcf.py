"""The rover as a physics model, built from the CAD: weights, springs, rubber stops, motors, servos, tyres.

    python sim/rover_mjcf.py            prints the weights and writes out/.../sim/rover.xml for a look

Physics engine: MuJoCo 3.9 (Google DeepMind, Apache 2.0). It runs on the processor, needs no graphics card and no Blender.

Same frame as the CAD, in metres: x forward, y left, z up. The model is drawn standing with 20 kg aboard, ground at -0.022.

How each thing is modelled
  weights     every CAD part's volume times its material, or the maker's weight; wires and small parts bring the empty
              rover to 25 kg, the figure research/structure.md uses. WEIGH THE REAL ONE.
  rear arm    swings on its rod; two springs that only push (4.90 N/mm each, 76.2 mm free); a rubber stop over the axle
  front beam  tips about the third pillow block and rocks about its rod; one spring (9.98 N/mm) and one rubber stop a side
  steering    two knuckles, each with its own servo: 5.4 N m at most, about 10 rad/s
  motors      12 V DC motor model from the maker's numbers: 60 rpm free, 13.06 N m stall at 9.2 A, held to 4.5 A by the RoboClaw
  tyres       in tyre.py: springy tread, grip limit, rolling drag. Here the wheels are only drawn, they touch nothing themselves
Not modelled: soft ground that sinks, tyres that bulge, wires, flex of the frame, groceries that slide.
"""
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
CAD = os.path.join(HERE, "..", "cad")
WORK = os.environ.get("ROVER_V6_2_WORK", os.path.expanduser("~/rover_v6_2_work"))
SIM = os.path.join(WORK, "sim")
GEO = os.path.join(HERE, "geometry.json")        # written by cad_to_sim.py from the CAD, so this file needs no CAD package

EMPTY_KG = 25.0
STAND = 0.022
WHEEL_R, TREAD = 0.0762, 0.0353
STALL_NM, STALL_A, FREE_RPM, FREE_A, VOLTS = 13.06, 9.2, 60.0, 0.25, 12.0
LIMIT_A, BATTERY_V, BATTERY_OHM = 4.5, 12.8, 0.05
SERVO_NM, SERVO_RAD_S = 5.4, 10.5
BRAKE_OHM = 1.0
WHEELBASE, KINGPIN_TRACK, REAR_TRACK = 0.440, 0.532, 0.5628
STEER_IN, STEER_OUT = math.radians(42.0), math.radians(25.5)          # one degree inside the steel stops

R_OHM = VOLTS / STALL_A
KT = STALL_NM / (STALL_A - FREE_A)               # N m at the wheel per amp, gearbox losses inside it
GEAR_NM = KT * FREE_A                            # the gearbox's own drag
ROTOR = 0.05                                     # kg m2, the motor's spinning inside seen through the 99.5 gearbox, a guess
KE = (VOLTS - FREE_A * R_OHM) / (FREE_RPM * 2 * math.pi / 60)

DENSITY = {"print": 1.09, "cut": 2.70, "fastener": 7.85, "buy": 4.0, "owned": 2.0}      # g/cm3; prints: slicer weight over volume
WEIGHT = {  # kg each, maker's figure or a fair guess, by name
    "battery_12v": 2.6, "jetson_xavier": 0.67, "gobilda_5203": 0.486, "wheel_tyre": 0.17, "wheel_rim": 0.15, "wheel_valve": 0.0, "front_wheel_tyre": 0.17, "front_wheel_rim": 0.15, "front_wheel_valve": 0.0,
    "depth_cam": 0.075, "tote_crate": 1.55, "servo_left": 0.078, "servo_right": 0.078, "fuse_block": 0.23, "motor_controller": 0.061, "main_relay": 0.03, "stop_relay": 0.15, "usb_hub": 0.16,
    "pca9685": 0.009, "buffer_board": 0.01, "imu": 0.003, "servo_supply": 0.06, "terminal_strip": 0.03, "brake_resistor": 0.014, "key_post": None, "main_key": 0.02, "charge_socket": 0.015, "bay_fan": 0.02,
    "estop_button": 0.05, "estop_contact": 0.015, "gland": 0.012, "strap_battery": 0.03, "usb_c_plug": 0.01, "drive_coupler": 0.054, "pillow": 0.11, "arm_support": 0.037, "spring_rear": 0.018, "spring_front": 0.045,
    "bump_stop": 0.006, "drive_shaft": 0.050, "wheel_hub": 0.05, "arm_bush": 0.002, "roller_switch": 0.002}
PLY = 0.55


def weight(m):
    n = m["name"]
    for k, w in WEIGHT.items():
        if n.startswith(k) and w is not None and not n.startswith(("charge_socket_plate", "pillow_bolt", "pillow_nut", "arm_support_screw", "pillow_back_screw", "pillow_back_washer", "bump_stop_front_screw", "bump_stop_rear_screw")):
            return w
    if n.startswith(("board_electronics", "battery_strip")):
        return m["vol_cm3"] * PLY / 1000
    if n.startswith(("drive_bearing", "wheel_bearing", "front_wheel_bearing", "kingpin_bearing", "stub_axle", "pivot_rod", "arm_rod", "drive_tie", "latch", "lid_", "hinge", "footman")):
        return m["vol_cm3"] * 7.85 / 1000
    if n.startswith(("bracket_", "drive_spacer", "wheel_collar", "front_wheel_spacer", "rod_collar", "drive_hex")):
        return m["vol_cm3"] * 2.7 / 1000
    return m["vol_cm3"] * DENSITY[m["how"]] / 1000


def body_of(n):
    """Which moving body of the model a CAD part belongs to."""
    s = "L" if "left" in n else "R"
    if n.startswith(("wheel_", "drive_shaft", "drive_hex_spacer")):
        return "rw" + s
    if n.startswith(("drive_", "gobilda_", "arm_bush", "arm_washer", "spring_foot_")):
        return "arm" + s
    if n.startswith("front_wheel_"):
        return "fw" + s
    if n.startswith(("knuckle_", "stub_axle", "kingpin_screw", "kingpin_nut", "kingpin_washer")):
        return "kn" + s
    if n.startswith(("front_axle_beam", "kingpin_", "pivot_", "pillow_b", "pillow_n", "steer_stop", "servo_left", "servo_right", "servo_bracket", "servo_horn", "pushrod_", "rod_collar_1", "rod_collar_2", "spring_seat_")) \
            and not n.startswith("pillow_back"):
        return "axle"
    return "base"


def masses(parts):
    """body -> (kg, centre, inertia about the centre), each part taken as a solid box of its own size."""
    acc = {}
    for m in parts:
        w = weight(m)
        lo, hi = np.array(m["min"]) / 1000, np.array(m["max"]) / 1000
        c, d = (lo + hi) / 2, hi - lo
        i = w / 12 * np.array([d[1] ** 2 + d[2] ** 2, d[0] ** 2 + d[2] ** 2, d[0] ** 2 + d[1] ** 2])
        acc.setdefault(body_of(m["name"]), []).append((w, c, np.diag(i)))
    tot = sum(w for q in acc.values() for w, _, _ in q)
    extra = EMPTY_KG - tot
    assert extra > 0, tot
    acc["base"].append((extra, np.array([0.02, 0.0, 0.20]), np.diag([extra / 12 * (0.35 ** 2 + 0.1 ** 2), extra / 12 * (0.5 ** 2 + 0.1 ** 2), extra / 12 * (0.35 ** 2 + 0.5 ** 2)])))
    out = {}
    for b, q in acc.items():
        M = sum(w for w, _, _ in q)
        c = sum(w * p for w, p, _ in q) / M
        J = sum(i + w * (np.dot(p - c, p - c) * np.eye(3) - np.outer(p - c, p - c)) for w, p, i in q)
        out[b] = (M, c, J)
    return out, tot, extra


def v3(p):
    return " ".join(f"{float(x):.6g}" for x in p)


def inertial(m, origin):
    M, c, J = m
    return f'<inertial mass="{M:.5g}" pos="{v3(c - origin)}" fullinertia="{v3([J[0, 0], J[1, 1], J[2, 2], J[0, 1], J[0, 2], J[1, 2]])}"/>'


def ackermann(curve):
    """Curvature at the rear axle's middle (1/m, left is +) -> left and right knuckle angles."""
    if abs(curve) < 1e-6:
        return 0.0, 0.0
    r = 1 / curve
    h = KINGPIN_TRACK / 2
    return math.atan(WHEELBASE / (r - h)) if abs(r - h) > 1e-6 else math.pi / 2, math.atan(WHEELBASE / (r + h))


MAX_CURVE = 1 / (WHEELBASE / math.tan(STEER_IN) + KINGPIN_TRACK / 2)


def rover_xml(payload_kg=20.0, payload_z=0.11, payload_y=0.0, cameras=True, pos=(0, 0, 0), yaw=0.0, name=""):
    """MJCF for the rover alone: (body xml, tendons, actuators, sensors)."""
    g = json.load(open(GEO))
    body, _, _ = masses(g["parts"])
    P = {k: np.array(v) / 1000 for k, v in g["points"].items()}
    z0 = pos[2] + STAND
    o = np.zeros(3)
    x = [f'<body name="base{name}" pos="{pos[0]:.4f} {pos[1]:.4f} {z0:.4f}" euler="0 0 {math.degrees(yaw):.4f}"><freejoint name="root{name}"/>', inertial(body["base"], o)]
    x.append('<site name="imu" pos="0 0 0.17" size="0.005"/>')
    # solid shapes of the body, for touching things
    x.append('<geom class="shell" type="box" pos="0 0 0.345" size="0.345 0.245 0.205"/>')
    x.append('<geom class="shell" type="box" pos="0.362 0 0.100" size="0.010 0.210 0.0125"/>')
    x.append('<geom class="shell" type="box" pos="0 0.2245 0.139" size="0.320 0.010 0.010"/><geom class="shell" type="box" pos="0 -0.2245 0.139" size="0.320 0.010 0.010"/>')
    x.append('<geom class="shell" name="guide" type="box" pos="0.2918 0 0.101" size="0.0032 0.033 0.046"/>')
    if payload_kg > 0:                                                             # groceries, spread over the crate
        d = np.array([0.40, 0.28, min(0.20, 2 * payload_z)])
        i = payload_kg / 12 * np.array([d[1] ** 2 + d[2] ** 2, d[0] ** 2 + d[2] ** 2, d[0] ** 2 + d[1] ** 2])
        x.append(f'<body name="groceries" pos="0 {payload_y} {0.265 + payload_z:.4f}"><inertial mass="{payload_kg}" pos="0 0 0" diaginertia="{v3(i)}"/><site name="groceries" size="0.005"/></body>')
    else:
        x.append('<site name="groceries" pos="0 0 0.3" size="0.005"/>')
    if cameras:
        for n, (p, nm) in g["cameras"].items():
            p, f = np.array(p) / 1000, np.array(nm)
            right = np.cross(f, [0, 0, 1])
            right /= np.linalg.norm(right)
            up = np.cross(right, f)
            x.append(f'<camera name="{n}" pos="{v3(p + 0.004 * f)}" xyaxes="{v3(right)} {v3(up)}" fovy="58"/>')
    ten, act = [], []
    for s, sg in (("L", 1), ("R", -1)):
        m = lambda p: np.array(p) * [1, sg, 1]                                     # noqa: E731
        # ---- rear arm
        pv = m(P["rear_pivot"])
        x.append(f'<body name="arm{s}" pos="{v3(pv)}">{inertial(body["arm" + s], pv)}<joint name="arm{s}" type="hinge" axis="0 1 0" range="{g["arm_range"][0]} {g["arm_range"][1]}" damping="0.6" frictionloss="0.15"/>')
        x.append(f'<geom class="shell" type="capsule" fromto="{v3(np.array([0, 0, -.004]))} {v3(m(P["rear_axle"]) - pv + [0.02, -sg * 0.065, -0.006])}" size="0.014"/>')
        for i in (1, 2):
            x.append(f'<site name="foot{s}{i}" pos="{v3(m(P[f"rear_foot_{i}"]) - pv)}" size="0.004"/>')
        x.append(f'<site name="rub{s}" pos="{v3(m(P["rear_rubber_low"]) - pv)}" size="0.004"/>')
        ax = m(P["rear_axle"])
        x.append(f'<body name="rw{s}" pos="{v3(ax - pv)}">{inertial(body["rw" + s], ax)}<joint name="rw{s}" type="hinge" axis="0 1 0" armature="{ROTOR}" frictionloss="{GEAR_NM:.3f}"/><geom class="tyre" name="tyre_r{s}"/><site name="rwc{s}" size="0.003"/></body></body>')
        for i in (1, 2):
            x.append(f'<site name="cap{s}{i}" pos="{v3(m(P[f"rear_cap_{i}"]))}" size="0.004"/>')
            ten.append(f'<spatial name="spring_r{s}{i}" stiffness="4900" springlength="{g["rear_free"] / 1000} 9" damping="22"><site site="foot{s}{i}"/><site site="cap{s}{i}"/></spatial>')
        x.append(f'<site name="rubtop{s}" pos="{v3(m(P["rear_rubber_top"]))}" size="0.004"/>')
        ten.append(f'<spatial name="rubber_r{s}" stiffness="120000" springlength="{g["rear_rubber_len"] / 1000} 9"><site site="rub{s}"/><site site="rubtop{s}"/></spatial>')
        act.append(f'<motor name="drive{s}" joint="rw{s}" ctrllimited="false"/>')
        # ---- tops of the front spring and rubber, on the side rail
        x.append(f'<site name="ftop{s}" pos="{v3(m(P["front_cap"]))}" size="0.004"/><site name="frubtop{s}" pos="{v3(m(P["front_rubber_top"]))}" size="0.004"/>')
    # ---- front axle: tips, then rocks
    bk = P["front_pivot"]
    x.append(f'<body name="axle" pos="{v3(bk)}" euler="0 {-g["axle_tip_deg"]:.5f} 0">')
    Rt = np.array(g["axle_rot"])                                                  # frame -> axle body, the rod along x
    loc = lambda p: Rt @ (np.array(p) - bk)                                       # noqa: E731
    M, c, J = body["axle"]
    J2 = Rt @ J @ Rt.T
    x.append(f'<inertial mass="{M:.5g}" pos="{v3(loc(c))}" fullinertia="{v3([J2[0, 0], J2[1, 1], J2[2, 2], J2[0, 1], J2[0, 2], J2[1, 2]])}"/>')
    x.append(f'<joint name="tip" type="hinge" axis="0 -1 0" range="{g["tip_range"][0]} {g["tip_range"][1]}" damping="0.8" frictionloss="0.2"/><joint name="rock" type="hinge" axis="1 0 0" range="-6 6" damping="0.4" frictionloss="0.05"/>')
    x.append(f'<geom class="shell" type="box" pos="{v3(loc(P["beam_mid"]))}" size="0.010 0.236 0.020"/>')
    for s, sg in (("L", 1), ("R", -1)):
        m = lambda p: np.array(p) * [1, sg, 1]                                     # noqa: E731
        kp = loc(m(P["kingpin"]))
        x.append(f'<site name="fseat{s}" pos="{v3(loc(m(P["front_seat"])))}" size="0.004"/><site name="fpeg{s}" pos="{v3(loc(m(P["front_peg"])))}" size="0.004"/>')
        x.append(f'<geom class="shell" type="cylinder" pos="{v3(loc(m(P["kingpin_low"])))}" size="0.015 0.006"/>')
        ten.append(f'<spatial name="spring_f{s}" stiffness="9980" springlength="{g["front_free"] / 1000} 9" damping="45"><site site="fseat{s}"/><site site="ftop{s}"/></spatial>')
        ten.append(f'<spatial name="rubber_f{s}" stiffness="120000" springlength="{g["front_rubber_len"] / 1000} 9"><site site="fpeg{s}"/><site site="frubtop{s}"/></spatial>')
        M, c, J = body["kn" + s]
        lim = (math.degrees(-STEER_OUT) - 1, math.degrees(STEER_IN) + 1) if sg > 0 else (math.degrees(-STEER_IN) - 1, math.degrees(STEER_OUT) + 1)
        J2 = Rt @ J @ Rt.T
        x.append(f'<body name="kn{s}" pos="{v3(kp)}"><inertial mass="{M:.5g}" pos="{v3(loc(c) - kp)}" fullinertia="{v3([J2[0, 0], J2[1, 1], J2[2, 2], J2[0, 1], J2[0, 2], J2[1, 2]])}"/>'
                 f'<joint name="steer{s}" type="hinge" axis="0 0 1" range="{lim[0]:.2f} {lim[1]:.2f}" damping="{SERVO_NM / SERVO_RAD_S:.3f}" frictionloss="0.08" armature="0.004"/>')
        wc = loc(m(P["front_wheel"]))
        M, c, J = body["fw" + s]
        x.append(f'<body name="fw{s}" pos="{v3(wc - kp)}"><inertial mass="{M:.5g}" pos="0 0 0" diaginertia="{v3([J[0, 0], J[1, 1], J[2, 2]])}"/><joint name="fw{s}" type="hinge" axis="0 1 0" damping="0.002" frictionloss="0.01"/>'
                 f'<geom class="tyre" name="tyre_f{s}"/></body></body>')
        act.append(f'<general name="servo{s}" joint="steer{s}" gaintype="fixed" gainprm="60" biastype="affine" biasprm="0 -60 0" forcelimited="true" forcerange="-{SERVO_NM} {SERVO_NM}"/>')
    x.append("</body></body>")
    return "\n".join(x), "\n".join(ten), "\n".join(act)


DEFAULTS = f"""
<default>
  <default class="shell"><geom contype="2" conaffinity="1" condim="3" friction="0.4 0.005 0.0001" rgba="0.9 0.89 0.86 1" group="3" mass="0"/></default>
  <default class="tyre"><geom type="cylinder" size="{WHEEL_R} {TREAD / 2}" euler="90 0 0" contype="0" conaffinity="0" rgba="0.35 0.37 0.39 1" mass="0"/></default>
  <default class="ground"><geom contype="1" conaffinity="2" condim="3" rgba="0.72 0.70 0.66 1"/></default>
</default>
"""
def world(ground_xml="", assets="", payload_kg=20.0, pos=(0, 0, 0), yaw=0.0, timestep=0.001, extra="", **k):
    b, t, a = rover_xml(payload_kg=payload_kg, pos=pos, yaw=yaw, **k)
    return f"""<mujoco model="campus_rover_v6_2"><compiler angle="degree" eulerseq="xyz" balanceinertia="true"/>
<option timestep="{timestep}" integrator="implicitfast" cone="elliptic" impratio="4"><flag multiccd="enable"/></option>
<visual><global offwidth="1280" offheight="720"/><headlight ambient="0.4 0.4 0.4"/><map znear="0.02"/></visual>{DEFAULTS}
<asset><texture name="sky" type="skybox" builtin="gradient" rgb1="0.75 0.86 0.95" rgb2="0.95 0.97 1" width="64" height="64"/>{assets}</asset>
<worldbody><light pos="0 0 6" dir="0.2 0.1 -1" directional="true"/>{ground_xml}
{b}</worldbody>
<tendon>{t}</tendon><actuator>{a}</actuator>
<sensor><accelerometer name="acc" site="groceries"/><gyro name="gyro" site="imu"/></sensor>{extra}</mujoco>"""


if __name__ == "__main__":
    g = json.load(open(GEO))
    b, tot, extra = masses(g["parts"])
    print(f"parts {tot:.1f} kg + wires, screws not drawn, glue, margin {extra:.1f} kg = {EMPTY_KG} kg empty")
    for k, (M, c, J) in sorted(b.items()):
        print(f"  {k:5s} {M:6.2f} kg at", np.round(c * 1000).astype(int), "mm")
    print("tightest turn, radius at the rear axle's middle", round(1 / MAX_CURVE, 2), "m")
