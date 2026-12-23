"""What is seen in a window: not one flat colour, but a room with its blind half down.

A wall of identical blue panels is the first thing that says "model". Through real glass by day
the eye sees a dark room, darker towards the ceiling than at the sill where daylight lands, and
no two alike: one has its blind down, the next one half way. The glass keeps the colour read off
the building's photograph; what varies round it, pane by pane, is a marked guess (`GUESS`), and
it is the same guess on every build.
"""

from __future__ import annotations

import numpy as np

from .meshkit import stable_seed

GUESS = "which windows have a blind down and how dark each room is: no photograph shows them all"
BLIND = "#a9a79d"            # an off-white blind, as dark as it looks behind glass
BLIND_SHARE = 0.38           # windows with a blind some way down
FINISH = dict(roughness=0.06, metallic=0.0, ior=1.85)    # two faces of glass: 9 % at a square look


def glass(scene, group: str, color: str):
    return scene.mesh(group, "window", scene.color_material("glass", color, **FINISH))


def blind(scene, group: str):
    return scene.mesh(group, "window", scene.color_material("blind", BLIND, roughness=0.45))


def glaze(at, glass_mesh, blind_mesh, s0: float, s1: float, z0: float, z1: float, out: float,
          uprights=(), blinds: bool = True) -> None:
    """One window from `s0` to `s1` along a wall: a sheet of glass per pane, some with a blind.

    `at(s, z, out)` is the wall's own frame; `uprights` the positions of the bars between
    panes."""
    x, y, _ = at((s0 + s1) / 2, z0, out)
    rng = np.random.default_rng(stable_seed("glazing", round(x, 1), round(y, 1), round(z0, 1)))
    room = rng.uniform(0.62, 1.12)
    drop = rng.choice([0.25, 0.45, 0.7, 1.0]) if blinds and rng.random() < BLIND_SHARE else 0.0
    edges = [s0, *sorted(s for s in uprights if s0 + 0.05 < s < s1 - 0.05), s1]
    for a, b in zip(edges[:-1], edges[1:], strict=True):
        pane = room * rng.uniform(0.9, 1.1)
        corners = [at(a, z0, out), at(b, z0, out), at(b, z1, out), at(a, z1, out)]
        glass_mesh.add(corners, [(0, 1, 2), (0, 2, 3)],
                       shade=[1.12 * pane, 1.12 * pane, 0.62 * pane, 0.62 * pane])
        down = min(1.0, drop * rng.uniform(0.92, 1.08)) if drop else 0.0
        if down and rng.random() < 0.92:
            low = z1 - (z1 - z0) * down
            v = rng.uniform(0.85, 1.05)
            blind_mesh.add([at(a, low, out + 0.004), at(b, low, out + 0.004),
                            at(b, z1, out + 0.004), at(a, z1, out + 0.004)],
                           [(0, 1, 2), (0, 2, 3)], shade=[v, v, 0.8 * v, 0.8 * v])
