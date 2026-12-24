"""The cast concrete frame of a 1960s building: fins, ledges, high strips of window, louvres.

The plan draws the fins and the open floors, and a photograph shows what hangs between them. A
style sheet's `cast` holds one entry for each kind of front. An entry applies to the part of the
building whose highest storey is `top`, which is how two buildings that share one set of sheets
are told apart (Kuykendall Hall: a wing of four storeys, a tower of seven).

    cast:
    - top: 7
      from: 2
      bay_m: 3.05                       # where the plan runs two bays of glass together
      window: [0.55, 3.75]              # sill and head over the floor
      rows: [0.2, 0.2, 0.2, 0.2, 0.2]
      panel: {share: 0.4, color: '#6b7070', right: [s]}   # a blind leaf beside each window
      cooler: {share: 0.8, color: '#c9cbca'}              # an air conditioner in the window
      tips_m: 0.8                       # the fins run on past the roof, cut to a point
      columns: {neck: 0.6, cap_m: 1.6}  # the crosses under it taper, and carry a cap;
                                        # `arms: true` makes it four brackets
    - top: 4
      strips: {wide_m: 2.6, gap_m: 0.4} # windows in what the plan draws as plain wall
      window: [2.4, 3.6]
      screen: {color: '#5a4a38', foot_m: 0.5}   # louvres right across the open floors
      edge: {out_m: 0.8, deep_m: 0.25, every_m: 2.0}      # a beam held clear of the roof
      beam: {z: [-1.4, 0.0], top: [-1.8, 0.5]}  # a beam along every floor and one along the
                                        # roof, as far out as the plan's fins; the glass is behind
"""

from __future__ import annotations

import math

import numpy as np
from shapely.geometry import LineString, Point, Polygon

from . import glazing
from .meshkit import polygon_rings, stable_seed
from .style import BEARINGS

KEYS = {"top", "from", "bay_m", "window", "rows", "panel", "cooler", "tips_m", "columns",
        "strips", "screen", "edge", "beam"}
BLADE_M = 0.14               # louvre blades counted off photo 1192_02: 24 to a 3.3 m opening
GUESS = "which windows have an air conditioner and how far it stands out"


def check(spec: dict) -> str | None:
    """What is wrong with one `cast` entry, or None."""
    if not set(spec) <= KEYS:
        return f"cast: unknown {sorted(set(spec) - KEYS)}"
    if "top" not in spec:
        return "each cast entry needs top, the highest storey of the part it is for"
    window = spec.get("window")
    if window is not None and not (len(window) == 2 and 0 <= window[0] < window[1] <= 6):
        return "cast window is [sill, head] in metres"
    if "strips" in spec and window is None:
        return "cast strips need a window: [sill, head]"
    for key, need in (("strips", {"wide_m", "gap_m"}), ("screen", {"color"}),
                      ("edge", {"out_m", "deep_m", "every_m"}), ("columns", {"neck"}),
                      ("panel", {"share", "color"}), ("beam", {"z", "top"}),
                      ("cooler", {"share", "color"})):
        if key in spec and not need <= set(spec[key]):
            return f"cast {key} needs {sorted(need)}"
    return None


def strips(runs, spec: dict) -> list:
    """Windows of one width in every plain stretch of wall, as many as go in."""
    wide, gap = spec["wide_m"], spec["gap_m"]
    out = []
    for kind, lo, hi, posts in runs:
        bay = 2 * (wide + gap)
        if kind != "wall" or hi - lo < wide + gap:
            out.append((kind, lo, hi, posts))
            continue
        k = 2 * round((hi - lo) / bay) if hi - lo > 0.8 * bay else 1
        k = max(1, k if hi - lo > 0.8 * bay else int((hi - lo) / (wide + gap)))
        step, at = (hi - lo) / k, lo
        for i in range(k):
            a = lo + i * step + gap / 2
            out += [("wall", at, a, []), ("glass", a, a + step - gap, [])]
            at = a + step - gap
        out.append(("wall", at, hi, []))
    return out


def faces(out, bearings) -> bool:
    """Does a wall whose outward normal is `out` look towards one of these bearings?"""
    return any(out[0] * BEARINGS[b][0] + out[1] * BEARINGS[b][1] > 0.69 for b in bearings)


def bays(b, at, rect, bar, lo, hi, za, zb, back, spec, out) -> None:
    """Windows of an office front: a blind leaf on one side, small panes stacked beside it."""
    k = max(1, round((hi - lo) / spec.get("bay_m", hi - lo)))
    step = (hi - lo) / k
    panel, cooler = spec.get("panel"), spec.get("cooler")
    for i in range(k):
        s0, s1 = lo + i * step + (0.1 if i else 0), lo + (i + 1) * step - (0.1 if i < k - 1 else 0)
        if i:
            rect(b.walls, s0 - 0.2, s0, za, zb, -0.03)
        g0, g1 = s0, s1
        if panel:
            wide = (s1 - s0) * panel["share"]
            skin = b.scene.mesh(b.group, "building", b.scene.color_material(
                "leaf", panel["color"], roughness=0.75))
            if faces(out, panel.get("right", [])):
                g1 = s1 - wide
                rect(skin, g1, s1, za, zb, -back + 0.02)
            else:
                g0 = s0 + wide
                rect(skin, s0, g0, za, zb, -back + 0.02)
        glazing.glaze(at, b.glass, b.blind, g0, g1, za, zb, -back, [g0, g1])
        for s in (g0, g1):
            bar(max(s - 0.035, s0), min(s + 0.035, s1), za, zb, back)
        up, ups = 1.0, [0.0, 1.0]
        for share in spec.get("rows", [1.0])[:-1]:
            up -= share
            ups.append(up)
        for v in ups:
            z = za + (zb - za) * v
            bar(g0, g1, max(z - 0.035, za), min(z + 0.035, zb), back)
        if cooler:
            x, y, _ = at((g0 + g1) / 2, za, 0.0)
            rng = np.random.default_rng(stable_seed("cooler", round(x, 1), round(y, 1),
                                                    round(za, 1)))
            if rng.random() < cooler["share"]:
                skin = b.scene.mesh(b.group, "building", b.scene.color_material(
                    "cooler", cooler["color"], roughness=0.5))
                s = g0 + 0.36 if rng.random() < 0.7 else g1 - 0.36
                z = za + (zb - za) * 0.62
                yaw = math.atan2(-out[0], out[1])
                skin.box(at(s, z, 0.05), (0.62, 2 * (back - 0.02) + 0.32, 0.42), yaw)


def horn(mesh, p, z: float, up: float, rooms) -> None:
    """A fin's end above the roof: high at its outer edge, sloping back to the wall."""
    ring = polygon_rings(p.minimum_rotated_rectangle)[0]
    far = [rooms.distance(Point(q)) for q in ring]
    order = sorted(range(4), key=lambda k: far[k])
    tops = {k: z + (0.12 if i < 2 else up) for i, k in enumerate(order)}
    for i in range(4):
        j = (i + 1) % 4
        mesh.quad((*ring[i], z - 0.02), (*ring[j], z - 0.02), (*ring[j], tops[j]),
                  (*ring[i], tops[i]))
    mesh.quad(*[(*ring[k], tops[k]) for k in range(4)])


def screen(b, line, z: float, top: float, spec: dict) -> float:
    """Horizontal blades from a low wall up to the ceiling, on uprights a metre apart."""
    foot = spec.get("foot_m", 0.5)
    blades = b.scene.mesh(b.group, "building", b.scene.color_material(
        "louvre", spec["color"], roughness=0.7))
    total = 0.0
    for p, q in zip(line[:-1], line[1:], strict=True):
        length = math.dist(p, q)
        if length < 0.3 or top - z - foot < 0.5:
            continue
        u = ((q[0] - p[0]) / length, (q[1] - p[1]) / length)
        n = (u[1], -u[0])
        mid = ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)
        yaw = math.atan2(u[1], u[0])
        b.walls.box((*mid, z), (length, 0.14, foot), yaw)
        k = max(2, round((top - z - foot) / BLADE_M))
        step = (top - z - foot) / k
        for i in range(k):
            lo = z + foot + i * step
            c = [(e[0] + n[0] * w, e[1] + n[1] * w, lo + h) for e, w, h in
                 ((p, 0.05, 0.02), (q, 0.05, 0.02), (q, -0.05, 0.02 + 0.62 * step),
                  (p, -0.05, 0.02 + 0.62 * step))]
            blades.quad(*c)
            blades.quad(*c[::-1])
        for i in range(max(1, round(length / 1.0)) + 1):
            t = i / max(1, round(length / 1.0))
            blades.box((p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t, z + foot),
                       (0.05, 0.13, top - z - foot), yaw)
        total += length
    return total


def edge(mesh, outline, z: float, spec: dict, keep_off=None) -> int:
    """A beam carried round a roof clear of its edge, on short brackets: daylight between."""
    out, deep = spec["out_m"], spec["deep_m"]
    rim = Polygon(outline.exterior).buffer(out, join_style=2)
    band = rim.difference(rim.buffer(-0.3, join_style=2))
    if keep_off is not None:
        band = band.difference(keep_off)
    for p in getattr(band, "geoms", [band]):
        if p.geom_type != "Polygon" or p.area < 0.2:
            continue
        mesh.polygon_cap(p, z)
        mesh.polygon_cap(p, z - deep, up=False)
        mesh.prism_walls(p, z - deep, z)
    made = 0
    ring = polygon_rings(Polygon(outline.exterior))[0]
    for a, c in zip(ring, ring[1:] + ring[:1], strict=True):
        length = math.dist(a, c)
        if length < 1.0:
            continue
        u = ((c[0] - a[0]) / length, (c[1] - a[1]) / length)
        n, yaw = (u[1], -u[0]), math.atan2(u[1], u[0])
        k = max(1, round(length / spec["every_m"]))
        for i in range(k + 1):
            s = min(max(length * i / k, 0.12), length - 0.12)
            x, y = a[0] + u[0] * s + n[0] * out / 2, a[1] + u[1] * s + n[1] * out / 2
            if keep_off is not None and keep_off.contains(Point(x, y)):
                continue
            mesh.box((x, y, z - deep), (0.2, out, deep - 0.02), yaw)
            made += 1
    return made


def steady(floors: dict, rooms: dict, levels, least: float = 0.5) -> dict[int, list]:
    """The fins some sheets leave out: a fin drawn on at least half of the storeys runs past all
    of them. Returns the ones to add to each storey."""
    fins = {n: [p for p in floors[n].piers if p.area < 0.6] for n in levels if n in floors}
    out: dict[int, list] = {n: [] for n in fins}
    seen: list = []
    for n in fins:
        for p in fins[n]:
            c = p.centroid
            if any(c.distance(q) < 0.6 for q in seen):
                continue
            seen.append(c)
            on = [m for m in fins if any(c.distance(q.centroid) < 0.6 for q in fins[m])]
            if len(on) < max(2, least * len(fins)):
                continue
            for m in fins:
                if m not in on and p.distance(rooms[m]) < 0.3:
                    out[m].append(p)
    return out


def reach(a, b, piers) -> float:
    """How far the beam on a wall stands out: level with its fins, and a hand's breadth back
    from the face of a big pier, which runs up past it."""
    size = math.dist(a, b)
    u = ((b[0] - a[0]) / size, (b[1] - a[1]) / size)
    n = (u[1], -u[0])
    found = []
    for p in piers:
        xy = np.asarray(p.exterior.coords)
        s, o = (xy - a) @ np.array(u), (xy - a) @ np.array(n)
        if s.max() < 0.3 or s.min() > size - 0.3 or o.min() > 0.4 or o.max() < 0.3:
            continue
        found.append(o.max() + 0.03 if np.ptp(s) < 0.6 else o.max() - 0.3)
    return float(np.median(found)) if found else 0.0


def beams(b) -> float:
    """The beams along the glazed walls, floor by floor and at the roof. Returns metres."""
    total = 0.0
    for n in b.order[1:]:
        for ring, runs in b.floors[n].solid:
            for p, q, edge in zip(ring, ring[1:] + ring[:1], runs, strict=True):
                size = math.dist(p, q)
                if size < 4.0 or sum(h - w for k, w, h, _ in edge if k == "glass") < 0.4 * size:
                    continue
                u = ((q[0] - p[0]) / size, (q[1] - p[1]) / size)
                out = (u[1], -u[0])
                mid = ((p[0] + q[0]) / 2 - out[0] * 0.4, (p[1] + q[1]) / 2 - out[1] * 0.4)
                cast = b.cast_at(n, *mid)
                far = reach(p, q, b.floors[n].piers + b.fins.get(n, [])) \
                    if cast and "beam" in cast else 0.0
                if far < 0.3:
                    continue
                strip = Polygon([(e[0] + out[0] * o, e[1] + out[1] * o) for e, o in
                                 ((p, -0.1), (q, -0.1), (q, far), (p, far))])
                top, is_roof = b.top(n, *mid)
                spans = [(b.z(n), cast["beam"]["z"])]
                if is_roof:
                    spans.append((top, cast["beam"]["top"]))
                for z, (lo, hi) in spans:
                    b.walls.prism_walls(strip, z + lo, z + hi)
                    b.walls.polygon_cap(strip, z + hi)
                    b.walls.polygon_cap(strip, z + lo, up=False)
                    total += size
    return total


def _cross(x, y, wide, arm, turn) -> list[tuple[float, float]]:
    """A cross's twelve corners, counter-clockwise."""
    w, a = wide / 2, arm / 2
    c, s = math.cos(math.radians(turn)), math.sin(math.radians(turn))
    pts = [(w, -a), (w, a), (a, a), (a, w), (-a, w), (-a, a), (-w, a), (-w, -a), (-a, -a),
           (-a, -w), (a, -w), (a, -a)]
    return [(x + c * u - s * v, y + s * u + c * v) for u, v in pts]


def cross_column(mesh, cross, low: float, top: float, spec: dict | None = None) -> None:
    """A column on a cross-shaped foot: straight, or tapering up to a cap under the slab."""
    x, y, wide, arm, turn = cross
    spec = spec or {}
    neck, cap = spec.get("neck", 1.0), spec.get("cap_m", 0.0)
    deep = spec.get("cap_deep_m", 0.45) if cap else 0.0
    foot, head = _cross(x, y, wide, arm, turn), _cross(x, y, wide * neck, arm, turn)
    mid = top - deep
    for i in range(12):
        j = (i + 1) % 12
        mesh.quad((*foot[i], low), (*foot[j], low), (*head[j], mid), (*head[i], mid))
    if not cap:
        return
    c, s = math.cos(math.radians(turn)), math.sin(math.radians(turn))
    if spec.get("arms"):                    # four brackets, deep at the column, thin at the tip
        root, tip, half = 0.1, cap / 2, max(arm * neck, 0.25) / 2
        for k in range(4):
            u, v = (c, s) if k == 0 else (-s, c) if k == 1 else (-c, -s) if k == 2 else (s, -c)

            def at(o, side, z, u=u, v=v):
                return (x + u * o - v * side * half, y + v * o + u * side * half, z)
            low_z, thin = mid - 0.1, top - 0.14
            mesh.quad(at(root, -1, low_z), at(tip, -1, thin), at(tip, -1, top), at(root, -1, top))
            mesh.quad(at(tip, 1, thin), at(root, 1, low_z), at(root, 1, top), at(tip, 1, top))
            mesh.quad(at(tip, -1, thin), at(tip, 1, thin), at(tip, 1, top), at(tip, -1, top))
            mesh.quad(at(root, 1, low_z), at(tip, 1, thin), at(tip, -1, thin), at(root, -1, low_z))
        return
    lo, hi = ([(x + c * u * h - s * v * h, y + s * u * h + c * v * h)
               for u, v in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
              for h in (wide * neck / 2, cap / 2))
    for i in range(4):
        j = (i + 1) % 4
        mesh.quad((*lo[i], mid), (*lo[j], mid), (*hi[j], top - 0.1), (*hi[i], top - 0.1))
        mesh.quad((*hi[i], top - 0.1), (*hi[j], top - 0.1), (*hi[j], top), (*hi[i], top))


def clear_of(line, pieces, gap: float = 0.08):
    """What of a line runs between the piers standing on it."""
    left = LineString(line)
    for p in pieces:
        if p.distance(left) < gap:
            left = left.difference(p.buffer(gap, join_style=2))
    return [list(g.coords) for g in getattr(left, "geoms", [left])
            if not g.is_empty and g.length > 0.3]
