"""Top view of what the four cameras cover (images/v6_camera_coverage.png). Numbers from design_v6.py.

The four RealSense D435i are drawn at their 87 x 58 deg depth field. The checks in assemble_v6.py add Intel's +-3
deg tolerance (FOV_MARGIN) on purpose.
"""
import math
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyBboxPatch, Polygon, Rectangle, Wedge  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import design_v6 as D  # noqa: E402

FIELD = {"depth_h": D.DEPTH_HFOV, "depth_v": D.DEPTH_VFOV, "depth_range": 3.0}
BLUE, ORANGE, INK, INK2, GRID = "#257de0", "#f47230", "#191919", "#666666", "#e6e6e6"


def P(x, y):
    """Rover (x forward, y left, m) -> plot (right, up)."""
    return (-y, x)


def cameras():
    """(label, plot centre, plot aim in deg, colour) for the four D435i."""
    out = []
    for side in (1, -1):
        o = D.corner_origin(side)
        out.append((f"D435i {'left' if side > 0 else 'right'}\n{FIELD['depth_h']:.0f}° wide, aimed {D.CORNER_YAW:.0f}° out",
                    P(o.X / 1000, o.Y / 1000), 90 + side * D.CORNER_YAW, BLUE))
    for end in (1, -1):
        o = D.end_origin(end)
        out.append((f"D435i {'front' if end > 0 else 'rear'}\n{FIELD['depth_h']:.0f}° wide, straight "
                    f"{'ahead' if end > 0 else 'back'}", P(o.X / 1000, o.Y / 1000), 90 if end > 0 else -90, ORANGE))
    return out


def main(out):
    fig, ax = plt.subplots(figsize=(10, 11), dpi=150)
    ax.set_aspect("equal")
    ax.set_xlim(-2.6, 2.6)
    ax.set_ylim(-2.6, 3.4)
    ax.grid(color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    for s in ax.spines.values():
        s.set_color(GRID)
    ax.tick_params(colors=INK2, labelsize=9)
    ax.set_xlabel("to the right of the rover (m)", color=INK2, fontsize=10)
    ax.set_ylabel("ahead of the rover (m)", color=INK2, fontsize=10)

    # rover: body, wheels
    L, W, R = D.BL / 1000, D.BW / 1000, D.BR / 1000
    ax.add_patch(FancyBboxPatch((-W / 2 + R, -L / 2 + R), W - 2 * R, L - 2 * R, boxstyle=f"round,pad={R}",
                                fc="#f2f2f2", ec=INK2, lw=1.2, zorder=3))
    for (x, y) in ((0.22, 0.316), (0.22, -0.316), (-0.22, 0.281), (-0.22, -0.281)):
        px, py = P(x, y)
        ax.add_patch(Rectangle((px - 0.032, py - 0.076), 0.064, 0.152, fc="#4d4d4d", ec="none", zorder=3))

    hf, rng = FIELD["depth_h"], FIELD["depth_range"]
    ground = D.CAM_Z / 1000 / math.tan(math.radians(D.CORNER_TILT + FIELD["depth_v"] / 2))
    for label, (cx, cy), aim, col in cameras():
        ax.add_patch(Wedge((cx, cy), rng, aim - hf / 2, aim + hf / 2, fc=col, alpha=0.14, ec="none", zorder=1))
        for e in (aim - hf / 2, aim + hf / 2):
            t = math.radians(e)
            ax.plot([cx, cx + rng * math.cos(t)], [cy, cy + rng * math.sin(t)], color=col, lw=2, zorder=2)
        ax.add_patch(Wedge((cx, cy), ground, aim - hf / 2, aim + hf / 2, fc="white", alpha=0.6, ec="none",
                           zorder=1.5))
        arc = [math.radians(aim - hf / 2 + i * hf / 40) for i in range(41)]
        ax.plot([cx + ground * math.cos(t) for t in arc], [cy + ground * math.sin(t) for t in arc], color=col,
                lw=1.2, ls=(0, (4, 3)), zorder=2)
        ta = math.radians(aim)
        r_txt = 1.75 if abs(abs(aim) - 90) > 1 else 2.0
        ax.text(cx + r_txt * math.cos(ta), cy + r_txt * math.sin(ta) + (0.3 if abs(abs(aim) - 90) > 1 else 0), label,
                ha="center", va="center", fontsize=10, color=INK, zorder=5,
                bbox={"fc": "white", "ec": "none", "alpha": 0.8, "boxstyle": "round,pad=0.2"})
    o = D.corner_origin(-1)
    ax.text(-o.Y / 1000 + 0.72, o.X / 1000 - 0.95, f"ground in view\nfrom {ground:.1f} m (dashed)", ha="left",
            va="center", fontsize=9, color=INK2, zorder=5)
    # the wedge no camera covers between each corner's back edge and the rear camera's edge
    back = D.CORNER_YAW + FIELD["depth_h"] / 2
    gap = 180 - FIELD["depth_h"] / 2 - back
    if gap > 0:
        for side in (1, -1):
            b = math.radians(back + gap / 2)
            ax.text(-side * 1.9 * math.sin(b), 1.9 * math.cos(b), f"not seen\n({gap:.0f}°)", ha="center",
                    va="center", fontsize=9, color=INK2, zorder=5)

    # nearest point straight ahead each camera can range (Intel's minimum depth), and the path coverage
    full = next((d / 100 for d in range(0, 301) if path_covered(D.CORNER_YAW, d / 100) >= 0.999), None)
    fy = D.BUMPER_X / 1000 + (full or 0)
    ax.plot([-PATH_HALF_W, PATH_HALF_W], [fy, fy], color=INK, lw=1.5, zorder=4)
    ax.annotate(f"depth across the whole path width\nfrom {full:.2f} m past the bumper\n(nearer: bumper switches)",
                xy=(0, fy), xytext=(0, 1.45), ha="center", va="center", fontsize=9.5, color=INK, zorder=5,
                arrowprops={"arrowstyle": "-", "color": INK2, "lw": 1},
                bbox={"fc": "white", "ec": GRID, "boxstyle": "round,pad=0.3"})
    ax.set_title(f"Campus Rover v6.1: four RealSense D435i from above (cameras at {D.CAM_Z / 1000:.2f} m)", color=INK,
                 fontsize=12, loc="left")
    fig.tight_layout()
    fig.savefig(out)
    print("wrote", out)


# ---------------------------------------------------------------- does depth cover the path the rover drives into?
PATH_HALF_W = 0.357          # half the rover's overall width (m), checks.json overall_mm
MIN_Z = 424 / math.tan(math.radians(D.DEPTH_HFOV / 2)) * 0.050 / 126   # D435 at 848 x 480: focal length (px)
                             # x 50 mm baseline / the 126 px disparity search (Intel's D4xx tuning guide):
                             # 0.18 m. At 1280 x 720 it is 0.27 m (Intel: about 0.28 m)
CRUISE = 1.2                 # m/s (rover_v5 BUILD_GUIDE). The 60 rpm 5203s reach about 0.47 (drive_check_v6.py)
LATENCY = 0.3                # s from seeing to braking, ASSUMED


def corner_at(side, yaw):
    a = math.radians(side * yaw)
    return D.CX + D.CORNER_FACE_R * math.cos(a), side * D.CY + D.CORNER_FACE_R * math.sin(a)


def path_covered(yaw, ahead, hfov=None, step=0.005, centre=True):
    """Share of the rover's path width that a depth camera sees, `ahead` m in front of the bumper."""
    hfov = hfov or FIELD["depth_h"]
    x = D.BUMPER_X / 1000 + ahead
    n = ok = 0
    y = -PATH_HALF_W
    cams = [(corner_at(side, yaw), side * yaw) for side in (1, -1)]
    if centre:
        cams.append(((D.end_origin(1).X, 0.0), 0.0))
    while y <= PATH_HALF_W + 1e-9:
        n += 1
        for (cxm, cym), aim in cams:
            cx, cy = cxm / 1000, cym / 1000
            bearing = math.degrees(math.atan2(y - cy, x - cx)) - aim
            dist = math.hypot(x - cx, y - cy)
            if abs(bearing) <= hfov / 2 and dist * math.cos(math.radians(bearing)) >= MIN_Z:
                ok += 1
                break
        y += step
    return ok / n


def stop_distance(decel):
    return CRUISE * LATENCY + CRUISE ** 2 / (2 * decel)


def path_table(yaws=(45, 40, 35, 30), centre=True):
    print(f"stopping from {CRUISE} m/s with {LATENCY} s to react: {stop_distance(1.0):.2f} m at 1 m/s2, "
          f"{stop_distance(0.5):.2f} m at 0.5 m/s2 (past the bumper)")
    print("aim  | path width with depth at 0.5 / 1.0 / 1.5 / 2.0 / 3.0 m ahead | fully covered from | outer edge")
    for yaw in yaws:
        shares = [path_covered(yaw, d, centre=centre) for d in (0.5, 1.0, 1.5, 2.0, 3.0)]
        full = next((d / 100 for d in range(0, 1001, 5) if path_covered(yaw, d / 100, centre=centre) >= 0.999), None)
        print(f"{yaw:>3}° | " + " / ".join(f"{s:4.0%}" for s in shares)
              + f" | {f'{full:.2f} m' if full is not None else 'never (10 m)':>12} | ±{yaw + FIELD['depth_h'] / 2:.1f}°")


# ---------------------------------------------------------------- what the four cameras see round the rover
def _all_cams(yaw):
    """((x, y) m, aim deg) of the four cameras with the corners at `yaw`."""
    out = [((D.end_origin(1).X / 1000, 0.0), 0.0), ((D.end_origin(-1).X / 1000, 0.0), 180.0)]
    for side in (1, -1):
        x, y = corner_at(side, yaw)
        out.append(((x / 1000, y / 1000), side * yaw))
    return out


def seen(cams, x, y, hfov=None):
    """Does any camera's depth field hold the point (rover frame, m), past Intel's minimum depth? Tall things
    only: a person or a post. The ground starts further out (the dashed arcs in the plot)."""
    hfov = hfov or FIELD["depth_h"]
    for (cx, cy), aim in cams:
        b = (math.degrees(math.atan2(y - cy, x - cx)) - aim + 180) % 360 - 180
        if abs(b) <= hfov / 2 and math.hypot(x - cx, y - cy) * math.cos(math.radians(b)) >= MIN_Z:
            return True
    return False


def outline(off, step=0.01):
    """Points `off` m outside the body's rounded rectangle, all the way round."""
    hx, hy, r = (D.BL / 2 - D.BR) / 1000, (D.BW / 2 - D.BR) / 1000, D.BR / 1000 + off
    pts = []
    for (x0, y0), (x1, y1), (cx, cy), a0 in (((hx + r, -hy), (hx + r, hy), (hx, hy), 0),
                                              ((hx, hy + r), (-hx, hy + r), (-hx, hy), 90),
                                              ((-hx - r, hy), (-hx - r, -hy), (-hx, -hy), 180),
                                              ((-hx, -hy - r), (hx, -hy - r), (hx, -hy), 270)):
        k = max(1, int(math.dist((x0, y0), (x1, y1)) / step))
        pts += [(x0 + (x1 - x0) * i / k, y0 + (y1 - y0) * i / k) for i in range(k)]
        k = max(1, int(r * math.pi / 2 / step))
        pts += [(cx + r * math.cos(math.radians(a0 + 90 * i / k)), cy + r * math.sin(math.radians(a0 + 90 * i / k)))
                for i in range(k)]
    return pts


def abeam(yaw, x, hfov=None):
    """How far out from the body's side (m) a camera first sees a post standing abeam rover x (m)."""
    cams = _all_cams(yaw)
    return next((k / 100 for k in range(0, 501) if seen(cams, x, D.BW / 2000 + k / 100, hfov)), None)


def ahead_gap(yaw, hfov=None):
    """How far past the bumper a post can stand unseen, ahead and up to 1.5 m to the side (and within 3 m)."""
    cams, last = _all_cams(yaw), 0.0
    for i in range(0, 301):
        x = D.BUMPER_X / 1000 + i / 100
        if any(not seen(cams, x, j / 100, hfov) and math.hypot(x, j / 100) < 3 for j in range(0, 151)):
            last = i / 100
    return last


def sides_table(yaws=(30, 45, 60, 65, 70, 75, 80, 90), hfov=None):
    hf = hfov or FIELD["depth_h"]
    print(f"all four cameras, {hf:g} deg depth field; a post (anything tall) is seen when one camera's field holds it")
    print("aim  | outline seen 0.25 / 0.5 / 1 / 2 m out | abeam front wheel / middle / rear wheel: seen from "
          "(m from the side) | ahead, unseen up to (m past bumper) | overlap with front")
    for yaw in yaws:
        cams = _all_cams(yaw)
        sh = []
        for off in (0.25, 0.5, 1.0, 2.0):
            pts = outline(off)
            sh.append(sum(seen(cams, x, y, hf) for x, y in pts) / len(pts))
        ab = [abeam(yaw, x, hf) for x in (0.22, 0.0, -0.22)]
        print(f"{yaw:>3}° | " + " / ".join(f"{v:4.0%}" for v in sh) + " | "
              + " / ".join(f"{a:.2f}" if a is not None else "never" for a in ab)
              + f" | {ahead_gap(yaw, hf):.2f} | {hf - yaw:+.0f}°")


def rig_yaml(yaw):
    """A camera file for `campus-rover sim-rig` with the corners at `yaw`: the site's own file, its rig swapped."""
    site = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "sites", "uh_manoa",
                        "camera.yaml")
    keep = [line for line in open(site) if not line.startswith(("rig:", "  - {", "label:"))]
    rows = [f"  - {{name: {c['name']}, forward_m: {c['forward_m']}, left_m: {c['left_m']}, "
            f"height_m: {c['height_m']}, yaw_deg: {c['yaw_deg']:g}, tilt_deg: {c['tilt_deg']:g}}}\n"
            for c in D.camera_rig(yaw)]
    return "".join(keep) + f"label: corners at {yaw:g} deg\nrig:\n" + "".join(rows)


if __name__ == "__main__":
    if "--rig" in sys.argv:
        sys.stdout.write(rig_yaml(float(sys.argv[sys.argv.index("--rig") + 1])))
    elif "--sides" in sys.argv:
        sides_table()
        print("with Intel's tolerance taken off (84 deg):")
        sides_table((60, 65, 70, 75, 80), hfov=FIELD["depth_h"] - D.FOV_MARGIN)
    elif "--table" in sys.argv:
        print("the two corner cameras alone:")
        path_table(centre=False)
        print("with the front middle camera:")
        path_table()
    else:
        main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), "..", "images",
                                                                 "v6_camera_coverage.png"))
