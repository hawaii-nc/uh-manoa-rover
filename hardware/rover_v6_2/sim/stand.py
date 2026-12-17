"""Does the simulated rover stand the way the hand sums say? Wheel loads, how far the springs squash, tyre squash.

    python sim/stand.py
"""
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rover_mjcf as R  # noqa: E402
import tyre as T  # noqa: E402


def flat(mu=0.8, crr=0.025, cell=0.02, size=20):
    n = int(size / cell)
    return T.Ground(np.zeros((n, n)), -size / 2, -size / 2, cell, mu, crr)


if __name__ == "__main__":
    for kg in (0, 10, 20, 30):
        r = T.Rover(flat(), payload_kg=kg)
        t = time.time()
        for _ in range(4000):
            r.step()
        q = lambda j: float(np.degrees(r.d.joint(j).qpos[0]))                       # noqa: E731
        print(kg, "kg: loads", np.round(r.loads, 1), "sum", round(float(r.loads.sum()), 1), "| arm", round(q("armL"), 2), "tip", round(q("tip"), 2), "deg | mm before the rubber", np.round(r.travel_left, 1),
              "| tyre squash", np.round(R.WHEEL_R * 1000 - r.d.xpos[r.wb, 2] * 1000, 2), "| still", f"{np.abs(r.d.qvel).max():.1e}", "|", round(4 / (time.time() - t), 1), "x real time")
