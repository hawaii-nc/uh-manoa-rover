"""Windows stacked in upright strips, and columns cast into the wall between them.

What a style sheet can say, each read off a photograph:

    wall_columns:                    # the plan draws a column set in a wall as a break in it, just
      under_m: 0.6                   # like a narrow window; where a photograph shows no windows of
      flared:                        # that width, breaks narrower than this are wall. On some
        levels: [1]                  # floors they stand out from it, wider at the top
        foot_m: [0.64, 0.3]          # [wide, out] at the ground
        head_m: [1.2, 0.8]           # and under what they carry
        to_m: 3.4                    # up to this height over the ground floor
        color: '#9c7b5f'
    spandrel: '#aab6bf'              # the wall over and under a window, above the ground floor
    jambs: {wide_m: 0.3, out_m: 0.05, color: '#b3b2a0'}     # an upright band beside each window
    blades:                          # upright sun blades before the windows, turned group by group
      every_m: 0.25
      color: '#dcdbd6'
      shut: 0.5                      # the share of groups turned flat, a ribbed sheet
      gone: 0.15                     # and of those taken away, where the window shows
      cooler: '#c9cac6'              # colour of the air conditioner some of those have
"""

from __future__ import annotations

import math

import numpy as np

from .meshkit import stable_seed

GROUP_M = 1.9                # blades that turn together: counted off UH photo 1158_05
GUESS = "which groups of sun blades are shut, open or taken away, and which windows then have an "\
        "air conditioner"


def check(style) -> str | None:
    """What is wrong with a sheet's entries, or None."""
    c = style.wall_columns
    if c is not None:
        if not {"under_m"} <= set(c) <= {"under_m", "flared"} or not 0.1 < c["under_m"] <= 1.0:
            return "wall_columns needs under_m (0.1-1 m), and maybe flared"
        f = c.get("flared")
        if f is not None and (set(f) != {"levels", "foot_m", "head_m", "to_m", "color"}
                              or len(f["foot_m"]) != 2 or len(f["head_m"]) != 2):
            return "flared columns need levels, foot_m and head_m ([wide, out]), to_m and color"
    j = style.jambs
    if j is not None and (set(j) != {"wide_m", "out_m", "color"} or not 0 < j["out_m"] <= 0.5):
        return "jambs need wide_m, out_m (0-0.5 m) and color"
    v = style.blades
    if v is not None and (not {"every_m", "color", "shut", "gone"} <= set(v) <= {
            "every_m", "color", "shut", "gone", "cooler"} or v["shut"] + v["gone"] > 1
            or not 0.08 <= v["every_m"] <= 1.0):
        return "blades need every_m (0.08-1 m), color, shut and gone (shares), and maybe a cooler"
    return None


def columns(runs, spec: dict) -> tuple[list, list]:
    """A wall's runs with its columns made wall, and where along it they stand."""
    out, found = [], []
    for kind, lo, hi, posts in runs:
        if kind == "glass" and hi - lo < spec["under_m"]:
            found.append((lo + hi) / 2)
            kind, posts = "wall", []
        out.append((kind, lo, hi, posts))
    return out, found


def run_through(floors: dict, order: list, apart: float = 0.7) -> dict[int, list]:
    """The piers a storey's sheet leaves out, though they stand both under it and over it."""
    missing: dict = {}
    for low, n, up in zip(order[:-2], order[1:-1], order[2:], strict=True):
        here = [p.centroid for p in floors[n].piers]
        over = [p.centroid for p in floors[up].piers if p.area < 1.2]
        for p in floors[low].piers:
            c = p.centroid
            if p.area < 1.2 and any(c.distance(q) < apart for q in over) \
                    and not any(c.distance(q) < apart for q in here):
                missing.setdefault(n, []).append(p)
    return missing


def _slab(m, at, s0, s1, za, zb, out) -> None:
    m.quad(at(s0, za, out), at(s1, za, out), at(s1, zb, out), at(s0, zb, out))
    m.quad(at(s0, za), at(s0, za, out), at(s0, zb, out), at(s0, zb))
    m.quad(at(s1, za, out), at(s1, za), at(s1, zb), at(s1, zb, out))
    m.quad(at(s0, zb, out), at(s1, zb, out), at(s1, zb), at(s0, zb))
    m.quad(at(s0, za), at(s1, za), at(s1, za, out), at(s0, za, out))


def flared(b, spec: dict, places, at, base: float) -> None:
    """Columns wider and further out at the top than at the foot."""
    skin = b.scene.mesh(b.group, "building", b.scene.color_material(
        "flared", spec["color"], roughness=0.9, texture="plaster", tint=True))
    (w0, o0), (w1, o1) = spec["foot_m"], spec["head_m"]
    top = b.grade + spec["to_m"]
    for s in places:
        a, c, d, e = (at(s - w0 / 2, base, o0), at(s + w0 / 2, base, o0),
                      at(s + w1 / 2, top, o1), at(s - w1 / 2, top, o1))
        skin.quad(a, c, d, e)
        skin.quad(at(s - w0 / 2, base), a, e, at(s - w1 / 2, top))
        skin.quad(c, at(s + w0 / 2, base), at(s + w1 / 2, top), d)
        b.count["piers"] += 1


def jambs(b, spec: dict, runs, length: float, at, z0: float, z1: float) -> None:
    """The bands beside the windows of one storey, joined where two windows are close."""
    skin = b.scene.mesh(b.group, "building", b.scene.color_material(
        "jamb", spec["color"], roughness=0.9, texture="plaster", tint=True))
    wide = spec["wide_m"]
    glass = [(lo, hi) for kind, lo, hi, _ in runs if kind == "glass"]
    bands: list = []
    for lo, hi in sorted([(lo - wide, lo) for lo, _ in glass] + [(hi, hi + wide)
                                                                for _, hi in glass]):
        if bands and lo < bands[-1][1] + 0.02:
            bands[-1][1] = max(hi, bands[-1][1])
        else:
            bands.append([lo, hi])
    for lo, hi in bands:
        for s, t in glass:                       # never over a pane
            if s < hi and t > lo:
                lo, hi = (t, hi) if lo >= s - 1e-6 else (lo, s)
        lo, hi = max(lo, 0.0), min(hi, length)
        if hi - lo > 0.04:
            _slab(skin, at, lo, hi, z0, z1, spec["out_m"])


def blades(b, spec: dict, at, rect, lo: float, hi: float, za: float, zb: float, yaw: float) -> None:
    """Upright blades before one window. Turned flat they close it; turned out they stand at 50
    degrees; and here and there a group has been taken away."""
    skin = b.scene.mesh(b.group, "window", b.scene.color_material(
        "blade", spec["color"], roughness=0.6))
    wide = spec["every_m"]
    n = max(1, round((hi - lo) / GROUP_M))
    group = (hi - lo) / n
    x, y, _ = at(lo, za)
    rng = np.random.default_rng(stable_seed("blades", round(x, 1), round(y, 1), round(za, 1)))
    along = (math.cos(0.87) * wide * 0.96, math.sin(0.87) * wide * 0.96)
    for g in range(n):
        s0, k = lo + g * group, max(1, round(group / wide))
        state, step = rng.random(), group / k
        if state < spec["gone"]:
            if "cooler" in spec and rng.random() < 0.6:
                mesh = b.scene.mesh(b.group, "building", b.scene.color_material(
                    "cooler", spec["cooler"], roughness=0.5))
                mesh.box(at(s0 + group * rng.uniform(0.3, 0.7), za + 0.02, 0.05),
                         (0.66, 0.6, 0.42), yaw)
            continue
        for i in range(k):
            s = s0 + i * step
            if state < spec["gone"] + spec["shut"]:      # each blade laps over the next
                skin.quad(at(s, za, 0.03), at(s + step, za, 0.075), at(s + step, zb, 0.075),
                          at(s, zb, 0.03))
                skin.quad(at(s + step, za, 0.075), at(s + step, za, 0.03),
                          at(s + step, zb, 0.03), at(s + step, zb, 0.075))
            else:
                p, q = (s, 0.02), (s + along[0], 0.02 + along[1])
                skin.quad(at(p[0], za, p[1]), at(q[0], za, q[1]), at(q[0], zb, q[1]),
                          at(p[0], zb, p[1]))
                skin.quad(at(q[0], za, q[1] - 0.012), at(p[0], za, p[1] - 0.012),
                          at(p[0], zb, p[1] - 0.012), at(q[0], zb, q[1] - 0.012))
    b.count["blades_m"] = b.count.get("blades_m", 0.0) + (hi - lo)
