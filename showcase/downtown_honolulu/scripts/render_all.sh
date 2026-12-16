#!/bin/bash
# Render the five shots one process each (so a stop loses at most one picture), then grade.
cd "$(dirname "$0")/.."
mkdir -p renders/raw renders/final
for s in A B C D E; do
  ls renders/raw/${s}_*.png >/dev/null 2>&1 && continue
  python3 scripts/hero.py -- --shots $s --res 1920x1080 --samples ${SAMPLES:-110} --out renders/raw
done
python3 scripts/grade.py renders/raw renders/final
