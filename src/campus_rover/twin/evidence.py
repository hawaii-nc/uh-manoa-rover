"""What UH's own photographs establish about a building, for the twin to build from.

The repo already carries 97 style sheets in `sites/<site>/buildings/`, each written from
UH's campus-map photographs and citing them. They hold the things a floor plan cannot
say: the colour of the walls, how wide a structural bay is, how much of it is glass,
whether the ground floor is an arcade - and, for some, whether the corridors are open to
the air or enclosed.

The twin needs exactly those. This reads them, resolves each sheet to the building number
the twin keys on, and hands over only the fields that are backed by a cited photograph.

Why the twin does not simply trust its own defaults: a plan draws rooms, not openings, so
the bay rhythm in `config.DEFAULTS` is a named assumption. Where a sheet measured one off
a photograph, the measurement wins. And where no photograph says how the corridors work,
the plan is not used at all (see `pipeline`): an open gallery puts the glazed wall at the
back of a walkway, metres from where the plan's outline sits, and guessing it wrong moves
a whole facade.

Sheets live in git; UH's photographs do not (`fetch-photos` caches them, and the data
rule keeps them out of the repo). So this module reads the sheets, never the images.
"""

from __future__ import annotations

import re
from pathlib import Path

# A sheet names its building in the URLs it cites: the Space Inventory PDF
# (.../PDF/1016.pdf) or a campus-map photograph (.../building_images/1016_01.jpg).
_NUMBER = re.compile(r"/(?:PDF/|building_images/)([0-9]{4}[A-Z0-9]*?)(?:_[0-9]+)?\.(?:pdf|jpg)",
                     re.IGNORECASE)

# What a sheet's own vocabulary means for the twin's geometry.
CORRIDORS = {"open", "enclosed"}    # the only two answers that count as evidence
# The sun shading the twin can build. `lanai` is deliberately not here: where a lanai
# is the building's own open walkway the gallery is read off the plan's NON fill
# (`facade.gallery_bands`), and anywhere else its extent would be a guess.
SHADING = {"eyebrows", "fins"}


def number_of(sheet: dict) -> str | None:
    """The building number a sheet cites, or None if its sources name no single one."""
    found = {m.group(1) for s in (sheet.get("sources") or [])
             for m in _NUMBER.finditer(str(s))}
    return found.pop() if len(found) == 1 else None


def _colour(value) -> str | None:
    """A sheet colour as `#rrggbb`, or None if it is not one."""
    if not isinstance(value, str):
        return None
    v = value.strip()
    return v.upper() if re.fullmatch(r"#[0-9a-fA-F]{6}", v) else None


def read_sheet(sheet: dict) -> dict:
    """The twin-shaped evidence in one style sheet. Only fields a photograph backs."""
    out: dict = {"sources": list(sheet.get("sources") or []),
                 "confidence": sheet.get("confidence")}

    corridors = sheet.get("corridors")
    if corridors in CORRIDORS:
        out["corridors"] = corridors
        # An open corridor is a gallery: the walkway is outside, the glazing behind it.
        # Where it runs is still not guessed - `facade.gallery_bands` reads it off the
        # plan's own NON fill. This only says that it is open.
        out["gallery"] = corridors == "open"

    materials = {}
    for sheet_key, twin_key in (("wall", "wall"), ("glass", "glass")):
        got = _colour(sheet.get(sheet_key))
        if got:
            materials[twin_key] = got
    roof = _colour(sheet.get("roof"))
    if roof:
        # Tile, metal and copper roofs are a colour the lidar cannot see: its return
        # strength is greyscale. Where a photograph measured one, record it.
        materials["roof"] = roof
    trim = _colour(sheet.get("trim"))
    if trim:
        # The sheets' "trim" is the pilasters, cornice and base - the twin's bands and
        # parapet. The window frame is a different thing and is not measured here.
        materials["roof_parapet"] = trim
        materials["soffit"] = trim
        materials["ground_wall"] = trim
    if materials:
        out["materials"] = materials

    bay = sheet.get("bay_m")
    ratio = sheet.get("window_ratio")
    if isinstance(bay, (int, float)) and bay > 0 and isinstance(ratio, (int, float)):
        # A bay is one opening plus one pier. The sheet measured the bay off a facade
        # photograph and what share of it is glass, which is the rhythm the twin's
        # `module_ft` / `pier_ft` default stands in for. In feet, as the twin keys on.
        ratio = min(max(float(ratio), 0.05), 0.95)
        out["facade"] = {"module_ft": round(bay * ratio / 0.3048, 2),
                         "pier_ft": round(bay * (1.0 - ratio) / 0.3048, 2),
                         "bay_source": "photo"}

    if sheet.get("windows") == "none":
        # A sheet that says the walls carry no windows: do not cut any.
        out.setdefault("facade", {})["blank"] = True
    # `facade.open_ground_from_non` -- the twin's piloti ground floor -- opens the plan's
    # ground-floor NON areas that reach an outside wall. Neither `corridors: open` nor
    # `walkway_under: open` is enough to turn it on by itself: both were tried and built,
    # and Bachman Hall opened 914 m2, 45 % of its ground plate, hollowing out the corridor
    # ring around its court, while the Art Building's 1,361 m2 of piers looked right and
    # could not be told apart from it. A plan draws rooms, not open air, so what was
    # missing was the extent. `open_ground_faces` supplies it below. (Before that was
    # written, `evidence` set a key named `open_ground`, which the facade never reads, so
    # none of this ever took effect at all.)
    faces = [str(b) for b in (sheet.get("open_ground_faces") or [])]
    if sheet.get("walkway_under") == "open":
        # A photograph has said which side of the building stands open at the ground.
        # That is what the earlier attempt was missing: on its own, the plan's NON fill
        # opened Bachman Hall's whole corridor ring (914 m2, 45 % of its ground plate),
        # and nothing in the plan or the lidar could tell that from the Art Building's
        # piers, which were right. With the faces read, the NON fill only says where the
        # rooms are not, inside the band the photograph allows.
        out.setdefault("facade", {})["open_ground_from_non"] = True
        if faces:
            # the sheet read the faces off its own photograph; otherwise the pipeline
            # asks UH's survey which wall has the walking surface behind it
            out["facade"]["open_ground_faces"] = faces
        depth = sheet.get("open_ground_depth_m")
        if isinstance(depth, (int, float)) and depth > 0:
            out["facade"]["open_ground_depth_m"] = float(depth)
    if sheet.get("shading") in SHADING:
        # Eyebrows and fins stand out from the wall and throw the shadow the camera
        # sees. Only the two the twin can build are passed on: a `lanai` is already
        # drawn where the plan's own NON fill says the walkway is (`gallery_bands`),
        # and inventing one anywhere else would be guessing at its extent.
        out.setdefault("facade", {})["shading"] = sheet["shading"]
    return out


_CACHE: dict[str, dict[str, dict]] = {}


def load(buildings_dir) -> dict[str, dict]:
    """Every style sheet that resolves to one building, keyed by building number.

    Cached: the pipeline asks once per building, and the sheets do not change mid-run.
    """
    import yaml

    folder = Path(buildings_dir)
    key = str(folder)
    if key in _CACHE:
        return _CACHE[key]
    if not folder.is_dir():
        return {}

    # A nameless building cites the photograph of the named one it stands beside.
    placed = folder.parent / "footprints.yaml"
    rows = (yaml.safe_load(placed.read_text()) or {}).get("footprints") or [] \
        if placed.exists() else []
    nameless = {row.get("sheet") for row in rows} - {None}

    out: dict[str, dict] = {}
    for path in sorted(folder.glob("*.y*ml")):
        if path.stem in nameless:
            continue
        try:
            sheet = yaml.safe_load(path.read_text()) or {}
        except Exception:          # a malformed sheet is not a reason to stop the build
            continue
        if not isinstance(sheet, dict):
            continue
        number = number_of(sheet)
        if not number:
            continue
        got = read_sheet(sheet)
        got["sheet"] = path.name
        have = out.get(number)
        if have is None:
            out[number] = got
            continue
        # UH's footprint layer splits some buildings into several polygons that share one
        # number, and each gets its own sheet ("Part of Everly Hall: ..."). They describe
        # the same building, so the fuller sheet wins - but a straight disagreement about
        # how the corridors work is a contradiction, not a detail, and the twin must not
        # pick one at random.
        if (have.get("corridors") and got.get("corridors")
                and have["corridors"] != got["corridors"]):
            raise ValueError(
                f"{have['sheet']} and {got['sheet']} both describe building {number} "
                f"but disagree: corridors {have['corridors']!r} vs {got['corridors']!r}")
        if _weight(got) > _weight(have):
            out[number] = got
    _CACHE[key] = out
    return out


def _weight(got: dict) -> tuple:
    """How much a sheet actually establishes, for picking between sheets of one building."""
    return (bool(got.get("corridors")), len(got.get("materials") or {}),
            len(got.get("facade") or {}), len(got.get("sources") or []),
            got.get("sheet", ""))


def overlay(number: str, buildings_dir) -> dict:
    """The evidence for one building as a `config.merge` overlay (empty if there is none)."""
    got = load(buildings_dir).get(number)
    if not got:
        return {}
    over: dict = {}
    for key in ("materials", "facade"):
        if got.get(key):
            over[key] = dict(got[key])
    for key in ("corridors", "gallery"):
        if key in got:
            over.setdefault("facade", {})[key] = got[key]
    if over:
        over["evidence"] = {"sheet": got.get("sheet"), "confidence": got.get("confidence"),
                            "sources": got.get("sources", [])}
    return over


def corridors_known(cfg: dict) -> bool:
    """Whether a photograph has established how this building's corridors work.

    The data rule: a plan is only used to build a building once this is answered, because
    the plan itself cannot answer it.
    """
    return cfg.get("facade", {}).get("corridors") in CORRIDORS
