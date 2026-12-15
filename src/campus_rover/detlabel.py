"""Boxes for the rover's own five-class detector: pre-labelled by a big model, corrected by a
person, written in the layout RF-DETR and D-FINE train from.

1. `prelabel` runs a teacher (D-FINE-X on the PC, `fetch-models dfine_x`) over recorded frames,
   in the fixed view the rover's models see, and writes `images/` and a COCO
   `annotations.json` whose categories are the rover's five (`detect.ROVER5`, ids 1-5). A
   labelling tool run on your own machine (CVAT or Label Studio) imports that file, so a
   person moves, deletes and adds boxes instead of drawing all of them.
2. `box_dataset` takes the corrected file the tool exports (COCO, any category names
   `detect.KIND_OF` knows) and writes `train/`, `valid/` and `test/`, each with its images and
   `_annotations.coco.json`: RF-DETR's dataset layout, which D-FINE also reads. Frames are
   held out by place, as in `label-frames`, so the test score is for streets the model has
   not seen.

Which output index is which class depends on the toolkit. RF-DETR (1.13) renumbers the
categories from 0 and writes the names into its ONNX export, so `register-model` reads them
there. D-FINE with `remap_mscoco_category: False` uses the category id itself, so its list is
`CLASS_LIST`: ("", "person", "wheeled", "vehicle", "animal", "obstacle"), index 0 naming
nothing.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import numpy as np

from .autolabel import Recording, ViewMaker, place_of, run_of, split_places
from .rover.detect import KIND_OF, ROVER5

CATEGORIES = [{"id": i + 1, "name": n, "supercategory": "rover"} for i, n in enumerate(ROVER5)]
CLASS_LIST = ("",) + ROVER5                  # output index -> name when the index is the id
SPLIT_DIRS = {"train": "train", "val": "valid", "test": "test"}


def _ann(aid: int, image_id: int, kind: str, box, width: int, height: int) -> dict | None:
    """A COCO box annotation (x, y, w, h), clipped to the image; None when nothing is left."""
    x1, y1, x2, y2 = (float(v) for v in box)
    x1, y1 = max(0.0, x1), max(0.0, y1)
    x2, y2 = min(float(width), x2), min(float(height), y2)
    if x2 - x1 < 1.0 or y2 - y1 < 1.0:
        return None
    w, h = x2 - x1, y2 - y1
    return {"id": aid, "image_id": image_id, "category_id": ROVER5.index(kind) + 1,
            "bbox": [round(x1, 1), round(y1, 1), round(w, 1), round(h, 1)],
            "area": round(w * h, 1), "iscrowd": 0, "segmentation": []}


def prelabel(rec_dir: Path, camera, out_dir: Path, detector, every: int = 1,
             place_m: float = 80.0, split=(0.7, 0.15, 0.15), seed: int = 0,
             limit: int | None = None, progress=None) -> dict:
    """Run `detector` (any callable view image -> `detect.Detection` list) over a recording
    and write `out_dir/images/<id>.jpg`, `annotations.json` (COCO, the rover's five classes),
    `images.jsonl` (each image's run, camera, place and split, and the teacher's own class
    names and scores), `summary.json` and `README.md`."""
    from PIL import Image

    rec = Recording.load(rec_dir)
    vm = ViewMaker(camera)
    rows = rec.rows[::max(1, int(every))]
    rows = rows[:limit] if limit else rows
    out_dir = Path(out_dir)
    (out_dir / "images").mkdir(parents=True, exist_ok=True)
    places = {r["id"]: place_of(r, place_m) for r in rows}
    splits = split_places(places.values(), split, seed)
    images, anns, counts = [], [], dict.fromkeys(ROVER5, 0)
    h, w = vm.shape
    with open(out_dir / "images.jsonl", "w") as f:
        for k, row in enumerate(rows):
            rgb, _ = rec.images(row)
            img = vm.image(rgb)
            fid, name = row["id"], f"{row['id']}.jpg"
            Image.fromarray(img).save(out_dir / "images" / name, quality=92)
            image_id = k + 1
            images.append({"id": image_id, "file_name": name, "width": w, "height": h})
            teacher = []
            for det in detector(img):
                if det.kind not in ROVER5:
                    continue
                a = _ann(len(anns) + 1, image_id, det.kind, det.box, w, h)
                if a is None:
                    continue
                anns.append(a)
                counts[det.kind] += 1
                teacher.append({"name": det.name, "kind": det.kind,
                                "score": round(float(det.score), 3), "bbox": a["bbox"]})
            f.write(json.dumps({
                "id": fid, "file_name": name, "run": run_of(row), "camera": row["camera"],
                "t": row["t"], "time": row.get("time"), "pose": row.get("pose"),
                "place": places[fid], "split": splits[places[fid]], "teacher": teacher}) + "\n")
            if progress is not None and (k + 1) % 50 == 0:
                progress(f"  {k + 1} / {len(rows)} frames")
    coco = {"info": {"description": "rover frames pre-labelled by "
                     f"{getattr(getattr(detector, 'model', None), 'key', 'a detector')}; "
                     "correct before training"},
            "categories": CATEGORIES, "images": images, "annotations": anns}
    (out_dir / "annotations.json").write_text(json.dumps(coco))
    by_split = {s: sum(1 for r in rows if splits[places[r["id"]]] == s)
                for s in ("train", "val", "test")}
    summary = {"source": str(rec_dir), "images": len(images), "boxes": len(anns),
               "by_class": counts, "split_counts": by_split,
               "teacher": getattr(getattr(detector, "model", None), "key", None),
               "threshold": getattr(detector, "score_threshold", None), "every": every}
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=1))
    (out_dir / "README.md").write_text(prelabel_readme(summary))
    return summary


def _kind(name: str) -> str | None:
    n = " ".join(str(name).strip().lower().replace("_", " ").split())
    return KIND_OF.get(n) or KIND_OF.get(n.replace(" ", "-"))


def box_dataset(prelabel_dir: Path, out_dir: Path, corrected: Path | None = None,
                link: bool = False) -> dict:
    """The corrected COCO file (or, with none, the teacher's own `annotations.json`) and the
    images of `prelabel_dir` -> `out_dir/{train,valid,test}/` with `_annotations.coco.json`,
    split as `prelabel` chose (by place). Category names are mapped to the rover's five with
    `detect.KIND_OF`; a name it does not know is an error, so nothing is dropped silently.
    `link` makes hard links instead of copies where the file system allows."""
    prelabel_dir, out_dir = Path(prelabel_dir), Path(out_dir)
    meta_path = prelabel_dir / "images.jsonl"
    if not meta_path.exists():
        raise FileNotFoundError(f"{meta_path} is missing: run `campus-rover prelabel` first")
    meta = {}
    for line in meta_path.read_text().splitlines():
        if line.strip():
            r = json.loads(line)
            meta[r["file_name"]] = r
    src = Path(corrected) if corrected else prelabel_dir / "annotations.json"
    coco = json.loads(src.read_text())
    kinds = {c["id"]: _kind(c["name"]) for c in coco.get("categories", [])}
    unknown = sorted({c["name"] for c in coco.get("categories", []) if kinds[c["id"]] is None})
    if unknown:
        raise ValueError(f"{src}: categories {unknown} are not classes the rover knows; rename "
                         f"them to one of {list(ROVER5)} in the labelling tool")
    by_image: dict[int, list] = {}
    for a in coco.get("annotations", []):
        by_image.setdefault(a["image_id"], []).append(a)
    out = {s: {"images": [], "annotations": []} for s in SPLIT_DIRS.values()}
    missing, counts = [], {s: dict.fromkeys(ROVER5, 0) for s in SPLIT_DIRS.values()}
    for im in coco.get("images", []):
        name = Path(im["file_name"]).name
        m = meta.get(name)
        if m is None or not (prelabel_dir / "images" / name).exists():
            missing.append(name)
            continue
        split = SPLIT_DIRS[m["split"]]
        d = out[split]
        image_id = len(d["images"]) + 1
        w, h = int(im["width"]), int(im["height"])
        d["images"].append({"id": image_id, "file_name": name, "width": w, "height": h})
        for a in by_image.get(im["id"], []):
            x, y, bw, bh = (float(v) for v in a["bbox"])
            kind = kinds[a["category_id"]]
            new = _ann(len(d["annotations"]) + 1, image_id, kind, (x, y, x + bw, y + bh), w, h)
            if new is not None:
                d["annotations"].append(new)
                counts[split][kind] += 1
    if missing:
        raise ValueError(f"{len(missing)} image(s) of {src} are not in {prelabel_dir}, e.g. "
                         f"{missing[:3]}: export from the task made from this folder")
    for split, d in out.items():
        folder = out_dir / split
        folder.mkdir(parents=True, exist_ok=True)
        for im in d["images"]:
            dest = folder / im["file_name"]
            if dest.exists():
                dest.unlink()
            source = prelabel_dir / "images" / im["file_name"]
            if link:
                try:
                    dest.hardlink_to(source)
                    continue
                except OSError:
                    pass
            shutil.copyfile(source, dest)
        (folder / "_annotations.coco.json").write_text(json.dumps(
            {"info": {"description": f"rover boxes, {split}"}, "categories": CATEGORIES, **d}))
    summary = {"source": str(src), "corrected": corrected is not None,
               "images": {s: len(d["images"]) for s, d in out.items()},
               "boxes": counts, "empty_images": {
                   s: len(d["images"]) - len({a["image_id"] for a in d["annotations"]})
                   for s, d in out.items()},
               "class_list": list(CLASS_LIST)}
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=1))
    (out_dir / "README.md").write_text(dataset_readme(summary))
    return summary


def read_split(root: Path, split: str) -> tuple[Path, dict]:
    """One split of a `box_dataset` folder: its directory and parsed annotation file."""
    folder = Path(root) / SPLIT_DIRS.get(split, split)
    path = folder / "_annotations.coco.json"
    if not path.exists():
        raise FileNotFoundError(f"{path} is missing: make the dataset with "
                                "`campus-rover box-dataset`")
    return folder, json.loads(path.read_text())


def evaluate_boxes(detector, root: Path, split: str = "test", iou_min: float = 0.5,
                   limit: int | None = None) -> dict:
    """How a detector does on a split of corrected boxes, per rover class: how many of the
    boxes it found (recall, at IoU `iou_min`, each box matched once, strongest detection
    first) and how many boxes it gave that match nothing. The rover's question is the first:
    a person it misses is a person the planner does not know about."""
    from PIL import Image

    from .rover.detect import iou

    folder, coco = read_split(root, split)
    kinds = {c["id"]: _kind(c["name"]) for c in coco["categories"]}
    truth: dict[int, list] = {}
    for a in coco["annotations"]:
        truth.setdefault(a["image_id"], []).append(a)
    images = coco["images"][:limit] if limit else coco["images"]
    per = {k: {"truth": 0, "found": 0, "false": 0} for k in ROVER5}
    for im in images:
        img = np.asarray(Image.open(folder / im["file_name"]).convert("RGB"))
        dets = detector(img)
        for kind in ROVER5:
            t = [a["bbox"] for a in truth.get(im["id"], []) if kinds[a["category_id"]] == kind]
            t = np.array([[x, y, x + w, y + h] for x, y, w, h in t], float).reshape(-1, 4)
            d = sorted((x for x in dets if x.kind == kind), key=lambda x: -x.score)
            per[kind]["truth"] += len(t)
            used = np.zeros(len(t), bool)
            for det in d:
                if len(t):
                    o = iou(np.array([det.box]), t)[0]
                    o[used] = 0.0
                    j = int(np.argmax(o))
                    if o[j] >= iou_min:
                        used[j] = True
                        continue
                per[kind]["false"] += 1
            per[kind]["found"] += int(used.sum())
    for v in per.values():
        v["recall"] = round(v["found"] / v["truth"], 3) if v["truth"] else None
    n = max(len(images), 1)
    return {"split": split, "images": len(images), "iou": iou_min, "classes": per,
            "false_per_image": round(sum(v["false"] for v in per.values()) / n, 3),
            "model": getattr(getattr(detector, "model", None), "key", None),
            "threshold": getattr(detector, "score_threshold", None)}


def prelabel_readme(s: dict) -> str:
    return f"""# Rover frames with boxes to correct

**People are in these images.** Keep this folder on your own machines: never in git, never
in a public or hosted labelling service. Run the labelling tool locally.

Made by `campus-rover prelabel` (`src/campus_rover/detlabel.py`) from {s['source']}:
{s['images']} images, {s['boxes']} boxes from the teacher ({s['teacher']}, score
threshold {s['threshold']}): {s['by_class']}. Splits by place: {s['split_counts']}.

## Correct the boxes

CVAT (run it locally with Docker, `docs/TRAINING.md`):

1. New task, labels in this order: person, wheeled, vehicle, animal, obstacle. Upload every
   file in `images/`.
2. Actions, Upload annotations, format COCO 1.0, `annotations.json`.
3. Go through every image: delete wrong boxes, fix loose ones, draw the missed ones.
4. Export task dataset, format COCO 1.0 (no images needed). Then
   `campus-rover box-dataset --prelabel <this folder> --corrected <exported json> --out ...`.

Label Studio works the same way (import the images, then the COCO file through its
converter; export COCO).

## What to box

- **person**: everyone, sitting or walking, also riders (a cyclist is a person box and a
  wheeled box). Box the visible part of someone half hidden.
- **wheeled**: bicycles, skateboards, scooters, e-scooters, wheelchairs.
- **vehicle**: cars, vans, trucks, buses, golf carts, utility carts.
- **animal**: chickens, cats, dogs, birds on the ground.
- **obstacle**: things on or beside the path that do not move by themselves: bins, benches,
  cones, barriers, signs on stands, planters, bags and boards left down.
- Box everything you can name that is larger than about 10 pixels. Being consistent matters
  more than being exhaustive: the same thing gets the same box in every image.
"""


def dataset_readme(s: dict) -> str:
    note = "" if s["corrected"] else (
        "\n**These are the teacher's boxes, not corrected by a person.** Fine to try the "
        "pipeline; do not report test scores from them.\n")
    return f"""# Box dataset for the rover's detector

**People are in these images.** Keep this folder on your own machines.
{note}
Made by `campus-rover box-dataset` from {s['source']}. Images per split: {s['images']}.
Boxes per split and class: {s['boxes']}.

The layout is RF-DETR's (`train/`, `valid/`, `test/`, each with `_annotations.coco.json`);
D-FINE reads the same files with `num_classes: 6` and `remap_mscoco_category: False` in its
dataset config. Categories are ids 1-5 (person, wheeled, vehicle, animal, obstacle).
`campus-rover register-model` reads the class names from an RF-DETR export; for a D-FINE one
it takes the category ids, {s['class_list']}.
"""
