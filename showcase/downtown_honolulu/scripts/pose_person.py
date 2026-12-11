"""Pose one Rocketbox avatar with one animation frame and save it, with textures, as a .blend.

Adapted from src/campus_rover/rocketbox_pose.py (the repo's own script) but keeps full detail
and the hair cards. Run with Blender's Python (`pip install bpy`).
usage: pose_person.py -- <avatar_dir> <anim_fbx> <pct> <out_blend>
"""
import sys
from pathlib import Path
import bpy, bmesh

avatar_dir, anim_fbx, pct, out_blend = sys.argv[sys.argv.index("--") + 1:][:4]
avatar_dir = Path(avatar_dir); pct = float(pct)
name = avatar_dir.name
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.fbx(filepath=str(avatar_dir / f"{name}.fbx"))
arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
meshes = [o for o in bpy.data.objects if o.type == "MESH"]
before = set(bpy.data.actions)
bpy.ops.import_scene.fbx(filepath=anim_fbx, ignore_leaf_bones=True)
src = next(o for o in bpy.data.objects if o.type == "ARMATURE" and o is not arm)
new = [a for a in bpy.data.actions if a not in before]
body = [a for a in new if "footstep" not in a.name.lower()] or new
action = max(body, key=lambda a: a.frame_range[1] - a.frame_range[0])
src.animation_data_create(); src.animation_data.action = action
if getattr(action, "slots", None):
    src.animation_data.action_slot = action.slots[0]
for pb in arm.pose.bones:
    if pb.name in src.pose.bones:
        c = pb.constraints.new("COPY_ROTATION"); c.target, c.subtarget = src, pb.name
        c.target_space = c.owner_space = "WORLD"
lo, hi = action.frame_range
bpy.context.scene.frame_set(int(lo + (hi - lo) * pct / 100.0))
bpy.context.view_layer.update()

# textures: the FBX points at the artists' folders; find them next to the avatar
tex = {p.stem.lower(): p for p in (avatar_dir / "tex1k").glob("*.png")}
for img in bpy.data.images:
    base = Path(img.filepath.replace("\\", "/")).stem.lower()
    if base in tex:
        img.filepath = str(tex[base].resolve()); img.reload()
dg = bpy.context.evaluated_depsgraph_get()
keep = []
for m in meshes:
    me = bpy.data.meshes.new_from_object(m.evaluated_get(dg))
    o = bpy.data.objects.new(f"{name}__{m.name}", me)
    bpy.context.collection.objects.link(o); o.matrix_world = m.matrix_world
    keep.append(o)
for o in [*meshes, arm, src]:
    bpy.data.objects.remove(o, do_unlink=True)
# join into one object, drop empty materials
bpy.ops.object.select_all(action="DESELECT")
for o in keep: o.select_set(True)
bpy.context.view_layer.objects.active = keep[0]
if len(keep) > 1: bpy.ops.object.join()
obj = bpy.context.view_layer.objects.active; obj.name = name
# materials: opaque Principled with the colour map; hair/eyelash 'opacity' material uses alpha
for slot in obj.material_slots:
    m = slot.material
    if not m: continue
    m.use_nodes = True
    nt = m.node_tree; bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    img = next((n for n in nt.nodes if n.type == "TEX_IMAGE"), None)
    for n in nt.nodes:
        if n.type == "TEX_IMAGE" and n.image and "opacity" in n.image.name.lower(): img = n
    for l in list(nt.links):
        if l.to_node == bsdf and l.to_socket.name in ("Alpha", "Normal"): nt.links.remove(l)
    bsdf.inputs["Specular IOR Level"].default_value = 0.25
    bsdf.inputs["Roughness"].default_value = 0.6
    if "opacity" in m.name.lower() and img:
        # hair cards: use the image alpha if it has one, else its colour as the cut-out
        nt.links.new(img.outputs["Alpha"], bsdf.inputs["Alpha"])
        m.surface_render_method = "DITHERED"
    bpy.data.materials[m.name]["is_hair"] = "opacity" in m.name.lower()
bpy.ops.object.shade_smooth()
Path(out_blend).parent.mkdir(parents=True, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=out_blend)
print("saved", out_blend, "dims", [round(x, 2) for x in obj.dimensions], "mats", [s.material.name for s in obj.material_slots])
