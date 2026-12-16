# Campus Rover v4.4

Same body, cargo bin, charger, cameras, compute and phone as v4.2. v4.4 changes how it drives and steers: the two hoverboard hub motors now drive the back wheels, and the front wheels steer like a car, each turned by one of your MKS HBL380 servos. No more tank-style skid steering, which scrubs the tires sideways in every turn and burns energy doing it.

## What changed in v4.4

- **Rear-wheel drive.** The two hub motors ride on the same printed swing arms and RC coil-overs as before, turned around so they sit at the back (the v4.3 rear corner). Two ZS-X11H drivers on small plates by the rear glands.
- **Car steering.** Light 6 x 2 in solid rubber front wheels on printed steering knuckles. Each knuckle turns on a vertical kingpin (two M8 screws through 608 bearings) in a printed C-hub, and each wheel has its own HBL380 servo driving it through a short pushrod. The Pico does the Ackermann math, so in a turn the inside wheel steers more and the inside rear wheel slows down to match.
- **Rocking front axle.** Both C-hubs bolt to one 2020 beam that pivots on a 12 mm steel rod under the frame (two 6001 bearings), stopping at about 3.8 deg each way on rubber bumpers. The front isn't sprung, but it doesn't need to be: with the rear sprung and the front rocking, all four wheels stay down.
- **Tightest turn:** 0.76 m at the rear axle (inside wheel 42 deg, outside 23 deg), about 2.4 m wall to wall for the whole rover. So it turns around in one go on a 2.5 m path.
- **Servo power:** each servo has its own 7.5 V 5 A regulator (Pololu D36V50F7) behind a 5 A fuse, on a plate at the front of the bay. Signals from Pico GP8 and GP9 through a 74AHCT125.
- **Removed:** the two front hub motors, their drivers, arms, shocks and fenders. The front shock towers stay as deck-beam supports.
- Weight 15.8 kg empty (35 lb), 86 prints, about 2.8 kg PLA.

## Steering

**Geometry.** Kingpins 532 mm apart (y = 266 mm each side), wheel centres 50 mm further out (632 mm track, 683 mm over the tires, 714 mm over the stub axle bolt heads, so it still fits a 32 in door). Wheelbase 440 mm. The kingpin is vertical with no caster trail, so the wheel doesn't try to self-centre; the servo holds it. Front width grew 58 mm over v4.2 to make room for the wheel to swing inside the body corner.

**Linkage.** Servo hangs upside down in the C-hub cradle, 62 mm inboard of the kingpin. Horn and knuckle arm are both 30 mm and point forward, so with the 62 mm pushrod they make a parallelogram: the wheel turns exactly as far as the servo does. Two posts on the C-hub stop the horn at the end of travel so the servo gears never take the stop.

**Limits:** left wheel +43 / -26.5 deg at the horn stops (right is the mirror). Firmware limits 1 deg inside that. At full lock with the axle rocked over, the inside tire passes 3.3 mm from the body (checked in `check4.py`).

**Servo loads** (`check4.py`, then the physics sim):

| | Empty | 10 kg in the bin |
| --- | --- | --- |
| Front wheel load | 34 N | 58 N |
| Steering while parked | 0.66 N m, 17% of the servo | 1.14 N m, 30% |
| Steering while rolling | 0.17 N m | 0.30 N m |
| 35 mm curb, square-on (sim) | 1.5 N m | 2.2 N m |
| 35 mm curb at 45 deg (sim) | hits the 3.8 N m limit for 0.06 s, 3 to 5 deg nudge | hits it for about 0.5 s, wheel kicked about 20 deg |

The HBL380 does 39 kg cm (3.8 N m) at 7.4 V. Normal driving uses well under half. What can overpower it is a curb hit at an angle: the curb pushes the tire back, and with the wheel 50 mm outboard of the kingpin that twists the knuckle. Square-on, both wheels hit together and each servo holds easily. The horn stops mean a big kick can't drive the tire into the body.

**Servo horns:** X8 servos don't take standard 25T arms; get the MKS X8 horn set. Measure the ball hole's distance from the spline and set `ARM_R` to match before printing the knuckles.

## Rear suspension

**Parts per side:** printed swing arm with two 608ZZ bearings in the pivot boss; printed pivot bracket under the back of the long rail (2 x M5x14 into T-nuts); M8x50 pivot bolt, nut captive in the outer cheek; hub motor axle clamped under the caps (4 x M6x35); 1/8 buggy rear oil shock from the arm's clevis (M3x20 self-tapping) to the printed tower (M3x25 self-tapping), passing up through a floor slot.

**Travel:** about 20 mm up and 4 mm down at the wheel inside the shock's stroke. The arm never reaches the frame (checked).

**Springs and setup:**
- Springs about 1.25 N/mm (softer than v4.2's, because the steered front now carries 44% of the weight).
- Empty, each rear wheel carries about 44 N and puts about 16 N into its spring. Set the collar so the shock sits about 130 mm eye to eye on the ground: about 2.5 mm of preload.
- With 10 kg high in the bin: 68 N per rear wheel and 33 N in the spring. Add about 14 mm of preload for regular heavy loads.
- Damping about 2.5x stock (1000 cSt oil instead of 400), O-ring bump stops, as before.
- Shock to buy: 140 mm eye to eye, 40 mm stroke, 3 mm eye holes, under 26 mm across. Different length: change `SHK_LEN` / `SHK_STROKE` and rerun the checks.

## Cargo bin

- One 4 mm Coroplast deck and two wall pieces, 4 printed corner clips, lifts straight out. About 43 L, 10 kg max. Keep heavy stuff low.

**Tip angles** (front edge between the front tires, back edge between the rear tires):

| | Forward | Back | Sideways |
| --- | --- | --- | --- |
| Empty | 56 deg | 48 deg | 60 deg |
| 10 kg high in the bin | 43 deg | 38 deg | 48 deg |

Because the front axle rocks, the body can lean onto its rubber stops in a hard turn before the full four-wheel footprint takes over: above about 0.7 g sideways empty, 0.44 g with 10 kg high in the bin. The planner caps side acceleration far below that.

## Charging

Unchanged from v4.2: plug any PC power cord into the C14 inlet on the back; inside, a 1 ft C14 to 5-15R adapter feeds the donor charger's own plug, which charges the battery side of the XT90. The cord switch on GP13 keeps the brakes on while plugged in. About 2.5 to 3 h from empty with the 2 A charger. Charge where you can see it, not overnight unattended.

## Battery and runtime

Same 36 V 4.4 Ah (158 Wh) pack as v4.2. Driving energy in the new sim is about the same as v4.2 on straights and much lower in turns: about 11 W average on the 54 m campus loop at 1.2 m/s empty, 18 W with 10 kg. The servos add under 1 W (0.3 W each idle plus holding). So the runtime estimate stands: about **3.5 to 4.5 h empty and 2.7 to 3.2 h loaded**, set mostly by the Pi, phone and cameras (15 to 25 W).

## Checks

`check4.py`:
- 0 interferences between 195 parts.
- Hood swings 10 to 110 deg with 0 hits.
- Steering sweep: both front wheels from full lock one way to full lock the other, each at axle roll -3.5, 0 and +3.5 deg, against every part of the frame and body and against each other: 0 hits. Closest tire approach 3.3 mm.
- Roll stops meet the rails at 3.8 deg.
- Rear suspension sweep: 0 hits; the shock stays in its stroke from -4 to +20 mm.
- Every print fits 218 x 218 x 210 mm and is one solid.
- Mass 15.8 kg, CG 170 mm up and 28 mm behind centre.

`build4.py` (virtual build): 11 steps, 269 bolts, 0 problems (grip measured through the stack, stock length picked, hex key and nut driver access checked with only the parts installed so far).

| Qty | Bolt |
| --- | --- |
| 8 | M3x10 self-tapping (servos) |
| 6 | M3x16 |
| 4 | M3x20 |
| 2 | M3x20 self-tapping |
| 2 | M3x25 self-tapping |
| 4 | M4x12 self-tapping |
| 150 | M4x16 |
| 13 | M4x20 |
| 4 | M5x10 into T-nuts (C-hubs, + washer) |
| 16 | M5x12 into T-nuts |
| 22 | M5x14 into T-nuts |
| 16 | M5x16 into T-nuts |
| 4 | M5x20 into T-nuts (rod supports) |
| 2 | M5x25 into T-nuts (pivot hub, + washer) |
| 8 | M6x35 |
| 4 | M8x20 (kingpins) |
| 2 | M8x50 |
| 2 | 1/2-13 x 4-1/4 in hex bolt (front stub axles) |

## Simulation: car steering vs skid steering (sim/rover44.py)

A MuJoCo model of v4.4 built from the CAD export (`out/parts.json`): sprung rear arms with the hub-motor and driver model from the v4.2 sim, a front axle that rocks on its rod with the rubber stops, and two knuckles each turned by a modelled HBL380 (stiff position loop, 3.8 N m limit, about 500 deg/s, motor inertia). The controller is what the Pi and Pico will run: pure pursuit from the rear axle, Ackermann wheel angles, and the electronic differential on the rear wheels. For comparison, the same file builds the v4.3 four-wheel skid-steer rover from the same parts, with a gyro yaw-rate loop and one speed loop per side.

82 runs, empty and with 10 kg, over 21 courses (`sim/scen44.py`), plus 18 extra runs on the weak spots (`sim/extra44.py`):

| Course (empty) | Car steering | Skid steering | Car uses |
| --- | --- | --- | --- |
| Straight, 10 m at 1.2 m/s | 24 mWh | 24 mWh | the same |
| U-turn in one go, 0.8 m radius | 28 mWh | 171 mWh | 6x less |
| Skid steer spinning on the spot instead | | 275 mWh, 20 A peaks | 10x less |
| Campus loop, 54 m with four 1.2 m corners | 3.0 Wh/km | 15.9 Wh/km | 5x less |
| Same loop on lumpy grass | 7.5 Wh/km | 12.5 Wh/km | 40% less |
| Slalom | 50 mWh | 498 mWh, and it can't hold the line | 10x less |
| Heaved sidewalk / tree roots / swale | 88 / 59 / 35 mWh | 114 / 138 / 73 mWh | 25 to 57% less |
| 15% and 25% ramps with hill starts | 74 / 113 mWh | 75 / 117 mWh | the same |

What it found:
- **It works.** Sidewalk heaves, tree roots, a swale, cross-slopes, lawn, curb cuts, 35 mm curbs, 15% and 25% ramps with hill starts, a one-sided 50 mm bump, the U-turn and the campus loop: all passed empty and with 10 kg, no tip-overs, steering error under 1 deg in normal driving.
- **Turning is where skid steering wasted energy.** In a corner the four tires of a skid-steer rover slide sideways the whole way round; the car's wheels roll. Straight-line energy is the same.
- **Turn radius:** the U-turn on a 0.8 m radius swept 2.38 m wall to wall. Skid steering can spin in place (0.95 m), so that's the one thing it does better.
- **Weak spot 1, square curbs.** The front wheels aren't driven, so the rear motors have to shove them up a step. 35 mm square-on works at any speed. 50 mm square-on only went up at 1.3 m/s, and at 45 deg only when empty. Use curb cuts for anything over 35 mm.
- **Weak spot 2, angled curbs with cargo.** Hitting a 35 mm curb at 45 deg with 10 kg aboard overpowers the servo for about half a second and kicks that wheel about 20 deg (the horn stops keep it off the body, and it recovers). Square-on, the same curb only needs 2.2 N m. So take curbs square-on.
- **Weak spot 3, deep holes.** 25 and 40 mm potholes are fine. A 60 mm pothole trapped the front wheel when empty (the C-hub's lowest point, 40 mm off the ground, catches the far edge). Treat holes deeper than about 50 mm as walls.
- **Weak spot 4, steep downhills with cargo.** Only the back wheels brake. Going down a 25% ramp with 10 kg high in the bin, braking at 1 m/s² made the rear wheels hop and it slid about 1 m past its stop. Braking at 0.4 m/s² cut that to 17 cm. Empty, and on 15% ramps either way, it stops within about a centimetre. Planner rule: on downhills steeper than about 15%, keep to 0.5 m/s and brake gently.
- **Servo:** see Steering above.

Run it: `cd sim; python3 scen44.py` (about 15 minutes on 2 cores), `python3 extra44.py`. Results land in `sim/results44/`.

## Phone and Pi: who does what

| Pi 5 | Phone (Dimensity 1050, NPU) |
| --- | --- |
| Captures all 4 webcams (MJPEG 640 x 480) | Place recognition: which stored path am I on |
| Stereo depth from the front pair | Path / sidewalk segmentation |
| Safety: stop for anything in front, bumper, heartbeat to the Pico | Person and bike detection |
| Wheel odometry, IMU, GPS, route planning | Sends results back as small JSON messages |
| Sends JPEG frames to the phone | |

- **Link:** USB tethering through the hub (now a 50 cm cable since the phone moved down). In the phone's Developer options set "Default USB configuration" to "USB tethering".
- **Rule:** anything that keeps the rover safe stays on the Pi. If the phone overheats, crashes or unplugs, the rover slows down and keeps going on stereo, odometry and GPS.
- **Run the models with TensorFlow Lite (LiteRT)** using the NNAPI or GPU delegate. Try both and keep the faster one.

## Files

| File | What |
| --- | --- |
| `rover_v4.py` | Parametric model. `python3 rover_v4.py` rebuilds everything. Steering is under "front: car-style steering" (`KP_Y`, `ARM_R`, `STEER_LIM`, `FW_HUB`, `ROLL_MAX`) |
| `check4.py` | Interference, hood swing, steering sweep at full lock x axle roll, rear suspension sweep, bed fit, mass, tip angles, servo loads |
| `build4.py` | Virtual build: bolt lengths and tool access, step by step. Writes `out/build_steps.json` |
| `steer/geom.py` | The steering layout study: tire sweep clearance and Ackermann for 6, 7 and 8 in wheels |
| `render4.py`, `render_steps.py` | Renders and the 11 build step images (run under `xvfb-run`). `render4.py lock` shows full lock |
| `cutplan.py` | Sheet cut plan |
| `sim/rover44.py`, `sim/scen44.py`, `sim/extra44.py` | v4.4 physics model, the car vs skid-steer matrix, and the curb and pothole runs |
| `sim/` (rest) | The v4.2 simulation it builds on |
| `out/rover_v4.step` | Full assembly |
| `out/print/*.stl` | Every printed part, already in print orientation. `_x12` etc. is how many to print |
| `out/stl/*.stl` | Every part in place |
| `out/sheet_cut_plan.pdf` | The sheet cut plan (unchanged from v4.2) |
| `out/renders/steps/*.png` | One image per build step, new parts in color |

## Build order

1. **Frame.** Print the saw guide and cut the 2020, plus the 472 mm front axle beam from the extra 500 mm piece.
2. **Rear suspension, front steering axle, bumper.** Rear: gauge set first, pivot brackets before the arms, 608s, M8 pivots, clamp the hub motors. Front, on the bench: pivot hub on the beam, C-hubs on the ends, kingpins and knuckles, wheels, servos (centre them at 1520 us before the horns go on), pushrods, rubber stops. Then the rod supports under the cross rails and slide the rod through collar, support, collar, hub, collar, support, collar.
3. **Floor sheet.** Hub motor cables up through the rear glands, servo leads through the front ones, slack loops underneath.
4. **Tub corners, clips, shock towers.** All four towers; shocks only at the back.
5. **Bay plates and supports.** Compute plate, servo power plate (front), two driver plates (rear), battery cradle, phone tray, deck posts, rear bridge.
6. **Tub band.** As before, rear fenders only.
7. **Electronics.** Wire per the wiring page, including the servo power plate and the 74AHCT125.
8. **Cargo deck, charger, bin.**
9. **Hood shell, upside down on a table.**
10. **Hood fit-out.**
11. **Hinge and close.**

Cutting the sheet: box cutter and metal straightedge, two light passes. To fold, score one skin only and fold away from the cut. The bands need the flutes running across their length so they can bend round the corners. Drill every M4 hole on assembly through the sheet and the printed part together, with fender washers on the sheet side.

## Webcams

- **MJPEG at 640 x 480, 30 fps.** Stereo pair on the two blue ports (separate controllers), left cam on a black port, right cam and phone through the hub on the other black port.
- **Lock exposure and white balance** on all four with `v4l2-ctl` so left and right match.
- **The stereo pair isn't hardware synced.** Keep frame pairs within about 10 ms and trust stereo depth mostly when moving slowly or straight.
- **Calibrate once the bar is bolted in** (OpenCV `stereoCalibrate`). Print the bar in PETG if you can.
- **The suspension moves the cameras a little.** They're on the body, which pitches a degree or so over bumps and when braking. Use the IMU to tag frames with pitch, and don't trust the ground plane from a single frame.

## GPS and the ESP32 tracker

- **The rover's GPS is the BN-220** on `/dev/ttyAMA2`. A few meters of error, worse next to buildings. It's the sanity check.
- **The ESP32 does not give the rover its location.** With macless-haystack it sends Bluetooth beacons that passing iPhones report to Find My. That's for finding the rover if it gets lost, stuck or taken. It needs an ESP32-WROOM or WROVER (not an S2) and an Apple ID to fetch the reports.
- Only put a tracker on your own stuff.

## Navigation

Teach and repeat plus place recognition:

1. **Map skeleton from OpenStreetMap.** UH Manoa footpaths as a graph.
2. **Teach runs.** Drive each segment once or twice with the gamepad and log the cameras, odometry, IMU and GPS.
3. **Place recognition** (on the phone). Match what the cameras see now against stored keyframes to know which path it's on and how far along.
4. **Follow the path** with wheel odometry and the IMU between matches. Stereo on the Pi handles "stop or slow for whatever is in front".
5. **Plan routes** as shortest paths on the OSM graph.
6. **GPS check.** If vision and GPS disagree by more than about 25 m for a while, stop and re-localize.
