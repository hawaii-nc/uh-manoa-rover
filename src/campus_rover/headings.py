"""Which way a bench, a table, a vending machine or a bin is turned.

UH maps where each one stands, not how it is turned, and one of eight headings by chance is what
made them look scattered. People set such things down with their back to a wall where there is one
and otherwise along the edge of the walk, looking onto it. That rule is a marked guess
(`placed_facing` in the record); a heading that a layer or a photograph gives wins over it.
"""

from __future__ import annotations

import json
import math

import numpy as np

WALL_M = 2.2        # this near a wall a thing stands with its back to it
EDGE_M = 40.0       # and in the open it goes by the nearest edge within this
WALKED = ("Walkways", "Hardscape cement")
SOLID = ("Wall", "Rock Wall")


class Facing:
    """`facing(x, y)`: the heading a thing's front looks along, or None where nothing is near."""

    def __init__(self, walls=(), walks=()) -> None:
        import shapely
        from shapely import STRtree

        self.walls, self.walks = list(walls), list(walks)
        # one ground out of its surveyed pieces: the seam between two is no edge
        ground = shapely.unary_union([w.buffer(0.05) for w in self.walks])
        self.pieces = list(getattr(ground, "geoms", [ground])) if self.walks else []
        self._wall_tree, self._walk_tree = STRtree(self.walls), STRtree(self.pieces)
        self._known: dict = {}

    def __call__(self, x: float, y: float) -> float | None:
        key = round(float(x), 2), round(float(y), 2)
        if key not in self._known:
            self._known[key] = self._look(*key)
        return self._known[key]

    def _look(self, x: float, y: float) -> float | None:
        from shapely.geometry import Point
        from shapely.ops import nearest_points

        here = Point(x, y)

        def foot(line):
            q = nearest_points(here, line)[1]
            return q.x - x, q.y - y

        def nearest(tree, shapes, reach):
            found = tree.query_nearest(here, max_distance=reach) if len(shapes) else []
            return shapes[int(np.atleast_1d(found)[0])] if len(found) else None

        wall = nearest(self._wall_tree, self.walls, WALL_M)
        if wall is not None:
            dx, dy = foot(wall.boundary)
            if math.hypot(dx, dy) > 1e-3:
                inside = wall.contains(here)          # set down on the wall's own edge
                return math.atan2(dy, dx) if inside else math.atan2(-dy, -dx)
        walk = nearest(self._walk_tree, self.pieces, EDGE_M)
        if walk is not None:
            dx, dy = foot(walk.boundary)
            if math.hypot(dx, dy) > 1e-3:
                # on the walk it looks across it, beside the walk it looks onto it
                return math.atan2(-dy, -dx) if walk.contains(here) else math.atan2(dy, dx)
        wall = nearest(self._wall_tree, self.walls, EDGE_M)
        if wall is not None:
            dx, dy = foot(wall.boundary)
            return math.atan2(-dy, -dx) if math.hypot(dx, dy) > 1e-3 else None
        return None


def site_facing(site, model) -> Facing:
    """The rule on this site's buildings and surveyed walks, made once for a model."""
    from shapely.geometry import Polygon

    if model is None:
        return Facing()
    kept = getattr(model, "_facing", None)
    if kept is not None:
        return kept
    walls = [Polygon(b.rings[0]).buffer(0) for b in model.buildings if len(b.rings[0]) >= 3]
    walks = []
    cover = site.root / "cache" / "opendata" / "uh_landcover.json"
    for f in json.loads(cover.read_text()) if cover.exists() else []:
        geom, kind = f.get("geometry") or {}, (f.get("properties") or {}).get("SURFACE_TYPE")
        if geom.get("type") != "Polygon" or kind not in WALKED + SOLID:
            continue
        rings = [[p[:2] for p in ring] for ring in geom["coordinates"] if len(ring) >= 4]
        if rings:
            shape = Polygon(rings[0], rings[1:]).buffer(0)
            (walls if kind in SOLID else walks).append(shape)
    model._facing = Facing([w for w in walls if not w.is_empty],
                           [w for w in walks if not w.is_empty])
    return model._facing
