import bpy, sys, math, mathutils
from pathlib import Path
root = Path(sys.argv[sys.argv.index("--") + 1]); out = sys.argv[sys.argv.index("--") + 2]
bpy.ops.wm.open_mainfile(filepath=str(root / "rover/rover_raw.blend"))
sc = bpy.context.scene
w = bpy.data.worlds.new("w"); sc.world = w; w.use_nodes = True
w.node_tree.nodes["Background"].inputs[1].default_value = 1.2
bpy.ops.mesh.primitive_plane_add(size=20, location=(0, 0, -0.36))
cam = bpy.data.objects.new("c", bpy.data.cameras.new("c")); sc.collection.objects.link(cam); sc.camera = cam
d = 2.6
for name, loc in (("a", (d*.7, -d*.8, 0.9)), ("b", (-d*.7, -d*.8, .9)), ("top", (0.01, -0.01, 3.0))):
    cam.location = loc
    look = mathutils.Vector((0, -0.25, 0)) - mathutils.Vector(loc)
    cam.rotation_euler = look.to_track_quat("-Z", "Y").to_euler()
    sc.render.engine = "CYCLES"; sc.cycles.samples = 24; sc.cycles.device = "CPU"
    sc.render.resolution_x, sc.render.resolution_y = 900, 700
    sc.render.filepath = f"{out}_{name}.png"; bpy.ops.render.render(write_still=True)
