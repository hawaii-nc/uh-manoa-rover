"""UH's own photographs of its buildings, cached so a reading can be checked.

The campus map publishes up to four photographs per building at
`map.hawaii.edu/images/MA/building_images/<number>_0N.jpg`. They are the only source
that answers the questions a floor plan cannot: whether a corridor is open to the air,
what colour the walls are, how wide a structural bay is.

Readings taken from them live in `sites/<site>/buildings/<id>.yaml`, each citing the
photograph it came from. The images themselves stay in `cache/` and are never committed,
as UH asks; this makes fetching them repeatable so a reading can be checked later.
"""

from __future__ import annotations

import time
from pathlib import Path

BASE = "https://map.hawaii.edu/images/MA/building_images"
SHOTS = ("01", "02", "03", "04")
TIMEOUT_S = 90


def folder(site_root) -> Path:
    return Path(site_root) / "cache" / "photos"


def path(site_root, number: str, shot: str) -> Path:
    return folder(site_root) / f"{number}_{shot}.jpg"


def url(number: str, shot: str) -> str:
    return f"{BASE}/{number}_{shot}.jpg"


def cached(site_root, number: str) -> list[Path]:
    """The photographs already on disk for one building, in the order UH numbers them."""
    return [p for s in SHOTS if (p := path(site_root, number, s)).exists() and p.stat().st_size]


def fetch(numbers, site_root, force: bool = False,          # pragma: no cover - network
          pause_s: float = 0.2, progress=None) -> dict:
    """Cache UH's photographs for each building number.

    UH numbers a building's photographs from 01 upwards with no gaps, so the first 404
    ends that building: there is no point asking for 04 when 02 was not there.
    """
    import urllib.error
    import urllib.request

    dest = folder(site_root)
    dest.mkdir(parents=True, exist_ok=True)
    got: dict[str, list[str]] = {}
    none_for: list[str] = []
    for number in numbers:
        kept = []
        for shot in SHOTS:
            out = path(site_root, number, shot)
            if out.exists() and out.stat().st_size and not force:
                kept.append(shot)
                continue
            req = urllib.request.Request(
                url(number, shot), headers={"User-Agent": "campus-rover/0.1"})
            try:
                with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
                    data = resp.read()
            except (urllib.error.HTTPError, OSError):
                break
            if not data:
                break
            out.write_bytes(data)
            kept.append(shot)
            time.sleep(pause_s)
        if kept:
            got[number] = kept
        else:
            none_for.append(number)
        if progress:
            progress(f"{number}: {len(kept)} photo(s)")
    return {"photos": got, "none": none_for,
            "files": sum(len(v) for v in got.values()), "dir": str(dest)}
