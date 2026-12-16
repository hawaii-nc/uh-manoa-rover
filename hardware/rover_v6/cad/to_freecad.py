"""Write the FreeCAD document (campus_rover_v6.FCStd) from assemble_v6.py's output.

Run inside FreeCAD. With the GUI (also under xvfb-run) the parts keep their colours:

    ROVER_V6_OUT=~/rover_v6_work/out ROVER_V6_FCSTD=model/campus_rover_v6.FCStd xvfb-run -a freecad cad/to_freecad.py

freecadcmd works too, without colours. One group per subsystem; every part is a plain solid named as in parts.json.
"""
import json
import os

import FreeCAD as App
import Part

try:
    import FreeCADGui as Gui
    GUI = App.GuiUp
except ImportError:  # pragma: no cover - depends on how FreeCAD was started
    Gui, GUI = None, False

OUT = os.path.expanduser(os.environ.get("ROVER_V6_OUT", "~/rover_v6_work/out"))
DST = os.path.expanduser(os.environ.get("ROVER_V6_FCSTD", os.path.join(OUT, "campus_rover_v6.FCStd")))
ORDER = ["v6 cameras", "v6 compute", "body", "bay", "power and electronics", "frame", "drive and steering", "other"]


def ident(s):
    return "".join(c if c.isalnum() else "_" for c in s).strip("_")


def rgb(hexs):
    h = hexs.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def main():
    meta = json.load(open(os.path.join(OUT, "parts.json")))
    doc = App.newDocument("campus_rover_v6")
    doc.Comment = ("Campus Rover v6 (x forward, y left, z up, mm, ground z = 0). Built by hardware/rover_v6/cad/"
                   "assemble_v6.py; group 'v6 cameras' and 'v6 compute' are what changed from v5.1.")
    groups = {}
    for g in ORDER:
        groups[g] = doc.addObject("App::DocumentObjectGroup", ident(g))
        groups[g].Label = g
    for m in meta:
        shape = Part.read(os.path.join(OUT, "brep", m["name"] + ".brep"))
        obj = doc.addObject("Part::Feature", ident(m["name"]) or "part")
        obj.Label = m["name"]
        obj.Shape = shape
        groups.get(m["group"], groups["other"]).addObject(obj)
        if GUI:
            vo = obj.ViewObject
            vo.ShapeColor = rgb(m["color"])
            if m["name"].startswith("tote_"):
                vo.Transparency = 70
    for g in list(groups.values()):
        if not g.Group:
            doc.removeObject(g.Name)
    doc.recompute()
    doc.saveAs(DST)
    print("wrote", DST, len(meta), "parts")


main()
if GUI:
    os._exit(0)
