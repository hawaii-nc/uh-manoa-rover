"""Pack the v4 STLs into one GLB (meters, Y up, robot left = -Z) for the three.js viewer, and print the spec numbers."""
import base64, json, math, os, collections
import numpy as np
import trimesh

HERE = os.path.dirname(os.path.abspath(__file__))
d = json.load(open(os.path.join(HERE, "out", "parts.json")))
scene = trimesh.Scene()
T = np.array([[1, 0, 0, 0], [0, 0, 1, 0], [0, -1, 0, 0], [0, 0, 0, 1]], float)
T[:3, :3] *= 0.001
for p in d["parts"]:
    m = trimesh.load(os.path.join(HERE, "out", "stl", p["name"] + ".stl"))
    if len(m.faces) > 6000:
        try:
            m = m.simplify_quadric_decimation(face_count=6000)
        except Exception:
            pass
    m.apply_transform(T)
    r, g, b, a = p["rgba"]
    mat = trimesh.visual.material.PBRMaterial(name=p["name"], baseColorFactor=[r, g, b, a],
                                              metallicFactor=0.6 if p["group"] == "frame" else 0.05,
                                              roughnessFactor=0.45 if p["group"] == "frame" else 0.7)
    m.visual = trimesh.visual.TextureVisuals(material=mat)
    scene.add_geometry(m, node_name=p["name"], geom_name=p["name"])
glb = scene.export(file_type="glb")
open(os.path.join(HERE, "web", "rover_v4.glb"), "wb").write(glb)
json.dump({"data": base64.b64encode(glb).decode()}, open(os.path.join(HERE, "web", "rover-model.json"), "w"))
print(f"glb {len(glb)/1e6:.1f} MB")

P = d["parts"]
tot = sum(p["mass_kg"] for p in P)
cg = [sum(p["mass_kg"] * p["cg_mm"][k] for p in P) / tot for k in range(3)]
wx = max(c[0] for c in d["wheel_contact"]); cx = -wx
print(f"mass {tot:.2f} kg = {tot*2.2046:.1f} lb; CG x {cg[0]:.0f} mm ({cg[0]/25.4:.1f} in) z {cg[2]:.0f} mm ({cg[2]/25.4:.1f} in); on the front axle {(cg[0]-cx)/(wx-cx)*100:.0f}%")
xs = [p["bbox_mm"][0] for p in P] + [p["bbox_mm"][3] for p in P]; ys = [p["bbox_mm"][1] for p in P] + [p["bbox_mm"][4] for p in P]
zs = max(p["bbox_mm"][5] for p in P)
print(f"footprint {max(xs)-min(xs):.0f} x {max(ys)-min(ys):.0f} mm, top {zs:.0f} mm")
G = collections.OrderedDict()
def grp(p):
    n = p["name"]
    if p["group"] == "cargo" or n.startswith(("deck_beam", "rear_bridge")): return "Cargo bin and deck"
    if p["kind"] == "sheet": return "Plastic sheet body"
    if n.startswith(("hood_cap", "former", "hood_former", "wall_clip", "hinge", "hood_hinge", "fender", "hood_splice", "hood_vent", "tub_intake", "tub_exhaust", "tub_splice", "inlet_", "fan_plate")): return "Printed corners, clips, hinges, fenders"
    if p["group"] == "steering": return "Steering: servos, knuckles, front axle"
    if p["group"] == "drive": return "Rear suspension and hub motors"
    if p["group"] == "frame": return "Aluminum ladder frame"
    if p["group"] in ("electronics", "compute", "power") or n.startswith("gland"): return "Electronics, battery, charger, phone"
    if p["group"] in ("cameras", "nav"): return "Webcams, pods, GPS"
    return "Bumper, e-stop, latches"
for p in P:
    G[grp(p)] = G.get(grp(p), 0) + p["mass_kg"]
for k, v in sorted(G.items(), key=lambda x: -x[1]):
    print(f"  {k:40s} {v:.2f}")
prints = [p for p in P if p.get("print_file")]
print(f"print files {len(prints)}, prints with copies {sum(p['print_qty'] for p in prints)}, printed kg {sum(p['mass_kg'] for p in P if p['kind']=='printed'):.2f}")
