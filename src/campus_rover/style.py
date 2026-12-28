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
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from . import dressing, innercourt, signs
from .massing import ROOF_FORMS

WINDOW_PATTERNS = {"grid", "ribbon", "curtain", "slit", "none",
                   "framed",               # a glazed bay set back in a frame of piers and bands
                   "panels"}               # a frame of posts and beams filled with solid panels,
                                           # and narrow upright slots of glass between them
SHADING = {"none", "fins", "eyebrows", "lanai", "ledges"}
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
    tiers: bool = False                # the walking strips surveyed inside its outline are rows
                                       # of seats (photo): each level, one step over the last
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
    open_ground_bay_m: float | None = None      # between its columns, where not one to a bay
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
    # A roof carried out over an open terrace on posts, as deep as the building is tall there:
    # `{face: SW, depth_m, post_m, soffit}`. The footprint is again the roof's outline; the
    # walls on that side stand `depth_m` in from it, and the posts `post_m` apart at its edge
    # (left out: none are drawn, because the sheet's `fronts` have the columns).
    porch: dict | None = None
    lidar_shape: bool = False          # a theatre's halls are as tall as three of its storeys,
                                       # which its plan cannot say: the shape is the lidar's
    blank_faces: list[str] = field(default_factory=list)   # sides a photograph shows with no
                                       # windows at all, as compass bearings: [s, e]
    roof_form: str | None = None       # a photograph's word on a roof the lidar's share of slope
                                       # misreads: `levels`, `planes`, `raked` (`massing.py`)
    reveal_m: float = 0.0              # height between the grooves cast across a wall
    infill: str | None = None          # `panels`: their colour, cast with upright ribs
    slots: list[int] = field(default_factory=lambda: [1])  # `panels`: slots of glass in one bay
                                       # after the next, repeated along a wall
    glass_faces: list[str] = field(default_factory=list)   # `panels`: sides whose bays are
                                       # glazed from post to post instead, as compass bearings
    # The building stands over a terrace people walk on (`undercroft.py`): `{level_at: [E, N],
    # tall_at: [[E, N]]}`, a spot where the lidar sees that terrace in the open, and the
    # openings that go up through the floor above, both picked off a photograph. `beams`,
    # `inside` and `court` say what one sees standing on it (`innercourt.py`).
    undercroft: dict | None = None
    # Fields and `fronts` only a build without UH's floor plans uses (`dressing.py`).
    without_plan: dict | None = None
    # A sloped screen carried out past the walls at roof level (sun panels, a trellis):
    # out_m, and its height above the ground at the wall and at its outer edge.
    canopy: dict | None = None
    # What stands along the edge of an open floor, and its colour. Only `drawnbuild` uses it:
    # the plan says where a railing runs and a photograph says what it is.
    railing: str | None = None         # "bars" (upright metal bars), "mesh" (wooden posts and
                                       # a rail with wire between), "solid" (a low wall),
                                       # "piped" (a lower one with two pipes over it), "panel"
                                       # (sheets of `rail` colour in a frame of the trim's) or
                                       # "balusters" (turned stone ones under a stone rail)
    rail: str | None = None            # colour of the bars; None = the trim's
    kerb_m: float = 0.45               # `piped`: how high the low wall under the pipes is
    rail_faces: dict = field(default_factory=dict)     # {n: bars}: another rail on these sides
    cantilevers: dict | None = None    # beams under a gallery, a strip of windows over its
    clerestory: dict | None = None     # doors, and walls faced in another material: all in
    clad: list = field(default_factory=list)           # `gallery.py`
    wall_columns: dict | None = None   # columns the plan draws like narrow windows, the wall
    spandrel: str | None = None        # between windows one over another, and the bands beside
    jambs: dict | None = None          # them, and upright sun blades before them: all in
    blades: dict | None = None         # `wallstrips.py`
    wall_texture: str = "plaster"      # "boarded": cast with a groove every 0.2 m; "ribs_wide":
                                       # panels with narrow upright ribs 0.3 m apart;
                                       # "split_block": rough concrete block, 40 x 20 cm
    piers_run: bool = False            # a photograph shows the piers standing right through a
                                       # storey whose sheet leaves them out
    terraces: list = field(default_factory=list)       # storeys whose roof the next one steps out
                                       # onto: a rail runs along its open edge
    pier: str | None = None            # colour of the free-standing columns; None = the wall's
    # Ledges cast along the outside walls, each `[from, to, out]`: metres over the floor (a
    # negative one is on the slab's edge) and metres out from the wall. From a photograph.
    ledges: list = field(default_factory=list)
    # The trim of a masonry building (`trimwork.py`). Heights are metres over the building's
    # grade, read off a photograph whose scale is the lidar's height for the same wall.
    cornice: dict | None = None        # {out_m, deep_m, drop_m: its upper edge under the roof's,
                                       # bracket_m: spacing, frieze_m: from the roof's edge down
                                       # to the columns' tops, over an open gallery}
    parapet_m: float | None = None     # how far the wall's edge stands over a flat roof
    top_m: float | None = None         # no roof stands higher over the ground floor (a photograph)
    hips: dict | None = None           # {wings: [[E0, N0, E1, N1, width], ...], pitch, eave_m,
                                       # gablet_m} in place of the lidar's roof (`hips.py`)
    base: dict | None = None           # {to_m, color}: the painted foot of the walls
    belts: list = field(default_factory=list)              # belt courses, each [from, to, out]
                                       # and maybe a colour, else the trim's
    pilasters: dict | None = None      # {least_m: the plain stretch between two windows that
                                       # carries one, out_m, from_m, to_m, most_m, color}
    round_piers: bool = False          # a photograph shows the columns round where the plan
                                       # draws small squares (circles it draws are round anyway)
    pier_corner_m: float = 0.0         # a photograph shows the columns' corners rounded this much
    # Walls the plan draws and a photograph shows are not there: `{level, at: [E, N]}` takes out
    # the pier or the small closed shape round that point; with `low_m` it is a planter or a
    # bench that high.
    not_walls: list = field(default_factory=list)
    window_m: dict = field(default_factory=dict)           # {floor: [sill, head]}, metres over it
    sills_m: float = 0.0               # how far a sill stands out under each window
    roof_flat: str | None = None       # colour of the flat middle of a tiled roof
    joints_m: float = 0.0              # spacing of the upright joints on a blank wall
    beams_m: float = 0.0               # spacing of the beams seen under a roof's overhang
    gable_louvres: bool = False        # the gable ends high in the roof are vents with slats
    # Things on a wall a photograph shows and the plan leaves out: `{kind: louvre, at: [E, N],
    # levels: [2, 3], width_m, sill_m, head_m}`, put on the wall nearest `at`.
    fixtures: list = field(default_factory=list)
    cast: list = field(default_factory=list)       # the fronts of a cast concrete frame, one
                                       # entry for each part of the building (`castframe.py`)
    columns_at: list = field(default_factory=list)     # `[{at: [E, N], r_m, z: [from, to],
                                       # plinth_m}]`: round columns a photograph shows where the
                                       # sheet draws only their plinths; z over the ground
    veil: dict | None = None           # blades on a frame held off the glass (`sunscreen.py`)
    glass_canopy: list = field(default_factory=list)     # strips of glass on posts, measured
    fronts: list = field(default_factory=list)  # walls put together part by part off a
                                       # photograph, on a building with no plan (`fronts.py`)
    roof_lights: dict | None = None    # curved ones, their profile measured (`fronts.py`)
    shutters: list = field(default_factory=list)  # walls across what the plan leaves open:
                                       # {line: [E, N, E, N], doors: [[from, to, head, colour]]}
    blank_floors: list = field(default_factory=list)     # storeys a photograph shows without
                                       # windows where the plan draws a thin wall
    raised_m: float = 0.0              # how far the ground floor stands over the ground, read
                                       # off a photograph (a door is 2.1 m, a rail 1.07 m)
    raised: str = "posts"              # what is under it: "posts" in the open, or "slats"
    panel: dict | None = None          # the bottom of each window is louvres of one colour:
                                       # `{color, share}`, the share of the window's height,
                                       # and `back` for another colour behind the hood
    hood_m: float = 0.0                # a leaning board hung under the roof's edge over the
                                       # long windows of the back wall: how tall it is
    wear: float | None = None          # how weathered photographs show the walls: 0 just painted,
                                       # 1 streaked and stained all over; None is not looked at
    signs: list = field(default_factory=list)          # lettering on a wall, see signs.py
    tables: str | None = None          # "umbrella": UH's surveyed tables in this building's
                                       # courts are the metal sets with a sun umbrella
    guesses: list[str] = field(default_factory=list)   # small details no source shows
    sources: list[str] = field(default_factory=list)
    confidence: str = "low"
    notes: str = ""
    # A building nobody has looked up (`buildgen._Generic`): "background" (far from the routes:
    # a generic look), "far" (the same beyond the campus, in fewer triangles) or "unverified"
    # (near a route: a roof edge, a plinth and floor lines, nothing about its facade).
    generic: str | None = None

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
        check(self.open_ground_bay_m is None
              or (faces and 1.0 <= float(self.open_ground_bay_m) <= 20.0),
              "open_ground_bay_m must be 1-20 m, and only with open_ground_faces")
        check(self.floors is None or 1 <= self.floors <= 60, "floors must be 1-60")
        check(1.0 <= self.bay_m <= 12.0, "bay_m must be 1-12 m")
        check(0.1 <= self.window_ratio <= 0.95, "window_ratio must be 0.1-0.95")
        check(not self.pane_rows or abs(sum(self.pane_rows) - 1.0) < 0.02,
              "pane_rows are shares of the window's height and must add up to 1")
        check(len(self.window_band) == 2 and 0 <= self.window_band[0] < self.window_band[1] <= 1,
              "window_band is [sill, head] as shares of the floor height")
        check(0.0 <= self.eave_m <= 4.0, "eave_m must be 0-4 m")
        rails = ("bars", "mesh", "solid", "piped", "panel", "balusters")
        check(self.railing is None or self.railing in rails,
              f"railing must be one of {rails} or left out")
        check(all(f in BEARINGS and k in rails for f, k in self.rail_faces.items()),
              "rail_faces gives a compass bearing one of the railings")
        check(0.1 <= self.kerb_m <= 0.95, "kerb_m must be 0.1-0.95 m")
        check(self.wall_texture in ("plaster", "boarded", "ribs_wide", "split_block"),
              "wall_texture must be plaster, boarded, ribs_wide or split_block")
        check(0.0 <= self.pier_corner_m <= 0.5, "pier_corner_m must be 0-0.5 m")
        check(all({"level", "at"} <= set(g) <= {"level", "at", "low_m"} and len(g["at"]) == 2
                  for g in self.not_walls), "not_walls needs level and at, and may give low_m")
        from .wallstrips import check as strips_wrong
        wrong = strips_wrong(self)
        check(wrong is None, wrong)
        if self.cantilevers or self.clerestory or self.clad:
            from .gallery import check as gallery_wrong
            wrong = gallery_wrong(self)
            check(wrong is None, wrong)
        check(all(type(n) is int and n > 0 for n in self.terraces),
              "terraces names storeys: [2, 3]")
        check(0.0 <= self.raised_m <= 3.0 and self.raised in ("posts", "slats"),
              "raised_m must be 0-3 m, on posts or behind slats")
        check(self.panel is None or ({"color", "share"} <= set(self.panel)
                                     and set(self.panel) <= {"color", "share", "back"}
                                     and all(_HEX.match(str(v)) for k, v in self.panel.items()
                                             if k != "share")
                                     and 0.0 < self.panel["share"] < 1.0),
              "panel needs a color and a share between 0 and 1")
        check(0.0 <= self.hood_m <= 2.5, "hood_m must be 0-2.5 m")
        check(all(len(v) == 3 and v[0] < v[1] and 0 < v[2] <= 2.0 for v in self.ledges),
              "each ledge is [from, to, out] in metres")
        check(0.0 <= self.joints_m <= 12.0 and 0.0 <= self.beams_m <= 12.0,
              "joints_m and beams_m must be 0-12 m")
        check(all({"kind", "at", "levels", "width_m", "sill_m", "head_m"} <= set(f)
                  and f["kind"] in ("louvre", "window", "door", "wall") for f in self.fixtures),
              "a fixture needs kind (louvre, window, door, wall), at, levels, width_m, sill_m"
              " and head_m")
        check(self.cornice is None or (
            {"out_m", "deep_m", "drop_m"} <= set(self.cornice)
            <= {"out_m", "deep_m", "drop_m", "bracket_m", "frieze_m"}
            and 0.1 <= self.cornice["out_m"] <= 2.0 and 0.1 <= self.cornice["deep_m"] <= 2.0
            and 0.0 <= self.cornice["drop_m"] <= 3.0),
              "cornice needs out_m, deep_m and drop_m, and maybe bracket_m and frieze_m")
        check(self.parapet_m is None or 0.0 <= self.parapet_m <= 2.0, "parapet_m must be 0-2 m")
        check(self.top_m is None or self.top_m > 2.0, "top_m must be over 2 m")
        check(self.hips is None or (
            {"wings", "pitch", "eave_m"} <= set(self.hips)
            <= {"wings", "pitch", "eave_m", "gablet_m"}
            and bool(self.hips["wings"])
            and all(len(w) in (5, 6) and w[4] > 0 and w[:2] != w[2:4] for w in self.hips["wings"])
            and 0 < self.hips["pitch"] <= 2 and self.hips["eave_m"] > 1.5
            and self.hips.get("gablet_m", 0.0) >= 0),
              "hips needs wings of [E0, N0, E1, N1, width(, eave)], pitch, eave_m, maybe gablet_m")
        check(self.base is None or ({"to_m", "color"} == set(self.base)
                                    and bool(_HEX.match(str(self.base["color"])))),
              "base needs to_m and a color")
        check(all(len(v) in (3, 4) and v[0] < v[1] and 0 < v[2] <= 1.0
                  and _HEX.match(str([*v, "#000000"][3])) for v in self.belts),
              "each belt course is [from, to, out] in metres, and maybe a colour")
        check(self.pilasters is None or (
            {"least_m", "out_m", "from_m", "to_m"} <= set(self.pilasters)
            <= {"least_m", "most_m", "out_m", "from_m", "to_m", "color"}
            and bool(_HEX.match(str(self.pilasters.get("color", "#000000"))))),
              "pilasters need least_m, out_m, from_m and to_m, and maybe most_m and a color")
        check(all(len(v) == 2 and 0 <= v[0] < v[1] <= 8 for v in self.window_m.values()),
              "window_m gives each floor its [sill, head] in metres")
        check(0.0 <= self.sills_m <= 0.4, "sills_m must be 0-0.4 m")
        check(self.wear is None or 0.0 <= self.wear <= 1.0, "wear is 0 to 1")
        check(all({"line", "z", "high_m"} <= set(s) and ("text" in s or "emblem" in s)
                  for s in self.signs), "a sign needs line, z, high_m and a text or an emblem")
        check(all(s.get("emblem", "uh_seal") in signs.EMBLEMS
                  and s.get("font_style") in signs.STYLES
                  and ("board" not in s or len(s.get("board_m", ())) == 2)
                  for s in self.signs),
              "a sign's emblem and font_style must be known, a board needs board_m")
        check(self.tables in (None, "umbrella"), "tables must be umbrella or left out")
        check(self.porch is None or (
            {"face", "depth_m"} <= set(self.porch) <= {"face", "depth_m", "post_m", "soffit"}
            and self.porch["face"] in BEARINGS and 1.0 <= self.porch["depth_m"] <= 12.0
            and 2.0 <= self.porch.get("post_m", 5.0) <= 15.0
            and _HEX.match(str(self.porch.get("soffit", "#000000")))),
              "porch needs a face (compass) and depth_m 1-12, maybe post_m 2-15 and a soffit")
        check(all(f in BEARINGS for f in self.blank_faces),
              f"blank_faces must be bearings from {sorted(BEARINGS)}")
        check(self.roof_form in (None, *ROOF_FORMS), f"roof_form must be one of {ROOF_FORMS}")
        check(all(f in BEARINGS for f in self.glass_faces),
              f"glass_faces must be bearings from {sorted(BEARINGS)}")
        check(self.windows != "panels" or bool(self.infill), "panels need an infill colour")
        check(bool(self.slots) and all(0 <= int(n) <= 6 for n in self.slots),
              "slots are counts of 0-6 to a bay")
        why = innercourt.check(self.undercroft) if self.undercroft is not None else None
        check(why is None, why or "")
        why = dressing.check(self)
        check(why is None, why or "")
        check(self.undercroft is None or self.ground_passage() == "open",
              "undercroft says how the open ground stands, so a photograph has to say that it"
              " is open: set walkway_under: open")
        if self.cast:
            from .castframe import check as cast_wrong
            wrong = next(filter(None, map(cast_wrong, self.cast)), None)
            check(wrong is None, wrong)
        if self.fronts or self.roof_lights:
            from . import fronts
            wrong = [fronts.check_lights(self.roof_lights)] if self.roof_lights else []
            wrong = next(filter(None, wrong + [*map(fronts.check, self.fronts)]), None)
            check(wrong is None, wrong)
        for c in self.columns_at:
            check({"at", "r_m", "z"} <= set(c) <= {"at", "r_m", "z", "plinth_m"}
                  and len(c["at"]) == len(c["z"]) == 2 and 0.05 < c["r_m"] < 1.5,
                  "columns_at needs at: [E, N], r_m and z: [from, to], and maybe plinth_m")
        if self.veil or self.glass_canopy:
            from . import sunscreen
            wrong = [sunscreen.check_veil(self.veil)] if self.veil else []
            wrong = next(filter(None, wrong + [*map(sunscreen.check_canopy,
                                                    self.glass_canopy)]), None)
            check(wrong is None, wrong)
        check(all({"line", "doors"} == set(w) and len(w["line"]) == 4
                  and all(len(d) == 4 and d[0] < d[1] and _HEX.match(str(d[3]))
                          for d in w["doors"]) for w in self.shutters),
              "shutters need line [E, N, E, N] and doors [[from, to, head, colour], ...]")
        check(self.canopy is None or {"out_m", "inner_z", "outer_z"} <= set(self.canopy),
              "canopy needs out_m, inner_z and outer_z")
        for key in ("wall", "trim", "glass", "roof", "door", "frame", "dark_row", "rail",
                    "pier", "infill", "roof_flat", "spandrel"):
            value = getattr(self, key)
            if key in ("roof", "frame", "dark_row", "rail", "pier", "infill",
                       "roof_flat", "spandrel") and value is None:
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
    """'HOLMES HALL' -> 'holmes_hall', 'MĀLAMA 3' -> 'malama_3'. Used as the style id and the
    scene group name. A long vowel is still that vowel: dropped, it left `m_lama_3`, and the
    sheets of fifteen buildings with Hawaiian names were never used."""
    plain = "".join(c for c in unicodedata.normalize("NFKD", name) if not unicodedata.combining(c))
    text = re.sub(r"[^a-z0-9]+", "_", plain.casefold().replace("ʻ", "").replace("`", ""))
    return text.strip("_") or "building"


def unmatched(styles, names, others=()) -> list[str]:
    """The sheets no building will ever ask for: misspelt, or written for a name the map does
    not use. `others` are the ids asked for without a name, by a footprint somebody looked at."""
    known = {slug(n) for n in names if n} | set(others)
    return sorted(k for k in styles if not k.startswith("cch_")
                  and k not in known and re.sub(r"(_b)+$", "", k) not in known)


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
    style = Style(id=building_id, name=name, notes="procedural background, not researched",
                  generic="background")
    if area_m2 < 120 or height_m < 3.6:      # sheds, kiosks, shelters
        style.windows = "none"
    return style


def unverified_style(building_id: str, name: str = "") -> Style:
    """A building near the route with no evidence of how it looks: its measured
    shape in plain grey, with no invented windows or doors."""
    return Style(id=building_id, name=name, wall="#b4b4b4", trim="#b4b4b4", windows="none",
                 generic="unverified", notes="unverified: shape is measured, appearance is unknown")
