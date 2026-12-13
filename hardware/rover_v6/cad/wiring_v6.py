"""Wiring diagram for Campus Rover v6 as SVG (+ PNG through headless Chromium).

    python cad/wiring_v6.py images/            # SVG only
    python cad/wiring_v6.py images/ png        # SVG and PNG (needs Playwright; CHROMIUM= for a browser path)

v6 changes against v5: the Pi 5 and its 5 V regulator are gone. A Pololu D42V55F12 feeds the Jetson Orin Nano
dev kit's DC jack with 12 V. The E-stop and bumper inputs get external 10 kohm pull-ups to 3.3 V, because the
Jetson's header pins have no software pull-ups and are not 5 V tolerant. The USB hub and the four webcams are
replaced by a RealSense T265 and two depth cameras, each in its own USB 3 port.
"""
import os
import sys

W, H = 2000, 1240
C = {"b48": "#d62728", "sw48": "#ff7f0e", "gnd": "#111111", "v12": "#8e44ad", "v5": "#b07cc6", "v75": "#e377c2",
     "v33": "#17becf", "can": "#1f77b4", "sig": "#2ca02c", "usb": "#7f7f7f"}
out = []


def esc(t):
    return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def block(x, y, w, h, title, lines=(), fill="#f7f9fb", stroke="#34495e"):
    out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="8" fill="{fill}" stroke="{stroke}" '
               f'stroke-width="2"/>')
    out.append(f'<text x="{x + 10}" y="{y + 24}" font-size="17" font-weight="700">{esc(title)}</text>')
    for i, t in enumerate(lines):
        out.append(f'<text x="{x + 10}" y="{y + 46 + i * 19}" font-size="14" fill="#333">{esc(t)}</text>')


def wire(pts, color, label=None, lpos=None, width=4, dash=None):
    d = "M " + " L ".join(f"{x},{y}" for x, y in pts)
    da = f' stroke-dasharray="{dash}"' if dash else ""
    out.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{width}" stroke-linejoin="round"{da}/>')
    if label:
        lx, ly = lpos if lpos else ((pts[0][0] + pts[1][0]) / 2, (pts[0][1] + pts[1][1]) / 2 - 6)
        out.append(f'<text x="{lx}" y="{ly}" font-size="13" fill="{color}" font-weight="600">{esc(label)}</text>')


# ---------------- blocks (battery side unchanged from v5)
block(30, 70, 230, 120, "Battery 48 V (13S)", ["13S Li-ion, common-port BMS", "54.6 V full, >= 15 A BMS",
                                               "XT60 out"], fill="#eef2f7")
block(310, 70, 170, 95, "XT90-S main key", ["anti-spark plug pair", "pull = everything off"])
block(530, 70, 170, 95, "Main fuse 15 A", ["58 V MINI blade", "(Littelfuse 0997)"])
block(750, 60, 230, 110, "WAGO 221-415  W1", ["+48 V ALWAYS ON", "after the main fuse"], fill="#fdecea")
block(30, 255, 230, 100, "Charge socket (rear)", ["matches your charger plug", "in the old C14 cutout",
                                                  "5 A 58 V fuse in the + lead"])
block(750, 250, 230, 140, "SSR  Crydom D1D12", ["1 (+)  <- W1 +48 V", "2 (-)  -> W2 switched",
                                                "3 (+)  <- 12 V via E-stop NC-A", "4 (-)  -> GND (W3)"],
      fill="#fff4e5")
block(1060, 250, 250, 105, "WAGO 221-415  W2", ["+48 V SWITCHED", "dead while E-stop is pressed"], fill="#fff4e5")
block(1060, 50, 250, 140, "Pololu D42V55F12  (12 V)", ["IN  <- W1 via 3 A 58 V fuse", "12 V, 4.5 A continuous",
                                                       "OUT -> Jetson DC jack", "OUT -> E-stop NC-A (SSR control)"],
      fill="#f4ecf7")
block(1380, 30, 590, 330, "Jetson Orin Nano dev kit", [
    "DC jack 5.5 x 2.5 mm  <- 12 V (the jack takes 9-20 V)",
    "pin 1  3.3 V -> PCA9685 VCC, BNO085 VIN, 3 pull-ups",
    "pin 2  5 V -> 74AHCT125 VCC;  pin 4  5 V -> bay fan",
    "pin 3  SDA / pin 5  SCL -> PCA9685 + BNO085 (I2C bus 7)",
    "pin 11 <- E-stop NC-B  (pressed / broken = 1)",
    "pin 13 <- left bumper NC;   pin 15 <- right bumper NC",
    "pins 6, 9, 14, 20  GND",
    "USB-A 1 -> T265 (front middle)",
    "USB-A 2, 3 -> depth cameras left, right (front corners)",
    "USB-A 4 -> CANable  (can0, gs_usb, 1 Mbit/s)",
    "header pins are 3.3 V: never feed 5 V into them",
    "no USB hub: the four ports are all that is used"], fill="#eaf2fb")
block(30, 430, 300, 130, "E-stop (hood, kept)", ["NC-A: 12 V -> SSR 3 (+)", "NC-B: Jetson pin 11 -> GND",
                                                 "(2 NC contact blocks, as in v5)", "pressed: motors + servos off"],
      fill="#fdecea")
block(380, 430, 300, 130, "WAGO 221-415  W3  GND", ["battery -, SSR 4, 3 regulators,", "motor harness -, charge -",
                                                    "(Jetson GND via the DC jack)"], fill="#f2f2f2")
block(1060, 430, 250, 115, "2x D42V55F7 (7.5 V)", ["IN <- W2 via 5 A 58 V fuse", "OUT 7.5 V -> servo L, R",
                                                          "(one regulator per servo)"], fill="#fdf2f8")
block(1380, 430, 280, 130, "PCA9685 servo board", ["VCC 3.3 V (pin 1), I2C 0x40", "ch0 -> 74AHCT125 1A",
                                                   "ch1 -> 74AHCT125 2A", "V+ terminal NOT used"], fill="#eef7ee")
block(1700, 430, 270, 130, "74AHCT125 (kept)", ["VCC 5 V (pin 2), 1OE + 2OE -> GND", "1Y -> left servo signal",
                                                "2Y -> right servo signal"], fill="#eef7ee")
block(1380, 610, 280, 110, "MKS HBL380 servos x2", ["power: its own 7.5 V regulator", "signal: 74AHCT125 (5 V)",
                                                    "ground common with the Jetson"], fill="#fdf2f8")
block(1700, 610, 270, 110, "BNO085 IMU (kept)", ["VIN 3.3 V, GND", "SDA/SCL on I2C bus 7 (0x4A)"], fill="#eef7ee")
block(30, 760, 320, 130, "RS00 right (CAN ID 2)", ["XT30(2+2): +48 V, GND, CAN-H/L", "last node: 120 ohm across H-L",
                                                   "CAN_TIMEOUT 4000 (0.2 s)"], fill="#ececec")
block(420, 760, 320, 130, "RS00 left  (CAN ID 1)", ["XT30(2+2): +48 V, GND, CAN-H/L", "T-splice at the plug, <= 5 cm",
                                                    "CAN_TIMEOUT 4000 (0.2 s)"], fill="#ececec")
block(820, 760, 300, 130, "CANable 2.0 (USB-CAN)", ["candleLight / gs_usb firmware", "termination jumper ON",
                                                    "USB -> Jetson USB-A 4"], fill="#eaf2fb")
block(1380, 760, 280, 130, "3x 10 kohm pull-ups", ["pin 11, 13, 15 each to 3.3 V", "(pin 17), at the header",
                                                   "switches pull the pin to GND", "Jetson.GPIO: no pull_up_down"],
      fill="#eef7ee")
block(1700, 760, 270, 130, "Cameras (all USB 3)", ["T265: fisheye pair + IMU", "depth cam L, depth cam R",
                                                   "USB 3 cables <= 2 m, strain-", "relieved at the hood hinge"],
      fill="#eaf2fb")
block(1380, 935, 280, 80, "Bumper roller switches x2", ["NC to GND, other side to", "pin 13 (left) / pin 15 (right)"],
      fill="#eef7ee")

# ---------------- +48 V always
wire([(260, 110), (310, 110)], C["b48"], "14 AWG", (262, 100))
wire([(480, 110), (530, 110)], C["b48"])
wire([(700, 110), (750, 110)], C["b48"], "14 AWG", (702, 100))
wire([(260, 165), (285, 165), (285, 232), (145, 232), (145, 255)], C["b48"], "charge lead: battery side of the key",
     (152, 226), width=3)
wire([(865, 170), (865, 250)], C["b48"], "14 AWG", (872, 215))
wire([(980, 100), (1060, 100)], C["b48"], "3 A fuse", (990, 90), width=3)
# ---------------- +48 V switched
wire([(980, 300), (1060, 300)], C["sw48"], "14 AWG", (990, 290))
wire([(1185, 355), (1185, 430)], C["sw48"], "5 A fuse, 18 AWG", (1192, 398), width=3)
wire([(1072, 355), (1072, 405), (1040, 405), (1040, 700), (600, 700), (600, 760)], C["sw48"],
     "16 AWG to the motors (+48 V sw, GND, CAN in one cable, rear-left gland)", (610, 692), width=4)
# ---------------- ground
wire([(60, 190), (15, 190), (15, 600), (530, 600), (530, 560)], C["gnd"], "battery -, 14 AWG", (25, 594), width=4)
wire([(865, 390), (865, 495), (680, 495)], C["gnd"], "SSR 4", (690, 488), width=2)
wire([(1060, 525), (1000, 525), (1000, 535), (680, 535)], C["gnd"], "regulator GND", (690, 528), width=2)
wire([(460, 560), (460, 760)], C["gnd"], "harness GND", (468, 740), width=3)
# ---------------- 12 V
wire([(1310, 80), (1380, 80)], C["v12"], "12 V", (1322, 70))
wire([(1120, 190), (1120, 215), (720, 215), (720, 415), (300, 415), (300, 430)], C["v12"], "12 V -> E-stop NC-A",
     (520, 427), width=3)
wire([(250, 430), (250, 400), (735, 400), (735, 330), (750, 330)], C["v12"], "NC-A -> SSR 3 (+)", (420, 393),
     width=3, dash="8 5")
# ---------------- 5 V and 3.3 V from the header
wire([(1835, 360), (1835, 430)], C["v5"], "5 V", (1842, 400), width=2)
wire([(1520, 360), (1520, 430)], C["v33"], "3.3 V + I2C", (1527, 390), width=2)
wire([(1680, 360), (1680, 680), (1700, 680)], C["v33"], None, None, width=2)
wire([(1370, 330), (1370, 800), (1380, 800)], C["v33"], "3.3 V", (1318, 790), width=2)
# ---------------- 7.5 V
wire([(1310, 500), (1345, 500), (1345, 665), (1380, 665)], C["v75"], "7.5 V", (1300, 600), width=3)
# ---------------- CAN + USB
wire([(820, 830), (740, 830)], C["can"], "CAN-H/L", (748, 822), width=3)
wire([(420, 800), (350, 800)], C["sw48"], None, None, width=3)
wire([(420, 820), (350, 820)], C["gnd"], None, None, width=3)
wire([(420, 840), (350, 840)], C["can"], None, None, width=3)
out.append('<text x="40" y="915" font-size="13" fill="#555">left -> right motor: +48 V, GND, CAN-H/L under the floor, '
           'slack loop at each motor</text>')
wire([(970, 760), (970, 730), (1355, 730), (1355, 345), (1380, 345)], C["usb"], "USB", (1180, 724), width=3)
wire([(1835, 760), (1835, 740), (1985, 740), (1985, 300), (1970, 300)], C["usb"], "USB 3 x3", (1900, 734), width=3)
# ---------------- signals
wire([(1660, 490), (1700, 490)], C["sig"], "PWM", (1664, 482), width=2)
wire([(1760, 560), (1760, 590), (1560, 590), (1560, 610)], C["sig"], "servo signals (5 V)", (1580, 583), width=2)
wire([(330, 530), (360, 530), (360, 575), (1362, 575), (1362, 250), (1380, 250)], C["sig"], "NC-B -> pin 11",
     (700, 568), width=2, dash="8 5")
wire([(1520, 935), (1520, 890)], C["sig"], "pins 13 / 15", (1527, 920), width=2)

# legend
lx, ly = 30, 980
out.append(f'<text x="{lx}" y="{ly}" font-size="18" font-weight="700">Wire colours</text>')
for i, (k, t) in enumerate([("b48", "+48 V always on (battery, after key + main fuse)"),
                            ("sw48", "+48 V switched by the SSR (E-stop)"), ("gnd", "ground (one star point: WAGO W3)"),
                            ("v12", "12 V (Jetson, SSR control)"), ("v5", "5 V from the Jetson header"),
                            ("v33", "3.3 V from the Jetson header"), ("v75", "7.5 V servo power"),
                            ("can", "CAN bus 1 Mbit/s (twisted pair)"), ("sig", "signals (I2C, PWM, switches)"),
                            ("usb", "USB")]):
    y = ly + 26 + i * 23
    out.append(f'<line x1="{lx}" y1="{y - 5}" x2="{lx + 50}" y2="{y - 5}" stroke="{C[k]}" stroke-width="5"/>')
    out.append(f'<text x="{lx + 62}" y="{y}" font-size="15">{esc(t)}</text>')
notes = ["Rules",
         "1. Every part on the battery side is rated 60 V or more: 54.6 V full charge, RS00 trips at 60 V.",
         "2. Pull the XT90-S key before working inside. Press the E-stop before charging.",
         "3. One ground point (W3). The CAN, I2C and servo signals all share it.",
         "4. CAN: CANable end terminated (jumper ON), 120 ohm at the right motor plug. Stubs <= 5 cm.",
         "5. The SSR cuts only motors and servos. The Jetson stays on, reads the E-stop on pin 11, logs it.",
         "6. Header GPIO is 3.3 V. Switch inputs: pull-up to 3.3 V, switch to GND.",
         "7. 12 V budget: Jetson up to 25 W + cameras ~9 W + CANable = ~3 A of the 4.5 A.",
         "8. Different board? Keep its job (9-20 V for the Jetson, 7.5 V servos, SocketCAN, 3.3 V I2C)."]
for i, t in enumerate(notes):
    out.append(f'<text x="560" y="{ly + i * 26}" font-size="{18 if i == 0 else 15}" '
               f'font-weight="{700 if i == 0 else 400}">{esc(t)}</text>')

svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
       f'font-family="DejaVu Sans, Arial, sans-serif"><rect width="{W}" height="{H}" fill="#ffffff"/>'
       '<text x="30" y="40" font-size="26" font-weight="700">Campus Rover v6 wiring '
       '(RS00 rear drive, 48 V, Jetson Orin Nano, T265 + 2 depth cameras)</text>' + "".join(out) + "</svg>")


def main():
    od = sys.argv[1] if len(sys.argv) > 1 else "."
    os.makedirs(od, exist_ok=True)
    with open(os.path.join(od, "wiring_v6.svg"), "w") as f:
        f.write(svg)
    if len(sys.argv) > 2:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            exe = os.environ.get("CHROMIUM")
            b = p.chromium.launch(executable_path=exe) if exe else p.chromium.launch()
            pg = b.new_page(viewport={"width": W, "height": H}, device_scale_factor=1)
            pg.set_content(f"<html><body style='margin:0'>{svg}</body></html>")
            pg.screenshot(path=os.path.join(od, "wiring_v6.png"), full_page=True)
            b.close()
    print("ok")


if __name__ == "__main__":
    main()
