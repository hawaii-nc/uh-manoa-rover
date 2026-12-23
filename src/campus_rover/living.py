"""What moves, handed to the explorer page: the crowd's walks, the people and what they ride.

`agents.populate` fills `scene.motion`; this turns it into the `living` part of `data.json`
(the contract is in `docs/LIVING_CAMPUS.md`) and the files the page's `living/` modules load.
"""

from __future__ import annotations

import json
import shutil
from functools import partial
from pathlib import Path

import numpy as np

RIGS = "rigged"                  # folder in the asset cache (`rigs.py`)
ROBED = ("female_adult_10", "male_adult_19", "male_adult_21")      # avatars in a long robe
ROBED_ONE_IN = 10                # as often as anybody else, they would be a tenth of campus
BAG_SHARE = 0.55                 # of people on foot who carry a backpack: an assumption


def rig_names(assets: Path | None) -> list[str]:
    """The people with a skeleton that are in the asset cache."""
    folder = Path(assets) / RIGS if assets else None
    if folder is None or not (folder / "rigs.json").exists():
        return []
    return sorted(p.stem[len("person_"):] for p in folder.glob("person_*.glb"))


def alive_from(site, assets: Path | None) -> dict | None:
    """What `agents.populate` needs to bring the crowd to life, or None without rigged people."""
    from .motion import free_ground
    from .traversal import load_grid

    names = rig_names(assets)
    if not names:
        return None
    npz = site.root / "cache" / "traversability.npz"
    often = [n for n in names if n not in ROBED] * ROBED_ONE_IN
    return {"rigs": often + [n for n in names if n in ROBED],
            "clear": free_ground(load_grid(npz) if npz.exists() else None)}


def rides_scene():
    """The things people ride, empty, each at the origin facing +x: `ride_<kind>_<n>|...`."""
    from . import agents
    from .meshkit import Scene

    class Same:
        """`rng` for a drawing that picks one paint: the `n`th."""
        def __init__(self, n) -> None:
            self.n = n

        def integers(self, hi, *_):
            return self.n % hi

        def random(self):
            return 0.5

    s = Scene()
    for n in range(5):
        agents.add_bicycle(s, f"ride_bicycle_{n}", 0, 0, 0, 0, Same(n), rider=False)
    agents.add_board(s, "ride_skateboard_0", 0, 0, 0, 0)
    for n in range(3):
        agents.add_wheelchair(s, f"ride_wheelchair_{n}", 0, 0, 0, 0, Same(n), rider=False)
    for n in range(2):
        agents.add_cart(s, f"ride_cart_{n}", 0, 0, 0, 0, Same(n))
    return s


def _cm(pts, frame) -> list:
    """A line as whole centimetres, each point as the step from the one before: small in JSON."""
    ox, oy, oz = frame.ox, frame.oy, frame.oz
    p = np.asarray(pts, float)
    q = np.round(np.column_stack([p[:, 0] - ox, p[:, 2] - oz, oy - p[:, 1]]) * 100).astype(int)
    return np.diff(q, axis=0, prepend=np.zeros((1, 3), int)).ravel().tolist()


def people(motion: list, frame, seed: int = 11) -> list:
    """`scene.motion` as the page takes it (page coordinates, centimetres)."""
    rng = np.random.default_rng(seed)
    out = []
    for m in motion:
        if m["act"] not in ("walk", "ride", "skate", "wheel", "drive", "stand", "talk",
                            "listen", "sit"):
            continue
        one = {"act": m["act"], "rig": m["rig"], "seed": int(rng.integers(1 << 16)),
               "bag": int(m["act"] in ("walk", "stand", "talk", "listen", "ride", "skate")
                          and rng.random() < BAG_SHARE)}
        if m.get("pts") is not None:
            one |= {"pts": _cm(m["pts"], frame), "speed": m["speed"], "at": m["at"],
                    "gap": m["gap"]}
        else:
            one |= {"pts": _cm([m["xyz"]], frame), "yaw": m["yaw"]}
        one |= {k: m[k] for k in ("seat", "table", "group") if m.get(k)}
        out.append(one)
    return out


def write(motion: list, frame, out_dir: Path, assets: Path | None) -> tuple[dict, dict]:
    """(`living` for data.json, files written). Empty when nothing can move."""
    from . import roadmotion, wildlife
    from .world import export_glb

    live, files = {}, {}

    def put(name: str, draw) -> str:
        files[name] = out_dir / name
        draw(files[name])
        return name

    names, crowd = rig_names(assets), people(motion, frame)
    if names and crowd:
        folder = Path(assets) / RIGS
        used = sorted({p["rig"] for p in crowd if p["rig"]})
        live["rigs"] = {
            "files": {n: put(f"rig_{n}.glb", partial(shutil.copy, folder / f"person_{n}.glb"))
                      for n in used},
            "info": json.loads((folder / "rigs.json").read_text())}
        live["rides"] = put("rides.glb", lambda to: export_glb(rides_scene(), to, lite=True))
        live["people"] = crowd
    cars = [m for m in motion if m["act"] == "car"]
    if cars:
        live["vehicles"] = roadmotion.for_page(cars, frame)
        live["vehicle_models"] = put("vehicles.glb", partial(roadmotion.write_models, cars))
    fauna = [m["animal"] for m in motion if m["act"] == "animal"]
    if fauna:
        to = out_dir / "animals.glb"
        live["animal_models"] = wildlife.export_models(to, Path(assets) / "wildlife"
                                                       if assets else None)
        live["animals"], files[to.name] = wildlife.for_page(fauna, frame), to
    return live, files
