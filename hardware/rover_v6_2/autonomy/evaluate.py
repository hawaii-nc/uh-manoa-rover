"""Score the planners on test worlds they never trained on (numbers 90,000 up).

    python autonomy/evaluate.py [how many worlds] [planner ...]      planners: teacher plain standing learned learned_guard
    python autonomy/evaluate.py --manoa [how many] [planner ...]     the same on stretches of the real campus, in test places only

teacher        the search planner that knows the whole map and where everyone will walk (it cheats: only for teaching)
plain          the same search with only what the cameras saw, guessing people keep walking as they are. Not learned.
standing       the same, taking every person as standing still
learned        the small network alone
learned_guard  the network, with the guard: a move is only taken if the rover can still brake to a stop after it without
               touching anything the cameras see
Add _manoa to a learned planner's name to use the one trained on the campus (planner_manoa.pt).
"""
import json
import os
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import env as E  # noqa: E402

FIRST = 90000
_net = {}


def brain(which=""):
    if which not in _net:
        import torch
        import net
        torch.set_num_threads(1)
        n = net.Planner()
        n.load_state_dict(torch.load(os.path.join(HERE, f"planner{which}.pt"), map_location="cpu"))
        n.eval()
        _net[which] = n
    return _net[which]


def world(source, seed):
    """None: a practice world (env makes it). manoa: a test stretch of the campus, each scenario hour in turn, at the
    crowd model's own numbers and at three times them."""
    if source != "manoa":
        return None
    import manoa as M
    return M.make(seed, "test", scenario=list(M.SCENARIOS)[seed % 4], busy=1.0 if (seed // 4) % 2 == 0 else 3.0)


def scores(e, how):
    if how == "teacher":
        return e.teacher()
    if how in ("plain", "standing"):
        return e.plain(how == "plain")
    import torch
    import net
    a, b, n = e.picture()
    with torch.no_grad():
        return -brain("_manoa" if "_manoa" in how else "")(net.unpack(torch.from_numpy(a[None]), torch.from_numpy(b[None])), torch.from_numpy(n[None]))[0].numpy()


def guarded(how):
    return how not in ("teacher",) and not how.startswith("learned") or "guard" in how


def one(job):
    seed, how, source = job
    e = E.Env(seed, world=world(source, seed))
    t0, n = time.time(), 0
    while not e.done:
        c = scores(e, how)
        o = np.argsort(c)
        e.step(int(e.safe(o) if guarded(how) else o[0]))
        n += 1
    return dict(seed=seed, how=how, source=source, scenario=getattr(e.w, "scenario", ""), busy=getattr(e.w, "busy", 1.0), near=round(float(e.near), 2), why=e.why, s=round(e.t * 0.2, 1), bumped=e.bumped, close_s=round(e.close_s, 1), ms=round(1000 * (time.time() - t0) / n, 2), m=round(e.odo, 1))


def main():
    a = sys.argv[1:]
    source = "manoa" if a and a[0] == "--manoa" else "practice"
    a = a[1:] if source == "manoa" else a
    k = int(a[0]) if a else 100
    hows = a[1:] or ["teacher", "plain", "standing", "learned", "learned_guard"]
    first = 0 if source == "manoa" else FIRST
    with ProcessPoolExecutor(2) as ex:
        res = list(ex.map(one, [(s, h, source) for h in hows for s in range(first, first + k)]))
    out = {}
    for h in hows:
        r = [q for q in res if q["how"] == h]
        c = Counter(q["why"] for q in r)
        ok = [q for q in r if q["why"] == "there"]
        out[h] = dict(worlds=len(r), arrived=c["there"], hit_person=c["hit a person"], hit_thing=c["hit a thing"], too_slow=c["too slow"], bumped_by_people=sum(q["bumped"] for q in r),
                      mean_s=round(float(np.mean([q["s"] for q in ok])), 1) if ok else None, close_s=round(float(np.mean([q["close_s"] for q in r])), 2), ms=round(float(np.mean([q["ms"] for q in r])), 2),
                      nearest_m=round(float(np.min([q["near"] for q in r])), 2))
        print(h, out[h])
    name = ("results_manoa" if source == "manoa" else "results") + ("" if k >= (40 if source == "manoa" else 60) else "_quick")
    old = json.load(open(os.path.join(HERE, name + ".json"))) if os.path.exists(os.path.join(HERE, name + ".json")) else dict(summary={}, runs=[])
    old["summary"].update(out)                                                    # planners scored before keep their numbers
    old["runs"] = [q for q in old["runs"] if q["how"] not in hows] + res
    json.dump(old, open(os.path.join(HERE, name + ".json"), "w"), indent=0)


if __name__ == "__main__":
    main()
