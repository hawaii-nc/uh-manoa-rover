import pytest

from campus_rover.cli import main
from campus_rover.site import list_sites, load_site


def test_all_sites_load(sites_dir):
    names = list_sites(sites_dir)
    assert {"demo_campus", "uh_manoa"} <= set(names)
    for name in names:
        site = load_site(name, sites_dir)
        assert site.routes and site.schedule.blocks


def test_uh_site_routes(sites_dir):
    site = load_site("uh_manoa", sites_dir)
    assert site.routes["red"].waypoints == ["holmes_hall", "campus_center", "architecture"]
    assert site.closures[0].near_landmark == "hamilton_library"


def test_route_with_unknown_landmark_is_rejected(tmp_path):
    (tmp_path / "site.yaml").write_text(
        "name: bad\ngraph: {source: file, path: g.yaml}\nlandmarks: {}\n"
        "routes: {A: {waypoints: [x, y]}}\n"
    )
    with pytest.raises(ValueError, match="unknown landmark"):
        load_site(str(tmp_path))


def test_cli_plan_and_plot(sites_dir, tmp_path, capsys):
    out = tmp_path / "plan.png"
    code = main(
        [
            "--sites-dir",
            str(sites_dir),
            "plan",
            "--site",
            "demo_campus",
            "--route",
            "A",
            "--time",
            "Mon 09:20",
            "--plot",
            str(out),
        ]
    )
    assert code == 0
    text = capsys.readouterr().out
    assert "Avoids Central Mall" in text
    assert out.stat().st_size > 10_000


def test_cli_sweep(sites_dir, capsys):
    code = main(
        [
            "--sites-dir",
            str(sites_dir),
            "sweep",
            "--site",
            "demo_campus",
            "--route",
            "A",
            "--start",
            "09:00",
            "--end",
            "09:30",
            "--step",
            "10",
        ]
    )
    assert code == 0
    assert "(detour)" in capsys.readouterr().out


def test_cli_uh_without_graph_gives_import_hint(bare_sites_dir, capsys):
    code = main(
        [
            "--sites-dir",
            str(bare_sites_dir),
            "plan",
            "--site",
            "uh_manoa",
            "--route",
            "A",
            "--time",
            "Mon 09:20",
        ]
    )
    assert code == 2
    assert "import-osm" in capsys.readouterr().err


def test_cli_build_model(sites_dir, tmp_path, capsys):
    pytest.importorskip("pxr")
    usd, png = tmp_path / "demo.usda", tmp_path / "model.png"
    code = main(
        [
            "--sites-dir",
            str(sites_dir),
            "build-model",
            "--site",
            "demo_campus",
            "--usd",
            str(usd),
            "--plot",
            str(png),
        ]
    )
    assert code == 0
    assert usd.exists() and png.stat().st_size > 10_000
    assert "buildings" in capsys.readouterr().out


def test_cli_build_model_uh_without_data(bare_sites_dir, capsys):
    code = main(
        ["--sites-dir", str(bare_sites_dir), "build-model", "--site", "uh_manoa",
         "--allow-no-graph"]
    )
    assert code == 0
    assert "not downloaded yet" in capsys.readouterr().out


def test_cli_scan_saved_page(tmp_path, capsys):
    folder = tmp_path / "Campus Map_files"
    folder.mkdir()
    (folder / "config.js.download").write_text(
        'webmap: "0123456789abcdef0123456789abcdef", '
        'url: "https://x.edu/server/rest/services/UHM/Trees/FeatureServer/0"'
    )
    (tmp_path / "page.html").write_text("<html></html>")
    assert main(["scan-saved-page", str(tmp_path / "page.html"), str(folder)]) == 0
    out = capsys.readouterr().out
    assert "0123456789abcdef0123456789abcdef" in out and "FeatureServer/0" in out


def test_every_third_party_import_is_a_declared_dependency():
    """A module the code imports but `pyproject.toml` does not name.

    `pip install -e ".[dev,world-data]"` is the documented setup, so an import that
    nothing declares only works where some other package happened to drag it in.
    OpenCV was like that: eight `twin` modules imported `cv2`, no extra asked for it,
    and `build-twin` would have died on a clean machine.
    """
    import ast
    import pathlib
    import sys

    import tomllib

    root = pathlib.Path(__file__).resolve().parents[1]
    cfg = tomllib.loads((root / "pyproject.toml").read_text())
    declared = set(cfg["project"].get("dependencies", []))
    for extra in cfg["project"].get("optional-dependencies", {}).values():
        declared |= set(extra)
    # "opencv-python-headless>=4.9" -> "opencv-python-headless", "laspy[lazrs]" -> "laspy"
    names = {r.split(">")[0].split("=")[0].split("[")[0].strip().lower() for r in declared}

    # The import name differs from the distribution name for these.
    supplies = {"cv2": "opencv-python-headless", "skimage": "scikit-image",
                "PIL": "pillow", "yaml": "pyyaml", "fitz": "pymupdf",
                "pxr": "usd-core", "mapbox_earcut": "mapbox-earcut",
                "mpl_toolkits": "matplotlib", "fast_simplification": "fast-simplification"}
    # `bpy`, `bmesh` and `mathutils` ship inside Blender, which `fetch-people` and the
    # twin's Blender stages ask the user to install themselves (see CLAUDE.md); numpy
    # comes with every extra that needs it.
    exempt = {"campus_rover", "bpy", "bmesh", "mathutils", "numpy"}

    src = root / "src" / "campus_rover"
    missing = {}
    for path in sorted(src.rglob("*.py")):
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                mods = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                mods = [node.module] if node.module and node.level == 0 else []
            else:
                continue
            for mod in mods:
                top = mod.split(".")[0]
                if top in sys.stdlib_module_names or top in exempt:
                    continue
                dist = supplies.get(top, top).lower()
                if dist not in names:
                    missing.setdefault(dist, set()).add(path.relative_to(src).as_posix())

    assert not missing, "imported but not declared in pyproject.toml: " + "; ".join(
        f"{d} ({', '.join(sorted(f))})" for d, f in sorted(missing.items()))


def test_a_dated_map_service_is_found_by_its_newest_name():
    """UH renames its map service with each release; the fences went missing with the old name."""
    from campus_rover.opendata import newest_service

    names = ["MA_Hosted/Maps_MIL202606", "MA_Hosted/Maps_MIL20261119", "MA_Hosted/Other_2027"]
    url = "https://x/rest/services/MA_Hosted/Maps_MIL*/MapServer/2"
    asked = []

    def listing(folder):
        asked.append(folder)
        return names
    assert newest_service(url, listing) == url.replace("*", "20261119")
    assert asked == ["https://x/rest/services/MA_Hosted"]
    assert newest_service("https://x/plain/2", listing) == "https://x/plain/2"
    with pytest.raises(LookupError):
        newest_service(url, lambda folder: [])
