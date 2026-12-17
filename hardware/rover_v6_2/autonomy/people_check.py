"""Do the people in the campus worlds walk like people? Writes people_check.json here.

    python autonomy/people_check.py

Three checks, on 12 training stretches (three of each hour, half of them at three times the crowd model's numbers), 80 s each:
  speed against crowding, next to the published curve for walkers (Weidmann 1993, as used in most crowd simulators),
  how close strangers come (bodies are 0.5 m across, so under 0.5 m between centres means they touch),
  how often anyone stands inside a building, wall or planter.
"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import manoa as M  # noqa: E402
import walkers as K  # noqa: E402
import worlds as W  # noqa: E402


def weidmann(rho):
    return 1.34 * (1 - np.exp(-1.913 * (1 / np.maximum(rho, 1e-3) - 1 / 5.4)))


def main():
    rho_all, v_all, gaps, inside, total, speeds = [], [], [], 0, 0, {k: [] for k in range(5)}
    for seed in range(12):
        w = M.make(seed, "train", scenario=list(M.SCENARIOS)[seed % 4], busy=1.0 if seed < 6 else 3.0)
        c = w.crowd
        c.reset()
        nw, mw = w.free.shape
        for t in range(400):
            p0, on0 = c.pos.copy(), c.on.copy()
            c.step(None, w.free, W.CELL)
            if t % 3:
                continue
            both = on0 & c.on
            for k in range(5):
                m = both & (c.kind == k)
                speeds[k] += (np.hypot(*(c.pos[m] - p0[m]).T) / 0.2).tolist()
            m = np.nonzero(both & ((c.kind == K.WALK) | (c.kind == K.PHONE)))[0]
            if len(m):
                d = np.hypot(*(c.pos[c.on][None] - c.pos[m][:, None]).transpose(2, 0, 1))
                rho_all.append(((d < 2.0).sum(1) - 1) / (np.pi * 4) * 1.6)     # people per m2 of walkway: a 2 m circle is about 60 % walkway (assumption)
                v_all.append(np.hypot(*(c.pos[m] - p0[m]).T) / 0.2 / c.v0[m] * 1.34)   # each scaled to a 1.34 m/s walker
            q = np.nonzero(c.on)[0]
            if len(q) > 1:
                d = np.hypot(*(c.pos[q][:, None] - c.pos[q][None]).transpose(2, 0, 1))
                same = c.grp[q][:, None] == c.grp[q][None]
                d[same] = 99
                gaps.append(d.min(1))
                ij = (c.pos[q] / W.CELL).astype(int)
                ok = (ij[:, 0] >= 0) & (ij[:, 0] < nw) & (ij[:, 1] >= 0) & (ij[:, 1] < mw)
                inside += int((w.free[ij[ok, 0], ij[ok, 1]] < 0.05).sum())
                total += int(ok.sum())
    rho, v, gaps = np.concatenate(rho_all), np.concatenate(v_all), np.concatenate(gaps)
    bands = []
    for a, b in [(0, 0.1), (0.1, 0.3), (0.3, 0.6), (0.6, 1.0), (1.0, 1.5)]:
        k = (rho >= a) & (rho < b)
        if k.sum() > 50:
            bands.append(dict(people_per_m2=f"{a}-{b}", moments=int(k.sum()), median_m_s=round(float(np.median(v[k])), 2), weidmann_m_s=round(float(weidmann((a + b) / 2)), 2),
                              share_under_0_3_m_s=round(float((v[k] < 0.3).mean()), 3)))
    out = dict(speed_by_crowding=bands,
               median_speed_m_s={K.NAMES[k]: round(float(np.median(s)), 2) for k, s in speeds.items() if s},
               nearest_stranger_m=dict(p1=round(float(np.percentile(gaps, 1)), 2), p5=round(float(np.percentile(gaps, 5)), 2), median=round(float(np.median(gaps)), 2),
                                       share_touching=round(float((gaps < 0.5).mean()), 4)),
               share_inside_walls=round(inside / max(total, 1), 4))
    for b in bands:
        print(b)
    print({k: v for k, v in out.items() if k != "speed_by_crowding"})
    json.dump(out, open(os.path.join(HERE, "people_check.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
