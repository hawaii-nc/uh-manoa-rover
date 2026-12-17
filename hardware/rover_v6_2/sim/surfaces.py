"""What the rover drives on: grip, rolling drag and how bumpy. One place, so a measured number replaces a guess everywhere.

grip     the LOW end of the range in src/campus_rover/physics.py (typical values for rubber, not measured at UH), times its wet factor
drag     rolling drag as a share of the load. Hard ground: a wheelchair air tyre measured 0.0093 on concrete and 0.0140 on packed
         dirt (Dickey, RESNA 2018); doubled for a wheel a quarter of the size, plus some. Grass and gravel: guesses, no data found
bumps    height from the 5th to the 95th percentile, mm, and the size of a bump, m
"""
import numpy as np
from scipy.ndimage import gaussian_filter

SURFACES = {                #  grip  drag   bumps mm, size m      wet factor on grip
    "concrete": dict(grip=0.60, drag=0.025, mm=1.0, size=0.30, wet=0.65, say="Smooth concrete"),
    "asphalt": dict(grip=0.70, drag=0.028, mm=3.0, size=0.06, wet=0.65, say="Asphalt"),
    "bricks": dict(grip=0.50, drag=0.030, mm=3.0, size=0.0, wet=0.60, say="Brick pavers"),
    "dirt": dict(grip=0.40, drag=0.045, mm=14.0, size=0.14, wet=0.55, say="Packed dirt"),
    "grass": dict(grip=0.30, drag=0.100, mm=22.0, size=0.18, wet=0.70, say="Grass"),
    "gravel": dict(grip=0.45, drag=0.120, mm=15.0, size=0.035, wet=0.85, say="Loose gravel"),
}


def bumps(kind, nx, ny, cell, seed=0):
    """A patch of that surface, metres, middle at zero."""
    s, rng = SURFACES[kind], np.random.default_rng(seed)
    if kind == "bricks":                                                         # 100 x 200 mm pavers laid in a running bond, 8 mm joints, each a bit high or low
        H = np.zeros((nx, ny))
        a, b = round(0.10 / cell), round(0.20 / cell)
        j = max(1, round(0.008 / cell))
        for i in range(0, nx, a):
            off = (i // a % 2) * b // 2
            for k in range(-off, ny, b):
                H[i:i + a - j, max(k, 0):max(k + b - j, 0)] = rng.normal(0, s["mm"] / 3300) + 0.003
        return gaussian_filter(H, 0.4) - 0.003
    H = gaussian_filter(rng.normal(size=(nx, ny)), s["size"] / cell / 2.5, mode="wrap")
    lo, hi = np.percentile(H, (5, 95))
    return (H - H.mean()) * s["mm"] / 1000 / (hi - lo)
