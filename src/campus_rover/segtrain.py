"""Train the rover's walkway segmentation on one consumer GPU (the target: an RTX 2060, 6 GB).

It reads folders in the `build-dataset` layout, simulated (`build-dataset`) and real
(`label-frames`), and teaches a small network one of four classes per pixel of the fixed view:
0 blocked, 1 conditional, 2 traversable, 3 people and vehicles (255 is not trained on). What
keeps it cheap (docs/TRAINING.md):

- an ImageNet-pretrained backbone, never from scratch
- the size it runs at: the 640 x 360 view, padded to 640 x 384
- float16 on the GPU (autocast with gradient scaling): an RTX 20 card's Tensor Cores run
  float16; they have no bfloat16
- the largest batch that fits, found by trying it, with gradient accumulation for the rest
- a budget of epochs and minutes, and a stop when the validation score stops improving
- real frames drawn as a set share of every epoch when simulated ones are given too

The networks (`--arch`):

- `lraspp` (default): torchvision's LR-ASPP on MobileNetV3-Large (BSD-3-Clause), with the
  backbone torchvision pretrained on ImageNet. Nothing else to install.
- `pidnet_s`: PIDNet-S from its authors' repository (MIT; read its LICENSE) with the ImageNet
  weights its README links (`--pidnet-repo`, `--pidnet-weights`). Sharper edges, more to set up.

`--out` gets `best.pt`, `last.pt`, `log.jsonl` (one line per epoch) and, from the best epoch,
`model.onnx` with `model.json` beside it: what `rover/segment.py` loads on the rover.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from torch import nn

from .dataset import labelled_frames as read_items
from .rover.segment import CLASSES, IGNORE, confusion, padded_size, scores

MEAN = (0.485, 0.456, 0.406)
STD = (0.229, 0.224, 0.225)
LICENCES = {
    "lraspp": {"code": "torchvision LR-ASPP MobileNetV3-Large (BSD-3-Clause)",
               "start": "torchvision MobileNet_V3_Large_Weights.IMAGENET1K_V1 (ImageNet-1k; "
                        "torchvision notes that pretrained weights carry their dataset's terms)"},
    "pidnet_s": {"code": "PIDNet (github.com/XuJiacong/PIDNet, MIT per its LICENSE)",
                 "start": "PIDNet-S ImageNet weights from the PIDNet README (ImageNet-1k)"},
}


# ---- data --------------------------------------------------------------------------------------


def augment(img: np.ndarray, lab: np.ndarray, rng) -> tuple[np.ndarray, np.ndarray]:
    """Cheap, label-safe changes: mirror, zoom in up to 1.3x, brightness, contrast, colour,
    a little blur and sensor noise. The label moves with the image, nearest pixel."""
    from PIL import Image, ImageFilter

    h, w = lab.shape
    if rng.random() < 0.5:
        img, lab = img[:, ::-1], lab[:, ::-1]
    s = rng.uniform(1.0, 1.3)
    if s > 1.01:
        sh, sw = int(round(h * s)), int(round(w * s))
        y0, x0 = rng.integers(0, sh - h + 1), rng.integers(0, sw - w + 1)
        img = np.asarray(Image.fromarray(np.ascontiguousarray(img)).resize((sw, sh),
                                                                           Image.BILINEAR))
        lab = np.asarray(Image.fromarray(np.ascontiguousarray(lab)).resize((sw, sh),
                                                                           Image.NEAREST))
        img, lab = img[y0:y0 + h, x0:x0 + w], lab[y0:y0 + h, x0:x0 + w]
    x = img.astype(np.float32)
    if rng.random() < 0.8:
        x = x * rng.uniform(0.7, 1.3)
        m = x.mean()
        x = (x - m) * rng.uniform(0.7, 1.3) + m
        grey = x.mean(2, keepdims=True)
        x = (x - grey) * rng.uniform(0.7, 1.3) + grey
    if rng.random() < 0.2:
        x = np.asarray(Image.fromarray(x.clip(0, 255).astype(np.uint8)).filter(
            ImageFilter.GaussianBlur(rng.uniform(0.5, 1.2))), np.float32)
    if rng.random() < 0.3:
        x = x + rng.normal(0, rng.uniform(2, 6), x.shape)
    return x.clip(0, 255).astype(np.uint8), np.ascontiguousarray(lab)


class SegFrames(torch.utils.data.Dataset):
    """Frames as (image 3 x H x W float 0..1, label H x W int64), padded to the input size."""

    def __init__(self, items: list, size_hw: tuple[int, int], train: bool,
                 seed: int = 0) -> None:
        self.items, self.size_hw, self.train, self.seed = list(items), size_hw, train, seed
        self.epoch = 0

    def __len__(self) -> int:
        return len(self.items)

    def __getitem__(self, i: int):
        from PIL import Image

        root, fid = self.items[i]
        frames = Path(root) / "frames"
        img = np.asarray(Image.open(frames / f"{fid}_rgb.jpg").convert("RGB"))
        lab = np.asarray(Image.open(frames / f"{fid}_trav.png"))
        if lab.ndim == 3:
            lab = lab[..., 0]
        if self.train:
            rng = np.random.default_rng((self.seed, self.epoch, i))
            img, lab = augment(img, lab, rng)
        lab = np.where(lab < len(CLASSES), lab, IGNORE).astype(np.uint8)
        h, w = self.size_hw
        x = np.zeros((h, w, 3), np.float32)
        y = np.full((h, w), IGNORE, np.int64)
        x[:img.shape[0], :img.shape[1]] = img / 255.0
        y[:lab.shape[0], :lab.shape[1]] = lab
        return torch.from_numpy(x.transpose(2, 0, 1).copy()), torch.from_numpy(y)


def view_size(roots: list) -> tuple[int, int]:
    """The view the frames were made in, from the first frame (all must agree)."""
    from PIL import Image

    sizes = set()
    for root in roots:
        items = read_items(root, "train") or read_items(root, "val")
        if items:
            with Image.open(Path(root) / "frames" / f"{items[0][1]}_rgb.jpg") as im:
                sizes.add((im.height, im.width))
    if len(sizes) != 1:
        raise ValueError(f"the datasets disagree on the view size ({sorted(sizes)}) or are "
                         f"empty; build them all with the same camera.yaml")
    return sizes.pop()


def class_weights(items: list, n: int = len(CLASSES), sample: int = 400,
                  seed: int = 0) -> np.ndarray:
    """Square-root inverse frequency over a sample of the labels, clipped to 0.25-4: people
    and conditional ground are rare and still matter, without letting a rare class swamp
    the rest. A class no label has keeps weight 1."""
    from PIL import Image

    rng = np.random.default_rng(seed)
    pick = rng.choice(len(items), size=min(sample, len(items)), replace=False)
    counts = np.zeros(n)
    for k in pick:
        root, fid = items[k]
        lab = np.asarray(Image.open(Path(root) / "frames" / f"{fid}_trav.png"))
        counts += np.bincount(lab[lab < n].ravel(), minlength=n)[:n]
    freq = counts / max(counts.sum(), 1)
    seen = freq > 0
    w = np.ones(n)
    if seen.any():
        w[seen] = np.sqrt(np.median(freq[seen]) / freq[seen])
    return np.clip(w, 0.25, 4.0).astype(np.float32)


# ---- networks ----------------------------------------------------------------------------------


def build_lraspp(pretrained: bool = True) -> nn.Module:
    from torchvision.models import MobileNet_V3_Large_Weights
    from torchvision.models.segmentation import lraspp_mobilenet_v3_large

    return lraspp_mobilenet_v3_large(
        weights=None, num_classes=len(CLASSES),
        weights_backbone=MobileNet_V3_Large_Weights.IMAGENET1K_V1 if pretrained else None)


def build_pidnet_s(repo: Path, weights: Path | None) -> nn.Module:  # pragma: no cover - repo
    """PIDNet-S from a checkout of its repository, its ImageNet weights loaded where the
    shapes match (the classifier heads are new)."""
    repo = Path(repo)
    if not (repo / "models" / "pidnet.py").exists():
        raise FileNotFoundError(f"{repo}/models/pidnet.py is missing: clone "
                                f"github.com/XuJiacong/PIDNet and pass its folder")
    sys.path.insert(0, str(repo))
    from models.pidnet import PIDNet

    model = PIDNet(m=2, n=3, num_classes=len(CLASSES), planes=32, ppm_planes=96,
                   head_planes=128, augment=True)
    if weights:
        state = torch.load(weights, map_location="cpu")
        state = state.get("state_dict", state)
        state = {k.removeprefix("module."): v for k, v in state.items()}
        own = model.state_dict()
        match = {k: v for k, v in state.items() if k in own and v.shape == own[k].shape}
        if len(match) < 0.5 * len(own):
            raise ValueError(f"{weights}: only {len(match)} of {len(own)} tensors fit PIDNet-S; "
                             f"is it the ImageNet PIDNet-S file?")
        model.load_state_dict(match, strict=False)
    return model


class SegNet(nn.Module):
    """A network that takes RGB 0..1 (N, 3, H, W), normalises it itself, and returns the
    logits at the input size: [main] or, for PIDNet while training, [main, aux, edges]."""

    def __init__(self, core: nn.Module, arch: str) -> None:
        super().__init__()
        self.core, self.arch = core, arch
        self.register_buffer("mean", torch.tensor(MEAN).view(1, 3, 1, 1))
        self.register_buffer("std", torch.tensor(STD).view(1, 3, 1, 1))

    def forward(self, x: torch.Tensor) -> list[torch.Tensor]:
        out = self.core((x - self.mean) / self.std)
        if isinstance(out, dict):
            out = [out["out"]]
        elif not isinstance(out, (list, tuple)):
            out = [out]
        elif len(out) == 3:                       # PIDNet: P branch, main, D (edges)
            out = [out[1], out[0], out[2]]
        size = x.shape[-2:]
        return [o if o.shape[-2:] == size else
                F.interpolate(o, size=size, mode="bilinear", align_corners=False) for o in out]


def build(arch: str, pretrained: bool = True, pidnet_repo=None, pidnet_weights=None) -> SegNet:
    if arch == "lraspp":
        return SegNet(build_lraspp(pretrained), arch)
    if arch == "pidnet_s":  # pragma: no cover - needs the PIDNet repository
        return SegNet(build_pidnet_s(pidnet_repo, pidnet_weights if pretrained else None), arch)
    raise ValueError(f"unknown arch {arch!r} (lraspp or pidnet_s)")


# ---- loss --------------------------------------------------------------------------------------


def edges(target: torch.Tensor, n: int = len(CLASSES), width: int = 2) -> torch.Tensor:
    """1 where two labelled classes meet (widened by `width` pixels), 0 elsewhere."""
    known = (target != IGNORE).float().unsqueeze(1)
    k = 2 * width + 1
    out = torch.zeros_like(known)
    for c in range(n):
        m = (target == c).float().unsqueeze(1)
        other = known - m
        near = F.max_pool2d(other, k, 1, width)
        out = torch.maximum(out, m * near)
    return out[:, 0]


def seg_loss(outputs: list, target: torch.Tensor, weight: torch.Tensor | None = None
             ) -> torch.Tensor:
    """Cross-entropy on the main output; with PIDNet's three outputs also its auxiliary loss,
    the class-balanced edge loss, and cross-entropy where it sees an edge (the paper's
    weights: 0.4, 20, 1)."""
    loss = F.cross_entropy(outputs[0].float(), target, weight=weight, ignore_index=IGNORE)
    if len(outputs) == 3:
        aux, edge_logit = outputs[1].float(), outputs[2].float()[:, 0]
        loss = loss + 0.4 * F.cross_entropy(aux, target, weight=weight, ignore_index=IGNORE)
        e = edges(target)
        valid = target != IGNORE
        pos, neg = (e[valid] > 0.5).sum(), (e[valid] <= 0.5).sum()
        if pos > 0 and neg > 0:
            wgt = torch.where(e > 0.5, neg / (pos + neg), pos / (pos + neg)) * valid
            loss = loss + 20.0 * F.binary_cross_entropy_with_logits(
                edge_logit, e, weight=wgt.float(), reduction="sum") / valid.sum()
        on_edge = torch.where(torch.sigmoid(edge_logit) > 0.8, target,
                              torch.full_like(target, IGNORE))
        if (on_edge != IGNORE).any():
            loss = loss + F.cross_entropy(outputs[0].float(), on_edge, weight=weight,
                                          ignore_index=IGNORE)
    return loss


# ---- training ----------------------------------------------------------------------------------


@dataclass
class TrainConfig:
    data: list = field(default_factory=list)          # dataset folders, simulated first
    real: list = field(default_factory=list)          # real (label-frames) folders
    out: str = "out/seg"
    arch: str = "lraspp"
    pretrained: bool = True
    init: str | None = None           # start from this checkpoint (e.g. the simulated model)
    resume: bool = False              # carry on from out/last.pt
    real_share: float = 0.5           # with both kinds: this share of each epoch is real
    epochs: int = 40
    max_minutes: float | None = None
    patience: int = 6                 # epochs without a better validation score: stop
    batch: int | None = None          # None: the largest of BATCHES that fits
    effective_batch: int = 16         # gradient accumulation makes up the rest
    lr: float = 5e-4
    weight_decay: float = 1e-4
    workers: int | None = None
    seed: int = 0
    device: str | None = None
    pidnet_repo: str | None = None
    pidnet_weights: str | None = None
    limit: int | None = None          # use only this many frames per split (a quick try)


BATCHES = (16, 12, 8, 6, 4, 2, 1)


def find_batch(model: SegNet, size_hw, device, amp: bool, start: int | None = None,
               progress=print) -> int:
    """The largest batch whose forward and backward pass fit in the GPU's memory. The trial
    passes would shift BatchNorm's running statistics (MobileNetV3's move slowly, momentum
    0.01, so the shift would linger): the weights are put back afterwards."""
    if device.type != "cuda":
        return start or 4
    import copy

    saved = copy.deepcopy(model.state_dict())
    try:
        return _try_batches(model, size_hw, device, amp, start, progress)
    finally:
        model.load_state_dict(saved)


def _try_batches(model, size_hw, device, amp, start, progress) -> int:  # pragma: no cover - GPU
    tries = [b for b in BATCHES if start is None or b <= start]
    for b in tries:
        try:
            x = torch.rand(b, 3, *size_hw, device=device)
            y = torch.zeros(b, *size_hw, dtype=torch.long, device=device)
            with torch.autocast("cuda", dtype=torch.float16, enabled=amp):
                loss = seg_loss(model(x), y)
            loss.backward()
            model.zero_grad(set_to_none=True)
            del x, y, loss
            torch.cuda.empty_cache()
            return b
        except torch.cuda.OutOfMemoryError:
            model.zero_grad(set_to_none=True)
            torch.cuda.empty_cache()
            progress(f"  batch {b} does not fit")
    raise RuntimeError("not even a batch of 1 fits on this GPU")


@torch.no_grad()
def evaluate(model: SegNet, loader, device, amp: bool) -> dict:
    model.eval()
    cm = np.zeros((len(CLASSES), len(CLASSES)), np.int64)
    for x, y in loader:
        x = x.to(device, non_blocking=True)
        with torch.autocast(device.type, dtype=torch.float16,
                            enabled=amp and device.type == "cuda"):
            pred = model(x)[0].argmax(1)
        cm += confusion(pred.cpu().numpy(), y.numpy())
    return {**scores(cm), "confusion": cm.tolist()}


def _loader(ds, batch, shuffle, workers, device, sampler=None):
    return torch.utils.data.DataLoader(
        ds, batch_size=batch, shuffle=shuffle and sampler is None, sampler=sampler,
        num_workers=workers, pin_memory=device.type == "cuda", drop_last=shuffle,
        persistent_workers=workers > 0)


def train(cfg: TrainConfig, progress=print) -> dict:
    """Train, keep the best epoch by validation mIoU, export it. Returns the run's summary."""
    torch.manual_seed(cfg.seed)
    out = Path(cfg.out)
    out.mkdir(parents=True, exist_ok=True)
    device = torch.device(cfg.device or ("cuda" if torch.cuda.is_available() else "cpu"))
    amp = device.type == "cuda"
    sim_roots, real_roots = [str(p) for p in cfg.data], [str(p) for p in cfg.real]
    if not sim_roots and not real_roots:
        raise ValueError("no data: give --data (simulated) and/or --real (label-frames)")
    view_hw = view_size(sim_roots + real_roots)
    size_hw = padded_size(*view_hw)

    def items(roots, split):
        got = [it for r in roots for it in read_items(r, split)]
        return got[:cfg.limit] if cfg.limit else got

    sim_train, real_train = items(sim_roots, "train"), items(real_roots, "train")
    train_items = sim_train + real_train
    # judge on real frames whenever there are any: they are the ones that matter
    val_items = items(real_roots, "val") or items(sim_roots, "val")
    test_items = items(real_roots, "test")
    if not train_items or not val_items:
        raise ValueError(f"need train and val frames (have {len(train_items)} train, "
                         f"{len(val_items)} val)")

    model = build(cfg.arch, cfg.pretrained, cfg.pidnet_repo, cfg.pidnet_weights).to(device)
    if cfg.init:
        state = torch.load(cfg.init, map_location="cpu")
        model.load_state_dict(state["model"] if "model" in state else state)
        progress(f"starting from {cfg.init}")
    batch = find_batch(model, size_hw, device, amp, cfg.batch, progress)
    accumulate = max(1, cfg.effective_batch // batch)
    workers = cfg.workers if cfg.workers is not None else min(4, os.cpu_count() or 1)
    weight = torch.tensor(class_weights(train_items, seed=cfg.seed), device=device)

    train_ds = SegFrames(train_items, size_hw, train=True, seed=cfg.seed)
    sampler = None
    if sim_train and real_train:
        share = min(max(cfg.real_share, 0.0), 1.0)
        w = [(1 - share) / len(sim_train)] * len(sim_train) + \
            [share / len(real_train)] * len(real_train)
        sampler = torch.utils.data.WeightedRandomSampler(
            w, num_samples=len(train_items), replacement=True,
            generator=torch.Generator().manual_seed(cfg.seed))
    train_dl = _loader(train_ds, batch, True, workers, device, sampler)
    val_dl = _loader(SegFrames(val_items, size_hw, train=False), batch, False, workers, device)
    steps_per_epoch = max(1, len(train_dl) // accumulate)
    opt = torch.optim.AdamW(model.parameters(), lr=cfg.lr, weight_decay=cfg.weight_decay)
    sched = torch.optim.lr_scheduler.OneCycleLR(
        opt, max_lr=cfg.lr, total_steps=steps_per_epoch * cfg.epochs, pct_start=0.1)
    scaler = torch.amp.GradScaler("cuda", enabled=amp)

    start_epoch, best, since_best = 0, -1.0, 0
    if cfg.resume and (out / "last.pt").exists():
        st = torch.load(out / "last.pt", map_location="cpu")
        model.load_state_dict(st["model"])
        opt.load_state_dict(st["opt"])
        sched.load_state_dict(st["sched"])
        scaler.load_state_dict(st["scaler"])
        start_epoch, best, since_best = st["epoch"] + 1, st["best"], st["since_best"]
        progress(f"resuming after epoch {st['epoch'] + 1}")

    progress(f"{cfg.arch} on {device} ({'float16' if amp else 'float32'}): "
             f"{len(sim_train)} simulated + {len(real_train)} real train frames, "
             f"{len(val_items)} val; input {size_hw[1]}x{size_hw[0]}, batch {batch} x "
             f"{accumulate} accumulated")
    t0 = time.time()
    log = open(out / "log.jsonl", "a")
    epoch = start_epoch - 1
    for epoch in range(start_epoch, cfg.epochs):
        model.train()
        train_ds.epoch = epoch
        total, n, step = 0.0, 0, 0
        opt.zero_grad(set_to_none=True)
        for k, (x, y) in enumerate(train_dl):
            x, y = x.to(device, non_blocking=True), y.to(device, non_blocking=True)
            with torch.autocast(device.type, dtype=torch.float16, enabled=amp):
                outputs = model(x)
            loss = seg_loss(outputs, y, weight)
            scaler.scale(loss / accumulate).backward()
            total, n = total + loss.detach().item(), n + 1
            if (k + 1) % accumulate == 0 and step < steps_per_epoch:
                scaler.step(opt)
                scaler.update()
                opt.zero_grad(set_to_none=True)
                sched.step()
                step += 1
        val = evaluate(model, val_dl, device, amp)
        minutes = (time.time() - t0) / 60
        row = {"epoch": epoch + 1, "loss": round(total / max(n, 1), 4), "val": val,
               "lr": opt.param_groups[0]["lr"], "minutes": round(minutes, 2)}
        log.write(json.dumps(row) + "\n")
        log.flush()
        score = val["miou"] if val["miou"] is not None else 0.0
        better = score > best
        if better:
            best, since_best = score, 0
            torch.save({"model": model.state_dict(), "arch": cfg.arch, "epoch": epoch + 1,
                        "val": val}, out / "best.pt")
        else:
            since_best += 1
        torch.save({"model": model.state_dict(), "opt": opt.state_dict(),
                    "sched": sched.state_dict(), "scaler": scaler.state_dict(),
                    "epoch": epoch, "best": best, "since_best": since_best}, out / "last.pt")
        progress(f"epoch {epoch + 1}/{cfg.epochs}: loss {row['loss']:.3f}, val mIoU "
                 f"{score:.3f}{' (best)' if better else ''}, blocked called traversable "
                 f"{val['blocked_as_traversable']}, {minutes:.1f} min")
        if since_best >= cfg.patience:
            progress(f"no better for {cfg.patience} epochs: stopping")
            break
        if cfg.max_minutes and minutes >= cfg.max_minutes:
            progress(f"{cfg.max_minutes:g} minutes used: stopping")
            break
    log.close()

    best_state = torch.load(out / "best.pt", map_location="cpu")
    model.load_state_dict(best_state["model"])
    test = None
    if test_items:
        test_dl = _loader(SegFrames(test_items, size_hw, train=False), batch, False, workers,
                          device)
        test = evaluate(model, test_dl, device, amp)
    model = model.to("cpu").eval()
    onnx_path = export_onnx(model, out / "model.onnx", size_hw)
    info = {
        "format": "campus-rover-seg/1", "classes": list(CLASSES), "arch": cfg.arch,
        "input": {"height": size_hw[0], "width": size_hw[1], "view": list(view_hw),
                  "pad": "bottom and right, zeros", "pixels": "RGB 0..1, NCHW; the network "
                  "normalises with the ImageNet mean and std itself"},
        "outputs": {"labels": "int32 (N, H, W) class per pixel",
                    "confidence": "float (N, H, W) softmax of that class"},
        "licence": LICENCES[cfg.arch],
        "data": {"simulated": sim_roots, "real": real_roots, "train_frames": len(train_items),
                 "val_frames": len(val_items), "test_frames": len(test_items),
                 "real_share": cfg.real_share if sim_train and real_train else None},
        "best_epoch": best_state["epoch"], "val": _brief(best_state["val"]),
        "test": _brief(test), "batch": batch, "accumulate": accumulate,
        "device": torch.cuda.get_device_name(device) if device.type == "cuda" else "cpu",
        "minutes": round((time.time() - t0) / 60, 2),
        "trained": dt.datetime.now().isoformat(timespec="seconds"),
        "sha256": _sha256(onnx_path), "config": asdict(cfg),
    }
    (out / "model.json").write_text(json.dumps(info, indent=1))
    return info


def _brief(s: dict | None) -> dict | None:
    return None if s is None else {k: v for k, v in s.items() if k != "confusion"}


def _sha256(path: Path) -> str:
    from .rover.models import sha256_of

    return sha256_of(path)


class _Export(nn.Module):
    """What the rover runs: the class per pixel and how sure the network is."""

    def __init__(self, net: SegNet) -> None:
        super().__init__()
        self.net = net

    def forward(self, x: torch.Tensor):
        prob = F.softmax(self.net(x)[0].float(), dim=1)
        conf, labels = prob.max(dim=1)
        return labels.to(torch.int32), conf


def export_onnx(net: SegNet, path: Path, size_hw) -> Path:
    """ONNX with a free batch size. PyTorch's newer exporter when `onnxscript` is installed
    (opset 18), else its older TorchScript one (opset 17), which PyTorch has deprecated.
    PIDNet drops its training-only heads first."""
    net = net.eval()
    if hasattr(net.core, "augment"):  # pragma: no cover - PIDNet
        net.core.augment = False
    x = torch.rand(1, 3, *size_hw)
    exp = _Export(net).eval()
    names = {"input_names": ["image"], "output_names": ["labels", "confidence"]}
    try:
        import onnxscript  # noqa: F401  (the newer exporter's dependency)
    except ImportError:
        torch.onnx.export(exp, (x,), str(path), opset_version=17, dynamo=False,
                          dynamic_axes={"image": {0: "n"}, "labels": {0: "n"},
                                        "confidence": {0: "n"}}, **names)
    else:
        torch.onnx.export(exp, (x,), str(path), opset_version=18, dynamo=True, verbose=False,
                          dynamic_shapes={"x": {0: torch.export.Dim("n", min=1, max=16)}},
                          **names)
    net.eval()                        # the exporter puts back the mode it found; keep eval
    return Path(path)
