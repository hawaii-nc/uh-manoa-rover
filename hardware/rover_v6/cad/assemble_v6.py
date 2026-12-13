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
from build123d import Axis, Color, Compound, Location, Pos, Solid, Vector, export_step

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import design_v6 as D  # noqa: E402
from design_v5 import box, cyl_z  # noqa: E402
from step_names import read  # noqa: E402

WORK = os.environ.get("ROVER_V6_WORK", os.path.expanduser("~/rover_v6_work"))
BASE = os.path.join(HERE, "base", "hood_front_v5_1.brep")   # hood_FL + hood_FR before the v6 corner cuts

# ---------------------------------------------------------------- what changes from v5.1
REMOVE_PREFIX = ("raspberry_pi_5",)                           # compute: the Jetson does it all
REMOVE = {
    "strip_pi_a", "strip_pi_b",                               # the Pi's strips
    "cam_front_left", "cam_front_right", "cam_left", "cam_right",   # 4x Logitech C270
    "hood_stereo_pod", "hood_stereo_back_cap",                # C270 stereo bar (its back plate stays: the T265 pod uses it)
    "hood_pod_left", "hood_pod_right", "hood_pod_cap_left", "hood_pod_cap_right",   # C270 corner pods
    "usb_hub_4port", "usb_hub_bracket",                       # the Jetson has 4 USB-A ports: 3 cameras + CANable
}
RENAME = {"pololu_d42v55f5_pi": "pololu_d42v55f12_jetson",   # same board family and footprint, 12 V out
          "fuse_pi_3A_58V": "fuse_jetson_3A_58V",
          "strip_5v": "strip_12v"}
V6_PARTS = ("t265_pod", "t265", "corner_pod_left", "corner_pod_right", "depth_cam_left", "depth_cam_right",
            "jetson_orin_nano", "strip_jetson_a", "strip_jetson_b")
LID = ("hood_FL", "hood_FR", "hood_ML", "hood_MR", "hood_RL", "hood_RR", "hood_hinge_left", "hood_hinge_right",
       "hood_estop_backer", "hood_stereo_back_plate", "keeper_left", "keeper_right", "estop_button",
       "estop_contact_block", "estop_contact_block_2", "t265_pod", "t265", "corner_pod_left", "corner_pod_right",
       "depth_cam_left", "depth_cam_right")
LID_HINGE = (D.HINGE[0], D.HINGE[1])                         # x, z of the pin axis (along y)

# ---------------------------------------------------------------- groups, colours, printed parts
GROUPS = [  # (group, colour, name prefixes) - first match wins
    ("v6 cameras", "#e8833a", ("t265_pod", "corner_pod_")),
    ("v6 cameras", "#2b2d31", ("t265",)),
    ("v6 cameras", "#b9bec5", ("depth_cam_",)),
    ("v6 compute", "#2f6b3a", ("jetson_orin_nano",)),
    ("v6 compute", "#e8833a", ("strip_jetson_",)),
    ("body", "#dcdcd4", ("tub_", "hood_", "floor_", "hinge_tub_", "keeper_", "latch_body_", "inlet_", "fender_rear_",
                         "charge_socket_plate", "fan_plate", "tote_guide_", "bumper_block_")),
    ("bay", "#7fb2d9", ("tile_T", "batt_stop_", "strap_loop_", "strap_", "strip_")),
    ("bay", "#a9b0b8", ("deck_beam_",)),
    ("bay", "#6fae6f", ("deck_post_", "shock_tower_")),
    ("bay", "#5d6b7a", ("tote_",)),
    ("power and electronics", "#3a5a8c", ("battery_",)),
    ("power and electronics", "#c0392b", ("estop_button",)),
    ("power and electronics", "#4b8b5a", ("pololu_", "fuse_", "wago_", "xt90", "ssr_", "canable", "can_terminator",
                                          "pca9685", "level_shifters", "imu_", "servo_fuse", "charge_socket", "estop_",
                                          "bay_fan", "gland_")),
    ("frame", "#a9b0b8", ("rail_", "bracket_", "front_axle_beam", "bumper_", "roller_switch_")),
    ("drive and steering", "#303338", ("rs00",)),
    ("drive and steering", "#1e1f22", ("wheel_left", "wheel_right", "front_wheel_")),
    ("drive and steering", "#8a8f96", ("bearing_", "collar_", "shaft_", "608zz", "nut_", "washer_", "screw_",
                                       "stub_axle_", "pushrod_", "servo_horn_", "roll_stop_", "rod_collar_",
                                       "pivot_rod", "pivot_bearing_", "shock_shaft_", "hex_spacer_")),
    ("drive and steering", "#dcdcd4", ("drive_arm_", "hex_adapter_", "wheel_insert_", "c_hub_", "knuckle_",
                                       "pivot_bracket_", "pivot_hub", "rod_support_", "rs00_skid_")),
    ("drive and steering", "#5a5f66", ("servo_", "shock_body_")),
]
PRINTED = ("t265_pod", "corner_pod_", "strip_", "tub_", "hood_FL", "hood_FR", "hood_ML", "hood_MR", "hood_RL",
           "hood_RR", "hood_hinge_", "hinge_tub_", "hood_stereo_back_plate", "hood_estop_backer", "floor_",
           "tote_guide_", "bumper_block_", "inlet_", "charge_socket_plate", "fan_plate", "drive_arm_", "hex_adapter_",
           "wheel_insert_", "tile_T", "batt_stop_", "strap_loop_", "deck_post_", "shock_tower_", "rs00_skid_",
           "hex_spacer_", "c_hub_", "knuckle_", "pivot_bracket_", "pivot_hub", "rod_support_", "fender_rear_")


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
    """RS00, cable glands, bumper switches and Onshape standard-library fasteners: drawn in design_v6.py / here from
    the makers' published numbers, so the model can be shared (the repository is public and these came with vendor
    or library CAD, or as plain stand-ins)."""
    out, log = {}, []
    for n, s in parts.items():
        bb = s.bounding_box()
        if n.startswith("rs00") and not n.startswith("rs00_skid"):
            if bb.size.X > 40:                       # the motor body (the small pieces are its connector)
                side = 1 if bb.center().Y > 0 else -1
                out[f"rs00_{'left' if side > 0 else 'right'}"] = D.rs00(side)
                log.append(f"{n} -> RobStride RS00 (design_v6.rs00)")
            continue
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
    # hood front corners: cut from the v5.1 pieces
    if os.path.exists(BASE):
        base = read_brep_compound(BASE)
    else:
        base = {"hood_FL": parts["hood_FL"], "hood_FR": parts["hood_FR"]}
        os.makedirs(os.path.dirname(BASE), exist_ok=True)
        write_brep_compound(base, BASE)
    for n, side in (("hood_FL", 1), ("hood_FR", -1)):
        before = base[n].volume
        p[n] = cut_keep_voids(base[n], D.hood_corner_cut(side), n, add=D.hood_corner_pad(side))
        log.append(f"{n}: {D.PAD:g} mm pad inside the corner skin, then the corner opening for the depth camera: "
                   f"{(p[n].volume - before) / 1000:+.1f} cm3")
    new = {"t265_pod": D.t265_pod(), "t265": D.t265_camera(), "jetson_orin_nano": D.jetson_orin_nano()}
    for side, nm in ((1, "left"), (-1, "right")):
        new[f"corner_pod_{nm}"] = D.corner_pod(side)
        new[f"depth_cam_{nm}"] = D.depth_camera(side)
    new.update(D.jetson_strips())
    p.update({n: one_solid(s, n) for n, s in new.items()})
    log.append("added " + ", ".join(V6_PARTS))
    return p, log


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


def camera_views(p):
    """For each camera: the share of its view the rover itself blocks, and by what; where the ground comes into
    view. Rays from each lens, over the field the checks assume (design_v6)."""
    cams = []
    yaw_l = math.radians(D.CORNER_YAW)
    for side, nm in ((1, "depth_cam_left"), (-1, "depth_cam_right")):
        o = D.corner_origin(side)
        yaw, tilt = side * yaw_l, math.radians(D.CORNER_TILT)
        lens = [o + Vector(-math.sin(yaw) * y, math.cos(yaw) * y, 0) + Vector(math.cos(yaw), math.sin(yaw), 0) * 0.9
                for y in D.DEPTH_LENS_Y]
        cams.append((nm, lens, yaw, tilt, D.DEPTH_HFOV + D.FOV_MARGIN, D.DEPTH_VFOV + D.FOV_MARGIN, "rect"))
    lens = [Vector(D.FRONT_X + 1.3, y, D.CAM_Z) for y in (-D.T265_BASELINE / 2, D.T265_BASELINE / 2)]
    cams.append(("t265", lens, 0.0, math.radians(D.T265_TILT), 163.0, 163.0, "fisheye"))
    occl = {n: s for n, s in p.items() if n not in ("t265", "depth_cam_left", "depth_cam_right")
            and s.bounding_box().max.X > 100}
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
        if kind == "rect":
            for a in np.linspace(-1, 1, 31):
                for b in np.linspace(-1, 1, 21):
                    dirs.append((1.0, a * math.tan(math.radians(hf / 2)), b * math.tan(math.radians(vf / 2))))
        else:                                              # fisheye: every direction within 81.5 deg of the axis
            for th in np.linspace(0, math.radians(hf / 2), 18)[1:]:
                for ph in np.linspace(0, 2 * math.pi, 48, endpoint=False):
                    dirs.append((math.cos(th), math.sin(th) * math.cos(ph), math.sin(th) * math.sin(ph)))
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
                     "new_in_v6": n in V6_PARTS or n in ("hood_FL", "hood_FR"),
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
        bought = [n for n in p if n.startswith(("rs00_left", "rs00_right", "gland_", "roller_switch_"))]
        new = [n for n in V6_PARTS] + ["hood_FL", "hood_FR"] + bought
        t = time.time()
        hits, pairs = interference(p, new)
        checks["interference"] = {"checked": "every v6 part, the two cut hood pieces and the bought parts drawn here "
                                             "(RS00, glands, bumper switches) against every part",
                                  "pairs_tested": pairs, "hits_over_1mm3": hits}
        print(f"interference: {len(hits)} hits in {pairs} pairs ({time.time() - t:.0f} s)")
        t = time.time()
        movers = ["t265_pod", "t265", "corner_pod_left", "corner_pod_right", "depth_cam_left", "depth_cam_right"]
        sw = lid_swing(p, movers)
        checks["lid_swing"] = {"checked": "camera parts on the lid, opened 5..110 deg about the hinge pin, against "
                                          "every part that stays", "hits_over_1mm3": sw}
        print(f"lid swing: {len(sw)} hits ({time.time() - t:.0f} s)")
        t = time.time()
        checks["camera_views"] = camera_views(p)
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
    meta = write_outputs(p, a.out)
    json.dump(checks, open(os.path.join(a.out, "checks.json"), "w"), indent=1)
    print(f"wrote {len(meta)} parts to {a.out} in {time.time() - t0:.0f} s")


if __name__ == "__main__":
    main()
