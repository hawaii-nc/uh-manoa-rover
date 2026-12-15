"""The rover's own five-class detector: registering one trained here, reading its ONNX layout,
and the box dataset it is trained from (pre-labelled, corrected, split by place)."""

import dataclasses
import json

import numpy as np
import pytest

from campus_rover.dataset import CameraSpec
from campus_rover.detlabel import CLASS_LIST, box_dataset, evaluate_boxes, prelabel
from campus_rover.rover.detect import (
    KIND_OF,
    ROVER5,
    Detection,
    Detector,
    class_name,
    output_format,
)
from campus_rover.rover.models import (
    MODELS,
    export_info,
    get_model,
    load_local,
    model_path,
    register_local,
    verify,
)

onnx = pytest.importorskip("onnx")
from onnx import TensorProto, helper, numpy_helper  # noqa: E402


def _const(name, arr):
    return helper.make_node("Constant", [], [name], value=numpy_helper.from_array(arr, name))


def _zero_of(x, dims):
    """Nodes giving a zero tensor of shape (N, 1, ...) from the batch input: constants added
    to it get the batch dimension."""
    return [
        helper.make_node("ReduceMean", [x], ["m"], axes=[1, 2, 3], keepdims=1),
        _const("shape", np.array([-1] + [1] * dims, np.int64)),
        helper.make_node("Reshape", ["m", "shape"], ["mr"]),
        _const("zero", np.array(0.0, np.float32)),
        helper.make_node("Mul", ["mr", "zero"], ["z"]),
    ]


def _save(path, nodes, inputs, outputs):
    graph = helper.make_graph(nodes, "tiny", inputs, outputs)
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 17)])
    model.ir_version = 8
    onnx.checker.check_model(model)
    path.parent.mkdir(parents=True, exist_ok=True)
    onnx.save(model, str(path))
    return path


def detr_onnx(path, logits, boxes, names=("logits", "pred_boxes"), size=384):
    """A network with a DETR head's two outputs whatever the image: (N, Q, C) logits and
    (N, Q, 4) boxes (centre x, centre y, w, h, as fractions)."""
    x = helper.make_tensor_value_info("pixel_values", TensorProto.FLOAT, ["n", 3, size, size])
    nodes = _zero_of("pixel_values", 2) + [
        _const("L", logits[None].astype(np.float32)), _const("B", boxes[None].astype(np.float32)),
        helper.make_node("Add", ["z", "L"], [names[0]]),
        helper.make_node("Add", ["z", "B"], [names[1]])]
    q, c = logits.shape
    outs = [helper.make_tensor_value_info(names[0], TensorProto.FLOAT, ["n", q, c]),
            helper.make_tensor_value_info(names[1], TensorProto.FLOAT, ["n", q, 4])]
    if names[1] == "dets":                      # RF-DETR's export lists the boxes first
        outs = outs[::-1]
    return _save(path, nodes, [x], outs)


def deploy_onnx(path, labels, boxes_xyxy, scores, size=640):
    """The D-FINE deploy layout: inputs `images`, `orig_target_sizes` (w, h); outputs class
    index, boxes in the pixels of those sizes, scores."""
    x = helper.make_tensor_value_info("images", TensorProto.FLOAT, ["n", 3, size, size])
    sizes = helper.make_tensor_value_info("orig_target_sizes", TensorProto.INT64, ["n", 2])
    q = len(scores)
    nodes = _zero_of("images", 1) + [
        helper.make_node("Cast", ["orig_target_sizes"], ["sf"], to=TensorProto.FLOAT),
        helper.make_node("Concat", ["sf", "sf"], ["s4"], axis=1),
        _const("ax", np.array([1], np.int64)),
        helper.make_node("Unsqueeze", ["s4", "ax"], ["s4u"]),
        _const("NB", np.asarray(boxes_xyxy, np.float32)[None]),
        helper.make_node("Mul", ["s4u", "NB"], ["boxes"]),
        _const("S", np.asarray(scores, np.float32)[None]),
        helper.make_node("Add", ["z", "S"], ["scores"]),
        _const("LB", np.asarray(labels, np.float32)[None]),
        helper.make_node("Add", ["z", "LB"], ["lf"]),
        helper.make_node("Cast", ["lf"], ["labels"], to=TensorProto.INT64)]
    outs = [helper.make_tensor_value_info("labels", TensorProto.INT64, ["n", q]),
            helper.make_tensor_value_info("boxes", TensorProto.FLOAT, ["n", q, 4]),
            helper.make_tensor_value_info("scores", TensorProto.FLOAT, ["n", q])]
    return _save(path, nodes, [x, sizes], outs)


def five_class_rfdetr(path):
    logits = np.full((4, 6), -6.0)
    logits[0, 1] = 3.0                           # person
    logits[1, 5] = 2.0                           # obstacle
    logits[2, 0] = 4.0                           # index 0 names nothing
    boxes = np.array([[0.5, 0.5, 0.2, 0.6], [0.2, 0.8, 0.1, 0.1], [0.5, 0.5, 0.5, 0.5],
                      [0.1, 0.1, 0.1, 0.1]])
    return detr_onnx(path, logits, boxes, names=("labels", "dets"))


# ---- models trained here ------------------------------------------------------------------------


def test_class_names_by_index():
    assert CLASS_LIST == ("", *ROVER5)
    assert class_name(0, CLASS_LIST) is None and class_name(1, CLASS_LIST) == "person"
    assert class_name(9, CLASS_LIST) is None and class_name(0, "coco80") == "person"
    assert KIND_OF["wheeled"] == "wheeled" and KIND_OF["e-scooter"] == "wheeled"
    assert KIND_OF["golf cart"] == "vehicle" and KIND_OF["bench"] == "obstacle"
    with pytest.raises(ValueError, match="none of the detector layouts"):
        output_format(["output0"])
    assert output_format(["labels", "boxes", "scores"]) == "deploy"
    assert output_format(["dets", "labels"]) == "rfdetr"


def test_a_five_class_rfdetr_export_registered_here_finds_the_rovers_classes(tmp_path):
    models = tmp_path / "models"
    src = five_class_rfdetr(tmp_path / "run" / "inference_model.onnx")
    m = register_local(src, "rover5", "rfdetr_nano", CLASS_LIST, models, today="2026-12-15")
    assert (m.input_hw, m.normalize, m.labels, m.licence) == ((384, 384), True, "list",
                                                              "Apache-2.0")
    assert m.url == "" and "rfdetr_nano" in m.licence_source
    rec = json.loads((models / "local.json").read_text())["rover5"]
    assert rec["registered"] == "2026-12-15" and rec["class_names"][1] == "person"
    assert load_local(models)["rover5"] == m and get_model("rover5", models) == m
    with pytest.raises(ValueError, match="unknown model"):
        get_model("rover5")                       # only with the folder it is registered in

    det = Detector.load("rover5", models)
    assert det.format == "rfdetr"
    got = det(np.zeros((100, 200, 3), np.uint8))
    assert sorted(d.kind for d in got) == ["obstacle", "person"]
    person = next(d for d in got if d.kind == "person")
    assert person.box == pytest.approx((80.0, 20.0, 120.0, 80.0))
    assert person.score == pytest.approx(1 / (1 + np.exp(-3.0)))
    two = det.batch([np.zeros((100, 200, 3), np.uint8), np.zeros((50, 100, 3), np.uint8)])
    assert [len(d) for d in two] == [2, 2]
    assert next(d for d in two[1] if d.kind == "person").box == pytest.approx((40, 10, 60, 40))

    assert verify(models)["rover5"] == "ok"
    (models / "rover5.onnx").write_bytes(b"changed")
    assert verify(models)["rover5"] == "bad checksum"
    (models / "rover5.onnx").unlink()
    with pytest.raises(FileNotFoundError, match="register-model"):
        model_path("rover5", models)


def test_a_dfine_deploy_export_scales_its_boxes_to_each_image(tmp_path):
    models = tmp_path / "models"
    src = deploy_onnx(tmp_path / "model.onnx", labels=[1, 3, 2],
                      boxes_xyxy=[[0.1, 0.2, 0.3, 0.6], [0.0, 0.0, 1.0, 1.0],
                                  [0.5, 0.5, 0.9, 0.9]], scores=[0.9, 0.2, 0.7])
    register_local(src, "rover5_dfine", "dfine_s", CLASS_LIST, models)
    det = Detector.load("rover5_dfine", models)
    assert det.format == "deploy" and det.sizes_input == "orig_target_sizes"
    a, b = det.batch([np.zeros((100, 200, 3), np.uint8), np.zeros((50, 80, 3), np.uint8)])
    assert {d.kind: d.box for d in a} == {"person": pytest.approx((20, 20, 60, 60)),
                                          "wheeled": pytest.approx((100, 50, 180, 90))}
    assert {d.kind: d.box for d in b}["person"] == pytest.approx((8, 10, 24, 30))
    assert det(np.zeros((100, 200, 3), np.uint8)) == a          # one at a time, the same


def test_the_hugging_face_layout_still_reads_coco(tmp_path):
    logits = np.full((2, 80), -6.0)
    logits[0, 0] = 3.0                                          # person
    logits[1, 56] = 3.0                                         # chair
    boxes = np.array([[0.5, 0.5, 0.2, 0.6], [0.2, 0.9, 0.1, 0.1]])
    path = detr_onnx(tmp_path / "m.onnx", logits, boxes, size=640)
    det = Detector(get_model("dfine_s"), path)
    assert det.format == "hf"
    got = det(np.zeros((100, 200, 3), np.uint8))
    assert {(d.name, d.kind) for d in got} == {("person", "person"), ("chair", "obstacle")}


def test_registering_refuses_what_the_rover_must_not_run(tmp_path, monkeypatch):
    src = five_class_rfdetr(tmp_path / "m.onnx")
    with pytest.raises(ValueError, match="pinned model"):
        register_local(src, "dfine_s", "dfine_s", CLASS_LIST, tmp_path)
    with pytest.raises(ValueError, match="letters, digits"):
        register_local(src, "my model", "dfine_s", CLASS_LIST, tmp_path)
    with pytest.raises(ValueError, match="not a detector"):
        register_local(src, "x", "depth_anything_v2_small", CLASS_LIST, tmp_path)
    monkeypatch.setitem(MODELS, "yolo_agpl", dataclasses.replace(
        MODELS["dfine_s"], key="yolo_agpl", licence="AGPL-3.0"))
    with pytest.raises(ValueError, match="the rover takes"):
        register_local(src, "x", "yolo_agpl", CLASS_LIST, tmp_path)
    with pytest.raises(ValueError, match="no class names"):
        register_local(src, "x", "dfine_s", ["", ""], tmp_path)
    with pytest.raises(FileNotFoundError):
        register_local(tmp_path / "none.onnx", "x", "dfine_s", CLASS_LIST, tmp_path)
    assert not (tmp_path / "local.json").exists()


def with_rfdetr_metadata(path, names, means=(0.485, 0.456, 0.406), size=384):
    """What RF-DETR 1.13's exporter writes into the file (`rfdetr_inference`)."""
    model = onnx.load(str(path))
    meta = model.metadata_props.add()
    meta.key = "rfdetr_inference"
    meta.value = json.dumps({
        "schema_version": 1, "format": "onnx", "task": "detect",
        "input_shape": [-1, 3, size, size], "outputs": {"pred_boxes": "dets",
                                                        "pred_logits": "labels"},
        "means": list(means), "stds": [0.229, 0.224, 0.225], "class_names": list(names),
        "num_classes": len(names), "num_select": 4, "box_format": "cxcywh_normalized"})
    onnx.save(model, str(path))
    return path


def test_an_rfdetr_export_that_names_its_classes_is_taken_at_its_word(tmp_path):
    # RF-DETR remaps a custom dataset's categories to 0-based indices: person is 0 here
    logits = np.full((2, 5), -6.0)
    logits[0, 0] = 3.0
    boxes = np.array([[0.5, 0.5, 0.2, 0.6], [0.1, 0.1, 0.1, 0.1]])
    src = with_rfdetr_metadata(detr_onnx(tmp_path / "inference_model.onnx", logits, boxes,
                                         names=("labels", "dets")), ROVER5)
    info = export_info(src)
    assert info["class_names"] == ROVER5 and info["input_hw"] == (384, 384)
    assert info["normalize"] is True and info["outputs"] == ("labels", "dets")
    models = tmp_path / "models"
    m = register_local(src, "rover5", "rfdetr_nano", None, models)
    assert m.class_names == ROVER5 and m.outputs == ("labels", "dets")
    det = Detector.load("rover5", models)
    assert det.format == "named"
    assert [d.kind for d in det(np.zeros((100, 200, 3), np.uint8))] == ["person"]
    with pytest.raises(ValueError, match="leave the class list out"):
        register_local(src, "rover5", "rfdetr_nano", CLASS_LIST, models)
    odd = with_rfdetr_metadata(detr_onnx(tmp_path / "odd.onnx", logits, boxes,
                                         names=("labels", "dets")), ROVER5, means=(0.5,) * 3)
    with pytest.raises(ValueError, match="ImageNet's or none"):
        register_local(odd, "odd", "rfdetr_nano", None, models)
    plain = five_class_rfdetr(tmp_path / "plain.onnx")
    assert export_info(plain) == {}
    with pytest.raises(ValueError, match="does not name its classes"):
        register_local(plain, "plain", "rfdetr_nano", None, models)


def test_cli_register_model(tmp_path, capsys):
    from campus_rover.cli import main

    src = five_class_rfdetr(tmp_path / "inference_model.onnx")
    models = tmp_path / "models"
    assert main(["register-model", str(src), "--key", "rover5", "--base", "rfdetr_nano",
                 "--dir", str(models)]) == 0
    out = capsys.readouterr().out
    assert "reads as a rfdetr export" in out and "'person'" in out
    assert "does not name its classes: taking" in out          # the D-FINE convention
    bad = tmp_path / "bad.onnx"
    detr_onnx(bad, np.zeros((2, 6)), np.zeros((2, 4)), names=("out_a", "out_b"))
    assert main(["register-model", str(bad), "--key", "bad", "--base", "rfdetr_nano",
                 "--dir", str(models)]) == 1
    assert "none of the detector layouts" in capsys.readouterr().err


# ---- boxes to correct, and the dataset ----------------------------------------------------------


def _camera():
    return CameraSpec(hfov_deg=64.0, width=160, height=90, height_m=0.7,
                      cameras=[{"name": "front"}])


def _recording(root, frames=8):
    from PIL import Image

    root.mkdir(parents=True)
    run = "20261215_101500"
    with open(root / "frames.jsonl", "w") as f:
        for n in range(frames):
            fid = f"{run}_{n + 1:06d}_front"
            Image.fromarray(np.full((90, 160, 3), 20 * n, np.uint8)).save(root / f"{fid}_rgb.jpg")
            f.write(json.dumps({"id": fid, "run": run, "t": 2.0 * n, "camera": "front",
                                "rgb": f"{fid}_rgb.jpg", "odom": [0.0, 0.0, 0.0],
                                "pose": [1000.0 + 100.0 * n, 500.0, 0.0]}) + "\n")
    return root


class _Teacher:
    score_threshold = 0.3

    def __call__(self, img):
        return [Detection((10.0, 10.0, 40.0, 80.0), 0.9, "person", "person"),
                Detection((100.0, 60.0, 130.0, 95.0), 0.6, "bench", "obstacle"),
                Detection((170.0, 10.0, 190.0, 20.0), 0.5, "car", "vehicle")]   # off the image


def test_prelabel_then_correct_then_split_by_place(tmp_path):
    rec = _recording(tmp_path / "rec")
    pre = tmp_path / "pre"
    s = prelabel(rec, _camera(), pre, _Teacher())
    assert s["images"] == 8 and s["boxes"] == 16
    assert s["by_class"] == {"person": 8, "wheeled": 0, "vehicle": 0, "animal": 0,
                             "obstacle": 8}
    assert s["split_counts"] == {"train": 6, "val": 1, "test": 1}
    coco = json.loads((pre / "annotations.json").read_text())
    assert [c["name"] for c in coco["categories"]] == list(ROVER5)
    bench = [a for a in coco["annotations"] if a["category_id"] == 5][0]
    assert bench["bbox"] == [100.0, 60.0, 30.0, 30.0]           # clipped to the 90 px view
    meta = [json.loads(line) for line in (pre / "images.jsonl").read_text().splitlines()]
    assert meta[0]["teacher"][1]["name"] == "bench" and "People are" in \
        (pre / "README.md").read_text()

    # what a labelling tool gives back: its own names, paths and ids, boxes fixed by a person
    first = coco["images"][0]["id"]
    coco["annotations"] = [a for a in coco["annotations"] if a["image_id"] != first]
    coco["categories"] = [{"id": 1, "name": "Person"}, {"id": 5, "name": "cone"},
                          {"id": 7, "name": "golf_cart"}]
    coco["annotations"].append({"id": 999, "image_id": coco["images"][1]["id"],
                                "category_id": 7, "bbox": [50, 30, 40, 20], "area": 800,
                                "iscrowd": 0})
    for im in coco["images"]:
        im["file_name"] = "images/" + im["file_name"]
    fixed = tmp_path / "instances_default.json"
    fixed.write_text(json.dumps(coco))

    out = tmp_path / "boxes"
    d = box_dataset(pre, out, fixed)
    assert d["images"] == {"train": 6, "valid": 1, "test": 1} and d["corrected"]
    total = {k: sum(c[k] for c in d["boxes"].values()) for k in ROVER5}
    assert total == {"person": 7, "wheeled": 0, "vehicle": 1, "animal": 0, "obstacle": 7}
    assert sum(d["empty_images"].values()) == 1
    for split in ("train", "valid", "test"):
        ann = json.loads((out / split / "_annotations.coco.json").read_text())
        assert [c["id"] for c in ann["categories"]] == [1, 2, 3, 4, 5]
        for im in ann["images"]:
            assert (out / split / im["file_name"]).exists()
        ids = {im["id"] for im in ann["images"]}
        assert all(a["image_id"] in ids for a in ann["annotations"])
    by_place = {m["file_name"]: m["split"] for m in meta}
    test = json.loads((out / "test" / "_annotations.coco.json").read_text())
    assert [by_place[im["file_name"]] for im in test["images"]] == ["test"]

    coco["categories"].append({"id": 8, "name": "tree"})
    fixed.write_text(json.dumps(coco))
    with pytest.raises(ValueError, match=r"\['tree'\] are not classes the rover knows"):
        box_dataset(pre, tmp_path / "x", fixed)
    coco["categories"].pop()
    coco["images"].append({"id": 555, "file_name": "elsewhere.jpg", "width": 160,
                           "height": 90})
    fixed.write_text(json.dumps(coco))
    with pytest.raises(ValueError, match="not in"):
        box_dataset(pre, tmp_path / "x", fixed)


class _Finder:
    """Finds every person (twice: the second is a false box) and no obstacle."""

    score_threshold = 0.4

    def __call__(self, img):
        return [Detection((12.0, 12.0, 40.0, 80.0), 0.9, "person", "person"),
                Detection((11.0, 10.0, 40.0, 79.0), 0.8, "person", "person")]


def test_a_detector_is_scored_on_what_it_finds(tmp_path):
    pre = tmp_path / "pre"
    prelabel(_recording(tmp_path / "rec"), _camera(), pre, _Teacher())
    box_dataset(pre, tmp_path / "boxes")
    s = evaluate_boxes(_Finder(), tmp_path / "boxes", "train")
    assert s["images"] == 6 and s["false_per_image"] == 1.0
    assert s["classes"]["person"] == {"truth": 6, "found": 6, "false": 6, "recall": 1.0}
    assert s["classes"]["obstacle"] == {"truth": 6, "found": 0, "false": 0, "recall": 0.0}
    assert s["classes"]["animal"]["recall"] is None
    with pytest.raises(FileNotFoundError, match="box-dataset"):
        evaluate_boxes(_Finder(), tmp_path / "none")


def test_cli_eval_boxes(tmp_path, capsys):
    from campus_rover.cli import main

    pre = tmp_path / "pre"
    prelabel(_recording(tmp_path / "rec"), _camera(), pre, _Teacher())
    box_dataset(pre, tmp_path / "boxes")
    models = tmp_path / "models"
    register_local(five_class_rfdetr(tmp_path / "m.onnx"), "rover5", "rfdetr_nano",
                   CLASS_LIST, models)
    assert main(["eval-boxes", "rover5", "--data", str(tmp_path / "boxes"), "--dir",
                 str(models), "--json", str(tmp_path / "s.json")]) == 0
    out = capsys.readouterr().out
    assert "rover5: 1 test images" in out and "person    found    0 of 1" in out
    assert json.loads((tmp_path / "s.json").read_text())[0]["model"] == "rover5"
    assert main(["eval-boxes", "rover5", "--data", str(tmp_path / "none"), "--dir",
                 str(models)]) == 1


def test_cli_box_dataset_and_prelabel_say_what_is_missing(sites_dir, tmp_path, capsys):
    from campus_rover.cli import main

    rec = _recording(tmp_path / "rec", frames=2)
    prelabel(rec, _camera(), tmp_path / "pre", _Teacher())
    assert main(["box-dataset", "--prelabel", str(tmp_path / "pre"), "--out",
                 str(tmp_path / "boxes"), "--link"]) == 2           # two places: no valid/test
    io = capsys.readouterr()
    assert "uncorrected" in io.out and "record more places" in io.err
    assert main(["box-dataset", "--prelabel", str(tmp_path / "none"), "--out",
                 str(tmp_path / "b2")]) == 1
    assert "run `campus-rover prelabel` first" in capsys.readouterr().err
    assert main(["--sites-dir", str(sites_dir), "prelabel", "--site", "demo_campus", "--frames",
                 str(tmp_path / "none"), "--out", str(tmp_path / "p2")]) == 1
    assert "frames.jsonl is missing" in capsys.readouterr().err
