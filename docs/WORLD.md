# The 3D Training World

`campus-rover build-world` turns a site into a labelled 3D world the rover's vision models can train in. The first one covers the UH Mānoa route corridor: **Holmes Hall → Campus Center → Architecture**, an 869 × 674 m box.

| From above | Holmes Hall and POST |
|---|---|
| ![aerial](img/world_aerial.jpg) | ![holmes](img/world_holmes.jpg) |

| Rover camera (0.7 m high) | Labels for training |
|---|---|
| ![rover](img/world_rover.jpg) | ![labels](img/world_labels.jpg) |

| Real stair treads at the Architecture building | Painted curb, sidewalk and road |
|---|---|
| ![stairs](img/world_stairs.jpg) | ![curb](img/world_curb.jpg) |

The plan and the reasoning behind it are in [CAMPUS_3D_PLAN.md](CAMPUS_3D_PLAN.md).

## The sourcing rule: nothing in the corridor is guessed

Every shape, position and colour near the route comes from a named data source. Where there is no evidence, the world shows less instead of inventing something.

| Part | Source | If there is no data |
|---|---|---|
| Terrain | 2022–2023 NOAA/USGS lidar, ground points | Site is built flat and says so |
| Ground surfaces: road, walkway, grass, planter, gravel, ramp | UH campus map land-cover polygons (the layer behind UH's printed basemap) | Lidar brightness plus mapped roads |
| Curbs, and which are painted red, yellow, green or blue | UH land cover for the line; the raw lidar points for the height of the road beside it and of the walk behind it, metre by metre | No curb; 15 cm where the points are too few to say (`curb_edge_m` in `world.json` splits the two) |
| Stairs | UH land cover has every tread as its own polygon; each is set flat at the lidar ground height under it | No stairs |
| Walls and rock walls | UH land cover for the outline; height from the lowest solid lidar returns inside it | **Drawn flat** when the lidar measured no height |
| Parking-stall and sports-field lines | UH basemap lines, with their colours | No lines |
| Crosswalk paint | HDOT's 2022 survey publishes the painted footprint as a polygon, so the width is measured, not assumed: 23 of them fall in the corridor. Elsewhere the bars are drawn at an assumed 3 m. `world.json` splits the two under `crosswalk_width` | Assumed 3 m wide, and only where the map draws a crosswalk |
| Building footprints | UH campus map; City and County of Honolulu footprints; OpenStreetMap | Building is not built |
| Building shape | Lidar roof heights inside each footprint | One box at the mapped height |
| Roof type (flat, pitched, complex) | The City and County of Honolulu's 3D building scene layer surveyed it; 93 of our buildings have one. The lidar still measures the surface, so it decides the geometry -- the survey only moves the bar for calling a roof pitched, and `world.json` counts every disagreement under `city_roof_vs_lidar`. A classification is only taken as being about this building when the city's survey is not older than the building and its mesh covers the mass the lidar measured; the six that fail are listed with their reason under `city_roof_not_this_building` | The lidar slope alone, as before |
| Floor layout (slabs, courtyards, open galleries, room blocks, columns) | UH floor plans fitted onto the lidar roof (`build-twin`: 114 of the 142 buildings with plans) | Stepped massing from the lidar |
| Window openings, reveals, frames, mullions | Built as geometry, on a bay rhythm that is **an assumption**: the Space Inventory sheets draw rooms, not openings, and the lidar cannot resolve them. Named as one in `twin/config.py`; a building overrides it only from its own photograph | 10 ft bay on a 3 ft pier |
| Open balcony walkways | The part of each floor's NON fill within one walkway depth of the outside wall, on a building whose photo says its corridors are open | Glazing in the wall plane |
| Roof surface | The lidar's own return strength off the roof: membrane against gravel against metal, vents, ducts, parapets | Flat grey |
| Wall colour, windows, shading, ground floor | A style sheet citing UH's photo of that building | **Plain grey shape, no windows** (`unverified`) |
| Number of floors | UH Planning's floor-plan PDFs: one sheet per level (76 of the 95 buildings) | The photo, when it shows the floors; otherwise the measured height |
| Roof colour | The photo, when it shows the roof; otherwise a grey whose lightness is the measured lidar brightness of that roof | Neutral grey |
| Doors | UH's Automatic Doors layer | **No door** |
| Trees | UH tree survey: position, species, height, crown | Height from the lidar canopy |
| Props | UH campus map layers | Not placed |
| Street lights | UH's light-pole survey for the position; lidar for the height | **Not drawn** when the lidar shows no pole 2–12 m tall |

Since 2026-12-22 the owner allows **marked guesses for small building details** no photograph
settles (door pulls, wall lights, stains). Each is listed under `guesses` on the building's own
sheet and reported with it; nothing measurable may be filled in this way.

Generic "background" buildings are only allowed more than 120 m from the route. The year a building was built is never used to guess its look.

**What still involves judgement.** A curb stands as high as the lidar measured it, which on the corridor is 7.2 km of curb edge, with another 0.5 km measured as dropped to the road; 5.0 km had too few points and is drawn 15 cm high, the standard 6-inch curb (see "Terrain and curbs"). A wall UH surveyed but the lidar could not measure takes that same height, which is an assumption and is counted as one; UH files these polygons in its Curbs layer, so a curb is the honest floor, and draping them flat instead left an obstacle the planner blocks invisible to the camera that has to see it. Textures are generic CC0 material photos from Poly Haven and ambientCG (`fetch-pbr`), retiled to their measured real-world size; they show what concrete or asphalt looks like, not UH's actual pavement. Where a photographed set exists the *ground* takes the photo's own colour, so the flat tint that stood in for it is dropped; paint keeps its colour and takes only the surface's relief, because paint covers concrete's colour but not its grain; and a surface whose colour was measured -- a wall read off UH's own photograph, a leaf, a roof -- keeps the measurement and takes only the photograph's variation (see "A measured colour is not the stock photo's colour"). Wall colours and window patterns are read off one photo per building by eye. Floor counts come from UH's floor plans for 76 buildings; for the other 19 they come from the photo or the measured height. A plan's count covers the whole building, so it is matched to the roof level it explains best, which leaves a few odd floor heights where a raised basement or a sloping site is involved. Seven halls on the Quad have theirs from photographs instead (see "Columns, cornices and real floor levels"). Prop shapes are generic and their facing is arbitrary. People and vehicles are synthetic by design: the crowd model places walkers, but that a knot of people stands still, that someone uses a wheelchair, and that 12 % of the mapped outdoor seats are taken are assumptions in the scenario (`group_share`, `wheelchair_share`, `seated_share`) — nothing records how busy a bench is. Where a seated person sits is data: UH's Outdoor Seating layer.

### Checks against official data the world was not built from

| Check | Result |
|---|---|
| Lidar ground vs. Honolulu 5 ft contours (3,837 points) | Median difference 0.46 m, 90 % within 1.64 m |
| Lidar ground vs. State 100 ft contour (207 points) | Median difference 0.58 m |
| Lidar roof heights vs. the city's 3D building layer, Z_Max − Z_Min (61 buildings) | Median difference −0.21 m, median absolute 0.58 m; 79 % within 3 m |
| Lidar roof type vs. the city's surveyed ROOFTYPE (54 buildings that state one) | 50 agree, 1 differs, 3 too complex to call |
| Lidar roof heights vs. the Honolulu footprint layer's `gis_height` (78 buildings) | Median difference −2.79 m; 49 % within 3 m |

The contour check found that the lidar files measure height from a different reference: they sat a steady 21.8 m above both contour sets. `world.vertical_shift_m: -21.8` in `site.yaml` corrects that.

The two height checks disagree because they measure different things, and the disagreement is the point of running both. The city's 3D building layer publishes a top and a base elevation per building, which is the same quantity the lidar measures, and the two agree to a median 0.58 m. The footprint layer's `gis_height` is a photogrammetric highest point minus the lowest ground anywhere under the polygon, so on a slope it is larger by roughly the fall across the building; against it the model reads 2.8 m low. Reading the lidar three other ways (raw 98th percentile, raw maximum, unfiltered roof) moves that figure to −0.9 m and +0.6 m but never gets it within 3 m for more than 61 % of buildings, so nothing is gained by chasing it. The model keeps the roof above the ground beside the building, which is what a rover's camera sees and what the 3D layer confirms.

### A tree's trunk and its crown are not the same obstacle

The rover goes round a trunk and drives under a crown. Both used to be class `tree` and both
counted as blocked, which nothing else in the project agreed with: the physics collides with
the bark and not the leaves, and the planner's raster blocks the trunk disc and leaves the
ground under the crown traversable. The crown is now its own class, `canopy`, with its own
traversability level, `overhead`. The split comes from UH's own measurements, not a guess
about the picture: the crown is placed on the trunk top, and of UH's 3,626 trees 96.6 % have
a crown base at or above 1.1 m — the rover's 0.7 m camera mast plus margin — at a median of
4.59 m. The 123 saplings whose crown the rover really would hit stay `tree` and stay blocked.
`world.json` counts the three cases under `tree_crown_reach`, the third being a scanned CC0
model, which is one mesh whose trunk and leaves cannot be told apart.

### Whether a footprint is a building at all

A footprint layer carries polygons with nothing under them, and the massing used to turn each into a full-height box. A footprint is now drawn only where the lidar finds something standing on it, measured against the ground at each cell rather than one base elevation for the whole footprint — on the Manoa slope the bare ground climbs several metres across a footprint and used to count as building. A cell with no building return but with ground returns is open to the sky and is left open, which keeps courtyards, lightwells and the gaps between wings from being roofed over.

A real building covers 94-100 % of its own footprint by this measure. Eight footprints covered 0-6 % and are not drawn; they are listed in `world.json` under `footprint_with_no_building` with the measured share, the height they would have been given, and how far they are from the route. The two largest are named for what they are: the UH Tennis Complex (9,241 m², 1.8 % solid) was a 12 m building over an acre of open-air courts, and Andrews Outdoor Theatre (1,241 m², 6.3 %) was a 12 m building over an amphitheatre. A 1,248 m² unnamed city polygon 113 m from the route had 174 m of UH's own surveyed walkway and eight stair runs inside it. Campus-wide 92 % of footprint area is still drawn: 159,624 m² of 172,858 m².

Two more kinds of footprint with no building of their own came out of looking at the thirteen plain grey ones near the route on the public aerial photograph. An outline drawn round several buildings that are already in the model (OpenStreetMap has one round Bachman Annexes 9-12; it had become a 17 m box over all of them) is recognised by what it contains (`world.is_group_outline`: two or more buildings, each at least 80 % inside it). The rest need an eye, and what was seen is written in `sites/<site>/footprints.yaml` with its source: one was a slab over the courtyard of Hemenway Hall, where UH's survey has eighteen tables and the photograph a row of sunshades; one is the south end of Edmondson Hall and now wears Edmondson's sheet. The ten left have no photograph on UH's pages and stay measured shapes in plain grey.

Where a building is real but a surveyed walkway still runs through its footprint, the model has no photograph saying whether the ground floor is open, so it draws it solid and raises a `walled-walkway` check naming the metres. Four buildings near the route carry one, at 9, 49, 71 and 77 m of walkway each.

## What is in it

| Part | Count (UH corridor) |
|---|---|
| Campus buildings, each with a photo-based style sheet | 94 |
| Other buildings from city and OSM footprints | 82: 8 near the route as plain grey, the rest far background |
| Open areas left to the terrain (tennis courts, amphitheatre) | 2 named, plus 8 footprints the lidar found nothing standing on |
| Doors | 16, on 8 buildings |
| Ground polygons | 3,880: walkways, roads, lawns, planters, ramps, gravel, courts, water |
| Stair treads | 1,518 |
| Curbs | 989, of which 205 painted (red, yellow, green, blue) |
| Walls | 830: 157 with a measured height, 673 drawn flat |
| Painted line segments | 15,524 |
| Trees | 2,057, of which 1,913 are as wide as UH measured them (`CANOPY_DIAMETER_M`); heights all from lidar, because UH's layer has no height field |
| Shrubs, ground cover and ferns UH has surveyed | 613 at their mapped positions: 342 bushes, 126 ti, 82 grass, 63 ferns. 541 as wide as UH measured; 4,621 more scattered in beds UH has not surveyed |
| Plants carrying one of UH's headings | 663 lei, 576 comestible, 485 canoe, 405 medicinal, 284 native, 115 IUCN red list, 44 dedicated trees, 7 City and County exceptional trees |
| Benches, bins, call boxes, bike racks and more | 752, of which 422 benches use a real CC0 model |
| Street lights | 197 placed at lidar-measured heights; 478 surveyed lights not drawn (bollard and wall lights the lidar cannot size) |
| People, bikes, skateboards, wheelchairs, cars, carts, chickens, cats | 2,959 at a Monday class change: 1,256 people, 332 bikes, 39 skateboards, 10 wheelchairs, 1,300 cars, 4 carts, 14 chickens, 4 cats |
| Parked cars | 1,300, in the 2,469 permit stalls, visitor and accessible stalls, structures and car-share bays UH maps |
| Moped and motorcycle bays | 33 inside the build, mapped and counted but left empty: no free model of a moped exists |
| Buildings carrying one of UH's overlays | 18: student, faculty or East-West housing; roof PV; LEED rating |
| Traditional land divisions the site covers | 7 `ili `aina: Kauwala`a, Kanewai, Pa`akea, Pilipili, Puahia, Punahou, Wailele |

Every mesh has a semantic label: `road`, `walkway`, `grass`, `curb`, `stairs`, `ramp`, `wall`, `planter`, `gravel`, `rock`, `water`, `sports_court`, `road_marking`, `building`, `window`, `door`, `roof`, `tree`, `person`, `bicycle`, `skateboard`, `wheelchair`, `car`, `cart`, `chicken`, `cat`, and one per prop type (`bench`, `trash_can`, `emergency_call_box`, ...).

## Build it

```bash
pip install -e ".[dev,world-data]"
```

```bash
campus-rover fetch-layers --site uh_manoa
```

```bash
campus-rover fetch-world-data --site uh_manoa
```

```bash
campus-rover fetch-assets --site uh_manoa
```

```bash
campus-rover build-world --site uh_manoa --out out/uh_manoa --scenario class_change
```

```bash
campus-rover view --dir out/uh_manoa
```

- `fetch-layers` downloads the UH campus map layers (buildings, trees, props, doors).
- `fetch-world-data` downloads walkways and roads, six lidar tiles (about 315 MB), and the official open data listed below. Downloads go to `sites/uh_manoa/cache/`, which is not in git.
- `build-plans` fits UH's floor-plan PDFs (cached in `cache/floorplans/` by earlier floor-count runs) onto their buildings and saves the layouts to `cache/plans/`. Run it before `build-world` to build from plans.
- `check-lidar` says how far the lidar lies from UH's survey (see "The lidar is moved onto the survey"); `read-curbs` measures the road and the walk on each side of every curb from the raw points, and `build-world` uses it when it is there. Run it after `fetch-world-data`, and with `--campus` for a `--campus` build.
- `build-walknet`, `build-traversal` and `measure-curbs` build the rover's network and labels from the cached survey (see "For the rover" below).
- `fetch-assets` downloads the free 3D models listed in `assets.py`. Without them the build still works and uses simple stand-in shapes.
  - A plant scan from Poly Haven is a *tray* of four to six plants, not one, so `split_specimens` cuts it into the plants it holds and keeps the result in `cache/assets/specimens/`. Placing the tray whole, then scaling its own height to the height a plant of that kind has, made a ti plant about 9 m across.
  - A scan is used for vegetation only while it still carries its own photograph and can reach that height within 0.6-1.4x its own size. Over `max_tris` a model is simplified, which drops the texture coordinates and leaves an average colour: at the range the rover's camera works at that is a pale blob, so the three big tree scans (jacaranda and the two island trees, millions of triangles at source) are not used and the species-shaped procedural trees with photographed leaf cards are.
- `build-world` takes about 40 seconds and writes:

| File | For |
|---|---|
| `world.usdc` + `textures/` | **Isaac Sim.** Z up, meters, labels, collision, textured preview materials. Keep the `textures` folder next to the file. |
| `agents_<scenario>.usdc` | People and vehicles for one scenario, as a separate layer. |
| `world.glb`, `agents_<scenario>.glb` | The browser viewer, Blender, anything that reads glTF. |
| `world.json` | Report: each building's tier, height, floors and where its look came from; the checks above; every source with its retrieval date. |
| `index.html` | The viewer: fly around, ride the route at rover height, switch to label colours. |

The demo campus builds with no downloads: `campus-rover build-world --site demo_campus --out out/demo --scenario test`. It is an invented site with no lidar, so the ground is flat and buildings are boxes.

### In Isaac Sim

Open `world.usdc`, add `agents_class_change.usdc` as a sublayer or reference, add a Physics Scene, and drop in the rover. Site coordinates are recentred; the offset is stored in the layer metadata as `campus:originOffset`.

## What stands round the model (`surroundings.py`)

The detailed model ends 160 m from the rover's routes (`--focus`), and a camera does not. It used
to look out on grey nothing. `campus-rover fetch-surroundings --site uh_manoa` reads two public
sources once (about a minute) and `build-world`, `build-explorer` and `build-isaac` lay them round the model:

| Ring | Reaches | Made of |
|---|---|---|
| Past the edge | the campus lidar, 2 km square | the lidar's bare ground at 2 m; every building upright on its surveyed footprint at its lidar height, its roof wearing the aerial photograph; a tree of the measured height and crown width at each crown the lidar saw, in the colour the photograph shows it |
| `near` | 1.6 km each way | USGS 10 m ground under the photograph at 1.2 m a pixel |
| `far` | 9 km each way | the same at 40 m and 9.6 m a pixel: the Koʻolau ridge, Tantalus, Diamond Head, Waikīkī, the sea |

- All of it has the class `background`: blocked, no collision, never a place for a route or a
  training frame. UH's own buildings out there keep the look of their style sheets; the city's
  take the plain background look, as every building over 120 m from a route may.
- UH's own buildings out there are drawn from their plans and style sheets like those beside a
  route (`footprints_beyond`), so a hall 300 m off has its real windows and galleries. All 88
  cost about 175,000 triangles more than plain shapes. The city's houses keep the plain look.
- A building the lidar calls a building and no footprint map lists is drawn from the lidar's own
  outline and counted (`surroundings.town.from_lidar_only` in `world.json`).
- The roofs out there are brought down to 100,000 triangles together. The simplifier counts how
  far a surface moves, and a flat roof can shrink to nothing without moving: until 2026-12-28
  whole roofs were missing beyond the detailed corridor (halved, the campus' own roofs kept 39 %
  of their area). `slim(hold_edge=True)` hangs a skirt from every open edge while it works, which
  keeps 100 % at a third of the triangles.
- The two height references differ by a constant, measured where they overlap and recorded as
  `height_reference_shift_m`.
- Dark earth lies 15 cm under everything the ground is made of (`add_bed`). Surveyed pieces
  that meet edge to edge leave a hairline now and then, and the sky showed through it as a row
  of bright dots along the curb.
- Far out to sea the photograph is filler (stretched pixels, bare corners). Past a kilometre or
  so from shore the water takes the median colour the photograph shows nearer in.

## Fan palms

UH surveys 138 fan palms, most of them loulu. They were fourteen flat cards in a ring, which
from the path is a green umbrella. Each is now a ball of pleated fans on stalks (`fan_leaf` in
`palms.py`), with the leaf counts, blade and stalk lengths the
[Hawaiian native plant database](https://nativeplants.hawaii.edu/plants/pritchardia-lanigera/) and
[CTAHR's forest tree guide](https://www.ctahr.hawaii.edu/gsp/doc/Forestry/Little_Skolmen_CFT/CFT_Pritchardia_spp.pdf)
give for *Pritchardia*. Positions and crown widths are UH's survey; heights are the lidar's.

## Leaves (`leafcards.py`) and standing grass (`turf.py`)

**Leaves.** A free plant scan keeps its leaves on one texture sheet, a few side by side with strips of bark, bare twigs and scraps of background between them. That sheet used to go whole onto every leaf card. A card stands for 2.4 m of crown, so the leaves came out half a metre long and pieces of bark hung in the air between them, on every tree in the model. Now:

- `leaves_in` cuts out the whole leaves and drops what is brown, colourless, tiny or cut by the sheet's edge. `spray` arranges them along twigs at the size they grow (`LEAF_SHARE`: 40 cm for a compound leaf, 18 cm for a mango or a fig, 8-10 cm for a small-leaved tree), the lower ones darker. `single` stands one leaf up for a fern, a ti plant or a tuft, which are drawn leaf by leaf. The leaves are the photograph's; the arrangement is drawn.
- The sheets were photographed under different lights, one three times as bright as the next. `even_light` brings each most of the way to one brightness (`LEAF_LIGHT`); each crown's own difference still comes from the aerial photograph (`tint_crowns`).
- A card is at most a third of its crown's radius (`BOUGH_SHARE`), so a 2 m tree has small boughs, and it is bent along its middle, so none shows as a line when seen edge on.
- On the page a crown is lit as one round mass (`Primitive.normals`). The Isaac stage is given the cards' own surface, because a path tracer works the shading out itself.

**Roofs lit twice.** The aerial photograph has its own morning in it: a roof's sunny side is pale and its far side dark, and the model's sun then lit the pale side again, so brown shingles came out nearly white. `aerial.read_sun` finds the photograph's sun from the sloped roofs themselves (two sides of one roof are one material, so what differs is the light) and `roof_photo` takes it off, side by side. On the corridor's roofs it reads 140 degrees and 30 up (99 sides of 16 buildings; on the roofs with plans alone, 130 and 35); on the photograph's date, 27 January 2022, the sun stood at 128 when it was 30 up and at 133 when it was 35 up. A sunlit roof can still look paler than on a photograph taken from the ground: the aerial one is the only measure of its colour used. What was found is in `world.json` (`sources.aerial.sun_taken_off_the_roofs`), and with too few sloped roofs, or none that a sun explains, nothing is changed. The photograph's overall brightness was checked against the ground colours read off UH's own photographs (0.85 to 1.5 times) and left alone.

**Grass.** A lawn was a green sheet with a ruled edge, which is what a camera 0.7 m up sees most of. `add_turf` stands blades on UH's surveyed lawns within 4.5 m of the routes: strips along the lawn's own border, leaning up to 2.5 cm over the path, and patches behind them that thin out with distance. The border, the place and the colour are measured (`paving.yaml`, tinted by the aerial photograph like the lawn under them). The blades' length (4.5 cm), width and number are a marked guess for a mown lawn, recorded under `turf` in `world.json`. They are labelled `grass`, nothing collides with them, and the page draws only those within 38 m. The Unity export leaves them out: Unity has its own grass.

**Beds (`beds.py`, `campus-rover read-beds`).** UH's survey draws every planting bed and marks one point for each species in it, not every plant. `read-beds` asks the raw laser points, square metre by square metre: where three in ten of the returns that get below 2 m stop between 0.25 m and 2 m, something grows, and its height is measured with it; where they reach the ground, the soil is bare. Enough returns get through a tree's crown to answer under it as well (35,000 of the beds' square metres were seen, 10,800 are planted, 1.1 m tall in the middle). The build puts a plant at each of those spots, at that height, and nothing on the bare ones. Which kind it is stays a guess: UH's photographs of its buildings show clipped hedges nearly everywhere (`HEDGE_MIX`), and a bed whose species UH marks gets those as often. A hedge is cut off where its bed ends. A bed the laser saw less than two fifths of keeps the old even scatter.

Bed soil and bare earth used to wear a stock photograph's pale sand. The hue is now read off UH's photograph 1024_01 against the grey of the path beside it, and the bed soil's brightness off the aerial photograph (`paving.yaml`).

A scanned plant is several thousand triangles, so scans are only used within 18 m of a route (`SCAN_WITHIN_M`); that and the lighter crowns took the page from 19.7 to 12.6 million triangles.

## A roof carried out over a terrace

`porch` in a style sheet (`{face, depth_m, post_m, soffit}`) stands the wall on one side back
under the roof, on posts, with the underside in its own colour: the Warrior Recreation Center,
three metres from the red route. The footprint is the roof's edge there, as it is with `eave_m`.
Without `post_m` no posts are drawn: Kennedy Theatre's four square columns, main beams and balcony
are in its `fronts`, where UH's outline and the photograph have them.
`roof_form: levels` says a roof is flat pieces at several heights where the lidar's share of
slope reads as pitched (a gym's stepped roof lights do), and `blank_faces` names the sides a
photograph shows with no windows. The terrace's depth is judged against a double door in the
photograph, and the sheet says so. `roof_form: planes` is for sheds that slope less than the share
asks (the two Frog buildings: 1.1 m over 10 m, which came out as two flat pieces with a crooked
step between), and `raked` for a stand of seats, a level every 0.9 m instead of five in all
(the Ching complex).

## A building lifted over a terrace (`undercroft.py`)

Campus Center, where the red and yellow routes end, has no floor plan in UH's set, and it was a
solid block with stairs climbing into its wall. It is really a building over a terrace. Three
sources give the three things that takes:

- *that it is open*: photographs (`walkway_under: open`, as for every building);
- *where*: UH's land cover, which draws the walking surface inside the footprint, the rooms that
  stand on it and, as squares under 3 m², its columns;
- *how high*: the lidar. Under a roof the ground raster is only its surroundings carried inwards,
  2 m too low in the middle of this terrace. The café deck is the same floor out in the open, and
  there the lidar reads it: 48.92 m, against 48.83 m on the alley at the other end. `undercroft:
  {level_at: [E, N]}` in the sheet names that spot.

`raise_ground` puts the terrace into the ground raster, so the drawn floor, the walk network's
grades, the traversability grid, the people and the rover's route all agree. The steps inside the
footprint climb to it from the ground measured outside. Roofs are still measured over the ground
the lidar saw. Surveyed surface most of a storey away from the terrace (the porch at the
building's south-east corner) keeps its own ground. Guard rails stand where the terrace ends in
the open over a drop of more than 0.6 m. `tall_at` names an opening that runs up two storeys.

The upper floors are `windows: panels`: a frame of posts and beams, ribbed panels in the
`infill` colour, `slots` of glass between them bay by bay, and `glass_faces` glazed from post to
post. Which bay has how many slots, the fronts of the rooms on the terrace and how deep the tall
bay runs are marked guesses, listed in the sheet.

**Walls on the mapped line.** A lidar roof is half-metre cells, and Campus Center's 34 m north-east
wall came out as nineteen short ones wandering 0.5 m. A roof level that comes within 0.9 m of the
mapped outline now has its wall exactly on it (`massing.on_outline`): 14,844 wall pieces on the
campus became 12,986, and the floor area grew 0.7 %. Walls between two roof levels stay where the
lidar measured them.

### An open hall inside (`innercourt.py`)

Campus Center's middle is a hall open to the air at the level of its terrace, up the green steps. `undercroft.court` in its sheet names the hall's edge; what lies within comes from UH's survey (the walking surface, the solid rooms, the stair wells and columns), its height from the lidar, and its look from the owner's walk photographs and UH's own pictures: the coffered ceiling set on the building's grid of beams, round lamps, striped flags, balconies and dark windows on the rooms' fronts, tables where UH maps them. The number of flags and lamps and what stands behind the glass are marked guesses. A `loggia` in `fronts` is the same thing in small: an opening in a wall with a room behind it, or with `deep_m: 0` no room, so that one looks through onto the terrace.

## Buildings built from their floor plans

A dozen of UH's sheets draw every outside wall as one unbroken line, on buildings whose
photographs show glass on every side: POST came out as a blank beige box at the start of the red
route. Where a plan draws windows in under 5.5 % of its outside wall and the style sheet says
there are some, the windows come from the photograph's rhythm (`photo_windows` in
`drawnbuild.py`) and the building's record says so (`windows_from`). Where the sheet describes a
whole framed facade, as POST's does, that facade is built on the lidar's shape instead.

**Laid on the survey** (`twin/survey.py`, part of `read-plans`). A plan is fitted to the building's
outline and roof, and an outline can be the eaves. UH's survey of the ground draws the slab wall by
wall and an island for each column, so the plan's ground floor is laid over both: a move counts when
four or more columns ask for the same one to within 0.2 m, or most of the walls land on the slab's
edge, or the two agree where either alone would be ambiguous. Twelve plans moved, 0.8 to 1.9 m:
Kuykendall (0.93 m, 23 columns), Webster (1.10 m), the IT Center (1.92 m), the Student Success Center
(0.95 m), Administrative Services 1 and seven portables. Fourteen more agree with the survey to within
0.25 m and stay (Art to 1 cm on 34 columns). The rest have too little in the survey to say.

> **Superseded by `build-twin`.** This chapter describes the first pass at building from
> the plans (`plans.py`, `planbuild.py`, `campus-rover build-plans`), which fitted six
> buildings. `campus-rover build-twin` now does the same job for the whole campus and
> builds the facade as geometry in Blender rather than as a painted band: 114 of the 142
> buildings UH publishes plans for are built from them, the rest from lidar massing.
> `docs/TWIN.md` describes it. `build-world` uses a twin model wherever one exists, so
> what follows is what happens for a building the twin has not made.

Most buildings are an extruded outline with windows painted on. For six buildings the world is built from what UH's floor plans actually show, one floor at a time: **Holmes Hall, Architecture, Information Technology Center, Hawaiʻi Institute of Geophysics, Watanabe Hall and POST**.

| Holmes Hall from the south | Holmes Hall from the north |
|---|---|
| ![south](img/plan_holmes_south.jpg) | ![north](img/plan_holmes_north.jpg) |

| Architecture building | Holmes Hall as training labels |
|---|---|
| ![architecture](img/plan_architecture.jpg) | ![labels](img/plan_holmes_labels.jpg) |

(Trees are hidden in these views so the buildings can be seen.)

**What a floor plan gives that a photo and a roof cannot:**
- the real outline of every floor, with courtyard voids and the setbacks between levels;
- which parts of a floor have walls (rooms) and which are open (circulation), so Holmes Hall comes out as a concrete frame of open galleries with rooms in blocks, not a solid slab;
- the structural column grid, at its drawn positions;
- the number of full floors and any penthouse.

**How a plan is placed on the world** (`plans.py`, command `campus-rover build-plans`):
1. Each sheet is a vector drawing at a stated scale. Its room shapes are read directly.
2. The sheet is turned and slid over the building's lidar roof until the two agree. Sheets are drawn north-up or a quarter turn away, and all sheets of a building must share one angle. A sheet named East must end up in the east half.
3. A sheet named East meets the building's east end, which removes a one-bay (about 9 m) ambiguity in long repetitive buildings like Holmes.
4. Every level is shifted so its columns sit on the columns of the top full floor, because a building's structure stacks. On Holmes, 14–16 of the roughly 21 columns on each upper sheet land within 0.35 m of a ground-level column once shifted, which confirms the placement.
5. East and west halves are joined in the middle of their overlap.

**What is checked:** every full floor must agree with the roof (fit score at least 0.6, at least 85 % of the plan on a roof), the stacked slabs must reach the roof's extent to within 6 m, and each full floor must find the column grid. Of 75 buildings with plans, 34 pass.

**Why only six are used:** a plan labels a space "corridor", but not whether that corridor is open to the air or inside the walls. That decides whether you see a railing or a wall, and the plan does not say. It is read from the photos and recorded in each style sheet as `corridors: open` or `corridors: enclosed`. Holmes Hall, the Geophysics building and Watanabe Hall are open (photos show galleries and balconies); Architecture, the IT Center and POST are enclosed (photos show continuous windows or curtain walls). The other 28 buildings with a good fit have no such statement yet, so they stay on the roof-based model until someone has looked at their photos. Say which and I will.

**What is not from the plans:** wall and trim colours and the window pattern (photos), floor heights (the lidar main roof shared equally between the floors: 5.0 m on Holmes, 3.9 m on Architecture), and the windows themselves (a generic band on each room wall; the plans do not show windows). Doors are still only placed at UH's mapped door points, and the plans' interiors are not built.

**Known limits.** Placement is good to about ±3 m: the stacked slabs' extents match the roof to 3.7 m on Holmes and to 5.4 m on Architecture, and part of that is roof overhang. A building that is nearly symmetrical could in principle fit equally well turned half a circle; the East/West naming and the column grid guard against it, but cannot rule it out for a symmetrical single sheet. Architecture's mostly open ground-floor sheet cannot be aligned by columns, so its ground floor takes the footprint of the floor above (a solid base, as in UH's photos). The plans are for information only and UH asks that they stay private, so the PDFs and the fitted layouts stay in `cache/` and out of this repository.

## Columns, cornices and real floor levels (`trimwork.py`)

The halls round the Quad were built as plain boxes with evenly spaced floors. Their photographs show raised basements, tall main floors, colonnades and bracketed cornices, and UH's plans draw more of that than was being read.

**From the plan's line work** (`twin/drawing.py`):
- **Round columns** (`find_rounds`). UH's PDFs hold a circle as a string of short strokes, so each bend votes for a centre and a radius, and the circle is fitted to the strokes along it. Half a ring counts (a column sunk in a wall); a quarter is a door's swing. Hawaiʻi Hall has 14, 0.46 m in radius, at their drawn places. A column's own arc used to be read as a door leaf, which closed the end bays of its loggias. Reading all 142 plans again with it turned up two things that look like thin columns and are not: the round front of a toilet, so a ring under 1 ft in radius has to go all the way round, and the dot a label's leader line ends in, which a straight line runs out of the middle of (`leader_dots`). What is left agrees with the photographs: the ring of red columns round the Center for Korean Studies, the stone one at the old Sinclair Library's entrance, Bilger Hall's posts.
- **The steps up to a main door**, as wide as they are drawn, on the two lowest sheets. The railing opens where they arrive, and the landing the sheet leaves white is filled in.
- **A porch over a basement**: a small patch of floor with nothing drawn across its front is open, on Miller Hall's front for example.

**From a photograph, on the style sheet.** The scale is the lidar's height for the same wall, checked against the plan's window or column spacing. Heights are metres over the building's grade.

| Field | What it is |
|---|---|
| `cornice: {out_m, deep_m, drop_m, bracket_m, frieze_m}` | its reach (the lidar shows that too), depth, distance under the roof's edge, bracket spacing, and the depth of what the columns carry |
| `parapet_m` | how far the wall stands over a flat roof |
| `top_m` | no roof stands higher than this over the ground floor: where a tree hangs over an open walk the lidar measures the tree, and a photograph shows one storey |
| `hips: {wings, pitch, eave_m, gablet_m}` | a hipped roof from each wing's centre line and width (`[E0, N0, E1, N1, width]`, eaves included; a wing that joins another runs to its far eave), with a small upright gable at each free ridge end; replaces the lidar's roof under the wings, where a tree hid a side |
| `base: {to_m, color}` | the painted foot of the walls |
| `belts: [[from, to, out], ...]` | belt courses |
| `pilasters: {least_m, out_m, from_m, to_m}` | flat piers on the plain stretches between windows |
| `window_m: {floor: [sill, head]}`, `sills_m` | each floor's own window heights |
| `round_piers` | the columns are round in the photograph where the plan draws squares |
| `pier_corner_m` | their corners are rounded this much (Sakamaki Hall) |
| `not_walls: [{level, at, low_m}]` | a pier or a small closed shape of the plan that a photograph shows is no wall; with `low_m` it is a planter that high (Kuykendall Hall) |
| `head_m: [wide, out]` on a `fronts` panel | a post that widens to its top (Watanabe Hall's north walk) |
| `arms: true` in a cast frame's `columns` | four brackets under the slab, not a square cap (Kuykendall Hall) |
| `railing: balusters` | turned stone balusters |
| `railing: piped`, `kerb_m`; `railing: panel` | a low wall with two pipes over it; pale sheets in a frame, hung before the floor's edge |
| `rail_faces: {n: bars}` | another rail on the sides that look that way |
| `terraces: [2, 3]` | the roof of these storeys is a terrace of the next one: a rail runs along its open edge |
| `cantilevers: {deep_m, tip_m}` | a tapered beam under a gallery at every column the plan draws along its wall |
| `clerestory: {z: [from, to], cooler}` | a strip of windows over the doors of a gallery, from column to column |
| `clad: [{levels, box, color, faces, texture, blank, ribs}]` | part of a wall faced in another material |
| `wall_texture: boarded`, `ribs_wide` or `split_block` | concrete cast with a groove every 0.2 m, panels with ribs 0.3 m apart, or rough concrete block of 40 x 20 cm (Art Building) |
| `wall_columns: {under_m, flared}` | the narrow breaks in a wall are columns set in it, not windows; on some floors they flare out |
| `spandrel`, `jambs: {wide_m, out_m, color}` | the wall over and under each window, and the bands beside it |
| `blades: {every_m, color, shut, gone, cooler}` | upright sun blades before the windows; which groups are shut or gone is a marked guess |
| `piers_run: true` | the piers stand right through a storey whose sheet leaves them out |
| `columns_at: [{at, r_m, z, plinth_m}]` | round columns a photograph shows where the sheet draws only their plinths |
| `fronts` parts `roof` with `hip: true`, `pediment` | a porch roof sloped on three sides; a low gable on a parapet |
| `eave_m` on a building without a plan | with a sloped roof: how far its sides stand out over the walls (its planes are fitted to the lidar, `massing._sloped_sides`; the raw samples are the fallback) |
| `lidar_shape: true` | the building takes its shape from the lidar though UH has a plan of it: a theatre's hall is as tall as three of its storeys, which a plan drawn storey by storey cannot say (Kennedy Theatre, whose 25 m stage tower was missing) |
| `deep_m` on a `fronts` panel | it stands free of the wall, that far back from `out_m`: a beam, a column, the edge of a roof |
| `fronts` parts `arch`, `quoins`, `trellis`, `rail`, `steps`, `skylight` | a round or flat arched opening with its band; corner stones; open beams on posts; a rail that follows the ground; steps from a landing; a ridge of glass on a roof (`frontkit.py`) |
| `texture` on a `fronts` panel | `plaster`, `ribbed`, `ribs_wide`, `split_block`, `rock_wall` for lava rock, or `pierced` for a cast screen with holes (Hemenway Hall's doorways) |
| `tiers: true` with `solid: false` | the walking strips UH surveyed inside the outline are rows of seats: each is drawn level at the lidar's middle height along it, with a concrete lip and a stone riser. `fronts` on such a sheet draw what stands in an open place: Andrews Theatre's two gates with their footbridges, and the railing on its ring wall. No roof is measured there: the lidar's "open ground here" used to drop the gates along with the building |
| `open_ground_depth_m` | how far in the open ground floor goes, read off a photograph. It opens that whole band; without it the band is cut to where UH surveyed walking surface |
| `open_ground_bay_m`, `round_piers` | the columns of an open ground floor stand this far apart, and are round (Burns Hall: one to every two window bays) |
| `plans: {windows_like: {2: 1}}` in `sites/<site>/twin/<number>.yaml` | a storey whose sheet leaves out windows a photograph shows in line with another storey's; what is drawn there stays |

**A column that looks like a window.** UH's plans draw a column set in a wall as a short break in it, which
is also how they draw a slit window. Watanabe Hall's ground floor had a 0.46 m "window" every 5.9 m; its
photographs show flared piers there and no window at all. Width alone does not settle it (Everly Hall's
0.52 m breaks are real slits), so `wall_columns` is set per building, from a photograph.

**Colours from a photograph taken in the shade.** A white blade on the Physical Science Building reads
(148, 161, 181) in photo 1159_02: dark and blue. Where a photograph shows something painted white on the
same wall in the same light, the wall's colour is its share of that white, taken in linear light.

The floors' own levels are `heights.floor_z` in `sites/<site>/twin/<number>.yaml`, with `plans.basement: true` where the 000 sheet shows above the ground and `skip_labels: ["400"]` where the top sheet is only a plant room.

The cornice follows one outline round the roof and its big piers, and runs straight over a porch or a pair of columns (`trimwork.crown`). A court gets none, since no photograph shows one there. The sections are simplified to a lip, a moulding and a flare, a guess the building's record names. Buildings done so far: Hawaiʻi, Gartley, George, Crawford, Dean and Miller Halls, and the Architecture building.

**Still missing:** George Hall's arched porch and the arches of its second-floor windows, the panels on Gartley's entrance piers, and the colour of a side no photograph shows (it takes the photographed side's).

## Fronts read off a photograph (`castframe.py`, `sunscreen.py`, `fronts.py`)

Seven buildings beside the routes were the right size and the wrong building: evenly spaced windows in plain walls. What makes each of them recognisable is not in a plan, a footprint or the lidar, only in its photographs. Three small vocabularies on the style sheet say it. Each heading below is a field, and the module's first lines list its keys.

- **`cast`**: the fronts of a cast concrete frame, one entry for each part of the building, named by its highest storey (`top`). Stacked panes with a blind leaf beside them, air conditioners in the windows, windows of one width in a plain stretch of wall, louvres across the open floors, fins that run past the roof to a point, a beam held clear of the roof's edge, and the cross-shaped columns, which the plan reader now finds by their twelve strokes (`drawing.find_crosses`). Kuykendall Hall; Saunders Hall, for its fins and the open frame of `beam`s on its top two storeys.
- **`veil`** and **`glass_canopy`**: blades on a frame held off the glass, and a strip of frosted planks on Y-shaped posts. The lidar gives how far out and how high. Information Technology Center.
- **`fronts`**: for a building with no usable plan, a wall put together part by part: `glass`, `doors`, `box` (a glazed bay standing out), `panel`, `ledge`, `fins`, `blades`, `ribs`, `awning`, and `roof` (carried out on posts). Each part has its stretch of the wall and its heights; `at` repeats one. A wall a front describes gets no generated windows, and is drawn clear of whatever the lidar's outline puts past its line. **`roof_lights`** carries one measured profile along each line, in place of the steps the lidar's levels make of a curve. Warrior Recreation Center and its annex.
- **`shading: ledges`**: one thin ledge running along the heads of a whole row of windows, instead of a hood over each. Bilger Hall, which also has a stone portal put on its plan-built wall with `fronts`: a front works on a building built from its plan as well.
- **`shutters`** and **`blank_floors`**: roller doors across an opening the plan leaves open, and storeys without windows.

Three faults behind the old look were in the code, not in the sheets:

- **A wall piece shorter than 30 cm was left out**, so a jog in a footprint was a slit one could see through, on every building drawn from the lidar. It is drawn now.
- **A lifted floor hung in the air.** UH's sheets draw a free-standing square column with the thin pen that also draws the furniture, so the reader passed over it. `twin/posts.py` finds the squares that repeat bay after bay under a floor and draws them up to it: the Art Building stands on 27 of them.
- **Floors on the wrong part of a building.** Kuykendall Hall is a wing of four storeys and a tower of seven on one set of sheets; see "Known limits" in `docs/TWIN.md`.

What the photographs do not settle is on each building's `guesses`: which windows have an air conditioner, where a canopy's posts stand along it, how many bays the annex's far end has.

## For the rover: network, traversability, physics

The world is also what a rover plans and drives on, so it carries a path network, labels for what can be driven on, and collision and friction for the physics engine. Details of the measurements are in [SIM_READINESS.md](SIM_READINESS.md).

| Walkway network (colour = connected piece, purple = stairs, red = crosswalk) | Traversability (green free, amber conditional, red blocked) |
|---|---|
| ![network](img/walknet.jpg) | ![traversability](img/traversability.jpg) |

### The walkway network (`walknet.py`, `campus-rover build-walknet`)

OpenStreetMap has few UH footpaths: the route planned on it ran **46 % on road and only 39 % on walkway**. The network is built from UH's surveyed walkway and ramp polygons instead.

1. Walkway and ramp polygons are joined (hairline gaps closed), then curbs, walls, planters, water and whole flights of stairs are removed. This order matters: closing after removing would bridge a thin wall.
2. The centerline (skeleton) becomes the edges, each with its **width**, its **grade** (measured on lidar ground, with the cells next to buildings thrown away because eaves and foundations make them unreliable), and whether it is a ramp.
3. Stair flights become `stairs` edges, so the planner knows they exist and does not use them.
4. Marked crosswalks become `crosswalk` edges: HDOT's 2022 survey of the painted footprints on the state routes through campus, and OpenStreetMap through Overture elsewhere. A crossing that arrives in the middle of a long path splits that path there.
5. Where the survey has a break, links of up to 12 m over grass or gravel join the pieces, flagged `gap`. They never cross a road, wall, curb or building. The build reports how many it added (28, 123 m in total, from 174 pieces down to 68), so a data break is never hidden.

Two assumptions are named in `WalkParams`: the narrowest strip counted as a path (1.0 m, to be set from the rover's real width) and the longest break bridged (12 m).

6. A path that ends within 1 m of more pavement, with no curb, wall, step or bed between, carries on, bent once round the end of a curb if need be (`WalkParams.seam_max_m`). UH's path through the lawn from the Dole Street entrance stops 0.6 m short of the entrance plaza; without this the only way between them was 250 m round.

7. Columns block the walk (`standing.py`). The survey leaves a hole round each column it saw, but closing the hairline gaps in step 1 closed the thin holes too, and paths ran through columns under Kuykendall Hall. Each of the survey's small islands of building slab (under 4 m²) is now a blocked shape; round a building where the survey draws no columns, they come off its floor plan. 946 in all.

**The rover's routes** (`sites/uh_manoa/routes.yaml`) are the three coloured lines and the dashed ways round that the owner drew on the overhead view on 2026-12-22. A drawn line says where the rover is wanted, not where the pavement is, so `RoutePlanner.follow` takes the surveyed walkway nearest to it: a metre of path costs more the further it is from the line, impassable ground is worth going round for, and the car lane is never an option because it is not in the network. It reports every stretch the rover cannot use and every stretch where the line has no walkway within 10 m. `plan` on a main route may take its dashed alternates when a crowd makes them better.

| Route | Length | Drivable |
|---|---|---|
| `red` Holmes Hall → Campus Center → Architecture | 599 + 253 m | yes |
| `red_kuykendall`, `red_quad` (dashed) | 166 m, 195 m | yes |
| `blue` Holmes Hall → Physical Science Building | 311 m | yes |
| `yellow` Holmes Hall → Dole Street → Campus Center | 452 m | all but one: an 8 m driveway mouth on Dole Street by Holmes Hall, with a curb gap mapped at one end only |
| `yellow_dole` (branch) | 48 m | yes |

These come from the walk network. Without `cache/graph.walk.yaml` the site falls back to OpenStreetMap's streets and every route runs down the road: run `build-walknet` first.

```bash
campus-rover blockers --site uh_manoa --route red
```

`blockers` prints the least-blocked path and every stretch that stops a rover, with location and reason, or says the nearest points of two disconnected pieces. When there is no passable route `plan` now explains why instead of returning a route a rover could not drive (the old one ran down roads). Each blocker needs a human decision: is it a real barrier, a missing crossing in the data, or lidar misreading a terrace?

**Not known from the survey:** curb cuts. The survey draws curbs continuously and has no ramp polygon within 37 m of any crosswalk, so every crossing's `curb_cut` is `unknown`, not `false`. Set `planner.require_curb_cut` only once curb cuts have been checked in the field.

### Traversability (`traversal.py`, `campus-rover build-traversal`)

Each semantic class is `traversable`, `conditional` or `blocked`:
- traversable: walkway, ramp
- conditional: grass, gravel, dirt, road, stepping stones, rock, courts
- blocked: stairs, curbs, walls, planters, water, building slabs, buildings, trunks, furniture; people and vehicles are `dynamic`

Slope lowers a level: a walkway steeper than 8.3 % is conditional, steeper than 15 % blocked. The build writes a ground raster (level, slope, cost map with the rover's radius kept clear) and `traversability.json`, the class-to-level table for labelling rendered images. The same table is written onto every USD prim as `campus:traversability`. The levels are a policy: whether a rover may use a road or a 10 % grade is the rover's rule, and `Limits` and `LEVELS` are the places to change it.

**Two things in this project measure grade, and they are not the same measurement.** The
raster and the rendered per-pixel label now take the same number from the same function --
`traversal.ground_grade`, the magnitude of the gradient of a bare-earth model that drops the
1.5 m of unreliable lidar beside every building wall and smooths over 1.0 m -- which the
build bakes into `grade.png` and the page samples by world position. The planner takes
something else: rise over run *along* an edge, over a 6 m window (`walknet._grade`). They
disagree, and the disagreement is worth understanding before anyone "fixes" one of them.

Until the grade image existed, the label was a third measurement: the world normal of the
surface mesh the pixel belongs to. That was measured against the raster over a 1,081-frame
set and found to be the largest disagreement in the whole audit -- 4.0 % of ground pixels
walkway the raster called traversable and the camera called conditional, another 2.2 %
walkway the raster called traversable and the camera called blocked, 98 % of each on walkway
land cover, 6.2 % of all ground between them. A mesh normal carries every bump of the
triangle it came from and knows nothing of the margin beside a wall or the smoothing. A
bundle built before `grade.png` still falls back to it.

Baking the image closed most of that: a 180-frame set drawn from the baked bundle agrees with
the raster on 89.2 % of ground pixels against 85.0 % before, and the two walkway rows fell from
4.0 % and 2.2 % to 1.4 % and 2.0 %. What was left was the same function run on different
outlines. `build-traversal` masks every footprint the campus model holds; `bake_grade` only
knew the ones the world drew, which near a wall is a real difference -- the baked field was off
the planner's own plane by 0.012 on average and 0.237 at the 99th percentile, and 3.0 % of
walkway cells landed in a different slope band because of it, which is about the size of what
the audit still showed. So `build-explorer` now loads `cache/traversability.npz` and bakes the
planner's `slope` plane itself when its corner and cell size line up with the world; the
header's `from` says which happened, and without the raster the build says out loud that it
rebuilt the field.

`gradeAt` in the page is deliberately left as a third reading: a 2 m finite difference
raycast against the drawn geometry. It answers "what would a wheel meet here, in this
model", which is the question the walking camera's 12 cm step limit asks, not the question
the planner asks. Measured on the real campus: of the ground the planner is willing to drive
over, 15.0 % of its length lies on cells the raster calls blocked -- 14.9 % of walkway edges,
31.7 % of ramp edges. On the walkway cells of that overlap, the edge's own along-track grade is
1.6 % at the median while the raster's cell grade is 19.8 %: the paths run along the contour
and the raster is reading the cross-slope, which the planner never measures at all.

The tempting fix -- strip the walls and kerbs out of the ground model before differentiating it,
the way `clean_ground` already does next to buildings -- is wrong here, and the numbers say so.
Of the 94,994 surface cells (23,748 m2) the raster blocks for grade alone, only 29.6 % are
within a metre of any mapped vertical step; the median grade is 24 %, and re-measured over a
6 m window instead of 1 m it is still 20 %, with 74 % of even the cells furthest from a step
still over the 15 % limit. UH Mānoa is a terraced hillside and most of that steepness is the
hillside. Flattening the ground model would relax a real limit to make more ground look
drivable, which is the one thing the project rules forbid. What the measurement does leave
standing is a narrower reservation, recorded and not acted on: 14-18 % of those cells report a
grade over 100 %, and no walkway, ramp, road or lawn is steeper than 45 degrees, so there the
gradient is reading a step the bare-earth model kept rather than a grade. Blocked is still the
right answer at the lip of a drop -- it is the mesh normal, which cannot see a drop-off at the
edge of a path, that is the optimistic one -- so none of the three is adjusted.

Likewise the brush-by cases are not defects: of the passable route length over cells the raster
calls `curb`, 1,425 of 1,427 samples are within a metre of open ground, and the same holds for
`wall`, `planter`, `stairs` and `rock_wall`. That is a centreline touching the polygon next to
it, not a route through a wall. The one residue that is a real conflict is buildings: 2,495
samples, about 1,248 m, run more than 3 m inside a footprint the model draws solid.

**A building footprint is a label outline, not a wall.** Stamping the whole of one as `building`
throws away UH's own survey of what is on the ground inside it. At UH, 22,858 m2 of surveyed
walkway, ramp and stepping stone -- 23 % of all of it -- falls inside a mapped building
footprint: galleries, breezeways, porte-cocheres and the slack in a hand-drawn outline. The 3D
world draws that pavement (the massing already refuses to raise a building where nothing stands),
so a camera sees open concrete exactly where the planner saw a wall. That was the single largest
disagreement between the rendered labels and the raster: of the pixels the camera called
traversable and the raster called blocked, 75 % were footprint, and `check-dataset --against`
measured the pair at 20 % of all ground pixels. Two kinds of cell are now given back, each on
evidence already in hand: the lidar finds nothing standing on the cell *and* its pulses reached
the ground, so the outline is simply coarser than the building; or the building's own
photograph says `corridors: open`, so the walkway really does run under it. Everything else stays blocked -- no photograph is not a photograph saying "open", and
the explorer asks for the missing ones. `build-traversal` prints the candidate area and both
reasons, because the two overlap and the split is the thing worth watching: UH's survey draws
31,208 m2 of walking surface inside a footprint, 7,374 m2 of it with nothing standing on the cell
and 15,895 m2 under a ground floor photographed as open, and 22,182 m2 over 78 photographed
buildings comes back. Those numbers move every time a sheet gains a `corridors` reading, so the
build prints them rather than the docs carrying them; `world.json` is unchanged and
the traversable share of the mapped ground rose from 10.6 % to 13.1 %,
and `campus-rover plan` still reported the same blockers on the routes of the time (A, B and AB, by
landmark), so nothing was relaxed into a route.

**A ground floor and the corridors above it are two different questions.** `corridors` says
whether the circulation above is open to the air. It decides the geometry: an open corridor puts
the glazed wall metres behind a walkway, so `build-twin` will not use a floor plan without it. It
was also, until now, the only thing that could put UH's surveyed walkway under a building. That
conflated two readings, and the explorer kept saying so: seven footprints photographed as
`enclosed` had UH's own survey drawing walkway straight through them, four of those under a roof
the lidar measures 10-25 m up. The Art Building's own sheet had been carrying the answer in prose
for weeks -- enclosed galleries on one wing, a second wing standing on bush-hammered piers with
its ground level open right through, 339 m of surveyed path under it.

So the sheet now has `walkway_under`, read from a photograph and from nothing else: does UH's
surveyed walking surface inside this footprint run under an open ground level? It answers the
ground on its own and wins over `corridors` where it has been read; where it has not, an open
corridor still means an open ground floor, which is how this was read before. Nine readings were
taken off UH's photographs: Art Building (1049_02, paved ground running in between the piers,
palms through the slab, a person walking through), Future Student Success Center (1133_01, a deep
loggia on sandstone piers with the entrance glazing set well back), Kennedy Theatre (1183_01, an
open portico on square columns with the lobby doors behind), Moore Hall (1175_01, the folded
canopy spanning between two wings with daylight and the court visible through), Bachman Hall
(1107_01, sky and palms between the portico columns), Webster Hall (1167_01, a covered open bay
behind square columns with people walking in it), Bilger Hall (1126_01, an entrance recess cut
through the base, open at the front, with the walk and a ramp running into it), Saunders Hall
(1014_01, the ground storey set back under the tower on both visible faces, open voids with no
glazing in the outer plane), and one the other way -- Maintenance Shops (1194_01, the open side
is work bays under a canopy, not a way through).

It moved 936 m of UH's surveyed walkway from `enclosed` to `open` on the network (2,438 -> 3,373 m
open, 1,690 -> 755 m enclosed, `unknown` unchanged at 702 m) and 4,101 m2 into the raster's kept
surface. It also answered five of the seven `corridor-conflict` checks the explorer had been
raising. POST and the Business Administration Building are left standing: their photographs show
a recess, not a passage, and the lidar already explains both, finding nothing standing over 7 m
and 16 m of their paths, so those outlines are simply wider than the buildings. `Style.ground_passage` is the rule, in one place; the explorer reads the sheet as a plain
dict and a test compares the two copies over every combination so they cannot drift.

**Where the ground is open, and what three sources could say about it.** The twin can stand a
building's ground storey on columns (`facade.open_ground_from_non`): it takes the plan's
ground-floor NON fill, keeps the parts that reach an outside wall, and opens them. Until this
was written, `evidence` turned that on by writing a key named `open_ground`, which the facade
never reads, so it had never once taken effect outside the one twin sheet that sets it by hand.
Writing the right key and gating it on `walkway_under: open` was tried and built: the Art
Building opened 1,258 m2, a third of its ground plate, and looked exactly like photo 1049_02 --
and Bachman Hall opened 824 m2, 41 % of its plate, the whole corridor ring around its court,
against a photograph (1107_01, 1107_04) that shows a portico on one face and a bench under it.
A plan draws rooms, not open air, and nothing in it tells the two apart.

Two other sources were asked for the extent and measured. UH's own survey of its walking
surface runs through enclosed corridors too, so it is not evidence that a place is open: the
walknet carries 755 m of surveyed walkway under buildings photographed as walled in. And the
lidar cannot see under a slab. If its pulses reach the ground where a roof stands over them,
light got through, which would be a measurement of an opening; over the roof cores of UH's
buildings (eroded 1.5 m past the outline, so the mosaic's fringe is excluded) that happens over
0.8 % of the area under the buildings photographed as open and 0.4 % under the ones photographed
as walled in. The same noise floor -- an airborne scanner does not look sideways under a portico.

What works is all three together, each doing the one thing it can. The photograph says the ground
is open (`walkway_under: open`). UH's survey says which wall the walking is behind: `openground`
measures the share of each wall with surveyed walking surface running along the inside of it, and
names a face at half its length -- Bachman's west wall scores 60 % and the other three 28 %, 17 %
and 0 %, which is the portico and not the ring. A sheet that read the faces off its own
photograph overrides that with `open_ground_faces`, cited. The plan's NON fill then says where
inside that band the rooms are not. How deep the opening runs is the one ASSUMPTION, named like
the bay rhythm for the same reason: one structural bay, which a photograph overrides with
`open_ground_depth_m`.

Built, that bounds the opening by between 2.3x and 16x:

| building | faces the survey names | depth | opened | unbounded it would be | plate |
|---|---|---|---|---|---|
| Art Building 1049 | s | 4.0 m | 220 m2 | 1,258 m2 | 3,758 m2 |
| Bachman Hall 1107 | w | 3.5 m | 51 m2 | 824 m2 | 2,013 m2 |
| Webster Hall 1167 | n | 2.8 m | 32 m2 | 391 m2 | 1,335 m2 |
| Saunders Hall 1014 | se, e, sw | 3.6 m | 121 m2 | 553 m2 | 1,628 m2 |
| Holmes Hall 1163 | n, w, s, e | 3.05 m | 945 m2 | 2,157 m2 | 4,518 m2 |
| Kennedy Theatre 1183 | none reaches half a wall | - | 0 | 70 m2 | 1,178 m2 |
| Moore Hall 1175 | none reaches half a wall | - | 0 | 77 m2 | 1,507 m2 |

Kennedy and Moore keep a closed ground floor: their photographs say the ground is open, but no
wall has UH's survey along half of it, so nothing bounds where. That is the right way round --
the model is wrong by a portico it did not build, not by a hole it invented. `_open_ground`
records `open_ground_m2`, `open_ground_share`, `open_ground_faces` and `open_ground_depth_m` in
the spec and in `status.csv`, which is what caught Bachman in the first place.

**The same rule without a plan.** A building `buildgen` raises from a style sheet and lidar
massing has no non-room fill to narrow the band, so UH's survey does that job instead: the
opening is the band in from a read wall, clipped to the walking surface UH surveyed inside the
footprint. The wall is cut where the apron ends rather than opened whole, and where the walls
read open would still take more than half the ground plate it is refused and the reason recorded
-- a portico is a band along a wall, and nothing in the evidence says a building is on stilts.
Run on the campus that opens 910 m2 over eight buildings (Art 224, Saunders 260, FSSC 162,
Bilger 136, Bachman 102, Webster 25; Kennedy and Moore stay closed), of which only the two that
are not twin-built -- FSSC and Bilger -- actually reach the world today.

Running it on the real campus is what caught all three of its mistakes. Clipped to nothing,
Saunders Hall opened 1,995 m2 of a 2,036 m2 plate; opened whole-wall, a band covering a third of
a wall swallowed the rest of it; summed instead of unioned, every corner was counted twice.

**The thin barriers: the grid was drawing a curb as a dashed line.** `check-dataset --against`
measures what is left: of 23.3 M ground pixels over 178 frames, 1.6 % are raster-traversable and
camera-blocked, 99 % of them on walkway land cover -- but 80 % of that row sits on a cell
boundary, and of the rest the camera drew a curb over 46 % and a building over 20 %. So the
building-over-walkway part is about 0.06 % of the frame, not the 2 % the raw row reads as, and
the curb part is bigger. UH surveys a curb at 0.15 m across; a 0.5 m cell cannot hold one, so
the grid stamped 18,359 m2 of thin barrier against the 8,892 m2 UH surveyed. `build-traversal`
builds at 0.25 m now -- 1.37x instead of 2.06x, traversable 13.1 % -> 13.9 % of the mapped
ground -- and prints the ratio every time.

Chasing the width exposed the real fault, and it was the other way round. A cell is filled when
the shape covers its centre, which is the right rule for a lawn and the wrong one for a curb: a
0.15 m ribbon covers some centres and misses others. Drawn that way, **354 of UH's 2,867
surveyed barrier pieces came out in more than one piece** -- 1,552 breaks at 0.5 m cells and
2,222 at 0.25 m, each a gap in a ribbon the survey draws unbroken, and each one something a route
could be planned straight through. The finer grid was making it worse, not better, because a
narrower cell is a longer run of misses. Drawing the outline as well as the fill only halved it
(1,029 at 0.5 m). Only 0.125 m cells came close to closing it (355 breaks), and that is sixteen
times the cells to paper over a rule that was wrong at every resolution.

So the thin classes are no longer drawn by the cells they fill but by **every cell their own
outline crosses** (`_cells_on`, Amanatides and Woo's grid walk, in `traversal.py`). Between the
fill and the walk, every cell a barrier touches is drawn, and consecutive cells of the walk share
an edge, so the ribbon is continuous by construction. On the campus: **2,359 of 2,359 surveyed
barrier pieces now come out as one connected piece of cells, 0 breaks, none drawn as nothing at
all**, and `build-traversal` prints that count every build rather than asserting it. A synthetic
curb across a walkway, straight and diagonal, is a test: the walkway's free cells must come out
as exactly two pieces, one each side.

The price is width -- 16,198 m2 stamped, 1.82x the survey, against 1.64x for the dashed version
-- and it is the direction the project already chose: the rover is kept off ground it could in
fact stand on, never let onto a curb. It is still far better than the 2.53x the 0.5 m grid was
stamping. And the grid now says which cells those are. A barrier whose mean width (area over half
its perimeter) is under a cell cannot fill one, so every cell it takes is mostly the surface
underneath; the grid records that mask (`clipped`) and what was under it (`clipped_under`), which
is why the barriers are drawn on a layer of their own. 8,313 m2 of the 16,198 m2 is such a cell.
Measuring it exactly -- intersecting each of the 259,130 barrier cells with the survey -- says
8,850 m2 is less than half covered and the average cell is 45.9 % barrier, so the width test
finds 94 % of what nine minutes of geometry finds, for nothing.

`check-dataset` reports that share, and it is most of what was left. The two rows where the
raster blocks ground the camera drew as walkable are 1.1 % and 0.7 % of the frame, and 44 % and
50 % of them sit on a cell a sub-cell barrier only clips: the raster calls the cell a curb because
a curb crosses it, the camera is looking at the walkway it crosses, and neither is wrong. Agreement
over the same 180 frames: 89.8 % at 0.5 m, 92.2 % at 0.25 m, **92.4 %** with the barriers drawn
unbroken, and the dangerous row -- raster traversable, camera blocked -- 2.9 % -> 2.6 % -> 2.1 %.

**Twenty-eight things to go and look at were really six.** `build-walknet` bridges breaks in
the network: two pieces under 12 m apart with nothing blocked between them and a grade under
12 %. They are flagged `gap`, the planner uses them like any other walkway -- a stronger claim
than it makes for a `candidate` crossing, which it refuses outright -- and the explorer asked
someone to go and check each of the 28. Nothing said which were worth the walk.

Measuring the hole instead of the link answers it. The distance between the two nodes is not
the break: a skeleton ends a metre or so inside the polygon it came from, so a 8.3 m link can
cross no unmapped ground at all. Measured on the part of each link that is *not* on surveyed
walkable surface, the 28 links are 123 m of line over **18 m of hole**, and **22 of them cross
nothing**: they join two pieces the skeleton extraction split -- a 0.8 m neck the width rule
kept off the centreline, a pruned spur, a dropped fragment -- over ground UH surveyed and the
width rule already passed. The repair is not putting back a strip the width rule removed, which
was measured rather than assumed: cast a cross-section every 0.25 m along each of those 22 and
the narrowest is 1.02 m, against the 1.0 m rule. (An inscribed-circle measure says 13 of them
are under 1.0 m and is wrong: near the end cap of a polygon every direction is close to the
boundary while the path is still 3 m wide.)

That leaves six: three cross mapped lawn (2.0, 6.2 and 6.3 m of it) and three are holes of 0.6,
1.1 and 2.2 m over nothing mapped, read as seams in the survey -- an assumption, named in
`WalkParams.gap_seam_m`. Each link records the hole (`gap_bare_m`) and what is behind it
(`gap_evidence`: `on_surface`, `footway` where OpenStreetMap or Overture draws a pedestrian way
along it, `over_grass`, `seam`, `none`), `build-walknet` prints the split, and the explorer no
longer asks about the 22 that have nothing to be asked about. Nothing is refused on any of
this; it decides which one to walk to first.

**15 % of the walkway reads too steep, and it is the campus, not the lidar.** The slope rule
downgrades 14.5 % of UH's surveyed walkway past the rover's 8.3 % limit and blocks 6.3 % past
15 %, which is a large claim to rest on a gradient of smoothed lidar. Two measurements say it
holds. The near-wall fill is not inventing it: `clean_ground` drops the lidar within 1.5 m of a
footprint and fills from the nearest cell it trusts, and without that step the over-limit share
is *higher*, 16.0 % against 14.5 % -- the fill moves 3,386 m2 of walkway across the limit, 99 %
of it within 3 m of a footprint, and in the direction of less steep, which is what it is for.
Nor is the grade uniform only beside walls: by distance from a footprint the over-limit share
runs 13.7 % (under 1.5 m), 14.6 %, 18.2 %, 13.9 % (past 6 m).

The second is a control, and `build-traversal` now prints it every build. A tennis or basketball
court is built flat to about 1 %, so whatever grade the raster reads on one is the lidar and the
smoothing rather than the ground. Over UH's 3,992 m2 of court it reads a **median grade of 0.6 %
and 1.2 % of cells over the 8.3 % limit**, against 3.0 % and 14.5 % on the walkway. The
instrument reads flat ground as flat, so the walkway figure is the campus. The control is also
what places the 1.0 m smoothing in `clean_ground`: the court reads 5.4 % over the limit at 0.5 m,
1.2 % at 1.0 m, 0.3 % at 2.0 m. One metre is the shortest length that takes the lidar's own noise
out; past it the walkway share keeps falling (13.8 % at 2 m, 10.2 % at 5 m) by smearing real
short pitches, which a rover still has to climb.

**A crossing that never joined the network is not a crossing.** `build-walknet` used to report
one number for this -- "203 not on the network" -- which hid the only part of it that matters.
Broken out by evidence tier, 23 of UH's 36 `marked` crossings and 17 of its 54 `supported` ones
never attached: the strongest evidence this project has, failing as silently as the 868 guesses.
Two different things were in that number. Six of them are mapped outside the modelled area
altogether -- 310 m down University Ave, 212 m along Maile Way -- and are now dropped where they
are read, with a line saying so, because a crossing off the edge of the lidar is a real crossing
on a real road but is not evidence about this corridor, and counting it as `marked` overstates
what is available. That leaves 32 marked and 52 supported. The rest fail for a reason that is
now printed with them: an end more than 4 m from any surveyed walkable surface (6), no path
within 12 m (3), the pavement it lands on carries no path of its own (7 marked, 7 supported),
or the straight line from the crossing's end to the nearest path crosses ground that is not
walkable (3 marked, 8 supported).

Those last two used to be one line, and the line was wrong for most of what it covered.
Measured end by end over the surveyed crossings: of the 22 ends that fail the walkability
test, 15 land on a piece of walkable pavement that carries no node of the network at all, 1
lands on pavement whose nearest node is out of reach, and only 6 land on pavement that has a
node within reach, i.e. only 6 where the straight line really is the whole problem. The
orphaned pieces run from 1 to 178 m2 with a median of 14 -- a kerb apron, a median strip, a
stub of sidewalk narrower than `min_width_m` -- and the skeleton's own min-width erosion is
what removed them, so nothing is in the way: there is simply no path drawn on that pavement.
`walknet.pavement_pieces` / `pavement_at` answer that question and `build-walknet` reports the
areas, because telling the reader to look for an obstruction that is not there wastes the one
thing this report is for.

The 6 that a routed connector would recover are an open question, deliberately left open. The
0.85 straight-line test is what stops a connector being drawn across a planter or a kerb, so
loosening it would put the planner back on ground the camera renders as a wall, which is the
defect this project keeps finding. Connecting them properly means routing the connector
*through* the walkable surface rather than straight at it, and that would add links and could
make a route appear, so it is named here rather than done quietly. What to do about the 15 is
a separate question with a different answer -- the pavement is real and surveyed, and either
the erosion or the gap-repair step has to reach it.

**What runs under a building, and what a photograph says about it.** The same evidence the
raster uses is now carried on the network itself. `build-walknet` asks, for every edge, whether
more than half of it lies inside a mapped footprint *and* under a lidar roof, and if so records
`passage` on the edge -- `open`, `enclosed` or `unknown` -- together with the building's name.
`walknet.passage_index` / `passage_under` are the one place that question is answered, and the
explorer's flags and the dataset's camera poses call the same two functions, so a route, a
rendered frame and a map marker cannot drift apart about the same stretch of ground.

The planner acts on exactly one of the three, and the asymmetry is the point. `enclosed` is a
photograph of a walled ground floor: that is evidence of no way through, so the edge is refused
and `blockers` names the building, the way an unverified crossing is named. `unknown` means
nobody has photographed that ground floor, and this project does not read an absence of evidence
as a no -- the same rule that makes a crossing's `curb_cut` refuse only on `False` and never on
`None` -- so the edge stays usable. `open` is a photographed breezeway and was never in doubt.
`PlannerParams.allow_enclosed_passages` names the assumption and can switch it off.

What it costs, measured on the real campus before it was turned on: 334 edges and 1,468 m of
passable network. The passable network breaks into 760 pieces instead of 524, but **no pair of
landmarks that was connected stops being connected** and all four stay in one piece -- the extra
pieces are scraps of pavement inside the buildings themselves. Reading the 145 unphotographed
buildings as walls instead would have cut 2,154 m, which is the reason not to. The pressure this puts on the project is the right one: the way to get those metres back
is to look at a photograph, not to loosen a rule.

**The network's grades were checked and left alone.** The routes of the time (A, B and AB) were blocked partly by
`too steep`, so the grades are worth distrusting on principle. They hold up. Over the 7,777
edges the median grade is 0.9 %, the 90th percentile 4.4 %, and only 8 edges -- 50 m of walkway
-- are steeper than 50 %, which is the point past which no pavement is a grade at all. The
stretch that blocks route A at (622493, 2355632) is one of the real ones: UH surveys it as a
6.5 m wide walkway, and the lidar has it climbing 2.17 m over 2.6 m, monotonically, with ground
5 m to one side at 23.4 m and 5 m to the other at 26.2 m. That is a change of level, and the
planner refusing it is the planner being right. Letting all 8 of those edges through would merge
760 pieces of passable network into 752, so they are not holding the campus together either.

### Crossings, ramps and goals (`crossings.py`, `walknet.py`, `planner.landmark_goals`)

- **Crossings.** UH's data has no crosswalk layer. `build-walknet` finds every place walkable ground faces walkable ground across a road (about 800 in the corridor, a ladder of near-identical lines along any road with a sidewalk each side) and ranks them by evidence: 36 `marked` (19 of them on HDOT's surveyed paint alone, which also gives the real width; the rest OpenStreetMap through Overture), 54 `supported` (a UH ramp or a gap in the curb at both ends), and 868 `candidate`. Only the first three are used for routes. `curb_cut` is True only with a mapped ramp or curb gap at both ends. Zebra paint appears at `marked` and `confirmed` crossings only; the bar size is an assumption.
- **Confirming one.** The explorer lists "Crossing needed" where a route has to cross a road nobody mapped a crosswalk on. Walk it, write what you found in `sites/<site>/crossings.yaml`, rerun `build-walknet`: the crossing becomes `confirmed` and the route can use it.
- **Paint seen from the air.** Campus Rd is not a state route, so HDOT's survey stops short of it, but USDA's public aerial photograph shows two zebra crossings on it by Campus Center and a paved crossing on Maile Way. They are listed under `painted` in `crossings.yaml` with that source and count as `marked`: the paint is there to see, nobody has walked it, and the curb is unknown. That is what opened Campus Center → Architecture (251 m, against 1279 m round).
- **Which one to walk.** `campus-rover crossings-to-walk --site uh_manoa --route yellow` ranks the unverified crossings by the detour confirming one would save, with a lat/long for each and what the data already found at its two landings. This is a different question from `connecting_options`, which names the crossings that would *join* two pieces of the map and goes quiet once they are joined at all: Campus Center and Architecture **were** joined, 1279 m round against 198 m across Campus Rd, so it said nothing while the trip stayed six times longer than it needs to be. Near-identical lines across one road are one row (the surveyed walkway each side of a road makes a ladder of 868 of them campus-wide). A crossing is listed only if it saves more than 10 m, which is a judgement about the owner's time and is named as one in `planner.WORTH_WALKING_M`.
- **Ramps.** Each of UH's 72 ramp polygons is a piece of path from its long axis, joined to the network, with the grade measured end to end on the lidar ground (a ramp is 1–3 m wide and the skeleton often misses it or runs beside it). Ramps at a street edge are `curb` ramps, the rest `access`. Centerlines that run along a flight of treads are labelled stairs.
- **Goals.** A building is reached when the rover can pull up anywhere within 4 m of its walls. The old single "landmark node" for Campus Center sat in a pocket reachable only by stairs, which made Holmes → Campus Center look blocked by two steep stretches. With the building-wide goal it is a 348 m route with no blocked stretch (narrowest 1.5 m, steepest 7.7 %).
- **Where it still stops.** The yellow route crosses a driveway mouth on Dole Street (8 m, at (622727, 2355443)): the survey has a gap in the curb on one side only, and the aerial photograph shows no paint. Someone has to look.
- **Lava-rock walls** wear their own colour, `#8B7D68`, read off two of UH's photographs against the concrete beside them, on a CC0 photograph of rounded rubble. They, the garden walls and the steps keep their texture on the page as well: smooth grey, they read as plaster at the edge of the path.
- **Fences and gates** (UH fence layer): fences block the network and the traversability labels, gates stay open (conditional). Heights are assumptions (1.8 m chain-link and gate, 1.2 m metal), and so is the spacing of posts and bars: chain link (4 mm wire in 57 mm diamonds, an alpha mask) hangs between posts under a top pipe, a metal fence is upright bars, a gate is framed leaves. **Accessible parking** stalls (UH survey) get a blue square with a white centre.
- **The SVG map.** The uploaded SVG is a flattened print of Esri's topographic basemap (buildings, labels, bus stops, one polygon per park or path, no ramps or crosswalks). Parking lines, stairs, ramps, curbs, fences and street names come from UH's own layers at much higher detail, which is what the model uses.

### Plants, people, light and paving (from the route photos)

[ROUTE_PHOTOS.md](ROUTE_PHOTOS.md) lists what each photo shows. The model takes:

- **Trees** (`vegetation.py`): trunk and limbs in the scene (they collide), crown a shared prototype of leaf cards cut out by a texture drawn in the repo. The shape follows UH's species (coconut, feather and fan palms, monkeypod, banyan/kukui, plumeria, screwpine, paperbark); height, crown radius and trunk width are UH's.
- **Palms** (`palms.py`): the species UH names decides the silhouette: coconut, royal, foxtail and Veitchia on one trunk, areca, lady and Macarthur palm as clumps of canes. Fronds are bent ribbons folded down off a midrib. The crown radius comes from the lidar, because UH's survey gives 354 trees the same 2.4 m default, and a height past what the species reaches is refused: a two-metre lady palm in Holmes Hall's courtyard had been standing 15 m tall, the height of the roof beside it.
- **Planted rows** (`plantings.yaml`): the screen of areca palms north of Holmes Hall is one plant in UH's survey and a row in the photographs. It stands down the middle of UH's own mapped bed; its height and spacing are read off the photograph and marked `size_from: photo`.
- **Rain trees** (`_umbrella_cards`): a wide low vault of leaves in clumps, open from below, on a trunk that forks low into long limbs which fork twice more, as on the owner's photographs 73_70 and 87_69. A leaf card shows the pinnae (12 to 15 cm), not whole compound leaves of 40 cm, which looked like rags.
- **Coconuts**: thirty fronds that arch over and end pointing down, leaflets hanging (87_69, 198_195).
- **Light inside a crown** (`litThrough` in `explorer.html`): a leaf that faces down or in sees little sky (`LEAF_UNDER`, 0.22 of what the top gets). Without it the darkest twentieth of the leaves stood at L 20 where the photographs have 10; now 15. The scans' leaves are also toned down (`LEAF_HUE`, `LEAF_DEEP`): median L 31 against 35 in the photographs.
- **Far trees**: these get fewer and larger cards and a trunk that runs on into the leaves; a rain tree keeps its first limbs.
- **Ground cover**: ti plants, ferns, grass tufts and bushes in UH's planter beds within 100 m of the route.
- **People** (`people.py`, `agents.py`): twelve of Microsoft's Rocketbox adult avatars (MIT), each frozen in four poses from the library's own animations -- walking twice, standing, sitting -- decimated to 2,200 triangles with 512 px skins, placed as shared instances. `fetch-people` builds them from a checkout; nothing is committed. Without the cache the build falls back to the procedural person: head, hair, neck, torso, arms with elbows, legs with knees, shoes (often shorts), backpacks, a walking stride, about 450 triangles. **Someone in a wheelchair now gets the sitting avatar too** -- the same pose a bench takes. A cyclist and a skateboarder keep the stand-in: nothing in Rocketbox's 400 animations rides anything, and a chair-sit on a bicycle would be a worse answer than an honest stand-in.
- **Furniture** (`furniture.py`): lamps at UH's surveyed pole positions, with the head its `TYPE` field says: a drum shade, or a square shoebox on the poles round Pacific Ocean Science. A pole the lidar missed is left out, unless its type has a photograph and at least three measured poles; then it takes their median height and `world.json` says so. White slotted trash cans.
- **Wheels are mostly air** (`agents.wheel`). Every wheel in the world used to be one solid disc, which is right for a car, a cart and a castor and wrong for the two things a sidewalk rover has to see past. A bicycle wheel is a 45 mm ring of tyre and rim on 32 spokes of 2 mm wire; a 24 in wheelchair wheel is 40 mm on 36, with a hand rim outside it. Drawn solid, a parked bike handed the camera two opaque 0.68 m circles. Measured on 35 frames rendered twice, identical but for the change: a bicycle's silhouette fell by **32.9 %** and a wheelchair's by **23.9 %**, and the 3,278 pixels that stopped being a wheel went back to the walkway, grass, road and trees behind -- 99 % of them with a different depth, by a median of **1.25 m** and a mean of 6.0 m. The bicycle is also built on its real tubes now (top and down tube, seat tube, seat and chain stays, fork) rather than four boxes in an H. Sizes are the common commuter build, named as such, not a measurement of any particular bicycle. `band=None` still draws the solid disc a car wheel is.
- **Ground**: slab joints every 3 m in the concrete texture, the pavings `pavers.py` draws (herringbone brick, split slate, washed aggregate, clay tile) inside `paving.yaml` regions, each outlined off the owner's photographs and the public aerial one, curbs, walls and stairs no longer streaked.
- **Sculptures and seating** (`monuments.py`, `furniture.py`): the twelve outdoor art pieces nearest the route at UH's surveyed points, wood-slat benches and picnic tables by UH's seating type, green terrace stairs and stair handrails where photos show them. Sizes are estimates from photos unless a title gives them (Krypton).
- **Light** (explorer): a physical sky with the sun where it is over Honolulu at the chosen time, shadows, a cloud switch and a wet-pavement switch (**V**). The sun carries the light, not a fill: there is no ambient term, the hemisphere light is haze, thrown-back light and what the clouds send (1.8, against a sun of about six times what it gives the ground), and the blue sky's own contribution comes from the physical sky as an environment map (0.09). With the fill at 0.62 a lawn's shade was a tenth as bright as its sun and blue; on the owner's walk photographs it is a quarter as bright and hardly blue, because most of what lights it is white cloud. Under cloud those swap over -- the sun drops to a diffused 1.1 and the sky becomes the light. Before the swap, a fill light was doing most of the work: turning the sun off changed the picture's brightness by 10%, so shadows had almost nothing to subtract and the campus read flat.
- **Shadow detail**: the shadow box follows the camera -- 70 m across in a walking or rover view, 420 m flying -- and is snapped to whole shadow texels so edges do not crawl as you move. A 4096 map over 140 m is 3.4 cm per texel, enough for a trunk, a railing or a bollard to cast its own shadow; the one fixed box it replaced was 19 cm per texel, which smears all three into the ground.
- **Ambient occlusion** (explorer and dataset): GTAO over the colour pass, 0.6 m radius in world units, intensity 1.3. The sun draws a contact shadow where it can reach; in a gallery, under a canopy, on the north face of anything or on an overcast day it cannot, and that darkening has to come from somewhere else. The radius was swept on the real campus and read off the pictures: 0.5 m darkened 21 % of a facade in frame, 1.5 m only 9 %, 3.0 m 13 % -- a wide radius smears the shading over a wall, a narrow one finds the window reveals `build-twin` went to the trouble of modelling. GTAO rather than SSAO because it reads the depth buffer as a horizon instead of scattering samples in a sphere, so it does not halo pale concrete against a bright sky. It costs about 60 % more time on the colour pass; `?ao=0` in the explorer and `--no-occlusion` on `build-dataset` turn it off. A label pass never goes through it: darkening a class id changes the class.
- **From light to picture** (explorer and dataset): the tone curve is fitted to the owner's walk photographs, not taken from film. A lawn's shade has 0.27 of the light of its sun there (28 pictures that show both; the middle half 0.23 to 0.34), a walk's 0.35 (47 pictures, 0.21 to 0.43); 168 of UH's own pictures said 0.26 and 0.21. The scene's light holds 0.20 and 0.15. The curve in `explorer.html` (`photoCurve`: slope 0.9, a short toe, a shoulder that lets white walls be white) brings that to 0.24 and 0.20. A steeper one (slope 1.55) made the whole picture as contrasty as a photograph and the shade far too dark: `tests/test_explorer.py` holds the shares. `?tone=aces` shows three.js's own. Isaac Sim has its own camera curve: set it there.
- **Exposure** (explorer and dataset): metered off the frame, not set from the clock. The page draws a 64x36 thumbnail into an offscreen target, takes the geometric mean of its luminance and exposes for mid-grey. How strongly is fitted to 333 of UH's photographs: half of them have a middle brightness of 96 to 125 (of 255) whether they show sun or shade, so a plaza under trees is lifted and a street in the sun held down (`METER_POWER`; twelve views now lie between 91 and 149, before between 62 and 157). A second reading, the brightest tenth of the frame, keeps a picture that is mostly sun from washing out (`METER_TOP`). The reading is scene-referred (a render target does not apply tone mapping), so it is an absolute measurement and not a feedback loop. A scenario's `exposure` is a bias on that meter -- a camera set a stop over or under -- not an absolute, which the meter would undo. Label passes are never metered: tone-mapping a palette of class ids changes the ids.
- **Shared copies** (explorer and dataset): a tree, a car or a bench is one shape placed many times, and drawing each placement by itself took about 20,800 calls a frame. `shareCopies` draws the copies within one square of ground together, 60 to 300 m across depending on how heavy the shape is, which brings it to about 4,800. The label passes read the same matrices, so labels still line up.
- **Route focus**: `build-explorer --focus 260` keeps what lies within 260 m of the route, so the hosted page's 64 MiB goes to the ground the rover drives on.

### A measured colour is not the stock photo's colour

Every wall colour in a style sheet was read off UH's own photograph of that building and cited. Until this was fixed, the renderer threw the measurement away:

- **In the twin**, Blender multiplied the measured colour by the *whole* stock albedo. `concrete_floor_02` has a linear mean of 0.172, so Hamilton Library's spandrel bands, measured at `#EBE7DC` (0.831 in linear light), rendered at **0.143** -- a fifth of their brightness -- and wore the photo's warm cast (its channels are 0.201/0.169/0.116, so blue came out 1.7x darker than red). The walls and piers, on `white_plaster_02` at 0.248, rendered at 0.189 instead of 0.761. Dark mossy olive where UH photographed near-white concrete.
- **In the world GLB and the USD stage**, the photographic path went the other way and replaced the colour outright, so the measurement had no effect at all. A leaf crown, which borrows the lawn photograph as a leaf texture, came out lawn-coloured.
- **`campus-rover build-world` never handed over the asset cache** at all. `build-explorer`, `build-isaac` and `build-unity` each did; the documented 3D-world command wrote a GLB and a USD carrying only the committed greyscale tiles, with no photographed colour and no normal maps.

The fix is a **tint map**: the same photograph's luminance divided by its own mean, so it multiplies to 1 and only the variation survives. `fetch-pbr` writes one per material set (`<name>_tint.jpg`), records its linear mean, its relative spread and how much of it clips, and a material asks for it with `tint=True`. The colour is raised by the headroom the map leaves above its mean and the two multiply back to the measurement. Hamilton's bands now carry a factor of 0.997 over a tint averaging 1/1.2: **0.831, the measured colour exactly.**

The headroom is 1.20 and the number is forced: glTF caps `baseColorFactor` at 1, and the brightest colour any sheet in this project measures is `#EBE7DC` at 0.831 linear, so 0.831 x 1.2 = 0.997 just fits. Anything in the photograph brighter than 1.2x its own mean clips -- 1.0 % of the poured-concrete wall set, 13 % of the plaster -- and a near-white wall cannot go brighter than white anyway.

**A wall stopped wearing a floor.** `concrete` is `concrete_floor_02`, a mossy, stained floor whose luminance spreads 0.56 either side of its mean and reaches 2.9x it. That is right on a walkway and wrong on a facade, and it is most of what made the buildings read as lichen-covered rock. Building surfaces take a new set, `concrete_wall` (Poly Haven `concrete_wall_008`, CC0, measured at 2.71 m): poured concrete with form-tie holes and panel joints, spread 0.11, reaching 1.15x. The ground keeps `concrete`, which is what it is.

Two things are deliberately left alone. **Bark** keeps the bark photograph's own colour: a photograph of bark is a bark colour, and the brown it would otherwise tint is a default, not a measurement. **The ground** keeps the stock photograph's colour wherever nobody has measured one. Round Holmes Hall UH's own photographs do show the lawn, the paving and the asphalt, and `paving.yaml` (`colors`) records what they read, with the photograph each came from; the stock lawn was an emerald green UH's lawns are not.

**Fifteen buildings whose sheets were never used, fixed 2026-12-24.** A sheet is found by its building's name, and the name lost every long vowel on the way (`MĀLAMA 3` became `m_lama_3`), so the sheets of C-MORE Hale, the Hawaiian Studies centre and thirteen more with Hawaiian or changed names were never asked for and those buildings stood plain. `style.slug` keeps the vowel now, the build prints any sheet no building asks for, and `world.json` lists them under `sheets_unmatched` (none today).

**Two more ways the measured colour was lost, fixed 2026-12-22.** `world.py` wrote a sheet's `#rrggbb` straight into glTF's `baseColorFactor` and USD's `diffuseColor`, which both take linear light. A `#a89f8c` wall came out 1.7x too bright and the paler walls clipped to white, which is why cream buildings looked white. `color_material` now converts (`meshkit.hex_to_linear`); the hand-written tuples in the code are linear values and stay as they were. And `twin/into_world.py` named its materials by surface kind alone, while a scene keeps one material per name, so every plan-built building wore the walls of whichever one loaded first: 131 measured wall colours became one. The colour is in the name now, and those walls ask for the tint map like every other measured wall.

### Terrain and curbs

- **Curb height can be measured after all.** An earlier version of this page said it could not:
  the ground stepped up from road to sidewalk by 4.6 cm on average, inside the noise. Two things
  hid it. The lidar lay 1.4 m off the survey (next section), so half of what was read as sidewalk
  was road; and the half-metre grid averages a curb into a slope. With the lidar moved and the
  raw points (about 14 ground returns to the square metre) split by UH's surveyed road edge, the
  walk stands 11 cm over the road (median of 406 spots, `measure-curbs`), and the same test in the
  middle of a road gives 0.00. `curbs.py` fits a plane to each side and reads both at the edge.
  Places UH maps as a ramp or a gap in the curb come out at 0.5 cm (85 % under 4 cm), curbs beside
  a sidewalk at 12.6 cm, and flat paving at 0.7 cm, which is the noise.
- **What is drawn from it.** The road is laid on the road's own height and everything else on the
  height beside it, so a step stays a step instead of a slope across it. A curb is drawn metre by
  metre from one to the other; under 5 cm it is a dropped curb and is drawn flush. Where there were
  too few points (under trees, behind parked cars) it is 15 cm, counted as assumed.
- **What it says about a crossing.** `build-walknet` measures the step at both ends of every
  crossing (`curb_steps_m`), and the explorer lists the ones a rover would feel. It is information
  and nothing more: a step does not change a crossing's evidence tier or set `curb_cut`, because
  2022's lidar is not somebody standing there.

### The lidar is moved onto the survey

UH's survey, the city's footprints and the lidar are all published in the same coordinates, and the
lidar still sat 1 m east and 1 m south of the other two. `campus-rover check-lidar` measures it two
ways that share nothing:

| Check | Lidar lies |
|---|---|
| Return strength of the ground against UH's surveyed lawns and paving (9.9 M cells; the match goes from 0.43 to 0.52) | 1.0 m east, 1.0 m south |
| Edges of lidar roofs against 143-148 mapped footprints (median) | 0.75 m east, 1.0 m south |

Every ninth of the campus gives the same answer, so it is one shift and not a stretch. The cause is
not established; two versions of the same coordinate system are commonly this far apart.
`horizontal_shift_m` in `site.yaml` moves the lidar when it is loaded, the check then reads
`[0.0, 0.0]`, and `world.json` records it. The floor plans were fitted to the lidar roofs again: on
89 of 142 buildings the plan now covers its roof better, on 15 worse. A new site has no shift until
`check-lidar` finds one.

- **Slab joints and cracks** are not in any data set. Since 2026-12-23 the model draws cracks, patched slabs, gum and fallen leaves along the routes as marked guesses (`groundwear.py`): what they lie on is surveyed, where each one is is not. Their friction still belongs in domain randomisation (`physics.py`).
- **Slope** is real data: about 5 % of walkway length is steeper than 8.3 %.
- **A lawn is not one colour, and the lidar already measured how it varies.** The ground takes
  a photographed CC0 albedo that tiles every 3 m, which is right up close and averages out to a
  flat colour past a few metres -- so a lawn read as plastic green from any distance, because
  nothing in the model varied at the scale a real lawn varies at. The lidar recorded a return
  strength for every cell it hit. Over UH's 144,911 m2 of grass it runs 8,723-26,104 between the
  10th and 90th percentile, **85 % of that spread survives averaging over 5 m**, and grass reads
  19,341 against asphalt's 4,184 -- which is what near-infrared off a leaf against asphalt should
  look like. So the flat ground classes carry it as a per-vertex brightness (`ground.return_shade`,
  written into the glTF as `COLOR_0`, which multiplies the base colour), sampled at the 3 m
  spacing the ground is already cut into and interpolated between. Return strength is **not**
  calibrated reflectance -- range and incidence angle are in it too -- so each class is normalised
  against its own 10th-90th percentile and the result is bounded to ±18 % of brightness
  (`SHADE_SPREAD`, a named assumption); it never changes a colour, and a class the lidar read the
  same everywhere is left alone rather than given an invented variation. Measured on the rendered
  frames, it moves the ground by 1.4-7.3 levels out of 255 on average, most on the lawns.

### Collision and friction (`physics.py`)

Only things at wheel height collide: ground, curbs, stairs, walls, building walls, trunks (not tree crowns) and furniture. Roofs, windows, doors, road paint and agents do not. On the corridor that is 69 % of the scene's triangles (954k of 1.39M), building walls the largest share at 352k. Benches and street lights, placed many times, collide as convex hulls. Each collider is bound a physics material with friction.

**The friction numbers are placeholders.** They are typical ranges for rubber on each surface (concrete 0.6–0.9, grass 0.3–0.55, gravel 0.45–0.65, lower when wet), not measurements of UH's pavement. They need slide tests with the real rover, dry and wet. `sample_friction` draws from the ranges for randomisation. None of this has been run in Isaac Sim.

## Free 3D models

A model is stored once and placed many times, so 422 benches cost one bench. `assets.py` lists each model with its source and licence, and `world.json` repeats that under `model_sources`.

| Model | Source | Licence | Placed where |
|---|---|---|---|
| Bench | Poly Haven, *painted_wooden_bench* | CC0 | UH's Outdoor Seating points |
| Street light | Poly Haven, *street_lamp_01* | CC0 | UH's surveyed light poles, scaled to the lidar height |

These are generic shapes: UH's real benches look different. Their positions are real or come from the scenario.

**The cars are drawn here** (`vehicles.py`): sedan, hatchback, SUV, minivan, pickup and delivery van, each to a manufacturer's published length, width, height and wheelbase, with real wheel arches, windows, lamps and wheels. They belong to no make. The silhouettes are drawn by eye, and how often each kind and colour turns up is an assumption (`KIND_SHARE`, `PAINTS`): nobody has counted UH's car parks. They replaced Kenney's *Car Kit*, whose toy shapes no stretching could fix.

**People are real avatars now; bikes and animals are still stand-ins.** Microsoft's Rocketbox avatars (MIT licence, 115 rigged people) ship as FBX, which nothing in the container could read until Blender's Python module went in; `fetch-people` poses and freezes twelve of them and the world places those. The avatars' own repository is 27 GB, but a sparse checkout of the twelve avatars and the four animation clips is 1.5 GB. poly.pizza, which hosts CC0 bikes and animals, sits behind a browser check that scripts cannot pass. In Isaac Sim, the simplest route for vehicles is its own bundled ones.

### Why Street View is not used

Pulling Google Street View panoramas and rebuilding the campus from them is not done here, with either the official API or an unofficial downloader. Google's Maps Platform terms forbid bulk downloading, building 3D models or other content from its imagery, and using it to train machine-learning models; the images are Google's copyright, and this repository is public. See [SCOPE.md §3a](SCOPE.md).

The same technique works on imagery you are allowed to use: a 360° photo with known coordinates is projected onto the model to check and colour it. Sources that qualify are your own 360° or phone footage of the routes, and Mapillary (CC BY-SA, with coordinates) if it has coverage on campus.

### Building photos

UH's campus map serves several photos per building (`<number>_01.jpg`, `_02.jpg`, ...). Every style sheet cites the ones it was read from; Holmes Hall, Campus Center and the Architecture building use three to five each. Wikimedia Commons was also tried as a second source, but it rate-limits the cloud build session, so no Commons photos are used yet.

## The viewer

`index.html` has shadows (one sun over the whole corridor), which show the recesses of open galleries. URL options, used for screenshots: `?hide=tree,person` hides classes, `?sun=x,y,z` moves the sun, `?shadows=0` turns shadows off, `?overcast=1` draws it under cloud, `?labels=1` shows training labels, `?rover=0.4` puts the camera on the route at that fraction.

### What the sky does to glass, and the lever that does not exist

The sky environment is dialled down on purpose -- `scene.environmentIntensity` is 0.17 under
a clear sky (0.30 when the figures below were taken; the rest moved to a neutral hemisphere
light on 2026-12-22, because a sky of pure blue left shaded concrete with 1.6 times as much
blue as red, where UH's photographs of shade read 0.8 to 1.1) and 0.75 under cloud -- because on a diffuse surface it acts as a fill light and
this scene has no ambient term: a shadow has to stay a hole. That raised an obvious question:
a specular reflection off glass is not a fill, it is the sky itself at the sky's own
brightness, and on a bright day a glazed facade is the brightest thing on the street. Should
the glazing carry the inverse factor and reflect the sky at full strength?

Measured, at a viewpoint with 6,321 window pixels and 16,653 wall pixels in the same frame
(the ratio of the two, because the viewer's auto-exposure renormalises the whole frame and
makes absolute brightness meaningless):

- Glass already reads brighter than the wall beside it: 1.034 at the current 0.30.
- Setting `envMapIntensity` on all 172 window meshes' materials -- to 0, 1, 4, 5 or 20, with
  `needsUpdate` set, and the live material objects confirmed afterwards to carry the value
  and a bumped `version` -- changes **nothing**: the frames come back byte-identical. In the
  vendored three.js build, a material's `envMapIntensity` has no path to the shader when the
  environment comes from `scene.environment` rather than a per-material `envMap`. The only
  working lever is the scene-wide one.
- That lever does work, and is scene-wide: at `environmentIntensity` 3.0 the glass goes to
  177.7 but the whole frame goes with it, 96.4 to 158.1.

So there is no per-material lever here to turn, and the scene-wide one cannot brighten the
glazing without washing out the pavement. The dialled-down value stands for everything else, and
since 2026-12-23 each window material has the sky as its own `envMap` (`mirrorSky`), which does
answer to an intensity. On foot the glass goes further: it mirrors a picture of the street taken
from where the camera stands, again every 30 m it walks (`mirrorWorld`), so a ground-floor
window shows the trees across the path. One picture serves every window in sight: a reflection
is there, but not exactly placed. `build-dataset` and `sim-rig` leave it off (`&mirror=0`), since
a fresh picture per frame doubles their time. Isaac Sim traces the real thing, with the glass's
`ior` set for a pane's two faces.

A wall of identical dark panels was the other half of the problem. `glazing.py` gives each
window its own room: darker towards the ceiling, lighter at the sill, no two alike, and a blind
part way down in about a third. Which windows is a marked guess, the same on every build. The
colour is still the one read off the building's photograph.

## The explorer (walk through it and check it)

`campus-rover build-explorer --site uh_manoa --out out/explorer --scenario class_change` writes a folder that opens in any browser (`campus-rover view --dir out/explorer`) and can be published as a page. It is a lighter copy of the world (`build_world(lite=True)`: textures on the ground only, simpler tree crowns, no painted ground lines) split into three GLB files plus agents, each under the 20 MiB page limit, with the data in `data.json`. The photographed leaf cards and the CC0 models that `fetch-assets` brings in, and the vertex normals every mesh now carries (about a third more geometry, and the reason the page is not flat-shaded), push `world_objects.glb` past that limit on a wide corridor. A page you only open on your own machine can raise it with `--max-file-mb 40`; for anything you publish, keep it at 20 and cut `--focus` instead.

- **Fly, Walk (eye 1.7 m) and Rover (camera 0.7 m).** Walking stands on the real ground mesh, cannot enter buildings, and the rover cannot climb a step above 12 cm, so curbs and stairs stop it and the status bar says why. Drawn geometry decides this: where stairs are modelled as a smooth slope, the rover rolls up them.
- **Network overlay** by connected piece, kind, grade, or rover can / cannot; **look** as real, "can a rover go here?" or class colours; click any surface for its class, building, ground grade and site coordinates.
- **Things to check** (97 on the corridor): the blocked stretches and the 9.7 m break on the Holmes → Campus Center → Architecture route, the 37 gap links, crosswalks with unknown curb cuts, steep walkways, construction closures, grey buildings, buildings built from floor plans, and low-confidence style sheets. Each can be marked looks right / looks wrong / unsure with a note; marks are kept in the browser (ids are stable across rebuilds) and **Copy my notes** puts them on the clipboard as JSON.
- Building list with facts and source links, a minimap that teleports, and route playback from the rover camera.

`--hosted` stores the 3D files as base64 text chunks (about a third larger, 65 MB in all) for page hosts that serve only text, images and fonts, which is how the published copy is made.

The explorer is for finding what is wrong, so it lists the model's own doubts rather than hiding them. Floor-plan layouts are part of the six plan-built buildings' geometry: publish the page only to people UH's plan terms allow.

### The page to share (`visitor.py`, `campus-rover build-explorer --public`)

UH asks that its floor plans, and what is derived from them, are not passed on, so the page above is not one to post. `--public` builds another world: `build_world(plans=False)` never opens a plan or anything read off one. Walls stand on UH's mapped footprint, roofs come from the lidar, and looks from photographs. Each sheet's `without_plan` says what the photographs give in place of the plan's walls (open galleries as `loggia` parts, columns, porticos, window rhythm counted in a photograph over the surveyed wall), and a front marked `from_plan: true` is left out (`dressing.py`). What is lost is what only a plan shows: rooms seen through a doorway, and a few passages through buildings.

The page has a title over a picture while it loads, a tour, a list of places and buildings, a map, the time of day, and a round pad to walk with a thumb. The checking tools, notes, sources of each sheet and the network's verdicts are not in its `data.json`. Its words are `sites/<site>/visitor.yaml`; each place's line stands on pages listed under its `sources`, and `stand` / `look` / `eye` say where the camera is.


## Scenarios

A scenario is a small file in `sites/<site>/scenarios/`:

```yaml
name: class_change
time: "Mon 09:20"
seed: 7
```

The time drives the same crowd model the route planner uses, so walkways near lecture halls fill up at class changes. A driven car is placed only where its whole outline stands on surveyed road and clear of the other cars: the centrelines they follow come from another map, and without that a truck stood on the pavers of a rover route. Other settings: `people_scale`, `min_people_per_100m`, `wheeled_share`, `wheelchair_share`, `group_share`, `seated_share`, `parked_share`, `moving_car_every_m`, `carts`, `chickens`, `cats`. Change the `seed` for a different arrangement of the same crowd.

## Building style sheets

One file per building, about 20 lines, checked by code. Every sheet must cite its source.

```yaml
id: holmes_hall
floors: 5
wall: '#b9b4aa'
roof: null              # not visible in the photo: lightness is measured from lidar
windows: grid
shading: lanai          # open-air corridors
ground_floor: arcade
confidence: medium
sources: [https://map.hawaii.edu/images/MA/building_images/1163_01.jpg, ...]
```

- `windows`: `grid`, `ribbon`, `curtain`, `slit`, `framed` or `none`. `framed` is a glazed bay set back between piers and bands, with `frame`, `pane_rows`, `pane_columns`, `dark_row`, `window_band` and `downpipes_every` for what the photograph shows of it
- `panel_faces`: compass bearings of sides that are blank panels above the ground floor
- `eave_m`, `reveal_m`, `canopy`: a flat roof standing out over the walls, grooves cast across them, a sloped sun screen. The screen's reach and heights come from the lidar
- `shading`: `none`, `fins`, `eyebrows` or `lanai`
- `ground_floor`: `solid`, `arcade`, `storefront`, `bays` or `piers`
- `solid: false` marks an open area such as courts, which is not built as a block.

**To correct a building, edit its file and rebuild.** If you know the campus, this is the fastest way to improve the world.

## What is not right yet

| Limit | Why | Fix |
|---|---|---|
| Still not a photo | Textures are generic tiling materials, lighting is simple, there are no rooms behind the windows. The State's aerial imagery is licensed from Maxar, so it is not used; roofs and ground take their colour from USDA's NAIP photograph instead (public domain, 60 cm a pixel, `campus-rover fetch-aerial`). | Splats from your own footage |
| 581 of 830 walls are drawn at the assumed curb height | The lidar measured a top on 249 of them (median 1.13 m). Of the rest, 270 have something taller standing over the strip, 212 show nothing standing above the grid's resolution, and 99 are too thin to hold three lidar cells. They are drawn 15 cm high rather than draped flat, so a surveyed obstacle the planner blocks is at least something the camera can see; `world.json` counts each reason under `ground.walls` | Your photos or notes of wall heights |
| The world file is about 50 MB | Each textured building face needs its own vertices | Fine for Isaac Sim; slower to load in a browser |
| Cyclists, skateboarders and vehicles are blocky | Walkers, standing groups, people on benches and wheelchair users are posed Rocketbox avatars. Nobody rides anything in Rocketbox's animation library, so a cyclist and a skateboarder keep the procedural person; carts are drawn from boxes; the cars are drawn to real sizes (`vehicles.py`) but carry no make | A rigged rider from somewhere licensed, or Isaac Sim's bundled people and vehicles |
| Benches are generic shapes | No model of UH's actual furniture exists | Your photos, then matching models |
| Moped bays stand empty | UH maps 48 of them, but nothing free models a moped: Poly Haven has none among its 522 | A CC0 moped, or your photo of UH's bays and one drawn from it |
| Parking kiosks are not drawn | UH's kiosk layer carries a photo field and leaves it empty, so there is no evidence of the shape. `world.json` counts them under `props_not_modelled` | Your photo of one |
| PV roofs are recorded, not drawn | UH maps which 14 buildings carry photovoltaics but not where the panels are, and the per-system pages its LEED layer links to are dead | An aerial you are allowed to use, or your photos |
| 17 of UH's 76 map layers are still unread | Ten are offices already in the 232-point POI layer by name; two are dated events; four are fixtures inside rooms whose trips are already counted; one is the web map's own extent rectangles | Nothing: each is covered or carries nothing the rover can see |
| 59 buildings' only 3D roof comes from a commercial vendor | The city's layer carries CyberCity3D geometry alongside its own NGA and survey data. It is counted and left out by default, as the Maxar imagery is; `fetch-roofs --use-restricted` takes it on | The owner's call on the vendor's licence |
| HDOT's sidewalk survey adds nothing here | It covers state-route footways only, and none fall inside the built corridor: the fetch returns 0 features. The source stays registered, with that zero in `provenance.json` | Nothing; UH's own land cover already maps the campus walkways |
| Most buildings have no door | UH maps only automatic doors: 19 points in the corridor, 17 of them drawn. No free source maps the rest -- OpenStreetMap's entrance nodes are not in Overture, and this environment cannot reach an OSM extract | Your photos or notes of where entrances are |
| 4 buildings near the route are plain grey | City or OSM footprints that UH's map does not name, so there is no photo | Tell me what they are; `world.json` lists them as `unverified` |
| 28 buildings are drawn solid across a surveyed walkway | UH's land-cover survey draws 4,284 m of its own walkway network through 52 of the corridor's footprints, and the lidar puts a roof over 3,788 m of it: real passages under real buildings. A photograph saying `corridors: open` explains most of it; 15 footprints have no reading at all and 13 are photographed as enclosed, which is two pieces of evidence disagreeing. The model follows the photograph and walls those in, so the labels call those paths blocked and `build-dataset` will not stand a camera there | One photograph of the ground floor each, then `corridors` in the style sheet. The explorer lists them under "Walkway walled in" and "Walkway vs photo", each with the lidar's roof height |
| A footprint that runs past the lidar tile is drawn only where the lidar reaches | The corridor raster covers the route, not the whole island. The lower campus parking structure extends 30 m south of it | A wider lidar fetch for that site |
| Styles come from one photo each; 47 of them from small thumbnails | UH's campus-map photos | Your corrections; more photos |
| No street-level photography | Mapillary's hosts are allowed, but its API needs an access token and the owner has chosen not to add one; its campus coverage is thin anyway. KartaView and Openverse are blocked by this environment's network rules. Wikimedia Commons was checked and holds about a dozen usable building exteriors near campus out of 251 geotagged files, which matched exactly one building that lacks corridor evidence | Your own 360 or phone footage of the routes |
| One 9 m crossing blocks the full trip | Campus Center to Architecture is 198 m of which 188 m is surveyed walkway; the remaining 9.25 m crosses Campus Rd on a crossing nothing has verified. UH maps a curb ramp 7.7 m from the south landing and nothing at the north, so it stays a `candidate` and the planner refuses it. Campus Rd is not a state route, so HDOT's survey cannot reach it | Walk it and record it in `crossings.yaml`; `campus-rover crossings-to-walk` ranks it first |
| Not yet opened in Isaac Sim | No GPU in the build environment | Open `world.usdc` on an RTX machine |

## Data and credit

| Source | Used for |
|---|---|
| USGS 3D Elevation Program, 1/3 arc-second DEM (public domain) | The ground from the lidar's edge out to 9 km: the ridges, the city, the shore |
| USDA NAIP 2021-2023 aerial photographs, served by NOAA (public domain) | Roofs, lawn colour, tree crown colours, painted crossings, and everything round the model |
| 2022–2023 NOAA/USGS Hawaiʻi lidar (public domain) | Terrain, roof shapes, tree heights, ground type, roof lightness |
| University of Hawaiʻi at Mānoa campus map | 59 of its 76 layers. Land cover (surfaces, curbs, stair treads, walls, ramps); painted lines; building footprints, names, numbers and abbreviations; trees and every other surveyed plant, with the canopy width measured for each and UH's
cultural and conservation headings; props; automatic doors; parking stalls, moped bays and
car-share points; points of interest and service destinations; which buildings are housing,
carry PV or are LEED rated; the `ili `aina boundaries; building photos. UH marks its layers "for visualization purposes only"; downloads stay out of this repo. |
| City and County of Honolulu Open Geospatial Data, *Building Footprints (CCH)* | Footprints of buildings UH's map lacks; height check |
| City and County of Honolulu, *Elevation 5ft* and *Zoning* | Terrain check; zoning classes recorded in `world.json` |
| City and County of Honolulu, *Honolulu_Building_Multipatch_Updates* (3D building scene layer, March 2023) | Surveyed roof type and an independent building height, read over the campus: 2,725 city buildings, 74,808 roof triangles. Sourced per building (NGA 2010/2011, the City's own survey, CyberCity3D); the vendor's are not built from. Carries no facade imagery |
| State of Hawaiʻi GIS / HDOT, *Existing State Crosswalks (2022)* | The painted footprint of each crossing on the state routes through campus, as a polygon: backs a crossing as `marked` and gives the paint's measured width |
| State of Hawaiʻi GIS / HDOT, *Existing State Sidewalks and Paths (2022)* | Queried; 0 features inside the corridor, so nothing is taken from it |
| State of Hawaiʻi GIS, *Oahu Elevation Contours 100ft* | Terrain check |
| PacIOOS GeoServer: government land ownership, watersheds, streams | Regional context recorded in `world.json`. Its server only offers an older key exchange, so the cipher level is lowered for that host alone; its certificate is still checked. |
| UH Mānoa Library MAGIS | Consulted as a reference. It serves no machine-readable campus layers. |
| UH Mānoa Planning, floor-plan PDFs | Floor counts only. UH asks that the plans are not passed on, so the PDFs stay in `cache/` and out of this repo. |
| Poly Haven (CC0) | Nine tiling material textures in `src/campus_rover/textures/`, listed with their sources in `textures.json`; the bench and street-light models |
| © OpenStreetMap contributors (ODbL), via Overture Maps | Walkways, roads, footprints the city layer lacks. `sites/uh_manoa/graph.osm.yaml` is derived from that data. |

## Wear, bounced light and small things (2026-12-23)

**Walls.** One even colour per wall is what gives a drawn building away. `wear.py` cuts the walls within 45 m of a route into pieces and darkens them where rain and soil would: under a free top or a sill, and along the ground. How weathered a building is comes from its photographs (`wear: 0` just painted to `1` streaked all over; 36 sheets have a reading, the rest take 0.35 and say so); where each streak runs is a guess. It is brightness per corner on the wall itself, so the page, Isaac Sim and Unity all carry it and labels and collisions never see it.

**Ground.** `groundwear.py` does the same within 14 m of a route: soil where paving meets a lawn or a bed, blotches, stains under crowns, a lawn trodden bare in places at its edge, cracks, patched slabs, gum and fallen leaves. Every mark is cut against the triangles already drawn, so it lies on the surveyed ground to within 4 mm, and keeps the surface's material and label. How many there are, and where, is a guess (`wear.ground.guess` in `world.json`).

**Light.** The page used to light every shaded spot by the same open sky, so the inside of an arcade was as bright as the open air. `lightbake.py` casts rays from points on a 2.5 m grid along the routes and keeps, for each, how much sky it sees and how much sunlight the surfaces round it throw back in their own colours, for three times of day. Checked on a made-up scene: open ground sees 0.89 of the sky, a spot under a roof 0.1, and the light beside a red wall is red. Crowns are domes that let 22 % of the light through, an assumption. Isaac Sim does all of this live and does not use the file. A point no ray gets out of stands in a closed room, and so does one whose much brighter neighbours all stand behind a wall (`walled_off`: a room with a gap in it). Both take the light of the points round them, or their dark shows on the wall outside as a smudge.

**Signs.** 13 buildings whose name is legible on the wall in UH's photographs have it as raised letters (`signs` in the sheet). Heights and colours are read off the photographs by eye.

**Street objects.** UH's layers place bus and shuttle stops, vending machines, staffed kiosks, accessible-stall signs, survey discs and food trucks that nothing drew. `streetkit.py` places those that stand outdoors; the shapes are plain likenesses with no logos, and which way a stop faces is taken from the nearest road.

**Shidler** (1017) was read as one pitched roof and came out as a rock face. The lidar has flat roofs at 10, 13.2, 16.5 and 20 m where the sheets end after floors 3, 4, 5 and 6, which gives 3.3 m a storey.

**Gable ends.** Where one side of a sloped roof ends above another, `drawnbuild.gable_ends` closes the gap with an upright face; before, Hemenway's high ridge ended in the open air. `gable_louvres: true` puts slats on it where a photograph shows a vent (Hemenway).

**Wall equipment.** Air conditioners, ducts and drain pipes that UH's photographs show on Dean, Miller, Keller and Krauss, and the crossed braces under the Art Building's south-west wing, are `fronts` parts in those sheets. Sizes and places are scaled off the photographs by eye.

**Exposure on the page** may open to six (three stops over noon) instead of three, so that a covered walk reads as it would to a camera that has settled in it. Deep under a building the page never lets the light fall below a twentieth of the open sky: lamps and lit windows, which no source places, an assumption.

**Isaac Sim** gets all of it: worn walls and ground as up to twelve tones a part, and each plant's own colour as up to eight versions of its model per instancer.

**POST's covered walk** is drawn from its parts (`arcade.py`: sill, piers, seats, ceiling frames, lamps). Two photographs in "Manoa Maps", a presentation by students who walked the paths between Holmes Hall and the Warrior Recreation Center, look along it from both ends. The shape of the piers and the places and sizes of the seats are UH's survey, which draws the seats as low walls; the seats read off the photographs fell on the same bays. Heights are by eye. The photographs also show people walking through, so the network now runs inside. The upper floors keep the framed facade on the lidar's shape; the ground floor behind the walk is the plan's (`buildgen._rooms_behind`), with its door recesses. Before, the page had this walk filled in solid. A building on its lidar shape whose ground floor is open, and which has no plan, now gets a wall behind the opening too (`_behind_apron`); without one it was hollow.

## Signs, pictures and small things (2026-12-28)

**Signs** may carry a drawn likeness of a logo (`emblem`), serif letters, spacing and a frame (`signs.py`). **Murals, stained glass and picture panels** are the artwork's main colours as patches, never its design, which is somebody's work (`wallart.py`: kinds `mural`, `stained`). **Street things** read off the owner's 491 walk photographs, such as newspaper boxes, trailers, parasols, a marquee, planters and lamp banners, are `walkkit.py`'s shapes, placed by `sites/uh_manoa/street.yaml` to about 2 m.

## Drawing it fast, and things that stand as people set them (2026-12-28)

**A frame.** The page asked the graphics card for the campus five times over: once for the shadows, once for the picture, once in plain colours for the soft shading in corners, again for the leaves in that, and once more, small, for the light meter. `viewer/frame.js` draws it once. The soft shading works from the depth that the picture leaves behind, at half size; the light meter reads the picture itself; and the shadows of all that stands still are kept and drawn anew a sixteenth at a time as one walks, with only what moves drawn every frame. Blades of grass are drawn after the soft shading, which saw them as holes. A still, a dataset or `?quick=0` takes the old way, whole and exact.

**Fewer draws.** `viewer/merge.js` puts what differs only in colour together, with the colour in its corners or its copy: walls and their trim, the background, parked cars, the trees of the hills. `?merge=0` leaves it out. At the first view of the tour a frame came down from about 3,970 draws and 10.9 million triangles to about 1,260 and 5.1 million. This environment has no graphics card, so what that is in frames a second has not been measured.

**The picture gives way before the pace does.** `LEVELS` in `viewer/lod.js` has five settings (pixels, shadow size, smoothing, soft shading, how near the detailed shapes begin). `governor` steps down when frames stay over 25 ms for a second and a half and back up when they are quick; `guess` begins lower on a card known to be weak. *Options* on the shared page, and the list on the detailed one, hold it at smooth or sharp.

**The crowd** has a button of its own (`Crowd`, or P on the shared page): people walking, sitting, standing and riding go, and cars, their drivers, birds and clouds stay. Somebody further than 14 m and outside the picture is not drawn at all (a still draws everybody): that took the people of the first view from 568,000 triangles to 227,000. The browser remembers it; `?crowd=0` starts without them.

**Edges.** Normals were shared round every corner of a wall, which shaded flat walls like pillows. `meshkit.crease` splits them where two faces meet at more than 40 degrees and leaves curves round.

**The shared page's buildings.** A building that has no plan there was counted from its lowest ground and its storeys spread evenly. Student Services showed what that does: five storeys for four, 2.8 m too low, and none of the slab on columns that everybody walks under. Its sheet now takes the levels the lidar steps at. Two dozen more buildings away from the routes got walls from their photographs the same way, and `hips` (Krauss, Korean Studies, Hawaiian Studies) holds for a building made from the lidar alone as well (`hips.on_massing`). Measured over all 63 sloped roofs fitted as planes, one ran on well past the lidar's highest point: Wist Hall, 1.9 m, a wall standing on the roof at the inner corner of its L. It is given as two wings now, the north one with eaves of its own.

**Racks.** UH maps a rack as a point. The model drew five bars turned by chance, and bikes near them turned by chance again. `racks.py` draws the kinds the walk photographs show (the teal hoops, a grid, lockers, a skateboard rack), lines a row up along itself or the nearest edge, and stands each bike in a slot. Sizes, lockers and headings are guesses, on the record.

**Which way things face.** `headings.py`: with no heading in a layer or a photograph, a bench, a table, a bin or a machine has its back to a wall within 2.2 m, and otherwise stands along the nearest edge of the walk and looks onto it. Benches in pairs down a walk now face each other. The rule is a marked guess (`placed_facing: guess`); before, it was one of eight directions by chance.

**Buildings nobody has looked up** and that stand more than 120 m from a route have one rhythm of windows, one muted tint, eaves or a parapet cap, all drawn by lot from the building's number and none of it read off that building. Those near a route stay plain grey, with a plinth and floor lines and no windows (`buildgen._Generic`).
