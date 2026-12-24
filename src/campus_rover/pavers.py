"""Paving and block tiles drawn for this project: `python -m campus_rover.pavers` writes them again.

What each one shows was read off eye-level photographs of UH's walks (the owner's own, taken in
2026 and kept out of the repository): how the pieces are laid, how large they are against a shoe
or a 20 cm paver, how dark the joint is and how far one piece differs from the next. The colour of
the whole comes from `paving.yaml`; only `slate` carries hues, because there every stone has its
own, and they are balanced so that together they add none.

| Tile | Pieces | Seen at |
|---|---|---|
| `herringbone` | 20 x 10 cm bricks laid slantwise, open dark joints | Campus Center plaza |
| `slate` | split stone in courses of 30 cm | the covered walk past the ballroom |
| `aggregate` | washed pebbles of about a centimetre in concrete | Legacy Path |
| `floor_tile` | 30 cm clay tiles | Sakamaki Hall's passages |
| `split_block` | a wall: 40 x 20 cm concrete blocks, broken face out | Art Building |
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

PX = 1024
# Split stone, as shares of the mean colour: grey-blue, grey-green, sand, rust, pale, dark.
STONES = ((0.80, 0.90, 1.02), (0.86, 0.93, 0.84), (1.30, 1.10, 0.84), (1.32, 0.94, 0.64),
          (1.18, 1.16, 1.10), (0.56, 0.62, 0.68))
STONE_SHARE = (0.24, 0.24, 0.20, 0.09, 0.15, 0.08)


def _grid(size_m: float, px: int):
    at = (np.arange(px) + 0.5) * size_m / px
    return np.meshgrid(at, at)


def _noise(px: int, cells: int, rng) -> np.ndarray:
    """Smooth noise in -1..1 that tiles: random values on a grid, eased between."""
    v = rng.uniform(-1, 1, (cells, cells))
    t = np.arange(px) * cells / px
    i = t.astype(int)
    f = t - i
    f = f * f * (3 - 2 * f)
    j = (i + 1) % cells
    rows = v[i] * (1 - f)[:, None] + v[j] * f[:, None]
    return rows[:, i] * (1 - f) + rows[:, j] * f


def _by_piece(cx, cy, size_m: float, rng, table: int = 4096) -> np.ndarray:
    """A number in 0..1 for the piece whose middle is (cx, cy), the same where the tile wraps."""
    n = 1000
    i = np.round(cx / size_m * n).astype(int) % n
    j = np.round(cy / size_m * n).astype(int) % n
    return rng.uniform(0, 1, table)[(i * 7919 + j * 104729) % table]


def _joint(edge_m, half_m: float, soft_m: float = 0.0015) -> np.ndarray:
    """1 on the piece, 0 in the joint, from the distance to the piece's own edge."""
    return np.clip((edge_m - half_m) / soft_m, 0, 1)


def herringbone(px: int = PX, brick: float = 0.10) -> tuple[np.ndarray, float]:
    """Bricks twice as long as wide, laid at 45 degrees to the walk. Twelve of the pattern's
    short periods make a square tile that repeats without a seam."""
    rng = np.random.default_rng(3)
    size = 12 * brick * 2 ** 0.5
    x, y = _grid(size, px)
    u, v = (x + y) / (2 ** 0.5 * brick), (y - x) / (2 ** 0.5 * brick)
    i, j = np.floor(u), np.floor(v)
    kind = (i - j) % 4                       # 0, 1: the halves of a flat one; 2, 3: of a tall one
    flat = kind < 2
    u0 = np.where(kind == 1, i - 1, i)
    v0 = np.where(kind == 2, j - 1, j)
    a, b = u - u0, v - v0                    # inside the brick, in brick widths
    wide, tall = np.where(flat, 2.0, 1.0), np.where(flat, 1.0, 2.0)
    edge = np.minimum(np.minimum(a, wide - a), np.minimum(b, tall - b)) * brick
    mu, mv = (u0 + wide / 2) * brick, (v0 + tall / 2) * brick
    one = _by_piece((mu - mv) / 2 ** 0.5, (mu + mv) / 2 ** 0.5, size, rng)
    face = 0.90 + 0.20 * one + 0.05 * _noise(px, 9, rng) + rng.normal(0, 0.025, (px, px))
    lay = _joint(edge, 0.0035)
    return face * lay + 0.26 * (1 - lay), size


def floor_tile(px: int = PX, side: float = 0.30) -> tuple[np.ndarray, float]:
    rng = np.random.default_rng(5)
    size = 8 * side
    x, y = _grid(size, px)
    i, j = np.floor(x / side), np.floor(y / side)
    a, b = x - i * side, y - j * side
    edge = np.minimum(np.minimum(a, side - a), np.minimum(b, side - b))
    one = _by_piece((i + 0.5) * side, (j + 0.5) * side, size, rng)
    worn = np.clip(_noise(px, 5, rng) + 0.5 * _noise(px, 13, rng), 0, 1)
    face = 0.96 + 0.10 * one - 0.22 * worn + rng.normal(0, 0.02, (px, px))
    lay = _joint(edge, 0.005, 0.003)
    return face * lay + 0.62 * (1 - lay), size


def slate(px: int = PX, course: float = 0.30) -> tuple[np.ndarray, float]:
    """Split stone in straight courses, each stone cut to its own length and a little askew."""
    rng = np.random.default_rng(11)
    size = 8 * course
    x, y = _grid(size, px)
    row = np.floor(y / course).astype(int)
    b = y - row * course
    edge = np.minimum(b, course - b)
    face = np.zeros((px, px, 3))
    kinds = np.asarray(STONES)
    for r in range(8):
        cuts = np.cumsum(rng.uniform(0.22, 0.58, 6))
        cuts = cuts / cuts[-1] * size + rng.uniform(0, size)
        lean = rng.uniform(-0.10, 0.10, 6)
        here = row == r
        along = x[here]
        up = b[here] - course / 2
        left = (along[None] - cuts[:, None] - lean[:, None] * up[None]) % size
        k = np.argmin(left, axis=0)                      # the cut this spot stands right of
        right = (cuts[(k + 1) % 6] + lean[(k + 1) % 6] * up - along) % size
        edge[here] = np.minimum(edge[here], np.minimum(left.min(axis=0), right))
        hue = kinds[rng.choice(len(kinds), 6, p=STONE_SHARE)] * rng.uniform(0.90, 1.10, (6, 1))
        face[here] = hue[k]
    grain = 0.10 * _noise(px, 24, rng) + 0.07 * _noise(px, 90, rng) + rng.normal(0, 0.03, (px, px))
    lay = _joint(edge, 0.004, 0.003)[..., None]
    out = face * (1 + grain)[..., None] * lay + 0.52 * (1 - lay)
    return out / out.mean(axis=(0, 1)), size             # the stones together add no hue


def aggregate(px: int = PX, size: float = 2.0, pebble: float = 0.011) -> tuple[np.ndarray, float]:
    """Pebbles washed out of the concrete they were cast in, with a saw cut round each slab."""
    from scipy.spatial import cKDTree

    rng = np.random.default_rng(7)
    n = int((size / pebble) ** 2 * 0.62)
    at = rng.uniform(0, size, (n, 2))
    x, y = _grid(size, px)
    d, k = cKDTree(at, boxsize=size).query(np.c_[x.ravel(), y.ravel()], k=1, workers=2)
    d, k = d.reshape(px, px), k.reshape(px, px)
    stone = rng.choice([0.62, 0.84, 1.0, 1.12, 1.3], n, p=[0.16, 0.24, 0.3, 0.2, 0.1])
    out = np.where(d < pebble * 0.46, stone[k], 0.86) + 0.07 * _noise(px, 7, rng)
    edge = np.minimum(np.minimum(x, size - x), np.minimum(y, size - y))
    return np.where(edge < 0.004, 0.45, out), size


def split_block(px: int = PX, tall: float = 0.20) -> tuple[np.ndarray, float]:
    """Concrete blocks split in two at the works, the broken side out: every face is rough and
    catches the light its own way, and each course stands half a block over the last."""
    rng = np.random.default_rng(13)
    size = 8 * tall
    x, y = _grid(size, px)
    row = np.floor(y / tall)
    along = (x + (row % 2) * tall) % size
    k = np.floor(along / (2 * tall))
    a, b = along - k * 2 * tall, y - row * tall
    edge = np.minimum(np.minimum(a, 2 * tall - a), np.minimum(b, tall - b))
    one = _by_piece((k + 0.5) * 2 * tall - (row % 2) * tall, (row + 0.5) * tall, size, rng)
    broken = 0.6 * _noise(px, 28, rng) + 0.7 * _noise(px, 64, rng) + 0.5 * _noise(px, 150, rng)
    # lit from above: a lump is bright over its top edge and dark under it
    lumps = np.clip((broken - np.roll(broken, -5, axis=0)) * 0.55, -0.3, 0.3)
    face = 0.94 + 0.12 * one + 0.07 * broken + lumps + rng.normal(0, 0.03, (px, px))
    lay = _joint(edge + 0.0012 * broken, 0.005, 0.003)
    return face * lay + 0.74 * (1 - lay), size


TILES = {"herringbone": herringbone, "slate": slate, "aggregate": aggregate,
         "floor_tile": floor_tile, "split_block": split_block}


def encode(tile: np.ndarray, middle: float = 0.55) -> np.ndarray:
    """Light to picture bytes, the mean set to `middle` so that a bright piece still fits;
    whoever draws with the tile divides by its mean (`world.tile_mean`)."""
    v = np.clip(tile / tile.mean() * middle, 0, 1)
    v = np.where(v <= 0.0031308, v * 12.92, 1.055 * np.maximum(v, 1e-9) ** (1 / 2.4) - 0.055)
    return (v * 255 + 0.5).astype(np.uint8)


def write(folder: Path) -> dict[str, float]:
    from PIL import Image

    out = {}
    for name, draw in TILES.items():
        tile, size = draw()
        Image.fromarray(encode(tile)).save(folder / f"{name}.jpg", quality=86)
        out[name] = round(size, 4)
    return out


if __name__ == "__main__":
    print(write(Path(__file__).parent / "textures"))
