"""Build ../autonomy_test.html: watch the planners drive the physics rover through test worlds, on the campus and in practice, and the scores.

    python autonomy/replay_autonomy.py      after evaluate.py (100, and --manoa 48) and drive_physics.py (20, and --manoa 16)
"""
import base64
import io
import json
import os
import sys

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import drive_physics as D  # noqa: E402
import evaluate as V  # noqa: E402
import worlds as W  # noqa: E402

NAMES = {"plain": "Plain search", "learned_guard": "Learned + guard", "teacher": "Teacher (cheats)", "standing": "Search, people taken as standing",
         "learned": "Learned, no guard", "learned_manoa": "Learned on campus, no guard", "learned_manoa_guard": "Learned on campus + guard"}
HOW = [
    "<b>The campus.</b> Each campus world is 25 to 55 m of walkway the rover is allowed to use under the map project's own rules (no stairs, nothing steeper than 8.3 %, no unverified crossings, nothing closed), with the ground round it as UH's survey and the lidar have it: walkway, ramp, grass, road, curbs, walls, buildings and planters, 25 cm a cell. The campus is cut into 150 m squares and one in five is kept for tests only, so a test is always somewhere the planner never trained.",
    "<b>The people.</b> As many as the map project's crowd model expects on each walkway at that hour (class change, midday, afternoon, Sunday morning), and in training up to three times that. 1.5 % in wheelchairs, 7 % on bikes, 5 % on skateboards, 12 % standing and talking in twos to fours (the shares the 3D world uses). Of the rest, 15 % look at a phone and notice the rover late, and 40 % walk side by side with friends. Each one follows the walkway network, keeps to their own lane, mostly on the right, and steers away from where others are about to be, not where they are (a social force model with collision prediction: Helbing and Molnár 1995, Zanlungo, Ikeda and Kanda 2011). Checked against the published walking curve (Weidmann 1993): alone they walk at 1.32 m/s against 1.34 published, and at 1 to 1.5 people per square metre at 0.86 against 0.93.",
    "<b>What it sees.</b> Four depth cameras, 86 degrees wide each, facing forward, left, right and back, out to about 5.5 m. Things behind other things stay unknown. A person is missed 1 time in 20, and a few cells of speckle appear each frame.",
    "<b>Plain search.</b> Tries 22 first moves (stop, 9 steering angles at two speeds, 3 backing up), extends the best few 4.8 s ahead, and prices each: time to the goal, grass, how close it passes things and people. It guesses that each person keeps walking the way they are going. Not learned.",
    "<b>Learned.</b> A small picture network (206,000 numbers) looks at a 6 x 6 m map of what the cameras saw, with the people now and 0.6 and 1.2 s ago, and scores the same 22 moves in well under a millisecond.",
    "<b>How it learned.</b> A teacher that knows the whole map and where everyone will walk drove practice worlds and priced every move at every step; the network learned to copy those prices. Then DAgger: the network drives, the teacher says what it should have done, and those steps join the lessons, so it learns to get out of its own mistakes. The campus version started from that and went on learning on 280 campus stretches with the walking people, driving with the guard on as it would on the rover.",
    "<b>Guard.</b> Whatever the planner picks, the guard only lets a move through if the rover could still brake to a stop after it without touching anything the cameras see, and keeps it to the slow speed (0.22 m/s) whenever someone is within 1.5 m ahead. If no move passes, it stops. It is plain code and is never learned.",
    "<b>Teacher (cheats).</b> Shown only as the best that is possible: it knows things no camera can.",
]
CANT = [
    "The campus grid is 25 cm a cell. A gap narrower than 1 m cannot be judged at that size, so stretches with one are left out of the tests and listed to be measured by hand.",
    "The routes the map project plans (A, B and A to B) have no way through under its own rules today: short stretches steeper than 8.3 %, an unverified crossing and a closure. The tests use other stretches. Whether the rover may use 8.3 to 15 % ramps is a decision for the team.",
    "The cameras are rays on a 5 cm map. A real D435i loses glass, water, thin poles and anything in strong sun.",
    "People here follow the walkways and avoid each other and the rover. Children, dogs, runners, people stepping off the path onto grass, and anyone who walks up to look at the rover are not in it.",
    "Timing is this Mac's. The Xavier is slower; it has 200 ms a choice, so there is room, but that is not measured.",
    "The rover always knows exactly where it is here. On campus, wheel slip, camera bounce on the springs and drift all add error.",
    "Nothing has run on the rover.",
]
COL = {W.CONCRETE: (205, 205, 199), W.BRICK: (190, 128, 100), W.GRASS: (112, 160, 92), W.ROAD: (78, 83, 90)}
CAMPUS = {"walkway": (205, 205, 199), "building_slab": (205, 205, 199), "ramp": (222, 214, 182), "road": (78, 83, 90), "sports_court": (96, 110, 120),
          "grass": (112, 160, 92), "dirt": (164, 136, 98), "gravel": (170, 164, 150), "rock": (150, 146, 140), "stepstone": (170, 164, 150),
          "curb": (150, 150, 146), "stairs": (120, 110, 100), "planter": (70, 112, 70), "water": (90, 150, 200), "unknown": (226, 230, 224),
          "building": (58, 62, 68), "wall": (58, 62, 68), "fence": (58, 62, 68), "rock_wall": (58, 62, 68), "obstacle": (58, 62, 68)}
SCEN = {"class_change": "class change", "midday": "midday", "afternoon": "afternoon", "quiet": "Sunday morning"}


def png(a, every=1):
    img = Image.fromarray(np.flipud(a[::every, ::every].transpose(1, 0, 2)))
    if every == 1:
        img = img.resize((a.shape[0] * 2, a.shape[1] * 2), Image.NEAREST)
    b = io.BytesIO()
    img.save(b, "PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(b.getvalue()).decode()


def picture(seed):
    w = W.make(seed)
    a = np.zeros((W.NX, W.NY, 3), np.uint8)
    for k, c in COL.items():
        a[w.kind == k] = c
    raised = (w.ground > 0.04)
    a[raised] = (a[raised] * 0.8).astype(np.uint8)
    a[w.blocked & (w.obst <= 0)] = (40, 44, 48)                                   # a step too high to drive
    a[w.obst > 0] = (58, 62, 68)
    return dict(img=png(a), size=[W.LX, W.LY], goal=np.round(w.goal, 2).tolist(), kind=w.phone.astype(int).tolist(), title="Practice world")


def picture_campus(seed):
    w = V.world("manoa", seed)
    lut = np.array([CAMPUS.get(n, (226, 230, 224)) for n in w.names], np.uint8)
    a = lut[w.cls]
    a[w.blocked & ~np.isin(w.cls, [w.names.index(n) for n in ("building", "wall", "fence", "rock_wall", "obstacle") if n in w.names])] = (40, 44, 48)  # curbs and what the rover cannot drive
    e = 2                                                                         # 10 cm a pixel keeps the page small
    return dict(img=png(a, e), size=[round(w.nx // e * e * W.CELL, 2), round(w.ny // e * e * W.CELL, 2)], goal=np.round(w.goal, 2).tolist(), kind=w.who.astype(int).tolist(),
                title=f"Campus, {SCEN.get(w.scenario, w.scenario)}" + (f", {w.busy:g} times the crowd" if w.busy != 1 else ""))


def main():
    out = dict(names=NAMES, how=HOW, cant=CANT, circ=W.CIRC.tolist(), rad=W.RAD, runs={}, maps={})
    for key, f in (("ev", "results.json"), ("ev_campus", "results_manoa.json"), ("ph", "physics_results.json"), ("ph_campus", "physics_results_manoa.json")):
        p = os.path.join(HERE, f)
        out[key] = json.load(open(p))["summary"] if os.path.exists(p) else {}
        if key.startswith("ph") and os.path.exists(p):
            out["kg"] = json.load(open(p))["payload_kg"]
    for f in sorted(os.listdir(D.OUT)):
        if not (f.startswith("physics_") and f.endswith(".json")):
            continue
        r = json.load(open(os.path.join(D.OUT, f)))
        if not all(len(q) == 3 for t in r["track"][:20] for q in t[5]):
            continue                                                              # a run saved before people had numbers
        src = r.get("source", "practice")
        key = ("c" if src == "manoa" else "p") + str(r["seed"])
        if key not in out["maps"]:
            out["maps"][key] = picture_campus(r["seed"]) if src == "manoa" else picture(r["seed"])
        out["runs"][f"{r['how']}@{key}"] = {k: r.get(k) for k in ("how", "seed", "why", "s", "m", "track", "route", "amps_max", "motor_wh_per_km", "off_by_cm")}
    html = open(os.path.join(HERE, "replay_autonomy.html")).read().replace("/*DATA*/null", json.dumps(out, separators=(",", ":")))
    path = os.path.join(HERE, "..", "autonomy_test.html")
    open(path, "w").write(html)
    print("wrote", path, len(html) // 1024, "KB,", len(out["runs"]), "runs on", len(out["maps"]), "worlds")


if __name__ == "__main__":
    main()
