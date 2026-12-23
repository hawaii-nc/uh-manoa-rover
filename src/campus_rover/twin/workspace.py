"""Where the twin reads and writes, for one site.

Inputs are the site's cache (floor plans, lidar, map layers, aerial imagery) and the
site's hand-written per-building fixes. Outputs go to `cache/twin/<number>/`, which is
not in git: UH asks that the floor plans and anything fitted from them are not passed on.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path

from shapely.ops import unary_union

from .data import Grids, Ortho, door_points, footprints, indoor_points


@dataclass
class Workspace:
    root: Path                      # the site folder, sites/<name>
    plans: Path                     # UH Planning PDFs, one per building number
    out: Path                       # cache/twin
    configs: Path                   # per-building fixes, in git
    styles: Path                    # style sheets written from UH's photographs, in git
    ortho_dir: Path
    footprints_path: Path
    doors_path: Path
    rasters_path: Path
    shift_z: float = 0.0
    shift_xy: tuple = (0.0, 0.0)    # lidar to survey, metres east and north
    crs: str = ""
    landcover: dict = field(default_factory=dict)   # UH's surveyed ground, as the world cfg
                                                    # holds it: {"file", "field", "classes"}

    @classmethod
    def for_site(cls, site) -> Workspace:
        root = Path(site.root)
        world = (site.raw.get("world") or {}) if hasattr(site, "raw") else {}
        rasters = world.get("rasters") or "cache/rasters_corridor.npz"
        return cls(
            root=root,
            plans=root / "cache" / "floorplans",
            out=root / "cache" / "twin",
            configs=root / "twin",
            styles=root / "buildings",
            ortho_dir=root / "cache" / "ortho",
            footprints_path=root / "cache" / "layers" / "buildings.geojson",
            doors_path=root / "cache" / "layers" / "automatic_doors.geojson",
            rasters_path=root / rasters,
            shift_z=float(world.get("vertical_shift_m") or 0.0),
            shift_xy=tuple(world.get("horizontal_shift_m") or (0.0, 0.0)),
            crs=str(getattr(site, "crs", "") or site.raw.get("crs", "")),
            landcover=dict(world.get("landcover") or {}),
        )

    # ---------------------------------------------------------------- per building
    def dir(self, number: str) -> Path:
        d = self.out / str(number)
        d.mkdir(parents=True, exist_ok=True)
        return d

    def pdf(self, number: str) -> Path:
        return self.plans / f"{number}.pdf"

    def has_pdf(self, number: str) -> bool:
        p = self.pdf(number)
        return p.exists() and p.stat().st_size > 0

    # -------------------------------------------------------------------- datasets
    def grids(self, campus: bool = True) -> Grids:
        """Lidar grids. By default the campus-wide grid, built once from the cached tiles;
        the corridor grid build-world uses covers about a quarter of the footprints."""
        path = self.rasters_path
        if campus:
            from .terrain import campus_rasters
            path = campus_rasters(self, progress=lambda m: print(f"  lidar {m}"))
        return Grids.load(path, self.shift_z, self.shift_xy)

    def ortho(self) -> Ortho:
        return Ortho(self.ortho_dir)

    def footprints(self) -> dict:
        return footprints(self.footprints_path)

    def doors(self) -> dict:
        return door_points(self.doors_path)

    def anchors(self, footprints: dict | None = None) -> dict:
        """UH's surveyed elevators and restrooms by building number."""
        if getattr(self, "_anchors", None) is None:
            self._anchors = indoor_points(self.footprints_path.parent,
                                          footprints or self.footprints())
        return self._anchors

    def frame(self) -> dict:
        """The shared origin every building is written relative to.

        Site-CRS eastings and northings run to seven figures, which float32 holds to
        about 0.2 m - visible wobble on a 1.3 m window bay. So geometry is written
        relative to one origin for the whole site, recorded here and never recomputed,
        because changing it would move every building already built.
        """
        import json

        path = self.out / "frame.json"
        if path.exists():
            return json.loads(path.read_text())
        x0, y0, _, _ = unary_union([v["geom"] for v in self.footprints().values()]).bounds
        frame = dict(origin=[math.floor(x0 / 100) * 100.0, math.floor(y0 / 100) * 100.0, 0.0],
                     crs=self.crs, z="lidar elevation shifted onto the official contours",
                     note="site-CRS metres minus origin, Z up")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(frame, indent=1))
        return frame

    def walkways(self):
        """UH's surveyed walking surface for the whole site, as one geometry.

        `openground` asks it which wall of a building has walking surface behind it. The
        photograph has already said the ground is open; this says where people walk, which
        is the only source that bounds the opening -- see `openground` for the two that
        were tried and measured and cannot.
        """
        if getattr(self, "_walkways", "miss") != "miss":
            return self._walkways
        path = self.root / (self.landcover.get("file") or "")
        if not self.landcover.get("file") or not path.exists():
            self._walkways = None
            return None
        from ..traversal import GROUND_SURFACES
        from ..world import load_landcover

        parts = [g for g, c, _ in load_landcover(path, self.landcover)
                 if c in GROUND_SURFACES]
        self._walkways = unary_union(parts) if parts else None
        return self._walkways

    def numbers(self) -> list[str]:
        """Every mapped building number, plan-built first so failures show up early."""
        nums = sorted(self.footprints())
        return sorted(nums, key=lambda n: (not self.has_pdf(n), n))
