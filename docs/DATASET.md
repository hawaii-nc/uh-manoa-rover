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

`sites/uh_manoa/camera.yaml` holds the rover's camera: height, tilt, horizontal field of view, resolution,
and the errors a real rover makes (heading, sideways position, body rocking). **The values in it are
placeholders**; set the real ones and `placeholder: false`, then build again. A dataset made with a
placeholder camera says so in its README.

The images are always the camera's fixed *view* (640×360, 64° here), not the raw lens: on the
rover each D435i's colour camera (`profile: d435i`) is remapped into that view, so a model trained
on this dataset runs unchanged when the camera is swapped (`docs/AUTONOMY.md`). `build-dataset`
refuses a view wider than the lens can fill.

The rover has four cameras (`cameras:` in `camera.yaml`: front, back, left, right). Frames are
taken from each in turn, from that camera's own place and heading, and `metadata.jsonl` says which
(`camera`). A mono profile (the T265, kept in the library) writes the `_rgb.jpg` images in gray
(three equal channels) to match what such a camera sees.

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

## Real frames in the same layout

`campus-rover label-frames` (`autolabel.py`) writes the rover's own recorded frames in this layout:
`frames/<id>_rgb.jpg`, `_trav.png` and `_depth.png` (65535 where the camera had no depth), with
`metadata.jsonl` (`"source": "real"`, the place and split of each frame) and `splits.json`. They have no
`_sem.png`: `load_frame` gives `sem` as None. Their labels are made from depth, where the rover drove and
the map, not drawn, and 255 marks pixels nobody knows (`docs/TRAINING.md`, step 3b).
`dataset.labelled_frames(root, split)` lists the frames of a split that have a `_trav.png`, from either
kind of folder; `train-seg` and `eval-seg` read both through it.
