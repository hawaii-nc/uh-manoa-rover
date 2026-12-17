"""rover_3d.html: the rover in 3D in a web page, by build stage, with what each part joins to.

    python cad/page_v6_2.py

One file, nothing to install. It needs the internet once, for the three.js drawing library.
"""
import base64
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import parts_data as P  # noqa: E402
import motion  # noqa: E402
from export_v6_2 import read_brep, read_look  # noqa: E402
from images_v6_2 import drive_move, front_move  # noqa: E402
from make_parts_list import SCREW_CAD, load  # noqa: E402

WORK = os.environ.get("ROVER_V6_2_WORK", os.path.expanduser("~/rover_v6_2_work"))
MORE_SCREWS = {"M5 x 16": ("steer_stop_left", "steer_stop_right", "pillow_back_screw"), "M5 x 12": ("servo_bracket_screw", "arm_support_screw", "axle_guide_screw", "axle_stop_screw"),
               "M5 x 10 button": ("bump_stop_front_screw", "bump_stop_rear_screw"), "M5 x 8 button": ("spring_cap_screw",), "M4 x 16 flat": ("hinge_screw", "lid_hinge_screw"),
               "M3 x 12": ("latch_screw",), "M4 x 16 button": ("strap_bolt", "lid_strap_bolt")}
STEP_PARTS = [  # build steps in the order of parts_data.JOINS: the parts each one joins, and the screws
    ("drive_bearing", "drive_plate_inner", "drive_plate_outer"), ("arm_bush", "drive_plate"), ("gobilda", "drive_plate_motor", "drive_motor_screw"), ("drive_coupler", "gobilda"),
    ("spring_foot", "drive_spacer20_left_1", "drive_spacer20_left_2", "drive_spacer20_right_1", "drive_spacer20_right_2"), ("drive_plate", "drive_spacer", "drive_tie"),
    ("drive_heel", "drive_spacer20_left_5", "drive_spacer20_right_5", "drive_plate_inner", "drive_plate_outer"), ("drive_shaft", "drive_bearing", "drive_coupler"),
    ("drive_tie", "drive_heel", "drive_plate"), ("drive_hex_spacer", "drive_shaft"), ("wheel_hub", "wheel_tyre", "wheel_rim", "wheel_bolt"), ("wheel_", "drive_shaft"),
    # 2
    ("rail_long", "rail_cross", "bracket_"), ("rail_sub", "bracket_sub", "rail_cross_2", "rail_cross_3"), ("spring_cap", "bump_stop_rear", "rail_long"),
    ("arm_rod", "arm_support", "arm_washer", "drive_plate", "arm_bush"), ("arm_support", "rail_long", "rail_sub"), ("spring_rear", "spring_foot", "spring_cap"),
    # 3
    ("kingpin_bearing", "kingpin_plate"), ("kingpin_plate", "kingpin_shim", "kingpin_bolt", "front_axle_beam", "spring_seat"), ("pivot_plate", "pivot_strap", "pivot_bolt", "front_axle_beam"),
    ("pillow_block", "pillow_bolt", "pillow_nut", "pivot_plate"), ("knuckle", "kingpin_screw", "kingpin_nut", "kingpin_washer", "kingpin_bearing"), ("steer_stop", "kingpin_plate_top"),
    ("front_wheel",), ("front_wheel", "stub_axle", "knuckle"), ("servo_left", "servo_right", "servo_bracket_left", "servo_bracket_right"), ("servo_bracket", "front_axle_beam"),
    ("servo_horn", "pushrod", "knuckle"), ("pillow_back", "rail_cross_2"), ("axle_guide", "rail_cross_4"), ("axle_stop", "rail_long"),
    ("pivot_rod", "rod_collar", "pillow_block", "pillow_back", "axle_guide"), ("spring_front", "spring_ring", "bump_stop_front", "spring_seat", "rail_long"),
    # 4
    ("rail_long", "rail_cross"), ("floor_", "gland_"), ("board_", "rail_cross_3", "rail_cross_4"),
    ("board_electronics", "fuse_block", "motor_controller", "main_relay", "brake_res", "jetson", "usb_hub", "pca9685", "buffer", "imu_", "servo_supply", "stop_relay", "terminal", "key_post"),
    ("battery_strip", "footman", "board_screw_rail", "board_screw_floor", "rail_cross_1", "rail_cross_2"), ("battery_", "strap_battery", "footman"),
    ("battery_12v", "main_key", "key_post", "fuse_block"), ("fuse_block", "main_relay", "motor_controller", "gobilda"), ("fuse_block", "jetson"),
    ("fuse_block", "stop_relay", "servo_supply", "servo_left", "servo_right"),
    # 5
    ("tub_", "floor_", "fender_"), ("corner_post", "deck_post", "rail_"), ("deck_", "corner_post"), ("bumper", "roller_switch", "rail_cross_4"), ("charge_", "inlet_", "tub_RL"),
    # 6
    ("hood_",), ("depth_cam", "end_pod", "corner_pod", "camera_retainer"), ("hinge_", "lid_hinge"), ("latch_", "lid_latch"), ("strap_bolt", "lid_strap"), ("tote_", "deck_beam_1", "deck_beam_4")]
assert len(STEP_PARTS) == len(P.JOINS), (len(STEP_PARTS), len(P.JOINS))
LIDS = ("hood_", "estop_", "end_pod_", "corner_pod_", "depth_cam_", "usb_c_plug_", "camera_retainer_", "lid_")
HOW = {"owned": "have", "buy": "buy", "cut": "cut", "print": "print", "fastener": "screw"}


def stage_of(m):
    n, g = m["name"], m["group"]
    if g == "rear drive" or n.startswith(("arm_bush", "spring_foot")):
        return 1
    if n.startswith(("rail_", "bracket_", "arm_", "spring_rear", "spring_cap", "bump_stop_rear")):
        return 2
    if g in ("front steering", "suspension") or n == "front_axle_beam":
        return 3
    if n.startswith(LIDS + ("tote_", "latch_", "hinge_", "strap_bolt")):
        return 6
    if g == "electronics" and not n.startswith(("bay_fan", "charge_")) or n.startswith(("floor_", "key_post")):
        return 4
    return 5


def apart(m):
    """Where a part goes when pulled apart, mm."""
    n, st = m["name"], stage_of(m)
    cy = (m["min"][1] + m["max"][1]) / 2
    s = 1 if cy > 0 else -1
    left = n.replace("right", "left")

    def pick(*table):
        return next((v for k, v in table if n.startswith(k)), None)

    if st == 1:
        v = drive_move(left)
        return [v[0], s * (v[1] + 165), v[2]]
    if st == 2:
        v = pick(("rail_sub", (0, 0, 60)), ("bracket_sub", (0, 0, 95)), ("bracket_", (0, 0, 60)), ("arm_support", (0, 0, -45)), ("arm_", (0, 0, -95)), ("spring_rear", (0, 110, -20)),
                 ("spring_cap_screw", (0, 110, -5)), ("spring_cap", (0, 110, 25)), ("bump", (0, 60, 10)))
        return [v[0], s * v[1], v[2]] if v else [0, 0, 0]
    if st == 3:
        v = pick(("pivot_rod", (0, 0, 190)), ("rod_", (0, 0, 190)), ("pillow_back", (0, 0, 120)), ("pillow", (0, 0, 110)), ("pivot_p", (0, 0, 60)), ("pivot_b", (0, 0, 90)), ("pivot_s", (0, 0, -50)),
                 ("axle_guide", (90, 0, 60)), ("front_axle_beam", (0, 0, 0)))
        if v:
            return list(v)
        v = front_move(left)
        return [v[0], s * v[1], v[2]]
    if n.startswith("deck_beam"):
        return [0, 0, 170]
    if n.startswith(("deck_post", "corner_post")):
        return [0, s * 60, 90]
    if st == 4:
        return [0, 0, pick(("floor_", -40), ("gland", 40), ("board_nut", -40), ("board_screw", 300), ("board_", 70), ("battery_strip", 70), ("footman", 110), ("strap", 330), ("", 190))]
    if st == 6:
        if n.startswith(("hinge_", "latch_", "strap_bolt")):
            return [0, s * 120, 0] if n.startswith("strap") else [-120 if n.startswith("hinge") else 120, 0, 0]
        v = [0, 0, 620] if n.startswith(LIDS) else [0, 0, 330]
        return [-120 if n.startswith("lid_hinge") else 120 if n.startswith("lid_latch") else 0, s * 120 if n.startswith("lid_strap") else 0, v[2]]
    if n.startswith(("tub_", "fender", "inlet", "charge", "fan", "bay_fan")):
        return [(-1 if (m["min"][0] + m["max"][0]) < 0 else 1) * 160, s * 190, 0]
    return [130 if n.startswith(("bumper", "roller")) else 0, 0, 0]


def facts(m):
    """Plain name, spec, price text, what it joins to, the note."""
    n = m["name"]
    for size, pre in {**SCREW_CAD}.items():
        if n.startswith(pre):
            r = next(x for x in P.SCREWS if x[1] == size)
            return size + " screw", r[2], "", r[3], ""
    for size, pre in MORE_SCREWS.items():
        if n.startswith(pre) and "nut" not in n:
            return size + " screw", "socket head", "", "", ""
    if n.startswith("stub_axle"):
        return ("Washer, 22 mm" if "washer" in n else "Thin lock nut, 1/2-13"), "", "", "Front axle bolt, behind the knuckle", ""
    if m["how"] == "fastener":
        return ("M8 " if "kingpin_nut" in n or "washer" in n else "") + ("Washer" if "washer" in n else "Nut" if "nut" in n else "Screw"), "", "", "", ""
    if m["how"] == "print":
        d = load("print", "print_list.json")
        i, g = next((i, q) for i, q in enumerate(d["parts"]) if n in q["cad"])
        on = sorted({p["plate"] for p in d["plates"] for q in p["parts"] if q["i"] == i})
        return g["label"], f"Plate {', '.join(on)}, file print/{g['file']}. {g['up']}", "", "", ""
    for r in P.BUY:
        if r[14] and n.replace("lid_hinge", "hinge_body_").replace("lid_latch", "latch_body_").replace("pillow_back", "pillow_block").startswith(tuple(r[14])):
            return r[2], r[4], f"${r[7]:.2f} each" + (", my estimate" if r[8] == "est" else "") if r[1] != "HAVE" and r[6] == r[5] else "", r[12], r[13]
    return n.replace("_", " ").capitalize(), "", "", "", ""


def main():
    model = json.load(open(os.path.join(WORK, "parts.json")))
    blob, parts, off = [], [], 0
    look = json.load(open(os.path.join(WORK, "looks.json")))
    for m in model:
        VV, TT, pc, nv = [], [], [], 0                                          # a part can be several pieces, each its own colour
        for k, col, al in look[m["name"]]:
            v, t = (read_brep(m["name"]) if k is None else read_look(m["name"], k)).tessellate(*((0.35, 0.5) if k is None else (0.15, 0.6)))
            VV.append(np.array([tuple(q) for q in v]))
            TT.append(np.array(t) + nv)
            nv += len(VV[-1])
            pc.append([len(TT[-1]), col] + ([al] if al < 1 else []))
        V, T = np.concatenate(VV), np.concatenate(TT)
        q = np.round(V * 10).astype("<i2").tobytes()                       # tenths of a millimetre
        i = T.astype("<u2" if len(V) < 65536 else "<u4").tobytes()
        pad = (-len(q) - len(i)) % 4
        blob.append(q + i + b"\0" * pad)
        nm, spec, price, joins, note = facts(m)
        steps = [k for k, pre in enumerate(STEP_PARTS, 1) if m["name"].startswith(pre)]
        h = "wood" if m["name"].startswith(("board_electronics", "battery_strip")) else HOW[m["how"]]
        parts.append(dict(n=m["name"], h=h, k=motion.kind(m["name"]), s=stage_of(m), a=apart(m), o=off, v=len(V), t=len(T), nm=nm, sp=spec, pr=price, j=joins, w=note, st=steps, c=pc))
        off += len(blob[-1])
    cost = load("research", "cost.json")
    ts = [round(-1 + k / 10, 1) for k in range(21)]                          # the wheels' travel in 21 steps
    ride = {motion.kind(m["name"]): [[round(float(v), 5) for row in motion.matrix(m["name"], t) for v in row] for t in ts] for m in model if motion.kind(m["name"])}
    data = dict(parts=parts, ride=ride, stages=[dict(n=n.split(" ", 1)[1], c=cost["totals"][str(k)]) for k, n in P.STAGES.items()], total=cost["total"], est=cost["estimates"],
                steps=[dict(n=n, s=s, a=a, b=b, w=w, o=o) for s, n, a, b, w, o in P.JOINS])
    html = open(os.path.join(HERE, "page_v6_2.html")).read()
    html = html.replace("/*DATA*/null", json.dumps(data, separators=(",", ":")).replace("</", "<\\/")).replace("/*MESH*/", base64.b64encode(b"".join(blob)).decode())
    p = os.path.join(ROOT, "rover_3d.html")
    open(p, "w").write(html)
    print("triangles", sum(x["t"] for x in parts), "file MB", round(len(html) / 1e6, 1))


if __name__ == "__main__":
    main()
