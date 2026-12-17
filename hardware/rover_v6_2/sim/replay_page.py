"""Make driving_test.html: watch any of the simulated runs, with the real 3D model on it.

    python sim/replay_page.py           after run_tests.py (recordings) and cad/looks_v6_2.py (coloured parts)
"""
import base64
import json
import os
import sys

import fast_simplification
import numpy as np
import trimesh

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import courses as C  # noqa: E402
import rover_mjcf as R  # noqa: E402

STL = os.path.join(R.WORK, "stl")
SKIN = ("hood_", "tub_", "lid_", "inlet", "fender", "wall_", "exhaust", "estop_button", "pod_", "cam_pod")
SKIP = ("usb_c_plug", "strap_bracket", "sensor")


def b64(a):
    return base64.b64encode(np.ascontiguousarray(a).tobytes()).decode()


def group_of(n):
    s = "L" if "left" in n else "R"
    if n.startswith("spring_rear_"):
        return f"s{s}{n[-1]}"
    if n.startswith("spring_front_"):
        return "sf" + s
    b = R.body_of(n)
    return "skin" if b == "base" and n.startswith(SKIN) else b


def meshes(g):
    look = json.load(open(os.path.join(R.WORK, "looks.json")))
    P = {k: np.array(v) for k, v in g["points"].items()}
    Rt = np.array(g["axle_rot"])
    bk = P["front_pivot"]
    flip = lambda p, s: p * [1, 1 if s == "L" else -1, 1]                        # noqa: E731
    out, tri, big = {}, 0, {}
    for m in g["parts"]:
        n = m["name"]
        d = np.array(m["max"]) - np.array(m["min"])
        if n.startswith(SKIP) or np.linalg.norm(d) < 9 or (m["how"] == "fastener" and "wheel" not in n and "stub" not in n and n not in ()):
            continue
        q = group_of(n)
        s = q[-1] if q[-1] in "LR" else ("L" if "left" in n else "R")
        if n == "buffer_board":
            continue
        for k, col, al in look[n]:
            f = os.path.join(STL, n + (".stl" if k is None else f"@{k}.stl"))
            t = trimesh.load(f, process=True)
            V, F = np.asarray(t.vertices, np.float64), np.asarray(t.faces)
            size = np.linalg.norm(V.max(0) - V.min(0))
            most = 5000 if "tyre" in n or n.startswith("hood_") else 3600 if n.startswith("spring_") else int(np.clip(size * 5, 40, 1400))          # triangles this piece may keep
            if len(F) > most:
                V, F = fast_simplification.simplify(V.astype(np.float32), F, target_count=most, agg=4)
            big[n] = big.get(n, 0) + len(F)
            V = np.asarray(V, np.float64)
            if q.startswith("arm"):
                V = V - flip(P["rear_pivot"], s)
            elif q.startswith("rw"):
                V = V - flip(P["rear_axle"], s)
            elif q == "axle":
                V = (V - bk) @ Rt.T
            elif q[:2] in ("kn", "fw"):
                V = (V - flip(P["kingpin" if q[:2] == "kn" else "front_wheel"], s)) @ Rt.T
            elif q[0] == "s" and q != "skin":                                      # springs: from the foot, up
                a, b = ends(P, q)
                V = V - a
                V[:, 0] -= V[:, 2] * (b - a)[0] / (b - a)[2]
                V[:, 2] /= (b - a)[2]
                V[:, 2] *= 100
            o = out.setdefault(q, dict(v=[], i=[], c=[], n=0))
            o["v"].append(np.round(V * 20).astype("<i2"))
            o["i"].append(F + o["n"])
            o["c"].append([len(F), col] + ([al] if al < 1 else []))
            o["n"] += len(V)
            tri += len(F)
    print("triangles on the rover", tri, sorted(big.items(), key=lambda q: -q[1])[:12])
    return {k: dict(v=b64(np.concatenate(o["v"])), i=b64(np.concatenate(o["i"]).astype("<u4")), c=o["c"]) for k, o in out.items()}


def ends(P, q):
    s = 1 if "L" in q else -1
    a, b = (P["front_seat"], P["front_cap"]) if q[1] == "f" else (P[f"rear_foot_{q[-1]}"], P[f"rear_cap_{q[-1]}"])
    return a * [1, s, 1], b * [1, s, 1]


def ground(z, group):
    H, (x0, y0, c) = z["H"].astype(float), z["grid"]
    nx, ny = H.shape
    half = 0.85 if ny * c < 4 else 2.4
    j0, j1 = int((-half - y0) / c), int((half - y0) / c)
    if group == "Bumps" or group == "Uneven loads":
        dx, dy = (1 if c > 0.006 else 2), int(round(0.05 / c))
    elif group in ("Surfaces",):
        dx = dy = int(round(0.02 / c))
    else:
        dx = dy = int(round(0.08 / c))
    G = H[::dx, j0:j1:dy]
    return dict(h=b64(np.round(G * 10000).astype("<i2")), n=G.shape, x=round(x0, 3), y=round(y0 + j0 * c, 3), dx=round(dx * c, 4), dy=round(dy * c, 4), look=str(z["look"]))


def main():
    g = json.load(open(R.GEO))
    res = json.load(open(os.path.join(HERE, "results.json")))
    runs = {}
    for o in res["runs"]:
        runs.setdefault(o["test"], {})[o["kg"]] = o
    tests = []
    for n, byload in runs.items():
        t = dict(id=n, g=C.TESTS[n][0], say=C.TESTS[n][1], runs={})
        for kg, o in byload.items():
            z = np.load(os.path.join(R.RUNS if hasattr(R, "RUNS") else os.path.join(R.SIM, "runs"), f"{n}_{kg}.npz"))
            if "ground" not in t:
                t["ground"] = ground(z, t["g"])
            r = z["rec"].astype(float)
            sc = np.maximum(np.abs(r).max(0), 1e-6) / 32000
            t["runs"][str(kg)] = dict(ok=o["ok"], why=o["why"], n=len(r), s=[float(f"{v:.6g}") for v in sc], d=b64(np.round(r / sc).astype("<i2")),
                                      o={k: o[k] for k in ("speed", "slip_pct", "amps_avg", "amps_max", "spring_left_front", "spring_left_rear", "load_max_front", "load_max_rear", "shake_g", "wh_per_km", "clearance_mm", "servo_max", "stop_cm", "creep_cm_s") if k in o})
        tests.append(t)
    P = g["points"]
    data = dict(tests=tests, mesh=meshes(g), tips=res["tips"], hz=30, P=P, tip0=g["axle_tip_deg"], stand=R.STAND, r=R.WHEEL_R)
    q = lambda t, kg=20: runs[t][kg]                                              # noqa: E731
    house = 50 / (3.6 * q("concrete")["speed"])                                   # Wh per km for a 50 W computer and cameras
    take = [
        f"Paved paths are easy. With 20 kg it holds {q('concrete')['speed']:.2f} m/s on {q('concrete')['amps_avg']:.1f} A a motor. Driving takes about {q('bricks')['wh_per_km']:.0f} Wh per km and the computer about {house:.0f}, so the 20 Ah battery is good for roughly {0.9 * 256 / (q('bricks')['wh_per_km'] + house):.0f} km.",
        "A wheelchair ramp (8.3 %) is fine with 30 kg, wet too, even stopping and starting halfway. A 15 % paved slope also works.",
        "Grass on the flat is fine. A 10 % grass bank is not: the back wheels spin at every load. Use paved ramps.",
        f"Gravel works but it is hard on the steering: the servos reach {q('gravel')['servo_max']:.1f} of their 5.4 N m at 20 kg. Stay off it if there is another way.",
        "Lips up to 20 mm pass. A 25 mm deep hole traps it at 30 kg. 13 mm stays the rule, with the rest as safety margin.",
        f"The red button stops it in {q('estop')['stop_cm']:.0f} cm on the flat and {q('estop_down83')['stop_cm']:.0f} cm going down a ramp. It then creeps at {q('estop_down83')['creep_cm_s']:.0f} cm/s on the ramp, and at {q('estop_down15_wet')['creep_cm_s']:.0f} cm/s on a wet 15 % slope. It has no parking brake, so put a wedge behind a wheel.",
        "At full lock the outside motor cannot keep up above 0.33 m/s. The drive software must slow down in turns. The simulation already does.",
        f"Standing still with 20 kg it tips sideways at {res['tips']['20']['left']:.0f} degrees and backwards at {res['tips']['20']['back']:.0f}. Stacked high and to one side, sideways drops to about 36.",
    ]
    html = open(os.path.join(HERE, "replay_page.html")).read().replace("/*TAKE*/[]", json.dumps(take)).replace("/*DATA*/null", json.dumps(data, separators=(",", ":")).replace("</", "<\\/"))
    p = os.path.join(HERE, "..", "driving_test.html")
    open(p, "w").write(html)
    print(os.path.abspath(p), round(len(html) / 1e6, 1), "MB")


if __name__ == "__main__":
    main()
