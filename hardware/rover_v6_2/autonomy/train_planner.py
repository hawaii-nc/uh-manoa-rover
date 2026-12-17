"""Teach the small network to plan like the teacher, from what the cameras see. Imitation, then DAgger.

    python autonomy/train_planner.py            writes planner.pt, planner.onnx and training.json here. About an hour on 3 cores of a busy Mac M3 Pro.
    python autonomy/train_planner.py --manoa    starts from planner.pt and goes on learning on stretches of the real campus
                                                (manoa.py, training places only), with people who walk (walkers.py). Writes
                                                planner_manoa.pt, planner_manoa.onnx and training_manoa.json.

DAgger (Ross, Gordon and Bagnell, 2011): copying the teacher's drives alone teaches nothing about getting out of the
student's own mistakes. So from the second round on the STUDENT drives, the teacher says what it should have done at
every step, and those steps join the lessons. Labels are soft: every first move gets a share by how close its price is to the best.
"""
import json
import os
import sys
import time

import numpy as np
import torch

HERE = os.path.dirname(os.path.abspath(__file__))
SAVE = os.path.join(os.environ.get("ROVER_V6_2_WORK", os.path.join(HERE, "..", "work")), "autonomy", "lessons")
sys.path.insert(0, HERE)
import env as E  # noqa: E402
import net  # noqa: E402
import planner as P  # noqa: E402

ROUNDS = [(0, 200, 1.0), (1, 110, 0.3), (2, 110, 0.1), (3, 110, 0.0)]           # round, worlds, how often the teacher drives
ROUNDS_MANOA = [(0, 100, 1.0), (1, 60, 0.3), (2, 60, 0.0), (3, 60, 0.0)]
KEEP_PRACTICE = 20000                                                            # practice-world steps mixed in, so it does not forget them
OLD_MANOA, MOST_MANOA = 40000, 90000                                             # on the campus: steps trained on again per round, and the most kept (memory is short here)
OLD = 60000                                                                      # steps from earlier rounds trained on again each round, picked at random
TEMP = 0.5                                                                       # s: moves within this of the best share the label


def collect(model, worlds, beta, seed0, r, manoa=False):
    A, B, N, C = [], [], [], []
    for k in range(worlds):
        if manoa:
            import manoa as M
            e = E.Env(seed0 + k, world=M.make(seed0 + k, "train"))
        else:
            e = E.Env(seed0 + k, hard=r.uniform(0.4, 1.2))
        while not e.done:
            a, b, n = e.picture()
            c = e.teacher()
            A.append(a), B.append(b), N.append(n), C.append(c.astype(np.float16))
            if model is None or r.uniform() < beta:
                act = int(np.argmin(c)) if r.uniform() > 0.15 else int(r.integers(0, P.NA - 3))         # the teacher, sometimes pushed off course
            else:
                with torch.no_grad():
                    out = model(net.unpack(torch.from_numpy(a[None]), torch.from_numpy(b[None])), torch.from_numpy(n[None]))[0].numpy()
                act = int(e.safe(np.argsort(-out))) if manoa else int(out.argmax())        # on the campus the student drives with the guard on, as it would on the rover
            e.step(act)
    return np.array(A), np.array(B), np.array(N), np.array(C)


def train(model, data, epochs, lr):
    A, B, N, C = (torch.from_numpy(x) for x in data)
    C = C.float().clamp(max=P.BAD)
    rel = C - C.min(1, keepdim=True).values
    soft = torch.softmax(-rel / TEMP, 1)
    opt = torch.optim.AdamW(model.parameters(), lr, weight_decay=1e-4)
    n = len(A)
    steps = epochs * (n // 256)
    sch = torch.optim.lr_scheduler.OneCycleLR(opt, lr, total_steps=steps)
    model.train()
    for ep in range(epochs):
        perm, tot, hit = torch.randperm(n), 0.0, 0
        for i in range(n // 256):
            j = perm[i * 256:(i + 1) * 256]
            a, b = A[j], B[j]
            if torch.rand(1) < 0.5:                                              # the world mirrored left to right is just as real
                a, b, nn_, s_, r_ = a.flip(2), b.flip(2), N[j] * torch.tensor([1, -1, 1, -1, 1, -1.0]), soft[j][:, MIRROR], rel[j][:, MIRROR]
            else:
                nn_, s_, r_ = N[j], soft[j], rel[j]
            out = model(net.unpack(a, b), nn_)
            p = torch.log_softmax(out, 1)
            loss = -(s_ * p).sum(1).mean() + 0.05 * (p.exp() * r_.clamp(max=10)).sum(1).mean()       # copy the teacher, and pay for the price of a bad pick
            opt.zero_grad()
            loss.backward()
            opt.step()
            sch.step()
            tot += float(loss.detach())
            hit += int((r_.gather(1, out.argmax(1, keepdim=True)) < 0.3).sum())
        print(f"  epoch {ep + 1}: loss {tot / (n // 256):.3f}, picks within 0.3 s of the best {hit / (n // 256 * 256):.1%}", flush=True)
    model.eval()


# a move turned left becomes the same move turned right
MIRROR = [int(np.argmin([abs(P.ACTIONS[i, 0] - P.ACTIONS[j, 0]) + abs(P.ACTIONS[i, 1] + P.ACTIONS[j, 1]) for i in range(P.NA)])) for j in range(P.NA)]


def practice_sample(r, k):
    """k steps picked at random from the practice-world lessons, read one file at a time to keep memory low."""
    files = [os.path.join(SAVE, f"round{i}.npz") for i in range(4) if os.path.exists(os.path.join(SAVE, f"round{i}.npz"))]
    parts = []
    for f in files:
        z = np.load(f)
        n = len(z["C"])
        j = np.sort(r.choice(n, min(n, k // len(files)), replace=False))
        parts.append(tuple(z[x][j] for x in "ABNC"))
    return tuple(np.concatenate([p[i] for p in parts]) for i in range(4))


def main():
    torch.set_num_threads(3)
    torch.manual_seed(0)
    manoa = "--manoa" in sys.argv
    r = np.random.default_rng(1 if manoa else 0)
    model, data, log = net.Planner(), None, []
    if manoa:
        model.load_state_dict(torch.load(os.path.join(HERE, "planner.pt"), map_location="cpu"))
        data = practice_sample(r, KEEP_PRACTICE)
    model.eval()
    seed = 0
    tag = "_manoa" if manoa else ""
    for rnd, worlds, beta in ROUNDS_MANOA if manoa else ROUNDS:
        t = time.time()
        keep = os.path.join(SAVE, f"{tag[1:]}round{rnd}.npz")
        if rnd == 0 and os.path.exists(keep):                                     # the teacher's own drives do not change: reuse them
            new = tuple(np.load(keep)[k] for k in "ABNC")
        else:
            new = collect(None if rnd == 0 else model, worlds, beta, seed, r, manoa)
            os.makedirs(SAVE, exist_ok=True)
            np.savez(keep, **dict(zip("ABNC", new)))
        seed += worlds
        print(f"round {rnd}: {len(new[0])} new steps from {worlds} worlds ({time.time() - t:.0f} s), {len(data[0]) + len(new[0]) if data else len(new[0])} in all", flush=True)
        t = time.time()
        if data is None:
            train(model, new, 3, 2e-3)
            data = new
        elif manoa and rnd == 0:
            train(model, tuple(np.concatenate([x, y]) for x, y in zip(data, new)), 2, 1e-3)
            data = tuple(np.concatenate([x, y]) for x, y in zip(data, new))
        else:
            pick = r.choice(len(data[0]), min(OLD_MANOA if manoa else OLD, len(data[0])), replace=False)
            train(model, tuple(np.concatenate([x[pick], y]) for x, y in zip(data, new)), 2, 1e-3)
            data = tuple(np.concatenate([x, y]) for x, y in zip(data, new))
        if manoa and len(data[0]) > MOST_MANOA:
            j = np.sort(r.choice(len(data[0]), MOST_MANOA, replace=False))
            data = tuple(x[j] for x in data)
        log.append(dict(round=rnd, worlds=worlds, teacher_drives=beta, steps=len(data[0]), new_steps=len(new[0]), seconds=round(time.time() - t)))
        torch.save(model.state_dict(), os.path.join(HERE, f"planner{tag}.pt"))
    a, b, n = (torch.from_numpy(x[:1]) for x in data[:3])
    torch.onnx.export(model, (net.unpack(a, b), n), os.path.join(HERE, f"planner{tag}.onnx"), input_names=["map", "numbers"], output_names=["scores"], dynamic_axes={"map": {0: "n"}, "numbers": {0: "n"}}, dynamo=False)
    json.dump(dict(rounds=log, params=sum(p.numel() for p in model.parameters()), mirror=MIRROR, practice_steps_kept=KEEP_PRACTICE if manoa else None),
              open(os.path.join(HERE, f"training{tag}.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
