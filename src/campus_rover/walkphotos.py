"""The owner's eye-level photographs beside the model, drawn from the same spots.

The owner walked the campus and photographed it from one marked spot to the next: `134_135.jpg`
was taken at spot 134 looking towards spot 135. The marks were on a picture of the map, so their
places in the world were fitted: the lines between neighbouring marks were laid onto UH's
surveyed walks (`sites/<site>/photo_spots.json` keeps the result and the fit). A spot is right to
a metre or four, which is enough to stand the model's camera there and compare the two pictures.

`compare` does that for a folder of photographs and says, per kind of surface, how the light and
colour of the model differ from the photograph's. This is where the page's tone curve, the paving
and the openings in the ground floors were read. The photographs stay outside the repository:
people can be recognised in them.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

EYE_M = 1.6              # held at the eye
HFOV_DEG = 44.0          # a phone's main camera held upright (26 mm equivalent), across the picture
ASPECT = 720 / 1280
EDGE_PX = 5              # left out round every surface: the two pictures are not that well aligned
FAR_GROUND = 0.72        # ground is read in the lowest part of the picture, next to the camera
GROUND = ("walkway", "ramp", "building_slab", "road")


def load_spots(path: Path) -> dict[str, tuple[float, float]]:
    """Spot -> (east, north) in the site's coordinates."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return {str(k): (float(e), float(n)) for k, (e, n) in data["spots"].items()}


def pair_of(name: str) -> tuple[str, str] | None:
    """`134_135` -> ("134", "135"); None for a name that does not say where it was taken."""
    parts = name.split("_")
    return (parts[0], parts[1]) if len(parts) >= 2 and all(p.isdigit() for p in parts[:2]) else None


def view_of(name: str, spots: dict, offset) -> dict | None:
    """Where the camera of a photograph stands in page coordinates (x east, z south) and the way
    it looks, or None when a spot is not on the map."""
    pair = pair_of(name)
    if pair is None or any(p not in spots for p in pair) or pair[0] == pair[1]:
        return None
    (x0, y0), (x1, y1) = spots[pair[0]], spots[pair[1]]
    return {"name": name, "x": x0 - offset[0], "z": offset[1] - y0,
            "yaw": math.atan2(-(x1 - x0), y1 - y0), "far_m": math.dist((x0, y0), (x1, y1))}


def lab(rgb) -> np.ndarray:
    """sRGB bytes to CIE Lab (D65): lightness 0-100, a green to red, b blue to yellow."""
    v = np.asarray(rgb, dtype=float)[..., :3] / 255
    v = np.where(v <= 0.04045, v / 12.92, ((v + 0.055) / 1.055) ** 2.4)
    xyz = v @ np.array([[0.4124564, 0.2126729, 0.0193339], [0.3575761, 0.7151522, 0.1191920],
                        [0.1804375, 0.0721750, 0.9503041]]) / (0.95047, 1.0, 1.08883)
    f = np.where(xyz > 216 / 24389, np.cbrt(xyz), (24389 / 27 * xyz + 16) / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]),
                     200 * (f[..., 1] - f[..., 2])], axis=-1)


def _inner(mask: np.ndarray, px: int) -> np.ndarray:
    """The mask without its outermost `px` cells."""
    m = mask
    for _ in range(px):
        p = np.pad(m, 1, constant_values=False)
        m = m & p[:-2, 1:-1] & p[2:, 1:-1] & p[1:-1, :-2] & p[1:-1, 2:]
    return m


def surfaces(photo, drawn, classes: np.ndarray, names: dict[int, str], least: int = 300) -> dict:
    """{surface: (Lab of the photograph there, Lab of the model there)}, a pixel a row. All three
    pictures have the same size; `classes` holds the model's class of every pixel, 0 for sky."""
    here, there, out = lab(photo), lab(drawn), {}
    low = np.arange(classes.shape[0])[:, None] > classes.shape[0] * FAR_GROUND
    for code, name in {**names, 0: "sky"}.items():
        mask = _inner(classes == code, EDGE_PX)
        if name in GROUND:
            mask = mask & low
        if mask.sum() >= least:
            out[name] = (here[mask], there[mask])
    return out


def _reading(px: np.ndarray) -> dict:
    light = px[:, 0]
    dark, bright = np.percentile(light, [30, 70])
    return {"L": [round(float(v), 1) for v in np.percentile(light, [10, 50, 90])],
            "ab_dark": [round(float(v), 1) for v in np.median(px[light <= dark][:, 1:], axis=0)],
            "ab_light": [round(float(v), 1) for v in np.median(px[light >= bright][:, 1:], axis=0)]}


def summarise(pictures: list[dict], fewest: int = 3) -> dict:
    """Over all pictures, per surface: lightness at the 10th, 50th and 90th percentile and the hue
    of its dark and its light part, in the photographs and in the model."""
    out = {}
    for name in sorted({n for p in pictures for n in p}):
        rows = [p[name] for p in pictures if name in p]
        if len(rows) < fewest:
            continue
        # the same number of pixels from every picture: one wide lawn must not speak for all
        n = min(2000, min(len(a) for a, _ in rows))
        take = [np.linspace(0, len(a) - 1, n).astype(int) for a, _ in rows]
        out[name] = {"pictures": len(rows),
                     **{side: _reading(np.vstack([r[i][t] for r, t in zip(rows, take,
                                                                           strict=True)]))
                        for i, side in enumerate(("photo", "model"))}}
    return out


def compare(explorer_dir: Path, photos: Path, spots: dict, offset, out_dir: Path, only=None,
            width: int = 360, hour: float = 11.0,
            progress=print) -> dict:  # pragma: no cover - drives a browser
    """Draw the model from where each photograph was taken. Writes `<name>.jpg` (photograph left,
    model right) and `compare.json`; returns the summary."""
    import base64
    import io

    from PIL import Image

    from .dataset import explorer_page

    files = {f.stem: f for f in sorted(Path(photos).rglob("*.jpg"))}
    views = [v for v in (view_of(n, spots, offset) for n in (only or files)) if v]
    out_dir.mkdir(parents=True, exist_ok=True)
    height = round(width / ASPECT)
    read, left_out = [], []

    def picture(url):
        return Image.open(io.BytesIO(base64.b64decode(url.split(",")[1]))).convert("RGB")

    with explorer_page(explorer_dir, width, height) as page:
        names = {c["id"]: c["name"] for c in page.evaluate("() => window.__dataset.classes()")}
        page.evaluate("(h) => window.__dataset.setLook({hour: h})", hour)
        for v in views:
            if v["name"] not in files:
                left_out.append(v["name"])
                continue
            got = page.evaluate("""(v) => {
                const d = window.__dataset; d.pass('real');
                if (!d.setView({x: v.x, z: v.z, yaw: v.yaw, pitch: 0, eye: v.eye, hfov: v.hfov,
                                aspect: v.w / v.h})) return null;
                const real = d.render(v.w, v.h); d.pass('sem');
                const sem = d.render(v.w, v.h); d.pass('real'); return [real, sem]; }""",
                                {**v, "eye": EYE_M, "hfov": HFOV_DEG, "w": width, "h": height})
            if got is None:                                  # no ground under the spot
                left_out.append(v["name"])
                continue
            drawn, sem = (picture(u) for u in got)
            photo = Image.open(files[v["name"]]).convert("RGB").resize((width, height))
            both = Image.new("RGB", (2 * width, height))
            both.paste(photo, (0, 0))
            both.paste(drawn, (width, 0))
            both.save(out_dir / f"{v['name']}.jpg", quality=88)
            read.append(surfaces(photo, drawn, np.asarray(sem)[..., 0], names))
            progress(f"  {v['name']}")
    summary = {"pictures": len(read), "left_out": left_out, "surfaces": summarise(read)}
    (out_dir / "compare.json").write_text(json.dumps(summary, indent=1))
    return summary
