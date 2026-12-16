"""Finishing pass: warm grade, soft bloom, vignette, grain; draws detection boxes on the rover view.
usage: python grade.py <renders dir> <final dir>
"""
import json, sys
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

src, dst = Path(sys.argv[1]), Path(sys.argv[2]); dst.mkdir(parents=True, exist_ok=True)
rng = np.random.default_rng(3)
for f in sorted(src.glob("*.png")):
    im = Image.open(f).convert("RGB"); a = np.asarray(im).astype(np.float32) / 255
    h, w, _ = a.shape
    lum = a.mean(axis=2, keepdims=True)
    a = a + (np.array([1.04, 1.0, 0.93]) - 1) * lum * 0.9 * (lum > 0.35) + np.array([-0.01, 0.0, 0.025]) * (1 - lum) * (lum < 0.3)   # warm lights, cool shadows
    a = np.clip(a, 0, 1)
    a = np.clip(0.5 + (a - 0.5) * 1.07, 0, 1)                            # touch of contrast
    bright = np.clip(a - 0.72, 0, 1)                                      # bloom
    bl = np.asarray(Image.fromarray((bright * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(w / 90))).astype(np.float32) / 255
    a = np.clip(a + bl * 0.9, 0, 1)
    yy, xx = np.mgrid[0:h, 0:w]; r = np.hypot((xx - w / 2) / (w / 2), (yy - h / 2) / (h / 2))
    a = a * (1 - 0.22 * np.clip(r - 0.55, 0, 1) ** 1.6)[..., None]        # vignette
    a = np.clip(a + rng.normal(0, 0.006, a.shape), 0, 1)                  # grain
    out = Image.fromarray((a * 255).astype(np.uint8))
    boxes = src / (f.stem + "_boxes.json")
    if boxes.exists():
        d = ImageDraw.Draw(out, "RGBA"); font = ImageFont.load_default(size=max(14, w // 110))
        for b in json.loads(boxes.read_text()):
            x0, y0, x1, y1 = b["box"][0] * w, b["box"][1] * h, b["box"][2] * w, b["box"][3] * h
            if (x1 - x0) < 14 or (y1 - y0) < 28: continue
            col = (60, 220, 255, 235) if b["dist"] < 9 else (255, 200, 60, 235)
            d.rectangle([x0, y0, x1, y1], outline=col, width=max(2, w // 640))
            if b["dist"] < 14:
                d.rectangle([x0, y0 - font.size - 6, x0 + font.size * 5.2, y0], fill=(0, 0, 0, 150))
                d.text((x0 + 4, y0 - font.size - 4), f"person {b['dist']:.0f} m", fill=col, font=font)
        out.save(dst / (f.stem + "_perception.png"))
        out2 = Image.fromarray((a * 255).astype(np.uint8)); out2.save(dst / (f.stem + ".png"))
    else:
        out.save(dst / (f.name))
    print("graded", f.name)
