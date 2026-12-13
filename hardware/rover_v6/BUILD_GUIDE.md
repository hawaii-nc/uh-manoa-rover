# Campus Rover v6: build guide

v6 keeps all of v5.1: frame, body, RS00 rear drive, steering, 48 V battery, bay grid and tote. Two things change:

- **Compute:** a Jetson Orin Nano developer kit replaces the Raspberry Pi 5. It does perception and navigation.
- **Cameras:** three cameras replace the four webcams, their pods and the USB hub:
  - an Intel RealSense T265 in the middle of the hood front;
  - two Intel RealSense D435 (or D435i) depth cameras, one in each front corner.

The phone was already gone in v5. Build everything else as in the v5 guide (`../rover_v5/BUILD_GUIDE.md`). This guide covers only what changes.

The bought parts in the model are drawn from their makers' published sizes, not as plain boxes: the D435s, the Jetson kit, the RS00 motors, the PG13.5 cable glands and the bumper switches (section 5 says where each number came from and which are still assumed). The tote is still the v5.1 placeholder box.

![v6 front](images/v6_front.png)

| | v5.1 | v6 |
|---|---|---|
| Compute | Raspberry Pi 5 | Jetson Orin Nano developer kit (8 GB; the "Super" kit is the same board) |
| Cameras | 4 webcams: a stereo pair in the hood front, one in each front corner, on a USB hub | T265 in the hood front (tracking: two fisheyes + IMU), and a RealSense D435 in each front corner aimed 30° out, each on its own USB 3 port |
| Compute power | 5 V regulator (D42V55F5) into the Pi's GPIO pins | 12 V regulator (D42V55F12, same footprint and place) into the Jetson's DC jack |
| E-stop and bumper inputs | Pi GPIO with pull-ups in software | Jetson header pins 11, 13, 15 with 10 kΩ pull-ups on the wires (the Jetson has no software pull-ups) |
| Printed parts new or changed | – | 7 parts: 2 corner pods, the T265 pod, 2 hood front sections, 2 slot strips. About 1.22 kg of PETG with support, 85 h of printing (section 1c) |
| Size | 756 x 714 x 570 mm | the same. The corner pods stand 23 mm (left) and 17 mm (right) out of the hood at the front and 3 mm at the side, but stay behind the bumper line and inside the wheel track |
| Runtime (estimate) | 9 to 13 h at 30 to 45 W | about 6 to 9.5 h at 42 to 67 W (the Jetson and depth cameras draw more than the Pi and webcams) |

---

## 1. Parts

### 1a. Take out (from v5.1)

![what comes out](images/v6_removed.png)

| Part | Why |
|---|---|
| Raspberry Pi 5 and its two slot strips | the Jetson replaces it |
| 4 webcams: the front stereo pair and the two corner cameras | replaced by the T265 and the two depth cameras |
| Stereo pod and its back cap, both corner pods and their caps | replaced by the T265 pod and the two new corner pods |
| USB hub and its bracket | the Jetson has four USB 3 ports, one per camera plus the CANable |
| Pololu D42V55F5 (5 V) | replaced by the D42V55F12 (12 V) in the same place |
| The two hood front sections (`hood_FL`, `hood_FR`) | reprinted with the new corner openings and a 3 mm pad inside each corner for the pod's nuts |

**Keep:**
- The stereo back plate inside the hood front: the T265 pod bolts through it.
- The 3 A 58 V fuse: it now feeds the Jetson's regulator.
- Everything else, including the E-stop, BNO085, PCA9685, 74AHCT125, CANable and the bay fan.

### 1b. Buy

| Qty | Part | What must match | Example | About |
|---|---|---|---|---|
| 1 | Jetson Orin Nano developer kit | 8 GB, with its heatsink and fan | NVIDIA Jetson Orin Nano Super Developer Kit | $249 (NVIDIA list price) |
| 1 | 12 V regulator | input ≥ 60 V, 12 V, ≥ 3.5 A | Pololu D42V55F12 (#5577), 12 V 4.5 A, 12–60 V in | check Pololu |
| 1 | DC barrel plug pigtail | 5.5 x 2.5 mm, center positive, 18 AWG | – | ~$3 |
| 1 | RealSense T265 | – | you have it | – |
| 2 | Intel RealSense D435 or D435i | 90 x 25 x 25 mm, 1/4-20 thread underneath, USB-C in one end. The pods are cut to this camera | you have them | – |
| 3 | USB 3 cable, 2 m | T265: USB 3 Micro-B. D435s: USB-C at the camera, with a **right-angle plug whose cable leaves toward the back of the camera**. The pod leaves 14 mm beside the port (the model's plug head stands 12 mm out), so a straight plug (35 mm) doesn't fit. Routed over the hinge the runs are 1.6 to 1.9 m, so the T265's own 1 m cable is too short | – | ~$8 each |
| 3 | 10 kΩ resistor, 1/4 W | – | – | – |
| 2 | 1/4-20 x 5/16 in screw (about 8 mm) | 3 mm pod floor + 5 mm into the camera. Never longer than the camera's thread is deep | – | – |
| 12 | M3 x 12 + 2 washers + nut | corner pods to the hood, 6 per pod, nuts inside. They clamp the 3 mm flange and 4.2 mm of hood (the skin and the pad inside it) | – | – |
| 4 | M4 x 20 + washer + nyloc | T265 pod through the hood front and the back plate, the same holes the stereo pod used. The stack is 11 mm (pod 3 + hood 4 + plate 4), so 16 mm is too short for the nyloc | – | – |
| 2 | M3 x 6 | T265 to its pod. The T265's threads are shallow: low torque | – | – |
| 4 | Standoff 6 mm + screws to fit the Jetson's holes (M2.5 on most boards) | – | – | – |
| 4 | M3 x 10 + nut | slot strips to tile T3, as in v5 | – | – |

No longer needed from the v5 list: the D42V55F5 (5 V regulator).

### 1c. Print

All files are in `print/`, as STL and 3MF, already in print orientation. `print_parts.json` lists the same.

Filament and time are from PrusaSlicer (`cad/slice_v6.py`, results in `print/slice_report.json`): PETG, 0.2 mm layers, 4 walls, 20 % gyroid, supports past 45°. A faster printer takes less time.

| File | Qty | Size (mm) | Filament (of it support) | Time | Settings and notes |
|---|---|---|---|---|---|
| `corner_pod_left` / `corner_pod_right` | 1 + 1 | 149 x 94 x 129 / 143 x 94 x 129 | 109 g (15 g) / 108 g (15 g) | 7 h each | PETG or ASA, 4 walls. Lies on the outer face of the flange's side strip, the housing standing up; tree supports under the housing. **Not mirror images:** the room for the USB plug is at the camera's USB end, inboard on the left pod and outboard on the right |
| `hood_FL` / `hood_FR` | 1 + 1 | 230 x 245 x 201 | 471 g (107 g) / 464 g (100 g) | 34 h / 33 h | Same settings as the other hood sections. **Needs a 256 mm bed** (as the v4.5.1 body pieces already did). Each has a 3 mm pad inside the skin round the corner opening, for the pod's nuts |
| `t265_pod` | 1 | 60 x 210 x 18.5 | 48 g | 2.5 h | PETG or ASA. Flange face down; the 45° window chamfer prints without support |
| `strip_jetson_a` / `strip_jetson_b` | 1 + 1 | 106 x 20 x 5 | 8 g each | 0.5 h each | PETG or PLA, flat. M3 nuts slide into the channel underneath |
| **One set** | | | **1.22 kg (0.24 kg)** | **85 h** | |

**Already have v5.1 hood sections printed?** The v6 `hood_FL` and `hood_FR` are the v5.1 sections with a 3 mm pad added inside the corner skin and the corner opening and six M3 holes cut. The pad is what the old sections lack, so they can't simply be cut to the new shape: the 1.2 mm skin alone is too thin to clamp (`REVIEW.md`, 1.2). Reprint them.

The hood front sections have a closed 10 x 34 x 10 mm pocket behind the latch keeper in the model (it was in v5.1 too). The print files fill it.

---

## 2. Build steps

### Step 1. Strip
Take out the red parts in the picture above. Pull the XT90-S key first.

### Step 2. Hood front sections
Swap the two front sections of the hood for the reprinted `hood_FL` and `hood_FR`. They join the other sections and the hinge exactly as before.

### Step 3. Corner pods and depth cameras
![corner pod](images/v6_corner_pod.png)

1. **Fit the pod.**
   - From outside, push the pod's camera housing into the corner opening until the flange lies on the hood.
   - Fit 6x M3 x 12 from outside, with washers and nuts inside: two on the front wall, two on the side wall, two on the corner.
   - The nuts sit on the 3 mm pad inside the hood. Tighten them snug.
2. **Plug the USB cable into the camera first.** The D435's USB-C port is in the end away from its colour lens. The right-angle plug goes in the room at that end of the housing (inboard on the left pod, outboard on the right), with the cable leaving backward.
3. **Fit the camera.**
   - Open the lid. Slide the camera into the housing from behind until its face rests on the front lips.
   - The end stops keep it from sliding sideways.
4. **Screw it down.** Fit the 1/4-20 screw up through the housing floor into the camera's thread. Snug, not tight.

![corner pod from inside](images/v6_corner_pod_inside.png)

The camera looks 30° out from straight ahead and 8° down. The visor in front of its face keeps rain off and stays clear of the lenses' view (checked, section 5).

### Step 4. T265 pod
1. Set the T265 in the pod's cradle, lenses toward the window. Fit 2x M3 x 6 from behind into its back. Turn them gently.
2. Plug in the USB cable.
3. From outside, push the cradle through the old stereo opening in the hood front. The flange lies on the skin.
4. Fit 4x M4 x 20 through the flange, the hood front and the stereo back plate, with nylocs inside. These are the stereo pod's old holes.

The T265 face sits flush with the hood skin, and its window is chamfered at 45° so the fisheyes see past the flange.

### Step 5. USB cables over the hinge
The three cameras ride on the lid, so their cables cross the hinge.
1. Run the three cables along the inside of the hood to the hinge.
2. Leave a loop at the hinge, then take them down into the bay to the Jetson.
3. Open the lid all the way (it was checked to 110°) and make sure no plug pulls.
4. Tie the cables down on both sides of the loop.

![lid open](images/v6_lid_open.png)

### Step 6. Jetson and 12 V regulator
![bay from above](images/v6_bay.png)

![Jetson on its strips](images/v6_jetson.png)

1. **Slot strips.**
   - Bolt `strip_jetson_a` and `strip_jetson_b` to tile T3, where the Pi's strips were (y = 20.5 and 78.5 mm, both running along x).
   - Slide M3 nuts into their channels first.
2. **Standoffs.**
   - Measure your board's hole spacing; the model assumes 86 x 58 mm.
   - Fit the four standoffs at those holes. The slots take any spacing along the strip.
3. **Jetson.**
   - Screw the Jetson onto the standoffs with its I/O edge (DC jack, USB, Ethernet, DisplayPort) toward the left side of the rover (+y).
   - The bay is open there up to the shock tower, so the plugs have room.
4. **12 V regulator.** Mount the D42V55F12 on `strip_12v`, where the D42V55F5 was (it has the same footprint).

---

## 3. Wiring

![wiring diagram](images/wiring_v6.png)

The battery side is the same as v5 (`../rover_v5/BUILD_GUIDE.md`, section 4: steps 1–3, 6–8). What changes is below. Keep the XT90-S key **pulled** the whole time.

1. **Jetson power.**
   - W1 → 3 A 58 V fuse → D42V55F12 VIN. GND → W3.
   - 12 V out → the barrel plug pigtail (center positive) → the Jetson's DC jack, 18 AWG.
   - The jack takes 9–20 V.
2. **SSR control.**
   - 12 V (from the D42V55F12 output) → E-stop NC-A → SSR terminal 3 (+). SSR 4 (−) → W3.
   - The D1D12's control input takes 3.5–32 V, so 12 V is fine.
3. **Logic (Jetson 40-pin header).** The pins are numbered as on a Pi.
   - Pin 1 (3.3 V) → PCA9685 VCC and BNO085 VIN.
   - Pin 3 (SDA) and pin 5 (SCL) → both boards. This is I2C bus 7 on the Jetson.
   - Pin 2 (5 V) → 74AHCT125 VCC. Pin 4 (5 V) → bay fan +. GND on pins 6, 9, 14, 20.
   - PCA9685 → 74AHCT125 → servo signals, exactly as v5.
   - Do **not** connect the PCA9685's V+ terminal.
4. **Switches, with pull-ups.** Each switch is wired NC to GND, as in v5.
   - E-stop NC-B → pin 11. Left bumper NC → pin 13. Right bumper NC → pin 15.
   - **Add a 10 kΩ resistor from each of pins 11, 13, 15 to 3.3 V (pin 17).** The Jetson's header has no pull-ups you can turn on in software.
   - Pressed, or a broken wire, reads 1, so the rover stops.
   - The header pins are 3.3 V only: never connect 5 V to them.
5. **USB.**
   - T265 → USB-A port 1.
   - Left D435 → port 2. Right D435 → port 3.
   - CANable → port 4.
   - No hub. The four ports share one hub inside the Jetson kit. Check the speeds after the first boot (section 4, step 6).

**12 V budget:**

| Load | Power |
|---|---|
| Jetson, in its 25 W mode | up to about 25 W |
| Three cameras | about 9 W |
| CANable | about 0.5 W |
| **Total** | **about 35 W, so about 3 A at 12 V** |

The D42V55F12 gives 4.5 A. Its fuse on the 48 V side (3 A) is unchanged.

---

## 4. First power-up on the Jetson

The battery-side checks are the same as v5, section 5, steps 1, 2, 4 to 8. The Pi's EEPROM step is gone. New:

1. **JetPack.**
   - Flash JetPack 6 to the Jetson's microSD card or NVMe, following NVIDIA's [Getting Started guide](https://developer.nvidia.com/embedded/learn/get-started-jetson-orin-nano-devkit).
   - An older kit needs its firmware updated before a JetPack 6 card will boot. The guide covers this.
2. **Power mode.**
   - Start in the 15 W mode. Pick it in the power menu at the top right of the desktop, or with `sudo nvpmodel -m <id>`. The ids differ between JetPack versions: `/etc/nvpmodel.conf` lists them.
   - Check the mode it is in:

     ```bash
     sudo nvpmodel -q
     ```

   - Run `tegrastats` while it works, with the lid shut, and watch the temperatures before you go up to 25 W.
3. **CAN.** Plug in the CANable. Load its driver if `can0` doesn't appear, then bring the bus up at 1 Mbit/s:

   ```bash
   sudo modprobe gs_usb
   ```

   ```bash
   sudo ip link set can0 up type can bitrate 1000000
   ```

4. **I2C.** It should show 40 (PCA9685) and 4a (BNO085):

   ```bash
   sudo i2cdetect -y -r 7
   ```

5. **Switches.**
   - Read pins 11, 13 and 15 with Jetson.GPIO in BOARD numbering.
   - Each reads 0 when closed and 1 when pressed.
   - Unplug one switch: its pin must read 1.
6. **Cameras.**
   - The T265 is discontinued. **librealsense 2.53.1 is the last release that supports it.**
   - Build that version on the Jetson with the RSUSB backend (`-DFORCE_RSUSB_BACKEND=ON`).
   - It also drives the D435s (they are D400 cameras).
   - Check that all three cameras enumerate:

     ```bash
     rs-enumerate-devices -s
     ```

   - Check that each camera runs at USB 3 speed: `lsusb -t` must show `5000M` on all three. If one shows `480M`, try the CANable on another port. If that doesn't fix it, the Jetson kit's own CAN controller (header J17 and a 3.3 V transceiver) can replace the CANable.
7. **Shutting down.** Pulling the XT90-S key cuts the Jetson off with no warning, which can corrupt its card. Run `sudo poweroff` first and wait for the fan to stop. The E-stop doesn't need this: it cuts the drive and leaves the Jetson running.

---

## 5. What was checked, and what is assumed

Checked in CAD (`cad/assemble_v6.py`, results in `checks.json`):

- **No overlaps:** every v6 part, both re-cut hood sections and the bought parts drawn to their real shape (RS00s, glands, bumper switches) against every part of the rover: 36 pairs, 0 overlaps over 1 mm³.
- **Lid swing:** the lid opened from 5° to 110° in 5° steps with the T265 pod, both corner pods and the cameras on it: 0 hits.
- **Camera views:** rays cast from each lens over its field of view, against the whole rover:
  - D435s: 0 % blocked. Each sees the ground from 0.56 m out from the body.
  - T265: 0.18 % blocked (3 rays at the edge of its fisheye clip the left corner pod). It sees the ground from 0.07 m out.
- **Size:** the corner pods stand 23.2 mm (left) and 16.7 mm (right) out from the hood at the front and 3 mm at the side. The left pod reaches further because its plug room is at the front end of its camera. Both stop at least 3.8 mm behind the bumper's front face and inside the front wheels. The overall size is unchanged.
- **Print size:** every v6 part fits a 220 mm bed except the two hood sections, which need 256 mm (230 x 245 x 201).

Checked for assembly (`cad/assembly_checks_v6.py`, results in `assembly_checks.json`), with a 10 mm cylinder for a nut driver and an 8 mm one for a key:

- **D435s:** each slides out backward 120 mm with nothing in the way, the 1/4-20 screw is reachable from below, and the right-angle USB-C plug fits in its room with nothing in the way. Each camera is 28.6 mm from the tote.
- **T265 pod:** it pushes in from outside, and the four M4 nuts are reachable behind the back plate.
- **Corner pod bolts:** all six nuts on each pod are reachable. Each bolt clamps the 3 mm flange and 4.2 mm of hood (1.2 mm skin + 3 mm pad).
- **Jetson:** its plugs have 45 mm of room, it lifts straight out once the tote is out, and it has 72 mm clear above it to the tote.
- **USB cable runs:** 1.66 m (left D435), 1.68 m (T265) and 1.86 m (right D435), hinge loop included.

### What the cameras cover

![camera coverage](images/v6_camera_coverage.png)

- Each D435 is aimed 30° out and its depth is 87° wide, so it sees from 13.5° across the centre line to 73.5° out on its own side.
- The D435 measures depth from about 0.18 m at 848 x 480 (0.27 m at 1280 x 720), nearer than the 0.56 m where the ground comes into its view, so the camera's own near limit doesn't cut the coverage.
- The two views cross 0.73 m past the bumper. Nearer than that, a small triangle straight ahead has no depth.
- The T265 sees that triangle, but it gives pose, not a depth map. librealsense's `t265_stereo.py` example can make a coarse disparity map from its two fisheyes.
- The bumper switches stop the rover on contact.

**Why 30°.** This is the share of the rover's 714 mm path width that a depth camera sees, at each distance past the bumper. From 1.2 m/s the rover needs about 1.1 m to stop at 1 m/s², or 1.8 m braking gently. v6 was first drawn at 45°, which never saw the middle of the path (`REVIEW.md`, 1.1).

| `CORNER_YAW` in `cad/design_v6.py` | 0.5 m | 1.0 m | 1.5 m | 2.0 m | 3.0 m | Whole width seen from |
|---|---|---|---|---|---|---|
| 45° (first drawing) | 37 % | 34 % | 30 % | 27 % | 19 % | never |
| 40° | 53 % | 62 % | 71 % | 79 % | 96 % | 3.25 m |
| 35° | 69 % | 90 % | 100 % | 100 % | 100 % | 1.25 m |
| **30° (as built)** | 85 % | 100 % | 100 % | 100 % | 100 % | 0.75 m |

`python cad/coverage_v6.py --table` prints it.

To change the aim, edit `CORNER_YAW`, then run `assemble_v6.py`, `to_freecad.py` and `make_files_v6.py` again. The pods and hood openings are rebuilt to match, and the checks run again. 30° (as built, with the hood pad and the D435 pods) has been through every check (overlaps, lid swing, camera views, tool access) with no hits. 45° and 35° passed the same checks with the earlier, larger pods, before the pad was added.

### The bought parts as drawn

![RS00 and gland](images/v6_drive_rear_left.png)

![bumper switch](images/v6_bumper_switch.png)

### Where the numbers came from

- **T265:** 108 x 24.5 x 12.5 mm, 2x M3 on the back 50 mm apart, 64 mm fisheye baseline, 163 ± 5° diagonal fisheye field (Intel's T265 datasheet and product page).
- **RealSense D435 / D435i:** 90 x 25 x 25 mm with rounded ends, the lenses' places along the face, the depth origin 4.3 mm behind the face, the 1/4-20 thread 14.9 mm behind the face, 2x M3 on the back 45 mm apart and the USB-C port in the end away from the colour lens: measured from RealSense's own camera description for ROS ([`realsense2_description`](https://github.com/IntelRealSense/realsense-ros/tree/ros2-master/realsense2_description), Apache-2.0; its files are not copied here) and checked against Intel's D400 datasheet sizes. Depth field 87 x 58° (Intel). Nearest depth from Intel's tuning guide: MinZ = focal length (px) x 50 mm baseline / 126, about 0.18 m at 848 x 480.
- **Jetson Orin Nano developer kit:** 100 x 79 x 21 mm (NVIDIA). The module is a 69.6 x 45 mm SO-DIMM card under a heatsink and fan. DC jack 9–20 V (NVIDIA's carrier board specification, as quoted on NVIDIA's forum). The 40-pin header follows NVIDIA's pinout: I2C on pins 3/5 is bus 7.
- **RobStride RS00:** Ø57 x 52 mm with its output boss, the rim notches, the M3 holes on the back, ring and output, and the XT30(2+2) socket: measured from RobStride's own RS00 model as placed in the v5.1 assembly (not committed). The drawn part is within 2 % of the maker's volume.
- **PG13.5 cable gland:** 21 mm panel hole, 6–12 mm cable, 27 mm above the panel, 9 mm thread (Hammond 1427NCG series data sheet).
- **Bumper switch:** a subminiature hinge-roller lever switch, 19.8 x 10.2 x 6.4 mm body with 2x Ø2.35 holes 9.5 mm apart (Omron SS series data sheet; v5.1's block had the same size).
- **Pololu D42V55F12:** 12 V, 4.5 A continuous, 12–60 V input ([Pololu #5577](https://www.pololu.com/product/5577)).
- **Hood, body and the T265 opening:** the v5.1 model, and before it `rover_v4.py` (in `../onshape_archive/`).

### Assumptions (not measured)

- **D435 details the published model doesn't give:** how deep the 1/4-20 thread goes (5 mm assumed, so keep the screw at 8 mm) and the right-angle plug's size (12 mm out from the port, 13 mm tall, assumed). The checks give the view 3° more than the 87 x 58° field all round so the openings never clip it.
- **Jetson mounting holes:** 86 x 58 mm. NVIDIA publishes the pattern only in the carrier board's design files. The Orin Nano kit has the Jetson Nano kit's outline and cases are sold to fit both, which points to the same pattern, but measure your board. The strips' slots take any spacing along their length.
- **Jetson connectors:** the order and places of the plugs along the I/O edge and the 40-pin header's place are assumed. They are drawn for clearance checks only.
- **PG13.5 gland hex:** 24 mm across flats (not in the data sheet extract).
- **Bumper switch make:** v5.1 drew a plain block and named no make. The model is an Omron SS-class roller lever; check that yours has the same 9.5 mm hole spacing.
- **Tote and battery:** both as in v5.1. The tote is still a placeholder box.
- **Jetson height:** 35 mm is kept clear above the board, more than NVIDIA's 21 mm, so a taller fan fits.
- **Power and runtime:**
  - The Jetson's draw depends on its mode and load (up to 25 W).
  - The cameras' draw depends on their model (about 9 W for three, assumed).
  - Weigh and measure on the real rover.
- **Heat:** the Jetson sits in the closed bay under the tote. Watch `tegrastats` on a warm day before relying on the 25 W mode.
