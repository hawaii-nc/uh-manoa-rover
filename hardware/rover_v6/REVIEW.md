# Campus Rover v6: design review

What was tested, what holds up, what doesn't, and how hard v6 is to make. Reviewed 2026-12-13 against the committed model (`model/campus_rover_v6.FCStd`).

**Short version.**
- The layout works: nothing overlaps, the lid opens to 110°, every camera and the Jetson can be fitted and taken out with ordinary tools, and the build is mostly swapping parts on a v5.1 rover.
- Two things in the design should change before printing:
  1. **The corner cameras aim too far out.** At 45° the two depth cameras never see the middle of the rover's path. At 30° to 35° they cover it within stopping distance.
  2. **The corner pods bolt to a 1.2 mm hood skin.** That is thin for six M3 bolts holding a 100 g pod and a camera.
- Printing is the slow part: about **84 h and 1.2 kg of PETG**. Two of those prints (the hood front sections, 31 h each) can be skipped if v5.1 hood sections are already printed.

---

## 1. What doesn't make sense (ranked)

### 1.1 The corner cameras miss the path straight ahead (design)

The rover is 714 mm wide. The question is how much of that width the depth cameras see at each distance ahead of the bumper, compared with the distance the rover needs to stop.

Stopping from 1.2 m/s (the v5 cruise speed) with 0.3 s to react:
- 1.08 m at 1 m/s²;
- 1.80 m at 0.5 m/s², the gentle braking v5 uses on steep downhills.

| Corner aim | 0.5 m | 1.0 m | 1.5 m | 2.0 m | 3.0 m | Whole width seen from | Outer edge of view |
|---|---|---|---|---|---|---|---|
| **45° (as built)** | 0 % | 34 % | 30 % | 27 % | 19 % | never | ±88.5° |
| 40° | 3 % | 62 % | 71 % | 79 % | 96 % | 3.25 m | ±83.5° |
| 35° | 12 % | 90 % | 100 % | 100 % | 100 % | 1.25 m | ±78.5° |
| 30° | 22 % | 100 % | 100 % | 100 % | 100 % | 0.75 m | ±73.5° |

The percentages are the share of the rover's path width seen by a depth camera at that distance past the bumper.

- At 45°, two thirds of the path is not seen at 1 m, and the gap widens further out. Something low and narrow straight ahead (a bollard, a bag, a child's scooter) is seen only by the T265, which gives pose, not depth.
- At 30°, the whole path is seen from 0.75 m on. The rover gives up 15° at each side, and still sees to ±73.5°.

Both 35° and 30° were rebuilt and put through every check (overlaps, lid swing, camera views, tool access). Both pass. At 30° the pods stand 16.7 mm out at the side instead of 26 mm.

**Recommendation:** set `CORNER_YAW = 30` (or 35 if side view matters more) in `cad/design_v6.py` and rebuild.

To reproduce the table: `python cad/coverage_v6.py --table`. It assumes a 0.52 m minimum depth range (D455 class at 848 x 480), an 87° wide view, and 0.3 s to react (`ASSUMED` in the script).

### 1.2 The corner pods clamp a 1.2 mm skin (design)

Measured beside each of the six M3 holes (`assembly_checks.json`), the stack is a 3.0 mm pod flange plus **1.2 mm of hood skin**.
- The v5.1 hood corner has a 4 mm pad, but the v6 pod is larger and its bolts land on the thin skin beside it.
- PETG that thin can crack under a washer when tightened, and vibration on curbs works the joint loose.
- The upper corner bolt (bolt 5, at z 490) is worse: its nut sits across the edge of the old pad, a 2.8 mm step. A nut driver can't sit square on it.

**Fix:** `hood_FL` and `hood_FR` are reprinted for v6 anyway, so give them a 3 mm pad inside, around the corner opening, and move bolt 5 onto it. That costs a few grams and makes the joint 3 + 4.2 mm, with M3 x 12 bolts.

Until then, use large washers on the inside and tighten only snug (build guide, step 3).

### 1.3 Wrong numbers in the build guide (fixed in this review)

| Was | Now | Why |
|---|---|---|
| T265 pod: M4 x 16 | **M4 x 20** | The stack is 11 mm (pod 3 + hood 4 + back plate 4). A washer and a nyloc need about 7 mm more. At 16 mm the nyloc's insert doesn't reach the thread |
| USB cables 1.5 to 2 m | **2 m** | Routed along the hood, over the hinge loop and down the tub, the runs are 1.59 m (left depth), 1.69 m (T265) and 1.84 m (right depth), before ties and bends. The T265's own 1 m cable is too short |
| Corner pods 146 x 146 x 94 mm, 51 g | **152 x 152 x 94 mm, about 100 g + 34 g support** | The committed pod print files were from before the last visor change. They are replaced, and a test now checks each print file's volume against the model |
| Printed parts: about 0.55 kg | **about 0.9 kg of parts + 0.3 kg of support, 84 h** | The old estimate assumed 60 % of solid. These parts are mostly walls and slice at 81 to 96 % of solid |

### 1.4 Rain (design, open)

- The T265's face is flush with the hood skin, with no window.
- The depth cameras sit behind a visor, but their faces are open.
- The D455 and T265 have no water-resistance rating. The D457 is RealSense's sealed version.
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

- The depth cameras see the ground from 0.52 m out from the body, and a D455-class camera gives no depth closer than about 0.5 m.
- Below that, only the bumper switches stop the rover.
- That is normal for this class of camera. It is a reason to slow down in crowds rather than a reason to change the pods.

### 1.9 Smaller points

- **Hinge cables.** Three USB 3 cables flex at the hinge every time the lid opens. Leave a loop of at least 30 mm radius and tie them on both sides (build guide, step 5).
- **Heat.** The Jetson sits in the closed bay, 56 mm under the tote. Start in the 15 W mode and watch `tegrastats` (build guide, section 4).
- **T265.** It is discontinued. librealsense 2.53.1 is the last release that supports it.
- **FreeCAD validity.** `drive_arm_left`, a v5.1 part v6 doesn't touch, is flagged invalid by FreeCAD 1.0.2's checker after the file round trip. Its exported STL is a clean closed solid (177.0 cm³), so printing is not affected.

## 2. What makes sense

- **One computer, three cameras, no hub.** The Pi, the four webcams, their pods and the USB hub are gone. Each camera has its own port on the Jetson.
- **Small change from v5.1.** v6 changes 7 printed parts and keeps the frame, body, drive, battery, bay and tote. The two hood sections are the v5.1 sections with one cut, so they join the hinge and the other sections exactly as before.
- **Fits as modelled** (`checks.json`):
  - no overlaps;
  - the lid swings to 110° with no hits;
  - the depth views are 0 % blocked, the T265's 0.37 %;
  - the pods stay behind the bumper line and inside the wheel track;
  - the overall size is unchanged.
- **Can be put together** (`assembly_checks.json`):
  - each depth camera slides out backward 120 mm with nothing in the way;
  - the camera's 1/4-20 screw is reachable from below;
  - the T265 pod pushes in, and its four nuts are reachable behind the back plate;
  - the Jetson's USB plugs have 45 mm of room, and the board lifts straight out once the tote is out.
- **Power budget.** About 35 W on a 12 V regulator rated 54 W (4.5 A, [Pololu #5577](https://www.pololu.com/product/5577)), in the old 5 V regulator's place and fuse.

## 3. How easy is it to make

### Printing

Sliced with PrusaSlicer 2.7.2 (`cad/slice_v6.py`, settings in `cad/slice_petg.ini`: PETG, 0.2 mm layers, 4 walls, 20 % gyroid, organic supports past 45°), one set, as filed:

| Part | Filament | of which support | Time | Bed |
|---|---|---|---|---|
| `hood_FL` | 416 g | 103 g | 30.8 h | 256 mm |
| `hood_FR` | 423 g | 111 g | 31.0 h | 256 mm |
| `corner_pod_left` | 135 g | 34 g | 9.2 h | 220 mm |
| `corner_pod_right` | 135 g | 34 g | 9.3 h | 220 mm |
| `t265_pod` | 48 g | 0.4 g | 2.5 h | 220 mm |
| `strip_jetson_a`, `_b` | 8 g each | – | 0.5 h each | 220 mm |
| **Total** | **1.17 kg** | **0.28 kg** | **84 h** | |

Times are for a moderate-speed profile. A faster printer is quicker, but the filament and support figures change much less.

- **The hood sections are three quarters of the work.** They are v5.1's sections minus a 6.5 cm³ cut (the corner opening and six M3 holes). If v5.1 hood sections are already printed, cut them to the new shape instead of reprinting: that saves about 62 h and 0.84 kg. A printed template that fits over the corner would make the cut and the holes accurate.
- **The corner pods need support whichever way they lie.** All 26 axis and 45° orientations were sliced. The best one cuts support to 11 g, but stands the pod on an edge with no flat face on the bed, so it isn't usable. The orientation as filed (flange edge down, 34 g of support under the camera housing) is the practical one. Splitting the pod into a flat flange ring and a separate camera cradle would print both without support, at the cost of two more bolts and a joint.
- **The T265 pod and the strips** print flat with almost no support.

### Assembly

- **Tools:**
  - M3 and M4 nut drivers;
  - hex keys;
  - a driver for the two 1/4-20 camera screws;
  - a soldering iron for the three 10 kΩ pull-ups and the barrel-plug pigtail.
  - No special tools.
- **The fiddly steps:**
  1. The six nuts inside each hood corner, bolt 5 especially (section 1.2).
  2. Routing three 2 m USB 3 cables over the hinge without pulling a plug when the lid opens.
  3. Building librealsense 2.53.1 with the RSUSB backend on JetPack 6. This is software, but it is the step most likely to take an afternoon.

## 4. What was tested and how to run it again

| Check | Script | Result file |
|---|---|---|
| Rebuild from the committed FreeCAD file: assemble, checks, print files | `cad/assemble_v6.py --source model/campus_rover_v6.FCStd`, `cad/make_files_v6.py` | `parts.json` identical; `checks.json` identical; corner-pod print files were stale (replaced) |
| Opening and exporting in FreeCAD 1.0.2 (headless): STEP, STL, 3MF | `freecadcmd` on the FCStd | 229 parts; exports re-read as 229 solids; one v5.1 part flagged (1.9) |
| Overlaps, lid swing, camera views at 45°, 35° and 30° | `cad/assemble_v6.py` with `CORNER_YAW` changed | 0 hits at each aim |
| Tool reach, insertion, bolt grip, clearances, cable runs | `cad/assembly_checks_v6.py` | `assembly_checks.json` |
| Path coverage against stopping distance | `cad/coverage_v6.py --table` | table in 1.1 |
| Slicing: filament, support, time | `cad/slice_v6.py` | `print/slice_report.json` |
| Repo tests: the committed files agree with each other | `pytest -q tests/test_hardware_v6.py` | pass |

**Not tested**, because it needs the real parts: the silver cameras' make and size, the Jetson's hole spacing, real power draw and heat, and whether the cameras enumerate at USB 3 speed. The build guide lists these as assumptions.
