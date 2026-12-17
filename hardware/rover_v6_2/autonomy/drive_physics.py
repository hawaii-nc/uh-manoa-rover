"""Put the planners in charge of the physics rover (sim/tyre.py: motors with their 4.5 A limit, steering servos, springs, tyres).

    python autonomy/drive_physics.py [how many worlds] [planner ...]      planners as in evaluate.py
    python autonomy/drive_physics.py --manoa [how many] [planner ...]     on test stretches of the real campus, the
                                                                         ground's rise and fall from the lidar

The planners were made with a flat stand-in for the rover (env.Env.move: speed and steering change at a fixed rate).
Here every 0.2 s the planner looks, picks a move, and the real model drives it for 0.2 s on the world's own ground:
concrete or brick path, grass beside it with its bumps, a curb down to the road. What it learns: does the planner still
work when the rover answers late, slips, or slows on grass, and how much current and energy the motors take.
"""
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "sim"))
import env as E  # noqa: E402
import evaluate as V  # noqa: E402
import planner as P  # noqa: E402
import worlds as W  # noqa: E402

OUT = os.path.join(os.environ.get("ROVER_V6_2_WORK", os.path.join(HERE, "..", "work")), "autonomy")
KG = 20.0


def ground(w):
    import tyre as T
    from surfaces import SURFACES, bumps
    if hasattr(w, "surfaces"):                                                    # a campus stretch: its own list of surfaces, the lidar's ground
        names = w.surfaces
        H = w.ground.astype(np.float64)
        for k, n in enumerate(names):
            if n in ("grass", "dirt", "gravel") and (w.kind == k).any():
                H = H + np.where(w.kind == k, bumps(n, w.nx, w.ny, W.CELL, w.seed + k), 0.0)
    else:
        names = ["concrete", "bricks", "grass", "asphalt"]                         # W.CONCRETE, W.BRICK, W.GRASS, W.ROAD
        H = w.ground.astype(np.float64) + np.where(w.kind == W.GRASS, bumps("grass", W.NX, W.NY, W.CELL, w.seed), 0.0)
    kinds = np.array([[SURFACES[n]["grip"], SURFACES[n]["drag"]] for n in names])
    return T.Ground(H, 0.0, 0.0, W.CELL, kinds=kinds, kind_map=w.kind)


class PhysicsEnv(E.Env):
    def __init__(self, seed, kg=KG, **k):
        super().__init__(seed, **k)
        import tyre as T
        x, y, th = self.s
        self.bot = T.Rover(ground(self.w), payload_kg=kg, pos=(x + 0.22 * np.cos(th), y + 0.22 * np.sin(th), None), yaw=th, cameras=False)
        self.amps_max, self.wh, self.wh_motor, self.slip, self.lag = 0.0, 0.0, 0.0, [], []
        self.sync()

    def sync(self):
        r = self.bot
        a = r.d.xpos[r.wb[:2]].mean(0)                                            # the rear axle's middle, where the planner keeps the rover
        self.s = np.array([a[0], a[1], r.pose[2]])
        self.v, self.k = r.speed, r.c_ramp

    def move(self, a):
        import tyre as T
        av, ak = P.ACTIONS[a]
        guess = self.s.copy()
        kk, vv = self.k, self.v                                                    # what the flat stand-in expects
        if av == 0:
            ak = self.k
        kk += np.clip(ak - kk, -0.5, 0.5)
        vv += np.clip(av - vv, -0.2, 0.12)
        guess[2] += vv * W.DT * kk
        guess[:2] += vv * W.DT * np.array([np.cos(guess[2]), np.sin(guess[2])])
        r = self.bot
        r.command(av, ak)
        before = self.s[:2].copy()
        for _ in range(int(round(W.DT / r.dt))):
            r.step()
            self.amps_max = max(self.amps_max, float(np.abs(r.amps).max()))
            self.wh += r.volts * r.batt_a * r.dt / 3600
            self.wh_motor += (r.volts * r.batt_a - r.house_w) * r.dt / 3600
        self.sync()
        self.odo += float(np.hypot(*(self.s[:2] - before)))
        self.lag.append(float(np.hypot(*(self.s[:2] - guess[:2]))))
        w = r.d.qvel[r.wd[:2]] * T.R.WHEEL_R                                       # what the rear wheels roll, against what the body does
        if abs(self.v) > 0.1:
            self.slip.append(float(np.abs(w.mean() - self.v) / abs(self.v)))


def one(job):
    seed, how, keep, source = job
    e = PhysicsEnv(seed, world=V.world(source, seed))
    t0, n, track = time.time(), 0, []
    while not e.done:
        o = np.argsort(V.scores(e, how))
        a = int(e.safe(o) if V.guarded(how) else o[0])
        e.step(a)
        n += 1
        if keep:                                                                   # people within 15 m, as [number, x, y], to keep the file small
            near = np.nonzero(np.hypot(*(e.now - e.s[:2]).T) < 15)[0] if len(e.now) else []
            track.append([*np.round(e.s, 3).tolist(), round(e.v, 3), a, [[int(i), round(float(e.now[i, 0]), 2), round(float(e.now[i, 1]), 2)] for i in near]])
    res = dict(seed=seed, how=how, source=source, scenario=getattr(e.w, "scenario", ""), busy=getattr(e.w, "busy", 1.0), climb_m=round(float(np.ptp(e.w.ground[np.clip((e.w.route[:, 0] / W.CELL).astype(int), 0, e.nx - 1), np.clip((e.w.route[:, 1] / W.CELL).astype(int), 0, e.ny - 1)])), 2), why=e.why, s=round(e.t * W.DT, 1), m=round(e.odo, 1), bumped=e.bumped, amps_max=round(e.amps_max, 2),
               wh_per_km=round(e.wh / max(e.odo, 0.1) * 1000, 1), motor_wh_per_km=round(e.wh_motor / max(e.odo, 0.1) * 1000, 1), off_by_cm=round(100 * float(np.mean(e.lag)), 1), off_by_cm_worst=round(100 * float(np.max(e.lag)), 1),
               slip=round(float(np.mean(e.slip)) if e.slip else 0.0, 3), wall_s=round(time.time() - t0, 1))
    if keep:
        os.makedirs(OUT, exist_ok=True)
        name = f"physics_{'manoa_' if source == 'manoa' else ''}{how}_{seed}.json"
        json.dump(dict(res, track=track, route=np.round(e.w.route[::10], 2).tolist()), open(os.path.join(OUT, name), "w"))
    return res


def main():
    a = sys.argv[1:]
    source = "manoa" if a and a[0] == "--manoa" else "practice"
    a = a[1:] if source == "manoa" else a
    k = int(a[0]) if a else 20
    hows = a[1:] or ["plain", "learned_guard"]
    first = 0 if source == "manoa" else V.FIRST
    show = (0, 4, 9, 6) if source == "manoa" else range(first, first + 3)         # the runs kept for the replay page; on the campus: class change, the same at 3x, midday, afternoon at 3x
    with ProcessPoolExecutor(2) as ex:
        res = list(ex.map(one, [(s, h, s in show, source) for h in hows for s in range(first, first + k)]))
    out = {}
    for h in hows:
        r = [q for q in res if q["how"] == h]
        ok = [q for q in r if q["why"] == "there"]
        out[h] = dict(worlds=len(r), arrived=len(ok), why={w: sum(q["why"] == w for q in r) for w in {q["why"] for q in r}},
                      mean_s=round(float(np.mean([q["s"] for q in ok])), 1) if ok else None, amps_max=max(q["amps_max"] for q in r),
                      wh_per_km=round(float(np.mean([q["wh_per_km"] for q in ok])), 1) if ok else None,
                      motor_wh_per_km=round(float(np.mean([q["motor_wh_per_km"] for q in ok])), 1) if ok else None, slip=round(float(np.mean([q["slip"] for q in r])), 3),
                      off_by_cm=round(float(np.mean([q["off_by_cm"] for q in r])), 1), off_by_cm_worst=max(q["off_by_cm_worst"] for q in r))
        print(h, out[h], flush=True)
    json.dump(dict(summary=out, runs=res, payload_kg=KG), open(os.path.join(HERE, "physics_results_manoa.json" if source == "manoa" else "physics_results.json"), "w"), indent=0)


if __name__ == "__main__":
    main()
