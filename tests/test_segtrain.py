"""Training the walkway segmentation: a tiny synthetic dataset, two epochs on the CPU, the ONNX
export the rover loads. Skipped where PyTorch is not installed (it is not a rover dependency)."""

import json

import numpy as np
import pytest

torch = pytest.importorskip("torch")
pytest.importorskip("torchvision")
pytest.importorskip("onnx")

from campus_rover import segtrain  # noqa: E402
from campus_rover.rover.segment import IGNORE, Segmenter, evaluate_model  # noqa: E402

H, W = 90, 160


def scene(rng):
    """Grey wall on top (blocked), a pale walkway down the middle, green lawn either side,
    a blue person, and a few unlabelled rows of sky."""
    img = np.zeros((H, W, 3), np.uint8)
    lab = np.zeros((H, W), np.uint8)
    img[:] = (120, 120, 125)
    edge = int(rng.integers(30, 40))
    img[edge:] = (60, 150, 60)
    lab[edge:] = 1
    lo, hi = int(rng.integers(50, 65)), int(rng.integers(95, 110))
    img[edge:, lo:hi] = (200, 195, 185)
    lab[edge:, lo:hi] = 2
    px = int(rng.integers(10, 130))
    img[edge - 15:edge + 10, px:px + 12] = (40, 60, 200)
    lab[edge - 15:edge + 10, px:px + 12] = 3
    img[:5] = (200, 220, 255)
    lab[:5] = IGNORE
    noise = rng.normal(0, 6, img.shape)
    return (img + noise).clip(0, 255).astype(np.uint8), lab


def make_dataset(root, n, splits=("train", "val", "test"), seed=0):
    from PIL import Image

    rng = np.random.default_rng(seed)
    (root / "frames").mkdir(parents=True)
    with open(root / "metadata.jsonl", "w") as f:
        for k in range(n):
            img, lab = scene(rng)
            fid = f"f{k:04d}"
            Image.fromarray(img).save(root / "frames" / f"{fid}_rgb.jpg", quality=95)
            Image.fromarray(lab).save(root / "frames" / f"{fid}_trav.png")
            f.write(json.dumps({"id": fid, "split": splits[k % len(splits)]}) + "\n")
    return root


def config(tmp_path, **kw):
    base = dict(out=str(tmp_path / "run"), pretrained=False, epochs=2, batch=4,
                effective_batch=4, workers=0, device="cpu", lr=3e-3, seed=0)
    return segtrain.TrainConfig(**{**base, **kw})


def test_frames_are_padded_and_the_label_keeps_unknown_out_of_the_loss(tmp_path):
    root = make_dataset(tmp_path / "sim", 3)
    items = segtrain.read_items(root, "train")
    x, y = segtrain.SegFrames(items, (96, 160), train=False)[0]
    assert x.shape == (3, 96, 160) and y.shape == (96, 160)
    assert float(x.max()) <= 1.0 and (y[90:] == IGNORE).all() and (y[:5] == IGNORE).all()
    # augmented: zoomed and mirrored, but the label still moves with the image
    xa, ya = segtrain.SegFrames(items, (96, 160), train=True)[0]
    assert set(torch.unique(ya).tolist()) <= {0, 1, 2, 3, IGNORE}
    blue = (xa[2] > 0.6) & (xa[0] < 0.4) & (xa[1] < 0.4)
    assert blue.sum() > 20 and (ya[blue] == 3).float().mean() > 0.8
    w = segtrain.class_weights(items)
    assert w.shape == (4,) and (w >= 0.25).all() and (w <= 4).all()


def test_the_pidnet_style_loss_adds_its_edge_and_auxiliary_terms():
    y = torch.zeros(1, 16, 16, dtype=torch.long)
    y[:, 8:] = 2
    y[:, :2] = IGNORE
    e = segtrain.edges(y)
    assert e[0, 8].all() and e[0, 7].all() and not e[0, 12].any() and not e[0, :2].any()
    main = torch.randn(1, 4, 16, 16)
    one = segtrain.seg_loss([main], y)
    three = segtrain.seg_loss([main, torch.randn(1, 4, 16, 16), torch.randn(1, 1, 16, 16)], y)
    assert float(three) > float(one) > 0


def test_train_two_epochs_export_and_run_it_the_way_the_rover_does(tmp_path):
    sim = make_dataset(tmp_path / "sim", 18)
    real = make_dataset(tmp_path / "real", 9, seed=1)
    info = segtrain.train(config(tmp_path, data=[str(sim)], real=[str(real)]), progress=print)
    run = tmp_path / "run"
    for name in ("best.pt", "last.pt", "log.jsonl", "model.onnx", "model.json"):
        assert (run / name).exists(), name
    assert len((run / "log.jsonl").read_text().splitlines()) == 2
    assert info["input"] == {**info["input"], "height": 96, "width": 160, "view": [90, 160]}
    assert info["data"]["real_share"] == 0.5 and info["data"]["test_frames"] == 3
    assert info["test"]["pixels"] > 0 and info["licence"]["code"].startswith("torchvision")
    assert len(info["sha256"]) == 64

    # the ONNX file gives what the trained network gives
    seg = Segmenter.load(run / "model.onnx")
    from PIL import Image

    img = np.asarray(Image.open(sim / "frames" / "f0000_rgb.jpg").convert("RGB"))
    labels, conf = seg(img)
    assert labels.shape == (H, W) and conf.shape == (H, W) and labels.dtype == np.uint8
    assert (conf > 0).all() and (conf <= 1.0 + 1e-6).all()
    assert seg.view_hw == (H, W)
    net = segtrain.build("lraspp", pretrained=False)
    net.load_state_dict(torch.load(run / "best.pt", map_location="cpu")["model"])
    net.eval()
    x = torch.zeros(1, 3, 96, 160)
    x[0, :, :H] = torch.from_numpy(img.transpose(2, 0, 1) / 255.0)
    with torch.no_grad():
        ref = net(x)[0].argmax(1)[0, :H].numpy()
    assert (labels == ref).mean() > 0.99

    scored = evaluate_model(run / "model.onnx", [str(real)], "test")
    assert scored["frames"] == 3 and scored["miou"] is not None

    # resuming a finished run trains no more and exports again
    again = segtrain.train(config(tmp_path, data=[str(sim)], real=[str(real)], resume=True),
                           progress=print)
    assert again["best_epoch"] == info["best_epoch"]
    assert len((run / "log.jsonl").read_text().splitlines()) == 2


def test_datasets_made_for_different_views_are_refused(tmp_path):
    from PIL import Image

    a = make_dataset(tmp_path / "a", 3)
    b = make_dataset(tmp_path / "b", 3)
    Image.fromarray(np.zeros((40, 60, 3), np.uint8)).save(b / "frames" / "f0000_rgb.jpg")
    with pytest.raises(ValueError, match="disagree on the view size"):
        segtrain.view_size([str(a), str(b)])


def test_cli_train_seg_then_eval_seg(tmp_path, capsys):
    from campus_rover.cli import main

    sim = make_dataset(tmp_path / "sim", 9)
    real = make_dataset(tmp_path / "real", 6, seed=2)
    out = tmp_path / "run"
    assert main(["train-seg", "--data", str(sim), "--real", str(real), "--out", str(out),
                 "--epochs", "1", "--no-pretrained", "--device", "cpu", "--batch", "3",
                 "--effective-batch", "3", "--workers", "0"]) == 0
    printed = capsys.readouterr().out
    assert "best epoch 1" in printed and "real test frames" in printed
    assert main(["eval-seg", "--model", str(out / "model.onnx"), "--data", str(real),
                 "--json", str(tmp_path / "s.json")]) == 0
    assert "2 test frames" in capsys.readouterr().out
    assert json.loads((tmp_path / "s.json").read_text())["frames"] == 2
    assert main(["train-seg", "--out", str(out)]) == 1
    assert "no data" in capsys.readouterr().err
