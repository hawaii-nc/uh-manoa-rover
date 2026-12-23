"""Columns that stand in a surveyed walk.

UH's survey of the ground leaves a hole in the walk for each column it saw, a small island of
building slab. The holes are narrow, and closing the hairline gaps between two pieces of walk
closes them too, so each is handed on as a thing of its own that blocks wheels. Round some
buildings the survey draws no columns at all and the walk runs straight through them; there they
come off UH's floor plans.
"""

from __future__ import annotations

from pathlib import Path

from shapely import STRtree, make_valid
from shapely.affinity import rotate
from shapely.geometry import Point, box

COLUMN_M2 = 1.2              # larger than this and the plan is drawing a wall, not a column
ISLAND_M2 = 4.0              # a piece of slab smaller than this is a column's, or a pier's
ENOUGH = 4                   # the survey drew this building's columns: the plan's are not asked


def ground_columns(plan: dict) -> list:
    """The columns on a plan's ground floor, as polygons."""
    floors = plan["floors"]
    f = floors.get(1) or floors[min(floors)]
    out = [p if p.is_valid else make_valid(p) for p in [*f.posts, *f.piers] if p.area < COLUMN_M2]
    out += [Point(x, y).buffer(r, 8) for x, y, r in f.rounds]
    for x, y, wide, arm, deg in f.crosses:
        for a, b in ((wide, arm), (arm, wide)):
            out.append(rotate(box(x - a / 2, y - b / 2, x + a / 2, y + b / 2), deg,
                              origin=(x, y)))
    return out


def in_the_walk(plans, walks, slabs=(), share: float = 0.5) -> list[tuple]:
    """`(polygon, "column", None)` for each column on a surveyed walk.

    `plans`: `(footprint, plan)` for each building whose plan may be used; `walks`: the surveyed
    walking surfaces; `slabs`: the pieces of building slab the survey draws."""
    islands = [p for p in slabs if p.area < ISLAND_M2]
    found, drawn = [(p, "column", None) for p in islands], STRtree(islands) if islands else None
    walks = [g if g.is_valid else make_valid(g) for g in walks]
    if not walks:
        return found
    tree = STRtree(walks)

    def on_a_walk(p):
        return sum(walks[i].intersection(p).area for i in tree.query(p)) > share * p.area

    for footprint, plan in plans:
        if drawn is not None and len(drawn.query(footprint, "intersects")) >= ENOUGH:
            continue
        found += [(p, "column", None) for p in ground_columns(plan) if on_a_walk(p)]
    return found


def standing(site, cfg, buildings, styles, features) -> list[tuple]:
    """The same for a whole site. A plan counts only where the building's sheet lets it be used
    (`corridors`, off a photograph), as it does when the building is drawn."""
    from .style import slug
    from .twin.drawn import load
    from .world import building_polygon

    plans = []
    for b in buildings:
        style = styles.get(slug(b.name or ""))
        number = str((b.props or {}).get("PROP_NUM") or "")
        path = Path(site.root) / "cache" / "twin" / number / "drawn.json"
        if cfg.use_twin and number and style is not None and style.corridors and path.exists():
            plan = load(path)
            if plan is not None:
                plans.append((building_polygon(b).buffer(2.0), plan))
    return in_the_walk(plans, [g for g, cls, _ in features if cls in ("walkway", "ramp")],
                       [q for g, cls, _ in features if cls == "building_slab"
                        for q in getattr(g, "geoms", [g])])
