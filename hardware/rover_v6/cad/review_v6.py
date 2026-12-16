"""The design-review page: the rover as a GLB and a three.js viewer (tour, parts list, lid, cut, measure, checks).

    python cad/review_v6.py            # writes $ROVER_V6_WORK/out/review/
    cd ~/rover_v6_work/out/review && python -m http.server 8000     # then open http://localhost:8000
    python cad/review_v6.py --embed    # the model as .gltf.json instead, for hosts that do not serve .glb
    python cad/turntable_v6.py         # then the turntable frames (spin/*.jpg), for viewers without WebGL

The GLB keeps the model's frame (mm, z up); every node is named after its part and carries its group, whether it is
printed, and whether it is new in v6. The page's parts list (bom_v6.py) says where each part comes from, and the
renders in ../images stand in for the 3D view where a browser has no WebGL.
"""
import argparse
import json
import os
import shutil
import struct
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
WORK = os.environ.get("ROVER_V6_WORK", os.path.expanduser("~/rover_v6_work"))
sys.path.insert(0, HERE)


def srgb_to_linear(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def write_glb(parts, meta, path, tol=0.35):
    """parts: name -> shape. One mesh per part, one material per colour."""
    bins, views, accessors, meshes, nodes, mats, matidx = [], [], [], [], [], [], {}
    off = 0

    def add(data, target):
        nonlocal off
        b = data.tobytes()
        pad = (-len(b)) % 4
        views.append({"buffer": 0, "byteOffset": off, "byteLength": len(b), "target": target})
        bins.append(b + b"\0" * pad)
        off += len(b) + pad
        return len(views) - 1

    for name, shp in parts.items():
        m = meta[name]
        verts, tris = shp.tessellate(tol, 0.35)
        if not tris:
            continue
        v = np.array([(p.X, p.Y, p.Z) for p in verts], dtype=np.float32)
        t = np.array(tris, dtype=np.uint32).reshape(-1)
        it = np.uint16 if len(v) < 65536 else np.uint32
        pv = add(v, 34962)
        accessors.append({"bufferView": pv, "componentType": 5126, "count": len(v), "type": "VEC3",
                          "min": v.min(0).tolist(), "max": v.max(0).tolist()})
        iv = add(t.astype(it), 34963)
        accessors.append({"bufferView": iv, "componentType": 5123 if it is np.uint16 else 5125, "count": len(t),
                          "type": "SCALAR"})
        tote = name.startswith("tote_")
        key = (m["color"], tote)
        if key not in matidx:
            h = m["color"].lstrip("#")
            rgb = [srgb_to_linear(int(h[i:i + 2], 16) / 255) for i in (0, 2, 4)]
            mat = {"name": f"{m['color']}{' clear' if tote else ''}",
                   "pbrMetallicRoughness": {"baseColorFactor": rgb + [0.25 if tote else 1.0], "metallicFactor": 0.05,
                                            "roughnessFactor": 0.7}, "doubleSided": True}
            if tote:
                mat["alphaMode"] = "BLEND"
            matidx[key] = len(mats)
            mats.append(mat)
        meshes.append({"name": name, "primitives": [{"attributes": {"POSITION": len(accessors) - 2},
                                                     "indices": len(accessors) - 1, "material": matidx[key]}]})
        nodes.append({"name": name, "mesh": len(meshes) - 1,
                      "extras": {"group": m["group"], "printed": m["printed"], "new_in_v6": m["new_in_v6"],
                                 "size_mm": [round(m["max"][i] - m["min"][i], 1) for i in range(3)]}})
    gltf = {"asset": {"version": "2.0", "generator": "campus rover review_v6.py"},
            "extras": {"units": "mm", "up": "z", "frame": "x forward, y left, z up, ground z = 0"},
            "scene": 0, "scenes": [{"nodes": list(range(len(nodes)))}], "nodes": nodes, "meshes": meshes,
            "materials": mats, "accessors": accessors, "bufferViews": views,
            "buffers": [{"byteLength": off}]}
    js = json.dumps(gltf, separators=(",", ":")).encode()
    js += b" " * ((-len(js)) % 4)
    blob = b"".join(bins)
    with open(path, "wb") as f:
        f.write(struct.pack("<III", 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(blob)))
        f.write(struct.pack("<II", len(js), 0x4E4F534A) + js)
        f.write(struct.pack("<II", len(blob), 0x004E4942) + blob)
    return len(nodes), os.path.getsize(path)


def glb_to_gltf_json(glb, path):
    """The same model as a .gltf JSON with the buffer embedded (for hosts that serve only text types)."""
    import base64
    data = open(glb, "rb").read()
    jlen = struct.unpack_from("<I", data, 12)[0]
    gltf = json.loads(data[20:20 + jlen])
    blen = struct.unpack_from("<I", data, 20 + jlen)[0]
    blob = data[28 + jlen:28 + jlen + blen]
    gltf["buffers"][0]["uri"] = "data:application/octet-stream;base64," + base64.b64encode(blob).decode()
    with open(path, "w") as f:
        json.dump(gltf, f, separators=(",", ":"))
    return os.path.getsize(path)


def cameras():
    """Camera positions and aims for the viewer's view cones (from design_v6)."""
    import design_v6 as D
    out = []
    for side, nm in ((1, "D435i left"), (-1, "D435i right")):
        o = D.corner_origin(side)
        out.append({"name": nm, "at": [o.X, o.Y, o.Z], "yaw": side * D.CORNER_YAW, "tilt": D.CORNER_TILT,
                    "hfov": D.DEPTH_HFOV, "vfov": D.DEPTH_VFOV, "kind": "depth"})
    for end, nm in ((1, "D435i front"), (-1, "D435i rear")):
        o = D.end_origin(end)
        out.append({"name": nm, "at": [o.X, o.Y, o.Z], "yaw": D.end_yaw(end), "tilt": D.END_TILT,
                    "hfov": D.DEPTH_HFOV, "vfov": D.DEPTH_VFOV, "kind": "depth"})
    return out


IMAGES = [  # (file in ../images, caption): shown when the browser cannot draw 3D
    ("v6_overview.png", "The whole rover"), ("v6_front.png", "From the front"), ("v6_rear.png", "From the back"),
    ("v6_lid_open.png", "Lid open"), ("v6_camera_coverage.png", "What the four cameras see"),
    ("v6_campus_sim.png", "On the campus: people round the rover, seen or missed, corners at 30° and 70°"),
    ("v6_campus_views.jpg", "On the campus: what each camera sees at one stop, corners at 30° and 70°"),
    ("v6_corner_pod.png", "Corner pod"), ("v6_corner_pod_inside.png", "Corner pod from inside the hood"),
    ("v6_rear_pod.png", "Rear pod"), ("v6_rear_pod_inside.png", "Rear pod from inside"),
    ("v6_bay.png", "The bay"), ("v6_jetson.png", "The AGX Xavier in its tray"),
    ("v6_usb_hub.png", "The USB hub under the hood roof"),
    ("v6_motor_power.png", "Motor power: RoboClaw, VClamp, converter"), ("v6_drive_rear_left.png", "Rear-left drive"),
    ("v6_drive_coupling.png", "Motor to wheel shaft"), ("v6_bumper_switch.png", "Bumper switch"),
    ("v6_removed.png", "What comes out of v5.1"),
]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--src", default=os.path.join(WORK, "out"))
    ap.add_argument("--dest", default=os.path.join(WORK, "out", "review"))
    ap.add_argument("--embed", action="store_true",
                    help="write the model as campus_rover_v6.gltf.json (buffer inside) instead of a .glb")
    a = ap.parse_args()
    from make_files_v6 import read_brep
    import assemble_v6 as A
    meta = {m["name"]: m for m in json.load(open(os.path.join(a.src, "parts.json")))}
    parts = {n: read_brep(os.path.join(a.src, "brep", n + ".brep")) for n in meta}
    os.makedirs(os.path.join(a.dest, "vendor"), exist_ok=True)
    glb = os.path.join(a.dest, "campus_rover_v6.glb")
    n, size = write_glb(parts, meta, glb)
    if a.embed:
        glb_to_gltf_json(glb, os.path.join(a.dest, "campus_rover_v6.gltf.json"))
        os.remove(glb)
    vendor = os.path.join(REPO, "src", "campus_rover", "viewer", "vendor")
    shutil.copy(os.path.join(vendor, "three.module.min.js"), os.path.join(a.dest, "vendor"))
    shutil.copy(os.path.join(vendor, "THREE_LICENSE"), os.path.join(a.dest, "vendor", "THREE_LICENSE.txt"))
    for f in ("GLTFLoader.js", "OrbitControls.js", "BufferGeometryUtils.js"):
        # import three by its path: the page has no import map, which older browsers cannot read
        js = open(os.path.join(vendor, f)).read().replace("from 'three';", "from './three.module.min.js';")
        open(os.path.join(a.dest, "vendor", f), "w").write(js)
    os.makedirs(os.path.join(a.dest, "images"), exist_ok=True)
    for f, _ in IMAGES:
        shutil.copy(os.path.join(HERE, "..", "images", f), os.path.join(a.dest, "images", f))
    checks = json.load(open(os.path.join(a.src, "checks.json")))
    import bom_v6
    import turntable_v6
    info = {"model": "campus_rover_v6.gltf.json" if a.embed else "campus_rover_v6.glb", "lid": [x for x in A.LID if x in meta], "hinge": list(A.LID_HINGE), "cameras": cameras(),
            "checks": {k: checks.get(k) for k in ("interference", "lid_swing", "suspension_sweep", "camera_views",
                                                   "overall_mm", "corner_pod_stands_out_mm", "end_pod_stands_out_mm",
                                                   "drive")},
            "n_parts": n, "bom": bom_v6.bom(list(meta.values())), "extra": bom_v6.NOT_MODELLED,
            "images": [["images/" + f, c] for f, c in IMAGES], "spin": turntable_v6.SPIN}
    html = open(os.path.join(HERE, "review", "index.html")).read()
    html = html.replace("/*INFO*/null", json.dumps(info, separators=(",", ":")))
    open(os.path.join(a.dest, "index.html"), "w").write(html)
    print(f"review: {n} parts, GLB {size / 1e6:.1f} MB -> {a.dest}")


if __name__ == "__main__":
    main()
