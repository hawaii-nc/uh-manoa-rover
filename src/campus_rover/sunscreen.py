"""What hangs in front of a glass building: a screen of blades on a frame, and a glass canopy.

Both stand clear of the walls, so neither a floor plan nor a footprint has them. A photograph
says that they are there and how they are divided, the lidar how far out and how high.

    veil:
      floors: [3, 6]          # the storeys it hangs in front of
      faces: [n, e, s]        # and the sides
      out_m: 1.3              # clear of the wall (lidar)
      bay_m: 2.8              # between uprights
      blades: 7
      span: [0.25, 0.82]      # the blades' part of a storey, the rest is left open
      drop_m: 0.4             # the rails run this far under the floors
      color: '#e9e7dd'

    glass_canopy:
    - z: [4.7, 4.2]           # height over the ground floor, at the wall and at the outer edge
      line: [[E, N, E, N], ...]     # a point at the wall and the one opposite, along the canopy
      post_m: 4.5             # Y-shaped posts, `post_at` of the way out
"""

from __future__ import annotations

import math

import numpy as np
from shapely.geometry import LineString, Polygon
from shapely.ops import unary_union

from .meshkit import polygon_rings
from .style import BEARINGS

GUESS = ("where the canopy's posts stand along it: a photograph shows the posts and their shape, "
         "nothing maps them")
PLANK_M = 0.46               # the canopy's frosted planks and the clear strips between
RECESS_M = 3.0               # the screen runs straight past a recess narrower than this


def check_veil(v: dict) -> str | None:
    need = {"floors", "faces", "out_m", "bay_m", "blades", "span", "color"}
    if not need <= set(v) <= need | {"drop_m"}:
        return f"veil needs {sorted(need)}"
    if not all(f in BEARINGS for f in v["faces"]):
        return "veil faces are bearings"
    if not 0 <= v["span"][0] < v["span"][1] <= 1:
        return "veil span is two shares of a storey"
    return None


def check_canopy(c: dict) -> str | None:
    if not {"z", "line"} <= set(c) <= {"z", "line", "post_m", "post_at"}:
        return "glass_canopy needs z and line"
    if len(c["z"]) != 2 or len(c["line"]) < 2 or any(len(p) != 4 for p in c["line"]):
        return "glass_canopy: z is [at the wall, outside], line is [[E, N, E, N], ...]"
    return None


def veil_lines(rooms, spec: dict) -> list:
    """Where the screen runs in front of one storey: straight pieces, outward to the right."""
    whole = unary_union(rooms) if isinstance(rooms, (list, tuple)) else rooms
    half = RECESS_M / 2
    whole = whole.buffer(half, join_style=2).buffer(-half, join_style=2).simplify(0.3)
    out = []
    for p in getattr(whole, "geoms", [whole]):
        if p.is_empty or p.area < 20:
            continue
        ring = polygon_rings(Polygon(p.exterior).buffer(spec["out_m"], join_style=2)
                             .simplify(0.2))[0]
        for a, b in zip(ring, ring[1:] + ring[:1], strict=True):
            length = math.dist(a, b)
            if length < 0.8:
                continue
            n = ((b[1] - a[1]) / length, -(b[0] - a[0]) / length)
            if any(n[0] * BEARINGS[f][0] + n[1] * BEARINGS[f][1] > 0.72 for f in spec["faces"]):
                out.append((a, b))
    return out


def veil(scene, group: str, rooms: dict, floor_z, spec: dict) -> float:
    """Rails, uprights and blades in front of a run of storeys. `rooms`: floor to polygon.
    Returns the length of screen drawn, all storeys together."""
    steel = scene.mesh(group, "building", scene.color_material(
        "screen", spec["color"], roughness=0.5, metallic=0.1))
    drop, out = spec.get("drop_m", 0.0), spec["out_m"]
    lines = {n: veil_lines(rooms[n], spec) for n in range(spec["floors"][0], spec["floors"][1] + 1)
             if n in rooms}
    total = 0.0
    for n, here in lines.items():
        lo, hi = floor_z(n) - drop, floor_z(n + 1) - drop
        above = unary_union([LineString(e).buffer(0.25) for e in lines.get(n + 1, [])])
        for a, b in here:
            length = math.dist(a, b)
            u = ((b[0] - a[0]) / length, (b[1] - a[1]) / length)
            nx, ny, yaw = u[1], -u[0], math.atan2(u[1], u[0])
            mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
            k = max(1, round(length / spec["bay_m"]))
            # a rail under the storey, and one over it unless the next storey's stands there
            rails = [lo] if above.buffer(0.05).contains(LineString((a, b))) else [lo, hi]
            for z in rails:
                steel.box((*mid, z - 0.13), (length + 0.1, 0.1, 0.26), yaw)
                for i in range(k + 1):            # the brackets that hold it off the wall
                    s = min(max(length * i / k, 0.06), length - 0.06)
                    x, y = a[0] + u[0] * s - nx * out / 2, a[1] + u[1] * s - ny * out / 2
                    steel.box((x, y, z - 0.12), (0.08, out, 0.16), yaw)
            for i in range(k + 1):
                s = min(max(length * i / k, 0.05), length - 0.05)
                steel.box((a[0] + u[0] * s, a[1] + u[1] * s, lo), (0.09, 0.12, hi - lo - 0.1), yaw)
            for z in np.linspace(lo + spec["span"][0] * (hi - lo), lo + spec["span"][1] * (hi - lo),
                                 spec["blades"]):
                c = [(e[0] + nx * w, e[1] + ny * w, z + h) for e, w, h in
                     ((a, 0.16, -0.03), (b, 0.16, -0.03), (b, -0.02, 0.03), (a, -0.02, 0.03))]
                steel.quad(*c)
                steel.quad(*[(x, y, h - 0.02) for x, y, h in c[::-1]])
                steel.quad((*c[0][:2], c[0][2] - 0.02), (*c[1][:2], c[1][2] - 0.02), c[1], c[0])
            total += length
    return total


def _beam(mesh, p, q, r: float) -> None:
    """A round pipe between two points, six-sided."""
    p, q = np.asarray(p, float), np.asarray(q, float)
    d = (q - p) / max(float(np.linalg.norm(q - p)), 1e-9)
    side = np.cross(d, (0.0, 0.0, 1.0) if abs(d[2]) < 0.95 else (1.0, 0.0, 0.0))
    side /= np.linalg.norm(side)
    up = np.cross(side, d)
    ring = [side * math.cos(t) * r + up * math.sin(t) * r for t in np.arange(6) * math.pi / 3]
    for i in range(6):
        j = (i + 1) % 6
        mesh.quad(*[tuple(v) for v in (p + ring[j], p + ring[i], q + ring[i], q + ring[j])])


def canopy(scene, group: str, spec: dict, base: float, ground_z) -> int:
    """Frosted glass planks across a strip, on pipes held up by Y-shaped posts. Returns the
    number of posts."""
    frosted = scene.mesh(group, "roof", scene.color_material(
        "frosted", "#cfe0db", roughness=0.35))
    clear = scene.mesh(group, "roof", scene.color_material(
        "clear_glass", "#7f9a93", roughness=0.1, ior=1.5))
    steel = scene.mesh(group, "building", scene.color_material(
        "pipe", "#cfd0cc", roughness=0.45, metallic=0.1))
    pts = np.asarray(spec["line"], float)
    inner, outer = pts[:, :2], pts[:, 2:]
    z_in, z_out = base + spec["z"][0], base + spec["z"][1]
    size = np.hypot(*np.diff((inner + outer) / 2, axis=0).T)
    along = np.concatenate([[0.0], np.cumsum(size)])

    def at(s: float, t: float, lift: float = 0.0):
        """`s` metres along the middle, `t` from the wall (0) to the outer edge (1)."""
        i = [np.interp(s, along, inner[:, k]) for k in (0, 1)]
        o = [np.interp(s, along, outer[:, k]) for k in (0, 1)]
        return (i[0] + (o[0] - i[0]) * t, i[1] + (o[1] - i[1]) * t,
                z_in + (z_out - z_in) * t + lift)

    k = max(1, int(along[-1] / PLANK_M))
    step = along[-1] / k
    for i in range(k):
        s0, s1 = i * step + 0.01, (i + 1) * step - 0.01
        mesh, lift = (frosted, 0.0) if i % 2 == 0 else (clear, -0.03)
        c = [at(s0, 0.0, lift), at(s1, 0.0, lift), at(s1, 1.0, lift), at(s0, 1.0, lift)]
        if (c[1][0] - c[0][0]) * (c[3][1] - c[0][1]) < (c[1][1] - c[0][1]) * (c[3][0] - c[0][0]):
            c = c[::-1]
        mesh.quad(*c)
        mesh.quad(*[(x, y, z - 0.02) for x, y, z in c[::-1]])
    for t in (0.2, 0.8):                         # the two pipes the planks lie on
        stops = sorted({*along.tolist(), *np.arange(0.0, along[-1], 2.0).tolist()})
        for a, b in zip(stops[:-1], stops[1:], strict=True):
            _beam(steel, at(a, t, -0.12), at(b, t, -0.12), 0.07)
    if "post_m" not in spec:
        return 0
    n = max(1, round(along[-1] / spec["post_m"]))
    made, t = 0, spec.get("post_at", 0.45)
    for i in range(n):
        s = (i + 0.5) * along[-1] / n
        x, y, z = at(s, t)
        g = float(ground_z(x, y))
        if not math.isfinite(g) or not 2.0 < z - g < 7.0:
            continue
        fork = z - 1.0
        steel.cylinder((x, y, g - 0.2), 0.1, fork - g + 0.2, segments=8)
        for q in (0.2, 0.8):
            _beam(steel, (x, y, fork - 0.05), at(s, q, -0.12), 0.07)
        made += 1
    return made
