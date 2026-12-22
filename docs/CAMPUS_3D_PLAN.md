# Plan: A Realistic 3D UH Mānoa Campus for Training the Rover

**Status:** P0–P3 and a first pass of P5 are built for the route corridor (see [WORLD.md](WORLD.md)) · **Date:** 2026-11-15

This plan covers one feature: turning the UH Mānoa campus into a 3D world, with buildings, ground, trees, people, bikes and cars, that the rover's computer-vision models can train on. It builds on what the repo already has (`campus_model.py`, `usd_export.py`, the Tier 1 plan in [SCOPE.md §3a](SCOPE.md)) and replaces the "hand-model it in Blender" steps with something an AI agent can do cheaply and correctly.

---

## 1. The short answer

**Do not have the AI write each building's 3D model by hand.** That is how the one-prompt demos work (a temple, a pagoda garden): one hero object, written as Three.js code, with nothing real to match. A campus is different. It has 150 to 160+ buildings on 320 acres, and each one has to sit at the right place, at the right size, on real slopes.

The better split is:

| Job | Who does it | Why |
|---|---|---|
| **Shape**: where things are, how big, how tall, how steep | **Open data** (footprints, lidar) | Measured, free, and costs no AI tokens |
| **Style**: what each building looks like | **The AI**, as a short style sheet per building | This is the part that needs "search it up and look at it" |
| **Mesh**: the actual 3D geometry | **Code** (a procedural generator, written once) | Consistent, testable, and re-runnable for free |

So the AI's output per building is about 25 lines of settings, not thousands of lines of geometry. Recent research on AI-built cities uses the same split: the model writes a compact "building program" and a procedural engine builds the geometry (CityGenAgent, 2026; I could only read its summary, not the full paper).

### What you will get, honestly

- **You will get** a campus that is accurate in layout, size and slope, with recognisable buildings, real tree positions, and moving people, bikes and cars. Think "good video-game level of UH", with perfect labels for every pixel.
- **You will not get** a photo-real copy from this step alone. No approach reaches photo-real without real footage of the campus. That upgrade (Gaussian splats from phone video) is already planned in SCOPE.md and drops onto this same world later.
- **That is enough for** route planning, navigation-policy training, and a first perception model trained with heavy randomisation. The real test is still milestone M5: measure the model on real frames.

---

## 2. Approaches compared

| Approach | Accuracy | Realism | AI token cost | Needs | Verdict |
|---|---|---|---|---|---|
| **A. AI hand-codes every building** (the temple-demo style) | Low: sizes are guessed | Pretty, but inconsistent | Very high, repeated 150+ times | Nothing | Only for up to ~5 one-off landmark features |
| **B. Open data + AI style sheets + procedural generator** | High | Stylised-realistic | Low | Network access to data hosts | **Recommended** |
| **C. Image-to-3D AI models** (e.g. TRELLIS.2, MIT-listed) | Low: scale and shape drift | Good for single objects | Low | A GPU and licensed photos | Later, for props and sculptures only |
| **D. Gaussian splats from your own video** | High | Photo-real | Low | Footage of campus, an NVIDIA GPU | The photo-real upgrade, already in SCOPE.md |
| **E. Google 3D tiles / Street View** | n/a | n/a | n/a | n/a | Not allowed for this use, and poor at rover height (SCOPE.md §3a) |

---

## 3. Where the detail should go

The rover's cameras sit about 0.5 to 1 m off the ground. What fills its view is, in order:

1. **The ground**: walkway surface, curbs, grass edges, stairs, ramps, drains, painted lines.
2. **Things at its own height**: people's legs, bike wheels, benches, bollards, bins, tree trunks, low lava-rock walls.
3. **The bottom 4 m of buildings**: doors, ground-floor windows, columns, covered walkways, signs.
4. **Everything above that**: upper floors and roofs, mostly as background.

So the modelling budget follows the same order. Upper floors only need the right height, colour and window rhythm. This matters more than any single building being perfect.

**Three tiers of buildings**, by distance from Routes A and B (Holmes Hall → Campus Center → Architecture):

| Tier | Which buildings | Rough count | How the style sheet is made |
|---|---|---|---|
| **A: hero** | On or facing the routes | ~15 | AI researches each one: a few searches plus reference photos |
| **B: visible** | Seen from the routes | ~40 | AI does one quick lookup each |
| **C: background** | The rest of campus | ~100 | Automatic defaults from data. No AI research. |

Counts are estimates until the real footprints are loaded.

---

## 4. Data sources (checked 2026-11-15)

| Need | Source | Licence | Reachable from this cloud session? |
|---|---|---|---|
| Terrain, building heights, roof shapes, tree positions | **2022–2023 NOAA/USGS Hawaiʻi lidar** (Oʻahu flown Aug 2022 to Jul 2023, designed to the high-density QL1 standard, classified LAZ) | Public domain | ✅ Yes (NOAA's S3 bucket answers) |
| Building footprints, some heights and floor counts | **Overture Maps** (includes OpenStreetMap buildings) | Open (ODbL / CDLA) | ✅ Yes (latest release 2026-10-21) |
| Walkways, stairs, crossings | **OpenStreetMap** via Overpass (what `import-osm` uses) | ODbL | ❌ `overpass-api.de` is blocked. Overture's transportation data may cover this instead; to verify. |
| Building names, entrances, trees and species, benches, call boxes, construction | **UH campus map** layers (already mapped in `sites/uh_manoa/layers.yaml`) | UH, "visualisation only" | ❌ `map.hawaii.edu` is blocked |
| Building descriptions: year, floors, materials, style | UH building directory, **UH Mānoa Campus Heritage Report**, SAH Archipedia, Wikipedia | Facts are free to use | Text search works. Opening pages directly is blocked. |
| Reference photos | Wikimedia Commons, Mapillary (CC-licensed) | CC BY / BY-SA | ❌ Blocked |
| Ground and wall textures | Poly Haven (CC0) | CC0 | ❌ Blocked |
| Older height cross-check | State of Hawaiʻi "Building Rooftops with Height" (2013) | State open data | ❌ `geodata.hawaii.gov` is blocked |

**Hosts to allow before building:** `overpass-api.de`, `map.hawaii.edu`, `manoa.hawaii.edu`, `en.wikipedia.org`, `commons.wikimedia.org`, `upload.wikimedia.org`, `graph.mapillary.com`, `polyhaven.com`, `geodata.hawaii.gov`. The UH map's layer server will be one more host, known once the map page can be read.

**Best source of all: you.** You know the campus. A dozen phone photos of Holmes Hall, Campus Center and the Architecture building, and your corrections on a preview ("Holmes is more beige and has outside stairs"), are worth more than any amount of web research and cost almost no tokens.

---

## 5. How it works

```
 footprints (Overture/OSM) ─┐
 lidar (NOAA 2022–23) ──────┼─▶ SHAPE: terrain mesh, building height + roof type, tree positions
 UH map layers ─────────────┘            │
                                         ▼
 web research + photos ─▶ STYLE: buildings/<id>.yaml ─▶ PROCEDURAL GENERATOR (code, written once)
 (AI, Tier A and B only)   (~25 settings each)                    │
                                                                  ▼
                              static world: world.usda (Isaac Sim) + world.glb (browser preview)
                                                                  │
 crowd model (already built) ─▶ scenario.yaml ─▶ people, bikes, carts, cars, chickens, cats
                                                                  ▼
                                    Isaac Sim Replicator: images + depth + labels for training
```

### The style sheet (what the AI fills in)

One small file per building. Every field is a fixed choice or a number, so code can check it.

```yaml
id: holmes_hall
tier: A
floors: 5                      # cross-checked against lidar height
era: 1970s
wall: {material: concrete, color: "#cfc6b4"}
windows: {pattern: ribbon, ratio: 0.35, shading: fins}
roof: flat_parapet
ground_floor: {type: open_breezeway, columns: true}
entrances: [{side: south, kind: double_door, covered: true}]
features: [exterior_stair_east, rooftop_equipment]
sign_text: "Holmes Hall"
sources: ["<url>", "<url>"]
confidence: medium             # low = guessed, shown in review
```

### The generator (code)

Takes a footprint, a height and a style sheet, and builds walls, window grids, doors, columns, covered walkways and roofs. Each part gets its own label (`wall`, `window`, `door`, `roof`), so segmentation ground truth is free. It is developed and tested on `demo_campus`, so UH is "just data", the same rule the rest of the repo follows.

### Two outputs

- **`world.usda`** for Isaac Sim, extending the existing `usd_export.py` (labels, collision, recentred coordinates).
- **`world.glb` plus a small Three.js viewer** you can open in any browser. This is the fly-around view like the demo that inspired you, and it is also how previews get checked in this cloud session, which has no GPU and cannot run Isaac Sim.

---

## 6. People, bikes, cars and animals

Keep these in a **separate layer** from the static campus, so one world can run many scenarios (quiet, class change, lunch, rain).

| Agent | Recommended source | Licence | Note |
|---|---|---|---|
| People | **Microsoft Rocketbox** (115 rigged avatars) and Isaac Sim's bundled people | MIT / NVIDIA | Good variety of ages and clothing |
| Bikes, skateboards, mopeds, carts, cars | CC0 packs (Kenney, Quaternius), Isaac Sim / Omniverse asset packs, CC-BY models for specific ones (golf cart, moped) | CC0 / CC-BY | Start low-poly, upgrade the common ones |
| Chickens, cats | Quaternius animal packs | CC0 | Small, low, and easy to miss: a real hazard class |

- **Avoid Mixamo.** Adobe's Mixamo terms forbid using its characters and animations to train machine-learning models.
- **Avoid SMPL-based bodies** unless the project stays non-commercial.
- Every asset gets a line in an `assets/manifest.yaml` with its source and licence.
- **Spawning** comes from the crowd model the repo already has: people per walkway per time of day becomes spawn rates.
- **Isaac Sim version matters.** Its people system changed: `omni.anim.people` was deprecated in 5.0 and replaced in 6.0. So scenarios are written in our own neutral `scenario.yaml`, with a thin adapter for whichever Isaac Sim version you install.

---

## 7. Keeping token use low

1. **The AI never writes vertices.** It writes settings. About 25 lines per building, not a mesh.
2. **Tiers.** Only about 55 of 150+ buildings get any AI research, and only about 15 get deep research.
3. **Research once, save forever.** Each style sheet is saved with its sources. A `manifest.yaml` tracks each building's status, so work resumes without redoing anything.
4. **Big data stays out of the conversation.** Lidar and map files are processed by scripts that print a short summary.
5. **Check with numbers before pictures.** Tests compare floor count against lidar height, footprint area, and label coverage. Images are only looked at as one small contact sheet per batch, not one image per building.
6. **Batch the research.** Buildings are researched in groups, and only the finished style sheets come back. If you allow it, a smaller, cheaper model can do the Tier B lookups.
7. **Add a `CLAUDE.md` repo map.** This session spent a good share of its effort rediscovering the repo. A one-page map removes that cost from every future session.
8. **One milestone per session.** The plan and the manifest carry the state between sessions.
9. **Your corrections beat more searching.** A one-line fix from you replaces several searches.

---

## 8. Build order

Each step ends in something you can look at.

| # | Step | Done when | AI effort | Blocked by |
|---|---|---|---|---|
| **P0** | Setup: `CLAUDE.md`, style-sheet schema, manifest | Schema validates the example above | Small | Nothing |
| **P1** | Shape: footprints + lidar → terrain, heights, roof types, trees. Gray-box campus. | You can fly around a gray UH in the browser; Holmes Hall's height matches lidar within about 1 m | Medium (code) | Nothing for Overture + lidar; walkways need network access |
| **P2** | Procedural building generator, on `demo_campus` | About 6 building types render with labelled parts; tests pass | Medium (code) | Nothing |
| **P3** | Style sheets: Tier A, then Tier B | You review a contact sheet of the hero buildings and correct them | Medium (research) | Network access helps a lot |
| **P4** | Ground detail on Routes A and B: surfaces, curbs, real stairs, ramps, walls, signs, benches, tree types by species | A rover-height walk-through of Route A looks right to you | Medium | UH map layers |
| **P5** | Agents: asset library with licences, `scenario.yaml`, spawning from the crowd model | The same scenario runs on `demo_campus` and `uh_manoa` | Medium | Nothing for the config; animation needs Isaac Sim |
| **P6** | Training data: Isaac Sim Replicator export with randomised light, weather, materials and camera | A labelled dataset of Route A, and a first model scored on real frames (M5) | Small (scripts) | **An NVIDIA RTX GPU on your side** |
| **P7** | Photo-real upgrade with splats | Later, when footage exists | n/a | Footage |

### Progress (2026-12-02)

| Step | State |
|---|---|
| P0 Setup | Done: style-sheet schema, `CLAUDE.md` |
| P1 Shape | Done for the corridor: lidar terrain, roof-level massing, trees, walkway graph |
| P2 Generator | Done: windows, sun shading, ground floors, doors, flat and pitched roofs |
| P3 Style sheets | Done for all 95 campus buildings in the corridor, each from UH's photo. No look is guessed from the year built; buildings with no evidence stay plain grey. Needs your review. |
| P3b Floor plans | Done for the whole campus by `build-twin`, which replaced the six-building trial: 259 buildings fitted, **133 of them built from UH's Space Inventory sheets** with real window openings, reveals, mullions, open galleries and photographed sun shading, the rest from lidar massing. See [TWIN.md](TWIN.md). |
| P4 Ground detail | Done for the corridor: surfaces, painted curbs, 1,518 stair treads, walls, ramps and painted lines from UH's land-cover layer, with CC0 textures. Light poles and wall heights under trees still to do. |
| P5 Agents | Done as procedural stand-ins placed by the crowd model, in two scenarios, and no longer only walkers: knots of people standing still, people seated on UH's mapped outdoor seating, wheelchair users, riders, parked bikes, cars, carts, chickens and cats. Rigged and animated people still to do (Rocketbox is MIT and still the plan). |
| P6 Training data | `build-dataset` runs end to end: camera image, class, traversability and depth per frame, with the pose, lighting and class shares in `metadata.jsonl`, split by place. Run on the real UH route. The camera is still `camera.yaml`'s placeholder, so the frames say so. |
| P7 Isaac Sim | Done: `build-isaac` writes a Z-up metre stage with a physics scene, collision and friction per class, semantic labels on every prim, crowds as point instancers, photographed materials, Mānoa's own sun and sky for the date and time, and a camera prim at the rover's height; `build-rover` writes the v5 articulation beside it, and `isaac_scripts/randomize.py` varies hour, cloud, rain, wear and crowd per episode. Running it needs an RTX GPU, which this container has not got. |
| P8 Unity | Done: `build-unity` writes labelled geometry, placements, fallback models and a Dress Map the editor package imports; any free model may dress a placement, and its licence is logged. |

**Realism pass (2026-12-02).** Ground materials are photographed CC0 sets from Poly Haven and ambientCG, retiled to their measured real-world size, with relief and roughness; tree leaves are photographed cut-out cards on species-shaped crowns; every mesh carries vertex normals in both exports, so nothing is flat-shaded. A scanned plant is used only while it still has its own photograph and fits the size the kind of plant has — the Poly Haven files turned out to hold four to six plants each, which were being placed as one and then scaled up. The explorer and the training frames now use the same materials as the Isaac stage — until this pass they did not, and only Isaac had them.

**Buildings pass (2026-12-13).** The whole campus now goes through `build-twin`: UH's own floor-plan sheets are read into masks, the floors are registered on top of each other, fitted onto UH's mapped footprint and the lidar, given storey heights from the lidar, and built in Blender with solid walls, bevelled reveals, real mullions and angle-weighted normals. 259 buildings, 1.87 M faces, 133 of them plan-built. Four defects found and fixed in this pass, each with a test: the lidar nudge could walk a building several metres onto its neighbour (it is now held to the surveyed footprint); a plan could be left 90 degrees off because only the sheet's north arrow was trusted (the footprint's own axis is now swept too, which turned 14 fallbacks into plan-built facades); sheet parts could register on top of one another instead of beside, collapsing a five-wing building into one wing (now detected and placed by footprint); and the eyebrows and fins read off the photographs were built but not tabled, so they rendered in the preview and vanished on the way into the world. `build-explorer` over the real campus then found the next one: a twin building's row carried none of the surveyed facts the page indexes, so both paths now record them through one `mapped_facts`. Three more came out of the audit that followed. A sheet part slid into the footprint on its own took its walls but not its corridors, so the open gallery on eight buildings was cut where the part used to be. Nine of UH's nineteen mapped automatic doors were being dropped on the grounds that lidar massing has no elevation to cut one into, which stopped being true when that path started panelising its walls -- 18 of the 19 are now real openings, and the last one is more than 8 m from any wall that could hold it and says so. And the preview's scenery plane was pinned to the campus origin, so every building more than 200 m from it was being judged over a void.

**Two surveys the project was not reading (2026-12-13).** Both free, neither needing a token.

The City and County of Honolulu publishes every building on Oʻahu as an Esri i3s scene layer with real multipatch roofs, a surveyed `ROOFTYPE`, and a top and base elevation. Esri normally serves these from `tiles.arcgis.com`, which this environment blocks; the same layer is served from `services.arcgis.com`, which it allows. `scenelayer.py` walks the node tree to the nodes over the site and decodes the binary meshes and attributes, with the decoders as pure functions tested against blobs built to the published schema. Over the corridor that is 2725 buildings and 74,808 roof triangles; 93 of our own buildings get a surveyed roof type (Flat 63, Pitched 26, Complex 4).

This matters because roof form is the one thing the sourcing rule leaves stranded: it may not be derived from the year built, the Space Inventory sheets do not draw it, and the lidar only infers it from slope. The survey now moves the bar for calling a roof pitched rather than overriding the lidar, which measured the surface and still decides. Disagreements are counted into `world.json`, not hidden. That counter paid for itself on its first real build, reporting every lookup as a miss because the cache was keyed by building name while the world looks up the slug.

Measured on the join once it worked: of 97 campus buildings in the corridor, 50 agree, 1 differs, 3 are `Complex` (which cannot agree or disagree), 37 have no surveyed type, and 6 carry one that is not about them. The independent heights are the real prize -- 61 buildings matched, median difference 0.03 m and median absolute difference 0.61 m, against the median -2.44 m the footprint attribute gives. And the classification changes only two roofs: Crawford Hall (1938) becomes pitched at a slope share of 0.476, Edmondson Hall (1962) becomes flat at 0.53. The one remaining disagreement is Saunders Hall, where the city says pitched, the lidar measures 0.091 and the lidar wins; that is the design working, not a defect.

Those 6 rejections are a defect the measurement caught. Most of this layer is NGA's 2011 flight, so inside a footprint built since then it holds whatever stood there before, and where the city models only one wing its majority roof type is about that wing. One such record had already flipped a real roof: the Walter Dods RISE Center, opened 2023, was being called pitched on three 2011 parts covering 64 % of its measured height. `usable_roof_type` now makes two provenance checks against the city's own record -- a survey cannot classify a building that did not exist when it was flown (`Source` carries the year: NGA2011), and the city has to have modelled the mass we measured. The first reads `YEAR_BUILT` only to date the source; it never infers a roof from it. Both rejections are recorded with their reason rather than dropped, and the building's own row says why, so nothing downstream reads the city's word as evidence. The six are the IT Center (2014), the RISE Center (2023), Abbott Life Sciences, Gateway House, Spalding Hall and the Warrior Recreation Center annex.

Two things the layer cannot give: it carries no texture sets, so it says nothing about walls, windows or doors; and 561 of the 2725 parts are CyberCity3D geometry, a commercial vendor riding along inside the city's layer. Those are counted and left out by default, as the Maxar imagery is, which costs 59 buildings their only 3D roof. `fetch-roofs --use-restricted` takes them on; that is the owner's call.

HDOT's 2022 survey publishes each painted crossing on the state routes as a polygon rather than a centre line, so it says how wide the paint is and exactly where it sits. 23 fall inside the corridor. A crossing covered by one is `marked` on the survey's own strength, and its paint is drawn at the measured width instead of the assumed 3 m. HDOT's sidewalk layer is registered beside it and honestly contributes nothing: it covers state-route footways only and returns 0 features here.

Run twice over the real campus, with the survey and without, the detection moves 18 crossings from `candidate` -- which the planner refuses -- to `marked`, and one from `supported` to `marked`: the crossings a route may use go from 70 to 88. 19 of the 20 stand on the survey alone, with no OpenStreetMap or Overture line anywhere near them. All 20 get a measured width: 2.73 m to 6.24 m, median 3.24 m, and two of them more than half a metre from the 3 m that used to be assumed -- the widest is a double crossing on Dole Street that was being painted at half its real width. The match is held to 1 m (`surveyed_pad_m`, a named assumption) so that at an intersection a crossing cannot claim the paint of the arm beside it.

Getting that number out took fixing a defect that had nothing to do with either survey: `detect_crossings` grew the whole walkable surface by 5 cm inside its sample loop, so on a campus-sized MultiPolygon `build-walknet` had never finished here -- 23 minutes of CPU without reaching the crossings. The buffer does not depend on the sample. Hoisted out, the command completes in about a minute to the crossings and runs to the end: 6717 nodes, 7777 edges, 40.8 km of network, and all four landmarks in one piece. The first surveyed network the project has ever actually built.

Building it answered a question nobody had been able to ask. Planning route AB on the surveyed network instead of the OpenStreetMap fallback, the rover can drive Holmes Hall to Campus Center (348 m, nothing in the way) but **cannot drive Campus Center to the School of Architecture** the direct way. One 9 m crossing of Campus Rd at (622487, 2355735) is the whole blocker, and it is a `candidate`: nothing marks it, no ramp or curb gap is mapped at either end, and Campus Rd is not a state route so HDOT's survey does not reach it. The nine candidates either side of it are the same. A passable way round does exist -- the two sides are in one passable piece -- but it is 1279 m instead of 198 m, so `blockers` keeps naming the short blocked line.

Nothing in the code should be loosened to make that route appear; the rule is to say why and where, so `world.json`'s route record now carries every blocked stretch with its reason, its kind and the two ends to go and look at, instead of a bare `passable: false`. What would actually unblock it is evidence: walk that crossing and add it to `sites/uh_manoa/crossings.yaml`, which makes it `confirmed`, or find a mapped ramp or curb gap at both ends, which makes it `supported`. Either is the owner's to supply. *Since then (2026-12-22):* the public aerial photograph shows zebra paint at exactly this crossing and at a second one 18 m west, so both are recorded as `marked` (`painted` in `crossings.yaml`) and the direct way is open.

Checked and ruled out in the same pass: Overture's building theme, which has 841 buildings over campus but 2 heights, 14 floor counts, 1 roof shape and zero facade or roof colours or materials; Wikimedia Commons, whose 251 geotagged files near campus hold about a dozen usable building exteriors and matched exactly one building that lacks corridor evidence; and the state's recent aerial imagery, which is all commercial satellite under the same restriction as Vivid_2022. Mapillary needs a token the owner has chosen not to add, and KartaView, Openverse, Geofabrik and the Internet Archive are blocked by this environment's network rules.

**UH map pass (2026-12-13).** UH advertises 89 map layers; the project read 29 of them. It now reads 59 of the 76 leaf layers, and two measurements that were already in the cache are finally used.

The arboretum layer publishes `CANOPY_DIAMETER_M` for 3412 of UH's 3617 trees. `TREE_FIELDS` looked for `canopyarea_m2`, which UH does not have, so no tree ever got a measured crown and every one was sized at `height x 0.3` off the lidar. 1913 of the 2057 trees in the build are now as wide as UH says. The 975 palms had no entry in the crown table at all and were scaled by `radius / 3.0`, which is no palm's frond length: a 15 m coconut hit the clamp with a crown about 2.5x the 1.9 m UH records. Palms now scale by their own frond length, and the prototype lists reach the 21.0 m monkeypod and the 11.2 m paperbark that used to be pinned at 8.5 m and 2.6 m.

The same survey holds 1005 shrubs, ground cover and ferns that were never fetched -- the things at the rover's camera height, where the beds were procedural scatter. They are placed at their mapped positions, in the four shapes the module already draws (ti, fern, grass, bush; 235 of the 416 UH files under "Other" are ti), 541 of them as wide as UH measured. A bed UH has surveyed is no longer also scattered.

The rest of the pass: 2469 permit stalls, car-share bays and moped bays, which take parked cars from 290 to 1300; a `building_tag` role so the 49 housing polygons, 14 PV roofs and 11 LEED ratings annotate buildings the main layer already has instead of redrawing them; a `plant_tag` role for UH's eight cultural and conservation headings, joined on its own specimen id; all 232 points of interest as crowd destinations, which subsume the ten one-feature office layers; the three ahu and the four bicycle repair stands, drawn from UH's own photographs of them; and the seven 'ili 'aina the site covers. Two gaps are now recorded rather than silent: a prop class with no shape is counted under `props_not_modelled` instead of vanishing, and moped bays are counted empty because nothing free models a moped.

Two packaging bugs turned up on the way: `cv2`, imported by eight twin modules, and `requests`, used by `photos.py` alone, were in no extra -- OpenCV had been installed by hand and `requests` was arriving as a dependency of `bpy`. So `pip install -e ".[dev,world-data]"` did not give a working `build-twin` or `fetch-photos`. OpenCV is declared, `photos.py` uses `urllib.request` like the other seven network modules, and a test now walks every import in `src/` against pyproject.

**Sourcing rule (2026-11-16).** Nothing in the corridor is guessed; see [WORLD.md](WORLD.md). Official Honolulu, State and PacIOOS data are now queried, and they showed the lidar heights were 21.8 m off the official height reference, which is corrected.

Two things changed from the plan. OpenStreetMap's Overpass server refused this session, so walkways come from Overture Maps, which republishes the same data. And the lidar turned out to label only ground, so roofs and trees are told apart by how many echoes each laser pulse returned.

---

## 9. Decisions needed from you

1. **Network access.** May the session reach the hosts in §4? Without them, P1 and P2 still work, but walkways, UH layers and photos wait.
2. **First pass: Routes A and B, or the whole campus?** Recommended: the route corridor in detail, the rest as gray boxes.
3. **GPU.** Do you have an NVIDIA RTX GPU for Isaac Sim (P6)? This is still open from SCOPE.md §9.
4. **Are you on campus now?** If yes, a dozen photos of the three route buildings would improve P3 more than anything else.

---

## Sources

- [2022–2023 NOAA USGS Lidar: Hawaii (incl. Oʻahu)](https://www.fisheries.noaa.gov/inport/item/75941)
- [USGS 3DEP lidar on AWS](https://registry.opendata.aws/usgs-lidar/)
- [State of Hawaiʻi building rooftops with height](https://geodata.hawaii.gov/arcgis/rest/services/Climate/MapServer/39/iteminfo)
- [OSM wiki: Honolulu building import](https://wiki.openstreetmap.org/wiki/Honolulu,_Hawaii_Building_Import)
- [Google Map Tiles API policies](https://developers.google.com/maps/documentation/tile/policies)
- [UH Mānoa Campus Environments](https://manoa.hawaii.edu/campus-environments) · [Campus Heritage Report](https://historichawaii.org/2021/12/16/university-of-hawaii-at-manoa-campus-heritage-report)
- [CityGenAgent: procedural 3D city generation (arXiv 2602.05362)](https://arxiv.org/abs/2602.05362)
- [TRELLIS.2](https://microsoft.github.io/TRELLIS.2)
- [Microsoft Rocketbox avatars](https://github.com/microsoft/Microsoft-Rocketbox) · [paper](https://www.frontiersin.org/journals/virtual-reality/articles/10.3389/frvir.2020.561558/pdf)
- [Mixamo additional terms (AI/ML restriction)](https://wwwimages2.adobe.com/content/dam/cc/en/legal/servicetou/Mixamo-Addl-Terms-en_US-20210623.pdf) · [Mixamo licensing FAQ](https://community.adobe.com/questions-696/mixamo-faq-licensing-royalties-ownership-eula-and-tos-589400)
- [Isaac Sim people simulation (5.1)](https://docs.isaacsim.omniverse.nvidia.com/5.1.0/action_and_event_data_generation/ext_replicator-agent/ext_omni_anim_people.html) · [Isaac Sim 6.0 migration guide](https://docs.isaacsim.omniverse.nvidia.com/latest/migration_guides/isaac_sim_6_0/ext_isaacsim_replicator_agent_migration_guide.html)
