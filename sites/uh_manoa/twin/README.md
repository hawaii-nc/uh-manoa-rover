# Per-building fixes for the twin

One file per building number, named after it (`1163.yaml`). Everything a file does not
mention comes from `DEFAULTS` in `src/campus_rover/twin/config.py`; sections merge one
level deep, so a file can set one facade value without restating the others.

A building needs a file here only when the automatic fit gets it wrong. Look at
`cache/twin/<number>/overlay.jpg` and the status first — yellow is UH's mapped
footprint, the colours are the floors read off the plans, white is lidar height every
3 m. What each kind of mistake needs:

| What you see | What to set |
|---|---|
| Plan square to the footprint but turned | `georef: {rotation_deg: 92.0}`, or a prior with `rotation_prior_deg` and `prior_window_deg` |
| Two halves of the building overlapping or split apart | `plans: {group_offsets_ft: {S: [dx, dy]}}` in plan feet, relative to the largest part |
| A junk sheet or a mezzanine counted as a floor | `plans: {skip_labels: ["500M"], use_mezzanine: false}` |
| Floors evenly spaced when the ground floor is taller | `heights: {floor_ratio: [20, 13, 13, 13, 12]}` |
| Aerial roof texture sliding off the roof | `roof: {shift_m: [dx, dy]}` |
| Plans fitted but wrong, or massing wanted anyway | `tier: "B"` (or `"A"` to forbid the fallback) |

Colours must be measured from a photograph of the building and the file must say which
one, the same rule as `sites/<site>/buildings/*.yaml`. Do not take a colour, a roof type
or a facade from the year it was built.

These files are small and hand-made, so they belong in git. What the pipeline fits from
UH's floor plans does not: that stays in `cache/twin/`, which is not in git, because UH
asks that the plans and anything derived from them are not passed on.
