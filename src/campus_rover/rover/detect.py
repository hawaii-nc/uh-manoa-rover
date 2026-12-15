"""Find people and things in one camera frame.

A thin wrapper around a DETR-family detector (`models.py`: D-FINE-S by default) run with ONNX
Runtime. On the Jetson the same ONNX file runs through TensorRT (onnxruntime-gpu's TensorRT
provider builds an FP16 engine on first use and caches it), so there is one code path from this
container to the rover.

The detector knows the 80 COCO classes. The rover needs five, `ROVER_CLASSES`:

- person
- wheeled: bicycles, motorbikes, skateboards (fast, and their riders are people too)
- vehicle: cars, buses, trucks (golf carts usually come out as one of these)
- animal: birds (the campus chickens), cats, dogs
- obstacle: benches, chairs, planters, hydrants, bags, umbrellas left on the path

Not in COCO and so not found until the model is fine-tuned: e-scooters, golf carts as such,
construction barriers and cones, curbs and stairs (those come from segmentation and depth).

A detector fine-tuned here (docs/TRAINING.md) names the five classes itself (`ROVER5`; its
class list is in `local.json`, `models.register_local`). Three ONNX layouts are read, told
apart by their output names: Hugging Face's (`logits`, `pred_boxes`), RF-DETR's own export
(`dets`, `labels`: the same two, renamed) and the D-FINE / RT-DETR deploy export (`labels`,
`boxes`, `scores`, already decoded, with an `orig_target_sizes` input).
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .models import DEFAULT_MODELS_DIR, ModelFile, get_model, model_path

ROVER5 = ("person", "wheeled", "vehicle", "animal", "obstacle")

COCO80 = (
    "person", "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck", "boat",
    "traffic light", "fire hydrant", "stop sign", "parking meter", "bench", "bird", "cat", "dog",
    "horse", "sheep", "cow", "elephant", "bear", "zebra", "giraffe", "backpack", "umbrella",
    "handbag", "tie", "suitcase", "frisbee", "skis", "snowboard", "sports ball", "kite",
    "baseball bat", "baseball glove", "skateboard", "surfboard", "tennis racket", "bottle",
    "wine glass", "cup", "fork", "knife", "spoon", "bowl", "banana", "apple", "sandwich",
    "orange", "broccoli", "carrot", "hot dog", "pizza", "donut", "cake", "chair", "couch",
    "potted plant", "bed", "dining table", "toilet", "tv", "laptop", "mouse", "remote",
    "keyboard", "cell phone", "microwave", "oven", "toaster", "sink", "refrigerator", "book",
    "clock", "vase", "scissors", "teddy bear", "hair drier", "toothbrush")
# COCO's own category ids (1..90 with gaps), in the order of COCO80.
COCO_IDS = (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24,
            25, 27, 28, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 46, 47, 48, 49,
            50, 51, 52, 53, 54, 55, 56, 57, 58, 59, 60, 61, 62, 63, 64, 65, 67, 70, 72, 73, 74,
            75, 76, 77, 78, 79, 80, 81, 82, 84, 85, 86, 87, 88, 89, 90)
COCO91 = dict(zip(COCO_IDS, COCO80, strict=True))

ROVER_CLASSES: dict[str, str] = {
    "person": "person",
    "bicycle": "wheeled", "motorcycle": "wheeled", "skateboard": "wheeled",
    "car": "vehicle", "bus": "vehicle", "truck": "vehicle",
    "bird": "animal", "cat": "animal", "dog": "animal",
    **{name: "obstacle" for name in (
        "bench", "chair", "couch", "potted plant", "dining table", "fire hydrant", "stop sign",
        "parking meter", "suitcase", "backpack", "handbag", "umbrella")},
}
# Every name a detector may give -> the rover's class: COCO's, the five themselves (a model
# trained here), and finer names a labeller may have used.
KIND_OF: dict[str, str] = {
    **ROVER_CLASSES, **{k: k for k in ROVER5},
    "scooter": "wheeled", "e-scooter": "wheeled", "wheelchair": "wheeled",
    "golf cart": "vehicle", "cart": "vehicle",
    "chicken": "animal", "mongoose": "animal",
    "cone": "obstacle", "barrier": "obstacle", "sign": "obstacle",
}
# Output names: (logits, boxes) for the two DETR layouts, and the decoded deploy layout.
FORMATS = {"hf": ("logits", "pred_boxes"), "rfdetr": ("labels", "dets"),
           "deploy": ("labels", "boxes", "scores")}


@dataclass(frozen=True)
class Detection:
    box: tuple[float, float, float, float]   # x1, y1, x2, y2 in image pixels
    score: float
    name: str                                # the detector's class
    kind: str                                # the rover's class (ROVER_CLASSES)

    @property
    def foot(self) -> tuple[float, float]:
        """Bottom centre of the box: where a standing person meets the ground."""
        x1, _, x2, y2 = self.box
        return ((x1 + x2) / 2, y2)


def iou(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Intersection over union of every box in `a` (N, 4) with every box in `b` (M, 4)."""
    a, b = np.asarray(a, float).reshape(-1, 4), np.asarray(b, float).reshape(-1, 4)
    x1 = np.maximum(a[:, None, 0], b[None, :, 0])
    y1 = np.maximum(a[:, None, 1], b[None, :, 1])
    x2 = np.minimum(a[:, None, 2], b[None, :, 2])
    y2 = np.minimum(a[:, None, 3], b[None, :, 3])
    inter = np.clip(x2 - x1, 0, None) * np.clip(y2 - y1, 0, None)
    area_a = (a[:, 2] - a[:, 0]) * (a[:, 3] - a[:, 1])
    area_b = (b[:, 2] - b[:, 0]) * (b[:, 3] - b[:, 1])
    union = area_a[:, None] + area_b[None, :] - inter
    return np.where(union > 0, inter / np.where(union > 0, union, 1), 0.0)


def class_name(index: int, labels) -> str | None:
    """The detector's name for output class `index`: `labels` is "coco80", "coco91" or a
    list of names (a model trained here; "" where an index names nothing)."""
    if labels == "coco80":
        return COCO80[index] if 0 <= index < 80 else None
    if labels == "coco91":
        return COCO91.get(index)
    if isinstance(labels, str):
        raise ValueError(f"unknown label table {labels!r}")
    return (labels[index] or None) if 0 <= index < len(labels) else None


def _clip(box, width, height):
    x1, y1, x2, y2 = (float(v) for v in box)
    return (max(0.0, x1), max(0.0, y1), min(float(width), x2), min(float(height), y2))


def decode(logits: np.ndarray, boxes: np.ndarray, width: int, height: int, labels,
           score_threshold: float = 0.4, keep: dict[str, str] | None = None,
           same_kind_iou: float = 0.7) -> list[Detection]:
    """DETR outputs for one image -> detections in pixels.

    `logits` (Q, C) are per-class sigmoid scores, `boxes` (Q, 4) centre x, centre y, width,
    height as fractions of the image; `labels` names the classes (`class_name`). As in the
    reference post-processing, the best Q (query, class) pairs are kept, so one query can name
    two classes (a bag that is both "backpack" and "handbag"); boxes of the same rover class
    that overlap more than `same_kind_iou` are merged into the strongest.
    """
    keep = KIND_OF if keep is None else keep
    q, c = logits.shape
    probs = 1.0 / (1.0 + np.exp(-logits.astype(np.float64)))
    flat = probs.ravel()
    top = np.argsort(-flat)[:q]
    found: list[Detection] = []
    for idx in top:
        score = float(flat[idx])
        if score < score_threshold:
            break
        query, label = divmod(int(idx), c)
        name = class_name(label, labels)
        if name is None or name not in keep:
            continue
        cx, cy, w, h = (float(v) for v in boxes[query])
        box = _clip(((cx - w / 2) * width, (cy - h / 2) * height,
                     (cx + w / 2) * width, (cy + h / 2) * height), width, height)
        found.append(Detection(box, score, name, keep[name]))
    return _finish(found, same_kind_iou)


def decode_deploy(labels_out: np.ndarray, boxes: np.ndarray, scores: np.ndarray, width: int,
                  height: int, labels, score_threshold: float = 0.4,
                  keep: dict[str, str] | None = None,
                  same_kind_iou: float = 0.7) -> list[Detection]:
    """The D-FINE / RT-DETR deploy export's outputs for one image (already the top
    (query, class) pairs: class index, x1 y1 x2 y2 in the pixels of `orig_target_sizes`,
    score) -> detections."""
    keep = KIND_OF if keep is None else keep
    found = []
    for k in np.argsort(-np.asarray(scores, float)):
        score = float(scores[k])
        if score < score_threshold:
            break
        name = class_name(int(labels_out[k]), labels)
        if name is None or name not in keep:
            continue
        found.append(Detection(_clip(boxes[k], width, height), score, name, keep[name]))
    return _finish(found, same_kind_iou)


def _finish(found: list[Detection], same_kind_iou: float) -> list[Detection]:
    """Strongest first: merge boxes of one rover class, drop bags being carried."""
    out: list[Detection] = []
    for det in found:                         # strongest first: keep it, drop its echoes
        same = [o for o in out if o.kind == det.kind]
        if same and iou(np.array([det.box]), np.array([o.box for o in same])).max() > \
                same_kind_iou:
            continue
        out.append(det)
    people = [d.box for d in out if d.kind == "person"]
    return [d for d in out if not (d.kind == "obstacle" and _carried(d.box, people))]


def _carried(box, people, inside: float = 0.6) -> bool:
    """A bag or umbrella mostly inside a person's box is being carried, not left on the path."""
    x1, y1, x2, y2 = box
    area = max((x2 - x1) * (y2 - y1), 1e-9)
    for px1, py1, px2, py2 in people:
        w = min(x2, px2) - max(x1, px1)
        h = min(y2, py2) - max(y1, py1)
        if w > 0 and h > 0 and w * h / area >= inside:
            return True
    return False


def preprocess(img: np.ndarray, model: ModelFile) -> np.ndarray:
    """An image (H, W) black and white or (H, W, 3) RGB, uint8 -> the network's input
    (1, 3, h, w) float32. Plain bilinear resize, as the models were trained."""
    from PIL import Image

    arr = np.asarray(img)
    if arr.ndim == 2:
        arr = np.repeat(arr[..., None], 3, axis=2)
    h, w = model.input_hw
    x = np.asarray(Image.fromarray(arr.astype(np.uint8)).resize((w, h), Image.BILINEAR),
                   np.float32) / 255.0
    if model.normalize:
        x = (x - np.array([0.485, 0.456, 0.406], np.float32)) / \
            np.array([0.229, 0.224, 0.225], np.float32)
    return np.ascontiguousarray(x.transpose(2, 0, 1)[None], dtype=np.float32)


def providers(engine_cache: Path | None = None) -> list:
    """TensorRT (FP16, engine cached) on the Jetson, then CUDA, then CPU."""
    import onnxruntime as ort

    have = set(ort.get_available_providers())
    out: list = []
    if "TensorrtExecutionProvider" in have:  # pragma: no cover - Jetson only
        opts = {"trt_fp16_enable": True}
        if engine_cache:
            Path(engine_cache).mkdir(parents=True, exist_ok=True)
            opts.update(trt_engine_cache_enable=True, trt_engine_cache_path=str(engine_cache))
        out.append(("TensorrtExecutionProvider", opts))
    if "CUDAExecutionProvider" in have:  # pragma: no cover - GPU only
        out.append("CUDAExecutionProvider")
    out.append("CPUExecutionProvider")
    return out


def output_format(names) -> str:
    """Which ONNX layout a detector has, from its output names (`FORMATS`)."""
    have = set(names)
    for fmt in ("hf", "deploy", "rfdetr"):
        if set(FORMATS[fmt]) <= have:
            return fmt
    raise ValueError(f"outputs {sorted(have)} are none of the detector layouts read here: "
                     + "; ".join(f"{k}: {', '.join(v)}" for k, v in FORMATS.items()))


class Detector:
    """`Detector.load("dfine_s")(frame)` -> list of Detection."""

    def __init__(self, model: ModelFile, path: Path, score_threshold: float = 0.4,
                 keep: dict[str, str] | None = None, engine_cache: Path | None = None) -> None:
        import onnxruntime as ort

        self.model = model
        self.score_threshold = score_threshold
        self.keep = KIND_OF if keep is None else keep
        self.session = ort.InferenceSession(str(path), providers=providers(engine_cache))
        self.outputs = [o.name for o in self.session.get_outputs()]
        if model.outputs and set(model.outputs) <= set(self.outputs):
            self.format, self.detr_names = "named", tuple(model.outputs)
        else:
            self.format = output_format(self.outputs)
            self.detr_names = FORMATS[self.format][:2]
        ins = self.session.get_inputs()
        self.input = ins[0].name
        self.sizes_input = next((i.name for i in ins[1:] if "size" in i.name), None)
        if self.format == "deploy" and self.sizes_input is None:
            raise ValueError(f"{path}: a deploy export needs its orig_target_sizes input")
        self.labels = model.class_names if model.labels == "list" else model.labels

    @classmethod
    def load(cls, key: str = "dfine_s", models_dir: Path = DEFAULT_MODELS_DIR,
             **kw) -> Detector:
        model = get_model(key, models_dir)
        if model.task != "detect":
            raise ValueError(f"{key} is a {model.task} model, not a detector")
        cache = Path(models_dir) / "trt"
        return cls(model, model_path(key, models_dir), engine_cache=cache, **kw)

    def raw(self, x: np.ndarray, sizes: list[tuple[int, int]] | None = None) -> dict:
        """The network's outputs by name for a batch `x`; `sizes` (width, height) of each
        image are what a deploy export scales its boxes to."""
        feed = {self.input: x}
        if self.sizes_input is not None:
            h, w = self.model.input_hw
            feed[self.sizes_input] = np.array(sizes or [(w, h)] * len(x), np.int64)
        return dict(zip(self.outputs, self.session.run(None, feed), strict=True))

    def _decode(self, res: dict, k: int, width: int, height: int) -> list[Detection]:
        if self.format == "deploy":
            return decode_deploy(res["labels"][k], res["boxes"][k], res["scores"][k], width,
                                 height, self.labels, self.score_threshold, self.keep)
        logits, boxes = (res[n] for n in self.detr_names)
        return decode(logits[k], boxes[k], width, height, self.labels, self.score_threshold,
                      self.keep)

    def __call__(self, img: np.ndarray) -> list[Detection]:
        arr = np.asarray(img)
        h, w = arr.shape[:2]
        return self._decode(self.raw(preprocess(arr, self.model), [(w, h)]), 0, w, h)

    def batch(self, imgs: list) -> list[list[Detection]]:
        """Several images (the cameras due in one cycle) in one call to the network: one
        launch on the GPU instead of one per camera. A model exported with a fixed batch of
        one takes them one by one."""
        arrs = [np.asarray(i) for i in imgs]
        if len(arrs) <= 1 or isinstance(self.session.get_inputs()[0].shape[0], int):
            return [self(a) for a in arrs]
        x = np.concatenate([preprocess(a, self.model) for a in arrs])
        res = self.raw(x, [(a.shape[1], a.shape[0]) for a in arrs])
        return [self._decode(res, k, a.shape[1], a.shape[0]) for k, a in enumerate(arrs)]

    def benchmark(self, runs: int = 50, warmup: int = 10) -> dict:  # pragma: no cover - timing
        """Network time per frame in ms (preprocessing excluded), as the rover will see it."""
        h, w = self.model.input_hw
        x = np.random.default_rng(0).random((1, 3, h, w), dtype=np.float32)
        for _ in range(warmup):
            self.raw(x)
        times = []
        for _ in range(runs):
            t = time.perf_counter()
            self.raw(x)
            times.append((time.perf_counter() - t) * 1000)
        times.sort()
        return {"model": self.model.key, "provider": self.session.get_providers()[0],
                "median_ms": round(times[len(times) // 2], 2),
                "p90_ms": round(times[int(len(times) * 0.9)], 2), "runs": runs}
