"""Cut plan for the plastic sheet body: one 48 x 96 in sheet of 4 mm Coroplast. Writes out/sheet_cut_plan.pdf (+ png)."""
import math, json
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Rectangle, Polygon
from matplotlib.backends.backend_pdf import PdfPages
import rover_v4 as R

BL, BW, BR, CP = R.BL, R.BW, R.BR, R.CP
SW, SL = 48 * 25.4, 96 * 25.4                   # sheet 1219 x 2438
ARC = math.pi * BR / 2                            # 172.8 per corner
HALF = (BL - 2 * BR) + (BW - 2 * BR) + 2 * ARC    # 1085.6
H_TUB, H_HOOD = R.ZR - R.Z0, R.ZC - R.ZR
FLAP = R.CHAMF * math.sqrt(2)
TOPL, TOPW, TOPR = BL - 2 * R.CHAMF, BW - 2 * R.CHAMF, BR - R.CHAMF
INK, CUT, FOLD, HOLE, BEND = "#1d2228", "#1d2228", "#2b6cb0", "#c0392b", "#e9eef5"
FS = 7
# cargo bin: wall strip in two pieces that lap at two opposite chamfers (the corner clips bolt through the lap)
BX, BY, BCH, BH = R.BIN_X, R.BIN_Y, R.BIN_CH, R.BIN_TOP - R.BIN_Z0
CHF = BCH * math.sqrt(2)
SEG = [CHF / 2, 2 * (BX - BCH), CHF, 2 * (BY - BCH), CHF / 2]      # half chamfer | side | chamfer | end | half chamfer
BIN_PIECE = sum(SEG) + 30
DECK_L, DECK_W, DECK_CH = 2 * (BX - CP), 2 * (BY - CP), BCH - CP * (2 - math.sqrt(2))


def band(ax, x0, y0, h, name, openings, holes, side):
    """Band half unrolled. s runs from the front center (s = 0) round to the rear center (s = HALF)."""
    L = HALF + 4
    ax.add_patch(Rectangle((x0, y0), L, h, fill=False, ec=CUT, lw=1.0))
    s_marks = [(R.BW / 2 - BR, "front straight"), (R.BW / 2 - BR + ARC, ""), (R.BW / 2 - BR + ARC + BL - 2 * BR, ""), (R.BW / 2 - BR + 2 * ARC + BL - 2 * BR, "")]
    a0 = BW / 2 - BR
    for a in (a0, a0 + ARC + BL - 2 * BR):
        ax.add_patch(Rectangle((x0 + a, y0), ARC, h, color=BEND, lw=0, zorder=0))
        ax.text(x0 + a + ARC / 2, y0 + 24, f"bends round a corner\ns = {a:.0f} to {a + ARC:.0f}", ha="center", va="bottom", fontsize=FS - 1.5, color="#5a6b80")
    for sx, sy, w, hh, lab in openings:
        ax.add_patch(Rectangle((x0 + sx, y0 + sy), w, hh, fill=False, ec=HOLE, lw=0.9))
        ax.text(x0 + sx + w / 2, y0 + sy + hh / 2, lab, ha="center", va="center", fontsize=FS - 1.5, color=HOLE)
    for sx, sy, d in holes:
        ax.add_patch(plt.Circle((x0 + sx, y0 + sy), d / 2, fill=False, ec=HOLE, lw=0.9))
    ax.text(x0 + 6, y0 + 8, f"{name}  {L:.0f} x {h:.0f}", fontsize=FS, color=INK, weight="bold", va="bottom")
    ax.text(x0 + 4, y0 + h + 4, "s = 0, front center", ha="left", fontsize=FS - 1.5, color="#5a6b80", va="bottom")
    ax.text(x0 + L - 4, y0 + h + 4, f"rear center, s = {L:.0f}", ha="right", fontsize=FS - 1.5, color="#5a6b80", va="bottom")
    for k in range(1, 6):                                          # flute direction
        xx = x0 + L * k / 6
        ax.annotate("", (xx, y0 + h * 0.62), (xx, y0 + h * 0.38), arrowprops=dict(arrowstyle="<->", color="#9aa7b5", lw=0.6))


def rounded(ax, x0, y0, l, w, r, **kw):
    ax.add_patch(FancyBboxPatch((x0 + r, y0 + r), l - 2 * r, w - 2 * r, boxstyle=f"round,pad={r}", **kw))


def lid(ax, x0, y0):
    """Cross-shaped lid, flat. Top in the middle, a flap + hem on each straight edge."""
    F = FLAP + 25
    cx, cy = x0 + F + TOPL / 2, y0 + F + TOPW / 2
    sl, sw = TOPL - 2 * TOPR, TOPW - 2 * TOPR                     # straight edge lengths: 470, 270
    pts = [(-TOPL / 2, -sw / 2), (-TOPL / 2 - F, -sw / 2), (-TOPL / 2 - F, sw / 2), (-TOPL / 2, sw / 2)]
    # outline: walk round, arcs at the four top corners
    path = []
    def arc(cxx, cyy, a0, a1):
        for i in range(13):
            a = math.radians(a0 + (a1 - a0) * i / 12)
            path.append((cx + cxx + TOPR * math.cos(a), cy + cyy + TOPR * math.sin(a)))
    hx, hy = TOPL / 2, TOPW / 2
    path += [(cx + hx, cy - sw / 2), (cx + hx + F, cy - sw / 2), (cx + hx + F, cy + sw / 2), (cx + hx, cy + sw / 2)]
    arc(sl / 2, sw / 2, 0, 90)
    path += [(cx + sl / 2, cy + hy), (cx + sl / 2, cy + hy + F), (cx - sl / 2, cy + hy + F), (cx - sl / 2, cy + hy)]
    arc(-sl / 2, sw / 2, 90, 180)
    path += [(cx - hx, cy + sw / 2), (cx - hx - F, cy + sw / 2), (cx - hx - F, cy - sw / 2), (cx - hx, cy - sw / 2)]
    arc(-sl / 2, -sw / 2, 180, 270)
    path += [(cx - sl / 2, cy - hy), (cx - sl / 2, cy - hy - F), (cx + sl / 2, cy - hy - F), (cx + sl / 2, cy - hy)]
    arc(sl / 2, -sw / 2, 270, 360)
    ax.add_patch(Polygon(path, closed=True, fill=False, ec=CUT, lw=1.0))
    for d in (0, FLAP):                                            # fold lines: top/flap and flap/hem
        ax.plot([cx + hx + d] * 2, [cy - sw / 2, cy + sw / 2], ls="--", color=FOLD, lw=0.8)
        ax.plot([cx - hx - d] * 2, [cy - sw / 2, cy + sw / 2], ls="--", color=FOLD, lw=0.8)
        ax.plot([cx - sl / 2, cx + sl / 2], [cy + hy + d] * 2, ls="--", color=FOLD, lw=0.8)
        ax.plot([cx - sl / 2, cx + sl / 2], [cy - hy - d] * 2, ls="--", color=FOLD, lw=0.8)
    ex, ey = R.ES
    ax.add_patch(plt.Circle((cx + ex, cy + ey), 11.15, fill=False, ec=HOLE, lw=0.9))
    ax.text(cx + ex, cy + ey - 20, "e-stop 22.3", ha="center", va="top", fontsize=FS - 1.5, color=HOLE)
    ax.text(cx, cy + 20, f"LID (one piece)  {TOPL + 2 * F:.0f} x {TOPW + 2 * F:.0f}", ha="center", fontsize=FS, weight="bold", color=INK)
    ax.text(cx, cy - 2, f"top {TOPL:.0f} x {TOPW:.0f}, R{TOPR:.0f} corners", ha="center", fontsize=FS - 1, color=INK)
    ax.text(cx, cy - 20, f"flaps: fold 45 deg at the first dashed line ({FLAP:.1f} wide),\nthen 45 deg again for the 25 mm hem", ha="center", va="top", fontsize=FS - 1.5, color=FOLD)
    ax.text(cx + hx - 8, cy, "front edge\n(stereo side)", fontsize=FS - 1.5, color="#5a6b80", va="center", ha="right")
    for k in (-1, 0, 1):
        ax.annotate("", (cx + 140 * k + 40, cy - 85), (cx + 140 * k - 40, cy - 85), arrowprops=dict(arrowstyle="<->", color="#9aa7b5", lw=0.6))
    return TOPL + 2 * F, TOPW + 2 * F


def floor(ax, x0, y0):
    l, w, r = BL - 2 * CP - 1, BW - 2 * CP - 1, BR - CP - 0.5
    rounded(ax, x0, y0, l, w, r, fill=False, ec=CUT, lw=1.0)
    ax.text(x0 + l / 2, y0 + w / 2, f"FLOOR  {l:.0f} x {w:.0f}, R{r:.0f}\nholes: lay it on the frame and mark\nthrough the printed parts", ha="center", va="center", fontsize=FS, color=INK)
    for side in (1, -1):
        ax.add_patch(plt.Circle((x0 + l / 2 + R.DRIVE_X, y0 + w / 2 + side * 180), 10.25, fill=False, ec=HOLE, lw=0.9))
    ax.text(x0 + l / 2 + R.DRIVE_X, y0 + w / 2 + 205, "glands", ha="center", fontsize=FS - 1.5, color=HOLE)


def strips(ax, x0, y0):
    items = [(410, 37, "seam strip, side"), (410, 37, "seam strip, side"), (210, 37, "seam strip, front"), (210, 37, "seam strip, rear"),
             (156, 60, "tub splice, front"), (156, 60, "tub splice, rear"), (156, 60, "tub splice, left"), (156, 60, "tub splice, right"),
             (92, 60, "hood splice, rear"), (92, 60, "hood splice, left"), (92, 60, "hood splice, right")]
    y = y0
    for l, w, lab in items:
        ax.add_patch(Rectangle((x0, y), l, w, fill=False, ec=CUT, lw=1.0))
        ax.text(x0 + l / 2, y + w / 2, f"{lab}  {l} x {w}", ha="center", va="center", fontsize=FS - 1.5, color=INK)
        y += w + 8
    return y


pdf = PdfPages("out/sheet_cut_plan.pdf")
# ---------- page 1: the whole sheet ----------
fig, ax = plt.subplots(figsize=(17, 11))
ax.set_aspect("equal"); ax.axis("off")
ax.add_patch(Rectangle((0, 0), SL, SW, fill=True, fc="#fafbfc", ec="#8592a3", lw=1.4))
ax.text(SL / 2, SW + 40, "Campus Rover v4.2: plastic sheet cut plan  (one 48 x 96 in sheet of 4 mm Coroplast, all sizes in mm)", ha="center", fontsize=13, weight="bold", color=INK)
ax.text(SL / 2, SW + 14, "Assumes the flutes run along the 96 in length (arrows show flute direction). If yours run the short way, each band fits as ONE full-length 2175 mm strip; same heights.",
        ha="center", fontsize=8.5, color="#5a6b80")
# bands across the sheet width (flutes across their length) -> rotate: draw them along x on page with the sheet's short side vertical? keep page x = sheet length
# Bands run across the 48 in width, so on this page (sheet length along x) they stand vertical. Draw them as vertical strips.
x = 10
for h, nm in ((H_TUB, "TUB BAND, left"), (H_TUB, "TUB BAND, right"), (H_HOOD, "HOOD BAND, left"), (H_HOOD, "HOOD BAND, right")):
    ax.add_patch(Rectangle((x, 10), h, HALF + 4, fill=False, ec=CUT, lw=1.0))
    for a in (BW / 2 - BR, BW / 2 - BR + ARC + BL - 2 * BR):
        ax.add_patch(Rectangle((x, 10 + a), h, ARC, color=BEND, lw=0, zorder=0))
    ax.text(x + h / 2, 10 + (HALF + 4) / 2, f"{nm}\n{h:.0f} x {HALF + 4:.0f}", rotation=90, ha="center", va="center", fontsize=8, weight="bold", color=INK)
    for k in range(1, 5):
        yy = 10 + (HALF + 4) * k / 5
        ax.annotate("", (x + h * 0.8, yy), (x + h * 0.2, yy), arrowprops=dict(arrowstyle="<->", color="#9aa7b5", lw=0.6))
    x += h + 8
lw_, lh_ = lid(ax, x + 10, 10)
floor(ax, x + 10, 10 + lh_ + 10)
fl_x1 = x + 10 + BL - 2 * CP - 1
y_end = strips(ax, fl_x1 + 10, 10 + lh_ + 10 - 30)
# cargo bin: deck + two wall pieces, standing like the bands (flutes across their length, so the folds run along the flutes)
dx0 = x + 10 + lw_ + 10
def chamf(ax, x0, y0, l, w, c, lab):
    pts = [(x0 + c, y0), (x0 + l - c, y0), (x0 + l, y0 + c), (x0 + l, y0 + w - c), (x0 + l - c, y0 + w), (x0 + c, y0 + w), (x0, y0 + w - c), (x0, y0 + c)]
    ax.add_patch(Polygon(pts, closed=True, fill=False, ec=CUT, lw=1.0))
    ax.text(x0 + l / 2, y0 + w / 2, lab, ha="center", va="center", fontsize=FS, color=INK)
chamf(ax, dx0, 10, DECK_W, DECK_L, DECK_CH, f"BIN DECK\n{DECK_L:.0f} x {DECK_W:.0f}\n{DECK_CH:.0f} mm\ncorner cuts")
bx0 = SL - 10 - 2 * BH - 8
for k in range(2):
    xx = bx0 + k * (BH + 8)
    ax.add_patch(Rectangle((xx, 10), BH, BIN_PIECE, fill=False, ec=CUT, lw=1.0))
    acc = 0
    for sg in SEG[:-1]:
        acc += sg
        ax.plot([xx, xx + BH], [10 + acc] * 2, ls="--", color=FOLD, lw=0.8)
    ax.text(xx + BH / 2, 10 + BIN_PIECE / 2, f"BIN WALL {k + 1}/2\n{BH:.0f} x {BIN_PIECE:.0f}", rotation=90, ha="center", va="center", fontsize=8, weight="bold", color=INK)
ax.text(dx0, 10 + DECK_L + 14, "bin: page 4", fontsize=7, color="#5a6b80", va="bottom")
ax.text(5, -45, "Cut: box cutter + metal straightedge, two light passes.  Fold: score ONE skin only along the dashed blue lines, then fold away from the cut.  "
        "Shaded areas wrap round the printed corner formers, so keep them free of holes.  Drill every M4 hole on assembly, through the sheet and the printed part together.",
        fontsize=8, color=INK)
ax.set_xlim(-20, SL + 20); ax.set_ylim(-70, SW + 70)
pdf.savefig(fig, bbox_inches="tight"); fig.savefig("out/sheet_cut_plan.png", dpi=110, bbox_inches="tight"); plt.close(fig)

# ---------- page 2: the bands with their openings ----------
fig, ax = plt.subplots(figsize=(17, 11))
ax.set_aspect("equal"); ax.axis("off")
ax.text(HALF / 2, 1030, "Band halves, unrolled (outside face up). s = 0 is the front center, the band runs round the corner to the rear center.", ha="center", fontsize=11, weight="bold", color=INK)
zc = R.CAM_Z - R.ZR
op_h = (R.SL_Z1 + 0.5) - R.SL_Z0
pod_s = BW / 2 - BR + ARC / 2
lo, hi = zc + R.SL_Z0, zc + R.SL_Z0 + op_h
hood_open = [(0, lo, R.S_HW + 0.5, op_h, f"stereo opening (half)\ns 0 to {R.S_HW + 0.5:.0f}\n{lo:.0f} to {hi:.1f} up"),
             (pod_s - 42, lo, 84, op_h, f"side webcam\ns {pod_s - 42:.0f} to {pod_s + 42:.0f}\n{lo:.0f} to {hi:.1f} up")]
y = 40
VW, VH = R.VENT_W, R.VENT_H
iz = R.INT[2] - R.Z0                                # intake, front of the left tub half
intake = [(R.INT[1] - VW / 2, iz - VH / 2, VW, VH, f"intake grille\ns {R.INT[1] - VW / 2:.0f} to {R.INT[1] + VW / 2:.0f}")]
intake_holes = [(R.INT[1] - VW / 2 - 6, iz, 4.4), (R.INT[1] + VW / 2 + 6, iz, 4.4)]
ez, ey = R.EXH[2] - R.Z0, abs(R.EXH[1])            # exhaust, rear of the right tub half
s_e0, s_e1 = HALF - ey - VW / 2, HALF - ey + VW / 2
exhaust = [(s_e0, ez - VH / 2, VW, VH, f"exhaust grille\ns {s_e0:.0f} to {s_e1:.0f}")]
exhaust_holes = [(s_e0 - 6, ez, 4.4), (s_e1 + 6, ez, 4.4)]
cz, cyy = R.iz - R.Z0, R.iy                         # C14 inlet, rear of the left tub half
s_c0 = HALF - cyy - 14.5
inlet = intake + [(s_c0, cz - 10.5, 29, 21, f"C14 inlet\ns {s_c0:.0f} to {s_c0 + 29:.0f}")]
inlet_holes = intake_holes + [(HALF - cyy - 20, cz, 3.4), (HALF - cyy + 20, cz, 3.4)]
for nm, h, ops, holes, side in (("HOOD BAND, left half", H_HOOD, hood_open, [], True), ("HOOD BAND, right half", H_HOOD, hood_open, [], True),
                                ("TUB BAND, left half", H_TUB, inlet, inlet_holes, True), ("TUB BAND, right half", H_TUB, exhaust, exhaust_holes, True)):
    band(ax, 0, y, h, nm, ops, holes, side)
    y += h + 40
ax.text(0, 8, "Opening heights are from the bottom edge of the hood band. The pods rest on the bottom edge of their opening, so cut that edge straight and level. "
        f"Left tub half: C14 inlet cutout 29 x 21 with two 3.4 mm screw holes. Right tub half: exhaust grille, low at the rear.\n"
        f"Grille openings are {VW:.0f} x {VH:.0f}; the two small holes beside each are the grille bolts (4.4 mm). The intake's inner bolt also goes through the front tub splice.", fontsize=8, color=INK)
ax.set_xlim(-20, HALF + 30); ax.set_ylim(-10, 1050)
pdf.savefig(fig, bbox_inches="tight"); plt.close(fig)

# ---------- page 3: plan B, two 36 x 72 in sheets ----------
BW_, BL_ = 36 * 25.4, 72 * 25.4                     # 914 x 1829
QUART = HALF / 2 + 30                               # each band half cut at the side center, 30 mm overlap onto the side splice
fig, axs = plt.subplots(2, 2, figsize=(17, 11))
fig.suptitle("Plan B: two 36 x 72 in sheets (Home Depot COR-3672, fits in more cars).  Check which way the flutes run at the cut end of the sheet first.",
             fontsize=12, weight="bold", color=INK)
def sheet(ax, title):
    ax.set_aspect("equal"); ax.axis("off")
    ax.add_patch(Rectangle((0, 0), BL_, BW_, fill=True, fc="#fafbfc", ec="#8592a3", lw=1.2))
    ax.set_title(title, fontsize=9, color=INK)
    ax.set_xlim(-20, BL_ + 20); ax.set_ylim(-20, BW_ + 20)
def box(ax, x, y, l, w, lab, flutes_vertical):
    ax.add_patch(Rectangle((x, y), l, w, fill=False, ec=CUT, lw=0.9))
    if min(l, w) < 70:
        ax.text(x + l / 2, y + w / 2, f"{lab} {max(l, w):.0f} x {min(l, w):.0f}", ha="center", va="center", fontsize=5, color=INK, rotation=90 if w > l else 0)
    else:
        ax.text(x + l / 2, y + w / 2, f"{lab}\n{l:.0f} x {w:.0f}", ha="center", va="center", fontsize=6.5, color=INK)
    if flutes_vertical:
        ax.annotate("", (x + l * 0.15, y + w * 0.8), (x + l * 0.15, y + w * 0.2), arrowprops=dict(arrowstyle="<->", color="#9aa7b5", lw=0.5))
    else:
        ax.annotate("", (x + l * 0.35, y + w * 0.2), (x + l * 0.15, y + w * 0.2), arrowprops=dict(arrowstyle="<->", color="#9aa7b5", lw=0.5))
# case A: flutes run across the 36 in width -> whole band halves
ax = axs[0][0]; sheet(ax, "A, sheet 1: flutes run the SHORT way (36 in). Band halves come out whole.")
y = 10
for h, nm in ((H_TUB, "tub band L"), (H_TUB, "tub band R"), (H_HOOD, "hood band L"), (H_HOOD, "hood band R")):
    box(ax, 10, y, HALF + 4, h, nm, True); y += h + 8
x = HALF + 30
for k in range(2):
    box(ax, x, 10, BH, min(BIN_PIECE, BW_ - 20), f"bin wall {k + 1}/2", True); x += BH + 8
for l, w, lab in [(37, 410, "seam strip"), (37, 410, "seam strip"), (37, 210, "seam strip"), (37, 210, "seam strip"),
                  (60, 156, "tub splice"), (60, 156, "tub splice"), (60, 92, "hood splice")]:
    yy = 10 if w > 200 else BW_ - 10 - w
    box(ax, x, yy, l, w, lab, True); x += l + 6
for k in range(2):                                 # bin wall pieces stand in the space right of the bands
    box(ax, HALF + 30 + 2 * 8 + 420 + k * (BH + 8) - 420 - 16 + 430, 10, BH, BIN_PIECE, f"bin wall {k + 1}", True) if False else None
ax = axs[0][1]; sheet(ax, "A, sheet 2: lid, floor, bin deck")
box(ax, 10, 10, TOPL + 2 * (FLAP + 25), TOPW + 2 * (FLAP + 25), "LID (cross shape, see page 1)", True)
box(ax, TOPL + 2 * (FLAP + 25) + 30, 10, BL - 2 * CP - 1, BW - 2 * CP - 1, "FLOOR", True)
box(ax, TOPL + 2 * (FLAP + 25) + 30 + BL - 2 * CP - 1 + 20, 10, DECK_W, DECK_L, "BIN DECK", True)
# case B: flutes run along the 72 in length -> quarter bands + side splices
ax = axs[1][0]; sheet(ax, "B, sheet 1: flutes run the LONG way (72 in). Cut each band half in two at the side center; the side splices join them.")
x = 10
for h, nm in [(H_TUB, "tub quarter")] * 4 + [(H_HOOD, "hood quarter")] * 4:
    box(ax, x, 10, h, QUART, nm, False); x += h + 8
y = QUART + 30
for l, w, lab in [(60, 156, "side splice, tub"), (60, 156, "side splice, tub"), (60, 92, "side splice, hood"), (60, 92, "side splice, hood")]:
    box(ax, x + 12, 10 + (y - QUART - 30), l, w, lab, False); y += w + 8
ax.text(10, QUART + 40, f"Each quarter is {QUART:.0f} long: half the band plus 30 mm that laps onto the side splice.\n"
        "Mark the corner bend zones from page 2 on each quarter before you cut it.", fontsize=7, color=INK, va="bottom")
box(ax, BL_ - 10 - BH, 10, BH, min(BIN_PIECE, BW_ - 20), "bin wall 1/2", False)
ax = axs[1][1]; sheet(ax, "B, sheet 2: lid, floor, strips, splices, bin deck + wall 2/2")
lw2, lh2 = TOPL + 2 * (FLAP + 25), TOPW + 2 * (FLAP + 25)
box(ax, 10, 10, lw2, lh2, "LID", False)
box(ax, lw2 + 30, 10, BL - 2 * CP - 1, BW - 2 * CP - 1, "FLOOR", False)
y = lh2 + 20
for l, w, lab in [(410, 37, "seam strip"), (410, 37, "seam strip"), (210, 37, "seam strip"), (210, 37, "seam strip")]:
    box(ax, 10, y, l, w, lab, False); y += w + 8
x = lw2 + 30
for l, w, lab in [(60, 156, "tub splice"), (60, 156, "tub splice"), (60, 92, "hood splice")]:
    box(ax, x + 560, BW - 2 * CP - 1 + 30, l, w, lab, False); x += l + 8
box(ax, lw2 + 30, BW - 2 * CP - 1 + 20, DECK_L, DECK_W, "BIN DECK", False)
box(ax, BL_ - 10 - BH, 10, BH, min(BIN_PIECE, BW_ - 20), "bin wall 2/2", False)
pdf.savefig(fig, bbox_inches="tight"); fig.savefig("out/sheet_cut_plan_planB.png", dpi=100, bbox_inches="tight"); plt.close(fig)

# ---------- page 4: cargo bin ----------
fig, ax = plt.subplots(figsize=(17, 11))
ax.set_aspect("equal"); ax.axis("off")
ax.text(0, BH * 2 + 220, f"Cargo bin: two wall pieces + one deck, about {(DECK_L * DECK_W - 2 * DECK_CH ** 2) * (BH - CP) / 1e6:.0f} L. Flutes run up the wall, so every fold runs along the flutes.",
        fontsize=11, weight="bold", color=INK)
for k in range(2):
    y0 = 40 + k * (BH + 70)
    ax.add_patch(Rectangle((0, y0), BIN_PIECE, BH, fill=False, ec=CUT, lw=1.0))
    acc = 0
    names = ["half chamfer", "long side" if True else "", "chamfer", "short end", "half chamfer + 30 lap"]
    for sg, nm in zip(SEG + [30], names):
        ax.text(acc + sg / 2, y0 + BH + 6, f"{nm}\n{sg:.0f}", ha="center", va="bottom", fontsize=FS - 1, color="#5a6b80")
        acc += sg
        if acc < BIN_PIECE - 31:
            ax.plot([acc, acc], [y0, y0 + BH], ls="--", color=FOLD, lw=0.9)
    hc = SEG[0] + SEG[1] / 2
    ax.add_patch(FancyBboxPatch((hc - 45, y0 + BH - 50 + 12), 90, 4, boxstyle="round,pad=12", fill=False, ec=HOLE, lw=0.9))
    ax.text(hc, y0 + BH - 70, "hand hold 110 x 28", ha="center", fontsize=FS - 1, color=HOLE)
    ax.text(BIN_PIECE / 2 + 160, y0 + BH / 2, f"BIN WALL {k + 1}/2   {BIN_PIECE:.0f} x {BH:.0f}  (2 needed)" if k == 0 else f"BIN WALL 2/2   same as 1/2", fontsize=9, weight="bold", color=INK, ha="center")
xd = BIN_PIECE + 80
pts = [(xd + DECK_CH, 40), (xd + DECK_W - DECK_CH, 40), (xd + DECK_W, 40 + DECK_CH), (xd + DECK_W, 40 + DECK_L - DECK_CH),
       (xd + DECK_W - DECK_CH, 40 + DECK_L), (xd + DECK_CH, 40 + DECK_L), (xd, 40 + DECK_L - DECK_CH), (xd, 40 + DECK_CH)]
ax.add_patch(Polygon(pts, closed=True, fill=False, ec=CUT, lw=1.0))
ax.text(xd + DECK_W / 2, 40 + DECK_L / 2, f"BIN DECK\n{DECK_W:.0f} x {DECK_L:.0f}\ncorners cut {DECK_CH:.0f} x {DECK_CH:.0f}\n(front is up the page)", ha="center", va="center", fontsize=FS + 1, color=INK)
ax.text(0, 0, "Score one skin on the dashed lines and fold the wall into a ring around the deck. The two pieces lap 30 mm at two opposite chamfers; "
        "the corner clips bolt through the lap.\nFour printed corner clips (one per chamfer) hold the wall to the deck: one M4 down through the deck, one M4 out through the wall.",
        fontsize=8, color=INK)
ax.set_xlim(-20, xd + DECK_W + 30); ax.set_ylim(-20, BH * 2 + 240)
pdf.savefig(fig, bbox_inches="tight"); plt.close(fig)
pdf.close()
print("ok", round(HALF, 1), round(TOPL + 2 * (FLAP + 25)), round(TOPW + 2 * (FLAP + 25)))
