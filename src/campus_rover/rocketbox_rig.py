"""Read one Rocketbox avatar, or a set of its animations, into plain arrays (.npz).

Runs inside Blender's Python as a subprocess of `rigs.py`, which does everything else
(reducing the skeleton, cutting the loops, writing the GLB) with numpy, so that it can be
tested without Blender. Two uses:

    rocketbox_rig.py mesh <avatar.fbx> <out.npz> <near_triangles> <far_triangles>
    rocketbox_rig.py clips <out.npz> <name>=<anim.fbx> ...

Everything is in Blender's world frame: metres, Z up, the avatar facing -Y.
"""
import sys
from pathlib import Path

import bpy
import numpy as np


def world_rotation(obj, matrix):
    """The rotation of a bone in world space, without the armature's 0.01 scale."""
    return np.array((obj.matrix_world @ matrix).to_3x3().normalized())


def lighten(obj, max_tris: int) -> None:
    """Collapse to a triangle budget; it keeps the UVs and the vertex groups (skin weights)."""
    if len(obj.data.polygons) <= max_tris:
        return
    bpy.context.view_layer.objects.active = obj
    mod = obj.modifiers.new("decimate", "DECIMATE")
    mod.decimate_type = "COLLAPSE"
    mod.use_collapse_triangulate = True
    mod.ratio = max_tris / len(obj.data.polygons)
    bpy.ops.object.modifier_apply(modifier=mod.name)


def geometry(obj, names: list) -> dict:
    """A mesh object as arrays, its skin weights over every bone in `names`."""
    me = obj.data
    me.calc_loop_triangles()
    mw = obj.matrix_world
    turn = mw.to_3x3().inverted().transposed()
    uvs = me.uv_layers.active.data
    group = {g.index: names.index(g.name) for g in obj.vertex_groups if g.name in names}
    weights = np.zeros((len(me.vertices), len(names)), np.float32)
    for v in me.vertices:
        for g in v.groups:
            if g.group in group:
                weights[v.index, group[g.group]] += g.weight
    return {"verts": np.array([mw @ v.co for v in me.vertices]),
            "normals": np.array([(turn @ v.normal).normalized() for v in me.vertices]),
            "tris": np.array([t.vertices for t in me.loop_triangles]),
            "uv": np.array([[uvs[i].uv[:] for i in t.loops] for t in me.loop_triangles]),
            "mat": np.array([t.material_index for t in me.loop_triangles]),
            "weights": weights}


def read_mesh(fbx: str, out: str, near_tris: int, far_tris: int) -> None:
    import bmesh  # only importable once bpy is

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.fbx(filepath=fbx)
    arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    obj = next(o for o in bpy.data.objects if o.type == "MESH")
    for mod in list(obj.modifiers):
        obj.modifiers.remove(mod)

    # Hair and eyelash cards need a cut-out texture; the head carries a solid scalp. As in
    # rocketbox_pose.py they are dropped. Triangulate first so the budget is in triangles.
    drop = {i for i, m in enumerate(obj.data.materials) if m and "opacity" in m.name.lower()}
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.material_index in drop],
                     context="FACES")
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bm.to_mesh(obj.data)
    bm.free()

    bones = list(arm.data.bones)
    names = [b.name for b in bones]
    data = {}
    # The far mesh is collapsed from the full one, not from the near one: fewer errors add up.
    for level, budget in (("far", far_tris), ("near", near_tris)):
        copy = obj.copy()
        copy.data = obj.data.copy()
        bpy.context.collection.objects.link(copy)
        lighten(copy, budget)
        bpy.context.view_layer.update()
        data.update({f"{level}/{k}": v for k, v in geometry(copy, names).items()})

    # The FBX names textures where its author kept them; they lie beside the avatar.
    have = {f.name.lower(): f for f in (Path(fbx).parent.parent / "Textures").glob("*")}
    textures = []
    for m in obj.data.materials:
        found = ""
        for node in (m.node_tree.nodes if m and m.node_tree else []):
            if node.type != "TEX_IMAGE" or not node.image:
                continue
            name = Path(bpy.path.abspath(node.image.filepath)).name.lower()
            if "color" in name and name in have:
                found = str(have[name])
        textures.append(found)

    np.savez_compressed(
        out, names=np.array(names),
        parents=np.array([names.index(b.parent.name) if b.parent else -1 for b in bones]),
        heads=np.array([arm.matrix_world @ b.head_local for b in bones]),
        rest=np.array([world_rotation(arm, b.matrix_local) for b in bones]),
        textures=np.array(textures), **data)


def read_clip(fbx: str) -> dict:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.fbx(filepath=fbx, ignore_leaf_bones=True)
    arm = next(o for o in bpy.data.objects
               if o.type == "ARMATURE" and "Bip01 Pelvis" in o.data.bones)
    # A file carries the body's action beside a "Footsteps" helper and a motion helper; the
    # body's is the armature's own, and the longest if the importer left it unassigned.
    anim = arm.animation_data or arm.animation_data_create()
    own = [a for a in bpy.data.actions if a.name.startswith(arm.name + "|")]
    action = max(own or bpy.data.actions, key=lambda a: a.frame_range[1] - a.frame_range[0])
    anim.action = action
    if getattr(action, "slots", None):
        anim.action_slot = action.slots[0]
    lo, hi = (int(round(f)) for f in action.frame_range)
    bones = [b.name for b in arm.data.bones]
    rot, pos = [], []
    for frame in range(lo, hi + 1):
        bpy.context.scene.frame_set(frame)
        rot.append([world_rotation(arm, arm.pose.bones[n].matrix) for n in bones])
        pos.append(arm.matrix_world @ arm.pose.bones["Bip01 Pelvis"].head)
    head = {b.name: arm.matrix_world @ b.head_local for b in arm.data.bones}
    leg = sum((head[f"Bip01 L {a}"] - head[f"Bip01 L {b}"]).length
              for a, b in (("Thigh", "Calf"), ("Calf", "Foot")))
    return {"rot": np.array(rot, np.float32), "pos": np.array(pos), "names": np.array(bones),
            "fps": bpy.context.scene.render.fps / bpy.context.scene.render.fps_base,
            "leg": leg}


def main(argv: list) -> None:
    mode = argv[0]
    if mode == "mesh":
        read_mesh(argv[1], argv[2], int(argv[3]), int(argv[4]))
    else:
        data = {}
        for item in argv[2:]:
            name, fbx = item.split("=", 1)
            for key, value in read_clip(fbx).items():
                data[f"{name}/{key}"] = value
            print(f"read {name}", flush=True)
        np.savez_compressed(argv[1], **data)
    print("RESULT ok")


if __name__ == "__main__":
    main(sys.argv[1:])
