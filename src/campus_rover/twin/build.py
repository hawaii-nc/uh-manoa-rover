"""Stage 5: turn a placed, measured building into geometry and hand it to Blender.

This is the glue: it decides the roof's aerial texture, writes the geometry spec, and
runs `blend.py` inside Blender's Python. Everything that needs judgement about what a
building looks like is in `facade.py`; everything about meshes and materials is in
`blend.py`; this module only sequences them.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np

from . import facade
from .data import jsave, raster_poly


def relief_shift(footprint, roof_h: float, ortho, grids, search: float = 3.5,
                 prior=(0.0, 0.0)):
    """How far the roof has slid in the aerial image, in metres.

    An aerial photograph is taken at an angle, so a tall roof appears displaced from
    its footprint. Pasting the image straight on puts somebody else's roof on this
    building. The displacement is found by matching the image's edges to the lidar's
    height edges, starting from a prior of about 0.075 m east and -0.23 m north per
    metre of height, which is this survey's average lean.
    """
    import cv2

    x0, y0, x1, y1 = footprint.buffer(search + 8).bounds
    res = ortho.index["res"]
    crop = ortho.crop(x0, y0, x1, y1)
    if crop is None or crop.size == 0:
        return (0.0, 0.0), 0.0
    image = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY).astype(np.float32)
    r0, c0 = int((grids.y1 - y1) / grids.res), int((x0 - grids.x0) / grids.res)
    rows = int((y1 - y0) / grids.res)
    cols = int((x1 - x0) / grids.res)
    if r0 < 0 or c0 < 0:
        return (0.0, 0.0), 0.0
    height = grids.ndsm[r0:r0 + rows, c0:c0 + cols].astype(np.float32)
    if height.size == 0:
        return (0.0, 0.0), 0.0
    height = cv2.resize(cv2.medianBlur(height, 3), (image.shape[1], image.shape[0]))
    inside = raster_poly(footprint.buffer(3), x0, y1, res, image.shape).astype(np.float32)
    tall = (height > max(2.0, 0.5 * roof_h)).astype(np.float32) * inside

    def edges(a):
        return cv2.GaussianBlur(np.hypot(cv2.Sobel(a, cv2.CV_32F, 1, 0),
                                         cv2.Sobel(a, cv2.CV_32F, 0, 1)), (0, 0), 1.5)

    e_image, e_lidar = edges(image), edges(tall)
    px, py = prior[0] / res, -prior[1] / res
    e_lidar = cv2.warpAffine(e_lidar, np.float32([[1, 0, px], [0, 1, py]]),
                             (e_lidar.shape[1], e_lidar.shape[0]))
    span = int(search / res)
    padded = cv2.copyMakeBorder(e_image, span, span, span, span, cv2.BORDER_CONSTANT, value=0)
    if padded.shape[0] <= e_lidar.shape[0] or padded.shape[1] <= e_lidar.shape[1]:
        return (float(prior[0]), float(prior[1])), 0.0
    result = cv2.matchTemplate(padded, e_lidar, cv2.TM_CCORR_NORMED)
    _, score, _, loc = cv2.minMaxLoc(result)
    return (float(prior[0] + (loc[0] - span) * res),
            float(prior[1] - (loc[1] - span) * res)), float(score)


def lidar_roof_crop(footprint, grids, pad: float = 4.0, upscale: int = 4):
    """A roof image made from the lidar's own return strength, and its bbox.

    No photograph needed, and no licence to carry: this is the strength of the return
    off each roof cell, which separates membrane from gravel from metal and picks out
    vents, ducts, skylights and parapet shadows - real roof structure rather than a flat
    tint. It is half-metre data, so it is upscaled and only ever seen from the air.

    Returns `(bgr, (x0, y0, x1, y1))`, or `(None, None)` when the lidar saw no roof.
    """
    import cv2

    if grids.roof_i is None:
        return None, None
    bx0, by0, bx1, by1 = footprint.buffer(pad).bounds
    r0, c0, rows, cols = grids.window(bx0, by0, bx1, by1)
    if rows < 2 or cols < 2:
        return None, None
    tile = grids.roof_i[r0:r0 + rows, c0:c0 + cols].astype(np.float32)
    seen = np.isfinite(tile)
    if seen.sum() < 16:
        return None, None
    # stretch over the roof itself, not the grass and trees in the padding, or a bright
    # lawn would wash the roof out
    roof = seen & grids.roof_mask(footprint)[r0:r0 + rows, c0:c0 + cols]
    ref = tile[roof] if roof.sum() >= 16 else tile[seen]
    lo, hi = np.percentile(ref, [4, 96])
    if hi - lo < 1e-6:
        return None, None
    grey = np.clip((tile - lo) / (hi - lo), 0, 1)
    middle = float(np.median(grey[roof])) if roof.sum() >= 16 else 0.5
    grey[~roof] = middle          # off the roof is never seen; keep it from speckling in
    grey = cv2.medianBlur(grey.astype(np.float32), 3)
    # relief: how much the surface steps within a cell or two, which is where parapets,
    # plant and roof wells are, darkened slightly so they read as edges
    h = np.nan_to_num(grids.ndsm[r0:r0 + rows, c0:c0 + cols], nan=0.0).astype(np.float32)
    edge = cv2.morphologyEx(h, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8))
    grey = np.clip(grey * (1.0 - 0.35 * np.clip(edge / 1.5, 0, 1)), 0, 1)
    # Map onto a real roof's albedo, about 0.10 to 0.35: pale gravel and weathered
    # membrane sit in that range, and the raw stretch would read as fresh snow in sun.
    img = (0.10 + 0.25 * grey) * 255.0
    bgr = cv2.cvtColor(img.astype(np.uint8), cv2.COLOR_GRAY2BGR)
    if upscale > 1:
        bgr = cv2.resize(bgr, None, fx=upscale, fy=upscale,
                         interpolation=cv2.INTER_CUBIC)
    # the window the grid actually gave back, which the UV has to match
    gx0 = grids.x0 + c0 * grids.res
    gy1 = grids.y1 - r0 * grids.res
    return bgr, (gx0, gy1 - rows * grids.res, gx0 + cols * grids.res, gy1)


def roof_texture(number: str, footprint, main_roof_m: float, grade: float, cfg: dict,
                 ortho, grids, out_dir: Path):
    """The image for this building's roofs, and the UV function that places it.

    Returns `(image_path, uv, info)`. With aerial imagery cached it is a crop of that,
    shifted for the relief the camera saw the roof at. Without, it is the lidar's own
    return strength off the roof, which needs no shift because lidar is already in
    ground coordinates. Only if the lidar saw no roof either is there no image.
    """
    import cv2

    rcfg = cfg.get("roof", {})
    k = rcfg.get("k_prior", [0.075, -0.23])
    if not ortho.ok:
        # No aerial imagery cached, so use the lidar's own roof returns instead. The
        # State's Vivid mosaic would be sharper and in colour, but it is licensed Maxar
        # data, non-commercial only, so it is not fetched without being asked for.
        crop, box = lidar_roof_crop(footprint, grids)
        if crop is None:
            return None, None, dict(ortho=False, lidar_roof=False)
        bx0, by0, bx1, by1 = box
        path = out_dir / f"roof_{number}.jpg"
        cv2.imwrite(str(path), crop, [cv2.IMWRITE_JPEG_QUALITY, 92])

        def flat_uv(x, y, z, _b=(bx0, by0, bx1, by1)):
            return ((x - _b[0]) / (_b[2] - _b[0]), (y - _b[1]) / (_b[3] - _b[1]))

        return path, flat_uv, dict(ortho=False, lidar_roof=True,
                                   source="NOAA 2023 lidar return strength")
    prior = (k[0] * main_roof_m, k[1] * main_roof_m)
    (dx, dy), score = relief_shift(footprint, main_roof_m, ortho, grids,
                                   rcfg.get("window_m", 3.5), prior)
    if "shift_m" in rcfg:
        dx, dy, score = rcfg["shift_m"][0], rcfg["shift_m"][1], 1.0
    elif score < rcfg.get("min_shift_score", 0.15):
        dx, dy = prior
    kx = dx / main_roof_m if main_roof_m > 1 else 0.0
    ky = dy / main_roof_m if main_roof_m > 1 else 0.0
    bx0, by0, bx1, by1 = footprint.buffer(abs(dx) + abs(dy) + 6).bounds
    crop = ortho.crop(bx0, by0, bx1, by1)
    if crop is None or crop.size == 0:
        return None, None, dict(ortho=False)
    path = out_dir / f"roof_{number}.jpg"
    cv2.imwrite(str(path), crop, [cv2.IMWRITE_JPEG_QUALITY, 90])

    def uv(x, y, z):
        h = z - grade
        return ((x + kx * h - bx0) / (bx1 - bx0), (y + ky * h - by0) / (by1 - by0))

    return path, uv, dict(ortho=True, shift_m=[dx, dy], shift_score=score)


def run_blender(spec_dir: Path, out_glb: Path, blend_path: Path | None = None,
                bevel: bool = True, pbr_dir=None, timeout: int = 900) -> dict:
    """Build the spec in Blender. `bpy` is a pip module, so this is just a subprocess."""
    script = Path(__file__).with_name("blend.py")
    cmd = [sys.executable, "-I", str(script), str(spec_dir), str(out_glb)]
    if blend_path:
        cmd += ["--blend", str(blend_path)]
    if not bevel:
        cmd += ["--no-bevel"]
    if pbr_dir:
        cmd += ["--pbr", str(pbr_dir)]
    env = dict(os.environ, MPLBACKEND="Agg")
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env)
    for line in proc.stdout.splitlines():
        if line.startswith("TWIN_BUILD "):
            return json.loads(line[len("TWIN_BUILD "):])
    raise RuntimeError("Blender did not build the facade: "
                       + (proc.stderr.strip()[-700:] or proc.stdout.strip()[-700:]))


def build(number: str, tier: str, out_dir, cfg: dict, grids, ortho, footprint,
          origin, pbr_dir=None, levels=None, storeys=None, non=None, doors=(),
          steps=None, keep_blend: bool = False, bevel: bool = True, marks=None) -> dict:
    """Build one building end to end. `tier` is "A" from plans or "B" from lidar massing."""
    out_dir = Path(out_dir)
    grade = storeys["grade"] if storeys else grids.grade(footprint)[0]
    rough = (max(storeys["regions"].values(), key=lambda r: r["area"])["roof_used"]
             if storeys else (max(h for _, h in steps) - grade if steps else 4.0))
    image, uv, roof_info = roof_texture(number, footprint, max(float(rough), 1.0),
                                        grade, cfg, ortho, grids, out_dir)
    materials = facade.material_table(cfg, roof_image=image, pbr_dir=pbr_dir,
                                      roof_grey=not roof_info.get("ortho"))

    if tier == "A" and cfg["facade"].get("frame"):
        from .frame import frame_building

        spec = frame_building(levels, storeys, non or {}, marks or {}, cfg, roof_uv=uv,
                              doors=doors)
    elif tier == "A":
        spec = facade.plan_building(levels, storeys, footprint, non, doors, cfg,
                                    {k: k for k in materials}, roof_uv=uv)
    else:
        spec = facade.massing_building(steps, footprint, cfg, {k: k for k in materials},
                                       grade, roof_uv=uv, doors=doors)
    if not spec.meshes:
        raise RuntimeError("NO_STRUCTURE: nothing to build")

    meta = dict(number=number, tier=tier, origin=list(origin),
                pbr_dir=str(pbr_dir) if pbr_dir else None, grade=grade, roof=roof_info)
    facade.save_spec(spec, out_dir, materials, meta)
    info = run_blender(out_dir, out_dir / f"{number}.glb",
                       out_dir / f"{number}.blend" if keep_blend else None,
                       bevel, pbr_dir)
    info.update(faces=sum(m.n_faces for m in spec.meshes.values()),
                kinds=spec.counts(), roof=roof_info, **spec.notes)
    jsave(info, out_dir / "build.json")
    return info
