"""Guard rails: upright metal bars, wire between wooden posts, a low wall, or balusters."""

from __future__ import annotations

import math

from .meshkit import Scene, hex_to_linear

RAIL_H_M = 1.07           # 42 in, what the building code asks of a guard rail


def add_rail(scene: Scene, group: str, line, z: float, color: str, kind: str = "bars",
             solid=None) -> float:
    """A railing along `line`, standing on `z`. Returns its length in metres.

    `solid` is the mesh a low wall is drawn into; the other kinds make their own."""
    total = 0.0
    if kind == "solid":
        for a, b in zip(line[:-1], line[1:], strict=True):
            length = math.dist(a, b)
            if length < 0.05:
                continue
            yaw = math.atan2(b[1] - a[1], b[0] - a[0])
            solid.box(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, z),
                      (length + 0.1, 0.12, RAIL_H_M), yaw)
            total += length
        return total
    if kind == "balusters":
        stone = scene.mesh(group, "rail", scene.color_material(
            "stone", color, roughness=0.9, texture="plaster", tint=True))
        for a, b in zip(line[:-1], line[1:], strict=True):
            total += balustrade(stone, a, b, z)
        return total
    metal = scene.mesh(group, "rail", scene.color_material(
        "metal", color, roughness=0.5, metallic=0.2))
    fill = scene.mesh(group, "rail", scene.material(
        f"bars_{color.lstrip('#').lower()}", hex_to_linear(color), roughness=0.5,
        texture="rail_bars", cutout=True))
    for a, b in zip(line[:-1], line[1:], strict=True):
        length = math.dist(a, b)
        if length < 0.05:
            continue
        yaw = math.atan2(b[1] - a[1], b[0] - a[0])
        mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        metal.box((*mid, z + RAIL_H_M - 0.05), (length + 0.05, 0.06, 0.05), yaw)
        metal.box((*mid, z + 0.10), (length, 0.04, 0.04), yaw)
        fill.wall(a, b, z + 0.12, z + RAIL_H_M - 0.05)
        posts = max(1, round(length / 1.8))
        thick = 0.1 if kind == "mesh" else 0.05
        if kind == "mesh":                             # a board laid flat along the top
            metal.box((*mid, z + RAIL_H_M - 0.02), (length + 0.1, 0.15, 0.05), yaw)
        for k in range(posts + 1):
            t = k / posts
            metal.box((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t,
                       z - (0.3 if kind == "mesh" else 0.0)),
                      (thick, thick, RAIL_H_M - 0.02 + (0.3 if kind == "mesh" else 0.0)), yaw)
        total += length
    return total


def balustrade(stone, a, b, z: float, every: float = 0.24) -> float:
    """Turned stone balusters between a plinth and a rail."""
    length = math.dist(a, b)
    if length < 0.05:
        return 0.0
    yaw = math.atan2(b[1] - a[1], b[0] - a[0])
    mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    stone.box((*mid, z), (length, 0.24, 0.14), yaw)
    stone.box((*mid, z + RAIL_H_M - 0.14), (length, 0.26, 0.14), yaw)
    low, tall = z + 0.14, RAIL_H_M - 0.28
    n = max(1, round(length / every))
    for k in range(n):
        t = (k + 0.5) / n
        x, y = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
        stone.cylinder((x, y, low), 0.045, 0.30 * tall, 8, top_radius=0.08, cap=False)
        stone.cylinder((x, y, low + 0.30 * tall), 0.08, 0.70 * tall, 8, top_radius=0.04,
                       cap=False)
    return length
