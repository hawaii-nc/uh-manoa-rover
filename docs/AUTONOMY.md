# The rover's onboard software

What runs on the rover: seeing people and things, choosing the route that arrives on time
most reliably, steering around what is in the way, and the limits no plan may break. Code in
`src/campus_rover/rover/` and `src/campus_rover/reliability.py`, tests in
`tests/test_rover_*.py` and `tests/test_reliability.py`, all offline.

Decisions behind it (owner, 2026-12-13):

| Question | Answer |
|---|---|
| Compute | Jetson Orin Nano for cameras, detection and planning; the Pi 5 keeps the motors, servos, e-stop, bumpers and a watchdog |
| Camera | Intel RealSense T265, and it must be easy to change (see [Changing the camera](#changing-the-camera)) |
| Detector licence | Apache-2.0 / MIT / BSD only (so no Ultralytics YOLO, which is AGPL-3.0) |
| "Best path" | Reliable arrival: on time 9 runs in 10, not just fastest on average |
| Position | Add a GNSS receiver (u-blox M10 class) to correct the T265's drift |
| Training | On the owner's own RTX GPU |

Nothing here has run on the rover yet; the whole loop has run in a simple simulator
(section 7). Numbers marked *estimate* are to be measured on the
Jetson (see [Measuring on the Jetson](#measuring-on-the-jetson)).

---

## 1. Who does what

```mermaid
flowchart LR
  subgraph Jetson["Jetson Orin Nano (JetPack 6)"]
    CAM["T265: two fisheyes + VIO pose"] --> RECT["rectify to the 640x480 view<br/>cameras.py"]
    RECT --> DET["detector, TensorRT FP16<br/>detect.py"]
    RECT --> STEREO["stereo depth<br/>cameras.StereoPair"]
    DET --> TRK["tracker + ground positions<br/>track.py"]
    STEREO --> GRID["local grid<br/>local_plan.LocalGrid"]
    TRK --> LP["arc planner<br/>local_plan.choose"]
    GRID --> LP
    ROUTE["reliable route<br/>reliability.py"] --> LP
    TRK --> CNT["crowd counts<br/>reliability.PassCounter"] --> ROUTE
    LP --> SAFE["safety.supervise"]
  end
  subgraph Pi["Raspberry Pi 5"]
    WD["link.Watchdog"] --> MOT["RobStride (CAN) + servos (PCA9685)"]
    ESTOP["e-stop, bumpers, IMU"] --> WD
  end
  SAFE -- "UDP over Ethernet, 20-50 Hz" --> WD
  WD -- "status: wheels, battery, e-stop" --> SAFE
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
- The barrel jack takes 9-20 V and USB-C is not a power input. It needs its own regulator from the 48 V pack: a 48 V to 19 V DC-DC rated at least 45 W, fused, on the same e-stop-independent rail as the Pi. Not in the BUILD_GUIDE yet.

**Intel RealSense T265.**
- Two global-shutter **monochrome** fisheye cameras (OV9282), 848×800 at 30 fps, about 163° field of view, with a stereo baseline of about 64 mm.
- A BMI055 IMU.
- A Movidius Myriad 2 that computes its own visual-inertial pose (VIO) at 200 Hz, so tracking costs the Jetson nothing.
- It accepts wheel odometry to reduce drift.
- What follows from that:
  - **Black and white.** The detectors were trained on colour photos. Tested on a CC0 photo of two students, both models still find both people in grayscale (below), but colour cues (a red stop sign, a yellow curb) are lost. `build-dataset` makes mono training images when the camera is mono (`dataset.to_mono`).
  - **Short stereo baseline.** Depth error grows with distance squared:

    | Distance | 0.25 px disparity error | 0.5 px disparity error |
    |---|---|---|
    | 2 m | ±6 cm | ±12 cm |
    | 4 m | ±23 cm | ±47 cm |

    These are for the 640 px view (`StereoPair.depth_error_m`). `LocalGrid.mark_points` ignores points past 4 m. At 1.2 m/s the stopping distance is 2.1 m (section 6), inside that range. People further away are placed from the ground contact of their box instead (`Mount.rays_to_ground`), with an error that also grows with range (`GroundKalman.range_std`).
  - **Discontinued.** Intel stopped making it, and librealsense dropped it after **v2.53.1**. On JetPack 6, build v2.53.1 from source with the T265 (TM2) support and the RSUSB backend:

    ```bash
    cmake .. -DBUILD_WITH_TM2=ON -DFORCE_RSUSB_BACKEND=ON -DBUILD_PYTHON_BINDINGS=ON -DCMAKE_BUILD_TYPE=Release
    ```

    This has not been tried on this rover. If it fails, that is a reason to change the camera, which the code is ready for.

**Rover v5** (`rover_usd.RoverSpec`, `hardware/rover_v5/BUILD_GUIDE.md`).
- Car-like steering: wheelbase 0.44 m, kingpins 0.532 m apart.
- Steering stops 43° inner / 26.5° outer. The inner stop binds first, so the tightest turn is **0.74 m** radius at the rear axle and the bicycle-model steering limit is 30.8° (`Vehicle.from_spec`).
- Cruise 1.2 m/s; brake gently at 0.5 m/s².
- No reversing in this version.

## 3. Changing the camera

Everything downstream sees one fixed **virtual view**: a 640×480 pinhole with a 100°
horizontal field of view (`sites/<site>/camera.yaml`: `hfov_deg`, `width`, `height`). The real
lens is remapped into it (`cameras.Rectifier`). Models, labels, the dataset and the planner
never see the lens, so changing the camera changes one line:

```yaml
# sites/uh_manoa/camera.yaml
profile: t265          # or d435_color, usb_webcam, or a new entry in rover/cameras.py PROFILES
lens:                  # optional: this unit's own calibration, from `rs-enumerate-devices -c`
  fx: 286.0
  fy: 286.0
  cx: 424.0
  cy: 400.0
  k: [-0.0065, 0.0415, -0.0385, 0.0066]
```

- The profiles carry typical numbers. Put your own unit's numbers under `lens:`; the profile is then marked as measured, not nominal.
- `camera.yaml` refuses a view wider than the lens can fill (`CameraSpec.check`), so a narrow webcam cannot silently be asked for a 100° view.
- A new camera is one `CameraProfile` in `PROFILES`, with:
  - its lens model (`pinhole` or `kb4` fisheye),
  - its size,
  - whether it is mono,
  - its stereo baseline,
  - its source.
- The mount (`height_m`, `tilt_deg`, `mount_x_m`, `mount_y_m`, `yaw_deg`) is still a **placeholder** (`placeholder: true`). Measure it on the rover: ground positions of people depend on height and tilt directly.

## 4. Seeing people and things

**Models** (`rover/models.py`, fetched with `campus-rover fetch-models`).
- Each file is pinned to a Hugging Face revision and a SHA-256, and only Apache/MIT/BSD licences are accepted (`ALLOWED_LICENCES`).
- Weights go to `cache/models/` (or `$CAMPUS_ROVER_MODELS`) and are never committed.

| Key | Model | Licence | ONNX size | Input | Role |
|---|---|---|---|---|---|
| `dfine_s` | D-FINE-S (COCO) | Apache-2.0 | 41.5 MB | 640×640 | **the detector** |
| `rfdetr_nano` | RF-DETR Nano (COCO) | Apache-2.0 | 108 MB | 384×384 | alternative detector, to compare on the Jetson |
| `depth_anything_v2_small` | Depth Anything V2 Small | Apache-2.0 | 99 MB | 518×518 | optional monocular depth past stereo range; only the Small model is Apache (Base/Large are non-commercial) |

The sizes are FP32 ONNX. As a TensorRT FP16 engine, D-FINE-S (about 10 M parameters) is about
20 MB. Ultralytics' YOLO models are AGPL-3.0 and so ruled out.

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
campus-rover detect photo.jpg --mono --out out/detect
campus-rover bench-models dfine_s rfdetr_nano
```

**Tracking** (`track.Tracker`).
- ByteTrack's two-stage association: confident boxes first, then weak boxes rescue tracks that are half hidden. Hungarian assignment on IoU, never across classes.
- A newcomer needs two frames before it counts.
- A track is dropped after 1 s unseen.
- Each person's ground position goes through a constant-velocity Kalman filter (`GroundKalman`) whose measurement noise grows with range (0.1 + 0.03·r² m). This gives a walking velocity that the local planner predicts forward, with a covariance that widens the further ahead it looks.

**Ground and obstacles** (`local_plan.LocalGrid`).
- Stereo points mark a cell blocked where they stand more than 10 cm above the lowest ground within 20 cm. That catches a 15 cm curb but not a 1:12 ramp.
- Overhangs above 1.8 m and points past 4 m are ignored.
- Traversability labels (blocked / conditional / traversable, the same classes as `traversal.py`) mark cells blocked or costly. **No segmentation model exists yet**: it is to be trained on `build-dataset` output (section 9).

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
percept = perception(newest T265 frame pair)        # rectify, detect, track, stereo
tick    = autopilot.step(percept, now, pi_status, gnss_fix)
send(tick.command)                                  # UDP to the Pi
```

**What happens in one cycle** (`Autopilot.step`):

1. **The Pi's word first.**
   - A bumper ends the run: the rover touched something it did not see, and a person should look before it drives again.
   - The e-stop halts it; 3 s after release it drives on.
   - No status from the Pi for 1 s means stop: without it the e-stop state and the speed are unknown.
2. **Where am I.** The T265 pose through the localizer (section 8). From that comes how far along the route the rover is, and the point 3 m further on to steer for. More than 8 m off the route means the *position* is wrong, not the route: stop and say so.
3. **What is around.**
   - **Grid.** A local grid from this frame's stereo points.
   - **Obstacles.** Obstacles seen in the last 4 s are kept in the T265's frame, so they stay put while the rover turns away from them.
   - **People.** They come from the tracker. Their pixels are masked out of the stereo points, because they move and would leave trails of blocked cells. People are also remembered for 2.5 s at their last velocity, because the camera sees 100° ahead and someone passing alongside is out of view just when closest. The simulator showed why: without this memory the rover sped up past people it could no longer see, within 0.1 m of them.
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
steering, pose, progress, people, clear distance and timings. No images.

**How to run it:**

```bash
campus-rover drive --site demo_campus --route A --sim --time "Mon 09:20" --obstacle-at 0.3
campus-rover drive --site uh_manoa --route A --dry-run
campus-rover drive --site uh_manoa --route A --gnss /dev/ttyACM0
```

- **Simulator.** `--sim` runs on simulated time with `rover/sim.py`.
  - The rover is a kinematic bicycle behind the same watchdog the Pi runs.
  - Obstacles are boxes seen as stereo points within 4 m and 100°.
  - People walk the route's walkways at the crowd model's density for that time. They wait for the rover rather than walk into it, but do not dodge.
  - It has no slopes, walkway edges or lighting, and its odometry is perfect: it tests the loop and the planner's logic, not perception.
- **Bench run.** `--dry-run` runs the real cameras and planning on the rover and sends nothing to the Pi.
- **On the rover.** Plain `drive` adds the Pi link and, with `--gnss`, the receiver.
- **Crowd counts.** Only real drives add counts, never `--sim` or `--dry-run`: the simulator's people are made up.

**Simulated drives on `demo_campus`** (seed noted; route A takes the south path at a class change):

| Route, time, seed | Box on the route | People | Time | Distance | Closest to a person | Collisions | New routes |
|---|---|---|---|---|---|---|---|
| A, Mon 09:20, seed 1 | at 30 % | 34 | 550 s | 640 m | 0.44 m | none | 0 |
| A, Mon 09:22, seed 7 | at 60 % | 54 | 549 s | 641 m | 0.51 m | none | 0 |
| B, Mon 12:05, seed 2 | at 50 % | 0 | 326 s | 385 m | - | none | 0 |

Each takes 2-3 minutes of computing on this container, about 25-30 ms per cycle. A cycle
on the Jetson also includes the detector and stereo, so time it there (`ms` in the run log).

## 8. Where the rover is

`rover/localize.py`.

- **T265 pose.** The T265's visual-inertial tracking gives a smooth pose that drifts over hundreds of metres.
  - `t265_rover_pose` turns its axes (x right, y up, z backwards) into a ground pose and moves it from the camera to the rear axle using the mount in `camera.yaml`.
  - With `--wheel-config` (the T265's wheel-odometry calibration JSON), the Pi's wheel speed is fed to the T265, which cuts drift on long straight walkways.
- **GNSS.** A u-blox receiver on USB sends NMEA. `parse_gga` checks each sentence and reads the fix, and `pyproj` puts it in the site's coordinates.
  - Error is taken as HDOP × 2 m (assumption).
  - Next to buildings and under monkeypod canopies it is worse than HDOP says.
- **Fusion.** `Localizer` keeps the shift and turn from the T265's frame to the map as a 3-number Kalman filter.
  - **Start.** It begins where the rover was put down: the route's first node, facing along the first walkway, or `--heading` (compass degrees).
  - **Drift.** Its uncertainty grows with distance driven: 2 % of distance and 2° per 100 m, assumptions until measured.
  - **Fixes.** Each GNSS fix pulls it back. A fix outside the 99.9 % region is refused, such as a reflection off a building. Five refused in a row mean the filter is the one that is wrong, and it reopens.
- **Map matching** is not done yet. Snapping to the surveyed walkway network (`walknet.py`) would settle the across-walkway error a few metres of GNSS leave.

## 9. What is not done yet

- **The Pi side.**
  - The program around `link.Watchdog`: RobStride velocity commands over SocketCAN, PCA9685 servo pulses from `ackermann_angles`, e-stop and bumper inputs, status back.
  - The BUILD_GUIDE still describes the Pi with webcams. Update its wiring for the Jetson, the T265, the GNSS and the 48 V to 19 V regulator.
- **Untried on the hardware.** `T265Source`, `GnssReader` and `RoverIO` are written against librealsense's and pyserial's interfaces but have not run on the hardware. The T265 wheel-odometry direction in particular needs checking on the rover.
- **Map matching** (section 8).
- **Segmentation for traversability.** Train on `build-dataset` frames on the RTX GPU, in mono, at the 640×480 view, so walkway edges, lawn and planters enter the grid (`Percept.ground`). Choose an Apache/MIT architecture and check the weights' licence as well as the code's (SegFormer's, for one, is non-commercial).
- **Fine-tuning the detector on mono frames** from the rover and from the sim, with campus chickens and cats.
- **Calibration.** The camera mount, the T265 unit's own lens numbers, the reaction time in `SafetyLimits`, the localizer's drift numbers and the friction values in `physics.py` are all placeholders.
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
| Detector at 10-15 Hz | 15-30 ms on the GPU |
| Rectify | a few ms on the CPU |
| Stereo matching | tens of ms on the CPU with OpenCV SGBM; NVIDIA VPI's CUDA stereo is the GPU route, not yet tried on T265 frames |
| Tracker, grid and arc planner | 30-50 ms on the CPU |
| T265 pose | free, on the camera's own chip |
