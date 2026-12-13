"""Slice the v6 print files with PrusaSlicer's command line: filament, support and print time per part.

    sudo apt-get install prusa-slicer             # Ubuntu 24.04 ships 2.7.2; any 2.6+ works
    python cad/slice_v6.py                        # writes print/slice_report.json

Slices each STL in print/ as filed (the orientation make_files_v6.py chose), with the settings in
slice_petg.ini: PETG, 0.4 mm nozzle, 0.2 mm layers, 4 walls, 20 % gyroid, organic supports under
overhangs past 45 deg. Your printer's own profile will give other times; the filament and support
figures move much less. Standard library only, so it runs from any Python.
"""
import argparse
import json
import math
import os
import re
import shutil
import subprocess
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PRINT = os.path.join(HERE, "..", "print")
PROFILE = os.path.join(HERE, "slice_petg.ini")
G_PER_MM = math.pi * 0.875 ** 2 * 1.27 / 1000     # 1.75 mm PETG at 1.27 g/cm3, per mm of filament


def read_gcode(path):
    """Filament (g) by feature, the slicer's total and its time estimate, from a PrusaSlicer G-code file.

    The profile uses relative E, so each extruding move's E is the filament it lays down. Moves with no X or Y
    (retract and unretract) are left out.
    """
    by, typ, total, time = {}, None, None, None
    for line in open(path):
        if line.startswith(";TYPE:"):
            typ = line[6:].strip()
        elif line.startswith("G1") and (" X" in line or " Y" in line):
            m = re.search(r" E(-?[\d.]+)", line)
            if m and float(m.group(1)) > 0:
                by[typ] = by.get(typ, 0.0) + float(m.group(1)) * G_PER_MM
        elif line.startswith("; total filament used [g]"):
            total = float(line.split("=")[1])
        elif line.startswith("; estimated printing time (normal mode)"):
            time = line.split("=")[1].strip()
    support = sum(v for k, v in by.items() if k and k.startswith("Support"))
    return {"filament_g": total, "support_g": round(support, 1), "part_g": round(total - support, 1),
            "time": time, "hours": round(hours(time), 1)}


def hours(t):
    d = {u: int(n) for n, u in re.findall(r"(\d+)([dhms])", t or "")}
    return d.get("d", 0) * 24 + d.get("h", 0) + d.get("m", 0) / 60 + d.get("s", 0) / 3600


def main():  # pragma: no cover - needs PrusaSlicer
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--slicer", default=shutil.which("prusa-slicer") or "prusa-slicer")
    a = ap.parse_args()
    version = subprocess.run([a.slicer, "--help"], capture_output=True, text=True).stdout.splitlines()[0]
    table = json.load(open(os.path.join(PRINT, "print_parts.json")))
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        for t in table:
            gc = os.path.join(tmp, t["part"] + ".gcode")
            r = subprocess.run([a.slicer, "--export-gcode", "--load", PROFILE, "-o", gc,
                                os.path.join(PRINT, t["part"] + ".stl")], capture_output=True, text=True)
            if r.returncode or not os.path.exists(gc):
                raise SystemExit(f"{t['part']}: the slicer failed\n{r.stdout[-800:]}{r.stderr[-800:]}")
            rows.append({"part": t["part"], **read_gcode(gc)})
            x = rows[-1]
            print(f"{x['part']:20s} {x['filament_g']:6.1f} g  (support {x['support_g']:5.1f} g)  {x['time']}")
    tot = {k: round(sum(r[k] for r in rows), 1) for k in ("filament_g", "support_g", "part_g", "hours")}
    print(f"{'all, one of each':20s} {tot['filament_g']:6.1f} g  (support {tot['support_g']:5.1f} g)  "
          f"{tot['hours']} h")
    out = {"slicer": version, "profile": os.path.basename(PROFILE), "orientation": "as filed in print/",
           "parts": rows, "total": tot}
    with open(os.path.join(PRINT, "slice_report.json"), "w") as f:
        json.dump(out, f, indent=1)


if __name__ == "__main__":
    main()
