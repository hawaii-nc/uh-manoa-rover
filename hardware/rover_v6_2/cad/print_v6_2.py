"""Every printed part turned the way it must be printed, packed on 256 mm plates and sliced for a Bambu Lab A1.

    python cad/print_v6_2.py            files, pictures, slicing (needs Bambu Studio; --no-slice to skip it)

print/parts/    one STL per part, already turned. The number to print is in the name: knuckle_left_x1.stl
print/plates/   P01.stl ... whole plates, for a printer or shop that takes STL only
print/bambu/    P01.3mf ... the same plates with the settings in: open in Bambu Studio and press Slice
print/pictures/ each plate drawn on the bed
print/print_list.json   part, how many, which side down, why, settings, grams, hours
"""
import argparse
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import zipfile

import numpy as np
from build123d import Axis, Pos, Solid, export_stl

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path[:0] = [HERE, os.path.join(HERE, "..", "..", "rover_v6", "cad"), os.path.join(HERE, "..", "..", "rover_v5", "cad")]
WORK = os.environ.get("ROVER_V6_2_WORK", os.path.expanduser("~/rover_v6_2_work"))
OUT = os.path.join(ROOT, "print")
BED, EDGE, GAP = 256.0, 4.0, 7.0

# settings: name -> (walls, fill %, what for)
SET = {"solid": (6, 100, "Carries a wheel, a spring or a servo"), "strong": (5, 40, "Holds weight or takes knocks"),
       "body": (3, 15, "Cover, floor or bracket")}
TURN = {"z": None, "-z": ("X", 180), "x": ("Y", 90), "-x": ("Y", -90), "y": ("X", -90), "-y": ("X", 90), "pod": None, "pod-flat": None}

# (CAD names that are the same shape, how many, side on the bed, support?, settings, stage, plain name, which way up, why)
PARTS = [
    (("knuckle_left",), 1, "z", True, "solid", 3, "Knuckle, left", "Standing, kingpin hole straight up", "Layers run along the steering arm, its thinnest part. The body is thick enough to carry the wheel across them"),
    (("knuckle_right",), 1, "z", True, "solid", 3, "Knuckle, right", "Standing, kingpin hole straight up", "Same as the left"),
    (("servo_bracket_left",), 1, "-z", True, "solid", 3, "Servo bracket, left", "Upside down, top edge on the bed", "Layers run out along the arm that the servo pushes sideways"),
    (("servo_bracket_right",), 1, "-z", True, "solid", 3, "Servo bracket, right", "Upside down, top edge on the bed", "Same as the left"),
    (("spring_foot",), 4, "z", False, "solid", 1, "Rear spring foot", "Standing, peg up", "The spring only squeezes the layers together"),
    (("spring_cap",), 4, "-z", False, "solid", 1, "Rear spring cap", "Disc on the bed, peg up", "Flat and support-free"),
    (("spring_seat",), 2, "z", True, "solid", 3, "Front spring seat", "Disc on the bed, peg up", "Flat and support-free"),
    (("spring_ring",), 2, "z", True, "solid", 3, "Front spring ring", "Flat", "Flat"),
    (("key_post",), 1, "z", False, "strong", 4, "Main key post", "Standing on its foot", "No support; only a pull on the key loads it"),
    (("deck_post_",), 4, "-x", False, "strong", 5, "Deck post", "Lying on its side", "Layers run from top to bottom, so the groceries push along them"),
    (("corner_post_front_left", "corner_post_rear_right"), 2, "x", False, "strong", 5, "Corner post, front left and rear right", "Lying on its side, foot standing up", "Layers run the whole way from the rail to the beam"),
    (("corner_post_front_right", "corner_post_rear_left"), 2, "x", False, "strong", 5, "Corner post, front right and rear left", "Lying on its side, foot standing up", "Mirror of the other two"),
    (("bumper_bar_left",), 1, "-x", False, "strong", 5, "Bumper bar, left", "Lying flat, front face up", "Layers run along the bar, so a knock cannot snap it"),
    (("bumper_bar_right",), 1, "-x", False, "strong", 5, "Bumper bar, right", "Lying flat, front face up", "Same as the left"),
    (("bumper_block_left",), 1, "-z", False, "strong", 5, "Bumper block, left", "Top face on the bed", "Least overhang"),
    (("bumper_block_right",), 1, "-z", False, "strong", 5, "Bumper block, right", "Top face on the bed", "Least overhang"),
    (("bumper_splice",), 1, "x", False, "strong", 5, "Bumper joining plate", "Flat", "Flat"),
    (("tote_guide_FL",), 1, "y", False, "strong", 6, "Crate corner, front left", "Tall side on the bed", "The crate pushes along the layers"),
    (("tote_guide_FR",), 1, "-y", False, "strong", 6, "Crate corner, front right", "Tall side on the bed", "The crate pushes along the layers"),
    (("tote_guide_RL",), 1, "y", False, "strong", 6, "Crate corner, rear left", "Tall side on the bed", "The crate pushes along the layers"),
    (("tote_guide_RR",), 1, "-y", False, "strong", 6, "Crate corner, rear right", "Tall side on the bed", "The crate pushes along the layers"),
    (("floor_RL",), 1, "-z", False, "body", 4, "Floor, rear left", "Upside down, smooth top on the bed", "Ribs point up, so no support"),
    (("floor_RR",), 1, "-z", False, "body", 4, "Floor, rear right", "Upside down, smooth top on the bed", "Ribs point up, so no support"),
    (("floor_CL",), 1, "-z", False, "body", 4, "Floor, middle left", "Upside down, smooth top on the bed", "Ribs point up, so no support"),
    (("floor_CR",), 1, "-z", False, "body", 4, "Floor, middle right", "Upside down, smooth top on the bed", "Ribs point up, so no support"),
    (("floor_FL1",), 1, "-z", False, "body", 4, "Floor, front left, back half", "Upside down, smooth top on the bed", "Ribs point up, so no support"),
    (("floor_FR1",), 1, "-z", False, "body", 4, "Floor, front right, back half", "Upside down, smooth top on the bed", "Ribs point up, so no support"),
    (("floor_FL2",), 1, "-z", False, "body", 4, "Floor, front left, front half", "Upside down, smooth top on the bed", "Ribs point up, so no support"),
    (("floor_FR2",), 1, "-z", False, "body", 4, "Floor, front right, front half", "Upside down, smooth top on the bed", "Ribs point up, so no support"),
    (("tub_FL",), 1, "z", True, "body", 5, "Body corner, front left", "Standing, the way it sits on the rover", "Lying down it needs four times the support"),
    (("tub_FR",), 1, "z", True, "body", 5, "Body corner, front right", "Standing, the way it sits on the rover", "Lying down it needs four times the support"),
    (("tub_RL",), 1, "z", True, "body", 5, "Body corner, rear left", "Standing, the way it sits on the rover", "Lying down it needs four times the support"),
    (("tub_RR",), 1, "z", True, "body", 5, "Body corner, rear right", "Standing, the way it sits on the rover", "Lying down it needs four times the support"),
    (("tub_ML",), 1, "y", False, "body", 5, "Body side, left", "Outside face on the bed", "Flat, no support, smooth outside"),
    (("tub_MR",), 1, "-y", False, "body", 5, "Body side, right", "Outside face on the bed", "Flat, no support, smooth outside"),
    (("fender_rear_left",), 1, "-y", False, "strong", 5, "Rear fender, left", "Body side on the bed", "No support"),
    (("fender_rear_right",), 1, "y", False, "strong", 5, "Rear fender, right", "Body side on the bed", "No support"),
    (("fan_plate",), 1, "x", False, "strong", 5, "Fan plate", "Flat", "Flat"),
    (("charge_socket_plate",), 1, "x", False, "strong", 5, "Charge socket plate", "Flat", "Flat"),
    (("inlet_rain_hood",), 1, "x", False, "strong", 5, "Charge socket rain cover", "Wall side on the bed", "No support"),
    (("inlet_flap",), 1, "-x", False, "strong", 5, "Charge socket flap", "Outside on the bed", "Flat"),
    (("tub_exhaust_grille", "tub_intake_grille"), 2, "x", False, "strong", 5, "Air grille", "Wall side on the bed", "No support"),
    (("hood_FL",), 1, "-z", True, "body", 6, "Lid, front left", "Upside down, roof on the bed", "Smooth roof, little support"),
    (("hood_FR",), 1, "-z", True, "body", 6, "Lid, front right", "Upside down, roof on the bed", "Smooth roof, little support"),
    (("hood_ML",), 1, "-z", True, "body", 6, "Lid, middle left", "Upside down, roof on the bed", "Smooth roof, little support"),
    (("hood_MR",), 1, "-z", True, "body", 6, "Lid, middle right", "Upside down, roof on the bed", "Smooth roof, little support"),
    (("hood_RL",), 1, "-z", True, "body", 6, "Lid, rear left", "Upside down, roof on the bed", "Smooth roof, little support"),
    (("hood_RR",), 1, "-z", True, "body", 6, "Lid, rear right", "Upside down, roof on the bed", "Smooth roof, little support"),
    (("hood_estop_backer",), 1, "z", False, "body", 6, "Stop button backing plate", "Flat", "Flat"),
    (("hood_rear_back_plate",), 1, "-x", False, "body", 6, "Rear camera backing frame", "Flat", "Flat"),
    (("end_pod_front", "end_pod_rear"), 2, "pod", True, "body", 6, "Camera pod, front and rear", "Visor edge on the bed, open back up", "Its flange is curved to the lid, so no other side is flat"),
    (("corner_pod_left",), 1, "pod", True, "body", 6, "Camera pod, left", "Visor edge on the bed, open back up", "Its flange is curved to the lid, so no other side is flat"),
    (("corner_pod_right",), 1, "pod", True, "body", 6, "Camera pod, right", "Visor edge on the bed, open back up", "Not a mirror of the left one"),
    (("camera_retainer_",), 4, "pod", False, "body", 6, "Camera back cover", "Flat, camera side on the bed", "All four are the same"),
]


def read_brep(n):
    from OCP.BRep import BRep_Builder
    from OCP.BRepTools import BRepTools
    from OCP.TopoDS import TopoDS_Shape
    from build123d import Shape
    p = os.path.join(WORK, "brep_level", n + ".brep")
    if not os.path.exists(p):
        p = os.path.join(WORK, "brep", n + ".brep")
    sh = TopoDS_Shape()
    BRepTools.Read_s(sh, p, BRep_Builder())
    return Shape.cast(sh)


def turned(name, side):
    """The part on the bed: centred on x and y, bottom at 0, turned about z so its box is as small as it gets."""
    import design_v6 as V
    from make_files_v6 import face_down, orient
    s = read_brep(name)
    sh = sorted(s.shells(), key=lambda q: -abs(q.volume))
    if len(sh) > 1:
        s = Solid(sh[0])                                     # closed cavities are filled, as in v6.1
    if side == "pod":
        s, _ = orient(face_down(s, V.pod_pose_of(name)), as_it_sits=True)
    elif TURN[side]:
        ax, ang = TURN[side]
        s = s.rotate(Axis.X if ax == "X" else Axis.Y, ang)
    b = s.bounding_box()
    return Pos(-b.center().X, -b.center().Y, -b.min.Z) * s


def bed_numbers(tri):
    """cm2 on the bed, cm2 hanging over steeper than 45 degrees."""
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    a = np.linalg.norm(n, axis=1)
    nz = n[:, 2] / np.maximum(a, 1e-12)
    z = tri[:, :, 2].mean(1)
    a = a / 200
    return float(a[(nz < -0.99) & (z < 0.06)].sum()), float(a[(nz < -0.72) & (z >= 0.06)].sum())


def check_names():
    """Each printed CAD part is in the table once."""
    meta = [m["name"] for m in json.load(open(os.path.join(WORK, "parts.json"))) if m["how"] == "print"]
    left, names = set(meta), {}
    for i, row in enumerate(PARTS):
        got = [n for n in meta if n.startswith(row[0])]
        assert len(got) == row[1], (row[0], got)
        assert left.issuperset(got), got
        left -= set(got)
        names[i] = got
    assert not left, sorted(left)
    return names


def pack(items):
    """The fewest plates out of many orders tried; among those, the emptiest last plate."""
    rnd = random.Random(1)
    best = None
    for k in range(400 if len(items) > 2 else 1):
        order = sorted(items, key=lambda r: (-r[2], -r[1])) if k == 0 else rnd.sample(items, len(items))
        pl = pack_rows(order)
        score = (len(pl), min(len(q["at"]) for q in pl), k)
        if best is None or score < best[0]:
            best = (score, pl)
    return best[1]


def pack_rows(items):
    """Rows on a bed. items: (key, w, d). Returns plates of (key, x, y) with the box's middle."""
    lim = BED - EDGE
    plates = []
    for key, w, d in items:
        for pl in plates:
            done = False
            for row in pl["rows"]:
                if d <= row["h"] + 0.01 and row["x"] + w <= lim:
                    pl["at"].append((key, row["x"] + w / 2, row["y"] + d / 2))
                    row["x"] += w + GAP
                    done = True
                    break
            if not done and pl["y"] + d <= lim and EDGE + w <= lim:
                pl["rows"].append(dict(x=EDGE + w + GAP, y=pl["y"], h=d))
                pl["at"].append((key, EDGE + w / 2, pl["y"] + d / 2))
                pl["y"] += d + GAP
                done = True
            if done:
                break
        else:
            assert w <= lim - EDGE + 0.5 and d <= lim - EDGE + 0.5, (key, w, d)
            plates.append(dict(rows=[dict(x=EDGE + w + GAP, y=EDGE, h=d)], y=EDGE + d + GAP, at=[(key, EDGE + w / 2, EDGE + d / 2)]))
    for pl in plates:                                                     # middle of the bed
        x = [v for k, cx, cy in pl["at"] for v in (cx - items_w[k][0] / 2, cx + items_w[k][0] / 2)]
        y = [v for k, cx, cy in pl["at"] for v in (cy - items_w[k][1] / 2, cy + items_w[k][1] / 2)]
        dx, dy = BED / 2 - (min(x) + max(x)) / 2, BED / 2 - (min(y) + max(y)) / 2
        pl["at"] = [(k, cx + dx, cy + dy) for k, cx, cy in pl["at"]]
    return plates


items_w = {}


def write_stl(tri, path):
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    n /= np.maximum(np.linalg.norm(n, axis=1), 1e-12)[:, None]
    a = np.zeros(len(tri), dtype=np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]))
    a["n"], a["v"] = n, tri
    with open(path, "wb") as f:
        f.write(b"rover v6.2".ljust(80) + len(tri).to_bytes(4, "little") + a.tobytes())


# ---------------------------------------------------------------- Bambu Studio
BAMBU = os.environ.get("BAMBU_STUDIO", "/Applications/BambuStudio.app/Contents/MacOS/BambuStudio")


def profile(kind, name):
    r = os.path.join(os.path.dirname(BAMBU), "..", "Resources", "profiles", "BBL", kind)
    d = json.load(open(os.path.join(r, name + ".json")))
    out = profile(kind, d["inherits"]) if d.get("inherits") else {}
    out.update(d)
    return out


def settings(tmp, kind, support):
    """Machine, process and filament files for the command line: Bambu's own A1 profiles plus our walls and fill."""
    os.makedirs(tmp, exist_ok=True)
    walls, fill, _ = SET[kind]
    files = {}
    for f, k, n, over in (("machine", "machine", "Bambu Lab A1 0.4 nozzle", {}),
                          ("process", "process", "0.20mm Strength @BBL A1", dict(
                              wall_loops=str(walls), sparse_infill_density=f"{fill}%", sparse_infill_pattern="gyroid" if fill < 100 else "zig-zag",
                              enable_support="1" if support else "0", support_type="tree(auto)", support_threshold_angle="30",
                              brim_type="auto_brim", curr_bed_type="Textured PEI Plate")),
                          ("filament", "filament", "Generic PETG @BBL A1", {})):
        d = profile(k, n)
        d.pop("inherits", None)
        d.update(over)
        d["from"] = "system"
        files[f] = os.path.join(tmp, f"{f}_{kind}_{int(support)}.json")
        json.dump(d, open(files[f], "w"), indent=1)
    return files


def slice_plate(tmp, pid, stls, kind, support):
    fs = settings(tmp, kind, support)
    o = os.path.join(tmp, pid)
    shutil.rmtree(o, ignore_errors=True)
    os.makedirs(o)
    cmd = ["nice", "-n", "15", BAMBU, "--orient", "0", "--arrange", "0", "--load-settings", f"{fs['machine']};{fs['process']}", "--load-filaments",
           fs["filament"], "--curr-bed-type", "Textured PEI Plate", "--slice", "0", "--debug", "1", "--outputdir", o, "--export-3mf", pid + ".3mf", *stls]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
    g = os.path.join(o, "plate_1.gcode")
    if not os.path.exists(g) or not os.path.exists(os.path.join(o, pid + ".3mf")):
        return dict(error=(r.stdout + r.stderr)[-600:])
    head = open(g, errors="replace").read(4000)
    t = re.search(r"total estimated time: ([^\n]+)", head).group(1)
    h = sum(int(v) * k for v, k in zip((re.search(rf"(\d+){u}", t).group(1) if re.search(rf"(\d+){u}", t) else 0 for u in "dhm"), (24, 1, 1 / 60)))
    grams = float(re.search(r"filament weight \[g\] : ([\d.]+)", head).group(1))
    sup, e, feat = 0.0, 0.0, ""
    for ln in open(g, errors="replace"):
        if ln.startswith("; FEATURE:"):
            feat = ln[11:].strip()
        elif ln.startswith("G1") and " E" in ln:
            m = re.search(r" E(-?[\d.]+)", ln)
            v = float(m.group(1)) if m else 0
            if v > 0 and (" X" in ln or " Y" in ln):
                e += v
                sup += v * feat.startswith("Support")
    warn = [w for w in re.findall(r"\[(?:warning|error)\]\s+([^\n]+)", r.stdout + r.stderr) if "Initializing" not in w]
    return dict(hours=round(h, 1), grams=round(grams), support_g=round(grams * sup / max(e, 1e-9)), warn=warn[:4], out=os.path.join(o, pid + ".3mf"))


def strip_gcode(src, dst):
    """Keep the project (shapes, places, settings); drop the sliced code, so nobody prints code made for another printer."""
    with zipfile.ZipFile(src) as a, zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as b:
        for i in a.infolist():
            if not re.search(r"plate_\d+\.gcode", i.filename):
                b.writestr(i, a.read(i.filename))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--no-slice", action="store_true")
    ap.add_argument("--only", default="", help="plates to slice again, e.g. P01,P02")
    a = ap.parse_args()
    names = check_names()
    for d in ("parts", "plates", "bambu", "pictures"):
        shutil.rmtree(os.path.join(OUT, d), ignore_errors=True)
        os.makedirs(os.path.join(OUT, d))
    for f in os.listdir(OUT):
        if f.endswith(".stl"):
            os.remove(os.path.join(OUT, f))
    from render_cpu import read_stl
    tris, rows = {}, []
    for i, (pre, qty, side, sup, kind, stage, label, up, why) in enumerate(PARTS):
        n = names[i][0]
        base = re.sub(r"_(front_left|front_right|front)$", {"corner_post_front_left": "_A", "corner_post_front_right": "_B"}.get(pre[0], ""),
                      pre[0].rstrip("_")) if qty > 1 else n
        s = turned(n, side)
        f = f"{stage}_{base}_x{qty}.stl"
        export_stl(s, os.path.join(OUT, "parts", f), tolerance=0.03, angular_tolerance=0.15)
        t = read_stl(os.path.join(OUT, "parts", f))
        w, d = np.ptp(t.reshape(-1, 3)[:, :2], axis=0)
        if d > w and w < 130 and d < 220 or w > BED - 2 * EDGE:                      # long side left to right
            t = t[:, :, [1, 0, 2]] * np.array([-1, 1, 1])
            write_stl(t, os.path.join(OUT, "parts", f))
            w, d = d, w
        bed, over = bed_numbers(t)
        tris[i] = t
        items_w[i] = (float(w), float(d))
        rows.append(dict(file="parts/" + f, label=label, qty=qty, stage=stage, side_down=side, up=up, why=why, support=sup, settings=kind,
                         size_mm=[round(float(v), 1) for v in np.ptp(t.reshape(-1, 3), axis=0)], on_bed_cm2=round(bed, 1), overhang_cm2=round(over, 1),
                         valid=bool(s.is_valid), cad=names[i]))
        print(f"{f:44s}{rows[-1]['size_mm']} bed {bed:6.1f} over {over:5.1f} {'support' if sup else ''} {'' if s.is_valid else 'NOT VALID'}")
    plates = []
    groups = {}
    for i, r in enumerate(rows):
        stage = r["stage"]
        groups.setdefault((r["settings"], r["support"], stage), []).append(i)
    for (kind, sup, stage), ids in sorted(groups.items(), key=lambda g: (min(rows[i]["stage"] for i in g[1]), g[0][0] != "solid", g[0][1])):
        todo = [(i, *items_w[i]) for i in ids for _ in range(rows[i]["qty"])]
        for pl in pack(todo):
            plates.append(dict(kind=kind, support=sup, stage=min(rows[k]["stage"] for k, _, _ in pl["at"]), at=pl["at"]))
    tmp = os.path.join(WORK, "slice")
    rep = []
    for k, pl in enumerate(plates, 1):
        pid = f"P{k:02d}"
        os.makedirs(os.path.join(tmp, "in", pid), exist_ok=True)
        stls, all_t = [], []
        for j, (i, x, y) in enumerate(pl["at"]):
            t = tris[i] + np.array([x, y, 0])
            all_t.append(t)
            p = os.path.join(tmp, "in", pid, f"{j + 1:02d}_{os.path.basename(rows[i]['file']).split('_', 1)[1].rsplit('_x', 1)[0]}.stl")
            write_stl(t, p)
            stls.append(p)
        write_stl(np.concatenate(all_t), os.path.join(OUT, "plates", pid + ".stl"))
        r = dict(plate=pid, stage=pl["stage"], settings=pl["kind"], support=pl["support"],
                 parts=[dict(label=rows[i]["label"], i=i, x=round(x, 1), y=round(y, 1)) for i, x, y in pl["at"]])
        if not a.no_slice:
            q = slice_plate(tmp, pid, stls, pl["kind"], pl["support"])
            if "out" in q:
                strip_gcode(q.pop("out"), os.path.join(OUT, "bambu", pid + ".3mf"))
            r.update(q)
        rep.append(r)
        print(pid, r["stage"], r["settings"], "support" if r["support"] else "", [p["label"] for p in r["parts"]][:6], {k: r.get(k) for k in ("hours", "grams", "support_g", "warn", "error") if r.get(k)}, flush=True)
    json.dump(dict(parts=rows, plates=rep), open(os.path.join(OUT, "print_list.json"), "w"), indent=1)
    print(len(rep), "plates", round(sum(r.get("hours", 0) for r in rep)), "h", round(sum(r.get("grams", 0) for r in rep)), "g;", sum(r["qty"] for r in rows), "pieces,", len(rows), "shapes")


if __name__ == "__main__":
    main()
