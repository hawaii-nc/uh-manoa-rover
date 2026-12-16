# Campus Rover v6.1: build guide

v6.1 keeps the v5.1 frame, body, steering, 48 V battery, bay grid and tote. Three things change:

- **Compute:** a Jetson AGX Xavier developer kit replaces the Raspberry Pi 5. It does perception and navigation. It sits in a printed tray on the bay floor, held by two hook-and-loop straps.
- **Cameras:** four Intel RealSense D435i replace the four webcams and their pods:
  - one in the middle of the hood front;
  - one in each front corner, aimed 70° out to watch the sides;
  - one in the middle of the hood's rear wall, looking straight back.

  They plug into a powered USB 3 hub hung under the hood roof, with your own USB-C cables. Only the hub's cable to the Jetson and its 5 V lead cross the lid hinge. The v5.1 hub on the tub wall comes out.
- **Rear drive:** two goBILDA 5203 Yellow Jacket gear motors (5203-2402-0100: 12 V, 60 rpm) replace the RobStride RS00s. A RoboClaw 2x15A runs them from the Jetson's serial port, and a Mean Well DDR-120C-12 makes their 12 V from the switched 48 V.

v6.0 had a RealSense T265 in the front middle and RS00 motors on a CAN bus with a CANable. v6.1 drops all three, so the CAN bus, its terminator and the CANable are gone too.

The phone was already gone in v5. Build everything else as in the v5 guide (`../rover_v5/BUILD_GUIDE.md`). This guide covers only what changes.

The bought parts in the model are drawn from their makers' published sizes, not as plain boxes: the D435i, the Jetson AGX Xavier kit, the 5203 motors and their hubs, the RoboClaw, VClamp and converter, the PG13.5 cable glands and the bumper switches. The USB hub is drawn at a listed size, which listings disagree on. Section 5 says where each number came from and which are still assumed. The tote is still the v5.1 placeholder box.

![v6.1 overview](images/v6_overview.png)

![v6.1 from behind](images/v6_rear.png)

| | v5.1 | v6.1 |
|---|---|---|
| Compute | Raspberry Pi 5 | Jetson AGX Xavier developer kit (32 GB), strapped into a printed tray on the bay floor |
| Cameras | 4 webcams on a USB hub: a stereo pair in the hood front, one in each front corner | 4 RealSense D435i on a powered USB 3 hub under the hood roof: front middle, both front corners (70° out, at the sides), rear middle |
| Rear drive | 2 RobStride RS00 on CAN (48 V) | 2 goBILDA 5203-2402-0100 (12 V, 60 rpm) on a RoboClaw 2x15A, 12 V from a DDR-120C-12 |
| Top speed | – | **0.47 m/s** on the flat, 0.44 m/s up the steepest slope the site allows (8.3 %). The site plans with 1.2 m/s (section 5) |
| Compute power | 5 V regulator (D42V55F5) into the Pi's GPIO pins | 12 V regulator (D42V55F12, in the D42V55F5's place) into the Jetson's DC jack. The D42V55F5 moves 27 mm over and powers the USB hub |
| E-stop and bumper inputs | Pi GPIO with pull-ups in software | Jetson header pins 11, 13, 15 with 10 kΩ pull-ups on the wires (the Jetson has no software pull-ups). Check they are free GPIO on your JetPack first (section 3) |
| Printed parts new or changed | – | 23 parts (section 1c). About 2.26 kg of PETG with support, 164 h of printing. 125 h of that is the four hood sections; the two rear ones can be cut from v5.1 sections instead |
| Size | 756 x 714 x 570 mm | the same. The corner pods stand 18 mm (left) and 24 mm (right) out of the side walls and stay behind the hood front; the front and rear pods stand 8 mm out. All stay behind the bumper line and inside the wheel track |

---

## 1. Parts

### 1a. Take out

From a v5.1 rover:

![what comes out](images/v6_removed.png)

| Part | Why |
|---|---|
| Raspberry Pi 5 and its two slot strips | the Jetson replaces it |
| 4 webcams: the front stereo pair and the two corner cameras | replaced by the four D435i |
| Stereo pod, its back cap and its back plate inside the hood front; both corner pods and their caps | replaced by the four camera pods. The front pod has its own four M3 and a pad in the reprinted hood front |
| USB hub and its bracket | a powered USB 3 hub now hangs under the hood roof, near the cameras |
| Pololu D42V55F5 (5 V), off its strip | the D42V55F12 (12 V) takes its place. Keep it: it moves 27 mm left, onto `strip_5v_hub`, and powers the new hub |
| The two RS00 motors, their skids, the hex adapters on their outputs and the inner shaft collars | replaced by the 5203s, their printed mounts and the two goBILDA hubs on each side |
| The CANable, the CAN cable and its 120 Ω terminator | the RoboClaw talks to the Jetson over its serial port |
| The two hood front sections (`hood_FL`, `hood_FR`) | reprinted: the old webcam and stereo-bar openings filled, the new corner and front camera openings cut, and a 3 mm pad inside under each pod for its nuts |
| The two hood rear sections (`hood_RL`, `hood_RR`) | cut (or reprinted) for the rear camera's opening |

From a v6.0 rover (T265 + RS00) take out the T265 and its pod, the CANable and the CAN wiring, and the RS00 drive as above. The Orin Nano and its two strips come out too: the AGX Xavier goes in its own tray. The corner pods and the hood front sections are replaced by this version's: the pods are smaller now.

**Keep:**
- Both 1/2 in hex wheel shafts, the drive arms, bearings and hex spacers. Each shaft is **shortened by 15 mm** at its inner end (section 2, step 7).
- The 3 A 58 V fuse: it now feeds both regulators, the Jetson's 12 V and the hub's 5 V (about 1 A together).
- The Pololu D42V55F5, for the hub (above).
- Everything else, including the E-stop, BNO085, PCA9685, 74AHCT125, the motor floor glands and the bay fan.

### 1b. Buy

You have the Jetson AGX Xavier developer kit, the four D435i with your own USB-C cables, and the two 5203-2402-0100 motors.

| Qty | Part | What must match | Example | About |
|---|---|---|---|---|
| 1 | SSD for the Jetson | M.2 2280 NVMe (the kit's M.2 Key M slot). JetPack goes on the kit's own 32 GB eMMC, which has no room for recording: **1 TB to scan the campus** (section 6). 500 GB holds about 2 h of recording | – | ~$157 |
| 1 | Gamepad with its own USB receiver | works on Linux. It drives the rover by hand while it records (section 6). The AGX kit has no Bluetooth, so the receiver goes in the kit's eSATAp port, which takes a USB-A plug | Logitech F710 | $39.99 |
| 1 | Powered USB 3 hub, 4 ports | USB 3.0 (5 Gbit/s), its own 5 V DC input, **no larger than 42 x 87 x 21 mm** (the cradle), its four ports along one long side and its upstream port and DC jack in one end. Switches on top are fine. It hangs under the hood roof (step 6) | RSHTECH 4-port aluminium hub | ~$40 |
| 1 | 5 V regulator for the hub | input ≥ 60 V, 5 V ≥ 5 A. **Keep the v5.1 rover's D42V55F5:** it was the Pi's | [Pololu D42V55F5 (#5571)](https://www.pololu.com/product/5571) | $0 if kept, else $47.95 |
| 1 | 12 V regulator for the Jetson | input ≥ 60 V, 12 V, ≥ 3.5 A | [Pololu D42V55F12 (#5577)](https://www.pololu.com/product/5577), 12 V 4.5 A, 12–60 V in | $47.95 |
| 1 | DC barrel plug pigtail | 5.5 x 2.5 mm, center positive, 18 AWG | – | ~$3 |
| 2 | goBILDA Thru-Hole Sonic Hub, 8 mm REX bore | onto the 5203's 8 mm REX shaft | [goBILDA 1311-0016-4008](https://www.gobilda.com/1311-series-thru-hole-sonic-hub-8mm-rex-bore/) | $7.99 each |
| 2 | goBILDA Hyper Hub, 1/2 in hex bore | onto the wheel shaft | [goBILDA 1310-0016-2500](https://www.gobilda.com/1310-series-hyper-hub-1-2-hex-bore/) | $7.99 each |
| 1 | Motor controller | 2 channels, ≥ 6 A each, 12 V, quadrature encoder inputs, TTL serial | [RoboClaw 2x15A](https://www.pololu.com/product/3683) (Basicmicro) | $99.95 (on backorder at Pololu on 2026-12-15: order it first) |
| 1 | Voltage clamp + brake resistor | clamps the 12 V bus when the motors brake | [Basicmicro VClamp](https://www.pololu.com/product/3597) + a 6.8 Ω 50 W resistor in an aluminium housing (Ohmite HS50-6R8-J or TE THS506R8J) | $19.95 + ~$7 |
| 1 | 48 V → 12 V converter for the motors | 33.6–67.2 V in, 12 V, ≥ 9 A | [Mean Well DDR-120C-12](https://www.meanwell.com/Upload/PDF/DDR-120/DDR-120-SPEC.PDF), 12 V 10 A, DIN rail | ~$69 (US distributors) |
| 1 | 5 A 58 V MINI blade fuse + inline holder | converter input, from W2 | Littelfuse 0997 series, as the other fuses | – |
| 1 | USB 3 cable, hub to Jetson, 2 m | from the hub's upstream port (match its plug) to USB-C at the Jetson (port J513). USB 3, 5 Gbit/s or more. The run is 1.3 m over the hinge, 1.4 m with ties and bends | – | ~$12 |
| 2 m | Two-core wire, 18 AWG | the hub's 5 V lead, from its regulator over the hinge (1.4 m) to a plug for the hub's DC jack: cut the plug off the hub's own adapter if it came with one | – | ~$5 |
| 4 | 90° USB-C adapter, **only if your cables have straight plugs** | male to female, USB 3 (10 Gbit/s), the bend turning the cable back along the camera. The pods leave 18 mm past the camera's end: a straight plug is about 35 mm and doesn't fit (section 5) | Delock 65914 (26.3 x 14.15 x 14.78 mm) | – |
| 2 | Hook-and-loop strap, 20 mm wide, 450 mm or longer | hold the AGX Xavier in its tray: each goes under the tray through its slots and over the top of the kit, one near each end, clear of the fan | – | ~$6 |
| 2 | Encoder breakout cable | the 5203's encoder plug is a 4-pin JST XH; the RoboClaw's encoder inputs are 0.1 in header pins. The motor's own 470 mm lead plus this 300 mm cable reaches the RoboClaw | [goBILDA 3801-0919-0300](https://www.gobilda.com/encoder-breakout-cable-4-pos-jst-xh-mh-fc-to-4-x-1-pos-tjc8-mh-fc-300mm-length/) (JST XH to 4 female jumper sockets) | $3.99 each |
| 4 | 3.5 mm bullet connector, to mate the motor leads | the 5203's power leads end in 3.5 mm bullets and the RoboClaw has screw terminals: crimp or solder these to short 16 AWG leads | – | ~$8 a pack |
| 4 | 1/4-20 x 5/16 in screw (about 8 mm) | 3 mm pod floor + 5 mm into the camera. Never longer than the camera's thread is deep | – | – |
| 24 | M3 x 12 socket head + nut; 40 washers | 16 for the four camera pods to the hood, 4 per pod, above and below the camera, nuts inside, a washer under the head and the nut. Each clamps the 3 mm flange and 4.2 mm of hood: the 1.2 mm skin and a 3 mm pad (front and corners) or the printed back plate (rear). 8 for the four camera retainers, 2 each, a washer under the head, the nut in the housing's boss | – | – |
| 6 | Cable tie, 3.6 mm wide or narrower | one per camera, through the retainer's lug and round the USB cable just behind the plug; two round the hub and its cradle | – | – |
| 8 | M4 x 10 socket head | 5203 face to the motor mount, 4 per motor (heads sunk in the mount) | – | – |
| 8 | M4 x 16 socket head | Sonic Hub to Hyper Hub, 4 per side (8 mm into the Hyper Hub's thread) | – | – |
| 10 | M3 x 18 + nut | motor mount to the drive arm's motor plate, 5 per side, in the holes the RS00 used | – | – |
| 8 | M5 x 20 + washer + nyloc | the converter tray and the AGX tray through the bay floor, 4 each | – | – |
| 3 | 10 kΩ resistor, 1/4 W | E-stop and bumper pull-ups | – | – |
| 1 + 1 | 1 kΩ and 2 kΩ resistor | divider on the RoboClaw's TX before the Jetson's 3.3 V RX | – | – |
| 4 | M3 x 10 + nut, 8 washers | the hub cradle to the hood roof, heads outside with a dab of silicone under each | – | – |
| 8 | Standoff 6 mm + M3 screws | RoboClaw and VClamp on their strips | – | – |
| 10 | M3 x 10 + nut | slot strips to the tiles, as in v5 | – | – |

No longer needed from the v5 or v6.0 lists: the RS00s, the CANable, the T265, the four 2 m right-angle USB cables (each camera is now under 0.5 m from the hub, so your own cables reach; a straight plug still needs the adapter above), and the Orin Nano's strips and standoffs. The v5.1 D42V55F5 stays, for the hub.

Prices without ~ were read on the seller's page on 2026-12-15; ~ is a listing or an estimate. If you want 0.90 m/s instead of 0.47 m/s (section 5), the 5203-2402-0051 is $54.99, the same price and size as the 0100.

### 1c. Print

All files are in `print/`, as STL and 3MF, already in print orientation. `print_parts.json` lists the same with a note for each part.

Filament and time are from PrusaSlicer (`cad/slice_v6.py`, results in `print/slice_report.json`): PETG, 0.2 mm layers, 4 walls, 20 % gyroid, organic supports past 45°. A faster printer takes less time.

| File | Qty | Size (mm) | Filament (of it support) | Time | Settings and notes |
|---|---|---|---|---|---|
| `corner_pod_left` / `corner_pod_right` | 1 + 1 | 60 x 123 x 37 | 66 g (11 g) / 68 g (14 g) | 4.9 h / 5.2 h | PETG or ASA, 4 walls. Prints face down: the visor's front edge on the bed, the open back up, support under the flange. The two bosses at the back, for the retainer's nuts, need none: their front faces slope at 45°. **Not mirror images:** the room for the USB plug is at the camera's USB end, toward the front on the left pod and toward the back on the right |
| `end_pod_front` / `end_pod_rear` | 1 + 1 | 60 x 123 x 37 | 60 g (8 g) each | 4.1 h each | PETG or ASA, 4 walls. The same shape turned 180°: print two of either file. Face down, as the corner pods |
| `hood_FL` / `hood_FR` | 1 + 1 | 230 x 245 x 201 | 434 g (93 g) / 445 g (98 g) | 32 h each | Same settings as the other hood sections. **Needs a 256 mm bed** (as the v4.5.1 body pieces already did). The old webcam and stereo-bar openings are filled; a 3 mm pad inside the skin under each pod's flange takes its nuts. Each pod opening has two small notches the pod's bosses pass through |
| `hood_RL` / `hood_RR` | 1 + 1 | 230 x 245 x 201 | 403 g (79 g) / 407 g (84 g) | 30 h each | **Or cut your printed v5.1 sections** (below). Each has part of the rear opening, two of the M3 holes and half the notch in the middle rib |
| `hood_rear_back_plate` | 1 | 61 x 123 x 3 | 11 g | 0.7 h | Flat. A 3 mm frame the shape of the rear pod's flange: it takes the pod's nuts, ties the two rear sections together across the rib notch, and is the template for cutting the opening, its two notches included |
| `camera_retainer_front` / `_left` / `_right` / `_rear` | 4 | 47 x 92 x 15 | 9 g each | 0.6 h each | **All four are the same part:** print one of each file, or four of any one. PETG, flat: the camera side on the bed, the cable tie lug up, no support. Closes the back of a camera housing (step 3) |
| `motor_mount_left` / `motor_mount_right` | 1 + 1 | 62 x 62 x 111 | 43 g (7 g) / 44 g (8 g) | 3 h each | PETG or ASA, **5 walls, 40 % infill**: it carries the motor's torque into the arm. Counterbored face down, the cradle standing up |
| `ddr_tray` | 1 | 149 x 112 x 13 | 49 g | 2.6 h | Flat, no support |
| `agx_tray` | 1 | 129 x 111 x 30 | 52 g (0.5 g) | 3.4 h | PETG, base down. The grooves under the base for the straps bridge without support |
| `hub_bracket` | 1 | 66 x 108 x 55 | 64 g (1 g) | 3.6 h | PETG, the roof plate down, the cradle standing up; support only under the end window's top edge. The hub cradle (step 6) |
| `strip_5v_hub` | 1 | 45 x 20 x 5 | 3.5 g | 0.3 h | PETG or PLA, flat. A copy of `strip_12v`, for the hub's 5 V regulator. M3 nuts slide into the channel underneath |
| `strip_roboclaw_a` / `_b`, `strip_vclamp_a` / `_b` | 4 | 20 x 73 x 5 / 20 x 68 x 5 | 6 / 5 g each | 0.4 h each | As `strip_5v_hub` |
| **One set** | | | **2.26 kg (0.41 kg)** | **164 h** | |

**Already have v5.1 hood sections printed?**
- `hood_RL` and `hood_RR` only lose material in v6.1, so cut the ones you have instead of reprinting them (60 h saved). Print `hood_rear_back_plate` first and use it as the template:
  1. Hold it inside the rear wall with its bottom edge 68 mm above the bottom edge of the hood sections. It is not centred on the seam between the two sections: its longer end (70 mm from the seam) goes on `hood_RL`, the left side of the rover, the shorter one (53 mm) on `hood_RR`.
  2. Mark its opening (117 x 33.5 mm, with an 11 x 8 mm notch in its top edge and one in its bottom edge, for the bosses on the pod's housing) and its four holes on the wall. Drill the holes 3.4 mm and cut the opening, notches included.
  3. The two sections join along a rib down the middle, inside the wall. Cut the rib away over the frame's height (62 mm) so the frame and the camera sit flat.
- `hood_FL` and `hood_FR` change more: the old webcam and stereo-bar openings are filled and each has 3 mm pads inside, so they can't be cut from v5.1 sections (the 1.2 mm skin alone is too thin to clamp, `REVIEW.md` 1.2). Reprint them.

The hood front sections have a closed 10 x 34 x 10 mm pocket behind the latch keeper in the model (it was in v5.1 too). The print files fill it.

---

## 2. Build steps

### Step 1. Strip
Take out the parts in section 1a. Pull the XT90-S key first.

### Step 2. Hood sections
Swap the two front sections of the hood for the reprinted `hood_FL` and `hood_FR`, and the two rear sections for the cut or reprinted `hood_RL` and `hood_RR`. They join the other sections and the hinge exactly as before.

### Step 3. Corner pods and their cameras
![corner pod](images/v6_corner_pod.png)

All four pods are the same design: the camera housing and a 3 mm flange just round it, held by 4x M3. The corner pods differ only in how they sit on the corner.

1. **Fit the pod.**
   - From outside, push the pod's camera housing into the corner opening until the flange lies on the hood. The two bosses on the housing (one on top, one underneath, for the retainer) pass through the two notches in the opening's edges; the flange covers the notches.
   - Fit 4x M3 x 12 from outside, two above the housing and two below: a washer under each head, a washer and a nut inside.
   - The nuts sit on the 3 mm pad inside the hood. Tighten them snug.
2. **Plug the USB cable into the camera first.**
   - The D435i's USB-C port is in the end away from its colour lens.
   - The plug goes in the 18 mm room at that end of the housing (toward the front on the left pod, toward the back on the right), with the cable leaving backward, into the hood.
   - The room takes a right-angle plug, or a 90° adapter with your straight cable in it. A straight plug alone (about 35 mm) doesn't fit.
3. **Fit the camera.**
   - Open the lid. Slide the camera into the housing from behind until its face rests on the front lips.
   - The end stops keep it from sliding sideways.
4. **Screw it down.** Fit the 1/4-20 screw up through the housing floor into the camera's thread. Snug, not tight.
5. **Fit the retainer.** The housing's back is open so the camera can slide in. With the lid open the front and corner cameras face up, so `camera_retainer` closes the back: the camera then can't drop out even if the 1/4-20 works loose.
   - Push an M3 nut into each of the two slots at the back of the housing: one boss on top, one underneath, the slots open away from the camera. Hold the lower one with a fingertip until its screw is through.
   - Lay the retainer over the camera's back, the lug with the slot at the USB end.
   - Fit 2x M3 x 12, each with a washer, from behind into the nuts. Snug: the plate stops 0.2 mm short of the camera, it holds it in without pressing on it.
6. **Tie the cable.** One cable tie through the slot in the retainer's lug and round the USB cable just behind the plug. Pull it snug, not tight: it takes a pull on the cable off the plug.

![front pods from inside](images/v6_corner_pod_inside.png)

The camera looks 70° out from straight ahead, at the side, and 8° down. The visor in front of its face keeps rain off and stays clear of the lenses' view (checked, section 5).

### Step 4. Front pod
The front pod is the same part as the rear one.
1. From outside, push the housing through the opening in the middle of the hood front until the flange lies on the skin.
2. Fit 4x M3 x 12 through the flange and the hood front, two above the housing and two below, with washers and nuts inside on the 3 mm pad. The pod spans the seam between the two front sections, so these bolts also tie them together.
3. Plug the USB cable (right-angle, or straight in a 90° adapter) into the camera, slide the camera in from behind, fit its 1/4-20 screw and its retainer and tie the cable, as in step 3. The USB end is on the right (seen from behind the rover).

The camera looks straight ahead and 8° down. Its face is 6 mm behind the hood's outer face, as in the corners.

### Step 5. Rear pod
![rear pod](images/v6_rear_pod.png)

The rear pod is the same part as the front one, turned round.
1. Hold `hood_rear_back_plate` inside the rear wall over the new opening. It is a 3 mm frame the shape of the flange: the rear wall is the bare 1.2 mm skin, and the frame gives the nuts the same 4.2 mm as the pads elsewhere.
2. From outside, push the pod's housing through the opening and the frame until the flange lies on the wall.
3. Fit 4x M3 x 12 through the flange, the wall and the frame, with washers and nuts inside. The frame spans both rear sections, so these four bolts also tie them together where the rib is cut away.
4. Fit the camera, its retainer and the cable tie as in step 3.

![rear pod from inside](images/v6_rear_pod_inside.png)

### Step 6. The USB hub under the hood roof, and the cables
![USB hub under the hood roof](images/v6_usb_hub.png)

The cameras ride on the lid, and the hub rides with them. Only the hub's cable to the Jetson and its 5 V lead cross the hinge.

1. **Cradle.** Open the lid.
   - Hold `hub_bracket`'s plate against the underside of the roof, in the rib cell just left of the middle rib (`hood_ML`), between the two cross ribs 40 mm in front of and behind the middle. The cradle hangs below the plate, open toward the front.
   - Mark the plate's four holes on the roof. Drill them 3.4 mm.
   - Bolt it up with 4x M3 x 10: a washer and a dab of silicone under each head on top, a washer and a nut inside.
2. **Hub.**
   - Set the hub in the cradle, ports facing forward, its upstream port and DC jack at the end toward the middle rib, where the cradle's end wall has a window.
   - Two cable ties hold it in. Each goes up the outside of the back wall, through the slot just over the hub, over the hub, down its port side and under the floor.
   - Check your hub fits before you drill: the cradle takes up to 42 x 87 x 21 mm.
3. **Cameras to the hub.**
   - Each camera's cable leaves its plug going back into the hood. Take it up to the roof and along to the hub.
   - Right corner to port 1 (nearest the middle rib), front to 2, rear to 3, left corner to 4.
   - Each run is under 0.5 m, so the cameras' own 1 m cables reach. The plugs pass 2 mm under the roof's ribs.
4. **Hub to the bay.**
   - The USB 3 cable from the hub's upstream port, and the 5 V lead to its DC jack, go back along the roof to the hinge, through a 150 mm loop, down the tub wall and under the deck beams.
   - The USB cable goes to the Jetson's USB-C port J513 (1.3 m), the 5 V lead to the D42V55F5 (1.4 m).
5. Open the lid all the way (it was checked to 110°) and make sure nothing pulls. Tie the two cables down on both sides of the loop.

![lid open](images/v6_lid_open.png)

### Step 7. Rear drive: a 5203 on each drive arm
![5203 on the drive arm](images/v6_drive_rear_left.png)

![the coupling](images/v6_drive_coupling.png)

Do one side at a time. The right side is the mirror of the left.

1. **Shorten the wheel shaft.** Take the 1/2 in hex shaft out of the arm. Cut **15 mm** off its inner end (the end that went into the RS00's hex adapter): it becomes 132.4 mm long and now ends 0.5 mm past the tip of the motor's shaft. Deburr the cut. Put the shaft back through the bearings with the hex spacers as before.
2. **Motor into its mount.** Set the 5203 in `motor_mount` with its face on the mount's plate and its encoder plug at the top (it then faces the floor gland). Fit 4x M4 x 10 from the counterbored face into the motor's face.
3. **Sonic Hub on the motor.** Slide the Thru-Hole Sonic Hub onto the 8 mm REX shaft, boss toward the motor, until the shaft's tip is flush with the hub's outer face. Tighten its clamp screw.
4. **Hyper Hub to the Sonic Hub.** Bolt the Hyper Hub to the Sonic Hub with 4x M4 x 16 from the motor side. Do it now: once the motor is on the arm, the screw heads are behind the arm's plate.
5. **Fit the motor.** From inside the rover, slide the motor, mount and hubs toward the wheel. The hubs pass through the arm plate's 36 mm hole, and the Hyper Hub's hex bore goes onto the shaft (19 mm of hex in it). The mount's face lands on the arm's motor plate.
6. **Bolt the mount to the arm.** Press the M3 nuts into the mount's pockets first. Then fit 5x M3 x 18 from the arm's outer face into them. These are the holes the RS00 used.
7. **Clamp the Hyper Hub.** Its clamp screws turn with the wheel. Roll the rover until each faces down, and reach it from below with the rover on its side.
8. **Cables.** Two cable ties round the motor through the cradle's slots. Take the motor leads and the encoder lead up through that side's PG13.5 floor gland and tighten the dome.

The mount and motor swing with the arm: the whole wheel travel (−4 to +20 mm) was checked with no hits. The lowest drive part is 45 mm above the ground, 41 mm with the wheel hanging.

### Step 8. Jetson, regulators and motor power in the bay
![bay from above](images/v6_bay.png)

![motor power](images/v6_motor_power.png)

1. **Jetson AGX Xavier.**
   - Set `agx_tray` on the bay floor right of tile T2, between the front-right and middle-right deck posts, its corner posts up. Drill the floor through its four holes and bolt it down with M5 x 20, nylocs underneath.
   - Thread the two hook-and-loop straps through the tray: each runs in its groove under the base and up through the slots on both sides.
   - Set the kit in the tray, its connector face (DC jack, HDMI, Ethernet, eSATAp, USB-C J513) toward the front of the rover. Its other face, with USB-C J512 and the buttons, faces back.
   - Pull each strap over the top of the kit, one near each end, clear of the fan, and close it.
   - To flash JetPack (section 4) undo the straps and lift the kit out: J512 is the flashing port, and the middle-right post is only 20 mm behind it, too close for a USB-C plug and its cable.
2. **12 V regulator for the Jetson.** Mount the D42V55F12 on `strip_12v`, where the D42V55F5 was (it has the same footprint).
3. **5 V regulator for the hub.** Bolt `strip_5v_hub` to tile T3 27 mm left of `strip_12v`, parallel to it, M3 nuts in its channel first. Mount the D42V55F5 from v5.1 on it.
4. **RoboClaw.** Bolt `strip_roboclaw_a` and `_b` to tile T2 ahead of the battery's front stop, both running along y, at x = 4.3 and 70.4 mm. Fit the RoboClaw on 6 mm standoffs with its long side along the rover, between the fuses and the IMU.
5. **VClamp.** Bolt `strip_vclamp_a` and `_b` to tile T2 left of the battery stop (x = −29.7 and −0.3 mm) and fit the VClamp on 6 mm standoffs. Mount the brake resistor on metal (the frame), not on a printed part: it gets hot.
6. **12 V converter.** Drill the bay floor beside tile T2 to the tray's four holes and bolt `ddr_tray` down with M5 x 20, nylocs underneath. Lay the DDR-120C-12 in it on its side, DIN clip toward the tub wall, and strap it in through the end slots, clear of its terminals.

![the AGX Xavier in its tray](images/v6_jetson.png)

---

## 3. Wiring

![wiring diagram](images/wiring_v6.png)

The battery side is the same as v5 (`../rover_v5/BUILD_GUIDE.md`, section 4: steps 1–3, 6–8). What changes is below. Keep the XT90-S key **pulled** the whole time.

1. **Jetson and hub power.**
   - W1 → 3 A 58 V fuse → D42V55F12 VIN and D42V55F5 VIN: one fuse feeds both, about 1 A together. GND of both → W3.
   - D42V55F12 12 V out → the barrel plug pigtail (5.5 x 2.5 mm, center positive) → the Jetson's DC jack, 18 AWG.
   - The jack takes 9–20 V. At 12 V keep the kit in its 30 W mode or below (section 4, step 2).
   - D42V55F5 5 V out → the 18 AWG two-core lead over the hinge → the hub's DC jack. Check the hub's polarity on its adapter first (most are center positive).
2. **SSR control.**
   - 12 V (from the D42V55F12 output) → E-stop NC-A → SSR terminal 3 (+). SSR 4 (−) → W3.
   - The D1D12's control input takes 3.5–32 V, so 12 V is fine.
3. **Motor 12 V.**
   - W2 (+48 V switched) → 5 A 58 V fuse → DDR-120C-12 +V in, 16 AWG. −V in → W3.
   - DDR +V out → RoboClaw B+, 14 AWG. DDR −V out → RoboClaw B− and → W3.
   - Set the converter to 12.0 V (its trimmer adjusts 9–14 V).
   - Because it hangs off W2, the E-stop cuts the drive, as it did with the RS00s.
   - **The RoboClaw takes 6–34 V. Never wire it to the 48 V side.**
4. **VClamp.** Its bus terminals across the RoboClaw's B+ and B−, the brake resistor on its resistor terminals. Set the clamp to **13.5 V** (section 4). The converter shuts its output off above 14.4 V and stays off until its input is cut, so the clamp has to act below that.
5. **Motors.** Left 5203 → RoboClaw M1A / M1B, right → M2A / M2B, 16 AWG. Each encoder lead goes to its channel's encoder pins on the RoboClaw (+5 V, GND, A, B); the RoboClaw powers the encoders.
6. **RoboClaw to the Jetson.**
   - Jetson pin 8 (UART TX) → RoboClaw S1 (its RX).
   - RoboClaw S2 (its TX) → 1 kΩ → Jetson pin 10 (UART RX), with 2 kΩ from pin 10 to GND. That brings a 5 V signal down to 3.3 V.
   - RoboClaw GND → a Jetson header GND pin.
7. **Logic (Jetson 40-pin header).** The pins are numbered as on a Pi.
   - Pin 1 (3.3 V) → PCA9685 VCC and BNO085 VIN.
   - Pin 3 (SDA) and pin 5 (SCL) → both boards. This is I2C bus 8 on the AGX Xavier.
   - Pin 2 (5 V) → 74AHCT125 VCC. Pin 4 (5 V) → bay fan +. GND on pins 6, 9, 14, 20.
   - PCA9685 → 74AHCT125 → servo signals, exactly as v5.
   - Do **not** connect the PCA9685's V+ terminal.
8. **Switches, with pull-ups.** Each switch is wired NC to GND, as in v5.
   - First check that pins 11, 13 and 15 are plain GPIO on your JetPack, with `sudo /opt/nvidia/jetson-io/jetson-io.py`: none must be given to another function.
   - E-stop NC-B → pin 11. Left bumper NC → pin 13. Right bumper NC → pin 15.
   - **Add a 10 kΩ resistor from each of pins 11, 13, 15 to 3.3 V (pin 17).** The Jetson's header has no pull-ups you can turn on in software.
   - Pressed, or a broken wire, reads 1, so the rover stops.
   - The header pins are 3.3 V only: never connect 5 V to them.
9. **USB.**
   - Each D435i → a port on the hub, with its own USB-C cable: right corner → port 1 (nearest the middle rib), front → 2, rear → 3, left corner → 4.
   - Hub upstream → the Jetson's USB-C port J513, with the 2 m USB 3 cable.
   - The gamepad's receiver → the Jetson's eSATAp port, which takes a USB-A plug.
   - The four cameras share the hub's one 5 Gbit/s link. Check the speeds after the first boot (section 4, step 6).

**Power budgets:**

| Supply | Load | Power |
|---|---|---|
| D42V55F12 (4.5 A) | Jetson AGX Xavier in its 30 W mode | up to about 30 W, 2.5 A at 12 V |
| D42V55F5 | the hub and the 4 D435i it powers | about 14 W (3.5 W a camera, assumed: measure), 2.8 A at 5 V |
| 3 A fuse, 48 V | both regulators | about 48 W, 1 A at 48 V (1.2 A at a flat 40 V battery) |
| DDR-120C-12 (10 A) | two 5203s, at most the RoboClaw's 4.5 A limit each | 9 A at most. Cruising on the flat 0.9 A, up 8.3 % about 2 A (`drive_check.json`) |

---

## 4. First power-up

The battery-side checks are the same as v5, section 5, steps 1, 2, 4 to 8. The Pi's EEPROM step and v6.0's CAN step are gone. New:

1. **JetPack.**
   - JetPack 5 is the last release for the AGX Xavier (JetPack 6 is for Orin only). Flash it to the kit's built-in eMMC with NVIDIA's SDK Manager, from an Ubuntu PC, following NVIDIA's [Getting Started guide](https://developer.nvidia.com/embedded/learn/get-started-jetson-agx-xavier-devkit).
   - The PC connects to the USB-C port J512, on the kit's back face, with the kit in recovery mode. Lift the kit out of its tray to reach it (step 8).
   - Then format the SSD and mount it for the recordings.
2. **Power mode.**
   - Start in the 15 W mode. **Never use MAXN on this supply:** it has no power budget and can draw more than the 54 W the D42V55F12 gives (4.5 A at 12 V). Pick the mode in the power menu at the top right of the desktop, or with `sudo nvpmodel -m <id>`. The ids differ between JetPack versions: `/etc/nvpmodel.conf` lists them.
   - Check the mode it is in:

     ```bash
     sudo nvpmodel -q
     ```

   - Run `tegrastats` while it works, with the lid shut, and watch the temperatures before you go up to 30 W.
3. **RoboClaw, with the wheels off the ground.**
   - Connect it to a laptop by USB and open Basicmicro's Motion Studio.
   - Set: packet serial mode, 38400 baud, address 0x80; quadrature encoders on both channels; **maximum current 4.5 A per channel**; a serial timeout of 0.2 s, so the motors stop if the Jetson stops talking.
   - Set the VClamp to 13.5 V, as its manual describes.
   - Run Motion Studio's velocity auto-tune on each motor. Forward must turn both wheels forward: if one runs backward, swap its M leads, and if its encoder then counts down, swap its A and B.
   - Expect 2786 encoder counts per wheel turn, 0.17 mm of travel per count.
4. **Serial on the Jetson.** Pins 8 and 10 are the header UART. Find its device with `ls /dev/ttyTHS*` and NVIDIA's pinout for your JetPack. If a login console is running on it, stop it with `sudo systemctl disable --now nvgetty`. Basicmicro's Python library reads the encoders and sets the wheel speeds.
5. **I2C and switches.**
   - I2C should show 40 (PCA9685) and 4a (BNO085):

     ```bash
     sudo i2cdetect -y -r 8
     ```

   - Read pins 11, 13 and 15 with Jetson.GPIO in BOARD numbering. Each reads 0 when closed and 1 when pressed. Unplug one switch: its pin must read 1.
6. **Cameras.**
   - With no T265, any current librealsense release works. Build it on the Jetson with the RSUSB backend (`-DFORCE_RSUSB_BACKEND=ON`).
   - Check that all four cameras enumerate:

     ```bash
     rs-enumerate-devices -s
     ```

   - Check that each runs at USB 3 speed: `lsusb -t` must show the hub at `5000M` on the Jetson's port and all four cameras at `5000M` under it.
   - Start all four at 848 x 480, 30 fps, depth and colour: about 0.4 Gbit/s each, 1.6 Gbit/s together, inside the 5 Gbit/s of the hub's link to the Jetson. Leave them streaming for ten minutes with the IR projectors on.
   - If a camera drops out or comes up at `480M`: measure the hub's 5 V at its jack with all four streaming (it must stay above 4.75 V), then swap that camera's cable, then try it on another hub port.
   - Write down each camera's serial number and where it sits. The rig in `sites/uh_manoa/camera.yaml` names them `front`, `left`, `right` and `rear`, so the software can tell them apart by serial number rather than by the order they come up in.
   - With the corners aimed 70° out, only the front camera sees straight ahead. The drive software must stop the rover when the front camera, or any camera, stops sending frames.
7. **Shutting down.** Pulling the XT90-S key cuts the Jetson off with no warning, which can corrupt its storage. Run `sudo poweroff` first and wait for the fan to stop. The E-stop doesn't need this: it cuts the drive and leaves the Jetson running.

---

## 5. What was checked, and what is assumed

### Can the 5203s drive the rover?

`cad/drive_check_v6.py` (results in `drive_check.json`) works it out from goBILDA's spec sheet: at 12 V, 60 rpm and 0.25 A with no load, 133.2 kg·cm and 9.2 A stalled. A brushed gear motor slows and draws more current in proportion to the load between those two points. The rover numbers it assumes are listed after the table.

| | Wheel torque (each motor) | Share of stall | Speed | Current (each) |
|---|---|---|---|---|
| Cruising on the flat | 0.28 N·m | 2 % | **0.47 m/s** | 0.44 A |
| Cruising up 8.3 % (the steepest slope in `sites/uh_manoa/site.yaml`) | 1.05 N·m | 8 % | 0.44 m/s | 0.97 A |
| Pulling away up 8.3 % at 0.5 m/s² | 1.53 N·m | 12 % | – | 1.3 A |
| Rolling up a 6 mm lip | 2.0 N·m | 15 % | – | 1.6 A |
| Rolling up a 13 mm lip | 2.87 N·m | 22 % | – | 2.2 A |

- **Torque: yes, with a large margin.** At the RoboClaw's 4.5 A limit each motor gives 6.2 N·m. Together they push 163 N, while the rear wheels slip at 81 N on dry concrete and 53 N wet. The wheels slip long before the motors stall.
- **Speed: no.** 60 rpm on a 6 in wheel is 0.48 m/s with no load. The site's route plans use 1.2 m/s (`speed_mps`). Either set `speed_mps` to about 0.45 so the planned times are right, or change the gearbox. Of the other 5203 ratios, the fastest that still drives the rover inside the 4.5 A limit is the **5203-2402-0051 (117 rpm): 0.90 m/s on the flat, 0.79 m/s up 8.3 %, 2.9 A on a 6 mm lip**. The 223 and 312 rpm ratios reach 1.2 m/s but need 5 to 8 A to climb a 6 mm lip.
- **Lips:** a 6 mm lip needs a friction coefficient of 0.42 at the edge. That holds dry, not wet. A 13 mm square lip needs 0.67, more than the 0.60 assumed for dry concrete. Take 13 mm lips (allowed only with a bevel) square on and slowly.
- **Steepest slope** before the rear wheels slip: 30 % dry, 18.5 % wet. The site's limit is 8.3 %.
- **Supply:** 2 x 4.5 A = 9 A, inside the converter's 10 A (15 A for 3 s).
- **Braking downhill** at 8.3 % and 0.44 m/s gives back under 9 W, which the VClamp and its resistor take.

What it assumes (`ASSUMED` in the script): the rover weighs 25 kg with a load, 55 % of it on the rear wheels, rolling resistance 0.03, friction 0.60 dry and 0.39 wet (the low end of the placeholders in `src/campus_rover/physics.py`), and 0.5 m/s² when pulling away. Weigh the rover and measure the friction.

### Checked in CAD

`cad/assemble_v6.py`, results in `checks.json`:

- **No overlaps:** every v6 part, the four re-cut hood sections, both shortened shafts and the bought parts drawn to their real shape (5203s, hubs and screws, RoboClaw, VClamp, converter, the AGX Xavier, the USB hub, the D42V55F5, glands, bumper switches, and a right-angle USB-C plug in each camera) against every part of the rover: 149 pairs, 0 overlaps over 1 mm³. One overlap remains, and it is in v5.1's drawing, not on the rover: v5.1 draws the left shaft turned 15° from its two bearings' hex bores, so the hex corners cross the bores (72 mm³ each). On the rover the bearings' inner races turn to meet the shaft.
- **Lid swing:** the lid opened from 5° to 110° in 5° steps with all four pods, their cameras, plugs and retainers, the rear back plate, and the USB hub in its cradle on it: 0 hits.
- **Wheel travel:** each motor, its mount, hubs and hub screws turned with the arm through the whole travel (−4 to +20 mm, as v5.1): 0 hits. The lowest point is 41 mm above the ground.
- **Camera views:** rays cast from each lens over its field of view, against the whole rover: 0 % blocked for all four. Each sees the ground from 0.56 m out from the body.
- **Coupling:** 8 mm of the REX shaft in the Sonic Hub, 19 mm of hex in the Hyper Hub, 0.5 mm between the two shafts' ends. The two motors are 65 mm apart in the middle.
- **Size:** the corner pods stand 17.7 mm (left) and 23.5 mm (right) out of the side walls and nothing at the front; the front and rear pods 8 mm. The overall size is unchanged.
- **Print size:** every part fits a 220 mm bed except the four hood sections, which need 256 mm (230 x 245 x 201).
- **Round trip:** the model rebuilt from the committed FreeCAD file gives the same 255 parts.

Checked for assembly (`cad/assembly_checks_v6.py`, results in `assembly_checks.json`), with a 10 mm cylinder for a nut driver and an 8 mm one for a key:

- **Cameras:** each of the four slides out backward 120 mm with nothing in the way once its retainer is off, and its 1/4-20 screw is reachable from below. The corner cameras are 22.6 mm from the tote, the front and rear ones 41 mm.
- **USB-C plugs:** a right-angle plug, drawn as a 15 x 15 mm head standing out of the port with its cable going back, fits in all four pods: 1 mm from the end stop under the camera at its tightest, 3 mm from the end wall. The cable leaves it 17.6 mm or more from the tote.
- **Camera retainers:** with the retainer on and the 1/4-20 out, a camera can move at most 0.2 mm back, 0.19 mm forward, 0.3 mm up or down and 0.74 mm along its length, so either hold alone keeps it in with the lid open. Each retainer's two M3 heads are reachable with a key from behind and both nuts slide into their slots, with the lid open; the plate is 2 mm from the USB-C plug and 18.5 mm or more from the tote with the lid shut. An M3 x 12 takes the 3 mm plate, 0.2 mm gap, 3.5 mm of boss and the 2.4 mm nut with 1.5 mm to spare.
- **Pods:** each of the four pushes in from outside, the retainer's bosses through the notches in the opening. All 16 M3 clamp the 3 mm flange and 4.2 mm of hood (1.2 mm skin + 3 mm pad, or + the 3 mm back plate at the rear), so an M3 x 12 with a washer and a nut ends about 2 mm past the nut; every head is reachable with a key from outside and every nut with a nut driver inside.
- **Drive:** the five M3 screws on each mount are reachable with a key from the arm's outer face; the hubs' clamp screws are reachable from below.
- **Jetson:** each of the six plugs on its connector face has 45 mm of room in front of it, past the front-right deck post by 1 mm at the tightest (Ethernet). The face with J512 has 20 mm to the middle-right post, so lift the kit out to flash it. It lifts straight out once the tote is out, and has 38.9 mm clear above it to the tote (35 mm wanted for the fan's air).
- **USB hub:** each of its four ports has 40 mm of room for a USB-C to USB-A plug, and the plugs' tops pass 2 mm under the roof's ribs. The cradle hangs 8.3 mm above the tote with the lid shut.
- **Cable runs:** camera to hub 0.42 m (left) to 0.47 m (right), along the roof. Hub to Jetson 1.27 m and the hub's 5 V lead 1.39 m, over the hinge with a 150 mm loop and under the deck beams. The Jetson's 12 V lead 0.33 m. Add 10 % for ties and bends: the cameras' own 1 m cables reach, and a 2 m cable to the Jetson.

### What the cameras cover

![camera coverage](images/v6_camera_coverage.png)

- Each corner camera is aimed 70° out and its depth is 87° wide, so it sees from 26.5° to 113.5° out on its own side: the side of the rover, from the front corner to a little behind it.
- The front camera alone covers the path: depth across the whole path width from 0.35 m past the bumper. The corner views reach 17° into its view, so something walking from ahead to the side stays in view.
- The rear camera sees 87° straight back, for reversing and for whatever closes in from behind.
- That leaves two blind wedges, 23° each, behind the side views and beside the rear one.
- The D435i measures depth from about 0.18 m at 848 x 480 (0.27 m at 1280 x 720), nearer than the 0.56 m where the ground comes into its view.
- The bumper switches stop the rover on contact.

**Why 70°.** v6.1 first aimed the corners 30° out, so with the front camera all three looked ahead and nothing watched the sides. Now the front camera covers the path alone, and the corners turn to the sides. The table is from `python cad/coverage_v6.py --sides`: how much of a line round the body is in some camera's view (a post or a person, anything tall), and how far out from the side a post first shows abeam each axle and the middle.

| `CORNER_YAW` in `cad/design_v6.py` | Round the body, 1 m out | 2 m out | Abeam: front wheel | middle | rear wheel | Ahead and to the side, unseen up to | Overlap with the front view |
|---|---|---|---|---|---|---|---|
| 30° (before) | 54 % | 59 % | never | never | never | 0.34 m past the bumper | 57° |
| 60° | 68 % | 74 % | 0.26 m | 1.18 m | 2.10 m | 0.32 m | 27° |
| 65° | 71 % | 77 % | 0.21 m | 0.82 m | 1.48 m | 0.42 m | 22° |
| **70° (as built)** | 73 % | 79 % | 0.20 m | 0.61 m | 1.12 m | 0.54 m | 17° |
| 75° | 76 % | 82 % | 0.19 m | 0.48 m | 0.88 m | 0.78 m | 12° |
| 90° | 77 % | 86 % | 0.18 m | 0.25 m | 0.48 m | 1.54 m | −3° (a gap) |

- Past 70° the side gets a little more, but the wedge just ahead of each front corner that no camera sees grows fast (0.78 m at 75°, 1.4 m at 80°), and the overlap with the front view, which keeps a person in sight as they pass from ahead to the side, shrinks to nothing.
- With Intel's ±3° tolerance taken off the field (84°), 70° still overlaps the front view by 14°.
- Nothing on the rover blocks any of the four views at 70° (the ray check, section 5).
- If the front camera fails, the corners no longer see the path straight ahead. Stop the rover when any camera drops out.

`python cad/coverage_v6.py --table` prints the path-ahead table. At 0.47 m/s the rover stops in about 0.25 m (0.3 s to react, then 1 m/s²), inside the 0.35 m where the front camera's depth covers the whole path.

**On the campus** (`campus-rover sim-rig`, `docs/DATASET.md`). The four cameras were run along the 1.14 km route through the campus model, Holmes Hall to Campus Center to Architecture, with the class-change crowd, a stop every 4 m. Someone within 4 m of the rover was in a camera's depth view 76 % of the time with the corners at 70°, against 47 % at 30°. At the sides it was 23 times in 25, against 0 in 25. Ahead and behind did not change. 21 of the 26 misses were in the two rear-corner wedges above. The full table, the pictures and what the run does not model are in `REVIEW.md`, at the top.

![people round the rover, seen and missed](images/v6_campus_sim.png)

### Where the numbers came from

- **goBILDA 5203-2402-0100:** 12 V, 60 rpm, 99.5:1, 133.2 kg·cm stall torque, 9.2 A stall and 0.25 A no-load current, 28 encoder counts per motor turn, 486 g; the body, gearbox and face plate sizes, the 8 mm REX shaft (23.5 mm long) and the face's M4 holes on a 16 mm square ([goBILDA spec sheet](https://www.gobilda.com/content/spec_sheets/5203-2402-0100_spec_sheet.pdf), and goBILDA's own model, not committed). The other ratios are from their own spec sheets.
- **goBILDA hubs:** the [Hyper Hub](https://www.gobilda.com/1310-series-hyper-hub-1-2-hex-bore/) (Ø27 x 20 mm, 1/2 in hex bore, M4 threads on a 16 mm square, 25 g) and the [Thru-Hole Sonic Hub](https://www.gobilda.com/1311-series-thru-hole-sonic-hub-8mm-rex-bore/) (32 x 25.4 mm, 8 mm thick plus a Ø14 x 2 mm boss, 8 mm REX bore, M4 clearance holes on the same square, 14 g). Measured from goBILDA's models, not committed.
- **RoboClaw 2x15A:** 2.1 x 2.9 x 0.9 in, 6–34 V, 15 A per channel, quadrature encoder inputs, USB and TTL serial ([Pololu #3683](https://www.pololu.com/product/3683)).
- **VClamp:** 1.885 x 1.455 x 0.62 in, an external brake resistor, clamp voltage set in Motion Studio ([Pololu #3597](https://www.pololu.com/product/3597)).
- **Mean Well DDR-120C-12:** 33.6–67.2 V in, 12 V 10 A out (15 A for 3 s), output adjustable 9–14 V, over-voltage shutdown at 14.4–16.8 V that stays off until the input is cut, 32 x 125.2 x 102 mm, DIN rail ([Mean Well data sheet](https://www.meanwell.com/Upload/PDF/DDR-120/DDR-120-SPEC.PDF)).
- **RealSense D435i:** the D435's body (90 x 25 x 25 mm) with an IMU inside. The rounded ends, the lenses' places along the face, the depth origin 4.3 mm behind the face, the 1/4-20 thread 14.9 mm behind the face, 2x M3 on the back 45 mm apart and the USB-C port in the end away from the colour lens: measured from RealSense's own camera description for ROS ([`realsense2_description`](https://github.com/IntelRealSense/realsense-ros/tree/ros2-master/realsense2_description), Apache-2.0; its files are not copied here) and checked against Intel's D400 datasheet sizes. Depth field 87 x 58° (Intel). Nearest depth from Intel's tuning guide: MinZ = focal length (px) x 50 mm baseline / 126, about 0.18 m at 848 x 480.
- **Right-angle USB-C plugs:** Lindy's 90° USB-C cables give their heads as 6.5 x 23.7 x 10.9 mm and 7 x 24 x 6.8 mm; Delock's 90° USB-C adapter 65914 (10 Gbit/s) is 26.3 x 14.15 x 14.78 mm (the makers' listings). The pods are checked with a 15 x 15 mm head standing out of the port, larger than all three. A straight USB-C plug is about 35 mm (RealSense's own plug model).
- **Jetson AGX Xavier developer kit:** 105 x 105 x 65 mm, the whole kit (NVIDIA's product page). Its connectors: a DC jack, HDMI, Ethernet, eSATAp (which takes a USB-A plug), USB-C J513 and micro-USB on one face, USB-C J512 (the flashing port) and the buttons on the other ([NVIDIA's developer kit user guide](https://developer.download.nvidia.com/embedded/L4T/r32-3-1_Release_v1.0/jetson_agx_xavier_developer_kit_user_guide.pdf); [eSATAp as USB-A](https://app4mcracecardocs.readthedocs.io/en/latest/app4mc-racecar-components/agx.html)). DC jack 9–20 V, a 5.5 x 2.5 mm plug, 5 A on its input rail (NVIDIA's forum: [input power](https://forums.developer.nvidia.com/t/jetson-agx-xavier-devloper-kit-input-power/200528), [powering the kit](https://forums.developer.nvidia.com/t/powering-jetson-agx-xavier-developer-kit/120131)). The 40-pin header: I2C on pins 3/5 is bus 8, the UART on pins 8/10 ([JetsonHacks' pinout](https://jetsonhacks.com/nvidia-jetson-agx-xavier-gpio-header-pinout/)).
- **USB hub:** 3.43 x 1.65 x 0.83 in (87 x 42 x 21 mm) for the RSHTECH 4-port aluminium hub with its 5 V adapter ([a retailer's listing](https://www.ypc.co.uk/product/rshtech-powered-usb-hub-aluminum-4-port-usb-3-0-hub-with-5v-2a-power-supply-and-individual-on-off-switch-black/)). Other listings give other sizes.
- **Hood roof ribs:** measured on the v5.1 hood model: cross ribs at 40 mm and 113–115 mm either side of the middle, the middle rib, a rib 118 mm left of it, all ending 35 mm under the roof.
- **PG13.5 cable gland:** 21 mm panel hole, 6–12 mm cable, 27 mm above the panel, 9 mm thread (Hammond 1427NCG series data sheet).
- **Bumper switch:** a subminiature hinge-roller lever switch, 19.8 x 10.2 x 6.4 mm body with 2x Ø2.35 holes 9.5 mm apart (Omron SS series data sheet; v5.1's block had the same size).
- **Pololu D42V55F12:** 12 V, 4.5 A continuous, 12–60 V input ([Pololu #5577](https://www.pololu.com/product/5577)). The D42V55F5 (#5571) is the same board size, so `strip_5v_hub` is a copy of `strip_12v`.
- **Hood, body, drive arms and shafts:** the v5.1 model, and before it `rover_v4.py` (in `../onshape_archive/`).

### Assumptions (not measured)

- **Rover mass, weight on the rear wheels, rolling resistance and friction** for the drive check (above).
- **5203 details:** which way the face plate's two flats point. The encoder plug is drawn on top.
- **RoboClaw and VClamp holes:** 3.8 mm in from each corner. The strips' slots take any spacing along their length, so measure yours and slide the standoffs to match.
- **DDR-120C-12 terminals:** drawn at the two ends of the case. Check your unit before you set the tray's strap.
- **D435i details the published model doesn't give:** how deep the 1/4-20 thread goes (5 mm assumed, so keep the screw at 8 mm) and the right-angle plug's size (drawn as a 15 x 15 mm head standing out of the port, assumed: larger than the three plugs listed above; check yours at the test-fit). The checks give the view 3° more than the 87 x 58° field all round so the openings never clip it.
- **D435i power:** about 3.5 W each, for the 12 V budget. Measure it, and watch for drop-outs with all four streaming (section 4, step 6).
- **AGX Xavier details:** its base housing (22 mm tall) and fan opening (60 mm) are assumed. NVIDIA's layout page could not be reached, so which face each connector is on and where along it is taken from the user guide's photos and drawn for clearance checks only. The tray holds the kit by its outline, so no hole pattern is needed.
- **AGX Xavier header pins 11, 13, 15:** taken to be free GPIO, as on the other Jetson kits. Check with `jetson-io` (section 3, step 8).
- **USB hub:** its size (42 x 87 x 21 mm), its ports along one long side 19 mm apart, and its upstream port and DC jack in one end, from the listing's photos. Check your hub fits the cradle before you drill the roof.
- **Hub power:** about 3.5 W a camera, 14 W in all, from the D42V55F5. The hub's own adapter is 5 V 2 A, too small for four D435i with their projectors on.
- **PG13.5 gland hex:** 24 mm across flats (not in the data sheet extract).
- **Bumper switch make:** v5.1 drew a plain block and named no make. The model is an Omron SS-class roller lever; check that yours has the same 9.5 mm hole spacing.
- **Tote and battery:** both as in v5.1. The tote is still a placeholder box.
- **Jetson air:** 35 mm is kept clear above the kit's fan, for air.
- **Heat:** the Jetson sits in the closed bay under the tote. Watch `tegrastats` on a warm day before relying on the 30 W mode.

---

## 6. Driving it and scanning the campus

The first job for v6.1 is to drive it by hand with the four cameras recording, and scan the campus. Build it in four stages, each ending in a check, so a test that fails costs only that stage's parts. The shopping list follows the same stages.

| Stage | Parts | Prints | Done when |
|---|---|---|---|
| 1. Bench | the drive electronics, goBILDA hubs, filament, a 1 TB SSD, the gamepad, the USB hub and its cable | `hood_FL`, `hood_FR` (65 h) | the four cameras stream together through the hub for 30 min, the hub on the D42V55F5 (section 4, step 6); one motor is tuned (section 4, step 3); the gamepad drives a test script; a 10-minute recording is measured |
| 2. Drive it, hood off | the standoffs, resistors, barrel pigtail, straps and the drive's screws | the motor mounts, `ddr_tray`, `agx_tray` and the board strips 14 h | it drives on the gamepad, and stops when the drive button is let go, when the gamepad is switched off, and on the E-stop |
| 3. Cameras on | the pod, retainer and cradle screws, the cable ties, the 5 V lead | the pods, retainers, back plate, hub cradle and rear hood sections 85 h, or 25 h if you cut v5.1 rear sections | all four stream on the rover for 30 min with the lid shut |
| 4. Scan | a calibration board, an Ethernet cable, spares | – | a loop is recorded, copied off and played back |

**Driving by hand.** The AGX kit has no Bluetooth, so the gamepad (a Logitech F710) brings its own USB receiver, in the kit's eSATAp port. The cameras have the hub. The drive software must stop the wheels when the drive button is let go or the gamepad's link drops. The RoboClaw's 0.2 s serial timeout (section 4, step 3) stops them if the software itself stops.

**What a session holds.** Four cameras at 15 fps, depth at 848 x 480 and 2 bytes a pixel, colour at 640 x 360 as JPEG (about 60 KB a frame, assumed), come to about 53 MB/s, 190 GB an hour. That is worked out from the stream sizes, not measured; the bench recording test measures yours.

| | About |
|---|---|
| Recording on a 1 TB SSD, after about 60 GB for JetPack and the software | 4.5 h |
| Recording on a 500 GB SSD | 2 h |
| Battery: about 65 W (section 3's 48 W for the Jetson, hub and cameras, 11 W for the motors cruising on the flat, converter losses) from the v5 guide's 480 Wh pack | 7 h (estimate) |
| Copying a session off over the kit's gigabit Ethernet | 30 min per 200 GB |

At the 0.45 m/s planning speed an hour covers 1.6 km, and 15 fps puts a frame every 3 cm. 6 fps, a frame every 7.5 cm, cuts the recording to about 75 GB an hour. Driving every walkway on the UH network once (40.8 km) is about 25 h, about 5 TB at 15 fps. The 60 rpm motors suit scanning: at half the speed, a frame moves half as far while it is exposed.

**Before the first scan:**

1. Read each camera's factory calibration with `rs-enumerate-devices -c` and keep it with the camera's serial number. Its colour lens numbers go under `lens:` in `sites/uh_manoa/camera.yaml`, in place of the placeholders there.
2. Measure where each camera sits and points on the built rover, with a tape and a calibration board (a ChArUco pattern printed on a flat board), and put the numbers in the `rig` of `camera.yaml` in place of the CAD's.
3. Drive a 10-minute loop, record it, copy it off and play it back with all four cameras.
4. Ask UH whether recording on campus walkways needs permission: the cameras record people.
