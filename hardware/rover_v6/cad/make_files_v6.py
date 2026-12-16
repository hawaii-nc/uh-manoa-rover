"""Print files from the v6 model: STL and 3MF in print orientation, and a table of sizes and bed fit.

    python cad/make_files_v6.py                 # the parts that are new or changed in v6
    python cad/make_files_v6.py --all           # every printed part

Reads assemble_v6.py's output (parts.json + brep/). Files are named after the part as it sits in the rover. Print
each left and right part: most are mirror images, the corner pods are not.
"""
import argparse
import json
import math
import os
import sys

from build123d import Axis, GeomType, Mesher, Pos, Shape, Solid, export_stl

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import design_v6 as D  # noqa: E402

WORK = os.environ.get("ROVER_V6_WORK", os.path.expanduser("~/rover_v6_work"))
BEDS = {"220": (220.0, 220.0, 250.0), "256": (256.0, 256.0, 256.0)}   # common bed / Bambu P1S, X1C class
NOTES = {
    "end_pod_front": "Prints face down: the visor's front edge on the bed, the open back up; a little support "
                     "under the flange. PETG or ASA, 4 walls. 4x M3 x 12 through the flange and the hood front's 3 mm pad, "
                     "washers and nuts inside; the D435i on its 1/4-20 screw up through the housing floor. Slide an "
                     "M3 nut into each of the two bosses at the housing's back for camera_retainer_front.",
    "end_pod_rear": "The same shape as end_pod_front turned 180 deg about z: print two of either file. 4x M3 x 12 "
                    "through the rear wall and hood_rear_back_plate.",
    "hood_rear_back_plate": "Flat on its face, no supports. PETG or ASA. A 3 mm frame the shape of the pod's flange: "
                            "inside the rear wall it takes the 4x M3 nuts and ties hood_RL and hood_RR together "
                            "across the notch in their middle rib. It is also the template for cutting the opening, with "
                            "the two small notches the pod's retainer bosses pass through.",
    "hood_RL": "v5.1 hood rear-left section with half the rear camera opening, two of the M3 holes and half the rib "
               "notch. Same settings as the other hood sections.",
    "hood_RR": "Mirror of hood_RL.",
    "motor_mount_left": "Counterbored face down (the face against the arm), the cradle standing up. PETG "
                        "or ASA, 5 walls, 40 % infill: it carries the motor's torque into the arm. A little "
                        "support in the cable tie slots (about 8 g). Fit the motor "
                        "first with 4x M4 x 10 from this face, then 5x M3 x 18 from the arm's outer face into the "
                        "nuts in the pockets.",
    "motor_mount_right": "Mirror of motor_mount_left.",
    "ddr_tray": "Base down, no supports. PETG. 4x M5 through the bay floor beside tile T2 (drill the floor to the "
                "tray's holes), nylon nuts underneath; one 20 mm hook-and-loop strap through the end slots over the "
                "converter, clear of its terminals.",
    "strip_roboclaw_a": "Flat. M3 nuts slide into the channel underneath (all four board strips).",
    "strip_roboclaw_b": "Flat.",
    "strip_vclamp_a": "Flat.",
    "strip_vclamp_b": "Flat.",
    "corner_pod_left": "Prints face down: the visor's front edge on the bed, the open back up; support under the "
                       "flange. PETG or ASA, 4 walls. 4x M3 x 12 with washers, nuts inside on the hood's 3 mm pad; "
                       "the camera's 1/4-20 screw goes up through the floor; an M3 nut in each of the two bosses at "
                       "the housing's back for the retainer.",
    "corner_pod_right": "Not a mirror of the left pod: the USB plug room is at the camera's right end in both, "
                        "toward the front on the left pod and toward the back on the right. Same settings.",
    "hood_FL": "v5.1 hood front-left section, reprinted: the old webcam and stereo-bar openings filled, a 3 mm pad "
               "inside the skin under each pod's flange, the corner and front camera openings (each with two "
               "small notches the pod's retainer bosses pass through) and their M3 holes. "
               "Same settings as the other hood sections.",
    "hood_FR": "Mirror of hood_FL.",
    "camera_retainer_front": "All four retainers are the same part: print four of any one file. Flat, the camera "
                             "side on the bed, the cable tie lug up; no supports. PETG. It closes the back of a camera "
                             "housing once the camera is in: 2x M3 x 12 with washers into the nuts in the housing's "
                             "two bosses. A cable tie through the lug's slot and round the USB cable, just behind the "
                             "plug.",
    "camera_retainer_left": "The same part as camera_retainer_front.",
    "camera_retainer_right": "The same part as camera_retainer_front.",
    "camera_retainer_rear": "The same part as camera_retainer_front.",
    "agx_tray": "Base down, no supports. PETG. 4x M5 through the bay floor beside tile T2 on the right (drill the "
                "floor to the tray's holes), nylon nuts underneath. Two 20 mm hook-and-loop straps, 450 mm or longer: "
                "each over the kit near one end, down its two plain sides, through the slots and under the base in "
                "its groove.",
    "hub_bracket": "Roof plate down, the cradle up; supports only under the window's top edge. PETG. Hold it under "
                   "the hood roof in the rib cell left of the middle rib, drill the roof through its 4 holes (3.4 "
                   "mm), 4x M3 x 10 from outside with washers and a dab of silicone, nuts inside. The hub lies in the "
                   "cradle, ports out of the open side; 2 cable ties, each through a slot in the back wall just over "
                   "the hub, over the hub, down its port side and under the floor.",
    "strip_5v_hub": "Flat, the same as strip_12v. M3 nuts slide into the channel underneath.",
}


def flat_area_down(s):
    zmin = s.bounding_box().min.Z
    area = 0.0
    for f in s.faces():
        if f.geom_type != GeomType.PLANE:
            continue
        if f.normal_at().Z < -0.999 and abs(f.bounding_box().min.Z - zmin) < 0.05:
            area += f.area
    return area


def face_down(s, pose):
    """A camera pod turned into its camera's frame and then face down: the visor's front edge on the bed, the open
    back up. Its flange follows the skin and its housing is tilted 8 deg, so no other way gives it a flat face."""
    o, yaw, tilt = pose
    return s.translate(-o).rotate(Axis.Z, -yaw).rotate(Axis.Y, -tilt).rotate(Axis.Y, 90)


def orient(s, as_it_sits=False):
    """The axis-aligned orientation with the most flat area on the bed, then the turn about z that fits the bed."""
    cands = [()] if as_it_sits else [(), (("x", 90),), (("x", -90),), (("x", 180),), (("y", 90),), (("y", -90),)]
    best, best_a = s, -1.0
    for c in cands:
        t = s
        for ax, ang in c:
            t = t.rotate(Axis.X if ax == "x" else Axis.Y, ang)
        a = flat_area_down(t)
        if a > best_a + 1:
            best, best_a = t, a
    fits = {}
    for bed, (bx, by, bz) in BEDS.items():
        fits[bed] = None
        for ang in range(0, 90, 5):
            bb = best.rotate(Axis.Z, ang).bounding_box()
            if bb.size.X <= bx and bb.size.Y <= by and bb.size.Z <= bz:
                fits[bed] = ang
                break
    turn = fits["220"] if fits["220"] is not None else (fits["256"] or 0)
    out = best.rotate(Axis.Z, turn)
    bb = out.bounding_box()
    return Pos(-bb.center().X, -bb.center().Y, -bb.min.Z) * out, fits


def write_3mf(s, path):
    """3MF, if the tessellation is a closed oriented mesh (lib3mf checks); the STL is always written."""
    for lin, ang in ((0.02, 0.1), (0.05, 0.2), (0.1, 0.3)):
        try:
            mf = Mesher()
            mf.add_shape(s, linear_deflection=lin, angular_deflection=ang)
            mf.write(path)
            return True
        except RuntimeError:
            continue
    return False


def read_brep(path):
    from OCP.BRep import BRep_Builder
    from OCP.BRepTools import BRepTools
    from OCP.TopoDS import TopoDS_Shape
    sh = TopoDS_Shape()
    BRepTools.Read_s(sh, path, BRep_Builder())
    return Shape.cast(sh)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--src", default=os.path.join(WORK, "out"), help="assemble_v6.py output")
    ap.add_argument("--dest", default=os.path.join(WORK, "out", "print"))
    ap.add_argument("--all", action="store_true", help="every printed part, not only the v6 ones")
    a = ap.parse_args()
    os.makedirs(a.dest, exist_ok=True)
    meta = json.load(open(os.path.join(a.src, "parts.json")))
    rows = []
    for m in meta:
        if not m["printed"] or not (a.all or m["new_in_v6"]):
            continue
        part = read_brep(os.path.join(a.src, "brep", m["name"] + ".brep"))
        note = NOTES.get(m["name"], "")
        shells = sorted(part.shells(), key=lambda q: -abs(q.volume))
        if len(shells) > 1:      # v4.5.1 hood pieces: a closed cavity behind the latch keeper. Printed solid.
            part = Solid(shells[0])
            note += f" The model has {len(shells) - 1} closed internal cavity(ies); the print file fills it."
        pose = D.pod_pose_of(m["name"])
        s, fits = orient(face_down(part, pose), as_it_sits=True) if pose else orient(part)
        bb = s.bounding_box()
        stl = os.path.join(a.dest, m["name"] + ".stl")
        export_stl(s, stl, tolerance=0.02, angular_tolerance=0.1)
        three_mf = write_3mf(s, os.path.join(a.dest, m["name"] + ".3mf"))
        # PETG (1.27 g/cm3) at 4 walls + 20 % infill: taken as solid within 1.2 mm of the surface (about the walls
        # and the top and bottom layers) and 20 % filled inside, so a thick flat base counts mostly as infill.
        # Against the slicer (slice_v6.py) this is 0.96 to 1.2 of each part's own filament (2026-12-16).
        # Support comes on top: see print/slice_report.json.
        shell = min(s.volume, s.area * 1.2)
        grams = (shell + 0.2 * (s.volume - shell)) / 1000 * 1.27
        rows.append({"part": m["name"], "size_mm": [round(bb.size.X, 1), round(bb.size.Y, 1), round(bb.size.Z, 1)],
                     "fits_220_bed": fits["220"] is not None, "fits_256_bed": fits["256"] is not None,
                     "est_g": round(grams), "3mf": three_mf, "notes": note.strip()})
        r = rows[-1]
        print(f"{m['name']:28s} {r['size_mm']}  220:{'yes' if r['fits_220_bed'] else 'no '}  "
              f"256:{'yes' if r['fits_256_bed'] else 'no '}  ~{r['est_g']} g{'' if three_mf else '  (no 3MF)'}")
    json.dump(rows, open(os.path.join(a.dest, "print_parts.json"), "w"), indent=1)
    print(len(rows), "parts ->", a.dest, f"(~{math.fsum(r['est_g'] for r in rows):.0f} g)")


if __name__ == "__main__":
    main()
