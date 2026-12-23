"""Which way a parked car stands in its stall.

UH's survey gives a stall as one point. Its map also draws the painted lines between stalls, and
the nearest one says how the stall lies; turned by the nearest road instead, one parked car in
sixteen stood across a walkway. Where no line is mapped the row says it: the next stall is beside
this one. Only a stall by itself goes by the road, whichever way round keeps it on the pavement.
"""

from __future__ import annotations

import math
from collections.abc import Callable

LINE_M = (3.5, 7.5)      # how long a line between two stalls is; shorter ones are corners and ticks
BESIDE_M = 1.8           # half a wide stall: a line further off belongs to another one
ROW_M = (2.1, 3.6)       # from one stall to the next in a row, side by side
SLIDE_M = 1.5            # how far a car is moved along its stall to stand between the lines
OVERHANG_M2 = 1.5        # bumpers over a kerb are usual, a car on the walk is not
BACKED_IN = 0.12         # assumption: the share of drivers who reverse in


def parking(lines, pavement, stalls=(), walked=None) -> Callable:
    """`park(x, y, road_yaw)` -> `(x, y, yaw)` nose in, or None where no car fits the pavement.
    `lines`: painted lines as `world.load_ground_lines` gives them. `stalls`: every stall's point.
    `walked(x, y)`: is this a walkway? `road_yaw()` is asked only where nothing else answers."""
    import numpy as np
    import shapely

    from .agents import CAR_SIZE_M
    from .roadmotion import footprint

    marks = [(p, q) for pts, _ in lines or () for p, q in zip(pts, pts[1:], strict=False)
             if LINE_M[0] <= math.dist(p, q) <= LINE_M[1]]
    tree = shapely.STRtree(shapely.linestrings(np.array(marks))) if marks else None

    row = shapely.STRtree(shapely.points(np.array(stalls))) if len(stalls) else None
    if pavement is not None:
        shapely.prepare(pavement)

    def over(x, y, yaw) -> float:
        """Square metres of the car that stand off the pavement."""
        car = footprint(x, y, yaw)
        if pavement is None or pavement.covers(car):
            return 0.0
        return car.difference(shapely.clip_by_rect(pavement, *car.bounds)).area

    def nose_in(x, y, yaw):
        """The way out lies over pavement; the head of the stall is a kerb or another car."""
        if pavement is None:
            return x, y, yaw
        reach = CAR_SIZE_M[0] / 2 + 1.5
        ahead, behind = (pavement.contains(shapely.Point(
            x + s * reach * math.cos(yaw), y + s * reach * math.sin(yaw))) for s in (1, -1))
        return x, y, yaw + (math.pi if ahead and not behind else 0.0)

    def park(x, y, road_yaw):
        ways = []
        here = shapely.Point(x, y)
        for k in tree.query(here, predicate="dwithin", distance=BESIDE_M) if tree else ():
            (ax, ay), (bx, by) = marks[k]
            yaw = math.atan2(by - ay, bx - ax)
            along = ((ax + bx) / 2 - x) * math.cos(yaw) + ((ay + by) / 2 - y) * math.sin(yaw)
            along = max(-SLIDE_M, min(SLIDE_M, along))
            ways.append((tree.geometries[k].distance(here), x + along * math.cos(yaw),
                         y + along * math.sin(yaw), yaw))
        ways = [w[1:] for w in sorted(ways)[:2]]
        if not ways and row:
            near = [(math.dist((x, y), stalls[k]), *stalls[k])
                    for k in row.query(here, predicate="dwithin", distance=ROW_M[1])]
            near = sorted(n for n in near if n[0] >= ROW_M[0])
            if near:
                ways = [(x, y, math.atan2(near[0][2] - y, near[0][1] - x) + math.pi / 2)]
        if not ways:
            yaw = road_yaw()
            ways = [(x, y, yaw), (x, y, yaw + math.pi / 2)]
        # the first way unless another keeps the car clearly better off the walk
        best = min(ways, key=lambda w: over(*w) + 0.5 * (w is not ways[0]))
        off = over(*best)
        # wholly off it there is no pavement surveyed, as inside a parking structure
        fits = off <= OVERHANG_M2 or (off > 0.95 * CAR_SIZE_M[0] * CAR_SIZE_M[1]
                                      and not (walked and walked(x, y)))
        return nose_in(*best) if fits else None

    return park
