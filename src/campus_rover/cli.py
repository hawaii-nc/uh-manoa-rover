"""Command line for the campus-rover pipeline (run `campus-rover --help`)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .planner import NoRouteError, RoutePlanner, compare
from .schedule import WeekTime, parse_hhmm
from .site import DEFAULT_SITES_DIR, Site, list_sites, load_site


def _route_nodes(site: Site, planner: RoutePlanner, route_key: str) -> list[str]:
    if route_key not in site.routes:
        raise SystemExit(f"unknown route {route_key!r}; choose from {sorted(site.routes)}")
    nodes = site.landmark_nodes(planner.graph)
    return [nodes[wp] for wp in site.routes[route_key].waypoints]


def cmd_sites(args) -> int:
    for name in list_sites(args.sites_dir):
        site = load_site(name, args.sites_dir)
        routes = ", ".join(f"{k} ({r.label})" for k, r in site.routes.items())
        print(f"{name}: {site.description}\n  routes: {routes}")
    return 0


def cmd_plan(args) -> int:
    site = load_site(args.site, args.sites_dir)
    planner = RoutePlanner.from_site(site)
    depart = WeekTime.parse(args.time)
    waypoints = _route_nodes(site, planner, args.route)
    try:
        result = compare(planner, waypoints, depart)
    except NoRouteError as e:
        print(f"no route: {e}", file=sys.stderr)
        return 1
    plan = result.chosen
    route = site.routes[args.route]
    print(f"{site.name} · route {route.key}: {route.label}")
    print(f"depart {depart} · class-change surge {site.schedule.surge(depart):.0%}\n")
    print(f"{'segment':<24}{'length':>9}{'crowd/100m':>12}")
    for name, length, density in plan.segments():
        print(f"{name:<24}{length:>8.0f}m{density:>12.1f}")
    print(
        f"\ntotal {plan.distance_m:.0f} m · {plan.duration_s / 60:.1f} min · "
        f"arrive {plan.arrive} · ~{plan.crowd_exposure:.0f} people passed\n"
    )
    for reason in result.reasons:
        print(f"- {reason}")
    if args.plot:
        from .viz import plot_comparison

        out = plot_comparison(planner, result, Path(args.plot), f"{site.name}: {route.label}")
        print(f"\nplot: {out}")
    return 0


def cmd_sweep(args) -> int:
    site = load_site(args.site, args.sites_dir)
    planner = RoutePlanner.from_site(site)
    waypoints = _route_nodes(site, planner, args.route)
    start, end = parse_hhmm(args.start), parse_hhmm(args.end)
    day = WeekTime.parse(f"{args.day} 00:00").day
    print(f"{site.name} · route {args.route} · {args.day} {args.start}-{args.end}\n")
    print(f"{'time':<7}{'surge':>6}{'dist':>7}{'min':>6}{'people':>8}  route")
    labels: dict[tuple[str, ...], str] = {}
    for minute in range(start, end + 1, args.step):
        t = WeekTime.at(day, minute)
        result = compare(planner, waypoints, t)
        plan = result.chosen
        key = tuple(plan.nodes)
        if key not in labels:
            labels[key] = " → ".join(name for name, _, _ in plan.segments())
        tag = "" if result.same_route else "  (detour)"
        print(
            f"{str(t)[4:]:<7}{site.schedule.surge(t):>6.0%}{plan.distance_m:>6.0f}m"
            f"{plan.duration_s / 60:>6.1f}{plan.crowd_exposure:>8.0f}  {labels[key]}{tag}"
        )
    return 0


def cmd_import_osm(args) -> int:  # pragma: no cover - network
    from .osm import fetch_site_graph

    site = load_site(args.site, args.sites_dir)
    graph, missing = fetch_site_graph(site)
    graph.save(site.graph_path)
    print(
        f"wrote {site.graph_path}: {graph.g.number_of_nodes()} nodes, "
        f"{graph.g.number_of_edges()} edges"
    )
    for key in missing:
        print(
            f"warning: no OSM feature named {site.landmarks[key].get('osm_name')!r} ({key}); "
            f"set `node:` for it in site.yaml"
        )
    return 0


def cmd_scan_saved_page(args) -> int:
    from .arcgis import scan_text_for_arcgis

    found: dict[str, list[str]] = {"service_urls": [], "item_ids": [], "portals": []}
    files: list[Path] = []
    for raw in args.paths:
        path = Path(raw)
        files.extend(sorted(p for p in path.rglob("*") if p.is_file()) if path.is_dir() else [path])
    for path in files:
        result = scan_text_for_arcgis(path.read_text(encoding="utf-8", errors="replace"))
        for key, values in result.items():
            found[key].extend(v for v in values if v not in found[key])
    print(f"scanned {len(files)} files")
    for key, title in (
        ("service_urls", "ArcGIS service/layer URLs"),
        ("item_ids", "Web map / item ids"),
        ("portals", "Portals"),
    ):
        print(f"\n{title}: {len(found[key])}")
        for value in found[key]:
            print(f"  {value}")
    if found["item_ids"]:
        print("\nNext: campus-rover discover --webmap <id> [--portal <portal>]")
    if found["service_urls"]:
        print("Next: campus-rover discover --url <.../FeatureServer or .../MapServer>")
    return 0


def cmd_discover(args) -> int:  # pragma: no cover - network
    from .arcgis import list_service_layers, list_webmap_layers

    if args.webmap:
        layers = list_webmap_layers(args.webmap, portal=args.portal)
        for layer in layers:
            print(f"{layer['title']}\n    {layer['url']}")
    else:
        for layer in list_service_layers(args.url):
            print(f"[{layer['id']}] {layer['name']} ({layer['geometryType']})\n    {layer['url']}")
    return 0


def cmd_fetch_layers(args) -> int:  # pragma: no cover - network
    from .arcgis import query_layer, save_geojson
    from .campus_model import layer_path, load_layer_specs

    site = load_site(args.site, args.sites_dir)
    specs = [s for s in load_layer_specs(site) if s.url and (not args.only or s.key in args.only)]
    if not specs:
        print("no layers with a `url:` in layers.yaml (see docs/UH_MAP_MODEL.md)")
        return 1
    for spec in specs:
        path = layer_path(site, spec)
        if path.exists() and not args.force:
            print(f"{spec.key:<28} cached -> {path}")
            continue
        features = query_layer(spec.url, site.crs, where=spec.where, pause_s=0.5)
        save_geojson(features, path, site.crs, spec.url)
        print(f"{spec.key:<28}{len(features):>6} features -> {path}")
    return 0


def cmd_fetch_world_data(args) -> int:  # pragma: no cover - network
    """Download what build-world needs: walkways, roads, off-campus footprints, lidar."""
    import json
    import urllib.request

    from .lidar import rasterize_tiles
    from .overture import fetch_buildings, fetch_segments, segments_to_campus_graph
    from .world import WorldConfig, corridor_bbox

    site = load_site(args.site, args.sites_dir)
    cfg = WorldConfig.from_site(site)
    bbox = tuple(site.raw["graph"]["osm"]["bbox"])
    if cfg.segments and (args.force or not (site.root / cfg.segments).exists()):
        segments = fetch_segments(bbox, site.crs)
        path = site.root / cfg.segments
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(segments))
        print(f"segments   {len(segments):>6} -> {path}")
        if args.force or not site.graph_path.exists():
            graph = segments_to_campus_graph(segments)
            graph.save(site.graph_path)
            print(f"graph      {graph.g.number_of_edges():>6} edges -> {site.graph_path}")
    if cfg.background_buildings and (args.force
                                     or not (site.root / cfg.background_buildings).exists()):
        footprints = fetch_buildings(bbox, site.crs)
        path = site.root / cfg.background_buildings
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(footprints))
        print(f"footprints {len(footprints):>6} -> {path}")
    if cfg.lidar_tiles and cfg.rasters:
        folder = site.root / "cache" / "lidar"
        folder.mkdir(parents=True, exist_ok=True)
        tiles = []
        for url in cfg.lidar_tiles:
            tile = folder / url.rsplit("/", 1)[-1]
            if not tile.exists():
                print(f"downloading {tile.name} ...")
                urllib.request.urlretrieve(url, tile)
            tiles.append(tile)
        model = site.load_model()
        box = corridor_bbox(site, model, cfg)
        rasters = rasterize_tiles(tiles, box, cfg.lidar_res, progress=lambda m: print(f"  {m}"))
        rasters.save(site.root / cfg.rasters)
        print(f"lidar grids {rasters.shape} at {cfg.lidar_res} m -> {site.root / cfg.rasters}")
    if cfg.open_data:
        from .lidar import Rasters
        from .opendata import FT, contour_check, contour_lines, fetch_open_data

        model = site.load_model()
        box = corridor_bbox(site, model, cfg)
        folder = site.root / cfg.open_data
        fetch_open_data(site, box, folder, force=args.force)
        contours = folder / "cch_contours_5ft.json"
        if cfg.rasters and (site.root / cfg.rasters).exists() and contours.exists():
            check = contour_check(Rasters.load(site.root / cfg.rasters),
                                  contour_lines(json.loads(contours.read_text()), "ELEVATION", FT))
            check.pop("levels_m", None)
            print(f"lidar vs. 5 ft contours (before any shift): {check}")
            print("  set world.vertical_shift_m in site.yaml to minus mean_diff_m")
    return 0


def cmd_build_walknet(args) -> int:
    """Build the rover's walkway network from the surveyed walkway polygons."""
    import json

    from .lidar import Rasters
    from .walknet import WalkParams, build_walk_graph, landmark_connectivity
    from .world import WorldConfig, building_polygon, fence_polygons, load_landcover

    site = load_site(args.site, args.sites_dir)
    cfg = WorldConfig.from_site(site)
    rasters = Rasters.load(site.root / cfg.rasters)
    if cfg.vertical_shift_m:
        rasters.shift_z(cfg.vertical_shift_m)
    features = load_landcover(site.root / cfg.landcover["file"], cfg.landcover)
    features += fence_polygons(site, cfg)
    by: dict = {}
    for geom, cls, _paint in features:
        by.setdefault(cls, []).append(geom)
    crossings = []
    if cfg.segments and (site.root / cfg.segments).exists():
        crossings = [s["coords"] for s in json.loads((site.root / cfg.segments).read_text())
                     if s.get("subclass") == "crosswalk"]
    bbox = rasters.bounds
    model = site.load_model()
    params = WalkParams(min_width_m=args.min_width)
    found = find_crossings(site, by, bbox, crossings, params)
    graph, rep = build_walk_graph(by, rasters, bbox, crossings, params,
                                  building_polys=[building_polygon(b) for b in model.buildings],
                                  crossings=found)
    out = site.root / "cache" / "graph.walk.yaml"
    out.parent.mkdir(parents=True, exist_ok=True)
    graph.save(out)
    wanted = {site.landmark_label(k): model.find_building(spec["building"])
              for k, spec in site.landmarks.items() if "building" in spec}
    polys = {name: building_polygon(b) for name, b in wanted.items() if b is not None}
    conn = landmark_connectivity(graph, polys)
    print(f"{site.name}: {rep.nodes} nodes, {rep.edges} edges, {rep.length_m / 1000:.1f} km"
          f" -> {out}")
    print(f"  by kind (m): { {k: round(v) for k, v in rep.by_kind.items()} }")
    print(f"  widths p10/p50/p90 (m): {rep.widths} · steeper than 8.3 %: {rep.steep_share:.0%}")
    print(f"  pieces: {rep.components_before_repair} before gap repair, {rep.components_after}"
          f" after ({rep.gap_links} gap links, {rep.gap_length_m:.0f} m; "
          f"{rep.fragments_dropped} fragments dropped)")
    tiers = {t: sum(c.tier == t for c in found) for t in ("confirmed", "marked", "supported",
                                                          "candidate")}
    print(f"  crossings by evidence: {tiers} (candidates are kept but never used for a route)")
    print(f"  stairs {rep.stairs_edges} ({rep.stairs_only_links} join otherwise separate pieces)"
          f" · crosswalks {rep.crosswalks} ({rep.crosswalks_with_curb_cuts} with curb cuts at"
          f" both ends, {rep.crosswalks_unsnapped} not on the network)")
    for name, info in conn["landmarks"].items():
        print(f"  {name}: {info}")
    print(f"  all landmarks in one piece: {conn['all_connected']}")
    return 0


def find_crossings(site, by: dict, bbox, marked, params):
    """Every place a rover could cross a road, by evidence tier, saved to cache/crossings.json."""
    import json

    from shapely.geometry import LineString, box
    from shapely.ops import unary_union

    from .crossings import combine, detect_crossings, from_marked, load_confirmed
    from .walknet import walkable_surface

    region = box(*bbox)
    road = unary_union(by.get("road", [])).intersection(region)
    curbs = unary_union(by["curb"]) if by.get("curb") else None
    ramps = unary_union(by["ramp"]) if by.get("ramp") else None
    names = []
    roads_file = site.root / "cache" / "opendata" / "uh_roads.json"
    if roads_file.exists():
        for f in json.loads(roads_file.read_text()):
            geom = f.get("geometry") or {}
            parts = geom.get("coordinates") or []
            parts = [parts] if geom.get("type") == "LineString" else parts
            names += [(str(f["properties"].get("NAME")), LineString(p)) for p in parts]
    walk = walkable_surface(by, bbox, params)
    found = combine(detect_crossings(walk, road, curbs, ramps, marked, names),
                    from_marked(marked, names, curbs, ramps),
                    load_confirmed(site.root / "crossings.yaml"))
    out = site.root / "cache" / "crossings.json"
    out.write_text(json.dumps([c.to_dict() for c in found]))
    return found


def cmd_build_traversal(args) -> int:
    """Label the ground traversable / conditional / blocked, with a slope and a cost map."""
    from .lidar import Rasters
    from .traversal import (
        Limits,
        build_traversability,
        preview,
        save_grid,
        save_lut,
        summarize,
    )
    from .world import WorldConfig, building_polygon, fence_polygons, load_landcover

    site = load_site(args.site, args.sites_dir)
    cfg = WorldConfig.from_site(site)
    rasters = Rasters.load(site.root / cfg.rasters)
    if cfg.vertical_shift_m:
        rasters.shift_z(cfg.vertical_shift_m)
    model = site.load_model()
    features = load_landcover(site.root / cfg.landcover["file"], cfg.landcover)
    features += fence_polygons(site, cfg)
    discs = [(t.xy[0], t.xy[1], max((t.props.get("trunk_diameter_m") or 0.3) / 2, 0.12) + 0.05)
             for t in model.trees]
    discs += [(p.xy[0], p.xy[1], 0.35) for p in model.props
              if p.cls not in ("vending_machine", "water_refill")]
    grid = build_traversability(features, rasters, rasters.bounds,
                                [building_polygon(b) for b in model.buildings], discs,
                                Limits(args.free_slope, args.blocked_slope, args.rover_radius),
                                res=args.res)
    out = site.root / "cache"
    save_grid(grid, out / "traversability.npz")
    save_lut(out / "traversability.json")
    preview(grid, out / "traversability.png")
    print(f"{site.name}: traversability grid {grid['level'].shape[1]} x {grid['level'].shape[0]}"
          f" cells of {args.res} m -> {out / 'traversability.npz'}")
    print(f"  {summarize(grid)}")
    return 0


def cmd_measure_curbs(args) -> int:
    """Test whether the lidar can resolve curb height (it cannot at UH: see the output)."""
    import json

    import numpy as np
    from shapely.ops import unary_union

    from .ground import CURB_HEIGHT_M, curb_reveal
    from .lidar import rasterize_tiles
    from .world import WorldConfig, load_landcover

    site = load_site(args.site, args.sites_dir)
    cfg = WorldConfig.from_site(site)
    coarse = np.load(site.root / cfg.rasters)
    bbox = (float(coarse["x0"]), float(coarse["y0"]),
            float(coarse["x0"]) + coarse["dtm"].shape[1] * float(coarse["res"]),
            float(coarse["y0"]) + coarse["dtm"].shape[0] * float(coarse["res"]))
    tiles = sorted((site.root / "cache" / "lidar").glob("*.laz"))
    fine = rasterize_tiles(tiles, bbox, 0.25)
    by: dict = {}
    for geom, cls, _paint in load_landcover(site.root / cfg.landcover["file"], cfg.landcover):
        by.setdefault(cls, []).append(geom)
    import shapely

    box = shapely.box(*bbox)
    curbs = [c for c in by["curb"] if c.intersects(box) and c.area > 0.5]
    result = curb_reveal(fine.dtm + cfg.vertical_shift_m, fine.ground_n > 0, fine.x0, fine.y0,
                         fine.res, curbs, unary_union(by["road"]),
                         unary_union(by["walkway"] + by["ramp"]))
    result["assumed_curb_height_m"] = CURB_HEIGHT_M
    out = site.root / "cache" / "measurements.json"
    out.write_text(json.dumps({"curbs": result}, indent=1))
    print(f"{len(curbs)} curb polygons; results -> {out}")
    for key, value in result.items():
        print(f"  {key}: {value}")
    return 0


def cmd_blockers(args) -> int:
    """For a route, list what stops a rover: the least-blocked path and each blocked stretch.
    A building counts as reached when the rover can pull up anywhere within 4 m of its walls."""
    import itertools

    from .planner import landmark_goals

    site = load_site(args.site, args.sites_dir)
    planner = RoutePlanner.from_site(site)
    if args.route not in site.routes:
        raise SystemExit(f"unknown route {args.route!r}; choose from {sorted(site.routes)}")
    goals = landmark_goals(site, planner)
    route = site.routes[args.route]
    print(f"{site.name} · route {route.key}: {route.label}")
    print(f"rover limits: slope <= {planner.params.max_slope:.1%}, stairs "
          f"{'allowed' if planner.params.allow_stairs else 'not allowed'}, closures respected, "
          f"unverified crossings "
          f"{'allowed' if planner.params.allow_candidate_crossings else 'not used'}")
    total = 0
    for a, b in itertools.pairwise(route.waypoints):
        names = f"{site.landmark_label(a)} -> {site.landmark_label(b)}"
        try:
            info = planner.blockers(goals[a], goals[b])
        except NoRouteError as e:
            print(f"\n{names}: NO ROUTE AT ALL, even over impassable ground.\n  {e}")
            total += 1
            continue
        print(f"\n{names}: "
              f"least-blocked path {info['length_m']:.0f} m, "
              f"{len(info['stretches'])} blocked stretch(es)")
        for st in info["stretches"]:
            total += 1
            print(f"  {st['reason']:<12}{st['length_m']:>5.0f} m  from ({st['from'][0]:.0f}, "
                  f"{st['from'][1]:.0f}) to ({st['to'][0]:.0f}, {st['to'][1]:.0f})"
                  f"  steepest {st['max_grade']:.0%}")
    print(f"\n{total} blocked stretch(es) in total" if total else "\nthe route is passable")
    return 0


def cmd_fetch_floorplans(args) -> int:  # pragma: no cover - network
    """Download the published floor-plan PDF for every building on the site."""
    from .floorplans import fetch_plans

    site = load_site(args.site, args.sites_dir)
    model = site.load_model()
    numbers, seen = [], set()
    for b in model.buildings:
        number = str(b.props.get("PROP_NUM") or "").strip()
        if number and number not in seen and (not args.only or number in args.only):
            seen.add(number)
            numbers.append(number)
    folder = site.root / "cache" / "floorplans"
    done = fetch_plans(numbers, folder, force=args.force)
    print(f"{len(done['fetched'])} plan(s) in {folder}, "
          f"{len(done['no_plan'])} building(s) with none published")
    if done["failed"]:
        print(f"  {len(done['failed'])} failed: {', '.join(done['failed'][:12])}")
    print(f"  next: campus-rover build-plans --site {args.site}")
    return 0


def cmd_fetch_photos(args) -> int:  # pragma: no cover - network
    """Cache UH's own photographs of each building, so a reading can be checked."""
    from .photos import fetch

    site = load_site(args.site, args.sites_dir)
    model = site.load_model()
    numbers, seen = [], set()
    for b in model.buildings:
        number = str(b.props.get("PROP_NUM") or "").strip()
        if number and number not in seen and (not args.only or number in args.only):
            seen.add(number)
            numbers.append(number)
    done = fetch(numbers, site.root, force=args.force,
                 progress=(lambda m: print(f"  {m}")) if args.verbose else None)
    print(f"{done['files']} photo(s) of {len(done['photos'])} building(s) in {done['dir']}")
    if done["none"]:
        print(f"  no photograph published for {len(done['none'])}: "
              + " ".join(done["none"][:12]) + (" ..." if len(done["none"]) > 12 else ""))
    print("  these are UH's images: they stay in cache/ and are never committed")
    return 0


def cmd_build_twin(args) -> int:
    """Build every campus building from UH's floor plans and the site's lidar."""
    from .twin import pipeline
    from .twin.workspace import Workspace

    site = load_site(args.site, args.sites_dir)
    ws = Workspace.for_site(site)
    if not ws.footprints_path.exists():
        print(f"no building footprints at {ws.footprints_path}")
        print(f"  run: campus-rover fetch-layers --site {args.site}")
        return 1
    from .twin.terrain import tiles as lidar_tiles
    if not lidar_tiles(ws.root):
        print(f"no lidar tiles in {ws.root / 'cache' / 'lidar'}")
        print(f"  run: campus-rover fetch-world-data --site {args.site}")
        return 1
    numbers = args.only or ws.numbers()
    if args.limit:
        numbers = numbers[: args.limit]
    print(f"{len(numbers)} building(s); plans for "
          f"{sum(1 for n in numbers if ws.has_pdf(n))}; "
          f"frame origin {ws.frame()['origin'][:2]} in {ws.crs}")
    pipeline.run(numbers, ws, redo=args.redo, keep_blend=args.blend,
                 bevel=not args.no_bevel)
    done = pipeline.summarise(ws)
    for status, n in sorted(done["counts"].items(), key=lambda t: -t[1]):
        print(f"  {n:4d}  {status}")
    print(f"{done['total']} built, {done['faces']:,} faces, table in {done['csv']}")
    print(f"  next: campus-rover twin-report --site {args.site}")
    return 0


def cmd_twin_report(args) -> int:
    """Write the QA page: counts, every building, and the overlays worth a look."""
    from .twin.report import write_report
    from .twin.workspace import Workspace

    site = load_site(args.site, args.sites_dir)
    ws = Workspace.for_site(site)
    out = write_report(ws, args.out)
    print(f"{out}")
    return 0


def cmd_twin_preview(args) -> int:
    """Render one or more twin buildings, from the ground or from the air."""
    import subprocess
    import sys as _sys
    from pathlib import Path as _Path

    from .twin.workspace import Workspace

    site = load_site(args.site, args.sites_dir)
    ws = Workspace.for_site(site)
    glbs = [str(ws.out / n / f"{n}.glb") for n in args.only]
    missing = [g for g in glbs if not _Path(g).exists()]
    if missing:
        print(f"not built yet: {', '.join(_Path(m).stem for m in missing)}")
        return 1
    cmd = [_sys.executable, "-I", str(_Path(__file__).parent / "twin" / "preview.py"),
           args.out, "--glb", *glbs, "--samples", str(args.samples),
           "--res", str(args.width), str(args.height), "--lens", str(args.lens)]
    if args.eye:
        cmd += ["--eye", *[str(v) for v in args.eye]]
    if args.look:
        cmd += ["--look", *[str(v) for v in args.look]]
    if args.orbit:
        cmd += ["--orbit", *[str(v) for v in args.orbit]]
    if args.sun:
        cmd += ["--sun", *[str(v) for v in args.sun]]
    # stand the preview's ground at the grade the lidar measured, so the building meets
    # it instead of floating over the base its walls are carried down to
    grade = None
    for n in args.only:
        meta = ws.out / n / "spec.json"
        if meta.exists():
            grade = json.loads(meta.read_text()).get("meta", {}).get("grade")
            if grade is not None:
                break
    if grade is not None:
        cmd += ["--ground", str(grade)]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        print(proc.stderr.strip()[-800:])
        return 1
    print(args.out)
    return 0


def cmd_fetch_people(args) -> int:  # pragma: no cover - network
    """Pose Microsoft Rocketbox avatars into the states the crowd needs."""
    from .people import convert
    from .world import WorldConfig

    site = load_site(args.site, args.sites_dir)
    cfg = WorldConfig.from_site(site)
    folder = site.root / (cfg.assets or "cache/assets")
    done = convert(Path(args.rocketbox), folder, only=args.only, force=args.force)
    print(f"{len(done['built'])} person model(s) in {folder}")
    if done["missing"]:
        print(f"  not found in the checkout: {', '.join(sorted(set(done['missing']))[:8])}")
    return 0


def cmd_build_plans(args) -> int:
    """Fit every cached floor-plan PDF onto its building and save the layouts."""
    import json

    from .lidar import Rasters
    from .plans import build_layout, layout_ok, roof_mask_for
    from .world import WorldConfig, building_polygon

    site = load_site(args.site, args.sites_dir)
    cfg = WorldConfig.from_site(site)
    model = site.load_model()
    rasters = Rasters.load(site.root / cfg.rasters)
    if cfg.vertical_shift_m:
        rasters.shift_z(cfg.vertical_shift_m)
    pdfs = site.root / "cache" / "floorplans"
    out = site.root / (cfg.plans or "cache/plans")
    out.mkdir(parents=True, exist_ok=True)
    x0, y0, x1, y1 = rasters.bounds
    done = good = 0
    best: dict = {}
    for b in model.buildings:
        number = str(b.props.get("PROP_NUM") or "")
        pdf = pdfs / f"{number}.pdf"
        if not number or not pdf.exists() or (args.only and number not in args.only):
            continue
        poly = building_polygon(b)
        c = poly.centroid
        if not (x0 + 5 < c.x < x1 - 5 and y0 + 5 < c.y < y1 - 5):
            continue
        mask, mx, my = roof_mask_for(poly, rasters)
        if not mask.any():
            continue
        layout = build_layout(pdf, number, mask, mx, my, 1.0, (c.x, c.y))
        if layout is None:
            print(f"{number:<7}{b.name[:34]:<36}no layout")
            continue
        # One building can be mapped as several polygons (wings, annexes) that share a
        # number, and each is fitted on its own. Keep the best fit, not the last one: the
        # last was overwriting good layouts for Kuykendall Hall and the Music Complex with
        # a 60-80 m miss on a fragment of the same building.
        q = layout.quality
        rank = (layout_ok(q), q["min_score"])
        if number not in best or rank > best[number][0]:
            best[number] = (rank, layout, b.name or "")
    for number, (rank, layout, name) in sorted(best.items()):
        done += 1
        good += bool(rank[0])
        q = layout.quality
        print(f"{number:<7}{name[:34]:<36}{'OK ' if rank[0] else 'no '} levels {q['levels']}"
              f" score {q['min_score']:.2f} agree {q['min_agreement']:.2f}"
              f" extent {q['extent_error_m']:.0f}m angle {q['angle_deg']:.0f}"
              f" cols {q['column_aligned_sheets']}/{q['column_alignment_needed']}")
        (out / f"{number}.json").write_text(json.dumps(layout.to_json()))
    print(f"{good} of {done} floor-plan layouts are good enough to build from")
    return 0


def cmd_fetch_assets(args) -> int:  # pragma: no cover - network
    from .assets import fetch_assets
    from .world import WorldConfig

    site = load_site(args.site, args.sites_dir)
    cfg = WorldConfig.from_site(site)
    folder = site.root / (cfg.assets or "cache/assets")
    done = fetch_assets(folder, force=args.force)
    cards = len(list(folder.glob("leaf_*.png")))
    print(f"{len(done)} model(s) prepared" if done else "all models already in the cache")
    print(f"{cards} photographed leaf card(s) in {folder}")
    return 0


def cmd_build_isaac(args) -> int:
    """Build the world and write it as a USD stage ready to open in Isaac Sim."""
    import datetime as dt

    import yaml

    from .agents import Scenario
    from .dataset import CameraSpec
    from .world import WorldConfig, build_world, write_world

    site = load_site(args.site, args.sites_dir)
    cfg = WorldConfig.from_site(site)
    assets = site.root / (cfg.assets or "cache/assets")
    scenario = None
    if args.scenario:
        path = site.root / "scenarios" / f"{args.scenario}.yaml"
        scenario = Scenario.from_dict(yaml.safe_load(path.read_text())) if path.exists() \
            else Scenario(name=args.scenario)
    camera = CameraSpec.load(Path(args.camera) if args.camera else site.root / "camera.yaml")
    when = dt.datetime.fromisoformat(args.time)
    world = build_world(site, scenario, args.route, progress=lambda m: print(f"  {m}..."),
                        lite=args.lite, focus_m=args.focus or None)
    out = Path(args.out)
    files = write_world(world, out, usd=True, assets=assets, when=when, sky=args.sky,
                        camera=camera)
    info = world.report["isaac"]
    print(f"  sun {info['lighting']['sun_elevation_deg']}° up, "
          f"{info['lighting']['sun_azimuth_deg']}° from north; sky {args.sky}"
          f"{'' if info['lighting']['hdri'] else ' (no sky image: run fetch-pbr)'}")
    print(f"  materials with colour/normal/roughness: "
          f"{len(info['pbr_materials'])}{'' if info['pbr_materials'] else ' (run fetch-pbr)'}")
    print(f"  {info['instances']} placements in {info['point_instancers']} point instancer(s)")
    if camera.placeholder:
        print("  note: camera.yaml is still a placeholder; the camera prim uses those numbers")
    for name, path in files.items():
        if path.exists() and path.is_file():
            print(f"  {name:<16}{path.stat().st_size / 1e6:>7.1f} MB")
    print(f"isaac: open {files['world.usd']} in Isaac Sim")
    return 0


def cmd_build_rover(args) -> int:
    """Write the rover as a USD articulation that can be driven in Isaac Sim."""
    from .dataset import CameraSpec
    from .rover_usd import RoverSpec, build_rover

    site = load_site(args.site, args.sites_dir) if args.site else None
    camera_file = Path(args.camera) if args.camera else (
        site.root / "camera.yaml" if site else None)
    camera = CameraSpec.load(camera_file)
    spec = RoverSpec()
    if args.mass:
        spec.total_mass_kg, spec.mass_is_measured = args.mass, True
    out = Path(args.out)
    report = build_rover(out, spec, camera=camera)
    print(f"  top speed {report['top_speed_m_s']} m/s, push {report['max_wheel_force_n']} N")
    print(f"  {len(report['joints'])} joints, {len(report['wheels'])} wheels "
          f"({sum(1 for w in report['wheels'] if w['driven'])} driven)")
    if not spec.mass_is_measured:
        print(f"  note: mass {spec.total_mass_kg} kg is an estimate; weigh it and pass --mass")
    if camera.placeholder:
        print("  note: camera.yaml is still a placeholder")
    out.with_suffix(".json").write_text(json.dumps(report, indent=1))
    print(f"rover: {out}  (what it assumes is in {out.with_suffix('.json').name})")
    return 0


def cmd_fetch_pbr(args) -> int:  # pragma: no cover - network
    """Download the colour material sets and the sky image the Isaac Sim export binds."""
    from .isaac import fetch_hdri
    from .pbr import fetch_pbr
    from .world import WorldConfig

    site = load_site(args.site, args.sites_dir)
    cfg = WorldConfig.from_site(site)
    folder = site.root / (cfg.assets or "cache/assets")
    sets = fetch_pbr(folder, res=args.res, force=args.force)
    fetch_hdri(folder, args.sky, res="2k")
    print(f"{len(sets)} material set(s) and the {args.sky} sky are in {folder}")
    return 0


def cmd_view(args) -> int:  # pragma: no cover - serves files until interrupted
    import functools
    import http.server

    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=args.dir)
    with http.server.ThreadingHTTPServer(("127.0.0.1", args.port), handler) as server:
        print(f"viewer: http://127.0.0.1:{args.port}/  (Ctrl+C to stop)")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0


def cmd_build_world(args) -> int:
    import yaml

    from .agents import Scenario
    from .world import build_world, write_world

    site = load_site(args.site, args.sites_dir)
    scenario = None
    if args.scenario:
        path = site.root / "scenarios" / f"{args.scenario}.yaml"
        scenario = Scenario.from_dict(yaml.safe_load(path.read_text())) if path.exists() \
            else Scenario(name=args.scenario)
    world = build_world(site, scenario, args.route, progress=lambda m: print(f"  {m}..."))
    files = write_world(world, Path(args.out), usd=not args.no_usd)
    r = world.report
    campus = [b for b in r["buildings"] if b["campus"]]
    how = {k: sum(b["style_source"] == k for b in r["buildings"])
           for k in ("sheet", "unverified", "procedural")}
    print(f"{site.name}: {r['size_m'][0]} x {r['size_m'][1]} m, ground {r['elevation_m'][0]}"
          f"-{r['elevation_m'][1]} m, lidar: {'yes' if r['lidar'] else 'no (flat)'}")
    print(f"buildings {len(r['buildings'])}: {len(campus)} campus, "
          f"{len(r['buildings']) - len(campus)} other · looks from a style sheet {how['sheet']}, "
          f"plain unverified {how['unverified']}, far background {how['procedural']}"
          f" · doors {sum(b['doors'] for b in r['buildings'])}"
          f" · trees {r['trees']} · props {sum(r['props'].values())}")
    for key, value in (r.get("checks") or {}).items():
        if isinstance(value, dict):
            value = {k: v for k, v in value.items() if k != "levels_m"}
        print(f"  check {key}: {value}")
    print(f"triangles {r['mesh']['triangles']:,} · surfaces {r['surface_share']}")
    if r["agents"]:
        print("agents: " + ", ".join(f"{k} {v}" for k, v in r["agents"].items() if v))
    for name, path in files.items():
        print(f"  {name:<12} {path}  ({path.stat().st_size / 1e6:.1f} MB)")
    return 0


def cmd_build_explorer(args) -> int:
    """Write a folder that opens in a browser: the world split into shareable files, the rover
    network, routes, buildings and a list of things to check against the real campus."""
    import yaml

    from .agents import Scenario
    from .explorer import build_explorer
    from .world import WorldConfig, build_world

    site = load_site(args.site, args.sites_dir)
    assets = site.root / (WorldConfig.from_site(site).assets or "cache/assets")
    scenario = None
    if args.scenario:
        path = site.root / "scenarios" / f"{args.scenario}.yaml"
        scenario = Scenario.from_dict(yaml.safe_load(path.read_text())) if path.exists() \
            else Scenario(name=args.scenario)
    if scenario is not None:
        scenario.people_scale *= args.people_scale
    world = build_world(site, scenario, args.route, progress=lambda m: print(f"  {m}..."),
                        lite=True, focus_m=args.focus)
    files = build_explorer(site, world, Path(args.out), progress=lambda m: print(f"  {m}..."),
                           max_file_mb=args.max_file_mb or (64 if args.hosted else 20),
                           hosted=args.hosted, assets=assets, texture_px=args.texture_px,
                           wall_texture=not args.plain_walls)
    total = 0.0
    for name, path in files.items():
        size = path.stat().st_size / 1e6
        total += size
        print(f"  {name:<24}{size:>7.1f} MB")
    print(f"explorer: {total:.1f} MB in {args.out}  (serve with: campus-rover view --dir "
          f"{args.out} --port 8000)")
    return 0


def cmd_build_unity(args) -> int:
    """Write the world for a game engine: labelled ground, structures and buildings as meshes,
    and every tree, plant, prop and person as a placement the engine dresses with its own model."""
    import yaml

    from .agents import Scenario
    from .unity_export import export_unity
    from .world import build_world

    site = load_site(args.site, args.sites_dir)
    scenario = None
    if args.scenario:
        path = site.root / "scenarios" / f"{args.scenario}.yaml"
        scenario = Scenario.from_dict(yaml.safe_load(path.read_text())) if path.exists() \
            else Scenario(name=args.scenario)
        scenario.people_scale *= args.people_scale
    world = build_world(site, scenario, args.route, progress=lambda m: print(f"  {m}..."),
                        lite=args.lite, focus_m=args.focus or None)
    files = export_unity(site, world, Path(args.out), progress=lambda m: print(f"  {m}..."))
    total = 0.0
    for name, path in files.items():
        size = path.stat().st_size / 1e6
        total += size
        print(f"  {name:<26}{size:>7.1f} MB")
    n = len(json.loads((Path(args.out) / "placements.json").read_text())["placements"])
    print(f"unity export: {total:.1f} MB, {n} placements in {args.out}")
    return 0


def cmd_build_dataset(args) -> int:  # pragma: no cover - drives a browser
    """Render training images along the route with class, traversability and depth labels."""
    from .dataset import CameraSpec, DatasetSpec, build_dataset

    site = load_site(args.site, args.sites_dir)
    camera_file = Path(args.camera) if args.camera else site.root / "camera.yaml"
    camera = CameraSpec.load(camera_file)
    spec = DatasetSpec(frames=args.frames, spacing_m=args.spacing, seed=args.seed,
                       supersample=args.supersample)
    if camera.placeholder:
        print(f"note: the camera in {camera_file} is a placeholder; put the rover's real "
              f"height, tilt, field of view and resolution there")
    out = Path(args.out)
    summary = build_dataset(Path(args.explorer), out, camera, spec, progress=print)
    print(f"dataset: {summary['frames']} frames ({summary['skipped']} skipped) "
          f"{summary['split_counts']} -> {out}")
    return 0


def cmd_build_model(args) -> int:
    site = load_site(args.site, args.sites_dir)
    model = site.load_model()
    if model is None:
        print(f"site {site.name!r} has no layers.yaml", file=sys.stderr)
        return 1
    try:
        graph = site.load_graph()
        landmarks = site.landmark_nodes(graph)
    except FileNotFoundError as e:
        if not args.allow_no_graph:
            raise
        print(f"warning: {e}\n(continuing without walkways)")
        graph, landmarks = None, {}
    print(f"{site.name} map model ({site.crs})")
    for key, n in model.summary().items():
        print(f"  {key:<16}{n:>6}")
    if model.missing_layers:
        print(f"  not downloaded yet: {', '.join(model.missing_layers)}")
    if args.usd:
        from .usd_export import export_usd

        result = export_usd(model, graph, Path(args.usd), site.name, landmarks)
        print(f"usd: {result['path']} (origin offset {result['origin_offset']})")
    if args.plot:
        from .viz import plot_model

        out = plot_model(model, graph, Path(args.plot), f"{site.name}: campus map model", landmarks)
        print(f"plot: {out}")
    return 0


def cmd_reliable(args) -> int:
    """Plan for on-time arrival a set share of runs, using the crowd model's spread and the
    rover's own counts."""
    import numpy as np

    from .reliability import CrowdCounts, Uncertainty, best_departure, plan_reliable

    site = load_site(args.site, args.sites_dir)
    planner = RoutePlanner.from_site(site)
    depart = WeekTime.parse(args.time)
    waypoints = _route_nodes(site, planner, args.route)
    unc = Uncertainty.from_site(site)
    if args.percentile is not None:
        unc.percentile = args.percentile
    if args.samples is not None:
        unc.samples = args.samples
    counts_path = Path(args.counts) if args.counts else site.root / "cache" / "crowd_counts.jsonl"
    counts = CrowdCounts.load(counts_path)
    try:
        if args.wait:
            best, deps = best_departure(planner, waypoints, depart, args.wait, args.step, unc,
                                        counts)
            rp = best.plan
        else:
            rp = plan_reliable(planner, waypoints, depart, unc, counts)
    except NoRouteError as e:
        print(f"no route: {e}", file=sys.stderr)
        return 1
    pct = unc.percentile
    route = site.routes[args.route]
    print(f"{site.name} · route {route.key}: {route.label}")
    print(f"depart {depart} · aim: on time {pct:.0f} runs in 100 · {unc.samples} scenarios · "
          f"{len(counts.counts)} counted passes\n")
    for i, leg in enumerate(rp.legs):
        if len(rp.legs) > 1:
            print(f"leg {i + 1}")
        print(f"  {'route':<46}{'mean':>6}{'p50':>6}{f'p{pct:.0f}':>6}{'people':>8}")
        for j, o in enumerate(leg[:6]):
            mark = "*" if j == 0 else " "
            print(f"{mark} {o.label[:46]:<46}{o.mean_s / 60:>6.1f}{o.q(50) / 60:>6.1f}"
                  f"{o.q(pct) / 60:>6.1f}{np.percentile(o.people, pct):>8.0f}")
    print("  (minutes after departure; people passed on a bad day)\n")
    for reason in rp.reasons():
        print(f"- {reason}")
    if args.wait:
        now_q = deps[0].arrive_q()
        when = depart.plus_seconds(best.wait_min * 60)
        if best.wait_min > 0:
            print(f"- Leave at {when} (wait {best.wait_min:g} min): on time by "
                  f"{depart.plus_seconds(best.arrive_q())} {pct:.0f} runs in 100, vs. "
                  f"{depart.plus_seconds(now_q)} leaving now.")
        else:
            print(f"- Leave now: waiting up to {args.wait:g} min does not arrive sooner "
                  f"{pct:.0f} runs in 100 (by {depart.plus_seconds(now_q)}).")
    print(f"\nAssumed: {unc.describe()}. Counts in {counts_path} replace them walkway by "
          f"walkway.")
    return 0


MODELS_DIR_HELP = "where the models are (default cache/models, or $CAMPUS_ROVER_MODELS)"


def _models_dir(args) -> Path:
    from .rover.models import DEFAULT_MODELS_DIR

    return Path(args.dir) if args.dir else DEFAULT_MODELS_DIR


def cmd_fetch_models(args) -> int:  # pragma: no cover - network
    from .rover.models import MODELS, fetch_models

    keys = args.models or ["dfine_s"]
    if keys == ["all"]:
        keys = list(MODELS)
    for path in fetch_models(keys, _models_dir(args)):
        print(f"  {path}")
    return 0


def cmd_check_cameras(args) -> int:  # pragma: no cover - hardware
    """Stream every camera in camera.yaml at the rover's settings and count what arrives."""
    import time

    from .dataset import CameraSpec
    from .rover.drive import D435iRig, stream_report

    site = load_site(args.site, args.sites_dir)
    cam_path = site.root / "camera.yaml"
    camera = CameraSpec.load(cam_path if cam_path.exists() else None)
    profile = camera.camera_profile()
    if profile is None or profile.driver != "realsense":
        print("camera.yaml: check-cameras is for RealSense cameras (profile d435i)",
              file=sys.stderr)
        return 1
    try:
        rig = D435iRig(camera.rig(), profile)
    except ValueError as e:
        print(e, file=sys.stderr)
        return 1
    try:
        time.sleep(2.0)                       # auto-exposure settles; the first frames are slow
        numbers = rig.frame_numbers(args.seconds)
    finally:
        rig.close()
    rows = stream_report(numbers, args.seconds, profile.fps, rig.usb)
    print(f"{len(rows)} camera(s), {profile.width} x {profile.height} at {profile.fps:g} fps, "
          f"colour and depth, {args.seconds:g} s")
    for r in rows:
        print(f"  {r['camera']:<6} USB {r['usb'] or '?':<4} colour {r['color_fps']:5.1f} fps "
              f"({r['color_lost']} lost)  depth {r['depth_fps']:5.1f} fps "
              f"({r['depth_lost']} lost)  {'ok' if r['ok'] else '; '.join(r['problems'])}")
    return 0 if all(r["ok"] for r in rows) else 2


def cmd_bench_models(args) -> int:  # pragma: no cover - timing, run on the rover
    from .rover.detect import Detector

    for key in args.models or ["dfine_s", "rfdetr_nano"]:
        det = Detector.load(key, _models_dir(args))
        print(json.dumps(det.benchmark(runs=args.runs)))
    return 0


def cmd_drive(args) -> int:
    """Drive a route: in the simulator (--sim), on the bench without the Pi (--dry-run), or
    on the rover."""
    import math

    from .rover.drive import (
        SIM_GNSS_STD_M,
        SimIO,
        build_autopilot,
        run,
        sim_world_for,
        tick_logger,
        week_time_now,
    )
    from .rover.localize import Pose2D

    if args.sim and args.record:
        print("--record keeps real camera frames; the simulator has none (build-dataset makes "
              "simulated training images)", file=sys.stderr)
        return 1
    if args.sim and args.seg:
        print("--seg runs a trained ground model on real camera frames; the simulator draws "
              "no images (drive without --sim, or eval-seg to score it)", file=sys.stderr)
        return 1

    site = load_site(args.site, args.sites_dir)
    depart = WeekTime.parse(args.time) if args.time else week_time_now(site)
    counts = None
    if not args.sim and not args.dry_run:
        counts = Path(args.counts) if args.counts else site.root / "cache" / "crowd_counts.jsonl"
    try:
        setup = build_autopilot(site, args.route, depart, counts_path=counts,
                                clock_week=(lambda: depart) if args.sim else None)
    except (NoRouteError, ValueError) as e:
        print(f"no route: {e}", file=sys.stderr)
        return 1
    ap = setup.autopilot
    if args.heading is not None:                 # compass bearing -> map angle
        x, y = ap.route.xy[0]
        ap.start_pose = Pose2D(x, y, math.radians(90.0 - args.heading))
    print(f"{site.name} · route {args.route} · depart {depart} · "
          f"{setup.plan.chosen.label} ({ap.route.length_m:.0f} m)")
    for reason in setup.plan.reasons():
        print(f"- {reason}")
    log = args.log or str(Path("out") / "runs" / f"{site.name}_{args.route}_"
                          f"{'sim' if args.sim else 'rover'}.jsonl")
    on_tick = tick_logger(Path(log), echo=print, echo_every_s=args.echo_s)
    if args.sim:
        world = sim_world_for(setup, site, depart, seed=args.seed, crowd=not args.no_crowd,
                              obstacle_at=args.obstacle_at,
                              odometry_errors=not args.perfect_odometry,
                              gnss_std_m=None if args.no_gnss else SIM_GNSS_STD_M)
        print(f"simulator: {len(world.walkers)} people on the route's walkways, "
              f"{len(world.boxes)} obstacle(s), {len(world.cameras)} cameras; odometry "
              f"{'exact' if args.perfect_odometry else 'with wheel and gyro errors'}, "
              f"{'no GNSS' if args.no_gnss else f'GNSS +/- {SIM_GNSS_STD_M:g} m'}\n")
        last = run(ap, SimIO(world, odometry=not args.perfect_odometry), max_s=args.max_s,
                   on_tick=on_tick)
        on_tick.close()
        print(f"\n{last.state}: {last.reason}")
        off = (f"{math.dist(world.pose.xy, last.pose.xy):.2f} m"
               if last.pose is not None else "unknown")
        gap = (f"{world.min_person_gap_m:.2f} m" if math.isfinite(world.min_person_gap_m)
               else "none met")
        print(f"{world.t:.0f} s for {world.distance_m:.0f} m; closest to a person "
              f"{gap}; collision: {world.collided or 'none'}; "
              f"new routes: {ap.replans}; GNSS fixes used: {ap.localizer.fixes}; "
              f"where it thought it was at the end: {off} off. Log: {log}")
        return 0 if last.state == "arrived" else 2
    return _drive_rover(args, site, setup, on_tick, log)  # pragma: no cover - hardware


def _drive_rover(args, site, setup, on_tick, log) -> int:  # pragma: no cover - hardware
    from .dataset import CameraSpec
    from .rover.detect import Detector
    from .rover.drive import DEFAULT_PI, STATUS_PORT, D435iRig, GnssReader, RoverIO, UdpLink, run
    from .rover.perception import RigPerception

    cam_path = site.root / "camera.yaml"
    camera = CameraSpec.load(cam_path if cam_path.exists() else None)
    if camera.placeholder:
        print("warning: camera.yaml still holds placeholder mount numbers", file=sys.stderr)
    profile = camera.camera_profile()
    if profile is None or not profile.depth:
        print("camera.yaml: the rover needs a depth camera profile (d435i)", file=sys.stderr)
        return 1
    try:
        detector = Detector.load(args.model, _models_dir(args))
    except (FileNotFoundError, ValueError) as e:
        print(e, file=sys.stderr)
        return 1
    segmenter = None
    if args.seg:
        from .rover.segment import Segmenter

        try:
            segmenter = Segmenter.load(Path(args.seg), engine_cache=_models_dir(args) / "trt")
        except (FileNotFoundError, ValueError) as e:
            print(e, file=sys.stderr)
            return 1
        vh, vw = segmenter.view_hw
        if (vh, vw) != (camera.height, camera.width):
            print(f"{args.seg} was trained on a {vw}x{vh} view; camera.yaml's is "
                  f"{camera.width}x{camera.height}", file=sys.stderr)
            return 1
    try:
        source = D435iRig(camera.rig(), profile)
    except ValueError as e:
        print(e, file=sys.stderr)
        return 1
    link = None
    if not args.dry_run:
        host, _, port = (args.pi or f"{DEFAULT_PI[0]}:{DEFAULT_PI[1]}").partition(":")
        link = UdpLink((host, int(port or DEFAULT_PI[1])), ("", args.listen or STATUS_PORT))
    else:
        setup.autopilot.params.require_status = False
    gnss = GnssReader(args.gnss, site.crs, baud=args.gnss_baud) if args.gnss else None
    io = RoverIO(source, RigPerception(camera, detector, segmenter=segmenter), link, gnss)
    record = None
    if args.record:
        from .rover.drive import FrameRecorder

        folder = site.root / "cache" / "frames" if args.record == "cache" else Path(args.record)
        record = FrameRecorder(folder, every_s=args.record_every)
        print(f"recording a frame from each camera every {args.record_every:g} s into {folder} "
              "(people on campus: keep these on this machine)")

    def tick(t):
        on_tick(t)
        if record is not None:
            record(io.last_frame, t.pose)

    try:
        last = run(setup.autopilot, io, max_s=args.max_s, on_tick=tick)
    finally:
        on_tick.close()
        if record is not None:
            record.close()
            print(f"recorded {record.saved} images")
        source.close()
        if gnss is not None:
            gnss.close()
        if link is not None:
            link.close()
    print(f"\n{last.state}: {last.reason}. Log: {log}")
    return 0 if last.state == "arrived" else 2


def cmd_detect(args) -> int:
    """Run the detector on image files and print what it finds (and draw it with --out)."""
    import numpy as np
    from PIL import Image, ImageDraw

    from .rover.detect import Detector

    try:
        det = Detector.load(args.model, _models_dir(args), score_threshold=args.threshold)
    except (FileNotFoundError, ValueError) as e:
        print(e, file=sys.stderr)
        return 1
    for path in args.images:
        img = Image.open(path)
        arr = np.asarray(img.convert("L") if args.mono else img.convert("RGB"))
        found = det(arr)
        print(f"{path}: {len(found)} found")
        for d in found:
            print(f"  {d.kind:<9}{d.name:<14}{d.score:5.2f}  " +
                  " ".join(f"{v:.0f}" for v in d.box))
        if args.out:
            out = Image.fromarray(arr).convert("RGB")
            draw = ImageDraw.Draw(out)
            for d in found:
                draw.rectangle(d.box, outline=(255, 64, 64), width=3)
                draw.text((d.box[0] + 3, d.box[1] + 3), f"{d.kind} {d.score:.2f}",
                          fill=(255, 255, 0))
            Path(args.out).mkdir(parents=True, exist_ok=True)
            out.save(Path(args.out) / (Path(path).stem + "_detect.jpg"))
    return 0


def _frames_dir(site, value: str) -> Path:
    """`cache` is the site's own recording folder (`drive --record cache`)."""
    return site.root / "cache" / "frames" if value == "cache" else Path(value)


def _site_camera(site):
    from .dataset import CameraSpec

    path = site.root / "camera.yaml"
    return CameraSpec.load(path if path.exists() else None)


def _teacher(args, models_dir: Path, threshold: float):
    """The detector for labelling on the PC: the one named, else D-FINE-X when it has been
    fetched (the larger teacher), else the rover's own D-FINE-S."""
    from .rover.detect import Detector

    key = args.detector or ("dfine_x" if (models_dir / "dfine_x.onnx").exists() else "dfine_s")
    return Detector.load(key, models_dir, score_threshold=threshold)


def cmd_label_frames(args) -> int:
    """Label recorded frames from depth, where the rover drove, the map and the detector."""
    from .autolabel import (
        LabelParams,
        MapLevels,
        Recording,
        Sam2Masker,
        label_recording,
        pose_bbox,
    )

    site = load_site(args.site, args.sites_dir)
    camera = _site_camera(site)
    frames = _frames_dir(site, args.frames)
    try:
        rec = Recording.load(frames)
    except FileNotFoundError as e:
        print(e, file=sys.stderr)
        return 1
    params = LabelParams(pose_err_m=args.pose_err)
    map_levels = None
    grid = site.root / "cache" / "traversability.npz"
    bbox = pose_bbox(rec.rows)
    if args.no_map:
        pass
    elif not grid.exists():
        print(f"no {grid} (run `campus-rover build-traversal --site {site.name}`): the map is "
              f"not used, only depth and where the rover drove")
    elif bbox is None:
        print("no site poses in the recording: the map is not used")
    else:
        try:
            map_levels = MapLevels.load(grid, bbox)
        except ValueError as e:
            print(f"map not used: {e}")
    detector = None
    if not args.no_detector:
        try:
            detector = _teacher(args, _models_dir(args), params.det_threshold)
        except (FileNotFoundError, ValueError) as e:
            print(f"{e}\n(or --no-detector: people are then labelled blocked, not dynamic)",
                  file=sys.stderr)
            return 1
    masker = Sam2Masker(args.sam2) if args.sam2 else None  # pragma: no cover - needs SAM 2
    if camera.placeholder:
        print("note: camera.yaml is still a placeholder; the labels use those mounts")
    summary = label_recording(frames, camera, Path(args.out), params, detector, map_levels,
                              masker, check=args.check, limit=args.limit, progress=print)
    sh = summary["mean_shares"]
    print(f"{summary['frames']} frames ({summary['moving_frames']} moving) -> {args.out}: "
          f"{sh['traversable']:.0%} traversable, {sh['conditional']:.0%} conditional, "
          f"{sh['blocked']:.0%} blocked, {sh['dynamic']:.0%} people and vehicles, "
          f"{sh['unknown']:.0%} unknown; splits {summary['split_counts']}")
    print(f"  look through {Path(args.out) / 'check'} before training (README.md says how)")
    return 0


TORCH_HINT = ("install PyTorch with CUDA for your card first (the selector on pytorch.org; on "
              "Windows PyPI's plain `torch` has no CUDA), then `pip install -e \".[train]\"`")


def cmd_train_seg(args) -> int:
    """Train the walkway segmentation and export it for the rover."""
    try:
        from .segtrain import TrainConfig, train
    except ImportError as e:
        print(f"{e}: {TORCH_HINT}", file=sys.stderr)
        return 1
    cfg = TrainConfig(data=args.data or [], real=args.real or [], out=args.out, arch=args.arch,
                      pretrained=not args.no_pretrained, init=args.init, resume=args.resume,
                      real_share=args.real_share, epochs=args.epochs,
                      max_minutes=args.max_minutes, patience=args.patience, batch=args.batch,
                      effective_batch=args.effective_batch, lr=args.lr, workers=args.workers,
                      seed=args.seed, device=args.device, pidnet_repo=args.pidnet_repo,
                      pidnet_weights=args.pidnet_weights, limit=args.limit)
    try:
        info = train(cfg)
    except (FileNotFoundError, ValueError) as e:
        print(e, file=sys.stderr)
        return 1
    val, test = info["val"], info["test"]
    print(f"best epoch {info['best_epoch']}: val mIoU {val['miou']}, blocked called "
          f"traversable {val['blocked_as_traversable']}")
    if test:
        print(f"real test frames: mIoU {test['miou']}, blocked called traversable "
              f"{test['blocked_as_traversable']}")
    print(f"  {Path(args.out) / 'model.onnx'} (+ model.json): copy both to the rover and drive "
          f"with --seg")
    return 0


def cmd_eval_seg(args) -> int:
    """Score an exported segmentation model on a split (ONNX Runtime; no PyTorch needed)."""
    from .rover.segment import evaluate_model

    try:
        s = evaluate_model(Path(args.model), args.data, args.split, args.limit)
    except (FileNotFoundError, ValueError) as e:
        print(e, file=sys.stderr)
        return 1
    print(f"{s['frames']} {args.split} frames: mIoU {s['miou']}, pixel accuracy "
          f"{s['pixel_acc']}, blocked called traversable {s['blocked_as_traversable']}, "
          f"people called traversable {s['dynamic_as_traversable']}")
    for name, v in s["iou"].items():
        print(f"  {name:<12} IoU {'-' if v is None else f'{v:.3f}'}")
    if args.json:
        Path(args.json).write_text(json.dumps(s, indent=1))
    return 0


def cmd_prelabel(args) -> int:
    """Boxes from a teacher detector over recorded frames, for a person to correct."""
    from .autolabel import Recording
    from .detlabel import prelabel

    site = load_site(args.site, args.sites_dir)
    frames = _frames_dir(site, args.frames)
    try:
        Recording.load(frames)
        teacher = _teacher(args, _models_dir(args), args.threshold)
    except (FileNotFoundError, ValueError) as e:
        print(e, file=sys.stderr)
        return 1
    if teacher.model.key != "dfine_x":
        print(f"teaching with {teacher.model.key}; `campus-rover fetch-models dfine_x` gets "
              "the larger teacher (fewer boxes to fix)")
    s = prelabel(frames, _site_camera(site), Path(args.out), teacher, every=args.every,
                 limit=args.limit, progress=print)
    print(f"{s['images']} images, {s['boxes']} boxes {s['by_class']} -> {args.out}; splits "
          f"{s['split_counts']}")
    print(f"  correct them in CVAT or Label Studio on this machine ({Path(args.out)}/README.md)")
    return 0


def cmd_box_dataset(args) -> int:
    """The corrected boxes -> train/valid/test for RF-DETR or D-FINE."""
    from .detlabel import box_dataset

    try:
        s = box_dataset(Path(args.prelabel), Path(args.out),
                        Path(args.corrected) if args.corrected else None, link=args.link)
    except (FileNotFoundError, ValueError) as e:
        print(e, file=sys.stderr)
        return 1
    if not s["corrected"]:
        print("no --corrected file: these are the teacher's boxes, uncorrected")
    print(f"images {s['images']} -> {args.out}")
    for split, c in s["boxes"].items():
        print(f"  {split:<6} " + ", ".join(f"{k} {v}" for k, v in c.items()))
    empty = [k for k, v in s["images"].items() if not v]
    if empty:
        print(f"  no images in {empty}: record more places before training", file=sys.stderr)
        return 2
    return 0


def cmd_eval_boxes(args) -> int:
    """Score a detector on a split of corrected boxes: what it finds and what it makes up."""
    from .detlabel import evaluate_boxes
    from .rover.detect import Detector

    out = []
    for key in args.models or ["dfine_s"]:
        try:
            det = Detector.load(key, _models_dir(args), score_threshold=args.threshold)
            s = evaluate_boxes(det, Path(args.data), args.split, args.iou, args.limit)
        except (FileNotFoundError, ValueError) as e:
            print(e, file=sys.stderr)
            return 1
        out.append(s)
        print(f"{key}: {s['images']} {args.split} images, score >= {args.threshold}, IoU >= "
              f"{args.iou}; {s['false_per_image']} false boxes per image")
        for kind, v in s["classes"].items():
            rec = "-" if v["recall"] is None else f"{v['recall']:.0%}"
            print(f"  {kind:<9} found {v['found']:>4} of {v['truth']:<4} ({rec})  "
                  f"false {v['false']}")
    if args.json:
        Path(args.json).write_text(json.dumps(out, indent=1))
    return 0


def cmd_register_model(args) -> int:
    """Add a detector trained here to the models folder, with its classes and licence."""
    from .detlabel import CLASS_LIST
    from .rover.models import export_info, register_local

    names = [n.strip() for n in args.classes.split(",")] if args.classes else None
    try:
        if names is None and "class_names" not in export_info(Path(args.onnx)):
            names = list(CLASS_LIST)
            print(f"the export does not name its classes: taking {names} (box-dataset's "
                  "category ids, as D-FINE trains with remap_mscoco_category: False)")
        m = register_local(Path(args.onnx), args.key, args.base, names, _models_dir(args),
                           input_hw=(args.input, args.input) if args.input else None,
                           normalize=args.normalize, notes=args.notes or "")
    except (FileNotFoundError, ValueError, RuntimeError) as e:   # ORT's errors are Runtime
        print(e, file=sys.stderr)
        return 1
    print(f"{m.key}: {m.size / 1e6:.1f} MB, classes {list(m.class_names)}, input "
          f"{m.input_hw[1]}x{m.input_hw[0]}, {m.licence} ({m.licence_source})")
    try:
        from .rover.detect import Detector

        det = Detector.load(m.key, _models_dir(args))
        print(f"  reads as a {det.format} export; try it: campus-rover detect --model {m.key} "
              "<a test image>, then drive --model " + m.key)
    except ImportError:  # pragma: no cover - onnxruntime is a dependency
        pass
    except ValueError as e:
        print(f"  but it cannot be run: {e}", file=sys.stderr)
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="campus-rover", description=__doc__)
    p.add_argument("--sites-dir", type=Path, default=DEFAULT_SITES_DIR)
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("sites", help="list sites and routes").set_defaults(func=cmd_sites)

    plan = sub.add_parser("plan", help="plan a route at a given time")
    plan.add_argument("--site", required=True)
    plan.add_argument("--route", required=True)
    plan.add_argument("--time", required=True, help="e.g. 'Mon 09:24'")
    plan.add_argument("--plot", help="write a PNG of the routes and crowd map")
    plan.set_defaults(func=cmd_plan)

    sweep = sub.add_parser("sweep", help="show how the chosen route changes through a day")
    sweep.add_argument("--site", required=True)
    sweep.add_argument("--route", required=True)
    sweep.add_argument("--day", default="Mon")
    sweep.add_argument("--start", default="07:00")
    sweep.add_argument("--end", default="17:00")
    sweep.add_argument("--step", type=int, default=15, help="minutes")
    sweep.set_defaults(func=cmd_sweep)

    rel = sub.add_parser("reliable",
                         help="plan for on-time arrival a set share of runs (crowd spread)")
    rel.add_argument("--site", required=True)
    rel.add_argument("--route", required=True)
    rel.add_argument("--time", required=True, help="e.g. 'Mon 09:24'")
    rel.add_argument("--percentile", type=float, help="on time this share of runs (default 90)")
    rel.add_argument("--samples", type=int, help="scenarios to simulate (default 400)")
    rel.add_argument("--counts", help="the rover's crowd counts (default "
                     "sites/<site>/cache/crowd_counts.jsonl)")
    rel.add_argument("--wait", type=float, default=0,
                     help="also try leaving up to this many minutes later")
    rel.add_argument("--step", type=float, default=1, help="minutes between departures tried")
    rel.set_defaults(func=cmd_reliable)

    fm = sub.add_parser("fetch-models",
                        help="download the rover's open-source vision models (Apache/MIT)")
    fm.add_argument("models", nargs="*", help="keys from rover/models.py, or 'all' "
                    "(default: dfine_s)")
    fm.add_argument("--dir", help=MODELS_DIR_HELP)
    fm.set_defaults(func=cmd_fetch_models)

    bm = sub.add_parser("bench-models", help="time the detectors on this machine (the Jetson)")
    bm.add_argument("models", nargs="*")
    bm.add_argument("--dir", help=MODELS_DIR_HELP)
    bm.add_argument("--runs", type=int, default=50)
    bm.set_defaults(func=cmd_bench_models)

    cc = sub.add_parser("check-cameras", help="on the rover: stream every camera in "
                        "camera.yaml together and count lost frames (USB and power check)")
    cc.add_argument("--site", required=True)
    cc.add_argument("--seconds", type=float, default=60.0)
    cc.set_defaults(func=cmd_check_cameras)

    dt = sub.add_parser("detect", help="run the detector on photos and list what it finds")
    dt.add_argument("images", nargs="+")
    dt.add_argument("--model", default="dfine_s")
    dt.add_argument("--dir", help=MODELS_DIR_HELP)
    dt.add_argument("--threshold", type=float, default=0.4)
    dt.add_argument("--mono", action="store_true",
                    help="feed black and white, as a mono camera (the T265) sees")
    dt.add_argument("--out", help="folder for copies with the boxes drawn")
    dt.set_defaults(func=cmd_detect)

    lf = sub.add_parser("label-frames", help="label recorded frames for segmentation training "
                        "from depth, where the rover drove, the map and the detector")
    lf.add_argument("--site", required=True)
    lf.add_argument("--frames", default="cache",
                    help="the recording (default 'cache': sites/<site>/cache/frames)")
    lf.add_argument("--out", required=True, help="output folder (keep it out of git: people "
                    "are in the frames)")
    lf.add_argument("--detector", help="detector for people and vehicles (default dfine_x if "
                    "fetched, else dfine_s)")
    lf.add_argument("--no-detector", action="store_true")
    lf.add_argument("--dir", help=MODELS_DIR_HELP)
    lf.add_argument("--no-map", action="store_true",
                    help="do not use sites/<site>/cache/traversability.npz")
    lf.add_argument("--pose-err", type=float, default=1.5,
                    help="metres the recorded site pose may be off (default 1.5)")
    lf.add_argument("--sam2", nargs="?", const="facebook/sam2.1-hiera-small",
                    help="grow the labels to each surface's edges with SAM 2 (needs PyTorch "
                    "and `pip install sam2`; default model facebook/sam2.1-hiera-small)")
    lf.add_argument("--check", type=int, default=40,
                    help="overlays to write besides every test frame (default 40)")
    lf.add_argument("--limit", type=int, help="label only the first N frames")
    lf.set_defaults(func=cmd_label_frames)

    ts = sub.add_parser("train-seg", help="train the walkway segmentation on this PC's GPU and "
                        "export it for the rover (needs PyTorch: docs/TRAINING.md)")
    ts.add_argument("--data", action="append", help="simulated dataset folder (build-dataset); "
                    "repeat for several")
    ts.add_argument("--real", action="append", help="real labelled folder (label-frames)")
    ts.add_argument("--out", required=True)
    ts.add_argument("--arch", default="lraspp", choices=["lraspp", "pidnet_s"])
    ts.add_argument("--init", help="start from this checkpoint (e.g. the simulated run's best.pt)")
    ts.add_argument("--resume", action="store_true", help="carry on from --out/last.pt")
    ts.add_argument("--real-share", type=float, default=0.5,
                    help="with both kinds: share of each epoch drawn from real frames")
    ts.add_argument("--epochs", type=int, default=40)
    ts.add_argument("--max-minutes", type=float, help="stop after this long")
    ts.add_argument("--patience", type=int, default=6,
                    help="stop after this many epochs without a better validation score")
    ts.add_argument("--batch", type=int, help="images per step (default: the largest that "
                    "fits the GPU)")
    ts.add_argument("--effective-batch", type=int, default=16,
                    help="gradient accumulation makes the batch up to this")
    ts.add_argument("--lr", type=float, default=5e-4)
    ts.add_argument("--workers", type=int, help="data loading processes (default up to 4)")
    ts.add_argument("--seed", type=int, default=0)
    ts.add_argument("--device", help="cuda or cpu (default: cuda if there is one)")
    ts.add_argument("--no-pretrained", action="store_true",
                    help="no ImageNet backbone (only for tests: it trains far worse)")
    ts.add_argument("--pidnet-repo", help="a checkout of github.com/XuJiacong/PIDNet")
    ts.add_argument("--pidnet-weights", help="PIDNet-S ImageNet weights (from its README)")
    ts.add_argument("--limit", type=int, help="only this many frames per split (a quick try)")
    ts.set_defaults(func=cmd_train_seg)

    es = sub.add_parser("eval-seg", help="score an exported segmentation model on a dataset "
                        "split (no PyTorch needed)")
    es.add_argument("--model", required=True, help="model.onnx (with model.json beside it)")
    es.add_argument("--data", action="append", required=True, help="dataset folder; repeat")
    es.add_argument("--split", default="test", choices=["train", "val", "test"])
    es.add_argument("--limit", type=int)
    es.add_argument("--json", help="also write the scores here")
    es.set_defaults(func=cmd_eval_seg)

    pl = sub.add_parser("prelabel", help="boxes from a big detector over recorded frames, for "
                        "a person to correct (training the rover's five-class detector)")
    pl.add_argument("--site", required=True)
    pl.add_argument("--frames", default="cache",
                    help="the recording (default 'cache': sites/<site>/cache/frames)")
    pl.add_argument("--out", required=True, help="output folder (keep it out of git)")
    pl.add_argument("--detector", help="teacher model key (default dfine_x if fetched, else "
                    "dfine_s)")
    pl.add_argument("--dir", help=MODELS_DIR_HELP)
    pl.add_argument("--threshold", type=float, default=0.3, help="teacher score threshold "
                    "(lower: more boxes to delete, fewer to draw)")
    pl.add_argument("--every", type=int, default=1, help="keep every n-th frame")
    pl.add_argument("--limit", type=int)
    pl.set_defaults(func=cmd_prelabel)

    bd = sub.add_parser("box-dataset", help="corrected boxes -> train/valid/test for RF-DETR "
                        "or D-FINE, split by place")
    bd.add_argument("--prelabel", required=True, help="the folder prelabel wrote")
    bd.add_argument("--corrected", help="the COCO file the labelling tool exported (default: "
                    "the teacher's own boxes, uncorrected)")
    bd.add_argument("--out", required=True)
    bd.add_argument("--link", action="store_true", help="hard-link the images, not copy")
    bd.set_defaults(func=cmd_box_dataset)

    eb = sub.add_parser("eval-boxes", help="score detectors on corrected boxes (box-dataset): "
                        "how many of each class they find, and their false boxes")
    eb.add_argument("models", nargs="*", help="model keys (default dfine_s); several to compare")
    eb.add_argument("--data", required=True, help="the folder box-dataset wrote")
    eb.add_argument("--split", default="test", choices=["train", "valid", "test"])
    eb.add_argument("--threshold", type=float, default=0.4, help="as the rover runs it")
    eb.add_argument("--iou", type=float, default=0.5)
    eb.add_argument("--limit", type=int)
    eb.add_argument("--dir", help=MODELS_DIR_HELP)
    eb.add_argument("--json", help="also write the scores here")
    eb.set_defaults(func=cmd_eval_boxes)

    rm = sub.add_parser("register-model", help="add a detector trained here (ONNX) to the "
                        "models folder, so drive --model and detect --model take it")
    rm.add_argument("onnx")
    rm.add_argument("--key", required=True, help="the name to load it by, e.g. rover5_rfdetr")
    rm.add_argument("--base", required=True, help="the pinned model it was fine-tuned from "
                    "(its licence applies), e.g. rfdetr_nano or dfine_s")
    rm.add_argument("--classes", help="the network's class list by output index, comma "
                    "separated, empty for none (default: the names an RF-DETR export carries, "
                    "else box-dataset's category ids: ',person,wheeled,vehicle,animal,"
                    "obstacle')")
    rm.add_argument("--input", type=int, help="input size in pixels (default: the base's)")
    rm.add_argument("--normalize", action=argparse.BooleanOptionalAction, default=None,
                    help="ImageNet mean/std on the input (default: as the base)")
    rm.add_argument("--notes")
    rm.add_argument("--dir", help=MODELS_DIR_HELP)
    rm.set_defaults(func=cmd_register_model)

    dr = sub.add_parser("drive", help="drive a route: --sim (simulator), --dry-run (bench, "
                        "no Pi), or on the rover")
    dr.add_argument("--site", required=True)
    dr.add_argument("--route", required=True)
    dr.add_argument("--time", help="week time to plan for, e.g. 'Mon 09:20' (default: now, "
                    "in the site's time zone)")
    dr.add_argument("--sim", action="store_true", help="drive in the simulator")
    dr.add_argument("--seed", type=int, default=0, help="simulator: which crowd")
    dr.add_argument("--no-crowd", action="store_true", help="simulator: no people")
    dr.add_argument("--obstacle-at", type=float,
                    help="simulator: a bench-sized box on the route this share of the way")
    dr.add_argument("--perfect-odometry", action="store_true",
                    help="simulator: wheels and gyro without errors (default: 3 %% on the "
                    "wheels, the gyro's drift)")
    dr.add_argument("--no-gnss", action="store_true",
                    help="simulator: no GNSS fixes (default: one a second, +/- 3 m)")
    dr.add_argument("--dry-run", action="store_true",
                    help="rover cameras and planning, but send nothing to the Pi")
    dr.add_argument("--pi", help="the Pi's address host:port (default 192.168.50.2:9100)")
    dr.add_argument("--listen", type=int, help="UDP port for the Pi's status (default 9101)")
    dr.add_argument("--gnss", help="serial port of the GNSS receiver, e.g. /dev/ttyTHS1 (the "
                    "Jetson's header UART) or /dev/ttyACM0 (USB)")
    dr.add_argument("--gnss-baud", type=int, default=38400,
                    help="the receiver's UART rate (default 38400; older u-blox: 9600)")
    dr.add_argument("--heading", type=float,
                    help="compass bearing the rover faces at the start (default: along the "
                    "first walkway)")
    dr.add_argument("--model", default="dfine_s")
    dr.add_argument("--dir", help=MODELS_DIR_HELP)
    dr.add_argument("--counts", help="where crowd counts go (default "
                    "sites/<site>/cache/crowd_counts.jsonl; never written in --sim or "
                    "--dry-run)")
    dr.add_argument("--log", help="run log, one JSON line per cycle (default out/runs/...)")
    dr.add_argument("--record", metavar="DIR", help="on the rover: keep each camera's frame "
                    "every --record-every seconds for training; 'cache' means "
                    "sites/<site>/cache/frames (docs/TRAINING.md)")
    dr.add_argument("--record-every", type=float, default=2.0)
    dr.add_argument("--seg", metavar="MODEL.onnx", help="on the rover: a ground model from "
                    "train-seg (model.onnx with its model.json beside it) marks blocked and "
                    "conditional ground in the front camera, as well as the depth")
    dr.add_argument("--max-s", type=float, help="stop after this many seconds")
    dr.add_argument("--echo-s", type=float, default=30.0, help="seconds between progress lines")
    dr.set_defaults(func=cmd_drive)

    imp = sub.add_parser("import-osm", help="download the site's walkway graph from OSM")
    imp.add_argument("--site", required=True)
    imp.set_defaults(func=cmd_import_osm)

    scan = sub.add_parser(
        "scan-saved-page", help="find ArcGIS layer URLs in a saved copy of the map page"
    )
    scan.add_argument("paths", nargs="+", help="saved .html file and/or its _files folder")
    scan.set_defaults(func=cmd_scan_saved_page)

    disc = sub.add_parser("discover", help="list layers of an ArcGIS service or web map")
    src = disc.add_mutually_exclusive_group(required=True)
    src.add_argument("--url", help=".../FeatureServer or .../MapServer URL")
    src.add_argument("--webmap", help="ArcGIS web map item id")
    disc.add_argument("--portal", default="https://www.arcgis.com")
    disc.set_defaults(func=cmd_discover)

    fetch = sub.add_parser("fetch-layers", help="download the site's map layers (layers.yaml)")
    fetch.add_argument("--site", required=True)
    fetch.add_argument("--only", nargs="*", help="layer keys to fetch")
    fetch.add_argument("--force", action="store_true", help="re-download cached layers")
    fetch.set_defaults(func=cmd_fetch_layers)

    world = sub.add_parser("build-world", help="build the 3D training world (GLB + USD)")
    world.add_argument("--site", required=True)
    world.add_argument("--out", required=True, help="output folder")
    world.add_argument("--scenario", help="add people/bikes/cars from scenarios/<name>.yaml")
    world.add_argument("--route", help="route key that defines the corridor (default: last)")
    world.add_argument("--no-usd", action="store_true", help="skip the USD files")
    world.set_defaults(func=cmd_build_world)

    expl = sub.add_parser("build-explorer",
                          help="build a browser page to walk through the map and check it")
    expl.add_argument("--site", required=True)
    expl.add_argument("--out", required=True, help="output folder")
    expl.add_argument("--scenario", help="add people/bikes/cars from scenarios/<name>.yaml")
    expl.add_argument("--route", help="route key that defines the corridor (default: last)")
    expl.add_argument("--focus", type=float, default=260.0,
                      help="keep only what lies within this many meters of the route (0 = all)")
    expl.add_argument("--people-scale", type=float, default=1.0,
                      help="multiply the crowd (the hosted page has 64 MiB for everything)")
    expl.add_argument("--hosted", action="store_true",
                      help="store the 3D files as base64 text chunks, for page hosts that "
                           "serve only text, images and fonts")
    expl.add_argument("--max-file-mb", type=float,
                      help="largest 3D file to allow (default 20, the page host's limit; 64 "
                           "with --hosted). Raise it for a page you only open locally")
    expl.add_argument("--plain-walls", action="store_true",
                      help="flat colour on the buildings instead of plaster and roof tiles: "
                           "about 30 MB smaller on the UH corridor, for a page to publish")
    expl.add_argument("--texture-px", type=int, default=1024,
                      help="shrink the photographed materials and leaf cards to this many "
                           "pixels on the longest side (default 1024)")
    expl.set_defaults(func=cmd_build_explorer)

    uni = sub.add_parser("build-unity",
                         help="export the world for Unity: labelled meshes + placements to dress")
    uni.add_argument("--site", required=True)
    uni.add_argument("--out", required=True, help="output folder")
    uni.add_argument("--scenario", help="add people/bikes/cars from scenarios/<name>.yaml")
    uni.add_argument("--route", help="route key that defines the corridor (default: last)")
    uni.add_argument("--focus", type=float, default=260.0,
                     help="keep only what lies within this many meters of the route (0 = all)")
    uni.add_argument("--people-scale", type=float, default=1.0, help="multiply the crowd")
    uni.add_argument("--lite", action="store_true",
                     help="textures on the ground only (smaller files)")
    uni.set_defaults(func=cmd_build_unity)

    ds = sub.add_parser("build-dataset",
                        help="render training images with class, traversability and depth labels")
    ds.add_argument("--site", required=True)
    ds.add_argument("--explorer", required=True,
                    help="a folder from build-explorer (not --hosted)")
    ds.add_argument("--out", required=True, help="output folder")
    ds.add_argument("--camera", help="camera yaml (default: sites/<site>/camera.yaml)")
    ds.add_argument("--frames", type=int, default=120)
    ds.add_argument("--spacing", type=float, default=3.0, help="meters between camera positions")
    ds.add_argument("--seed", type=int, default=7)
    ds.add_argument("--supersample", type=int, default=2,
                    help="draw the camera image at this multiple, then shrink (1 = fastest)")
    ds.set_defaults(func=cmd_build_dataset)

    data = sub.add_parser("fetch-world-data",
                          help="download walkways, roads, footprints and lidar for build-world")
    data.add_argument("--site", required=True)
    data.add_argument("--force", action="store_true", help="re-download what is already cached")
    data.set_defaults(func=cmd_fetch_world_data)

    trav = sub.add_parser("build-traversal",
                          help="label ground traversable/conditional/blocked; slope and cost maps")
    trav.add_argument("--site", required=True)
    trav.add_argument("--res", type=float, default=0.5)
    trav.add_argument("--free-slope", type=float, default=0.083, help="grade climbed freely")
    trav.add_argument("--blocked-slope", type=float, default=0.15, help="grade that blocks")
    trav.add_argument("--rover-radius", type=float, default=0.4, help="meters")
    trav.set_defaults(func=cmd_build_traversal)

    curbs = sub.add_parser("measure-curbs",
                           help="check whether the lidar can resolve curb height")
    curbs.add_argument("--site", required=True)
    curbs.set_defaults(func=cmd_measure_curbs)

    block = sub.add_parser("blockers",
                           help="what stops a rover on a route: the least-blocked path")
    block.add_argument("--site", required=True)
    block.add_argument("--route", required=True)
    block.set_defaults(func=cmd_blockers)

    walk = sub.add_parser("build-walknet",
                          help="build the rover's walkway network from the surveyed polygons")
    walk.add_argument("--site", required=True)
    walk.add_argument("--min-width", type=float, default=1.0,
                      help="narrowest strip counted as a path, meters (the rover's width + margin)")
    walk.set_defaults(func=cmd_build_walknet)

    ppl = sub.add_parser("fetch-people",
                         help="pose Microsoft Rocketbox avatars (MIT) for the crowd")
    ppl.add_argument("--site", required=True)
    ppl.add_argument("--rocketbox", required=True,
                     help="a checkout of github.com/microsoft/Microsoft-Rocketbox")
    ppl.add_argument("--only", nargs="*", help="avatar folder names (default: all listed)")
    ppl.add_argument("--force", action="store_true")
    ppl.set_defaults(func=cmd_fetch_people)

    fp = sub.add_parser("fetch-floorplans",
                        help="download UH's published floor-plan PDF for every building")
    fp.add_argument("--site", required=True)
    fp.add_argument("--only", nargs="*", help="building numbers to fetch (default: all)")
    fp.add_argument("--force", action="store_true", help="download again even when cached")
    fp.set_defaults(func=cmd_fetch_floorplans)

    ph = sub.add_parser("fetch-photos",
                        help="cache UH's own photographs of each building")
    ph.add_argument("--site", required=True)
    ph.add_argument("--only", nargs="*", help="building numbers to fetch (default: all)")
    ph.add_argument("--force", action="store_true", help="download again even when cached")
    ph.add_argument("--verbose", action="store_true", help="name each building as it is done")
    ph.set_defaults(func=cmd_fetch_photos)

    twin = sub.add_parser("build-twin",
                          help="build every building from its floor plans and the lidar")
    twin.add_argument("--site", required=True)
    twin.add_argument("--only", nargs="*", help="building numbers to do (default: all)")
    twin.add_argument("--limit", type=int, help="stop after this many buildings")
    twin.add_argument("--redo", action="store_true", help="re-read the PDFs, ignore the cache")
    twin.add_argument("--blend", action="store_true",
                      help="also write a .blend per building, to fix one by hand")
    twin.add_argument("--no-bevel", action="store_true",
                      help="skip the bevel on concrete arrises (faster, flatter)")
    twin.set_defaults(func=cmd_build_twin)

    trep = sub.add_parser("twin-report", help="QA page for the buildings the twin built")
    trep.add_argument("--site", required=True)
    trep.add_argument("--out", default=None, help="where to write it (default: in the cache)")
    trep.set_defaults(func=cmd_twin_report)

    tprev = sub.add_parser("twin-preview", help="render twin buildings with Blender")
    tprev.add_argument("--site", required=True)
    tprev.add_argument("--only", nargs="+", required=True, help="building numbers to render")
    tprev.add_argument("--out", required=True, help="PNG to write")
    tprev.add_argument("--eye", nargs=3, type=float, help="camera position, site metres")
    tprev.add_argument("--look", nargs=3, type=float, help="what it points at")
    tprev.add_argument("--orbit", nargs=3, type=float,
                       metavar=("AZ", "EL", "DIST"), help="or swing round what is loaded")
    tprev.add_argument("--lens", type=float, default=35.0)
    tprev.add_argument("--sun", nargs=2, type=float, metavar=("AZ", "EL"),
                       help="sun azimuth and elevation in degrees (default: Manoa midday)")
    tprev.add_argument("--samples", type=int, default=24)
    tprev.add_argument("--width", type=int, default=1400)
    tprev.add_argument("--height", type=int, default=900)
    tprev.set_defaults(func=cmd_twin_preview)

    plans = sub.add_parser("build-plans",
                           help="fit the cached floor-plan PDFs onto their buildings")
    plans.add_argument("--site", required=True)
    plans.add_argument("--only", nargs="*", help="building numbers to do (default: all cached)")
    plans.set_defaults(func=cmd_build_plans)

    models = sub.add_parser(
        "fetch-assets",
        help="download the free CC0 models and photographed leaf cards (plants, benches, lights)")
    models.add_argument("--site", required=True)
    models.add_argument("--force", action="store_true")
    models.set_defaults(func=cmd_fetch_assets)

    isa = sub.add_parser("build-isaac",
                         help="build the world as a USD stage for Isaac Sim (lights, physics)")
    isa.add_argument("--site", required=True)
    isa.add_argument("--out", required=True, help="output folder")
    isa.add_argument("--scenario", help="add people/bikes/cars from scenarios/<name>.yaml")
    isa.add_argument("--route", help="route key that defines the corridor (default: last)")
    isa.add_argument("--focus", type=float, default=260.0,
                     help="keep only what lies within this many meters of the route (0 = all)")
    isa.add_argument("--time", default="2026-03-21T10:30",
                     help="local Honolulu date and time, for the sun's angle")
    isa.add_argument("--sky", default="partly_cloudy",
                     choices=["partly_cloudy", "clear", "overcast"])
    isa.add_argument("--camera", help="camera file (default: sites/<site>/camera.yaml)")
    isa.add_argument("--lite", action="store_true", help="textures on the ground only")
    isa.set_defaults(func=cmd_build_isaac)

    rov = sub.add_parser("build-rover",
                         help="write the rover as a USD articulation for Isaac Sim")
    rov.add_argument("--out", required=True, help="output .usda or .usdc file")
    rov.add_argument("--site", help="site whose camera.yaml to use")
    rov.add_argument("--camera", help="camera file (overrides --site)")
    rov.add_argument("--mass", type=float, help="measured mass in kg, once you have weighed it")
    rov.set_defaults(func=cmd_build_rover)

    pbr = sub.add_parser(
        "fetch-pbr",
        help="download the CC0 colour material sets and sky image used by the Isaac Sim export")
    pbr.add_argument("--site", required=True)
    pbr.add_argument("--res", default="2k", choices=["1k", "2k", "4k"])
    pbr.add_argument("--sky", default="partly_cloudy",
                     choices=["partly_cloudy", "clear", "overcast"])
    pbr.add_argument("--force", action="store_true")
    pbr.set_defaults(func=cmd_fetch_pbr)

    view = sub.add_parser("view", help="open a built world in the browser viewer")
    view.add_argument("--dir", required=True, help="the folder build-world wrote")
    view.add_argument("--port", type=int, default=8000)
    view.set_defaults(func=cmd_view)

    build = sub.add_parser("build-model", help="build the campus map model; export USD/plot")
    build.add_argument("--site", required=True)
    build.add_argument("--usd", help="write an OpenUSD scene for Isaac Sim (.usda/.usd)")
    build.add_argument("--plot", help="write a top-down PNG of the model")
    build.add_argument(
        "--allow-no-graph",
        action="store_true",
        help="build even if the walkway graph hasn't been imported yet",
    )
    build.set_defaults(func=cmd_build_model)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (FileNotFoundError, KeyError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
