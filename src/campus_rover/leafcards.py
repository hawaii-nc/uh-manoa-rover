"""Leaf cards made of the photographed leaves on a scan's texture sheet.

A free plant scan keeps its leaves on one sheet: a few leaves side by side, with strips of
bark, bare twigs and scraps of background between them, because only its own model says which
part goes where. Laid whole on a card that stands for a metre or two of crown, that sheet gave
every tree on campus leaves half a metre long and pieces of bark hanging in the air.

`leaves_in` cuts the leaves out and drops the rest; `spray` arranges them on twigs at the size
they grow, `single` stands one leaf up for a plant drawn leaf by leaf. The leaves are the
photograph's; the arrangement is drawn here.
"""

from __future__ import annotations

import math

import numpy as np

# How long one of the sheet's leaves is on the side of its card, in shares of that side. The
# cards are 1.7-2.7 m of crown (`vegetation.crown`). A monkeypod's or a jacaranda's compound leaf
# runs about 40 cm, but what an eye sees from the path is its pinnae, 12-15 cm each with gaps
# between: drawn whole, every crown wore leaves like rags. A mango's or a fig's leaf is 18 cm, a
# small-leaved shrub's 8 cm.
LEAF_SHARE = {"fine_flower": 0.085, "fine": 0.042, "pale": 0.075, "broad": 0.10}
SINGLE = ("fern", "strap", "ti")            # drawn leaf by leaf: the card is one leaf
COVER = 0.62                                # how much of a spray's circle the leaves close
# The sheets were photographed under different lights: a leaf of one is three times as bright as
# a leaf of the next. Each is brought most of the way to this share of light thrown back, which
# leaves a crown seen from above about as bright beside its lawn as on the aerial photograph.
LEAF_LIGHT = 0.12
LEAST_SHARE = 0.002                         # of the sheet: anything smaller is a scrap


def leaves_in(rgba: np.ndarray) -> list[np.ndarray]:
    """The whole leaves on a sheet, each cut out on its own and standing on its stalk.

    A leaf is a piece of the sheet that is green, not cut by the sheet's edge and not a scrap.
    Bark and bare twigs are brown, background scraps have no colour at all."""
    import cv2

    top, low = rgba[..., :3].max(axis=2).astype(int), rgba[..., :3].min(axis=2).astype(int)
    solid = ((rgba[..., 3] > 127) & ~((top > 150) & (top - low < 45))).astype(np.uint8)
    # a compound leaf's leaflets hang on a stalk a pixel wide, and are one leaf
    joined = cv2.morphologyEx(solid, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    count, marks, stats, _ = cv2.connectedComponentsWithStats(joined, connectivity=8)
    h, w = solid.shape
    out = []
    for k in range(1, count):
        x, y, bw, bh, _ = stats[k]
        here = (marks[y:y + bh, x:x + bw] == k) & (solid[y:y + bh, x:x + bw] > 0)
        if here.sum() < LEAST_SHARE * h * w:
            continue
        cut = sum((side.any() * side.sum()) for side in (
            here[0] if y == 0 else here[:0], here[-1] if y + bh == h else here[:0],
            here[:, 0] if x == 0 else here[:0], here[:, -1] if x + bw == w else here[:0]))
        if cut > 0.02 * (bw + bh):
            continue
        r, g, b = (float(np.median(rgba[y:y + bh, x:x + bw, c][here])) for c in range(3))
        if not (g > 1.04 * r and g > 1.25 * b):
            continue
        piece = rgba[y:y + bh, x:x + bw].copy()
        piece[..., 3] = np.where(here, piece[..., 3], 0)
        out.append(piece)
    longest = max((max(p.shape[:2]) for p in out), default=0)
    return [p for p in out if max(p.shape[:2]) > 0.45 * longest]


def bleed(rgba: np.ndarray, rounds: int = 6) -> np.ndarray:
    """The picture with its leaf colour carried on into the clear part around it. A renderer
    averages the two when it draws the card small, and clear black turns a far tree's edges
    black."""
    import cv2

    a = (rgba[..., 3:] > 0).astype(np.float32)
    rgb = rgba[..., :3].astype(np.float32) * a
    if a.sum() == 0:
        return rgba
    out, known = rgb.copy(), a[..., 0].copy()
    for k in range(rounds):
        sigma = 2.0 * 2 ** k
        weight = cv2.GaussianBlur(a[..., 0], (0, 0), sigma)
        near = cv2.GaussianBlur(rgb, (0, 0), sigma) / np.maximum(weight, 1e-6)[..., None]
        fill = (known == 0) & (weight > 0.01)
        out[fill], known[fill] = near[fill], 1
    out[known == 0] = (rgb.reshape(-1, 3).sum(axis=0) / a.sum())
    return np.dstack([np.clip(out, 0, 255).astype(np.uint8), rgba[..., 3]])


def _over(canvas, piece, cx: float, cy: float) -> None:
    """Lay a cut-out on the canvas with its middle at (cx, cy); what falls outside is lost."""
    h, w = piece.shape[:2]
    x0, y0 = round(cx - w / 2), round(cy - h / 2)
    ax, ay = max(x0, 0), max(y0, 0)
    bx, by = min(x0 + w, canvas.shape[1]), min(y0 + h, canvas.shape[0])
    if ax >= bx or ay >= by:
        return
    p = piece[ay - y0:by - y0, ax - x0:bx - x0]
    there = p[..., 3] > 110
    canvas[ay:by, ax:bx][there] = p[there]


def _placed(leaf, length: float, turn: float, light: float) -> np.ndarray:
    """A leaf that stands on its stalk, `length` pixels long, leaning `turn` radians to the
    left of straight up, and as bright as `light` says."""
    import cv2

    h, w = leaf.shape[:2]
    k = length / max(h, w)
    small = cv2.resize(leaf, (max(2, round(w * k)), max(2, round(h * k))),
                       interpolation=cv2.INTER_AREA)
    sh, sw = small.shape[:2]
    size = int(math.hypot(sh, sw)) + 2
    m = cv2.getRotationMatrix2D((sw / 2, sh / 2), math.degrees(turn), 1.0)
    m[:, 2] += size / 2 - np.array([sw / 2, sh / 2])
    out = cv2.warpAffine(small, m, (size, size), flags=cv2.INTER_LINEAR)
    out[..., :3] = np.clip(out[..., :3].astype(np.float32) * light, 0, 255).astype(np.uint8)
    return out


def spray(leaves: list, share: float, size: int = 1024, seed: int = 0,
          cover: float = COVER) -> np.ndarray:
    """A bough seen from above: twigs out of the middle, leaves along them, the lower ones in
    the shade of the upper. `share` is a leaf's length on the card's side."""
    import cv2

    rng = np.random.default_rng(seed)
    canvas = np.zeros((size, size, 4), np.uint8)
    mid, long, rim = size / 2, share * size, size * (0.5 - 0.6 * share)
    leaves = [bleed(p, 3) for p in leaves]
    twig = np.median(np.vstack([p[p[..., 3] > 127][:, :3] for p in leaves]), axis=0)
    bark = tuple(int(v) for v in twig * (0.72, 0.58, 0.62)) + (255,)
    yy, xx = np.mgrid[:size, :size]
    ground = np.hypot(xx - mid, yy - mid) < rim
    spots = []                              # where a leaf's stalk is, and where the twig heads
    for i in range(7):
        a = 2 * math.pi * i / 7 + rng.uniform(-0.3, 0.3)
        p, reach = np.array([mid, mid]), rim * rng.uniform(0.78, 1.0)
        steps = max(5, int(reach / (0.55 * long)))
        for s in range(steps):
            q = p + reach / steps * np.array([math.cos(a), math.sin(a)])
            cv2.line(canvas, tuple(int(v) for v in p), tuple(int(v) for v in q), bark,
                     max(1, round(size / 256 * (1 - 0.6 * s / steps))))
            p, a = q, a + rng.uniform(-0.22, 0.22)
            for side in (-1, 1):
                b = a + side * rng.uniform(0.7, 1.2)
                end = p + rng.uniform(0.25, 0.7) * rim * (s + 1) / steps \
                    * np.array([math.cos(b), math.sin(b)])
                for t in np.linspace(0, 1, max(2, int(math.dist(p, end) / (0.5 * long)))):
                    spots.append((*(p + t * (end - p)), b))
    order = rng.permutation(len(spots))
    laid, most = 0, 9000
    while laid < most:
        x, y, a = spots[order[laid % len(spots)]]
        if laid >= len(spots):              # the twigs are full: carry on beside them
            x, y = np.array([x, y]) + rng.normal(scale=0.8 * long, size=2)
        a += rng.normal(scale=0.7)
        x, y = x + 0.4 * long * math.cos(a), y + 0.4 * long * math.sin(a)
        laid += 1
        if math.hypot(x - mid, y - mid) > rim * rng.uniform(0.82, 1.0):
            continue
        done = laid / max(len(spots), 1)
        light = min(0.62 + 0.45 * done, 1.08) * rng.uniform(0.9, 1.08)
        # on the page y runs down: a heading `a` is a lean of -(a + 90 deg) from upright
        _over(canvas, _placed(leaves[int(rng.integers(len(leaves)))],
                              long * rng.uniform(0.78, 1.15), -(a + math.pi / 2), light), x, y)
        if laid % 50 == 0 and (canvas[..., 3] > 0)[ground].mean() > cover:
            break
    canvas[..., 3] = np.where(canvas[..., 3] > 0, 255, 0)
    return bleed(canvas)


def _blade(leaf, size: tuple[int, int]) -> np.ndarray:
    """A blade of grass on the sheet curls and its dry tip runs off sideways: its surface, row
    by row, laid into the outline of a straight blade."""
    import cv2

    w, h = size
    on = leaf[..., 3] > 127
    rows = np.flatnonzero(on.sum(axis=1) > 0.4 * np.median(on.sum(axis=1)[on.any(axis=1)]))
    rows = rows[int(0.12 * len(rows)):int(0.95 * len(rows))]
    out = np.zeros((h, w, 4), np.uint8)
    for r in range(h):
        src = rows[min(int(r / h * len(rows)), len(rows) - 1)]
        cols = np.flatnonzero(on[src])
        a, b = cols[0] + 2, cols[-1] - 1            # its own edge is part background
        wide = max(2, round(0.9 * w * min(1.0, 2.2 * r / h) ** 0.7))
        if b - a < 3:
            continue
        strip = cv2.resize(leaf[src:src + 1, a:b], (wide, 1), interpolation=cv2.INTER_LINEAR)
        at = (w - wide) // 2
        out[r, at:at + wide] = strip[0]
        out[r, at:at + wide, 3] = 255
    return out


def single(leaves: list, size: tuple[int, int] = (256, 512), blade: bool = False) -> np.ndarray:
    """One leaf standing the full height of a card: the best kept of the sheet's, which is the
    one that fills most of its own frame once stood upright. `blade` straightens it (`_blade`)."""
    import cv2

    def stood(p):
        """Turned so that its long axis runs up the card, on the end that is already lower."""
        pts = np.argwhere(p[..., 3] > 127)[:, ::-1].astype(np.float32)
        d = np.linalg.svd(pts - pts.mean(axis=0), full_matrices=False)[2][0]
        d = d if d[1] < 0 else -d
        lean = math.atan2(d[0], -d[1])
        turned = _placed(p, max(p.shape[:2]), lean, 1.0)
        on = np.argwhere(turned[..., 3] > 127)
        (r0, c0), (r1, c1) = on.min(axis=0), on.max(axis=0) + 1
        return turned[r0:r1, c0:c1]

    def filled(p):
        return float((p[..., 3] > 127).mean()) * min(p.shape[0] / 300.0, 1.0)

    best = max((stood(p) for p in leaves), key=filled)
    out = _blade(best, size) if blade else cv2.resize(best, size, interpolation=cv2.INTER_AREA)
    out[..., 3] = np.where(out[..., 3] > 110, 255, 0)
    return bleed(out)


def even_light(rgba: np.ndarray, target: float = LEAF_LIGHT, share: float = 0.7) -> np.ndarray:
    """The same leaves, brought `share` of the way to a mean brightness of `target`.

    A dark leaf is brightened half by its own colour and half by plain light, as the sheen on
    it does: by its own colour alone a deep green turns neon."""
    v = rgba[..., :3] / 255.0
    linear = np.where(v <= 0.04045, v / 12.92, ((v + 0.055) / 1.055) ** 2.4)
    seen = linear[rgba[..., 3] > 0]
    if not len(seen):
        return rgba
    light = float(seen.mean(axis=0) @ (0.2126, 0.7152, 0.0722))
    gain = (target / max(light, 1e-4)) ** share
    own = min(gain, gain ** 0.5)
    linear = np.clip(linear * own + light * (gain - own), 0.0, 1.0)
    v = np.where(linear <= 0.0031308, linear * 12.92, 1.055 * linear ** (1 / 2.4) - 0.055)
    return np.dstack([(v * 255).round().astype(np.uint8), rgba[..., 3]])


def card(kind: str, png: bytes) -> bytes | None:
    """The card for one kind of plant from the sheet `fetch-assets` stored, or None where the
    sheet has no whole leaf on it (the card is then drawn, as it is without the sheet)."""
    import io

    from PIL import Image

    leaves = leaves_in(np.asarray(Image.open(io.BytesIO(png)).convert("RGBA")))
    if not leaves:
        return None
    if kind in SINGLE:
        done = single(leaves, blade=kind == "strap")
    else:
        done = spray(leaves, LEAF_SHARE.get(kind, 0.1), seed=sum(map(ord, kind)))
    out = io.BytesIO()
    Image.fromarray(even_light(done), "RGBA").save(out, "PNG", optimize=True)
    return out.getvalue()
