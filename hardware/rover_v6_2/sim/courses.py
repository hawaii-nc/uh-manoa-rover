"""Test courses and what the rover is told to do on each. run_tests.py drives them, replay_page.py shows them."""
import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tyre as T  # noqa: E402
from surfaces import SURFACES, bumps  # noqa: E402

X0, WIDE = -1.0, 3.0


def course(kind="concrete", length=9.0, cell=0.01, wet=False, shape=None, seed=0, wide=WIDE, grip=None):
    """A strip along x, starting 1 m behind the rover. shape(x, y) adds ramps, lips, holes (metres)."""
    nx, ny = int(length / cell) + 1, int(wide / cell) + 1
    s = SURFACES[kind]
    H = bumps(kind, nx, ny, cell, seed)
    x = X0 + np.arange(nx) * cell
    y = -wide / 2 + np.arange(ny) * cell
    H *= np.clip((x - 0.35) / 0.4, 0, 1)[:, None]                                  # flat where it starts
    if shape is not None:
        H = H + shape(x[:, None], y[None, :])
    mu = grip or s["grip"] * (s["wet"] if wet else 1)
    g = T.Ground(H, X0, -wide / 2, cell, mu, s["drag"])
    g.look = kind + ("_wet" if wet else "")
    return g


def ramp(grade, start=1.0, run=5.0):
    return lambda x, y: np.clip(x - start, 0, run) * grade + 0 * y


def lip(h, at=1.5, long=99.0, side=None, skew=0.0):
    """A step up of h, `long` metres long. side: +1 or -1 for one wheel only. skew: degrees off square."""
    k = math.tan(math.radians(skew))

    def f(x, y):
        u = x + k * y - at
        z = np.where((u >= 0) & (u < long), h, 0.0)
        return z if side is None else z * (y * side > 0.0)
    return f


def root(h, at=1.5, w=0.10):
    return lambda x, y: h * np.sqrt(np.clip(1 - ((x + 0.2 * y - at) / (w / 2)) ** 2, 0, 1))


def slabs(h, seed=3, size=1.2):
    """Pavement slabs lifted by roots: each slab higher or lower than the next by up to h, some tilted."""
    rng = np.random.default_rng(seed)
    lev, tl = rng.uniform(-h / 2, h / 2, 20), rng.uniform(-0.012, 0.012, 20)

    def f(x, y):
        i = np.clip(((x - 0.9) / size).astype(int), 0, 19)
        return np.where(x > 0.9, lev[i] + tl[i] * y, 0.0)
    return f


def cross(slope):
    """Path that leans sideways, blending in over 1 m."""
    return lambda x, y: -y * slope * np.clip(x - 0.6, 0, 1)


def line(v=0.45, until=None, stop_at=None, estop_at=None):
    """Drive straight along y = 0. until: metres. stop_at: (x, seconds) stop, wait, go on. estop_at: x where the red button is hit."""
    def drive(r, mem):
        x, y, a = r.pose
        c = -3.0 * y - 2.2 * a
        if v < 0:
            c = 3.0 * y - 2.2 * a
        if estop_at is not None and x > estop_at:
            mem.setdefault("hit", (r.t, x))
            r.estop = True
            return 0.0, 0.0
        if stop_at and x > stop_at[0] and r.t < mem.setdefault("wait", r.t + stop_at[1]):
            return 0.0, 0.0
        if until is not None and x > until:
            mem["done"] = True
            return 0.0, c
        return v, c
    return drive


def circle(curve, after=0.3, v=0.45):
    return lambda r, mem: (v, curve if r.t > after else 0.0)


def slalom(v=0.45):
    return lambda r, mem: (v, 1.05 * math.sin(2 * math.pi * r.t / 7.5))


# id: (group, what it says, ground maker, driver, seconds, loads to try)
L4, L2 = (0, 10, 20, 30), (20,)
TESTS = {}
for _k in SURFACES:
    TESTS[_k] = ("Surfaces", SURFACES[_k]["say"], (lambda k=_k: course(k, seed=2)), line(until=6.5), 24, L4)
TESTS.update({
    "concrete_wet": ("Surfaces", "Wet concrete", lambda: course("concrete", wet=True), line(until=6.5), 24, L4),
    "grass_wet": ("Surfaces", "Wet grass", lambda: course("grass", wet=True, seed=2), line(until=6.5), 30, L4),
    "slabs": ("Bumps", "Pavement slabs lifted by roots, 20 mm", lambda: course("concrete", cell=0.005, shape=slabs(0.020)), line(until=6.5), 24, (0, 20, 30)),
    "lip13": ("Bumps", "13 mm lip, both wheels", lambda: course("concrete", 6, 0.005, shape=lip(0.013)), line(until=3.5), 14, L4),
    "lip13_one": ("Bumps", "13 mm lip, left wheels only", lambda: course("concrete", 6, 0.005, shape=lip(0.013, side=1)), line(until=3.5), 14, (0, 20, 30)),
    "lip20": ("Bumps", "20 mm lip", lambda: course("concrete", 6, 0.005, shape=lip(0.020)), line(until=3.5), 14, (0, 20, 30)),
    "root30": ("Bumps", "30 mm tree root, at an angle", lambda: course("concrete", 6, 0.005, shape=root(0.030)), line(until=3.5), 14, (0, 20, 30)),
    "hole25": ("Bumps", "Hole, 25 mm deep, 200 mm long", lambda: course("concrete", 6, 0.005, shape=lip(-0.025, long=0.2)), line(until=3.5), 14, (0, 20, 30)),
    "drop35": ("Bumps", "Drops off a 35 mm edge", lambda: course("concrete", 6, 0.005, shape=lip(-0.035)), line(until=3.5), 14, (20,)),
    "curb150": ("Bumps", "Drives at a 150 mm curb", lambda: course("concrete", 6, 0.005, shape=lip(0.150, at=1.2)), line(until=3.5), 8, (20,)),
    "up83": ("Slopes", "Up a wheelchair ramp (8.3 %), stops halfway, goes on", lambda: course("concrete", 9, shape=ramp(0.083)), line(until=6.2, stop_at=(3.0, 3.0)), 28, L4),
    "down83": ("Slopes", "Down a wheelchair ramp (8.3 %)", lambda: course("concrete", 9, shape=ramp(-0.083)), line(until=6.2), 24, L4),
    "up83_wet": ("Slopes", "Up a wet 8.3 % ramp", lambda: course("concrete", 9, wet=True, shape=ramp(0.083)), line(until=6.2), 28, L4),
    "up15": ("Slopes", "Up a 15 % slope", lambda: course("concrete", 9, shape=ramp(0.15)), line(until=6.2), 30, L4),
    "up15_wet": ("Slopes", "Up a wet 15 % slope", lambda: course("concrete", 9, wet=True, shape=ramp(0.15)), line(until=6.2), 30, L4),
    "grass_up10": ("Slopes", "Up a 10 % grass bank", lambda: course("grass", 9, shape=ramp(0.10), seed=2), line(until=6.2), 34, L4),
    "cross8": ("Slopes", "Along a path that leans 8 % sideways", lambda: course("concrete", 9, shape=cross(0.08)), line(until=6.5), 24, (0, 20, 30)),
    "estop": ("Stopping", "Red button at full speed, flat", lambda: course("concrete", 6), line(estop_at=1.5), 9, (0, 20, 30)),
    "estop_down83": ("Stopping", "Red button going down an 8.3 % ramp", lambda: course("concrete", 9, shape=ramp(-0.083)), line(estop_at=2.5), 14, (0, 20, 30)),
    "estop_down83_wet": ("Stopping", "Red button going down a wet 8.3 % ramp", lambda: course("concrete", 9, wet=True, shape=ramp(-0.083)), line(estop_at=2.5), 14, (0, 20, 30)),
    "estop_down15_wet": ("Stopping", "Red button going down a wet 15 % slope", lambda: course("concrete", 9, wet=True, shape=ramp(-0.15)), line(estop_at=2.5), 14, (0, 20, 30)),
    "side_load": ("Uneven loads", "20 kg pushed to one side of the crate, flat path", lambda: course("bricks", seed=2), line(until=6.5), 24, (20,)),
    "side_load_cross8": ("Uneven loads", "20 kg pushed to the low side, path leans 8 %", lambda: course("concrete", 9, shape=cross(0.08)), line(until=6.5), 24, (20,)),
    "side_load_lip13": ("Uneven loads", "20 kg on one side, 13 mm lip on that side", lambda: course("concrete", 6, 0.005, shape=lip(0.013, side=-1)), line(until=3.5), 14, (20,)),
    "tall_load_lip13": ("Uneven loads", "20 kg stacked high, 13 mm lip", lambda: course("concrete", 6, 0.005, shape=lip(0.013)), line(until=3.5), 14, (20,)),
    "circle": ("Turning", "Full lock, round and round", lambda: course("concrete", 5, wide=5), circle(9.0), 16, (0, 20, 30)),
    "slalom": ("Turning", "Slalom", lambda: course("concrete", 9, wide=5), slalom(), 17, (0, 20, 30)),
})

SIDE = dict(payload_y=-0.08)                                                       # m, the middle of the groceries is this far to the right of the crate's middle
OPTIONS = {"side_load": SIDE, "side_load_cross8": dict(payload_y=0.08), "side_load_lip13": SIDE, "tall_load_lip13": dict(payload_z=0.20)}
