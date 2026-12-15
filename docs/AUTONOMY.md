# The rover's onboard software

What runs on the rover: seeing people and things, choosing the route that arrives on time
most reliably, steering around what is in the way, and the limits no plan may break. Code in
`src/campus_rover/rover/` and `src/campus_rover/reliability.py`, tests in
`tests/test_rover_*.py` and `tests/test_reliability.py`, all offline.

Decisions behind it (owner, 2026-12-13):

| Question | Answer |
|---|---|
| Compute | Jetson Orin Nano for cameras, detection and planning; the Pi 5 keeps the motors, servos, e-stop, bumpers and a watchdog |
| Camera | Four Intel RealSense D435i, facing front, back, left and right; no T265 (owner, 2026-12-15). It must stay easy to change (see [Changing the camera](#changing-the-camera)) |
| Detector licence | Apache-2.0 / MIT / BSD only (so no Ultralytics YOLO, which is AGPL-3.0) |
| "Best path" | Reliable arrival: on time 9 runs in 10, not just fastest on average |
| Position | Wheel odometry and the Pi's BNO085 gyro, held to the map by a GNSS receiver (u-blox M10 class) |
| Training | On the owner's own RTX GPU |

Nothing here has run on the rover yet; the whole loop has run in a simple simulator
(section 7). Numbers marked *estimate* are to be measured on the
Jetson (see [Measuring on the Jetson](#measuring-on-the-jetson)).

---

## 1. Who does what

```mermaid
flowchart LR
  subgraph Jetson["Jetson Orin Nano (JetPack 6)"]
    CAM["4 x D435i: colour + aligned depth"] --> RECT["rectify to the 640x360 view<br/>perception.RigPerception"]
    RECT --> DET["detector, TensorRT FP16, batched<br/>detect.py"]
    CAM --> DEPTH["depth to ground points<br/>perception.RigPerception"]
    DET --> TRK["tracker per camera + ground positions<br/>track.py"]
    DEPTH --> GRID["local grid<br/>local_plan.LocalGrid"]
    ODO["wheel odometry + gyro, GNSS<br/>localize.py"] --> LP
    TRK --> LP["arc planner<br/>local_plan.choose"]
    GRID --> LP
    ROUTE["reliable route<br/>reliability.py"] --> LP
    TRK --> CNT["crowd counts<br/>reliability.PassCounter"] --> ROUTE
    LP --> SAFE["safety.supervise"]
  end
  subgraph Pi["Raspberry Pi 5"]
    WD["link.Watchdog"] --> MOT["RobStride (CAN) + servos (PCA9685)"]
    ESTOP["e-stop, bumpers, BNO085 IMU"] --> WD
  end
  SAFE -- "UDP over Ethernet, 20-50 Hz" --> WD
  WD -- "status: wheel speed, yaw rate, battery, e-stop" --> ODO
```

Three independent layers stop the rover: the Jetson's safety supervisor, the Pi's watchdog
(no good command for 0.25 s: stop), and the RobStrides' own CAN timeout (0.2 s, BUILD_GUIDE).
A crashed Jetson or a pulled cable therefore stops the rover without any software deciding to.

## 2. The hardware limits that shaped it

**Jetson Orin Nano 8 GB (Super firmware).**
- 1024-core Ampere GPU, 6 Arm Cortex-A78AE cores, 8 GB memory shared by CPU and GPU.
- 7, 15 or 25 W modes.
- No hardware video encoder (NVENC), so do not stream video from the rover; software encoding costs CPU cores the planner needs. Log detections and counts, not video.
- No DLA, so everything neural runs on the one GPU. That is why there is one detector model and not several.
- JetPack 6 is Ubuntu 22.04.
- The barrel jack takes 9-20 V and USB-C is not a power input. It gets its own regulator from the 48 V pack, 12 V from a Pololu D42V110F12 (60 V input, 9 A), fused, on the same e-stop-independent rail as the Pi (`hardware/rover_v5/BUILD_GUIDE.md`, section 4).

**Four Intel RealSense D435i** (front, back, left, right). From
[Intel's specifications](https://www.intel.com/content/www/us/en/products/sku/190004/intel-realsense-depth-camera-d435i/specifications.html)
and [store page](https://store.intelrealsense.com/buy-intel-realsense-depth-camera-d435i.html):
- **Colour:** 69°×42° (±3° from unit to unit), rolling shutter, up to 1920×1080.
- **Depth:** from an infrared stereo pair with a projector, computed on the camera's own chip, 87°×58°, global shutter. Nothing closer than about 28 cm; Intel gives 0.3-3 m as the ideal range.
- **IMU:** a BMI055. Not used: the Pi's BNO085 gives the yaw rate (section 8).
- **No pose tracking.** That was the T265's job, and it is why the position now comes from wheel odometry (section 8).
- What follows from that:
  - **Colour again.** The detectors see what they were trained on, and a red stop sign or a yellow curb counts.
  - **The Jetson computes no stereo.** librealsense re-projects each depth image into its colour camera's pixels (`rs.align`). Built with CUDA, that runs on the GPU.
  - **Depth error** grows with distance squared. With the 0.08 px subpixel figure Intel quotes as typical and the 50 mm baseline: about 3 cm at 3 m and 13 cm at 6 m, worse in direct sun. `LocalGrid.mark_points` ignores points past 4 m; people are placed from depth to 6 m (`depth_range_m` in the profile) and from the ground contact of their box beyond that. At 1.2 m/s the stopping distance is 2.1 m (section 6), inside the depth's range.
  - **Four cameras, one GPU.** Each streams colour and depth at 848×480 and 15 fps (RGB8 and Z16): about 30 MB/s each, 120 MB/s for the four. The front camera is detected every cycle and the side and back cameras every third cycle, staggered, so each cycle sends two images to the detector in one batch (section 4).
  - **Corners.** Four 64° views leave about 26° unseen at each corner (the depth, at 87°, leaves about 3°). Someone passing a corner keeps their id from one camera to the next, and people stay remembered for 2.5 s (section 7).
- **On the Jetson.** Build librealsense from source with CUDA and the RSUSB backend (no kernel patches), with the Python bindings:

  ```bash
  cmake .. -DBUILD_WITH_CUDA=ON -DFORCE_RSUSB_BACKEND=ON -DBUILD_PYTHON_BINDINGS=ON -DCMAKE_BUILD_TYPE=Release
  ```

  Then `rs-enumerate-devices -s` lists the four serial numbers for `camera.yaml`, and `lsusb -t` should show each camera at 5000M (USB 3). A camera that comes up on USB 2 cannot carry colour and depth at this size. `campus-rover check-cameras --site uh_manoa` streams all four together and counts lost frames. None of this has been tried on this rover yet. The dev kit's four USB-A ports share one internal hub; the BUILD_GUIDE's wiring (section 4) says what to move if frames are lost.
- **Power.** The cameras take their power from USB, from the Jetson. Measure the Jetson's draw with all four streaming before sizing the 19 V regulator (above).

**Rover v5** (`rover_usd.RoverSpec`, `hardware/rover_v5/BUILD_GUIDE.md`).
- Car-like steering: wheelbase 0.44 m, kingpins 0.532 m apart.
- Steering stops 43° inner / 26.5° outer. The inner stop binds first, so the tightest turn is **0.74 m** radius at the rear axle and the bicycle-model steering limit is 30.8° (`Vehicle.from_spec`).
- Cruise 1.2 m/s; brake gently at 0.5 m/s².
- No reversing in this version.

## 3. Changing the camera

Everything downstream sees one fixed **virtual view**: a 640×360 pinhole with a 64° horizontal
field of view (`sites/<site>/camera.yaml`: `hfov_deg`, `width`, `height`), which fits inside the
D435i's 69°×42° colour camera. Each camera's lens is remapped into it (`cameras.Rectifier`).
Models, labels, the dataset and the planner never see the lens, so changing the camera changes
one line:

```yaml
# sites/uh_manoa/camera.yaml
profile: d435i         # or t265, d435_color, usb_webcam, or a new entry in rover/cameras.py PROFILES
lens:                  # optional: this unit's own colour calibration, from `rs-enumerate-devices -c`
  fx: 609.0
  fy: 609.0
  cx: 424.0
  cy: 240.0
cameras:               # the rig: one entry per camera; what an entry leaves out comes from above
  - {name: front, serial: "123456789012", mount_x_m: 0.565, mount_y_m: 0.0, yaw_deg: 0.0}
  - {name: back, serial: "...", mount_x_m: -0.125, mount_y_m: 0.0, yaw_deg: 180.0}
  - {name: left, serial: "...", mount_x_m: 0.22, mount_y_m: 0.245, yaw_deg: 90.0}
  - {name: right, serial: "...", mount_x_m: 0.22, mount_y_m: -0.245, yaw_deg: -90.0}
```

- The profiles carry typical numbers. Put your own unit's numbers under `lens:`; the profile is then marked as measured, not nominal.
- `camera.yaml` refuses a view wider than the lens can fill (`CameraSpec.check`), so a narrow webcam cannot silently be asked for a wide view. The four cameras share one view and one lens profile.
- **The rig** (`CameraSpec.rig`). Each entry has a `name`, the unit's `serial` (as text: it is how the rover tells the four apart), and its mount: `mount_x_m`, `mount_y_m` (rover frame, from the middle of the rear axle, x forward, y left), `height_m`, `yaw_deg` (+ to the left), `tilt_deg` (+ up). What an entry leaves out comes from the same fields at the top of the file. The first entry is the one detected every cycle. Leave `cameras:` out for a single camera.
- **The dataset follows the rig.** `build-dataset` takes frames from each camera in turn, from that camera's own place and heading, and records which camera in each row.
- A new camera is one `CameraProfile` in `PROFILES`, with:
  - its lens model (`pinhole` or `kb4` fisheye),
  - its size,
  - whether it is mono,
  - whether it gives depth, and the range to use it over (`depth_range_m`),
  - its source.
- The mounts and the tilt are **placeholders** (`placeholder: true`), as are the serial numbers. Measure them on the rover: ground positions of people depend on height and tilt directly, and a model trained on frames from the wrong place expects cameras that are not there.

## 4. Seeing people and things

**Models** (`rover/models.py`, fetched with `campus-rover fetch-models`).
- Each file is pinned to a Hugging Face revision and a SHA-256, and only Apache/MIT/BSD licences are accepted (`ALLOWED_LICENCES`).
- Weights go to `cache/models/` (or `$CAMPUS_ROVER_MODELS`) and are never committed.

| Key | Model | Licence | ONNX size | Input | Role |
|---|---|---|---|---|---|
| `dfine_s` | D-FINE-S (COCO) | Apache-2.0 | 41.5 MB | 640×640 | **the detector** |
| `rfdetr_nano` | RF-DETR Nano (COCO) | Apache-2.0 | 108 MB | 384×384 | alternative detector, to compare on the Jetson |
| `dfine_x` | D-FINE-X (COCO) | Apache-2.0 | 251 MB | 640×640 | not for the rover: the teacher that pre-labels boxes on the PC (`prelabel`) |
| `depth_anything_v2_small` | Depth Anything V2 Small | Apache-2.0 | 99 MB | 518×518 | optional monocular depth past the cameras' depth range; only the Small model is Apache (Base/Large are non-commercial) |

The sizes are FP32 ONNX. As a TensorRT FP16 engine, D-FINE-S (about 10 M parameters) is about
20 MB. Ultralytics' YOLO models are AGPL-3.0 and so ruled out.

A detector fine-tuned on the rover's own five classes (`docs/TRAINING.md`, step 4) is added with
`campus-rover register-model`. It goes in the same folder, listed in `local.json` with its
checksum, class list and the pinned model it came from, whose licence must be on the list.
`drive --model <key>` then loads it like the others. `detect.py` reads three ONNX layouts by
their output names: Hugging Face's, RF-DETR's own export and D-FINE's deploy export.

D-FINE-N (smaller) was tried and **rejected**: the published ONNX export scored people at most
0.36 on a clear photo, so it looks broken.

**Cactus Mirage: looked at, not used as the detector** (December 2026). This is the 22 MB
vision model.
- **What it is.** [Cactus Compute, November 2026](https://cactuscompute.com/blog/mirage), Apache-2.0 (weights and engine).
  - 51.3 M parameters, 21.6 MB at 2 bits (`mirage.cact` in `Cactus-Compute/mirage` on Hugging Face).
  - One pass describes the scene and gives objects with boxes and masks. A small language model names the objects, so there is no fixed class list. It also reads text (Latin script) and picks answers from a list you give it.
  - Cactus's own figures: 74 ms on a Galaxy S26's NPU, 107 ms on its CPU. No COCO accuracy is published.
- **Why not the detector:**
  - On the Jetson it runs on the CPU only. The engine is built for linux-arm64 with no CUDA or TensorRT version, so it leaves the GPU unused and competes with the planner for the 6 cores.
  - Its answer is written token by token, so the time per image varies from frame to frame.
  - It found fewer people in the test below.
  - The post does not say how to train it on `build-dataset` frames.
- **Where it could help later.** A slow second opinion that does not touch the GPU, logged for a person and never used to steer or to decide that a way is clear. For example, reading a "SIDEWALK CLOSED" sign, or answering why a walkway is blocked after the autopilot has waited there.

Tested on this container's 4 x86 cores with `pip install cactus-compute` (objects only)
against D-FINE-S on ONNX Runtime CPU. Both at a 0.4 threshold, people checked by eye on crops:

| Photo (people in it) | D-FINE-S | Mirage | D-FINE-S time | Mirage time |
|---|---|---|---|---|
| Street crossing: 3 cyclists, 2 walking, 2 in cars (7) | 7, plus 1 duplicate box | 2 (one walker named "cyclist") | 0.12 s | 1.3-1.7 s |
| Airport apron: a worker, a bus driver (2) | 2 | 2, plus the letter "A" on a bus sign | 0.13-0.15 s | 1.3-1.5 s |
| Parked cars, no people (0) | 0 | 0 | 0.14-0.16 s | 0.9-1.4 s |
| Harbour skyline, no people (0) | 1 (a buoy, 0.43) | 0 | 0.15-0.19 s | 1.4-1.6 s |

Below 0.4, Mirage also named the letters "N" and "S" and a dark patch inside the bus as people.
Four photos (Hugging Face's `Xenova/transformers.js-docs` test images, not campus) are a smoke
test, not an evaluation. On the Jetson, D-FINE-S runs on the GPU with TensorRT, so the gap there
is likely wider than on this CPU (`bench-models` measures it there).

**Tested here** (CPU, ONNX Runtime) on a CC0 photo of two students:

| Model | Colour | Grayscale |
|---|---|---|
| D-FINE-S | 0.95 / 0.89 | 0.95 / 0.83 |
| RF-DETR Nano | 0.93 / 0.93 | 0.93 / 0.93 |

Both found both people in both modes. One photo is a smoke test, not an evaluation. Evaluate on frames from the rover's own camera.

**Classes** (`detect.ROVER_CLASSES`). The 80 COCO classes are folded into what the rover acts on:

| Rover class | COCO classes |
|---|---|
| `person` | person |
| `wheeled` | bicycle, motorcycle, skateboard |
| `vehicle` | car, bus, truck |
| `animal` | bird, cat, dog (the campus chickens are "bird") |
| `obstacle` | bench, chair, potted plant, hydrant, bags… |

A bag inside a person's box is that person's, not a separate obstacle.

**Running.** `Detector` uses ONNX Runtime with TensorRT FP16 (engine cached after the first
run), then CUDA, then CPU. On the Jetson, install NVIDIA's `onnxruntime-gpu` wheel for JetPack,
not the PyPI `onnxruntime`.

```bash
campus-rover fetch-models dfine_s rfdetr_nano
campus-rover detect photo.jpg --out out/detect
campus-rover bench-models dfine_s rfdetr_nano
```

**Four cameras** (`perception.RigPerception`, one call per cycle).
- **Which cameras are detected.** The front camera every cycle; back, left and right every third cycle, one of them each cycle. That is two images a cycle, sent to the detector as one batch (`Detector.batch`: one launch on the GPU instead of two; D-FINE-S takes a batch, and on three test photos gave the same boxes as one at a time). `every=` changes the rate per camera.
- **Depth.** Each camera's depth becomes ground points only on the cycles its detector runs, so the boxes that mask moving people, animals and bikes out of it are from the same moment. The points are sampled every 6 pixels, turned into the rover frame through that camera's mount, and kept between 0.3 and 6 m.
- **People's positions.** From the depth just above the bottom of their box (the median of a small window, so the ground behind a leg does not count), through the camera's mount. Where the depth has nothing (too far, too close, sun), the bottom of the box is cast onto flat ground as before (`Mount.rays_to_ground`).
- **One tracker per camera.** A person who walks out of one camera's view and into the next gets a new track there, which takes over the old id when the old camera saw that kind of thing within 1 m of the new place (after its walking velocity) in the last 2 s. Without this, someone walking round the rover would be counted twice and lose their velocity at every corner.

**Tracking** (`track.Tracker`).
- ByteTrack's two-stage association: confident boxes first, then weak boxes rescue tracks that are half hidden. Hungarian assignment on IoU, never across classes.
- A newcomer needs two frames before it counts.
- A track is dropped after 1 s unseen.
- Each person's ground position goes through a constant-velocity Kalman filter (`GroundKalman`) whose measurement noise grows with range (0.1 + 0.03·r² m). This gives a walking velocity that the local planner predicts forward, with a covariance that widens the further ahead it looks.

**Ground and obstacles** (`local_plan.LocalGrid`).
- Depth points from all four cameras mark a cell blocked where they stand more than 10 cm above the lowest ground within 20 cm. That catches a 15 cm curb but not a 1:12 ramp.
- Overhangs above 1.8 m and points past 4 m are ignored.
- Traversability labels (blocked / conditional / traversable, the same classes as `traversal.py`) mark cells blocked or costly (`mark_ground`). They come from a segmentation model trained with `train-seg` (`docs/TRAINING.md`), given to `drive --seg model.onnx`. **No model is trained yet.**
  - It runs on the front camera every other cycle (`RigPerception(segmenter=..., seg_every=2)`).
  - Confident blocked and conditional pixels (`segment.ground_points`) are cast onto flat ground through the camera's mount. A pixel whose depth is well short of where its ray meets flat ground sees something standing, and is left to the depth.
  - The labels only add to the grid, never clear a cell the depth marked.

## 5. Choosing the route that arrives on time

`reliability.py`, `campus-rover reliable`. The route planner (`planner.py`) uses one expected
crowd per walkway and minute. Real crowds scatter around it, and the route that is fastest on
average can be the one that is late one run in five.

**Model** (every number in `Uncertainty`, set under `planner: reliability:` in `site.yaml`):

```
density(edge, t) = (prior(edge, t + shift) + floor) × r_edge × day
speed            = 1.2 m/s / (1 + density / crowd_halfspeed_density)
```

| Term | What it is |
|---|---|
| `prior` | the class-schedule crowd model (`crowd.py`) |
| `shift ~ Normal(0, 2 min)` | the whole class change comes early or late |
| `day ~ LogNormal(mean 1, σ 0.35)` | a busy or quiet day on every walkway at once. Because it is shared, a bad day is bad everywhere, so the trip's 90th percentile is not the sum of the walkways' percentiles |
| `r_edge ~ Gamma(shape 2 + N, rate 2 + M)` | how this walkway runs against the prior |
| `floor` (0.5 / 100 m) | the people no model expects |

`r_edge` is where the rover's own counts come in. Each pass counts N distinct tracked people on
a walkway where the prior expected M, saved per walkway, weekday and 10-minute slot (Gamma-Poisson
conjugate update). With no counts, `r_edge` has mean 1; with eight Mondays of counts, the counts
dominate. `PassCounter` turns tracks into counts and keeps only the number: no images, no ids
(`sites/<site>/cache/crowd_counts.jsonl`, not in git).

**Choosing.**
- Candidate routes:
  - the planner's crowd-aware route,
  - its shortest route,
  - the 6 best loopless paths by expected cost,
  - the 6 best by pessimistic time.
- Every candidate is simulated over the same 400 scenarios (common random numbers, so the comparison is between routes and not between dice rolls).
- The lowest 90th-percentile arrival wins. Options within 10 s of it count as a tie, and the lowest mean wins the tie: a few seconds less on a bad day is not worth a minute more every day.
- A trip through several landmarks chooses leg by leg.
- `--wait N` also tries leaving up to N minutes later and says when waiting for a class change to clear arrives sooner.

**On `demo_campus`** (minutes, mean / 90th percentile):

| Route, time | Reliable choice | Usual choice |
|---|---|---|
| B, Mon 11:10 | upper path 5.5 / 5.6 | food court 6.3 / 8.2 (lunch starts 11:15; a surge that comes early catches the rover) |
| A, Mon 08:50 / 12:05 | same as usual | same as usual |

```bash
campus-rover reliable --site demo_campus --route B --time "Mon 11:10" --wait 10
```

The spreads (`shape`, `day_sigma`, `timing_sd_min`, `floor`) are **assumptions** until counts
from the rover calibrate them; `describe()` prints them under every answer.

## 6. Steering and the limits

**Arc planner** (`local_plan.choose`, about 10 Hz).
- **Candidates.** The rover cannot turn on the spot, so it samples 21 constant-curvature arcs × 4 speeds (0.3-1.2 m/s), each driven 3 s ahead with the acceleration limits.
- **Footprint.** Three discs (radius 0.36 m) cover the body. An arc whose discs touch a blocked cell is discarded.
- **People.**
  - An arc that comes within 0.4 m of a person's predicted position in the next 1.5 s is discarded.
  - Within the comfort distance (1.2 m) it costs.
- **Progress** is measured on a **cost-to-go field**: a shortest-path search over the grid around blocked cells and the space people stand in. It is not a straight line to the goal, because 3 s of arcs cannot see round a wall: with straight-line progress the rover drove up to a wall between it and the goal and stalled (a test caught this).
- **If nothing fits**, it stops and says why ("every arc runs into something", "a person is in the way"). After `give_up_s` (8 s) the route planner should treat the walkway as blocked.
- **Speed.** About 17 ms per decision on this container's CPU; slower on the Jetson's Arm cores (*estimate* 30-50 ms, still inside 100 ms).
- **Weights are untuned.** They should be tuned in Isaac Sim with the `class_change` crowd before the rover drives among people.

**Safety supervisor** (`safety.supervise`, on the Jetson, last thing before the link):

| Check | Effect |
|---|---|
| Stale data | perception older than 0.3 s means stop |
| Cruise | speed capped at 1.2 m/s |
| People | 0.6 m/s within 2.5 m of a person |
| Stopping distance | speed capped so that v·0.3 s + v²/(2·0.5 m/s²) + 0.3 m fits in the clear distance along the chosen arc (2.1 m at 1.2 m/s) |
| Steering | clamped to the stops |
| Direction | no reversing |

**Link** (`link.py`, standard library only, so the Pi needs nothing installed).
- **Packets.** UDP over the Ethernet cable. Commands (speed, steering, flags) go at 20-50 Hz; status (wheel speeds, battery, IMU yaw rate and pitch, e-stop, bumpers) comes back. Each packet carries a sequence number and a CRC-32: corrupt, repeated or out-of-order packets are dropped.
- **Restarts.** A session number lets a restarted Jetson take over once the old session has been quiet for the timeout, and never two senders at once.
- **Watchdog.** `Watchdog` stops on its own 0.25 s after the last good command.
- **Steering geometry.** `ackermann_angles` turns the planner's steering angle into the two servos' angles about one turn centre.

## 7. The main loop

`campus-rover drive` (`rover/drive.py`, `rover/autopilot.py`). One thread on the Jetson runs one
cycle every 0.1 s:

```
status  = all new packets from the Pi -> wheel odometry  # pose at each frame's time
percept = perception(newest frames of the 4 cameras)    # rectify, detect (batched), track, depth
tick    = autopilot.step(percept, now, pi_status, gnss_fix)
send(tick.command)                                  # UDP to the Pi
```

**What happens in one cycle** (`Autopilot.step`):

1. **The Pi's word first.**
   - A bumper ends the run: the rover touched something it did not see, and a person should look before it drives again.
   - The e-stop halts it; 3 s after release it drives on.
   - No status from the Pi for 1 s means stop: without it the e-stop state and the speed are unknown.
2. **Where am I.** The odometry pose through the localizer (section 8). From that comes how far along the route the rover is, and the point 3 m further on to steer for. More than 8 m off the route means the *position* is wrong, not the route: stop and say so.
3. **What is around.**
   - **Grid.** A local grid from this cycle's depth points.
   - **Obstacles.** Obstacles seen in the last 4 s are kept in the odometry's frame, so they stay put while the rover turns away from them and while a side camera waits for its next turn.
   - **People.** They come from the trackers. Their pixels are masked out of the depth points, because they move and would leave trails of blocked cells. People are also remembered for 2.5 s at their last velocity, because the four views leave gaps at the corners and the side cameras are read every third cycle. The simulator showed why when the rover had one 100° camera: without this memory it sped up past people it could no longer see, within 0.1 m of them.
4. **Arc, speed, limits** (section 6). The rover also slows down in time to stop at the end of the route.
5. **Blocked.**
   - No arc fits: wait.
   - Still blocked after 8 s, or 30 s without a metre of progress along the route: close that walkway for this run and plan again from the node behind.
   - No route left, or a sixth new route needed: stop and say why.
6. **Counting.** People standing on the walkway being driven (between its ends, at most 3 m to the side) are counted once each. When the rover leaves the walkway, the number goes to `sites/<site>/cache/crowd_counts.jsonl` for the reliable planner (section 5). Someone seen ahead on the next walkway counts there, not here.

**States** (`Tick.state`, in the run log):

| State | Meaning |
|---|---|
| `starting` | no camera frame or no Pi status yet |
| `driving` | moving; any limits named in the reason |
| `waiting` | blocked: stopped, and for how long |
| `halted` | e-stop, bumper or a silent Pi |
| `lost` | the position is too far from the route |
| `stuck` | no way on; the reason says why and where |
| `arrived` | at the goal |

Every cycle writes one JSON line to `out/runs/` (the default log path): state, reason, speed,
steering, pose, progress, people, clear distance and timings. No images: those are kept only
when `--record` asks for them, for training (`docs/TRAINING.md`), and never in the simulator.

**How to run it:**

```bash
campus-rover drive --site demo_campus --route A --sim --time "Mon 09:20" --obstacle-at 0.3
campus-rover drive --site uh_manoa --route A --dry-run
campus-rover drive --site uh_manoa --route A --gnss /dev/ttyTHS1
```

- **Simulator.** `--sim` runs on simulated time with `rover/sim.py`.
  - The rover is a kinematic bicycle behind the same watchdog the Pi runs.
  - **Cameras.** The four cameras of the site's rig. Obstacles are boxes seen as depth points within 4 m and the depth's 87°; people are seen within 15 m and the colour view's 64°, by whichever camera faces them.
  - **People** walk the route's walkways at the crowd model's density for that time. They wait for the rover rather than walk into it, but do not dodge.
  - **Odometry.** The simulated Pi reports wheel speed and yaw rate with errors: the wheel reads 3 % long, with 0.01 m/s of noise; the gyro has a bias of 0.5° a minute and 0.05°/s of noise. The loop integrates them exactly as on the rover, so the rover's idea of where it is drifts. `--perfect-odometry` turns the errors off.
  - **GNSS.** A fix once a second with 3 m of error in each direction (`SIM_GNSS_STD_M`). `--no-gnss` leaves the odometry to drift alone.
  - It has no slopes, walkway edges or lighting, and the people are found without a detector: it tests the loop, the localizer and the planner's logic, not what the detector finds.
- **Bench run.** `--dry-run` runs the real cameras and planning on the rover and sends nothing to the Pi. With no Pi there is no odometry, so the rover's pose stands still.
- **On the rover.** Plain `drive` adds the Pi link and, with `--gnss`, the receiver.
- **Crowd counts.** Only real drives add counts, never `--sim` or `--dry-run`: the simulator's people are made up.

**Simulated drives on `demo_campus`** (seed noted; route A takes the south path at a class change).
Four cameras, the default odometry errors and GNSS (December 15):

| Route, time, seed | Box on the route | People | Time | Distance | Closest to a person | Collisions | New routes | Position error at the end |
|---|---|---|---|---|---|---|---|---|
| A, Mon 09:20, seed 1 | at 30 % | 34 | 559 s | 651 m | 0.58 m | none | 0 | 1.97 m |
| A, Mon 09:22, seed 7 | at 60 % | 54 | 562 s | 653 m | 0.64 m | none | 0 | 0.81 m |
| B, Mon 12:05, seed 2 | at 50 % | 0 | 329 s | 390 m | - | none | 0 | 0.94 m |

With one 100° camera and perfect odometry (December 14) the same drives took 550, 549 and
326 s over 640, 641 and 385 m, and came within 0.44 and 0.51 m of a person. Driving on its own
estimate of where it is, the rover now covers about 2 % more ground.

Each takes 1.5-2.5 minutes of computing on this container, about 20-25 ms per cycle (90th
percentile 32-38 ms). A cycle on the Jetson also includes the detector, rectifying and the
depth points, so time it there (`ms` in the run log).

## 8. Where the rover is

`rover/localize.py`. With no T265 there is no camera tracking its own pose: the position comes
from the wheels and the gyro, and GNSS keeps it on the map.

- **Wheel odometry** (`WheelOdometry`, on the Jetson, from the Pi's status packets).
  - Each packet carries the mean speed of the two driven wheels and the yaw rate from the Pi's BNO085 (+ to the left). Both are taken as the **averages since the Pi's previous packet**, and the rover is moved along that arc. The Pi must send them that way: wheel speed from the RobStrides' positions over the interval, and the gyro's rate averaged over the interval, not a single reading.
  - Below 0.02 m/s the rover is taken to stand still and the gyro is ignored: it cannot turn on the spot, and a standing gyro only shows its bias.
  - A gap of more than 2 s (the Pi restarted, its clock went back) is not bridged.
  - Camera frames arrive between packets; `pose_at` gives the pose at the frame's time.
- **GNSS.** A u-blox receiver on the Jetson's header UART (`/dev/ttyTHS1`, wiring in the BUILD_GUIDE) sends NMEA; a USB receiver works too (`/dev/ttyACM0`). `parse_gga` checks each sentence and reads the fix, and `pyproj` puts it in the site's coordinates.
  - Error is taken as HDOP × 2 m (assumption).
  - Next to buildings and under monkeypod canopies it is worse than HDOP says.
- **Fusion.** `Localizer` keeps the shift and turn from the odometry's frame to the map as a 3-number Kalman filter.
  - **Start.** It begins where the rover was put down: the route's first node, facing along the first walkway, or `--heading` (compass degrees).
  - **Drift.** Its uncertainty grows as a random walk: 3 m and 2° after 100 m driven, plus 0.5° a minute from the gyro's bias, driving or not. These are assumptions until measured.
  - **Fixes.** Each GNSS fix pulls it back. A fix outside the 99.9 % region is refused, such as a reflection off a building. Five refused in a row mean the filter is the one that is wrong, and it reopens.
- **What it gives** (simulator, `tests/test_rover_rig.py`): over a 60 m route with a turn, a wheel that reads 10 % long and a gyro bias of 3° a minute, odometry alone ended 4.9 m from the goal while believing it had arrived. With a 3 m fix once a second, six runs ended 0.5-1.9 m from where the rover believed it was.
- **Map matching** is not done yet. Snapping to the surveyed walkway network (`walknet.py`) would settle the across-walkway error a few metres of GNSS leave.
- **Visual odometry** from the cameras is not done either. It is the next step if wheel slip on wet grass or ramps turns out larger than the GNSS can correct.

## 9. What is not done yet

- **The Pi side.**
  - The program around `link.Watchdog`: RobStride velocity commands over SocketCAN, PCA9685 servo pulses from `ackermann_angles`, e-stop and bumper inputs, status back, with wheel speed and yaw rate averaged over each interval (section 8).
  - The BUILD_GUIDE has the wiring for the Jetson, the four D435i, the GNSS and the 12 V regulator, but the CAD does not have them yet: brackets for the cameras and a place on the grid for the Jetson.
- **Untried on the hardware.** `D435iRig`, `GnssReader` and `RoverIO` are written against librealsense's and pyserial's interfaces but have not run on the hardware. Four cameras on the Jetson's USB in particular need checking for dropped frames.
- **Map matching and visual odometry** (section 8).
- **A trained segmentation model.** The code is written: `label-frames` labels real frames from where the rover drove, its depth, the map and SAM 2; `train-seg` trains on them and on `build-dataset` frames; `drive --seg` feeds the labels into the grid. No frames have been recorded and nothing has been trained (`docs/TRAINING.md`).
- **Fine-tuning the detector**, only if `eval-boxes` measures it short on the rover's own frames (`docs/TRAINING.md`, step 2).
- **Calibration.** The four mounts and serial numbers, each unit's own lens numbers, the reaction time in `SafetyLimits`, the odometry and localizer's drift numbers and the friction values in `physics.py` are all placeholders.
- **Tuning.** The planner weights should be tuned in Isaac Sim with the `class_change` crowd, which has walkway edges, slopes and real camera frames.

## Measuring on the Jetson

```bash
sudo nvpmodel -q            # lists the power modes: pick the 25 W one with -m <id>
sudo jetson_clocks          # pin the clocks while measuring
campus-rover fetch-models dfine_s rfdetr_nano
campus-rover bench-models dfine_s rfdetr_nano --runs 200
/usr/src/tensorrt/bin/trtexec --onnx=cache/models/dfine_s.onnx --fp16
```

Record the results here, with the JetPack version. Until then the budget is an *estimate*:

| Step | Estimate per frame |
|---|---|
| Detector, two images a cycle at 10 Hz, batched | 25-50 ms on the GPU |
| Rectify two to four colour images | a few ms each on the CPU |
| Depth | free (on each camera's chip); aligning it to colour on the GPU with librealsense's CUDA build |
| Depth to points, tracker, grid and arc planner | 30-50 ms on the CPU |
| Wheel odometry and GNSS | under 1 ms |
