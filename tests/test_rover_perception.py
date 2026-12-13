import json

import numpy as np
import pytest

from campus_rover.rover.detect import (
    COCO80,
    COCO91,
    ROVER_CLASSES,
    Detection,
    decode,
    iou,
    preprocess,
)
from campus_rover.rover.models import (
    ALLOWED_LICENCES,
    MODELS,
    get_model,
    model_path,
    verify,
    write_manifest,
)
from campus_rover.rover.track import GroundKalman, Tracker

# ---- models -------------------------------------------------------------------------------------


def test_every_model_is_permissively_licensed_and_pinned():
    for m in MODELS.values():
        assert m.licence in ALLOWED_LICENCES, m.key            # owner decision: no AGPL
        assert len(m.sha256) == 64 and len(m.revision) == 40
        assert m.url == f"https://huggingface.co/{m.repo}/resolve/{m.revision}/{m.path}"
        assert m.licence_source and m.task in {"detect", "depth"}
    assert get_model("dfine_s").labels == "coco80"
    with pytest.raises(ValueError, match="unknown model"):
        get_model("yolov8s")


def test_missing_and_tampered_models_are_reported(tmp_path):
    assert set(verify(tmp_path).values()) == {"missing"}
    (tmp_path / "dfine_s.onnx").write_bytes(b"not the weights")
    assert verify(tmp_path)["dfine_s"] == "bad checksum"
    with pytest.raises(FileNotFoundError, match="fetch-models rfdetr_nano"):
        model_path("rfdetr_nano", tmp_path)
    man = json.loads(write_manifest(tmp_path, ["dfine_s"], retrieved="2026-12-13").read_text())
    assert man["dfine_s"]["licence"] == "Apache-2.0" and man["dfine_s"]["retrieved"] == \
        "2026-12-13"


# ---- detection ----------------------------------------------------------------------------------


def _logit(p):
    return np.log(p / (1 - p))


def test_coco_tables_agree():
    assert len(COCO80) == 80 and len(COCO91) == 80
    assert COCO91[1] == "person" and COCO91[90] == "toothbrush" and 12 not in COCO91
    assert set(ROVER_CLASSES) <= set(COCO80)
    assert {"person", "wheeled", "vehicle", "animal", "obstacle"} == set(ROVER_CLASSES.values())


def test_decode_keeps_rover_classes_in_pixels_and_drops_carried_bags():
    q, c = 5, 80
    logits = np.full((q, c), _logit(0.01))
    boxes = np.zeros((q, 4))
    logits[0, COCO80.index("person")] = _logit(0.95)
    boxes[0] = [0.5, 0.5, 0.2, 0.8]                       # a person in the middle
    logits[1, COCO80.index("handbag")] = _logit(0.7)
    boxes[1] = [0.5, 0.6, 0.05, 0.1]                      # ... carrying a bag
    logits[2, COCO80.index("bird")] = _logit(0.6)
    boxes[2] = [0.1, 0.9, 0.04, 0.04]                     # a chicken
    logits[3, COCO80.index("toaster")] = _logit(0.9)      # not something the rover cares about
    logits[4, COCO80.index("person")] = _logit(0.5)
    boxes[4] = [0.51, 0.5, 0.2, 0.8]                      # an echo of the first person
    out = decode(logits, boxes, 640, 480, "coco80")
    assert [(d.kind, d.name) for d in out] == [("person", "person"), ("animal", "bird")]
    x1, y1, x2, y2 = out[0].box
    assert (x1, y1, x2, y2) == pytest.approx((256, 48, 384, 432))
    assert out[0].foot == pytest.approx((320, 432))


def test_decode_reads_coco_category_ids_for_rf_detr():
    logits = np.full((2, 91), _logit(0.01))
    logits[0, 1] = _logit(0.9)                            # id 1 = person
    logits[1, 3] = _logit(0.8)                            # id 3 = car
    boxes = np.array([[0.2, 0.5, 0.1, 0.4], [0.7, 0.5, 0.3, 0.2]])
    out = decode(logits, boxes, 100, 100, "coco91")
    assert [d.kind for d in out] == ["person", "vehicle"]


def test_preprocess_matches_the_reference_processing():
    img = np.zeros((480, 640), np.uint8)
    img[:, :320] = 255
    x = preprocess(img, get_model("dfine_s"))
    assert x.shape == (1, 3, 640, 640) and x.dtype == np.float32
    assert x[0, :, 10, 10].tolist() == [1.0, 1.0, 1.0] and x[0, 0, 10, 630] == 0.0
    y = preprocess(np.full((480, 640, 3), 124, np.uint8), get_model("rfdetr_nano"))
    assert y.shape == (1, 3, 384, 384)
    assert y[0, 0, 0, 0] == pytest.approx((124 / 255 - 0.485) / 0.229, abs=1e-5)


def test_iou():
    a = np.array([[0, 0, 10, 10]])
    b = np.array([[0, 0, 10, 10], [5, 0, 15, 10], [20, 20, 30, 30]])
    assert iou(a, b)[0].tolist() == pytest.approx([1.0, 1 / 3, 0.0])


# ---- tracking -----------------------------------------------------------------------------------


def _person(x, score=0.9, w=40, h=120, y=200):
    return Detection((x, y, x + w, y + h), score, "person", "person")


def test_tracker_keeps_ids_through_motion_and_a_weak_frame():
    tr = Tracker()
    first = tr.update([_person(100), _person(400)], 0.0)
    ids = {t.id for t in first}
    assert len(ids) == 2                                  # trusted on the first frame
    for k in range(1, 10):
        out = tr.update([_person(100 + 6 * k), _person(400 - 6 * k)], k / 30)
        assert {t.id for t in out} == ids
    # half hidden: the detector is unsure, the track holds on
    out = tr.update([_person(160, score=0.3), _person(340)], 10 / 30)
    assert {t.id for t in out} == ids
    # a newcomer needs two frames before it counts
    out = tr.update([_person(166), _person(334), _person(560)], 11 / 30)
    assert len(out) == 2
    out = tr.update([_person(172), _person(328), _person(562)], 12 / 30)
    assert len(out) == 3


def test_tracks_are_dropped_after_a_second_unseen_and_classes_do_not_swap():
    tr = Tracker()
    tr.update([_person(100)], 0.0)
    tr.update([], 0.5)
    assert len(tr.tracks) == 1
    tr.update([], 1.6)
    assert tr.tracks == []
    tr.update([_person(100)], 2.0)
    dog = Detection((100, 200, 140, 320), 0.9, "dog", "animal")
    out = tr.update([dog], 2.1)
    assert out == [] or out[0].kind == "animal"
    assert {t.kind for t in tr.tracks} == {"person", "animal"}


def test_ground_filter_learns_a_walking_velocity():
    tr = Tracker()

    def to_ground(feet):
        # pretend the image x is the ground x in centimetres and everyone is 5 m away
        xy = np.stack([feet[:, 0] / 100.0, np.full(len(feet), 5.0)], 1)
        return xy, np.ones(len(feet), bool), np.full(len(feet), 5.0)

    for k in range(30):                                   # 1 s at 30 fps, walking 1.2 m/s
        out = tr.update([_person(100 + 4 * k)], k / 30, to_ground)
    g = out[0].ground
    assert g.velocity[0] == pytest.approx(1.2, abs=0.25) and abs(g.velocity[1]) < 0.2
    ahead, cov = g.at(2.0)
    assert ahead[0] == pytest.approx(g.x[0] + 2 * g.velocity[0])
    assert cov[0, 0] > g.p[0, 0]                         # less sure the further ahead
    assert GroundKalman.range_std(5.0) > GroundKalman.range_std(1.0)


def test_cli_detect_names_the_fetch_command_when_models_are_missing(tmp_path, capsys):
    from PIL import Image

    from campus_rover.cli import main

    img = tmp_path / "a.png"
    Image.new("L", (64, 48)).save(img)
    assert main(["detect", str(img), "--dir", str(tmp_path / "models")]) == 1
    assert "fetch-models dfine_s" in capsys.readouterr().err
