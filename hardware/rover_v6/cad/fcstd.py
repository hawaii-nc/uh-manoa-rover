"""Read a FreeCAD document (.FCStd) into {label: solid}, without FreeCAD.

An .FCStd is a zip: Document.xml lists the objects, and each shape is a BREP file in the zip, stored where the part
sits (its Placement is already applied). So a part moved or edited in FreeCAD comes back as it is now. Read are the
plain solids (Part::Feature, what to_freecad.py writes), Part Design bodies and Part booleans; what a body or a
boolean is made from is not read separately.
"""
import os
import re
import tempfile
import zipfile
import xml.etree.ElementTree as ET

TYPES = ("Part::Feature", "PartDesign::Body", "Part::Refine", "Part::Cut", "Part::Fuse", "Part::Common",
         "Part::MultiFuse", "Part::MultiCommon")
INPUTS = ("Group", "Base", "Tool", "Shapes", "Source")     # links to objects another object is made from


HUGE = re.compile(rb"-?\d{20,}\.\d+")


def exponent_form(data):
    """Text BREP with every number of 20 or more integer digits rewritten in exponent form (2e+100)."""
    return HUGE.sub(lambda m: repr(float(m.group(0))).encode(), data)


def _brep(data, name=""):
    """A shape file from the zip. FreeCAD writes text BREP (version 1) in fixed notation, so an 'infinite' bound
    (2e100) comes out as a 101-digit number that OCCT's reader overflows on (it crashes): write those in
    exponent form first. Binary BREP (FreeCAD's SaveBinaryBrep setting) is read as it is."""
    from build123d import Shape
    from OCP.BinTools import BinTools
    from OCP.BRep import BRep_Builder
    from OCP.BRepTools import BRepTools
    from OCP.TopoDS import TopoDS_Shape
    text = data.lstrip()[:40].startswith((b"CASCADE Topology", b"DBRep_DrawableShape"))
    if text:
        data = exponent_form(data)
    with tempfile.NamedTemporaryFile(suffix=".brp", delete=False) as f:
        f.write(data)
        path = f.name
    try:
        sh = TopoDS_Shape()
        ok = BRepTools.Read_s(sh, path, BRep_Builder()) if text else BinTools.Read_s(sh, path)
        if not ok:
            raise RuntimeError(f"{name}: not a BREP file")
        return Shape.cast(sh)
    finally:
        os.unlink(path)


def read_fcstd(path):
    z = zipfile.ZipFile(path)
    root = ET.fromstring(z.read("Document.xml"))
    types = {o.get("name"): o.get("type") for o in root.find("Objects").findall("Object")}
    inside_body = set()                     # features of a body and the inputs of a boolean: read the result only
    for o in root.find("ObjectData").findall("Object"):
        if types.get(o.get("name")) in TYPES:
            for p in o.find("Properties").findall("Property"):
                if p.get("name") in INPUTS:
                    inside_body |= {li.get("value") for li in p.iter() if li.get("value") and li.tag in
                                    ("Link", "LinkSub")}
                    inside_body |= {li.get("obj") for li in p.iter() if li.get("obj")}
    out = {}
    for o in root.find("ObjectData").findall("Object"):
        name = o.get("name")
        if types.get(name) not in TYPES or name in inside_body:
            continue
        label, f = name, None
        for p in o.find("Properties").findall("Property"):
            if p.get("name") == "Label":
                label = p.find("String").get("value")
            elif p.get("name") == "Shape" and p.find("Part") is not None:
                f = p.find("Part").get("file")
        if not f or f not in z.namelist():
            continue
        sols = _brep(z.read(f), f).solids()
        for i, s in enumerate(sols):
            k = label if i == 0 else f"{label}#{i + 1}"
            while k in out:
                k += "'"
            out[k] = s
    return out


if __name__ == "__main__":
    import sys
    parts = read_fcstd(sys.argv[1])
    print(len(parts), "solids:", ", ".join(sorted(parts)[:12]), "...")
