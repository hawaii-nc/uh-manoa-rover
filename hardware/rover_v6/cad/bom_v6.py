"""Where each part of the v6.1 model comes from: the parts list the review page shows beside the model.

Every part in parts.json falls in one row, and every row has one source:

    have   the owner has it (the Jetson AGX Xavier kit, the four D435i and their USB-C cables, the two 5203s)
    buy    to buy (BUILD_GUIDE.md, section 1b; prices as read on the sellers' pages on 2026-12-15)
    print  to print for v6.1 (BUILD_GUIDE.md, section 1c; print/print_parts.json)
    rover  already on a v5.1 rover, kept as it is

NOT_MODELLED lists what section 1b buys that the model does not draw (cables, connectors, the SSD).
"""
import re

SOURCES = ("have", "buy", "print", "rover")

# (pattern on the part name, row key, label, source, note). First match wins.
RULES = [
    (r"jetson_agx_xavier$", "jetson", "Jetson AGX Xavier developer kit", "have", "on its tray, right of tile T2"),
    (r"depth_cam_", "d435i", "Intel RealSense D435i", "have", "front, both front corners, rear"),
    (r"usb_c_plug_", "usb_cable", "USB-C cable, camera to hub", "have",
     "your own; each camera is under 1 m from the hub. Drawn as a right-angle plug's head, which the pods leave "
     "room for: a straight plug needs about 20 mm more"),
    (r"usb_hub$", "usb_hub", "Powered 4-port USB 3.0 hub, 5 V DC in", "buy",
     "about $40, e.g. RSHTECH, with a switch per port; its size is ASSUMED: the cradle takes 42 x 87 x 21 mm"),
    (r"pololu_d42v55f5_hub$", "d42v55f5", "Pololu D42V55F5, 5 V for the USB hub", "buy",
     "$47.95 (#5571); the v5.1 rover's Pi regulator, if you still have it"),
    (r"gobilda_5203_", "motor", "goBILDA 5203-2402-0100 motor, 60 rpm", "have", "one per rear wheel"),
    (r"roboclaw_2x15a$", "roboclaw", "RoboClaw 2x15A motor controller", "buy",
     "$99.95, on backorder at Pololu: order it first"),
    (r"vclamp$", "vclamp", "Basicmicro VClamp", "buy", "$19.95, with a 6.8 Ω 50 W brake resistor"),
    (r"pololu_d42v55f12_", "d42v55f12", "Pololu D42V55F12, 12 V for the Jetson", "buy",
     "$47.95; in the v5.1 D42V55F5's place"),
    (r"ddr_120c_12$", "ddr", "Mean Well DDR-120C-12, 48 V to 12 V for the motors", "buy", "about $69"),
    (r"sonic_hub_", "sonic_hub", "goBILDA Sonic Hub, 8 mm REX bore", "buy", "$7.99 each, on the motor shaft"),
    (r"hyper_hub_", "hyper_hub", "goBILDA Hyper Hub, 1/2 in hex bore", "buy", "$7.99 each, on the wheel shaft"),
    (r"screw_m4_hub_", "screw_m4_hub", "M4 x 16 socket head, Sonic Hub to Hyper Hub", "buy", "4 per side"),
    (r"corner_pod_", "corner_pod", "Corner camera pod", "print",
     "about 5 h and 67 g each; left and right are not mirror images"),
    (r"end_pod_", "end_pod", "End camera pod, front and rear", "print", "4.1 h and 60 g each; the same shape"),
    (r"hood_F[LR]$", "hood_front", "Hood front section", "print",
     "reprint: corner openings and a 3 mm pad; needs a 256 mm bed"),
    (r"hood_R[LR]$", "hood_rear", "Hood rear section", "print",
     "print, or cut your v5.1 sections for the rear camera"),
    (r"hood_rear_back_plate$", "rear_back_plate", "Rear pod back plate", "print", "0.7 h, flat"),
    (r"camera_retainer_", "camera_retainer", "Camera retainer", "print",
     "0.6 h and 9 g each, all four the same; closes the back of a camera housing with 2x M3 x 12"),
    (r"motor_mount_", "motor_mount", "5203 motor mount", "print", "5 walls, 40 % infill: it carries the torque"),
    (r"ddr_tray$", "ddr_tray", "Converter tray", "print", "2.6 h, flat"),
    (r"agx_tray$", "agx_tray", "AGX Xavier tray", "print", "flat; two hook-and-loop straps hold the kit"),
    (r"hub_bracket$", "hub_bracket", "USB hub cradle, under the hood roof", "print", "4x M3 through the roof"),
    (r"strip_(roboclaw_|vclamp_|5v_hub)", "strip_v61", "Slot strip for the RoboClaw, VClamp or 5 V regulator",
     "print", "about 0.5 h each, flat"),
    (r"shaft_(left|right)$", "shaft", "1/2 in hex wheel shaft", "rover", "shorten each by 15 mm at its inner end"),
    (r"tote_\d", "tote", "Tote, 544 x 376 x 226 mm", "rover", "the model's shape is a placeholder"),
    (r"battery_48v_", "battery", "48 V battery", "rover", "drawn at an example size"),
    (r"fuse_jetson_", "fuse_jetson", "Fuse, 3 A 58 V", "rover",
     "now feeds both regulators: 12 V for the Jetson, 5 V for the hub (about 1.3 A together)"),
]

LABELS = {  # labels for the rows of parts kept from v5.1; anything else is named after its part
    "608zz": "608ZZ bearing", "bearing": "Wheel shaft bearing", "c_hub": "Steering C-hub",
    "collar": "Shaft collar", "drive_arm": "Rear drive arm", "front_wheel": "Front wheel", "wheel": "Rear wheel",
    "hex_spacer": "1/2 in hex spacer", "knuckle": "Steering knuckle", "nut_m8": "M8 nut",
    "pivot_bearing": "Pivot bearing", "pivot_bracket": "Pivot bracket", "pivot_hub": "Pivot hub",
    "pivot_rod": "Pivot rod", "pushrod": "Steering pushrod", "rod_collar": "Pivot rod collar",
    "rod_support": "Pivot rod support", "roll_stop": "Roll stop", "screw_m5": "M5 screw", "screw_m8": "M8 screw",
    "servo_horn": "Servo horn", "servo": "Steering servo", "shock_body": "Rear shock, body",
    "shock_shaft": "Rear shock, shaft", "stub_axle": "Front stub axle", "washer_m8": "M8 washer",
    "wheel_insert": "Wheel insert", "batt_stop": "Battery stop", "deck_beam": "Deck beam",
    "deck_post": "Deck post", "shock_tower": "Shock tower", "strap": "Battery strap", "strap_loop": "Strap loop",
    "tile": "Bay floor tile", "strip_12v": "Slot strip, 12 V", "strip_imu": "Slot strip, IMU",
    "strip_ls": "Slot strip, level shifter", "strip_pca": "Slot strip, PCA9685",
    "strip_servo": "Slot strip, servo regulator", "bay_fan_40mm": "Bay fan, 40 mm",
    "charge_socket": "Charge socket", "estop_button": "E-stop button", "estop_contact_block": "E-stop contact block",
    "fuse_charge_5A_58V": "Fuse, 5 A 58 V, charge", "fuse_main_15A_58V": "Fuse, 15 A 58 V, main",
    "gland_motor": "Cable gland, motor", "gland_servo": "Cable gland, servo", "imu_bno085": "BNO085 IMU",
    "level_shifters": "74AHCT125 level shifter", "pca9685_servo_board": "PCA9685 servo board",
    "pololu_d42v55f7_servo": "Pololu D42V55F7, 7 V for a servo", "servo_fuse": "Servo fuse",
    "ssr_crydom_d1d12": "Crydom D1D12 relay", "wago_221_415_48v_always": "WAGO 221-415, 48 V always on",
    "wago_221_415_48v_switched": "WAGO 221-415, 48 V switched", "wago_221_415_gnd": "WAGO 221-415, ground",
    "xt90s_main_key": "XT90-S anti-spark key", "bracket": "Frame corner bracket", "bumper_bar": "Bumper bar",
    "bumper_rod": "Bumper rod", "bumper_splice": "Bumper splice", "front_axle_beam": "Front axle beam",
    "rail_cross": "Cross rail", "rail_long": "Side rail", "roller_switch": "Bumper roller switch",
    "bumper_block": "Bumper block", "charge_socket_plate": "Charge socket plate", "fan_plate": "Fan plate",
    "fender": "Rear fender", "floor": "Floor panel", "hinge_tub": "Lid hinge, tub half", "hood": "Hood middle section",
    "hood_estop_backer": "E-stop backer", "hood_hinge": "Lid hinge, hood half",
    "inlet_flap": "Inlet flap", "inlet_rain_hood": "Inlet rain hood",
    "keeper": "Latch keeper", "latch_body": "Latch", "tote_guide": "Tote guide", "tub": "Tub wall section",
    "tub_exhaust_grille": "Exhaust grille", "tub_intake_grille": "Intake grille",
}

# Bought in section 1b but not drawn in the model. (qty, label, note)
NOT_MODELLED = [
    (1, "SSD for the Jetson", "M.2 2280 NVMe, 1 TB, about $157, before the scan (the AGX has 32 GB built in)"),
    (1, "USB 3 cable, hub to Jetson, 2 m", "about $12; the run is about 1.5 m, over the lid hinge"),
    (1, "Gamepad with its own USB receiver", "Logitech F710, $39.99; the AGX has no Bluetooth"),
    (2, "Hook-and-loop strap, 20 mm wide, 450 mm or longer", "hold the AGX in its tray"),
    (1, "Two-core wire, 18 AWG, 2 m", "the hub's 5 V lead from its regulator, over the lid hinge"),
    (2, "goBILDA encoder breakout cable 3801-0919-0300", "$3.99 each; JST XH to jumper sockets"),
    (4, "3.5 mm bullet connector", "to the 5203's power leads; about $8 a pack"),
    (1, "6.8 Ω 50 W brake resistor", "for the VClamp; Ohmite HS50-6R8-J or TE THS506R8J, about $7"),
    (1, "5 A 58 V MINI blade fuse + inline holder", "the converter's input"),
    (1, "DC barrel plug pigtail, 5.5 x 2.5 mm", "the Jetson's 12 V; about $3. Check the plug against your kit's "
     "adapter"),
    (6, "Cable tie, 3.6 mm wide or narrower", "one per camera through the retainer's lug and round the USB cable, "
     "two round the hub"),
    (1, "Screws, nuts, standoffs and resistors", "the rest of the list in BUILD_GUIDE.md, section 1b"),
]

_SUFFIX = re.compile(r"_(\d+[LR]?|left|right|front|rear|mid|in|out|outer|[LR]|[ab]|FL|FR|ML|MR|RL|RR|CL|CR|T\d+)$")


def base_name(name):
    """The part's name without its position: hood_ML -> hood, strap_loop_0L -> strap_loop."""
    n = name.split(" ")[0]
    while True:
        m = _SUFFIX.search(n)
        if not m:
            break
        n = n[:m.start()]
    return re.sub(r"(strip_servo)[LR]$", r"\1", n)


def bom(parts):
    """parts: [{name, group, ...}] -> rows [{key, label, src, note, group, parts}], in source order."""
    rows = {}
    for p in parts:
        name = p["name"]
        for pat, key, label, src, note in RULES:
            if re.match(pat, name):
                break
        else:
            key = base_name(name)
            label = LABELS.get(key, key.replace("_", " ").capitalize())
            src, note = "rover", ""
        row = rows.setdefault((src, key), {"key": key, "label": label, "src": src, "note": note,
                                           "group": p["group"], "parts": []})
        row["parts"].append(name)
    return sorted(rows.values(), key=lambda r: (SOURCES.index(r["src"]), r["group"], r["label"]))
