"""Read the Mānoa map simulation with the repo's own code and save what the rover's planner needs.

    .venv/bin/python hardware/rover_v6_2/autonomy/manoa_export.py        (the repo's Python, which has campus_rover)

Reads, changes nothing: the surveyed walkway network with the closures and the rover's rules (sites/uh_manoa,
campus_rover.site / planner / crowd), the crowd model's people per 100 m on every walkway at each scenario's time,
the UH routes A, B and AB as the route planner plans them, and the campus-wide grid of what the rover can drive
(cache/traversability.npz, 25 cm) with the lidar ground heights (cache/rasters_corridor.npz, 50 cm).
Writes WORK/autonomy/manoa/: graph.npz, routes.json, grid.npz. These stay out of git like the cache they come from.
"""
import json
import os
import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "src"))
from campus_rover.crowd import CrowdModel  # noqa: E402
from campus_rover.planner import RoutePlanner  # noqa: E402
from campus_rover.schedule import WeekTime  # noqa: E402
from campus_rover.site import load_site  # noqa: E402

OUT = Path(os.environ.get("ROVER_V6_2_WORK", REPO / "out" / "rover_v6_2_work" / "v62")) / "autonomy" / "manoa"
KINDS = ["walkway", "ramp", "crosswalk", "stairs"]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    site = load_site("uh_manoa")
    graph = site.load_graph()
    planner = RoutePlanner.from_site(site)
    crowd = CrowdModel.from_site(site, graph)
    g = graph.g
    names = list(g.nodes)
    idx = {n: i for i, n in enumerate(names)}
    xy = np.array([graph.xy(n) for n in names])
    scen = {}
    for f in sorted((site.root / "scenarios").glob("*.yaml")):
        import yaml
        d = yaml.safe_load(f.read_text())
        scen[d["name"]] = dict(time=d["time"], min=float(d.get("min_people_per_100m", 0.6)), scale=float(d.get("people_scale", 1.0)),
                               surge=crowd.schedule.surge(WeekTime.parse(d["time"])))
    E = []
    for u, v, d in g.edges(data=True):
        walk = not d["closed"] and not (d["kind"] == "crosswalk" and d.get("tier") == "candidate")
        dens = [crowd.density(u, v, WeekTime.parse(s["time"])) for s in scen.values()]
        E.append((idx[u], idx[v], KINDS.index(d["kind"]) if d["kind"] in KINDS else 0, float(d.get("length") or 0), float(d.get("width") or np.nan),
                  planner.passable(d), walk, d.get("zone") == "roadside", *dens))
    E = np.array(E, dtype=float)
    np.savez_compressed(OUT / "graph.npz", xy=xy, u=E[:, 0].astype(int), v=E[:, 1].astype(int), kind=E[:, 2].astype(int), length=E[:, 3], width=E[:, 4],
                        rover_ok=E[:, 5].astype(bool), walk_ok=E[:, 6].astype(bool), roadside=E[:, 7].astype(bool), density=E[:, 8:],
                        scenarios=np.array(list(scen)), kinds=np.array(KINDS))
    routes = {}
    for name, r in site.routes.items():
        try:
            nodes = [site.landmark_nodes(graph)[w] for w in r.waypoints]
            p = planner.plan(nodes, WeekTime.parse("Mon 09:20"))
            routes[name] = dict(label=r.label, xy=[list(graph.xy(n)) for n in p.nodes], metres=round(p.distance_m, 1))
        except Exception as e:  # noqa: BLE001 - a route with no way through is reported, not hidden
            routes[name] = dict(label=r.label, error=str(e))
    json.dump(dict(routes=routes, scenarios=scen, crs=site.raw.get("crs", "EPSG:32604")), open(OUT / "routes.json", "w"), indent=1)
    t = np.load(site.root / "cache" / "traversability.npz")
    h = np.load(site.root / "cache" / "rasters_corridor.npz")
    np.savez_compressed(OUT / "grid.npz", level=t["level"], cls=t["cls"], slope=t["slope"], names=t["names"], x0=t["x0"], y0=t["y0"], res=t["res"],
                        dtm=h["dtm"], hx0=h["x0"], hy0=h["y0"], hres=h["res"])
    print(len(names), "nodes,", len(E), "walkways,", int(E[:, 5].sum()), "the rover may use;", {k: round(v["surge"], 2) for k, v in scen.items()},
          {k: v.get("metres", v.get("error")) for k, v in routes.items()})


if __name__ == "__main__":
    main()
