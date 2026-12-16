"""Rocketbox textures are 4K TGA; make 1K PNG copies next to them (people/<avatar>/tex1k/)."""
import sys
from pathlib import Path
from PIL import Image
root = Path(__file__).resolve().parent.parent / "people"
for d in sorted(root.glob("*_Adult_*")):
    out = d / "tex1k"; out.mkdir(exist_ok=True)
    for f in (d / "Textures").glob("*.tga"):
        if "specular" in f.name: continue
        im = Image.open(f); im.thumbnail((1024, 1024), Image.LANCZOS)
        if "opacity" not in f.name and "normal" not in f.name: im = im.convert("RGB")
        im.save(out / (f.stem + ".png"), optimize=False)
print("done")
