"""Read a STEP assembly into {name: solid} with every solid in its assembled position.

Onshape's AP242 export puts the part names on the solids (MANIFOLD_SOLID_BREP names), one level below the
products, so build123d's import_step only sees "0". This walks the XCAF tree with OCP, keeps the sub-shape
names, and applies each occurrence's placement. Duplicate names get #2, #3 ...
"""
from OCP.STEPCAFControl import STEPCAFControl_Reader
from OCP.TDocStd import TDocStd_Document
from OCP.TCollection import TCollection_ExtendedString, TCollection_AsciiString
from OCP.XCAFDoc import XCAFDoc_DocumentTool
from OCP.TDF import TDF_Label
from OCP.collections import Sequence_TDF_Label as TDF_LabelSequence
from OCP.TDataStd import TDataStd_Name
from OCP.TopLoc import TopLoc_Location
from OCP.IFSelect import IFSelect_RetDone
from OCP.TopAbs import TopAbs_SOLID
from OCP.TopExp import TopExp_Explorer
from OCP.Interface import Interface_Static
from OCP.STEPCAFControl import STEPCAFControl_Controller
from build123d import Solid


def _name(label):
    attr = TDataStd_Name()
    if label.IsAttribute(TDataStd_Name.GetID_s()) and label.FindAttribute(TDataStd_Name.GetID_s(), attr):
        return TCollection_AsciiString(attr.Get()).ToCString()
    return ""


def step_solid_names(path):
    """Names of the solids in the STEP's largest representation, in item order (Onshape writes one per Part Studio
    group; OCCT drops these names when it builds the compound, but keeps the item order)."""
    import re
    text = open(path, encoding="latin-1").read()
    names = dict(re.findall(r"#(\d+)=(?:MANIFOLD_SOLID_BREP|BREP_WITH_VOIDS)\('([^']*)'", text))
    best = []
    for m in re.finditer(r"=ADVANCED_BREP_SHAPE_REPRESENTATION\('[^']*',\(([^)]*)\)", text):
        ids = re.findall(r"#(\d+)", m.group(1))
        if len(ids) > len(best):
            best = ids
    return [names.get(i, "") for i in best]


def read(path):
    STEPCAFControl_Controller.Init_s()
    Interface_Static.SetIVal_s("read.stepcaf.subshapes.name", 1)   # keep the names on the solids where OCCT can
    doc = TDocStd_Document(TCollection_ExtendedString("doc"))
    r = STEPCAFControl_Reader()
    r.SetNameMode(True)
    r.SetColorMode(True)
    if r.ReadFile(str(path)) != IFSelect_RetDone:
        raise RuntimeError(f"cannot read {path}")
    r.Transfer(doc)
    st = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    out = {}

    def add(name, shape):
        k, i = name or "unnamed", 2
        while k in out:
            k = f"{name}#{i}"; i += 1
        out[k] = Solid(shape)

    order = []

    def walk(label, loc, occ_name):
        if st.IsAssembly_s(label):
            comps = TDF_LabelSequence()
            st.GetComponents_s(label, comps)
            for i in range(1, comps.Length() + 1):
                c = comps.Value(i)
                ref = TDF_Label()
                st.GetReferredShape_s(c, ref)
                walk(ref, loc.Multiplied(st.GetLocation_s(c)), _name(c))
            return
        subs = TDF_LabelSequence()
        st.GetSubShapes_s(label, subs)
        named = []
        for i in range(1, subs.Length() + 1):
            s = subs.Value(i)
            named.append((st.GetShape_s(s), _name(s)))
        shape = st.GetShape_s(label)
        exp = TopExp_Explorer(shape, TopAbs_SOLID)
        base = _name(label)
        k = 0
        n_solids = 0
        e2 = TopExp_Explorer(shape, TopAbs_SOLID)
        while e2.More():
            n_solids += 1
            e2.Next()
        # Onshape writes a part studio's solids as one unnamed compound; their names are in the STEP text, in order
        use_order = n_solids == len(order) > 1 and not any(n for _, n in named)
        while exp.More():
            so = exp.Current()
            nm = next((n for sh, n in named if n and sh.IsPartner(so)), None)
            if not nm and use_order:
                nm = order[k]
            if not nm:
                nm = occ_name.rsplit("_", 1)[0] if base in ("", "0", "COMPOUND") and occ_name else base
            add(nm, so.Moved(loc))
            k += 1
            exp.Next()

    order[:] = step_solid_names(path)

    roots = TDF_LabelSequence()
    st.GetFreeShapes(roots)
    for i in range(1, roots.Length() + 1):
        walk(roots.Value(i), TopLoc_Location(), "")
    return out


if __name__ == "__main__":
    import json, sys, time
    t = time.time()
    parts = read(sys.argv[1])
    print(len(parts), "solids in", round(time.time() - t, 1), "s")
    rows = []
    for n, s in parts.items():
        bb = s.bounding_box()
        rows.append({"name": n, "min": [round(v, 1) for v in (bb.min.X, bb.min.Y, bb.min.Z)],
                     "max": [round(v, 1) for v in (bb.max.X, bb.max.Y, bb.max.Z)], "vol_cm3": round(s.volume / 1000, 2)})
    json.dump(rows, open(sys.argv[2], "w"), indent=0)
