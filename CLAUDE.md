# uh-manoa-rover

Camera-only campus rover project. Python package `campus_rover` (src layout), site data in `sites/<name>/`, all code site-agnostic.

## Commands

- Setup: `python -m venv .venv && . .venv/bin/activate && pip install -e ".[dev,world-data]"`
- Check: `pytest -q && ruff check .` (line length 100; both must pass before a commit)
- Route planner: `campus-rover plan --site demo_campus --route A --time "Mon 09:20"`
- 3D world: `campus-rover build-world --site uh_manoa --out out/uh_manoa --scenario class_change` (needs `fetch-layers` and `fetch-world-data` first; `demo_campus` needs neither)
- People for the crowd (Microsoft Rocketbox, MIT, posed with its own animations): `pip install bpy`, clone github.com/microsoft/Microsoft-Rocketbox, then `campus-rover fetch-people --site uh_manoa --rocketbox <checkout>`
- Floor plans (needed before `build-plans` and `build-twin`): `campus-rover fetch-floorplans --site uh_manoa`
- UH's photos of the buildings (what answers the questions a plan cannot: open corridors, colours, bay widths): `campus-rover fetch-photos --site uh_manoa`
- Buildings from the plans (the detailed ones: real window openings, reveals, galleries): `campus-rover build-twin --site uh_manoa`, then `campus-rover twin-report --site uh_manoa` and `campus-rover twin-preview --site uh_manoa --only 1163 --out out/holmes.png` (see `docs/TWIN.md`)
- Training dataset (images with class, traversability and depth labels along the route): `campus-rover build-dataset --site uh_manoa --explorer out/explorer --out out/dataset --frames 200` (needs `pip install playwright`; the cameras are `sites/uh_manoa/camera.yaml`, four D435i whose mounts are placeholders until the rover's numbers are in)
- Map explorer (a page to walk through and check the model): `campus-rover build-explorer --site uh_manoa --out out/explorer --scenario class_change`, then `campus-rover view --dir out/explorer`
- Isaac Sim (the training target): `campus-rover fetch-assets --site uh_manoa && campus-rover fetch-pbr --site uh_manoa`, then `campus-rover build-isaac --site uh_manoa --out out/isaac --scenario class_change --time 2026-03-21T10:30`; the rover is `campus-rover build-rover --out out/isaac/rover_v5.usda --site uh_manoa` (see `docs/ISAAC.md`)
- Reliable route (on time 90 runs in 100, crowd spread and the rover's own counts): `campus-rover reliable --site demo_campus --route B --time "Mon 11:10" --wait 10`
- Rover vision models (Apache/MIT only, pinned by SHA-256, into `cache/models/`): `campus-rover fetch-models dfine_s rfdetr_nano`, then `campus-rover detect photo.jpg` and, on the Jetson, `campus-rover bench-models` (see `docs/AUTONOMY.md`)
- Training the rover's vision (what to train, cheapest first, on the owner's RTX 2060): `docs/TRAINING.md`; `pip install -e ".[train]"` after a CUDA PyTorch from pytorch.org. Real frames come from `campus-rover drive --site uh_manoa --route A --record cache` (into `sites/uh_manoa/cache/frames/`, never committed: people are in them; `--dry-run` recordings have no wheel odometry, so no footprint labels)
- Walkway segmentation: `campus-rover label-frames --site uh_manoa --out out/real_labels [--sam2]`, then `campus-rover train-seg --data out/dataset --real out/real_labels --out out/seg`, `campus-rover eval-seg --model out/seg/model.onnx --data out/real_labels`, and on the rover `drive ... --seg model.onnx`
- Five-class detector: `campus-rover prelabel --site uh_manoa --out out/boxes_pre` (teacher `fetch-models dfine_x`), correct in CVAT or Label Studio run locally, `campus-rover box-dataset --prelabel out/boxes_pre --corrected <coco.json> --out out/boxes`, `campus-rover eval-boxes dfine_s --data out/boxes`; a model trained from it goes in with `campus-rover register-model <onnx> --key rover5 --base rfdetr_nano`
- Drive a route (the main loop): `campus-rover drive --site demo_campus --route A --sim --time "Mon 09:20"` in the simulator (four cameras, odometry errors and GNSS; `--perfect-odometry`, `--no-gnss`); on the rover `--dry-run` (cameras, no Pi) or plain, with `--gnss /dev/ttyTHS1` (see `docs/AUTONOMY.md`; the wiring, and `campus-rover check-cameras` for the four cameras' USB, are in `hardware/rover_v5/BUILD_GUIDE.md`)
- Unity export (labelled meshes + placements Unity dresses): `campus-rover build-unity --site uh_manoa --out out/unity_uh --scenario class_change`, then in Unity *Tools → Campus Rover → Import Export Folder…* (package in `unity/com.uhmanoa.campusrover`, see `docs/UNITY.md`)

## Map of the code

| Area | Files |
|---|---|
| Sites and config | `site.py`, `sites/<name>/site.yaml`, `layers.yaml`, `schedule.yaml` |
| Route planner | `graph.py`, `crowd.py`, `schedule.py`, `planner.py` |
| Map data in | `arcgis.py` (UH map layers), `floorplans.py` (floor counts from UH Planning PDFs), `opendata.py` (Honolulu, State, PacIOOS: data and checks), `overture.py` (walkways, footprints), `osm.py`, `lidar.py` |
| Campus model | `campus_model.py` (buildings, trees, props, closures) |
| Rover network | `crossings.py` (crossings by evidence tier), `walknet.py` (surveyed walkway network, ramps as path, stairs by treads), `traversal.py` (traversable / conditional / blocked labels, slope and cost maps), `physics.py` (collision policy, friction), `planner.py` (`blockers` diagnosis) |
| 3D world | `plans.py` (read floor-plan sheets, fit them onto the lidar roof) + `planbuild.py` (build floors from a layout), `world.py` (assemble + GLB/USD export), `ground.py` (surfaces, curbs, stairs, walls from land cover), `massing.py` (roof levels from lidar), `style.py` + `buildgen.py` (facades), `assets.py` (free models placed as shared instances), `agents.py`, `meshkit.py`, `textures/` (CC0, see `textures.json`), `viewer/` |
| Dataset | `dataset.py` (route sampling, poses, place splits, browser driver, `labelled_frames`), the `window.__dataset` API in `viewer/explorer.html`, `docs/DATASET.md` |
| Training (PC) | `autolabel.py` (real frames labelled from depth, footprint, map, detector, SAM 2), `segtrain.py` (segmentation training, PyTorch, FP16, ONNX export), `detlabel.py` (teacher boxes, box dataset split by place, `evaluate_boxes`), `docs/TRAINING.md` |
| Explorer page | `explorer.py` (split GLBs, `data.json`: network, routes, buildings, things to check) + `viewer/explorer.html` |
| People | `people.py` (which avatars and poses, the conversion), `rocketbox_pose.py` (runs inside Blender's Python) |
| Plants and furniture | `vegetation.py` (species-shaped trees, ground cover, leaf textures drawn here), `furniture.py` (lamp, trash can read from photos); route photo notes in `docs/ROUTE_PHOTOS.md` |
| Isaac Sim | `isaac.py` (sky and sun over Manoa, PBR binding, angle-weighted normals, physics scene, camera prim), `pbr.py` (CC0 colour material sets), `rover_usd.py` (the rover as an articulation), `isaac_scripts/randomize.py` (per-episode sun, cloud, wet, wear, crowd) |
| Unity | `unity_export.py` (geometry GLBs, placements, fallback models, classes, site frame) + `unity/com.uhmanoa.campusrover` (C# importer, Dress Map, randomizer); every placed thing is recorded with `Scene.record` in `world.py` / `agents.py` |
| Buildings from plans | `twin/`: `sheets.py` (PDF to masks) -> `stack.py` (register floors) -> `place.py` (fit to footprint + lidar) -> `storeys.py` (floor heights) -> `facade.py` (surfaces) + `blend.py` (Blender) ; `terrain.py` (campus-wide lidar grid), `evidence.py` (what the photos establish), `pipeline.py` (tiers and QA), `report.py`, `preview.py`, per-building sheets in `sites/<site>/twin/<id>.yaml` |
| What the photos say | `photos.py` (cache UH's building photos), readings recorded in `sites/<site>/buildings/<id>.yaml`: `corridors`, `wall`/`trim`/`glass`, `bay_m`, `window_ratio`, `ground_floor` |
| Rover onboard (Jetson + Pi) | `rover/`: `cameras.py` (lens models, camera profiles with the D435i first, the rig, rectify to the fixed view), `models.py` (model registry, models trained here in `local.json`), `detect.py` (three ONNX layouts, the five classes), `segment.py` (the walkway model's runner, ground points, scores), `track.py`, `local_plan.py` (Ackermann arcs on a cost-to-go grid), `safety.py`, `link.py` (Jetson-Pi UDP, watchdog), `localize.py` (wheel odometry and gyro, GNSS), `route.py` (progress, lookahead), `perception.py` (four cameras' colour and depth to a percept, batched detection, id handoff), `autopilot.py` (one cycle), `drive.py` (the loop, the hardware, the stack from a site, `check-cameras`, `--record`), `sim.py` (closed-loop test world: four views, odometry errors, GNSS); `reliability.py` (percentile route choice, crowd counts); `docs/AUTONOMY.md` |
| Older flat export | `usd_export.py`, `viz.py` |

Docs: `docs/TWIN.md` (buildings from UH's floor plans), `docs/ISAAC.md` (Isaac Sim workflow), `docs/UNITY.md` (Unity workflow), `docs/ROUTE_PHOTOS.md` (what UH's photos of the route show and what the model takes from them), `docs/SCOPE.md` (whole project), `docs/CAMPUS_3D_PLAN.md` (3D plan and progress), `docs/WORLD.md` (how the world is built, known limits), `docs/AUTONOMY.md` (the rover's onboard software), `docs/TRAINING.md` (training its vision cheaply), `hardware/rover_v5/BUILD_GUIDE.md` (building and wiring the rover).

## Data sourcing rule (set by the owner, mandatory)

Before generating any mesh, texture or attribute (building colours, door positions, pathway shapes), query real data. Do not guess.

- Sources to query: Honolulu Open Geospatial Data Hub (Building Footprints (CCH), zoning), State of Hawaiʻi GIS (lidar, 100 ft contours), UH Mānoa campus map and MAGIS (names, abbreviations, layouts), PacIOOS GeoServer (regional boundaries). `opendata.py` and `fetch-world-data` do this.
- Never derive a style sheet, roof type or placement from the year built. A corridor building with no evidence is drawn as plain grey massing (`unverified_style`), with no windows or doors.
- Procedural looks (`background_style`) are only for background buildings more than `tier_b_m` (120 m) from the route.
- Every style sheet cites its source. Doors are placed only at mapped door points.
- `world.json` records each source with its retrieval date and the cross-checks; keep that true.
- A floor plan is only used to build a building when its style sheet says `corridors: open` or `corridors: enclosed`, taken from a photo. A plan does not say whether a corridor is open to the air; do not guess it. Floor plans and the layouts fitted from them stay in `cache/` (UH asks that they are not passed on); never commit them or UH's photos.

## Rules for the rover network

- Crossings carry an evidence tier (`crossings.py`): `confirmed` (you walked it: `sites/<site>/crossings.yaml`), `marked` (OpenStreetMap/Overture draws a crosswalk), `supported` (UH maps a ramp or a gap in the curb at both ends), `candidate` (the two sides only line up across the road). The planner never uses a `candidate`; `blockers` names it as "unverified crossing" and `connecting_options` lists the places to check. Zebra paint is drawn only for `marked` and `confirmed`.
- A building is reached when the rover can pull up anywhere within 4 m of its walls (`landmark_goals`), not at one node: the single nearest node can sit in a pocket cut off by stairs.
- Never turn "no evidence" into "no": a crossing's `curb_cut` is `True` only with evidence (a mapped ramp or a gap in the curb), otherwise `None` (unknown), and the planner only refuses `False`.
- When there is no passable route, say why (`blockers`) and where; do not relax a limit or add a link to make one appear. Each assumption is named in `WalkParams` or `Limits`.
- The camera is swapped in `sites/<site>/camera.yaml` (`profile:`, an optional `lens:` calibration, and `cameras:` for the rig: one entry per camera with its serial and mount); models and labels only ever see the fixed virtual view. Rover models must be Apache/MIT/BSD (`rover/models.py` `ALLOWED_LICENCES`; no Ultralytics/AGPL), and their weights stay in `cache/`.
- The simulator's people are made up: `drive --sim` and `--dry-run` never write crowd counts; only real drives add to `sites/<site>/cache/crowd_counts.jsonl`.
- Friction values in `physics.py` are placeholders until measured with the real rover; curb height (15 cm) is an assumption because the lidar cannot resolve it.
- Close hairline gaps *before* removing blocked shapes, and erase blocked shapes from the raster: rasterising bleeds a cell, which would bridge a 0.3 m wall.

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
