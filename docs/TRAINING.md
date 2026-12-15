# Training the rover's vision, cheaply

How to train what the rover sees with on one RTX GPU (the owner's), spending as little computing
and as little hand labelling as possible. Researched December 2026. The order matters: each step
is only worth doing if the one before it says so.

## What needs training, and what does not

| Job | What does it now | Train? |
|---|---|---|
| Distance to everything near | each D435i's own depth chip | **no**: it is measured, not learned |
| Curbs, walls, bins, anything that sticks up | the depth points in the local grid (`LocalGrid.mark_points`) | **no** |
| People, bikes, cars, animals, bags | D-FINE-S trained on COCO (`dfine_s`) | **only if measured short** on the rover's own frames (step 2) |
| Walkway against lawn, road, planter, a drop past the depth's range | nothing yet (`Percept.ground` is empty) | **yes**: the one model the rover lacks (step 3) |

Depth cannot tell a flat road from a flat walkway, or lawn from path. That is the segmentation
model's job, and it is the only training the rover cannot do without.

## The rules that keep it cheap

1. **Measure before training.** The cheapest training is none. Run what exists on the rover's own
   frames first and train only for what it gets wrong.
2. **Never from scratch.** Start from pretrained weights: COCO for the detector, ImageNet for the
   segmentation backbone. Fine-tuning takes tens of epochs on thousands of images, not hundreds
   of epochs on a hundred thousand.
3. **Train at the size it runs.** The rover's view is 640×360; there is nothing to gain from
   training bigger.
4. **Simulated labels are free.** `build-dataset` renders the campus with an exact
   traversability label on every pixel (`_trav.png`), at about a second a frame on a GPU.
5. **Real labels without drawing them.** The rover knows where it drove, what its depth saw and
   where the surveyed walkways are. Those become rough labels, and a segmentation model that
   needs no training (SAM 2, Apache-2.0) snaps them to the real edges. People only check them.
6. **Pretrain on simulated frames, then fine-tune on a few real ones.** Synthetic pretraining
   followed by fine-tuning on real data beat real data alone in NVIDIA's domain-randomisation
   study ([Tremblay et al. 2018](https://arxiv.org/abs/1804.06516)). Their test was cars on
   KITTI, not walkways: measure it here too.
7. **Mixed precision, a fixed budget, stop early.** Train in FP16, check a real validation set
   every epoch, and stop when it stops improving.
8. **Licences first.** Code *and* weights must be Apache/MIT/BSD (`rover/models.py`). Weights
   fine-tuned from a checkpoint inherit that checkpoint's dataset terms: no Cityscapes
   checkpoints ([non-commercial](https://www.cityscapes-dataset.com/license/)), no Objects365
   ones (D-FINE's own [README](https://github.com/Peterande/D-FINE) warns about those), no
   SegFormer.

## Step 1. Record real frames

```bash
campus-rover drive --site uh_manoa --route A --dry-run --record cache --record-every 2
```

- `--record` keeps one frame from each camera every 2 s, while the rover drives or is pushed along the route with `--dry-run`. Each frame is saved as colour JPEG plus 16-bit depth PNG.
- Next to each image, `frames.jsonl` records the time, the camera, the odometry pose and where the rover believed it was on the map.
- `cache` means `sites/uh_manoa/cache/frames/`, which is not in git.
- An hour of driving at one frame every 2 s from four cameras is about 7,000 images.
- Record at different hours, in sun and shade, after rain, and at a class change. A few varied hours beat one long run.

**People are in these frames.** Check UH's rules on recording on campus first. Keep the frames on
your own machines, never in git or anywhere public. Blur faces in anything you show others: the
detector needs bodies, not faces.

## Step 2. Measure the detector you already have

The COCO-trained D-FINE-S already knows people, bicycles, motorcycles, skateboards, cars, buses,
trucks, birds, cats, dogs and the common obstacles (`detect.ROVER_CLASSES`). It has never seen
this camera's height, the four directions, or campus things COCO has no class for: kick scooters
and e-scooters, golf carts, Segways.

1. Hand-check 200-300 recorded frames from places spread along the route. Mark each person, wheeled thing, animal and obstacle the detector missed, and each false box. CVAT and Label Studio are free and open source.
2. If it misses less than you can live with, **stop**: no detector training.
3. If it misses a kind of thing, fine-tune (step 4).

## Step 3. Train the walkway segmentation (the model the rover needs)

**Model: PIDNet-S.**
- 78.8 % mIoU on Cityscapes at 93 frames a second on an RTX 3090, at 2048×1024 ([paper](https://arxiv.org/abs/2206.02066)). That is a real-time model at a resolution 9 times the rover's.
- [Code](https://github.com/XuJiacong/PIDNet) and ImageNet-pretrained weights are published. Its licence is reported as MIT; read the repository's LICENSE before relying on it.
- Start from the **ImageNet** weights, not the Cityscapes ones (rule 8).
- Fallback, if the licence turns out otherwise: torchvision's LR-ASPP MobileNetV3 (BSD-3), smaller and less accurate.

**Classes.** The ones `build-dataset` already writes in `_trav.png`:

| Value | Class |
|---|---|
| 0 | blocked |
| 1 | conditional |
| 2 | traversable |
| 3 | people and vehicles |
| 255 | sky, ignored |

**Input.** 640×360 padded to 640×384 (a multiple of 64 for the network's deepest stage).

**3a. Simulated frames.**

```bash
campus-rover build-dataset --site uh_manoa --explorer out/explorer --out out/dataset --frames 3000
```

- They come from all four cameras in turn, from the mounts in `camera.yaml`. Measure the mounts first (BUILD_GUIDE step 10b): frames from the wrong height teach the wrong horizon.
- Train on them until the validation score levels off.
- The splits are by place (`docs/DATASET.md`), so the validation score measures ground the model has not seen.

**3b. Real labels, made, not drawn.** On the RTX PC, for each recorded frame:

| Where the label comes from | Label it gives |
|---|---|
| Where the rover drove in the next few seconds (`frames.jsonl` poses): its footprint projected into the frame | traversable |
| Depth points more than 10 cm above the ground beside them | blocked |
| The surveyed walkway polygons (`walknet.py`) projected through the recorded pose | walkway, but only well inside the polygon, because the pose is 1-2 m off |
| [SAM 2](https://github.com/facebookresearch/sam2) (Apache-2.0, code and weights), given those points as prompts | the whole surface, with its real edges |

- Footprints are a known source of free traversability labels ([Jeon et al.](https://arxiv.org/abs/2402.15363)).
- Footprints plus sensor data as prompts to a large segmentation model is how [Fang et al. 2025](https://arxiv.org/abs/2508.18249) labelled traversability without people. They used lidar where the rover has depth.
- This labelling code is **not written yet**; it is the next piece to build.

**3c. Fine-tune on the real frames.**
- Start from the simulated model, with real frames over-sampled to about half of each batch.
- Keep 100-200 real frames from places not used in training as the test set, and check those by hand. Their score is the one to trust.

**3d. Export.** Export to ONNX at 640×384. On the Jetson, ONNX Runtime builds a TensorRT FP16 engine from it, as it does for the detector.
- Run it on the front camera at 5 Hz.
- Its labels only add cost to the grid. It never clears a cell the depth marked blocked.

## Step 4. Fine-tune the detector (only if step 2 says so)

**Labels: a big teacher, then people.**
1. On the RTX PC, run a large Apache-licensed detector over the recorded frames at a low threshold. D-FINE-X, trained on COCO only, is one choice; it is the same family as the rover's.
2. People correct its boxes in CVAT or Label Studio. Correcting a box is much faster than drawing one.
3. 1,000-3,000 frames is a reasonable first set *(estimate)*.

**Classes.** Train on the rover's own classes: person, wheeled (bicycle, motorcycle, skateboard, scooter), vehicle, animal, obstacle. That is not COCO's 80. The rover only acts on these five, and a small head learns faster.

**Toolkits** (both Apache-2.0):
- [D-FINE](https://github.com/Peterande/D-FINE), the rover's own family.
  - Annotations in COCO format, with `remap_mscoco_category: False` and `num_classes` set in its custom-dataset config.
  - Start from `dfine_s_coco.pth`, the COCO-only checkpoint the rover already runs.
- [RF-DETR](https://rfdetr.roboflow.com/latest/learn/train/) (`pip install rfdetr`), the simpler API.
  - Its Nano to Large weights are Apache-2.0. Its XL and 2XL weights are not ([Roboflow's licence page](https://roboflow.com/model-licenses/rf-detr)).
  - Its docs give memory settings by card: on an 8 GB RTX 3070, batch 2 with 8 steps of gradient accumulation; on a 16 GB card, 4 × 4.
  - Use FP16 on cards older than the RTX 30 series: their docs note emulated BF16 trained about 2× slower on a T4.

**Code the rover still needs** for a fine-tuned detector: `rover/detect.py` reads COCO's class list. A model with the rover's five classes needs its own label list, and an entry for your own weights in `models.json`.

## What it costs *(estimates, before anything has run)*

| Step | Where | Time |
|---|---|---|
| Record 1-2 hours of frames | rover | the drives |
| Render 3,000 simulated frames | RTX PC (Chromium on the GPU) | about an hour |
| Label real frames from footprints, depth, map and SAM 2 | RTX PC | under an hour of computing; an afternoon checking |
| Train PIDNet-S on simulated frames, then fine-tune on real | RTX PC | a few hours |
| Hand-check the detector on 300 frames | a person | an afternoon |
| Fine-tune D-FINE-S, if needed | RTX PC | a few hours to an evening |
| Build the TensorRT engines | Jetson | minutes, once |

These depend on the card: an 8 GB card takes small batches with gradient accumulation and runs
slower than a 24 GB one. Time the first epoch and scale from it. On the rover, the segmentation
adds one small network on the front camera at 5 Hz. The detector is unchanged in size.

## Before a model goes on the rover

- **Score** on the hand-checked real test set, from places not trained on, against the model it replaces.
- **Licence** of the code, the starting weights and every dataset in them, recorded with the weights' SHA-256 (as `rover/models.py` does for the downloaded models).
- **Speed** on the Jetson: `campus-rover bench-models`, and the cycle still inside 100 ms (`ms` in the run log).
- **A bench run** (`drive --dry-run`) along the route before any drive among people.
