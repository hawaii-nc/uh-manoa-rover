"""The page to share: the same campus for people who only want to look round.

`campus-rover build-explorer --public` builds the world without UH's floor plans
(`world.build_world(plans=False)`: UH asks that they, and anything derived from them, are not
passed on) and hands `data.json` through here. What the page needs to be walked through stays;
the working notes do not: the list of things to check, the style sheets' notes and sources, the
rover network with its verdicts, the slope image and the diagnosis of each route.

`sites/<site>/visitor.yaml` says what the visitor reads:

    title: UH Mānoa in 3D
    intro: ...
    note: ...              # who made it, and that it is not the university's own page
    rover: ...             # a line over the routes one can ride along
    about: [...]           # paragraphs of the About panel
    credits: [...]         # data and licences
    poster: poster.jpg     # beside the yaml: a picture of the model, shown while it loads
    names: {HAWAI`I HALL: Hawaiʻi Hall}      # where title case is not enough
    places:
    - id: campus_center
      name: Campus Center
      building: campus_center              # or null for an open place
      line: ...                            # with `sources`, which stay in the yaml
      stand: [E, N]                        # where it is seen from
      look: [E, N, 4.0]                    # what the camera looks at, metres over that ground
      eye: 1.7                             # the camera over the ground; higher looks down
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path

import yaml

KEEP = ("site", "built", "origin", "size_m", "bbox", "limits", "kinds", "levels", "light", "files",
        "living", "opening")
WORDS = ("title", "intro", "note", "rover", "about", "credits")
BUILDING = ("id", "abbrev", "number", "campus", "year", "height_m", "footprint_m2", "pos", "ring")
SMALL = {"of", "and", "for", "the"}


def load(site) -> dict:
    path = Path(site.root) / "visitor.yaml"
    if not path.exists():
        raise FileNotFoundError(f"{path}: a page to share needs its words (see visitor.py)")
    spec = yaml.safe_load(path.read_text())
    if missing := [k for k in (*WORDS, "places") if not spec.get(k)]:
        raise ValueError(f"{path.name}: missing {', '.join(missing)}")
    for p in spec["places"]:
        if lacks := [k for k in ("id", "name", "line", "sources", "stand", "look") if not p.get(k)]:
            raise ValueError(f"{path.name}: place {p.get('id')}: missing {', '.join(lacks)}")
    return spec


def said(name: str, names: dict) -> str:
    """UH's map writes names in capitals; `names` settles the ones title case gets wrong."""
    if name in names:
        return names[name] or ""
    words = [w if re.fullmatch(r"[IVX]+|[A-Z]\.", w) else w.lower() if w.lower() in SMALL
             else w.capitalize() for w in name.replace("`", "ʻ").split()]
    return " ".join(words)[:1].upper() + " ".join(words)[1:]


def page_data(data: dict, spec: dict) -> dict:
    """`data.json` for the page to share, from the full one and the site's `visitor.yaml`."""
    ox, oy = data["origin"][:2]
    out = {k: data[k] for k in KEEP if k in data}
    names = spec.get("names") or {}
    out["buildings"] = [{**{k: b[k] for k in BUILDING if b.get(k) is not None},
                         "name": said(b["name"], names) if b.get("campus") else ""}
                        for b in data["buildings"]]
    centres = {b["id"]: b["pos"] for b in data["buildings"]}
    # A walk runs both ways in the network and the map draws it once.
    paths = {(*sorted([(round(e[0]), round(e[2])), (round(e[3]), round(e[5]))]),)
             for e in data["edges"]}
    out["edges"], out["pieces"], out["checks"], out["landmarks"], out["why"] = [], [], [], {}, []
    out["sources"], out["sizes_mb"] = {}, {}
    out["routes"] = {
        k: {**{n: r.get(n) for n in ("label", "color", "drawn", "alternate_of", "branch_of")},
            "legs": [{"id": leg["id"], "label": leg["label"], "stretches": [],
                      "pts": [[round(c, 2) for c in p] for p in leg["pts"]]}
                     for leg in r["legs"]]}
        for k, r in data["routes"].items()}
    places = []
    for p in spec["places"]:
        (e, n), (te, tn, up) = p["stand"], p["look"]
        middle = centres.get(p.get("building")) or [te - ox, 0, oy - tn]
        places.append({"id": p["id"], "name": p["name"], "line": p["line"],
                       "building": p.get("building"), "eye": p.get("eye", 1.7), "up": up,
                       "x": round(e - ox, 2), "z": round(oy - n, 2),
                       "tx": round(te - ox, 2), "tz": round(oy - tn, 2),
                       "mx": round(middle[0], 1), "mz": round(middle[2], 1)})
    out["visitor"] = {**{k: spec[k] for k in WORDS}, "places": places,
                      "paths": [[*a, *b] for a, b in sorted(paths) if a != b],
                      "poster": spec.get("poster")}
    return out


def dress_page(site, spec: dict, out_dir: Path) -> None:
    """The visitor's script, the poster, and a page that says what it is before any script runs."""
    here = Path(__file__).parent / "viewer"
    shutil.copy(here / "visitor.js", out_dir / "visitor.js")
    if spec.get("poster"):
        shutil.copy(Path(site.root) / spec["poster"], out_dir / spec["poster"])
    page = out_dir / "index.html"
    html = page.read_text()
    clean = spec["title"].replace("&", "&amp;").replace("<", "&lt;")
    found = spec.get("search") or spec["intro"]
    html = re.sub(r"<title>.*?</title>", lambda _: f"<title>{clean}</title>", html, count=1)
    html = re.sub(r'(<meta name="claude:search" content=")[^"]*',
                  lambda m: m[1] + found.replace("&", "&amp;").replace('"', "&quot;"), html,
                  count=1)
    body = '<body class="visitor" style="background:#0b3a2c">'
    page.write_text(html.replace("<body>", body, 1))
