"""The labelled pictures in images/, drawn with render_cpu.py (processor only).

    python cad/images_v6_2.py [--only 03]
"""
import argparse
import json
import os
import subprocess
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import motion  # noqa: E402

WORK = os.environ.get("ROVER_V6_2_WORK", os.path.expanduser("~/rover_v6_2_work"))
M = json.load(open(os.path.join(WORK, "parts.json")))
BY = {m["name"]: m for m in M}
LOOK = json.load(open(os.path.join(WORK, "looks.json")))                   # looks_v6_2.py: what each part really looks like
HOW = {"owned": "#f2c230", "cut": "#6f8fb3", "buy": "#4a4f57", "print": "#e8833a", "fastener": "#b9bec5"}
WOOD = "#d2ab72"
SIDE = ("left", "right")


def pieces(n):
    """(name of the triangle file, colour, alpha) for everything one part is drawn from."""
    return [(n if k is None else f"{n}@{k}", c, a) for k, c, a in LOOK[n]]


def items(test, move=None, how=False, alpha=None):
    out = []
    for m in M:
        if test(m):
            for n, c, al in pieces(m["name"]):
                d = dict(name=n, color=(WOOD if n.startswith(("board_elec", "battery_strip")) else HOW[m["how"]]) if how else c)
                if move:
                    d["move"] = move(m["name"])
                if alpha or al < 1:
                    d["alpha"] = alpha or al
                out.append(d)
    return out


def lab(name, text, move=None, f=(.5, .5, .5)):
    """f: where on the part the dot goes, 0 to 1 along its box in x, y, z."""
    m = BY[name]
    c = [a + (b - a) * k for a, b, k in zip(m["min"], m["max"], f)]
    d = dict(text=text, at=c)
    if move:
        d["move"] = move(name)
    return d


def grp(*g):
    return lambda m: m["group"] in g


# ---------------------------------------------------------------- the left rear arm pulled apart along the axle
def drive_move(n):
    table = (("gobilda_5203", -175), ("drive_motor_screw", -75), ("drive_plate_motor", -115), ("drive_coupler", -62), ("drive_spacer40", -55),
             ("drive_plate_inner", 0), ("drive_bearing_in", -24), ("drive_hex_spacer", 60), ("drive_bearing_out", 122), ("drive_spacer20", 45), ("drive_plate_outer", 95),
             ("drive_tie_bolt", 190), ("drive_tie_nut", -120), ("drive_heel_bolt", 190), ("drive_heel_nut", -40), ("drive_shaft", 140), ("wheel_collar", 385),
             ("wheel_bolt", 160), ("wheel_hub", 245), ("wheel_bearing", 350), ("wheel_", 300), ("arm_bush_left_1", 78), ("arm_bush_left_2", 22), ("arm_bush_left_3", -92))
    for k, v in table:
        if n.startswith(k):
            return [0, v, 0]
    for k, v in (("spring_foot", (0, 45, 62)), ("spring_rear", (0, 45, 100)), ("spring_cap_screw", (0, 45, 110)), ("spring_cap", (0, 45, 150)), ("bump_stop_rear", (0, 45, 120)),
                 ("arm_rod", (120, 40, -40)), ("arm_washer", (120, 40, -40)), ("arm_support_screw", (120, 40, 12)), ("arm_support", (120, 40, 12))):
        if n.startswith(k):
            return list(v)
    return [0, 0, 0]


def left_drive(m):
    n = m["name"]
    return "left" in n and (m["group"] == "rear drive" or n.startswith(("arm_", "spring_foot", "spring_rear", "spring_cap", "bump_stop_rear")))


def left_drive_only(m):
    """Stage 1: what you can build on the bench, before there is a frame."""
    return left_drive(m) and not m["name"].startswith(("arm_rod", "arm_s", "arm_w", "spring_rear", "spring_cap", "bump_"))


def front_move(n):
    table = (("kingpin_bolt_nut", (0, 0, -70)), ("kingpin_bolt", (0, 0, 120)), ("kingpin_plate_top", (0, 0, 75)), ("kingpin_shim_top", (0, 0, 45)),
             ("kingpin_plate_bottom", (0, 0, -50)), ("kingpin_shim_bottom", (0, 0, -25)), ("kingpin_bearing_top", (0, 55, 45)),
             ("kingpin_bearing_bottom", (0, 55, -25)), ("kingpin_screw_top", (0, 0, 125)), ("kingpin_screw_bottom", (0, 0, -80)),
             ("kingpin_washer_top", (0, 55, 25)), ("kingpin_washer_bottom", (0, 55, -10)), ("kingpin_nut", (0, 55, 0)),
             ("steer_stop_nut", (0, 0, 60)), ("steer_stop", (0, 0, 115)), ("knuckle", (0, 55, 0)), ("stub_axle_nut", (0, 20, 0)), ("stub_axle_washer", (0, 38, 0)), ("stub_axle", (0, 330, 0)),
             ("front_wheel_shim_left_3", (0, 285, 0)), ("front_wheel_bearing_left_2", (0, 265, 0)), ("front_wheel_spacer", (0, 130, 0)), ("front_wheel_bearing", (0, 105, 0)), ("front_wheel_shim", (0, 85, 0)),
             ("front_wheel", (0, 185, 0)), ("servo_bracket_screw", (110, 0, 0)), ("servo_bracket", (60, 0, 0)), ("servo_horn", (130, 0, -40)),
             ("servo", (130, 0, -15)), ("pushrod", (130, 20, -40)))
    for k, v in (("spring_seat", (0, 0, 100)), ("spring_front", (0, 0, 150)), ("spring_ring", (0, 0, 175)), ("bump_stop_front", (0, 0, 195)), ("axle_stop", (-70, 0, 40))) + table:
        if n.startswith(k):
            return list(v)
    return [0, 0, 0]


FRONT = ("spring_seat", "spring_front", "spring_ring", "bump_stop_front", "axle_", "pillow_back")


def left_front(m):
    n = m["name"]
    return (m["group"] == "front steering" or n.startswith(FRONT)) and "left" in n or n == "front_axle_beam"


FR = ("rail_", "bracket_")
SUSP = ("arm_", "spring_", "bump_stop", "drive_", "gobilda", "wheel_")
BODY_TOP = ("hood_", "estop_", "end_pod_", "corner_pod_", "depth_cam_", "usb_c_plug_", "camera_retainer_", "lid_")
SHELL = BODY_TOP + ("tub_", "inlet_", "latch_", "hinge_", "fender_", "strap_bolt")


def skeleton(m):
    return not m["name"].startswith(SHELL + ("floor_", "tote_", "charge_", "fan_", "bay_fan", "gland_", "bumper", "roller"))


def posed(tag, names, f):
    """Copies of some parts' triangles moved by f(name, triangles), as new files next to the others."""
    from render_cpu import read_stl
    out = []
    for n, c, _ in [q for n in names for q in pieces(n)]:
        d = os.path.join(WORK, "stl")
        v = f(n, read_stl(os.path.join(d, n + ".stl"))).astype("<f4")
        a = np.zeros(len(v), dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
        a["v"] = v
        with open(os.path.join(d, f"{tag}__{n}.stl"), "wb") as h:
            h.write(b"\0" * 80 + len(v).to_bytes(4, "little") + a.tobytes())
        out.append(dict(name=f"{tag}__{n}", color=c))
    return out


def bar(tag, p0, p1, w, color):
    """A flat strap between two points at the same y."""
    p0, p1 = np.array(p0, float), np.array(p1, float)
    u = (p1 - p0) / np.linalg.norm(p1 - p0)
    s = np.cross(u, [0, 1, 0]) * w / 2
    c = [p + q + [0, y, 0] for y in (-0.8, 0.8) for p, q in ((p0 - u * 8, -s), (p1 + u * 8, -s), (p1 + u * 8, s), (p0 - u * 8, s))]
    f = [(0, 1, 2), (0, 2, 3), (4, 6, 5), (4, 7, 6), (0, 5, 1), (0, 4, 5), (1, 6, 2), (1, 5, 6), (2, 7, 3), (2, 6, 7), (3, 4, 0), (3, 7, 4)]
    v = np.array(c)[np.array(f)].astype("<f4")
    a = np.zeros(len(v), dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
    a["v"] = v
    with open(os.path.join(WORK, "stl", tag + ".stl"), "wb") as h:
        h.write(b"\0" * 80 + len(v).to_bytes(4, "little") + a.tobytes())
    return dict(name=tag, color=color)


def scenes():
    S = []

    def add(out, title, its, d, labels=(), w=1800, h=1200, **k):
        S.append(dict(out=out + ".png", w=w, h=h, dir=d, title=title, items=its, labels=list(labels), **k))

    add("01_whole_rover", "Rover v6.2, closed", items(lambda m: True), [1, .75, .5],
        [lab("depth_cam_front", "Front camera (have)"), lab("depth_cam_left", "Left camera (have)"), lab("estop_button", "Emergency stop"), lab("lid_latch_left", "Steel latch, 2"),
         lab("front_wheel_tyre_left", "Front wheel, 6 in air tyre"), lab("wheel_tyre_left", "Rear drive wheel, the same wheel"), lab("bumper_bar_left", "Bumper with switches")])
    add("02_inside", "Inside, body hidden. Yellow: you have it. Grey: buy. Blue: cut metal. Tan: plywood. Orange: 3D print", items(skeleton, how=True), [.8, .75, .7],
        [lab("drive_plate_outer_left", "Swinging arm"), lab("battery_12v", "12.8 V battery", f=(.95, .75, .9)), lab("board_electronics", "Plywood board", f=(.35, .98, .9)),
         lab("jetson_xavier", "Jetson Xavier (have)", f=(.6, .6, .95)), lab("front_axle_beam", "Front beam 2040", f=(.9, .72, .95)), lab("kingpin_plate_top_left", "Kingpin plates"),
         lab("deck_beam_3", "Deck beam, groceries sit here"), lab("main_key_xt90s", "Pull-out main key"), lab("rail_long_left", "Side rail"), lab("front_wheel_tyre_left", "6 in air wheel, 4 the same"),
         lab("wheel_tyre_left", "6 in air wheel"), lab("corner_post_front_left", "Corner post"), lab("spring_front_left", "Front spring")])
    mv = drive_move
    add("03_rear_arm_apart", "Left rear arm, pulled apart along the axle. The right side is the same, mirrored", items(left_drive, mv), [.55, .35, .45],
        [lab("gobilda_5203_left", "1  goBILDA motor (have)", mv), lab("drive_plate_motor_left", "2  Motor plate, 1/4 in", mv), lab("drive_coupler_left", "3  Clamp coupler 8 REX to 1/2 hex", mv),
         lab("drive_spacer40_left_1", "4  40 mm spacers, 4", mv), lab("drive_plate_inner_left", "5  Arm plate, 1/4 in", mv), lab("drive_spacer20_left_3", "6  20 mm spacers, 5", mv),
         lab("drive_plate_outer_left", "7  Arm plate, 1/4 in, same shape", mv), lab("drive_bearing_out_left", "8  1/2 hex bearing, one in each plate", mv),
         lab("drive_shaft_left", "9  1/2 in hex shaft, 127 mm", mv), lab("wheel_hub_left", "10  Hex wheel hub", mv), lab("wheel_tyre_left", "11  6 in air wheel", mv),
         lab("drive_tie_bolt_left_3", "12  M5 x 90 bolts, 4", mv), lab("wheel_collar_left", "13  Shaft collar", mv), lab("arm_bush_left_1", "14  Plastic sleeves, 3", mv),
         lab("arm_rod_left", "15  12 mm rod, the arm swings on it", mv), lab("arm_support_left_2", "16  Shaft supports, 2", mv), lab("spring_rear_left_1", "17  Springs, 2", mv),
         lab("spring_foot_left_1", "18  Spring foot (print)", mv), lab("spring_cap_left_1", "19  Spring cap (print)", mv), lab("bump_stop_rear_left", "20  Rubber stop", mv)], w=2200, h=1300, zoom=.85)
    near = [m["name"] for m in M if left_drive(m) and not m["name"].startswith("wheel_")]
    add("04_rear_spring_arm", "Rear arm in place, wheel taken off. The whole arm, motor and wheel swing together on the 12 mm rod",
        items(lambda m: left_drive(m) and not m["name"].startswith(("wheel_", "drive_plate_outer")) or m["name"] in ("rail_long_left", "rail_sub_left", "rail_cross_1", "rail_cross_2")
              or m["name"].startswith("bracket_sub_left")) + items(lambda m: m["name"] == "drive_plate_outer_left", alpha=.38),
        [.45, 1, .12],
        [lab("rail_long_left", "Side rail", f=(.12, 1, .5)), lab("spring_rear_left_1", "Spring"), lab("spring_rear_left_2", "Spring", f=(.5, .5, .8)), lab("bump_stop_rear_left", "Rubber stop: top of travel"),
         lab("arm_rod_left", "12 mm rod", f=(.5, 1, .5)), lab("arm_support_left_2", "Shaft support", f=(.8, 1, .9)), lab("drive_plate_outer_left", "Outer arm plate, drawn clear", f=(.5, 1, .42)),
         lab("drive_spacer20_left_5", "Stops here when the wheel hangs", f=(.5, 1, 1)),
         lab("drive_shaft_left", "Wheel goes here", f=(.5, 1, .5)), lab("spring_foot_left_2", "Spring foot (print)", f=(.5, 1, .12))], fit=near, zoom=.8)
    mv = front_move
    add("06_front_corner_apart", "Left front corner, pulled apart. The right side is the same, mirrored", items(left_front, mv), [1, -.35, .35],
        [lab("front_axle_beam", "1  2040 beam, 472 mm", f=(.5, .8, .5)), lab("kingpin_shim_top_left", "2  1/8 in shims", mv), lab("kingpin_plate_top_left", "3  Top kingpin plate, 1/4 in", mv),
         lab("kingpin_plate_bottom_left", "4  Bottom kingpin plate, 1/4 in", mv), lab("kingpin_bolt_left_1", "5  M5 x 70 bolts, 2", mv), lab("kingpin_bearing_top_left", "6  F608ZZ bearings, 2", mv),
         lab("knuckle_left", "7  Knuckle (print solid)", mv), lab("kingpin_screw_top_left", "8  M8 x 20 kingpin screws, 2", mv), lab("steer_stop_left_1", "9  M5 x 16 steering stops, 2", mv),
         lab("stub_axle_left", "10  1/2-13 x 4 in bolt", mv), lab("front_wheel_tyre_left", "11  6 in air wheel", mv),
         lab("front_wheel_bearing_left_1", "12  R8-2RS bearings, 2", mv), lab("front_wheel_spacer_left", "13  Tube between the bearings", mv), lab("servo_bracket_left", "14  Servo bracket (print)", mv),
         lab("servo_left", "15  Steering servo", mv), lab("pushrod_left", "16  Pushrod", mv), lab("spring_seat_left", "17  Spring seat (print)", mv), lab("spring_front_left", "18  Front spring", mv),
         lab("spring_ring_left", "19  Spring ring (print)", mv), lab("bump_stop_front_left", "20  Rubber stop", mv), lab("axle_stop_left", "21  Axle stop, 1/4 in", mv)], w=2200, h=1400,
        fit=[m["name"] for m in M if left_front(m) and m["name"] != "front_axle_beam"])
    fr = [m["name"] for m in M if m["group"] == "front steering"]
    add("07_front_axle_together", "Front axle in the frame, seen from the front right. It rocks and goes up and down on two springs",
        items(lambda m: m["group"] == "front steering" or m["name"].startswith(FRONT + ("front_axle_beam", "rail_cross_2", "rail_cross_3", "rail_cross_4", "rail_long", "rail_sub"))), [.8, -.9, .55],
        [lab("front_axle_beam", "2040 beam", f=(1, .3, .2)), lab("pivot_plate", "Pivot plate, 1/4 in", f=(.2, .2, 1)), lab("pillow_block_1", "Pillow block, 2 on the axle"), lab("pillow_back", "Third pillow block: the axle tips here"),
         lab("pivot_rod", "12 mm hardened rod, 450", f=(.22, .5, .6)), lab("axle_guide", "Guide plate with slot", f=(1, .9, .4)), lab("spring_front_right", "Front spring"),
         lab("spring_front_left", "Front spring"), lab("servo_right", "Steering servo"), lab("kingpin_plate_top_right", "Kingpin plate"), lab("rail_long_right", "Side rail")], fit=fr, w=2000, zoom=.86)
    # ---- the travel: three heights, seen from the left, near side rail clear
    both = [m["name"] for m in M if motion.kind(m["name"]) and "left" in m["name"] or m["name"] in ("front_axle_beam", "pivot_plate", "pivot_rod", "pillow_block_1", "pillow_block_2")]
    still = [m["name"] for m in M if m["name"].startswith(("rail_long_left", "rail_cross", "arm_rod_left", "arm_support_left", "spring_cap_left", "spring_ring_left", "bump_stop_front_left",
                                                           "bump_stop_rear_left", "pillow_back", "axle_guide"))]
    for k, (t, txt) in enumerate(((-1, "Wheels hanging"), (0, "Standing, 20 kg of groceries on board"), (1, "Wheels all the way up, on the rubber stops"))):
        its = posed(f"t{k}", both, lambda n, v, t=t: motion.move(n, v, t))
        for x in its:
            if "wheel" in x["name"] or "hub" in x["name"]:
                x["alpha"] = .3
        its += [{**b, "alpha": .004} for b in (bar("fit_lo", [-320, 330, -40], [-310, 330, -40], 1, "#ffffff"), bar("fit_hi", [310, 330, 172], [320, 330, 172], 1, "#ffffff"))] + [dict(name=n, color=LOOK[n][0][1], **({"alpha": .35} if n == "rail_long_left" else {})) for n in still]
        S.append(dict(out=f"travel_{k}.png", w=1800, h=560, dir=[.06, 1, .07], title=txt, items=its, labels=[], fit=["fit_lo", "fit_hi"], zoom=.94))
    add("08_frame", "Frame: 2020 aluminium extrusion, cut lengths in mm", items(lambda m: m["name"].startswith(FR + ("front_axle_beam", "deck_", "corner_post"))), [.55, -.8, .9],
        [lab("rail_long_right", "Side rail 640 (2)", f=(.32, 0, .5)), lab("rail_cross_1", "Cross rail 429 (4)"), lab("rail_cross_4", "Cross rail 429"), lab("rail_sub_right", "Short rail 170 (2)"),
         lab("deck_beam_1", "Deck beam 360 (4)"), lab("deck_beam_4", "Deck beam 360"), lab("front_axle_beam", "Front beam 2040 x 472 (1)"), lab("corner_post_front_right", "Corner post (print, 4)", f=(.5, .45, .5)),
         lab("deck_post_mid_right", "Deck post (print, 4)"), lab("bracket_11", "Corner bracket (22)")])
    add("09_electronics", "Electronics on the plywood board, seen from the rear left. Groceries and deck lifted off",
        items(lambda m: m["group"] == "electronics" and not m["name"].startswith("estop") or m["name"].startswith(("rail_long", "rail_cross"))), [-.35, .6, 1],
        [lab("battery_12v", "12.8 V 20 Ah battery"), lab("charge_socket", "Charge socket"), lab("fuse_block", "Fuse block"), lab("motor_controller", "RoboClaw motor controller"),
         lab("main_relay", "Main relay K1"), lab("stop_relay", "Stop relay K2"), lab("brake_resistor_1", "Brake resistors"), lab("jetson_xavier", "Jetson Xavier (have)"), lab("usb_hub", "USB hub"),
         lab("pca9685_servo_board", "Servo board"), lab("buffer_board", "Level buffer"), lab("imu_bno085", "Motion sensor"), lab("servo_supply", "Servo supply"), lab("terminal_strip", "Ground strip"),
         lab("main_key_xt90s", "Pull-out main key"), lab("board_electronics", "Plywood board, 436 x 200", f=(.97, .9, 1)), lab("strap_battery_1", "Battery straps, 2"),
         lab("battery_strip_left", "Plywood strips, 3", f=(.05, .5, 1))], w=2100, h=1300)
    # ---- the lid, open
    import lid_v6_2 as L
    ax, az = L.AXIS
    a = np.radians(100)

    def op(n, v):
        x, z = v[..., 0] - ax, v[..., 2] - az
        return np.stack([ax + x * np.cos(a) - z * np.sin(a), v[..., 1], az + x * np.sin(a) + z * np.cos(a)], -1)

    lid = [m["name"] for m in M if m["name"].startswith(BODY_TOP) or m["name"].startswith("hood_")]
    its = posed("open", lid, op) + items(lambda m: m["name"] not in lid)
    for s in SIDE:
        b0, b1 = ([(q["min"][i] + q["max"][i]) / 2 for i in range(3)] for q in (BY[f"strap_bolt_{s}"], BY[f"lid_strap_bolt_{s}"]))
        yy = (BY[f"strap_bolt_{s}"]["min"][1] if s == "left" else BY[f"strap_bolt_{s}"]["max"][1]) + (2 if s == "left" else -2)
        b1 = op("", np.array(b1))
        its.append(bar(f"stay_{s}", [b0[0], yy, b0[2]], [b1[0], yy, b1[2]], 14, "#4a4f57"))

    def olab(n, text, f=(.5, .5, .5)):
        d = lab(n, text, f=f)
        d["at"] = op("", np.array(d["at"])).tolist()
        return d

    mid = np.array([[b0[0], yy, b0[2]], [b1[0], yy, b1[2]]]).mean(0).tolist()
    add("10_lid_open", "Lid open. Hinges, latches and stays are bought metal", its, [.75, -.8, .5],
        [lab("hinge_body_right", "Stainless hinge, 2"), lab("latch_body_left", "Latch, 2"), olab("lid_latch_left", "Strike on the lid, 2"), dict(text="Lid stay, stops it at 100 degrees, 2", at=mid),
         olab("hood_MR", "Lid", f=(.5, .2, .9)), lab("tote_crate", "Grocery crate", f=(.6, .4, 1))], w=1900, h=1350)
    S.append(dict(out="hinge.png", w=1000, h=700, dir=[-1, -.5, .25], title="Hinge, lid shut", items=items(lambda m: m["name"].startswith(("tub_R", "hood_R", "hinge_", "lid_hinge"))),
                  labels=[lab("hinge_body_right", "McMaster 1586A24"), lab("hinge_screw_right_1", "M4 x 16, washer and nut inside", f=(0, .5, .5))], fit=["hinge_body_right", "lid_hinge_right", "hinge_screw_right_1"], zoom=.7))
    S.append(dict(out="latch.png", w=1000, h=700, dir=[1, -.5, .25], title="Latch, lid shut", items=items(lambda m: m["name"].startswith(("tub_F", "hood_F", "latch_", "lid_latch"))),
                  labels=[lab("latch_body_right", "McMaster 6082A12"), lab("lid_latch_right", "Strike, on the lid")], fit=["latch_body_right", "lid_latch_right"], zoom=.7))
    s1, s2, s3 = (lambda m: left_drive_only(m)), FR + ("arm_", "bump_stop_rear", "spring_rear", "spring_cap", "spring_foot"), FRONT + ("front_axle_beam",)
    f2 = lambda m: m["group"] == "rear drive" or m["name"].startswith(s2)  # noqa: E731
    f3 = lambda m: f2(m) or m["group"] == "front steering" or m["name"].startswith(s3)  # noqa: E731
    late = ("charge_s", "bay_fan", "estop")
    f4 = lambda m: f3(m) or m["name"].startswith("floor_") or m["group"] == "electronics" and not m["name"].startswith(late) or m["name"] == "key_post"  # noqa: E731
    steps = [("a", "Stage 1: one rear drive on the bench", s1), ("b", "Stage 2: frame, both rear arms, springs", f2), ("c", "Stage 3: front axle, steering, springs", f3),
             ("d", "Stage 4: floor, plywood, electronics", f4),
             ("e", "Stage 5: deck and body", lambda m: not m["name"].startswith(BODY_TOP + ("latch_", "hinge_", "strap_bolt", "tote_"))), ("f", "Stage 6: lid, cameras, crate", lambda m: True)]
    fit = [m["name"] for m in M if not m["name"].startswith(BODY_TOP)]
    for k, t, f in steps:
        S.append(dict(out=f"step_{k}.png", w=900, h=700, dir=[.9, .8, .6], title=t, items=items(f, how=True), **({} if k == "a" else {"fit": fit if k != "f" else [m["name"] for m in M], **({"zoom": .82} if k == "f" else {})})))
    return S


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--only")
    a = ap.parse_args()
    out = os.path.join(ROOT, "images")
    os.makedirs(out, exist_ok=True)
    if not a.only:
        for f in os.listdir(out):
            os.remove(os.path.join(out, f))
    S = [s for s in scenes() if not a.only or s["out"].startswith(a.only)]
    spec = os.path.join(WORK, "scenes.json")
    json.dump(dict(stl=os.path.join(WORK, "stl"), out=out, scenes=S), open(spec, "w"))
    subprocess.run([sys.executable, os.path.join(HERE, "render_cpu.py"), spec], check=True)
    def join(names, cols, to):
        from PIL import Image
        fs = [os.path.join(out, n + ".png") for n in names]
        if all(os.path.exists(f) for f in fs):
            ims = [Image.open(f).convert("RGB") for f in fs]
            w, h = ims[0].size
            im = Image.new("RGB", (w * cols, h * -(-len(ims) // cols)), "white")
            for i, q in enumerate(ims):
                im.paste(q, ((i % cols) * w, (i // cols) * h))
            im.save(os.path.join(out, to + ".png"), optimize=True)
            for f in fs:
                os.remove(f)

    join([f"travel_{k}" for k in (2, 1, 0)], 1, "05_how_the_springs_move")
    join(["hinge", "latch"], 2, "11_hinge_and_latch")
    join([f"step_{k}" for k in "abcdef"], 3, "12_build_order")


if __name__ == "__main__":
    main()
