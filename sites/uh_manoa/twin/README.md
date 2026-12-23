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
| Floors at the wrong heights on a raised basement | `heights: {floor_z: [-1.3, 1.9, 6.2]}`, metres over the grade of each drawn floor, lowest first, read off a photograph scaled by the lidar's height for the same wall |
| A top storey stands at the building's edge and a photograph shows it behind a terrace | `plans: {set_back: [7]}`; the lidar measures how far, side by side |
| The ground-floor sheet draws a long wall blank and a photograph shows the windows of the storey above it | `plans: {windows_like: {1: 2}}` |
| A wing has a storey too many: its roof is drawn beside the tower's floor | `plans: {roof_drawn: [5]}`, from a photograph that counts the storeys |
| A basement that shows above the ground is missing | `plans: {basement: true}` draws the 000 sheet too |
| Every storey too low because the top sheet is only a plant room | `plans: {skip_labels: ["ALL", "400"]}` |
| Plant on a flat roof read as a slope | `roof: {flat: true}`, when a photograph shows it flat |
| Aerial roof texture sliding off the roof | `roof: {shift_m: [dx, dy]}` |
| Plans fitted but wrong, or massing wanted anyway | `tier: "B"` (or `"A"` to forbid the fallback) |

Colours must be measured from a photograph of the building and the file must say which
one, the same rule as `sites/<site>/buildings/*.yaml`. Do not take a colour, a roof type
or a facade from the year it was built.

These files are small and hand-made, so they belong in git. What the pipeline fits from
UH's floor plans does not: that stays in `cache/twin/`, which is not in git, because UH
asks that the plans and anything derived from them are not passed on.
