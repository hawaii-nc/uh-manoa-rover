# Downtown Honolulu hero renders

Presentation pictures of the Campus Rover moving through a crowd on **Fort Street Mall, downtown
Honolulu** (not the UH campus). Built in Blender (`bpy`), rendered with Cycles at golden hour.

## Folder map

| Folder | What | In git |
|---|---|---|
| `scripts/` | everything that builds the pictures (see below) | yes |
| `data/` | `buildings.json`, `segments.json`: Overture Maps data for the area | yes (small) |
| `rover/` | `rover_v44.gltf` (export of your Onshape *Campus Rover v4.4* mated assembly), `rover_raw.blend` | no |
| `people/` | 12 Microsoft Rocketbox avatars (MIT), `tex1k/` 1K textures, `posed/` 96 posed copies | no |
| `assets/` | Poly Haven CC0: sunset HDRI, asphalt and paving textures | no |
| `renders/final/` | the finished pictures (graded) | your call |
| `renders/raw/` | straight Cycles output + `D_rovereye_boxes.json` | no |
| `scene_notes.json` | which building heights are stand-ins | yes |

## Rebuild

```bash
pip install bpy shapely pyproj numpy pillow pyarrow networkx pyyaml
PYTHONPATH=../../src python scripts/fetch_map.py        # Overture buildings + streets
python scripts/prep_rover.py -- "$PWD"                  # rover_v44.gltf -> rover/rover_raw.blend
python scripts/shrink_textures.py && scripts/pose_all.sh   # needs a Rocketbox checkout, see below
python scripts/hero.py -- --res 1920x1080 --samples 140 --out renders/raw
python scripts/grade.py renders/raw renders/final
```

`pose_all.sh` reads `ROCKETBOX` (default `/home/user/microsoft/microsoft-rocketbox`). Only
`Assets/Avatars/Adults/*/Export/*.fbx`, their `Textures/` and about a dozen `Assets/Animations`
files are used (sparse checkout). Add `--shots A,B` to render only some shots.

## The shots

| File | Idea |
|---|---|
| `A_rear34` | low three-quarter view from behind, sun at the camera's back, crowd ahead |
| `B_front34` | low front three-quarter, people blurred behind, camera pod visible |
| `C_side` | side profile, people crossing behind |
| `D_rovereye` / `_perception` | what the rover's stereo pod sees; the second has person-detection boxes (ray-checked) |
| `E_aerial` | high angle, planned path and clearance ring drawn on the pavement |

## What is real and what is not

* **Real data:** street and walkway layout (Overture transportation), building footprints and
  heights where Overture has one (68 of 120 footprints), building names. Rover geometry is your
  own Onshape model; the printed body and frame are as exported.
* **Stand-ins, not surveyed:** the other 52 building heights (12-38 m, seeded random, listed in
  `scene_notes.json`), building colours, window and shop-front layout, street trees, lamp posts,
  the exact crowd (positions are random on the mall, seeded). Nothing here is a claim about the
  real street furniture. The pavement is also not mapped: curb height and the mall width are
  set by the script.
* **Rover:** exported from the v4.4 assembly. The v5 drive parts (RobStride actuators, grid
  tiles) live in `campus_rover_v5_1_parts` and are not in this picture; the outside shell is the
  same in v5.
* **Sun:** bearing 232 degrees, 11 degrees up (Honolulu sunset in December is near 245 degrees;
  232 runs along the mall). Not a particular day.

## Sources and licences

| What | Source | Licence |
|---|---|---|
| Buildings, streets | Overture Maps (release current at fetch time) | ODbL; credit Overture Maps Foundation, see overturemaps.org/attribution |
| People and animations | github.com/microsoft/Microsoft-Rocketbox | MIT |
| Sky, textures | polyhaven.com (belfast_sunset_puresky, asphalt_02, concrete_pavement_02) | CC0 |
| Rover | your Onshape document *Campus Rover v4.4* | yours |
