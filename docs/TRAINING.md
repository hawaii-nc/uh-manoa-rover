# Training the rover's vision, cheaply

How to train what the rover sees on the owner's PC (an RTX 2060), spending as little computing
and as little hand labelling as possible. Researched December 2026. The order matters: each step
is only worth doing if the one before it says so. Every command below exists; none of it has
been run on real frames or a GPU yet.

## What needs training, and what does not

| Job | What does it now | Train? |
|---|---|---|
| Distance to everything near | each D435i's own depth chip | **no**: it is measured, not learned |
| Curbs, walls, bins, anything that sticks up | the depth points in the local grid (`LocalGrid.mark_points`) | **no** |
| People, bikes, cars, animals, bags | D-FINE-S trained on COCO (`dfine_s`) | **only if measured short** on the rover's own frames (step 2) |
| Walkway against lawn, road, planter, a drop past the depth's range | `train-seg` makes the model, `drive --seg` runs it; no model trained yet | **yes**: the one model the rover lacks (step 3) |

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
   what the map says. `label-frames` turns those into labels, and a segmentation model that
   needs no training (SAM 2, Apache-2.0) can snap them to the real edges. People only check them.
6. **Pretrain on simulated frames, then fine-tune on a few real ones.** Synthetic pretraining
   followed by fine-tuning on real data beat real data alone in NVIDIA's domain-randomisation
   study ([Tremblay et al. 2018](https://arxiv.org/abs/1804.06516)). Their test was cars on
   KITTI, not walkways: measure it here too.
7. **Mixed precision, a fixed budget, stop early.** Train in FP16, check a real validation set
   every epoch, and stop when it stops improving (`train-seg` does all three).
8. **Licences first.** Code *and* weights must be Apache/MIT/BSD (`rover/models.py`). Weights
   fine-tuned from a checkpoint inherit that checkpoint's dataset terms: no Cityscapes
   checkpoints ([non-commercial](https://www.cityscapes-dataset.com/license/)), no Objects365
   ones (D-FINE's own [README](https://github.com/Peterande/D-FINE) warns about those), no
   SegFormer.

## The PC: an RTX 2060

- **How much memory.** Most RTX 2060s have 6 GB; a 12 GB version exists. `nvidia-smi` shows
  which (the memory column). Everything below fits in 6 GB.
- **What it can do.** It is a Turing card: FP16 runs on its tensor cores, BF16 has no hardware
  support. `train-seg` trains in FP16 on any CUDA card. RF-DETR's default precision (1.13 on)
  picks FP16 by itself on cards without native BF16.
- **PyTorch.** Install a CUDA build from the selector on [pytorch.org](https://pytorch.org/)
  (on Windows, PyPI's plain `torch` has no CUDA). The CUDA 13 builds still cover Turing; it is
  Maxwell, Pascal and Volta that are dropped from 2.15
  ([PyTorch's notice](https://dev-discuss.pytorch.org/t/notice-cuda-12-6-wheels-will-no-longer-be-published-from-pytorch-2-15-drops-maxwell-pascal-volta/3432)).
  Keep the NVIDIA driver current.
- **This package.** Then `pip install -e ".[train]"` (adds torchvision, ONNX and ONNX Runtime).
- **Check the card is seen:**

```bash
python -c "import torch; print(torch.cuda.get_device_name(0), torch.cuda.get_device_properties(0).total_memory // 2**20, 'MB')"
```

## Step 1. Record real frames

```bash
campus-rover drive --site uh_manoa --route A --record cache --record-every 2
```

- `--record` keeps one frame from each camera every 2 s: colour JPEG plus 16-bit depth PNG.
- Next to the images, `frames.jsonl` records the time, the camera, the odometry pose and where the rover believed it was on the map. `track.jsonl` keeps the odometry ten times a second, so `label-frames` knows where the rover drove next.
- `cache` means `sites/uh_manoa/cache/frames/`, which is not in git.
- **Drive it for real (slowly, someone walking beside it) to get footprint labels.** With `--dry-run` there is no Pi, so no wheel odometry: the pose stands still, and those recordings give only depth and map labels, not "the rover drove here".
- An hour of driving at one frame every 2 s from four cameras is about 7,000 images.
- Record at different hours, in sun and shade, after rain, and at a class change. A few varied hours beat one long run.

**People are in these frames.** Check UH's rules on recording on campus first. Keep the frames on
your own machines, never in git, never in a hosted labelling service or anywhere public. Blur
faces in anything you show others: the detector needs bodies, not faces.

## Step 2. Measure the detector you already have

The COCO-trained D-FINE-S already knows people, bicycles, motorcycles, skateboards, cars, buses,
trucks, birds, cats, dogs and the common obstacles (`detect.ROVER_CLASSES`). It has never seen
this camera's height, the four directions, or campus things COCO has no class for: kick scooters
and e-scooters, golf carts, Segways.

```bash
campus-rover fetch-models dfine_s rfdetr_nano dfine_x
campus-rover prelabel --site uh_manoa --out out/boxes_pre
```

1. `prelabel` runs the big teacher over the recorded frames, in the rover's view, at a low threshold (0.3). The teacher is D-FINE-X: COCO only, Apache-2.0, 251 MB, from `fetch-models dfine_x`. It writes `images/` and a COCO `annotations.json` with the rover's five classes. `--every 3` keeps every third frame if there are too many.
2. Correct the boxes in [CVAT](https://github.com/cvat-ai/cvat) or [Label Studio](https://github.com/HumanSignal/label-studio), both open source, **run on your own machine**. The README in the folder gives the steps and what counts as each class. Deleting and nudging boxes is much faster than drawing them. 300 frames from places spread along the route is enough to measure.
3. Make the dataset and score the rover's detectors on it:

```bash
campus-rover box-dataset --prelabel out/boxes_pre --corrected instances_default.json --out out/boxes
```

```bash
campus-rover eval-boxes dfine_s rfdetr_nano --data out/boxes
```

`box-dataset` splits by place, as `label-frames` does. `eval-boxes` prints, per class, how many
of the corrected boxes each model found and how many false boxes it gave. If the person and
wheeled recall is good enough for you, **stop**: no detector training.

## Step 3. Train the walkway segmentation (the model the rover needs)

**Model.** The default (`--arch lraspp`) is torchvision's
[LR-ASPP MobileNetV3-Large](https://docs.pytorch.org/vision/stable/models/lraspp.html) with an
ImageNet backbone: BSD-3, built into torchvision, about 3 M parameters, light on the Jetson.
The stronger option is PIDNet-S (`--arch pidnet_s`):
- 78.8 % mIoU on Cityscapes at 93 frames a second on an RTX 3090, at 2048×1024 ([paper](https://arxiv.org/abs/2206.02066)).
- It comes from a checkout of [its repository](https://github.com/XuJiacong/PIDNet) (`--pidnet-repo`) and its ImageNet weights (`--pidnet-weights`), never the Cityscapes ones (rule 8).
- Its licence is reported as MIT: read the repository's LICENSE before relying on it.
- Train LR-ASPP first. Try PIDNet-S only if the real test score is short.

**Classes.** The ones `build-dataset` and `label-frames` write in `_trav.png`:

| Value | Class |
|---|---|
| 0 | blocked |
| 1 | conditional |
| 2 | traversable |
| 3 | people and vehicles |
| 255 | sky or unknown, not trained on |

**Input.** The 640×360 view padded to 640×384 at the bottom (a multiple of 32).

**3a. Simulated frames.**

```bash
campus-rover build-dataset --site uh_manoa --explorer out/explorer --out out/dataset --frames 3000
```

- They come from all four cameras in turn, from the mounts in `camera.yaml`. Measure the mounts first (BUILD_GUIDE step 10b): frames from the wrong height teach the wrong horizon.
- The splits are by place (`docs/DATASET.md`), so the validation score measures ground the model has not seen.

**3b. Real labels, made, not drawn.**

```bash
campus-rover build-traversal --site uh_manoa
```

```bash
campus-rover label-frames --site uh_manoa --out out/real_labels
```

| Where the label comes from | Label it gives |
|---|---|
| A person or vehicle box from the teacher, on the pixels that stand up at its distance | people and vehicles |
| Depth points more than 10 cm (plus twice the depth's own error) above the ground beside them | blocked |
| Where the rover drove in the 10 s before and after (`track.jsonl`): its body, shrunk by 10 cm, on the ground pixels | traversable |
| The traversability map (`build-traversal`), only well inside each region: 1.5 m for the recorded pose's error plus 3° of heading error over the range | the map's class |
| Ground the rover drove over that the map calls blocked | left unknown (a conflict to look at) |

- Footprints are a known source of free traversability labels ([Jeon et al.](https://arxiv.org/abs/2402.15363)).
- Footprints plus sensor data as prompts to a large segmentation model is how [Fang et al. 2025](https://arxiv.org/abs/2508.18249) labelled traversability without people. They used lidar where the rover has depth.
- Every label needs depth, so past the depth's range the ground stays unknown. `--sam2` grows the labels out to the real edges with [SAM 2.1](https://github.com/facebookresearch/sam2) (Apache-2.0, code and weights).
  - Install it from Meta's repository: `pip install "git+https://github.com/facebookresearch/sam2.git"`. The `sam2` on PyPI is someone else's upload.
  - The small model fits in 6 GB; on this card it runs in FP32.
- Look through `out/real_labels/check/` before training: every test frame is drawn there. The test score is only worth what those labels are.

**3c. Train, simulated first, then real.**

```bash
campus-rover train-seg --data out/dataset --out out/seg_sim
```

```bash
campus-rover train-seg --data out/dataset --real out/real_labels --init out/seg_sim/best.pt --out out/seg_real
```

- On the 2060, `train-seg` finds the largest batch that fits (16 down to 1) and accumulates gradients to an effective 16. It trains in FP16 and saves `best.pt` and `last.pt`. It stops after 6 epochs without a better validation score (`--patience`), or at `--max-minutes`.
- `--resume` carries on from `last.pt` after an interruption.
- With `--real`, half of each epoch is drawn from the real frames (`--real-share`), and the real validation set picks the best epoch. The real test set gives the score to trust.
- `--limit 50 --epochs 1` is a quick check that everything runs before a long training.

**3d. Export, score and drive.** Each run writes `model.onnx` and `model.json` (classes, input,
licences, data, scores, SHA-256). Score it with ONNX Runtime alone, as the rover will run it:

```bash
campus-rover eval-seg --model out/seg_real/model.onnx --data out/real_labels
```

Copy both files to the rover, and drive with `--seg`:

```bash
campus-rover drive --site uh_manoa --route A --dry-run --seg model.onnx
```

- It runs on the front camera every other cycle (5 Hz), through TensorRT FP16 as the detector does.
- It only adds to the grid. Confident blocked ground becomes blocked, and conditional ground costs more. It never clears a cell the depth marked. A pixel whose depth shows something standing there is left to the depth.

## Step 4. Fine-tune the detector (only if step 2 says so)

Use the step 2 dataset, grown to 1,000-3,000 corrected frames *(estimate)*. Train on the rover's
own five classes, not COCO's 80: the rover only acts on these, and a small head learns faster.

**[RF-DETR](https://rfdetr.roboflow.com/latest/learn/train/) Nano** (`pip install rfdetr`) is the
simpler path:

```python
from rfdetr import RFDETRNano

model = RFDETRNano()
model.train(dataset_dir="out/boxes", output_dir="out/rfdetr", epochs=50,
            batch_size=2, grad_accum_steps=8, early_stopping=True)
RFDETRNano(pretrain_weights="out/rfdetr/checkpoint_best_total.pth").export(output_dir="out/rfdetr")
```

- `out/boxes` is already in its layout (`train/`, `valid/`, `test/`, each with `_annotations.coco.json`).
- Batch 2 with 8 steps of accumulation is what their docs give for an 8 GB card. On 6 GB, if it runs out of memory, try batch 1 with 16 steps.
- Its Nano to Large weights are Apache-2.0. Its XL and 2XL weights are not ([Roboflow's licence page](https://roboflow.com/model-licenses/rf-detr)).
- Its export (1.13 on) carries the class names, input size and normalisation in the ONNX file, so registering it needs no class list.

**[D-FINE](https://github.com/Peterande/D-FINE)**, the rover's own family, also reads `out/boxes`.
- In its custom-dataset config, set `num_classes: 6` and `remap_mscoco_category: False`. Point the train and val sets at `out/boxes/train` and `out/boxes/valid`.
- Start from `dfine_s_coco.pth`, the COCO-only checkpoint the rover already runs.
- Export with its `tools/deployment/export_onnx.py`. The rover reads its outputs (`labels`, `boxes`, `scores`) as they are.

**Put it in the rover's models folder and compare it with the stock model:**

```bash
campus-rover register-model out/rfdetr/inference_model.onnx --key rover5_rfdetr --base rfdetr_nano
```

```bash
campus-rover eval-boxes dfine_s rover5_rfdetr --data out/boxes
```

- `register-model` copies the file into `cache/models/` and lists it in `local.json`. The entry records its checksum, its class list, and the pinned model it was fine-tuned from.
  - The base model's licence is what the weights carry, and it must be Apache/MIT/BSD.
- A D-FINE export does not name its classes. `register-model` then takes box-dataset's category ids (index 0 empty); `--classes` gives another list.
- Then `drive --model rover5_rfdetr`, on the Jetson after `bench-models rover5_rfdetr`.

## What it costs on the 2060 *(estimates, before anything has run)*

| Step | Where | Time |
|---|---|---|
| Record 1-2 hours of frames | rover | the drives |
| Render 3,000 simulated frames | PC (Chromium on the GPU) | about an hour |
| `label-frames` (with `--sam2`: slower) | PC | under an hour of computing; an afternoon checking |
| `train-seg` on simulated, then real frames | PC | a few hours |
| `prelabel`, then correcting 300 frames | PC, then a person | minutes, then an afternoon |
| Fine-tune RF-DETR Nano or D-FINE-S, if needed | PC | an evening |
| Build the TensorRT engines | Jetson | minutes, once |

Time the first epoch and scale from it. A 6 GB card trains the same model as a large card, but
with small batches and gradient accumulation it is slower per epoch. On the rover, the
segmentation adds one small network on the front camera at 5 Hz. The detector is unchanged in
size.

## Before a model goes on the rover

- **Score** on the hand-checked real test set, from places not trained on, against the model it replaces (`eval-seg`, `eval-boxes`).
- **Licence** of the code, the starting weights and every dataset in them, recorded with the weights' SHA-256 (`model.json`; `local.json` for detectors).
- **Speed** on the Jetson: `campus-rover bench-models`, and the cycle still inside 100 ms (`ms` in the run log).
- **A bench run** (`drive --dry-run`) along the route before any drive among people.
