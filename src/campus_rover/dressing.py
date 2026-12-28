"""The trim a photograph shows, on walls built from the lidar: cornice, painted base, belt courses.

`drawnbuild.py` puts them on a building made from UH's floor plan; a building with no usable plan,
or a world built without the plans (`build_world(plans=False)`, for a copy to share), has the same
photographs and gets the same trim here, on the outlines the lidar and the survey give.

`without_plan` in a style sheet is what only such a build uses: any other fields of the sheet, in
place of the ones that describe the plan's walls, and `fronts` that are added to the sheet's own.

    without_plan:
      windows: framed
      shading: lanai
      fronts:
      - line: [E, N, E, N]
        parts: [...]

A front whose places were read off a floor plan (columns, doors) says `from_plan: true`; it stays
out of a build without the plans, and `without_plan` holds what the photographs give instead.
"""

from __future__ import annotations

from dataclasses import fields, replace
from types import MappingProxyType

from shapely.geometry import Polygon
from shapely.ops import unary_union

from . import trimwork

KNIT_M = 1.2                # jogs of the lidar's roof edge this deep are not the cornice's
LEAST_M2 = 45.0             # a roof smaller than this is a stair head: it has no cornice
LEAST_SHARE = 0.12          # nor has one a small part of the building, which is roof plant


def plain(style):
    """The sheet as a build without floor plans uses it."""
    more = dict(style.without_plan or {})
    own = [f for f in style.fronts if not f.get("from_plan")]
    if not more and len(own) == len(style.fronts):
        return style
    front = [*own, *more.pop("fronts", [])]
    return replace(style, **more, fronts=front, without_plan=None)


def check(style) -> str | None:
    """What is wrong with a sheet's `without_plan`, if anything."""
    if style.without_plan is None:
        return None
    unknown = set(style.without_plan) - {f.name for f in fields(style)}
    if unknown or {"id", "sources", "without_plan"} & set(style.without_plan):
        return f"without_plan: unknown or fixed fields {sorted(unknown) or 'id, sources'}"
    try:
        plain(style).validate()
    except ValueError as e:
        return f"without_plan: {e}"
    return None


def _outline(blocks, least: float, eaves: dict) -> list[Polygon]:
    """The walls under every roof at least so high, without the lidar's small jogs.
    `eaves`: the outline of the walls that stand in under their roof, by block."""
    tall = [eaves.get(id(b), b.polygon).buffer(0.05) for b in blocks if b.height >= least]
    if not tall:
        return []
    whole = unary_union(tall)
    knit = whole.buffer(KNIT_M, join_style=2).buffer(-2 * KNIT_M, join_style=2).buffer(
        KNIT_M, join_style=2)
    # where a jog was taken off, the band stands on the wall that is really there
    return [p for p in trimwork.parts(unary_union([knit, whole]).simplify(0.12)) if p.area > 6.0]


def dress(scene, group: str, massing, style, base: float, trim,
          eaves: dict = MappingProxyType({})) -> dict:
    """Draw it. Returns what was drawn, for the building's report."""
    out: dict = {}
    if style.base:
        skin = scene.mesh(group, "building", scene.color_material(
            "base", style.base["color"], roughness=0.92, texture="plaster", tint=True))
        for p in _outline(massing.blocks, style.base["to_m"], eaves):
            trimwork.skirt(skin, p, 0.05, base - 1.5, base + style.base["to_m"])
    for za, zb, stands, *color in style.belts:
        skin = trim if not color else scene.mesh(group, "building", scene.color_material(
            "belt", color[0], roughness=0.9))
        for p in _outline(massing.blocks, zb, eaves):
            trimwork.skirt(skin, p, stands, base + za, base + zb)
        out["belts"] = out.get("belts", 0) + 1
    if style.cornice and not massing.pitched:
        least = max(LEAST_M2, LEAST_SHARE * sum(b.polygon.area for b in massing.blocks))
        levels = sorted({round(b.height, 1) for b in massing.blocks
                         if b.polygon.area > least}, reverse=True)
        done = None
        for high in levels:
            if high < 3.0:
                continue
            same = [b for b in massing.blocks if abs(b.height - high) < 0.06]
            roof = unary_union([b.polygon.buffer(0.05) for b in same])
            for p in trimwork.parts(roof.simplify(0.12)):
                if p.area > least:
                    out["brackets"] = out.get("brackets", 0) + trimwork.cornice(
                        trim, Polygon(p.exterior), base + high - style.cornice["drop_m"],
                        style.cornice, done)
            done = roof.buffer(0.1) if done is None else done.union(roof.buffer(0.1))
    return out
