"""The rover's walkway segmentation: scores, padding, and its pixels onto the ground. NumPy
only; the training is in test_segtrain.py."""

import json

import numpy as np
import pytest

from campus_rover.rover.cameras import Mount, Pinhole
from campus_rover.rover.segment import (
    CLASSES,
    IGNORE,
    confusion,
    ground_points,
    pad_to,
    padded_size,
    read_info,
    scores,
)


def test_scores_count_iou_and_the_dangerous_mistakes():
    truth = np.array([[0, 0, 2, 2], [1, 1, 3, IGNORE]])
    pred = np.array([[0, 2, 2, 2], [1, 2, 3, 0]])
    cm = confusion(pred, truth)
    assert cm.sum() == 7                                   # the unlabelled pixel is skipped
    s = scores(cm)
    assert s["iou"]["blocked"] == pytest.approx(0.5)       # 1 right, 1 missed
    assert s["iou"]["traversable"] == pytest.approx(0.5)   # 2 right, 2 extra
    assert s["iou"]["dynamic"] == 1.0
    assert s["blocked_as_traversable"] == 0.5
    assert s["dynamic_as_traversable"] == 0.0
    assert s["miou"] == pytest.approx(np.mean([0.5, 0.5, 0.5, 1.0]))
    assert scores(confusion(np.array([2]), np.array([2])))["iou"]["blocked"] is None


def test_the_view_is_padded_at_the_bottom_to_the_networks_size():
    assert padded_size(360, 640) == (384, 640)
    img = np.ones((360, 640, 3), np.uint8)
    out = pad_to(img, 384, 640)
    assert out.shape == (384, 640, 3) and out[:360].all() and not out[360:].any()
    with pytest.raises(ValueError, match="larger than"):
        pad_to(np.ones((400, 640)), 384, 640)


def test_the_model_file_must_name_the_rovers_classes(tmp_path):
    (tmp_path / "m.onnx").write_bytes(b"")
    with pytest.raises(FileNotFoundError, match="m.json"):
        read_info(tmp_path / "m.onnx")
    (tmp_path / "m.json").write_text(json.dumps({"classes": ["road", "not road"]}))
    with pytest.raises(ValueError, match="not the rover's"):
        read_info(tmp_path / "m.onnx")
    (tmp_path / "m.json").write_text(json.dumps({"classes": list(CLASSES)}))
    assert read_info(tmp_path / "m.onnx")["classes"] == list(CLASSES)


def test_confident_lawn_and_blocked_pixels_land_on_the_ground_ahead():
    view = Pinhole.from_hfov(64.0, 160, 90)
    mount = Mount(0.565, 0.0, 0.7, 0.0, -15.0)
    labels = np.full((90, 160), 2, np.uint8)               # walkway everywhere ...
    labels[60:, :40] = 1                                    # ... lawn bottom left
    labels[60:, 120:] = 0                                   # ... a planter bottom right
    conf = np.full((90, 160), 0.9, np.float32)
    conf[60:, 120:140] = 0.3                                # unsure there: ignored
    xy, level = ground_points(labels, conf, view, mount, step=4)
    assert set(level.tolist()) == {0, 1}                    # walkway adds nothing
    assert (xy[level == 1, 1] > 0).all()                    # lawn: left of the rover
    assert (xy[level == 0, 1] < 0).all()                    # planter: right
    assert (xy[:, 0] > 0.5).all() and (np.hypot(*xy.T) <= 8.0 + 1e-9).all()
    n_all = len(level)
    # a pixel whose depth sees something standing short of the ground is left to the depth
    xy2, level2 = ground_points(labels, conf, view, mount, step=4,
                                depth_z=lambda u, v: np.where(u < 40, 0.8, np.nan))
    assert len(level2) < n_all and not (level2 == 1).any()
