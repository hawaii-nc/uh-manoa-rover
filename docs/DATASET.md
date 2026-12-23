# Training dataset

`campus-rover build-dataset` draws images from the 3D campus and writes the labels a segmentation
model and a planner need. It is the first thing to run once the rover's camera is known.

Poses come from **the routes the owner drew for the rover** (`sites/uh_manoa/routes.yaml`: red, blue,
yellow and the dashed ways round, about 2 km, all on surveyed walkway). `--coverage network` takes
every passable edge of the walkway network instead, 40.8 km at UH, looked down in both directions
(`--one-way` for one): the choice for a model that has to work off its routes too. A site with no
drawn routes uses the network.

```bash
pip install -e ".[world,dataset]"          # playwright drives the browser
campus-rover fetch-assets --site uh_manoa && campus-rover fetch-pbr --site uh_manoa
campus-rover build-explorer --site uh_manoa --out out/explorer --scenario class_change
campus-rover build-dataset --site uh_manoa --explorer out/explorer --out out/dataset --frames 400
```

Run `fetch-assets` and `fetch-pbr` first: the explorer the frames are drawn from then carries the
same photographed ground materials, leaf cards and CC0 models as the Isaac Sim stage, so a model
trained here meets the same surfaces there. Without them the build still works, on flat tinted
tiles, and the frames look it.

On a PC with an NVIDIA card Chromium uses the GPU and a frame takes about a second; on a CPU-only
machine it takes about ten.

`playwright install chromium` downloads the browser. On a machine that already has one — a container
image, a CI runner — point at it instead and skip the download:

```bash
CAMPUS_ROVER_CHROMIUM=/path/to/chromium campus-rover build-dataset ...
```

## The camera

`sites/uh_manoa/camera.yaml` holds the rover's cameras: the image's field of view and resolution, and
the errors a real rover makes (heading, sideways position, body rocking). Under `rig` it lists every
camera on the rover, where it sits (forward and left of the rover's middle, height) and where it looks
(yaw, tilt).

For rover v6.1 the rig is its four RealSense D435i (`hardware/rover_v6`): front, the two front corners
aimed 70° out at the sides, and rear, all 0.45 m up and 8° down. The numbers come from the CAD
(`cameras` in `hardware/rover_v6/checks.json`); `tests/test_rig.py` fails if the two drift apart.
They are the design, not measurements of a built rover. The image is the D435i's colour stream
(69 x 42°, 640 x 360); the depth labels are depth aligned to it. The jitters are guesses.

With a rig, every pose is drawn from each camera: frame `<n>_<camera>`, and
`metadata.jsonl` says which camera. The rover's position and heading error, and its rock, are shared
by all its cameras. A camera file without `rig` draws one camera in the middle of the rover, as
before; one with `placeholder: true` makes the dataset say so in its README.

Under `lens:` it holds the optics and the sensor. **The lens values are still placeholders**: they are
the earlier stand-in for a cheap wide-angle module, not the D435i's colour lens. Each D435i carries its own
factory calibration, which `rs-enumerate-devices -c` prints; put those numbers in and `placeholder: false`
on the lens, then build again. The camera and the lens are marked separately, and a dataset made with
either still a placeholder says so in its README.

The frames are not a pinhole. Each one goes through:

| | What | Measured by |
|---|---|---|
| `k1`, `k2` | radial distortion, the OpenCV Brown-Conrady model. Written into every frame's intrinsics under the usual names, so `cv2.undistort(img, K, [k1, k2, 0, 0, 0])` undoes exactly what the build did | a chequerboard and `cv2.calibrateCamera` |
| `vignette` | corner falloff, as the share of the `cos**4` off-axis law left uncorrected. At 90 deg the raw law takes 85 % of the light out of the corner, which is why real modules correct most of it | a flat grey wall, evenly lit |
| `chroma_px` | lateral chromatic aberration: red-to-blue separation at the image corner. The three channels are warped separately | the same chequerboard, per channel |
| `read_noise`, `shot_noise` | sensor grain, with a floor that ignores the signal and a part that grows as its square root, so a shadow comes out relatively grainier than a highlight | the lens cap on, then a grey card at several exposures |

A barrel-distorted corner is fed by a ray that falls outside the pinhole frame, so every pass is drawn on a
sensor 1.28x wider (820x616 for a 640x480 frame) at the same focal length and warped down. The colour pass is
warped before it is shrunk, so the corners do not alias; the label and depth passes are warped nearest, because
the mean of class 3 and class 9 is not a class and the mean of 1.2 m and 40 m is a depth at neither the railing
nor the wall behind it. All four passes share one sensor size, so the labels are framed exactly as the image
they label.

## What the rig sees: `sim-rig`

```bash
campus-rover build-explorer --site uh_manoa --out out/explorer --scenario class_change --max-file-mb 64
python hardware/rover_v6/cad/coverage_v6.py --rig 30 > out/rig_30.yaml       # optional: another aim
campus-rover sim-rig --site uh_manoa --explorer out/explorer --out out/rig_sim \
    --camera out/rig_30.yaml --camera sites/uh_manoa/camera.yaml --spacing 4
```

The rover is driven along the route, a stop every `--spacing` m, and each camera draws its depth image
as a D435i would (87° wide, 848 x 480 halved to 424 x 240, depth from 0.18 m to `--far`, 6 m). At each
stop it counts:

- **people within `--radius` (4 m)**, from the scenario: a person is seen by a camera when a point on
  them (knee, waist or shoulder height) is in its depth image with nothing nearer in front of it.
  Counted by where they are round the rover: ahead (0–30°), front corner (30–75°), side (75–105°),
  rear corner (105–150°), behind;
- **which directions round the rover** (5° steps) a depth image reaches at all, within 1.5 m and
  within the radius, between the ground and 2 m up.

Several camera files run over the same stops (cameras they share are drawn once). Out come
`sim.json` (settings, each rig, results), `stops.jsonl` (every stop and every person), `sim.png` (the
people round the rover, seen or missed, for each rig) and `views/` (every camera's picture at a few
stops). `--stops 20,45` runs only those stops (their numbers in an earlier run's `stops.jsonl`, same
`--spacing`) and saves every camera's picture at each. Stops where someone stands within 0.8 m of the
rover's middle are skipped: the rover would be standing in them. The rover's own body is not drawn; `hardware/rover_v6/checks.json` (`camera_views`)
shows it blocks none of the four views.

For rover v6.1 the run above, corners at 30° against 70°, is written up in
`hardware/rover_v6/REVIEW.md` (at the top): with the corners at 70° someone within 4 m was in view
76 % of the time, against 47 %.

What it does not model: the D435i's depth noise and holes (dark, shiny or sunlit surfaces, which it
reads poorly), its IR projector, motion blur, and people moving. "Seen" means in view with a clear line,
not detected by a model.

## What a frame is

| File | Content |
|---|---|
| `_rgb.jpg` | the camera image: random hour (7:30, 9:20, noon, 3:30, 5:45), clear or overcast, wet or dry pavement, exposure, people or not, its own moment of the moving campus (`clock_s`), through the lens and the sensor above |
| `_sem.png` | class id per pixel, `classes.json` has the names; 0 is sky |
| `_trav.png` | 0 blocked, 1 conditional, 2 traversable, 3 people and vehicles, 4 overhead, 255 sky; the table in `traversal.py`, **and its slope rule** |
| `_depth.png` | 16-bit millimetres along the camera axis; 65535 means farther than 65 m |

`metadata.jsonl` adds the pose, lighting, class shares, and where the route runs relative to the camera
(heading error, sideways offset), for a planner that follows the segmentation.

### The grade is part of the label

A class table alone calls every walkway traversable, however steep. The rover's own planner
does not: `build_traversability` drops a surface past 8.3 % (the ADA ramp limit) to
conditional and past 15 % to blocked. On the real UH grid that is **14.6 % of walkway and ramp
area** — 5,804 m² dropped to conditional and 3,828 m² to blocked out of 65,979 m² — plus
another 18,582 m² of grass, road and gravel the grade blocks outright. A label that ignored
the grade would teach a rover to drive up ground its own planner refuses, on about a tenth of
the campus.

So `_trav.png` takes the grade off the surface's own normal, in the shader, for the ten
classes the rover actually stands on (`walkway`, `ramp`, `road`, `grass`, `gravel`, `dirt`,
`stepstone`, `rock`, `sports_court`, `road_marking`). Nothing else is graded: a gate is
conditional and vertical, and reading its face as a grade would call every gate blocked.
`classes.json` records which classes are graded (`sem_graded`) and the thresholds used
(`slope_rule`), and `check-dataset` enforces the invariant in both directions — a graded
surface may read *below* its class level, nothing may ever read above it, and nothing that is
not a surface may move at all. `_sem.png` is unaffected: a steep walkway is still a walkway.

### The camera is never put inside a building

UH's own land-cover survey draws walkway through 63 of the 153 footprints in the corridor,
5,754 m of it. Where a photograph says `corridors: open` that is the explanation and the
camera belongs there -- a breezeway is a real place the rover drives through. Where nothing
says so, the model walls the building in, and a pose inside it puts the camera inside the
geometry. Because a wall is drawn one-sided, the render then looks *out through walls that
are not there*: a picture of a place that does not exist, with depth and label passes that
agree with it perfectly, so no internal check can catch it. Measured on a 539-frame set
before this: 49 frames, 9 %, stood inside a building drawn solid, with 31 % of their pixels
building against 10 % elsewhere.

`build-explorer` now marks each network edge that runs under such a building -- inside the
footprint *and* with a roof over it in the lidar, because a footprint drawn wider than its
building leaves open pavement that the massing and the traversability raster both already
treat as drivable -- and `build-dataset` skips those poses and says how many.

### A tree is a trunk and a crown, and the rover meets them differently

The rover goes round a trunk and drives under a crown. Both used to be class `tree` and both
were `blocked`, which nothing else in the project agreed with: `physics.PART_RULES` collides
with the bark and not the leaves, and the planner's raster blocks the trunk disc and leaves
the ground under the crown traversable. Only the camera label called a canopy impassable —
and `tree` is **14.4 % of all pixels** on this campus, 91 % of them more than 1.2 m off the
ground and 72 % more than 5 m up. A model trained on that learns that the leafy mass ahead
of it is a wall, which on a campus like Mānoa means refusing most of the walkways.

So the crown is its own class, `canopy`, with its own level, `overhead` (code **4**): not on
the rover's way and not in it. The split is exact rather than a threshold on the image,
because the crown is placed on the trunk top and UH measured both — of its 3,626 trees,
96.6 % have their crown base at or above 1.1 m (the rover's 0.7 m camera mast plus margin),
median 4.59 m. The other 123 are saplings and low shrubs whose crown the rover really would
hit: those stay `tree` and stay blocked. A scanned CC0 tree model is one mesh whose trunk and
leaves cannot be told apart, so it stays `tree` as well; `world.json` counts all three cases
under `tree_crown_reach`.

If a consumer wants the old behaviour, read code 4 as blocked. Nothing else moved.

## Splits are by place

A **place** is an 80 m square of ground (`--place-m`). Whole places go to train, validation or test
(70 / 15 / 15), so a test score measures transfer to ground the model has not seen.

Two things that sound like details and are not:

- A place is a square of **ground**, not a stretch of route. Route AB passes Campus Center twice, so by
  distance travelled two of its places were 350 m apart along the route and **2.9 m apart on the
  ground**. Holding one out held out nothing.
- Squares touch. Measured on route AB, the nearest train/test pair stood **3.0 m** apart -- one sample
  spacing, the same wall and the same doorway in both frames. A held-out frame within `--guard` (12 m)
  of a frame in another split is now dropped, which moved that pair to 13.6 m and cost 7 % of the
  poses, none of them training ones. `--guard 0` turns it off.

`campus-rover check-dataset --dir out/dataset` reports a split that ends up drawn from a single place,
among other things it checks. It is worth running: drawing 200 frames along route AB gave **one place
each** to validation and test, which is a score on one stretch of pavement. Over the drivable network
600 frames keep 539 after the guard band and spread them over **57 places** -- train 423 frames over
40, validation 46 over 7, test 70 over 10.

## Drawing it faster, and what a seed reproduces

The renderer here is software (SwiftShader: this container has no GPU), and it uses **one core
per browser** -- measured, one Chromium pinned a single core at 100 % while the other three sat
idle. `build-dataset` therefore runs several browsers at once over interleaved frames, by
default as many as the cores and free memory allow (about 1.8 GB a browser for the 250 MB UH
explorer). On 16 frames of the real campus: **195 s with one browser, 75 s with four**. The
gain grows with the frame count, because each browser pays the page load once. `--workers N`
overrides it.

Every frame's random draws -- weather, time of day, pose jitter, sensor grain -- come from
`(seed, frame number)`, not from one stream shared by the run, so a set drawn by four browsers
is the same set as one browser draws. What that does and does not guarantee, measured:

- The **label passes and the metadata are bit-identical** across worker counts and across runs.
- The **colour pass is not**, and never was: two separate browser processes drawing one
  identical frame differ by a mean of 0.36/255, worst pixel 62, concentrated in the band where
  trees and glass are. That is the software renderer's transparency blend order, and the same
  difference shows up between two single-worker runs. It is below JPEG quantisation and does
  not move the labels, but a bit-exact colour reproduction is not something this renderer
  offers.

## Checking a built set

```bash
campus-rover check-dataset --dir out/dataset          # exits 1 when something does not hold together
```

A dataset fails quietly: if the colour pass and the label passes are framed a pixel apart, or a class
the page drew is missing from the table, nothing crashes and nothing looks wrong. `check-dataset` reads
the files and checks them against each other -- frames against metadata rows, a place against its
split, the four passes against each other in size, every class id against `classes.json`, `trav`
against `sem` put through the level table pixel for pixel, sky in `sem` against the depth pass, each
row's class shares against the file it describes -- and counts the weather the set was drawn in, so a
set with one lighting condition says so before anyone trains on it. `--sample N` checks N frames
spread across the set, both ends included, instead of all of them.

### The labels against the planner's own raster

The checks above are internal: they prove the four passes agree with each other and with
`classes.json`. They cannot catch the two halves of the project disagreeing about the same patch of
ground -- the camera saying "open walkway" where `traversability.npz` says "building". That is the
error that matters, because a model trained on one is deployed against the other.

```bash
campus-rover check-dataset --dir out/dataset --against sites/uh_manoa/cache/traversability.npz
```

Every pixel that has a depth is unprojected with its own frame's pose and intrinsics, the points
within 25 cm of the ground and 25 m of the camera are looked up in the raster, and the report gives
the share that agree plus the worst disagreeing pairs, each marked `!`. It is a measurement, not a
check that can pass: the two are built from the same survey but not by the same code, and the gap is
the thing to shrink. The first run read 82.5 % agreement over 5.3 M ground pixels and named two
causes -- the label pass ignoring the slope rule (6.6 %) and building footprints stamped over
surveyed walkway (20.2 % once the set covered the whole network). Both are fixed above; re-run it
after any change to either side.

Each `!` row carries three readings, and all three are needed to act on one:

- **on** -- the land cover the raster holds under the disagreement. "on walkway 98 %" says the
  planner is grading a path, not a kerb.
- **drew** -- what the camera's own class pass drew there. "the raster has a building, the camera
  drew walkway" is a footprint over a surveyed path; "the camera drew a building slab" is the same
  ground called by two names, which is a different fix.
- **on a cell edge** -- the share whose raster cell touches a cell the camera's own answer would
  have been right about. The raster is a grid of square cells: one holding a 0.2 m kerb is blocked
  for the planner and mostly pavement in the picture, and a pixel a few centimetres over the line
  is the grid rather than the two models differing. Blank where the camera's answer is not one a
  cell can give -- a person is `dynamic` and no cell is, so there is no edge of one to be near.
- **surveyed walkway inside a footprint** -- the share sitting on a cell a building footprint
  would have blocked and the evidence handed back: the lidar finds nothing standing there, or the
  building's photograph says its ground floor is open. The raster hands back every cell UH
  surveyed as walking surface under the footprint, which is the survey; the 3D world opens a
  photographed-open ground floor only one structural bay in from the walls a photograph read,
  which is a named assumption (`docs/WORLD.md`). So a wall drawn where the raster has walkway is
  usually that assumption, and this says how much of the row it is.
- **where a thin barrier clips the cell** -- the share sitting on a cell the raster blocks because
  a barrier narrower than the cell crosses it. The rover cannot cross a 15 cm kerb, so the cell is
  blocked; four fifths of that cell is the pavement the kerb crosses, so the camera draws pavement.
  Neither answer is wrong, and the grid names the cells (`clipped`) instead of leaving the row to
  be argued about.

A row that is nearly all edge is resolution. On the 180-frame set that measured 89.2 % agreement,
against a 0.5 m raster, every remaining row read 71-93 % on a cell edge, and the thin classes were
the reason: UH surveys a kerb at 0.15 m across and a wall at 0.28 m, and at 0.5 m the grid stamped
2.06x the area it surveyed as a thin barrier. `build-traversal` builds at 0.25 m now, and draws
those classes on every cell their outline crosses rather than every cell they fill -- a 0.15 m
ribbon covers some cell centres and misses others, and 354 of UH's 2,867 surveyed barrier pieces
used to come out broken into several, which is a gap a route can be planned through (see
`docs/WORLD.md`). Drawn by the outline, all 2,359 come out whole, for 1.82x the surveyed area
instead of 1.64x. Agreement over the same 180 frames went 89.8 % -> 92.2 % (0.25 m) -> **92.4 %**
(unbroken), and the row that matters most -- raster traversable, camera blocked -- 2.9 % -> 2.6 %
-> 2.1 %. That row is now fully accounted for: 54 % of it is a cell edge, 37 % is surveyed walkway
under a ground floor photographed open, where the world draws a wall one bay in and the raster
hands the walkway back, and the camera drew a curb over 28 % of it. Nothing in it is unexplained.

## What to trust

- Labels are exact for the **model**. The model has known doubts, all listed in the explorer: the crossing of
  Campus Rd or Farrington Rd that no map shows, grey buildings with no photo-backed look, paving extents read
  from photos, and sculpture sizes estimated from photos. Do not train the planner to trust a crossing nobody
  has checked.
- The 8.3 % slope limit is the ADA ramp figure, not your rover's.
- Images are rendered, not photographed. Measure the gap against real footage before relying on a model
  trained only on this.
- Still not simulated: rolling shutter, motion blur, rain on the lens, auto-exposure lag. Lens distortion,
  vignetting, colour fringing and signal-dependent noise are simulated, but from placeholder coefficients:
  the shapes are right and the numbers are not yet the rover's.

## Reading it

```python
from campus_rover.dataset import frame_ids, load_frame

for fid in frame_ids("out/dataset", "train"):
    f = load_frame("out/dataset", fid)       # f["rgb"], f["sem"], f["trav"], f["depth_m"], f["meta"]
```

`depth_m` is in meters with NaN beyond 65 m. Wrap this in a PyTorch or TensorFlow dataset as you like; the
files are plain PNG and JPEG.
