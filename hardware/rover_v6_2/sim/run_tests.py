"""Drive every course at every load and write down what happened.

    python sim/run_tests.py [name ...]          results.json and results.md here, recordings in out/.../sim/runs/

Takes about 10 minutes on three cores. Each run is judged by the same rules, see judge().
"""
import json
import math
import os
import sys
from concurrent.futures import ProcessPoolExecutor

import mujoco
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import courses as C  # noqa: E402
import rover_mjcf as R  # noqa: E402
import tyre as T  # noqa: E402

RUNS = os.path.join(R.SIM, "runs")
CURB = '<geom class="ground" type="box" size="2 2 0.075" pos="3.2 0 0.0745"/>'
HZ = 30
LOW = [("bumper", (0.372, 0, 0.0875)), ("bumper", (0.372, 0.2, 0.0875)), ("bumper", (0.372, -0.2, 0.0875)), ("floor", (0, 0, 0.138))]


def joints(r):
    d = r.d
    return [math.degrees(float(d.joint(j).qpos[0])) for j in ("armL", "armR", "tip", "rock", "steerL", "steerR", "rwL", "rwR", "fwL", "fwR")]


def run(job):
    name, kg = job
    group, say, make, drive, secs, _ = C.TESTS[name]
    g = make()
    r = T.Rover(g, payload_kg=kg, cameras=False, world_xml=CURB if name == "curb150" else "", **C.OPTIONS.get(name, {}))
    for _ in range(1500):                                                          # settle
        r.step()
    x0 = r.pose[0]
    mem, n = {}, int(secs / r.dt)
    log = dict(load=np.zeros((n, 4), np.float32), left=np.zeros((n, 4), np.float32), v=np.zeros(n, np.float32), slip=np.zeros((n, 2), np.float32), side=np.zeros((n, 4), np.float32), amps=np.zeros((n, 2), np.float32),
               watt=np.zeros(n, np.float32), acc=np.zeros((n, 3), np.float32), x=np.zeros((n, 3), np.float32), servo=np.zeros((n, 2), np.float32), pr=np.zeros((n, 2), np.float32), clear=np.full(n, 9.0, np.float32))
    rec, t0, end = [], r.t, n
    axle = r.m.body("axle").id
    v, c = 0.0, 0.0
    for i in range(n):
        if i % 20 == 0:
            v, c = drive(r, mem)
            r.command(v, c)
        r.step()
        d = r.d
        log["load"][i], log["left"][i], log["v"][i] = r.loads, r.travel_left, r.speed
        log["slip"][i], log["side"][i] = r.out[:2, 7], r.out[:, 8]
        log["amps"][i], log["watt"][i] = r.amps, r.batt_a * r.volts - r.house_w
        log["acc"][i], log["x"][i], log["servo"][i] = d.sensordata[:3], r.pose, d.actuator_force[2:4]
        M = d.xmat[r.base]
        log["pr"][i] = math.degrees(math.asin(-M[6])), math.degrees(math.atan2(M[7], M[8]))
        if i % 20 == 0:
            B, p = M.reshape(3, 3), d.xpos[r.base]
            pts = [p + B @ np.array(q) for _, q in LOW]
            A, p = d.xmat[axle].reshape(3, 3), d.xpos[axle]
            pts += [p + A @ np.array(q) for q in ((0.319, 0, -0.051), (0.319, 0.23, -0.051), (0.319, -0.23, -0.051), (0.349, 0.266, -0.085), (0.349, -0.266, -0.085))]
            log["clear"][i:i + 20] = min(float(q[2] - g.at(q[0], q[1])) for q in pts) * 1000
        if i % int(1 / HZ / r.dt) == 0:
            q = d.qpos[:7]
            rec.append([*q, *joints(r), r.speed, *r.amps, *r.travel_left, *r.loads, float(log["watt"][i])])
        if mem.get("done") and "stop" not in mem:
            mem["stop"] = i
        if "stop" in mem and i > mem["stop"] + 1500:
            end = i
            break
    log = {k: a[:end] for k, a in log.items()}
    os.makedirs(RUNS, exist_ok=True)
    np.savez_compressed(os.path.join(RUNS, f"{name}_{kg}.npz"), rec=np.array(rec, np.float32), H=g.H.astype(np.float32), grid=np.array([g.x0, g.y0, g.c]), look=g.look)
    return judge(name, kg, group, say, log, mem, r, t0, x0)


def low_pass(a, dt=0.001, hz=25):
    k = 1 - math.exp(-2 * math.pi * hz * dt)
    out, y = np.empty_like(a), a[0]
    for i, v in enumerate(a):
        y += k * (v - y)
        out[i] = y
    return out


def judge(name, kg, group, say, log, mem, r, t0, x0):
    cut = mem.get("stop", len(log["v"]))
    go = slice(1000, max(cut, 1200))
    az = low_pass(log["acc"][:, 2].copy())
    g0 = float(np.median(az[:400])) if len(az) > 400 else 9.81
    dist = float(np.hypot(np.diff(log["x"][:, 0]), np.diff(log["x"][:, 1])).sum())
    if name.startswith("estop"):
        h = int(round((mem["hit"][0] - t0) / r.dt))
        go = slice(h, len(log["v"]))
    v, left = log["v"][go], log["left"]
    sliding = np.abs(log["slip"][go]).mean() / max(0.05, np.abs(v).mean())
    o = dict(test=name, group=group, say=say, kg=kg, seconds=round(len(log["v"]) * r.dt, 1), metres=round(dist, 2), speed=round(float(v.mean()), 3), slip_pct=round(100 * float(sliding), 1),
             amps_avg=round(float(np.abs(log["amps"][go]).mean()), 2), amps_max=round(float(np.abs(log["amps"]).max()), 2), watts=round(float(np.maximum(log["watt"][go], 0).mean()), 1),
             wh_per_km=round(float(np.maximum(log["watt"][:cut], 0).sum() * r.dt / 3600 / max(dist, 0.1) * 1000), 1),
             spring_left_front=round(float(left[:, 2:].min()), 1), spring_left_rear=round(float(left[:, :2].min()), 1), load_max_front=round(float(log["load"][:, 2:].max())), load_max_rear=round(float(log["load"][:, :2].max())),
             load_min=round(float(log["load"][500:].min())), shake_g=round(float(np.abs(az[300:] - g0).max() / 9.81), 2), shake_rms_g=round(float(np.sqrt(np.mean((az[go] - g0) ** 2)) / 9.81), 3),
             servo_max=round(float(np.abs(log["servo"]).max()), 2), off_line_mm=round(1000 * float(np.abs(log["x"][:, 1]).max())), pitch_max=round(float(np.abs(log["pr"][:, 0]).max()), 1), roll_max=round(float(np.abs(log["pr"][:, 1]).max()), 1),
             clearance_mm=round(float(log["clear"].min())), arrived=bool(mem.get("done", False)))
    bad = []
    if name.startswith("estop"):
        V = log["v"]
        slow = np.nonzero(np.abs(V[h:]) < 0.05)[0]
        o["stop_cm"] = round(100 * float(log["x"][h + slow[0], 0] - log["x"][h, 0]), 1) if len(slow) else None
        o["creep_cm_s"] = round(100 * float(np.abs(V[-1000:]).mean()), 2)
        if o["stop_cm"] is None:
            bad.append("never slows below 5 cm/s")
    elif name == "curb150":
        o["held"] = bool(log["x"][-1, 0] < 1.2)
        if not o["held"]:
            bad.append("climbed it?")
    elif group != "Turning" and not o["arrived"]:
        bad.append(f"got only {log['x'][-1, 0] - x0:.1f} m")
    if o["slip_pct"] > 25 and not name.startswith(("estop", "curb")):
        bad.append("wheels spin")
    if min(o["spring_left_front"] + 4.0, o["spring_left_rear"] + 5.0) < 0:
        bad.append("rubber stop crushed flat")
    if o["load_max_front"] > 503 or o["load_max_rear"] > 660:
        bad.append("hits harder than the parts were checked for")
    if o["clearance_mm"] < 5 and name != "curb150":
        bad.append("belly touches")
    if o["roll_max"] > 25:
        bad.append("nearly tips")
    o["ok"], o["why"] = not bad, "; ".join(bad)
    return o


def tip_angle(kg, way):
    """kg may be (kg, options). Lean the whole world slowly until the uphill wheels carry nothing. Degrees."""
    import stand
    kg, opt = kg if isinstance(kg, tuple) else (kg, {})
    r = T.Rover(stand.flat(mu=3.0), payload_kg=kg, cameras=False, **opt)
    r.estop = True
    for _ in range(1500):
        r.step()
    up = {"left": (1, 3), "right": (0, 2), "back": (2, 3), "forward": (0, 1)}[way]
    ax = {"left": (0, 1), "right": (0, -1), "back": (-1, 0), "forward": (1, 0)}[way]
    for i in range(60000):
        a = math.radians(i * 0.001)
        r.m.opt.gravity[:] = 9.81 * math.sin(a) * ax[0], 9.81 * math.sin(a) * ax[1], -9.81 * math.cos(a)
        if way in ("back", "forward") and i % 10 == 0:                             # hold it still, as if chocked
            r.d.qvel[r.wd] = 0
        r.step()
        if r.loads[list(up)].sum() < 1.0:
            return round(math.degrees(a), 1)
    return 60.0


def table(res, tips):
    out = ["# What the driving simulation says", "", "Made by `sim/run_tests.py`. Grip is the low end of each range. Groceries are a solid lump in the middle of the crate.", ""]
    for grp in dict.fromkeys(o["group"] for o in res):
        out += [f"## {grp}", ""]
        if grp == "Stopping":
            out += ["| Test | Load | Stops in | Then creeps | OK |", "|---|---|---|---|---|"]
            out += [f"| {o['say']} | {o['kg']} kg | {'does not stop' if o['stop_cm'] is None else str(o['stop_cm']) + ' cm'} | {o['creep_cm_s']} cm/s | {'yes' if o['ok'] else 'NO: ' + o['why']} |" for o in res if o["group"] == grp]
        else:
            out += ["| Test | Load | Speed | Wheel slip | Motor amps, avg / max | Spring travel left, front / rear | Peak wheel load, front / rear | Shake in the crate | OK |", "|---|---|---|---|---|---|---|---|---|"]
            out += [f"| {o['say']} | {o['kg']} kg | {o['speed']:.2f} m/s | {o['slip_pct']} % | {o['amps_avg']} / {o['amps_max']} | {o['spring_left_front']} / {o['spring_left_rear']} mm | {o['load_max_front']} / {o['load_max_rear']} N | "
                    f"{o['shake_g']} g | {'yes' if o['ok'] else 'NO: ' + o['why']} |" for o in res if o["group"] == grp]
        out.append("")
    if tips:
        out += ["## Tipping over, standing still", "", "| Load | Sideways | Backwards | Forwards |", "|---|---|---|---|"]
        out += [f"| {k} kg | {v['left']} deg | {v['back']} deg | {v['forward']} deg |" for k, v in tips.items()]
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    want = sys.argv[1:]
    jobs = [(n, kg) for n, t in C.TESTS.items() if not want or n in want for kg in t[5]]
    with ProcessPoolExecutor(3) as ex:
        res = list(ex.map(run, jobs))
        tips = {}
        if not want:
            q = [(kg, w) for kg in (0, 10, 20, 30) for w in ("left", "back", "forward")]
            for (kg, w), a in zip(q, ex.map(tip_angle, *zip(*q))):
                tips.setdefault(str(kg), {})[w] = a
    for o in res:
        print(f"{o['test']:18s}{o['kg']:3d} kg v {o['speed']:.2f} slip {o['slip_pct']:5.1f}% A {o['amps_avg']:.2f}/{o['amps_max']:.2f} left {o['spring_left_front']:5.1f} {o['spring_left_rear']:5.1f} N {o['load_max_front']:4d} {o['load_max_rear']:4d} min {o['load_min']:3d}"
              f" shake {o['shake_g']:.2f} servo {o['servo_max']:.1f} line {o['off_line_mm']:4d} clr {o['clearance_mm']:3d} Wh/km {o['wh_per_km']:5.1f} {o.get('stop_cm', '')} {o.get('creep_cm_s', '')} {'ok' if o['ok'] else 'NO ' + o['why']}")
    print(tips, "mujoco", mujoco.__version__)
    if not want:
        json.dump(dict(runs=res, tips=tips), open(os.path.join(HERE, "results.json"), "w"), indent=1)
        open(os.path.join(HERE, "results.md"), "w").write(table(res, tips))
