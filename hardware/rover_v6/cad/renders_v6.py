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
               "hood_stereo_back_cap", "hood_pod_", "usb_hub_")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=os.path.join(WORK, "out"))
    ap.add_argument("--v51", default=None, help="folder with v51.bin / v51.json")
    ap.add_argument("--dest", default=os.path.join(HERE, "..", "images"))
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
    r_pad = D.BR - D.SKIN - D.PAD / 2
    PAD_AT = [round(D.CX + r_pad * 0.7071), round(D.CY + r_pad * 0.7071), 494]
    specs = [
        {"out": "v6_overview.png", "w": 1500, "h": 1000,
         "title": "Campus Rover v6: Jetson Orin Nano, T265 in the middle, depth cameras in the two front corners",
         "items": full(), "cam": {"dir": [1.0, 0.85, 0.55], "fov": 30, "zoom": 0.95},
         "labels": [{"text": "Intel RealSense T265", "at": [348, 0, 466]},
                    {"text": f"depth camera, left ({D.CORNER_YAW:g} deg out)", "at": [*CAM_L, 470]},
                    {"text": "depth camera, right", "at": [*CAM_R, 470]},
                    {"text": "e-stop", "at": [-250, 110, 570]}]},
        {"out": "v6_front.png", "w": 1500, "h": 800, "title": "Front: the three cameras at 450 mm",
         "items": full(fit=("hood_FL", "hood_FR", L, R, "bumper_bar_left", "bumper_bar_right")),
         "cam": {"dir": [1, 0, 0.12], "ortho": True, "zoom": 0.62},
         "labels": [{"text": "T265 (in the old stereo opening)", "at": [348, 20, 462]},
                    {"text": "corner pod L", "at": [350, 200, 488]}, {"text": "corner pod R", "at": [350, -200, 488]}]},
        {"out": "v6_corner_pod.png", "w": 1400, "h": 1000,
         "title": "Front-left corner: printed pod, flange on the hood skin, camera on its 1/4-20 screw",
         "items": [it("hood_FL", op=0.35, fit=False), it("hood_ML", op=0.35, fit=False), it("tub_FL", fit=False),
                   it(L), it("depth_cam_left"), it("t265_pod", fit=False), it("t265", fit=False),
                   it("hood_stereo_back_plate", fit=False)],
         "cam": {"dir": [1.0, 1.25, 0.55], "fov": 30, "zoom": 1.25},
         "labels": [{"text": "flange: 6x M3 through the skin", "at": [344, 125, 477]},
                    {"text": "camera housing (plug room at both ends)", "at": [*CAM_L, 468]}]},
        {"out": "v6_corner_pod_inside.png", "w": 1400, "h": 1000,
         "title": "The same corner from inside (hood hidden): open back for the cable, 1/4-20 hole in the floor",
         "items": [it(L), it("depth_cam_left"), it("t265_pod"), it("t265"), it("hood_stereo_back_plate"),
                   it("hood_FL", op=0.12, fit=False)],
         "cam": {"dir": [-0.9, -0.55, 0.6], "fov": 30, "zoom": 0.95},
         "labels": [{"text": "T265 cradle: 2x M3 into its back", "at": [331, 0, 450]},
                    {"text": "M3 nuts on a 3 mm pad inside the skin, under the flange", "at": PAD_AT},
                    {"text": "existing back plate (kept)", "at": [339, -80, 480]}]},
        {"out": "v6_bay.png", "w": 1500, "h": 1000,
         "title": "Bay from above (lid, tote and deck beams hidden): Jetson on tile T3 where the Pi 5 was",
         "items": full(hide=("hood_", "tote_", "deck_beam_", "estop", "keeper_", "latch_"),
                       opac={n: 0.35 for n in meta if n.startswith("tub_")},
                       fit=[n for n in meta if n.startswith(("tile_", "floor_"))]),
         "cam": {"dir": [0, 0, 1], "up": [1, 0, 0], "ortho": True, "zoom": 0.62},
         "labels": [{"text": "Jetson Orin Nano (I/O edge to +y)", "at": [136, 50, 206]},
                    {"text": "CANable", "at": [125, -11, 177]},
                    {"text": "Pololu D42V55F12 (12 V for the Jetson)", "at": [221, -86, 175]},
                    {"text": "fuse 3 A (Jetson)", "at": [56, -73, 172]},
                    {"text": "battery", "at": [-170, 0, 230]}]},
        {"out": "v6_lid_open.png", "w": 1500, "h": 1000,
         "title": "Lid open 60 deg: the camera pods ride on it; checked 5 to 110 deg with no hits",
         "items": full(lid_open=True), "cam": {"dir": [0.9, 1.1, 0.5], "fov": 30, "zoom": 1.0}, "labels": []},
    ]
    if a.v51 and os.path.exists(os.path.join(rdir, "v51.json")):
        names = [m["name"] for m in json.load(open(os.path.join(rdir, "v51.json")))]
        items = []
        for n in names:
            gone = n.startswith(REMOVED_V51)
            op = 1.0 if gone else (0.3 if n.startswith(("hood_", "tub_")) else 1.0)
            if n.startswith("tote_"):
                continue
            items.append({"src": "render/v51", "name": n, "color": RED if gone else GREY, "opacity": op,
                          "fit": True})
        specs.insert(0, {"out": "v6_removed.png", "w": 1500, "h": 1000,
                         "title": "What comes out of v5.1 (red): Pi 5, 4 webcams and their pods, USB hub",
                         "items": items, "cam": {"dir": [1.0, 0.85, 0.7], "fov": 30, "zoom": 0.95},
                         "labels": [{"text": "Raspberry Pi 5 + strips", "at": [140, 50, 190]},
                                    {"text": "stereo pod + 2 webcams", "at": [345, 0, 484]},
                                    {"text": "corner pods + webcams", "at": [300, 200, 484]},
                                    {"text": "USB hub + bracket", "at": [-85, 225, 262]}]})
    import importlib.util
    spec = importlib.util.spec_from_file_location("render_v6", os.path.join(HERE, "render.py"))
    render = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(render)              # this folder's render.py (it takes CHROMIUM), not v5's
    render.ROOT = root
    os.makedirs(a.dest, exist_ok=True)
    render.render_all(specs, a.dest)


if __name__ == "__main__":
    main()
