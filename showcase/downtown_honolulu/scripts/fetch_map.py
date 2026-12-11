"""Download downtown Honolulu buildings + streets/walkways (Overture Maps, ODbL/CDLA) into ../data."""
import json, sys
from pathlib import Path
from campus_rover import overture

BBOX = (-157.8655, 21.3060, -157.8600, 21.3112)  # west, south, east, north: Fort St Mall / Bishop St
CRS = "EPSG:32604"
out = Path(__file__).resolve().parent.parent / "data"
b = overture.fetch_buildings(BBOX, CRS)
s = overture.fetch_segments(BBOX, CRS)
(out / "buildings.json").write_text(json.dumps(b))
(out / "segments.json").write_text(json.dumps(s))
print(len(b), "buildings", len(s), "segments")
