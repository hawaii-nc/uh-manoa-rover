"""The open-source models the rover runs, where they come from, and their licences.

Owner decision (2026-12-13): Apache-2.0, MIT or BSD only, so nothing here obliges the project
to publish its code (Ultralytics YOLO is AGPL-3.0 and is left out). `ALLOWED_LICENCES` is
checked by a test.

Every file is pinned to a commit of its Hugging Face repository and checked by SHA-256 after
download, so the weights a test was run with are the weights the rover gets.
`campus-rover fetch-models` puts them in `cache/models/` (not in git) with a `models.json`
that records the source, licence and retrieval date of each.

Models trained here (a five-class detector fine-tuned on the rover's own frames,
docs/TRAINING.md) are registered with `register_local`: they go in the same folder, listed in
`local.json` with the base model whose licence their weights carry, and are loaded by key like
the others.

Measured on a CC0 photo of two students walking (Wikimedia Commons, FotoDutch 2013), CPU,
score threshold 0.4: D-FINE-S finds both (0.95 / 0.89 in colour, 0.95 / 0.83 in black and
white); RF-DETR Nano finds both (0.93 / 0.93, the same in black and white); the D-FINE-N export
finds neither (best person score 0.36), so it is not listed. Jetson latency is not measured
yet: run `campus-rover bench-models` on the rover.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path

DEFAULT_MODELS_DIR = Path(os.environ.get("CAMPUS_ROVER_MODELS", "cache/models"))
ALLOWED_LICENCES = {"Apache-2.0", "MIT", "BSD-2-Clause", "BSD-3-Clause"}
LOCAL = "local"                # the repo of a model trained here


@dataclass(frozen=True)
class ModelFile:
    key: str
    task: str                  # "detect" or "depth"
    label: str
    repo: str                  # Hugging Face repository the file is downloaded from
    revision: str              # pinned commit
    path: str                  # file inside the repository
    sha256: str
    size: int                  # bytes
    licence: str
    licence_source: str        # the upstream release whose licence applies
    input_hw: tuple[int, int]  # what the network is fed
    normalize: bool            # ImageNet mean/std after scaling to 0..1
    labels: str                # "coco80" (index = class), "coco91" (index = COCO category id)
                               # or "list" (index -> class_names[index], "" for none)
    notes: str = ""
    class_names: tuple[str, ...] = ()
    base: str = ""             # a local model: the model it was fine-tuned from
    outputs: tuple[str, ...] = ()  # (logits, boxes) output names, when the export names them

    @property
    def url(self) -> str:
        if self.repo == LOCAL:
            return ""
        return f"https://huggingface.co/{self.repo}/resolve/{self.revision}/{self.path}"

    @property
    def filename(self) -> str:
        return f"{self.key}.onnx"


MODELS: dict[str, ModelFile] = {
    "dfine_s": ModelFile(
        key="dfine_s", task="detect", label="D-FINE-S (COCO)",
        repo="onnx-community/dfine_s_coco-ONNX",
        revision="a3cf03147a9b86c78475139115c8ac142577352d", path="onnx/model.onnx",
        sha256="cd8a49a945feda6d28c6304ae8ae85c2759ba1d78a5a83a22c5ce8db82ef7238",
        size=41_535_197, licence="Apache-2.0",
        licence_source="Peterande/D-FINE (code and weights, Apache-2.0), converted by "
                       "ustc-community/dfine-small-coco (Apache-2.0)",
        input_hw=(640, 640), normalize=False, labels="coco80",
        notes="The default detector. About 10 M parameters, 48.5 COCO AP in the D-FINE paper; "
              "the fp16 export is 21 MB. The 640 px input keeps small things (chickens, cats) "
              "a few pixels larger than RF-DETR Nano's 384."),
    "rfdetr_nano": ModelFile(
        key="rfdetr_nano", task="detect", label="RF-DETR Nano (COCO)",
        repo="onnx-community/rfdetr_nano-ONNX",
        revision="eae21cee0687a91bcf9fa071605c48d7705d2d91", path="onnx/model.onnx",
        sha256="9cbac6b11ce34a03034e4d5a24cfac5f18632fd6761d1311dd640232088d7fee",
        size=108_074_865, licence="Apache-2.0",
        licence_source="roboflow/rf-detr (Nano weights, Apache-2.0)",
        input_hw=(384, 384), normalize=True, labels="coco91",
        notes="The alternative: a DINOv2 backbone, which fine-tunes well on few images. "
              "Roboflow reports 2.3 ms on a T4 and 6-8 ms on an Orin NX (TensorRT FP16)."),
    "dfine_x": ModelFile(
        key="dfine_x", task="detect", label="D-FINE-X (COCO, teacher)",
        repo="onnx-community/dfine_x_coco-ONNX",
        revision="b67b16d98f1f95e2af0b6d0b8f74ad956557fe8c", path="onnx/model.onnx",
        sha256="644fb5124c9c035a6082f23419da693c19ac857bd984ab7af5e353779368a03b",
        size=251_138_448, licence="Apache-2.0",
        licence_source="Peterande/D-FINE (code and weights, Apache-2.0), converted by "
                       "ustc-community/dfine-xlarge-coco (Apache-2.0)",
        input_hw=(640, 640), normalize=False, labels="coco80",
        notes="Not for the rover: the teacher that pre-labels boxes on the PC (`prelabel`). "
              "About 62 M parameters, 55.8 COCO AP in the D-FINE paper, so its boxes need "
              "fewer corrections than the small model's."),
    "depth_anything_v2_small": ModelFile(
        key="depth_anything_v2_small", task="depth", label="Depth Anything V2 Small",
        repo="onnx-community/depth-anything-v2-small",
        revision="4472b7362082ad9968fee890ca0f1e5aca36b93d", path="onnx/model.onnx",
        sha256="afb6a5c28f3b6bf1618c6e43f02073ef9dfdc70e937502d51603e57b0a1df10c",
        size=99_060_839, licence="Apache-2.0",
        licence_source="DepthAnything/Depth-Anything-V2 (the Small model only is Apache-2.0; "
                       "Base, Large and Giant are CC-BY-NC-4.0 and must not be used)",
        input_hw=(518, 518), normalize=True, labels="",
        notes="Optional. Relative depth from one image, for range past the 6 m the D435i's "
              "own depth is used to. Not in the default pipeline: it would take most of the "
              "GPU budget on an Orin Nano."),
}


def load_local(models_dir: Path = DEFAULT_MODELS_DIR) -> dict[str, ModelFile]:
    """The models trained here and registered in `models_dir/local.json`."""
    path = Path(models_dir) / "local.json"
    if not path.exists():
        return {}
    out = {}
    for key, rec in json.loads(path.read_text()).items():
        fields = {k: v for k, v in rec.items() if k in ModelFile.__dataclass_fields__}
        fields.update(input_hw=tuple(rec["input_hw"]), class_names=tuple(rec["class_names"]),
                      outputs=tuple(rec.get("outputs") or ()))
        out[key] = ModelFile(**fields)
    return out


def get_model(key: str, models_dir: Path | None = None) -> ModelFile:
    """A pinned model by key, or with `models_dir` one registered there (`local.json`)."""
    if key in MODELS:
        return MODELS[key]
    local = load_local(models_dir) if models_dir is not None else {}
    if key in local:
        return local[key]
    raise ValueError(f"unknown model {key!r}; choose from {sorted(MODELS) + sorted(local)}")


IMAGENET = ((0.485, 0.456, 0.406), (0.229, 0.224, 0.225))


def _close(a, b, tol=1e-3) -> bool:
    return len(a) == len(b) and all(abs(float(x) - y) <= tol for x, y in zip(a, b, strict=True))


def export_info(path: Path) -> dict:
    """What an ONNX export says about itself. RF-DETR (1.13 on) writes `rfdetr_inference`
    into the file: its class names by output index, input shape, normalisation and output
    names. An export without it gives {} and its class list must be given."""
    import onnxruntime as ort

    if not Path(path).exists():
        raise FileNotFoundError(f"{path} is missing")
    sess = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
    raw = sess.get_modelmeta().custom_metadata_map.get("rfdetr_inference")
    if not raw:
        return {}
    d = json.loads(raw)
    out: dict = {"source": "rfdetr_inference"}
    ids = {int(k): str(v) for k, v in (d.get("class_id_to_name") or {}).items()}
    names = [""] * (max(ids) + 1) if ids else list(d.get("class_names") or [])
    for k, v in ids.items():
        names[k] = v
    if any(names):
        out["class_names"] = tuple(names)
    shape = d.get("input_shape") or ()
    if len(shape) == 4:
        out["input_hw"] = (int(shape[2]), int(shape[3]))
    means, stds = d.get("means"), d.get("stds")
    if means is not None and stds is not None:
        if _close(means, IMAGENET[0]) and _close(stds, IMAGENET[1]):
            out["normalize"] = True
        elif _close(means, (0, 0, 0)) and _close(stds, (1, 1, 1)):
            out["normalize"] = False
        else:
            raise ValueError(f"{path}: input normalised with means {means} and stds {stds}; "
                             "the rover's preprocessing does ImageNet's or none")
    named = d.get("outputs") or {}
    if isinstance(named.get("pred_logits"), str) and isinstance(named.get("pred_boxes"), str):
        out["outputs"] = (named["pred_logits"], named["pred_boxes"])
    return out


def register_local(onnx: Path, key: str, base: str, class_names: list[str] | tuple | None,
                   models_dir: Path = DEFAULT_MODELS_DIR, *, label: str = "",
                   input_hw: tuple[int, int] | None = None, normalize: bool | None = None,
                   notes: str = "", today: str | None = None) -> ModelFile:
    """Copy a detector trained here into `models_dir` as `<key>.onnx` and list it in
    `local.json`: its checksum, class list, and the pinned model it was fine-tuned from, whose
    licence the weights carry (it must be one of `ALLOWED_LICENCES`). What the export says
    about itself (`export_info`) comes first, then the arguments, then the base model's input
    size and normalisation. `class_names` None takes the export's own."""
    import shutil

    if key in MODELS:
        raise ValueError(f"{key!r} is a pinned model; give the trained one another name")
    if not key.replace("_", "").replace("-", "").isalnum():
        raise ValueError(f"{key!r}: use letters, digits, - and _ only")
    b = get_model(base)
    if b.task != "detect":
        raise ValueError(f"{base} is a {b.task} model, not a detector")
    if b.licence not in ALLOWED_LICENCES:
        raise ValueError(f"{base} is {b.licence}; the rover takes {sorted(ALLOWED_LICENCES)}")
    onnx = Path(onnx)
    if not onnx.exists():
        raise FileNotFoundError(f"{onnx} is missing")
    info = export_info(onnx)
    names = tuple(info.get("class_names", ()) if class_names is None else class_names)
    if not any(names):
        raise ValueError("no class names: the export does not name its classes, give them")
    if "class_names" in info and class_names is not None and \
            tuple(class_names) != info["class_names"]:
        raise ValueError(f"the export names its classes {list(info['class_names'])}, not "
                         f"{list(class_names)}: leave the class list out")
    models_dir = Path(models_dir)
    models_dir.mkdir(parents=True, exist_ok=True)
    dest = models_dir / f"{key}.onnx"
    if onnx.resolve() != dest.resolve():
        shutil.copyfile(onnx, dest)
    m = ModelFile(
        key=key, task="detect", label=label or f"{key} (trained here from {base})", repo=LOCAL,
        revision="", path=onnx.name, sha256=sha256_of(dest), size=dest.stat().st_size,
        licence=b.licence, licence_source=f"fine-tuned from {base}: {b.licence_source}",
        input_hw=tuple(input_hw or info.get("input_hw") or b.input_hw),
        normalize=(info.get("normalize", b.normalize) if normalize is None else normalize),
        labels="list", notes=notes, class_names=names, base=base,
        outputs=tuple(info.get("outputs", ())))
    path = models_dir / "local.json"
    data = json.loads(path.read_text()) if path.exists() else {}
    data[key] = {**asdict(m), "registered": today or dt.date.today().isoformat()}
    path.write_text(json.dumps(data, indent=1))
    return m


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def model_path(key: str, models_dir: Path = DEFAULT_MODELS_DIR) -> Path:
    """The checked file for `key`, or a FileNotFoundError that says how to get it."""
    m = get_model(key, models_dir)
    path = Path(models_dir) / m.filename
    if not path.exists():
        how = ("register it again with `campus-rover register-model`" if m.repo == LOCAL
               else f"run `campus-rover fetch-models {key}`")
        raise FileNotFoundError(f"{path} is missing: {how}")
    return path


def verify(models_dir: Path = DEFAULT_MODELS_DIR) -> dict[str, str]:
    """Check every model, pinned or registered here, against its SHA-256: key -> ok /
    missing / bad checksum."""
    out = {}
    for key, m in {**MODELS, **load_local(models_dir)}.items():
        path = Path(models_dir) / m.filename
        if not path.exists():
            out[key] = "missing"
        else:
            out[key] = "ok" if sha256_of(path) == m.sha256 else "bad checksum"
    return out


def write_manifest(models_dir: Path, keys: list[str], retrieved: str | None = None) -> Path:
    """`models.json`: what is in the folder, from where, under which licence, and when."""
    path = Path(models_dir) / "models.json"
    data = json.loads(path.read_text()) if path.exists() else {}
    day = retrieved or dt.date.today().isoformat()
    for key in keys:
        m = get_model(key)
        rec = asdict(m)
        rec.update(url=m.url, file=m.filename, retrieved=day)
        data[key] = rec
    path.write_text(json.dumps(data, indent=1))
    return path


def fetch_models(keys: list[str], models_dir: Path = DEFAULT_MODELS_DIR,
                 progress=print) -> list[Path]:  # pragma: no cover - network
    import urllib.request

    models_dir = Path(models_dir)
    models_dir.mkdir(parents=True, exist_ok=True)
    out = []
    for key in keys:
        m = get_model(key)
        dest = models_dir / m.filename
        if dest.exists() and sha256_of(dest) == m.sha256:
            progress(f"{key}: already here")
            out.append(dest)
            continue
        progress(f"{key}: downloading {m.size / 1e6:.0f} MB from {m.repo} ({m.licence})")
        tmp = dest.with_suffix(".part")
        req = urllib.request.Request(m.url, headers={"User-Agent": "campus-rover"})
        with urllib.request.urlopen(req, timeout=120) as r, open(tmp, "wb") as f:
            for chunk in iter(lambda: r.read(1 << 20), b""):
                f.write(chunk)
        got = sha256_of(tmp)
        if got != m.sha256:
            tmp.unlink()
            raise RuntimeError(f"{key}: checksum {got[:12]} does not match the pinned "
                               f"{m.sha256[:12]}; the file at {m.url} changed")
        tmp.replace(dest)
        out.append(dest)
    write_manifest(models_dir, keys)
    return out
