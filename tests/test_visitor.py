"""The page to share: what goes in it, and what must not."""

import json

import pytest
import yaml

from campus_rover import lightbake, visitor
from campus_rover.explorer import build_explorer, collect
from campus_rover.site import load_site
from campus_rover.world import build_world

WORDS = {"title": "Demo in 3D", "intro": "Look round.", "note": "A student project.",
         "rover": "Ride along.", "about": ["A model."], "credits": ["Open data."]}


@pytest.fixture(scope="module")
def demo():
    site = load_site("demo_campus")
    return site, build_world(site, lite=True, plans=False)


@pytest.fixture()
def spec(demo):
    _, world = demo
    b = world.report["buildings"][0]
    e, n = b["centroid"]
    return {**WORDS, "names": {}, "places": [
        {"id": "p", "name": "A place", "building": b["id"], "line": "Here.", "sources": ["map"],
         "stand": [e - 30.0, n], "look": [e, n, 3.0], "eye": 5.0}]}


def test_the_working_notes_stay_home(demo, spec):
    full = collect(*demo)
    full["living"], full["files"], full["light"] = {}, {}, None
    out = visitor.page_data(full, spec)
    assert full["edges"] and full["checks"]
    assert out["edges"] == out["checks"] == [] and not out["sources"] and "grade" not in out
    said = json.dumps(out)
    for word in ("style", "notes", "confidence", "floors_source", "plan_layout"):
        assert f'"{word}' not in said
    assert out["visitor"]["paths"] and set(out["routes"]) == set(full["routes"])


def test_a_place_is_put_where_the_page_can_stand(demo, spec):
    full = collect(*demo)
    out = visitor.page_data(full, spec)["visitor"]["places"][0]
    e, n = spec["places"][0]["stand"]
    assert (out["x"], out["z"]) == pytest.approx(
        (e - full["origin"][0], full["origin"][1] - n), abs=0.01)
    assert out["eye"] == 5.0 and out["up"] == 3.0
    assert out["mx"] == pytest.approx(full["buildings"][0]["pos"][0], abs=0.1)


def test_names_read_like_names():
    names = {"HAWAI`I HALL": "Hawaiʻi Hall"}
    assert visitor.said("HAWAI`I HALL", names) == "Hawaiʻi Hall"
    assert visitor.said("SCHOOL OF OCEAN AND EARTH", {}) == "School of Ocean and Earth"
    assert visitor.said("PARKING STRUCTURE - PHASE II", {}) == "Parking Structure - Phase II"
    assert visitor.said("QUEEN LILI`UOKALANI CENTER", {}) == "Queen Liliʻuokalani Center"


def test_the_page_to_share_is_whole_and_refuses_the_plans(demo, spec, tmp_path, monkeypatch):
    site, world = demo
    monkeypatch.setattr(visitor, "load", lambda s: spec)
    monkeypatch.setattr(lightbake, "write", lambda *a, **k: None)
    build_explorer(site, world, tmp_path, public=True, max_file_mb=64)
    html = (tmp_path / "index.html").read_text()
    assert "<title>Demo in 3D</title>" in html and '<body class="visitor"' in html
    assert (tmp_path / "visitor.js").exists() and not (tmp_path / "grade.png").exists()
    assert json.loads((tmp_path / "data.json").read_text())["visitor"]["title"] == "Demo in 3D"
    monkeypatch.setitem(world.report, "plans", True)
    with pytest.raises(ValueError, match="without UH's floor plans"):
        build_explorer(site, world, tmp_path, public=True)


def test_words_are_asked_for(tmp_path):
    class Site:
        root = tmp_path
    with pytest.raises(FileNotFoundError):
        visitor.load(Site)
    (tmp_path / "visitor.yaml").write_text(yaml.safe_dump({"title": "x"}))
    with pytest.raises(ValueError, match="missing"):
        visitor.load(Site)
