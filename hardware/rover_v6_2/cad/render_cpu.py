"""Draw the rover as clean CAD pictures on the processor alone: no graphics card, no Blender, about 300 MB of memory.

    python render_cpu.py specs.json

specs.json: {"stl": folder, "out": folder, "scenes": [{out, w, h, dir, fov, zoom, title, items: [{name, color, alpha,
move}], fit: [names], cut: ["x", ">", 0], labels: [{text, at, move}]}]}
A z-buffer over the parts' STL triangles, plain shading, dark lines where a part or a surface ends, labels on top.
"""
import json
import math
import os
import sys

import numpy as np
from numba import njit
from PIL import Image, ImageDraw, ImageFont

FONTS = ("/System/Library/Fonts/Supplemental/Arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
FONTS_B = ("/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")


def font(size, bold=False):
    for f in FONTS_B if bold else FONTS:
        if os.path.exists(f):
            return ImageFont.truetype(f, size)
    return ImageFont.load_default(size)


def read_stl(path):
    d = open(path, "rb").read()
    n = int.from_bytes(d[80:84], "little")
    if len(d) == 84 + 50 * n:
        a = np.frombuffer(d, dtype=np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]), offset=84)
        return a["v"].astype(np.float64)
    v = [list(map(float, ln.split()[1:])) for ln in d.decode(errors="replace").splitlines() if ln.strip().startswith("vertex")]
    return np.array(v).reshape(-1, 3, 3)


@njit(cache=True, fastmath=True)
def raster(tri, nrm, ids, w, h, zb, ib, nb):
    """tri: (n, 3, 3) pixel x, pixel y, 1/depth. Nearest wins."""
    for t in range(tri.shape[0]):
        x0, y0, q0 = tri[t, 0]
        x1, y1, q1 = tri[t, 1]
        x2, y2, q2 = tri[t, 2]
        ar = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
        if abs(ar) < 1e-9:
            continue
        ax, bx = max(0, int(math.floor(min(x0, x1, x2)))), min(w - 1, int(math.ceil(max(x0, x1, x2))))
        ay, by = max(0, int(math.floor(min(y0, y1, y2)))), min(h - 1, int(math.ceil(max(y0, y1, y2))))
        for y in range(ay, by + 1):
            for x in range(ax, bx + 1):
                px, py = x + 0.5, y + 0.5
                a = ((x1 - px) * (y2 - py) - (x2 - px) * (y1 - py)) / ar
                b = ((x2 - px) * (y0 - py) - (x0 - px) * (y2 - py)) / ar
                c = 1.0 - a - b
                if a < -1e-6 or b < -1e-6 or c < -1e-6:
                    continue
                q = a * q0 + b * q1 + c * q2
                if q > zb[y, x]:
                    zb[y, x] = q
                    ib[y, x] = ids[t]
                    nb[y, x, 0], nb[y, x, 1], nb[y, x, 2] = nrm[t, 0], nrm[t, 1], nrm[t, 2]


def clip_half(tri, ax, keep_less, v):
    """Cut triangles by a plane across one axis; keeps one side."""
    s = tri[:, :, ax] - v
    s = -s if keep_less else s
    out = [tri[(s >= 0).all(1)]]
    for t, d in zip(tri[((s >= 0).any(1)) & ((s < 0).any(1))], s[((s >= 0).any(1)) & ((s < 0).any(1))]):
        poly = []
        for i in range(3):
            j = (i + 1) % 3
            if d[i] >= 0:
                poly.append(t[i])
            if (d[i] >= 0) != (d[j] >= 0):
                poly.append(t[i] + (t[j] - t[i]) * d[i] / (d[i] - d[j]))
        for k in range(1, len(poly) - 1):
            out.append(np.array([[poly[0], poly[k], poly[k + 1]]]))
    return np.concatenate(out)


def edges(zb, ib, nb):
    """Dark lines where the part changes, the surface turns sharply or the depth jumps."""
    e = np.zeros(ib.shape, np.float32)
    z = np.where(ib >= 0, 1.0 / np.maximum(zb, 1e-12), 1e7)
    for ax in (0, 1):
        a = [slice(None)] * 2
        b = [slice(None)] * 2
        a[ax], b[ax] = slice(1, None), slice(None, -1)
        a, b = tuple(a), tuple(b)
        dif = (ib[a] != ib[b]) * 1.0
        crease = ((nb[a] * nb[b]).sum(-1) < 0.80) & (ib[a] >= 0) & (ib[b] >= 0)
        jump = np.abs(z[a] - z[b]) > 0.012 * np.minimum(z[a], z[b])
        m = np.maximum(dif, np.where(jump, 1.0, np.where(crease, 0.6, 0)))
        e[a] = np.maximum(e[a], m)
        e[b] = np.maximum(e[b], m * 0.9)
    return e


def look(d):
    """Camera axes for a view direction d (from the target to the eye): right, up, back."""
    bk = np.array(d, float) / np.linalg.norm(d)
    up = np.array([0, 0, 1.0]) if abs(bk[2]) < 0.999 else np.array([1.0, 0, 0])
    r = np.cross(up, bk)
    r /= np.linalg.norm(r)
    return np.stack([r, np.cross(bk, r), bk])


def draw(sc, stl, cache, ss=2):
    W, H = sc["w"] * ss, sc["h"] * ss
    R = look(sc["dir"])
    tri = []
    for it in sc["items"]:
        n = it["name"]
        if n not in cache:
            cache[n] = read_stl(os.path.join(stl, n + ".stl"))
        t = cache[n] + np.array(it.get("move", (0, 0, 0)), float)
        if sc.get("cut") and not it.get("nocut"):
            t = clip_half(t, "xyz".index(sc["cut"][0]), sc["cut"][1] == "<", sc["cut"][2])
        tri.append(t)
    fit = sc.get("fit")
    pts = np.concatenate([t.reshape(-1, 3) for t, it in zip(tri, sc["items"]) if len(t) and (not fit or it["name"].split("@")[0] in fit)])
    mid = (pts.min(0) + pts.max(0)) / 2
    th = math.tan(math.radians(sc.get("fov", 24)) / 2)
    tx, ty = (th, th * H / W) if W >= H else (th * W / H, th)
    c = (pts - mid) @ R.T
    dist = float(np.max(np.maximum(np.abs(c[:, 0]) / tx, np.abs(c[:, 1]) / ty) + c[:, 2]))
    ux, uy = c[:, 0] / (dist - c[:, 2]), c[:, 1] / (dist - c[:, 2])
    ox, oy = (ux.min() + ux.max()) / 2 * dist, (uy.min() + uy.max()) / 2 * dist
    k = max((ux.max() - ux.min()) / 2 / tx, (uy.max() - uy.min()) / 2 / ty) / sc.get("zoom", 0.9)
    dist *= 1.0

    def proj(p):
        q = (p - mid) @ R.T
        z = dist - q[..., 2]
        x = ((q[..., 0] - ox) / z) / (tx * k)
        y = ((q[..., 1] - oy) / z) / (ty * k)
        return np.stack([(x + 1) / 2 * W, (1 - y) / 2 * H, 1.0 / z], -1)

    img = np.ones((H, W, 3), np.float32)
    light = np.array([0.35, 0.55, 0.75]) / np.linalg.norm([0.35, 0.55, 0.75])
    solid = [i for i, it in enumerate(sc["items"]) if it.get("alpha", 1) >= 0.999]
    clear = [i for i, it in enumerate(sc["items"]) if it.get("alpha", 1) < 0.999]
    zsolid = None
    for grp in (solid, clear):
        if not grp:
            continue
        T = np.concatenate([tri[i] for i in grp])
        I = np.concatenate([np.full(len(tri[i]), i) for i in grp])
        N = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
        ln = np.linalg.norm(N, axis=1)
        ok = ln > 1e-9
        T, I, N = T[ok], I[ok], N[ok] / ln[ok, None]
        N = N @ R.T
        N[N[:, 2] < 0] *= -1
        zb = np.zeros((H, W)) if zsolid is None else zsolid.copy()
        ib = np.full((H, W), -1, np.int64)
        nb = np.zeros((H, W, 3), np.float32)
        raster(proj(T), N.astype(np.float32), I, W, H, zb, ib, nb)
        hit = ib >= 0
        col = np.array([[int(it["color"].lstrip("#")[j:j + 2], 16) / 255 for j in (0, 2, 4)] for it in sc["items"]])
        al = np.array([it.get("alpha", 1.0) for it in sc["items"]])
        sh = 0.50 + 0.36 * np.clip((nb * light).sum(-1), 0, 1) + 0.18 * nb[..., 2]
        c3 = np.clip(col[ib] * sh[..., None] + 0.03, 0, 1)
        a = (al[ib] * hit)[..., None]
        img = img * (1 - a) + c3 * a
        e = edges(zb if grp is solid else np.where(hit, zb, 0), ib, nb)
        ea = np.where(hit | (grp is solid), e, 0)[..., None] * (0.85 if grp is solid else 0.35)
        img = img * (1 - ea) + np.array([0.10, 0.11, 0.13]) * ea
        if grp is solid:
            zsolid = zb
    im = Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8)).resize((sc["w"], sc["h"]), Image.LANCZOS)
    labels = []
    for la in sc.get("labels", []):
        p = proj(np.array([la["at"]], float) + np.array(la.get("move", (0, 0, 0)), float))[0] / ss
        labels.append((float(p[0]), float(p[1]), la["text"]))
    return annotate(im, labels, sc.get("title"), sc.get("note"))


def annotate(im, labels, title, note):
    """Words in two columns at the sides, each with a line to its part, so they never sit on the drawing or overlap."""
    d = ImageDraw.Draw(im)
    s = max(15, im.width // 92)
    f = font(s)
    top = int(s * 3.2) if title else s
    rows = {-1: [], 1: []}
    for x, y, t in labels:
        rows[-1 if x < im.width / 2 else 1].append((y, x, t))
    for a, b in ((-1, 1), (1, -1)):                       # even the two columns out
        while len(rows[a]) > len(rows[b]) + 3:
            m = (min if a == 1 else max)(rows[a], key=lambda r: r[1])
            rows[a].remove(m)
            rows[b].append(m)
    for side, rr in rows.items():
        rr.sort()
        if not rr:
            continue
        step = s * 1.95
        ys = [r[0] for r in rr]
        lo, hi = top + s, im.height - s * (3.0 if note else 1.5)
        step = min(step, (hi - lo) / max(1, len(rr) - 1)) if len(rr) > 1 else step
        for i in range(len(ys)):
            ys[i] = max(ys[i], lo + i * step if i == 0 else ys[i - 1] + step)
        for i in range(len(ys) - 1, -1, -1):
            ys[i] = min(ys[i], hi - (len(ys) - 1 - i) * step)
        for (y, x, t), ly in zip(rr, ys):
            w = d.textlength(t, font=f)
            x0 = s * 0.8 if side < 0 else im.width - s * 0.8 - w
            ex = x0 + w + s * 0.5 if side < 0 else x0 - s * 0.5
            d.line([(ex, ly), (x, y)], fill="#b3261e", width=max(1, s // 10))
            r = max(2.5, s / 6)
            d.ellipse([x - r, y - r, x + r, y + r], fill="#b3261e")
            d.rectangle([x0 - s * 0.4, ly - s * 0.75, x0 + w + s * 0.4, ly + s * 0.75], fill="#ffffff", outline="#b3261e")
            d.text((x0, ly), t, fill="#111111", font=f, anchor="lm")
    if title:
        d.rectangle([0, 0, im.width, s * 2.5], fill="#ffffff")
        d.text((s * 0.9, s * 1.3), title, fill="#111111", font=font(int(s * 1.35), True), anchor="lm")
    if note:
        d.rectangle([0, im.height - s * 2.1, im.width, im.height], fill="#ffffff")
        d.text((s * 0.9, im.height - s), note, fill="#444444", font=f, anchor="lm")
    return im


def main(path):
    spec = json.load(open(path))
    os.makedirs(spec["out"], exist_ok=True)
    cache = {}
    for sc in spec["scenes"]:
        im = draw(sc, spec["stl"], cache)
        im.save(os.path.join(spec["out"], sc["out"]), optimize=True)
        print("wrote", sc["out"])


if __name__ == "__main__":
    main(sys.argv[1])
