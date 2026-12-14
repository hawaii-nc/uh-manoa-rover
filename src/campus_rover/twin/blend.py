"""Stage 5b: build one building's facade in Blender and export it.

Runs inside Blender's own Python (`bpy`), so it imports nothing from campus_rover and
takes everything through files: `spec.npz` holds the geometry, `spec.json` the index and
the materials. `facade.py` writes both.

    <python-with-bpy> -I blend.py <spec-dir> <out.glb> [--blend out.blend] [--no-bevel]

What Blender adds over writing a glTF directly:

- duplicate vertices are merged, then faces are smoothed only where the angle between
  them is shallow. A wall stays crisp, a column goes round, and the exported glTF
  carries real vertex normals instead of leaving the viewer to guess
- a small bevel on the concrete arrises, so edges catch a highlight the way cast
  concrete does rather than ending in a mathematically sharp line
- real node graphs: albedo, normal and packed roughness from the photographed CC0 maps,
  tinted to the colour measured off UH's own photograph of the building
- the same scene can be saved as .blend and opened, so a building can be fixed by hand
"""

from __future__ import annotations

import json
import os
import sys

import numpy as np

# isort: off
# bpy registers bmesh as a side effect of being imported, so bmesh does not exist
# until bpy has loaded. Sorting these alphabetically makes the import fail.
try:
    import bpy
    import bmesh
except ImportError:                     # pragma: no cover - only runs inside Blender
    bpy = bmesh = None
# isort: on

SMOOTH_ANGLE_DEG = 26.0                 # shallower than this is one smooth surface
BEVEL_M = 0.010                         # a cast-concrete arris, not a sharp line
BEVEL_KINDS = {"wall", "ground_wall", "band", "pier", "parapet", "reveal", "column",
               "soffit", "shade"}
WELD_M = 1e-4


def srgb_to_linear(hex_colour: str, alpha: float = 1.0):
    """glTF and Blender both want linear; a colour measured off a photo is sRGB."""
    h = hex_colour.lstrip("#")
    out = []
    for i in (0, 2, 4):
        c = int(h[i:i + 2], 16) / 255
        out.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
    return (*out, alpha)


# ------------------------------------------------------------------------ materials

def _image(path):
    if not path or not os.path.exists(path):
        return None
    try:
        return bpy.data.images.load(path, check_existing=True)
    except Exception:
        return None


def _tint_headroom(pbr_dir: str, tex_name: str) -> float:
    """What the material set left above its tint map's mean. 1.0 when it says nothing."""
    import json

    path = os.path.join(pbr_dir, f"{tex_name}.json")
    if not os.path.exists(path):
        return 1.0
    try:
        with open(path, encoding="utf-8") as fh:
            return float((json.load(fh).get("tint") or {}).get("headroom") or 1.0)
    except Exception:
        return 1.0


def make_material(name: str, spec: dict, pbr_dir: str | None):
    """One Principled BSDF, with the photographed maps wired in where they exist."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    base = srgb_to_linear(spec.get("base", "#B0ADA6"))
    bsdf.inputs["Base Color"].default_value = base
    bsdf.inputs["Roughness"].default_value = float(spec.get("roughness", 0.8))
    if "Metallic" in bsdf.inputs:
        bsdf.inputs["Metallic"].default_value = float(spec.get("metallic", 0.0))
    if spec.get("shade") == "glass":
        # dark reflective glazing: what a camera outside actually sees is the sky and
        # the trees, not the room. Transmission would cost a lot and show nothing.
        if "IOR" in bsdf.inputs:
            bsdf.inputs["IOR"].default_value = 1.45
        for key in ("Specular IOR Level", "Specular"):
            if key in bsdf.inputs:
                bsdf.inputs[key].default_value = 0.5
                break
        mat["glass_specular"] = float(spec.get("specular", 0.25))

    scale = float(spec.get("texture_scale_m") or 2.5)
    tex_name = spec.get("texture")
    album = _image(spec.get("image")) if spec.get("image") else None
    # A wall colour came off UH's own photograph of the building, so the stock photo is
    # here for the variation across the surface and nothing else. Its tint map is that
    # photograph's luminance over its own mean; the colour, raised by the headroom the
    # map leaves above that mean, carries the rest. Multiplying the whole albedo in, as
    # this did, put a measured #EBE7DC wall on screen at a fifth of its brightness and
    # wearing the photograph's warm cast.
    gain = 1.0
    if album is None and tex_name and pbr_dir:
        if spec.get("tint"):
            album = _image(os.path.join(pbr_dir, f"{tex_name}_tint.jpg"))
            if album is not None:
                gain = _tint_headroom(pbr_dir, tex_name)
        if album is None:
            album = _image(os.path.join(pbr_dir, f"{tex_name}_albedo.jpg"))

    if album is not None:
        img = nt.nodes.new("ShaderNodeTexImage")
        img.image = album
        if spec.get("image") and not spec.get("image_grey"):
            # the aerial crop is the colour, not a tint over one
            nt.links.new(img.outputs["Color"], bsdf.inputs["Base Color"])
        else:
            mix = nt.nodes.new("ShaderNodeMix")
            mix.data_type = "RGBA"
            mix.blend_type = "MULTIPLY"
            mix.inputs["Factor"].default_value = 1.0
            mix.inputs[6].default_value = (*(min(c * gain, 1.0) for c in base[:3]), base[3])
            nt.links.new(img.outputs["Color"], mix.inputs[7])
            nt.links.new(mix.outputs[2], bsdf.inputs["Base Color"])
        if tex_name and pbr_dir and not spec.get("image"):
            normal = _image(os.path.join(pbr_dir, f"{tex_name}_normal.jpg"))
            if normal is not None:
                nimg = nt.nodes.new("ShaderNodeTexImage")
                nimg.image = normal
                nimg.image.colorspace_settings.name = "Non-Color"
                nmap = nt.nodes.new("ShaderNodeNormalMap")
                nmap.inputs["Strength"].default_value = 0.8
                nt.links.new(nimg.outputs["Color"], nmap.inputs["Color"])
                nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])
            arm = _image(os.path.join(pbr_dir, f"{tex_name}_arm.jpg"))
            if arm is not None:
                aimg = nt.nodes.new("ShaderNodeTexImage")
                aimg.image = arm
                aimg.image.colorspace_settings.name = "Non-Color"
                sep = nt.nodes.new("ShaderNodeSeparateColor")
                nt.links.new(aimg.outputs["Color"], sep.inputs["Color"])
                nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
    mat["texture_scale_m"] = scale
    return mat


# -------------------------------------------------------------------------- geometry

def box_uv(verts: np.ndarray, loops: np.ndarray, counts: np.ndarray, scale: float):
    """UVs from world position on whichever axis the face points along.

    A wall gets horizontal distance across and height up, at the texture's real size, so
    the aggregate on a 20 m wall is the size it is in the photograph. Concrete and
    plaster are near-isotropic, so the seam where the dominant axis flips is invisible.
    """
    starts = np.concatenate([[0], np.cumsum(counts)[:-1]])
    p0 = verts[loops[starts]]
    p1 = verts[loops[starts + 1]]
    p2 = verts[loops[starts + 2]]
    n = np.cross(p1 - p0, p2 - p0)
    axis = np.argmax(np.abs(n), axis=1)                 # 0 -> x, 1 -> y, 2 -> z
    pick = np.where(axis[:, None] == 2, np.array([0, 1]),
                    np.where(axis[:, None] == 0, np.array([1, 2]), np.array([0, 2])))
    per_loop = np.repeat(pick, counts, axis=0)
    pts = verts[loops]
    u = np.take_along_axis(pts, per_loop[:, :1], axis=1)[:, 0]
    v = np.take_along_axis(pts, per_loop[:, 1:], axis=1)[:, 0]
    return np.stack([u / scale, v / scale], axis=1).astype(np.float32)


def _set_uv(layer, flat) -> None:
    """Write a UV layer. Blender 4 renamed the element attribute from uv to vector."""
    for holder, attr in ((layer.uv, "vector"), (layer.data, "uv"), (layer.uv, "uv")):
        try:
            holder.foreach_set(attr, flat)
            return
        except (AttributeError, TypeError):
            continue
    raise RuntimeError("cannot write UVs on this Blender build")


def build_mesh(entry: dict, arrays, material, spec: dict, origin, bevel: bool):
    """One surface kind as a Blender object: welded, smoothed by angle, bevelled."""
    slot = entry["slot"]
    verts = arrays[f"m{slot}_v"].astype(np.float64)
    verts = verts - np.asarray(origin, dtype=np.float64)
    loops = arrays[f"m{slot}_l"]
    counts = arrays[f"m{slot}_c"]
    starts = np.concatenate([[0], np.cumsum(counts)[:-1]])
    faces = [loops[s:s + c].tolist() for s, c in zip(starts, counts, strict=True)]

    me = bpy.data.meshes.new(f"{entry['kind']}_{entry['material']}")
    me.from_pydata(verts.tolist(), [], faces)
    me.validate(verbose=False)

    uv = (arrays[f"m{slot}_uv"] if entry.get("uv")
          else box_uv(verts.astype(np.float32), loops, counts,
                      float(spec.get("texture_scale_m") or 2.5)))
    layer = me.uv_layers.new(name="UVMap")
    flat = np.zeros(len(me.loops) * 2, dtype=np.float32)
    flat[:min(len(flat), uv.size)] = uv.ravel()[:len(flat)]
    _set_uv(layer, flat)

    obj = bpy.data.objects.new(me.name, me)
    obj.data.materials.append(material)
    bpy.context.scene.collection.objects.link(obj)

    # weld the per-face duplicates, then let the angle decide what is smooth
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=WELD_M)
    bm.to_mesh(me)
    bm.free()
    for poly in me.polygons:
        poly.use_smooth = True
    if hasattr(me, "set_sharp_from_angle"):
        me.set_sharp_from_angle(angle=np.radians(SMOOTH_ANGLE_DEG))
    else:                                                  # older Blender
        bpy.context.view_layer.objects.active = obj
        try:
            bpy.ops.object.shade_smooth_by_angle(angle=np.radians(SMOOTH_ANGLE_DEG))
        except Exception:
            for poly in me.polygons:
                poly.use_smooth = False

    if bevel and entry["kind"] in BEVEL_KINDS:
        mod = obj.modifiers.new("arris", "BEVEL")
        mod.width = BEVEL_M
        mod.segments = 1
        mod.limit_method = "ANGLE"
        mod.angle_limit = np.radians(35)
        mod.miter_outer = "MITER_ARC"
    return obj


def build(spec_dir: str, out_glb: str, blend_path: str | None = None,
          bevel: bool = True, pbr_dir: str | None = None) -> dict:
    """Build every surface of one building and export it."""
    doc = json.loads(open(os.path.join(spec_dir, "spec.json")).read())
    arrays = np.load(os.path.join(spec_dir, "spec.npz"))
    origin = doc.get("meta", {}).get("origin", [0.0, 0.0, 0.0])
    pbr_dir = pbr_dir or doc.get("meta", {}).get("pbr_dir")

    bpy.ops.wm.read_factory_settings(use_empty=True)
    mats = {name: make_material(name, spec, pbr_dir)
            for name, spec in doc["materials"].items()}

    faces = 0
    for entry in doc["meshes"]:
        mat = mats.get(entry["material"])
        if mat is None:
            mat = mats[entry["material"]] = make_material(entry["material"], {}, pbr_dir)
        build_mesh(entry, arrays, mat, doc["materials"].get(entry["material"], {}),
                   origin, bevel)
        faces += entry["faces"]

    if blend_path:
        os.makedirs(os.path.dirname(blend_path) or ".", exist_ok=True)
        bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(blend_path))

    os.makedirs(os.path.dirname(out_glb) or ".", exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=os.path.abspath(out_glb), export_format="GLB",
        export_apply=True, export_yup=True, export_normals=True,
        export_texcoords=True, export_materials="EXPORT",
        export_extras=False, use_selection=False,
    )
    return dict(glb=out_glb, blend=blend_path, spec_faces=faces,
                objects=len(bpy.context.scene.objects))


def main(argv) -> None:          # pragma: no cover - only runs inside Blender
    args = argv[argv.index("--") + 1:] if "--" in argv else argv[1:]
    spec_dir, out_glb = args[0], args[1]
    blend_path = None
    bevel = "--no-bevel" not in args
    pbr_dir = None
    if "--blend" in args:
        blend_path = args[args.index("--blend") + 1]
    if "--pbr" in args:
        pbr_dir = args[args.index("--pbr") + 1]
    info = build(spec_dir, out_glb, blend_path, bevel, pbr_dir)
    print("TWIN_BUILD " + json.dumps(info))


if __name__ == "__main__":       # pragma: no cover - only runs inside Blender
    main(sys.argv)
