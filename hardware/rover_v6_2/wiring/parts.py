"""Every part in the wiring diagram: its drawing, its pins in real order, and what it does in plain words.

Units are drawing units. Pin centres sit on a 10 unit grid so the router can reach them.
"""
from html import escape

INK = "#1b1d1f"
PLASTIC, PLASTIC2 = "#2d3033", "#3b3f43"
GOLD, STEEL, STEEL2 = "#d9b04a", "#b9bfc4", "#8c9398"


class Part:
    def __init__(self, pid, name, sub, x, y, w, h, what="", does="", conf="", src=(), short="", prio=5, only=None, optional=False, warn=""):
        self.id, self.name, self.sub = pid, name, sub
        self.x, self.y, self.w, self.h = x, y, w, h
        self.what, self.does, self.conf, self.src, self.warn = what, does, conf, src, warn
        self.short, self.prio, self.only, self.optional = short or name, prio, only, optional
        self.pins, self.art, self.over, self.block = {}, [], [], []
        self.own = 5.0  # what it costs a wire to run over its own part

    # drawing helpers, all in absolute units
    def rect(self, x, y, w, h, fill, rx=4, stroke="none", sw=1.5, extra=""):
        self.art.append(f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" rx="{rx:g}" fill="{fill}" stroke="{stroke}" stroke-width="{sw:g}" {extra}/>')

    def circ(self, x, y, r, fill, stroke="none", sw=1.5, extra=""):
        self.art.append(f'<circle cx="{x:g}" cy="{y:g}" r="{r:g}" fill="{fill}" stroke="{stroke}" stroke-width="{sw:g}" {extra}/>')

    def path(self, d, fill="none", stroke=INK, sw=2, extra=""):
        self.art.append(f'<path d="{d}" fill="{fill}" stroke="{stroke}" stroke-width="{sw:g}" {extra}/>')

    def text(self, x, y, s, size=13, fill="#fff", anchor="middle", weight=600, rot=0, block=True, cls=""):
        """Text centred on (x, y) both ways (or left/right anchored). Wires may not cross it."""
        w, h = len(s) * size * 0.6, size * 1.05
        bx = x - w / 2 if anchor == "middle" else x if anchor == "start" else x - w
        box = (bx, y - h / 2, w, h)
        if rot:
            box = (x - h / 2, y - w / 2 if anchor == "middle" else (y - w if anchor == "start" else y), h, w)
        if block:
            self.block.append((*box, s))
        t = f' transform="rotate({rot} {x:g} {y:g})"' if rot else ""
        c = f' class="{cls}"' if cls in ("pn", "ps") else f' class="{cls}" fill="{fill}"' if cls else f' fill="{fill}"'
        self.art.append(f'<text x="{x:g}" y="{y:g}" font-size="{size:g}" font-weight="{weight}" text-anchor="{anchor}" dominant-baseline="central"{c}{t}>{escape(s)}</text>')

    def title(self, x, y, anchor="middle", size=20, sub=True):
        self.text(x, y, self.name, size, anchor=anchor, weight=700, cls="pn")
        if sub and self.sub:
            self.text(x, y + size * 1.02, self.sub, 14, anchor=anchor, weight=500, cls="ps")

    def title_in(self, x, y, fill="#fff", fill2="#cfd4d8", size=20, anchor="middle"):
        self.text(x, y, self.name, size, fill, anchor, 700, cls="pi")
        if self.sub:
            self.text(x, y + size * 1.02, self.sub, 14, fill2, anchor, 500, cls="pi")

    def pin(self, k, x, y, label, style="hdr", text=None, tx=0, ty=0, size=12, fill="#fff", anchor="middle", used=True, only=None):
        assert x % 10 == 0 and y % 10 == 0, (self.id, k, x, y)
        self.pins[k] = dict(x=x, y=y, label=label, style=style, only=only)
        if text:
            self.text(x + tx, y + ty, text, size, fill, anchor, 600)
        self.over.append((k, pin_art(x, y, style), only))


R = dict(hdr=0, tiny=0, screw=1, stud=1, tab=1, bullet=1, solder=0, cup=1, usb=1, usbc=1, lead=0, post=2)


def pin_art(x, y, s):
    if s == "hdr":
        return f'<rect x="{x-6}" y="{y-6}" width="12" height="12" rx="2" fill="#17191b"/><rect x="{x-3.4}" y="{y-3.4}" width="6.8" height="6.8" rx="1" fill="{GOLD}"/>'
    if s == "tiny":
        return f'<circle cx="{x}" cy="{y}" r="5.4" fill="{GOLD}"/><circle cx="{x}" cy="{y}" r="2.4" fill="#17191b"/>'
    if s == "screw":
        return (f'<circle cx="{x}" cy="{y}" r="11.5" fill="{STEEL}" stroke="{STEEL2}" stroke-width="1.5"/>'
                f'<path d="M{x-6} {y}H{x+6}M{x} {y-6}V{y+6}" stroke="#5d6468" stroke-width="2.4" fill="none"/>')
    if s == "stud":
        return (f'<path d="M{x-13} {y}l6.5-11.3h13l6.5 11.3l-6.5 11.3h-13z" fill="{STEEL}" stroke="{STEEL2}" stroke-width="1.5"/>'
                f'<circle cx="{x}" cy="{y}" r="6" fill="#e4e8ea" stroke="{STEEL2}"/>')
    if s == "post":
        return f'<circle cx="{x}" cy="{y}" r="17" fill="{STEEL}" stroke="{STEEL2}" stroke-width="2"/><circle cx="{x}" cy="{y}" r="8" fill="#e4e8ea" stroke="{STEEL2}"/>'
    if s == "tab":
        return f'<rect x="{x-5}" y="{y-10}" width="10" height="20" rx="1.5" fill="{STEEL}" stroke="{STEEL2}" stroke-width="1.5"/><circle cx="{x}" cy="{y}" r="2" fill="#5d6468"/>'
    if s == "tabh":
        return f'<rect x="{x-10}" y="{y-5}" width="20" height="10" rx="1.5" fill="{STEEL}" stroke="{STEEL2}" stroke-width="1.5"/><circle cx="{x}" cy="{y}" r="2" fill="#5d6468"/>'
    if s == "bullet":
        return f'<circle cx="{x}" cy="{y}" r="10" fill="#202326"/><circle cx="{x}" cy="{y}" r="5.6" fill="{GOLD}"/><circle cx="{x}" cy="{y}" r="2" fill="#202326"/>'
    if s == "cup":
        return f'<circle cx="{x}" cy="{y}" r="9" fill="{GOLD}" stroke="#a8822a" stroke-width="1.5"/><circle cx="{x}" cy="{y}" r="4" fill="#7c6120"/>'
    if s == "usb":
        return f'<rect x="{x-15}" y="{y-11}" width="30" height="22" rx="2" fill="{STEEL}" stroke="{STEEL2}" stroke-width="1.5"/><rect x="{x-11}" y="{y-5}" width="22" height="9" fill="#1f6fd0"/>'
    if s == "usbc":
        return f'<rect x="{x-12}" y="{y-6.5}" width="24" height="13" rx="6.5" fill="{STEEL}" stroke="{STEEL2}" stroke-width="1.5"/><rect x="{x-7}" y="{y-1.5}" width="14" height="3" rx="1.5" fill="#2b2e31"/>'
    if s == "lead":
        return f'<circle cx="{x}" cy="{y}" r="4.6" fill="{STEEL}" stroke="{STEEL2}" stroke-width="1.5"/>'
    return f'<circle cx="{x}" cy="{y}" r="5.5" fill="{STEEL}" stroke="{STEEL2}" stroke-width="1.5"/>'


def build():
    P = []

    def add(*a, **k):
        P.append(Part(*a, **k))
        return P[-1]

    # ---------------------------------------------------------------- outside, rear wall, battery bay
    p = add("CHG", "Charger", "NOCO GENIUS5", 70, 100, 200, 130, "A 5 A battery charger. It stays at home, not on the rover.",
            "Fills the battery. Use its 12V LITHIUM setting only.", "The maker's two clamps or rings are cut off and the charge plug goes on instead.", prio=6)
    p.rect(70, 100, 200, 130, "#2b2e31", 14)
    p.rect(84, 112, 130, 106, "#3a3e42", 10)
    p.title_in(149, 152, size=18)
    p.rect(104, 190, 90, 12, "#55b36a", 6)
    p.pin("+", 250, 140, "red lead (+)", "lead", "+", -18, 0, 15)
    p.pin("-", 250, 190, "black lead (−)", "lead", "−", -18, 0, 15)

    p = add("P1", "Charge plug", "Neutrik NL4FXX", 350, 100, 140, 130, "The plug on the charger's lead. It twists and locks.",
            "Brings the charger's plus and minus to the rover. Its contacts are recessed, so nothing bare can touch metal.",
            "Pin names 1+ and 1− are printed on the part. Where each sits on the face was not checked: read the print.", prio=7)
    p.circ(430, 165, 58, "#1f5fae", "#123d74", 4)
    p.circ(430, 165, 40, "#26292c")
    p.pin("1+", 390, 140, "1+", "screw", "1+", 28, 0, 14)
    p.pin("1-", 390, 190, "1−", "screw", "1−", 28, 0, 14)
    p.title(420, 244, sub=False, size=17)

    p = add("J2", "Charge socket", "Neutrik NL4MP-ST", 340, 370, 160, 130, "The socket in the rear wall that the charge plug twists into.",
            "Lets you charge without opening the rover. Pull the main key first, then plug in.",
            "Screw names 1+, 1−, 2+ and 2− are printed on the back. Their exact places were not checked: read the print. 2+ and 2− stay empty.", prio=6)
    p.rect(346, 370, 148, 130, "#26292c", 8)
    p.circ(440, 435, 46, "#33373b", "#4c5156", 3)
    p.pin("1+", 370, 410, "1+", "screw", "1+", 28, 0, 14)
    p.pin("1-", 370, 460, "1−", "screw", "1−", 28, 0, 14)
    p.text(448, 410, "2+", 12, "#8b9298")
    p.text(448, 460, "2−", 12, "#8b9298")
    p.title(420, 516, sub=False, size=17)

    p = add("F7", "Fuse F7, 10 A", "inline holder", 80, 400, 190, 50, "An inline fuse holder: a fuse in a small rubber case, in the middle of a wire.",
            "Protects the charge wire. A fuse is a thin metal strip that melts and opens the circuit if too much current flows.", "", short="F7", prio=6)
    p.rect(110, 402, 130, 46, "#26292c", 10)
    p.rect(150, 409, 50, 32, "#e2453c", 4)
    p.text(175, 425, "10", 16, "#fff", block=False, weight=700)
    p.path("M90 430H110M240 430H260", stroke="#c9362e", sw=6)
    p.pin("1", 90, 430, "end 1", "lead")
    p.pin("2", 260, 430, "end 2", "lead")
    p.title(175, 466, size=15, sub=False)

    p = add("KEY", "Main key", "XT90-S pull-out plug", 110, 550, 220, 220, "A thick two-pin plug with a loop of wire in it. The socket half stays on the rover, the loop half is your key.",
            "The main switch. Pull it out and everything on the rover is dead except the short wires from the battery.",
            "The small spark-killing resistor is in the socket half (several sellers say so). Its size, often quoted as 5.6 ohm, was not confirmed.",
            warn="Push it home in one smooth move. Shut the Jetson down before you pull it.", prio=2)
    p.art.append('<g class="keyplug">')
    p.path("M180 610V586a30 30 0 0 1 30-30h20a30 30 0 0 1 30 30V610", stroke="#c9362e", sw=12)
    p.rect(150, 600, 140, 52, "#e8b92c", 8, "#a98412", 2)
    p.text(220, 626, "KEY HALF", 14, "#3c2f05")
    p.art.append("</g>")
    p.rect(150, 664, 140, 60, "#f0c33a", 8, "#a98412", 2)
    p.text(220, 686, "SOCKET HALF", 14, "#3c2f05")
    p.path("M180 652V664M260 652V664", stroke=GOLD, sw=10)
    p.pin("IN", 180, 720, "IN, battery side", "cup", "IN", -24, 2, 13, "#3c2f05", "end")
    p.pin("OUT", 260, 720, "OUT, rover side", "cup", "OUT", 24, 2, 13, "#3c2f05", "start")
    p.title(350, 600, "start", sub=True)

    p = add("F1", "Main fuse F1, 30 A", "inline holder", 80, 890, 200, 50, "The big fuse, in a rubber case with 12 AWG leads (AWG is wire size: a smaller number is a thicker wire).",
            "Protects the whole rover. If any thick wire ever rubs through and touches metal, this opens before the wire can burn.",
            "", short="F1 main fuse", prio=3, warn="Keep the wire between the battery and this fuse under 18 cm. Nothing protects that piece.")
    p.rect(110, 890, 140, 50, "#26292c", 10)
    p.rect(152, 898, 56, 34, "#43a45a", 4)
    p.text(180, 915, "30", 17, "#fff", block=False, weight=700)
    p.path("M90 920H110M250 920H270", stroke="#c9362e", sw=8)
    p.pin("1", 90, 920, "battery end", "lead")
    p.pin("2", 270, 920, "key end", "lead")
    p.title(180, 960, size=17, sub=False)

    p = add("BAT", "Battery, 12.8 V 20 Ah", "Bioenno BLF-1220AS, LiFePO4", 70, 1080, 420, 190, "A lithium iron phosphate battery, the kind that is hard to set on fire. 30 A all day, 40 A for 5 seconds.",
            "Runs everything.", "Seen from above. Which side plus is on, and the size of the terminal screws, are not published: ask Bioenno before you crimp the rings.",
            short="Battery", prio=1, warn="Connect minus last and take it off first. Never lay tools on top.")
    p.rect(70, 1080, 420, 190, "#23262a", 10)
    p.rect(82, 1092, 396, 166, "#2f3338", 6)
    p.pin("+", 130, 1120, "plus terminal", "post", "+", 36, 0, 26, "#ff6b5e")
    p.pin("-", 430, 1120, "minus terminal", "post", "−", -36, 0, 26, "#dfe3e6")
    p.text(280, 1185, "12.8 V   20 Ah", 24, "#fff", weight=700, cls="pi")
    p.text(280, 1215, p.sub, 15, "#b9c0c5", weight=500)

    # ---------------------------------------------------------------- board: power
    p = add("TB1", "Terminal strip", "8 posts, two links", 660, 370, 380, 120, "A row of eight posts, each with two screws. Short metal links join posts 1 to 4, and posts 5 to 8.",
            "Turns one fused wire into four, and one ground into four, so you never stack three rings under one screw.",
            "Any 8 post barrier strip works. The links are sold with it, or use short bits of wire.", short="Terminal strip", prio=5)
    p.rect(660, 376, 380, 104, PLASTIC, 5)
    p.rect(686, 418, 148, 14, "#c9362e", 3)
    p.rect(846, 418, 148, 14, "#6d7479", 3)
    p.text(760, 425, "12 V from C5", 12, "#fff", block=False)
    p.text(920, 425, "GROUND", 12, "#fff", block=False)
    for i in range(8):
        x = 700 + 40 * i
        p.pin(f"t{i+1}", x, 400, f"post {i+1}, top screw", "screw")
        p.pin(f"b{i+1}", x, 450, f"post {i+1}, bottom screw", "screw")
        if i:
            p.path(f"M{x-20} 384V414M{x-20} 436V470", stroke="#4b5055", sw=2)
    p.title(1052, 426, "start", sub=False, size=18)

    p = add("FB1", "Fuse block", "Blue Sea 5025", 660, 620, 260, 430, "Six fused outputs and a ground bar in one box with a clear lid.",
            "Splits the battery into five branches, each with its own fuse. The three screws at the top on each side are the ground bar, where every ground wire meets.",
            "Screw places are from Blue Sea's own drawing.", ("Blue Sea 5025 dimension drawing",), short="Fuse block", prio=1)
    p.rect(660, 620, 260, 430, "#2a2d30", 16)
    p.rect(668, 628, 244, 414, "#34383c", 12)
    for cx, cy in ((690, 655), (890, 655), (690, 1015), (890, 1015)):
        p.circ(cx, cy, 9, "#1d2022")
    p.rect(674, 700, 32, 140, "#8f979c", 3)
    p.rect(874, 700, 32, 140, "#8f979c", 3)
    p.pin("-", 790, 650, "ground stud (−)", "stud", "−", 26, 0, 22)
    p.pin("+", 790, 1010, "plus stud (+)", "stud", "+", 26, 0, 22, "#ff8077")
    for i, (x, y) in enumerate(((690, 720), (890, 720), (690, 770), (890, 770), (690, 820), (890, 820))):
        p.pin(f"N{i+1}", x, y, f"ground screw {i+1}", "screw")
    p.text(790, 722, p.name, 22, "#fff", weight=700, cls="pi")
    p.text(790, 748, p.sub, 14, "#b9c0c5", weight=500)
    p.text(790, 790, "ground bar on both sides", 13, "#b9c0c5", weight=500)
    use = {1: ("15", "#4aa3dc", "motors"), 2: ("10", "#e2453c", "servos"), 3: ("5", "#d08a3c", "Jetson"), 4: ("5", "#d08a3c", "USB hub"),
           5: ("3", "#9a5fb5", "stop loop"), 6: ("", "#454a4f", "spare")}
    for i in range(1, 7):
        left = i % 2
        x, y = (690 if left else 890), 880 + 50 * ((i - 1) // 2)
        p.pin(f"C{i}", x, y, f"circuit {i} screw", "screw")
        fx = 710 if left else 810
        p.rect(fx + 6, y - 11, 48, 22, use[i][1], 3)
        p.text(fx + 30, y, use[i][0] or "none", 13 if use[i][0] else 11, "#fff", block=False, weight=700)
        p.text(767 if left else 813, y, f"C{i}", 12, "#fff", "start" if left else "end", 700, block=False)
    for i in range(1, 7):
        left = i % 2
        y = 880 + 50 * ((i - 1) // 2)
        p.text(745 if left else 835, y + 21, use[i][2], 11, "#b9c0c5", "middle", 500, block=False)

    p = add("K1", "Relay K1", "Panasonic CB1-M-12V, 40 A", 700, 1130, 190, 160,
            "A relay is a switch that another wire turns on. Inside is a coil (an electromagnet): 12 V on the coil pulls the heavy contact shut.",
            "Lets power through to the motor controller. No coil power means no motor power. The stop button opens its coil wire.",
            "Seen from the tab side, as Panasonic draws it. Tab 87a stays empty.", ("Panasonic CB relay data sheet",), short="Relay K1", prio=3)
    p.rect(700, 1130, 190, 160, "#1f2225", 8)
    p.rect(708, 1138, 174, 144, "#2c3034", 5)
    p.pin("30", 730, 1210, "tab 30, power in", "tab", "30", 0, -22, 13)
    p.pin("87", 860, 1210, "tab 87, power out when on", "tab", "87", 0, -22, 13)
    p.pin("86", 790, 1160, "tab 86, coil", "tabh", "86", 26, 0, 13)
    p.pin("87a", 790, 1210, "tab 87a, empty", "tabh", "87a", 0, 16, 11, "#8b9298")
    p.pin("85", 790, 1260, "tab 85, coil", "tabh", "85", 26, 0, 13)
    p.title(800, 1106, sub=False, size=19)

    p = add("D3", "Diode D3", "1N4007", 940, 1140, 40, 110, "A diode is a one-way valve for current. The stripe marks the end that faces plus.",
            "When the coil switches off it kicks back a sharp voltage spike. This gives the spike a safe loop to die in.", "", prio=8, short="D3",
            warn="Backwards it is a short circuit and blows fuse C5.")
    p.path("M960 1150V1240", stroke=STEEL2, sw=3)
    p.rect(949, 1172, 22, 46, "#26292c", 4)
    p.rect(949, 1177, 22, 7, "#e6e9eb", 0)
    p.pin("K", 960, 1150, "striped end", "lead")
    p.pin("A", 960, 1240, "plain end", "lead")
    p.title(992, 1196, "start", size=14, sub=False)

    p = add("D1", "Diode D1", "MBR1045G, 10 A", 720, 1350, 140, 90, "A big one-way valve with a metal tab. The tab is the same point as the K leg.",
            "Sits across relay K1. If the wheels are still turning when K1 opens, the motors act like generators, and this lets that current back to the battery.",
            "Leg order K then A is the standard for this case.", prio=7, short="D1", warn="The metal tab is live. Cover it.")
    p.pin("K", 770, 1360, "K leg and tab (stripe end)", "lead", "K", -18, 4, 13, "#8b9298")
    p.pin("A", 810, 1360, "A leg", "lead", "A", 18, 4, 13, "#8b9298")
    p.path("M770 1360V1380M810 1360V1380", stroke=STEEL2, sw=5)
    p.rect(755, 1380, 70, 34, "#26292c", 3)
    p.rect(755, 1414, 70, 22, STEEL, 3)
    p.circ(790, 1425, 6, "#6d7479")
    p.title(842, 1400, "start", size=15)

    # ---------------------------------------------------------------- motor controller
    p = add("RC1", "Motor controller", "RoboClaw 2x15A", 1060, 620, 560, 480, "A RoboClaw 2x15A by Basicmicro. It drives two motors and counts their turns.",
            "Takes speed orders from the Jetson and feeds each motor just enough power to hold that speed.",
            "Every screw and pin is as printed on the board (Pololu's photo and Basicmicro's data sheet). On S1 to S5 the edge pin is the signal, then +5 V, then ground. EN1 and EN2 have only A and B: their 5 V and ground come from the two + − columns.",
            ("Basicmicro RoboClaw 2x15A data sheet", "Pololu item 3683 photo"), short="Motor controller", prio=1,
            warn="The − screw is the one to check twice. If it comes loose, motor current goes home through the thin signal wires and ruins the board.")
    p.rect(1060, 620, 560, 480, "#c2272d", 12)
    for cx, cy in ((1084, 646), (1596, 646), (1084, 1076), (1596, 1076)):
        p.circ(cx, cy, 13, "#e8d9a8")
        p.circ(cx, cy, 8, "#7d1519")
    p.rect(1060, 836, 560, 150, "#aab0b5", 4)
    for i in range(14):
        p.path(f"M{1075+40*i} 840l{-8 if i < 7 else 8} 142", stroke="#d7dbde", sw=8)
    p.rect(1120, 652, 400, 94, "#17191b", 5)
    p.text(1340, 890, "Motor controller", 24, "#17191b", weight=700, cls="pi")
    p.text(1340, 920, "RoboClaw 2x15A", 16, "#33383c", weight=600, cls="pi")
    cols = [("S5", 1140), ("S4", 1180), ("S3", 1220), ("S2", 1260), ("S1", 1300), ("EN2", 1340), ("EN1", 1380), ("+ −", 1420), ("+ −", 1460), ("LB IN", 1500)]
    for k, (n, x) in enumerate(cols):
        p.text(x, 764, n, 13 if len(n) < 4 else 12, "#fff", weight=700)
        if k < 5:
            p.pin(n, x, 670, f"{n} signal", "hdr")
            p.pin(n + "+", x, 700, f"{n} +5 V", "hdr")
            p.pin(n + "-", x, 730, f"{n} ground", "hdr")
        elif n.startswith("EN"):
            p.pin(n + "A", x, 700, f"{n} A", "hdr")
            p.pin(n + "B", x, 730, f"{n} B", "hdr")
        elif n == "LB IN":
            p.pin("LB+", x, 700, "LB IN +", "hdr")
            p.pin("LB-", x, 730, "LB IN −", "hdr")
        else:
            c = "ab"[k - 7]
            p.pin("+" + c, x, 700, "+ column, 5 V", "hdr")
            p.pin("-" + c, x, 730, "− column, ground", "hdr")
    p.text(1108, 670, "S", 12, "#fff", weight=700)
    p.text(1108, 700, "+", 15, "#fff", weight=700)
    p.text(1108, 730, "−", 15, "#fff", weight=700)
    p.rect(1538, 622, 40, 30, STEEL, 3, STEEL2)
    p.text(1558, 664, "USB", 11, "#fff", block=False)
    for i, n in enumerate(("ERR", "STAT2", "STAT1")):
        p.rect(1068, 776 + i * 18, 12, 8, "#f3e7b5", 2)
        p.text(1086, 780 + i * 18, n, 10, "#f6c9cb", "start", 500, block=False)
    p.text(1360, 804, "LB IN: 12 V for its brain only", 12, "#ffdfe0", weight=500, block=False)
    p.rect(1104, 1022, 472, 66, "#17191b", 4)
    for n, k, x in (("M2A", "M2A", 1140), ("M2B", "M2B", 1220), ("−", "B-", 1300), ("+", "B+", 1380), ("M1B", "M1B", 1460), ("M1A", "M1A", 1540)):
        p.pin(k, x, 1060, f"{n} screw", "screw", n, 0, -54, 16 if len(n) > 1 else 22)

    p = add("R3", "Resistor R3, 1k", "", 1170, 540, 100, 40, "A 1,000 ohm resistor: a part that lets only a little current through.",
            "Holds pin S3 at 5 V, so it only drops to 0 V when relay K2 says stop.", "", prio=8, short="R3")
    p.path("M1180 570H1260", stroke=STEEL2, sw=3)
    p.rect(1196, 560, 48, 20, "#d8bd8a", 8)
    for i, c in enumerate(("#6b3e1e", "#17191b", "#c9362e", "#c9a23c")):
        p.rect(1203 + i * 10, 560, 4, 20, c, 0)
    p.pin("1", 1180, 570, "one end", "lead")
    p.pin("2", 1260, 570, "other end", "lead")
    p.title(1220, 544, size=14, sub=False)

    # ---------------------------------------------------------------- brake resistors and K2
    for n, x, side in ((1, 1670, "left"), (2, 1740, "right")):
        p = add(f"RB{n}", f"Brake {n}", "1 ohm 25 W", x - 20, 770, 40, 210, f"A 1 ohm power resistor in a ribbed metal case (Ohmite HS25), for the {side} motor.",
                f"When the rover is stopped, relay K2 joins the {side} motor to this. A turning motor then has to push current through it, which drags the wheel down to a crawl.",
                "The 25 W rating needs a metal plate behind it. On plywood it can take much less, which is fine: each stop is only a few joules.", prio=6, short=f"Brake {n}",
                warn="It slows a roll-away. It is not a parking brake: carry a wheel wedge.")
        p.path(f"M{x} 780V970", stroke=STEEL2, sw=4)
        p.rect(x - 20, 800, 40, 150, "#c9a23c", 4)
        for i in range(8):
            p.path(f"M{x-20} {812+i*18}H{x+20}", stroke="#8e6f1e", sw=3)
        p.rect(x - 13, 822, 26, 106, "#e4c772", 3)
        p.text(x, 875, f"RB{n}  1 ohm", 13, "#3c2f05", rot=-90)
        p.pin("1", x, 780, "top lug", "lead")
        p.pin("2", x, 970, "bottom lug", "lead")

    p = add("KS2", "Relay K2 in its socket", "784-4C-12D on 784-4C-SKT-1", 1820, 720, 260, 400,
            "Four switches (called poles) moved together by one coil, plugged into a socket with numbered screws.",
            "When it drops out it does three jobs at once: cuts the servos, tells the motor controller to stop, and joins each motor to its brake resistor.",
            "Screw numbers and places are from AutomationDirect's drawing, seen from above. Pole 1 is 9, 5, 1. Pole 2 is 10, 6, 2. Pole 3 is 11, 7, 3. Pole 4 is 12, 8, 4. Its coil current is not published.",
            ("AutomationDirect 784-4C-SKT-1 and 784-4C-12D drawings",), short="Relay K2", prio=2,
            warn="Battery voltage while charging (14.6 V) may be above what this coil likes. Pull the key when you charge.")
    p.rect(1820, 720, 260, 400, "#3a3f44", 8)
    p.rect(1836, 856, 228, 126, "#d9dde0", 6, "#9aa1a6", 2)
    p.rect(1846, 866, 208, 106, "#e98b3a", 4, extra='fill-opacity=".35"')
    p.text(1950, 900, "Relay K2", 22, "#17191b", weight=700, cls="pi")
    p.text(1950, 926, "4 poles, 12 V coil", 14, "#33383c", weight=500, cls="pi")
    for i in range(4):
        x = 1860 + 60 * i
        p.pin(str(8 - i), x, 750, f"screw {8-i}", "screw", str(8 - i), 0, 22, 13)
        p.pin(str(4 - i), x, 810, f"screw {4-i}", "screw", str(4 - i), 0, 22, 13)
        p.pin(str(12 - i), x, 1080, f"screw {12-i}", "screw", str(12 - i), 0, -22, 13)
    p.pin("14", 1860, 1020, "screw 14 (A2), coil", "screw", "14", -24, 0, 12)
    p.pin("13", 2040, 1020, "screw 13 (A1), coil", "screw", "13", 24, 0, 12)

    p = add("D4", "D4", "1N4007", 1900, 1000, 100, 40, "A small diode across K2's coil screws. The striped end goes to screw 13.",
            "Soaks up the spike when the coil switches off, same as D3.", "", prio=9, warn="Backwards it is a short circuit and blows fuse C5.", short="D4")
    p.path("M1910 1020H1990", stroke=STEEL, sw=3)
    p.rect(1926, 1010, 48, 20, "#17191b", 4)
    p.rect(1960, 1010, 7, 20, "#e6e9eb", 0)
    p.text(1943, 1020, "D4", 12, "#fff", block=False)
    p.pin("A", 1910, 1020, "plain end", "lead")
    p.pin("K", 1990, 1020, "striped end", "lead")

    # ---------------------------------------------------------------- servo supply
    p = add("BEC", "Servo supply, 7.4 V", "Spektrum SPMX-1016", 1700, 1180, 240, 100, "A small converter (a BEC, the hobby word for it): 12.8 V in, 7.4 V out, 10 A all day.",
            "Feeds both steering servos. Relay K2 switches its input, so a stop also takes the push out of the steering.",
            "Put the jumper on the two outer pins for 7.4 V (from its manual). The lead colours were not confirmed: red should be plus. Check with a meter.",
            ("Spektrum UBEC 10A manual",), short="Servo supply", prio=3, warn="Measure 7.4 V at the far end before you plug in a servo.")
    p.rect(1724, 1180, 192, 100, "#23262a", 10)
    p.rect(1740, 1190, 160, 80, "#2f3338", 6)
    p.text(1820, 1210, "Servo supply", 17, "#fff", weight=700, cls="pi")
    p.text(1820, 1232, "SPMX-1016", 13, "#b9c0c5", weight=500)
    for i in range(4):
        p.rect(1796 + i * 13, 1248, 8, 8, GOLD, 1)
    p.path("M1796 1261H1843", stroke="#4aa3dc", sw=4)
    p.text(1872, 1254, "7.4 V", 11, "#9fd0f0", block=False)
    p.path("M1916 1200H1930M1724 1200H1710", stroke="#c9362e", sw=6)
    p.path("M1916 1250H1930M1724 1250H1710", stroke="#17191b", sw=6)
    p.pin("IN+", 1930, 1200, "input plus", "lead", "IN +", -26, 0, 11)
    p.pin("IN-", 1930, 1250, "input minus", "lead", "IN −", -26, 0, 11)
    p.pin("OUT+", 1710, 1200, "output plus", "lead", "OUT +", 40, 0, 11)
    p.pin("OUT-", 1710, 1250, "output minus", "lead", "OUT −", 40, 0, 11)

    for k, n, y, c in (("WGP", "Splitter +", 1350, "#e98b3a"), ("WGN", "Splitter −", 1440, "#8f979c")):
        p = add(k, n, "3-way lever connector", 1660, y - 20, 110, 50, "A lever connector: lift a lever, push in a bare wire, snap it shut.",
                "Splits the one servo supply lead into two, one for each servo. Each servo can ask for several amps, so do not run this through the thin servo board.",
                "Not on the parts list yet: buy two, rated 20 A (WAGO 221-413 or the same type).", prio=8, short=n)
        p.rect(1660, y - 20, 110, 50, "#e9edf0", 5, "#9aa1a6", 2)
        for i in range(3):
            p.rect(1669 + i * 33, y - 17, 26, 22, c, 3)
            p.pin(str(i + 1), 1680 + i * 30, y + 20, f"slot {i+1}", "lead")
        p.text(1780, y + 4, n[-1], 20, anchor="start", weight=700, cls="pn")

    # ---------------------------------------------------------------- signal board, servo board, IMU
    p = add("SB", "Buffer board", "74HCT125 on a small perfboard", 1860, 1350, 200, 160, "A small piece of perfboard (a board full of holes) with one chip, two 1k resistors and one small capacitor. You solder it.",
            "The Jetson and the servo board speak in 3.3 V pulses. The servos expect 5 V. This chip lifts the pulses to 5 V.",
            "Chip pins are TI's standard order for the SN74HCT125N. The edge pins are your own: lay them out like this.", ("TI SN74HCT125 data sheet",), short="Buffer board", prio=4)
    p.rect(1860, 1350, 200, 160, "#a9752f", 6)
    for i in range(12):
        for j in range(9):
            p.circ(1876 + i * 15.3, 1362 + j * 17, 1.7, "#6d4716")
    p.rect(1908, 1404, 104, 44, "#1b1d1f", 3)
    p.circ(1916, 1426, 4, "#4b5055")
    for i in range(7):
        p.rect(1914 + i * 14, 1396, 6, 8, STEEL, 0)
        p.rect(1914 + i * 14, 1448, 6, 8, STEEL, 0)
    p.text(1964, 1426, "74HCT125", 14, "#fff")
    p.pin("5V", 1880, 1360, "5V", "hdr", "5V", 0, 16, 12)
    p.pin("GND", 1910, 1360, "GND", "hdr", "GND", 8, 16, 12)
    p.pin("IN0", 2050, 1420, "IN 0", "hdr", "IN0", -20, 0, 11)
    p.pin("IN1", 2050, 1450, "IN 1", "hdr", "IN1", -20, 0, 11)
    p.pin("OUTR", 1910, 1500, "OUT right", "hdr", "R", 0, -18, 13)
    p.pin("OUTL", 1940, 1500, "OUT left", "hdr", "L", 0, -18, 13)
    p.text(1990, 1482, "to servos", 11, "#fff", block=False)
    p.title(1960, 1324, size=17, sub=False)

    p = add("PCA", "Servo board", "Adafruit 815 (PCA9685)", 2120, 1340, 420, 180, "A board that makes steady servo pulses, up to 16 of them.",
            "The Jetson tells it an angle over two wires (I2C, a simple two-wire bus) and it keeps the pulse going.",
            "Pin order is from Adafruit's own photo. The pins on the left and right edges are the same six, so the motion sensor just carries on from the right side.",
            ("Adafruit 815 photo",), short="Servo board", prio=3, warn="Leave its V+ and the blue screw terminal empty. Servo power does not go through this board.")
    p.rect(2120, 1340, 420, 180, "#1d4f91", 10)
    p.rect(2280, 1344, 70, 40, "#4aa3dc", 3)
    p.circ(2298, 1364, 10, STEEL)
    p.circ(2332, 1364, 10, STEEL)
    p.text(2315, 1396, "V+  GND (empty)", 11, "#cfe0f5", block=False)
    p.text(2330, 1420, "Servo board", 19, "#fff", weight=700, cls="pi")
    p.text(2330, 1442, "PCA9685", 13, "#cfe0f5", weight=500)
    for k, (n, lab) in enumerate((("GND", "GND"), ("OE", "OE"), ("SCL", "SCL"), ("SDA", "SDA"), ("VCC", "VCC"), ("V+", "V+"))):
        p.pin(n, 2140, 1350 + 20 * k, lab + " (left side)", "tiny", lab, 12, 0, 12, "#fff", "start")
        p.pin(n + "R", 2520, 1350 + 20 * k, lab + " (right side)", "tiny", lab, -12, 0, 12, "#fff", "end")
    for c in range(16):
        x = 2180 + 20 * c + 10 * (c // 4)
        for j, (s, t) in enumerate((("", "PWM"), ("V", "V+"), ("G", "GND"))):
            p.pin(f"{c}{s}", x, 1470 + 20 * j, f"channel {c} {t}", "tiny")
    p.text(2160, 1456, "0", 12, "#fff", block=False)

    p = add("IMU", "Motion sensor", "BNO085, optional", 2600, 1350, 140, 160, "A tilt and turn sensor, Adafruit 4754.",
            "Tells the Jetson which way the rover leans and turns. Optional: each D435i camera has one inside already.",
            "Pin order is from Adafruit's own photo.", ("Adafruit 4754 photo",), short="Motion sensor", prio=7, optional=True)
    p.rect(2600, 1350, 140, 160, "#22262a", 10)
    for cx in (2616, 2724):
        p.circ(cx, 1366, 8, "#d9b04a")
        p.circ(cx, 1366, 5, "#1a1d1f")
    p.rect(2650, 1396, 40, 34, "#3b3f43", 3)
    p.text(2670, 1382, "BNO085", 13, "#fff")
    for k, n in enumerate(("VIN", "3Vo", "GND", "SCL", "SDA", "INT")):
        p.pin(n, 2620 + 20 * k, 1490, n, "tiny")
        p.text(2620 + 20 * k, 1462, n, 11, "#fff", rot=-90)
    p.title(2670, 1324, size=17, sub=False)

    # ---------------------------------------------------------------- Jetson
    p = add("JET", "Jetson Xavier", "you own it", 2240, 620, 390, 640, "The rover's computer, an NVIDIA Jetson Xavier. There are two kits: the AGX is a block with a big black heatsink, the NX is a flat board with four USB-A ports.",
            "Looks through the cameras, decides where to go, and sends orders to the motor controller and servo board. The stop button does not switch it off, so it can tell you what happened.",
            "The order of the 40 pins is real and is the same for the pins used here on both kits. Where the pin strip and ports sit on the board is only a sketch. Pin 1 has a square pad or a small arrow: find it first.",
            ("JetsonHacks AGX Xavier and Xavier NX header tables", "NVIDIA carrier board specifications"), short="Jetson", prio=1,
            warn="The pins take 3.3 V at most, never 5 V. On the AGX the small jumper J514 must sit on pins 1 and 2 (3.3 V).")
    p.rect(2240, 620, 390, 640, "#1f5c3a", 12)
    p.rect(2248, 650, 56, 596, "#17191b", 5)
    nm = {1: "3.3 V", 2: "5 V", 3: "SDA", 4: "5 V", 5: "SCL", 6: "GND", 8: "TX", 9: "GND", 10: "RX", 13: "IO", 14: "GND", 15: "IO", 17: "3.3 V", 20: "GND", 25: "GND", 30: "GND", 34: "GND", 39: "GND"}
    for k in range(1, 41):
        row = (k - 1) // 2
        x, y = (2260 if k % 2 else 2290), 660 + 30 * row
        used = k in (1, 2, 3, 4, 5, 6, 8, 9, 10, 13, 14, 15, 17, 20, 25, 30)
        p.pin(str(k), x, y, f"pin {k}" + (f" ({nm[k]})" if k in nm else ""), "hdr")
    for row in range(20):
        a, b = 2 * row + 1, 2 * row + 2
        y = 660 + 30 * row
        s = f"{a} {nm.get(a, '')}".strip()
        t = f"{b} {nm.get(b, '')}".strip()
        hot = a in (1, 3, 5, 9, 13, 15, 17, 25)
        hot2 = b in (2, 4, 6, 8, 10, 14, 20, 30)
        p.text(2312, y, s, 12, "#fff" if hot else "#7fae93", "start", 700 if hot else 500)
        p.text(2376, y, t, 12, "#fff" if hot2 else "#7fae93", "start", 700 if hot2 else 500)
    p.rect(2446, 700, 168, 540, "#22262a", 8)
    for i in range(12):
        p.path(f"M{2458+i*13} 710V1230", stroke="#33383d", sw=5)
    p.rect(2454, 880, 152, 120, "#22262a", 4)
    p.text(2530, 906, "Jetson", 26, "#fff", weight=700, cls="pi")
    p.text(2530, 936, "Xavier", 26, "#fff", weight=700, cls="pi")
    p.art.append('<g class="v-agx">')
    p.text(2530, 968, "AGX kit", 15, "#b9c0c5", weight=500, block=False)
    p.art.append('</g><g class="v-nx">')
    p.text(2530, 968, "NX kit", 15, "#b9c0c5", weight=500, block=False)
    p.art.append("</g>")
    p.rect(2276, 612, 48, 34, "#17191b", 4)
    p.pin("DC+", 2290, 630, "power jack, centre (+)", "lead")
    p.pin("DC-", 2310, 630, "power jack, sleeve (−)", "lead")
    p.text(2356, 640, "DC IN", 12, "#fff", block=False)
    p.art.append('<g class="v-agx">')
    p.text(2462, 654, "USB-C host", 11, "#fff", block=False)
    p.text(2532, 654, "flashing", 11, "#9cc4ad", block=False)
    p.text(2592, 654, "USB-A", 11, "#9cc4ad", block=False)
    p.art.append('</g><g class="v-nx">')
    p.text(2512, 654, "four USB-A ports", 12, "#fff", block=False)
    p.art.append("</g>")
    p.pin("USBC", 2460, 630, "USB-C port (not the flashing one)", "usbc", only="agx")
    p.pin("USBC2", 2530, 630, "USB-C flashing port", "usbc", only="agx")
    p.pin("USBA", 2590, 630, "USB-A port", "usb", only="agx")
    for i in range(4):
        p.pin(f"A{4-i}", 2450 + 40 * i, 630, f"USB-A port {4-i}", "usb", only="nx")

    p = add("R2P", "Pull-up plug", "two 1k resistors", 2160, 820, 70, 110, "A 3-pin socket with two 1k resistors soldered across its back. It pushes onto Jetson pins 13, 15 and 17.",
            "Holds the two bumper pins at 3.3 V until a bumper wire pulls them to ground. With the resistors right at the Jetson, a broken bumper wire reads the same as a hit.",
            "Use 1k, not 10k. The Jetson's level chip holds its last state, and 10k is too weak to move it. Test both bumpers before every drive.", short="Pull-up plug", prio=8)
    p.rect(2160, 820, 70, 110, "#17191b", 5)
    for y in (855, 885):
        p.rect(2193, y - 7, 18, 14, "#d8bd8a", 5)
        p.rect(2198, y - 7, 3, 14, "#6b3e1e", 0)
        p.rect(2204, y - 7, 3, 14, "#c9362e", 0)
    p.pin("L", 2170, 840, "left bumper wire, joined to Jetson pin 13", "hdr", "L", 13, 14, 12)
    p.pin("R", 2170, 870, "right bumper wire, joined to Jetson pin 15", "hdr", "R", 13, 14, 12)
    p.pin("13", 2220, 840, "to pin 13", "hdr")
    p.pin("15", 2220, 870, "to pin 15", "hdr")
    p.pin("17", 2220, 900, "to pin 17", "hdr")
    p.path("M2226 840H2254M2226 870H2254M2226 900H2254", stroke=GOLD, sw=4)

    p = add("J1", "Jetson plug", "Switchcraft 760Z, 5 A", 2270, 535, 60, 80, "A barrel plug, 5.5 mm outside and 2.5 mm inside, with two solder lugs. The centre is plus.",
            "Carries 12.8 V straight into the Jetson. Both Xavier kits take 9 to 20 V, so no converter is needed.",
            "", short="Jetson plug", prio=7, warn="Check with a meter that the centre is plus before it ever goes in. Tie the cable so it cannot shake out.")
    p.rect(2284, 560, 32, 40, "#26292c", 5)
    p.rect(2291, 598, 18, 24, STEEL, 2)
    p.pin("tip", 2280, 550, "centre lug (+)", "lead")
    p.pin("sleeve", 2320, 550, "outside lug (−)", "lead")
    p.title(2344, 584, "start", size=14, sub=False)

    p = add("D2", "D2", "1.5KE18A", 2250, 480, 100, 40, "A surge diode: it does nothing until the voltage jumps above about 17 V, then it soaks up the spike.",
            "Guards the Jetson from voltage kicks.", "", short="D2", prio=9, warn="The band goes to plus. Backwards it is a short circuit.")
    p.path("M2260 500H2340", stroke=STEEL2, sw=4)
    p.rect(2276, 489, 48, 22, "#26292c", 5)
    p.rect(2281, 489, 7, 22, "#e6e9eb", 0)
    p.text(2304, 500, "D2", 12, "#fff", block=False)
    p.pin("K", 2260, 500, "banded end", "lead")
    p.pin("A", 2340, 500, "plain end", "lead")

    p = add("HUB", "USB hub", "Waveshare USB3.2-Gen1-HUB-4U", 2250, 340, 370, 110, "A powered USB 3 hub in a metal box. Only needed with the AGX Xavier, which has too few ports.",
            "Feeds four cameras and joins them to one Jetson port.", "Port order is from Waveshare's photos, turned around so the cameras are on top.", ("Waveshare product photos",),
            only="agx", prio=3)
    p.rect(2238, 356, 394, 70, "#17191b", 6)
    p.rect(2250, 340, 370, 110, "#202326", 6)
    for i in range(4):
        p.rect(2292 + i * 70, 342, 36, 40, "#5fbf3a", 3)
        p.pin(f"P{4-i}", 2310 + i * 70, 350, f"USB{4-i}", "usb", f"USB{4-i}", 0, 24, 11, "#10230a")
    p.text(2435, 396, "USB hub", 18, "#fff", weight=700, cls="pi")
    p.pin("V+", 2280, 440, "VIN post (7 to 36 V)", "screw", "VIN", 0, -20, 11)
    p.pin("V-", 2320, 440, "ground post", "screw", "GND", 0, -20, 11)
    p.pin("UP", 2460, 440, "USB in", "usb", "USB in", 0, -22, 11)
    p.circ(2530, 432, 9, "#5fbf3a")
    p.circ(2530, 432, 4, "#17191b")
    p.text(2554, 432, "DC", 11, "#9aa1a6", block=False)
    p.circ(2596, 432, 4, "#e2453c")

    # ---------------------------------------------------------------- lid, fan, cameras
    p = add("S1", "Emergency stop button", "GCX3131 and one extra block", 1000, 70, 390, 180, "A red mushroom button with two separate contacts behind it. NC means normally closed: the contact is joined until you press.",
            "Press it and both contacts open. One drops relay K1, the other drops relay K2. Either one alone stops the drive.",
            "Seen from behind. The screw numbers are not confirmed: many blocks say 1 and 2. Any NC pair works either way round. Make sure both blocks say NC.", short="Stop button", prio=1,
            warn="Twist to release. The relays come straight back, so the software must wait for a person to say go.")
    p.own = 0.4
    p.block.append((1008, 78, 164, 164, "the red button"))
    p.circ(1090, 160, 78, "#e7c21d")
    p.circ(1090, 160, 60, "#cf2222", "#8d1414", 4)
    p.circ(1078, 146, 22, "#e65050")
    p.text(1090, 166, "STOP", 22, "#fff", weight=800)
    for n, x in (("A", 1260), ("B", 1350)):
        p.rect(x - 38, 84, 76, 152, "#c9362e", 5)
        p.rect(x - 30, 92, 60, 136, "#e4e8ea", 4)
        p.pin(n + "1", x, 110, f"contact {n}, screw 1", "screw")
        p.pin(n + "2", x, 210, f"contact {n}, screw 2", "screw")
        p.path(f"M{x} 122V146l14 24M{x} 198V174h8", stroke="#33383c", sw=3)
        p.text(x - 18, 160, n, 18, "#17191b", weight=700)
        p.text(x + 20, 142, "NC", 11, "#33383c", block=False)
    p.title(1200, 54, size=20, sub=False)

    p = add("FAN", "Fan", "Noctua NF-A4x10 5V", 1450, 80, 130, 130, "A quiet 40 mm fan that runs on 5 V.", "Pulls warm air out of the bay.",
            "Plug order black, yellow, green (ground, +5 V, speed) is from memory, not checked. Go by the colours.", prio=5)
    p.rect(1450, 80, 130, 130, "#7a4a2a", 8)
    p.circ(1515, 138, 50, "#c9a27a")
    for a in range(7):
        p.path("M1515 138q26 -14 34 -34", stroke="#7a4a2a", sw=11, extra=f'transform="rotate({a*51.4:.1f} 1515 138)"')
    p.circ(1515, 138, 16, "#7a4a2a")
    p.pin("GND", 1490, 200, "black, ground", "hdr")
    p.pin("5V", 1520, 200, "yellow, +5 V", "hdr")
    p.pin("TACH", 1550, 200, "green, speed (empty)", "hdr")
    p.title(1515, 60, size=18, sub=False)

    for i, (n, w) in enumerate((("Rear camera", 4), ("Right camera", 3), ("Left camera", 2), ("Front camera", 1))):
        x = 1680 + 260 * i
        p = add(f"CAM{w}", n, "RealSense D435i", x, 84, 220, 110, "An Intel RealSense D435i depth camera. You own four.",
                f"Sees colour and distance, looking out of the {n.split()[0].lower()}.", "Seen from the front. Its real port is USB-C.", prio=3,
                warn="The cable must say USB 3 or 5 Gbit/s, and be 2 m or shorter.")
        p.rect(x, 100, 220, 72, "#c8cdd1", 36)
        p.rect(x + 8, 108, 204, 56, "#17191b", 28)
        for cx, r in ((36, 13), (84, 10), (136, 13), (182, 13)):
            p.circ(x + cx, 136, r, "#3b4c66")
            p.circ(x + cx, 136, r * .5, "#0c0f12")
        p.pin("USB", x + 110, 180, "USB-C port", "usbc")
        p.title(x + 110, 76, size=18, sub=False)

    # ---------------------------------------------------------------- wheels and bumper
    for k, n, x in (("MOTR", "Right motor", 1080), ("MOTL", "Left motor", 1380)):
        p = add(k, n, "goBILDA 5203, 28 x 99.5 counts", x, 1640, 260, 180, "A goBILDA Yellow Jacket gear motor. You own two. The small 4-pin plug is its encoder, a sensor that counts turns.",
                f"Turns the {n.split()[0].lower()} back wheel.", "Order 1 to 6 is moulded on the motor's cap: M−, M+, VCC, GND, Ch. A, Ch. B. The encoder cable's colours at that plug are red, black, blue, white in the same order (photo).",
                ("goBILDA motor cap and cable photos",), short=n, prio=2, warn="To push the rover by hand, unplug the two round bullets. Otherwise the brake resistor fights you.")
        p.rect(x + 8, 1640, 244, 56, "#2b2e31", 10)
        p.rect(x + 30, 1696, 200, 70, "#f0b81e", 6)
        p.rect(x + 46, 1766, 168, 30, "#9aa1a6", 4)
        p.rect(x + 118, 1796, 24, 24, STEEL2, 2)
        p.text(x + 130, 1722, n, 21, "#17191b", weight=700, cls="pi")
        p.text(x + 130, 1746, "goBILDA Yellow Jacket", 13, "#4a3a08", weight=600)
        p.rect(x + 112, 1642, 116, 20, "#eceff1", 3)
        for pn, px, lab, st, t in (("M-", 30, "M− (black bullet)", "bullet", "M−"), ("M+", 70, "M+ (red bullet)", "bullet", "M+"), ("VCC", 130, "VCC, 5 V", "tiny", "VCC"),
                                   ("GND", 160, "GND", "tiny", "GND"), ("A", 190, "Ch. A", "tiny", "A"), ("B", 220, "Ch. B", "tiny", "B")):
            p.pin(pn, x + px, 1650, lab, st, t, 0, 24, 11 if len(t) > 2 else 13)

    for k, n, x in (("SRVR", "Right servo", 1700), ("SRVL", "Left servo", 1900)):
        p = add(k, n, "55 kg class", x, 1640, 160, 180, "A strong steering servo: a motor that turns to the angle it is told and holds it.",
                f"Steers the {n.split()[0].lower()} front wheel.", "Wire order is the usual hobby one: signal, plus, minus. The colours (often white or orange, red, black or brown) were not confirmed for this servo. Plus is always the middle wire.",
                short=n, prio=3)
        p.rect(x + 14, 1676, 132, 124, "#23262a", 8)
        p.rect(x, 1700, 160, 20, "#33383c", 4)
        p.rect(x + 30, 1640, 80, 30, "#17191b", 3)
        p.circ(x + 80, 1770, 20, "#8f979c", "#5d6468", 3)
        p.circ(x + 80, 1770, 6, "#3b3f43")
        p.text(x + 80, 1734, n, 18, "#fff", weight=700, cls="pi")
        for pn, px, lab, t in (("SIG", 40, "signal", "SIG"), ("+", 70, "plus (7.4 V)", "+"), ("-", 100, "minus", "−")):
            p.pin(pn, x + px, 1650, lab, "hdr")
            p.text(x + px, 1688, t, 12, "#fff")

    for k, n, x in (("SWR", "Right bumper switch", 2200), ("SWL", "Left bumper switch", 2500)):
        p = add(k, n, "Omron SS-01GL2", x, 1640, 200, 180, "A small snap switch with a roller, behind the front bumper. COM joins to NC until the roller is pushed.",
                "Tells the Jetson that side has hit something. It does not cut power, so the rover can still back away.",
                "Terminal order COM, NO, NC is from Omron's drawing. Here the switch is turned upside down, so it reads NC, NO, COM.", ("Omron SS series data sheet",), short=n.replace(" switch", ""), prio=4,
                warn="Buy the SS-01GL2, not the SS-5GL2. The 5 A one is not made for such a tiny current and can read wrong.")
        p.rect(x + 10, 1666, 180, 84, "#26292c", 5)
        for cx in (70, 130):
            p.circ(x + cx, 1728, 8, "#4b5055")
        p.path(f"M{x+30} 1750L{x+160} 1778", stroke=STEEL, sw=6)
        p.circ(x + 160, 1790, 16, "#eceff1", "#9aa1a6", 3)
        p.circ(x + 160, 1790, 4, "#5d6468")
        for pn, px in (("NC", 40), ("NO", 100), ("COM", 160)):
            p.pin(pn, x + px, 1650, pn + (" (empty)" if pn == "NO" else ""), "tab", pn, 0, 30, 13, "#fff" if pn != "NO" else "#8b9298")
        p.text(x + 100, 1708, n, 15, "#fff", weight=700, cls="pi")
    return P


ZONES = [
    ("Outside the rover", 30, 30, 490, 250, "out"),
    ("Rear wall and key post", 30, 310, 490, 490, "body"),
    ("Battery bay", 30, 830, 490, 470, "body"),
    ("In the lid", 960, 20, 450, 250, "body"),
    ("Fan plate", 1430, 20, 180, 250, "body"),
    ("Cameras, looking out on all four sides", 1640, 20, 1110, 250, "body"),
    ("On the plywood board", 580, 300, 2190, 1250, "wood"),
    ("At the wheels", 1050, 1600, 1060, 250, "body"),
    ("Front bumper", 2150, 1600, 600, 250, "body"),
]
SIZE = (2800, 1880)
