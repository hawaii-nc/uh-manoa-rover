"""Buildings for the campus twin, built from UH Planning's floor plans and the site's lidar.

Five stages, one building at a time:

1. `sheets`  - a Space Inventory PDF to per-page masks in plan feet
2. `stack`   - the sheets of one building assembled into one plan frame
3. `place`   - that plan georeferenced onto the mapped footprint and the lidar
4. `storeys` - floor elevations and roof heights measured from the lidar
5. `facade`  - the panelised facade, then `blend` builds and exports it in Blender

`pipeline.run` drives all five and writes a status per building. Buildings with no
usable plan fall back to stepped massing measured from the lidar, which is still
right in footprint and height.
"""

from .data import FT, Grids, Ortho, door_points, footprints  # noqa: F401

__all__ = ["FT", "Grids", "Ortho", "door_points", "footprints"]
