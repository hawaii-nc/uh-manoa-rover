"""PARTS_LIST.xlsx and parts.json from parts_data.py, laser_list.json, print_list.json and the research files.

    python cad/make_parts_list.py      (needs xlsxwriter)

Every count that the CAD model can answer is compared with the model first; a mismatch stops the run.
Formulas are written with their values, so the file also reads right in a previewer that does not calculate.
"""
import json
import os
import sys

import xlsxwriter
from xlsxwriter.utility import xl_rowcol_to_cell as cell

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import parts_data as P  # noqa: E402

WORK = os.environ.get("ROVER_V6_2_WORK", os.path.expanduser("~/rover_v6_2_work"))
NOT_LISTED = ("usb_c_plug", "wheel_rim", "wheel_valve", "front_wheel_rim", "front_wheel_valve", "bumper_rod", "estop_contact", "sensor", "lid_hinge_", "lid_latch_", "strap_bracket")
PIECES = {"Plywood, 15/32 in, 2 x 2 ft": 4}                     # one sheet, four pieces in the model
SCREW_CAD = {"M4 x 12": ("drive_motor_screw",), "M5 x 90": ("drive_tie_bolt",), "M5 x 45": ("drive_heel_bolt",), "#10-32 x 2-1/2 in": ("wheel_bolt",),
             "M5 x 70": ("kingpin_bolt_left", "kingpin_bolt_right"), "M5 x 60": ("pivot_bolt_1", "pivot_bolt_2", "pivot_bolt_3", "pivot_bolt_4"),
             "M6 x 25": ("pillow_bolt",), "M8 x 20": ("kingpin_screw",), "M5 x 20": ("board_screw_rail",), "M5 x 25": ("board_screw_floor",),
             "M3 x 16": ("lid_latch_screw",)}


def load(*p):
    return json.load(open(os.path.join(ROOT, *p)))


def check(model):
    left = {m["name"] for m in model if m["how"] in ("buy", "cut", "owned")}
    bad = []
    for r in P.BUY:
        if r[14]:
            got = {n for n in left if n.startswith(tuple(r[14]))}
            want = PIECES.get(r[2], r[5]) - (1 if "drive_plate_" in r[14] else 0)          # the test strip is not in the model
            if len(got) != want:
                bad.append((r[2], "list", want, "model", len(got)))
            left -= got
    left = [n for n in left if not n.startswith(NOT_LISTED)]
    if left:
        bad.append(("in the model, not in the list", left))
    names = [m["name"] for m in model]
    for size, pre in SCREW_CAD.items():
        got = sum(n.startswith(pre) for n in names)
        want = next(r[4] for r in P.SCREWS if r[1] == size)
        if got != want:
            bad.append((size, "list", want, "model", got))
    if bad:
        raise SystemExit("\n".join(map(str, bad)))
    print("counts agree with the model")


def metal_rows():
    rows = []
    stage = {"rear drive": 1, "front steering": 3}
    names = {"arm_plate": ("Arm plate, two per side", "Wheel bearing, 12 mm rod, motor plate. Outer and inner are the same"),
             "motor_plate": ("Motor plate", "goBILDA motor, 12 mm rod"), "kingpin_plate_top": ("Top kingpin plate", "Front beam end, top"),
             "kingpin_plate_bottom": ("Bottom kingpin plate", "Front beam end, bottom"), "kingpin_shim": ("Shim", "Between beam and kingpin plates"),
             "pivot_plate": ("Pivot plate", "Middle of the front beam, pillow blocks"), "pivot_strap": ("Strap", "Under the middle of the front beam"),
             "axle_guide": ("Axle guide, with a slot", "Back of the front cross rail: the 12 mm rod slides in it"),
             "axle_stop": ("Axle stop", "Inner face of each side rail, behind the front axle"),
             "bearing_test_strip": ("Test strip, order first", "Nothing: tells you which hole size fits the bearings")}
    for r in load("laser", "laser_list.json"):
        k = r["file"][:-4]
        n, j = names[k]
        t = "1/4 in (6.35 mm)" if "0.250" in r["material"] else "1/8 in (3.175 mm)"
        rows.append((stage[r["stage"]], n, "6061-T6 aluminium plate", t, f"{r['size_mm'][0]:g} x {r['size_mm'][1]:g} mm", r["qty"], "Laser cut", r["file"], j))
    rows.append((1, "Wheel shaft", "7075 aluminium, 1/2 in hex", "12.7 mm across flats", "127 mm (5 in)", 2, "Buy at length", "REV-21-2817", "Coupler, bearings, wheel hub"))
    ex = "6063 aluminium extrusion"
    for n, q, w, j in (("Side rail", 2, 640, "Everything"), ("Cross rail", 4, 429, "Side rails"), ("Short rail", 2, 170, "Cross rails 2 and 3, rear arms"),
                       ("Deck beam", 4, 360, "Corner posts and deck posts")):
        rows.append((2, n, ex, "20 x 20 mm, 6 mm slot", f"{w} mm", q, "Cut to length", f"HFS5-2020-{w}", j))
    rows.append((2, "Rear arm rod", "Hardened steel", "12 mm round", "110 mm", 2, "Buy at length", "PSFJ12-110", "Shaft supports, rear arms"))
    rows.append((3, "Front beam", "6005A aluminium extrusion", "20 x 40 mm, 6 mm slot", "472 mm", 1, "Cut to length", "HFS5-2040-472", "Kingpin plates, pivot plate"))
    rows.append((3, "Front pivot rod", "Hardened steel", "12 mm round", "450 mm", 1, "Buy at length", "PSFJ12-450", "Three pillow blocks, axle guide"))
    return sorted(rows, key=lambda r: r[0])


class Book:
    def __init__(self, path):
        self.b = xlsxwriter.Workbook(path)
        f = dict(font_name="Arial", font_size=10, valign="top")
        a = self.b.add_format
        self.t = a({**f, "font_size": 16, "bold": True})
        self.p = a({**f, "text_wrap": True})
        self.n = a({**f, "text_wrap": True, "font_color": "#555555"})
        self.h = a({**f, "bold": True, "font_color": "white", "bg_color": "#1F3A5F", "text_wrap": True, "border": 1, "border_color": "#C9CFD6"})
        g = {**f, "text_wrap": True, "bottom": 1, "bottom_color": "#D9DDE2"}
        self.c = a(g)
        self.b1 = a({**g, "bold": True})
        self.q = a({**g, "align": "center"})
        self.inp = a({**g, "num_format": "$#,##0.00", "font_color": "#0000FF"})
        self.est = a({**g, "num_format": "$#,##0.00", "font_color": "#0000FF", "bg_color": "#FFF6CC"})
        self.usd = a({**g, "num_format": "$#,##0.00;($#,##0.00);-"})
        self.tot = a({**f, "bold": True, "num_format": "$#,##0.00", "top": 1})
        self.totl = a({**f, "bold": True, "top": 1})
        self.link = a({**g, "font_color": "#0B5CAD", "underline": 1})
        self.tag = {k: a({**g, "bold": True, "bg_color": c, "align": "center"}) for k, c in
                    (("HAVE", "#CDEBD0"), ("BUY", "#DCE8F8"), ("OPTIONAL", "#EEEEEE"), ("INSTEAD", "#EEEEEE"), ("ONLY IF AGX", "#F6E3C5"))}
        self.sf = {k: a({**g, "num_format": "0.0", "bold": True, "bg_color": c, "align": "center"}) for k, c in
                   (("ok", "#CDEBD0"), ("mid", "#FFF0B8"), ("bad", "#F7C6C0"))}
        self.stage = a({**f, "bold": True, "font_size": 11, "bg_color": "#E8ECF1"})

    def sheet(self, name, title, sub, cols, widths, landscape=True):
        s = self.b.add_worksheet(name)
        s.hide_gridlines(2)
        s.write(0, 0, title, self.t)
        s.merge_range(1, 0, 1, min(len(cols), 9) - 1, sub, self.n)
        s.set_row(0, 24)
        s.set_row(1, 15 * (1 + len(sub) // 120))
        for i, (c, w) in enumerate(zip(cols, widths)):
            s.set_column(i, i, w)
            s.write(3, i, c, self.h)
        s.freeze_panes(4, 0)
        if landscape:
            s.set_landscape()
        s.fit_to_pages(1, 0)
        s.repeat_rows(3)
        return s


def main():
    model = json.load(open(os.path.join(WORK, "parts.json")))
    check(model)
    k = Book(os.path.join(ROOT, "PARTS_LIST.xlsx"))
    start = k.b.add_worksheet("Start here")

    # ---- buy list
    cols = ["Got it", "Stage", "Status", "Part", "Size and spec", "Need", "Buy", "Price each", "Cost", "Price is", "Seller", "Part no.", "Connects to", "What it does",
            "Watch out"]
    s = k.sheet("Buy list", "Buy list, in build order", "Green: you have it. Yellow price: my estimate, check it. The other prices were read on 2026-12-16 and leave out "
                "shipping and tax. Change Buy or Price each and the totals follow. Screws are on their own tab.", cols,
                [6, 15, 11, 30, 34, 6, 6, 10, 11, 9, 18, 18, 26, 28, 40])
    r0 = r = 4
    cost = {g: 0.0 for g in P.STAGES}
    est = 0.0
    agx = 0.0
    for st, how, item, what, spec, need, buy, price, known, seller, pn, url, joins, why, _ in P.BUY:
        s.write(r, 0, "", k.c)
        s.write(r, 1, P.STAGES[st], k.c)
        s.write(r, 2, how, k.tag[how])
        s.write(r, 3, item, k.b1)
        s.write(r, 4, spec, k.c)
        s.write(r, 5, need, k.q)
        s.write(r, 6, buy, k.q)
        if how == "HAVE":
            s.write(r, 7, "", k.c)
        else:
            s.write(r, 7, price, k.est if known == "est" else k.inp)
        v = round(buy * (price or 0), 2)
        s.write_formula(r, 8, f"=G{r + 1}*H{r + 1}" if how != "HAVE" else "=0", k.usd, v)
        s.write(r, 9, {"seen": "read", "est": "estimate", "": ""}[known], k.q)
        s.write_url(r, 10, url, k.link, seller) if url else s.write(r, 10, seller, k.c)
        s.write(r, 11, pn, k.c)
        s.write(r, 12, joins, k.c)
        s.write(r, 13, what, k.c)
        s.write(r, 14, why, k.c)
        cost[st] += v
        est += v if known == "est" else 0
        agx += v if how == "ONLY IF AGX" else 0
        r += 1
    last = r
    s.autofilter(3, 0, last - 1, len(cols) - 1)
    s.write(last, 3, "Total, without screws", k.totl)
    s.write_formula(last, 8, f"=SUM(I{r0 + 1}:I{last})", k.tot, round(sum(cost.values()), 2))

    # ---- metal
    mr = metal_rows()
    m = k.sheet("Metal", "Metal to cut or order, drive first", "Send the DXF files in laser/ to SendCutSend or OSH Cut, all in one order. Order the extrusion cut to length from "
                "MISUMI. Nothing else on the rover needs metal stock.", ["Got it", "Stage", "Piece", "Metal", "Thickness or section", "Size", "How many", "How", "File or part no.", "Bolts to"],
                [6, 24, 26, 28, 24, 18, 9, 14, 26, 40])
    for i, row in enumerate(mr):
        m.write(4 + i, 0, "", k.c)
        m.write(4 + i, 1, P.STAGES[row[0]], k.c)
        for j, v in enumerate(row[1:]):
            m.write(4 + i, 2 + j, v, k.b1 if j == 0 else k.q if j == 4 else k.c)
    e = 4 + len(mr)
    m.autofilter(3, 0, e - 1, 9)
    m.write(e, 2, "Pieces in all", k.totl)
    m.write_formula(e, 6, f"=SUM(G5:G{e})", k.b.add_format(dict(font_name="Arial", font_size=10, bold=True, top=1, align="center")), sum(x[5] for x in mr))
    m.write(e + 2, 2, "Holes to drill yourself, 5.5 mm, using the plates as guides: 8 in the 2040 beam (4 at the ends, 4 in the middle). Nothing else.", k.b.add_format(
        dict(font_name="Arial", font_size=10)))

    # ---- joins
    j = k.sheet("What connects to what", "What connects to what, in the order you build it", "Pictures 03, 04 and 06 in images/ show the rear arm and the front corner with the same names.",
                ["Done", "Step", "Stage", "This part", "Goes on", "With", "Watch out"], [6, 6, 24, 34, 42, 56, 52])
    for i, (st, n, a, b, w, o) in enumerate(P.JOINS):
        for c, v in enumerate(("", n, P.STAGES[st], a, b, w, o)):
            j.write(4 + i, c, v, k.q if c == 1 else k.b1 if c == 3 else k.c)
    j.autofilter(3, 0, 3 + len(P.JOINS), 6)

    # ---- screws
    sc = k.sheet("Screws", "Screws, nuts and washers", "Counted from the model and the joint list. Stainless is best outdoors. Yellow price: my estimate.",
                 ["Got it", "First used", "Size", "Kind", "Where", "Used", "Buy", "Cost of that many", "Price is", "Link"], [6, 24, 18, 30, 60, 7, 7, 12, 10, 10])
    rows = sorted(P.SCREWS, key=lambda x: x[0])
    scost = {g: 0.0 for g in P.STAGES}
    for i, (st, size, kind, where, used, buy, price, known, url) in enumerate(rows):
        for c, v in enumerate(("", P.STAGES[st], size, kind, where, used, buy)):
            sc.write(4 + i, c, v, k.q if c in (5, 6) else k.b1 if c == 2 else k.c)
        sc.write(4 + i, 7, price, k.est if known == "est" else k.inp)
        sc.write(4 + i, 8, {"seen": "read", "est": "estimate"}[known], k.q)
        sc.write_url(4 + i, 9, url, k.link, "page") if url else sc.write(4 + i, 9, "", k.c)
        scost[st] += price
        est += price if known == "est" else 0
    se = 4 + len(rows)
    sc.autofilter(3, 0, se - 1, 9)
    sc.write(se, 2, "Total", k.totl)
    sc.write_formula(se, 7, f"=SUM(H5:H{se})", k.tot, round(sum(scost.values()), 2))

    # ---- wood
    wd = load("wood", "wood_list.json")
    wo = k.sheet("Wood", "Plywood to cut", "All four pieces come out of one 2 x 2 ft sheet, 15/32 in (11.9 mm) thick. Straight cuts only. wood/drill_template.pdf prints at full size with every "
                 "hole on it. Paint or varnish all sides.", ["Done", "Stage", "Piece", "Size", "How many", "Holes, 5.5 mm, from the corner, mm", "What sits on it", "Bolts to"],
                 [6, 26, 28, 22, 9, 52, 44, 44])
    say = {"board": ("Electronics board", "Jetson, motor controller, fuse block, relays, servo supply", "Cross rails 3 and 4 (4 x M5 x 20), floor (2 x M5 x 25)"),
           "battery_side_strip": ("Battery strip, side", "Keeps the battery from sliding, carries the strap loops", "Cross rails 1 and 2 (2 x M5 x 20 each)"),
           "battery_back_strip": ("Battery strip, back", "Keeps the battery from sliding back", "Floor (2 x M5 x 25)")}
    for i, q in enumerate(wd):
        n, a, b = say[q["file"][:-4]]
        for c, v in enumerate(("", P.STAGES[4], n, f"{q['size_mm'][0]:.0f} x {q['size_mm'][1]:.0f} mm", q["qty"], ";  ".join(f"{x:.0f}, {y:.0f}" for x, y in q["holes"]), a, b)):
            wo.write(4 + i, c, v, k.b1 if c == 2 else k.q if c == 4 else k.c)

    # ---- prints
    d = load("print", "print_list.json")
    nm = {"solid": "Solid: 6 walls, 100 %", "strong": "Strong: 5 walls, 40 %", "body": "Body: 3 walls, 15 %"}
    pr = k.sheet("3D prints", "3D prints, plate by plate", "PETG or ASA, never PLA. Files: print/bambu for Bambu Studio, print/plates for STL only, print/parts one by one. Everything is already turned the "
                 "right way: PRINT_GUIDE.html shows it. Hours and grams are from slicing for a Bambu A1.",
                 ["Done", "Stage", "Plate", "What is on it", "Pieces", "Settings", "Support", "Hours", "Grams"], [6, 26, 9, 78, 9, 24, 10, 9, 9])
    for i, q in enumerate(d["plates"]):
        c9 = {}
        for x in q["parts"]:
            c9[x["label"]] = c9.get(x["label"], 0) + 1
        for c, v in enumerate(("", P.STAGES[q["stage"]], q["plate"], "; ".join(a + (f" x{b}" if b > 1 else "") for a, b in c9.items()), len(q["parts"]), nm[q["settings"]],
                               "on" if q["support"] else "off", q["hours"], q["grams"])):
            pr.write(4 + i, c, v, k.b1 if c == 2 else k.q if c in (4, 6, 7, 8) else k.c)
    pe = 4 + len(d["plates"])
    pr.autofilter(3, 0, pe - 1, 8)
    pr.write(pe, 3, "Total", k.totl)
    ctr = k.b.add_format(dict(font_name="Arial", font_size=10, bold=True, top=1, align="center"))
    for c, v in ((4, sum(len(q["parts"]) for q in d["plates"])), (7, round(sum(q["hours"] for q in d["plates"]), 1)), (8, sum(q["grams"] for q in d["plates"]))):
        L = "ABCDEFGHI"[c]
        pr.write_formula(pe, c, f"=SUM({L}5:{L}{pe})", ctr, v)

    # ---- wiring
    el = load("research", "electrical.json")
    w = k.sheet("Wiring", "Every wire", "wiring_diagram.html is newer than this tab and checked wire by wire: where the two differ, follow the page. AWG is wire thickness: a smaller number is a thicker wire. Letters are the part references in research/electrical.md. KEY is the XT90-S "
                "plug pair on the post at the back. Wire itself is not on the buy list.", ["Done", "From", "To", "Wire, AWG", "Fuse", "Connector", "Note"], [6, 26, 26, 10, 14, 34, 80])
    rows_w = [dict(q) for q in el["netlist"]]
    for q in rows_w:
        if q["from"] == "F1.2":
            q.update(to="KEY.battery half", connector="XT90-S, the half with sockets", note="Sockets on the battery side: no bare pin is ever live")
        elif q["from"] == "SW1.OUT":
            q.update({"from": "KEY.other half"}, connector="XT90-S to no. 10 ring", note="Pull the key out and the rover is off. Only the positive is ever switched")
        elif q["from"] == "SW1.IN":
            q.update({"from": "KEY.battery half"}, connector="splice; inline holder", note="Battery side of the key")
        q["note"] = q["note"].replace("SW1 off", "the key out")
    for i, q in enumerate(rows_w):
        for c, v in enumerate(("", q["from"], q["to"], q["awg"], q["fuse_a"], q["connector"], q["note"])):
            w.write(4 + i, c, v if v is not None else "", k.q if c in (3, 4) else k.b1 if c in (1, 2) else k.c)
    w.autofilter(3, 0, 3 + len(rows_w), 6)

    # ---- loads
    ld = k.sheet("Load check", "Can it carry groceries?", "20 kg of groceries, about 45 kg in all. Safety factor: how many times stronger than the load. Under 1 breaks, 1 to 1.5 is thin, "
                 "over 2 is comfortable. Calculated, not tested: do the proof test before you trust it.",
                 ["Part", "Load", "Number", "Unit", "Limit", "Safety factor", "The limit is"], [36, 58, 10, 8, 10, 10, 60])
    rowsL = [(q["part"], q["case"], q["number"], q["unit"], q["limit"], q["sf"], q["limit_is"]) for q in load("research", "loads_v6_2.json")["rows"]]
    keep = ("rear shaft", "rear air wheel", "kingpins", "kingpin bearings, 608", "stub axles", "tipping", "climbing", "braking")          # parts the springs did not change
    d = load("research", "structure.json")
    for q in d if isinstance(d, list) else d.get("checks", d.get("rows", [])):
        if not q["part"].startswith(keep):
            continue
        sf, li = q.get("safety_factor", q.get("sf")), q.get("limit_basis", "")
        if q["part"] == "tipping sideways":                      # 441 N, 250 mm over the roll centre, about 1980 N m/rad of spring: leans 6 % more
            sf, li = round(sf / 1.06, 1), li + "; 6 % taken off because the springs let it lean"
        rowsL.append((q["part"], q.get("load_case", q.get("case", "")).replace(", before the front stops touch", ""), q.get("number", q.get("value")), q.get("unit", ""), q.get("limit"), sf, li))
    rowsL.sort(key=lambda x: x[5])
    for i, row in enumerate(rowsL):
        for c, v in enumerate(row):
            f = k.sf["ok" if v >= 2 else "mid" if v >= 1 else "bad"] if c == 5 else k.b1 if c == 0 else k.q if c in (2, 3, 4) else k.c
            ld.write(4 + i, c, v if v is not None else "", f)

    # ---- start
    s0 = start
    s0.hide_gridlines(2)
    s0.set_column(0, 0, 34)
    s0.set_column(1, 4, 15)
    s0.set_column(5, 5, 60)
    s0.write(0, 0, "Campus rover v6.2: parts list", k.t)
    s0.merge_range(1, 0, 1, 5, "Build and buy in this order. Each stage works on its own, so you can stop and test before paying for the next.", k.n)
    for c, v in enumerate(("Stage", "Parts", "Screws", "Stage total", "Running total", "What you can do when it is done")):
        s0.write(3, c, v, k.h)
    can = {1: "Spin both wheels on the bench with a 12 V supply", 2: "Push the back down by hand: both wheels spring back", 3: "Stands on four springs. Roll it, steer it by hand, put 20 kg on it",
           4: "Drive it, with the stop button working", 5: "Carry things in the dry and the rain, lid off", 6: "Cameras see all round, groceries ride inside"}
    run = 0.0
    for i, (g, n) in enumerate(P.STAGES.items()):
        rr = 4 + i
        s0.write(rr, 0, n, k.b1)
        a, b = round(cost[g], 2), round(scost[g], 2)
        s0.write_formula(rr, 1, f"=SUMIF('Buy list'!$B$5:$B${last},A{rr + 1},'Buy list'!$I$5:$I${last})", k.usd, a)
        s0.write_formula(rr, 2, f"=SUMIF(Screws!$B$5:$B${se},A{rr + 1},Screws!$H$5:$H${se})", k.usd, b)
        s0.write_formula(rr, 3, f"=B{rr + 1}+C{rr + 1}", k.usd, a + b)
        run += a + b
        s0.write_formula(rr, 4, f"=SUM($D$5:D{rr + 1})", k.usd, round(run, 2))
        s0.write(rr, 5, can[g], k.c)
    z = 4 + len(P.STAGES)
    s0.write(z, 0, "Everything", k.totl)
    for c, v in ((1, sum(cost.values())), (2, sum(scost.values())), (3, run)):
        s0.write_formula(z, c, f"=SUM({cell(4, c)}:{cell(z - 1, c)})", k.tot, round(v, 2))
    s0.write(z + 1, 0, "of that, my estimates", k.p)
    s0.write_formula(z + 1, 3, f"=SUMIF('Buy list'!$J$5:$J${last},\"estimate\",'Buy list'!$I$5:$I${last})+SUMIF(Screws!$I$5:$I${se},\"estimate\",Screws!$H$5:$H${se})", k.usd,
                     round(est, 2))
    s0.write(z + 2, 0, "take off if yours is a Xavier NX", k.p)
    s0.write_formula(z + 2, 3, f"=SUMIF('Buy list'!$C$5:$C${last},\"ONLY IF AGX\",'Buy list'!$I$5:$I${last})", k.usd, round(agx, 2))
    t = z + 4
    for head, lines in (
        ("You already have", ["2 goBILDA 5203-2402-0100 motors", "Jetson Xavier", "4 Intel RealSense cameras (the pods fit the D435i)", "PETG filament"]),
        ("Left off the list on purpose", ["USB cables: any will do, but they must say USB 3 or 5 Gbit/s, or the cameras drop out",
                                          "Ordinary wire: 12 AWG for the battery and motors, 16 AWG for the Jetson and servos, 20 to 22 AWG for signals",
                                          "Tools, tape, blue threadlocker"]),
        ("Before you order", ["Order the bearing test strip first. It costs little and tells you the right hole size for that shop",
                              "Measure the servo and the crate when they arrive, then print what holds them",
                              "Shipping to Hawaii is not in any price here"]),
        ("The tabs", ["Buy list: every part to order", "Metal: every metal piece with its size", "Wood: the electronics board and battery strips", "What connects to what: the build, one joint per row", "Screws", "3D prints", "Wiring",
                      "Load check: what the groceries do to each part"]),
    ):
        s0.write(t, 0, head, k.stage)
        for c in range(1, 6):
            s0.write(t, c, "", k.stage)
        for ln in lines:
            t += 1
            s0.merge_range(t, 0, t, 5, ln, k.p)
        t += 2
    s0.set_landscape()
    s0.fit_to_pages(1, 1)
    k.b.close()
    json.dump(dict(stages=P.STAGES, totals={g: round(cost[g] + scost[g], 2) for g in P.STAGES}, estimates=round(est, 2), agx=round(agx, 2), total=round(run, 2)),
              open(os.path.join(ROOT, "research", "cost.json"), "w"), indent=1)
    print({g: round(cost[g] + scost[g], 2) for g in P.STAGES}, "total", round(run, 2), "of it estimated", round(est, 2), "AGX only", round(agx, 2))
    print("load rows", len(rowsL), rowsL[:6])


if __name__ == "__main__":
    main()
