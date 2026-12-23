# uh-manoa-rover

Camera-only campus rover project. Python package `campus_rover` (src layout), site data in `sites/<name>/`, all code site-agnostic.

## Commands

- Setup: `python -m venv .venv && . .venv/bin/activate && pip install -e ".[dev,world-data]"`
- Check: `pytest -q && ruff check .` (line length 100; both must pass before a commit)
- Walk network (run it first: without it every UH route falls back to the car roads): `campus-rover build-walknet --site uh_manoa`
- Lidar against the survey, then curb heights off the raw points (once, after `fetch-world-data`; `--campus` for a campus build): `campus-rover check-lidar --site uh_manoa && campus-rover read-curbs --site uh_manoa`
- Aerial photograph (USDA NAIP, public domain: roofs, ground colour, crossing paint): `campus-rover fetch-aerial --site uh_manoa`
- What stands round the model (USGS ground and NAIP photograph out to the ridges and the sea): `campus-rover fetch-surroundings --site uh_manoa`
- Route planner: `campus-rover plan --site demo_campus --route A --time "Mon 09:20"`
- The rover's routes at UH are the lines the owner drew, `sites/uh_manoa/routes.yaml` (`red`, `blue`, `yellow`, dashed alternates): `campus-rover blockers --site uh_manoa --route red`
- 3D world: `campus-rover build-world --site uh_manoa --out out/uh_manoa --scenario class_change` (needs `fetch-layers` and `fetch-world-data` first; `demo_campus` needs neither)
- People for the crowd (Microsoft Rocketbox, MIT, posed with its own animations): `pip install bpy`, clone github.com/microsoft/Microsoft-Rocketbox, then `campus-rover fetch-people --site uh_manoa --rocketbox <checkout>`
- Floor plans (needed before `build-plans` and `build-twin`): `campus-rover fetch-floorplans --site uh_manoa`
- Surveyed roof type and an independent building height (the City of Honolulu's 3D building layer; no token): `campus-rover fetch-roofs --site uh_manoa`. The lidar still measures the shape; this only moves the bar for calling a roof pitched, and `world.json` counts the disagreements. Buildings whose only city geometry comes from a commercial vendor are left out unless `--use-restricted`
- UH's photos of the buildings (what answers the questions a plan cannot: open corridors, colours, bay widths): `campus-rover fetch-photos --site uh_manoa`
- Buildings from the plans (the detailed ones: real window openings, reveals, galleries): `campus-rover build-twin --site uh_manoa`, then `campus-rover twin-report --site uh_manoa` and `campus-rover twin-preview --site uh_manoa --only 1163 --out out/holmes.png` (see `docs/TWIN.md`)
- Training dataset (images with class, traversability and depth labels over the whole drivable network): `campus-rover build-dataset --site uh_manoa --explorer out/explorer --out out/dataset --frames 200`, then `campus-rover check-dataset --dir out/dataset` (needs `pip install playwright`; the camera is `sites/uh_manoa/camera.yaml`, placeholders until the rover's numbers are in)
- What the rover's cameras see along the route (the rig in `sites/uh_manoa/camera.yaml`, from the rover CAD): `campus-rover sim-rig --site uh_manoa --explorer out/explorer --out out/rig_sim` (needs a `build-explorer --scenario`; `--camera` again to compare rigs; see `docs/DATASET.md`)
- Map explorer (a page to walk through and check the model): `campus-rover build-explorer --site uh_manoa --out out/explorer --scenario class_change`, then `campus-rover view --dir out/explorer`
- Isaac Sim (the training target): `campus-rover fetch-assets --site uh_manoa && campus-rover fetch-pbr --site uh_manoa`, then `campus-rover build-isaac --site uh_manoa --out out/isaac --scenario class_change --time 2026-03-21T10:30`; the rover is `campus-rover build-rover --out out/isaac/rover_v5.usda --site uh_manoa` (see `docs/ISAAC.md`)
- Unity export (labelled meshes + placements Unity dresses): `campus-rover build-unity --site uh_manoa --out out/unity_uh --scenario class_change`, then in Unity *Tools → Campus Rover → Import Export Folder…* (package in `unity/com.uhmanoa.campusrover`, see `docs/UNITY.md`)

## Map of the code

| Area | Files |
|---|---|
| Sites and config | `site.py`, `sites/<name>/site.yaml`, `layers.yaml`, `schedule.yaml` |
| Route planner | `graph.py`, `crowd.py`, `schedule.py`, `planner.py` (`follow`: the walkway nearest to a drawn line; `route_legs`), `sites/<name>/routes.yaml` |
| Map data in | `arcgis.py` (UH map layers), `floorplans.py` (floor counts from UH Planning PDFs), `opendata.py` (Honolulu, State, HDOT, PacIOOS: data and checks), `scenelayer.py` (the city's 3D building layer: roof type, height), `overture.py` (walkways, footprints), `osm.py`, `lidar.py`, `aerial.py` (public aerial photograph: roof photos, ground tint) |
| Campus model | `campus_model.py` (buildings, trees, props, closures) |
| Rover network | `crossings.py` (crossings by evidence tier), `walknet.py` (surveyed walkway network, ramps as path, stairs by treads), `traversal.py` (traversable / conditional / blocked / overhead labels, the slope rule, slope and cost maps, thin barriers drawn by the cells they touch), `physics.py` (collision policy, friction), `planner.py` (`blockers` diagnosis) |
| 3D world | `plans.py` (read floor-plan sheets, fit them onto the lidar roof) + `planbuild.py` (build floors from a layout), `world.py` (assemble + GLB/USD export), `pbr.py` (CC0 colour material sets; the tint map that keeps a measured colour), `ground.py` (surfaces, curbs, stairs, walls from land cover; `return_shade` varies the flat ground by the lidar's measured return strength), `massing.py` (roof levels from lidar), `style.py` + `buildgen.py` (facades), `assets.py` (free models placed as shared instances), `agents.py`, `meshkit.py`, `textures/` (CC0, see `textures.json`), `viewer/` |
| Dataset | `dataset.py` (network and route sampling, poses, place splits with a guard band, browser driver), `optics.py` (lens: distortion, vignetting, fringing, noise), `dataset_audit.py` (`check-dataset`), `rig.py` (the rover's cameras: mounts, projection, `sim-rig`), the `window.__dataset` API in `viewer/explorer.html`, `docs/DATASET.md` |
| Explorer page | `explorer.py` (split GLBs, `data.json`: network, routes, buildings, things to check) + `viewer/explorer.html` |
| People | `people.py` (which avatars and poses, the conversion), `rocketbox_pose.py` (runs inside Blender's Python) |
| Plants, furniture and cars | `vegetation.py` (species-shaped trees, ground cover, leaf textures drawn here), `palms.py` (palms by species: fronds, clumps, height ceilings), `plantings.py` + `sites/<site>/plantings.yaml` (rows a photo shows in a surveyed bed), `furniture.py` (lamps, trash can read from photos), `vehicles.py` (cars drawn to published sizes); route photo notes in `docs/ROUTE_PHOTOS.md` |
| Lining the lidar up, curbs | `align.py` (how far the lidar lies from the survey), `curbs.py` (`Sides`: the road's height and the walk's either side of every surveyed road edge; `curb_levels`, `measure_steps`) |
| Beyond the model's edge | `surroundings.py` (rings of measured ground, the city's buildings on their footprints, a tree per lidar crown; class `background`) |
| Windows | `glazing.py` (each pane its own room and blind, a marked guess), `drawnbuild.photo_windows` (a plan that draws no windows takes the photograph's rhythm) |
| Isaac Sim | `isaac.py` (sky and sun over Manoa, PBR binding, angle-weighted normals, physics scene, camera prim), `rover_usd.py` (the rover as an articulation), `isaac_scripts/randomize.py` (per-episode sun, cloud, wet, wear, crowd) |
| Unity | `unity_export.py` (geometry GLBs, placements, fallback models, classes, site frame) + `unity/com.uhmanoa.campusrover` (C# importer, Dress Map, randomizer); every placed thing is recorded with `Scene.record` in `world.py` / `agents.py` |
| Where a ground floor is open | `openground.py` (which walls UH's survey puts walking surface behind), `Style.open_ground_faces` / `open_ground_depth_m`, `twin/facade.face_apron` |
| A building over a terrace | `undercroft.py` (`undercroft: {level_at, tall_at}` in a sheet: level from the lidar where the terrace is in the open, rooms and columns from UH's land cover; `raise_ground` puts it into the ground raster), `buildgen._Under`, `rails.py`; `massing.on_outline` puts lidar walls on the mapped line |
| Buildings from plans | `twin/`: `sheets.py` (PDF to masks) -> `stack.py` (register floors) -> `place.py` (fit to footprint + lidar) -> `storeys.py` (floor heights) -> `facade.py` (surfaces) or, for an exposed concrete frame with open walkways, `marks.py` (columns, doors and labels off the PDF's vectors) + `frame.py`, then `blend.py` (Blender) ; `terrain.py` (campus-wide lidar grid), `evidence.py` (what the photos establish), `pipeline.py` (tiers and QA), `report.py`, `preview.py`, per-building sheets in `sites/<site>/twin/<id>.yaml` |
| What the photos say | `photos.py` (cache UH's building photos), readings recorded in `sites/<site>/buildings/<id>.yaml`: `corridors`, `walkway_under`, `wall`/`trim`/`glass`, `bay_m`, `window_ratio`, `ground_floor` |
| Older flat export | `usd_export.py`, `viz.py` |

Docs: `docs/TWIN.md` (buildings from UH's floor plans), `docs/ISAAC.md` (Isaac Sim workflow), `docs/UNITY.md` (Unity workflow), `docs/ROUTE_PHOTOS.md` (what UH's photos of the route show and what the model takes from them), `docs/SCOPE.md` (whole project), `docs/CAMPUS_3D_PLAN.md` (3D plan and progress), `docs/WORLD.md` (how the world is built, known limits).

## Data sourcing rule (set by the owner, mandatory)

Before generating any mesh, texture or attribute (building colours, door positions, pathway shapes), query real data. Do not guess.

- **Marked guesses are allowed for small building details** (owner decision 2026-12-22): a door pull, a wall light, a stain, a railing's post spacing that no photograph shows. Each one is written on the building's `guesses` list, which travels to the spec's notes and `world.json`. Positions and sizes of anything measurable, colours, roof types and whether a corridor is open still come from data only.
- Sources to query: Honolulu Open Geospatial Data Hub (Building Footprints (CCH), zoning), State of Hawaiʻi GIS (lidar, 100 ft contours), UH Mānoa campus map and MAGIS (names, abbreviations, layouts), PacIOOS GeoServer (regional boundaries). `opendata.py` and `fetch-world-data` do this.
- Never derive a style sheet, roof type or placement from the year built.
- A colour that was measured must survive the render. A stock CC0 photograph supplies a surface's *variation*, never its colour: `fetch-pbr` writes a tint map (the photo's luminance over its own mean) beside each albedo, and a material built on a measured colour asks for it with `tint=True`. The ground keeps its stock photograph's colour except where `paving.yaml` (`colors`) records one read off UH's own photographs, with its source: the lawn, paving and asphalt round Holmes Hall have one. `concrete` is a floor and stays on the ground; a wall takes `concrete_wall`. A corridor building with no evidence is drawn as plain grey massing (`unverified_style`), with no windows or doors.
- Procedural looks (`background_style`) are only for background buildings more than `tier_b_m` (120 m) from the route.
- Every style sheet cites its source. Doors are placed only at mapped door points.
- `world.json` records each source with its retrieval date and the cross-checks; keep that true.
- `corridors` (does the circulation above run in the open air?) decides the geometry; `walkway_under` (does UH's surveyed walking surface inside this footprint run under an open ground level -- piers, a portico, an undercroft?) decides the ground, and wins over `corridors` where a photograph has read it. Both come from a photograph and nothing else; `Style.ground_passage` is the one rule that combines them. Neither says *where* a ground floor is open: that is `open_ground_faces` (a compass bearing off a photograph) or, where the sheet is silent, the walls UH's survey puts walking surface behind (`openground.py`), bounded to one structural bay in -- a named assumption. A plan's non-room fill alone is not allowed to open a ground floor; measured, it hollowed out Bachman Hall's corridor ring (`docs/WORLD.md`).
- A floor plan is only used to build a building when its style sheet says `corridors: open` or `corridors: enclosed`, taken from a photo. A plan does not say whether a corridor is open to the air; do not guess it. Floor plans and the layouts fitted from them stay in `cache/` (UH asks that they are not passed on); never commit them or UH's photos.

## Rules for the rover network

- The rover drives on walkways, on the routes the owner drew (`routes.yaml`), never in the car lane. A drawn line is where the rover is wanted; `RoutePlanner.follow` finds the surveyed walkway nearest to it and reports each stretch it cannot use or that has no walkway under it. Do not edit a drawn line to make a problem go away.

- Crossings carry an evidence tier (`crossings.py`): `confirmed` (you walked it: `sites/<site>/crossings.yaml`), `marked` (HDOT's 2022 survey publishes the painted footprint as a polygon, which also gives its real width, or OpenStreetMap/Overture draws a crosswalk, or its paint shows on the public aerial photograph: `painted` in `crossings.yaml`), `supported` (UH maps a ramp or a gap in the curb at both ends), `candidate` (the two sides only line up across the road). The planner never uses a `candidate`; `blockers` names it as "unverified crossing" and `connecting_options` lists the places to check. Zebra paint is drawn only for `marked` and `confirmed`.
- A building is reached when the rover can pull up anywhere within 4 m of its walls (`landmark_goals`), not at one node: the single nearest node can sit in a pocket cut off by stairs.
- Never turn "no evidence" into "no": a crossing's `curb_cut` is `True` only with evidence (a mapped ramp or a gap in the curb), otherwise `None` (unknown), and the planner only refuses `False`.
- When there is no passable route, say why (`blockers`) and where; do not relax a limit or add a link to make one appear. Each assumption is named in `WalkParams` or `Limits`.
- Friction values in `physics.py` are placeholders until measured with the real rover; a curb's height is measured from the raw lidar points (`curbs.py`), and 15 cm is an assumption used only where there were too few (`curb_edge_m` in `world.json`). A measured step at a crossing (`curb_steps_m`) is information: it never sets `curb_cut` or a tier.
- The lidar lies 1 m east and 1 m south of UH's survey; `horizontal_shift_m` in `site.yaml` moves it. Load it through `WorldConfig.lidar(path)`, never `Rasters.load` alone, or it will not line up with anything mapped. `check-lidar` measures what is left.
- Close hairline gaps *before* removing blocked shapes, and erase blocked shapes from the raster: rasterising bleeds a cell, which would bridge a 0.3 m wall.
- A barrier narrower than a cell (a 0.15 m curb, a 0.28 m wall) is drawn on every cell its outline crosses, not every cell it fills: asked which cell centres it covers, a grid answers with a dashed line, and 354 of UH's 2,867 surveyed pieces came out broken into several. The grid reports the continuity (`whole` / `breaks`) and marks the cells such a barrier only clips (`clipped`), which is the honest half of blocking them.

## Rules that matter

- `sites/*/cache/` and `out/` are not in git. UH map downloads and lidar stay there.
- Network code is marked `# pragma: no cover - network`; everything else is tested offline. New features need a test that runs on `demo_campus` or synthetic data.
- Building looks live in `sites/<site>/buildings/<id>.yaml`. Change the sheet, not the generator, to fix one building. Every sheet needs a `sources` entry. `build-twin` reads its own per-building sheets from `sites/<site>/twin/<id>.yaml`, under the same rule.
- `build-twin` refuses to use a plan until a photograph has said whether the building's corridors are open to the air (`corridors` in its style sheet). It is not cosmetic: an open corridor puts the glazed wall at the back of a walkway, metres behind the plan's outline. `evidence.py` reads the answer; `pipeline` falls back to lidar massing and names the missing evidence.
- A window module, bay rhythm or pier width is **not** in the plans (the Space Inventory sheets draw rooms, not openings) and not in the lidar. The default in `twin/config.py` is named as an assumption; a building overrides it only from its own photograph, cited.
- Coordinates are the site CRS in meters (UH: EPSG:32604), Z up. Exports recentre and record the offset.
- Do not use Google Maps or Street View content (official API or unofficial downloaders), or Mixamo assets (see `docs/SCOPE.md` §3a, `docs/CAMPUS_3D_PLAN.md` §6 and `docs/WORLD.md`). The owner has asked for Street View once; the answer and the permitted alternatives are in `docs/WORLD.md`.
- New 3D models built into the repo's world go in `assets.py` with source and licence; CC0, MIT or similar only. The people are Rocketbox avatars (MIT): posed and frozen by `fetch-people`, never committed, and the build falls back to the procedural people when they are not in the cache. Photographic leaf cards and ground materials are fetched into the site's asset cache (`fetch-assets`, `fetch-pbr`), never committed, and every build works without them.
- Vegetation uses a scanned CC0 model only where it is an honest stand-in; palms, plumeria and screwpine have no free scan and keep their species-shaped procedural form. Each asset records whether it is the same species or a shape stand-in. Two mechanical tests back that up (`vegetation.py`): a scan must still carry its own photograph (`Asset.textured` — simplifying past `max_tris` drops the texture and leaves an average colour), and it must reach the height that kind of plant has within 0.6-1.4x its own size. A Poly Haven plant file holds four to six plants: `split_specimens` cuts it up, and one specimen is placed.
- Unity dressing (owner decision 2026-11-26): any free model may dress a placement, including Asset Store freebies. Each one's source and licence go in the Dress Map / `dress_log.json`; licences that limit use (engine-only, no redistribution) are marked `restricted`. A model changes the look only, never a position or size from the data.
- This cloud environment cannot reach `overpass-api.de`; use `overture.py`. It has no GPU, so Isaac Sim cannot run here; previews are rendered with the bundled Three.js viewer in headless Chromium.
