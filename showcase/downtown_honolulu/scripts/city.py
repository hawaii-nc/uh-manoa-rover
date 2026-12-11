"""Downtown Honolulu scene for Blender: streets, pavement, buildings from the Overture data.

Everything here is built from data/buildings.json and data/segments.json (Overture Maps,
fetched by fetch_map.py). Unknown things are marked as such:
  * building height: Overture's `height` where it has one, otherwise a stand-in 12-38 m
    (seeded by building index, recorded in scene_notes.json). Not a survey.
  * building colours, shop fronts, street trees and lamps are decorative; no source maps them.
Local frame: metres, origin ORIGIN (UTM 04N), +Z up, pavement at Z = CURB.
"""
import json
import math
import random
from pathlib import Path

import bpy
import bmesh
from mathutils import Vector, geometry
from shapely.geometry import LineString, MultiPolygon, Polygon, box
from shapely.geometry.polygon import orient
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parent.parent
CURB = 0.15
ROAD_W = {"primary": 13.0, "secondary": 10.5, "tertiary": 8.5, "residential": 7.0,
          "unclassified": 6.5, "service": 4.5, "unknown": 5.0}
HERO_STREET = "Fort Street Mall"


def load_data():
    segs = json.load(open(ROOT / "data/segments.json"))
    blds = json.load(open(ROOT / "data/buildings.json"))
    mall = [s for s in segs if s["name"] == HERO_STREET and s["class"] == "pedestrian"]
    mall.sort(key=lambda s: -len(s["coords"]))
    c = mall[0]["coords"]
    mid = LineString(c).interpolate(0.5, normalized=True)
    origin = (round(mid.x), round(mid.y))
    ox, oy = origin
    for s in segs:
        s["coords"] = [(x - ox, y - oy) for x, y in s["coords"]]
    for b in blds:
        b["rings"] = [[(x - ox, y - oy) for x, y in r] for r in b["rings"]]
    return segs, blds, origin


# ---------------------------------------------------------------- materials
def _img(path, colorspace="sRGB"):
    im = bpy.data.images.load(str(path), check_existing=True)
    im.colorspace_settings.name = colorspace
    return im


def pbr(name, color=(0.5, 0.5, 0.5), rough=0.6, metal=0.0, tex=None, scale=0.25, tint=None,
        spec=0.5, emission=None, coat=0.0):
    m = bpy.data.materials.get(name)
    if m:
        return m
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    b = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(b.outputs[0], out.inputs[0])
    b.inputs["Base Color"].default_value = (*color, 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    b.inputs["Specular IOR Level"].default_value = spec
    if coat:
        b.inputs["Coat Weight"].default_value = coat
    if emission:
        b.inputs["Emission Color"].default_value = (*emission[:3], 1)
        b.inputs["Emission Strength"].default_value = emission[3]
    if tex:
        tc = nt.nodes.new("ShaderNodeTexCoord")
        mp = nt.nodes.new("ShaderNodeMapping")
        mp.inputs["Scale"].default_value = (scale, scale, scale)
        nt.links.new(tc.outputs["Object"], mp.inputs[0])
        d = nt.nodes.new("ShaderNodeTexImage")
        d.image = _img(ROOT / f"assets/textures/{tex}_diff_2k.jpg")
        d.projection, d.projection_blend = "BOX", 0.25
        nt.links.new(mp.outputs[0], d.inputs[0])
        col = d.outputs[0]
        if tint:  # darken / tint the photo so it sits in the scene
            mix = nt.nodes.new("ShaderNodeMix")
            mix.data_type = "RGBA"
            mix.blend_type = "MULTIPLY"
            mix.inputs[0].default_value = 1.0
            mix.inputs[7].default_value = (*tint, 1)
            nt.links.new(col, mix.inputs[6])
            col = mix.outputs[2]
        nt.links.new(col, b.inputs["Base Color"])
        r = nt.nodes.new("ShaderNodeTexImage")
        r.image = _img(ROOT / f"assets/textures/{tex}_rough_2k.jpg", "Non-Color")
        r.projection, r.projection_blend = "BOX", 0.25
        nt.links.new(mp.outputs[0], r.inputs[0])
        nt.links.new(r.outputs[0], b.inputs["Roughness"])
        n = nt.nodes.new("ShaderNodeTexImage")
        n.image = _img(ROOT / f"assets/textures/{tex}_nor_2k.jpg", "Non-Color")
        n.projection, n.projection_blend = "BOX", 0.25
        nt.links.new(mp.outputs[0], n.inputs[0])
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nm.inputs["Strength"].default_value = 0.8
        nt.links.new(n.outputs[0], nm.inputs["Color"])
        nt.links.new(nm.outputs[0], b.inputs["Normal"])
    return m


def glass(name="glass", color=(0.05, 0.08, 0.1), rough=0.05):
    m = bpy.data.materials.get(name)
    if m:
        return m
    # a dark, mirror-ish pane: cheaper than true transmission and reads right from the street
    return pbr(name, color, rough=rough, metal=0.0, spec=1.0, coat=1.0)


# ---------------------------------------------------------------- mesh helpers
def _polys(g):
    if g.is_empty:
        return []
    if isinstance(g, Polygon):
        return [g]
    if isinstance(g, MultiPolygon):
        return list(g.geoms)
    return [p for x in getattr(g, "geoms", []) for p in _polys(x)]


def _ring(r):
    pts = list(r.coords)[:-1]
    return [Vector((x, y, 0)) for x, y in pts]


def add_poly(bm, poly, z_top, z_bot=None, mat_top=0, mat_side=0, cap=True):
    """Add polygon (with holes) to bmesh as a flat cap at z_top plus optional walls to z_bot."""
    poly = orient(poly, 1.0)
    if poly.area < 0.05:
        return
    rings = [_ring(poly.exterior)] + [_ring(i) for i in poly.interiors]
    flat = [v for r in rings for v in r]
    try:
        tris = geometry.tessellate_polygon(rings)
    except Exception:
        return
    vs = [bm.verts.new((v.x, v.y, z_top)) for v in flat]
    for t in (tris if cap else []):
        try:
            f = bm.faces.new([vs[i] for i in t])
        except ValueError:
            continue
        if f.normal.z < 0:
            f.normal_flip()
        f.material_index = mat_top
    if z_bot is not None:
        for r in rings:
            n = len(r)
            for i in range(n):
                a, b = r[i], r[(i + 1) % n]
                if (a - b).length < 1e-3:
                    continue
                q = [bm.verts.new((a.x, a.y, z_bot)), bm.verts.new((b.x, b.y, z_bot)),
                     bm.verts.new((b.x, b.y, z_top)), bm.verts.new((a.x, a.y, z_top))]
                try:
                    f = bm.faces.new(q)
                    f.material_index = mat_side
                except ValueError:
                    pass


def new_obj(name, bm, mats, parent=None):
    me = bpy.data.meshes.new(name)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-4)
    bm.to_mesh(me)
    bm.free()
    for m in mats:
        me.materials.append(m)
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.children["City"].objects.link(ob)
    return ob


# ---------------------------------------------------------------- the city
def build_city(segs, blds):
    notes = {"building_height_source": {}, "decorative": ["building colours", "shop fronts",
             "street trees", "lamp posts"], "data": "Overture Maps (buildings, transportation)"}
    coll = bpy.data.collections.new("City")
    bpy.context.scene.collection.children.link(coll)
    rnd = random.Random(7)

    # --- roads
    road_geoms = []
    for s in segs:
        cls = s["class"]
        if cls in ROAD_W and len(s["coords"]) > 1:
            road_geoms.append(LineString(s["coords"]).buffer(ROAD_W[cls] / 2, cap_style=2,
                                                             join_style=1))
    roads = unary_union(road_geoms)
    mall_lines = [LineString(s["coords"]) for s in segs
                  if s["class"] == "pedestrian" and s["name"] in (HERO_STREET, "Union Mall")]
    ped = [LineString(s["coords"]) for s in segs if s["class"] == "pedestrian"]
    mall = unary_union([m.buffer(8.0, cap_style=2) for m in ped]).difference(roads)
    area = box(-420, -380, 420, 380)

    asphalt = pbr("asphalt", (0.2, 0.2, 0.2), tex="asphalt_02", scale=0.22, tint=(0.8, 0.8, 0.82))
    paving = pbr("paving", (0.5, 0.5, 0.48), tex="concrete_pavement_02", scale=0.3,
                 tint=(0.95, 0.9, 0.82))
    plaza = pbr("plaza", (0.5, 0.45, 0.4), tex="concrete_pavement_02", scale=0.16,
                tint=(0.9, 0.78, 0.66))
    curbm = pbr("curb", (0.55, 0.55, 0.53), rough=0.8)

    bm = bmesh.new()
    for p in _polys(roads.intersection(area)):
        add_poly(bm, p, 0.0, -0.3, 0, 0)
    new_obj("Roads", bm, [asphalt])

    bm = bmesh.new()
    slab = area.difference(roads).difference(mall)
    for p in _polys(slab):
        add_poly(bm, p, CURB, 0.0, 0, 1)
    new_obj("Pavement", bm, [paving, curbm])
    bm = bmesh.new()
    for p in _polys(mall.intersection(area)):
        add_poly(bm, p, CURB, 0.0, 0, 1)
    new_obj("Mall", bm, [plaza, curbm])

    # --- road paint
    paint = pbr("paint_white", (0.9, 0.9, 0.88), rough=0.5)
    yellow = pbr("paint_yellow", (0.85, 0.65, 0.12), rough=0.5)
    bm = bmesh.new()
    bm_y = bmesh.new()
    for s in segs:
        c = s["coords"]
        ls = LineString(c)
        if s["subclass"] == "crosswalk" and ls.length > 3:
            d = Vector((c[-1][0] - c[0][0], c[-1][1] - c[0][1], 0)).normalized()
            n = Vector((-d.y, d.x, 0))
            m = Vector(((c[0][0] + c[-1][0]) / 2, (c[0][1] + c[-1][1]) / 2, 0))
            t = -1.5
            while t <= 1.5:
                a = m + n * t - d * ls.length * 0.5
                b = m + n * t + d * ls.length * 0.5
                bar = LineString([(a.x, a.y), (b.x, b.y)]).buffer(0.22, cap_style=2)
                for p in _polys(bar.intersection(roads)):
                    add_poly(bm, p, 0.004)
                t += 0.62
        elif s["class"] in ("primary", "secondary", "tertiary") and ls.length > 25:
            dist, L = 8.0, ls.length
            while dist < L - 14:
                seg = LineString([ls.interpolate(dist), ls.interpolate(min(dist + 3, L))])
                for p in _polys(seg.buffer(0.07, cap_style=2).intersection(roads)):
                    add_poly(bm_y if s["class"] != "tertiary" else bm, p, 0.004)
                dist += 9.0
    new_obj("Paint_White", bm, [paint])
    new_obj("Paint_Yellow", bm_y, [yellow])

    # --- buildings
    palette = [(0.78, 0.72, 0.62), (0.72, 0.62, 0.52), (0.62, 0.62, 0.6), (0.82, 0.8, 0.74),
               (0.7, 0.55, 0.45), (0.6, 0.64, 0.66), (0.84, 0.74, 0.68), (0.5, 0.52, 0.55)]
    wall_mats = [pbr(f"wall{i}", c, rough=0.85, tex="concrete_pavement_02", scale=0.11,
                     tint=tuple(min(1.0, v * 1.6) for v in c)) for i, c in enumerate(palette)]
    roof = pbr("roof", (0.18, 0.18, 0.18), rough=0.9)
    win = glass("window")
    shop = glass("shopfront", (0.04, 0.05, 0.06), 0.1)
    bm_w = [bmesh.new() for _ in wall_mats]
    bm_roof, bm_win, bm_shop = bmesh.new(), bmesh.new(), bmesh.new()
    foot = []
    for i, b in enumerate(blds):
        ext, *holes = b["rings"]
        try:
            poly = Polygon(ext, holes)
            if not poly.is_valid:
                poly = poly.buffer(0)
        except Exception:
            continue
        for sub in _polys(poly):
            if sub.area < 15:
                continue
            h = b["height"]
            if not h:
                h = rnd.uniform(12, 38)
                notes["building_height_source"][str(i)] = "stand-in"
            foot.append((sub, h))
            k = i % len(wall_mats)
            add_poly(bm_roof, sub, h)
            # walls
            sub = orient(sub, 1.0)
            add_poly(bm_w[k], sub.buffer(0), h, 0.0, mat_top=0, mat_side=0, cap=False)
            # windows and ground-floor shop fronts on every long-enough wall
            floors = max(1, int(h // 3.6))
            ring = list(sub.exterior.coords)
            for j in range(len(ring) - 1):
                a = Vector((*ring[j], 0))
                bb = Vector((*ring[j + 1], 0))
                L = (bb - a).length
                if L < 4:
                    continue
                dd = (bb - a) / L
                nn = Vector((dd.y, -dd.x, 0))  # outward for CCW
                bays = int(L // 3.2)
                bw = L / max(bays, 1)
                for bay in range(bays):
                    u0 = a + dd * (bay * bw + bw * 0.2)
                    u1 = a + dd * (bay * bw + bw * 0.8)
                    for fl in range(floors):
                        z0 = fl * 3.6 + (0.5 if fl == 0 else 1.0)
                        z1 = z0 + (2.8 if fl == 0 else 1.7)
                        if z1 > h - 0.3:
                            break
                        tgt = bm_shop if fl == 0 else bm_win
                        off = nn * 0.04
                        vv = [tgt.verts.new(u0 + off + Vector((0, 0, z0))),
                              tgt.verts.new(u1 + off + Vector((0, 0, z0))),
                              tgt.verts.new(u1 + off + Vector((0, 0, z1))),
                              tgt.verts.new(u0 + off + Vector((0, 0, z1)))]
                        try:
                            tgt.faces.new(vv)
                        except ValueError:
                            pass
    for k, bmk in enumerate(bm_w):
        new_obj(f"Walls{k}", bmk, [wall_mats[k]])
    new_obj("Roofs", bm_roof, [roof])
    new_obj("Windows", bm_win, [win])
    new_obj("Shopfronts", bm_shop, [shop])
    (ROOT / "scene_notes.json").write_text(json.dumps(notes, indent=1))
    return {"roads": roads, "mall": mall, "foot": foot, "area": area}
