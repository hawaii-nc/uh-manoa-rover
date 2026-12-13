"""Render a building the way a person, or the rover's camera, would see it.

Runs inside Blender's Python. Imports one or more of the twin's GLBs, puts a Hawai`i
sun and sky over them, and renders from wherever you ask - including from 1.1 m above
the ground, which is where this rover's camera sits and therefore the only view that
settles whether a facade actually reads as built.

    <python-with-bpy> -I preview.py out.png --glb a.glb b.glb
        [--eye X Y Z] [--look X Y Z]        a camera placed by hand
        [--orbit AZ EL DIST]                or swung round what was imported
        [--lens MM] [--samples N] [--res W H] [--sun AZ EL]
"""

from __future__ import annotations

import math
import os
import sys

# isort: off
# bmesh and mathutils only exist once bpy has loaded.
try:
    import bpy
    import mathutils
except ImportError:                     # pragma: no cover - only runs inside Blender
    bpy = mathutils = None
# isort: on

# Honolulu in late morning: the sun is high and a little east of south.
SUN_AZ_DEG = 200.0
SUN_EL_DEG = 62.0


def sky(strength: float = 0.32, sun_el: float = SUN_EL_DEG) -> None:
    scene = bpy.context.scene
    world = bpy.data.worlds.new("sky")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    bg = nt.nodes.new("ShaderNodeBackground")
    out = nt.nodes.new("ShaderNodeOutputWorld")
    tex = nt.nodes.new("ShaderNodeTexSky")
    kinds = [i.identifier for i in tex.bl_rna.properties["sky_type"].enum_items]
    for want in ("MULTIPLE_SCATTERING", "SINGLE_SCATTERING", "NISHITA", "HOSEK_WILKIE"):
        if want in kinds:
            tex.sky_type = want
            break
    if hasattr(tex, "sun_disc"):
        tex.sun_disc = False
    if hasattr(tex, "sun_elevation"):
        tex.sun_elevation = math.radians(sun_el)
    nt.links.new(tex.outputs["Color"], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = strength
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])


def sun(az: float = SUN_AZ_DEG, el: float = SUN_EL_DEG, energy: float = 4.5) -> None:
    light = bpy.data.lights.new("sun", "SUN")
    light.energy = energy
    light.angle = math.radians(1.5)
    obj = bpy.data.objects.new("sun", light)
    bpy.context.scene.collection.objects.link(obj)
    obj.rotation_euler = (math.radians(90 - el), 0, math.radians(az))


def ground(z: float, centre=(0.0, 0.0), span: float = 400.0) -> None:
    """A matte plane under the model, for the preview only.

    Without it a building floats in an empty sky: it casts no shadow, and its glazing
    mirrors nothing, so every pane reads as flat grey. This is scenery for judging the
    facade, not site data - the real ground comes from the land cover in `ground.py`.

    It goes under whatever was loaded, not under the site origin. Every building is
    written relative to one origin for the whole campus, so a building half a kilometre
    from it would otherwise be rendered over a void.
    """
    bpy.ops.mesh.primitive_plane_add(size=span, location=(centre[0], centre[1], z))
    obj = bpy.context.active_object
    obj.name = "preview_ground"
    mat = bpy.data.materials.new("preview_ground")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (0.19, 0.20, 0.16, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.92
    obj.data.materials.append(mat)


def scene_bounds():
    lo = mathutils.Vector((1e18,) * 3)
    hi = mathutils.Vector((-1e18,) * 3)
    for obj in bpy.data.objects:
        if obj.type != "MESH":
            continue
        for corner in obj.bound_box:
            w = obj.matrix_world @ mathutils.Vector(corner)
            lo = mathutils.Vector(map(min, lo, w))
            hi = mathutils.Vector(map(max, hi, w))
    return lo, hi


def camera(eye, look, lens: float = 35.0):
    data = bpy.data.cameras.new("cam")
    data.lens = lens
    data.clip_start = 0.05
    data.clip_end = 20000
    obj = bpy.data.objects.new("cam", data)
    bpy.context.scene.collection.objects.link(obj)
    bpy.context.scene.camera = obj
    eye = mathutils.Vector(eye)
    obj.location = eye
    obj.rotation_euler = (mathutils.Vector(look) - eye).to_track_quat("-Z", "Y").to_euler()
    return obj


def render(out_png: str, glbs, eye=None, look=None, orbit=None, lens: float = 35.0,
           samples: int = 24, res=(1400, 900), sun_at=(SUN_AZ_DEG, SUN_EL_DEG),
           ground_z: float | None = None) -> str:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    for path in glbs:
        bpy.ops.import_scene.gltf(filepath=os.path.abspath(path))
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.samples = samples
    scene.cycles.use_denoising = True
    scene.render.threads_mode = "AUTO"
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.exposure = 0.25
    sky(sun_el=sun_at[1])
    sun(*sun_at)
    # the buildings' own bounds, taken before the ground plane joins the scene: it is
    # wider than they are, and an orbit framed on it would leave the building a speck
    lo, hi = scene_bounds()
    # grade if the caller knows it; the model's own base otherwise, which sits a little
    # under grade because the walls are carried below it to meet sloping ground
    ground(float(lo.z) + 0.02 if ground_z is None else float(ground_z),
           centre=(float(lo.x + hi.x) / 2, float(lo.y + hi.y) / 2),
           span=max(400.0, 3.0 * float(max(hi.x - lo.x, hi.y - lo.y))))

    if eye is None:
        centre = (lo + hi) / 2
        centre.z = lo.z + (hi.z - lo.z) * 0.35
        az, el, dist = orbit or (210.0, 22.0, max((hi - lo).length, 40.0) * 1.1)
        a, e = math.radians(az), math.radians(el)
        eye = centre + mathutils.Vector((math.sin(a) * math.cos(e),
                                         math.cos(a) * math.cos(e),
                                         math.sin(e))) * dist
        look = centre
    camera(eye, look if look is not None else (0, 0, 0), lens)
    scene.render.resolution_x, scene.render.resolution_y = int(res[0]), int(res[1])
    scene.render.filepath = os.path.abspath(out_png)
    bpy.ops.render.render(write_still=True)
    return out_png


def main(argv) -> None:          # pragma: no cover - only runs inside Blender
    args = argv[argv.index("--") + 1:] if "--" in argv else argv[1:]
    out_png = args[0]

    def grab(flag, n, cast=float):
        if flag not in args:
            return None
        i = args.index(flag)
        return [cast(v) for v in args[i + 1:i + 1 + n]]

    glbs = []
    if "--glb" in args:
        for a in args[args.index("--glb") + 1:]:
            if a.startswith("--"):
                break
            glbs.append(a)
    lens = (grab("--lens", 1) or [35.0])[0]
    samples = int((grab("--samples", 1) or [24])[0])
    res = grab("--res", 2) or [1400, 900]
    render(out_png, glbs, eye=grab("--eye", 3), look=grab("--look", 3),
           orbit=grab("--orbit", 3), lens=lens, samples=samples, res=res,
           sun_at=grab("--sun", 2) or (SUN_AZ_DEG, SUN_EL_DEG),
           ground_z=(grab("--ground", 1) or [None])[0])
    print("TWIN_PREVIEW " + out_png)


if __name__ == "__main__":       # pragma: no cover - only runs inside Blender
    main(sys.argv)
