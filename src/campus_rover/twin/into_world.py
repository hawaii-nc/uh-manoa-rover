"""Putting a building that `build-twin` made into the world `build-world` assembles.

The twin writes one GLB per building, already welded, bevelled and shaded by angle in
Blender. Rebuilding that geometry inside `world.py` would throw all of it away, so this
reads the GLB back and hands its surfaces to the `Scene`, which is what the explorer,
the Isaac export, the Unity export and the dataset all draw from.

Two things have to be undone on the way in. The GLB is Y-up, because that is what glTF
wants, and it is written about a shared origin so the coordinates stay inside float32.
`SITE_FROM_GLB` puts both back, giving site-CRS metres with Z up.

Surface classes stay the coarse set the rest of the world uses - building, window, door,
roof - so a dataset frame is not labelled one way on a twin building and another way on
its neighbour. The twin's own finer kind survives as the material name.
"""

from __future__ import annotations

import json
import struct
from pathlib import Path

import numpy as np

from ..meshkit import hex_to_linear

# the coarse class each twin surface kind is labelled as
CLASS = {
    "wall": "building", "ground_wall": "building", "band": "building",
    "pier": "building", "reveal": "building", "parapet": "building",
    "soffit": "building", "column": "building", "deck": "building",
    "balustrade": "building", "shade": "building",
    "panel": "building", "dado": "building", "joint": "building", "metal": "building",
    "rail": "building", "fixture": "building", "leaf": "door",
    "glass": "window", "frame": "window", "interior": "window",
    "door": "door",
    "roof": "roof",
}


def site_from_glb(v: np.ndarray, origin) -> np.ndarray:
    """glTF Y-up about `origin` back to site-CRS metres, Z up."""
    out = np.empty_like(v)
    out[:, 0] = v[:, 0] + origin[0]
    out[:, 1] = -v[:, 2] + origin[1]
    out[:, 2] = v[:, 1] + origin[2]
    return out


# glTF component types for the two index widths Blender writes
_INDEX = {5121: np.uint8, 5123: np.uint16, 5125: np.uint32}


def read_glb(path: Path) -> list[tuple[str, np.ndarray, np.ndarray]]:
    """Positions and triangles per material, straight out of the GLB.

    Not trimesh: 43 per cent of each of these files is the same six photographed PBR
    maps packed in again, and decoding 259 copies of them to read triangles would cost
    about a gigabyte of work for nothing. The world rebuilds the materials from
    `spec.json` and names the repo's own tiling maps, so only geometry is wanted here.

    Blender writes one untransformed node per mesh with a single triangle primitive, so
    there is no node hierarchy to walk; anything else is skipped rather than guessed at.
    """
    blob = Path(path).read_bytes()
    if blob[:4] != b"glTF":
        raise ValueError(f"{path} is not a GLB")
    jlen = struct.unpack("<I", blob[12:16])[0]
    doc = json.loads(blob[20:20 + jlen])
    bin_at = 20 + jlen + 8                      # past the JSON chunk and the BIN header
    views, accs = doc["bufferViews"], doc["accessors"]
    names = [m.get("name", f"mat{i}") for i, m in enumerate(doc.get("materials", []))]

    # an accessor's `count` is how many of its own elements there are, so a SCALAR
    # index accessor counts indices and a VEC3 one counts points, not floats
    width_of = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}

    def take(index, dtype):
        acc = accs[index]
        view = views[acc["bufferView"]]
        start = bin_at + view.get("byteOffset", 0) + acc.get("byteOffset", 0)
        width = width_of[acc["type"]]
        flat = np.frombuffer(blob, dtype=dtype, count=acc["count"] * width, offset=start)
        return flat.reshape(-1, width) if width > 1 else flat

    out = []
    for node in doc.get("nodes", []):
        if "mesh" not in node or node.get("matrix") or node.get("rotation") \
                or node.get("translation") or node.get("scale"):
            continue
        for prim in doc["meshes"][node["mesh"]].get("primitives", []):
            if prim.get("mode", 4) != 4 or "POSITION" not in prim.get("attributes", {}):
                continue
            verts = take(prim["attributes"]["POSITION"], np.float32)
            if "indices" in prim:
                kind = _INDEX.get(accs[prim["indices"]]["componentType"])
                if kind is None:
                    continue
                faces = take(prim["indices"], kind).astype(np.int64).reshape(-1, 3)
            else:
                faces = np.arange(len(verts), dtype=np.int64).reshape(-1, 3)
            mat = names[prim["material"]] if "material" in prim else node.get("name", "")
            out.append((mat, verts.astype(np.float64), faces))
    return out


def built(out_dir: Path) -> dict:
    """Every building the twin has a usable model for, by number."""
    found = {}
    for status_path in sorted(Path(out_dir).glob("*/status.json")):
        try:
            s = json.loads(status_path.read_text())
        except (OSError, ValueError):
            continue
        if s.get("status") not in ("PASS", "REVIEW"):
            continue
        # A facade with windows but no photograph behind it is the project's own
        # no-guessing rule: the bay rhythm and window ratio would be the twin's
        # defaults. Today every PASS/REVIEW building has a style sheet, because the
        # corridors reading is what let its plan be used at all -- this is here so
        # that widening the status filter cannot quietly bring a guess into the world.
        if s.get("glazed") and s.get("evidence_backed") is False:
            continue
        if (status_path.parent / f"{status_path.parent.name}.glb").exists():
            found[status_path.parent.name] = s
    return found


def add_to_scene(scene, group: str, out_dir, number: str) -> dict:
    """Load one twin building into `scene`. Returns what went in, for the report."""
    folder = Path(out_dir) / number
    spec = json.loads((folder / "spec.json").read_text())
    origin = spec["meta"]["origin"]
    table = spec["materials"]

    tris, kinds, skipped = 0, {}, []
    for kind, verts, faces in read_glb(folder / f"{number}.glb"):
        if kind not in table:
            skipped.append(kind)
            continue
        mat = table[kind]
        base = str(mat.get("base") or "#9A9A96")
        # The colour goes in the name. A scene keeps one material per name, so naming it
        # by kind alone gave every building the colours of whichever one loaded first.
        name = scene.material(
            f"twin_{kind}_{base.lstrip('#').lower()}", hex_to_linear(base),
            roughness=float(mat.get("roughness", 0.85)),
            metallic=float(mat.get("metallic", 0.0)),
            texture=mat.get("texture"), tint=bool(mat.get("tint")))
        scene.mesh(group, CLASS.get(kind, "building"), name).add(
            site_from_glb(verts, origin), faces)
        tris += len(faces)
        kinds[kind] = kinds.get(kind, 0) + len(faces)
    # The twin's own measured numbers, not the lidar massing's: the roof heights the
    # storey fit put the slabs at, over the grade the terrain grid gave the footprint.
    roofs = [float(h) for h, _ in (spec["notes"].get("roofs") or [])]
    top = max(roofs) if roofs else float(spec["notes"].get("main_roof_m") or 0.0)
    info = dict(source="twin", triangles=tris, kinds=kinds, tier=spec["meta"].get("tier"),
                base_z=round(float(spec["meta"].get("grade") or 0.0), 1),
                height_m=round(top, 1))
    if spec["notes"].get("guesses"):        # details no photograph settles, by name
        info["guesses"] = list(spec["notes"]["guesses"])
    if skipped:
        info["skipped"] = sorted(set(skipped))
    return info
