"""Hero scene: the Campus Rover on Fort Street Mall, Honolulu, among a crowd, at golden hour.

usage: python hero.py -- [--shots A,B,C] [--res 1920x1080] [--samples 128] [--out renders]
                        [--save-blend path]
Needs `pip install bpy shapely pyproj numpy pillow`. Run fetch_map.py, pose_all.sh and
prep_rover.py first (see ../README.md).
"""
import argparse
import json
import math
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bpy
import bmesh
import numpy as np
from mathutils import Euler, Matrix, Vector
from shapely.geometry import LineString, Point

import city

ROOT = city.ROOT
CURB = city.CURB
SUN_AZ_COMPASS = 232.0     # sunset bearing in Honolulu in December is about 245; 232 runs
                           # down Fort Street Mall (its axis is bearing 229/49)
SUN_ELEV = 11.0            # degrees above the horizon


# ------------------------------------------------------------------ world and light
def hdr_sun(path):
    """(direction, peak value) of the brightest spot of an equirect HDR, Blender convention."""
    im = bpy.data.images.load(str(path), check_existing=True)
    w, h = im.size
    a = np.array(im.pixels[:], dtype=np.float32).reshape(h, w, 4)[:, :, :3].sum(axis=2)
    iy, ix = np.unravel_index(np.argmax(a), a.shape)
    u, v = (ix + 0.5) / w, (iy + 0.5) / h
    phi, el = (u - 0.5) * 2 * math.pi, (v - 0.5) * math.pi
    d = Vector((-math.cos(el) * math.cos(phi), math.cos(el) * math.sin(phi), math.sin(el)))
    return d, float(a[iy, ix])


def setup_world(hdri, strength=1.0):
    sc = bpy.context.scene
    w = bpy.data.worlds.new("sky")
    sc.world = w
    w.use_nodes = True
    nt = w.node_tree
    nt.nodes.clear()
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    env = nt.nodes.new("ShaderNodeTexEnvironment")
    env.image = bpy.data.images.load(str(hdri), check_existing=True)
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Strength"].default_value = strength
    out = nt.nodes.new("ShaderNodeOutputWorld")
    nt.links.new(tc.outputs["Generated"], mp.inputs[0])
    nt.links.new(mp.outputs[0], env.inputs[0])
    nt.links.new(env.outputs[0], bg.inputs[0])
    nt.links.new(bg.outputs[0], out.inputs[0])
    # turn the sky so its sun sits at the Honolulu sunset bearing (x east, y north)
    d, peak = hdr_sun(hdri)
    az_hdri = math.atan2(d.x, d.y)                       # compass bearing of the HDR sun
    want = math.radians(SUN_AZ_COMPASS)
    rot = az_hdri - want                                 # rotate the world about Z
    mp.inputs["Rotation"].default_value = (0, 0, rot)
    sc.world["sun_elev_hdri_deg"] = math.degrees(math.asin(d.z))
    return math.degrees(math.asin(d.z)), peak


def sun_lamp():
    az, el = math.radians(SUN_AZ_COMPASS), math.radians(SUN_ELEV)
    to_sun = Vector((math.cos(el) * math.sin(az), math.cos(el) * math.cos(az), math.sin(el)))
    ld = bpy.data.lights.new("sun", "SUN")
    ld.energy, ld.angle, ld.color = 7.0, math.radians(1.2), (1.0, 0.66, 0.38)
    lo = bpy.data.objects.new("sun", ld)
    lo.rotation_euler = (-to_sun).to_track_quat("-Z", "Y").to_euler()
    bpy.context.scene.collection.objects.link(lo)


# ------------------------------------------------------------------ rover
def load_rover():
    """Append the Onshape rover, stand it on its wheels (+X forward, Z up), colour it."""
    with bpy.data.libraries.load(str(ROOT / "rover/rover_raw.blend")) as (src, dst):
        dst.objects = list(src.objects)
    root = bpy.data.objects.new("Rover", None)
    bpy.context.scene.collection.objects.link(root)
    parts = []
    for o in dst.objects:
        if o is None:
            continue
        bpy.context.scene.collection.objects.link(o)
        parts.append(o)
    for o in parts:
        if o.parent is None:
            o.parent = root
    # Onshape export: up is -Y, front +X, width along Z. Stand it up: rotate -90 about X.
    root.rotation_euler = Euler((math.radians(-90), 0, 0))
    bpy.context.view_layer.update()
    wheels = [o for o in parts if o.type == "MESH" and "wheel" in o.name.lower()
              and "insert" not in o.name.lower()]
    low = min((o.matrix_world @ Vector(c)).z for o in wheels for c in o.bound_box)
    for o in parts:
        o.matrix_parent_inverse = Matrix.Identity(4)
    # bake the stand-up into a clean pivot at the wheel contact point
    pivot = bpy.data.objects.new("RoverPivot", None)
    bpy.context.scene.collection.objects.link(pivot)
    root.parent = pivot
    root.location.z = -low
    # restyle materials by colour
    for m in {s.material for o in parts if o.type == "MESH" for s in o.material_slots if s.material}:
        bsdf = m.node_tree.nodes.get("Principled BSDF") if m.use_nodes else None
        if not bsdf:
            continue
        c = bsdf.inputs["Base Color"].default_value
        lum = (c[0] + c[1] + c[2]) / 3
        if lum > 0.85:      # white tote and hood
            bsdf.inputs["Roughness"].default_value = 0.28
            bsdf.inputs["Coat Weight"].default_value = 0.6
            bsdf.inputs["Coat Roughness"].default_value = 0.1
        elif lum < 0.2:     # black plastic, tyres
            bsdf.inputs["Roughness"].default_value = 0.55
        elif c[0] > 0.7 and c[1] < 0.3:   # red
            bsdf.inputs["Roughness"].default_value = 0.35
        else:               # steel and aluminium
            bsdf.inputs["Metallic"].default_value = 0.9 if lum > 0.5 else 0.3
            bsdf.inputs["Roughness"].default_value = 0.35
    return pivot, parts


# ------------------------------------------------------------------ people
class Crowd:
    FACING = 0.0   # extra yaw (deg) so an avatar's face points along the placement heading

    def __init__(self):
        self.mats = {}
        self.cache = {}

    def _get(self, avatar, pose):
        key = (avatar, pose)
        if key in self.cache:
            return self.cache[key]
        blend = ROOT / f"people/posed/{avatar}__{pose}.blend"
        with bpy.data.libraries.load(str(blend)) as (src, dst):
            dst.objects = [avatar]
        ob = dst.objects[0]
        for slot in ob.material_slots:
            m = slot.material
            base = m.name.split(".")[0]
            if base in self.mats:
                old = m
                slot.material = self.mats[base]
                if old is not self.mats[base]:
                    bpy.data.materials.remove(old)
            else:
                self.mats[base] = m
        self.cache[key] = ob
        return ob

    def place(self, avatar, pose, xy, yaw_deg, z=CURB, name="person"):
        ob = self._get(avatar, pose)
        if ob.name not in bpy.context.scene.objects:
            inst = ob
            bpy.context.scene.collection.objects.link(inst)
            self.cache[(avatar, pose)] = ob
            ob.hide_viewport = ob.hide_render = False
            first = True
        else:
            inst = ob.copy()
            bpy.context.scene.collection.objects.link(inst)
        inst.name = name
        inst.location = (xy[0], xy[1], z)
        inst.rotation_euler = Euler((0, 0, math.radians(yaw_deg + self.FACING)))
        return inst


def purge():
    bpy.ops.outliner.orphans_purge(do_local_ids=True, do_linked_ids=True, do_recursive=True)


# ------------------------------------------------------------------ props (decorative)
def make_tree(name="tree", seed=1):
    rnd = random.Random(seed)
    leaf = bpy.data.materials.get("leaf") or city.pbr("leaf", (0.12, 0.3, 0.07), rough=0.55)
    bark = bpy.data.materials.get("bark") or city.pbr("bark", (0.16, 0.11, 0.08), rough=0.9)
    nt = leaf.node_tree
    if not any(n.type == "TEX_NOISE" for n in nt.nodes):  # colour variation across the canopy
        tc = nt.nodes.new("ShaderNodeTexCoord")
        nz = nt.nodes.new("ShaderNodeTexNoise")
        nz.inputs["Scale"].default_value = 1.6
        nz.inputs["Detail"].default_value = 6
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].color = (0.035, 0.10, 0.025, 1)
        ramp.color_ramp.elements[1].color = (0.22, 0.34, 0.07, 1)
        nt.links.new(tc.outputs["Object"], nz.inputs[0])
        nt.links.new(nz.outputs["Fac"], ramp.inputs[0])
        nt.links.new(ramp.outputs[0], nt.nodes["Principled BSDF"].inputs["Base Color"])
        fine = nt.nodes.new("ShaderNodeTexVoronoi")      # leaf-sized bumps
        fine.inputs["Scale"].default_value = 22.0
        bump = nt.nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = 0.8
        bump.inputs["Distance"].default_value = 0.08
        nt.links.new(tc.outputs["Object"], fine.inputs[0])
        nt.links.new(fine.outputs["Distance"], bump.inputs["Height"])
        nt.links.new(bump.outputs[0], nt.nodes["Principled BSDF"].inputs["Normal"])
    bm = bmesh.new()
    trunk_h = rnd.uniform(3.4, 4.4)
    bmesh.ops.create_cone(bm, cap_ends=True, segments=10, radius1=0.28, radius2=0.16,
                          depth=trunk_h, matrix=Matrix.Translation((0, 0, trunk_h / 2)))
    for f in bm.faces:
        f.material_index = 0
    tm = bpy.data.meshes.new(name + "_trunk")
    bm.to_mesh(tm)
    bm.free()
    tm.materials.append(bark)
    trunk = bpy.data.objects.new(name + "_trunk", tm)
    bm = bmesh.new()
    for _ in range(15):
        r = rnd.uniform(0.7, 1.25)
        c = Vector((rnd.uniform(-1.9, 1.9), rnd.uniform(-1.9, 1.9), trunk_h + rnd.uniform(0.2, 2.6)))
        bmesh.ops.create_icosphere(bm, subdivisions=3, radius=r, matrix=Matrix.Translation(c))
    cm = bpy.data.meshes.new(name + "_crown")
    bm.to_mesh(cm)
    bm.free()
    cm.materials.append(leaf)
    crown = bpy.data.objects.new(name + "_crown", cm)
    bpy.context.scene.collection.objects.link(crown)
    mod = crown.modifiers.new("d", "DISPLACE")
    tex = bpy.data.textures.new(name + "_n", "CLOUDS")
    tex.noise_scale = 0.9
    mod.texture, mod.strength, mod.mid_level = tex, 0.75, 0.5
    tex2 = bpy.data.textures.new(name + "_n2", "CLOUDS")
    tex2.noise_scale = 0.22
    mod2 = crown.modifiers.new("d2", "DISPLACE")
    mod2.texture, mod2.strength, mod2.mid_level = tex2, 0.3, 0.5
    for p in cm.polygons:
        p.use_smooth = True
    return trunk, crown


def make_lamp(name="lamp"):
    black = bpy.data.materials.get("lamp_black") or city.pbr("lamp_black", (0.05, 0.05, 0.06),
                                                             rough=0.45, metal=0.6)
    warm = bpy.data.materials.get("lamp_glow") or city.pbr("lamp_glow", (1, 0.8, 0.5),
                                                           emission=(1, 0.75, 0.4, 6))
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=10, radius1=0.09, radius2=0.06, depth=5.0,
                          matrix=Matrix.Translation((0, 0, 2.5)))
    bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation((0.5, 0, 5.0)) @
                          Matrix.Diagonal((1.2, 0.08, 0.08, 1)))
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(black)
    ob = bpy.data.objects.new(name, me)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation((1.0, 0, 4.92)) @
                          Matrix.Diagonal((0.5, 0.18, 0.06, 1)))
    me2 = bpy.data.meshes.new(name + "_head")
    bm.to_mesh(me2)
    bm.free()
    me2.materials.append(warm)
    head = bpy.data.objects.new(name + "_head", me2)
    return ob, head


# ------------------------------------------------------------------ the scene
def build(args):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    segs, blds, origin = city.load_data()
    info = city.build_city(segs, blds)
    roads, mall, foot = info["roads"], info["mall"], info["foot"]
    from shapely.ops import unary_union
    footprint = unary_union([f for f, _ in foot]).buffer(0.6)

    # sky
    elev, peak = setup_world(ROOT / "assets/hdri/belfast_sunset_puresky_2k.hdr", strength=0.9)
    sun_lamp()
    print(f"sky sun elevation {elev:.1f} deg, peak {peak:.0f}")

    # the hero street and the rover's path
    m = [s for s in segs if s["name"] == city.HERO_STREET and s["class"] == "pedestrian"]
    m.sort(key=lambda s: -len(s["coords"]))
    ml = LineString(m[0]["coords"])

    def at(s, lat=0.0):
        p, q = ml.interpolate(s), ml.interpolate(s + 0.5)
        t = Vector((q.x - p.x, q.y - p.y, 0)).normalized()
        n = Vector((-t.y, t.x, 0))
        return Vector((p.x, p.y, 0)) + n * lat, t, n

    S0 = float(args.s0)        # rover position along the mall (m from its start)
    rover_pos, tan, nrm = at(S0, 0.0)
    pivot, parts = load_rover()
    pivot.location = (rover_pos.x, rover_pos.y, CURB)
    pivot.rotation_euler = Euler((0, 0, math.atan2(tan.y, tan.x)))

    # decorative street trees and lamps along the mall edge (not mapped; see scene_notes.json)
    trunk, crown = make_tree("treeA", 1)
    bpy.context.scene.collection.objects.link(trunk)
    n_trees = 0
    for s in np.arange(S0 - 150, S0 + 150, 15.0):
        for side in (-1, 1):
            p, _, _ = at(s + (4 if side > 0 else 0), side * 6.4)
            pt = Point(p.x, p.y)
            if footprint.contains(pt) or not mall.buffer(1.0).contains(pt):
                continue
            sx = random.Random(int(s) * 7 + side).uniform(0.85, 1.2)
            for src in (trunk, crown):
                o = src.copy()
                o.data = src.data
                o.location = (p.x, p.y, CURB)
                o.scale = (sx, sx, sx)
                o.rotation_euler = Euler((0, 0, random.Random(int(s)).uniform(0, 6)))
                bpy.context.scene.collection.objects.link(o)
                if src is crown:   # displacement modifier is on the source object
                    o.modifiers.clear()
                    for m0 in crown.modifiers:
                        m1 = o.modifiers.new(m0.name, "DISPLACE")
                        m1.texture, m1.strength, m1.mid_level = m0.texture, m0.strength, m0.mid_level
            n_trees += 1
    for src in (trunk, crown):          # the templates themselves must not sit in the scene
        bpy.context.scene.collection.objects.unlink(src)
    lamp, lhead = make_lamp()
    n_lamps = 0
    for s in np.arange(S0 - 150, S0 + 150, 26.0):
        for side in (-1, 1):
            p, t, n = at(s, side * 7.6)
            if footprint.contains(Point(p.x, p.y)) or not mall.buffer(1.0).contains(Point(p.x, p.y)):
                continue
            yaw = math.atan2(n.y, n.x) + (math.pi if side > 0 else 0)  # arm reaches over the mall
            for src in (lamp, lhead):
                o = src.copy()
                o.location = (p.x, p.y, CURB)
                o.rotation_euler = Euler((0, 0, yaw))
                bpy.context.scene.collection.objects.link(o)
            n_lamps += 1
    print("trees", n_trees, "lamps", n_lamps)

    # the crowd
    crowd = Crowd()
    Crowd.FACING = float(args.facing)
    rnd = random.Random(11)
    women = [f"Female_Adult_{i:02d}" for i in (1, 3, 5, 7, 9, 12)]
    men = [f"Male_Adult_{i:02d}" for i in (1, 3, 5, 8, 11, 14)]
    walk = ["walk_a", "walk_b", "walk_fast", "walk_cool"]
    placed = []     # (x, y) of everyone, for spacing
    route = [at(S0 + d, 0.9 * math.sin(d / 9.0))[0] for d in np.arange(-6, 40, 1.0)]
    bpy.context.view_layer.update()
    M = pivot.matrix_world.copy()
    for nm, (cpos, *_rest) in hero_shots(None).items():     # keep cameras and sight lines clear
        c = M @ Vector(cpos)
        route.append(Vector((c.x, c.y, 0)))
        if nm[0] in "ABC":
            for k in range(1, 6):
                q = c.lerp(rover_pos, k / 6.0)
                route.append(Vector((q.x, q.y, 0)))

    def clear(p, min_other=1.05, min_route=1.5):
        if footprint.contains(Point(p.x, p.y)) or not mall.buffer(-0.4).contains(Point(p.x, p.y)):
            return False
        if any((p - q).length < min_other for q in placed):
            return False
        if any((p - r).length < min_route for r in route):
            return False
        return (p - rover_pos).length > 1.6

    count = 0
    # people placed by hand so every hero shot has someone interacting with the rover
    for av, pose, ds, lat, yawmode in (
            ("Female_Adult_05", "walk_a", -2.5, -2.7, 180),    # passes on the rover's right
            ("Male_Adult_03", "walk_b", 5.5, 2.6, 0),          # walks off on its left
            ("Female_Adult_09", "phone", 9.0, -1.2, 180),      # eyes on a phone, near the path
            ("Male_Adult_11", "walk_fast", 12.0, 2.0, 180),
            ("Female_Adult_01", "walk_cool", 3.0, -6.2, 90),   # crossing behind the rover
            ("Male_Adult_08", "walk_a", 0.5, -5.2, 90),
            ("Female_Adult_12", "walk_b", -1.5, -6.6, -90),
            ("Male_Adult_14", "walk_a", 5.0, -5.6, -90),
            ("Female_Adult_07", "walk_b", 1.5, -4.4, 90)):
        p, t, n = at(S0 + ds, lat)
        if footprint.contains(Point(p.x, p.y)):
            continue
        yaw = math.degrees(math.atan2(t.y, t.x)) + yawmode
        crowd.place(av, pose, (p.x, p.y), yaw, name=f"person_{count:02d}")
        placed.append(p)
        count += 1
    # walkers in two flows, one towards the rover (SW-bound) and one away (NE-bound)
    attempts = 0
    while count < args.people and attempts < 4000:
        attempts += 1
        s = S0 + (rnd.uniform(2, 32) if rnd.random() < 0.6 else rnd.uniform(-30, 60))
        lat = rnd.uniform(-7.0, 7.0)
        p, t, n = at(s, lat)
        if not clear(p):
            continue
        toward = rnd.random() < 0.5
        yaw = math.degrees(math.atan2(t.y, t.x)) + (180 if toward else 0) + rnd.uniform(-9, 9)
        kind = rnd.random()
        avatar = rnd.choice(women + men)
        if kind < 0.7:
            pose = rnd.choice(walk)
        elif kind < 0.82:
            pose = "phone"
            yaw += rnd.uniform(-25, 25)
        elif kind < 0.92:
            pose = "stand"
        else:
            pose = "wait"
        crowd.place(avatar, pose, (p.x, p.y), yaw, name=f"person_{count:02d}")
        placed.append(p)
        count += 1
        # conversation pair
        if pose in ("stand", "wait") and rnd.random() < 0.8:
            q = p + n * rnd.choice((-1, 1)) * 0.95
            if clear(q, 0.8, 1.5):
                a = math.degrees(math.atan2(q.y - p.y, q.x - p.x))
                crowd.place(rnd.choice(women + men), "talk", (q.x, q.y), a + 180,
                            name=f"person_{count:02d}")
                crowd.cache  # noqa
                ob = bpy.data.objects[f"person_{count - 1:02d}"]
                ob.rotation_euler.z = math.radians(a + Crowd.FACING)
                placed.append(q)
                count += 1
    purge()
    print("people", count)

    # thin haze in a box around the street (a world volume would fog the sky to black)
    hz = bpy.data.materials.new("haze")
    hz.use_nodes = True
    hn = hz.node_tree
    hn.nodes.clear()
    vs = hn.nodes.new("ShaderNodeVolumeScatter")
    vs.inputs["Density"].default_value = 0.0013
    vs.inputs["Anisotropy"].default_value = 0.6
    ho = hn.nodes.new("ShaderNodeOutputMaterial")
    hn.links.new(vs.outputs[0], ho.inputs["Volume"])
    bm = bmesh.new()
    ctr = at(S0 + 10, 0)[0]
    bmesh.ops.create_cube(bm, size=1.0)
    me = bpy.data.meshes.new("haze")
    bm.to_mesh(me)
    bm.free()
    me.materials.append(hz)
    hob = bpy.data.objects.new("Haze", me)
    hob.location = (ctr.x, ctr.y, 25)
    hob.scale = (230, 60, 50)
    hob.rotation_euler = Euler((0, 0, math.atan2(tan.y, tan.x)))
    hob.visible_shadow = False
    sc.collection.objects.link(hob)

    # overlay for the aerial shot: the planned path and the rover's clearance ring
    glow = city.pbr("path_glow", (0.1, 0.8, 1.0), emission=(0.1, 0.85, 1.0, 5.0))
    bm = bmesh.new()
    pts = [at(S0 + d, 0.9 * math.sin(d / 9.0))[0] for d in np.arange(-8, 42, 0.5)]
    for i in range(0, len(pts) - 1, 2):
        a, b = pts[i], pts[i + 1]
        t = (b - a).normalized()
        n = Vector((-t.y, t.x, 0)) * 0.11
        v = [bm.verts.new((a - n).to_tuple()), bm.verts.new((b - n).to_tuple()),
             bm.verts.new((b + n).to_tuple()), bm.verts.new((a + n).to_tuple())]
        for q in v:
            q.co.z = CURB + 0.02
        bm.faces.new(v)
    me = bpy.data.meshes.new("path")
    bm.to_mesh(me)
    bm.free()
    me.materials.append(glow)
    path_ob = bpy.data.objects.new("PlannedPath", me)
    sc.collection.objects.link(path_ob)
    bm = bmesh.new()
    for k in range(48):
        a0, a1 = 2 * math.pi * k / 48, 2 * math.pi * (k + 0.6) / 48
        v = [bm.verts.new((math.cos(a) * r + rover_pos.x, math.sin(a) * r + rover_pos.y, CURB + 0.02))
             for a, r in ((a0, 1.15), (a1, 1.15), (a1, 1.25), (a0, 1.25))]
        bm.faces.new(v)
    me = bpy.data.meshes.new("ring")
    bm.to_mesh(me)
    bm.free()
    me.materials.append(glow)
    ring_ob = bpy.data.objects.new("ClearanceRing", me)
    sc.collection.objects.link(ring_ob)
    overlay = [path_ob, ring_ob]

    # camera and render settings
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = args.samples
    sc.cycles.use_denoising = True
    sc.cycles.max_bounces = 6
    sc.cycles.use_adaptive_sampling = True
    sc.view_settings.view_transform = "AgX"
    sc.view_settings.look = "AgX - Punchy"
    sc.view_settings.exposure = 0.45
    sc.render.resolution_x, sc.render.resolution_y = map(int, args.res.split("x"))
    sc.render.film_transparent = False
    return dict(overlay=overlay, sc=sc, pivot=pivot, parts=parts, at=at, S0=S0, tan=tan, nrm=nrm, ml=ml,
                rover_pos=rover_pos, footprint=footprint, mall=mall)


def hero_shots(ctx):
    """Camera setups relative to the rover. Rover frame: +X forward (up the mall), +Y left."""
    return {
        # name: (rover-frame camera position, look-at in rover frame, focal mm, f-stop, note)
        "A_rear34": ((-3.3, 1.3, 0.66), (2.2, 0.0, 0.5), 35, 2.0,
                     "low 3/4 from behind, sun at the camera's back, crowd ahead"),
        "B_front34": ((3.4, -1.9, 0.5), (0.0, 0.0, 0.34), 50, 1.8,
                      "low front 3/4, sun behind the rover: rim light"),
        "C_side": ((0.4, 4.2, 0.62), (0.0, 0.0, 0.42), 50, 2.0,
                   "profile, people crossing behind"),
        "D_rovereye": ((0.45, 0.0, 0.62), (14.0, 1.0, 1.4), 24, 5.6,
                       "what the stereo pod sees: the crowd ahead"),
        "E_aerial": ((-4.6, 3.4, 5.4), (1.2, 0.0, 0.3), 30, 5.0,
                     "high 3/4, the rover threading through the crowd"),
    }


def aim(cam, loc, target):
    cam.location = loc
    cam.rotation_euler = (target - loc).to_track_quat("-Z", "Y").to_euler()


def render_shots(ctx, wanted, outdir):
    sc = ctx["sc"]
    pivot = ctx["pivot"]
    cam_d = bpy.data.cameras.new("cam")
    cam = bpy.data.objects.new("cam", cam_d)
    sc.collection.objects.link(cam)
    sc.camera = cam
    cam_d.sensor_width = 36
    cam_d.clip_start, cam_d.clip_end = 0.05, 2000
    M = pivot.matrix_world.copy()
    focus = bpy.data.objects.new("focus", None)
    sc.collection.objects.link(focus)
    for name, (cpos, look, mm, fstop, note) in hero_shots(ctx).items():
        if wanted and name[0] not in wanted:
            continue
        for o in ctx["overlay"]:
            o.hide_render = not name.startswith("E_")
        loc, tgt = M @ Vector(cpos), M @ Vector(look)
        for o in sc.objects:
            if o.type == "MESH" and (o.matrix_world.translation - Vector((loc.x, loc.y, o.matrix_world.translation.z))).length < 1.4 and o.name.split("_")[0] in ("person", "treeA", "lamp"):
                print("  NEAR CAMERA", name, o.name, o.location[:])
        aim(cam, loc, tgt)
        cam_d.lens = mm
        cam_d.dof.use_dof = True
        cam_d.dof.aperture_fstop = fstop
        focus.location = M @ Vector((0, 0, 0.35))
        cam_d.dof.focus_object = focus
        if name.startswith("D_"):      # rover-eye: everything sharp-ish, focus far
            focus.location = M @ Vector((8, 0.5, 1.0))
        sc.render.filepath = str(Path(outdir) / f"{name}.png")
        bpy.ops.render.render(write_still=True)
        if name.startswith("D_"):
            export_boxes(sc, cam, Path(outdir) / f"{name}_boxes.json")
        print("rendered", name, "-", note)


def export_boxes(sc, cam, path):
    """Screen-space boxes of every person the camera can see (ray-checked), for the overlay."""
    from bpy_extras.object_utils import world_to_camera_view
    dg = bpy.context.evaluated_depsgraph_get()
    out = []
    for o in sc.objects:
        if not o.name.startswith("person_"):
            continue
        pts = [o.matrix_world @ Vector(c) for c in o.bound_box]
        uv = [world_to_camera_view(sc, cam, p) for p in pts]
        if any(v.z <= 0 for v in uv):
            continue
        x0, x1 = min(v.x for v in uv), max(v.x for v in uv)
        y0, y1 = min(v.y for v in uv), max(v.y for v in uv)
        if x1 < 0 or x0 > 1 or y1 < 0 or y0 > 1:
            continue
        vis = 0
        for h in (0.5, 1.0, 1.4, 1.62):          # head, chest, hips, knees
            tgt = o.location + Vector((0, 0, h))
            d = tgt - cam.location
            hit, loc, _n, _i, ob, _m = sc.ray_cast(dg, cam.location, d.normalized(), distance=d.length + 0.5)
            vis += 1 if (hit and ob == o) else 0
        if vis >= 2:
            out.append({"box": [max(x0, 0), 1 - min(y1, 1), min(x1, 1), 1 - max(y0, 0)],
                        "dist": round((o.location - cam.location).length, 1)})
    path.write_text(json.dumps(out))
    print("boxes", len(out))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shots", default="")
    ap.add_argument("--res", default="1920x1080")
    ap.add_argument("--samples", type=int, default=128)
    ap.add_argument("--out", default=str(ROOT / "renders"))
    ap.add_argument("--s0", default="172")
    ap.add_argument("--people", type=int, default=105)
    ap.add_argument("--facing", default="90")
    ap.add_argument("--save-blend", default="")
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    args = ap.parse_args(argv)
    Path(args.out).mkdir(parents=True, exist_ok=True)
    ctx = build(args)
    if args.save_blend:
        bpy.ops.wm.save_as_mainfile(filepath=args.save_blend)
    render_shots(ctx, set(args.shots.split(",")) - {""}, args.out)


if __name__ == "__main__":
    main()
