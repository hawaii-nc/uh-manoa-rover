"""Pose one Microsoft Rocketbox avatar with one of its animations and write a GLB.

Rocketbox ships 115 rigged avatars and 400+ animations for the same Bip01 skeleton, all
MIT. The world here needs people standing still, walking and sitting, not a T-pose, so the
animation's action is put on the avatar's own rig, one frame is picked, and the posed mesh
is frozen and exported.
"""
import json
import sys
from pathlib import Path

import bpy

avatar_fbx, anim_fbx, frame, out_glb, tex_px, max_faces = sys.argv[-6:]
frame, tex_px, max_faces = int(frame), int(tex_px), int(max_faces)

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.fbx(filepath=avatar_fbx)
arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
mesh = next(o for o in bpy.data.objects if o.type == "MESH")
before = set(bpy.data.actions)

bpy.ops.import_scene.fbx(filepath=anim_fbx, ignore_leaf_bones=True)
src = next(o for o in bpy.data.objects if o.type == "ARMATURE" and o is not arm)
new = [a for a in bpy.data.actions if a not in before]
if not new:
    raise SystemExit(f"no action in {anim_fbx}")
# Each animation file carries two tracks: the body and a "Footsteps" helper. The body one
# is what poses the avatar.
body = [a for a in new if "footstep" not in a.name.lower()] or new
action = max(body, key=lambda a: a.frame_range[1] - a.frame_range[0])
if not src.animation_data:
    src.animation_data_create()
src.animation_data.action = action
if getattr(action, "slots", None):
    src.animation_data.action_slot = action.slots[0]

# The avatar stands in an A-pose and the animations were authored on a rig in another
# rest pose, so playing the action on the avatar's own bones leaves the arms where they
# started — the legs look right only because a leg is near vertical either way. Copying
# the animated rig's bone *rotations* in world space sidesteps the difference, and keeps
# this avatar's own limb lengths, which differ from the animation rig's.
# Rotations only: the walk animations carry the travel in the root bone, and this is a
# standing model of a person, not a path. The avatar keeps its own place and its own
# limb lengths and just takes the pose.
for pb in arm.pose.bones:
    if pb.name not in src.pose.bones:
        continue
    c = pb.constraints.new("COPY_ROTATION")
    c.target, c.subtarget = src, pb.name
    c.target_space = c.owner_space = "WORLD"

lo, hi = action.frame_range
want = int(lo + (hi - lo) * (frame / 100.0)) if frame <= 100 else frame
want = int(min(max(want, lo), hi))
print(f"  action {action.name!r} frames {lo:.0f}-{hi:.0f}, using {want}")
bpy.context.scene.frame_set(want)
bpy.context.view_layer.update()

# Freeze the posed mesh: evaluate the armature modifier, then drop the rig.
dg = bpy.context.evaluated_depsgraph_get()
posed = bpy.data.meshes.new_from_object(mesh.evaluated_get(dg))
obj = bpy.data.objects.new(mesh.name + "_posed", posed)
bpy.context.collection.objects.link(obj)
obj.matrix_world = mesh.matrix_world
for o in [mesh, arm, src]:
    bpy.data.objects.remove(o, do_unlink=True)

# Rocketbox puts the hair and eyelash cards in their own "opacity" material, which only
# works with a cut-out texture. At the range a crowd is seen from they are not worth an
# alpha path through the whole exporter, and the head mesh carries a solid scalp anyway.
import bmesh  # noqa: E402

drop = [i for i, m in enumerate(obj.data.materials) if m and "opacity" in m.name.lower()]
if drop:
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.faces.ensure_lookup_table()
    gone = [f for f in bm.faces if f.material_index in drop]
    bmesh.ops.delete(bm, geom=gone, context="FACES")
    bm.to_mesh(obj.data)
    bm.free()
    print(f"  dropped {len(gone)} hair/eyelash faces")

# A crowd does not need 8,700 faces a person. Collapse keeps the UVs, so the skin
# photograph still lands where it should.
if max_faces and len(obj.data.polygons) > max_faces:
    bpy.context.view_layer.objects.active = obj
    mod = obj.modifiers.new("decimate", "DECIMATE")
    mod.decimate_type = "COLLAPSE"
    mod.ratio = max_faces / len(obj.data.polygons)
    bpy.ops.object.modifier_apply(modifier=mod.name)

# Rocketbox is modelled in centimetres; the world here is metres.
obj.scale = (0.01, 0.01, 0.01)
bpy.context.view_layer.update()

# Stand it on the ground at the origin, feet at z = 0.
pts = [obj.matrix_world @ v.co for v in obj.data.vertices]
minz = min(p.z for p in pts)
cx = (max(p.x for p in pts) + min(p.x for p in pts)) / 2
cy = (max(p.y for p in pts) + min(p.y for p in pts)) / 2
obj.location = (obj.location.x - cx, obj.location.y - cy, obj.location.z - minz)
bpy.context.view_layer.update()

# The FBX points at the texture paths of the machine it was authored on; the files live
# beside the avatar. Relink by name, then shrink the 2k TGA skins, because a person in a
# crowd is a few hundred pixels tall at most.
tex_dir = Path(avatar_fbx).parent.parent / "Textures"
have = {f.name.lower(): f for f in tex_dir.glob("*") if f.is_file()}
for img in list(bpy.data.images):
    if not img.filepath:
        continue
    here = have.get(Path(bpy.path.abspath(img.filepath)).name.lower())
    if here is not None:
        img.filepath = str(here)
        img.reload()
    if not img.size[0]:
        print(f"  missing texture {img.name}, dropped")
        bpy.data.images.remove(img)
        continue
    # Colour only. A normal or specular map on a person who is a few hundred pixels tall
    # costs more in file size than it shows.
    if any(k in Path(img.filepath).name.lower() for k in ("_normal", "_specular")):
        bpy.data.images.remove(img)
        continue
    if img.size[0] > tex_px or img.size[1] > tex_px:
        s = tex_px / max(img.size)
        img.scale(max(1, int(img.size[0] * s)), max(1, int(img.size[1] * s)))
    img.pack()

Path(out_glb).parent.mkdir(parents=True, exist_ok=True)
bpy.ops.object.select_all(action="DESELECT")
obj.select_set(True)
bpy.context.view_layer.objects.active = obj
bpy.ops.export_scene.gltf(filepath=out_glb, export_format="GLB", use_selection=True,
                          export_apply=True, export_yup=True, export_animations=False,
                          export_image_format="JPEG", export_jpeg_quality=85)
pts = [obj.matrix_world @ v.co for v in obj.data.vertices]
size = [round(max(p[i] for p in pts) - min(p[i] for p in pts), 3) for i in range(3)]
print("RESULT " + json.dumps({"faces": len(obj.data.polygons), "size_xyz_m": size,
                              "action": action.name, "frame": want,
                              "bytes": Path(out_glb).stat().st_size}))
