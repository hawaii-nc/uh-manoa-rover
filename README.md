# UH Mānoa Rover

A camera-only autonomous rover that learns to navigate the University of Hawaiʻi at Mānoa campus. It is trained in NVIDIA Isaac Sim on a reconstructed digital twin of the campus.

- **[docs/SCOPE.md](docs/SCOPE.md):** full project scope (phases, mainland proof of concept, data plan, risks)
- **[docs/LIBRARIES.md](docs/LIBRARIES.md):** open-source libraries for each pipeline stage
- **[docs/SIM_READINESS.md](docs/SIM_READINESS.md):** what the 3D world still needs before a rover can train and drive on it, measured; items 1–4 (walkway network, traversability, terrain, collision) are built
- **[docs/AUTONOMY.md](docs/AUTONOMY.md):** the rover's onboard software: detecting people and objects on the Jetson Orin Nano, the reliable-arrival route choice, steering, safety limits and the Jetson-Pi link
- **[docs/WORLD.md](docs/WORLD.md):** the 3D training world: what is in it, how to build it, what is not right yet
- **[docs/CAMPUS_3D_PLAN.md](docs/CAMPUS_3D_PLAN.md):** research and plan behind the 3D world
- **[docs/UH_MAP_MODEL.md](docs/UH_MAP_MODEL.md):** turning the UH campus map into the planning model and an Isaac Sim (USD) scene

## The short version

1. **Data**: build a 3D campus from open lidar, GIS, OSM, and Mapillary now; upgrade it with phone footage later.
2. **Reconstruct**: build a clean 3D Gaussian-splat and mesh twin with people, cars, and animals removed.
3. **Simulate**: load the twin into Isaac Sim and add pedestrians, bikes, carts, cars, and the campus chickens and cats.
4. **Learn**: train camera-only perception, prediction, and crowd-aware navigation.
5. **Transfer**: move from sim to a real rover, starting on one short route and then expanding across campus.

## New: the 3D training world

`campus-rover build-world` builds a labelled 3D world of the route corridor (Holmes Hall → Campus Center → Architecture) from open data: lidar terrain and roof shapes, UH's campus map, official Honolulu and State data, a photo-based style sheet for each of the 95 campus buildings, 2,057 surveyed trees, and people, bikes and cars placed by the crowd model. It exports USD for Isaac Sim and a browser viewer, and `campus-rover build-explorer` makes a page where you can walk the map as a person or the rover and mark what looks wrong. See **[docs/WORLD.md](docs/WORLD.md)**.

| From above | Rover camera, as labels |
|---|---|
| ![aerial](docs/img/world_aerial.jpg) | ![labels](docs/img/world_labels.jpg) |

## What works today: the crowd-aware route planner

The planner picks a route by time of day. It takes a longer, calmer path when a class change floods the main walkway, and never uses stairs, closed (construction) paths, or slopes steeper than an ADA ramp.

| Mon 09:00, mid-class: takes the mall | Mon 09:20, class change: detours south |
|---|---|
| ![quiet](docs/img/route_a_quiet.png) | ![class change](docs/img/route_a_class_change.png) |

Each walkway's cost combines distance, expected crowd **at the moment the rover reaches it**, how hard the segment is to read, and slope. Expected crowd comes from the class schedule (surges after classes end and before they start) plus all-day zone baselines such as a lunch rush. The rover also slows down in crowds, so a detour can even arrive sooner.

### Quickstart

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

campus-rover sites
campus-rover plan  --site demo_campus --route A  --time "Mon 09:20" --plot out/a.png
campus-rover sweep --site demo_campus --route A  --day Mon --start 08:00 --end 12:00 --step 10
campus-rover plan  --site demo_campus --route AB --time "Tue 12:05"   # lunch rush on route B

pytest -q && ruff check .
```

Example output:

```
demo_campus · route A: Engineering -> Student Center
depart Mon 09:20 · class-change surge 57%

segment                    length  crowd/100m
east_path                    100m        12.6
South path                   330m         8.9
South ramp                   121m         3.5
South path                    89m         4.3

total 641 m · 11.6 min · arrive Mon 09:32 · ~38 people passed

- Avoids Central Mall: about 21 people/100 m expected at Mon 09:25.
- Detour: +132 m and 1.3 min faster, since the rover slows down in crowds, vs. the shortest passable path.
- Crowd exposure: 38 vs. 84 people passed (54% fewer).
```

### UH Mānoa

`sites/uh_manoa/` already defines Route A (Holmes Hall → Campus Center), Route B (Campus Center → Architecture), the Hamilton Library construction closure, and the MWF/TR class blocks. The walkway graph comes from OpenStreetMap:

```bash
pip install -e ".[osm]"
campus-rover import-osm --site uh_manoa     # needs network access to overpass-api.de
campus-rover plan --site uh_manoa --route AB --time "Mon 09:20" --plot out/uh.png
```

After the first import:
- Check that the landmark names matched (the importer warns if one didn't).
- Tag McCarthy Mall and other busy walkways with a `zone`.
- Replace the placeholder `people_per_change` numbers with estimates from the class schedule.

## Campus map model and Isaac Sim scene

Map layers (buildings, construction, trees, benches, call boxes, entrances, eateries, bus stops, survey benchmarks...) become one georeferenced model. The model closes walkways under construction and adds crowd sources for the planner. It also exports an **OpenUSD scene for Isaac Sim**, with collision and semantic labels.

```bash
pip install -e ".[dev]"
campus-rover build-model --site demo_campus --usd out/demo.usda --plot out/model.png
```

| Map model | USD scene (read back) |
|---|---|
| ![model](docs/img/demo_map_model.png) | ![usd](docs/img/demo_usd_preview.png) |

For UH, the layer list from map.hawaii.edu/manoa is already mapped in `sites/uh_manoa/layers.yaml`. See **[docs/UH_MAP_MODEL.md](docs/UH_MAP_MODEL.md)** for how to find the layer URLs and download them.

### Adding a site

Copy `sites/demo_campus/` and edit these files:
- `site.yaml`: landmarks, routes, closures, crowd sources, and planner weights.
- `schedule.yaml`: class time blocks.
- `graph.yaml`: the walkway graph. Draw it by hand, or import it with `import-osm`.
- `layers.yaml` (optional): campus map layers and their roles.

All code is site-agnostic, so the mainland proxy campus and UH run the same pipeline.
