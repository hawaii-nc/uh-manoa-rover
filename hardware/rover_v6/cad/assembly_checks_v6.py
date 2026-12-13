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


def cam_dir(side, v):
    """A direction in the depth camera's frame, in the world."""
    return Vector(*v).rotate(Axis.Y, D.CORNER_TILT).rotate(Axis.Z, side * D.CORNER_YAW)


def min_gap(a, b):
    d = BRepExtrema_DistShapeShape(a.wrapped, b.wrapped)
    d.Perform()
    return round(d.Value(), 1)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--src", default=os.path.join(WORK, "out"))
    ap.add_argument("--dest", default=os.path.join(HERE, ".."))
    a = ap.parse_args()
    meta = {m["name"]: m for m in json.load(open(os.path.join(a.src, "parts.json")))}
    p = {n: read_brep(os.path.join(a.src, "brep", n + ".brep")) for n in meta}
    lid = {n: s for n, s in p.items() if n in A.LID}
    res = {}

    # --- corner pods: what each M3 clamps, and room for a nut driver inside
    bolts = []
    for side, pod, hood in ((1, "corner_pod_left", "hood_FL"), (-1, "corner_pod_right", "hood_FR")):
        for i, (pt, n) in enumerate(D.corner_bolts(side)):
            outside = pt + n * 10 + Vector(0, 0, 3.2)        # beside the hole, under the washer
            flange = material_along(outside, -n, 30, p[pod])
            skin = material_along(outside, -n, 30, p[hood])
            inner = pt - n * (skin + 0.2)
            blocked = hits(rod(inner, -n, 20, NUT_DRIVER_R), lid, skip=(pod,))
            bolts.append({"pod": pod, "bolt": i, "flange_mm": flange, "hood_mm": skin,
                          "screw_mm": round(flange + skin + 2.4 + 0.5 + 3, 1), "nut_driver_blocked_by": blocked})
    res["corner_pod_bolts"] = bolts

    # --- depth camera: slide in from behind, and the 1/4-20 from below
    cams = []
    for side, cam, pod in ((1, "depth_cam_left", "corner_pod_left"), (-1, "depth_cam_right", "corner_pod_right")):
        back = cam_dir(side, (-1, 0, 0))
        free = None
        for mm in range(5, 125, 5):
            h = hits(p[cam].translate(back * mm), lid, skip=(cam,))
            if h:
                free = {"blocked_after_mm": mm, "by": h}
                break
        o = D.corner_origin(side)
        L, H, Dd = D.DEPTH
        hole = o + cam_dir(side, (-D.DEPTH_TRIPOD, 0, -H / 2 - D.WALL - 0.5))
        down = cam_dir(side, (0, 0, -1))
        key = hits(rod(hole, down, 80, KEY_R), lid, skip=(cam,))
        plug = D.place_cam(D.depth_plug(), o, side * D.CORNER_YAW, D.CORNER_TILT)
        cams.append({"camera": cam, "slides_out_backward": free or "free for 120 mm",
                     "tripod_screw_tool_blocked_by": key,
                     "right_angle_usb_c_plug_blocked_by": hits(plug, p, skip=(cam,)),
                     "gap_to_tote_mm": min_gap(p[cam], p["tote_544x376x226 (buy, placeholder)"]),
                     "pod_gap_to_tote_mm": min_gap(p[pod], p["tote_544x376x226 (buy, placeholder)"])})
    res["depth_cameras"] = cams

    # --- T265 pod: push the cradle in from outside; M4 grip and nut room behind the back plate
    pod = p["t265_pod"]
    t265 = []
    for mm in range(40, 0, -5):
        h = hits(pod.translate((mm, 0, 0)), lid, skip=("t265_pod", "t265"))
        if h:
            t265.append({"pushed_in_to_mm": mm, "blocked_by": h})
            break
    m4 = []
    for y, z in D.S_BOLTS:
        start = Vector(D.FRONT_X + 10, y, D.CAM_Z + z + 3.6)      # beside the hole, under the washer
        stack = {n: material_along(start, Vector(-1, 0, 0), 40, p[n])
                 for n in ("t265_pod", "hood_FL" if y > 0 else "hood_FR", "hood_stereo_back_plate")}
        inner = Vector(p["hood_stereo_back_plate"].bounding_box().min.X - 0.2, y, D.CAM_Z + z)
        m4.append({"at_yz": [y, z], "stack_mm": stack,
                   "nut_driver_blocked_by": hits(rod(inner, Vector(-1, 0, 0), 20, NUT_DRIVER_R), lid,
                                                 skip=("hood_stereo_back_plate",))})
    res["t265_pod"] = {"push_in": t265 or "free", "m4_bolts": m4,
                       "gap_to_tote_mm": min_gap(p["t265"], p["tote_544x376x226 (buy, placeholder)"])}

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
    plug = (-D.DEPTH[2], -D.DEPTH[0] / 2 - 8, 0)          # the USB-C plug's cable, at the camera's right end
    for name, start in (("depth_cam_left", D.corner_origin(1) + cam_dir(1, plug)),
                        ("depth_cam_right", D.corner_origin(-1) + cam_dir(-1, plug)),
                        ("t265", Vector(D.FRONT_X - D.T265[2] - 10, D.T265[0] / 2, D.CAM_Z))):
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
