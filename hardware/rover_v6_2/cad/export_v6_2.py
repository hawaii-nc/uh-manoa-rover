"""Files to order and print from, made from assemble_v6_2.py's output.

    python cad/export_v6_2.py [--what laser,wood,step]

laser/   one DXF per plate shape, outline and holes only, mm (cut 2 of each), and a test strip for the bearing hole
model/   campus_rover_v6_2.step: the whole rover, every part named, for FreeCAD, Fusion or Onshape
wood/    the plywood pieces: DXF, and a drawing with every hole (the printed parts are made by print_v6_2.py)
"""
import argparse
import json
import os
import sys

from build123d import Circle, Color, Compound, ExportDXF, Pos, Rectangle, Shape, Unit, export_step

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path[:0] = [HERE, os.path.join(HERE, "..", "..", "rover_v6", "cad"), os.path.join(HERE, "..", "..", "rover_v5", "cad")]
import drive_v6_2 as D  # noqa: E402
import front_v6_2 as F  # noqa: E402

WORK = os.environ.get("ROVER_V6_2_WORK", os.path.expanduser("~/rover_v6_2_work"))


def dxf(face, path):
    e = ExportDXF(unit=Unit.MM)
    e.add_layer("CUT")
    e.add_shape(face, layer="CUT")
    e.write(path)


def laser():
    out = os.path.join(ROOT, "laser")
    os.makedirs(out, exist_ok=True)
    for f in os.listdir(out):
        if f.endswith((".dxf", ".json")):                                          # the drill template and cut plan come from wood_v6_2.py
            os.remove(os.path.join(out, f))
    mat = {D.T: "6061-T6 aluminium, 0.250 in (6.35 mm)", F.SH: "6061-T6 aluminium, 0.125 in (3.175 mm)"}
    rows = []
    todo = [("arm_plate", D.outer_face, D.T, 4, "rear drive"), ("motor_plate", D.motor_face, D.T, 2, "rear drive")]
    todo += [(k, f, t, n, "front steering") for k, (f, t, n) in F.FACES.items()]
    for k, f, t, n, stage in todo:
        fc = f()
        bb = fc.bounding_box()
        fc = Pos(-bb.min.X, -bb.min.Y) * fc
        dxf(fc, os.path.join(out, f"{k}.dxf"))
        holes = sorted(round(2 * w.edges()[0].radius, 2) for w in fc.faces()[0].inner_wires() if len(w.edges()) == 1)      # slots are left out
        rows.append(dict(file=f"{k}.dxf", stage=stage, qty=n, material=mat[t], size_mm=[round(bb.size.X, 1), round(bb.size.Y, 1)],
                         holes=holes, area_cm2=round(fc.area / 100, 1)))
    s = Rectangle(160, 76)
    tests = [(28.45, -60, 17), (28.55, -20, 17), (28.65, 20, 17), (28.75, 60, 17), (21.9, -62, -20), (21.97, -37, -20), (22.04, -12, -20),
             (22.11, 13, -20), (13.9, 34, -20), (14.0, 51, -20), (14.1, 68, -20)]
    for d, x, y in tests:
        s -= Pos(x, y) * Circle(d / 2)
    dxf(Pos(80, 38) * s, os.path.join(out, "bearing_test_strip.dxf"))
    rows.append(dict(file="bearing_test_strip.dxf", stage="rear drive", qty=1, material=mat[D.T], size_mm=[160, 76],
                     holes=[d for d, _, _ in tests], area_cm2=round(s.area / 100, 1),
                     why="order first: shows which drawn hole fits the 28.575 mm and 22 mm bearings and the 14 mm sleeves at that shop"))
    json.dump(rows, open(os.path.join(out, "laser_list.json"), "w"), indent=1)
    for r in rows:
        print(r["file"], r["size_mm"], r["holes"])


def read_look(n, k):
    """One coloured piece of a part, from looks_v6_2.py."""
    return read_brep(f"../looks/{n}@{k}")


def read_brep(n):
    from OCP.BRep import BRep_Builder
    from OCP.BRepTools import BRepTools
    from OCP.TopoDS import TopoDS_Shape
    sh = TopoDS_Shape()
    BRepTools.Read_s(sh, os.path.join(WORK, "brep", n + ".brep"), BRep_Builder())
    return Shape.cast(sh)


def step(meta):
    groups = {}
    look = json.load(open(os.path.join(WORK, "looks.json")))
    for m in meta:
        pc = look[m["name"]]
        if pc[0][0] is None:
            s = read_brep(m["name"])
            s.color = Color(pc[0][1])
        else:                                                                     # a bought part with its real shape and colours
            kids = []
            for k, c, al in pc:
                q = read_look(m["name"], k)
                q.label, q.color = f"{m['name']}_{k + 1}", Color(c, al)
                kids.append(q)
            s = Compound(children=kids)
        s.label = m["name"]
        groups.setdefault(m["group"], []).append(s)
    asm = Compound(label="campus_rover_v6_2", children=[Compound(label=g, children=c) for g, c in groups.items()])
    os.makedirs(os.path.join(ROOT, "model"), exist_ok=True)
    p = os.path.join(ROOT, "model", "campus_rover_v6_2.step")
    export_step(asm, p)
    print("step", round(os.path.getsize(p) / 1e6, 1), "MB")


def wood():
    """Plan view of each plywood piece, with its screw holes; devices are only marked in the drawing."""
    import bay_v6_2 as B
    out = os.path.join(ROOT, "wood")
    os.makedirs(out, exist_ok=True)
    for f in os.listdir(out):
        if f.endswith((".dxf", ".json")):                                          # the drill template and cut plan come from wood_v6_2.py
            os.remove(os.path.join(out, f))
    x0, x1, y0, y1 = B.BOARD
    y, w = B.BAT[1] / 2 + 0.6, B.STRIP_W
    sx = B.BAT_X0 - 0.6
    pieces = {"board": ((x0, x1, y0, y1), B.RAIL_SCREWS + B.FLOOR_SCREWS, 1),
              "battery_side_strip": ((sx, x0 - 0.4, y, y + w), [q for q in B.STRIP_SCREWS if q[1] > 0], 2),
              "battery_back_strip": ((sx - w, sx, -y - w, y + w), B.BACK_SCREWS, 1)}
    rows = []
    for n, ((a, b, c, d), holes, q) in pieces.items():
        f = Pos((a + b) / 2, (c + d) / 2) * Rectangle(b - a, d - c)
        for hx, hy in holes:
            f -= Pos(hx, hy) * Circle(2.75)
        dxf(Pos(-a, -c) * f, os.path.join(out, n + ".dxf"))
        rows.append(dict(file=n + ".dxf", qty=q, size_mm=[round(b - a, 1), round(d - c, 1)], origin=[a, c], holes=[[round(hx - a, 1), round(hy - c, 1)] for hx, hy in holes]))
    json.dump(rows, open(os.path.join(out, "wood_list.json"), "w"), indent=1)
    for r in rows:
        print(r["file"], r["qty"], r["size_mm"], r["holes"])


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--what", default="laser,wood,step")
    w = ap.parse_args().what.split(",")
    meta = json.load(open(os.path.join(WORK, "parts.json")))
    if "laser" in w:
        laser()
    if "step" in w:
        step(meta)
    if "wood" in w:
        wood()


if __name__ == "__main__":
    main()
