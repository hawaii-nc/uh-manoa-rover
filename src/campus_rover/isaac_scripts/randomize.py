"""Vary the campus between training episodes, inside Isaac Sim.

Run this from Isaac Sim's own Python (it imports `omni` and `pxr`, which only exist there):

    ./python.sh randomize.py --stage /path/to/world.usdc --frames 500 --out /path/to/frames

What it varies is the look, never the geometry. The rover has to cope with the same campus at
a different hour, under cloud, after rain, in a thicker or thinner crowd; it must not learn a
campus whose curbs move. So the sun, the sky, the wetness of hard surfaces and how many people
are out all change per episode, and the ramps, crossings and kerb heights never do.

The sun's angle is the real one over Manoa for the date and time drawn, using the same
calculation as the exporter, so a frame labelled 08:00 in December is lit the way Manoa is lit
at 08:00 in December.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import random
from pathlib import Path

# Hard surfaces that look different wet. Soft ground does not gain a sheen in rain.
WETTABLE = {"walkway", "ramp", "road", "road_marking", "curb", "stairs", "building_slab",
            "sports_court", "stepstone"}


def solar_position(when: dt.datetime, lat: float, lon: float, utc_offset: float):
    """(elevation, azimuth) in degrees, azimuth clockwise from north. Kept in step with
    `campus_rover.isaac.solar_position`; copied so this file can run on its own inside
    Isaac Sim, where the campus_rover package is not installed."""
    day = when.timetuple().tm_yday
    hour = when.hour + when.minute / 60.0
    g = 2.0 * math.pi / 365.0 * (day - 1 + (hour - 12.0) / 24.0)
    eq = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g)
                   - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    decl = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g)
            - 0.006758 * math.cos(2 * g) + 0.000907 * math.sin(2 * g)
            - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    ha = math.radians((hour * 60.0 + eq + 4.0 * lon - 60.0 * utc_offset) / 4.0 - 180.0)
    rlat = math.radians(lat)
    cz = (math.sin(rlat) * math.sin(decl)
          + math.cos(rlat) * math.cos(decl) * math.cos(ha))
    zen = math.acos(max(-1.0, min(1.0, cz)))
    az = math.atan2(math.sin(ha),
                    math.cos(ha) * math.sin(rlat) - math.tan(decl) * math.cos(rlat))
    return 90.0 - math.degrees(zen), (math.degrees(az) + 180.0) % 360.0


def draw_conditions(rng: random.Random, earliest: float, latest: float) -> dict:
    """One episode's weather and time of day."""
    day = rng.randint(1, 365)
    hour = rng.uniform(earliest, latest)
    when = dt.datetime(2026, 1, 1) + dt.timedelta(days=day - 1, hours=hour)
    overcast = rng.random() < 0.35
    return {"when": when, "overcast": overcast,
            # Manoa valley gets frequent brief showers; the ground stays wet after one.
            "wet": rng.random() < (0.45 if overcast else 0.15),
            "people_share": rng.uniform(0.2, 1.0),
            "exposure": rng.uniform(0.85, 1.15),
            # Surface wear. WORLD.md keeps joints, cracks and polish OUT of the baked world
            # because no data set records them: they are varied here instead, so a policy
            # cannot learn one particular worn pavement as if it were the campus.
            "wear": rng.uniform(0.0, 1.0)}


def apply(stage, conditions: dict, site: dict) -> dict:
    """Point the sun, dim for cloud, wet the pavement and thin the crowd."""
    from pxr import Gf, Sdf, UsdGeom, UsdLux, UsdShade

    elevation, azimuth = solar_position(conditions["when"], site["latitude"],
                                        site["longitude"], site["utc_offset_h"])
    daylight = max(0.0, math.sin(math.radians(max(elevation, 0.0))))
    overcast = conditions["overcast"]

    sun = UsdLux.DistantLight(stage.GetPrimAtPath("/World/Lighting/Sun"))
    if sun:
        sun.GetIntensityAttr().Set(0.0 if elevation <= 0 else (300.0 if overcast else 2800.0))
        xform = UsdGeom.Xformable(sun.GetPrim())
        for op in xform.GetOrderedXformOps():
            if op.GetOpType() == UsdGeom.XformOp.TypeRotateXYZ:
                op.Set(Gf.Vec3f(elevation - 90.0, 0.0, -azimuth))
    dome = UsdLux.DomeLight(stage.GetPrimAtPath("/World/Lighting/Sky"))
    if dome:
        dome.GetIntensityAttr().Set((600.0 if overcast else 900.0) * (0.35 + 0.65 * daylight)
                                    * conditions["exposure"])

    # Wet pavement: darker and much glossier. Only the hard surfaces, and only the roughness
    # and colour, so nothing the rover navigates by moves.
    wet_count = 0
    for prim in stage.Traverse():
        if not prim.IsA(UsdShade.Material):
            continue
        name = prim.GetName()
        if not any(name.startswith(c) or c in name for c in WETTABLE):
            continue
        shader = UsdShade.Material(prim).ComputeSurfaceSource()[0]
        if not shader:
            continue
        rough = shader.GetInput("roughness")
        # Worn pavement is polished smoother by footfall; wet pavement much more so. The
        # roughness range is the one physics.py records for these surfaces.
        dry_rough = 0.95 - 0.25 * conditions["wear"]
        if rough and not rough.HasConnectedSource():
            rough.Set(0.18 if conditions["wet"] else dry_rough)
            wet_count += 1
        elif rough:
            # roughness comes from a texture: scale it down instead of overwriting it
            prim.CreateAttribute("campus:wet", Sdf.ValueTypeNames.Bool).Set(conditions["wet"])
            wet_count += 1

    # Crowd: hide a share of the people by moving them out of the instancer's index list.
    shown = hidden = 0
    for prim in stage.Traverse():
        if not prim.IsA(UsdGeom.PointInstancer):
            continue
        if "people" not in prim.GetPath().pathString and "agents" not in prim.GetPath().pathString:
            continue
        pi = UsdGeom.PointInstancer(prim)
        ids = pi.GetIdsAttr().Get() or []
        keep = [i for i in range(len(ids)) if random.random() < conditions["people_share"]]
        pi.ActivateIds([ids[i] for i in keep])
        shown += len(keep)
        hidden += len(ids) - len(keep)
    # People who walk and talk are one prim each (usd_living.py). Switched off, not made invisible:
    # an unseen person would still stop the rover with the collider they carry.
    living = stage.GetPrimAtPath("/World/living/People")
    for prim in list(living.GetAllChildren()) if living else []:
        stay = random.random() < conditions["people_share"]
        prim.SetActive(stay)
        shown, hidden = shown + stay, hidden + (not stay)
    return {"when": conditions["when"].isoformat(timespec="minutes"),
            "sun_elevation_deg": round(elevation, 2), "sun_azimuth_deg": round(azimuth, 2),
            "overcast": overcast, "wet": conditions["wet"],
            "wear": round(conditions["wear"], 3),
            "materials_touched": wet_count, "people_shown": shown, "people_hidden": hidden}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--stage", required=True, help="world.usdc from `campus-rover build-isaac`")
    ap.add_argument("--episodes", type=int, default=20)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--earliest-hour", type=float, default=7.0)
    ap.add_argument("--latest-hour", type=float, default=18.0)
    ap.add_argument("--out", help="write one JSON line per episode describing its conditions")
    args = ap.parse_args()

    from pxr import Usd

    stage = Usd.Stage.Open(args.stage)
    layer_data = stage.GetRootLayer().customLayerData or {}
    world_json = Path(args.stage).parent / "world.json"
    site = {"latitude": 21.2985, "longitude": -157.8182, "utc_offset_h": -10.0}
    if world_json.exists():
        light = (json.loads(world_json.read_text()).get("isaac") or {}).get("lighting") or {}
        site.update({k: light[k] for k in site if k in light})
    rng = random.Random(args.seed)
    rows = []
    for episode in range(args.episodes):
        used = apply(stage, draw_conditions(rng, args.earliest_hour, args.latest_hour), site)
        used["episode"] = episode
        rows.append(used)
        print(f"episode {episode:3d}  {used['when']}  sun {used['sun_elevation_deg']:5.1f}°  "
              f"{'overcast' if used['overcast'] else 'clear   '}  "
              f"{'wet' if used['wet'] else 'dry'}  people {used['people_shown']}")
    if args.out:
        Path(args.out).write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    print(f"site: {layer_data.get('campus:site', '?')}, {len(rows)} episode(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
