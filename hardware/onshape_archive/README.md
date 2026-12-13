# Onshape archive

The rover was designed in Onshape up to v5.1. These are the sources that lived only there, kept here so nothing is lost when the Onshape document goes. They are a record and are not maintained: the current model is `../rover_v6/model/campus_rover_v6.FCStd`, built by the scripts in `../rover_v6/cad/`.

| File | What |
|---|---|
| `rover_features.fs` | Onshape FeatureScript for v4.4: the parts you tune before printing, rebuilt from parameters, with the mate connectors the assembly used. It only runs in Onshape |
| `v4/rover_v4.py` | The v4 rover as CadQuery Python. Every layout number the later versions use comes from here (body outline, hinge, camera height, frame rails) |
| `v4/build4.py`, `v4/check4.py` | Virtual build (bolt lengths, tool access) and checks (steering clearances, servo loads) for v4 |
| `v4/cutplan.py` | Cut plan for the 2020 rails and sheet parts |
| `v4/render4.py`, `v4/render_steps.py`, `v4/build_web.py` | v4 renders and its web viewer |
| `v4/README.md` | The v4.4 write-up |

The v4 scripts read `out/parts.json`, which `rover_v4.py` writes. They need CadQuery (and VTK for the renders).

Not kept here: the STEP exports of v4.4, the v4.5.1 printed body and v5.1. They hold vendor models (RobStride RS00, Onshape's standard bearings and screws) that this public repository can't pass on. Export them from the Onshape document before it goes if you want your own copy. The v6 FreeCAD file has every part from them, with those vendor parts replaced by plain outside-size models.
