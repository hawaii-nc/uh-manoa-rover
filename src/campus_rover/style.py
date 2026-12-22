"""Building style sheets: the short list of settings that says what a building looks like.

Shape comes from data (footprint + lidar). Style is the part that needs a
person or an AI to look the building up, so it is kept tiny, checked by
code, and saved once per building in `sites/<site>/buildings/<id>.yaml`.
A building without a sheet is never dressed up by guesswork: near the route it
is drawn as plain grey massing (`unverified_style`); far from it, as generic
background (`background_style`).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

WINDOW_PATTERNS = {"grid", "ribbon", "curtain", "slit", "none",
                   "framed"}               # a glazed bay set back in a frame of piers and bands
SHADING = {"none", "fins", "eyebrows", "lanai"}
GROUND_FLOORS = {"solid", "arcade", "storefront",
                 "bays",                   # one window under a deep lintel between two piers
                 "piers"}                  # glass set back behind close-spaced slender piers
# Which way a wall faces, as a photograph with a north arrow reads it. The site CRS is
# metric with +Y north (UH: EPSG:32604), so each is a unit vector in the site frame.
BEARINGS = {"n": (0.0, 1.0), "ne": (0.7071, 0.7071), "e": (1.0, 0.0), "se": (0.7071, -0.7071),
            "s": (0.0, -1.0), "sw": (-0.7071, -0.7071), "w": (-1.0, 0.0),
            "nw": (-0.7071, 0.7071)}
CONFIDENCE = {"low", "medium", "high"}
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


@dataclass
class Style:
    id: str
    name: str = ""
    tier: str = "C"                    # A = on the route, B = seen from it, C = background
    floors: int | None = None          # None = work it out from the lidar height
    wall: str = "#c9c2b2"
    trim: str = "#b3ad9f"              # slab edges, fins, columns, canopies
    glass: str = "#3a4a55"
    roof: str | None = None            # None = lightness measured from the lidar roof returns
    door: str = "#4a3b2e"
    windows: str = "grid"
    bay_m: float = 3.2                 # spacing of windows / columns along a wall
    window_ratio: float = 0.55         # share of a bay's width that is glass
    shading: str = "none"
    ground_floor: str = "solid"
    solid: bool = True                 # False = an open area (courts, amphitheatre): not built
    corridors: str | None = None       # "open" (galleries, balconies) or "enclosed", from a photo
                                       # or plan; None = unknown, so a floor plan is not used
    walkway_under: str | None = None   # "open" or "blocked": does UH's surveyed walking surface
                                       # inside this footprint run under an open ground level
                                       # (piers, a portico, an undercroft)? From a photo only.
    # Which faces a photograph shows standing open at the ground, and how far in the
    # opening runs. `walkway_under: open` says the ground is open somewhere; these say
    # where, which is the one thing neither the plan nor the lidar can be made to give.
    # A face is a compass bearing off a photograph with a north arrow; the depth is
    # metres measured from the same photograph, and left out it falls back to one
    # structural bay, which is itself an assumption named in `twin/config.py`.
    open_ground_faces: list[str] = field(default_factory=list)
    open_ground_depth_m: float | None = None
    # Details a photograph shows on one building and not on the next. Left out, not drawn.
    frame: str | None = None           # window bars and transoms; None = the glass has none
    pane_rows: list[float] = field(default_factory=list)   # `framed`: heights of the rows of
                                       # panes from the top, as shares of the window
    dark_row: str | None = None        # `framed`: colour of the bottom row, a blind panel
    pane_columns: int = 4              # `framed`: panes across one bay
    window_band: list[float] = field(default_factory=lambda: [0.14, 0.86])
                                       # `framed`: sill and head, as shares of the floor height
    panel_faces: list[float] = field(default_factory=list)  # compass bearings of the sides that
                                       # are blank panels above the ground floor, not windows
    panel_m: float = 1.5               # width of those panels, and of the bays of `piers`
    downpipes_every: int = 0           # a white rainwater pipe on every n-th pier
    eave_m: float = 0.0                # how far a flat roof stands out past the walls. The
                                       # footprint is then the roof's outline, as the lidar and
                                       # the city trace it, and the walls stand in from it
    reveal_m: float = 0.0              # height between the grooves cast across a wall
    # A sloped screen carried out past the walls at roof level (sun panels, a trellis):
    # out_m, and its height above the ground at the wall and at its outer edge.
    canopy: dict | None = None
    sources: list[str] = field(default_factory=list)
    confidence: str = "low"
    notes: str = ""

    def validate(self) -> None:
        def check(ok: bool, message: str) -> None:
            if not ok:
                raise ValueError(f"style {self.id!r}: {message}")

        check(self.tier in {"A", "B", "C"}, f"tier must be A, B or C, got {self.tier!r}")
        check(self.windows in WINDOW_PATTERNS, f"windows must be one of {sorted(WINDOW_PATTERNS)}")
        check(self.shading in SHADING, f"shading must be one of {sorted(SHADING)}")
        check(self.ground_floor in GROUND_FLOORS,
              f"ground_floor must be one of {sorted(GROUND_FLOORS)}")
        check(self.confidence in CONFIDENCE, f"confidence must be one of {sorted(CONFIDENCE)}")
        check(self.corridors in (None, "open", "enclosed"),
              "corridors must be open, enclosed or left out")
        check(self.walkway_under in (None, "open", "blocked"),
              "walkway_under must be open, blocked or left out")
        faces = list(self.open_ground_faces or [])
        check(all(f in BEARINGS for f in faces),
              f"open_ground_faces must be bearings from {sorted(BEARINGS)}")
        check(len(set(faces)) == len(faces), "open_ground_faces repeats a bearing")
        check(not faces or self.walkway_under == "open",
              "open_ground_faces says where the ground is open, so the sheet has to say"
              " that it is: set walkway_under: open, from a photograph")
        check(self.open_ground_depth_m is None
              or (faces and 1.0 <= float(self.open_ground_depth_m) <= 20.0),
              "open_ground_depth_m must be 1-20 m, and only with open_ground_faces")
        check(self.floors is None or 1 <= self.floors <= 60, "floors must be 1-60")
        check(1.0 <= self.bay_m <= 12.0, "bay_m must be 1-12 m")
        check(0.1 <= self.window_ratio <= 0.95, "window_ratio must be 0.1-0.95")
        check(not self.pane_rows or abs(sum(self.pane_rows) - 1.0) < 0.02,
              "pane_rows are shares of the window's height and must add up to 1")
        check(len(self.window_band) == 2 and 0 <= self.window_band[0] < self.window_band[1] <= 1,
              "window_band is [sill, head] as shares of the floor height")
        check(0.0 <= self.eave_m <= 4.0, "eave_m must be 0-4 m")
        check(self.canopy is None or {"out_m", "inner_z", "outer_z"} <= set(self.canopy),
              "canopy needs out_m, inner_z and outer_z")
        for key in ("wall", "trim", "glass", "roof", "door", "frame", "dark_row"):
            value = getattr(self, key)
            if key in ("roof", "frame", "dark_row") and value is None:
                continue
            check(bool(_HEX.match(str(value))), f"{key} must be a colour like #c9c2b2")

    def ground_passage(self) -> str | None:
        """Can UH's surveyed walking surface run under this building? "open", "enclosed", None.

        `corridors` answers a different question -- whether the circulation *above* is open
        to the air -- and the two can both be true: the Art Building has enclosed galleries
        over a wing standing on piers with its ground level open right through, and Kennedy
        Theatre has its lobby behind glass under a portico anyone walks across. Where a
        photograph has settled the ground separately, `walkway_under` is the answer; where it
        has not, an open corridor still means an open ground floor, which is how this was read
        before the field existed.
        """
        if self.walkway_under == "open":
            return "open"
        if self.walkway_under == "blocked":
            return "enclosed"
        return self.corridors

    @classmethod
    def from_dict(cls, data: dict) -> Style:
        data = dict(data)
        known = set(cls.__dataclass_fields__)
        unknown = set(data) - known
        if unknown:
            raise ValueError(f"style {data.get('id')!r}: unknown fields {sorted(unknown)}")
        style = cls(**data)
        style.validate()
        return style

    def to_dict(self) -> dict:
        return {k: getattr(self, k) for k in self.__dataclass_fields__}


def slug(name: str) -> str:
    """'HOLMES HALL' -> 'holmes_hall'. Used as the style id and the scene group name."""
    text = re.sub(r"[^a-z0-9]+", "_", name.casefold().replace("ʻ", "").replace("`", ""))
    return text.strip("_") or "building"


def load_styles(folder: Path) -> dict[str, Style]:
    styles: dict[str, Style] = {}
    if folder.is_dir():
        for path in sorted(folder.glob("*.yaml")):
            style = Style.from_dict(yaml.safe_load(path.read_text()))
            if style.id != path.stem:
                raise ValueError(f"{path}: id {style.id!r} must match the file name")
            styles[style.id] = style
    return styles


def background_style(building_id: str, name: str = "", area_m2: float = 500.0,
                     height_m: float = 10.0) -> Style:
    """Generic look for far-away background buildings nobody has looked up.

    Only for buildings outside the rover's corridor. It does not use the year
    built or any other hint to imitate a real appearance."""
    style = Style(id=building_id, name=name, notes="procedural background, not researched")
    if area_m2 < 120 or height_m < 3.6:      # sheds, kiosks, shelters
        style.windows = "none"
    return style


def unverified_style(building_id: str, name: str = "") -> Style:
    """A building near the route with no evidence of how it looks: its measured
    shape in plain grey, with no invented windows or doors."""
    return Style(id=building_id, name=name, wall="#b4b4b4", trim="#b4b4b4", windows="none",
                 notes="unverified: shape is measured, appearance is unknown")
