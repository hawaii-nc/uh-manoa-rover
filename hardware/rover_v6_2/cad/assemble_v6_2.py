"""Build Campus Rover v6.2 from the v6.1 model: springs at all four wheels, 12 V electronics for the Xavier, checks.

    python cad/assemble_v6_2.py [--out DIR] [--quick]

Reads ../rover_v6/model/campus_rover_v6.FCStd (the v6.1 master, left as it is), takes out what v6.2 replaces, adds
drive_v6_2.py and bay_v6_2.py, and writes to --out (default ~/rover_v6_2_work):
  brep/<name>.brep, stl/<name>.stl   every part where it sits
  parts.json                         name, group, colour, printed / cut / bought / owned, box, volume
  checks.json                        overlaps, wheel travel with steering, lid swing, clearances
"""
import argparse
import json
import math
import os
import pickle
import sys
import time

from build123d import Axis, export_stl

HERE = os.path.dirname(os.path.abspath(__file__))
V61 = os.path.join(HERE, "..", "..", "rover_v6")
sys.path[:0] = [HERE, os.path.join(V61, "cad"), os.path.join(HERE, "..", "..", "rover_v5", "cad")]
import bay_v6_2  # noqa: E402
import drive_v6_2 as D  # noqa: E402
import fixes_v6_2  # noqa: E402
import front_v6_2  # noqa: E402
import lid_v6_2  # noqa: E402

WORK = os.environ.get("ROVER_V6_2_WORK", os.path.expanduser("~/rover_v6_2_work"))

# ---------------------------------------------------------------- what v6.2 takes out of v6.1
OUT_PREFIX = ("drive_arm_", "pivot_bracket_rear_", "motor_mount_", "shock_body_rear_", "shock_shaft_rear_",
              "hex_spacer", "bearing_in", "bearing_out", "shaft_", "wheel_insert", "wheel_left", "wheel_right",
              "collar_out", "sonic_hub", "hyper_hub", "screw_m4_hub", "gobilda_5203")
OUT = {"608zz_1", "608zz_3", "608zz_6", "608zz_7", "nut_m8_1", "nut_m8_6", "screw_m8_4", "screw_m8_5"}


def load_v61():
    src = os.path.join(V61, "model", "campus_rover_v6.FCStd")
    os.makedirs(WORK, exist_ok=True)
    key = os.path.join(WORK, f"v61_{os.path.getsize(src)}.pkl")
    if os.path.exists(key):
        return pickle.load(open(key, "rb"))
    from fcstd import read_fcstd
    p = read_fcstd(src)
    pickle.dump(p, open(key, "wb"))
    return p


# ---------------------------------------------------------------- rear arms and the two short rails they need
def rear(p):
    for n in [n for n in p if n.startswith(OUT_PREFIX) or n in OUT]:
        del p[n]
    for s in (1, -1):
        p.update(D.module(s))
    # corner brackets for the short rails: the model's own, moved. Two at each end
    y0, y1 = D.SUB_Y
    k = 0
    for src_a, src_b in (("bracket_5", "bracket_7"), ("bracket_10", "bracket_12")):      # cross rail 2 front, 3 back
        for src, dy in ((src_a, y0 - 214.5), (src_b, y1 + 214.5)):
            k += 1
            b = p[src].translate((0, dy, 0))
            p[f"bracket_sub_left_{k}"], p[f"bracket_sub_right_{k}"] = b, D.mirror_y(b)
    return p


# ---------------------------------------------------------------- groups and how each part is come by
GROUPS = [  # first match wins: (group, colour, how, name prefixes)
    ("rear drive", "#f2c230", "owned", ("gobilda_5203",)),
    ("rear drive", "#6f8fb3", "cut", ("drive_plate_",)),
    ("rear drive", "#c9ccd1", "buy", ("drive_coupler", "drive_bearing", "drive_shaft", "drive_hex_spacer", "drive_spacer",
                                      "wheel_hub", "wheel_bearing", "wheel_collar")),
    ("suspension", "#8a8f96", "fastener", ("arm_support_screw", "spring_cap_screw", "bump_stop_rear_screw", "bump_stop_front_screw",
                                           "pillow_back_screw", "pillow_back_washer", "axle_guide_screw", "axle_stop_screw", "arm_washer")),
    ("suspension", "#d9362b", "buy", ("spring_rear", "spring_front")),
    ("suspension", "#e8833a", "print", ("spring_foot", "spring_cap", "spring_seat", "spring_ring")),
    ("suspension", "#c9ccd1", "buy", ("arm_support", "arm_bush", "arm_rod", "pillow_back")),
    ("suspension", "#222326", "buy", ("bump_stop_",)),
    ("suspension", "#6f8fb3", "cut", ("axle_guide", "axle_stop")),
    ("rear drive", "#2b2d31", "fastener", ("drive_tie_", "drive_heel_", "drive_motor_screw", "wheel_bolt", "wheel_nut")),
    ("rear drive", "#70757a", "buy", ("wheel_tyre",)),
    ("rear drive", "#232528", "buy", ("wheel_rim",)),
    ("rear drive", "#c9a54b", "buy", ("wheel_valve",)),
    ("frame", "#a9b0b8", "cut", ("rail_", "front_axle_beam", "deck_beam_")),
    ("frame", "#8f979f", "buy", ("bracket_",)),
    ("frame", "#a9b0b8", "buy", ("bumper_rod", "roller_switch_")),
    ("frame", "#dcdcd4", "print", ("bumper_bar", "bumper_splice")),
    ("cameras", "#b9bec5", "owned", ("depth_cam_",)),
    ("cameras", "#e8833a", "print", ("end_pod_", "corner_pod_", "camera_retainer_")),
    ("cameras", "#2b2d31", "owned", ("usb_c_plug_",)),
    ("electronics", "#2f6b3a", "owned", ("jetson_",)),
    ("electronics", "#e8833a", "print", ("key_post",)),
    ("electronics", "#c9a26b", "cut", ("board_electronics", "battery_strip_")),
    ("electronics", "#8a8f96", "fastener", ("board_screw", "board_nut")),
    ("electronics", "#3a5a8c", "buy", ("battery_12v",)),
    ("electronics", "#c0392b", "buy", ("estop_button", "main_key")),
    ("electronics", "#1d4f91", "buy", ("motor_controller", "usb_hub", "main_relay", "stop_relay", "fuse_block", "servo_supply")),
    ("electronics", "#4b8b5a", "buy", ("brake_resistor", "pca9685", "buffer_board", "imu_", "terminal_strip", "charge_socket",
                                       "estop_", "bay_fan", "gland_")),
    ("electronics", "#333333", "buy", ("strap_battery", "footman_loop_")),
    ("body", "#7fb2d9", "print", ("deck_post_", "corner_post_")),
    ("body", "#5d6b7a", "buy", ("tote_crate",)),
    ("front steering", "#70757a", "buy", ("front_wheel_tyre",)),
    ("front steering", "#232528", "buy", ("front_wheel_rim",)),
    ("front steering", "#c9a54b", "buy", ("front_wheel_valve",)),
    ("front steering", "#c9ccd1", "buy", ("front_wheel_",)),
    ("front steering", "#8a8f96", "fastener", ("stub_axle_washer", "stub_axle_nut")),
    ("front steering", "#8a8f96", "fastener", ("kingpin_bolt", "kingpin_screw", "kingpin_nut", "kingpin_washer", "steer_stop",
                                               "servo_bracket_screw", "pivot_bolt", "pillow_bolt", "pillow_nut")),
    ("front steering", "#6f8fb3", "cut", ("kingpin_plate", "kingpin_shim", "pivot_plate", "pivot_strap")),
    ("front steering", "#dcdcd4", "print", ("servo_bracket", "knuckle_")),
    ("front steering", "#5a5f66", "buy", ("servo_left", "servo_right", "servo_horn_")),
    ("front steering", "#c9ccd1", "buy", ("kingpin_bearing", "stub_axle_", "pushrod_", "rod_collar_", "pivot_rod", "pillow_block")),
    ("lid", "#8a8f96", "fastener", ("hinge_screw", "hinge_washer", "hinge_nut", "latch_screw", "latch_washer", "latch_nut", "lid_hinge_screw",
                                    "lid_hinge_washer", "lid_hinge_nut", "lid_latch_screw", "lid_latch_washer", "lid_latch_nut",
                                    "strap_bolt", "lid_strap_bolt")),
    ("lid", "#a9b0b8", "buy", ("hinge_body_", "lid_hinge_", "latch_body_", "lid_latch_")),
    ("body", "#8a8f96", "fastener", ("screw_m5",)),
    ("body", "#dcdcd4", "print", ("tub_", "hood_", "floor_", "inlet_", "fender_rear_", "charge_socket_plate", "fan_plate",
                                  "tote_guide_", "bumper_block_", "charge_socket_plate")),
]
PRINT_FIRST = ("charge_socket_plate",)


def group_of(name):
    if name in PRINT_FIRST:
        return "body", "#dcdcd4", "print"
    for g, c, how, pre in GROUPS:
        if name.startswith(pre):
            return g, c, how
    raise KeyError(f"{name}: no group")


# ---------------------------------------------------------------- checks
def _ov(a, b, t=0.01):
    return (a.min.X < b.max.X - t and b.min.X < a.max.X - t and a.min.Y < b.max.Y - t and b.min.Y < a.max.Y - t
            and a.min.Z < b.max.Z - t and b.min.Z < a.max.Z - t)


def common(a, b):
    c = a & b
    if c is None:
        return 0.0
    try:
        return c.volume
    except AttributeError:
        return sum(s.volume for s in c)


def overlaps(p, min_mm3=1.0, only=None, moved=None):
    """Every pair of parts that share space. `only`: just these against all; `moved`: {name: shape} to use instead."""
    q = {**p, **(moved or {})}
    bb = {n: s.bounding_box() for n, s in q.items()}
    names = sorted(q)
    hits, pairs = [], 0
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            if only and not ((a in only) ^ (b in only)) and moved:
                continue
            if only and a not in only and b not in only:
                continue
            if not _ov(bb[a], bb[b]):
                continue
            pairs += 1
            v = common(q[a], q[b])
            if v > min_mm3:
                hits.append([a, b, round(v, 1)])
    return hits, pairs


STEER = ("knuckle_", "front_wheel_", "stub_axle_", "kingpin_screw", "kingpin_nut", "kingpin_washer")
RUBBER = ("bump_stop_", "spring_")            # rubber squashes, and springs touch what they sit on


def against(moving, rest):
    """Moving parts against the parts that stay: [moving, fixed, mm3]."""
    bb = {k: v.bounding_box() for k, v in rest.items()}
    rows = []
    for m, s in moving.items():
        b = s.bounding_box()
        for k in rest:
            if _ov(b, bb[k]):
                v = common(s, rest[k])
                if v > 1.0 and not (m.startswith(RUBBER) and k.startswith(RUBBER)) and not k.startswith("bump_stop_"):
                    rows.append([m, k, round(v, 1)])
    return rows


def rear_travel(p, downs=(0, 8, 15, D.STAND, 28, D.STAND + D.DROOP)):
    """Both arms swung through their travel, each against everything that is not on it, and the two motors against each other."""
    rows = []
    names = set(D.module(1)) | set(D.module(-1))
    rest = {k: v for k, v in p.items() if k not in names}
    still = set(D.fixed(0))
    for d in downs:
        for s in (1, -1):
            m = D.module(s, d)
            stay = {k: v for k, v in m.items() if k.replace("_left", "").replace("_right", "") in still and not k.startswith("spring_")}
            move = {k: v for k, v in m.items() if k not in stay}
            rows += [[d, *r] for r in against(move, {**rest, **stay})]
    return rows


FRONT_POSES = [(down, roll, steer) for down, roll in ((3, 0), (9, 1.0), (9, -1.0), (13, 1.8), (13, -1.8), (22, 2.6), (22, -2.6), (22, 0), (34, 0),
                                                      (30, 2.0), (30, -2.0)) for steer in (0.0, 43.0, -26.5)]


def front_travel(p, level):
    """The front axle up, down and rocked, wheels straight and at both locks, against everything on the frame."""
    F = front_v6_2
    rest = {k: v for k, v in p.items() if k not in level and not k.startswith(RUBBER)}
    rows = []
    for down, roll, steer in FRONT_POSES:
        move = {}
        for n, s in level.items():
            turns = n.startswith(STEER)
            if steer and not turns:
                continue
            if turns and steer:
                sg = 1 if "left" in n else -1
                s = s.rotate(Axis((F.KX, sg * F.KY, 0), (0, 0, 1)), sg * steer)
            move[n] = F.pose(s, down, roll)
        if steer:                                    # the turned parts also against the axle's own parts
            own = {n: F.pose(s, down, roll) for n, s in level.items() if not n.startswith(STEER + ("pushrod_", "servo_horn"))}
            rows += [[down, roll, steer, *r] for r in against(move, own)]
        rows += [[down, roll, steer, *r] for r in against(move, rest)]
    return rows


LID = ("hood_", "estop_", "lid_", "end_pod_", "corner_pod_", "depth_cam_", "usb_c_plug_", "camera_retainer_")


def lid_swing(p, degs=(3, 6, 10, 20, 35, 50, 70, 90, 100)):
    """Open the lid on its hinge, against everything that stays."""
    ax = Axis((lid_v6_2.AXIS[0], 0, lid_v6_2.AXIS[1]), (0, 1, 0))
    mv = [k for k in p if k.startswith(LID)]
    rest = {k: v for k, v in p.items() if k not in mv}
    bb = {k: v.bounding_box() for k, v in rest.items()}
    rows = []
    for d in degs:
        for m in mv:
            s = p[m].rotate(ax, -d)
            b = s.bounding_box()
            for k in rest:
                if _ov(b, bb[k]):
                    v = common(s, rest[k])
                    if v > 1.0:
                        rows.append([d, m, k, round(v, 1)])
    return mv, rows


def build(keep=None):
    p = {n.split(" ")[0]: s for n, s in load_v61().items()}
    fixes_v6_2.apply(p)
    rear(p)
    front_v6_2.apply(p, keep)
    bay_v6_2.apply(p)
    lid_v6_2.apply(p)
    return p


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", default=WORK)
    ap.add_argument("--quick", action="store_true", help="skip the checks")
    a = ap.parse_args()
    t = time.time()
    level = {}
    p = build(level)
    print(len(p), "parts", round(time.time() - t), "s")
    for d in ("brep", "stl", "brep_level"):
        os.makedirs(os.path.join(a.out, d), exist_ok=True)
        for f in os.listdir(os.path.join(a.out, d)):
            os.remove(os.path.join(a.out, d, f))
    from OCP.BRepTools import BRepTools
    meta = []
    for n, s in level.items():                            # the front axle's parts before they were tipped: for printing
        BRepTools.Write_s(s.wrapped, os.path.join(a.out, "brep_level", n + ".brep"))
    for n in sorted(p):
        g, c, how = group_of(n)
        bb = p[n].bounding_box()
        BRepTools.Write_s(p[n].wrapped, os.path.join(a.out, "brep", n + ".brep"))
        export_stl(p[n], os.path.join(a.out, "stl", n + ".stl"), tolerance=0.08, angular_tolerance=0.25)
        meta.append(dict(name=n, group=g, color=c, how=how, min=[round(v, 2) for v in bb.min], max=[round(v, 2) for v in bb.max],
                         vol_cm3=round(p[n].volume / 1000, 2), valid=bool(p[n].is_valid)))
    json.dump(meta, open(os.path.join(a.out, "parts.json"), "w"), indent=0)
    print("written", round(time.time() - t), "s")
    if a.quick:
        return
    ch = {}
    h, n = overlaps(p)
    ch["overlaps"] = dict(pairs=n, hits=h)
    print("overlaps", len(h), "of", n, round(time.time() - t), "s")
    for r in h:
        print("  ", r)
    for nm, rows in (("rear_travel", rear_travel(p)), ("front_travel", front_travel(p, level))):
        ch[nm] = rows
        print(nm, "hits", len(rows), round(time.time() - t), "s")
        for r in rows[:40]:
            print("  ", r)
    mv, ch["lid"] = lid_swing(p)
    print("lid moves", mv)
    print("lid hits", len(ch["lid"]), round(time.time() - t), "s")
    for r in ch["lid"][:30]:
        print("  ", r)
    low = sorted((m["min"][2], m["name"]) for m in meta if not m["name"].startswith(("wheel", "front_wheel")))[:5]
    ch["lowest"] = low
    print("lowest", low, "above ground", math.floor(low[0][0] + D.STAND))
    json.dump(ch, open(os.path.join(a.out, "checks.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
