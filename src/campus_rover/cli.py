"""Command line for the campus-rover pipeline (run `campus-rover --help`)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .planner import NoRouteError, RoutePlanner, compare, drawn_planner
from .schedule import WeekTime, parse_hhmm
from .site import DEFAULT_SITES_DIR, Site, list_sites, load_site


def _route_nodes(site: Site, planner: RoutePlanner,
                 route_key: str) -> tuple[RoutePlanner, list[str]]:
    """The planner to use for a route and the nodes to stop at. A route somebody drew keeps the
    planner close to the drawing (and to the dashed ways round it)."""
    if route_key not in site.routes:
        raise SystemExit(f"unknown route {route_key!r}; choose from {sorted(site.routes)}")
    if site.routes[route_key].follow:
        return drawn_planner(site, planner, site.routes[route_key])
    nodes = site.landmark_nodes(planner.graph)
    return planner, [nodes[wp] for wp in site.routes[route_key].waypoints]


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
    try:
        planner, waypoints = _route_nodes(site, planner, args.route)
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
    planner, waypoints = _route_nodes(site, planner, args.route)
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
    from .world import WorldConfig, campus_bbox, corridor_bbox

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
    if cfg.lidar_tiles and cfg.rasters and not args.campus:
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
        box = campus_bbox(model) if args.campus else corridor_bbox(site, model, cfg)
        folder = site.root / cfg.open_data
        fetch_open_data(site, box, folder, force=args.force or args.campus)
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

    from .curbs import CURB_MIN_M, load_points, measure_steps
    from .standing import standing
    from .style import Style, load_styles, slug
    from .undercroft import level_terraces
    from .walknet import WalkParams, build_walk_graph, landmark_connectivity
    from .world import (
        WorldConfig,
        building_polygon,
        curb_file,
        fence_polygons,
        load_landcover,
    )

    site = load_site(args.site, args.sites_dir)
    cfg = WorldConfig.from_site(site)
    rasters = cfg.lidar(site.root / cfg.rasters)
    features = load_landcover(site.root / cfg.landcover["file"], cfg.landcover)
    features += fence_polygons(site, cfg)
    model = site.load_model()
    styles = load_styles(site.root / cfg.styles)
    stood = standing(site, cfg, model.buildings, styles, features)
    features += stood
    by: dict = {}
    for geom, cls, _paint in features:
        by.setdefault(cls, []).append(geom)
    crossings, segments = [], []
    if cfg.segments and (site.root / cfg.segments).exists():
        segments = json.loads((site.root / cfg.segments).read_text())
        crossings = [s["coords"] for s in segments if s.get("subclass") == "crosswalk"]
    bbox = rasters.bounds
    params = WalkParams(min_width_m=args.min_width)
    found = find_crossings(site, by, bbox, crossings, params)
    stepped = measure_steps(found, load_points(curb_file(site.root / cfg.rasters)))
    if stepped:
        save_crossings(site, found)
    # What a photograph of each building's ground floor says, so an edge that runs under one
    # records it. Only `enclosed` stops the planner; no photograph is not a no.
    level_terraces(rasters, [(slug(b.name or ""), building_polygon(b)) for b in model.buildings],
                   styles, features)
    corridors = [(building_polygon(b),
                  (styles.get(slug(b.name or "")) or Style(id="")).ground_passage(),
                  b.name) for b in model.buildings]
    graph, rep = build_walk_graph(by, rasters, bbox, crossings, params,
                                  building_polys=[building_polygon(b) for b in model.buildings],
                                  crossings=found, corridors=corridors, segments=segments)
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
    if rep.gap_evidence:
        order = ("on_surface", "footway", "over_grass", "seam", "none")
        says = {"on_surface": "no hole at all: surveyed walkable surface the whole way, so "
                              "this repairs the skeleton and not the survey",
                "footway": "a mapped pedestrian way runs along it",
                "seam": f"a hole under {params.gap_seam_m:.0f} m over nothing mapped: a seam "
                        "in the survey (an assumption)",
                "over_grass": "crosses mapped lawn, gravel or stepping stones",
                "none": "nothing but the two ends lining up"}
        print("  what is behind each gap link (the planner uses them all; this says which to "
              "go and walk):")
        for k in order:
            if rep.gap_evidence.get(k):
                print(f"    {rep.gap_evidence[k]:3d} {k:10s} {says[k]}")
    tiers = {t: sum(c.tier == t for c in found) for t in ("confirmed", "marked", "supported",
                                                          "candidate")}
    print(f"  crossings by evidence: {tiers} (candidates are kept but never used for a route)")
    if stepped:
        high = [c for c in found if c.tier != "candidate" and c.steps_m
                and max(s or 0 for s in c.steps_m) >= CURB_MIN_M]
        print(f"  the lidar measures the curb at {stepped} of them; {len(high)} the planner may "
              f"use have a step of {CURB_MIN_M * 100:.0f} cm or more at an end: go and look")
    for tier in ("confirmed", "marked", "supported", "candidate"):
        why = rep.unsnapped_why.get(tier)
        if not why:
            continue
        lost = sum(why.values())
        mark = "  <-- the best evidence there is" if tier in ("confirmed", "marked") else ""
        print(f"    {lost} {tier} crossing(s) never joined the network{mark}")
        for reason, n in sorted(why.items(), key=lambda kv: -kv[1]):
            print(f"      {n:4d}  {reason}")
    if rep.orphan_pavement_m2:
        a = sorted(rep.orphan_pavement_m2)
        print(f"    the pavement with no path of its own: {len(a)} piece(s), "
              f"{a[0]:.0f}-{a[-1]:.0f} m2, median {a[len(a) // 2]:.0f} m2 "
              f"-- a kerb apron or median the skeleton's min-width erosion removes")
    if stood:
        print(f"  columns that block the walk: {len(stood)}")
    if rep.passages_m:
        print(f"  running under a building (m, by what its photograph says): {rep.passages_m}"
              f" -- only 'enclosed' is refused; 'unknown' means nobody has photographed it")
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

    from shapely.geometry import LineString, Point, box
    from shapely.ops import unary_union

    from .crossings import (
        CrossingParams,
        combine,
        detect_crossings,
        from_marked,
        load_confirmed,
        load_painted,
    )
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
    # HDOT surveyed the painted crossings on the state routes through campus, as polygons:
    # the paint's own footprint, not a centre line. Where one covers a crossing it backs it
    # and gives the real width (campus-rover fetch-world-data).
    surveyed = []
    paint_file = site.root / "cache" / "opendata" / "state_crosswalks.json"
    if paint_file.exists():
        from shapely.geometry import shape

        for f in json.loads(paint_file.read_text()):
            geom = f.get("geometry") or {}
            if geom.get("type") in ("Polygon", "MultiPolygon"):
                poly = shape(geom)
                if poly.is_valid and not poly.is_empty:
                    surveyed.append(poly)
        print(f"  {len(surveyed)} surveyed crosswalk footprint(s) from HDOT")
    walk = walkable_surface(by, bbox, params)
    painted = load_painted(site.root / "crossings.yaml")
    for c in painted:                       # UH's ramps say what a photograph cannot
        for end, attr in ((c.a, "curb_cut_a"), (c.b, "curb_cut_b")):
            if getattr(c, attr) is None and ramps is not None \
                    and ramps.distance(Point(end)) <= CrossingParams().ramp_radius_m:
                setattr(c, attr, True)
                c.evidence.append("ramp")
    found = combine(detect_crossings(walk, road, curbs, ramps, marked, names,
                                     surveyed=surveyed),
                    [*painted, *from_marked(marked, names, curbs, ramps)],
                    load_confirmed(site.root / "crossings.yaml"))
    # A crossing mapped outside the modelled area is a real crossing on a real road, but it
    # is not evidence about this corridor and it can never join this network. Counting one
    # as `marked` overstates what is actually available: UH's own corridor had 36 marked
    # crossings of which 4 were down University Ave and Maile Way, past the edge of the
    # lidar. Drop them, and say so rather than letting them fail silently later.
    from shapely.geometry import Point as _P

    inside = [c for c in found if region.covers(_P(*c.a)) and region.covers(_P(*c.b))]
    outside = [c for c in found if c not in inside]
    if outside:
        by_tier: dict = {}
        for c in outside:
            by_tier.setdefault(c.tier, []).append(c)
        for tier, cs in sorted(by_tier.items()):
            roads = sorted({c.road for c in cs if c.road})
            print(f"  {len(cs)} {tier} crossing(s) dropped: mapped outside the modelled area"
                  + (f" ({', '.join(roads)})" if roads else ""))
    save_crossings(site, inside)
    return inside


def save_crossings(site, found) -> None:
    import json

    out = site.root / "cache" / "crossings.json"
    out.write_text(json.dumps([c.to_dict() for c in found]))


def cmd_build_traversal(args) -> int:
    """Label the ground traversable / conditional / blocked, with a slope and a cost map."""
    from .standing import standing
    from .style import Style, load_styles, slug
    from .traversal import (
        Limits,
        build_traversability,
        preview,
        save_grid,
        save_lut,
        summarize,
    )
    from .undercroft import level_terraces
    from .world import WorldConfig, building_polygon, fence_polygons, load_landcover

    site = load_site(args.site, args.sites_dir)
    cfg = WorldConfig.from_site(site)
    rasters = cfg.lidar(site.root / cfg.rasters)
    model = site.load_model()
    features = load_landcover(site.root / cfg.landcover["file"], cfg.landcover)
    features += fence_polygons(site, cfg)
    discs = [(t.xy[0], t.xy[1], max((t.props.get("trunk_diameter_m") or 0.3) / 2, 0.12) + 0.05)
             for t in model.trees]
    discs += [(p.xy[0], p.xy[1], 0.35) for p in model.props
              if p.cls not in ("vending_machine", "water_refill")]
    # Which buildings have a photograph saying their ground floor is open. Without it the
    # raster would block UH's own surveyed walkway where it runs under a building, which is
    # turning evidence into "no" -- the one thing the project rules forbid.
    styles = load_styles(site.root / cfg.styles)
    features += standing(site, cfg, model.buildings, styles, features)
    open_corridors = [building_polygon(b) for b in model.buildings
                      if (styles.get(slug(b.name or "")) or Style(id="")).ground_passage()
                      == "open"]
    level_terraces(rasters, [(slug(b.name or ""), building_polygon(b)) for b in model.buildings],
                   styles, features)
    grid = build_traversability(features, rasters, rasters.bounds,
                                [building_polygon(b) for b in model.buildings], discs,
                                Limits(args.free_slope, args.blocked_slope, args.rover_radius),
                                res=args.res, open_corridor_polys=open_corridors)
    out = site.root / "cache"
    save_grid(grid, out / "traversability.npz")
    save_lut(out / "traversability.json")
    preview(grid, out / "traversability.png")
    print(f"{site.name}: traversability grid {grid['level'].shape[1]} x {grid['level'].shape[0]}"
          f" cells of {args.res} m -> {out / 'traversability.npz'}")
    print(f"  {summarize(grid)}")
    split = grid.get("surveyed_surface_m2") or {}
    if split:
        print(f"  UH's survey draws {split['surveyed_under_a_footprint']:,.0f} m2 of walking "
              f"surface inside a building footprint: {split['no_building_standing']:,.0f} m2 "
              f"has nothing standing on it (the outline is coarser than the building) and "
              f"{split['photographed_open']:,.0f} m2 is under a ground floor photographed as "
              f"open; the two overlap")
    thin = grid.get("thin_barrier_m2") or {}
    if thin.get("wider_by"):
        print(f"  thin barriers (curb, wall, rock wall, stepstone, stairs): UH surveyed "
              f"{thin['surveyed']:,.0f} m2, the {thin['res_m']} m grid stamps "
              f"{thin['stamped']:,.0f} m2 -- {thin['wider_by']}x, because a 0.15 m curb "
              f"cannot be drawn narrower than a cell. The rover is kept off ground it "
              f"could stand on, never let onto a curb; a finer --res narrows it"
              + (f", and {thin['only_clipped']:,.0f} m2 of it is a cell the barrier only "
                 f"clips" if thin.get("only_clipped") else ""))
    flat = grid.get("grade_on_flat_ground")
    if flat:
        print(f"  grade control: on {flat['m2']:,.0f} m2 of {flat['on'].replace('_', ' ')}, "
              f"built flat to about 1 %, the raster reads a median grade of "
              f"{flat['median_grade']:.1%} and {flat['over_free_slope']:.1%} of cells over the "
              f"{args.free_slope:.1%} limit -- the floor under every grade figure here")
    if thin.get("pieces"):
        print(f"  continuity: {thin['whole']:,} of {thin['pieces']:,} surveyed barrier pieces "
              f"came out as one connected piece of cells, {thin['broken']:,} in more than one "
              f"({thin['breaks']:,} breaks a route could be planned through), "
              f"{thin['vanished']:,} drawn as nothing at all")
    print(f"  {len(open_corridors)} buildings whose photograph puts walkway under them; "
          f"{grid['surveyed_surface_kept_m2']:,.0f} m2 of UH's surveyed walking surface kept "
          f"inside a building footprint")
    return 0


def cmd_read_curbs(args) -> int:  # pragma: no cover - site data
    """Measure the two levels at every road's edge off the lidar's points, and keep them."""
    import numpy as np
    import shapely

    from .align import paint
    from .curbs import BAND_M, read_points, split_sides
    from .world import WorldConfig, curb_file, load_landcover

    site = load_site(args.site, args.sites_dir)
    cfg = WorldConfig.from_site(site)
    source = site.root / (cfg.campus_rasters if args.campus else cfg.rasters)
    rasters = cfg.lidar(source)
    box = shapely.box(*rasters.bounds)
    roads = [shapely.intersection(g.buffer(0), box) for g, cls, _paint in load_landcover(
        site.root / cfg.landcover["file"], cfg.landcover)
        if cls.split(":")[0] == "road" and g.intersects(box)]
    x0, y0, x1, y1 = rasters.bounds
    near = paint([shapely.union_all(roads).boundary.buffer(BAND_M + 0.5)], x0, y0,
                 int(x1 - x0) + 1, int(y1 - y0) + 1, 1.0)
    points = read_points(sorted((site.root / "cache" / "lidar").glob("*.laz")), rasters.bounds,
                         cfg.horizontal_shift_m, cfg.vertical_shift_m, (near, x0, y0, 1.0))
    sides = split_sides(points, rasters, roads)
    out = curb_file(source)
    sides.save(out)
    np.savez_compressed(out.with_name(out.stem + "_points.npz"), at=[x0, y0, 0.0],
                        p=(points - [x0, y0, 0.0]).astype(np.float32))
    rise = (sides.beside - sides.road)[sides.seen]
    print(f"{len(points):,} ground points along {shapely.union_all(roads).length:,.0f} m of road "
          f"edge -> {out}")
    print(f"  both levels seen on {sides.seen.sum() * sides.res ** 2:,.0f} m2; the ground beside "
          f"the road stands {np.median(rise):.3f} m over it (median)")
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
    fine.shift_xy(*cfg.horizontal_shift_m)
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


def cmd_read_beds(args) -> int:  # pragma: no cover - site data
    """Find what grows in the surveyed planting beds, and how tall, and keep it."""
    import numpy as np
    import shapely

    from .beds import read
    from .world import WorldConfig, bed_file, load_landcover

    site = load_site(args.site, args.sites_dir)
    cfg = WorldConfig.from_site(site)
    source = site.root / (cfg.campus_rasters if args.campus else cfg.rasters)
    rasters = cfg.lidar(source)
    box = shapely.box(*rasters.bounds)
    beds = [shapely.intersection(g.buffer(0), box) for g, cls, _paint in load_landcover(
        site.root / cfg.landcover["file"], cfg.landcover) if cls == "planter" and g.intersects(box)]
    found = read(sorted((site.root / "cache" / "lidar").glob("*.laz")), beds, rasters,
                 cfg.horizontal_shift_m, cfg.vertical_shift_m)
    found.save(bed_file(source))
    tall = found.tall
    print(f"{len(beds)} beds: {np.isfinite(tall).sum():,} m2 seen, {(tall > 0).sum():,} planted, "
          f"{np.median(tall[tall > 0]):.2f} m tall in the middle")
    print(f"wrote {bed_file(source)}")
    return 0


def cmd_check_lidar(args) -> int:
    """Measure how far the lidar lies from the site's survey, sideways."""
    from .align import ground_shift, roof_shift
    from .world import WorldConfig, building_polygon, load_landcover

    site = load_site(args.site, args.sites_dir)
    cfg = WorldConfig.from_site(site)
    wide = site.root / cfg.campus_rasters
    rasters = cfg.lidar(wide if wide.exists() else site.root / cfg.rasters)
    by: dict = {}
    for geom, cls, _paint in load_landcover(site.root / cfg.landcover["file"], cfg.landcover):
        by.setdefault(cls, []).append(geom)
    print(f"moved already (world.horizontal_shift_m): {cfg.horizontal_shift_m}")
    print("left to move, by the ground:", ground_shift(rasters, by.get("grass", []),
                                                       by.get("walkway", []) + by.get("road", [])))
    print("left to move, by the roofs: ", roof_shift(
        rasters, [p for p in map(building_polygon, site.load_model().buildings) if p]))
    return 0


def cmd_blockers(args) -> int:
    """For a route, list what stops a rover: the least-blocked path and each blocked stretch.
    A building counts as reached when the rover can pull up anywhere within 4 m of its walls.
    For a route somebody drew, also where the drawing has no walkway under it."""
    from .planner import STRAY_M, route_legs

    site = load_site(args.site, args.sites_dir)
    planner = RoutePlanner.from_site(site)
    if args.route not in site.routes:
        raise SystemExit(f"unknown route {args.route!r}; choose from {sorted(site.routes)}")
    route = site.routes[args.route]
    print(f"{site.name} · route {route.key}: {route.label}")
    print(f"rover limits: slope <= {planner.params.max_slope:.1%}, stairs "
          f"{'allowed' if planner.params.allow_stairs else 'not allowed'}, closures respected, "
          f"unverified crossings "
          f"{'allowed' if planner.params.allow_candidate_crossings else 'not used'}")
    total = 0
    for leg in route_legs(site, planner, route):
        names, info = leg["label"].replace("→", "->"), leg["info"]
        if info is None:
            print(f"\n{names}: NO ROUTE AT ALL, even over impassable ground.\n  {leg['error']}")
            total += 1
            continue
        for st in info.get("strays", ()):
            if st["length_m"] >= STRAY_M:
                print(f"  the drawn line has no usable walkway for {st['length_m']:.0f} m from "
                      f"({st['from'][0]:.0f}, {st['from'][1]:.0f}) to ({st['to'][0]:.0f}, "
                      f"{st['to'][1]:.0f}): the nearest one is up to {st['off_m']:.0f} m off it")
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


def cmd_check_dataset(args) -> int:
    """Check a built dataset holds together before anything trains on it."""
    from .dataset_audit import audit, compare_raster, report

    result = audit(Path(args.dir), sample=args.sample)
    if args.against:
        # The one check that leaves the dataset folder: the planner's own raster, built by
        # different code from the same open data. Reported, not failed: the two legitimately
        # differ round a trunk disc and along a curb edge.
        result["vs_raster"] = compare_raster(Path(args.dir), Path(args.against),
                                             sample=args.sample)
    print(report(result))
    if result["problems"]:
        return 1
    return 0


def cmd_crossings_to_walk(args) -> int:
    """The crossings worth going to stand at, longest detour saved first.

    `blockers` says where a route stops. This says which stop is worth a walk. They are
    different questions: a crossing can be the difference between a 198 m trip and a 1279 m
    one without disconnecting anything, so `blockers` names it and `connecting_options`
    stays silent. Confirming one means walking it and writing what you found into
    `sites/<site>/crossings.yaml`, then rebuilding the network. Nothing here changes a
    crossing's evidence."""
    from .planner import crossings_to_walk, route_legs

    site = load_site(args.site, args.sites_dir)
    planner = RoutePlanner.from_site(site)
    if args.route not in site.routes:
        raise SystemExit(f"unknown route {args.route!r}; choose from {sorted(site.routes)}")
    route = site.routes[args.route]
    to_lonlat = None
    try:                                    # a map pin is worth more than a UTM pair on foot
        from pyproj import Transformer

        to_lonlat = Transformer.from_crs(site.crs, "EPSG:4326", always_xy=True).transform
    except ImportError:
        pass
    print(f"{site.name} \u00b7 route {route.key}: {route.label}")
    found = 0
    for leg in route_legs(site, planner, route):
        names = leg["label"].replace("→", "->")
        rows = crossings_to_walk(planner, leg["srcs"], leg["dsts"], limit=args.limit,
                                 min_saves_m=args.min_saves)
        if not rows:
            print(f"\n{names}: no crossing would shorten this leg")
            continue
        found += len(rows)
        if rows[0]["detour_m"] is None:
            print(f"\n{names}: no passable route at all today;"
                  f" {len(rows)} crossing(s) would make one")
        else:
            print(f"\n{names}: {len(rows)} crossing(s) worth walking (the leg is"
                  f" {rows[0]['detour_m']:.0f} m as the rover may drive it today)")
        for r in rows:
            saves = ("makes the only route" if r["saves_m"] is None
                     else f"saves {r['saves_m']:.0f} m")
            where = f"({r['from'][0]:.0f}, {r['from'][1]:.0f})"
            if to_lonlat:
                mid = ((r["from"][0] + r["to"][0]) / 2.0, (r["from"][1] + r["to"][1]) / 2.0)
                lon, lat = to_lonlat(*mid)
                where = f"{lat:.6f}, {lon:.6f}"
            print(f"  {saves:<22} {r['length_m']:>5.1f} m across {r['road'] or 'an unnamed road'}"
                  f"  at {where}")
            have = ", ".join(r["evidence"]) if r["evidence"] else "nothing mapped at either end"
            same = f"; {r['also_here']} more line(s) at the same spot" if r["also_here"] else ""
            print(f"    {'route becomes':<20} {r['route_m']:.0f} m \u00b7 already mapped: {have}"
                  f" \u00b7 curb cut {'yes' if r['curb_cut'] else 'unknown'}{same}")
    if found:
        print(f"\nWalk one, then: add it to sites/{site.name}/crossings.yaml"
              " and rerun build-walknet.")
        print("A row that already has a curb gap or a ramp mapped at one end is the safer bet,")
        print("even when it saves a few metres less: there is something there to find.")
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


def cmd_fetch_aerial(args) -> int:  # pragma: no cover - network
    """Cut the site out of a public aerial photograph and line it up with the lidar."""
    from . import aerial
    from .twin.workspace import Workspace

    site = load_site(args.site, args.sites_dir)
    if not (site.root / "aerial.yaml").exists():
        print(f"{site.name} has no aerial.yaml naming the photograph's tiles")
        return 1
    folder = site.root / "cache" / "aerial"
    have = (folder / "aerial.json").exists() and not args.force
    if have and not args.line_up:
        print(f"already in {folder} (--force reads it again, --line-up fits it again)")
        return 0
    ws = Workspace.for_site(site)
    prints = [v["geom"] for v in ws.footprints().values()]
    boxes = [p.bounds for p in prints]
    pad = args.pad
    bounds = (min(b[0] for b in boxes) - pad, min(b[1] for b in boxes) - pad,
              max(b[2] for b in boxes) + pad, max(b[3] for b in boxes) + pad)
    meta = aerial.line_up(folder, ws.grids(), prints) if have \
        else aerial.fetch(site, bounds, folder, ws.grids(), prints)
    lean = meta["lean"] or {}
    print(f"{folder / meta['file']}: {meta['source']}, flown {meta['date']}")
    print(f"  lined up on {lean.get('buildings', 0)} tall roofs, typically within "
          f"{max(lean.get('east_error_m', 0), lean.get('north_error_m', 0))} m")
    return 0


def cmd_fetch_surroundings(args) -> int:  # pragma: no cover - network
    """The ground and the aerial picture round the site, out to the ridges and the sea."""
    from .surroundings import fetch
    from .world import campus_bbox

    site = load_site(args.site, args.sites_dir)
    folder = site.root / "cache" / "surroundings"
    if (folder / "surroundings.json").exists() and not args.force:
        print(f"already in {folder} (--force reads it again)")
        return 0
    if not (site.root / "aerial.yaml").exists():
        print(f"{site.name} has no aerial.yaml naming the photograph's tiles")
        return 1
    x0, y0, x1, y1 = campus_bbox(site.load_model())
    meta = fetch(site, ((x0 + x1) / 2, (y0 + y1) / 2), folder)
    for name, r in meta["rings"].items():
        print(f"  {name}: {r['side'] / 1000:.1f} km across, a height every {r['step']:.0f} m")
    return 0


def cmd_fetch_roofs(args) -> int:  # pragma: no cover - network
    """Read the city's 3D building layer: a surveyed roof type and height per building."""
    import datetime as dt
    import json

    from pyproj import Transformer

    from .scenelayer import CITATION, fetch_buildings, roof_evidence, roof_summary
    from .world import WorldConfig, building_polygon, campus_bbox

    site = load_site(args.site, args.sites_dir)
    cfg = WorldConfig.from_site(site)
    if not cfg.city_scene_layer or not cfg.city_roofs:
        print(f"{site.name} has no world.city_scene_layer / world.city_roofs in site.yaml")
        return 1
    out = site.root / cfg.city_roofs
    if out.exists() and not args.force:
        print(f"already cached: {out}  (--force to read it again)")
        return 0

    model = site.load_model()
    box = campus_bbox(model)
    to_lonlat = Transformer.from_crs(site.crs, "EPSG:4326", always_xy=True)
    lon0, lat0 = to_lonlat.transform(box[0], box[1])
    lon1, lat1 = to_lonlat.transform(box[2], box[3])
    found = fetch_buildings(cfg.city_scene_layer, (lon0, lat0, lon1, lat1), keep_roof=False,
                            progress=(lambda m: print(f"  {m}")) if args.verbose else None)
    summary = roof_summary(found)
    print(f"city 3D layer: {summary['buildings']} buildings over the campus, "
          f"{summary['triangles']} roof triangles")
    print(f"  roof type {summary['roof_type']}")
    print(f"  source    {summary['source']}")

    merc = Transformer.from_crs("EPSG:3857", site.crs, always_xy=True)
    # Keyed by the same slug build-world and the style sheets use, so the cached
    # evidence lines up with the building it is about without a second lookup.
    from .style import slug

    names, seen = [], set()
    for i, b in enumerate(model.buildings):
        key = slug(b.name or f"building_{i}")
        while key in seen:
            key += "_b"
        seen.add(key)
        names.append((key, building_polygon(b)))
    evidence = roof_evidence(found, names, transform=merc.transform,
                             use_restricted=args.use_restricted)
    stated = sum(1 for v in evidence.values() if v.get("roof_type"))
    blocked = sum(1 for v in evidence.values() if not v["parts"] and v["restricted_parts"])
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({
        "retrieved": dt.date.today().isoformat(),
        "source": CITATION, "url": cfg.city_scene_layer,
        "corridor_summary": summary, "buildings": evidence}, indent=1, sort_keys=True))
    print(f"{stated} of {len(model.buildings)} buildings get a surveyed roof type -> {out}")
    if blocked:
        print(f"  {blocked} building(s) have city geometry we may not build from "
              "(commercial vendor); pass --use-restricted to take it on")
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


def cmd_read_plans(args) -> int:
    """Read every wall, window, door, pier and railing off UH's floor plans."""
    from .twin.drawn import read_all
    from .twin.workspace import Workspace

    site = load_site(args.site, args.sites_dir)
    ws = Workspace.for_site(site)
    numbers = args.only or [n for n in ws.numbers() if ws.has_pdf(n)]
    if not numbers:
        print(f"no floor plans in {ws.plans}")
        print(f"  run: campus-rover fetch-floorplans --site {args.site}")
        return 1
    done = read_all(args.site, numbers, args.sites_dir, args.redo, args.jobs)
    counts: dict[str, int] = {}
    for r in done:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    for status, n in sorted(counts.items(), key=lambda t: -t[1]):
        print(f"  {n:4d}  {status}")
    print("  build-world now draws the OK ones from their plans")
    return 0 if not counts.get("ERROR") else 1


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


def cmd_fetch_rigs(args) -> int:  # pragma: no cover - needs bpy
    """Rocketbox avatars with their skeleton and a set of clips, for people who move."""
    from .rigs import convert
    from .world import WorldConfig

    site = load_site(args.site, args.sites_dir)
    folder = site.root / (WorldConfig.from_site(site).assets or "cache/assets")
    done = convert(Path(args.rocketbox), folder, only=args.only, force=args.force)
    print(f"{len(done['made'])} rigged, {done['bytes'] / 1e6:.1f} MB in {done['folder']}")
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

    from .plans import build_layout, layout_ok, roof_mask_for
    from .world import WorldConfig, building_polygon

    site = load_site(args.site, args.sites_dir)
    cfg = WorldConfig.from_site(site)
    model = site.load_model()
    rasters = cfg.lidar(site.root / cfg.rasters)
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
                        lite=args.lite, focus_m=None if args.campus else args.focus or None,
                        campus=args.campus, alive=not args.no_living)
    out = Path(args.out)
    files = write_world(world, out, usd=True, assets=assets, when=when, sky=args.sky,
                        camera=camera)
    if world.agents is not None and not args.no_living:
        from .usd_living import add_living

        drawn = [line for r in site.routes.values() for line in r.follow]
        moving = add_living(files["world.usd"], world.agents.motion, world.agents.origin, assets,
                            drawn or [(world.report.get("route") or {}).get("xy") or []],
                            args.living_seconds, args.living_people,
                            args.living_clips)
        if moving:
            print(f"  living: {moving['animated']} people animated, {moving['still']} still, "
                  f"{moving['vehicles']} vehicles, {moving['animals']} animals, "
                  f"{moving['bytes'] / 1e6:.0f} MB ({moving['clips']})")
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
    from .world import WorldConfig, build_world, write_world

    site = load_site(args.site, args.sites_dir)
    scenario = None
    if args.scenario:
        path = site.root / "scenarios" / f"{args.scenario}.yaml"
        scenario = Scenario.from_dict(yaml.safe_load(path.read_text())) if path.exists() \
            else Scenario(name=args.scenario)
    # The site's asset cache: the photographed colour, relief and roughness `fetch-pbr`
    # downloads, and the models `fetch-assets` does. build-explorer, build-isaac and
    # build-unity all hand it over; this one did not, so the GLB and USD the documented
    # 3D-world command wrote carried only the committed greyscale tiles.
    assets = site.root / (WorldConfig.from_site(site).assets or "cache/assets")
    world = build_world(site, scenario, args.route, progress=lambda m: print(f"  {m}..."),
                        campus=args.campus)
    files = write_world(world, Path(args.out), usd=not args.no_usd, assets=assets)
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
    from .traversal import load_grid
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
                        lite=True, focus_m=None if args.campus else args.focus,
                        campus=args.campus, alive=True, plans=not args.public)
    # The planner's own slope plane, so the page's grade and the planner's cannot differ.
    # Rebuilding it here would use only the buildings the world drew, not every footprint.
    npz = site.root / "cache" / "traversability.npz"
    grade_grid = load_grid(npz) if npz.exists() else None
    if grade_grid is None:
        print("  no traversability.npz: the grade is rebuilt from the world's own outlines,"
              " which differs near a wall -- run build-traversal for an exact match")
    files = build_explorer(site, world, Path(args.out), progress=lambda m: print(f"  {m}..."),
                           grade_grid=grade_grid,
                           max_file_mb=args.max_file_mb or (64 if args.hosted else 20),
                           hosted=args.hosted, assets=assets, texture_px=args.texture_px,
                           wall_texture=not args.plain_walls, public=args.public)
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
                        lite=args.lite, focus_m=None if args.campus else args.focus or None,
                        campus=args.campus)
    files = export_unity(site, world, Path(args.out), progress=lambda m: print(f"  {m}..."))
    total = 0.0
    for name, path in files.items():
        size = path.stat().st_size / 1e6
        total += size
        print(f"  {name:<26}{size:>7.1f} MB")
    n = len(json.loads((Path(args.out) / "placements.json").read_text())["placements"])
    print(f"unity export: {total:.1f} MB, {n} placements in {args.out}")
    return 0


def cmd_sim_rig(args) -> int:  # pragma: no cover - drives a browser
    """Drive the rover's cameras along the route and check what each one sees."""
    from .dataset import CameraSpec
    from .rig import simulate

    site = load_site(args.site, args.sites_dir)
    files = [Path(c) for c in args.camera] if args.camera else [site.root / "camera.yaml"]
    rigs = {}
    for f in files:
        spec = CameraSpec.load(f)
        if not spec.rig:
            print(f"note: {f} has no rig; it is drawn as one camera in the middle of the rover")
        rigs[spec.label or f.stem] = spec
    if len(rigs) != len(files):
        raise SystemExit("two camera files carry the same label; give each its own `label`")
    out = Path(args.out)
    only = {int(s) for s in args.stops.split(",")} if args.stops else None
    summary = simulate(Path(args.explorer), out, rigs, spacing_m=args.spacing,
                       radius_m=args.radius, far_m=args.far, views=args.views, only=only,
                       progress=print)
    print(f"sim-rig: {summary['stops']} stops ({summary['skipped']} skipped)")
    for label, r in summary["results"].items():
        share = r["people_seen_share"]
        print(f"  {label}: people within {args.radius:g} m seen {r['people_seen']}/{r['people']}"
              + (f" ({100 * share:.0f} %)" if share is not None else ""))
        for name, v in r["by_sector"].items():
            if v["of"]:
                print(f"    {name:<13} {v['seen']:>4}/{v['of']:<4} ({100 * v['share']:.0f} %)")
    print(f"  -> {out / 'sim.json'}, {out / 'sim.png'}, {out / 'views'}")
    return 0


def cmd_compare_photos(args) -> int:  # pragma: no cover - drives a browser
    """Draw the model from the spots the owner's photographs were taken at, beside them."""
    from .walkphotos import compare, load_spots

    site = load_site(args.site, args.sites_dir)
    data = json.loads((Path(args.explorer) / "data.json").read_text())
    out = Path(args.out)
    summary = compare(Path(args.explorer), Path(args.photos),
                      load_spots(site.root / "photo_spots.json"), data["origin"], out,
                      only=args.only.split(",") if args.only else None, hour=args.hour)
    print(f"compare-photos: {summary['pictures']} pictures, lightness at 10/50/90 %")
    for name, r in summary["surfaces"].items():
        print(f"  {name:<14} photograph {r['photo']['L']}  model {r['model']['L']}")
    print(f"  -> {out / 'compare.json'}")
    return 0


def cmd_build_dataset(args) -> int:  # pragma: no cover - drives a browser
    """Render training images along the route with class, traversability and depth labels."""
    from .dataset import CameraSpec, DatasetSpec, NoBrowser, build_dataset

    site = load_site(args.site, args.sites_dir)
    camera_file = Path(args.camera) if args.camera else site.root / "camera.yaml"
    camera = CameraSpec.load(camera_file)
    spec = DatasetSpec(frames=args.frames, spacing_m=args.spacing, seed=args.seed,
                       supersample=args.supersample, occlusion=not args.no_occlusion,
                       coverage=args.coverage, both_ways=not args.one_way,
                       place_m=args.place_m, guard_m=args.guard, workers=args.workers)
    if camera.placeholder:
        print(f"note: the camera in {camera_file} is a placeholder; put the rover's real "
              f"height, tilt, field of view and resolution there")
    if camera.lens.placeholder:
        print(f"note: the lens in {camera_file} is a placeholder too; its distortion, "
              f"vignetting, colour fringing and noise are plausible, not measured")
    out = Path(args.out)
    try:
        summary = build_dataset(Path(args.explorer), out, camera, spec, progress=print)
    except NoBrowser as e:
        raise SystemExit(str(e)) from e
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
    world.add_argument("--route", help="route key that defines the corridor "
                                         "(default: every drawn route, else the last)")
    world.add_argument("--campus", action="store_true",
                       help="the whole campus, not only what is round the route")
    world.add_argument("--no-usd", action="store_true", help="skip the USD files")
    world.set_defaults(func=cmd_build_world)

    expl = sub.add_parser("build-explorer",
                          help="build a browser page to walk through the map and check it")
    expl.add_argument("--site", required=True)
    expl.add_argument("--out", required=True, help="output folder")
    expl.add_argument("--scenario", help="add people/bikes/cars from scenarios/<name>.yaml")
    expl.add_argument("--route", help="route key that defines the corridor "
                                         "(default: every drawn route, else the last)")
    expl.add_argument("--campus", action="store_true",
                      help="the whole campus, not only what is round the route")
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
    expl.add_argument("--public", action="store_true",
                      help="the page to share: built without UH's floor plans, with a tour and "
                           "places in place of the checking tools (sites/<site>/visitor.yaml)")
    expl.add_argument("--texture-px", type=int, default=1024,
                      help="shrink the photographed materials and leaf cards to this many "
                           "pixels on the longest side (default 1024)")
    expl.set_defaults(func=cmd_build_explorer)

    uni = sub.add_parser("build-unity",
                         help="export the world for Unity: labelled meshes + placements to dress")
    uni.add_argument("--site", required=True)
    uni.add_argument("--out", required=True, help="output folder")
    uni.add_argument("--scenario", help="add people/bikes/cars from scenarios/<name>.yaml")
    uni.add_argument("--route", help="route key that defines the corridor "
                                         "(default: every drawn route, else the last)")
    uni.add_argument("--campus", action="store_true",
                     help="the whole campus, not only what is round the route")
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
    ds.add_argument("--coverage", choices=("auto", "network", "route"), default="auto",
                    help="where the camera poses come from: every passable edge of the"
                         " surveyed walkway network, or the rover's routes (the default"
                         " where the site has drawn ones)")
    ds.add_argument("--one-way", action="store_true",
                    help="face one way along each walkway instead of both")
    ds.add_argument("--place-m", type=float, default=80.0,
                    help="a place is a square of ground this far across; whole places are"
                         " held out")
    ds.add_argument("--guard", type=float, default=12.0,
                    help="a held-out frame keeps this far from a frame of another split;"
                         " 0 turns the guard band off")
    ds.add_argument("--workers", type=int, default=0,
                    help="browsers drawing at once (default: from cores and free memory)."
                         " The software renderer uses one core per browser, so one browser"
                         " leaves the rest of the machine idle")
    ds.add_argument("--no-occlusion", action="store_true",
                    help="skip ambient occlusion on the camera image (about 60%% faster,"
                         " flatter: nothing sits on the ground)")
    ds.set_defaults(func=cmd_build_dataset)

    sim = sub.add_parser("sim-rig",
                         help="drive the rover's cameras along the route: what does each one see")
    sim.add_argument("--site", required=True)
    sim.add_argument("--explorer", required=True,
                     help="a folder from build-explorer with a scenario (not --hosted)")
    sim.add_argument("--out", required=True, help="output folder")
    sim.add_argument("--camera", action="append",
                     help="camera yaml with a rig (default: sites/<site>/camera.yaml); give "
                          "several to compare them on the same stops")
    sim.add_argument("--spacing", type=float, default=8.0, help="meters between stops")
    sim.add_argument("--radius", type=float, default=4.0,
                     help="people and directions counted within this far of the rover (m)")
    sim.add_argument("--far", type=float, default=6.0, help="depth the cameras trust (m)")
    sim.add_argument("--views", type=int, default=4,
                     help="stops at which every camera's picture is saved")
    sim.add_argument("--stops", help="run only these stops, e.g. 9,20 (numbers from an earlier "
                                     "run's stops.jsonl, same --spacing) and save their pictures")
    sim.set_defaults(func=cmd_sim_rig)

    cp = sub.add_parser("compare-photos",
                        help="the model beside eye-level photographs, from the same spots")
    cp.add_argument("--site", required=True)
    cp.add_argument("--explorer", required=True, help="a folder from build-explorer")
    cp.add_argument("--photos", required=True,
                    help="folder of <from>_<to>.jpg (spots: sites/<site>/photo_spots.json)")
    cp.add_argument("--out", required=True, help="output folder")
    cp.add_argument("--only", help="just these, e.g. 134_135,97_95")
    cp.add_argument("--hour", type=float, default=11.0)
    cp.set_defaults(func=cmd_compare_photos)

    data = sub.add_parser("fetch-world-data",
                          help="download walkways, roads, footprints and lidar for build-world")
    data.add_argument("--site", required=True)
    data.add_argument("--force", action="store_true", help="re-download what is already cached")
    data.add_argument("--campus", action="store_true",
                      help="read the open data over the whole campus (after `read-plans`)")
    data.set_defaults(func=cmd_fetch_world_data)

    trav = sub.add_parser("build-traversal",
                          help="label ground traversable/conditional/blocked; slope and cost maps")
    trav.add_argument("--site", required=True)
    # 0.25 m, not the 0.5 m this started at. A curb UH surveys at 0.15 m cannot be
    # stamped narrower than a cell, so the coarse grid blocked 2.06x the ground UH
    # surveyed as a thin barrier; at 0.25 m that is 1.37x and 0.8 % of the mapped ground
    # -- about 4,700 m2 of walkway and road -- stops being blocked for no reason. The
    # build takes seconds either way. 0.125 m gets to 1.07x for 16x the cells.
    trav.add_argument("--res", type=float, default=0.25,
                      help="cell size of the traversability grid in metres (default 0.25)")
    trav.add_argument("--free-slope", type=float, default=0.083, help="grade climbed freely")
    trav.add_argument("--blocked-slope", type=float, default=0.15, help="grade that blocks")
    trav.add_argument("--rover-radius", type=float, default=0.4, help="meters")
    trav.set_defaults(func=cmd_build_traversal)

    lined = sub.add_parser("check-lidar",
                           help="measure how far the lidar lies from the site's survey, sideways")
    lined.add_argument("--site", required=True)
    lined.set_defaults(func=cmd_check_lidar)

    edges = sub.add_parser("read-curbs",
                           help="measure the road's level and the sidewalk's at every road edge")
    edges.add_argument("--site", required=True)
    edges.add_argument("--campus", action="store_true", help="for the campus-wide lidar grid")
    edges.set_defaults(func=cmd_read_curbs)

    beds = sub.add_parser("read-beds",
                          help="find what grows in the planting beds, off the raw lidar points")
    beds.add_argument("--site", required=True)
    beds.add_argument("--campus", action="store_true", help="for the campus-wide lidar grid")
    beds.set_defaults(func=cmd_read_beds)

    curbs = sub.add_parser("measure-curbs",
                           help="check whether the lidar can resolve curb height")
    curbs.add_argument("--site", required=True)
    curbs.set_defaults(func=cmd_measure_curbs)

    block = sub.add_parser("blockers",
                           help="what stops a rover on a route: the least-blocked path")
    block.add_argument("--site", required=True)
    block.add_argument("--route", required=True)
    block.set_defaults(func=cmd_blockers)

    chk = sub.add_parser("check-dataset",
                         help="check a built dataset: labels, depth, splits, metadata")
    chk.add_argument("--dir", required=True, help="the dataset folder")
    chk.add_argument("--sample", type=int,
                     help="check this many frames pixel by pixel (default: all of them)")
    chk.add_argument("--against", metavar="TRAVERSABILITY.NPZ",
                     help="also compare each frame's ground labels with the planner's raster "
                          "(sites/<site>/cache/traversability.npz, from build-traversal)")
    chk.set_defaults(func=cmd_check_dataset)

    cross = sub.add_parser("crossings-to-walk",
                           help="which unverified crossings are worth going to stand at")
    cross.add_argument("--site", required=True)
    cross.add_argument("--route", required=True)
    cross.add_argument("--limit", type=int, default=6,
                       help="rows per leg (near-identical lines across one road count as one)")
    cross.add_argument("--min-saves", type=float, default=10.0,
                       help="shortest detour saved worth a walk, meters (a judgement, not data)")
    cross.set_defaults(func=cmd_crossings_to_walk)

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

    rg = sub.add_parser("fetch-rigs",
                        help="the same avatars with a skeleton and clips: people who move")
    rg.add_argument("--site", required=True)
    rg.add_argument("--rocketbox", required=True,
                    help="a checkout of github.com/microsoft/Microsoft-Rocketbox")
    rg.add_argument("--only", nargs="*", help="avatar folder names (default: all listed)")
    rg.add_argument("--force", action="store_true")
    rg.set_defaults(func=cmd_fetch_rigs)

    fp = sub.add_parser("fetch-floorplans",
                        help="download UH's published floor-plan PDF for every building")
    fp.add_argument("--site", required=True)
    fp.add_argument("--only", nargs="*", help="building numbers to fetch (default: all)")
    fp.add_argument("--force", action="store_true", help="download again even when cached")
    fp.set_defaults(func=cmd_fetch_floorplans)

    ae = sub.add_parser("fetch-aerial",
                        help="cut the site out of a public aerial photograph (roofs, lawns)")
    ae.add_argument("--site", required=True)
    ae.add_argument("--pad", type=float, default=120.0,
                    help="metres to keep round the outermost buildings (default 120)")
    ae.add_argument("--force", action="store_true", help="read it again even when cached")
    ae.add_argument("--line-up", action="store_true",
                    help="fit the cached picture onto the lidar again (after moving the lidar)")
    ae.set_defaults(func=cmd_fetch_aerial)

    sr = sub.add_parser("fetch-surroundings",
                        help="the ground and aerial picture round the site (ridges, city, sea)")
    sr.add_argument("--site", required=True)
    sr.add_argument("--force", action="store_true", help="read it again even when cached")
    sr.set_defaults(func=cmd_fetch_surroundings)

    rf = sub.add_parser("fetch-roofs",
                        help="read the city's 3D building layer: roof type and height")
    rf.add_argument("--site", required=True)
    rf.add_argument("--force", action="store_true", help="read it again even when cached")
    rf.add_argument("--use-restricted", action="store_true",
                    help="also use parts from a commercial vendor (the owner's call)")
    rf.add_argument("--verbose", action="store_true", help="report each node as it is read")
    rf.set_defaults(func=cmd_fetch_roofs)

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

    drawn = sub.add_parser(
        "read-plans", help="read walls, windows, doors and railings off UH's floor plans")
    drawn.add_argument("--site", required=True)
    drawn.add_argument("--only", nargs="*", help="building numbers to do (default: all cached)")
    drawn.add_argument("--redo", action="store_true", help="fit the plans onto the campus again")
    drawn.add_argument("--jobs", type=int, default=4, help="buildings to read at once")
    drawn.set_defaults(func=cmd_read_plans)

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
    isa.add_argument("--route", help="route key that defines the corridor "
                                         "(default: every drawn route, else the last)")
    isa.add_argument("--campus", action="store_true",
                     help="the whole campus, not only what is round the route")
    isa.add_argument("--focus", type=float, default=260.0,
                     help="keep only what lies within this many meters of the route (0 = all)")
    isa.add_argument("--time", default="2026-03-21T10:30",
                     help="local Honolulu date and time, for the sun's angle")
    isa.add_argument("--sky", default="partly_cloudy",
                     choices=["partly_cloudy", "clear", "overcast"])
    isa.add_argument("--camera", help="camera file (default: sites/<site>/camera.yaml)")
    isa.add_argument("--lite", action="store_true", help="textures on the ground only")
    isa.add_argument("--living-seconds", type=float, default=120.0,
                     help="how much of the campus clock the moving crowd and traffic cover")
    isa.add_argument("--living-people", type=int, default=None,
                     help="animate this many people nearest the routes (default: all within 80 m)")
    isa.add_argument("--living-clips", default="baked", choices=["baked", "clips"],
                     help="time samples (default), or smaller USD value clips (docs/ISAAC.md)")
    isa.add_argument("--no-living", action="store_true", help="a frozen crowd, as before")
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
