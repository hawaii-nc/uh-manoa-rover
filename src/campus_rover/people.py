"""People for the crowd, from Microsoft Rocketbox.

Rocketbox is 115 rigged human avatars and 400+ animations for one shared skeleton, released
by Microsoft under the MIT licence. `docs/CAMPUS_3D_PLAN.md` named it as the right source
for people from the start; what blocked it was that the avatars ship as FBX and nothing in
this container could read one. Blender's Python module can, so:

- one avatar is posed by an animation and frozen, because a crowd of T-poses is worse than
  the procedural people it would replace;
- the pose comes from copying the animation rig's bone rotations in **world** space. The
  avatars stand in an A-pose and the animations were authored on a rig in another rest
  pose, so playing an action on the avatar's own bones leaves the arms where they started;
- the result is decimated to a crowd's worth of triangles and the 2k skins are shrunk,
  since a person in a camera image is a few hundred pixels tall at most.

Needs `pip install bpy` and a checkout of https://github.com/microsoft/Microsoft-Rocketbox
(27 GB). Nothing here is committed: the models land in the site's asset cache.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

LICENCE = {"source": "https://github.com/microsoft/Microsoft-Rocketbox", "licence": "MIT",
           "authors": ["Microsoft"],
           "cite": "Gonzalez-Franco et al., The Rocketbox library and the utility of freely "
                   "available rigged avatars, Frontiers in Virtual Reality 2020, "
                   "doi:10.3389/frvir.2020.561558"}

# pose -> (animation folder, file stem without the sex prefix, frame as a % of the clip).
# `xy` animations travel; only the pose is taken, so that does not matter.
POSES = {
    "walk_a": ("all_animations_max_motextr_xy", "walk_neutral_01", 25),
    "walk_b": ("all_animations_max_motextr_xy", "walk_neutral_02", 70),
    "stand": ("all_animations_max_motextr_static", "idle_neutral_01", 50),
    "sit": ("all_animations_max_motextr_static", "sit_chair_idle_neutral_01", 50),
}
# A dozen of the adult avatars, spread across the library for a mix of clothing and skin.
AVATARS = ("Female_Adult_01", "Female_Adult_04", "Female_Adult_08", "Female_Adult_12",
           "Female_Adult_15", "Female_Adult_17", "Male_Adult_02", "Male_Adult_05",
           "Male_Adult_09", "Male_Adult_14", "Male_Adult_18", "Male_Adult_21")
MAX_FACES = 2200
TEXTURE_PX = 512
# The posed GLB is glTF Y-up and the avatar walks along +Z; `from_trimesh` turns that into
# site -Y, and everything placed here faces +X.
TURN_DEG = 90.0


def asset_name(avatar: str, pose: str) -> str:
    """`Female_Adult_01`, `walk_a` -> `person_female_adult_01_walk_a`."""
    return f"person_{avatar.lower()}_{pose}"


def listing() -> dict:
    """asset name -> {avatar, pose}, for every person model this module can make."""
    return {asset_name(a, p): {"avatar": a, "pose": p} for a in AVATARS for p in POSES}


def pose_of(name: str) -> str:
    """What the crowd asks for ("walk", "stand", "sit") out of an asset's name. The walk
    comes in two frames, `walk_a` and `walk_b`; read off the last word alone they were
    filed as poses "a" and "b", which nothing asks for, so every walker in the crowd fell
    back to the procedural figure."""
    pose = next(p for p in POSES if name.endswith(f"_{p}"))
    return pose.split("_")[0]


def convert(checkout: Path, folder: Path, only=None, force: bool = False,
            progress=print) -> dict:  # pragma: no cover - needs bpy and the checkout
    """Pose each avatar and write a GLB per pose into `folder/rocketbox`."""
    assets = Path(checkout) / "Assets"
    if not (assets / "Avatars").is_dir():
        raise SystemExit(f"{checkout} does not look like a Rocketbox checkout "
                         "(no Assets/Avatars)")
    out = Path(folder) / "rocketbox"
    out.mkdir(parents=True, exist_ok=True)
    script = Path(__file__).with_name("rocketbox_pose.py")
    made, missing = {}, []
    for avatar in AVATARS:
        if only and avatar not in only:
            continue
        sex = "m" if avatar.lower().startswith("male") else "f"
        fbx = assets / "Avatars" / "Adults" / avatar / "Export" / f"{avatar}.fbx"
        if not fbx.exists():
            missing.append(avatar)
            continue
        for pose, (where, stem, pct) in POSES.items():
            glb = out / f"{asset_name(avatar, pose)}.glb"
            if glb.exists() and glb.stat().st_size and not force:
                made[glb.stem] = glb
                continue
            anim = assets / "Animations" / where / f"{sex}_{stem}.max.fbx"
            if not anim.exists():
                missing.append(f"{sex}_{stem}")
                continue
            run = subprocess.run(
                [sys.executable, "-I", str(script), str(fbx), str(anim), str(pct),
                 str(glb), str(TEXTURE_PX), str(MAX_FACES)],
                capture_output=True, text=True, timeout=900, check=False)
            line = next((ln for ln in run.stdout.splitlines() if ln.startswith("RESULT ")),
                        None)
            if line is None or not glb.exists():
                progress(f"{glb.stem:<36}failed: {(run.stderr or run.stdout)[-160:]}")
                continue
            info = json.loads(line[len("RESULT "):])
            made[glb.stem] = glb
            progress(f"{glb.stem:<36}{info['faces']:>5} faces, "
                     f"{info['size_xyz_m'][2]:.2f} m tall, {info['bytes'] // 1024:>4} kB")
    # The record says what the folder holds, not what this run happened to ask for: with
    # `--only` the old version rewrote the manifest with that one avatar and dropped the
    # provenance of every model already converted beside it.
    held = sorted(g.stem for g in out.glob("person_*.glb") if g.stat().st_size)
    (out / "people.json").write_text(json.dumps(
        {"models": held, **LICENCE, "max_faces": MAX_FACES,
         "texture_px": TEXTURE_PX, "poses": {k: v[1] for k, v in POSES.items()}}, indent=1))
    built = to_assets(made, Path(folder), progress=progress)
    return {"made": sorted(made), "built": built, "missing": missing, "folder": str(out)}


def to_assets(glbs: dict, folder: Path, progress=print) -> list:  # pragma: no cover - models
    """Turn the posed GLBs into the repo's own asset files, beside the other models."""
    import trimesh

    from .assets import from_trimesh

    done = []
    for name, glb in sorted(glbs.items()):
        scene = trimesh.load(glb)
        meshes = list(scene.dump(concatenate=False)) if hasattr(scene, "dump") else [scene]
        asset = from_trimesh(name, "person", meshes, texture_px=TEXTURE_PX,
                             turn_deg=TURN_DEG,
                             meta={**LICENCE, "pose": pose_of(name),
                                   "note": "posed and frozen from a rigged avatar; "
                                           "see people.py"})
        asset.save(folder)
        done.append(name)
        progress(f"{name:<36}{asset.triangles:>5} triangles, "
                 f"{asset.size[2]:.2f} m tall")
    return done
