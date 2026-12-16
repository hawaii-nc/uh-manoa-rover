"""Renders for the v6 docs (images/): headless Chromium + three.js, as in v5.

    CHROMIUM=<chrome binary> python cad/renders_v6.py [--v51 <dir with v51.bin/.json>]

Needs assemble_v6.py's output and three.module.min.js (copied from src/campus_rover/viewer/vendor/). The 'what
comes out' picture needs the v5.1 meshes (meshes.write of the v5.1 parts, prefix v51), which come from the Onshape
export; it is skipped without them.
"""
import argparse
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
WORK = os.environ.get("ROVER_V6_WORK", os.path.expanduser("~/rover_v6_work"))
sys.path.insert(0, os.path.join(HERE, "..", "..", "rover_v5", "cad"))
sys.path.insert(0, HERE)

import design_v6 as D  # noqa: E402

RED, GREY, CTX, ORANGE = "#e74c3c", "#c9cdd3", "#e4e7eb", "#e8833a"
REMOVED_V51 = ("raspberry_pi_5", "strip_pi_", "cam_front_", "cam_left", "cam_right", "hood_stereo_pod",
               "hood_stereo_back_cap", "hood_stereo_back_plate", "hood_pod_", "usb_hub_",
               "rs00", "hex_adapter_", "collar_in_", "canable_usb_can", "strip_can",   # v6.1 drive
               "can_terminator")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=os.path.join(WORK, "out"))
    ap.add_argument("--v51", default=None, help="folder with v51.bin / v51.json")
    ap.add_argument("--dest", default=os.path.join(HERE, "..", "images"))
    ap.add_argument("--only", nargs="*", help="render only these images (file names)")
    a = ap.parse_args()
    root = os.path.join(WORK, "render_root")
    rdir = os.path.join(root, "render")
    os.makedirs(rdir, exist_ok=True)
    shutil.copy(os.path.join(HERE, "..", "..", "rover_v5", "cad", "render", "render.html"), rdir)
    shutil.copy(os.path.join(REPO, "src", "campus_rover", "viewer", "vendor", "three.module.min.js"), rdir)
    for ext in (".bin", ".json"):
        shutil.copy(os.path.join(a.src, "v6" + ext), rdir)
        if a.v51 and os.path.exists(os.path.join(a.v51, "v51" + ext)):
            shutil.copy(os.path.join(a.v51, "v51" + ext), rdir)
    meta = {m["name"]: m for m in json.load(open(os.path.join(a.src, "parts.json")))}

    # the lid opened 60 deg, as extra meshes
    import assemble_v6 as A
    import meshes
    from make_files_v6 import read_brep
    lid = {n: A.lid_rotate(read_brep(os.path.join(a.src, "brep", n + ".brep")), 60) for n in A.LID if n in meta}
    meshes.write(lid, os.path.join(rdir, "v6lid60"))

    def it(n, color=None, op=1.0, fit=True, src="render/v6"):
        c = color or meta[n]["color"]
        return {"src": src, "name": n, "color": c, "opacity": op, "fit": fit}

    def full(highlight=True, hide=(), opac=None, fit=None, lid_open=False):
        out = []
        for n, m in meta.items():
            if n.startswith(hide):
                continue
            op = (opac or {}).get(n, 0.22 if n.startswith("tote_") else 1.0)
            f = fit is None or n in fit
            if lid_open and n in lid:
                out.append(it(n, op=op, fit=f, src="render/v6lid60"))
            else:
                out.append(it(n, op=op, fit=f))
        return out

    L, R = "corner_pod_left", "corner_pod_right"
    CAM_L = [round(D.corner_origin(1).X), round(D.corner_origin(1).Y)]
    CAM_R = [round(D.corner_origin(-1).X), round(D.corner_origin(-1).Y)]
    p_up, n_up = D.pod_bolts(*D.pod_poses()["left"])[1]          # the left pod's upper front bolt, inside
    PAD_AT = [round(p_up.X - n_up.X * 6), round(p_up.Y - n_up.Y * 6), round(p_up.Z + 6)]
    PLUG_L = D.usb_plug("left").bounding_box().center()
    RET_L = D.retainer("left").bounding_box().center()
    RET_B = D.retainer("rear").bounding_box().center()
    F, B = [round(D.end_origin(1).X), 0], [round(D.end_origin(-1).X), 0]
    DRIVE = ("gobilda_5203_left", "motor_mount_left", "sonic_hub_left", "hyper_hub_left") + tuple(
        f"screw_m4_hub_left_{k}" for k in range(1, 5))
    specs = [
        {"out": "v6_overview.png", "w": 1500, "h": 1000,
         "title": "Campus Rover v6.1: four RealSense D435i (front, two corners, rear), goBILDA 5203 rear drive",
         "items": full(), "cam": {"dir": [1.0, 0.85, 0.55], "fov": 30, "zoom": 0.95},
         "labels": [{"text": "D435i front", "at": [348, 0, 470]},
                    {"text": f"D435i left ({D.CORNER_YAW:g} deg out)", "at": [*CAM_L, 470]},
                    {"text": "D435i right", "at": [*CAM_R, 470]},
                    {"text": "e-stop", "at": [-250, 110, 570]}]},
        {"out": "v6_rear.png", "w": 1500, "h": 1000,
         "title": "From behind: the rear D435i in the middle of the hood's rear wall",
         "items": full(), "cam": {"dir": [-1.0, -0.7, 0.45], "fov": 30, "zoom": 0.95},
         "labels": [{"text": "D435i rear (looks straight back)", "at": [-348, 0, 470]},
                    {"text": "e-stop", "at": [-250, 110, 570]}]},
        {"out": "v6_front.png", "w": 1500, "h": 800, "title": "Front: three D435i at 450 mm",
         "items": full(fit=("hood_FL", "hood_FR", L, R, "bumper_bar_left", "bumper_bar_right")),
         "cam": {"dir": [1, 0, 0.12], "ortho": True, "zoom": 0.62},
         "labels": [{"text": "D435i front", "at": [348, 20, 462]},
                    {"text": "corner pod L", "at": [350, 200, 488]}, {"text": "corner pod R", "at": [350, -200, 488]}]},
        {"out": "v6_corner_pod.png", "w": 1400, "h": 1000,
         "title": "Front-left corner and front middle: one compact pod per camera, 4x M3 each",
         "items": [it("hood_FL", op=0.35, fit=False), it("hood_ML", op=0.35, fit=False), it("tub_FL", fit=False),
                   it(L), it("depth_cam_left"), it("usb_c_plug_left"), it("camera_retainer_left"),
                   it("end_pod_front", fit=False), it("depth_cam_front", fit=False), it("usb_c_plug_front", fit=False),
                   it("camera_retainer_front", fit=False)],
         "cam": {"dir": [1.0, 1.25, 0.55], "fov": 30, "zoom": 1.25},
         "labels": [{"text": "flange: 4x M3 through the skin and a 3 mm pad", "at": [*CAM_L, 486]},
                    {"text": "RealSense D435i in its housing", "at": [*CAM_L, 462]}]},
        {"out": "v6_corner_pod_inside.png", "w": 1400, "h": 1000,
         "title": "The same from inside (hood faint): a retainer screwed over each camera's back, USB-C plug beside it",
         "items": [it(L), it("depth_cam_left"), it("usb_c_plug_left"), it("camera_retainer_left"), it("end_pod_front"),
                   it("depth_cam_front"), it("usb_c_plug_front"), it("camera_retainer_front"),
                   it("hood_FL", op=0.12, fit=False)],
         "cam": {"dir": [-0.9, -0.55, 0.6], "fov": 30, "zoom": 0.95},
         "labels": [{"text": "front pod: the same housing, 4x M3", "at": [*F, 472]},
                    {"text": "M3 nuts on a 3 mm pad inside the skin", "at": PAD_AT},
                    {"text": "right-angle USB-C plug", "at": [round(PLUG_L.X), round(PLUG_L.Y), round(PLUG_L.Z + 10)]},
                    {"text": "retainer: 2x M3 into nuts in the housing", "at": [round(RET_L.X), round(RET_L.Y),
                                                                                round(RET_L.Z)]}]},
        {"out": "v6_rear_pod.png", "w": 1400, "h": 1000,
         "title": "Rear pod: the same part as the front one, in a new opening in the rear wall",
         "items": [it("hood_RL", op=0.4, fit=False), it("hood_RR", op=0.4, fit=False), it("end_pod_rear"),
                   it("depth_cam_rear"), it("usb_c_plug_rear"), it("camera_retainer_rear"),
                   it("hood_rear_back_plate", fit=False)],
         "cam": {"dir": [-1.0, -0.55, 0.4], "fov": 30, "zoom": 1.0},
         "labels": [{"text": "flange: 4x M3 through the wall", "at": [-349, -56, 478]},
                    {"text": "D435i rear", "at": [*B, 466]}]},
        {"out": "v6_rear_pod_inside.png", "w": 1400, "h": 1000,
         "title": "Rear pod from inside: printed back plate for the nuts, middle rib notched where the camera sits",
         "items": [it("hood_RL", op=0.3, fit=False), it("hood_RR", op=0.3, fit=False), it("end_pod_rear"),
                   it("depth_cam_rear"), it("usb_c_plug_rear"), it("camera_retainer_rear"),
                   it("hood_rear_back_plate")],
         "cam": {"dir": [0.9, 0.55, 0.45], "fov": 30, "zoom": 1.0},
         "labels": [{"text": "hood_rear_back_plate (3 mm, printed)", "at": [-340, 60, 482]},
                    {"text": "rib notched here", "at": [-336, 0, 484]},
                    {"text": "right-angle USB-C plug", "at": [-325, 52, 466]},
                    {"text": "camera retainer", "at": [round(RET_B.X), round(RET_B.Y), round(RET_B.Z)]}]},
        {"out": "v6_bay.png", "w": 1500, "h": 1000,
         "title": "Bay from above (lid, tote and deck beams hidden): AGX Xavier, RoboClaw, VClamp, converters",
         "items": full(hide=("hood_", "tote_", "deck_beam_", "estop", "keeper_", "latch_"),
                       opac={n: 0.35 for n in meta if n.startswith("tub_")},
                       fit=[n for n in meta if n.startswith(("tile_", "floor_"))]),
         "cam": {"dir": [0, 0, 1], "up": [1, 0, 0], "ortho": True, "zoom": 0.62},
         "labels": [{"text": "Jetson AGX Xavier in its tray (I/O face to +x)", "at": [-49, -156, 224]},
                    {"text": "RoboClaw 2x15A", "at": [37, -10, 196]},
                    {"text": "VClamp", "at": [-15, 62, 188]},
                    {"text": "DDR-120C-12 (48 V to 12 V for the motors)", "at": [-85, 195, 190]},
                    {"text": "Pololu D42V55F12 (12 V for the Jetson)", "at": [205, -86, 175]},
                    {"text": "Pololu D42V55F5 (5 V for the USB hub)", "at": [221, -59, 175]},
                    {"text": "battery", "at": [-170, 0, 230]}]},
        {"out": "v6_motor_power.png", "w": 1400, "h": 1000,
         "title": "Motor power on tile T2: RoboClaw 2x15A, VClamp and the DDR-120C-12 in its printed tray",
         "items": [it("roboclaw_2x15a"), it("vclamp"), it("ddr_120c_12"), it("ddr_tray"),
                   *[it(n) for n in meta if n.startswith(("strip_roboclaw", "strip_vclamp"))],
                   it("tile_T2", fit=False), it("battery_48v_example", op=0.3, fit=False),
                   it("batt_stop_front", fit=False)],
         "cam": {"dir": [0.8, -0.7, 1.0], "fov": 30, "zoom": 1.0},
         "labels": [{"text": "RoboClaw 2x15A (UART to the Jetson)", "at": [37, -10, 196]},
                    {"text": "VClamp + resistor (regen)", "at": [-15, 62, 188]},
                    {"text": "DDR-120C-12, strapped in its tray", "at": [-37, 158, 190]}]},
        {"out": "v6_jetson.png", "w": 1400, "h": 1000,
         "title": "Jetson AGX Xavier developer kit in its printed tray, on the bay floor right of tile T2",
         "items": [it("jetson_agx_xavier"), it("agx_tray"), it("tile_T2", fit=False), it("floor_CR", op=0.35, fit=False),
                   it("deck_post_front_right", op=0.4, fit=False), it("deck_post_mid_right", op=0.4, fit=False),
                   it("xt90s_main_key", fit=False)],
         "cam": {"dir": [0.85, 0.55, 0.9], "fov": 30, "zoom": 0.85},
         "labels": [{"text": "DC jack, HDMI, RJ45, eSATAp/USB-A, USB-C, micro-USB (places ASSUMED)",
                     "at": [4, -156, 170]},
                    {"text": "fan", "at": [-49, -156, 224]},
                    {"text": "strap slots, 2x 20 mm straps", "at": [-88, -101, 160]},
                    {"text": "4x M5 through the floor", "at": [9, -138, 158]}]},
        {"out": "v6_usb_hub.png", "w": 1400, "h": 1000,
         "title": "USB hub in its cradle under the middle of the hood roof (seen from below, tote hidden)",
         "items": [it("hood_ML", op=0.35, fit=False), it("hood_MR", op=0.35, fit=False), it("usb_hub"),
                   it("hub_bracket")],
         "cam": {"dir": [0.75, -0.55, -0.6], "up": [0, 0, 1], "fov": 30, "zoom": 0.8},
         "labels": [{"text": "4x USB-A to the cameras (ports ASSUMED)", "at": [22, 60, 510]},
                    {"text": "upstream + 5 V jack: to the Jetson and the 5 V regulator", "at": [-6, 12, 510]},
                    {"text": "printed cradle, 4x M3 through the roof", "at": [-28, 60, 530]},
                    {"text": "rib (36 mm deep): the plugs pass under it", "at": [40, 60, 520]}]},
        {"out": "v6_drive_rear_left.png", "w": 1400, "h": 1000,
         "title": "Rear left: goBILDA 5203 (60 rpm) in a printed mount on the v5.1 drive arm",
         "items": [*[it(n) for n in DRIVE], it("shaft_left", fit=False), it("gland_motor_rear_left", fit=False),
                   it("drive_arm_left", op=0.45, fit=False), it("wheel_left", op=0.25, fit=False),
                   it("floor_RL", op=0.12, fit=False)],
         "cam": {"dir": [-0.7, -1.0, 0.25], "fov": 30, "zoom": 1.15},
         "labels": [{"text": "goBILDA 5203-2402-0100", "at": [-220, 90, 97]},
                    {"text": "motor_mount: plate on the arm's 5x M3 + cradle", "at": [-220, 140, 45]},
                    {"text": "PG13.5 gland", "at": [-250, 160, 180]}]},
        {"out": "v6_drive_coupling.png", "w": 1400, "h": 1000,
         "title": "Coupling: 8 mm REX into the Sonic Hub, 4x M4 into the Hyper Hub on the 1/2 in hex shaft",
         "items": [it("sonic_hub_left"), it("hyper_hub_left"), *[it(f"screw_m4_hub_left_{k}") for k in range(1, 5)],
                   it("shaft_left", op=0.6, fit=False), it("gobilda_5203_left", op=0.35, fit=False),
                   it("motor_mount_left", op=0.35, fit=False), it("drive_arm_left", op=0.2, fit=False),
                   it("hex_spacer_in_left", fit=False), it("bearing_in_left", op=0.6, fit=False)],
         "cam": {"dir": [-1.0, -0.75, 0.45], "fov": 30, "zoom": 1.7},
         "labels": [{"text": "1311 Sonic Hub", "at": [-220, 176, 92]},
                    {"text": "1310 Hyper Hub", "at": [-220, 191, 92]},
                    {"text": "hex shaft, shortened", "at": [-220, 230, 85]}]},
        {"out": "v6_bumper_switch.png", "w": 1400, "h": 1000,
         "title": "Left bumper: roller lever micro switch, roller 0.5 mm behind the bumper bar",
         "items": [it("roller_switch_left"), it("bumper_block_left", op=0.45), it("bumper_bar_left", op=0.35, fit=False),
                   it("bumper_rod_left", fit=False)],
         "cam": {"dir": [0.35, 1.0, 0.45], "fov": 30, "zoom": 0.8},
         "labels": [{"text": "roller", "at": [349, 171, 99]}, {"text": "2x M2.3 holes, 9.5 apart", "at": [337, 171, 110]}]},
        {"out": "v6_lid_open.png", "w": 1500, "h": 1000,
         "title": "Lid open 60 deg: all four camera pods ride on it; checked 5 to 110 deg with no hits",
         "items": full(lid_open=True), "cam": {"dir": [0.9, 1.1, 0.5], "fov": 30, "zoom": 1.0}, "labels": []},
    ]
    if a.v51 and os.path.exists(os.path.join(rdir, "v51.json")):
        names = [m["name"] for m in json.load(open(os.path.join(rdir, "v51.json")))]
        items = []
        for n in names:
            gone = n.startswith(REMOVED_V51)
            see_through = ("hood_", "tub_", "wheel_left", "wheel_insert_", "drive_arm_left",  # rear-left drive
                           "shock_", "pivot_bracket_rear_left", "rail_long_left", "bearing_",
                           "fender_rear_left")
            op = 1.0 if gone else (0.3 if n.startswith(see_through) else 1.0)
            if n.startswith("tote_"):
                continue
            items.append({"src": "render/v51", "name": n, "color": RED if gone else GREY, "opacity": op,
                          "fit": True})
        specs.insert(0, {"out": "v6_removed.png", "w": 1500, "h": 1000,
                         "title": "What comes out of v5.1 (red): Pi 5, webcams and pods, USB hub, RS00 drive, CAN",
                         "items": items, "cam": {"dir": [1.0, 0.85, 0.5], "fov": 30, "zoom": 0.95},
                         "labels": [{"text": "Raspberry Pi 5, CANable + strips", "at": [140, 50, 190]},
                                    {"text": "stereo pod + 2 webcams", "at": [345, 0, 484]},
                                    {"text": "corner pods + webcams", "at": [300, 200, 484]},
                                    {"text": "USB hub + bracket", "at": [-85, 225, 262]},
                                    {"text": "RS00 + skid, hex adapter, collar", "at": [-220, 185, 105]},]})
    import importlib.util
    spec = importlib.util.spec_from_file_location("render_v6", os.path.join(HERE, "render.py"))
    render = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(render)              # this folder's render.py (it takes CHROMIUM), not v5's
    render.ROOT = root
    os.makedirs(a.dest, exist_ok=True)
    if a.only:
        specs = [s for s in specs if s["out"] in a.only]
    render.render_all(specs, a.dest)


if __name__ == "__main__":
    main()
