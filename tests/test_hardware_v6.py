"""The committed v6 rover files agree with each other (no CAD libraries needed).

hardware/rover_v6 holds the FreeCAD model, the parts list, the checks and the print files,
all written by the scripts in hardware/rover_v6/cad. These tests catch a rebuild that updated
one of them and not the rest.
"""

import importlib.util
import json
import math
import struct
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import pytest

V6 = Path(__file__).resolve().parents[1] / "hardware" / "rover_v6"
GONE = ("raspberry_pi", "cam_front_", "cam_left", "cam_right", "usb_hub_4port", "usb_hub_bracket",
        "hood_stereo_", "hood_pod_", "pololu_d42v55f5_pi", "t265", "rs00", "canable", "strip_can",
        "can_terminator", "hex_adapter_", "collar_in_", "jetson_orin_nano", "strip_jetson_")
CAMERAS = ("depth_cam_front", "depth_cam_left", "depth_cam_right", "depth_cam_rear")
PODS = ("end_pod_front", "corner_pod_left", "corner_pod_right", "end_pod_rear")
PLUGS = ("usb_c_plug_front", "usb_c_plug_left", "usb_c_plug_right", "usb_c_plug_rear")
RETAINERS = ("camera_retainer_front", "camera_retainer_left", "camera_retainer_right",
             "camera_retainer_rear")
NEW = CAMERAS + PLUGS + RETAINERS + (
    "end_pod_front", "end_pod_rear", "hood_rear_back_plate", "corner_pod_left", "corner_pod_right",
    "jetson_agx_xavier", "agx_tray", "usb_hub", "hub_bracket", "pololu_d42v55f5_hub",
    "strip_5v_hub",
    "gobilda_5203_left", "gobilda_5203_right", "motor_mount_left", "motor_mount_right",
    "sonic_hub_left", "sonic_hub_right", "hyper_hub_left", "hyper_hub_right",
    "roboclaw_2x15a", "vclamp", "ddr_120c_12", "ddr_tray")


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


def test_v6_removes_the_pi_webcams_t265_and_rs00_and_adds_the_new_parts(parts):
    assert not [n for n in parts if n.startswith(GONE)]
    assert all(n in parts and parts[n]["new_in_v6"] for n in NEW)
    assert "pololu_d42v55f12_jetson" in parts


def test_checks_pass():
    c = json.loads((V6 / "checks.json").read_text())
    assert c["interference"]["hits_over_1mm3"] == []
    assert c["lid_swing"]["hits_over_1mm3"] == []
    # the only overlap left is v5.1's own drawing: its left shaft turned 15 deg in its bearings
    drawn = {(h["a"], h["b"]) for h in c["interference"]["v5_1_drawing"]["pairs"]}
    assert drawn <= {("shaft_left", "bearing_in_left"), ("shaft_left", "bearing_out_left")}
    assert c["suspension_sweep"]["hits"] == []
    views = {v["camera"]: v for v in c["camera_views"]}
    assert set(views) == set(CAMERAS)
    assert all(v["blocked_pct"] == 0 for v in views.values())
    pods = c["corner_pod_stands_out_mm"]
    assert pods["inside_bumper_line_x"] <= 372


def test_depth_cameras_are_d435_size_and_the_pods_are_cut_to_them(parts):
    """The four cameras are RealSense D435i (90 x 25 x 25 mm), not the 124 mm D455-size box."""
    for name in CAMERAS:
        m = parts[name]
        size = [hi - lo for lo, hi in zip(m["min"], m["max"], strict=True)]
        assert size[1] < 95 and size[2] < 30  # 90 mm long, 8 deg down, the corners 70 deg out
        assert 45 < m["vol_cm3"] < 53  # inside the 52.9 cm3 stadium, less lens rings and threads
    # the pods are not mirror images: the plug room is at the camera's USB end, which faces
    # forward on the left pod and back along the side on the right
    left, right = parts["corner_pod_left"], parts["corner_pod_right"]
    mirror = [right["min"][0], -right["max"][1], right["min"][2],
              right["max"][0], -right["min"][1], right["max"][2]]
    assert max(abs(a - b) for a, b in zip(left["min"] + left["max"], mirror, strict=True)) > 3
    assert max(left["max"][0], right["max"][0]) <= 372  # behind the bumper line
    assert max(left["max"][1], -right["min"][1]) < 347.8  # inside the wheel track


def test_bought_parts_are_drawn_from_their_makers_sizes(parts):
    def size(n):
        return [hi - lo for lo, hi in zip(parts[n]["min"], parts[n]["max"], strict=True)]

    for side in ("left", "right"):
        gb = size(f"gobilda_5203_{side}")  # goBILDA 5203: 125.25 mm body + 23.5 mm REX shaft
        assert gb[1] == pytest.approx(148.75, abs=0.2) and gb[0] == pytest.approx(37.6, abs=0.3)
        assert size(f"hyper_hub_{side}")[1] == pytest.approx(20.0, abs=0.1)
        sw = parts[f"roller_switch_{side}"]
        assert sw["max"][2] - sw["min"][2] == pytest.approx(19.8, abs=0.1)  # Omron SS body height
    for name in ("gland_motor_rear_left", "gland_motor_rear_right", "gland_servo_left",
                 "gland_servo_right"):
        g = parts[name]
        assert g["max"][1] - g["min"][1] == pytest.approx(24.0, abs=0.2)  # PG13.5 hex, 24 AF
    agx = size("jetson_agx_xavier")  # NVIDIA: 105 x 105 x 65 mm, plus connectors 1 mm proud
    assert agx[1] == pytest.approx(105.0, abs=0.1) and agx[2] == pytest.approx(65.0, abs=0.1)
    assert agx[0] == pytest.approx(107.0, abs=0.1)
    reg5, reg12 = size("pololu_d42v55f5_hub"), size("pololu_d42v55f12_jetson")
    assert reg5 == pytest.approx(reg12, abs=0.01)  # the same board family and size
    rc, vc, ddr = size("roboclaw_2x15a"), size("vclamp"), size("ddr_120c_12")
    assert sorted(rc[:2]) == pytest.approx([53.3, 73.7], abs=0.2)  # 2.1 x 2.9 in
    assert sorted(vc[:2]) == pytest.approx([37.0, 47.9], abs=0.2)  # 1.455 x 1.885 in
    assert ddr[0] == pytest.approx(125.2, abs=0.2) and ddr[2] == pytest.approx(32.0, abs=0.2)
    c = json.loads((V6 / "checks.json").read_text())
    assert "5203" in c["interference"]["checked"] and c["interference"]["pairs_tested"] >= 100


def test_drive_couples_the_motor_to_the_wheel_shaft():
    d = json.loads((V6 / "checks.json").read_text())["drive"]
    assert d["rex_engagement_in_sonic_hub_mm"] >= 7.5  # the hub's full 8 mm bore
    assert d["hex_engagement_in_hyper_hub_mm"] >= 15
    assert d["hex_shaft_starts_y"] > d["rex_tip_y"]  # the two shafts do not touch
    assert d["lowest_drive_part_z"] > 40
    rows = json.loads((V6 / "checks.json").read_text())["suspension_sweep"]["rows"]
    assert min(r["lowest_point_z"] for r in rows) > 35  # with the wheel hanging 4 mm


def test_drive_check_is_current_and_says_what_the_60_rpm_motor_can_do():
    mod = _load("drive_check_v6")
    saved = json.loads((V6 / "drive_check.json").read_text())
    now = mod.check()
    for k in ("flat_cruise", "steepest_slope_pulling_away", "lips", "torque_at_current_limit_nm"):
        assert now[k] == saved[k]
    assert saved["can_drive_the_rover"] is True
    # 60 rpm on a 6 in wheel is 0.48 m/s with no load: not the site's walking speed
    assert saved["no_load_speed_mps"] == pytest.approx(0.479, abs=0.002)
    assert saved["reaches_site_speed"] is False
    pull = saved["steepest_slope_pulling_away"]
    assert pull["share_of_stall"] < 0.25 and pull["current_a"] < mod.CURRENT_LIMIT
    assert 2 * mod.CURRENT_LIMIT <= saved["supply_rated_a"]


def test_drive_check_motor_model_on_its_own_numbers():
    mod = _load("drive_check_v6")
    m = mod.motor("5203-2402-0100")
    assert m["t_stall"] == pytest.approx(13.07, abs=0.01)  # 133.2 kg.cm
    free = mod.operating_point(m, 0.0)  # no load: the rated 60 rpm and 0.25 A
    assert free["speed_mps"] == pytest.approx(60 / 60 * math.pi * mod.WHEEL_D, abs=0.001)
    assert free["current_a"] == pytest.approx(0.25)
    stall = mod.operating_point(m, m["t_stall"])  # stalled: no speed, 9.2 A
    assert stall["speed_mps"] == 0 and stall["current_a"] == pytest.approx(9.2)
    assert mod.road_force(0.1, mass=10.0) > mod.road_force(0.0, mass=10.0)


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


def test_pods_clamp_4_mm_of_hood_and_every_bolt_is_reachable():
    a = json.loads((V6 / "assembly_checks.json").read_text())
    bolts = a["pod_bolts"]
    assert len(bolts) == 16 and {b["pod"] for b in bolts} == set(PODS)  # 4x M3 per pod
    for b in bolts:
        assert b["flange_mm"] == pytest.approx(3.0, abs=0.2)
        assert b["inside_mm"] >= 4.0  # 1.2 mm skin + a 3 mm pad or back plate, not the bare skin
        assert b["screw_mm"] <= 12  # M3 x 12 with a washer and a nut
        assert b["hex_key_blocked_by"] == {} and b["nut_driver_blocked_by"] == {}
    for cam in a["depth_cameras"]:
        assert cam["tripod_screw_tool_blocked_by"] == {}
        assert cam["slides_out_backward"] == "free for 120 mm"
    assert {c["camera"] for c in a["depth_cameras"]} == set(CAMERAS)
    assert all(v["push_in"] == "free" for v in a["pods_push_in"].values())
    assert set(a["pods_push_in"]) == set(PODS)
    runs = a["usb_cable_run_m"]
    assert set(runs["runs"]) == set(CAMERAS)
    # the cameras' own 1 m cables reach the hub
    assert all(r * 1.1 <= 1.0 for r in runs["runs"].values())
    assert len(set(runs["ports"].values())) == 4
    assert runs["hub_to_jetson"] * 1.1 <= 2.0  # one 2 m cable over the hinge


def test_the_agx_xavier_sits_in_its_tray_with_room_for_its_plugs_and_fan(parts):
    """The AGX kit is 105 mm square and 65 mm tall: it sits in a printed tray on the bay floor
    beside tile T2, under the tote, with room for a plug at each rear connector."""
    j = json.loads((V6 / "assembly_checks.json").read_text())["jetson"]
    assert j["kit"] == "Jetson AGX Xavier developer kit"
    assert all(v == {} for v in j["rear_plug_room_45mm_blocked_by"].values())
    assert set(j["used_connectors"]) <= set(j["rear_plug_room_45mm_blocked_by"])
    assert j["lift_out"] == "free for 150 mm (tote out)"
    assert j["gap_above_to_tote_mm"] >= j["clear_wanted_mm"]
    tray, kit = parts["agx_tray"], parts["jetson_agx_xavier"]
    assert tray["printed"] and tray["new_in_v6"] and not kit["printed"]
    assert tray["min"][2] == pytest.approx(153.1, abs=0.05)  # on the bay floor


def test_the_usb_hub_hangs_under_the_hood_roof_and_moves_with_the_lid(parts):
    """The AGX has two USB-C and one USB-A, so the four cameras share a powered hub. It hangs
    between the hood roof's ribs, ports below them, on the lid: each camera cable stays on the
    lid and only the hub's cable and its 5 V lead cross the hinge."""
    a = json.loads((V6 / "assembly_checks.json").read_text())
    hub = a["usb_hub"]
    assert all(v == {} for v in hub["usb_a_plug_room_40mm_blocked_by"].values())
    assert len(hub["usb_a_plug_room_40mm_blocked_by"]) == 4
    assert hub["plug_top_below_ribs_mm"] >= 1.0
    assert hub["gap_to_tote_mm"] > 5
    assert parts["hub_bracket"]["printed"] and not parts["usb_hub"]["printed"]
    c = json.loads((V6 / "checks.json").read_text())
    assert "USB hub" in c["lid_swing"]["checked"]
    assert a["usb_cable_run_m"]["five_volt_lead_to_hub"] * 1.1 <= 2.0


def test_every_pod_has_room_for_a_right_angle_usb_c_plug(parts):
    """The plugs are drawn in the model (a 15 x 15 mm head standing out of the port, cable going
    back), so the overlap check and the lid swing cover them as well as the plug check."""
    a = json.loads((V6 / "assembly_checks.json").read_text())
    assert a["usb_c_plug"]["room_past_camera_end_mm"] >= a["usb_c_plug"]["head_checked_mm"][0] + 2
    assert a["usb_c_plug"]["head_checked_mm"][0] >= 15  # the largest makers' head is 14.8 mm
    for cam in a["depth_cameras"]:
        assert cam["right_angle_usb_c_plug_blocked_by"] == {}
        assert cam["usb_c_plug_gap_to_pod_mm"] > 0
    for n in PLUGS:
        assert parts[n]["new_in_v6"] and not parts[n]["printed"]
    c = json.loads((V6 / "checks.json").read_text())
    assert "USB plugs" in c["lid_swing"]["checked"]


def test_every_camera_is_held_by_a_retainer_as_well_as_its_tripod_screw(parts):
    """The housing's back is open so the camera slides in. With the lid open the front and corner
    cameras face up, so a retainer screwed over the back keeps each one in with the 1/4-20 loose."""
    a = json.loads((V6 / "assembly_checks.json").read_text())
    r = a["camera_retainers"]
    play = r["camera_play_mm"]
    assert set(play) == {"forward", "backward", "toward_usb_end", "away_from_usb_end", "up", "down"}
    assert all(v is not None and v < 1.0 for v in play.values())  # boxed in every way
    assert play["backward"] <= 0.3
    assert r["screw_mm_needed"] <= 12 - 0.5  # M3 x 12 with a washer under the head
    assert set(r["pods"]) == set(RETAINERS)
    for ret in r["pods"].values():
        assert len(ret["screws"]) == 2
        for screw in ret["screws"]:
            assert screw["hex_key_blocked_by"] == {}
            assert screw["nut_slides_in_blocked_by"] == {}
        assert ret["gap_to_usb_c_plug_mm"] >= 1.0
        assert ret["gap_to_tote_mm"] > 5
    for n in RETAINERS:
        assert parts[n]["printed"] and parts[n]["new_in_v6"]


def test_pods_are_small_frames_round_the_camera(parts):
    """One design for all four: the housing and a 3 mm flange just round it (v6.1's first corner
    pods wrapped the whole hood corner, 77 cm3; the front pod used the 210 mm stereo-bar flange)."""
    for n in PODS:
        m = parts[n]
        size = sorted(hi - lo for lo, hi in zip(m["min"], m["max"], strict=True))
        assert m["vol_cm3"] < 50
        assert size[2] < 130 and size[1] < 80  # about 123 mm along the camera, 61 to 65 mm tall
    plate = parts["hood_rear_back_plate"]
    assert [hi - lo for lo, hi in zip(plate["min"], plate["max"], strict=True)][1] < 130


def test_slice_report_covers_the_print_files_and_agrees_with_the_mass_estimate():
    table = {t["part"]: t for t in json.loads((V6 / "print" / "print_parts.json").read_text())}
    report = json.loads((V6 / "print" / "slice_report.json").read_text())
    rows = {r["part"]: r for r in report["parts"]}
    assert set(rows) == set(table)
    for name, r in rows.items():
        assert r["part_g"] + r["support_g"] == pytest.approx(r["filament_g"], abs=0.2)
        # est_g is make_files' rough figure before slicing: solid within 1.2 mm of the surface,
        # 20 % filled inside
        assert table[name]["est_g"] == pytest.approx(r["part_g"], rel=0.25)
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
    assert "Jetson AGX Xavier" in text and "Raspberry" not in text and "Orin Nano" not in text
    assert "D42V55F5" in text and "hub" in text
    assert "RoboClaw 2x15A" in text and "D435i" in text
    assert "T265" not in text and "CANable" not in text and "RS00" not in text


def test_review_parts_list_puts_every_part_in_one_row_with_its_source(parts):
    bom = _load("bom_v6")
    rows = bom.bom(list(parts.values()))
    names = [n for r in rows for n in r["parts"]]
    assert sorted(names) == sorted(parts)
    src = {s: {n for r in rows if r["src"] == s for n in r["parts"]} for s in bom.SOURCES}
    have = {"jetson_agx_xavier", "gobilda_5203_left", "gobilda_5203_right"}
    assert src["have"] == set(CAMERAS) | set(PLUGS) | have  # the plugs stand for the owner's cables
    printed = {p["part"] for p in json.loads((V6 / "print" / "print_parts.json").read_text())}
    assert src["print"] == printed
    for n in NEW:  # every new part is owned, bought or printed, never "already on the rover"
        assert n not in src["rover"], n
    bought = {"roboclaw_2x15a", "vclamp", "ddr_120c_12", "usb_hub", "pololu_d42v55f5_hub"}
    assert bought <= src["buy"]
    assert len({(r["src"], r["key"]) for r in rows}) == len(rows)
    assert all(len(row) == 3 and row[0] >= 1 for row in bom.NOT_MODELLED)
    assert bom.base_name("strap_loop_0L") == "strap_loop" and bom.base_name("hood_ML") == "hood"


def test_turntable_has_a_frame_for_every_angle_of_every_set():
    tt = _load("turntable_v6")
    fs = tt.frames()
    spin = tt.SPIN
    assert len(fs) == spin["n"] * sum(len(s["els"]) for s in spin["sets"].values())
    assert len({f for f, _ in fs}) == len(fs)
    assert spin["n"] * spin["step"] == 360
    ai, ei = spin["start"]
    assert 0 <= ai < spin["n"] and all(0 <= ei < len(s["els"]) for s in spin["sets"].values())
    assert {o["lid"] for _, o in fs} == {0, 100}
