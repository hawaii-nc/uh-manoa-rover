"""Import the Onshape glTF export, give parts sensible materials, save rover/rover.blend."""
import bpy, sys, mathutils
from pathlib import Path
root = Path(sys.argv[sys.argv.index("--") + 1])
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=str(root / "rover/rover_v44.gltf"))
objs = [o for o in bpy.context.scene.objects if o.type == "MESH"]
print("meshes", len(objs), "materials", len(bpy.data.materials))
for m in bpy.data.materials:
    c = m.diffuse_color if not m.use_nodes else m.node_tree.nodes["Principled BSDF"].inputs[0].default_value
    print(m.name, [round(x, 2) for x in c])
lo = mathutils.Vector((1e9,) * 3); hi = -lo
for o in objs:
    for v in o.bound_box:
        w = o.matrix_world @ mathutils.Vector(v)
        lo = mathutils.Vector(map(min, lo, w)); hi = mathutils.Vector(map(max, hi, w))
print("bbox", lo, hi, "size", hi - lo)
bpy.ops.wm.save_as_mainfile(filepath=str(root / "rover/rover_raw.blend"))
