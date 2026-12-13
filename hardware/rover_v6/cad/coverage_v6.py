"""Top view of what the three cameras cover (images/v6_camera_coverage.png). Numbers from design_v6.py.

The depth cameras (RealSense D435) are drawn at their 87 x 58 deg depth field and the T265 at its 163 deg fisheye
field. The checks in assemble_v6.py add Intel's +-3 deg tolerance (FOV_MARGIN) on purpose.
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

FIELD = {"depth_h": D.DEPTH_HFOV, "depth_v": D.DEPTH_VFOV, "depth_range": 3.0, "t265": 163.0, "t265_range": 1.5}
BLUE, ORANGE, INK, INK2, GRID = "#257de0", "#f47230", "#191919", "#666666", "#e6e6e6"


def P(x, y):
    """Rover (x forward, y left, m) -> plot (right, up)."""
    return (-y, x)


def main(out):
    fig, ax = plt.subplots(figsize=(10, 9), dpi=150)
    ax.set_aspect("equal")
    ax.set_xlim(-2.6, 2.6)
    ax.set_ylim(-0.9, 3.4)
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

    # depth cameras
    hf, rng = FIELD["depth_h"], FIELD["depth_range"]
    ground = D.CAM_Z / 1000 / math.tan(math.radians(D.CORNER_TILT + FIELD["depth_v"] / 2))
    for side in (1, -1):
        o = D.corner_origin(side)
        cx, cy = P(o.X / 1000, o.Y / 1000)
        aim = 90 + side * D.CORNER_YAW          # plot angle (deg from +x of the plot); the rover's left is plot left
        ax.add_patch(Wedge((cx, cy), rng, aim - hf / 2, aim + hf / 2, fc=BLUE, alpha=0.16, ec="none", zorder=1))
        for e in (aim - hf / 2, aim + hf / 2):
            t = math.radians(e)
            ax.plot([cx, cx + rng * math.cos(t)], [cy, cy + rng * math.sin(t)], color=BLUE, lw=2, zorder=2)
        ax.add_patch(Wedge((cx, cy), ground, aim - hf / 2, aim + hf / 2, fc="white", alpha=0.85, ec="none",
                           zorder=1.5))
        arc = [math.radians(aim - hf / 2 + i * hf / 40) for i in range(41)]
        ax.plot([cx + ground * math.cos(t) for t in arc], [cy + ground * math.sin(t) for t in arc], color=BLUE,
                lw=1.2, ls=(0, (4, 3)), zorder=2)
        ta = math.radians(aim)
        ax.text(cx + 1.9 * math.cos(ta), cy + 1.9 * math.sin(ta) + 0.35,
                f"RealSense D435 {'left' if side > 0 else 'right'}\n{hf:.0f}° wide, aimed {D.CORNER_YAW:.0f}° out",
                ha="center", va="center", fontsize=10, color=INK, zorder=5)
    o = D.corner_origin(-1)
    ax.text(-o.Y / 1000 + 0.95, o.X / 1000 - 0.12, f"ground in view\nfrom {ground:.1f} m (dashed)", ha="left",
            va="center", fontsize=9, color=INK2, zorder=5)

    # T265
    tx, ty = P(D.FRONT_X / 1000, 0)
    tf, tr = FIELD["t265"], FIELD["t265_range"]
    ax.add_patch(Wedge((tx, ty), tr, 90 - tf / 2, 90 + tf / 2, fc=ORANGE, alpha=0.10, ec="none", zorder=1.2))
    ax.add_patch(Wedge((tx, ty), tr, 90 - tf / 2, 90 + tf / 2, fc="none", ec=ORANGE, lw=1.5, zorder=2.2))
    ax.text(tx - 0.85, ty + 1.0, f"T265 fisheyes, {tf:.0f}°, to {tr:.1f} m here\n(tracking: pose, no depth map)",
            ha="center", va="center", fontsize=10, color=INK, zorder=5)

    # what neither depth camera sees straight ahead: a strip if the inner edges run apart (aim >= HFOV/2), a
    # triangle up to where they cross if they run together
    inner = []
    for side in (1, -1):
        o = D.corner_origin(side)
        cx, cy = P(o.X / 1000, o.Y / 1000)
        t = math.radians(90 + side * D.CORNER_YAW - side * hf / 2)
        inner.append(((cx, cy), (cx + rng * math.cos(t), cy + rng * math.sin(t))))
    (a0, a1), (b0, b1) = inner
    da, db = (a1[0] - a0[0], a1[1] - a0[1]), (b1[0] - b0[0], b1[1] - b0[1])
    den = da[0] * db[1] - da[1] * db[0]
    ta = ((b0[0] - a0[0]) * db[1] - (b0[1] - a0[1]) * db[0]) / den if abs(den) > 1e-12 else -1
    if 0 < ta <= 1:
        meet = (a0[0] + ta * da[0], a0[1] + ta * da[1])
        ax.add_patch(Polygon([a0, meet, b0], closed=True, fc="none", ec=INK2, hatch="///", lw=0, alpha=0.55,
                             zorder=1.8))
        past = meet[1] - D.BUMPER_X / 1000
        text = (f"no depth straight ahead\nup to {past:.2f} m past the bumper,\nwhere the two views cross\n"
                "(T265 sees it; bumper switches\nstop on contact)")
        tip = ((a0[0] + b0[0] + meet[0]) / 3, (a0[1] + b0[1] + meet[1]) / 3)
        box_at = (-1.55, 0.05)
    else:
        ax.add_patch(Polygon([a0, a1, b1, b0], closed=True, fc="none", ec=INK2, hatch="///", lw=0, alpha=0.55,
                             zorder=1.8))
        text = (f"no depth straight ahead:\na {abs(a0[0] - b0[0]):.2f} m strip (T265 sees it;\n"
                "bumper switches stop on contact)")
        tip = box_at = (0, 2.75)
    ax.annotate(text, xy=tip, xytext=box_at, ha="center", va="center", fontsize=9.5, color=INK, zorder=5,
                arrowprops={"arrowstyle": "-", "color": INK2, "lw": 1},
                bbox={"fc": "white", "ec": GRID, "boxstyle": "round,pad=0.3"})
    ax.set_title(f"Campus Rover v6: camera coverage from above (cameras at {D.CAM_Z / 1000:.2f} m)", color=INK,
                 fontsize=12, loc="left")
    fig.tight_layout()
    fig.savefig(out)
    print("wrote", out)


# ---------------------------------------------------------------- does depth cover the path the rover drives into?
PATH_HALF_W = 0.357          # half the rover's overall width (m), checks.json overall_mm
MIN_Z = 424 / math.tan(math.radians(D.DEPTH_HFOV / 2)) * 0.050 / 126   # D435 at 848 x 480: focal length (px)
                             # x 50 mm baseline / the 126 px disparity search (Intel's D4xx tuning guide):
                             # 0.18 m. At 1280 x 720 it is 0.27 m (Intel: about 0.28 m)
CRUISE = 1.2                 # m/s (rover_v5 BUILD_GUIDE)
LATENCY = 0.3                # s from seeing to braking, ASSUMED


def corner_at(side, yaw):
    a = math.radians(side * yaw)
    return D.CX + D.CORNER_FACE_R * math.cos(a), side * D.CY + D.CORNER_FACE_R * math.sin(a)


def path_covered(yaw, ahead, hfov=None, step=0.005):
    """Share of the rover's path width that a depth camera sees, `ahead` m in front of the bumper."""
    hfov = hfov or FIELD["depth_h"]
    x = D.BUMPER_X / 1000 + ahead
    n = ok = 0
    y = -PATH_HALF_W
    while y <= PATH_HALF_W + 1e-9:
        n += 1
        for side in (1, -1):
            cx, cy = (c / 1000 for c in corner_at(side, yaw))
            bearing = math.degrees(math.atan2(y - cy, x - cx)) - side * yaw
            dist = math.hypot(x - cx, y - cy)
            if abs(bearing) <= hfov / 2 and dist * math.cos(math.radians(bearing)) >= MIN_Z:
                ok += 1
                break
        y += step
    return ok / n


def stop_distance(decel):
    return CRUISE * LATENCY + CRUISE ** 2 / (2 * decel)


def path_table(yaws=(45, 40, 35, 30)):
    print(f"stopping from {CRUISE} m/s with {LATENCY} s to react: {stop_distance(1.0):.2f} m at 1 m/s2, "
          f"{stop_distance(0.5):.2f} m at 0.5 m/s2 (past the bumper)")
    print("aim  | path width with depth at 0.5 / 1.0 / 1.5 / 2.0 / 3.0 m ahead | fully covered from | outer edge")
    for yaw in yaws:
        shares = [path_covered(yaw, d) for d in (0.5, 1.0, 1.5, 2.0, 3.0)]
        full = next((d / 100 for d in range(0, 1001, 5) if path_covered(yaw, d / 100) >= 0.999), None)
        print(f"{yaw:>3}° | " + " / ".join(f"{s:4.0%}" for s in shares)
              + f" | {f'{full:.2f} m' if full is not None else 'never (10 m)':>12} | ±{yaw + FIELD['depth_h'] / 2:.1f}°")


if __name__ == "__main__":
    if "--table" in sys.argv:
        path_table()
    else:
        main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), "..", "images",
                                                                 "v6_camera_coverage.png"))
