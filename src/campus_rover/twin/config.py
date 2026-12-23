"""Per-building settings for the twin, and the defaults they sit on.

A building needs a config only when the automatic fit gets it wrong. Those files are
hand-written fixes, so they live in the site (`sites/<site>/twin/<number>.yaml`) and
belong in git; everything they do not mention comes from `DEFAULTS` below. Sections
merge one level deep, so a config can set one facade value without restating the rest.
"""

from __future__ import annotations

import copy
from pathlib import Path

# Lengths in feet are the units the plans are drawn in; metres elsewhere.
DEFAULTS: dict = {
    # Which sheets to read and how far a floor may shift against its neighbour.
    "plans": {
        "max_level_shift_ft": 60,
        "min_part_sf": 150,
        "use_mezzanine": False,
        "skip_labels": ["ALL"],       # add "400" for a sheet that is only a plant room on
                                      # the roof, or every storey comes out too low
        "basement": False,            # draw the 000 sheet too: it shows above the ground
        "set_back": [],               # storeys a photograph shows behind a terrace, where the
                                      # sheet draws the slab's edge: the lidar says how far
        "roof_drawn": [],             # storeys whose sheet also draws a lower wing's roof:
                                      # only what the storey above stands on is kept
        "group_offsets_ft": {},
        "composite_min_overlap": 0.8,
        # How much of a sheet part may lie over the parts already placed. The parts of
        # one level are different sheets of the same floor, so they tile and should
        # barely overlap at all; past this they are taken to have stacked and are
        # placed by footprint instead. ASSUMPTION, named because no source gives it.
        "max_part_overlap": 0.35,
    },
    # Fitting the plan onto the mapped footprint.
    "georef": {
        "rot_step_deg": 2,
        "fit_scale": False,
        "tie_iou": 0.03,
        "prior_window_deg": 60,
        "prior_penalty_per_deg": 0.003,
        "lidar_refine_m": 4.0,
        # How much mapped-footprint overlap the lidar nudge may give up. The lidar's
        # "built" mask is every cell over 2.5 m, so it holds the neighbours and the
        # canopy too; the footprint is surveyed. ASSUMPTION, named because no source
        # gives it: 0.02 lets the nudge correct real drift, not leave the footprint.
        "snap_max_fit_loss": 0.02,
        # Also sweep the four angles that square the plan to UH's mapped footprint.
        # The footprint is surveyed, so these are evidence, not a guess, and they are
        # not held to the north arrow's window. Set False to search the arrow alone.
        "use_footprint_axis": True,
    },
    # Floor elevations from the lidar.
    "heights": {
        "floor_ratio": None,          # e.g. [20, 13, 13] for a taller ground floor
        "parapet_m": 0.9,
        "min_ff_m": 2.8,
        "max_ff_m": 7.0,
        "min_region_m2": 25,
        "tier_b_floor_m": 3.8,
        # Metres over the grade of each drawn floor, lowest first, read off a photograph
        # whose scale is the lidar's height for the same wall. Left out, every storey is as
        # tall as the next, which a hall on a raised basement is not.
        "floor_z": None,
    },
    # The facade itself. `module_ft` is one window bay; `pier_ft` the solid between bays.
    "facade": {
        "band_depth_ft": 1.6,         # how far the slab band stands out past the glass
        # Sun shading, built only where a photograph recorded it on the style sheet.
        # ASSUMPTIONS, named because the Space Inventory sheets draw rooms and not
        # openings, and the lidar cannot resolve a 0.5 ft blade: a building overrides
        # any of these from its own photograph, cited.
        "eyebrow_depth_ft": 2.0,      # how far the slab over a head projects
        "eyebrow_thick_ft": 0.5,
        "eyebrow_overhang_ft": 0.5,   # how far it runs past the opening each side
        "fin_depth_ft": 1.5,          # how far a vertical blade beside a jamb projects
        "fin_width_ft": 0.5,
        "sill_ft": 3.0,               # spandrel height above the floor
        "head_ft": 1.0,               # solid band under the floor above
        # ASSUMPTION, named because no source gives it. The bay rhythm is not in the
        # plans (the Space Inventory sheets draw rooms, not window openings) and not in
        # the lidar. 10 ft bay / 3 ft pier is a punched-window wall: a 7 ft opening in a
        # 3 ft pier. The twin's old 5 ft / 0.8 ft came from a facade *texture* repeat;
        # built as geometry it gives a curtain wall on 9 in mullions, which almost no
        # building on this campus is. A building whose photograph shows otherwise
        # overrides both numbers in its own sheet.
        "module_ft": 10.0,            # one window bay
        "pier_ft": 3.0,               # solid pier between bays
        "mullion_ft": 5.0,            # vertical mullion spacing inside a bay
        "reveal_m": 0.22,             # how far the glass sits behind the wall face
        "wall_m": 0.30,               # wall thickness
        "transom": True,
        "glass_back_m": 0.6,              # horizontal bar across tall glazing
        "open_ground_from_non": False,
        # Which faces stand open at the ground, and how deep the opening runs. The faces
        # come from a photograph with a north arrow (`open_ground_faces` on the style
        # sheet) and are the only thing that bounds the opening: a plan draws rooms, not
        # open air. The depth left as None falls back to one bay (`module_ft + pier_ft`),
        # an ASSUMPTION for the same reason the bay rhythm is one -- a portico's depth is
        # not in the plans and not in the lidar. A photograph overrides it, cited.
        "open_ground_faces": [],
        "open_ground_depth_m": None,
        # An open gallery (balcony walkway) along the facade. Only turned on by a
        # building's own sheet, from a photograph: a plan cannot say whether a corridor
        # is open to the air. Where it runs then comes from that floor's NON fill.
        "gallery": False,
        "gallery_depth_m": 2.4,
        "gallery_slab_m": 0.35,
        "balustrade_m": 1.05,
        "column_m": 0.30,
        "column_spacing_ft": 20,
        # An exposed concrete frame with open walkways (`frame.py`), instead of the window
        # rhythm above. A mapping of part sizes measured off the building's photographs;
        # its `guesses` list names whatever no photograph settles.
        "frame": None,
        "door_width_m": 1.9,          # a pair of leaves at a mapped automatic door
        "door_height_m": 2.4,
    },
    # Colours are measured off UH's own photographs; see sites/<site>/twin/README.
    "materials": {
        "wall": "#E2DCCF",
        "wall_texture": True,
        "glass": "#0E0C0A",
        "glass_specular": 0.50,
        # Float glass is optically smooth: its reflection of the sky and the trees is a
        # mirror, not a sheen. 0.35 blurred that away and left the pane reading as a hole.
        "glass_rough": 0.12,
        "interior": "#2A2724",        # the stand-in surface one pane-depth behind glazing
        "frame": "#5A5A58",
        "ground_wall": "#B9B2A3",
        "roof_parapet": "#CFC9BC",
        "soffit": "#CFC9BC",
    },
    "roof": {
        "k_prior": [0.075, -0.23],    # aerial relief shift per metre of roof height
        "window_m": 3.5,
        "min_shift_score": 0.15,
        "flat": False,                # a photograph shows a flat roof: what stands on it is
                                      # plant, not a slope
    },
    "tier": "auto",                   # "A" plans only, "B" massing only, "auto" plans then massing
}


def merge(base: dict, over: dict) -> dict:
    """`over` on top of `base`, one level deep: a section is updated, not replaced."""
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = {**out[k], **v}
        else:
            out[k] = v
    return out


def load(number: str, folder=None, buildings=None) -> dict:
    """The settings for one building, in order of authority.

    `DEFAULTS`, then what UH's photographs establish (the style sheets in
    `sites/<site>/buildings/`, read by `evidence`), then the twin's own sheet for this
    building. The twin sheet is last because it is written against the geometry the twin
    actually produces, so it can correct a measurement the other sheet got wrong - but it
    has to cite its own photograph to do so.
    """
    stack = dict(DEFAULTS)
    if buildings:
        from .evidence import overlay
        stack = merge(stack, overlay(number, buildings))
    over: dict = {}
    if folder:
        for name in (f"{number}.yaml", f"{number}.yml", f"{number}.json"):
            p = Path(folder) / name
            if p.exists():
                import yaml
                over = yaml.safe_load(p.read_text()) or {}
                break
    return merge(stack, over)
