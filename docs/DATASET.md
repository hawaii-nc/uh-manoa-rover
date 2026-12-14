# Training dataset

`campus-rover build-dataset` draws images from the 3D campus and writes the labels a segmentation
model and a planner need. It is the first thing to run once the rover's camera is known.

Poses come from **every passable edge of the surveyed walkway network** -- the ground a rover can
actually drive, 40.8 km of it at UH, looked down in both directions. `--coverage route` gives the old
behaviour, one planned route, which at UH is 546 m: a corridor, not a campus. `--one-way` faces one
way along each walkway instead of both.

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

`sites/uh_manoa/camera.yaml` holds the rover's camera: height, tilt, horizontal field of view, resolution,
the errors a real rover makes (heading, sideways position, body rocking), and under `lens:` the optics and
the sensor. **Every value in it is a placeholder**; set the real ones and `placeholder: false` (on the camera
and on the lens, separately), then build again. A dataset made with either still a placeholder says so in
its README.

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

## What a frame is

| File | Content |
|---|---|
| `_rgb.jpg` | the camera image: random hour (7:30, 9:20, noon, 3:30, 5:45), clear or overcast, wet or dry pavement, exposure, people or not, through the lens and the sensor above |
| `_sem.png` | class id per pixel, `classes.json` has the names; 0 is sky |
| `_trav.png` | 0 blocked, 1 conditional, 2 traversable, 3 people and vehicles, 255 sky; the table in `traversal.py` |
| `_depth.png` | 16-bit millimetres along the camera axis; 65535 means farther than 65 m |

`metadata.jsonl` adds the pose, lighting, class shares, and where the route runs relative to the camera
(heading error, sideways offset), for a planner that follows the segmentation.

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
among other things it checks.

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
