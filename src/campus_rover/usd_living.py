"""The page's moving crowd and traffic, in the Isaac Sim stage: same people, places and times.

`scene.motion` (what `living.people` hands the page) becomes a layer of its own, `living.usdc`,
that the campus stage references at `/World/living`:

- one UsdSkel asset per avatar (`living/<name>.usdc`) with its backpack and a few dyes of its
  clothes. Each animated person has a SkelAnimation that loops a clip at the pace that keeps
  that person's feet still: as ordinary time samples ("baked": every person's samples are the
  same few dozen arrays, which the crate file stores once), or through USD value clips
  (`living/clips/`, much smaller, but see `docs/ISAAC.md`);
- a time-sampled Xform per walker, vehicle and animal: a kinematic rigid body with a simple
  collider (birds other than chickens have none);
- everybody beyond the animation limit as a still, instanced figure in their first pose.

Clip choice, size, stride, bags and clothes are worked out as `viewer/living/crowd.js` does,
the animals' paths as `animals.js` does. What the page does in answer to the viewer (walkers
stepping aside, cars waiting, birds taking fright) cannot be written ahead.
Frames: the clock is stage time / FPS; world xyz = CRS xyz - origin, Z up.
"""
from __future__ import annotations

import io
import json
import math
import re
import struct
from pathlib import Path

import numpy as np

from . import living, roadmotion
from .motion import lengths

FPS = 30                      # stage timeCodesPerSecond
SECONDS = 120.0               # how much of the campus clock the stage holds
NEAR_ROUTE_M = 80.0           # by default everybody this close to a route is animated
CAPSULE_R = 0.25
BELOW_M = 100.0               # out of sight is also out of reach: parked this far under ground
CAR_DT = 0.1                  # how finely a drive is read before the samples are thinned
STILL_POSES = 4               # different frozen instants of one clip, for the still figures

CLIP_MODES = ("baked", "clips")
TEXTURE_PX = 512
DYES = 5                      # recoloured copies of each avatar's photograph, beside the original
ANIMAL_DT = 0.1

# As in viewer/living/crowd.js
SHIRTS = (0x26406e, 0xb52a2a, 0xe8e6e0, 0x23252a, 0x1f7a54, 0xd9b43a, 0x7a5aa0, 0xd97b3a,
          0x7a9cc4, 0x9a9ca0, 0x115544, 0xdf9fae)
PANTS = (0x2a2f45, 0x3b3c40, 0x8a7757, 0x38507a, 0xbdb6a4, 0x202124)
BAGS = (0x1d1e22, 0x27334f, 0x55585c, 0x7c2626, 0x2f4a3a, 0x6b5a3e)
OWN_CLOTHES = re.compile(r"^(male_adult_(18|19|21)|female_adult_10)$")    # robes and a hood: no dye
STROLL_UNDER, FAST_OVER = 1.05, 1.55
RIDES = {"ride": "bicycle", "skate": "skateboard", "wheel": "wheelchair", "drive": "cart"}
TURN = {"skate": -math.pi / 2}
MOVER_CLIPS = {"talk": ("talk_a", "talk_b", "laugh"),
               "listen": ("listen", "listen", "stand_a", "laugh", "text", "talk_b")}


# ---- the rigged avatars -----------------------------------------------------------------

_COMPONENTS = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16,
               5125: np.uint32, 5126: np.float32}
_WIDTH = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def _zup(v: np.ndarray) -> np.ndarray:
    """glTF (y up, facing +x) to stage (z up, facing +x); also turns a quaternion's axis."""
    out = np.array(v, float)
    out[..., 1], out[..., 2] = -v[..., 2], v[..., 1]
    return out


def read_rig(path: Path) -> dict:
    """What `rigs.write_glb` wrote, as arrays, turned Z up."""
    raw = Path(path).read_bytes()
    n = struct.unpack("<I", raw[12:16])[0]
    doc, blob = json.loads(raw[20:20 + n]), raw[28 + n:]

    def view(i: int) -> bytes:
        v = doc["bufferViews"][i]
        return blob[v.get("byteOffset", 0):v.get("byteOffset", 0) + v["byteLength"]]

    def read(i: int) -> np.ndarray:
        a = doc["accessors"][i]
        kind, width = _COMPONENTS[a["componentType"]], _WIDTH[a["type"]]
        stride = doc["bufferViews"][a["bufferView"]].get("byteStride")
        assert not stride, "interleaved accessors are not written by rigs.py"
        out = np.frombuffer(view(a["bufferView"]), kind, a["count"] * width,
                            a.get("byteOffset", 0)).reshape(a["count"], width)
        if a.get("normalized"):
            out = out / np.iinfo(kind).max
        return out

    joints = doc["skins"][0]["joints"]
    nodes = doc["nodes"]
    names = [nodes[j]["name"] for j in joints]
    parents = [-1] * len(joints)
    for i, j in enumerate(joints):
        for c in nodes[j].get("children", []):
            parents[joints.index(c)] = i
    local = _zup(np.array([nodes[j].get("translation", (0, 0, 0)) for j in joints], float))
    heads = local.copy()
    for i, p in enumerate(parents):            # a parent comes before its children
        if p >= 0:
            heads[i] += heads[p]
    meshes = {}
    for node in nodes:
        if "mesh" not in node:
            continue
        prim = doc["meshes"][node["mesh"]]["primitives"][0]
        at = prim["attributes"]
        share = np.array(read(at["WEIGHTS_0"]), float)
        uv = np.array(read(at["TEXCOORD_0"]), float)
        uv[:, 1] = 1.0 - uv[:, 1]
        meshes[node["name"]] = {
            "points": _zup(read(at["POSITION"])), "normals": _zup(read(at["NORMAL"])), "uv": uv,
            "joints": np.array(read(at["JOINTS_0"]), int),
            "weights": share / share.sum(1, keepdims=True),
            "faces": np.array(read(prim["indices"]), int).reshape(-1, 3)}
    clips = {}
    for anim in doc.get("animations", []):
        tracks = []
        for ch in anim["channels"]:
            s = anim["samplers"][ch["sampler"]]
            tracks.append((joints.index(ch["target"]["node"]), ch["target"]["path"],
                           read(s["input"]).ravel().astype(float), read(s["output"])))
        times = max((t for _, _, t, _ in tracks), key=len)
        q = np.zeros((len(times), len(joints), 4))              # x, y, z, w
        q[..., 3] = 1.0
        p = np.tile(local, (len(times), 1, 1))
        for j, what, t, v in tracks:
            if what == "rotation":
                v = np.array(v, float)
                flip = np.cumprod(np.r_[1.0, np.where(np.sum(v[1:] * v[:-1], 1) < 0, -1, 1)])
                v = v * flip[:, None]
                got = np.stack([np.interp(times, t, v[:, k]) for k in range(4)], 1)
                got /= np.linalg.norm(got, axis=1, keepdims=True)
                q[:, j] = np.c_[_zup(got[:, :3]), got[:, 3]]
            else:
                v = _zup(v)
                p[:, j] = np.stack([np.interp(times, t, v[:, k]) for k in range(3)], 1)
        clips[anim["name"]] = {"seconds": float(times[-1]), "times": times, "q": q, "p": p}
    image = view(doc["images"][0]["bufferView"]) if doc.get("images") else None
    return {"names": names, "parents": parents, "heads": heads, "local": local,
            "meshes": meshes, "clips": clips, "image": image}


def pose(rig: dict, mesh: str, clip: str, frac: float) -> tuple[np.ndarray, np.ndarray]:
    """(points, normals) of one level of detail at `frac` of the way through a clip."""
    c, m = rig["clips"][clip], rig["meshes"][mesh]
    t = (frac % 1.0) * c["seconds"]
    k = int(np.clip(np.searchsorted(c["times"], t, side="right") - 1, 0, len(c["times"]) - 2))
    f = (t - c["times"][k]) / (c["times"][k + 1] - c["times"][k])
    q = c["q"][k] * (1 - f) + c["q"][k + 1] * f * np.where(
        np.sum(c["q"][k] * c["q"][k + 1], -1, keepdims=True) < 0, -1, 1)
    q /= np.linalg.norm(q, axis=1, keepdims=True)
    x, y, z, w = q.T
    turn = np.stack([1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w),
                     2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w),
                     2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
                    -1).reshape(-1, 3, 3)
    place = c["p"][k] * (1 - f) + c["p"][k + 1] * f
    for i, p in enumerate(rig["parents"]):
        if p >= 0:
            place[i] = place[p] + turn[p] @ place[i]
            turn[i] = turn[p] @ turn[i]
    move = place - np.einsum("jab,jb->ja", turn, rig["heads"])
    r = turn[m["joints"]]                                        # V, 4, 3, 3
    points = np.einsum("vk,vkab,vb->va", m["weights"], r, m["points"]) + np.einsum(
        "vk,vka->va", m["weights"], move[m["joints"]])
    normals = np.einsum("vk,vkab,vb->va", m["weights"], r, m["normals"])
    return points, normals / np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-9)


def _seat_height(rig: dict) -> float:
    """How high the seat of the trousers is when sitting: that goes on the bench."""
    m = rig["meshes"]["near"]
    if "sit_a" not in rig["clips"]:
        return 0.45
    mine = (m["joints"][:, 0] == rig["names"].index("pelvis")) & (m["weights"][:, 0] > 0.8)
    if not mine.any():
        return 0.45
    z = np.sort(pose(rig, "near", "sit_a", 0.0)[0][mine, 2])
    return float(z[int(len(z) * 0.05)])


# ---- who does what (as crowd.js decides it) ----------------------------------------------

def _rnd(seed: int, k: int) -> float:
    v = math.sin(seed * 12.9898 + k * 78.233) * 43758.5453
    return v - math.floor(v)


def casting(one: dict, m: dict, rig: dict, info: dict) -> dict:
    """Clip, size, phase and metres per loop of one person (`one` from `living.people`)."""
    s, act = one["seed"], one["act"]

    def pick(want) -> str:
        have = [c for c in want if c in rig["clips"]]
        return have[int(_rnd(s, 7) * len(have)) % len(have)] if have else ""

    if act == "walk":
        clip = pick(["stroll"] if one["speed"] < STROLL_UNDER else ["fast"]
                    if one["speed"] > FAST_OVER else ["walk_a", "walk_b", "walk_c"]) or "walk_a"
    elif act in MOVER_CLIPS:
        clip = pick(MOVER_CLIPS[act])
    elif act == "sit":
        clip = pick(("sit_table", "sit_table", "sit_look") if one.get("table")
                    else ("sit_a", "sit_b", "sit_look"))
    elif act == "drive":
        clip = pick(["sit_a"])
    elif act in RIDES:
        clip = pick([act, "sit_a" if act == "wheel" else "stand_a"])
    else:
        clip = pick(("text", "wait", "look", "stand_a", "stand_b", "drink"))
    if clip not in rig["clips"]:
        clip = next(iter(rig["clips"]))
    size = 0.95 + 0.1 * _rnd(s, 1)
    stride = 0.0
    if act == "walk":
        pace = info.get(clip, {}).get("m_per_s") or m["speed"]
        stride = pace * rig["clips"][clip]["seconds"] * size
    return {"clip": clip, "size": size, "phase": _rnd(s, 8), "stride": stride}


# ---- clothes and bags (as crowd.js) ------------------------------------------------------

def _linear(code) -> np.ndarray:
    c = np.asarray(code, float) / 255.0
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def _hex(code: int) -> np.ndarray:
    return _linear([(code >> 16) & 255, (code >> 8) & 255, code & 255])


def _srgb(c: np.ndarray) -> np.ndarray:
    c = np.clip(c, 0.0, 1.0)
    out = np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)
    return np.round(out * 255).astype(np.uint8)


def _smoothstep(a: float, b: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def _heights(mesh: dict, px: int) -> np.ndarray:
    """For each texel, how high up the standing body it is worn (NaN: not on the mesh)."""
    out = np.full((px, px), np.nan)
    uv = mesh["uv"][mesh["faces"]] * px                       # v up
    uv[..., 1] = px - uv[..., 1]
    z = mesh["points"][mesh["faces"], 2]
    for (a, b, c), high in zip(uv, z, strict=True):
        lo = np.clip(np.floor(np.minimum(np.minimum(a, b), c)) - 1, 0, px - 1).astype(int)
        hi = np.clip(np.ceil(np.maximum(np.maximum(a, b), c)) + 1, 0, px).astype(int)
        x, y = np.meshgrid(np.arange(lo[0], hi[0]) + 0.5, np.arange(lo[1], hi[1]) + 0.5)
        det = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
        if abs(det) < 1e-9:
            continue
        u = ((b[1] - c[1]) * (x - c[0]) + (c[0] - b[0]) * (y - c[1])) / det
        v = ((c[1] - a[1]) * (x - c[0]) + (a[0] - c[0]) * (y - c[1])) / det
        w = 1 - u - v
        inside = (u > -0.15) & (v > -0.15) & (w > -0.15)       # a texel over the seam too
        got = u * high[0] + v * high[1] + w * high[2]
        out[y[inside].astype(int), x[inside].astype(int)] = got[inside]
    return out


def dyes(who: str, rig: dict) -> list:
    """`(shirt, pants)` codes of each variant; `None` leaves that garment as photographed.
    Variant 0 is the photograph."""
    if OWN_CLOTHES.match(who) or "neck" not in rig["names"] or not rig["image"]:
        return [(None, None)]
    at = sum(map(ord, who))
    return [(None, None)] + [
        (SHIRTS[(at + 5 * k) % len(SHIRTS)] if k != DYES else None,
         PANTS[(at + 5 * k) % len(PANTS)] if k != 1 else None) for k in range(1, DYES + 1)]


def nearest_dye(seed: int, variants: list) -> int:
    """The variant closest to what this person wears on the page."""
    want = (SHIRTS[int(_rnd(seed, 2) * len(SHIRTS))] if _rnd(seed, 3) < 0.7 else None,
            PANTS[int(_rnd(seed, 4) * len(PANTS))] if _rnd(seed, 5) < 0.55 else None)

    def off(pair) -> float:
        return sum((0.0 if a == b else 1.0) if a is None or b is None
                   else float(np.linalg.norm(_hex(a) - _hex(b))) for a, b in zip(pair, want,
                                                                                 strict=True))

    return min(range(len(variants)), key=lambda k: off(variants[k]))


def photographs(who: str, rig: dict, variants: list) -> list[bytes]:
    """A JPEG per variant: skin told from cloth by colour, cloth by height into shirt and
    trousers, the new colour keeping the folds of the old."""
    from PIL import Image

    img = Image.open(io.BytesIO(rig["image"])).convert("RGB")
    img = img.resize((TEXTURE_PX, TEXTURE_PX), Image.LANCZOS)

    def jpeg(a: Image.Image) -> bytes:
        out = io.BytesIO()
        a.save(out, "JPEG", quality=88)
        return out.getvalue()

    if len(variants) == 1:
        return [jpeg(img)]
    raw = np.asarray(img, float) / 255.0
    r, g, b = raw[..., 0], raw[..., 1], raw[..., 2]
    hi, lo = raw.max(-1), raw.min(-1)
    sat = np.where(hi > 0, (hi - lo) / np.maximum(hi, 1e-9), 0.0)
    hue = 60 * (g - b) / np.maximum(hi - lo, 1e-9)            # only red-most texels count
    skin = ((r > g) & (g > b) & (hue > 4) & (hue < 40) & (sat > 0.2) & (sat < 0.72)
            & (hi > 0.18) & (hi - lo > 0.07))
    neck = float(rig["heads"][rig["names"].index("neck"), 2])
    hip = float(rig["heads"][rig["names"].index("pelvis"), 2])
    high = _heights(rig["meshes"]["near"], TEXTURE_PX)
    worn = ~np.isnan(high)
    high = np.nan_to_num(high, nan=-1.0)
    look = _linear(raw * 255)
    lit = look @ (0.2126, 0.7152, 0.0722)
    cloth = (~skin & worn) * (1 - _smoothstep(neck + 0.05, neck + 0.08, high)) * _smoothstep(
        0.10, 0.15, high)
    up = _smoothstep(hip + 0.015, hip + 0.045, high)
    body = ~skin & worn & (high <= neck + 0.02) & (high >= 0.14)
    means = []
    for part in (body & (high > hip + 0.03), body & (high <= hip + 0.03)):
        means.append(max(float(lit[part].mean()) if part.any() else 0.2, 0.02))
    shade = np.clip(lit / (means[1] + (means[0] - means[1]) * up), 0.35, 1.7)[..., None]
    out = [jpeg(img)]
    for shirt, pants in variants[1:]:
        new = look.copy()
        for code, where in ((shirt, up), (pants, 1 - up)):
            if code is None:
                continue
            k = (cloth * where * 0.92)[..., None]
            new = new * (1 - k) + _hex(code) * shade * k
        out.append(jpeg(Image.fromarray(_srgb(new))))
    return out


def backpack(rig: dict) -> tuple | None:
    """(points, faces) of the page's backpack on the standing body: a pack, a pocket and two
    straps, to hang on the upper spine."""
    if "spine2" not in rig["names"]:
        return None
    back = rig["heads"][rig["names"].index("spine2")]
    p = rig["meshes"]["near"]["points"]
    by = (np.abs(p[:, 2] - back[2]) < 0.1) & (np.abs(p[:, 1]) < 0.09)
    rear = min(0.0, float(p[by, 0].min())) if by.any() else 0.0
    front = max(0.0, float(p[by, 0].max())) if by.any() else 0.0
    points, faces = [], []
    around, over = 10, 8
    a = np.linspace(0, math.tau, around, endpoint=False)
    e = np.linspace(-math.pi / 2, math.pi / 2, over + 1)
    ball = np.array([(math.cos(j) * math.cos(i), math.cos(j) * math.sin(i), math.sin(j))
                     for j in e for i in a])
    ball = np.sign(ball) * np.abs(ball) ** 0.5                # pushed out towards a box
    for x, z, size in ((rear - 0.075, back[2] - 0.06, (0.16, 0.29, 0.43)),
                       (rear - 0.165, back[2] - 0.14, (0.05, 0.22, 0.2))):
        base = len(points)
        points += list(ball * np.divide(size, 2) + (x, 0.0, z))
        for j in range(over):
            for i in range(around):
                q, n = base + j * around + i, base + j * around + (i + 1) % around
                faces += [(q, n, n + around), (q, n + around, q + around)]
    path = [(rear - 0.02, back[2] + 0.1), ((rear + front) / 2, back[2] + 0.215),
            (front + 0.012, back[2] + 0.06), (front - 0.01, back[2] - 0.12),
            (rear - 0.02, back[2] - 0.2)]
    for side in (0.1, -0.1):
        base = len(points)
        for x, z in path:
            points += [(x, side - 0.024, z), (x, side + 0.024, z)]
        for i in range(len(path) - 1):
            q = base + 2 * i
            faces += [(q, q + 2, q + 3), (q, q + 3, q + 1)]
    return np.array(points, float), np.array(faces, int)


# ---- animals (as viewer/living/animals.js) -----------------------------------------------

PACE = {"myna": 0.45, "zebra_dove": 0.22, "spotted_dove": 0.22, "bulbul": 0.3,
        "cardinal": 0.3, "kolea": 1.1, "hen": 0.25, "rooster": 0.25}
BEAT = {"chicken": 4.0}


def _hash(a: int, b: int, c: int = 0) -> float:
    m = 0xFFFFFFFF
    h = ((a ^ ((b + 1) * 0x27d4eb2d) ^ ((c + 7) * 0x165667b1)) & m) * 0x2c1b3c6d & m
    h = (h ^ (h >> 15)) * 0x297a2d39 & m
    return (h ^ (h >> 16)) / 4294967296


def _ease(s: float) -> float:
    return s * s * (3 - 2 * s)


def _turn(a: float, b: float, s: float) -> float:
    return a + math.atan2(math.sin(b - a), math.cos(b - a)) * s


def _on_ground(a: dict, stop: list, t: float, info: dict) -> dict:
    """One animal at one stop, in site coordinates: walking to its next spot, then busy there."""
    sx, sy, sz, r, perched = stop
    sp, seed = a["sp"], a["seed"]
    beat = BEAT.get(info["cls"], 2.6)
    u = t / beat + _hash(seed, 3) * 7
    k = math.floor(u)
    f = u - k

    def spot(i):
        q, d = _hash(seed, i, 1) * 6.2832, math.sqrt(_hash(seed, i, 2)) * r
        return sx + math.cos(q) * d, sy - math.sin(q) * d

    s = dict(x=sx, y=sy, z=sz, heading=_hash(seed, 5) * 6.2832, pitch=0.0, nod=0.0, look=0.0,
             fly=False)
    if not perched:
        p, q, before = spot(k - 1), spot(k), spot(k - 2)
        dx, dy = q[0] - p[0], q[1] - p[1]
        go = min(math.hypot(dx, dy) / (PACE.get(sp, 0.3) * beat), 0.85)
        w = min(f / go, 1) if go > 0.02 else 1
        s["x"], s["y"] = p[0] + dx * w, p[1] + dy * w
        s["heading"] = _turn(math.atan2(p[1] - before[1], p[0] - before[0]),
                             math.atan2(dy, dx), min(1, f * 8))
        if w < 1:
            step = t * PACE.get(sp, 0.3) / (info["length"] * 0.22) * 6.2832
            if sp in ("zebra_dove", "spotted_dove", "hen", "rooster"):
                s["nod"] = 0.22 * math.sin(step)
            if sp == "myna":
                s["pitch"] = -0.08
            return s
    what, g = _hash(seed, k, 4), f if perched else f * beat
    act = _ease(min(1, math.sin(math.pi * f) * 3))
    if not perched and what < 0.5:                            # peck, a few times
        s["pitch"] = act * (0.45 + 0.4 * max(0, math.sin(g * 11)))
        s["nod"] = act * (0.35 + 0.35 * max(0, math.sin(g * 11)))
    elif what < 0.82:                                         # look up and about
        s["look"], s["nod"] = act * (_hash(seed, k, 6) - 0.5) * 2.2, -0.2 * act
    elif not perched and what < 0.9 and f > 0.7:              # hop
        s["z"] += math.sin(math.pi * (f - 0.7) / 0.3) * 0.12
    return s


def animal_state(a: dict, t: float, info: dict) -> dict | None:
    """Where one animal of `wildlife.plan` is at time `t`; None while it is away."""
    seed, act = a["seed"], a["act"]
    if act == "forage":
        stops, n = a["stops"], len(a["stops"])
        if n < 2:
            return _on_ground(a, stops[0], t, info)
        u = (t + a["phase"]) / a["period"]
        i = math.floor(u)
        here, there = stops[i % n], stops[(i + 1) % n]
        end = (i + 1) * a["period"] - a["phase"]
        dist = math.dist(here[:3], there[:3])
        took, delay = dist / 8 + 1.2, _hash(seed, i, 9) * 1.2
        leave = end - took - delay
        if t < leave:
            return _on_ground(a, here, t, info)
        if t >= end - delay:
            return _on_ground(a, there, end, info)
        start, stop = _on_ground(a, here, leave, info), _on_ground(a, there, end, info)
        s = (t - leave) / took
        e, arc = _ease(s), min(6, 1 + dist * 0.12)
        x, y, z = (start[k] + (stop[k] - start[k]) * e for k in "xyz")
        heading = math.atan2(stop["y"] - start["y"], stop["x"] - start["x"])
        return dict(x=x, y=y, z=z + arc * 4 * e * (1 - e),
                    heading=_turn(start["heading"], heading, min(1, s * 6)),
                    pitch=-0.3 if s < 0.2 else -0.45 if s > 0.85 else 0.0, nod=0.0, look=0.0,
                    fly=True)
    if act == "circle":
        q = _hash(seed, 1) * 6.2832 + a["dir"] * t * a["speed"] / a["r"]
        at, d = a["at"], a["dir"]
        return dict(x=at[0] + math.cos(q) * a["r"], y=at[1] - math.sin(q) * a["r"],
                    z=at[2] + 1.5 * math.sin(t * 0.23 + seed % 11),
                    heading=math.atan2(-math.cos(q) * d, -math.sin(q) * d), pitch=0.0, nod=0.0,
                    look=0.0, fly=True, roll=0.3 * d,
                    flap=0.15 + max(0, math.sin(t * 0.9 + seed % 7))
                    * math.sin(t * info["flap_hz"] * 6.2832))
    if act == "cross":
        p, q = a["a"], a["b"]
        dx, dy = q[0] - p[0], q[1] - p[1]
        length = math.hypot(dx, dy)
        span = length + a["gap"]
        d = (t * a["speed"] + _hash(seed, 2) * span) % span
        if d > length:
            return None
        return dict(x=p[0] + dx * d / length, y=p[1] + dy * d / length,
                    z=p[2] + math.sin(d * 0.02) * 2, heading=math.atan2(dy, dx), pitch=0.0,
                    nod=0.0, look=0.0, fly=True,
                    flap=0.1 + 0.8 * math.sin(t * info["flap_hz"] * 6.2832))
    u = t / 5 + _hash(seed, 1) * 3                            # a cat at rest
    k = math.floor(u)
    look, was = (_hash(seed, k, 2) - 0.5) * 1.8, (_hash(seed, k - 1, 2) - 0.5) * 1.8
    flick = math.sin(math.pi * (u - k)) * math.sin((u - k) * 30) * 0.3 \
        if _hash(seed, k, 3) < 0.4 else 0.0
    return dict(x=a["at"][0], y=a["at"][1], z=a["at"][2], heading=a["yaw"], pitch=0.0, nod=0.0,
                look=was + (look - was) * _ease(min(1, (u - k) * 4)), fly=False, tail=flick)


# ---- tracks ------------------------------------------------------------------------------

def _quat(yaw: float, pitch: float = 0.0, roll: float = 0.0) -> tuple:
    """(w, x, y, z): about Z by `yaw`, then nose up by `pitch`, then about the nose by `roll`."""
    cz, sz = math.cos(yaw / 2), math.sin(yaw / 2)
    cy, sy = math.cos(-pitch / 2), math.sin(-pitch / 2)
    cx, sx = math.cos(roll / 2), math.sin(roll / 2)
    return (cz * cy * cx + sz * sy * sx, cz * cy * sx - sz * sy * cx,
            cz * sy * cx + sz * cy * sx, sz * cy * cx - cz * sy * sx)


def walk_samples(m: dict, seconds: float) -> tuple[list, list]:
    """A walk as `[(t, xyz, yaw)]` and `[(t, visible)]`, straight between samples."""
    pts = np.asarray(m["pts"], float)
    cum = lengths(pts)
    long, speed = float(cum[-1]), m["speed"]
    there, trip, ahead = long / speed, long / speed + m["gap"], m["at"] / speed

    def at(d):
        return np.array([np.interp(d, cum, pts[:, k]) for k in range(3)])

    def state(u):                                    # u: seconds into a trip
        s = min(max(u * speed, 0.0), long)
        d = at(min(long, s + 0.55)) - at(max(0.0, s - 0.35))
        return at(s), math.atan2(d[1], d[0])

    # Where the line bends, and where the chord that gives the heading reaches a bend.
    breaks = np.unique(np.clip(np.add.outer(cum, [-0.55, -0.1, 0.0, 0.35]) / speed, 0, there))
    moves, seen = {}, {}

    def put(t, u, hidden=False):
        if -1e-9 <= t <= seconds + 1e-9:
            p, yaw = state(u)
            if hidden:
                p = p - (0, 0, BELOW_M)
            moves[round(t, 4)] = (p, yaw)

    eps = 0.01
    k = math.floor(ahead / trip)
    while k * trip - ahead <= seconds:
        start = k * trip - ahead
        for u in breaks:
            put(start + u, u)
        if m["gap"] > 3 * eps:
            put(start + there + eps, there, hidden=True)
            put(start + trip - eps, 0.0, hidden=True)
        else:
            put(start + trip - eps, there)
        for t, on in ((start, True), (start + there + eps, False)):
            if 0 < t <= seconds and m["gap"] > 3 * eps:
                seen[round(t, 4)] = on
        k += 1
    for t in (0.0, seconds):
        u = (ahead + t) % trip
        put(t, min(u, there), hidden=u > there)
    seen[0.0] = (ahead % trip) <= there
    return [(t, *moves[t]) for t in sorted(moves)], sorted(seen.items())


def loop_times(rate: float, phase: float, n: float, seconds: float,
               trip: float | None = None, ahead: float = 0.0) -> list:
    """Value-clip `times` (stage seconds, clip code): `rate` loops a second from `phase`,
    starting over every `trip` seconds where there is one. Two entries at one time is a jump."""
    out = []

    def span(a, b, c0):                  # from stage time a to b, clip at c0 loops at a
        c1 = c0 + (b - a) * rate
        frac = c0 - math.floor(c0)
        out.append((a, frac * n))
        whole = math.floor(c0) + 1
        while whole < c1 - 1e-9:
            t = a + (whole - c0) / rate
            out.extend([(t, n), (t, 0.0)])
            whole += 1
        out.append((b, (c1 - (whole - 1)) * n))

    if trip is None:
        span(0.0, seconds, phase)
        return out
    a, u = 0.0, ahead % trip
    while a < seconds - 1e-6:
        b = min(seconds, a + trip - u)
        span(a, b, u * rate + phase)
        a, u = b, 0.0
    return out


def baked_times(rate: float, phase: float, keys: np.ndarray, seconds: float,
                trip: float | None = None, ahead: float = 0.0, there: float = 0.0) -> list:
    """`loop_times` as ordinary samples: `(stage seconds, key index)` at every key of every
    loop. `keys`: the clip's key times as shares of its length, 0 to 1. With a `trip`, only
    while the walker is out (`there` seconds of it)."""
    out: dict = {}
    after = 1e-3 / FPS                   # the first key of a loop just follows the last of one

    def span(a, b, c0):
        for loop in range(math.floor(c0), math.ceil(c0 + (b - a) * rate) + 1):
            for k, share in enumerate(keys):
                t = a + (loop + share - c0) / rate
                if a - 1 / (rate * (len(keys) - 1)) <= t <= b + 1 / (rate * (len(keys) - 1)):
                    out[round((t + (after if k == 0 else 0.0)) * FPS, 4)] = k

    if trip is None:
        span(0.0, seconds, phase)
    else:
        start = -(ahead % trip)
        while start <= seconds:
            a, b = max(start, 0.0), min(start + there, seconds)
            if b > a:
                span(a, b, (a - start) * rate + phase)
            start += trip
    return sorted(out.items())


def _thin(t: np.ndarray, v: np.ndarray, tol: np.ndarray) -> list[int]:
    """Indices to keep so that straight lines between them stay within `tol` of every row."""
    keep, todo = {0, len(t) - 1}, [(0, len(t) - 1)]
    while todo:
        a, b = todo.pop()
        if b - a < 2:
            continue
        f = ((t[a + 1:b] - t[a]) / (t[b] - t[a]))[:, None]
        off = np.abs(v[a + 1:b] - (v[a] + (v[b] - v[a]) * f)) / tol
        k = int(np.argmax(off.max(axis=1)))
        if off[k].max() > 1.0:
            keep.add(a + 1 + k)
            todo += [(a, a + 1 + k), (a + 1 + k, b)]
    return sorted(keep)


def drive_samples(tr: dict, seconds: float) -> tuple[np.ndarray, np.ndarray, list]:
    """A car's track as the page draws it: (times, rows of [x, y, z, yaw, pitch, roll, steer,
    metres], [(t, visible)])."""
    pts, tt = np.asarray(tr["pts"], float), np.asarray(tr["t"], float)
    cum = np.r_[0.0, np.cumsum(np.hypot(*np.diff(pts[:, :2], axis=0).T))]
    roll = np.asarray(tr.get("roll") or np.zeros(len(tt)), float)
    loop, ahead, last = tr["loop"], tr["at"], tt[-1]
    base = tr.get("base", 2.7)

    def at(d, col):
        return np.interp(d, cum, pts[:, col])

    def chord(d):
        a, b = np.maximum(d - 1.5, 0), np.minimum(d + 1.5, cum[-1])
        dx, dy = at(b, 0) - at(a, 0), at(b, 1) - at(a, 1)
        return np.arctan2(dy, dx), dx, dy, at(b, 2) - at(a, 2)

    def state(phase):
        d = np.interp(phase, tt, cum)
        yaw, dx, dy, dz = chord(d)
        run = np.hypot(dx, dy)
        pitch = np.where(run > 0.5, np.arctan2(dz, np.maximum(run, 1e-6)), 0.0)
        bend = np.angle(np.exp(1j * (chord(d + 1.5)[0] - chord(d - 1.5)[0]))) / 3
        steer = np.clip(np.arctan(base * bend), -0.6, 0.6)
        return np.c_[at(d, 0), at(d, 1), at(d, 2), np.unwrap(yaw), pitch,
                     np.interp(d, cum, roll), steer, d]

    tol = np.array([0.05, 0.05, 0.03, 0.02, 0.02, 0.02, 0.05, 0.2])
    times, rows, seen = [], [], {0.0: (ahead % loop) <= last}

    def put(t, row):
        times.append(t)
        rows.append(row)

    eps = 0.01
    k = math.floor(ahead / loop)
    while k * loop - ahead <= seconds:
        start = k * loop - ahead
        k += 1
        a, b = max(0.0, start), min(seconds, start + last)
        if b > a:
            t = np.linspace(a, b, max(2, int(math.ceil((b - a) / CAR_DT)) + 1))
            v = state(t - start)
            for i in _thin(t, v, tol):
                put(float(t[i]), v[i])
        for edge, phase in ((start + last + eps, last), (start + loop - eps, 0.0)):
            if 0 <= edge <= seconds and loop - last > 3 * eps:
                under = state(np.array([phase]))[0]
                under[2] -= BELOW_M
                put(edge, under)
        for t, on in ((start, True), (start + last + eps, False)):
            if 0 < t <= seconds:
                seen[round(t, 4)] = on
    for t in (0.0, seconds):
        phase = (ahead + t) % loop
        row = state(np.array([min(phase, last)]))[0]
        if phase > last:
            row[2] -= BELOW_M
        put(t, row)
    times, first = np.unique(np.round(times, 4), return_index=True)
    return times, np.array(rows)[first], sorted(seen.items())


# ---- writing -----------------------------------------------------------------------------

def _near_routes(motion: list, routes: list, limit: int | None) -> set[int]:
    """Which of `motion` to animate: the `limit` nearest a route, or all within 80 m of one.
    With no route at all, everybody (or the first `limit`)."""
    import shapely

    lines = [shapely.LineString(np.asarray(r, float)[:, :2]) for r in routes if len(r) > 1]
    if not lines:
        return set(range(len(motion) if limit is None else min(limit, len(motion))))
    near = shapely.union_all(lines)
    away = []
    for m in motion:
        xy = np.asarray(m["pts"], float)[:, :2] if m.get("pts") is not None \
            else np.array([m["xyz"][:2]])
        away.append(float(shapely.distance(shapely.points(xy), near).min()))
    order = sorted(range(len(motion)), key=away.__getitem__)
    return set(order[:limit] if limit is not None else
               [i for i in order if away[i] <= NEAR_ROUTE_M])


class _Writer:
    """The layer and what is shared in it."""

    def __init__(self, path: Path, seconds: float, mode: str = "baked") -> None:
        from pxr import Gf, Sdf, Usd, UsdGeom, UsdPhysics, UsdSemantics, UsdShade, UsdSkel, Vt

        self.Gf, self.Sdf, self.Usd, self.Vt = Gf, Sdf, Usd, Vt
        self.Geom, self.Physics, self.Semantics = UsdGeom, UsdPhysics, UsdSemantics
        self.Shade, self.Skel = UsdShade, UsdSkel
        self.seconds, self.mode = seconds, mode
        self.path = path
        self.folder = path.parent / path.stem
        self.folder.mkdir(parents=True, exist_ok=True)
        self.stage = self._stage(path, "/living")

    def _stage(self, path: Path, default: str, kind: str = "Xform"):
        layer = self.Sdf.Layer.Find(str(path))     # a second build in one process
        if layer:
            layer.Clear()
            stage = self.Usd.Stage.Open(layer)
        else:
            path.unlink(missing_ok=True)
            stage = self.Usd.Stage.CreateNew(str(path))
        self.Geom.SetStageUpAxis(stage, self.Geom.Tokens.z)
        self.Geom.SetStageMetersPerUnit(stage, 1.0)
        stage.SetTimeCodesPerSecond(FPS)
        stage.SetStartTimeCode(0)
        stage.SetEndTimeCode(self.seconds * FPS)
        stage.SetDefaultPrim(stage.DefinePrim(default, kind))
        return stage

    def label(self, prim, cls: str) -> None:
        from .world import _tag_traversability

        self.Semantics.LabelsAPI.Apply(prim, "class").CreateLabelsAttr().Set([cls])
        _tag_traversability(prim, cls, self.Sdf)

    def mesh(self, stage, path: str, points, faces, normals=None, uv=None):
        Vt, Geom = self.Vt, self.Geom
        m = Geom.Mesh.Define(stage, path)
        points = np.asarray(points, np.float32)
        m.CreatePointsAttr(Vt.Vec3fArray.FromNumpy(points))
        m.CreateFaceVertexCountsAttr(Vt.IntArray.FromNumpy(np.full(len(faces), 3, np.int32)))
        m.CreateFaceVertexIndicesAttr(
            Vt.IntArray.FromNumpy(np.ascontiguousarray(faces, np.int32).ravel()))
        m.CreateSubdivisionSchemeAttr().Set(Geom.Tokens.none)
        m.CreateExtentAttr(Vt.Vec3fArray([self.Gf.Vec3f(*points.min(0).tolist()),
                                          self.Gf.Vec3f(*points.max(0).tolist())]))
        if normals is not None:
            m.CreateNormalsAttr(Vt.Vec3fArray.FromNumpy(np.asarray(normals, np.float32)))
            m.SetNormalsInterpolation(Geom.Tokens.vertex)
        if uv is not None:
            st = Geom.PrimvarsAPI(m.GetPrim()).CreatePrimvar(
                "st", self.Sdf.ValueTypeNames.TexCoord2fArray, Geom.Tokens.vertex)
            st.Set(Vt.Vec2fArray.FromNumpy(np.asarray(uv, np.float32)))
        return m

    def surface(self, stage, path: str, colour=None, image: str | None = None,
                roughness: float = 0.85, metallic: float = 0.0):
        Sdf, Shade = self.Sdf, self.Shade
        mat = Shade.Material.Define(stage, path)
        shader = Shade.Shader.Define(stage, f"{path}/Shader")
        shader.CreateIdAttr("UsdPreviewSurface")
        shader.CreateInput("roughness", Sdf.ValueTypeNames.Float).Set(float(roughness))
        shader.CreateInput("metallic", Sdf.ValueTypeNames.Float).Set(float(metallic))
        diffuse = shader.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f)
        if image:
            reader = Shade.Shader.Define(stage, f"{path}/st")
            reader.CreateIdAttr("UsdPrimvarReader_float2")
            reader.CreateInput("varname", Sdf.ValueTypeNames.String).Set("st")
            reader.CreateOutput("result", Sdf.ValueTypeNames.Float2)
            tex = Shade.Shader.Define(stage, f"{path}/Texture")
            tex.CreateIdAttr("UsdUVTexture")
            tex.CreateInput("file", Sdf.ValueTypeNames.Asset).Set(image)
            tex.CreateInput("sourceColorSpace", Sdf.ValueTypeNames.Token).Set("sRGB")
            tex.CreateInput("st", Sdf.ValueTypeNames.Float2).ConnectToSource(
                reader.ConnectableAPI(), "result")
            tex.CreateOutput("rgb", Sdf.ValueTypeNames.Float3)
            diffuse.ConnectToSource(tex.ConnectableAPI(), "rgb")
        else:
            diffuse.Set(self.Gf.Vec3f(*map(float, colour)))
        shader.CreateOutput("surface", Sdf.ValueTypeNames.Token)
        mat.CreateSurfaceOutput().ConnectToSource(shader.ConnectableAPI(), "surface")
        return mat

    def bind(self, mesh, material) -> None:
        self.Shade.MaterialBindingAPI.Apply(mesh.GetPrim()).Bind(material)

    def rebind(self, mesh: str, material: str) -> None:
        """Over a referenced mesh: another of its asset's materials."""
        prim = self.stage.OverridePrim(mesh)
        self.Shade.MaterialBindingAPI.Apply(prim).GetDirectBindingRel().SetTargets([material])

    # ---- avatars

    def avatar(self, name: str, rig: dict, pictures: list) -> None:
        """`living/<name>.usdc`: a SkelRoot with its Skeleton, near mesh, photograph in each
        dye, and a backpack that is out of sight until somebody carries it."""
        Gf, Vt, Skel = self.Gf, self.Vt, self.Skel
        stage = self._stage(self.folder / f"{name}.usdc", f"/{name}", "SkelRoot")
        skeleton = Skel.Skeleton.Define(stage, f"/{name}/Skeleton")
        skeleton.CreateJointsAttr(_joint_paths(rig))

        def moved(at):
            return Vt.Matrix4dArray([Gf.Matrix4d(1.0).SetTranslate(Gf.Vec3d(*map(float, p)))
                                     for p in at])

        skeleton.CreateBindTransformsAttr(moved(rig["heads"]))
        skeleton.CreateRestTransformsAttr(moved(rig["local"]))

        def skinned(path, points, faces, joints, weights, normals=None, uv=None):
            mesh = self.mesh(stage, path, points, faces, normals, uv)
            bound = Skel.BindingAPI.Apply(mesh.GetPrim())
            bound.CreateSkeletonRel().SetTargets([skeleton.GetPath()])
            bound.CreateGeomBindTransformAttr(Gf.Matrix4d(1.0))
            bound.CreateJointIndicesPrimvar(False, 4).Set(
                Vt.IntArray.FromNumpy(np.ascontiguousarray(joints, np.int32).ravel()))
            bound.CreateJointWeightsPrimvar(False, 4).Set(
                Vt.FloatArray.FromNumpy(np.ascontiguousarray(weights, np.float32).ravel()))
            self.label(mesh.GetPrim(), "person")
            return mesh

        m = rig["meshes"]["near"]
        mesh = skinned(f"/{name}/Mesh", m["points"], m["faces"], m["joints"], m["weights"],
                       m["normals"], m["uv"])
        Skel.BindingAPI.Apply(stage.GetPrimAtPath(f"/{name}"))
        looks = [self.surface(stage, f"/{name}/Skin_{k}" if k else f"/{name}/Skin",
                              (0.5, 0.45, 0.4), picture) for k, picture in enumerate(pictures)]
        self.bind(mesh, looks[0])
        pack = backpack(rig)
        if pack:
            n = len(pack[0])
            joints = np.zeros((n, 4), int)
            joints[:, 0] = rig["names"].index("spine2")
            bag = skinned(f"/{name}/Backpack", pack[0], pack[1], joints,
                          np.tile((1.0, 0, 0, 0), (n, 1)))
            bag.CreateDoubleSidedAttr(True)
            bag.CreateVisibilityAttr(self.Geom.Tokens.invisible)
            colours = [self.surface(stage, f"/{name}/Bag_{k}", _hex(code))
                       for k, code in enumerate(BAGS)]
            self.bind(bag, colours[0])
        stage.GetRootLayer().Save()

    def photos(self, name: str, rig: dict, variants: list) -> list:
        """The variants' files, named from inside `living/`."""
        if not rig["image"]:
            return [None]
        out = []
        for k, data in enumerate(photographs(name, rig, variants)):
            file = f"{name}_{k}.jpg" if k else f"{name}.jpg"
            (self.folder / file).write_bytes(data)
            out.append(file)
        return out

    def clip(self, avatar: str, name: str, rig: dict) -> tuple[str, float]:
        """One cycle of a clip in its own file; (asset path from the layer, its length)."""
        c = rig["clips"][name]
        codes = c["times"] * FPS
        (self.folder / "clips").mkdir(exist_ok=True)
        stage = self._stage(self.folder / "clips" / f"{avatar}_{name}.usdc", "/Anim",
                            "SkelAnimation")
        stage.SetEndTimeCode(float(codes[-1]))
        anim = self.Skel.Animation(stage.GetPrimAtPath("/Anim"))
        turns, moves = anim.CreateRotationsAttr(), anim.CreateTranslationsAttr()
        for code, (q, p) in zip(codes, self.keys(c), strict=True):
            turns.Set(q, float(code))
            moves.Set(p, float(code))
        stage.GetRootLayer().Save()
        return f"./{self.folder.name}/clips/{avatar}_{name}.usdc", float(codes[-1])

    def keys(self, c: dict) -> list:
        """A clip's key poses as USD arrays: (rotations, translations) each."""
        Vt, Gf = self.Vt, self.Gf
        return [(Vt.QuatfArray([Gf.Quatf(float(w), float(x), float(y), float(z))
                                for x, y, z, w in q]),
                 Vt.Vec3fArray.FromNumpy(np.ascontiguousarray(p, np.float32)))
                for q, p in zip(c["q"], c["p"], strict=True)]

    def baked(self, path: str, rig: dict, keys: list, times: list):
        """A SkelAnimation with its own time samples, `(time code, key index)`."""
        anim = self._animation(path, rig)
        layer = self.stage.GetRootLayer()
        turns = anim.CreateRotationsAttr().GetPath()
        moves = anim.CreateTranslationsAttr().GetPath()
        with self.Sdf.ChangeBlock():
            for code, k in times:
                layer.SetTimeSample(turns, code, keys[k][0])
                layer.SetTimeSample(moves, code, keys[k][1])
        return anim

    def _animation(self, path: str, rig: dict):
        Vt, Gf = self.Vt, self.Gf
        anim = self.Skel.Animation.Define(self.stage, path)
        anim.CreateJointsAttr(_joint_paths(rig))
        anim.CreateScalesAttr(Vt.Vec3hArray([Gf.Vec3h(1, 1, 1)] * len(rig["names"])))
        return anim

    def animation(self, path: str, rig: dict, clip: tuple, times: list):
        """A person's own SkelAnimation: nothing but which clip to read and when."""
        Vt, Gf = self.Vt, self.Gf
        anim = self._animation(path, rig)
        anim.CreateRotationsAttr()
        anim.CreateTranslationsAttr()
        api = self.Usd.ClipsAPI(anim.GetPrim())
        asset = self.Sdf.AssetPath(clip[0])
        api.SetClipAssetPaths(self.Sdf.AssetPathArray([asset]))
        api.SetClipManifestAssetPath(asset)
        api.SetClipPrimPath("/Anim")
        api.SetClipActive(Vt.Vec2dArray([Gf.Vec2d(0, 0)]))
        api.SetClipTimes(Vt.Vec2dArray([Gf.Vec2d(round(t * FPS, 3), c) for t, c in times]))
        return anim

    # ---- bodies

    def body(self, path: str, samples, seen=None, kinematic: bool = True):
        """An Xform that goes where `samples` [(t, xyz, (w, x, y, z))] say (one: stays)."""
        Geom, Gf = self.Geom, self.Gf
        xform = Geom.Xform.Define(self.stage, path)
        move = xform.AddTranslateOp()
        turn = xform.AddOrientOp()
        for t, p, q in samples:
            when = self.Usd.TimeCode(t * FPS) if len(samples) > 1 else self.Usd.TimeCode.Default()
            move.Set(Gf.Vec3d(*map(float, p)), when)
            turn.Set(Gf.Quatf(*map(float, q)), when)
        if seen and not all(on for _, on in seen):
            shown = xform.CreateVisibilityAttr()
            for t, on in seen:
                shown.Set(Geom.Tokens.inherited if on else Geom.Tokens.invisible, t * FPS)
        if kinematic:
            api = self.Physics.RigidBodyAPI.Apply(xform.GetPrim())
            api.CreateKinematicEnabledAttr(True)
        return xform

    def _collider(self, shape) -> None:
        shape.CreatePurposeAttr(self.Geom.Tokens.guide)       # felt, not seen
        self.Physics.CollisionAPI.Apply(shape.GetPrim())

    def capsule(self, path: str, low: float, high: float) -> None:
        shape = self.Geom.Capsule.Define(self.stage, path)
        length = max(high - low - 2 * CAPSULE_R, 0.0)
        shape.CreateAxisAttr("Z")
        shape.CreateRadiusAttr(CAPSULE_R)
        shape.CreateHeightAttr(length)
        half = length / 2 + CAPSULE_R
        shape.CreateExtentAttr([(-CAPSULE_R, -CAPSULE_R, -half), (CAPSULE_R, CAPSULE_R, half)])
        shape.AddTranslateOp().Set(self.Gf.Vec3d(0, 0, (low + high) / 2))
        self._collider(shape)

    def box(self, path: str, low, high) -> None:
        cube = self.Geom.Cube.Define(self.stage, path)
        cube.CreateSizeAttr(1.0)
        cube.CreateExtentAttr([(-0.5, -0.5, -0.5), (0.5, 0.5, 0.5)])
        cube.AddTranslateOp().Set(self.Gf.Vec3d(*((np.add(low, high)) / 2).tolist()))
        cube.AddScaleOp().Set(self.Gf.Vec3f(*np.subtract(high, low).tolist()))
        self._collider(cube)

    def shared(self, path: str, ref: str, instanceable: bool = True):
        """A child that is a copy of a prototype in this layer."""
        prim = self.stage.DefinePrim(path, "Xform")
        prim.GetReferences().AddInternalReference(ref)
        prim.SetInstanceable(instanceable)
        return prim

    def prototypes(self, scene, root: str) -> dict:
        """A Scene's groups as prototypes under `root`; {group: (path, low, high)}."""
        from .world import _usd_name, part_arrays, texture_info

        self.stage.CreateClassPrim(root)
        out, tiles = {}, texture_info()
        for key in sorted(scene.parts):
            group, cls, material = key
            points, faces, _, _ = part_arrays(scene, key, tiles)
            if not len(faces):
                continue
            path = f"{root}/{_usd_name(group.rsplit('/', 1)[-1])}"
            self.stage.DefinePrim(path, "Xform")
            look = scene.materials[material]
            mesh = self.mesh(self.stage, f"{path}/{_usd_name(cls)}__{_usd_name(material)}",
                             points, faces)
            self.label(mesh.GetPrim(), cls)
            self.bind(mesh, self.surface(self.stage, f"{path}/Looks/{_usd_name(material)}",
                                         look["color"], roughness=look["roughness"],
                                         metallic=look["metallic"]))
            _, low, high = out.get(group.rsplit("/", 1)[-1], (path, points.min(0), points.max(0)))
            out[group.rsplit("/", 1)[-1]] = (path, np.minimum(low, points.min(0)),
                                             np.maximum(high, points.max(0)))
        return out


def _joint_paths(rig: dict) -> list[str]:
    paths = []
    for name, p in zip(rig["names"], rig["parents"], strict=True):
        paths.append(f"{paths[p]}/{name}" if p >= 0 else name)
    return paths


def write_living(path: Path, motion: list, origin, assets: Path, routes: list = (),
                 seconds: float = SECONDS, limit: int | None = None,
                 mode: str = "baked") -> dict | None:
    """`scene.motion` as a USD layer at `path`. None when there is nothing to move."""
    folder = Path(assets) / living.RIGS
    names = living.rig_names(assets)
    walkers = [m for m in motion if m["act"] not in ("car", "animal")]
    cars = [m for m in motion if m["act"] == "car"]
    fauna = [m["animal"] for m in motion if m["act"] == "animal"]
    if not (names and walkers) and not cars and not fauna:
        return None
    if mode not in CLIP_MODES:
        raise ValueError(f"living clips: {mode!r} is not one of {CLIP_MODES}")
    w = _Writer(Path(path), seconds, mode)
    origin = np.asarray(origin, float)
    stage = w.stage
    report = {"seconds": seconds, "clips": mode, "animated": 0, "still": 0,
              "vehicles": len(cars), "animals": len(fauna)}
    if names and walkers:
        _people(w, walkers, origin, folder, names, list(routes), limit, report)
    if cars:
        _vehicles(w, cars, origin, report)
    if fauna:
        _animals(w, fauna, origin, Path(assets) / "wildlife")
    stage.GetRootLayer().Save()
    return report


def _people(w: _Writer, motion: list, origin, folder: Path, names: list, routes: list,
            limit: int | None, report: dict) -> None:
    from types import SimpleNamespace

    from .rigs import clip_info

    manifest = json.loads((folder / "rigs.json").read_text())
    # `living.people` in the frame's place: its seeds decide size and clip, as on the page.
    frame = SimpleNamespace(ox=0.0, oy=0.0, oz=0.0)
    told = living.people(motion, frame)
    motion = [m for m in motion if m["act"] in (
        "walk", "ride", "skate", "wheel", "drive", "stand", "talk", "listen", "sit")]
    moving = _near_routes(motion, routes, limit)
    stage = w.stage
    rides = w.prototypes(living.rides_scene(), "/living/Rides")
    stage.DefinePrim("/living/People", "Scope")
    stage.DefinePrim("/living/Anims", "Scope")
    stage.CreateClassPrim("/living/Still")
    rigs, avatars, clips, stills, facts, wardrobe = {}, set(), {}, {}, {}, {}

    for i, (m, one) in enumerate(zip(motion, told, strict=True)):
        who = m["rig"] if m["rig"] in names else names[i % len(names)]
        if who not in rigs:
            rig = rigs[who] = read_rig(folder / f"person_{who}.glb")
            rig["sit"] = _seat_height(rig)
            known = who in manifest.get("avatars", {})
            facts[who] = {c: clip_info(manifest, who, c) for c in manifest.get("clips", {})
                          if known}
            variants = dyes(who, rig)
            wardrobe[who] = variants, w.photos(who, rig, variants)
        variants, pictures = wardrobe[who]
        dye = nearest_dye(one["seed"], variants) if len(pictures) > 1 else 0
        bag = int(_rnd(one["seed"], 6) * len(BAGS)) if one["bag"] and backpack(rigs[who]) \
            else None
        rig, act = rigs[who], m["act"]
        cast = casting(one, m, rig, facts[who])
        clip, size = cast["clip"], cast["size"]
        c = rig["clips"][clip]
        long = float(lengths(np.asarray(m["pts"], float))[-1]) if m.get("pts") is not None else 0.0
        walking = long > 0.5
        animate = i in moving
        phase = cast["phase"]
        if not animate:
            phase = int(phase * STILL_POSES) / STILL_POSES
        standing, _ = pose(rig, "far" if "far" in rig["meshes"] else "near", clip, phase)
        low, high = float(standing[:, 2].min()) * size, float(standing[:, 2].max()) * size

        # The page's small shifts: the seat onto the bench, a driver into the cart.
        lift, back = 0.0, 0.0
        if act == "sit":
            lift = (m.get("seat") or 0.44) - rig["sit"] * size
        elif act == "drive":
            lift, back = 0.95 - rig["sit"] * size, 0.2
        root = f"/living/People/p{i:04d}"
        seen = None
        if animate and walking:
            samples, seen = walk_samples(m, w.seconds)
            samples = [(t, p - origin, _quat(yaw)) for t, p, yaw in samples]
        else:
            samples = [(0.0, np.asarray(m["xyz"], float) - origin, _quat(m["yaw"]))]
        body = w.body(root, samples, seen, kinematic=animate)
        w.label(body.GetPrim(), "person")
        look = stage.DefinePrim(f"{root}/Look", "Xform")
        look = w.Geom.Xformable(look)
        look.AddTranslateOp().Set(w.Gf.Vec3d(-back, 0, lift))
        look.AddRotateZOp().Set(math.degrees(TURN.get(act, 0.0)))
        look.AddScaleOp().Set(w.Gf.Vec3f(size, size, size))
        if animate:
            if who not in avatars:
                w.avatar(who, rig, pictures if pictures[0] else [None])
                avatars.add(who)
            if (who, clip) not in clips:
                clips[who, clip] = w.clip(who, clip, rig) if w.mode == "clips" else w.keys(c)
            rate, trip, ahead = 1.0 / c["seconds"], None, 0.0
            if walking and cast["stride"]:
                rate = m["speed"] / cast["stride"]
                trip, ahead = long / m["speed"] + m["gap"], m["at"] / m["speed"]
            path = f"/living/Anims/a{i:04d}"
            if w.mode == "clips":
                anim = w.animation(path, rig, clips[who, clip], loop_times(
                    rate, phase, clips[who, clip][1], w.seconds, trip, ahead))
            else:
                anim = w.baked(path, rig, clips[who, clip], baked_times(
                    rate, phase, c["times"] / c["seconds"], w.seconds, trip, ahead,
                    long / m["speed"] if trip else 0.0))
            skin = stage.DefinePrim(f"{root}/Look/Skin", "SkelRoot")
            skin.GetReferences().AddReference(f"./{w.folder.name}/{who}.usdc")
            w.Skel.BindingAPI.Apply(skin).CreateAnimationSourceRel().SetTargets(
                [anim.GetPath()])
            if dye:
                w.rebind(f"{root}/Look/Skin/Mesh", f"{root}/Look/Skin/Skin_{dye}")
            if bag is not None:
                pack = stage.OverridePrim(f"{root}/Look/Skin/Backpack")
                w.Geom.Imageable(pack).CreateVisibilityAttr(w.Geom.Tokens.inherited)
                w.rebind(str(pack.GetPath()), f"{root}/Look/Skin/Bag_{bag}")
            report["animated"] += 1
        else:
            key = f"{who}_{clip}_{int(phase * STILL_POSES)}_{dye}_{'n' if bag is None else bag}"
            if key not in stills:
                stills[key] = _still(w, f"/living/Still/{key}", rig, clip, phase, pictures[dye],
                                     bag)
            w.shared(f"{root}/Look/Body", stills[key])
            report["still"] += 1
        # Upright capsule, feet (or seat) to crown.
        w.capsule(f"{root}/Collider", max(low + lift, 0.0), high + lift)
        kind = RIDES.get(act)
        variants = sorted(k for k in rides if kind and k.startswith(f"ride_{kind}_"))
        if walking and variants:
            path, lo, hi = rides[variants[one["seed"] % len(variants)]]
            w.shared(f"{root}/Ride", path)
            w.box(f"{root}/RideCollider", lo, hi)
    report["avatars"] = len(rigs)


def _still(w: _Writer, path: str, rig: dict, clip: str, phase: float, picture: str | None,
           bag: int | None) -> str:
    """A frozen figure: the far mesh posed once, shared by everyone who stands like it."""
    level = "far" if "far" in rig["meshes"] else "near"
    m = rig["meshes"][level]
    points, normals = pose(rig, level, clip, phase)
    w.stage.DefinePrim(path, "Xform")
    mesh = w.mesh(w.stage, f"{path}/Mesh", points, m["faces"], normals, m["uv"])
    w.label(mesh.GetPrim(), "person")
    w.bind(mesh, w.surface(w.stage, f"{path}/Skin", (0.5, 0.45, 0.4),
                           f"./{w.folder.name}/{picture}" if picture else None))
    if bag is not None:
        pack = backpack(rig)
        spine = rig["names"].index("spine2")
        # Rigid on the upper spine: pose it by posing a one-joint mesh.
        n = len(pack[0])
        joints = np.zeros((n, 4), int)
        joints[:, 0] = spine
        hung = {**rig, "meshes": {"bag": {"points": pack[0], "normals": pack[0],
                                          "joints": joints,
                                          "weights": np.tile((1.0, 0, 0, 0), (n, 1))}}}
        worn = w.mesh(w.stage, f"{path}/Backpack", pose(hung, "bag", clip, phase)[0], pack[1])
        worn.CreateDoubleSidedAttr(True)
        w.label(worn.GetPrim(), "person")
        w.bind(worn, w.surface(w.stage, f"{path}/Bag", _hex(BAGS[bag])))
    return path


def _animals(w: _Writer, animals: list, origin, cache: Path) -> None:
    """Birds, chickens and cats: shared shapes, one moving Xform each. Parts that nod, flap or
    tuck in are turned about their hinges; chickens and cats can be bumped into."""
    from . import wildlife
    from .world import _usd_name, part_arrays, texture_info

    scene, meta = wildlife.models(cache if cache.is_dir() else None)
    Gf, Geom, stage, Sdf, Shade = w.Gf, w.Geom, w.stage, w.Sdf, w.Shade
    stage.CreateClassPrim("/living/Fauna")
    tiles = texture_info()
    stage.DefinePrim("/living/Fauna/Looks", "Scope")
    # one material for every vertex-coloured shape
    paint = Shade.Material.Define(stage, "/living/Fauna/Looks/colours")
    shader = Shade.Shader.Define(stage, "/living/Fauna/Looks/colours/Shader")
    shader.CreateIdAttr("UsdPreviewSurface")
    shader.CreateInput("roughness", Sdf.ValueTypeNames.Float).Set(0.85)
    reader = Shade.Shader.Define(stage, "/living/Fauna/Looks/colours/colour")
    reader.CreateIdAttr("UsdPrimvarReader_float3")
    reader.CreateInput("varname", Sdf.ValueTypeNames.String).Set("displayColor")
    reader.CreateOutput("result", Sdf.ValueTypeNames.Float3)
    shader.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).ConnectToSource(
        reader.ConnectableAPI(), "result")
    shader.CreateOutput("surface", Sdf.ValueTypeNames.Token)
    paint.CreateSurfaceOutput().ConnectToSource(shader.ConnectableAPI(), "surface")

    def pivot(sp, part) -> np.ndarray:
        """A hinge from the page's frame (y up, -z left) to the stage's."""
        x, up, z = meta[sp].get({"body": "hip"}.get(part, part), (0.0, 0.0, 0.0))
        return np.array((x, -z, up), float)

    made: dict = {}
    used = {a["sp"] for a in animals}
    for key in sorted(scene.parts):
        _, cls, material = key
        sp, part = material.rsplit("-", 1)
        if sp not in used:
            continue
        points, faces, uv, shade = part_arrays(scene, key, tiles)
        path = f"/living/Fauna/{_usd_name(sp)}_{part}"
        stage.DefinePrim(path, "Xform")
        low = points - pivot(sp, part)
        mesh = w.mesh(stage, f"{path}/Mesh", low, faces, uv=uv)
        mesh.CreateDoubleSidedAttr(True)
        w.label(mesh.GetPrim(), cls)
        photo = scene.photos.get(scene.materials[material].get("photo"))
        if photo is not None:
            file = f"{_usd_name(material)}.jpg"
            (w.folder / file).write_bytes(photo.jpeg)
            w.bind(mesh, w.surface(stage, f"{path}/Skin", (1, 1, 1), f"./{w.folder.name}/{file}"))
        else:
            colour = mesh.CreateDisplayColorPrimvar(Geom.Tokens.vertex)
            colour.Set(w.Vt.Vec3fArray.FromNumpy(np.ascontiguousarray(shade, np.float32)))
            w.bind(mesh, paint)
        made.setdefault(sp, {})[part] = (path, points.min(0), points.max(0), cls)

    stage.DefinePrim("/living/Animals", "Scope")
    times = np.arange(0, w.seconds + ANIMAL_DT / 2, ANIMAL_DT)
    for n, a in enumerate(animals):
        sp, info = a["sp"], meta[a["sp"]]
        parts = made[sp]
        cls = next(iter(parts.values()))[3]
        states = [animal_state(a, float(t), info) for t in times]
        away = np.array([s is None for s in states])
        if away.all():
            continue
        last = next(s for s in states if s)
        for k, s in enumerate(states):
            states[k] = last = s or last

        def col(name, default=0.0, states=states):
            return np.array([s.get(name, default) for s in states], float)

        stiff = 0.35 if info["cls"] == "chicken" else 1.0     # as the page: scanned necks
        pos = np.c_[col("x"), col("y"), col("z")] - origin
        pos[away, 2] -= BELOW_M
        rows = np.c_[pos, np.unwrap(col("heading")), col("pitch"), col("roll"),
                     col("nod") * stiff, col("look") * stiff, col("tail"), col("flap"),
                     col("fly"), away]
        tol = np.array([0.03, 0.03, 0.02, 0.1, 0.1, 0.1, 0.1, 0.15, 0.1, 0.3, 0.5, 0.5])
        keep = _thin(times, rows, tol)
        root = f"/living/Animals/n{n:03d}"
        solid = cls in ("chicken", "cat")
        seen = [(0.0, not away[0])] + [(float(times[k]), not away[k])
                                       for k in range(1, len(times)) if away[k] != away[k - 1]]
        body = w.body(root, [(float(times[k]), pos[k], _quat(rows[k, 3], 0.0, rows[k, 5]))
                             for k in keep], seen, kinematic=solid)
        w.label(body.GetPrim(), cls)

        def joint(path, at, shape, turns=(), keep=keep):
            """A hinge at `at` under its parent; `turns` = [(op, degrees per sample)]."""
            x = Geom.Xform.Define(stage, path)
            x.AddTranslateOp().Set(Gf.Vec3d(*map(float, at)))
            for axis, value in turns:
                op = getattr(x, f"AddRotate{axis}Op")()
                if np.ptp(value) < 1e-6:
                    op.Set(float(value[0]))
                else:
                    for k in keep:
                        op.Set(float(value[k]), float(times[k]) * FPS)
            if shape:
                w.shared(f"{path}/Shape", shape)
            return x

        def shown(x, on, keep=keep):
            if on.all():
                return
            attr = x.CreateVisibilityAttr()
            for k in [0] + [k for k in range(1, len(on)) if on[k] != on[k - 1]]:
                attr.Set(Geom.Tokens.inherited if on[k] else Geom.Tokens.invisible,
                         float(times[k]) * FPS)

        flying = col("fly") > 0.5
        if "legs" in parts:
            shown(joint(f"{root}/Legs", (0, 0, 0), parts["legs"][0]), ~flying)
        hip = pivot(sp, "body")
        joint(f"{root}/Tilt", hip, parts["body"][0], [("Y", np.degrees(rows[:, 4]))])
        if "head" in parts:
            joint(f"{root}/Tilt/Head", pivot(sp, "head") - hip, parts["head"][0],
                  [("Z", np.degrees(rows[:, 7])), ("Y", np.degrees(rows[:, 6]))])
        if "tail" in parts:
            joint(f"{root}/Tilt/Tail", pivot(sp, "tail") - hip, parts["tail"][0],
                  [("Z", np.degrees(rows[:, 8]))])
        if flying.any():
            flaps = a["act"] in ("circle", "cross")
            for part, sign in (("wing_l", 1.0), ("wing_r", -1.0)):
                if part not in parts:
                    continue
                lift = sign * np.degrees(col("flap")) * 0.95 if flaps else np.zeros(len(times))
                # flapping is sampled on its own: thinning the path would alias it away
                wing = joint(f"{root}/Tilt/{part}", pivot(sp, part) - hip, parts[part][0],
                             [("X", lift)], keep=range(len(times)))
                shown(wing, flying)
        if solid:
            lows = [v[1] for k, v in parts.items() if not k.startswith("wing")]
            highs = [v[2] for k, v in parts.items() if not k.startswith("wing")]
            w.box(f"{root}/Collider", np.min(lows, axis=0), np.max(highs, axis=0))


def _vehicles(w: _Writer, cars: list, origin, report: dict) -> None:
    scene, table = roadmotion.models(np.random.default_rng(7))        # as `write_models`
    used = {c["model"] for c in cars} | {"wl", "wr"}
    scene.parts = {k: v for k, v in scene.parts.items() if k[0].rsplit("/", 1)[1] in used}
    protos = w.prototypes(scene, "/living/Models")
    Gf, Geom, stage = w.Gf, w.Geom, w.stage
    stage.DefinePrim("/living/Cars", "Scope")
    for n, car in enumerate(cars):
        info = table[car["model"]]
        axles = info["axles"]
        front = max((a[0] for a in axles), default=0.0)
        base = front - min((a[0] for a in axles), default=0.0)
        times, rows, seen = drive_samples({**car, "base": base}, w.seconds)
        rows = rows.copy()
        rows[:, :3] -= origin
        root = f"/living/Cars/c{n:03d}"
        body = w.body(root, [(float(t), r[:3], _quat(r[3], r[4], r[5]))
                             for t, r in zip(times, rows, strict=True)], seen)
        w.label(body.GetPrim(), "car")
        w.shared(f"{root}/Body", protos[car["model"]][0])
        k = 0
        for fwd, half, radius in axles:
            for side, y in (("wl", half), ("wr", -half)):
                hub = Geom.Xform.Define(stage, f"{root}/w{k}")
                k += 1
                hub.AddTranslateOp().Set(Gf.Vec3d(fwd, y, radius))
                steer, spin = hub.AddRotateZOp(), hub.AddRotateYOp()
                for t, r in zip(times, rows, strict=True):
                    if fwd == front:
                        steer.Set(float(math.degrees(r[6])), float(t * FPS))
                    spin.Set(float(math.degrees(r[7] / radius)), float(t * FPS))
                size = radius / roadmotion.WHEEL_R
                hub.AddScaleOp().Set(Gf.Vec3f(size, size, size))
                w.shared(f"{root}/w{k - 1}/Wheel", protos[side][0])
        length, width, height = info["size"][:3]
        w.box(f"{root}/Collider", (-length / 2, -width / 2, 0.2), (length / 2, width / 2, height))


def add_living(stage_path: Path, motion: list, origin, assets: Path | None, routes: list = (),
               seconds: float = SECONDS, limit: int | None = None,
               mode: str = "baked") -> dict | None:
    """Write `living.usdc` beside the campus stage and reference it at `/World/living`."""
    from pxr import Usd

    if assets is None:
        return None
    path = Path(stage_path).parent / "living.usdc"
    report = write_living(path, motion, origin, assets, routes, seconds, limit, mode)
    if report is None:
        return None
    stage = Usd.Stage.Open(str(stage_path))
    stage.SetTimeCodesPerSecond(FPS)
    stage.SetStartTimeCode(0)
    stage.SetEndTimeCode(seconds * FPS)
    stage.DefinePrim("/World/living", "Xform").GetReferences().AddReference("./living.usdc")
    stage.GetRootLayer().Save()
    files = [path, *path.with_suffix("").rglob("*")]
    report["bytes"] = sum(f.stat().st_size for f in files if f.is_file())
    return report
