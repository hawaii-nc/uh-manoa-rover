"""The open-source models the rover runs, where they come from, and their licences.

Owner decision (2026-12-13): Apache-2.0, MIT or BSD only, so nothing here obliges the project
to publish its code (Ultralytics YOLO is AGPL-3.0 and is left out). `ALLOWED_LICENCES` is
checked by a test.

Every file is pinned to a commit of its Hugging Face repository and checked by SHA-256 after
download, so the weights a test was run with are the weights the rover gets.
`campus-rover fetch-models` puts them in `cache/models/` (not in git) with a `models.json`
that records the source, licence and retrieval date of each.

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
    labels: str                # "coco80" (index = class) or "coco91" (index = COCO category id)
    notes: str = ""

    @property
    def url(self) -> str:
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
    "depth_anything_v2_small": ModelFile(
        key="depth_anything_v2_small", task="depth", label="Depth Anything V2 Small",
        repo="onnx-community/depth-anything-v2-small",
        revision="4472b7362082ad9968fee890ca0f1e5aca36b93d", path="onnx/model.onnx",
        sha256="afb6a5c28f3b6bf1618c6e43f02073ef9dfdc70e937502d51603e57b0a1df10c",
        size=99_060_839, licence="Apache-2.0",
        licence_source="DepthAnything/Depth-Anything-V2 (the Small model only is Apache-2.0; "
                       "Base, Large and Giant are CC-BY-NC-4.0 and must not be used)",
        input_hw=(518, 518), normalize=True, labels="",
        notes="Optional. Relative depth from one image, for range past what the T265's 64 mm "
              "stereo pair resolves (about 4 m). Not in the default pipeline: it would take "
              "most of the GPU budget on an Orin Nano."),
}


def get_model(key: str) -> ModelFile:
    try:
        return MODELS[key]
    except KeyError:
        raise ValueError(f"unknown model {key!r}; choose from {sorted(MODELS)}") from None


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def model_path(key: str, models_dir: Path = DEFAULT_MODELS_DIR) -> Path:
    """The checked file for `key`, or a FileNotFoundError that says how to get it."""
    m = get_model(key)
    path = Path(models_dir) / m.filename
    if not path.exists():
        raise FileNotFoundError(f"{path} is missing: run `campus-rover fetch-models {key}`")
    return path


def verify(models_dir: Path = DEFAULT_MODELS_DIR) -> dict[str, str]:
    """Check every downloaded model against its pinned SHA-256: key -> ok / missing / bad."""
    out = {}
    for key, m in MODELS.items():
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
