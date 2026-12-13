# Campus Rover v6: design review

What was tested, what holds up, what doesn't, and how hard v6 is to make. Reviewed 2026-12-13 against the committed model (`model/campus_rover_v6.FCStd`). Numbers marked "as built now" are from after the real parts were drawn in (section 0).

**Short version.**
- The layout works: nothing overlaps, the lid opens to 110°, every camera and the Jetson can be fitted and taken out with ordinary tools, and the build is mostly swapping parts on a v5.1 rover.
- Two things in the design were changed after the review (both **done**, same day):
  1. **The corner cameras aimed too far out.** At 45° the two depth cameras never saw the middle of the rover's path. They now aim 30° out and cover the whole path width from 0.75 m past the bumper, inside stopping distance.
  2. **The corner pods bolted to a 1.2 mm hood skin.** The hood front sections now have a 3 mm pad inside the skin under each pod, so the bolts clamp 4.2 mm of hood.
- Printing is the slow part: about **85 h and 1.22 kg of PETG**, three quarters of it the two hood front sections (33 to 34 h each).

---

## 0. After the review: the real parts drawn in (same day)

The silver cameras are **Intel RealSense D435 / D435i**. The model now draws the bought parts from their makers' published sizes instead of plain boxes (sources in the build guide, section 5):

| Part | Before | Now |
|---|---|---|
| Depth cameras | a 124 x 29 x 27 mm box (D455 size) | D435: 90 x 25 x 25 mm with rounded ends, lens and projector places, the 1/4-20 thread, 2x M3 on the back, USB-C in the end away from the colour lens |
| Corner pods | mirror images, 13 mm spare at each end of the camera | cut to the D435: 14 mm for a right-angle USB-C plug at the USB end only (inboard on the left pod, outboard on the right), 1 mm at the other end. Front reach 23.2 / 16.7 mm (was 26), side 3 mm (was 16.7); 76.6 cm³ (was 82.9) |
| Jetson | three blocks: the board, the I/O row and a 35 mm tall heatsink block | the carrier board with its holes, the I/O connectors, the module on its SO-DIMM socket, heatsink, fan and 40-pin header |
| RS00 motors | an outside-size cylinder | the RS00 with its output boss, rim notches, M3 holes and XT30(2+2) socket |
| Motor cable glands | two cylinders | PG13.5: dome, hex, thread through the floor and lock nut |
| Bumper switches | a block with a roller | subminiature roller lever switch with its two mounting holes, lever and roller |

All the checks ran again (section 4) and pass:
- overlaps: 0 in 36 pairs, now including the RS00s, glands and switches against everything;
- lid swing to 110°: 0 hits;
- D435 views 0 % blocked, ground seen from 0.56 m; the T265 is 0.18 % blocked (was 0.86 %) because the pods' outer ends are shorter;
- the right-angle USB-C plug fits in its room with nothing in the way; every bolt, the tripod screw and the Jetson are reachable as before;
- the D435 gives depth from about 0.18 m at 848 x 480 (Intel's tuning guide), not 0.52 m, so at 0.5 m past the bumper the depth cameras now cover 85 % of the path width (was 22 %);
- printing: 1.22 kg and 85 h (was 1.25 kg and 90 h); each pod is 109 g and 7 h (was 140 g and 10 h).

Still assumed: the Jetson's 86 x 58 mm hole pattern and its connector places, the D435's thread depth, the gland's hex size and the bumper switch's make. The tote is still a placeholder box, as decided.

## 1. What doesn't make sense (ranked)

### 1.1 The corner cameras missed the path straight ahead (design, done: now 30°)

The rover is 714 mm wide. The question is how much of that width the depth cameras see at each distance ahead of the bumper, compared with the distance the rover needs to stop.

Stopping from 1.2 m/s (the v5 cruise speed) with 0.3 s to react:
- 1.08 m at 1 m/s²;
- 1.80 m at 0.5 m/s², the gentle braking v5 uses on steep downhills.

| Corner aim | 0.5 m | 1.0 m | 1.5 m | 2.0 m | 3.0 m | Whole width seen from | Outer edge of view |
|---|---|---|---|---|---|---|---|
| 45° (first drawing) | 0 % | 34 % | 30 % | 27 % | 19 % | never | ±88.5° |
| 40° | 3 % | 62 % | 71 % | 79 % | 96 % | 3.25 m | ±83.5° |
| 35° | 12 % | 90 % | 100 % | 100 % | 100 % | 1.25 m | ±78.5° |
| 30° (at the review) | 22 % | 100 % | 100 % | 100 % | 100 % | 0.75 m | ±73.5° |
| **30° with the D435's near limit (as built now)** | 85 % | 100 % | 100 % | 100 % | 100 % | 0.75 m | ±73.5° |

The percentages are the share of the rover's path width seen by a depth camera at that distance past the bumper.

- At 45°, two thirds of the path is not seen at 1 m, and the gap widens further out. Something low and narrow straight ahead (a bollard, a bag, a child's scooter) is seen only by the T265, which gives pose, not depth.
- At 30°, the whole path is seen from 0.75 m on. The rover gives up 15° at each side, and still sees to ±73.5°.

Both 35° and 30° were rebuilt and put through every check (overlaps, lid swing, camera views, tool access). Both pass. At 30° the pods stand 16.7 mm out at the side instead of 26 mm.

**Done:** `CORNER_YAW = 30` in `cad/design_v6.py`, and the model, print files, checks and images rebuilt. The two views now cross 0.73 m past the bumper; nearer than that a small triangle straight ahead has no depth (`images/v6_camera_coverage.png`).

To reproduce the table: `python cad/coverage_v6.py --table`. The review's rows assumed a 0.52 m minimum depth range (D455 class at 848 x 480). The script now uses the D435's 0.18 m at 848 x 480, which raises the 0.5 m column (85 / 69 / 53 / 37 % at 30 / 35 / 40 / 45°) and leaves the others as they were. It assumes an 87° wide view and 0.3 s to react (`ASSUMED` in the script).

### 1.2 The corner pods clamped a 1.2 mm skin (design, done: 3 mm pad)

Measured beside each of the six M3 holes, the stack was a 3.0 mm pod flange plus **1.2 mm of hood skin**.
- The v5.1 hood corner has a 4 mm pad, but the v6 pod is larger and its bolts land on the thin skin beside it.
- PETG that thin can crack under a washer when tightened, and vibration on curbs works the joint loose.
- The upper corner bolt (bolt 5, at z 490) was worse: its nut sat across the edge of the old pad, a 2.8 mm step, and a nut driver couldn't sit square on it.

**Done:** `hood_FL` and `hood_FR` are reprinted for v6 anyway, so each now has a 3 mm pad inside the skin under the whole flange (`hood_corner_pad` in `cad/design_v6.py`). It buries the old pad's edge, so bolt 5 didn't need to move.
- Measured again (`assembly_checks.json`): every bolt clamps 3.0 mm of flange and 4.2 mm of hood, and all twelve nuts are reachable with a nut driver.
- The bolts go from M3 x 10 to **M3 x 12**.
- The pads add about 40 g and 2 h of printing to each hood section.
- Because the v6 sections now add material, v5.1 hood sections that are already printed can't simply be cut to the new shape.

### 1.3 Wrong numbers in the build guide (fixed in this review)

| Was | Now | Why |
|---|---|---|
| T265 pod: M4 x 16 | **M4 x 20** | The stack is 11 mm (pod 3 + hood 4 + back plate 4). A washer and a nyloc need about 7 mm more. At 16 mm the nyloc's insert doesn't reach the thread |
| USB cables 1.5 to 2 m | **2 m** | Routed along the hood, over the hinge loop and down the tub, the runs are 1.62 m (left depth), 1.69 m (T265) and 1.86 m (right depth) at 30°, before ties and bends. The T265's own 1 m cable is too short |
| Corner pods 146 x 146 x 94 mm, 51 g | **152 x 157 x 94 mm, about 100 g + 38 g support** (at 30°) | The committed pod print files were from before the last visor change. They are replaced, and a test now checks each print file's volume against the model |
| Printed parts: about 0.55 kg | **about 0.97 kg of parts + 0.28 kg of support, 90 h** (at 30°, with the hood pads) | The old estimate assumed 60 % of solid. These parts are mostly walls and slice at 81 to 96 % of solid |

### 1.4 Rain (design, open)

- The T265's face is flush with the hood skin, with no window.
- The depth cameras sit behind a visor, but their faces are open.
- The D435 and T265 have no water-resistance rating. The D457 is RealSense's sealed version.
- Mānoa gets frequent showers.

Either don't drive in rain, or add windows. A window in front of an IR projector reflects the pattern back into the depth sensors unless it is tilted and very close to the lens, so that needs a test with the real camera before it goes into the model.

### 1.5 The cameras ride on the lid (design, keep but calibrate)

All three cameras are on the hood, which hinges open. Their position relative to the wheels depends on how the lid sits when latched. The BNO085 is in the bay, under the lid.

- Calibrate camera-to-body with the lid latched.
- After any time the lid has been opened, check calibration against a fixed target, or compare the T265's IMU with the BNO085.
- Moving the cameras off the lid would mean a new fixed front structure. That is a bigger change than v6 set out to make.

### 1.6 Power to the Jetson (how it is used)

- Pulling the XT90-S key cuts the Jetson off with no shutdown. On a microSD card that risks a corrupted file system. Shut down first (`sudo poweroff`), and prefer an NVMe drive.
- The E-stop is fine: it cuts the drive through the SSR and leaves the Jetson running.

### 1.7 USB (check on the real board)

The four USB-A ports on the Orin Nano developer kit share one internal hub, about 10 Gbit/s in total ([NVIDIA forum](https://forums.developer.nvidia.com/t/what-is-total-usb-bandwith-of-the-4-usb-ports/250485), [another thread](https://forums.developer.nvidia.com/t/multiple-usb-cameras-limited-to-10gb-s-total/289218)).

- Three cameras at 30 fps need about 1.6 Gbit/s, so bandwidth is fine.
- Users report USB 3 devices on that hub coming up at USB 2 speed. The CANable is a USB 2 device on the same hub.
- After wiring, `lsusb -t` must show **5000M** for each camera.
- If it doesn't, the kit has its own CAN controller. It needs a header soldered at J17 and a 3.3 V transceiver ([NVIDIA's CAN guide](https://docs.nvidia.com/jetson/archives/r36.4.4/DeveloperGuide/HR/ControllerAreaNetworkCan.html), [forum thread](https://forums.developer.nvidia.com/t/can-bus-functionality-on-jetson-orin-nano-dev-kit/305509)). That frees the port and drops the CANable.

### 1.8 Close in, nothing gives depth (accept, slow down)

- The depth cameras see the ground from 0.56 m out from the body (0.52 m at the review, before the D435 pods). The D435 gives depth from about 0.18 m, so the limit is where the ground comes into view, not the camera.
- Nearer than that, and in the small triangle straight ahead before the views cross (0.73 m), only the bumper switches stop the rover.
- That is a reason to slow down in crowds rather than a reason to change the pods.

### 1.9 Smaller points

- **Hinge cables.** Three USB 3 cables flex at the hinge every time the lid opens. Leave a loop of at least 30 mm radius and tie them on both sides (build guide, step 5).
- **Heat.** The Jetson sits in the closed bay, 56 mm under the tote. Start in the 15 W mode and watch `tegrastats` (build guide, section 4).
- **T265.** It is discontinued. librealsense 2.53.1 is the last release that supports it.
- **FreeCAD validity.** `drive_arm_left`, a v5.1 part v6 doesn't touch, is flagged invalid by FreeCAD 1.0.2's checker after the file round trip. Its exported STL is a clean closed solid (177.0 cm³), so printing is not affected.

## 2. What makes sense

- **One computer, three cameras, no hub.** The Pi, the four webcams, their pods and the USB hub are gone. Each camera has its own port on the Jetson.
- **Small change from v5.1.** v6 changes 7 printed parts and keeps the frame, body, drive, battery, bay and tote. The two hood sections are the v5.1 sections with a pad added inside the corner and one cut, so they join the hinge and the other sections exactly as before.
- **Fits as modelled** (`checks.json`):
  - no overlaps;
  - the lid swings to 110° with no hits;
  - the depth views are 0 % blocked, the T265's 0.18 % (as built now; 0.86 % at the review);
  - the pods stay behind the bumper line and inside the wheel track;
  - the overall size is unchanged.
- **Can be put together** (`assembly_checks.json`):
  - each depth camera slides out backward 120 mm with nothing in the way;
  - the camera's 1/4-20 screw is reachable from below;
  - the T265 pod pushes in, and its four nuts are reachable behind the back plate;
  - the Jetson's USB plugs have 45 mm of room, and the board lifts straight out once the tote is out;
  - (as built now) the D435's right-angle USB-C plug fits in its room with nothing in the way.
- **Power budget.** About 35 W on a 12 V regulator rated 54 W (4.5 A, [Pololu #5577](https://www.pololu.com/product/5577)), in the old 5 V regulator's place and fuse.

## 3. How easy is it to make

### Printing

Sliced with PrusaSlicer 2.7.2 (`cad/slice_v6.py`, settings in `cad/slice_petg.ini`: PETG, 0.2 mm layers, 4 walls, 20 % gyroid, organic supports past 45°), one set, as filed:

| Part | Filament | of which support | Time | Bed |
|---|---|---|---|---|
| `hood_FL` | 471 g | 107 g | 33.9 h | 256 mm |
| `hood_FR` | 464 g | 100 g | 33.3 h | 256 mm |
| `corner_pod_left` | 109 g | 15 g | 6.9 h | 220 mm |
| `corner_pod_right` | 108 g | 15 g | 6.9 h | 220 mm |
| `t265_pod` | 48 g | 0.4 g | 2.5 h | 220 mm |
| `strip_jetson_a`, `_b` | 8 g each | – | 0.5 h each | 220 mm |
| **Total** | **1.22 kg** | **0.24 kg** | **84.5 h** | |

These are for the design as built now (30°, hood pads, D435 pods). At the review, with 45° and no pads, the set was 1.17 kg and 84 h; with 30° and the pads, before the D435 pods, 1.25 kg and 90 h.

Times are for a moderate-speed profile. A faster printer is quicker, but the filament and support figures change much less.

- **The hood sections are three quarters of the work.** They are v5.1's sections with a 3 mm pad added inside the corner and the corner opening and six M3 holes cut. Before the pad, already-printed v5.1 sections could have been cut to shape instead; now the pad has to be printed with them.
- **The corner pods need support whichever way they lie.** All 26 axis and 45° orientations were sliced. The best one cuts support to 11 g, but stands the pod on an edge with no flat face on the bed, so it isn't usable. The orientation as filed at the review (flange edge down, 38 g of support under the camera housing at 30°) was the practical one. The smaller D435 pods now lie on the flange's side strip with the housing standing up, which takes 15 g of support. Splitting the pod into a flat flange ring and a separate camera cradle would print both without support, at the cost of two more bolts and a joint.
- **The T265 pod and the strips** print flat with almost no support.

### Assembly

- **Tools:**
  - M3 and M4 nut drivers;
  - hex keys;
  - a driver for the two 1/4-20 camera screws;
  - a soldering iron for the three 10 kΩ pull-ups and the barrel-plug pigtail.
  - No special tools.
- **The fiddly steps:**
  1. The six nuts inside each hood corner. All are reachable now that the pad gives them a flat seat (section 1.2), but they are in a tight space.
  2. Routing three 2 m USB 3 cables over the hinge without pulling a plug when the lid opens.
  3. Building librealsense 2.53.1 with the RSUSB backend on JetPack 6. This is software, but it is the step most likely to take an afternoon.

## 4. What was tested and how to run it again

| Check | Script | Result file |
|---|---|---|
| Rebuild from the committed FreeCAD file: assemble, checks, print files | `cad/assemble_v6.py --source model/campus_rover_v6.FCStd`, `cad/make_files_v6.py` | `parts.json` identical; `checks.json` identical; corner-pod print files were stale (replaced) |
| Opening and exporting in FreeCAD 1.0.2 (headless): STEP, STL, 3MF | `freecadcmd` on the FCStd | 229 parts; exports re-read as 229 solids; one v5.1 part flagged (1.9) |
| Overlaps, lid swing, camera views at 45°, 35° and 30° | `cad/assemble_v6.py` with `CORNER_YAW` changed | 0 hits at each aim; 30° again with the hood pad, 0 hits |
| Tool reach, insertion, bolt grip, clearances, cable runs | `cad/assembly_checks_v6.py` | `assembly_checks.json` |
| Path coverage against stopping distance | `cad/coverage_v6.py --table` | table in 1.1 |
| Slicing: filament, support, time | `cad/slice_v6.py` | `print/slice_report.json` |
| After the change: rebuild from the new FreeCAD file | `cad/assemble_v6.py --source model/campus_rover_v6.FCStd` | all 229 parts identical to the build that wrote it |
| After the real parts were drawn in: all of the above again | every script above, then `cad/to_freecad.py` and a rebuild from the new FreeCAD file | 0 hits; all 229 parts identical after the round trip |
| Repo tests: the committed files agree with each other | `pytest -q tests/test_hardware_v6.py` | pass |

**Not tested**, because it needs the real parts: the Jetson's hole spacing, real power draw and heat, and whether the cameras enumerate at USB 3 speed. The build guide lists these as assumptions. The silver cameras' make, open at the review, is now known: RealSense D435 / D435i (section 0).
