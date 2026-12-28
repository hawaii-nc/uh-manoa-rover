"""A crowd that moves: Rocketbox avatars with their skeleton and a set of clips, as GLBs.

`people.py` freezes an avatar in one pose. Here it keeps a skeleton, reduced to what shows at
a crowd's distance, and carries its animations, so the page can walk, seat and talk it (and
bake it into a texture for instancing). `rocketbox_rig.py` reads the FBX files inside
Blender's Python; everything else is numpy here: the reduced skeleton, loops that do not pop,
the walk taken out of the root with its speed kept, three riding clips nothing in Rocketbox
has, and the GLB writer.

GLB frame: metres, Y up, facing +X (heading 0, east on the page), the hips over the origin,
feet on y = 0. Every joint's rest rotation is the identity, so a point given in the rest pose
follows a joint by its offset from that joint's rest position. Meshes `near` and `far` share
one skeleton, one material and one texture.
"""

from __future__ import annotations

import io
import json
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

from .people import LICENCE

# Twelve a sex would be even; the checkout holds these.
AVATARS = tuple(f"Female_Adult_{n:02d}" for n in (1, 2, 4, 6, 8, 10, 12, 14, 15, 17)) + tuple(
    f"Male_Adult_{n:02d}" for n in (1, 2, 5, 7, 9, 11, 14, 16, 18, 19, 21))

STATIC, TRAVEL = "all_animations_max_motextr_static", "all_animations_max_motextr_xy"
# name -> (kind, stem). `gait` clips travel; `stand` and `sit` stay put.
CLIPS = {
    "walk_a": ("gait", "walk_neutral_01"), "walk_b": ("gait", "walk_neutral_02"),
    "walk_c": ("gait", "walk_neutral_04"), "stroll": ("gait", "walk_stroll_01"),
    "fast": ("gait", "walk_fast_01"), "run": ("gait", "run_slow_01"),
    "stand_a": ("stand", "idle_neutral_01"), "stand_b": ("stand", "idle_neutral_02"),
    "look": ("stand", "idle_look_around_01"), "wait": ("stand", "idle_waiting_01"),
    "talk_a": ("stand", "gestic_talk_neutral_01"),
    "talk_b": ("stand", "gestic_talk_relaxed_01"),
    "listen": ("stand", "gestic_listen_neutral_01"), "laugh": ("stand", "gestic_laugh_low"),
    "text": ("stand", "cell_phone_textmessage"), "drink": ("stand", "drink_drinking"),
    "sit_a": ("sit", "sit_chair_idle_neutral_01"), "sit_b": ("sit", "sit_chair_idle_neutral_02"),
    "sit_look": ("sit", "sit_chair_idle_look_around"),
    "sit_table": ("sit", "sit_table_idle_neutral_01"),
}
# The male library has no walk_neutral_04.
MALE_STEMS = {"walk_c": "walk_neutral_03"}
# Who is dressed for a bicycle or a skateboard: trousers or shorts and flat shoes. A skirt and heels
# on a skateboard is what one remembers of a campus.
RIDERS = frozenset(f"female_adult_{n:02d}" for n in (1, 12, 14, 17)) | frozenset(
    f"male_adult_{n:02d}" for n in (1, 2, 7, 9, 11, 14, 16, 18))
MADE = ("ride", "skate", "wheel")

# Rocketbox bone (less "Bip01 ") -> joint name. Fingers, face and eyes go to their parent.
BONES = {"Pelvis": "pelvis", "Spine": "spine", "Spine1": "spine1", "Spine2": "spine2",
         "Neck": "neck", "Head": "head"}
for _s, _n in (("L", "l"), ("R", "r")):
    BONES.update({f"{_s} {b}": f"{j}_{_n}" for b, j in (
        ("Clavicle", "clavicle"), ("UpperArm", "upperarm"), ("Forearm", "forearm"),
        ("Hand", "hand"), ("Thigh", "thigh"), ("Calf", "calf"), ("Foot", "foot"),
        ("Toe0", "toe"))})
JOINTS = tuple(BONES.values())

NEAR_TRIS, FAR_TRIS = 2450, 440
TEXTURE_PX = 512
# Where each material's skin goes on the one sheet: x, y (from the top), width, height.
TILES = ((0, 0, 512, 320), (0, 320, 256, 192))
FPS = 12.0                     # keys a second
SLOW_FPS = 10.0                # standing and sitting move slowly
KEEP_S = (6.0, 8.0)           # a standing or sitting loop
BLEND_S = 1.0                  # how long a standing loop takes to close its seam
STILL_DEG = 0.5                # a track this near the rest pose is left out
HELD_DEG = 1.2                 # and one that moves less than this is held in two keys

# Turns Blender's frame (Z up, avatar facing -Y) into the GLB's (Y up, facing +X).
TO_GLB = np.array([[0.0, -1.0, 0.0], [0.0, 0.0, 1.0], [-1.0, 0.0, 0.0]])


def sex_of(avatar: str) -> str:
    return "m" if avatar.lower().startswith("male") else "f"


def clip_file(sex: str, name: str) -> tuple[str, str]:
    """(folder, file name) of one clip for one sex."""
    kind, stem = CLIPS[name]
    if sex == "m":
        stem = MALE_STEMS.get(name, stem)
    return TRAVEL if kind == "gait" else STATIC, f"{sex}_{stem}.max.fbx"


# --- rotations ----------------------------------------------------------------------------

def rot(axis: str, degrees: float) -> np.ndarray:
    a = np.radians(degrees)
    c, s = np.cos(a), np.sin(a)
    i, j = {"x": (1, 2), "y": (2, 0), "z": (0, 1)}[axis]
    m = np.eye(3)
    m[i, i] = m[j, j] = c
    m[j, i], m[i, j] = s, -s
    return m


def to_quat(m: np.ndarray) -> np.ndarray:
    """(..., 3, 3) rotations -> (..., 4) quaternions, x y z w."""
    m = np.asarray(m, float)
    d = [m[..., 0, 0], m[..., 1, 1], m[..., 2, 2]]
    q = np.stack([1 + d[0] - d[1] - d[2], 1 - d[0] + d[1] - d[2], 1 - d[0] - d[1] + d[2],
                  1 + d[0] + d[1] + d[2]], -1)
    big = np.argmax(q, -1)
    a, b, c = (m[..., 2, 1] - m[..., 1, 2]), (m[..., 0, 2] - m[..., 2, 0]), \
        (m[..., 1, 0] - m[..., 0, 1])
    e, f, g = (m[..., 0, 1] + m[..., 1, 0]), (m[..., 0, 2] + m[..., 2, 0]), \
        (m[..., 1, 2] + m[..., 2, 1])
    rows = np.stack([np.stack([q[..., 0], e, f, a], -1), np.stack([e, q[..., 1], g, b], -1),
                     np.stack([f, g, q[..., 2], c], -1), np.stack([a, b, c, q[..., 3]], -1)],
                    -2)
    out = np.take_along_axis(rows, big[..., None, None], -2)[..., 0, :]
    return out / np.linalg.norm(out, axis=-1, keepdims=True)


def qmul(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    av, aw, bv, bw = a[..., :3], a[..., 3:], b[..., :3], b[..., 3:]
    return np.concatenate([aw * bv + bw * av + np.cross(av, bv),
                           aw * bw - np.sum(av * bv, -1, keepdims=True)], -1)


def slerp(a: np.ndarray, b: np.ndarray, t) -> np.ndarray:
    t = np.asarray(t, float)[..., None]
    dot = np.sum(a * b, -1, keepdims=True)
    b = np.where(dot < 0, -b, b)
    ang = np.arccos(np.clip(np.abs(dot), 0, 1))
    s = np.sin(ang)
    near = s < 1e-5
    s = np.where(near, 1.0, s)
    out = np.where(near, a + (b - a) * t,
                   (np.sin((1 - t) * ang) * a + np.sin(t * ang) * b) / s)
    return out / np.linalg.norm(out, axis=-1, keepdims=True)


def angle_deg(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """The angle between two sets of quaternions, degrees."""
    return np.degrees(2 * np.arccos(np.clip(np.abs(np.sum(a * b, -1)), 0, 1)))


# --- loops --------------------------------------------------------------------------------

def seam_errors(quats: np.ndarray, period: int) -> np.ndarray:
    """For every start a, how far frame a+period is from frame a: the mean joint angle in
    degrees, of the pose and of the step that follows it (the same pose going the other way
    is not the same moment of a stride)."""
    n = len(quats)
    pose = angle_deg(quats[:n - period], quats[period:]).mean(-1)
    step = pose.copy()
    step[:-1] = pose[1:]
    return (pose + step) / 2


def find_cycle(quats: np.ndarray, min_period: int, max_period: int) -> tuple[int, int, float]:
    """(start, period, error) of the longest whole number of gait cycles that closes."""
    top = min(max_period, len(quats) - 1)
    low = min(min_period, top)
    best = [seam_errors(quats, p) for p in range(low, top + 1)]
    err = np.array([e.min() for e in best])
    dips = [i for i in range(len(err))
            if (i == 0 or err[i] <= err[i - 1]) and (i == len(err) - 1 or err[i] <= err[i + 1])]
    floor = min(err[i] for i in dips)
    i = max(i for i in dips if err[i] <= max(1.5 * floor, floor + 1.0))
    return int(np.argmin(best[i])), low + i, float(err[i])


def pick_segment(quats: np.ndarray, fps: float, activity: np.ndarray | None = None,
                 keep_s: tuple = KEEP_S) -> tuple[int, int, float]:
    """(start, period, error) of a standing or sitting loop: the whole clip if it is short,
    else the stretch whose ends match best. With `activity` (one number a frame), only the
    stretches that hold nearly the most of it, so a sip or a phone stays in."""
    n = len(quats)
    if (n - 1) / fps <= keep_s[1]:
        return 0, n - 1, float(seam_errors(quats, n - 1)[0])
    found = []
    for period in range(int(keep_s[0] * fps), min(int(keep_s[1] * fps), n - 1) + 1, 5):
        errors = seam_errors(quats, period)
        for a in range(0, len(errors), 5):
            much = 0.0 if activity is None else float(activity[a:a + period].mean())
            found.append((float(errors[a]), a, period, much))
    most = max(f[3] for f in found)
    least = min(f[3] for f in found)
    good = [f for f in found if f[3] >= most - 0.15 * (most - least)]
    err, a, period, _ = min(good)
    return a, period, err


def close_loop(quats: np.ndarray, pos: np.ndarray, blend: int) -> tuple:
    """Spread what is left between the last frame and the first over the last `blend` frames,
    so the last is exactly the first."""
    n = len(quats)
    blend = min(max(blend, 1), n - 1)
    w = np.clip((np.arange(n) - (n - 1 - blend)) / blend, 0, 1)
    w = w * w * (3 - 2 * w) if blend < n - 1 else w
    conj = quats[-1] * np.array([-1.0, -1.0, -1.0, 1.0])
    fix = qmul(quats[0], conj)
    one = np.broadcast_to(np.array([0.0, 0.0, 0.0, 1.0]), fix.shape)
    out = qmul(slerp(one[None], fix[None], w[:, None]), quats)
    out[-1] = quats[0]
    return out, pos + w[:, None] * (pos[0] - pos[-1])


def remove_travel(pos: np.ndarray, seconds: float) -> tuple[np.ndarray, float]:
    """Take the straight-line travel (x and z; y is up) out of a root's path, keeping its sway
    and bob. Returns the path on the spot and the speed it travelled at."""
    move = pos[-1] - pos[0]
    move[1] = 0.0
    out = pos - np.linspace(0, 1, len(pos))[:, None] * move
    return out, float(np.hypot(move[0], move[2]) / seconds)


def resample(quats: np.ndarray, pos: np.ndarray, seconds: float, fps: float = FPS) -> tuple:
    """Evenly spaced keys over `seconds`, the first and last on the clip's own ends."""
    n = max(2, round(seconds * fps))
    at = np.linspace(0, len(quats) - 1, n + 1)
    i = np.minimum(at.astype(int), len(quats) - 2)
    f = at - i
    q = slerp(quats[i], quats[i + 1], f[:, None])
    p = pos[i] + (pos[i + 1] - pos[i]) * f[:, None]
    return np.linspace(0, seconds, n + 1), q, p


# --- the skeleton -------------------------------------------------------------------------

def reduce_weights(weights: np.ndarray, names: list, parents: list, kept: list,
                   most: int = 4) -> tuple[np.ndarray, np.ndarray]:
    """(V, bones) weights -> the `most` kept joints of each vertex and their shares. A dropped
    bone's weight goes to its nearest kept parent. `kept` gives the joint order."""
    to = []
    for i in range(len(names)):
        j = i
        while names[j] not in kept and parents[j] >= 0:
            j = parents[j]
        to.append(kept.index(names[j]) if names[j] in kept else 0)
    merged = np.zeros((len(weights), len(kept)))
    for i, j in enumerate(to):
        merged[:, j] += weights[:, i]
    merged[merged.sum(1) == 0, 0] = 1.0
    joints = np.argsort(-merged, axis=1, kind="stable")[:, :most]
    share = np.take_along_axis(merged, joints, 1)
    share /= share.sum(1, keepdims=True)
    joints[share == 0] = 0
    return joints, share


class Skeleton:
    """The kept joints in the GLB frame: rest positions and parents (a parent comes first)."""

    def __init__(self, heads: np.ndarray, parents: list, names: tuple = JOINTS):
        self.heads = np.asarray(heads, float)
        self.parents = list(parents)
        self.names = tuple(names)
        self.index = {n: i for i, n in enumerate(self.names)}
        self.order = []
        while len(self.order) < len(self.names):
            self.order += [i for i, p in enumerate(self.parents)
                           if i not in self.order and (p < 0 or p in self.order)]

    def under(self, name: str) -> list:
        """A joint and everything that hangs from it."""
        found = {self.index[name]}
        for i in self.order:
            if self.parents[i] in found:
                found.add(i)
        return sorted(found)

    def places(self, turns: np.ndarray, root: np.ndarray) -> np.ndarray:
        """Joint positions, given each joint's world turn (..., J, 3, 3) and the root's place."""
        out = np.zeros(turns.shape[:-1])
        for i in self.order:
            p = self.parents[i]
            if p < 0:
                out[..., i, :] = root
            else:
                out[..., i, :] = out[..., p, :] + turns[..., p, :, :] @ (self.heads[i]
                                                                         - self.heads[p])
        return out

    def local(self, turns: np.ndarray) -> np.ndarray:
        """World turns (F, J, 3, 3) -> each joint's turn against its parent, as quaternions."""
        out = turns.copy()
        for i, p in enumerate(self.parents):
            if p >= 0:
                out[:, i] = np.swapaxes(turns[:, p], -1, -2) @ turns[:, i]
        q = to_quat(out)
        # One sign along a track, or an interpolation takes the long way round.
        for f in range(1, len(q)):
            q[f] *= np.where(np.sum(q[f] * q[f - 1], -1, keepdims=True) < 0, -1.0, 1.0)
        return q

    def world(self, local: np.ndarray) -> np.ndarray:
        """The reverse of `local`: quaternions against the parent -> world turns."""
        x, y, z, w = np.moveaxis(local, -1, 0)
        m = np.stack([1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w),
                      2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w),
                      2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
                     -1).reshape(local.shape[:-1] + (3, 3))
        for i in self.order:
            p = self.parents[i]
            if p >= 0:
                m[..., i, :, :] = m[..., p, :, :] @ m[..., i, :, :]
        return m


def lowest(skel: Skeleton, turns: np.ndarray, root: np.ndarray, verts: np.ndarray,
           joints: np.ndarray, share: np.ndarray) -> np.ndarray:
    """The height of the lowest skin in each frame."""
    low = verts[:, 1] < 0.25                                   # only feet can be lowest
    v, j, w = verts[low], joints[low], share[low]
    at = skel.places(turns, root)
    y = np.zeros((len(turns), len(v)))
    for k in range(j.shape[1]):
        rel = v - skel.heads[j[:, k]]
        moved = np.einsum("fvab,vb->fva", turns[:, j[:, k]], rel) + at[:, j[:, k]]
        y += w[:, k] * moved[..., 1]
    return y.min(1)


# --- clips from Rocketbox -----------------------------------------------------------------

def make_clip(kind: str, name: str, anim: dict, avatar: dict) -> dict:
    """One animation put on one avatar: keys (t, local quaternions, root path) and its facts."""
    skel, rest = avatar["skel"], avatar["rest"]
    bones = [str(b) for b in anim["names"]]
    fps = float(anim["fps"])
    pick = [bones.index("Bip01 " + b) for b in BONES]
    # The bone's world turn less the avatar's own rest turn: what COPY_ROTATION did in
    # rocketbox_pose.py, as a change from the A-pose.
    source = anim["rot"][:, pick].astype(float)
    turns = TO_GLB @ (source @ np.swapaxes(rest, -1, -2)) @ TO_GLB.T
    u, _, vt = np.linalg.svd(turns)
    turns = u @ vt
    root = anim["pos"] @ TO_GLB.T * (avatar["leg"] / float(anim["leg"]))

    at = skel.places(turns, np.zeros(3))
    if kind == "gait":
        ahead = root[-1] - root[0]
    else:
        side = (at[:, skel.index["thigh_l"]] - at[:, skel.index["thigh_r"]]).mean(0)
        ahead = np.cross(side, [0.0, 1.0, 0.0])
    yaw = rot("y", np.degrees(np.arctan2(ahead[2], ahead[0])))
    turns, root, at = yaw @ turns, root @ yaw.T, at @ yaw.T

    local = skel.local(turns)
    if kind == "gait":
        start, period, error = find_cycle(local, int((0.4 if name == "run" else 0.6) * fps),
                                          len(local) - 1)
    else:
        hands = at[:, [skel.index["hand_l"], skel.index["hand_r"]], 1].max(1)
        busy = None
        if name in ("text", "drink"):
            busy = hands
        elif name in ("talk_a", "talk_b", "laugh"):
            busy = np.zeros(len(local))
            busy[1:] = angle_deg(local[1:], local[:-1]).mean(-1)
        start, period, error = pick_segment(local, fps, busy)
    local = local[start:start + period + 1]
    root = root[start:start + period + 1]
    seconds = period / fps
    speed = 0.0
    if kind == "gait":
        root, speed = remove_travel(root, seconds)
        local, root = close_loop(local, root, len(local) - 1)
    else:
        local, root = close_loop(local, root, int(BLEND_S * fps))
    root = root - np.array([root[:, 0].mean(), 0.0, root[:, 2].mean()])

    # One height for the whole clip, so the bob stays: the feet as they usually are.
    low = lowest(skel, skel.world(local), root, *avatar["skin"])
    root[:, 1] -= np.percentile(low, 25 if kind == "gait" else 50)
    t, q, p = resample(local, root, seconds, FPS if kind == "gait" else SLOW_FPS)
    return {"t": t, "q": q, "p": p, "seconds": seconds, "m_per_s": speed,
            "hip_m": float(p[:, 1].mean()), "loop_error": error}


# --- clips made here ----------------------------------------------------------------------

def two_bone(start: np.ndarray, target: np.ndarray, a: float, b: float,
             pole: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(middle joint, end joint) of a limb of lengths a and b from `start` to `target`,
    bent towards `pole`. Out of reach, it points at the target."""
    d = target - start
    far = float(np.linalg.norm(d))
    d = d / far
    far = min(max(far, abs(a - b) + 1e-4), a + b - 1e-4)
    along = (a * a - b * b + far * far) / (2 * far)
    side = pole - d * np.dot(pole, d)
    side = side / np.linalg.norm(side)
    mid = start + d * along + side * np.sqrt(max(a * a - along * along, 0.0))
    return mid, start + d * far


def aim(rest_dir: np.ndarray, rest_pole: np.ndarray, new_dir: np.ndarray,
        new_pole: np.ndarray) -> np.ndarray:
    """The turn that takes a bone's rest direction and bend side to new ones."""
    def frame(d, p):
        d = d / np.linalg.norm(d)
        p = p - d * np.dot(p, d)
        p = p / np.linalg.norm(p)
        return np.column_stack([d, p, np.cross(d, p)])
    return frame(new_dir, new_pole) @ frame(rest_dir, rest_pole).T


def reach(skel: Skeleton, turns: np.ndarray, root: np.ndarray, limb: tuple,
          target: np.ndarray, pole, rest_pole, twist: float = 0.0) -> None:
    """Turn the upper and lower joints of `limb` (upper, lower, end) so the end joint is at
    `target`; the end joint follows the lower bone, rolled `twist` degrees about it."""
    i, j, k = (skel.index[n] for n in limb)
    head = skel.heads
    start = skel.places(turns, root)[i]
    mid, end = two_bone(start, target, np.linalg.norm(head[j] - head[i]),
                        np.linalg.norm(head[k] - head[j]), np.asarray(pole, float))
    rest_pole = np.asarray(rest_pole, float)
    turns[i] = aim(head[j] - head[i], rest_pole, mid - start, np.asarray(pole, float))
    turns[j] = aim(head[k] - head[j], rest_pole, end - mid, np.asarray(pole, float))
    axis = (end - mid) / np.linalg.norm(end - mid)
    skew = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
    a = np.radians(twist)
    roll = np.eye(3) + np.sin(a) * skew + (1 - np.cos(a)) * skew @ skew
    for n in skel.under(limb[2]):
        turns[n] = roll @ turns[j]


def lean(skel: Skeleton, turns: np.ndarray, degrees: float) -> np.ndarray:
    """The pose with everything from the spine up tipped forward; the head stays nearly level."""
    out = turns.copy()
    out[skel.under("spine")] = rot("z", -degrees) @ out[skel.under("spine")]
    out[skel.under("neck")] = rot("z", 0.7 * degrees) @ out[skel.under("neck")]
    return out


# Where `agents.add_bicycle`, `add_skateboarder` and `add_wheelchair` put things, as
# (forward, up) in the vehicle's frame and metres to a side.
BRACKET, CRANK_M, PEDAL_SIDE = (-0.05, 0.27), 0.17, 0.10
SADDLE_TOP = (-0.23, 0.93)
BAR, BAR_SIDE = (0.45, 1.0), 0.20
DECK_TOP = 0.095
CHAIR_SEAT, FOOTPLATE, PLATE_SIDE = (-0.02, 0.52), (0.40, 0.155), 0.13
RIM_HUB, RIM_M, RIM_SIDE = (-0.10, 0.30), 0.25, 0.32
# Named guesses: how far the hip joint sits above what is sat on, the ankle behind the ball of
# the foot, the wrist short of what the hand holds.
HIP_OVER_SEAT, BALL_AHEAD, GRIP = 0.09, 0.08, 0.06


def make_made(name: str, base: np.ndarray, avatar: dict) -> dict:
    """`ride`, `skate` or `wheel`, built from one frame of sit_a or stand_a (`base`, world
    turns) by placing the hands and feet."""
    skel = avatar["skel"]
    ankle = float(np.mean([skel.heads[skel.index[f"foot_{s}"], 1] for s in "lr"]))
    seconds = {"ride": 1.0, "skate": 4.0, "wheel": 1.6}[name]
    n = round(seconds * FPS)
    sides = (("l", -1.0), ("r", 1.0))                        # the avatar's left is -z
    fwd, back = (1.0, 0.0, 0.0), (-1.0, 0.0, 0.0)
    arm = sum(np.linalg.norm(skel.heads[skel.index[b]] - skel.heads[skel.index[a]])
              for a, b in (("upperarm_l", "forearm_l"), ("forearm_l", "hand_l")))
    grip_at = np.array([BAR[0] - GRIP, BAR[1] + 0.03, 0.0])
    ride_lean, ride_root = 0.0, np.array([SADDLE_TOP[0] + 0.02, SADDLE_TOP[1] + HIP_OVER_SEAT,
                                          0.0])
    if name == "ride":
        # Lean until the arms reach the bar with a little left in the elbow.
        for ride_lean in range(10, 66, 2):
            at = skel.places(lean(skel, base, ride_lean), ride_root)
            shoulder = at[skel.index["upperarm_r"]]
            if np.linalg.norm(grip_at + (0, 0, BAR_SIDE) - shoulder) < 0.95 * arm:
                break
    turns_out, roots = [], []
    for k in range(n + 1):
        phase = (k % n) / n
        wave = np.sin(2 * np.pi * phase)
        if name == "ride":
            root = ride_root
            turns = lean(skel, base, ride_lean)
            for s, z in sides:
                # Forward pedalling turns clockwise seen from the right; left starts low.
                a = -np.pi / 2 - 2 * np.pi * phase + (0.0 if s == "l" else np.pi)
                pedal = np.array([BRACKET[0] + CRANK_M * np.cos(a),
                                  BRACKET[1] + CRANK_M * np.sin(a), z * PEDAL_SIDE])
                reach(skel, turns, root, (f"thigh_{s}", f"calf_{s}", f"foot_{s}"),
                      pedal + (-BALL_AHEAD, ankle, 0.0), fwd, fwd)
                reach(skel, turns, root, (f"upperarm_{s}", f"forearm_{s}", f"hand_{s}"),
                      grip_at + (0, 0, z * BAR_SIDE), (-0.6, -0.5, z * 0.6), back, -z * 60)
                turns[skel.under(f"foot_{s}")] = np.eye(3)
        elif name == "skate":
            side_on = rot("y", 90)                           # facing -z, right foot leading
            turns = side_on @ base
            drop = 0.09 + 0.012 * np.sin(4 * np.pi * phase)
            root = np.array([0.0, skel.heads[0, 1] + DECK_TOP - drop, -0.015 * wave])
            turns = turns.copy()
            turns[skel.under("spine")] = rot("x", -8 - 1.5 * wave) @ turns[skel.under("spine")]
            for s, z in sides:
                foot = np.array([z * 0.21, DECK_TOP + ankle, 0.02])
                reach(skel, turns, root, (f"thigh_{s}", f"calf_{s}", f"foot_{s}"), foot,
                      (z * 0.25, 0.0, -1.0), side_on @ fwd)
                turns[skel.under(f"foot_{s}")] = side_on
                arm_joints = skel.under(f"upperarm_{s}")     # held a little out, for balance
                turns[arm_joints] = rot("z", z * (18 + 5 * wave * z)) @ turns[arm_joints]
            turns[skel.under("neck")] = rot("y", -35) @ turns[skel.under("neck")]
            turns[skel.under("head")] = rot("y", -35) @ turns[skel.under("head")]
        else:
            push = 0.55                                      # share of the loop on the rim
            if phase < push:
                u = phase / push
                a, lift = np.radians(115 - 60 * u), 0.0
            else:
                u = (phase - push) / (1 - push)
                a, lift = np.radians(55 + 60 * u), 0.07 * np.sin(np.pi * u)
            tip = 8 + 12 * np.sin(np.pi * min(phase / push, 1.0)) ** 2
            root = np.array([CHAIR_SEAT[0], CHAIR_SEAT[1] + HIP_OVER_SEAT, 0.0])
            turns = lean(skel, base, tip)
            hand = np.array([RIM_HUB[0] + RIM_M * np.cos(a),
                             RIM_HUB[1] + RIM_M * np.sin(a) + lift + GRIP, 0.0])
            for s, z in sides:
                reach(skel, turns, root, (f"thigh_{s}", f"calf_{s}", f"foot_{s}"),
                      np.array([FOOTPLATE[0] - BALL_AHEAD, FOOTPLATE[1] + ankle,
                                z * PLATE_SIDE]), (0.3, 1.0, 0.0), fwd)
                reach(skel, turns, root, (f"upperarm_{s}", f"forearm_{s}", f"hand_{s}"),
                      hand + (0, 0, z * RIM_SIDE), (-1.0, 0.0, z * 0.5), back)
                turns[skel.under(f"foot_{s}")] = np.eye(3)
        turns_out.append(turns)
        roots.append(root)
    q = skel.local(np.array(turns_out))
    p = np.array(roots)
    q[-1] = q[0]
    return {"t": np.linspace(0, seconds, n + 1), "q": q, "p": p, "seconds": seconds,
            "m_per_s": 0.0, "hip_m": float(p[:, 1].mean()), "loop_error": 0.0}


# --- the avatar ---------------------------------------------------------------------------

def sheet_uv(uv: np.ndarray, mat: np.ndarray) -> np.ndarray:
    """Blender's per-material UVs (origin bottom left) -> places on the one sheet, as glTF
    counts them (origin top left)."""
    out = np.zeros_like(uv)
    for m, (x, y, w, h) in enumerate(TILES):
        here = mat == m
        u = np.clip(uv[here], 0.0, 1.0)
        out[here, :, 0] = (x + 1 + u[..., 0] * (w - 2)) / TEXTURE_PX
        out[here, :, 1] = (y + 1 + (1 - u[..., 1]) * (h - 2)) / TEXTURE_PX
    return out


def split_vertices(tris: np.ndarray, uv: np.ndarray) -> tuple:
    """One vertex for each (position, UV) pair: (source index, uv, new triangles)."""
    keys = np.column_stack([tris.reshape(-1), np.round(uv.reshape(-1, 2) * 8192)])
    _, first, inverse = np.unique(keys, axis=0, return_index=True, return_inverse=True)
    return tris.reshape(-1)[first], uv.reshape(-1, 2)[first], inverse.reshape(-1, 3)


def read_avatar(mesh: dict) -> dict:
    """What `rocketbox_rig.py mesh` wrote -> the reduced skeleton and the two meshes."""
    names = [str(n) for n in mesh["names"]]
    parents = [int(p) for p in mesh["parents"]]
    full = ["Bip01 " + b for b in BONES]
    pick = [names.index(b) for b in full]
    kept_parents = []
    for i in pick:
        p = parents[i]
        while p >= 0 and names[p] not in full:
            p = parents[p]
        kept_parents.append(full.index(names[p]) if p >= 0 else -1)
    heads = mesh["heads"][pick] @ TO_GLB.T
    levels = {}
    for level in ("near", "far"):
        verts = mesh[f"{level}/verts"] @ TO_GLB.T
        joints, share = reduce_weights(mesh[f"{level}/weights"], names, parents, full)
        levels[level] = {"verts": verts, "normals": mesh[f"{level}/normals"] @ TO_GLB.T,
                         "joints": joints, "share": share, "tris": mesh[f"{level}/tris"],
                         "uv": sheet_uv(mesh[f"{level}/uv"], mesh[f"{level}/mat"])}
    # Feet on the ground and the hips over the origin, in the rest pose too.
    move = np.array([-heads[0, 0], -levels["near"]["verts"][:, 1].min(), -heads[0, 2]])
    heads = heads + move
    for lv in levels.values():
        lv["verts"] = lv["verts"] + move
    skel = Skeleton(heads, kept_parents)
    leg = sum(np.linalg.norm(heads[skel.index[a]] - heads[skel.index[b]])
              for a, b in (("thigh_l", "calf_l"), ("calf_l", "foot_l")))
    near = levels["near"]
    return {"skel": skel, "levels": levels, "leg": leg, "rest": mesh["rest"][pick],
            "skin": (near["verts"], near["joints"], near["share"]),
            "textures": [str(t) for t in mesh["textures"]]}


def carry_points(avatar: dict) -> dict:
    """Where a backpack and something held go, in the rest pose, in the GLB's frame."""
    skel, near = avatar["skel"], avatar["levels"]["near"]
    v = near["verts"]
    spine = skel.heads[skel.index["spine2"]]
    band = v[(np.abs(v[:, 1] - spine[1]) < 0.08) & (np.abs(v[:, 2] - spine[2]) < 0.1)]
    radius = float(spine[0] - band[:, 0].min()) if len(band) else 0.12
    out = {"back": {"joint": "spine2", "pos": [round(float(x), 3) for x in spine],
                    "radius": round(radius, 3)}}
    lead = near["joints"][:, 0]
    for s in "lr":
        own = v[lead == skel.index[f"hand_{s}"]]
        at = own.mean(0) if len(own) else skel.heads[skel.index[f"hand_{s}"]]
        out[f"hand_{s}"] = {"joint": f"hand_{s}", "pos": [round(float(x), 3) for x in at]}
    return out


def atlas(textures: list) -> bytes:
    """Body and head skins on one 512 px JPEG."""
    from PIL import Image

    sheet = Image.new("RGB", (TEXTURE_PX, TEXTURE_PX), (90, 80, 75))
    for path, (x, y, w, h) in zip(textures, TILES, strict=False):
        with Image.open(path) as img:
            sheet.paste(img.convert("RGB").resize((w, h), Image.LANCZOS), (x, y))
    out = io.BytesIO()
    sheet.save(out, "JPEG", quality=85, optimize=True)
    return out.getvalue()


# --- the GLB ------------------------------------------------------------------------------

_TYPES = {np.float32: 5126, np.uint16: 5123, np.uint8: 5121, np.int16: 5122}
_SHAPES = {1: "SCALAR", 2: "VEC2", 3: "VEC3", 4: "VEC4", 16: "MAT4"}


def write_glb(path: Path, name: str, skel: Skeleton, levels: dict, clips: dict,
              jpeg: bytes) -> None:
    blob = bytearray()
    views, accessors = [], []

    def view(data: bytes, target: int | None = None) -> int:
        blob.extend(b"\0" * (-len(blob) % 4))
        v = {"buffer": 0, "byteOffset": len(blob), "byteLength": len(data)}
        if target:
            v["target"] = target
        blob.extend(data)
        views.append(v)
        return len(views) - 1

    # All the keys share one view, and a track that repeats another shares its accessor:
    # with some 450 tracks the JSON would otherwise outweigh the meshes.
    keys_blob, keys_seen = bytearray(), {}

    def accessor(a: np.ndarray, normalized=False, bounds=False, target=None,
                 keys=False) -> int:
        a = np.ascontiguousarray(a)
        width = 1 if a.ndim == 1 else a.shape[1]
        data = a.tobytes()
        item = {"componentType": _TYPES[a.dtype.type], "count": len(a), "type": _SHAPES[width]}
        if keys:
            if (data, width) in keys_seen:
                return keys_seen[data, width]
            keys_seen[data, width] = len(accessors)
            item = {"bufferView": -1, "byteOffset": len(keys_blob), **item}
            keys_blob.extend(data + b"\0" * (-len(data) % 4))
        else:
            item = {"bufferView": view(data, target), **item}
        if normalized:
            item["normalized"] = True
        if bounds:
            flat = a.reshape(len(a), -1)
            item["min"], item["max"] = flat.min(0).tolist(), flat.max(0).tolist()
        accessors.append(item)
        return len(accessors) - 1

    nodes = []
    for i, joint in enumerate(skel.names):
        p = skel.parents[i]
        at = skel.heads[i] - (skel.heads[p] if p >= 0 else 0)
        node = {"name": joint, "translation": [round(float(x), 5) for x in at]}
        children = [c for c, q in enumerate(skel.parents) if q == i]
        if children:
            node["children"] = children
        nodes.append(node)

    bind = np.tile(np.eye(4, dtype=np.float32), (len(skel.names), 1, 1))
    bind[:, 3, :3] = -skel.heads                  # column-major: translation is the last row
    skin = {"joints": list(range(len(skel.names))), "skeleton": skel.parents.index(-1),
            "inverseBindMatrices": accessor(bind.reshape(-1, 16))}

    meshes = []
    for level, m in levels.items():
        source, uv, tris = split_vertices(m["tris"], m["uv"])
        share = np.round(m["share"][source] * 255).astype(np.int32)
        share[:, 0] += 255 - share.sum(1)         # the shares must still add to one
        attributes = {
            "POSITION": accessor(m["verts"][source].astype(np.float32), bounds=True,
                                 target=34962),
            "NORMAL": accessor(m["normals"][source].astype(np.float32), target=34962),
            "TEXCOORD_0": accessor(uv.astype(np.float32), target=34962),
            "JOINTS_0": accessor(m["joints"][source].astype(np.uint8), target=34962),
            "WEIGHTS_0": accessor(share.astype(np.uint8), normalized=True, target=34962),
        }
        meshes.append({"name": level, "primitives": [{
            "attributes": attributes, "material": 0,
            "indices": accessor(tris.reshape(-1).astype(np.uint16), target=34963)}]})
        nodes.append({"name": level, "mesh": len(meshes) - 1, "skin": 0})

    animations = []
    for clip, c in clips.items():
        samplers, channels = [], []
        times = {}

        def time_of(t, times=times):
            if len(t) not in times:
                times[len(t)] = accessor(t.astype(np.float32), bounds=True, keys=True)
            return times[len(t)]

        def track(node, path_, t, values, normalized=False, samplers=samplers,
                  channels=channels, time_of=time_of):
            samplers.append({"input": time_of(t),       # linear is the default
                             "output": accessor(values, normalized=normalized, keys=True)})
            channels.append({"sampler": len(samplers) - 1,
                             "target": {"node": node, "path": path_}})

        t, q = c["t"], c["q"]
        for i in range(len(skel.names)):
            keys = q[:, i]
            if angle_deg(keys, np.array([0.0, 0.0, 0.0, 1.0])).max() < STILL_DEG:
                continue
            at = t
            held = HELD_DEG if CLIPS.get(clip, ("",))[0] in ("stand", "sit") else STILL_DEG
            if angle_deg(keys, keys[0]).max() < held:
                keys, at = keys[[0, 0]], t[[0, -1]]
            track(i, "rotation", at, np.round(keys * 32767).astype(np.int16), True)
        root = skel.parents.index(-1)
        track(root, "translation", t, c["p"].astype(np.float32))
        animations.append({"name": clip, "samplers": samplers, "channels": channels})

    shared = view(bytes(keys_blob))
    for item in accessors:
        if item["bufferView"] == -1:
            item["bufferView"] = shared
    image = view(jpeg)
    roots = [i for i, p in enumerate(skel.parents) if p < 0]
    roots += list(range(len(skel.names), len(nodes)))
    doc = {
        "asset": {"version": "2.0", "generator": "campus_rover.rigs",
                  "copyright": "Microsoft Rocketbox, MIT licence"},
        "scene": 0, "scenes": [{"nodes": roots}], "nodes": nodes, "meshes": meshes,
        "skins": [skin], "animations": animations,
        "materials": [{"name": name, "pbrMetallicRoughness": {
            "baseColorTexture": {"index": 0}, "metallicFactor": 0.0, "roughnessFactor": 0.85}}],
        "textures": [{"source": 0, "sampler": 0}],
        "samplers": [{"magFilter": 9729, "minFilter": 9987}],
        "images": [{"bufferView": image, "mimeType": "image/jpeg"}],
        "accessors": accessors, "bufferViews": views,
        "buffers": [{"byteLength": len(blob) + (-len(blob) % 4)}],
    }
    text = json.dumps(doc, separators=(",", ":")).encode()
    text += b" " * (-len(text) % 4)
    blob.extend(b"\0" * (-len(blob) % 4))
    with open(path, "wb") as f:
        f.write(struct.pack("<III", 0x46546C67, 2, 28 + len(text) + len(blob)))
        f.write(struct.pack("<II", len(text), 0x4E4F534A) + text)
        f.write(struct.pack("<II", len(blob), 0x004E4942) + bytes(blob))


def build_avatar(avatar: str, mesh: dict, anims: dict, folder: Path) -> dict:
    """One GLB from the arrays Blender wrote. Returns the manifest's entry for it, with every
    clip's facts. `anims` maps a clip name to its arrays."""
    av = read_avatar(mesh)
    skel = av["skel"]
    clips = {name: make_clip(CLIPS[name][0], name, anims[name], av) for name in CLIPS}
    for name, base in (("ride", "sit_a"), ("skate", "stand_a"), ("wheel", "sit_a")):
        clips[name] = make_made(name, skel.world(clips[base]["q"][0]), av)
    low = avatar.lower()
    path = Path(folder) / f"person_{low}.glb"
    write_glb(path, f"person_{low}", skel, av["levels"], clips, atlas(av["textures"]))
    near, far = av["levels"]["near"], av["levels"]["far"]
    facts = {name: {k: round(c[k], 3) for k in ("seconds", "m_per_s", "hip_m", "loop_error")}
             for name, c in clips.items()}
    return {"file": path.name, "height_m": round(float(np.ptp(near["verts"][:, 1])), 3),
            "triangles": len(near["tris"]), "far_triangles": len(far["tris"]),
            "sex": sex_of(avatar), "bytes": path.stat().st_size, **carry_points(av),
            "clips": facts}


# --- the manifest -------------------------------------------------------------------------

def _differs(a: float, b: float) -> bool:
    return abs(a - b) > 0.02 * max(abs(a), abs(b), 1e-9)


def manifest(avatars: dict) -> dict:
    """`rigs.json` from every avatar's entry with all its clip facts. A clip's facts at the
    top are the middle of the avatars'; an avatar keeps its own only where they differ by
    more than 2 %."""
    clips = {}
    for name in (*CLIPS, *MADE):
        have = [a["clips"][name] for a in avatars.values() if name in a["clips"]]
        if not have:
            continue
        clips[name] = {k: round(float(np.median([h[k] for h in have])), 3)
                       for k in ("seconds", "m_per_s", "hip_m")}
        clips[name]["loop_error"] = max(h["loop_error"] for h in have)
        if name in MADE:
            clips[name]["made"] = True
    out = {}
    for who, entry in avatars.items():
        own = {}
        for name, facts in entry["clips"].items():
            diff = {k: facts[k] for k in ("seconds", "m_per_s", "hip_m")
                    if _differs(facts[k], clips[name][k])}
            if diff:
                own[name] = diff
        out[who] = {**{k: v for k, v in entry.items() if k != "clips"}, "clips": own}
    return {**LICENCE, "frame": "metres, y up, facing +x, feet at y=0; joints' rest turns are "
            "the identity", "joints": list(JOINTS), "meshes": ["near", "far"],
            "loop_error_unit": "mean joint angle at the seam before it was closed, degrees",
            "clips": clips, "avatars": out}


def clip_info(data: dict, avatar: str, clip: str) -> dict:
    """One clip's facts for one avatar."""
    return {**data["clips"][clip], **data["avatars"][avatar].get("clips", {}).get(clip, {})}


def expand(data: dict) -> dict:
    """A manifest back into entries that carry every clip's facts, to add to."""
    return {who: {**entry, "clips": {c: clip_info(data, who, c) for c in data["clips"]}}
            for who, entry in data["avatars"].items()}


def load(assets: Path) -> dict | None:
    """The rigged people in a site's asset cache, or None; only avatars whose file is there."""
    folder = Path(assets) / "rigged"
    path = folder / "rigs.json"
    if not path.is_file():
        return None
    data = json.loads(path.read_text())
    data["avatars"] = {k: v for k, v in data["avatars"].items()
                       if (folder / v["file"]).is_file()}
    return data if data["avatars"] else None


# --- the driver ---------------------------------------------------------------------------

def _blender(args: list, wrap: list) -> None:  # pragma: no cover - needs bpy
    script = Path(__file__).with_name("rocketbox_rig.py")
    run = subprocess.run([*wrap, sys.executable, "-I", str(script), *map(str, args)],
                         capture_output=True, text=True, timeout=1800, check=False)
    if "RESULT ok" not in run.stdout:
        raise RuntimeError((run.stderr or run.stdout)[-800:])


def convert(checkout: Path, assets: Path, only=None, force: bool = False, progress=print,
            wrap: list | None = None) -> dict:  # pragma: no cover - needs bpy and the checkout
    """Write `assets`/rigged/person_*.glb and rigs.json. `wrap` is a command put before each
    Blender run (a lock, say)."""
    source = Path(checkout) / "Assets"
    if not (source / "Avatars").is_dir():
        raise SystemExit(f"{checkout} does not look like a Rocketbox checkout")
    folder = Path(assets) / "rigged"
    folder.mkdir(parents=True, exist_ok=True)
    old = load(assets)
    entries = expand(old) if old else {}
    made, missing, anims = [], [], {}
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        for avatar in AVATARS:
            key = avatar.lower()
            if only and avatar not in only or (key in entries and not force):
                continue
            fbx = source / "Avatars" / "Adults" / avatar / "Export" / f"{avatar}.fbx"
            if not fbx.exists():
                missing.append(avatar)
                continue
            sex = sex_of(avatar)
            if sex not in anims:
                files = {n: source / "Animations" / Path(*clip_file(sex, n)) for n in CLIPS}
                _blender(["clips", tmp / f"{sex}.npz",
                          *(f"{n}={f}" for n, f in files.items())], wrap or [])
                with np.load(tmp / f"{sex}.npz") as z:
                    anims[sex] = {n: {k: z[f"{n}/{k}"] for k in
                                      ("rot", "pos", "names", "fps", "leg")} for n in CLIPS}
            _blender(["mesh", fbx, tmp / "mesh.npz", NEAR_TRIS, FAR_TRIS], wrap or [])
            with np.load(tmp / "mesh.npz") as z:
                entries[key] = build_avatar(avatar, dict(z), anims[sex], folder)
            made.append(avatar)
            (folder / "rigs.json").write_text(json.dumps(manifest(entries), indent=1))
            e = entries[key]
            progress(f"{e['file']:<36}{e['triangles']:>5}/{e['far_triangles']} triangles, "
                     f"{e['height_m']:.2f} m, {e['bytes'] // 1024} kB")
    return {"made": made, "missing": missing, "folder": str(folder),
            "bytes": sum(e["bytes"] for e in entries.values())}
