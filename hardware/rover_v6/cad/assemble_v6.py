"""Build Campus Rover v6 from v5.1, run the checks and write the model.

    python cad/assemble_v6.py --source <STEP>

The source is the whole rover with part names: the FreeCAD model (model/campus_rover_v6.FCStd, the master since v6),
a STEP this script wrote, or the v5.1 assembly exported from Onshape (how v6 was made). Every v6 part is rebuilt from
design_v6.py, so changing a camera or the Jetson is: edit design_v6.py, run this on the FreeCAD model, then
to_freecad.py. Parts changed in FreeCAD come through as they are, except the v6 parts, which design_v6.py owns.

Writes to --out (default $ROVER_V6_WORK/out, ROVER_V6_WORK defaults to ~/rover_v6_work):
  campus_rover_v6.step   the assembly, every part named and coloured
  parts.json             name, group, colour, printed or bought, size
  brep/<name>.brep       one file per part, for to_freecad.py and make_files_v6.py
  checks.json            interference, lid swing, camera view checks
  v6.bin / v6.json       render meshes (render.py)
"""
import argparse
import json
import math
import os
import pickle
import sys
import time

import numpy as np
from build123d import Axis, Color, Compound, Location, Solid, Vector, export_step

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import design_v6 as D  # noqa: E402
from design_v5 import box  # noqa: E402
from step_names import read  # noqa: E402

WORK = os.environ.get("ROVER_V6_WORK", os.path.expanduser("~/rover_v6_work"))
BASE = os.path.join(HERE, "base", "hood_front_v5_1.brep")   # hood_FL + hood_FR before the v6 corner cuts
BASE_REAR = os.path.join(HERE, "base", "hood_rear_v5_1.brep")  # hood_RL + hood_RR before the v6.1 rear camera cut

# ---------------------------------------------------------------- what changes from v5.1
REMOVE_PREFIX = ("raspberry_pi_5",                            # compute: the Jetson does it all
                 "rs00", "hex_adapter_", "collar_in_",          # v6.1 drive: the 5203s and their hubs replace them
                 "can_terminator")                              # no CAN left
REMOVE = {
    "t265", "t265_pod",                                       # v6.1: a D435i in the middle of the hood front
    "canable_usb_can", "strip_can",                           # v6.1: the RoboClaw is on the Jetson's UART
    "strip_pi_a", "strip_pi_b",                               # the Pi's strips
    "cam_front_left", "cam_front_right", "cam_left", "cam_right",   # 4x Logitech C270
    "hood_stereo_pod", "hood_stereo_back_cap",                # C270 stereo bar
    "hood_stereo_back_plate",                                 # its back plate: the front pod has its own M3s and pad
    "hood_pod_left", "hood_pod_right", "hood_pod_cap_left", "hood_pod_cap_right",   # C270 corner pods
    "usb_hub_4port", "usb_hub_bracket",                       # v5.1's hub on the tub wall: v6.1's is under the hood
    "jetson_orin_nano", "strip_jetson_a", "strip_jetson_b",   # v6.1: the AGX Xavier replaces v6's Orin Nano
}
RENAME = {"pololu_d42v55f5_pi": "pololu_d42v55f12_jetson",   # same board family and footprint, 12 V out
          "fuse_pi_3A_58V": "fuse_jetson_3A_58V",
          "strip_5v": "strip_12v"}
HUB_SCREWS = tuple(f"screw_m4_hub_{s}_{k}" for s in ("left", "right") for k in range(1, 5))
PLUGS = ("usb_c_plug_front", "usb_c_plug_left", "usb_c_plug_right", "usb_c_plug_rear")
RETAINERS = ("camera_retainer_front", "camera_retainer_left", "camera_retainer_right", "camera_retainer_rear")
V6_PARTS = ("end_pod_front", "end_pod_rear", "depth_cam_front", "depth_cam_rear", "hood_rear_back_plate",
            "corner_pod_left", "corner_pod_right", "depth_cam_left", "depth_cam_right") + PLUGS + RETAINERS + (
            "jetson_agx_xavier", "agx_tray", "usb_hub", "hub_bracket", "pololu_d42v55f5_hub", "strip_5v_hub",
            "gobilda_5203_left", "gobilda_5203_right", "motor_mount_left", "motor_mount_right",
            "sonic_hub_left", "sonic_hub_right", "hyper_hub_left", "hyper_hub_right") + HUB_SCREWS + (
            "roboclaw_2x15a", "vclamp", "ddr_120c_12", "ddr_tray",
            "strip_roboclaw_a", "strip_roboclaw_b", "strip_vclamp_a", "strip_vclamp_b")
CAMERAS = ("depth_cam_front", "depth_cam_left", "depth_cam_right", "depth_cam_rear")
LID = ("hood_FL", "hood_FR", "hood_ML", "hood_MR", "hood_RL", "hood_RR", "hood_hinge_left", "hood_hinge_right",
       "hood_estop_backer", "keeper_left", "keeper_right", "estop_button",
       "estop_contact_block", "estop_contact_block_2", "end_pod_front", "end_pod_rear", "hood_rear_back_plate",
       "corner_pod_left", "corner_pod_right", "depth_cam_front", "depth_cam_rear", "depth_cam_left",
       "depth_cam_right", "usb_hub", "hub_bracket") + PLUGS + RETAINERS
LID_MOVERS = ("end_pod_front", "end_pod_rear", "hood_rear_back_plate", "corner_pod_left", "corner_pod_right",
              "depth_cam_front", "depth_cam_rear", "depth_cam_left", "depth_cam_right",
              "usb_hub", "hub_bracket") + PLUGS + RETAINERS
# The left drive arm and everything on it, for the suspension sweep (v5.1: wheel travel -4..+20 mm)
ARM_LEFT = ("drive_arm_left", "gobilda_5203_left", "motor_mount_left", "sonic_hub_left", "hyper_hub_left",
            "shaft_left", "bearing_in_left", "bearing_out_left", "collar_out_left", "hex_spacer_in_left",
            "hex_spacer_out_left", "wheel_insert_in_left", "wheel_insert_out_left", "wheel_left") + HUB_SCREWS[:4]
WHEEL_TRAVEL = (-4, 0, 4, 8, 12, 16, 20)
CHANGED = ("hood_FL", "hood_FR", "hood_RL", "hood_RR", "shaft_left", "shaft_right")   # v5.1 parts v6 cuts
LID_HINGE = (D.HINGE[0], D.HINGE[1])                         # x, z of the pin axis (along y)

# ---------------------------------------------------------------- groups, colours, printed parts
GROUPS = [  # (group, colour, name prefixes) - first match wins
    ("v6 cameras", "#e8833a", ("end_pod_", "corner_pod_", "camera_retainer_")),
    ("v6 cameras", "#b9bec5", ("depth_cam_",)),
    ("v6 cameras", "#2b2d31", ("usb_c_plug_",)),
    ("v6.1 drive", "#f2c230", ("gobilda_5203_",)),
    ("v6.1 drive", "#e8833a", ("motor_mount_",)),
    ("v6.1 drive", "#c9ccd1", ("sonic_hub_", "hyper_hub_")),
    ("v6.1 drive", "#2b2d31", ("screw_m4_hub_",)),
    ("v6.1 motor power", "#1d4f91", ("roboclaw_", "vclamp")),
    ("v6.1 motor power", "#7d8a96", ("ddr_120c_12",)),
    ("v6.1 motor power", "#e8833a", ("ddr_tray", "strip_roboclaw_", "strip_vclamp_")),
    ("v6 compute", "#2f6b3a", ("jetson_agx_xavier",)),
    ("v6 compute", "#3b3f45", ("usb_hub",)),
    ("v6 compute", "#e8833a", ("agx_tray", "hub_bracket", "strip_5v_hub")),
    ("body", "#dcdcd4", ("tub_", "hood_", "floor_", "hinge_tub_", "keeper_", "latch_body_", "inlet_", "fender_rear_",
                         "charge_socket_plate", "fan_plate", "tote_guide_", "bumper_block_")),
    ("bay", "#7fb2d9", ("tile_T", "batt_stop_", "strap_loop_", "strap_", "strip_")),
    ("bay", "#a9b0b8", ("deck_beam_",)),
    ("bay", "#6fae6f", ("deck_post_", "shock_tower_")),
    ("bay", "#5d6b7a", ("tote_",)),
    ("power and electronics", "#3a5a8c", ("battery_",)),
    ("power and electronics", "#c0392b", ("estop_button",)),
    ("power and electronics", "#4b8b5a", ("pololu_", "fuse_", "wago_", "xt90", "ssr_", "pca9685", "level_shifters", "imu_", "servo_fuse", "charge_socket", "estop_",
                                          "bay_fan", "gland_")),
    ("frame", "#a9b0b8", ("rail_", "bracket_", "front_axle_beam", "bumper_", "roller_switch_")),
    ("drive and steering", "#1e1f22", ("wheel_left", "wheel_right", "front_wheel_")),
    ("drive and steering", "#8a8f96", ("bearing_", "collar_", "shaft_", "608zz", "nut_", "washer_", "screw_",
                                       "stub_axle_", "pushrod_", "servo_horn_", "roll_stop_", "rod_collar_",
                                       "pivot_rod", "pivot_bearing_", "shock_shaft_", "hex_spacer_")),
    ("drive and steering", "#dcdcd4", ("drive_arm_", "wheel_insert_", "c_hub_", "knuckle_",
                                       "pivot_bracket_", "pivot_hub", "rod_support_")),
    ("drive and steering", "#5a5f66", ("servo_", "shock_body_")),
]
PRINTED = ("end_pod_", "corner_pod_", "camera_retainer_", "strip_", "tub_", "hood_FL", "hood_FR", "hood_ML", "hood_MR", "hood_RL",
           "hood_RR", "hood_hinge_", "hinge_tub_", "hood_rear_back_plate",
           "hood_estop_backer", "floor_", "tote_guide_", "bumper_block_", "inlet_", "charge_socket_plate", "fan_plate",
           "drive_arm_", "wheel_insert_", "tile_T", "batt_stop_", "strap_loop_", "deck_post_", "shock_tower_",
           "motor_mount_", "ddr_tray", "agx_tray", "hub_bracket", "hex_spacer_", "c_hub_", "knuckle_", "pivot_bracket_", "pivot_hub", "rod_support_", "fender_rear_")


def group_of(name):
    for g, c, pre in GROUPS:
        if name.startswith(pre):
            return g, c
    return "other", "#9aa0a6"


def is_printed(name):
    return name.startswith(PRINTED) and not name.startswith(("strap_0", "strap_1"))


# ---------------------------------------------------------------- own models for bought parts that came with vendor CAD
def _axis_of(bb, longest):
    s = [bb.size.X, bb.size.Y, bb.size.Z]
    i = int(np.argmax(s) if longest else np.argmin(s))
    return i, s


def _ring(bb, od, idia):
    i, s = _axis_of(bb, longest=False)
    rx, ry = {0: (0, 90), 1: (90, 0), 2: (0, 0)}[i]
    sol = Solid.make_cylinder(od / 2, s[i]) - Solid.make_cylinder(idia / 2, s[i])
    sol = sol.moved(Location((0, 0, -s[i] / 2))).rotate(Axis.X, rx).rotate(Axis.Y, ry)
    return sol.moved(Location(bb.center()))


def _hex_nut(bb, af, idia):
    i, s = _axis_of(bb, longest=False)
    c = bb.center()
    from build123d import RegularPolygon, extrude, Circle
    prof = RegularPolygon(af / math.sqrt(3), 6) - Circle(idia / 2)
    sol = extrude(prof, amount=s[i]).moved(Location((0, 0, -s[i] / 2)))
    if i == 0:
        sol = sol.rotate(Axis.Y, 90)
    elif i == 1:
        sol = sol.rotate(Axis.X, 90)
    return sol.moved(Location(c))


def _cap_screw(orig, d, head_d, head_h):
    """Socket head cap screw along its longest bbox axis; the head goes where the original's centre of mass is."""
    bb = orig.bounding_box()
    i, s = _axis_of(bb, longest=True)
    c = bb.center()
    com = orig.center()
    sign = 1 if [com.X, com.Y, com.Z][i] > [c.X, c.Y, c.Z][i] else -1
    L = s[i]
    sol = Solid.make_cylinder(d / 2, L - head_h).moved(Location((0, 0, -L / 2)))
    sol += Solid.make_cylinder(head_d / 2, head_h).moved(Location((0, 0, L / 2 - head_h)))
    if sign < 0:
        sol = sol.rotate(Axis.X, 180)
    if i == 0:
        sol = sol.rotate(Axis.Y, 90)
    elif i == 1:
        sol = sol.rotate(Axis.X, -90)
    return sol.moved(Location(c))


def replace_vendor(parts):
    """Cable glands, bumper switches and Onshape standard-library fasteners: drawn in design_v6.py / here from
    the makers' published numbers, so the model can be shared (the repository is public and these came with vendor
    or library CAD, or as plain stand-ins)."""
    out, log = {}, []
    for n, s in parts.items():
        bb = s.bounding_box()
        if n.startswith("gland_"):
            out[n] = D.pg13_gland(bb.center().X, bb.center().Y)
            log.append(f"{n} -> PG13.5 gland (design_v6.pg13_gland)")
            continue
        if n.startswith("roller_switch_"):
            nm = n.split(" ")[0]
            out[nm] = D.micro_switch(bb); log.append(f"{n} -> {nm}, roller lever micro switch (design_v6.micro_switch)")
            continue
        if n.startswith("608ZZ bearing"):
            out[f"608zz_{len([k for k in out if k.startswith('608zz')]) + 1}"] = _ring(bb, 22.0, 8.0); continue
        if n.startswith("Hex nut") and "M8" in n:
            out[f"nut_m8_{len([k for k in out if k.startswith('nut_m8')]) + 1}"] = _hex_nut(bb, 13.0, 8.0); continue
        if n.startswith("Plain washer") and "M8" in n:
            out[f"washer_m8_{len([k for k in out if k.startswith('washer_m8')]) + 1}"] = _ring(bb, 16.0, 8.4)
            continue
        if n.startswith("Hex socket head cap screw"):
            m5 = "M5" in n
            k = "screw_m5" if m5 else "screw_m8"
            out[f"{k}_{len([q for q in out if q.startswith(k)]) + 1}"] = _cap_screw(s, 5.0 if m5 else 8.0,
                                                                                  8.5 if m5 else 13.0,
                                                                                  5.0 if m5 else 8.0)
            continue
        out[n] = s
    return out, log


# ---------------------------------------------------------------- v5.1 -> v6
def hex_phase(shaft):
    """Where a 1/2 in hex shaft's corners point about the axle, in degrees mod 60, read from a slice 30 mm along it
    (v5.1 draws the left shaft turned 15 deg, the right one at 0)."""
    ax, az = D.AX
    bb = shaft.bounding_box()
    y = bb.min.Y + 30.0 if bb.min.Y > 0 else bb.max.Y - 30.5
    s = shaft & box(ax - 20, ax + 20, y, y + 0.5, az - 20, az + 20)
    r_c = D.HEX_AF / math.sqrt(3)
    angs = [math.degrees(math.atan2(v.Z - az, v.X - ax)) % 60 for v in s.vertices()
            if abs(v.Y - y) < 0.01 and abs(math.hypot(v.X - ax, v.Z - az) - r_c) < 0.3]
    if not angs:
        raise SystemExit("hex_phase: no hex corners found on the shaft")
    a = angs[0]
    return round(a if a < 59.95 else 0.0, 2)


# The v5.1 drawing, not the v6 change: its left shaft is turned 15 deg from its two flanged bearings' hex bore. The
# bearings' inner races turn with the shaft, so the overlap is only in the drawing; reported apart from the hits.
V5_1_DRAWING = {("shaft_left", "bearing_in_left"), ("shaft_left", "bearing_out_left")}


def to_v6(parts):
    log = []
    p = {}
    for n, s in parts.items():
        if n in REMOVE or n.startswith(REMOVE_PREFIX):
            log.append(f"removed {n}")
            continue
        if n in V6_PARTS:                                # rebuilt below from design_v6.py
            continue
        p[RENAME.get(n, n)] = s
        if n in RENAME:
            log.append(f"renamed {n} -> {RENAME[n]}")
    p, vlog = replace_vendor(p)
    log += vlog
    # hood front corners and rear wall: cut from the v5.1 pieces
    base = _base(BASE, parts, ("hood_FL", "hood_FR"))
    for n, side in (("hood_FL", 1), ("hood_FR", -1)):
        before = base[n].volume
        p[n] = cut_keep_voids(base[n], D.hood_front_cut(side), n, add=D.hood_front_add(side))
        log.append(f"{n}: v5.1's webcam and stereo-bar openings filled, {D.PAD:g} mm pads inside the skin under the "
                   f"corner and front pods, then their openings and M3 holes: {(p[n].volume - before) / 1000:+.1f} cm3")
    base = _base(BASE_REAR, parts, ("hood_RL", "hood_RR"))
    for n in ("hood_RL", "hood_RR"):
        before = base[n].volume
        p[n] = cut_keep_voids(base[n], D.hood_rear_cut(), n)
        log.append(f"{n}: the rear camera opening, its M3 holes and the rib notch: {(p[n].volume - before) / 1000:+.1f} cm3")
    # the 1/2 in hex shafts now start inside the Hyper Hubs
    for n, sgn in (("shaft_left", 1), ("shaft_right", -1)):
        y0, y1 = sorted((sgn * D.SHAFT_Y0, sgn * 400.0))
        before = p[n].bounding_box().size.Y
        p[n] = one_solid(p[n] & box(-400, 0, y0, y1, 0, 200), n)
        log.append(f"{n}: cut to {p[n].bounding_box().size.Y:.1f} mm (was {before:.1f}), starts at y {sgn * D.SHAFT_Y0:+.1f}")
    new = {"end_pod_front": D.end_pod(1), "end_pod_rear": D.end_pod(-1), "depth_cam_front": D.end_camera(1),
           "depth_cam_rear": D.end_camera(-1), "jetson_agx_xavier": D.jetson_agx_xavier(), "agx_tray": D.agx_tray(),
           "usb_hub": D.usb_hub(), "hub_bracket": D.hub_bracket(),
           "hood_rear_back_plate": D.rear_back_plate(),
           "roboclaw_2x15a": D.roboclaw(), "vclamp": D.vclamp(), "ddr_120c_12": D.ddr_120c_12(),
           "ddr_tray": D.ddr_tray()}
    for side, nm in ((1, "left"), (-1, "right")):
        new[f"corner_pod_{nm}"] = D.corner_pod(side)
        new[f"depth_cam_{nm}"] = D.depth_camera(side)
        new[f"gobilda_5203_{nm}"] = D.gobilda_5203(side)
        new[f"motor_mount_{nm}"] = D.motor_mount(side)
        new[f"sonic_hub_{nm}"] = D.sonic_hub(side)
        new[f"hyper_hub_{nm}"] = D.hyper_hub(side, hex_phase(p[f"shaft_{nm}"]))
        for k, sc in enumerate(D.hub_screws(side), 1):
            new[f"screw_m4_hub_{nm}_{k}"] = sc
    new.update({f"usb_c_plug_{nm}": D.usb_plug(nm) for nm in D.pod_poses()})
    new.update({f"camera_retainer_{nm}": D.retainer(nm) for nm in D.pod_poses()})
    new.update(D.board_strips())
    p.update({n: one_solid(s, n) for n, s in new.items()})
    # the hub's 5 V regulator: a second board of the D42V55F12's family, beside it on tile T3, on a copy of its strip
    shift = Location((0, D.REG5_DY, 0))
    p["pololu_d42v55f5_hub"] = p["pololu_d42v55f12_jetson"].moved(shift)
    p["strip_5v_hub"] = p["strip_12v"].moved(shift)
    log.append("added " + ", ".join(V6_PARTS))
    return p, log


def _base(path, parts, names):
    """The v5.1 pieces a v6 cut starts from, cached on the first run so a cut is never applied twice."""
    if os.path.exists(path):
        return read_brep_compound(path)
    base = {n: parts[n] for n in names}
    os.makedirs(os.path.dirname(path), exist_ok=True)
    write_brep_compound(base, path)
    return base


def _signed_volume(s):
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    g = GProp_GProps()
    BRepGProp.VolumeProperties_s(s.wrapped, g)
    return g.Mass()


def one_solid(shape, name):
    """A boolean result as one solid; refuses anything that came apart."""
    sols = [s for s in shape.solids() if _signed_volume(s) > 0]
    if len(sols) != 1:
        raise RuntimeError(f"{name}: {len(sols)} solids after the booleans")
    return sols[0]


def cut_keep_voids(base, tool, name, add=None):
    """(base + add) - tool, keeping base's closed inner cavities. The v5.1 hood pieces have one (10 x 34 x 10 mm, by
    the latch keeper) and OCCT can hand it back from a cut as a separate inside-out solid, so work on the outer shell
    and put the cavities back as inner shells. `add` must stay clear of the cavities."""
    from OCP.BRep import BRep_Builder
    from OCP.TopoDS import TopoDS_Solid
    shells = sorted(base.shells(), key=lambda sh: -abs(sh.volume))
    outer = Solid(shells[0])
    if add is not None:
        if any((Solid(sh) & add).volume > 0 for sh in shells[1:]):
            raise RuntimeError(f"{name}: the added material reaches an inner cavity")
        outer = one_solid(outer + add, name)
    main = one_solid(outer - tool, name)
    b = BRep_Builder()
    so = TopoDS_Solid()
    b.MakeSolid(so)
    for sh in main.shells():
        b.Add(so, sh.wrapped)
    for sh in shells[1:]:
        b.Add(so, sh.wrapped)
    out = Solid(so)
    if not out.is_valid or _signed_volume(out) <= 0:
        raise RuntimeError(f"{name}: invalid after putting the cavities back")
    return out


def write_brep_compound(parts, path):
    """Several named solids in one BREP file (names in a sidecar .json, in order)."""
    from OCP.BRepTools import BRepTools
    comp = Compound([parts[k] for k in parts])
    BRepTools.Write_s(comp.wrapped, path)
    json.dump(list(parts), open(path + ".json", "w"))


def read_brep_compound(path):
    from OCP.BRep import BRep_Builder
    from OCP.BRepTools import BRepTools
    from OCP.TopoDS import TopoDS_Shape
    sh = TopoDS_Shape()
    BRepTools.Read_s(sh, path, BRep_Builder())
    names = json.load(open(path + ".json"))
    sols = Compound(sh).solids()
    return dict(zip(names, sols))


# ---------------------------------------------------------------- checks
def _overlap(a, b, tol=0.0):
    return (a.min.X < b.max.X - tol and b.min.X < a.max.X - tol and a.min.Y < b.max.Y - tol and
            b.min.Y < a.max.Y - tol and a.min.Z < b.max.Z - tol and b.min.Z < a.max.Z - tol)


def interference(p, names, against=None, min_mm3=1.0):
    """Volume shared by each part in `names` with every other part (bounding boxes first)."""
    against = against or list(p)
    bbs = {n: p[n].bounding_box() for n in set(names) | set(against)}
    hits, pairs = [], 0
    for a in names:
        for b in against:
            if a == b or (b in names and b < a):
                continue
            if not _overlap(bbs[a], bbs[b], 0.01):
                continue
            pairs += 1
            v = (p[a] & p[b]).volume
            if v > min_mm3:
                hits.append({"a": a, "b": b, "mm3": round(v, 1)})
    return hits, pairs


def lid_rotate(s, deg):
    """Open the lid by `deg` (front goes up) about the hinge pin."""
    return s.rotate(Axis((LID_HINGE[0], 0, LID_HINGE[1]), (0, 1, 0)), -deg)


def lid_swing(p, movers, step=5, top=110):
    fixed = [n for n in p if n not in LID]
    fbb = {n: p[n].bounding_box() for n in fixed}
    out = []
    for deg in range(step, top + 1, step):
        for m in movers:
            s = lid_rotate(p[m], deg)
            bb = s.bounding_box()
            for f in fixed:
                if _overlap(bb, fbb[f], 0.01):
                    v = (s & p[f]).volume
                    if v > 1.0:
                        out.append({"deg": deg, "part": m, "hits": f, "mm3": round(v, 1)})
    return out


def _mesh(shape, tol=0.4):
    v, t = shape.tessellate(tol, 0.4)
    V = np.array([(q.X, q.Y, q.Z) for q in v], dtype=np.float64)
    T = np.array(t, dtype=np.int64).reshape(-1, 3)
    return V[T]                                             # (n, 3, 3)


def _first_hit(orig, dirs, tris, chunk=4096):
    """Möller-Trumbore: distance to the first triangle for each ray (inf if none)."""
    best = np.full(len(dirs), np.inf)
    who = np.full(len(dirs), -1)
    v0, e1, e2 = tris[:, 0], tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0]
    for s in range(0, len(v0), chunk):
        a0, a1, a2 = v0[s:s + chunk], e1[s:s + chunk], e2[s:s + chunk]
        pv = np.cross(dirs[:, None, :], a2[None])                   # (r, t, 3)
        det = np.einsum("rtk,tk->rt", pv, a1)
        ok = np.abs(det) > 1e-9
        inv = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)
        tv = orig - a0                                               # (t, 3)
        u = np.einsum("rtk,tk->rt", pv, tv) * inv
        qv = np.cross(tv, a1)                                        # (t, 3)
        v = np.einsum("rk,tk->rt", dirs, qv) * inv
        d = np.einsum("tk,tk->t", a2, qv)[None] * inv
        hit = ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (d > 1e-3)
        d = np.where(hit, d, np.inf)
        i = np.argmin(d, axis=1)
        dm = d[np.arange(len(dirs)), i]
        better = dm < best
        best[better] = dm[better]
        who[better] = (i + s)[better]
    return best, who


def camera_poses():
    """(name, face centre, yaw, tilt) of the four D435i."""
    out = [("depth_cam_front", D.end_origin(1), D.end_yaw(1), D.END_TILT)]
    for side, nm in ((1, "depth_cam_left"), (-1, "depth_cam_right")):
        out.append((nm, D.corner_origin(side), side * D.CORNER_YAW, D.CORNER_TILT))
    out.append(("depth_cam_rear", D.end_origin(-1), D.end_yaw(-1), D.END_TILT))
    return out


def camera_views(p):
    """For each camera: the share of its view the rover itself blocks, and by what; where the ground comes into
    view. Rays from each lens, over the field the checks assume (design_v6)."""
    cams = []
    for nm, o, yaw_d, tilt_d in camera_poses():
        yaw, tilt = math.radians(yaw_d), math.radians(tilt_d)
        lens = [o + Vector(-math.sin(yaw) * y, math.cos(yaw) * y, 0) + Vector(math.cos(yaw), math.sin(yaw), 0) * 0.9
                for y in D.DEPTH_LENS_Y]
        cams.append((nm, lens, yaw, tilt, D.DEPTH_HFOV + D.FOV_MARGIN, D.DEPTH_VFOV + D.FOV_MARGIN, "rect"))
    occl = {n: s for n, s in p.items() if n not in CAMERAS
            and (s.bounding_box().max.X > 100 or s.bounding_box().min.X < -100)}
    names, tris = [], []
    for n, s in occl.items():
        m = _mesh(s)
        tris.append(m)
        names += [n] * len(m)
    tris = np.concatenate(tris)
    names = np.array(names)
    out = []
    for nm, lens, yaw, tilt, hf, vf, kind in cams:
        dirs = []
        for a in np.linspace(-1, 1, 31):
            for b in np.linspace(-1, 1, 21):
                dirs.append((1.0, a * math.tan(math.radians(hf / 2)), b * math.tan(math.radians(vf / 2))))
        d = np.array(dirs, dtype=np.float64)
        d /= np.linalg.norm(d, axis=1)[:, None]
        # camera frame -> world: tilt down about y, then yaw about z
        ct, st = math.cos(tilt), math.sin(tilt)
        d = np.stack([d[:, 0] * ct + d[:, 2] * st, d[:, 1], -d[:, 0] * st + d[:, 2] * ct], 1)
        cy, sy = math.cos(yaw), math.sin(yaw)
        d = np.stack([d[:, 0] * cy - d[:, 1] * sy, d[:, 0] * sy + d[:, 1] * cy, d[:, 2]], 1)
        blocked, by, total = 0, {}, 0
        ground = []
        for L in lens:
            org = np.array([L.X, L.Y, L.Z])
            dist, who = _first_hit(org, d, tris)
            tg = np.where(d[:, 2] < -1e-6, -org[2] / np.where(d[:, 2] < -1e-6, d[:, 2], -1), np.inf)
            b = dist < np.minimum(tg, 3000)
            total += len(d)
            blocked += int(b.sum())
            for n in names[who[b]]:
                by[n] = by.get(n, 0) + 1
            free = (~b) & np.isfinite(tg)
            if free.any():
                gp = org[None, :2] + d[free, :2] * tg[free, None]
                # distance from the body outline (rounded rectangle) to each visible ground point
                dx = np.maximum(np.abs(gp[:, 0]) - (D.BL / 2 - D.BR), 0)
                dy = np.maximum(np.abs(gp[:, 1]) - (D.BW / 2 - D.BR), 0)
                ground.append(np.hypot(dx, dy) - D.BR)
        g = np.concatenate(ground) if ground else np.array([np.nan])
        out.append({"camera": nm, "rays": total, "blocked_pct": round(100 * blocked / total, 2),
                    "blocked_by": dict(sorted(by.items(), key=lambda kv: -kv[1])[:6]),
                    "nearest_ground_seen_from_body_mm": round(float(np.nanmin(g)), 0)})
    return out


def suspension_sweep(p):
    """Turn the left drive arm and everything on it about the pivot for the v5.1 wheel travel, against every part
    that does not move with it (the right side is the mirror image)."""
    from design_v5 import PIVOT
    px, pz = PIVOT
    ax, az = D.AX
    piv = Axis((px, 0, pz), (0, 1, 0))
    r0, a0 = math.hypot(ax - px, az - pz), math.atan2(az - pz, ax - px)
    movers = [n for n in ARM_LEFT if n in p and not n.startswith(("drive_arm", "wheel", "bearing", "collar",
                                                                    "hex_spacer", "shaft"))]
    fixed = {n: s for n, s in p.items() if n not in ARM_LEFT and not n.startswith(("shock_shaft", "shock_body"))}
    fbb = {n: s.bounding_box() for n, s in fixed.items()}
    rows, hits = [], []
    for w in WHEEL_TRAVEL:
        ang = -math.degrees(math.asin((math.sin(a0) * r0 + w) / r0) - a0)
        low = 1e9
        for m in movers:
            s = p[m].rotate(piv, ang)
            bb = s.bounding_box()
            low = min(low, bb.min.Z)
            for f, fb in fbb.items():
                if _overlap(bb, fb, 0.01):
                    v = (s & fixed[f]).volume
                    if v > 1.0:
                        hits.append({"wheel_travel_mm": w, "part": m, "hits": f, "mm3": round(v, 1)})
        rows.append({"wheel_travel_mm": w, "arm_rotation_deg": round(ang, 2), "lowest_point_z": round(low, 1)})
    return {"checked": "the 5203, its mount, hubs and hub screws on the left arm, turned with the arm for wheel "
                       "travel -4..+20 mm (v5.1), against every part that does not move with the arm",
            "movers": movers, "rows": rows, "hits": hits}


def drive_layout(p):
    """Where the drive parts ended up along the axle (left side), and the ground clearance under them."""
    def yr(n):
        b = p[n].bounding_box()
        return [round(b.min.Y, 1), round(b.max.Y, 1)]
    names = ("gobilda_5203_left", "motor_mount_left", "drive_arm_left", "sonic_hub_left", "hyper_hub_left",
             "shaft_left", "hex_spacer_in_left", "bearing_in_left")
    return {"along_y_left": {n: yr(n) for n in names if n in p},
            "motor_face_y": D.GB_FACE_Y, "rex_tip_y": D.GB_FACE_Y + D.GB_SHAFT, "hex_shaft_starts_y": D.SHAFT_Y0,
            "hex_engagement_in_hyper_hub_mm": round(D.HYPER_Y[1] - D.SHAFT_Y0, 1),
            "rex_engagement_in_sonic_hub_mm": round(min(D.GB_FACE_Y + D.GB_SHAFT, D.HUB_Y0 + D.SONIC[2]) - D.HUB_Y0, 1),
            "gap_between_the_motors_mm": round(p["gobilda_5203_left"].bounding_box().min.Y
                                               - p["gobilda_5203_right"].bounding_box().max.Y, 1),
            "lowest_drive_part_z": round(min(p[n].bounding_box().min.Z for n in ("gobilda_5203_left",
                                                                                 "motor_mount_left")), 1),
            "shaft_length_mm": round(p["shaft_left"].bounding_box().size.Y, 1)}


# ---------------------------------------------------------------- outputs
def write_outputs(p, out):
    os.makedirs(os.path.join(out, "brep"), exist_ok=True)
    meta, sols = [], []
    from OCP.BRepTools import BRepTools
    for n in sorted(p):
        s = p[n]
        g, c = group_of(n)
        s.label = n
        s.color = Color(c)
        sols.append(s)
        bb = s.bounding_box()
        BRepTools.Write_s(s.wrapped, os.path.join(out, "brep", f"{n}.brep"))
        meta.append({"name": n, "group": g, "color": c, "printed": is_printed(n),
                     "new_in_v6": n in V6_PARTS or n in CHANGED,
                     "min": [round(v, 1) for v in (bb.min.X, bb.min.Y, bb.min.Z)],
                     "max": [round(v, 1) for v in (bb.max.X, bb.max.Y, bb.max.Z)],
                     "vol_cm3": round(s.volume / 1000, 2)})
    json.dump(meta, open(os.path.join(out, "parts.json"), "w"), indent=1)
    asm = Compound(label="campus_rover_v6", children=sols)
    export_step(asm, os.path.join(out, "campus_rover_v6.step"))
    sys.path.insert(0, os.path.join(HERE, "..", "..", "rover_v5", "cad"))
    import meshes
    meshes.write(p, os.path.join(out, "v6"))
    return meta


def load(source, cache_dir):
    st = os.stat(source)
    key = os.path.join(cache_dir, f"src_{os.path.basename(source)}_{st.st_size}_{int(st.st_mtime)}.pkl")
    if os.path.exists(key):
        return pickle.load(open(key, "rb"))
    if source.lower().endswith(".fcstd"):
        from fcstd import read_fcstd
        parts = read_fcstd(source)
    else:
        parts = read(source)
    os.makedirs(cache_dir, exist_ok=True)
    pickle.dump(parts, open(key, "wb"))
    return parts


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--source", required=True, help="model/campus_rover_v6.FCStd, or a named STEP")
    ap.add_argument("--out", default=os.path.join(WORK, "out"))
    ap.add_argument("--no-checks", action="store_true")
    a = ap.parse_args()
    t0 = time.time()
    src = load(a.source, os.path.join(WORK, "cache"))
    print(f"read {len(src)} parts in {time.time() - t0:.0f} s")
    p, log = to_v6(src)
    for line in log:
        print(" ", line)
    checks = {"source": os.path.basename(a.source), "parts": len(p), "changes": log}
    if not a.no_checks:
        bought = [n for n in p if n.startswith(("gland_", "roller_switch_"))]
        new = list(V6_PARTS) + list(CHANGED) + bought
        t = time.time()
        hits, pairs = interference(p, new)
        drawn = [h for h in hits if (h["a"], h["b"]) in V5_1_DRAWING or (h["b"], h["a"]) in V5_1_DRAWING]
        hits = [h for h in hits if h not in drawn]
        checks["interference"] = {"checked": "every v6 part (the four D435i and their pods, the AGX Xavier and its "
                                             "tray, the USB hub, its bracket and its 5 V regulator, the 5203 "
                                             "motors, mounts, hubs and screws, the RoboClaw, VClamp and 12 V "
                                             "converter), the cut hood pieces and shafts, and the glands and bumper "
                                             "switches drawn here, against every part",
                                  "pairs_tested": pairs, "hits_over_1mm3": hits,
                                  "v5_1_drawing": {"pairs": drawn, "why": "v5.1 draws the left 1/2 in hex shaft "
                                                   "turned 15 deg from its flanged bearings' hex bore; the inner "
                                                   "races turn to meet the shaft, so it is not a clash on the rover"}}
        print(f"interference: {len(hits)} hits in {pairs} pairs ({time.time() - t:.0f} s)")
        t = time.time()
        sw = lid_swing(p, list(LID_MOVERS))
        checks["lid_swing"] = {"checked": "parts on the lid (front, corner and rear pods, cameras, USB plugs and "
                                          "camera retainers, the rear back plate, the USB hub and its bracket), "
                                          "opened 5..110 deg about the hinge pin, "
                                          "against every part that stays", "hits_over_1mm3": sw}
        print(f"lid swing: {len(sw)} hits ({time.time() - t:.0f} s)")
        t = time.time()
        checks["suspension_sweep"] = suspension_sweep(p)
        print(f"suspension sweep ({time.time() - t:.0f} s):", json.dumps(checks["suspension_sweep"]["hits"]))
        t = time.time()
        checks["camera_views"] = camera_views(p)
        checks["cameras"] = D.camera_rig()
        print(f"camera views ({time.time() - t:.0f} s):", json.dumps(checks["camera_views"], indent=1))
        bb = Compound(list(p.values())).bounding_box()
        checks["overall_mm"] = {"x": [round(bb.min.X, 1), round(bb.max.X, 1)], "y": [round(bb.min.Y, 1),
                                round(bb.max.Y, 1)], "z": [round(bb.min.Z, 1), round(bb.max.Z, 1)]}
        lo, ro = p["corner_pod_left"].bounding_box(), p["corner_pod_right"].bounding_box()
        checks["corner_pod_stands_out_mm"] = {"front_left": round(lo.max.X - D.FRONT_X, 1),
                                              "front_right": round(ro.max.X - D.FRONT_X, 1),
                                              "side_left": round(lo.max.Y - D.BW / 2, 1),
                                              "side_right": round(-ro.min.Y - D.BW / 2, 1),
                                              "inside_bumper_line_x": D.FRONT_X + 27.0,
                                              "inside_wheel_track_y": 347.8}
        checks["end_pod_stands_out_mm"] = {"front": round(p["end_pod_front"].bounding_box().max.X - D.FRONT_X, 1),
                                           "rear": round(-p["end_pod_rear"].bounding_box().min.X - D.FRONT_X, 1)}
        checks["drive"] = drive_layout(p)
    meta = write_outputs(p, a.out)
    json.dump(checks, open(os.path.join(a.out, "checks.json"), "w"), indent=1)
    print(f"wrote {len(meta)} parts to {a.out} in {time.time() - t0:.0f} s")


if __name__ == "__main__":
    main()
