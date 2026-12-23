# Buildings from UH's own floor plans

`build-twin` builds each campus building from the UH Planning Space Inventory sheet for
it and the 2023 NOAA lidar, instead of extruding a footprint. The result is one GLB per
building, in the site CRS, with every surface carrying the class the training labels use.

    campus-rover fetch-floorplans --site uh_manoa      # the PDFs, once
    campus-rover fetch-world-data --site uh_manoa      # layers and lidar tiles, once
    campus-rover build-twin --site uh_manoa            # every building
    campus-rover twin-report --site uh_manoa           # a page of what passed and what did not
    campus-rover twin-preview --site uh_manoa --only 1163 --out out/holmes.png

`--only 1163 1055` builds named buildings, `--redo` rebuilds ones already done, `--blend`
keeps the .blend file so you can open what Blender made.

## The five stages

Each writes into `sites/<site>/cache/twin/<number>/`, which is not in git: UH asks that
its plans and the layouts fitted from them are not passed on.

| Stage | Module | What it does |
|---|---|---|
| 1 plans | `sheets.py` | Each PDF page to three masks at 0.3 ft/px: `plate` (anything drawn), `line` (dark line work), `non` (the light grey NON fill: corridors, lobbies, open areas). Reads the page label for its level, the north arrow for rotation, and the match lines that join sheet parts. 208 of 293 pages carry `/Rotate 90`, so coordinates go through the page's rotation matrix. |
| 2 register | `stack.py` | Stacks the floors on each other by FFT cross-correlation, re-ranking candidates by how much plate they share, and joins the parts of a split floor at their match line. A part that lands on top of the ones already placed instead of beside them is handed to stage 3 to position by footprint (see Known limits). Each part's NON fill is kept beside its plate, so corridors travel with the part that drew them. |
| 3 georef | `place.py` | Fits the stack onto the building's mapped footprint: a rotation sweep bounded by the north arrow, Nelder-Mead on IoU, then a tie-break and a final nudge against the lidar. The nudge may not give up more than `snap_max_fit_loss` of footprint overlap (see Known limits). A part with no match line is slid on its own into the footprint area nothing else covers, and `placed_levels` and `placed_non` both apply that slide and the per-level world nudge. |
| 4 heights | `storeys.py` | Grade from a ring *outside* the footprint, because the ground under a building is interpolated. Each floor's roof from the lidar over the part of it nothing covers, so a penthouse and a main roof end up at their own heights. |
| 5 build | `facade.py` + `blend.py` | Surfaces, then Blender: solidify, weld, sharp edges by angle, a 10 mm bevel on the edges a camera catches, Principled materials, GLB out. |

## What the geometry has

Every opening is real geometry, not a texture: four reveal surfaces (two jambs, the head
soffit, the sill), a frame ring with its returns, the glass set behind the frame, and
mullions and transoms as solid bars. Bands, piers and parapets are built from the floor
polygon with shapely, so corners mitre instead of overlapping.

Behind each pane is one `interior` quad. Glass is a dielectric: looked at squarely it
reflects about four per cent and shows whatever is behind, and with an empty shell that
is nothing, so without the backing every window a camera faces renders as a black hole.
It is a stand-in for the room with its own class, not a modelled interior.

**Open galleries.** Where a building's sheet says its corridors are open — which is read
off a photograph, because a plan cannot say whether a corridor is open to the air — the
part of each floor's NON fill lying within one walkway depth of the outside wall is built
as a balcony: slab, balustrade, columns, and the glazing moved to the back of it. Which
elevations get one is read from the plan, not guessed; a floor that reads as all walkway
is not believed and is built as a normal wall.

**Sun shading.** A building whose sheet records `shading: eyebrows` or `shading: fins`
gets it built: an eyebrow is the horizontal slab over a window head, fins are the
vertical blades beside the jambs. Both stand out from the wall and throw the shadow the
camera sees. The four projections are assumptions named in `twin/config.py` — the Space
Inventory sheets draw rooms, not openings, and the lidar cannot resolve a 0.5 ft blade —
and a building overrides any of them from its own photograph. `shading: lanai` is *not*
built from the sheet: where a lanai is the building's own open walkway it is already
drawn from the plan's NON fill by `gallery_bands`, and anywhere else its extent would be
a guess.

## Exposed concrete frames (`frame.py`, `marks.py`)

`facade.py` lays a repeating window bay along a wall. Holmes Hall is not built that way: it is
a concrete frame with bands and columns at the front, walkways open to the air behind them, and
the real wall 4 to 5 m back. A sheet that gives `facade.frame` is built by `frame.py` instead.

- **Where things stand comes off UH's drawing.** `marks.py` reads the PDF's vectors: a column is
  a filled square of 1.4 to 4 ft, a door is a leaf line with the arc it swings through, and a
  room label is a box of text. On Holmes the columns come out at 2.0 ft against 0.62 m measured
  in the photograph. These are written to the cache (`marks.json`), like every fitted layout.
- **Walkway, court or room** comes from the plan's NON fill and the holes in its plates. A label
  printed over a corridor, or a door drawn open across one, blanks the fill and reads as a small
  room, so both are filled back in first; a door opening is closed so that the room behind it
  stays shut. The clean-up runs on a 0.1 m grid turned to the building, so walls come out square.
- **Part sizes** are on the building's sheet, measured off its photographs with the plan's column
  spacing as the ruler. The drawing also shows the sun shelves (2 ft out) and the window posts.
- **Glazing** is built only where a room reaches the outside wall on a bearing listed in
  `glazed_faces`, which a photograph has to show.
- **Guesses** are listed by name under `guesses` and travel in the spec's notes.

Two faults this work turned up, both older than it:

- **Fine geometry was being crushed.** The spec was saved as 32-bit floats in map coordinates. At
  a northing of 2,355,446 m those step by 0.25 m, so on every plan building a 0.22 m window
  reveal, a frame or a joint could land on the wall it stood off, and Blender threw the collapsed
  faces away. Specs are now saved as doubles.
- **Holmes Hall was on back to front.** The two ways round fit its near-symmetric footprint almost
  equally, and a weak lidar vote (0.28 against 0.19) beat the sheet's north arrow. The scanned
  penthouse, the arrow and photographs of both sides agree on the other way round, now set on its
  sheet (`rotation_deg`). The same vote decides other near-symmetric buildings, and they have not
  been checked against photographs yet.

## What a photograph has to answer first

A plan is not used at all until a photograph has said how the building's corridors work.
This is a rule, not a preference: where a corridor is open to the air, the glazed wall
stands at the *back* of a walkway, a couple of metres behind the plan's outline. Build it
from the plan alone and a whole facade moves.

So each building's style sheet in `sites/<site>/buildings/<id>.yaml` carries
`corridors: open` or `corridors: enclosed`, read off UH's own campus-map photographs
(`campus-rover fetch-photos`) and cited in its notes. `twin/evidence.py` resolves each
sheet to its building number from the URLs it cites and hands the twin what a photograph
backs — the corridors answer, wall and glass colours, and the bay rhythm. Without the
answer `pipeline` refuses tier A and says which evidence is missing.

73 of UH's 142 plan buildings have open corridors: more than half the campus circulates
outdoors. The gallery itself is still not guessed — `facade.gallery_bands` reads where
the walkway runs off the plan's own NON fill.

Settings stack in order of authority: `config.DEFAULTS`, then that photo evidence, then
the building's own `sites/<site>/twin/<id>.yaml`, which can correct a measurement if it
cites its own photograph.

## Tiers

- **A** the plan fitted and was used. Gates: a photograph has answered the corridors
  question, then containment 0.80, coverage 0.45, lidar IoU 0.50, and a stronger fit
  required when the rotation disagrees with the north arrow.
- **B** no usable plan, so stepped massing from the lidar alone: 1 m histogram bins over
  the roof, each at least 6 % of its area, merged within 1.5 m.

A building can be forced to a tier in its own sheet, with the reason recorded —
`sites/uh_manoa/twin/1212.yaml` does this for the Stan Sheriff Center.

## Per-building sheets

`sites/<site>/twin/<number>.yaml` overrides anything in `config.py` for one building, and
every value in it has to cite where it came from. Colours are measured off UH's own
photographs; `sites/uh_manoa/twin/README.md` says how, and lists what each kind of fit
mistake needs. `sites/uh_manoa/twin/1163.yaml` (Holmes Hall) is the worked example.

## Known limits

- **A sheet part can join on top of its neighbour.** The parts of one level are
  different sheets of the same floor, so they tile — they meet at the match line and
  barely overlap. When `match_line_offset` reads the wrong line it returns a near-zero
  offset rather than failing, and the part lands on the one before it. Biomedical
  Sciences had six parts at level 1 whose centroids were all within 7 ft of each other,
  77% overlap, so its plan covered 15% of its footprint and read as a bad fit rather
  than a bad stack. A part covering the ones already kept by more than
  `max_part_overlap` is now placed by footprint instead, like any part with no match
  line. The offset itself is not fixed: a building with several such parts can still
  end up on lidar massing, and will say so.
- **A tower's floors can be drawn alone in the middle of their sheet.** With no wall of the
  floor below to line them up by, stage 2 leaves them where the sheets happen to overlap:
  Kuykendall Hall's top floors stood on its four-storey wing. The lidar settles it
  (`place.stranded`): a floor whose roof is 3 m lower than one it fits under elsewhere on the
  same building moves there, and `georef.json` records the move (`stranded_ft`), on top of any move its part
  already has (`group_place`). A pose
  somebody has accepted by eye is left alone. The same sheets draw the wing's roof beside the
  tower's fifth floor with the same pen, which reads as a storey too many; `plans: {roof_drawn:
  [5]}` cuts that sheet to what the floor above stands on, from a photograph that counts the
  storeys.
- **A top floor can be drawn to the edge of the slab.** Saunders Hall's seventh-floor sheet
  outlines the slab the storey stands on, and on two sides the wall is 2 m inside it. `plans:
  {set_back: [7]}` moves that floor's walls back to where the lidar's roof ends
  (`setback.py`), and `drawn.json` records by how much (`set_back_m`). It is set by hand, from
  a photograph that shows the terrace.
- **A storey can be drawn where there is only a roof.** Bilger Hall's sheet outlines the lower
  roof at its east end as if it were rooms, and the hall came out a storey too tall there.
  `setback.not_there` takes a storey off where the lidar sees a flat roof, at least 60 m2 of it,
  no higher than that storey's floor (`not_there_m2` in `drawn.json`). A court or a glass roof
  lets the lidar through to the ground and is left as drawn.
- **A storey can be stacked on the roof it is under.** Level 2 of Campus Services is a mezzanine
  in a flat 6.6 m shed, and stood on top of it. Where the lidar's flat roof over a level lies
  below that level's floor, the storeys are pressed together under it (`storeys._under_the_roof`).
- **A plan knows storeys, not halls.** Kennedy Theatre's stage tower is 25 m tall on a plan of
  2.8 m storeys. `lidar_shape: true` in the building's sheet builds it on the lidar's shape.
- **A sheet can lie further off than the last fine step looks.** `drawing.line_up` slides each
  floor's cut lines onto the floor below's, up to 4 ft. A best match at the very end of that
  reach is the slope of a better one, so it then looks 16 ft out, and takes what it finds only
  when a fifth more of the lines fall on each other.
- **How softly a sheet is drawn decides how some buildings stack.** `read-plans` used to switch
  line smoothing off for the whole process after its first building, so a plan's fit depended on
  what had been read before it. The setting is put back now (`sheets.smoothing`), and since
  neither way is right for all, each plan is fitted both ways and the better one kept
  (`drawn.better_fit`): the overlap with UH's surveyed outline, less a hundredth for each floor
  that had to be moved onto its roof, less what the column grid says. A building on two sheets
  carries one grid of columns across the join, and Holmes Hall's sheets joined half a bay out
  still covered the outline better (0.948 against 0.938). `georef.json` records the choice
  (`smooth`, `off_beat`). None of the 142 plans fits worse for it; 42 took the smoothed reading.
- **The lidar nudge is held to the footprint.** Stage 3 ends by sliding the placed plan
  onto the lidar's building cells, because mapped footprints drift. That mask is every
  cell over 2.5 m, so it also holds the neighbours and the tree canopy, and chasing it
  freely used to walk a building metres into the one next door. A nudge is now refused
  if it costs more than `snap_max_fit_loss` (0.02) of footprint IoU. The allowance is in
  IoU, so it is relative to the building: half a metre off a 60 m block is within it and
  gets corrected, the same half metre off a 10 m hut is not. That is the conservative way
  round, because UH's footprint is the surveyed number and the mask is a proxy.
- **`fit_iou` is measured after the pose is final.** It used to be the number the angle
  sweep scored, which is taken before the loose-group refit and the lidar nudge have
  moved anything, so a flagged building could show a fit it did not have.
- **The window module is an assumption.** The Space Inventory sheets draw rooms, not
  window openings, and the lidar cannot resolve them, so the 10 ft bay / 3 ft pier
  default is named as an assumption in `config.py`. A building whose photograph shows
  otherwise overrides it in its own sheet. Partition spacing in the `line` mask is a
  possible real source and has not been tried.
- **Roofs are textured from the lidar's return strength**, which shows roof materials,
  vents, ducts and parapets but is half-metre data and has no colour. An aerial image
  gives a sharper, colour roof: `build.py` carries the relief-shift and crop code for
  one, and records which was used. In the assembled world every roof wears USDA's NAIP
  photograph instead (`campus-rover fetch-aerial`, public domain, 60 cm a pixel, leaned to
  each roof's height). The State's sharper Vivid 2022 mosaic is licensed Maxar data and is
  not used.
- **Lidar massing glazes a building whether or not a photograph says so.** A plan is
  only used once a photograph has answered the corridors question, but the massing path
  is built for any footprint, and 99 of the 110 `PASS-B` buildings have no style sheet
  at all. Their bay rhythm, window ratio and wall colour are the named defaults in
  `twin/config.py`, which is a guess by the project's own rule. Nothing guessed reaches
  the world: `into_world.built` takes only `PASS` and `REVIEW`, every one of which has a
  photograph behind it, and refuses any model marked `glazed` without `evidence_backed`
  even if that filter is ever widened. Those 110 models are a twin-internal artifact,
  shown in `twin-report` and `twin-preview`; the world builds those buildings itself,
  plain grey in the corridor and procedural only past `tier_b_m`.
- **No building has a measured roof colour.** A sheet can carry one (`roof:`), and a
  measured colour now tints the lidar crop rather than being thrown away by it, so the
  return strength gives the vents and seams and the sheet gives the colour. None is
  recorded: the campus-map photographs are taken from the ground, so most do not show a
  roof at all, and the rover's camera never sees one. Miller Hall is the exception worth
  knowing about - its aerial shows a red tile apron around a near-white membrane, two
  colours the twin's single roof plane cannot both carry.
- **That roof image only reaches `twin-preview`, not `build-world`.** The world's
  `Scene` carries tiling materials, not a picture per building, so a twin roof is flat
  there. The rover's camera never sees a roof, so this has been left alone.
- **Doors only at the 19 points UH maps** (layer 7002 Automatic Doors, 12 buildings).
  There is no general door layer, and the sheets draw no door swings — Holmes page 2 has
  1,263 drawing operations of which 10 are curves, and those are the north arrow.
- **Friction and curb heights** are not this pipeline's business; see `physics.py`.
