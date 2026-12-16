# Campus Rover v6.1 hardware

v6.1 is v5.1 with new compute, new cameras and a new rear drive:

- **Compute:** a Jetson AGX Xavier developer kit replaces the Raspberry Pi 5. It runs perception and navigation, strapped into a printed tray on the bay floor.
- **Cameras:** four Intel RealSense D435i, all looking 8° down:
  - one in the middle of the hood front, in the old stereo-bar opening;
  - one in each front corner, aimed 70° out to watch the sides;
  - one in the middle of the hood's rear wall, looking straight back.

  Together they replace the four webcams and their pods. They plug into a powered USB 3 hub hung under the hood roof, so only the hub's cable and its 5 V lead cross the lid hinge; the v5.1 regulator that fed the Pi now feeds the hub. Each camera is held twice in its pod, by its 1/4-20 screw and by a printed retainer over its back, so none can drop out with the lid open.
- **Rear drive:** two goBILDA 5203-2402-0100 Yellow Jacket motors (12 V, 60 rpm) replace the RobStride RS00s, on a RoboClaw 2x15A that the Jetson drives over its serial port. A Mean Well DDR-120C-12 makes their 12 V from the switched 48 V, so the E-stop still cuts the drive. They drive the rover with a large torque margin, but its top speed is 0.47 m/s (`BUILD_GUIDE.md`, section 5).

The phone was already gone in v5. The Pi and its strips are removed; its 5 V regulator moves over to power the hub. v6.0's T265, CAN bus and CANable are gone.

The model no longer lives in Onshape. **The master is the FreeCAD file `model/campus_rover_v6.FCStd`.** FreeCAD is free (LGPL) and runs on Windows, macOS and Linux. The Python scripts in `cad/` rebuild the v6 parts, run the checks and write the print files.

Start with `BUILD_GUIDE.md`: what changes from v5.1, parts to buy, print and fit, the wiring, the first power-up on the Jetson, and the four stages to a first campus scan (section 6).

![v6 overview](images/v6_overview.png)

| Path | What |
|---|---|
| `model/campus_rover_v6.FCStd` | The whole rover: 255 parts in 9 groups, each named and coloured. Open it in FreeCAD 1.0 or newer |
| `print/` | Print files for the parts that are new or changed in v6: STL and 3MF, already in print orientation. `print_parts.json` lists each part's size, bed fit and mass; `slice_report.json` the slicer's filament, support and time |
| `parts.json` | Every part: group, printed or bought, size and position, and whether it is new in v6 |
| `checks.json` | Results of the checks: overlaps, lid swing, wheel travel with the motors on the arms, camera views, the drive's coupling, overall size |
| `drive_check.json` | Can the 5203s drive the rover: speed, torque and current on the flat, up the steepest slope and over lips, against the other 5203 ratios |
| `assembly_checks.json` | Can it be put together: tool reach, camera insertion, bolt grip, clearances, the Jetson's and the hub's plugs, USB cable runs |
| `REVIEW.md` | Design review: what holds up, what should change, and how much work it is to print and build |
| `images/` | Renders, camera coverage, wiring diagram (`wiring_v6.svg` / `.png`) |
| `BUILD_GUIDE.md` | The build guide |
| `cad/design_v6.py` | The v6 parts, set by parameters: camera pods, the motor mounts and hubs, the board strips, the converter and Jetson trays, the hub cradle, and the bought parts drawn from their makers' sizes. Every number says where it came from; `ASSUMED` marks the ones nobody has measured yet |
| `cad/drive_check_v6.py` | The drive check (`drive_check.json`). Standard library only |
| `cad/assemble_v6.py` | Builds v6 from a named model (the FreeCAD file, or the v5.1 STEP it was first made from). Runs the checks, writes the STEP, `parts.json` and meshes |
| `cad/to_freecad.py` | Writes the FreeCAD file from `assemble_v6.py`'s output |
| `cad/make_files_v6.py` | Print files (STL + 3MF) in print orientation |
| `cad/assembly_checks_v6.py` | The assembly checks (`assembly_checks.json`) |
| `cad/slice_v6.py`, `cad/slice_petg.ini` | Slices the print files with PrusaSlicer's command line (`print/slice_report.json`) |
| `cad/review_v6.py`, `cad/review/index.html` | The design-review page: the whole model in the browser, with a guided tour, the lid, pull-apart, a section cut, measuring, camera views and the checks |
| `cad/turntable_v6.py` | The review page's turntable frames, drawn by the page itself in headless Chromium, for viewers where 3D does not start |
| `cad/bom_v6.py` | The review page's parts list: every part in one row, marked have, buy, print or already on the v5.1 rover, and what is bought but not drawn |
| `cad/renders_v6.py`, `cad/coverage_v6.py`, `cad/wiring_v6.py` | Renders, camera coverage plot, wiring diagram |
| `cad/fcstd.py`, `cad/step_names.py` | Read a FreeCAD file or a named STEP without FreeCAD |
| `cad/base/hood_front_v5_1.brep`, `cad/base/hood_rear_v5_1.brep` | The v5.1 hood front and rear sections before v6 cut them, so the cuts can be made again |

The large outputs are not in git: the STEP (30 MB) and the review model. The scripts write them.

## Working in FreeCAD

1. Install FreeCAD 1.0 or newer from [freecad.org](https://www.freecad.org/downloads.php) and open `model/campus_rover_v6.FCStd`.
2. The tree has one group per subsystem:
   - v6 cameras
   - v6 compute
   - v6.1 drive
   - v6.1 motor power
   - body
   - bay
   - power and electronics
   - frame
   - drive and steering

   Hide a group with the space bar. Click a part in the 3D view to find it in the tree.
3. **Measure:** use *Measure* in the toolbar (FreeCAD 1.0) and click two edges or faces.
4. **Print one part:**
   - Select it in the tree, then *File → Export*.
   - Pick *3MF* or *STL*. Your slicer can lay it flat.
   - The files in `print/` are already oriented.
5. **Share the whole model:** *File → Export → STEP with colors (\*.step)*. Any CAD program opens it, Onshape included.
6. **Change a part:** each part is a plain solid. Either edit it in FreeCAD (for example *Part → Boolean* to cut a hole), or copy it into a *Part Design* body and add features to that.

**Which parts the scripts own:** the v6 parts, the four hood sections they cut (`hood_FL`, `hood_FR`, `hood_RL`, `hood_RR`) and the two wheel shafts they shorten are built by `cad/design_v6.py`. Running `assemble_v6.py` again rebuilds them and overwrites a change made to them in FreeCAD. Change those through the parameters in `design_v6.py`.

Everything else comes through as it is in the FreeCAD file. A part you moved or reshaped in FreeCAD stays that way.

## Rebuilding with the scripts

You need Python 3.10 or newer, and FreeCAD for step 3. Run the commands from `hardware/rover_v6`.

1. Make a Python environment for the CAD scripts:

   ```bash
   python -m venv cadenv
   ```

   ```bash
   . cadenv/bin/activate
   ```

   ```bash
   pip install build123d matplotlib numpy playwright pillow
   ```

2. Build the model and run the checks. Output goes to `$ROVER_V6_WORK/out` (default `~/rover_v6_work/out`):

   ```bash
   python cad/assemble_v6.py --source model/campus_rover_v6.FCStd
   ```

3. Write the FreeCAD file again. This needs FreeCAD's own Python, so run it inside FreeCAD. Under Linux without a screen, use `xvfb-run -a freecad` (the GUI keeps the colours):

   ```bash
   ROVER_V6_FCSTD=model/campus_rover_v6.FCStd freecad cad/to_freecad.py
   ```

4. Print files for the v6 parts. Add `--all` for every printed part on the rover:

   ```bash
   python cad/make_files_v6.py --dest print
   ```

   Then the assembly checks and, with PrusaSlicer installed, the slicer report:

   ```bash
   python cad/assembly_checks_v6.py
   ```

   ```bash
   python cad/slice_v6.py
   ```

5. The review page (then open `http://localhost:8000`), and its turntable: the model drawn from 180 angles, which the page shows where a browser cannot start 3D (needs Playwright's Chromium):

   ```bash
   python cad/review_v6.py
   ```

   ```bash
   python cad/turntable_v6.py
   ```

   ```bash
   cd ~/rover_v6_work/out/review && python -m http.server 8000
   ```

6. Renders, coverage plot and wiring diagram. `CHROMIUM` is only needed if Playwright has no browser of its own:

   ```bash
   python cad/renders_v6.py
   ```

   ```bash
   python cad/coverage_v6.py
   ```

   ```bash
   python cad/wiring_v6.py images png
   ```

**To change a camera or the Jetson:**
1. Edit the numbers at the top of `cad/design_v6.py`. For example:
   - `DEPTH` for the depth camera's size
   - `CORNER_YAW` for how far out the corner cameras aim, `END_TILT` for the front and rear cameras' tilt
   - `AGX`, `AGX_X0`, `AGX_IO_REAR` for the Jetson's size, place and connectors (its tray follows)
   - `USB_HUB`, `USB_HUB_PORTS` for the hub's size and ports (its cradle follows)
   - `ROBOCLAW_XY`, `VCLAMP_XY`, `DDR_XY` for where the motor boards sit
   - `GB_FACE_Y`, `HUB_Y0`, `SHAFT_Y0` for the motor, its hubs and where the wheel shaft starts
2. Run steps 2 to 4 again.
3. Look at the checks it prints: overlaps, lid swing, wheel travel and camera views must still show no hits.
4. If a camera moved, copy `cameras` from the new `checks.json` into `rig` in `sites/uh_manoa/camera.yaml` (`tests/test_rig.py` fails until they match). The campus simulator then uses the new places: `campus-rover sim-rig` (see `docs/DATASET.md`). `python cad/coverage_v6.py --rig 30` writes a camera file with the corners at another aim, to compare the two on the campus.

**To check another motor:** add it to `MOTORS` in `cad/drive_check_v6.py` (from its spec sheet) and run `python cad/drive_check_v6.py`. The rover's mass, weight split, rolling resistance and friction are at the top of the script, marked `ASSUMED`.

The scripts also need `hardware/rover_v5/cad/` (shared helpers) and `src/campus_rover/viewer/vendor/` (three.js for the renders and the review page).

## Where v6 came from

v6 was built from the v5.1 assembly exported from Onshape as a named STEP. The STEP is not in git because it holds vendor models (the RobStride RS00, Onshape's standard bearings and screws). v6.0 replaced the RS00 with a model drawn from RobStride's published sizes; v6.1 takes it out. In the FreeCAD file the bought parts are models drawn in `cad/design_v6.py` from the makers' published sizes: the D435i, the Jetson AGX Xavier kit, the USB hub, the goBILDA 5203s and hubs, the RoboClaw, VClamp and DDR-120C-12, the PG13.5 glands and the roller lever switches. goBILDA's own CAD was only measured, not copied. The bearings and screws are plain outside-size models. `BUILD_GUIDE.md` (section 5) lists the sources and what is still assumed.

The Onshape-only sources that are not in this repo elsewhere (the v4.4 FeatureScript and the v4 Python scripts) are kept in `hardware/onshape_archive/`.
