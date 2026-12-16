"""Can v6 be put together? Tool reach, insertion paths, bolt grip, clearances and cable runs.

    python cad/assembly_checks_v6.py            # reads $ROVER_V6_WORK/out (assemble_v6.py's output)

assemble_v6.py checks that the finished rover has no overlaps. This checks the steps to get there, with simple
stand-ins for hands and tools: a nut driver is a 10 mm cylinder, a hex key or screwdriver an 8 mm one. Writes
assembly_checks.json to hardware/rover_v6 (--dest to change).
"""
import argparse
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.environ.get("ROVER_V6_WORK", os.path.expanduser("~/rover_v6_work"))
sys.path.insert(0, HERE)

import design_v6 as D  # noqa: E402
from build123d import Axis, Plane, Solid, Vector  # noqa: E402
from OCP.BRepExtrema import BRepExtrema_DistShapeShape  # noqa: E402

import assemble_v6 as A  # noqa: E402
from make_files_v6 import read_brep  # noqa: E402

NUT_DRIVER_R = 5.0          # 7 mm nut driver socket + wall
KEY_R = 4.0                 # hex key / screwdriver shaft + fingers
MIN_HIT = 5.0               # mm3 of a tool inside a part before it counts as blocked


def overlap(a, b):
    try:
        return (a & b).volume
    except Exception:  # noqa: BLE001 - a failed boolean counts as no overlap; the bbox test came first
        return 0.0


def hits(tool, parts, skip=()):
    tb = tool.bounding_box()
    out = {}
    for n, s in parts.items():
        if n in skip:
            continue
        sb = s.bounding_box()
        if (sb.min.X > tb.max.X or sb.max.X < tb.min.X or sb.min.Y > tb.max.Y or sb.max.Y < tb.min.Y
                or sb.min.Z > tb.max.Z or sb.max.Z < tb.min.Z):
            continue
        v = overlap(tool, s)
        if v > MIN_HIT:
            out[n] = round(v, 1)
    return out


def rod(p, d, length, r):
    """Cylinder of radius r from point p along unit vector d."""
    return Solid.make_cylinder(r, length, plane=Plane(origin=p, z_dir=d))


def material_along(p, d, length, part, r=0.4):
    """How much of `part` a line from p along d passes through (mm), measured with a thin rod."""
    return round(overlap(rod(p, d, length, r), part) / (math.pi * r * r), 1)


def cam_dir(yaw, tilt, v):
    """A direction in a depth camera's frame, in the world."""
    return Vector(*v).rotate(Axis.Y, tilt).rotate(Axis.Z, yaw)


def min_gap(a, b):
    d = BRepExtrema_DistShapeShape(a.wrapped, b.wrapped)
    d.Perform()
    return round(d.Value(), 1)


def camera_play():
    """How far a camera can move each way in its housing with the retainer on (the 1/4-20 left out): the same in
    all four pods, so worked out once in the camera's frame."""
    held = D._housing_local() + D._retainer_local()
    cam = D.depth_body()

    def play(v):
        lo, hi = 0.0, 3.0
        if overlap(cam.translate(v * hi), held) < 0.5:
            return None
        for _ in range(12):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if overlap(cam.translate(v * mid), held) < 0.5 else (lo, mid)
        return round(lo, 2)
    return {nm: play(Vector(*v)) for nm, v in (("forward", (1, 0, 0)), ("backward", (-1, 0, 0)),
                                               ("toward_usb_end", (0, -1, 0)), ("away_from_usb_end", (0, 1, 0)),
                                               ("up", (0, 0, 1)), ("down", (0, 0, -1)))}


def retainer_checks(p, lid, tote, pods):
    """Per pod: a hex key on each retainer screw from behind, the nut sliding into its boss from outside, the screw
    length, and the retainer's gaps to the plug, the tote and the hood. The retainer goes on with the lid open, so
    the key and the nut are checked against the lid's own parts, as the tripod screw and the pod nuts are."""
    out = {"camera_play_mm": camera_play(),
           "note": "with the retainer on and the 1/4-20 out, a camera can move no further than this; either one "
                   "alone keeps it in its housing with the lid open",
           "tools_note": "the hex key (40 mm behind each head) and the nut (12 mm out of its slot) checked with "
                         "the lid open, against the lid's own parts",
           "screw_mm_needed": round(D.RET_T + D.RET_GAP + D.RET_NUT_AT + D.M3_NUT[1] + 1.5, 1), "pods": {}}
    for nm, (o, yaw, tilt) in D.pod_poses().items():
        ret, plug = f"camera_retainer_{nm}", f"usb_c_plug_{nm}"
        screws = []
        for (head, d), up in zip(D.retainer_screws(nm), (1, -1)):
            nut_at = head + d * (D.RET_T + D.RET_GAP + D.RET_NUT_AT + D.M3_NUT[1] / 2)
            slide = cam_dir(yaw, tilt, (0, 0, up))
            screws.append({"hex_key_blocked_by": hits(rod(head - d * 3.0, -d, 40, KEY_R), lid),
                           "nut_slides_in_blocked_by": hits(rod(nut_at + slide * 1.0, slide, 12, 3.2), lid,
                                                            skip=(pods[nm],))})
        hood = {k: v for k, v in lid.items() if k.startswith("hood_")}
        out["pods"][ret] = {"screws": screws, "gap_to_usb_c_plug_mm": min_gap(p[ret], p[plug]),
                            "gap_to_tote_mm": min_gap(p[ret], tote),
                            "gap_to_hood_mm": min(min_gap(p[ret], s) for s in hood.values())}
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--src", default=os.path.join(WORK, "out"))
    ap.add_argument("--dest", default=os.path.join(HERE, ".."))
    a = ap.parse_args()
    meta = {m["name"]: m for m in json.load(open(os.path.join(a.src, "parts.json")))}
    p = {n: read_brep(os.path.join(a.src, "brep", n + ".brep")) for n in meta}
    lid = {n: s for n, s in p.items() if n in A.LID}
    res = {}

    # --- pod bolts (all four pods): what each M3 clamps, a hex key from outside, a nut driver inside
    pods = {"front": "end_pod_front", "left": "corner_pod_left", "right": "corner_pod_right", "rear": "end_pod_rear"}
    bolts = []
    for nm, (o, yaw, tilt) in D.pod_poses().items():
        pod = pods[nm]
        for i, (pt, n) in enumerate(D.pod_bolts(o, yaw, tilt)):
            beside = pt + n * 10 + cam_dir(yaw, tilt, (0, 0, 3.2))      # beside the hole, under the washer
            stack = {}
            for k, s in lid.items():
                if k.startswith(("depth_cam_", "usb_c_plug_", "camera_retainer_")):
                    continue
                mm = material_along(beside, -n, 30, s)
                if mm > 0.2:
                    stack[k] = mm
            flange = stack.get(pod, 0.0)
            inside = round(sum(v for k, v in stack.items() if k != pod), 1)
            inner = pt - n * (inside + 0.2)
            head = pt + n * (flange + 3.0)                              # a socket head is 3 mm tall
            bolts.append({"pod": pod, "bolt": i, "at": [round(pt.X, 1), round(pt.Y, 1), round(pt.Z, 1)],
                          "stack_mm": stack, "flange_mm": flange, "inside_mm": inside,
                          "screw_mm": round(flange + inside + 0.5 + 2.4 + 1.5, 1),
                          "hex_key_blocked_by": hits(rod(head, n, 40, KEY_R), p),
                          "nut_driver_blocked_by": hits(rod(inner, -n, 20, NUT_DRIVER_R), lid)})
    res["pod_bolts"] = bolts

    # --- depth cameras: slide in from behind, the 1/4-20 from below, and the right-angle USB-C plug
    cams = []
    tote = p["tote_544x376x226 (buy, placeholder)"]
    for nm, o, yaw, tilt in A.camera_poses():
        key_ = nm.replace("depth_cam_", "")
        pod, plug_part, ret = pods[key_], f"usb_c_plug_{key_}", f"camera_retainer_{key_}"
        back = cam_dir(yaw, tilt, (-1, 0, 0))
        free = None
        for mm in range(5, 125, 5):                                     # the retainer comes off first
            h = hits(p[nm].translate(back * mm), lid, skip=(nm, plug_part, ret))
            if h:
                free = {"blocked_after_mm": mm, "by": h}
                break
        L, H, Dd = D.DEPTH
        hole = o + cam_dir(yaw, tilt, (-D.DEPTH_TRIPOD, 0, -H / 2 - D.WALL - 0.5))
        down = cam_dir(yaw, tilt, (0, 0, -1))
        key = hits(rod(hole, down, 80, KEY_R), lid, skip=(nm, plug_part))
        plug = p[plug_part]
        cams.append({"camera": nm, "slides_out_backward": free or "free for 120 mm",
                     "tripod_screw_tool_blocked_by": key,
                     "right_angle_usb_c_plug_blocked_by": hits(plug, p, skip=(nm, plug_part)),
                     "usb_c_plug_gap_to_pod_mm": min_gap(plug, p[pod]),
                     "usb_c_plug_gap_to_tote_mm": min_gap(plug, tote),
                     "gap_to_tote_mm": min_gap(p[nm], tote), "pod_gap_to_tote_mm": min_gap(p[pod], tote)})
    res["depth_cameras"] = cams
    res["usb_c_plug"] = {"room_past_camera_end_mm": D.PLUG, "head_checked_mm": list(D.PLUG_HEAD[:2]),
                         "note": "a right-angle plug, cable going back toward the camera's rear; the head is "
                                 "checked as a 15 mm x 15 mm block standing out of the port (the makers' heads are "
                                 "7 to 15 mm). A straight plug (35 mm) does not fit"}

    # --- the pods push in from outside the hood (the camera already in place)
    ends = {}
    for nm, pod in pods.items():
        o, yaw, tilt = D.pod_poses()[nm]
        out = cam_dir(yaw, tilt, (1, 0, 0))
        push = None
        for mm in range(40, 0, -5):
            h = hits(p[pod].translate(out * mm), lid, skip=(pod, f"depth_cam_{nm}", f"usb_c_plug_{nm}",
                                                            f"camera_retainer_{nm}"))
            if h:
                push = {"pushed_in_to_mm": mm, "blocked_by": h}
                break
        ends[pod] = {"push_in": push or "free"}
    res["pods_push_in"] = ends

    # --- the camera retainers: how far a camera can move in its housing, the two M3 into the bosses' nuts
    res["camera_retainers"] = retainer_checks(p, lid, tote, pods)

    # --- 5203 drive (left; the right mirrors): the 5 M3 into the motor mount from the arm's outboard face, the
    # hubs' clamp screws from below with the wheel on
    arm_side = {n: s for n, s in p.items() if not n.endswith("_right") and n not in A.LID}
    m3 = []
    for i in D.RING_USED:
        x, z = D.RING_HOLES[i]
        tool = rod(Vector(x, 173.5, z), Vector(0, 1, 0), 60, KEY_R)
        m3.append({"hole": i, "at_xz": [round(x, 1), round(z, 1)],
                   "hex_key_from_outboard_blocked_by": hits(tool, arm_side, skip=("drive_arm_left",))})
    clamps = {}
    ax, az = D.AX
    for nm, y in (("sonic_hub_left", D.HUB_Y0 + D.SONIC[2] / 2), ("hyper_hub_left", D.HYPER_Y[0] + 5.0),
                  ("hyper_hub_left_2", D.HYPER_Y[1] - 5.0)):
        tool = rod(Vector(ax, y, az - 16.0), Vector(0, 0, -1), 60, KEY_R)
        clamps[nm] = hits(tool, arm_side, skip=("sonic_hub_left", "hyper_hub_left"))
    res["drive_5203"] = {"m3_motor_mount_screws": m3,
                         "hub_clamp_screw_from_below_blocked_by": clamps,
                         "note": "the clamp screws turn with the wheel: roll the rover until each faces down, "
                                 "then reach it from below with the rover on its side"}

    # --- Jetson: room for USB plugs on the I/O edge, and lifting it out with the tote out
    j = p["jetson_orin_nano"]
    jb = j.bounding_box()
    plugs = Solid.make_box(jb.size.X - 8, 45, 20).translate((jb.min.X + 4, jb.max.Y, jb.min.Z + 1.6))
    others = {n: s for n, s in p.items() if n not in A.LID and not n.startswith(("tote_", "jetson_"))}
    lift = None
    for mm in range(10, 160, 10):
        h = hits(j.translate((0, 0, mm)), others)
        if h:
            lift = {"blocked_at_mm": mm, "by": h}
            break
    res["jetson"] = {"usb_plug_room_45mm_blocked_by": hits(plugs, others),
                     "lift_out": lift or "free for 150 mm (tote out)",
                     "gap_above_to_tote_mm": round(p["tote_544x376x226 (buy, placeholder)"].bounding_box().min.Z
                                                   - jb.max.Z, 1)}

    # --- USB cable runs: camera -> along the hood -> hinge (with a 150 mm loop) -> down and forward to the Jetson
    hx, hz = A.LID_HINGE
    jet = Vector((jb.min.X + jb.max.X) / 2, jb.max.Y, jb.min.Z + 10)
    runs = {}
    plug = D.plug_cable_start()                           # where the cable leaves the right-angle plug
    for name, o, yaw, tilt in A.camera_poses():
        start = o + cam_dir(yaw, tilt, plug)
        top = 500.0                                       # under the hood roof, over the tote
        path = [start, Vector(start.X, start.Y, top), Vector(hx + 40, start.Y, top), Vector(hx + 40, 150, hz),
                Vector(hx + 40, 150, 200), Vector(jet.X, 150, 200), jet]
        length = sum((b - a).length for a, b in zip(path, path[1:])) + 150
        runs[name] = round(length / 1000, 2)
    res["usb_cable_run_m"] = {"runs": runs, "note": "routed along the hood roof and the tub wall, plus a 150 mm "
                                                    "loop at the hinge; add 10 % for ties and bends"}

    out = os.path.join(a.dest, "assembly_checks.json")
    json.dump(res, open(out, "w"), indent=1)
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
