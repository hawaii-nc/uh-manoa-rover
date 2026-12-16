# Campus Rover v6: design review

What was tested, what holds up, what doesn't, and how hard v6 is to make.

- **The Jetson AGX Xavier and a USB hub** (2026-12-16, the first section below): the AGX Xavier in a printed tray on the bay floor, and the four cameras on a powered USB 3 hub hung under the hood roof.
- **The cameras held in** (2026-12-16): how each camera fits its housing, a printed retainer screwed over its back so it can't drop out with the lid open, and a cable tie point for the USB plug.
- **Smaller pods and room for USB-C** (2026-12-15): one compact pod design for all four cameras, and a right-angle USB-C plug drawn and checked in each.
- **Corner cameras to the sides** (2026-12-15): the two corner D435i turned from 30° to 70° out, and the four cameras run through the campus model.
- **v6.1** (2026-12-15): four D435i and a goBILDA 5203 rear drive.
- **Sections 0 to 4** are the v6.0 review (2026-12-13), with a T265 in the front and RobStride RS00 motors on CAN. Where they mention the T265, the CANable or the RS00, v6.1 has replaced those parts. Their checks have been run again on v6.1 (below).

---

## The Jetson AGX Xavier, and a USB hub under the hood (2026-12-16)

The Orin Nano is replaced by a Jetson AGX Xavier developer kit, and the four D435i plug into a powered USB 3 hub with your own USB-C cables. The four right-angle cables are off the list.

![the AGX Xavier in its tray](images/v6_jetson.png)

![the USB hub under the hood roof](images/v6_usb_hub.png)

### What changed

- **The AGX Xavier sits in a tray on the bay floor.**
  - The kit is 105 x 105 x 65 mm (NVIDIA). The Orin Nano was 100 x 79 x 21 mm on two strips on tile T3, and T3 has no 105 x 105 left.
  - It now sits right of tile T2, between the front-right and middle-right deck posts, in `agx_tray`: a 5 mm base bolted through the floor with 4x M5, an L post at each corner, 0.5 mm clear of the kit.
  - Two hook-and-loop straps hold it, over the top near each end, clear of the fan, and under the base through grooves and slots. No standoffs and no hole pattern to match.
  - Its connector face (DC jack, HDMI, Ethernet, eSATAp, USB-C J513, micro-USB) looks forward. The first place left the Ethernet and eSATAp plugs 1 mm short of 45 mm against the front-right post, so the kit and tray moved 2 mm back. The tray is now 2 mm from the middle post.
- **The hub hangs under the hood roof, on the lid with the cameras.**
  - `hub_bracket` bolts through the roof with 4x M3, in the rib cell just left of the middle rib. Its cradle holds a hub up to 42 x 87 x 21 mm, ports forward, 6 mm below the ribs' bottoms, so the plugs pass under the ribs.
  - Each camera's cable now runs 0.42 to 0.47 m along the roof and stays on the lid, so the cameras' own 1 m cables reach. Before, all four crossed the hinge, 1.06 to 1.77 m, and needed 2 m cables.
  - Only two cables cross the hinge now: the hub's USB 3 cable to the Jetson (1.27 m) and its 5 V lead (1.39 m).
  - The cradle's back wall is part of the roof plate, so a tie could not go round it. Two slots just over the hub take the two ties.
- **5 V for the hub.**
  - The hub's own adapter is 5 V 2 A (the listing), too small for four D435i with their projectors on (about 14 W, assumed).
  - The v5.1 D42V55F5, which fed the Pi, moves 27 mm left onto `strip_5v_hub` beside the D42V55F12 and feeds the hub. Both regulators share the 3 A fuse, about 1 A together.
- **Wiring.**
  - I2C on header pins 3/5 is bus 8 on the AGX Xavier (bus 7 on the Orin Nano).
  - The hub goes to USB-C J513. The gamepad (a Logitech F710) brings its own USB receiver, in the eSATAp port, because the AGX kit has no Bluetooth.
  - Check that pins 11, 13 and 15 are free GPIO with `jetson-io` before wiring the switches.
- **Software.** JetPack 5 is the last release for the AGX Xavier, flashed through J512 with SDK Manager. At 12 V stay in the 30 W mode or below: MAXN has no power budget.

### Checks (`checks.json`, `assembly_checks.json`)

- **Overlaps:** 0 in 149 pairs, with the AGX, its tray, the hub, its cradle, the D42V55F5 and its strip.
- **Lid swing to 110°:** 0 hits, with the hub in its cradle on the lid.
- **Views:** all four 0 % blocked.
- **Jetson:** all six plugs on its connector face have 45 mm of room (1 mm to spare at the Ethernet). The other face, with J512, has 20 mm to the middle post: lift the kit out to flash it. It lifts straight out with the tote out, and has 38.9 mm above it to the tote (35 mm wanted for the fan's air).
- **Hub:** each port has 40 mm of room for a plug, the plugs' tops pass 2 mm under the ribs, and the cradle is 8.3 mm above the tote with the lid shut.

### Printing

| Part | Filament | of which support | Time | Bed |
|---|---|---|---|---|
| `agx_tray` | 52 g | 0.5 g | 3.4 h | 220 mm |
| `hub_bracket` | 64 g | 1.3 g | 3.6 h | 220 mm |
| `strip_5v_hub` | 3.5 g | – | 0.3 h | 220 mm |
| `strip_jetson_a`, `_b` (gone) | −16 g | – | −1.0 h | |

One set is now 23 parts, 2.26 kg (0.41 kg of it support) and 164 h, against 2.16 kg and 158 h before (`print/slice_report.json`).

### Still open

- **The pods are still sized for right-angle plugs.** Each leaves 18 mm past the camera's end. A straight USB-C plug, like the one on the cable that comes with a D435i, is about 35 mm, so it needs about 20 mm more. Either put a 90° USB-C adapter on each camera (Delock 65914, 26.3 x 14.15 x 14.78 mm, 10 Gbit/s; it fits the 18 mm as drawn) and keep your straight cables, or make the pods about 20 mm longer at the plug end, with their hood openings cut to match. That has not been modelled or checked.
- **What is assumed:** which face each AGX connector is on and where along it (NVIDIA's layout page could not be reached; drawn from the user guide's photos for the plug-room check only, the tray does not depend on it); the hub's size and where its ports are (a retailer's listing; test-fit before drilling the roof); pins 11, 13, 15 as free GPIO.

---

## The cameras held in: a retainer over each camera's back (2026-12-16)

Asked: check how the cameras fit; they look as if they could fall out, so fasten them properly.

**Short version.**
- **How a camera sat until now:**
  - It slid into its housing from behind until its face rested on the two front lips, with 0.3 mm clear above and below.
  - The end stops kept it from sliding sideways, and one 1/4-20 screw up through the floor held it.
  - The back was open, so the camera could go in and the cable and air could get out.
- **Why that was not enough:**
  - With the lid open, the front and corner cameras face up. If the 1/4-20 worked loose, the camera would drop out of the back.
  - The screw is short on purpose (5/16 in): the D435i's thread is shallow (5 mm, assumed), so it can't be made longer.
  - Nothing took a pull on the USB cable off the plug.
- **Now each camera is held twice.** A printed `camera_retainer` (the same part for all four) is screwed over the camera's back with 2x M3 x 12, into nuts in two bosses on the housing.
  - With the retainer on and the 1/4-20 out, a camera can move at most **0.2 mm back**, 0.19 mm forward, 0.3 mm up or down, and 0.74 mm along its length.
  - So either hold alone keeps the camera in its housing.
- **The USB plug:** a cable tie goes through a slot in a lug on the retainer and round the USB cable just behind the plug. A tug on the cable then pulls on the retainer, not on the camera's port.
- **The hood:** each pod opening now has a notch, 11 x 8 mm, in its top edge and one in its bottom edge. The bosses pass through them when the pod is pushed in from outside, and the flange covers them.
- **Checks:**
  - 0 overlaps in 146 pairs. The lid still swings to 110°.
  - Every pod still pushes in, and every camera slides out once its retainer is off.
  - Every retainer screw and nut can be reached with the lid open.

### The retainer

![retainers from inside](images/v6_corner_pod_inside.png)

- **Plate:** 3 mm thick, 0.2 mm behind the camera's back, over the housing's back edge.
  - A 28 x 14 mm window in the middle lets the camera's back breathe.
  - It stops 2 mm short of the camera's USB end, where the plug's head is: 2.0 mm from the plug.
- **Bosses:** two on the housing, one on top and one underneath, 22 mm either side of the middle.
  - Set diagonally apart, so two screws hold the whole plate.
  - The bottom one is clear of the 1/4-20 and the key that drives it, which are under the middle.
  - Each takes an M3 along the camera's axis, and a nut pushed into a slot from outside the housing.
  - Their front faces slope at 45°, so the pods still print face down without support under them.
- **Screw length:** the 3 mm plate, the 0.2 mm gap, 3.5 mm of boss before the nut and the 2.4 mm nut need 9.1 mm.
  - An M3 x 12 with a washer under its head ends about 2.4 mm past the nut, so it is the same screw as the pods'.
- **Lug:** 12 mm out of the plate's back at the USB end, with a 4.5 x 2.0 mm slot for a cable tie 3.6 mm wide or narrower.
- **Room round it:**
  - With the lid shut, a retainer is 18.5 mm (corners) and 26.3 mm (front and rear) from the tote.
  - It is 11 mm or more from the hood.

### How the camera fits (measured in the model)

| | |
|---|---|
| Face on the front lips; housing walls above and below | 0.3 mm clear each side |
| Camera to the housing at its closest | 0.14 mm |
| Camera to the retainer | 0.2 mm |
| Along its length | 0.74 mm each way before the end stops |
| USB-C plug to the housing / to the retainer | 1.0 mm / 2.0 mm |

The camera is not clamped: nothing presses on its case. The retainer only closes the gap behind it.

### Checks (`checks.json`, `assembly_checks.json`)

- **Overlaps:** 0 in 146 pairs, with the four retainers, plugs and cameras drawn in.
- **Lid swing to 110°:** 0 hits, the retainers included.
- **Views:** all four 0 % blocked. The retainers are behind the cameras.
- **Camera play:** found by moving the camera in six directions against its housing and retainer, with the 1/4-20 out, until they touch (0.5 mm³). Numbers as above.
- **Retainer screws:** with the lid open:
  - A 40 mm hex key fits behind each of the 8 heads.
  - The path for each nut, 12 mm out of its slot, is clear.
  - With the lid shut the key would reach the tote. The retainers go on with the lid open, as the pods' nuts and the 1/4-20s do.
- **Fitting:**
  - All four pods push in from outside, the bosses through the notches.
  - The 16 pod bolts are 11.5 mm or more from a notch's edge, so their washers bear on whole pad.
  - Every camera slides out backward 120 mm once its retainer is off.
- **Pods' size:** unchanged. The corner pods stand 17.7 mm and 23.5 mm out of the side walls, the end pods 8 mm.

### Printing and parts

| | Before | Now |
|---|---|---|
| Corner pods | 64 g (11 g support), 4.7 h / 66 g (14 g), 4.9 h | 66 g (11 g), 4.9 h / 68 g (14 g), 5.2 h |
| Front and rear pods | 57 g (8 g), 3.8 h each | 60 g (8 g), 4.1 h each |
| `camera_retainer` x 4 | – | 9 g, 0.6 h each, no support |
| One set | 18 parts, 2.12 kg, 154 h | **22 parts, 2.16 kg (0.41 kg of it support), 158 h** |
| M3 x 12 | 16, with 32 washers and 16 nuts | **24, with 40 washers and 24 nuts** (8 for the retainers) |
| Cable ties | – | **4**, 3.6 mm wide or narrower |

The rear opening, if you cut your v5.1 rear sections, gets the same two notches: `hood_rear_back_plate` has them, so mark round it as before (build guide, section 1c).

---

## Smaller pods, and room for a USB-C plug (2026-12-15)

Asked: make sure a USB-C cable plugs into each camera, and make the orange camera pods smaller.

**Short version.**
- **USB-C:** each pod leaves 18 mm past the camera's USB end (it was 14). That takes a **right-angle (90°) plug with the cable going back** into the hood.
  - The model now draws that plug in all four pods, as a 15 x 15 mm head; the makers' heads are 7 to 15 mm.
  - The overlap check, the lid swing and a plug check all pass with it.
- **A straight plug can't be used.** It is about 35 mm long, and the D435i's port is in the end of the camera:
  - At the left corner the camera lies along the curve of the hood, so the plug's end would be 11.6 mm outside the hood (3.5 mm at the right).
  - At the front and rear it would fit inside, but every pod would grow about 20 mm. One cable type for all four is simpler.
- **The pods are half the size.** All four are now one design: the camera housing and a 3 mm flange just round it, held by 4x M3.
- **Everything still fits.** 0 overlaps in 128 pairs, the lid swings to 110°, all four views are 0 % blocked, and every bolt, nut and camera can be reached.

### Why the pods were large

Neither reason had to do with the camera:
- **Corner pods:** the flange wrapped the whole hood corner (94 mm tall, 16 mm onto each wall) to cover v5.1's webcam opening and three old screw holes.
- **Front pod:** it reused the v4 stereo bar's 210 mm flange, its four M4 holes and its back plate. The rear pod copied them.

`hood_FL` and `hood_FR` are reprinted for v6 anyway, so the reprint now fills those old openings and holes (`hood_front_fill` in `cad/design_v6.py`; the sizes are from probing the v5.1 hood). Each pod then only has to cover its own opening.

### What changed

| | Before | Now |
|---|---|---|
| Corner pods | flange round the whole corner, 6x M3; 133 x 144 x 94 mm, 77 cm³ | flange 14.5 mm above and below the housing and 4 mm past its ends, 4x M3; 122 x 78 x 64 mm, 42 cm³ |
| Front and rear pods | the stereo bar's 210 x 60 mm flange, 4x M4; 57 cm³ | the same design as the corners, 123 x 61 mm, 4x M3; 41 cm³ |
| Room for the USB-C plug | 14 mm past the camera's end | 18 mm, checked with the plug drawn in |
| Front back plate | the v5.1 stereo back plate, kept | taken out: the front pod has its own M3s and a pad |
| `hood_rear_back_plate` | 210 x 64 x 4 mm, the front plate mirrored | a 3 mm frame the shape of the flange, 123 x 61 mm. Still the template for cutting the rear opening |
| `hood_FL` / `hood_FR` | 3 mm pad round the whole corner | old openings filled; a 3 mm pad only under each flange (the front pod's spans the seam) |
| Rear opening (cut by hand) | 195 x 52.5 mm, centred on the seam | 117 x 33.5 mm, 67 mm onto `hood_RL` and 50 mm onto `hood_RR` |
| Bolts | 12x M3 x 12, 4x M4 x 20, 4x M4 x 16 | 16x M3 x 12 |

The pods are lighter but cover the same opening, so they stand out of the hood no further than before:
- The left corner pod stands 17.7 mm out of the side wall, as before.
- The right one stands 23.5 mm out (it was 22.1). Its plug room points back along the side, and that room is now 4 mm longer.
- Neither corner pod reaches the hood front any more.

### Which USB-C cable

- **A one-piece cable with a right-angle plug** at the camera end, USB-C to USB-A, USB 3 (5 Gbit/s or more), 2 m.
  - The bend must cross the plug's flat face. Sellers call that "up/down angle", for a port lying flat.
  - The D435i's port stands on its edge, so that plug sends the cable forward or back. Turn it over for back.
- **Many right-angle cables and adapters are USB 2.0 only.** At 480 Mbit/s a D435i can't stream depth and colour together at full rate. Check the listing, and on the rover check that `lsusb -t` shows `5000M` for each camera (build guide, section 4).
- **An adapter also fits:** a 90° USB-C male-to-female adapter rated for 10 Gbit/s, such as Delock 65914 (26.3 x 14.15 x 14.78 mm), with a straight cable into it.
  - It is one more joint to work loose on a rover, so a one-piece cable is the better choice.
- Sizes used: Lindy's 90° USB-C cables, heads 6.5 x 23.7 x 10.9 and 7 x 24 x 6.8 mm, and the Delock adapter above (the makers' listings).
- The check uses a 15 x 15 mm head, larger than both. It clears the pod by 1 mm at its tightest, against the end stop under the camera, and the end wall by 3 mm. Its cable stub stays 17.6 mm or more from the tote.

### Checks (`checks.json`, `assembly_checks.json`)

- **Overlaps:** 0 in 128 pairs, with the four plugs drawn in.
- **Lid swing to 110°:** 0 hits.
- **Views:** all four 0 % blocked; the ground is seen from 0.56 m out.
- **Pod bolts:** all 16 clamp 3 mm of flange and 4.2 mm of hood: the 1.2 mm skin and a 3 mm pad, or the back plate at the rear. So an M3 x 12 with a washer and a nut ends about 2 mm past the nut.
  - Each head can be reached with a key from outside.
  - Each nut can be reached with a nut driver inside. The bolts sit 9 mm above and below the housing, so the driver clears it.
- **Fitting:** every pod pushes in from outside; every camera slides out backward 120 mm, and its 1/4-20 screw is reachable from below.
- **USB runs:** front 1.72 m, left 1.63 m, right 1.77 m, rear 1.06 m, hinge loop included.

### Printing

The pods now print **face down**: the visor's front edge on the bed, the open back up. Their flange follows the hood and their housing is tilted 8°, so no other side is flat. To let them sit flat, the flange is trimmed 1.2 mm at one corner, where the tilt carried it past the visor.

| | Before | Now |
|---|---|---|
| Corner pods | 112 g (20 g support), 7.4 h / 116 g (21 g), 7.7 h | 64 g (11 g), 4.7 h / 66 g (14 g), 4.9 h |
| Front and rear pods | 90 g (21 g), 6.4 h each | 57 g (8 g), 3.8 h each |
| `hood_FL` / `hood_FR` | 459 g, 33 h / 475 g, 34 h | 436 g, 32 h / 448 g, 33 h |
| `hood_rear_back_plate` | 14 g, 0.8 h | 11 g, 0.7 h |
| One set (18 parts) | 2.35 kg, 168 h | **2.12 kg (0.41 kg of it support), 154 h** |

---

## The corner cameras turned to the sides: 70° (2026-12-15)

**Short version.**
- **At 30° all three front cameras looked ahead.** 57° of each corner's view lay inside the front camera's, and nothing saw beside the rover: a post abeam the wheels was never in any view.
- **At 70° the corners watch the sides.** Each sees from 26.5° to 113.5° out on its own side, and still overlaps the front view by 17° (14° with Intel's ±3° tolerance), so a person walking from ahead to the side stays in sight.
- **The path ahead stays covered.** The front camera alone gives depth across the whole path width from 0.35 m past the bumper. The rover stops in about 0.25 m from its 0.47 m/s top speed.
- **Everything still fits.** Only the two corner pods and the two hood front sections change. 0 overlaps in 124 pairs, the lid still swings to 110°, all four views 0 % blocked.
- **On the campus:** Along the 1.14 km route in the campus model (Holmes Hall to Campus Center to Architecture, with the class-change crowd), someone within 4 m of the rover was in a camera's depth view **76 % of the time, against 47 % at 30°**. Beside the rover it was 23 times in 25, against 0 in 25. Straight ahead and behind did not change.

### Choosing the angle

`python cad/coverage_v6.py --sides`, D435i depth 87° wide, 0.18 m nearest:

| Corner aim | Round the body, 1 m out | 2 m out | Abeam: front wheel | middle | rear wheel | Unseen ahead of each front corner, up to | Overlap with the front view |
|---|---|---|---|---|---|---|---|
| 30° (before) | 54 % | 59 % | never | never | never | 0.34 m | 57° |
| 60° | 68 % | 74 % | 0.26 m | 1.18 m | 2.10 m | 0.32 m | 27° |
| 65° | 71 % | 77 % | 0.21 m | 0.82 m | 1.48 m | 0.42 m | 22° |
| **70° (now)** | 73 % | 79 % | 0.20 m | 0.61 m | 1.12 m | 0.54 m | 17° |
| 75° | 76 % | 82 % | 0.19 m | 0.48 m | 0.88 m | 0.78 m | 12° |
| 90° | 77 % | 86 % | 0.18 m | 0.25 m | 0.48 m | 1.54 m | −3° (a gap) |

- "Round the body" is the share of a loop 1 m (or 2 m) out from the rover's outline that some camera sees, for anything tall (a post, a person).
- "Abeam" is how far out from the side a post first shows level with each axle and the middle.
- Past 70° the side gains a little, but the wedge ahead of each front corner that nobody sees grows fast (0.78 m at 75°, 1.4 m at 80°) and the overlap with the front view runs out. 65° to 70° is the range where both hold; 70° was taken for the 0.61 m abeam the middle.
- What is still not seen: two 23° wedges behind the side views, beside the rear camera's. Whatever comes from there crosses a side or the rear view first.
- With the corners turned out, the front camera is the only one that sees the path straight ahead. If it drops out, the rover must stop (build guide, section 4, step 6).

### What changed in the model

`CORNER_YAW = 70` in `cad/design_v6.py`; the model, print files, checks and images were rebuilt from it.
- **Corner pods:** they now stand 3.0 mm out at the front and 17.7 / 22.1 mm (left / right) at the side; at 30° it was 23.2 / 16.7 mm at the front and 3 mm at the side. The room for the right-angle USB plug is now toward the front on the left pod and toward the back on the right.
- **Hood front sections:** the corner openings and their 3 mm pads move round with the pods. Reprint `hood_FL` and `hood_FR` (they had to be reprinted for v6.1 already).
- **Corner camera to the tote:** 22.6 mm (was 28.6).
- **USB runs:** left 1.65 m, right 1.80 m (were 1.66 / 1.86).
- **Printing:** 2.35 kg and 168 h for the set (was 2.34 kg, 167 h).
- **Checks** (`checks.json`, `assembly_checks.json`): 0 overlaps in 124 pairs; lid swing 0 hits; suspension sweep 0 hits; all four views 0 % blocked, ground seen from 0.56 m; every pod nut reachable, each camera slides out 120 mm. The ray check was also run at 30°, 60° and 65°: 0 % blocked at each.
- **The rig in one place.** `checks.json` now lists the four cameras as the rover's software sees them (`cameras`: forward and left of the middle between the axles, height, yaw, tilt), and `sites/uh_manoa/camera.yaml` carries the same numbers under `rig`. A test keeps the two equal, so a change to the CAD that moves a camera fails until the site file follows.

### In the campus model: `campus-rover sim-rig`

`campus-rover sim-rig` puts the rover's four cameras on the route through the UH Mānoa model (`build-explorer --scenario class_change`), a stop every 4 m from Holmes Hall to Campus Center to the School of Architecture (1.14 km). At each stop it draws each camera's depth image as a D435i makes it (87° wide, 424 x 240, depth from 0.18 m to 6 m). Then it counts the people within 4 m. A person counts as seen when a point on them at knee, waist or shoulder height is in a depth image with nothing nearer in front. Both aims ran over the same 280 stops and the same people. Six stops were skipped because someone stood where the rover would be.

| | Corners at 30° | **Corners at 70°** |
|---|---|---|
| Times someone was within 4 m, and was seen | 50 of 107 (47 %) | **81 of 107 (76 %)** |
| … ahead (0–30° off the nose) | 16 of 17 | 16 of 17 |
| … front corner (30–75°) | 19 of 26 | **26 of 26** |
| … side (75–105°) | 0 of 25 | **23 of 25** |
| … rear corner (105–150°) | 2 of 24 | 3 of 24 |
| … behind (150–180°) | 13 of 15 | 13 of 15 |
| Directions round the rover in some depth image, within 1.5 m | 58 % | **79 %** |
| … within 4 m | 64 % | **85 %** |
| Never in any depth image, within 4 m | 75–135° on each side | 110–135° on each side |

![people round the rover, seen and missed](images/v6_campus_sim.png)

![what each camera sees at one stop](images/v6_campus_views.jpg)

*At this stop, 80 m along the route, three people stand 2.7 to 3.4 m off the rover's right side. At 30° (top row) the right camera looks past all three. At 70° (bottom row) it has all three in view.*

- **The sides are now watched.** Every person at the front corners and 23 of 25 at the sides were in view. At 30° nobody at the sides was.
- **Nothing was lost ahead.** The one person ahead that neither aim saw stood behind a car just in front of the rover, hidden from every camera.
- **What is left is the two rear-corner wedges,** 110–135° on each side, where the CAD put them (113.5–136.5°). 21 of the 26 misses at 70° were there. Someone coming up from behind on that line is not in view until they reach the side or the rear camera. The rover's top speed is 0.47 m/s, so people walking past from behind do reach them.
- The other misses at 70°: two at the side, 3.5 m and 4.0 m out, and two behind.
- The right camera counted more people than the left (40 against 11) because the crowd stood more on that side of this route, not because of the cameras.

What this simulation is, and is not:
- **It is** the real route through the model built from UH's and the State's data, with the CAD's camera positions and the D435i's fields of view. The rover's own body is not drawn; the CAD ray check shows it blocks none of the four views.
- **It is not a driving run.** Each stop is a frozen moment: people stand still and the rover does not react to them.
- **"Seen" means in view with a clear line,** not detected by a model. Depth noise and holes (dark, shiny or sunlit surfaces), the IR projector and motion blur are not modelled.
- **The crowd is the class-change scenario,** a modelled crowd, not a count of real people.

To run it again (about 15 minutes; `out/` is not committed):

```bash
campus-rover build-explorer --site uh_manoa --out out/explorer --scenario class_change --max-file-mb 64
python hardware/rover_v6/cad/coverage_v6.py --rig 30 > out/rig_30.yaml
campus-rover sim-rig --site uh_manoa --explorer out/explorer --out out/rig_sim \
    --camera out/rig_30.yaml --camera sites/uh_manoa/camera.yaml --spacing 4 --views 8
campus-rover sim-rig --site uh_manoa --explorer out/explorer --out out/rig_sim_stops \
    --camera out/rig_30.yaml --camera sites/uh_manoa/camera.yaml --spacing 4 --stops 20
```

The last line draws what every camera sees at stop 20 (the picture above).

---

## v6.1: four D435i and the 5203 drive (2026-12-15)

**Short version.**
- **The four D435i fit and see out.** Nothing overlaps, the lid still opens to 110°, all four views are 0 % blocked, and each camera slides out of its pod with ordinary tools. With the front camera, depth covers the whole path width from 0.20 m past the bumper; the rear camera covers reversing.
- **The two 5203s (60 rpm) can drive the rover, but slowly.** Up the steepest slope on the site (8.3 %) while pulling away, each motor works at 12 % of stall and 1.3 A. The rear wheels slip on wet concrete long before the motors stall. The top speed is **0.47 m/s**, against the 1.2 m/s the route planner assumes.
- **Printing:** 18 parts, **2.35 kg of PETG and about 168 h** (with the corners at 70°). Most of it is the two rear hood sections (410 g, 30 h each). They can be cut instead of reprinted (build guide, step 2).

### What changed from v6.0

| | v6.0 | v6.1 |
|---|---|---|
| Front centre | T265 in the old stereo-bar opening | a D435i in the same opening, in `end_pod_front`, on the same 4x M4 and back plate |
| Front corners | two D435(i), 30° out | two D435i, now 70° out to the sides (section above) |
| Rear | nothing | a D435i in a new opening in the middle of the rear wall, in `end_pod_rear`, with a printed `hood_rear_back_plate`. The hood's middle rib is notched to make room |
| Rear drive | 2x RobStride RS00 on CAN, through a CANable | 2x goBILDA 5203-2402-0100 (12 V, 60 rpm, 99.5:1) |
| Motor to wheel | RS00 output boss | a printed `motor_mount` on the arm's five M3 holes; the motor's 8 mm REX shaft in a 1311 Thru-Hole Sonic Hub, bolted with 4x M4 x 16 to a 1310 Hyper Hub on the 1/2 in hex shaft, which is 15 mm shorter |
| Motor controller | in the RS00 | RoboClaw 2x15A on the Jetson's UART (pins 8/10), with a 1k/2k divider on its TX line |
| Motor power | 48 V straight to the RS00 | Mean Well DDR-120C-12 on the switched 48 V (W2) through a 5 A fuse, so the E-stop still cuts the drive. A Pololu VClamp clamps at 13.5 V with a 6.8 Ω 50 W brake resistor, below the converter's 14.4 V over-voltage trip, which latches off |
| USB | 3 cameras and the CANable on the four USB-A ports | the four D435i: ports 1 and 2 front and rear, 3 and 4 left and right |

### Do the cameras work?

Checked in CAD (`checks.json`, `assembly_checks.json`):
- **Overlaps:** 0 in 124 pairs. That covers every new part, the four re-cut hood sections and both shortened shafts, against the whole rover.
- **Lid swing to 110°:** 0 hits with all four pods on the lid.
- **Views:** all four 0 % blocked; each sees the ground from 0.56 m out from the body.
- **Fitting:** each camera slides out backward 120 mm, its 1/4-20 screw is reachable from below, and its right-angle USB-C plug fits.
- **Front and rear pods:**
  - Each pushes in from outside and has all four nuts reachable.
  - Their stacks are 11 mm (front) and 8.2 mm (rear), so they take **M4 x 20** (front) and **M4 x 16** (rear).
  - They stand 8 mm out from the hood.
- **USB runs:** front 1.75 m, left 1.65 m, right 1.80 m, rear 1.04 m (at 70°). With ties and bends the right one is tight on a 2 m cable.

Not checked here, and what to watch on the rover:
- **USB bandwidth is fine on paper.** At 848 x 480 and 30 fps, depth plus colour is about 0.4 Gbit/s per camera, 1.6 Gbit/s for four. The kit's four USB-A ports share one USB 3.2 hub.
- **USB power and enumeration are the risk.** All four ports share that hub, and users report cameras dropping out or coming up at USB 2 speed with four on one bus ([NVIDIA forum](https://forums.developer.nvidia.com/t/4-usb-cameras-using-same-usb-bus/288786)).
  - First check: run all four together for half an hour (build guide, section 4).
  - If one drops out, a powered USB 3 hub fed from the 12 V side is the fallback.
- **Rain:** as in 1.4, the D435i is not sealed. The rear camera now has an opening in the rear wall too.

### Do the 5203s work?

`cad/drive_check_v6.py`, results in `drive_check.json`. It treats each motor as a brushed gear motor between goBILDA's no-load and stall points (12 V: 60 rpm at 0.25 A, 133.2 kg·cm at 9.2 A):

| | Each motor | Share of stall | Speed | Current |
|---|---|---|---|---|
| Flat | 0.28 N·m | 2 % | 0.47 m/s | 0.44 A |
| Up 8.3 % | 1.05 N·m | 8 % | 0.44 m/s | 0.97 A |
| Pulling away up 8.3 % | 1.53 N·m | 12 % | – | 1.3 A |
| 6 mm lip | 2.0 N·m | 15 % | – | 1.6 A |
| 13 mm lip | 2.87 N·m | 22 % | – | 2.2 A |

- **Torque: yes.** At the RoboClaw's 4.5 A limit the two push 163 N. The rear wheels slip at 81 N dry and 53 N wet, so traction runs out before the motors do. The steepest slope before slipping is 30 % dry and 18.5 % wet; the site's limit is 8.3 %.
- **Speed: no.** The 0.47 m/s top speed is under half the planner's `speed_mps` (1.2 in `sites/uh_manoa/site.yaml`).
  - Either set `speed_mps` to about 0.45 so planned times are honest, or change the gearbox.
  - The fastest 5203 that still does every case inside 4.5 A is the **5203-2402-0051** (117 rpm): 0.90 m/s flat, 0.79 m/s up 8.3 %, 2.9 A on a 6 mm lip.
  - The 223 and 312 rpm ratios reach 1.2 m/s but need 5 and 8 A on a 6 mm lip.
- **Lips are a traction limit, not a motor limit.**
  - A 6 mm lip needs a friction coefficient of 0.42: it grips dry, not wet.
  - A 13 mm square lip needs 0.67, more than the 0.60 assumed even dry. Take those slowly and square on.
- **Supply:** both motors at the limit draw 9 A, inside the converter's 10 A.
- **Encoders:** 2786 counts per wheel turn, 0.17 mm of travel per count.
- **In CAD:**
  - The motors, mounts, hubs and screws swing with the arms through the whole −4 to +20 mm travel with 0 hits. The lowest point is 41 mm above the ground.
  - Coupling: 8 mm of REX shaft in the Sonic Hub, 19 mm of hex in the Hyper Hub.
  - The five M3 screws and the hub clamps can be reached with a key.

### Smaller points

- **v5.1's drawing has the left shaft turned 15° from its bearings.** Its hex corners cross the bearings' hex bores (72 mm³ each). On the rover the bearing races turn to meet the shaft, so this is reported on its own in `checks.json` (`v5_1_drawing`), not counted as a hit. The Hyper Hub is drawn turned to match each shaft.
- **The rear hood sections change.** If yours are printed, cut the rear opening using the printed back plate as the template rather than reprinting 820 g.
- **The RoboClaw sits on the 12 V side only.** Never connect it to the 48 V bus. Set the current limit (4.5 A), serial timeout (0.2 s) and baud in Motion Studio before the first drive.

### What is still assumed

The rover's mass (25 kg, 55 % on the rear wheels), rolling resistance and friction for the drive check; each D435i's power (about 3.5 W); the RoboClaw and VClamp hole places and the converter's terminals; which way the 5203 face plate's flats point. All are listed in the build guide, section 5. The drive check's mass and friction should be measured before the speed or the lip limits are relied on.

---

## v6.0 review (2026-12-13)

Reviewed against the v6.0 model. Numbers marked "as built now" are from after the real parts were drawn in (section 0).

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

### 1.1 The corner cameras missed the path straight ahead (design, done: 30°; since turned to 70°, see the top section)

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

v6.1 now puts the four cameras on a powered hub with one 5 Gbit/s link (see the top section). What follows is the v6.0 review, with the Orin Nano's own ports.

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
