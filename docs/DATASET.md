# Training dataset

`campus-rover build-dataset` draws images from the 3D campus along the route and writes the labels a
segmentation model and a planner need. It is the first thing to run once the rover's camera is known.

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

With a rig, every position along the route is drawn from each camera: frame `<n>_<camera>`, and
`metadata.jsonl` says which camera. The rover's position and heading error, and its rock, are shared
by all its cameras. A camera file without `rig` draws one camera in the middle of the rover, as
before; one with `placeholder: true` makes the dataset say so in its README.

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
| `_rgb.jpg` | the camera image: random hour (7:30, 9:20, noon, 3:30, 5:45), wet or dry pavement, exposure, people or not, sensor noise |
| `_sem.png` | class id per pixel, `classes.json` has the names; 0 is sky |
| `_trav.png` | 0 blocked, 1 conditional, 2 traversable, 3 people and vehicles, 255 sky; the table in `traversal.py` |
| `_depth.png` | 16-bit millimetres along the camera axis; 65535 means farther than 65 m |

`metadata.jsonl` adds the pose, lighting, class shares, and where the route runs relative to the camera
(heading error, sideways offset), for a planner that follows the segmentation.

## Splits are by place

The route is cut into 80 m places. Whole places go to train, validation or test (70 / 15 / 15), so a test score
measures transfer to ground the model has not seen. Frames near a place boundary look alike across the
boundary; for a stricter test leave a place or two unused between them.

## What to trust

- Labels are exact for the **model**. The model has known doubts, all listed in the explorer: the crossing of
  Campus Rd or Farrington Rd that no map shows, grey buildings with no photo-backed look, paving extents read
  from photos, and sculpture sizes estimated from photos. Do not train the planner to trust a crossing nobody
  has checked.
- The 8.3 % slope limit is the ADA ramp figure, not your rover's.
- Images are rendered, not photographed. Measure the gap against real footage before relying on a model
  trained only on this.
- Not simulated yet: lens distortion, rolling shutter, motion blur, rain on the lens. They belong in the camera
  settings once the real camera is known.

## Reading it

```python
from campus_rover.dataset import frame_ids, load_frame

for fid in frame_ids("out/dataset", "train"):
    f = load_frame("out/dataset", fid)       # f["rgb"], f["sem"], f["trav"], f["depth_m"], f["meta"]
```

`depth_m` is in meters with NaN beyond 65 m. Wrap this in a PyTorch or TensorFlow dataset as you like; the
files are plain PNG and JPEG.
