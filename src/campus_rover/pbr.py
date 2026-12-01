"""Photographic CC0 material sets (colour, relief, roughness) for the ground and walls.

The textures committed in `textures/` are small greyscale detail maps tinted by a flat colour.
That is enough for the browser viewer, but Isaac Sim's renderer shows what they are missing:
real colour, surface relief and roughness that varies across the surface. The ground is most of
what a camera 0.45 m above the pavement sees, so this is where realism is won.

This module fetches the full Poly Haven set for the same materials the project already uses
(albedo, OpenGL normal, and the packed AO/roughness/metal map), into the site's asset cache.
Nothing here is required to build the world: without the cache the committed greyscale maps are
used, exactly as before.

Two things are kept rather than taken from the download:

- **Slab and paver joints.** `textures.json` records a tile size read off UH's photos, for
  example 3 m concrete slabs, and the committed map has a joint drawn along two edges. A
  downloaded photo has no joint at that spacing, so the joints are drawn back on, into the
  albedo and as a groove in the normal map.
- **The honest record.** Each set is written with its source, licence and the real-world size
  Poly Haven measured, so `world.json` can say where the look came from.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

# our name -> the map keys Poly Haven serves it under, in preference order
MAP_KEYS = {
    "albedo": ("Diffuse", "diff", "col"),
    "normal": ("nor_gl",),
    "arm": ("arm",),                      # red = ambient occlusion, green = roughness, blue = metal
}
# Materials laid in slabs or pavers: (joint spacing in metres, groove width in mm, how much
# darker the joint is). Spacings come from UH's route photos, the same numbers already in
# textures.json; see docs/ROUTE_PHOTOS.md.
JOINTS = {
    "concrete": (3.0, 12.0, 0.72),
    "brick": (0.20, 8.0, 0.78),
    "building_slab": (3.0, 12.0, 0.72),
}
DEFAULT_RES = "2k"


def _api(url: str) -> dict:
    import urllib.request

    req = urllib.request.Request(url, headers={"User-Agent": "campus-rover/0.1"})
    with urllib.request.urlopen(req, timeout=90) as resp:
        return json.loads(resp.read())


def _download(url: str) -> bytes:
    import time
    import urllib.request

    req = urllib.request.Request(url, headers={"User-Agent": "campus-rover/0.1"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=180) as resp:
                return resp.read()
        except OSError:
            if attempt == 3:
                raise
            time.sleep(2 + 3 * attempt)
    raise RuntimeError("unreachable")


def draw_joints(img, kind: str, spacing_m: float, size_m: float, width_mm: float,
                darkness: float, normal: bool = False):
    """Draw slab or paver joints onto a tile. `size_m` is what the tile covers on the ground.

    On the albedo the joint is a darker line; on the normal map it is a groove, so grazing
    light catches it the way it does on a real pavement."""
    from PIL import Image, ImageDraw

    px_per_m = img.size[0] / size_m
    w = max(1, round(width_mm / 1000.0 * px_per_m))
    out = img.copy()
    d = ImageDraw.Draw(out)
    n = max(1, round(size_m / spacing_m))
    step = img.size[0] / n
    for i in range(n):
        x = round(i * step)
        y = round(i * step)
        if normal:
            # A groove: the two walls tilt in opposite directions. In an OpenGL tangent-space
            # normal map that is a step down then up in the red channel (across the groove)
            # for a vertical joint, and in the green channel for a horizontal one.
            half = max(1, w // 2)
            for off, lo in ((0, 90), (w, 165)):
                d.line([(x + off, 0), (x + off, img.size[1])],
                       fill=(lo, 128, 255), width=half)
                d.line([(0, y + off), (img.size[0], y + off)],
                       fill=(128, lo, 255), width=half)
        else:
            d.line([(x, 0), (x, img.size[1])], fill=0, width=w)
            d.line([(0, y), (img.size[0], y)], fill=0, width=w)
    if normal:
        return out
    # blend the black lines toward the joint colour rather than pure black
    a = np.asarray(img, dtype=np.float32)
    b = np.asarray(out, dtype=np.float32)
    mask = (b.sum(axis=2, keepdims=True) == 0) if b.ndim == 3 else (b == 0)[..., None]
    blended = np.where(mask, a * darkness, a)
    return Image.fromarray(blended.astype(np.uint8))


def fetch_pbr(folder: Path, res: str = DEFAULT_RES, force: bool = False,
              progress=print) -> dict:  # pragma: no cover - network
    """Download the colour PBR set for every textured material and write it into `folder/pbr`.

    Returns name -> what was written. Materials with no Poly Haven id (the drawn brick) get
    their maps built from the committed greyscale tile instead, so every material has a set."""
    from PIL import Image

    from .world import TEXTURE_DIR

    table = json.loads((TEXTURE_DIR / "textures.json").read_text(encoding="utf-8"))
    out_dir = folder / "pbr"
    out_dir.mkdir(parents=True, exist_ok=True)
    written = {}
    for name, spec in table.items():
        meta_path = out_dir / f"{name}.json"
        if meta_path.exists() and not force:
            written[name] = json.loads(meta_path.read_text(encoding="utf-8"))
            continue
        # `pbr_polyhaven_id` lets a material whose committed tile is drawn still get a
        # photographic set (the brick pavers), without rewriting the tile's own provenance.
        pid = spec.get("pbr_polyhaven_id") or spec.get("polyhaven_id")
        tile_m = float(spec.get("tile_m") or 2.0)
        maps: dict[str, str] = {}
        if pid:
            files = _api(f"https://api.polyhaven.com/files/{pid}")
            info = _api(f"https://api.polyhaven.com/info/{pid}")
            dims = info.get("dimensions") or []
            real_m = [round(v / 1000.0, 3) for v in dims] if dims else None
            for our, keys in MAP_KEYS.items():
                key = next((k for k in keys if k in files), None)
                if key is None:
                    continue
                entry = files[key].get(res) or files[key][sorted(files[key])[0]]
                fmt = "jpg" if "jpg" in entry else sorted(entry)[0]
                img = Image.open(__import__("io").BytesIO(_download(entry[fmt]["url"])))
                img = img.convert("RGB")
                # Retile the photo so one tile covers `tile_m` on the ground: the material is
                # repeated at tile_m in the mesh UVs, so the photo has to be scaled to match.
                if real_m and real_m[0] and abs(real_m[0] - tile_m) > 0.01:
                    reps = max(1, round(tile_m / real_m[0]))
                    if reps > 1:
                        w, h = img.size
                        sheet = Image.new("RGB", (w, h))
                        step_w, step_h = w // reps, h // reps
                        small = img.resize((step_w, step_h), Image.LANCZOS)
                        for i in range(reps):
                            for j in range(reps):
                                sheet.paste(small, (i * step_w, j * step_h))
                        img = sheet
                if name in JOINTS:
                    spacing, width_mm, dark = JOINTS[name]
                    img = draw_joints(img, name, spacing, tile_m, width_mm, dark,
                                      normal=(our == "normal"))
                path = out_dir / f"{name}_{our}.jpg"
                img.save(path, "JPEG", quality=88, optimize=True)
                maps[our] = path.name
            meta = {"name": name, "polyhaven_id": pid,
                    "source": f"https://polyhaven.com/a/{pid}", "licence": "CC0",
                    "committed_tile": {"source": spec.get("source"),
                                       "licence": spec.get("licence")},
                    "authors": sorted((info.get("authors") or {}).keys()),
                    "measured_size_m": real_m, "tile_m": tile_m, "maps": maps,
                    "resolution": res}
        else:
            grey = Image.open(TEXTURE_DIR / f"{name}.jpg").convert("RGB")
            path = out_dir / f"{name}_albedo.jpg"
            grey.save(path, "JPEG", quality=88, optimize=True)
            maps["albedo"] = path.name
            meta = {"name": name, "polyhaven_id": None, "source": spec.get("source"),
                    "licence": spec.get("licence"), "measured_size_m": None,
                    "tile_m": tile_m, "maps": maps, "resolution": "as committed"}
        meta_path.write_text(json.dumps(meta, indent=1))
        written[name] = meta
        progress(f"{name:<14}{', '.join(sorted(maps)):<24} tile {tile_m} m  "
                 f"{'<- ' + pid + ' (CC0)' if pid else '<- committed tile'}")
    return written


def load_pbr(folder: Path | None) -> dict:
    """name -> the material's PBR set, for whatever has been fetched. Empty when there is none,
    which is what makes the build work offline."""
    if folder is None:
        return {}
    out_dir = Path(folder) / "pbr"
    if not out_dir.is_dir():
        return {}
    sets = {}
    for meta_path in sorted(out_dir.glob("*.json")):
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        files = {k: out_dir / v for k, v in (meta.get("maps") or {}).items()}
        if files and all(p.exists() for p in files.values()):
            sets[meta["name"]] = {**meta, "files": files}
    return sets


def sources(folder: Path | None) -> dict:
    """name -> {source, licence, measured_size_m} for the sets in use, for world.json."""
    return {n: {k: s.get(k) for k in ("source", "licence", "authors", "measured_size_m")}
            for n, s in load_pbr(folder).items()}
