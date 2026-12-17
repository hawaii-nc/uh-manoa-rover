"""wood/drill_template.pdf (full size, three letter pages) and wood/cut_plan.png, from wood_list.json and the model.

    python cad/wood_v6_2.py      (after export_v6_2.py; needs matplotlib)
"""
import json
import os

import matplotlib

matplotlib.use("Agg")
matplotlib.rcParams["font.family"] = "Arial"
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.backends.backend_pdf import PdfPages  # noqa: E402
from matplotlib.patches import Circle, Rectangle  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.environ.get("ROVER_V6_2_WORK", os.path.expanduser("~/rover_v6_2_work"))
W = os.path.join(ROOT, "wood")
PW, PH = 279.4, 215.9                      # letter, landscape
NAMES = {"fuse_block": "Fuse block", "motor_controller": "RoboClaw\nmotor controller", "main_relay": "K1\nrelay", "brake_resistor_1": "Brake\nresistor", "brake_resistor_2": "Brake\nresistor",
         "stop_relay": "K2 relay\nand socket", "jetson_xavier": "Jetson Xavier", "usb_hub": "USB hub\n(AGX only)", "pca9685_servo_board": "Servo signal board", "buffer_board": "Buffer chip",
         "imu_bno085": "Motion\nsensor", "servo_supply": "Servo\nsupply", "terminal_strip": "Terminal strip", "key_post": "Key\npost"}


def page(x0, y0):
    f = plt.figure(figsize=(PW / 25.4, PH / 25.4))
    a = f.add_axes([0, 0, 1, 1])
    a.set_xlim(x0, x0 + PW)
    a.set_ylim(y0, y0 + PH)
    a.axis("off")
    return f, a


def hole(a, x, y):
    a.add_patch(Circle((x, y), 2.75, fill=False, lw=0.9))
    a.add_patch(Circle((x, y), 5.0, fill=False, lw=0.5, ls=":"))
    a.plot([x - 9, x + 9], [y, y], "k", lw=0.35)
    a.plot([x, x], [y - 9, y + 9], "k", lw=0.35)


def ruler(a, x, y, beside=False):
    a.plot([x, x + 100], [y, y], "k", lw=0.8)
    for k in range(11):
        a.plot([x + 10 * k] * 2, [y, y + (3 if k % 5 else 4.5)], "k", lw=0.6)
    a.text(x + 102 if beside else x + 50, y + 2 if beside else y - 1.2, "must measure 100 mm: print at 100 %, not 'fit to page'", ha="left" if beside else "center",
           va="center" if beside else "top", fontsize=7)


def template(L):
    b = L["board"]
    lx, ly = b["size_mm"]
    m = [q for q in json.load(open(os.path.join(WORK, "parts.json"))) if q["name"] in NAMES]
    with PdfPages(os.path.join(W, "drill_template.pdf")) as pdf:
        for k, x0 in enumerate((-9.0, lx + 9.0 - PW)):
            f, a = page(x0, -8.0)
            a.add_patch(Rectangle((0, 0), lx, ly, fill=False, lw=1.2))
            for q in m:
                x, y = q["min"][0] - b["origin"][0], q["min"][1] - b["origin"][1]
                w, h = q["max"][0] - q["min"][0], q["max"][1] - q["min"][1]
                a.add_patch(Rectangle((x, y), w, h, fill=False, lw=0.7, ec="#777777"))
                cx = min(max(x + w / 2, x0 + 14), x0 + PW - 14)
                if x < x0 + PW - 20 and x + w > x0 + 20:
                    a.text(cx, y + h / 2, NAMES[q["name"]], ha="center", va="center", fontsize=8 if w > 30 else 6, color="#555555")
            for x, y in b["holes"]:
                hole(a, x, y)
            s = lx / 2
            a.plot([s, s], [0, ly], color="#b3261e", lw=0.8, ls="--")
            for y in (20, 180):
                a.add_patch(Circle((s, y), 3, fill=False, ec="#b3261e", lw=0.7))
            a.text(s + (-2 if k == 0 else 2), 100, "cut here on both pages and join", rotation=90, ha="right" if k == 0 else "left", va="center", fontsize=7, color="#b3261e")
            if k == 0:
                ruler(a, 75, ly + 1.8, True)
            a.text(x0 + (12 if k == 0 else PW - 12), 103, ("BATTERY END" if k == 0 else "FRONT OF THE ROVER"), rotation=90, fontsize=8, ha="center", va="center", weight="bold")
            pdf.savefig(f)
            plt.close(f)
        f, a = page(-20, -30)
        y = 130
        for n, t in (("battery_side_strip", "Battery strip, side: make 2"), ("battery_back_strip", "Battery strip, back: make 1")):
            q = L[n]
            (w, h), hs = q["size_mm"], q["holes"]
            if h > w:
                w, h, hs = h, w, [(v, u) for u, v in hs]
            a.add_patch(Rectangle((0, y), w, h, fill=False, lw=1.2))
            for u, v in hs:
                hole(a, u, y + v)
            a.text(0, y + h + 3, f"{t}, {w:.0f} x {h:.0f} mm", fontsize=10, weight="bold")
            y -= 55
        a.text(0, 168, "Every hole: drill 5.5 mm right through, then countersink from the top to 10 mm (dotted) so the screw head sits 1 mm down", fontsize=9)
        st = [q["min"][0] / 2 + q["max"][0] / 2 - L["battery_side_strip"]["origin"][0] for q in json.load(open(os.path.join(WORK, "parts.json"))) if q["name"].startswith("strap_battery")]
        a.text(0, 40, f"Strap loops go on the two side strips, 8 x no. 10 wood screws. Middle of the loops: {st[0]:.0f} and {st[1]:.0f} mm from the back end", fontsize=9)
        ruler(a, 0, 20)
        pdf.savefig(f)
        plt.close(f)


def cut_plan(L):
    S, K = 603.0, 3.0                       # ProWood 109118 as sold, saw cut
    f, a = plt.subplots(figsize=(8.6, 8.8))
    a.add_patch(Rectangle((0, 0), S, S, fc="#ead9b8", ec="k", lw=1.5))
    (bx, by), (s1, sh), (_, s2) = L["board"]["size_mm"], L["battery_side_strip"]["size_mm"], L["battery_back_strip"]["size_mm"]
    items = [(0, 0, bx, by, f"Electronics board\n{bx:.0f} x {by:.0f}")]
    x = 0
    for w, n in ((s1, "Side strip"), (s1, "Side strip"), (s2, "Back strip")):
        items.append((x, by + K, w, sh, f"{n} {w:.0f} x {sh:.0f}"))
        x += w + K
    assert x - K <= S, x
    for x, y, w, h, t in items:
        a.add_patch(Rectangle((x, y), w, h, fc="#c98f4a", ec="k", lw=1))
        a.text(x + w / 2, y + h / 2, t, ha="center", va="center", fontsize=13 if h > 50 else 9)
    a.annotate("", (0, by + K / 2), (S + 18, by + K / 2), arrowprops=dict(arrowstyle="-", color="#b3261e", lw=1.4))
    a.annotate("", (0, by + K * 1.5 + sh), (S + 18, by + K * 1.5 + sh), arrowprops=dict(arrowstyle="-", color="#b3261e", lw=1.4))
    a.text(S + 22, by - 4, "cut 1", color="#b3261e", fontsize=11, va="center")
    a.text(S + 22, by + sh + 14, "cut 2", color="#b3261e", fontsize=11, va="center")
    a.text(S / 2, 420, "left over", ha="center", fontsize=13, color="#7a6540")
    a.set_title("One 2 x 2 ft sheet of 15/32 in plywood (603 x 603 mm)\nCuts 1 and 2 go all the way across, then cut the pieces to length", fontsize=12, loc="left")
    a.set_xlim(-8, S + 70)
    a.set_ylim(-8, S + 8)
    a.set_aspect("equal")
    a.axis("off")
    f.tight_layout()
    f.savefig(os.path.join(W, "cut_plan.png"), dpi=130)
    plt.close(f)


if __name__ == "__main__":
    L = {q["file"][:-4]: q for q in json.load(open(os.path.join(W, "wood_list.json")))}
    template(L)
    cut_plan(L)
    print(sorted(os.listdir(W)))
