"""The committed v6 rover files agree with each other (no CAD libraries needed).

hardware/rover_v6 holds the FreeCAD model, the parts list, the checks and the print files,
all written by the scripts in hardware/rover_v6/cad. These tests catch a rebuild that updated
one of them and not the rest.
"""

import importlib.util
import json
import struct
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import pytest

V6 = Path(__file__).resolve().parents[1] / "hardware" / "rover_v6"
GONE = ("raspberry_pi", "cam_front_", "cam_left", "cam_right", "usb_hub", "hood_stereo_pod",
        "hood_pod_", "pololu_d42v55f5")
NEW = ("t265", "t265_pod", "depth_cam_left", "depth_cam_right", "corner_pod_left",
       "corner_pod_right", "jetson_orin_nano", "strip_jetson_a", "strip_jetson_b")


def _load(name):
    spec = importlib.util.spec_from_file_location(name, V6 / "cad" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def parts():
    return {m["name"]: m for m in json.loads((V6 / "parts.json").read_text())}


def test_freecad_file_holds_the_parts_list(parts):
    with zipfile.ZipFile(V6 / "model" / "campus_rover_v6.FCStd") as z:
        root = ET.fromstring(z.read("Document.xml"))
        names = z.namelist()
    types = {o.get("name"): o.get("type") for o in root.find("Objects").findall("Object")}
    labels = {}
    for o in root.find("ObjectData").findall("Object"):
        if types[o.get("name")] != "Part::Feature":
            continue
        props = {p.get("name"): p for p in o.find("Properties").findall("Property")}
        labels[props["Label"].find("String").get("value")] = props["Shape"].find("Part").get("file")
    assert set(labels) == set(parts)
    assert all(f in names for f in labels.values())


def test_v6_removes_the_pi_and_webcams_and_adds_the_new_parts(parts):
    assert not [n for n in parts if n.startswith(GONE)]
    assert all(n in parts and parts[n]["new_in_v6"] for n in NEW)
    assert "pololu_d42v55f12_jetson" in parts


def test_checks_pass():
    c = json.loads((V6 / "checks.json").read_text())
    assert c["interference"]["hits_over_1mm3"] == []
    assert c["lid_swing"]["hits_over_1mm3"] == []
    views = {v["camera"]: v for v in c["camera_views"]}
    assert views["depth_cam_left"]["blocked_pct"] == 0
    assert views["depth_cam_right"]["blocked_pct"] == 0
    assert views["t265"]["blocked_pct"] < 1
    pods = c["corner_pod_stands_out_mm"]
    assert pods["inside_bumper_line_x"] <= 372


def test_depth_cameras_are_d435_size_and_the_pods_are_cut_to_them(parts):
    """The corner cameras are RealSense D435s (90 x 25 x 25 mm), not the 124 mm D455-size box."""
    for name in ("depth_cam_left", "depth_cam_right"):
        m = parts[name]
        size = [hi - lo for lo, hi in zip(m["min"], m["max"], strict=True)]
        assert size[1] < 95 and size[2] < 30  # 90 mm long, aimed 30 deg out and 8 deg down
        assert 45 < m["vol_cm3"] < 53  # inside the 52.9 cm3 stadium, less lens rings and threads
    # the pods are not mirror images: the plug room is at the camera's USB end, which is the
    # inboard (front) end on the left pod and the outboard end on the right
    left, right = parts["corner_pod_left"], parts["corner_pod_right"]
    assert left["max"][0] > right["max"][0] + 3
    assert max(left["max"][0], right["max"][0]) <= 372  # behind the bumper line


def test_bought_parts_are_drawn_from_their_makers_sizes(parts):
    for side in ("left", "right"):
        rs = parts[f"rs00_{side}"]
        size = [hi - lo for lo, hi in zip(rs["min"], rs["max"], strict=True)]
        assert size[0] == pytest.approx(57.0, abs=0.2) and size[2] == pytest.approx(57.0, abs=0.2)
        assert rs["vol_cm3"] == pytest.approx(123.4, rel=0.03)  # RobStride's own RS00 model
        sw = parts[f"roller_switch_{side}"]
        assert sw["max"][2] - sw["min"][2] == pytest.approx(19.8, abs=0.1)  # Omron SS body height
    for name in ("gland_motor_rear_left", "gland_motor_rear_right", "gland_servo_left",
                 "gland_servo_right"):
        g = parts[name]
        assert g["max"][1] - g["min"][1] == pytest.approx(24.0, abs=0.2)  # PG13.5 hex, 24 AF
    c = json.loads((V6 / "checks.json").read_text())
    assert "RS00" in c["interference"]["checked"] and c["interference"]["pairs_tested"] >= 36


def _stl_box_and_volume(path):
    """Box size (mm) and enclosed volume (cm3) of a binary STL."""
    data = path.read_bytes()
    (n,) = struct.unpack_from("<I", data, 80)
    assert len(data) == 84 + 50 * n and n > 0
    lo, hi = [float("inf")] * 3, [float("-inf")] * 3
    vol = 0.0
    for i in range(n):
        v = struct.unpack_from("<12f", data, 84 + 50 * i)[3:]
        for k in range(3):
            c = v[k::3]
            lo[k], hi[k] = min(lo[k], *c), max(hi[k], *c)
        (ax, ay, az), (bx, by, bz), (cx, cy, cz) = v[0:3], v[3:6], v[6:9]
        vol += (ax * (by * cz - bz * cy) - ay * (bx * cz - bz * cx) + az * (bx * cy - by * cx)) / 6
    return [h - lo_ for lo_, h in zip(lo, hi, strict=True)], vol / 1000


def test_print_files_match_the_table(parts):
    table = json.loads((V6 / "print" / "print_parts.json").read_text())
    printed_v6 = {n for n, m in parts.items() if m["new_in_v6"] and m["printed"]}
    assert {t["part"] for t in table} == printed_v6
    for t in table:
        assert (V6 / "print" / f"{t['part']}.3mf").stat().st_size > 0
        size, vol = _stl_box_and_volume(V6 / "print" / f"{t['part']}.stl")
        assert size == pytest.approx(t["size_mm"], abs=0.6)
        # the print file is the part as modelled now (a hood file fills a 1.5 cm3 inner pocket)
        assert vol == pytest.approx(parts[t["part"]]["vol_cm3"], rel=0.01)
        assert t["fits_256_bed"] and all(s <= 256 for s in size)


def test_corner_pods_clamp_the_hood_pad_and_every_nut_is_reachable():
    a = json.loads((V6 / "assembly_checks.json").read_text())
    bolts = a["corner_pod_bolts"]
    assert len(bolts) == 12
    for b in bolts:
        assert b["hood_mm"] >= 4.0  # 1.2 mm skin + 3 mm pad, not the bare skin
        assert b["nut_driver_blocked_by"] == {}
    for cam in a["depth_cameras"]:
        assert cam["tripod_screw_tool_blocked_by"] == {}
        assert cam["right_angle_usb_c_plug_blocked_by"] == {}


def test_slice_report_covers_the_print_files_and_agrees_with_the_mass_estimate():
    table = {t["part"]: t for t in json.loads((V6 / "print" / "print_parts.json").read_text())}
    report = json.loads((V6 / "print" / "slice_report.json").read_text())
    rows = {r["part"]: r for r in report["parts"]}
    assert set(rows) == set(table)
    for name, r in rows.items():
        assert r["part_g"] + r["support_g"] == pytest.approx(r["filament_g"], abs=0.2)
        assert table[name]["est_g"] == pytest.approx(r["part_g"], rel=0.2)
    total = sum(r["filament_g"] for r in rows.values())
    assert report["total"]["filament_g"] == pytest.approx(total, abs=0.5)


def test_slice_reader_counts_support_and_skips_retracts(tmp_path):
    g = tmp_path / "x.gcode"
    g.write_text(";TYPE:Perimeter\nG1 X1 Y1 E10\nG1 E-0.8\nG1 E0.8\n;TYPE:Support material\n"
                 "G1 X2 Y2 E5\n; total filament used [g] = 0.36\n"
                 "; estimated printing time (normal mode) = 1d 2h 30m 0s\n")
    r = _load("slice_v6").read_gcode(str(g))
    per_mm = 3.14159265 * 0.875 ** 2 * 1.27 / 1000
    assert r["support_g"] == pytest.approx(5 * per_mm, abs=0.05)
    assert r["hours"] == 26.5


def test_freecad_reader_rewrites_huge_fixed_point_numbers():
    fcstd = _load("fcstd")  # stdlib only until it reads a shape
    big = b"2" + b"0" * 100 + b".000000"
    out = fcstd.exponent_form(b"1 0 " + big + b" -" + big + b" 12.5\n")
    assert out == b"1 0 2e+100 -2e+100 12.5\n"


def test_wiring_diagram_is_valid_svg(tmp_path, monkeypatch):
    monkeypatch.setattr("sys.argv", ["wiring_v6.py", str(tmp_path)])
    _load("wiring_v6").main()
    root = ET.parse(tmp_path / "wiring_v6.svg").getroot()
    text = " ".join(t.text or "" for t in root.iter("{http://www.w3.org/2000/svg}text"))
    assert "Jetson Orin Nano" in text and "Raspberry" not in text
