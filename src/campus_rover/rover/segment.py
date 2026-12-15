"""The walkway segmentation on the rover: one small network on the front camera, a few times a
second, telling walkway from lawn, road, planter, water or a drop the depth cannot see.

`campus-rover train-seg` (`segtrain.py`) trains it on the PC and exports `model.onnx` with a
`model.json` beside it (classes, input size, licences, scores). Here it runs through ONNX
Runtime, so on the Jetson the same TensorRT FP16 path as the detector serves it.

Input: the fixed view the detector sees (camera.yaml, 640 x 360), padded at the bottom to a
multiple of 32 (640 x 384), RGB scaled to 0..1; the network normalises it itself. Output: a class
per pixel (0 blocked, 1 conditional, 2 traversable, 3 people and vehicles) and the network's
confidence in it.

What it may do on the grid (`LocalGrid.mark_ground`): mark a cell blocked or costly, never clear
one. Only confident pixels count (`min_conf`), within `max_range_m`, cast onto flat ground
through the camera's mount; a pixel whose depth shows something standing in front of that
ground point is left to the depth, which places it where it is. People and vehicles are the
tracker's business. This module also has the scores `train-seg` and `eval-seg` report, in
plain NumPy so they run anywhere.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

CLASSES = ("blocked", "conditional", "traversable", "dynamic")
IGNORE = 255


def padded_size(h: int, w: int, multiple: int = 32) -> tuple[int, int]:
    return int(math.ceil(h / multiple) * multiple), int(math.ceil(w / multiple) * multiple)


def pad_to(arr: np.ndarray, h: int, w: int, value=0) -> np.ndarray:
    """Pad at the bottom and right (the network's input size); `crop` back with [:h0, :w0]."""
    ph, pw = h - arr.shape[0], w - arr.shape[1]
    if ph < 0 or pw < 0:
        raise ValueError(f"a {arr.shape[1]}x{arr.shape[0]} image is larger than the network's "
                         f"{w}x{h} input")
    pad = ((0, ph), (0, pw)) + ((0, 0),) * (arr.ndim - 2)
    return np.pad(arr, pad, constant_values=value)


# ---- scores ------------------------------------------------------------------------------------


def confusion(pred: np.ndarray, truth: np.ndarray, n: int = len(CLASSES)) -> np.ndarray:
    """(n, n) pixel counts, rows the label, columns the prediction; unlabelled pixels skipped."""
    t = np.asarray(truth).ravel().astype(np.int64)
    p = np.asarray(pred).ravel().astype(np.int64)
    ok = (t < n) & (p >= 0) & (p < n)
    return np.bincount(t[ok] * n + p[ok], minlength=n * n).reshape(n, n)


def scores(cm: np.ndarray) -> dict:
    """IoU per class, their mean over the classes the labels contain, pixel accuracy, and the
    mistakes that matter most for a rover: blocked ground (and people) called traversable."""
    cm = np.asarray(cm, np.float64)
    tp = np.diag(cm)
    truth, pred = cm.sum(1), cm.sum(0)
    union = truth + pred - tp
    iou = {name: (round(float(tp[i] / union[i]), 4) if truth[i] > 0 else None)
           for i, name in enumerate(CLASSES)}
    present = [v for v in iou.values() if v is not None]
    b, d, tr = CLASSES.index("blocked"), CLASSES.index("dynamic"), CLASSES.index("traversable")
    return {"miou": round(float(np.mean(present)), 4) if present else None, "iou": iou,
            "pixel_acc": round(float(tp.sum() / cm.sum()), 4) if cm.sum() else None,
            "blocked_as_traversable": round(float(cm[b, tr] / truth[b]), 4) if truth[b] else None,
            "dynamic_as_traversable": round(float(cm[d, tr] / truth[d]), 4) if truth[d] else None,
            "pixels": int(cm.sum())}


# ---- the network ---------------------------------------------------------------------------------


def read_info(path: Path) -> dict:
    """`model.json` beside `model.onnx` (any name: `x.onnx` reads `x.json`)."""
    path = Path(path)
    info = path.with_suffix(".json")
    if not info.exists():
        raise FileNotFoundError(f"{info} is missing: `campus-rover train-seg` writes it next to "
                                f"the ONNX file; copy both")
    data = json.loads(info.read_text())
    if tuple(data.get("classes", ())) != CLASSES:
        raise ValueError(f"{info}: classes {data.get('classes')} are not the rover's {CLASSES}")
    return data


class Segmenter:
    """`Segmenter.load("model.onnx")(view_image)` -> (labels uint8, confidence float32)."""

    def __init__(self, path: Path, info: dict, engine_cache: Path | None = None) -> None:
        import onnxruntime as ort

        from .detect import providers

        self.info = info
        self.h, self.w = int(info["input"]["height"]), int(info["input"]["width"])
        self.view_hw = tuple(int(x) for x in info["input"].get("view", (self.h, self.w)))
        self.session = ort.InferenceSession(str(path), providers=providers(engine_cache))
        self.input = self.session.get_inputs()[0].name

    @classmethod
    def load(cls, path: Path, engine_cache: Path | None = None) -> Segmenter:
        path = Path(path)
        if not path.exists():
            raise FileNotFoundError(f"{path} is missing")
        return cls(path, read_info(path), engine_cache)

    def __call__(self, img: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        arr = np.asarray(img)
        if arr.ndim == 2:
            arr = np.repeat(arr[..., None], 3, axis=2)
        h, w = arr.shape[:2]
        x = pad_to(arr.astype(np.float32) / 255.0, self.h, self.w)
        x = np.ascontiguousarray(x.transpose(2, 0, 1)[None])
        labels, conf = self.session.run(None, {self.input: x})
        return labels[0, :h, :w].astype(np.uint8), conf[0, :h, :w].astype(np.float32)


# ---- onto the ground -----------------------------------------------------------------------------


def ground_points(labels: np.ndarray, conf: np.ndarray, view, mount, depth_z=None, step: int = 8,
                  min_conf: float = 0.6, max_range_m: float = 8.0
                  ) -> tuple[np.ndarray, np.ndarray]:
    """Confident blocked (0) and conditional (1) pixels of the view, every `step` pixels, cast
    onto flat ground through `mount`: rover-frame points (N, 2) and their levels (N,).
    `depth_z(u, v)` gives the camera's depth along its axis at view pixels (NaN where none): a
    pixel whose depth is well short of where its ray meets the ground sees something standing,
    and is left to the depth."""
    h, w = labels.shape
    v, u = np.mgrid[step // 2:h:step, step // 2:w:step]
    u, v = u.ravel(), v.ravel()
    lab, c = labels[v, u], conf[v, u]
    keep = ((lab == 0) | (lab == 1)) & (c >= min_conf)
    u, v, lab = u[keep], v[keep], lab[keep]
    if not len(u):
        return np.zeros((0, 2)), np.zeros(0, np.uint8)
    rays = view.unproject(np.stack([u, v], 1).astype(float))
    xy, ok = mount.rays_to_ground(rays, max_range_m)
    if depth_z is not None and ok.any():
        down = -(rays @ mount.rotation().T)[:, 2]
        expect = np.where(down > 1e-9, mount.z / np.where(down > 1e-9, down, 1.0), np.inf) \
            * rays[:, 2]
        z = np.asarray(depth_z(u, v), float)
        ok &= ~(np.isfinite(z) & (z < 0.85 * expect))
    return xy[ok], lab[ok]


def evaluate_model(model_path: Path, roots: list, split: str = "test",
                   limit: int | None = None) -> dict:
    """Score an exported model on one split of dataset folders, with ONNX Runtime only (on
    the PC or on the Jetson: no PyTorch)."""
    from PIL import Image

    from ..dataset import labelled_frames

    seg = Segmenter.load(model_path)
    cm = np.zeros((len(CLASSES), len(CLASSES)), np.int64)
    items = [it for r in roots for it in labelled_frames(r, split)]
    items = items[:limit] if limit else items
    for root, fid in items:
        frames = Path(root) / "frames"
        img = np.asarray(Image.open(frames / f"{fid}_rgb.jpg").convert("RGB"))
        lab = np.asarray(Image.open(frames / f"{fid}_trav.png"))
        pred, _ = seg(img)
        cm += confusion(pred, lab)
    return {**scores(cm), "confusion": cm.tolist(), "frames": len(items)}
