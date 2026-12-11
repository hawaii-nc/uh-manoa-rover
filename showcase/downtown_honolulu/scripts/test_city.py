import sys, math
sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent))
import bpy, city
from mathutils import Vector
bpy.ops.wm.read_factory_settings(use_empty=True)
segs, blds, origin = city.load_data(); print("origin", origin)
info = city.build_city(segs, blds)
sc = bpy.context.scene
w = bpy.data.worlds.new("w"); sc.world = w; w.use_nodes = True
w.node_tree.nodes["Background"].inputs[1].default_value = 1.0
sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN")); sc.collection.objects.link(sun)
sun.data.energy = 4; sun.rotation_euler = (math.radians(50), 0, math.radians(30))
cam = bpy.data.objects.new("c", bpy.data.cameras.new("c")); sc.collection.objects.link(cam); sc.camera = cam
cam.data.clip_end = 3000; cam.data.type = "ORTHO"; cam.data.ortho_scale = 800; cam.location = (0, 0, 500)
sc.render.engine = "CYCLES"; sc.cycles.samples = 16; sc.cycles.device = "CPU"
sc.render.resolution_x = sc.render.resolution_y = 1100
sc.render.filepath = sys.argv[-1]; bpy.ops.render.render(write_still=True)
cam.data.type = "PERSP"; cam.data.lens = 28
cam.location = (-30, -55, 3.0)
look = Vector((20, 40, 4)) - cam.location
cam.rotation_euler = look.to_track_quat("-Z", "Y").to_euler()
sc.render.resolution_x, sc.render.resolution_y = 1280, 720
sc.render.filepath = sys.argv[-1].replace(".png", "_street.png"); bpy.ops.render.render(write_still=True)
