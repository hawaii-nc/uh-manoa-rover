# Project summary (shared by every application)

Draft, not sent. Written in Nathan's voice. Fill in or fix anything marked TODO.

## One-page summary

I'm building a camera-only rover that drives itself on UH Mānoa's walkways. The long-term goal is a research paper like UCLA's SidewalkBench: a sidewalk navigation benchmark built on a digital twin of our campus in NVIDIA Isaac Sim, tested against a real rover on a real route (Holmes Hall to Campus Center to Architecture).

What's built so far:

- **Software (working):** a route planner that picks walkways by time of day, so it avoids McCarthy Mall at a class change and never uses stairs, closed paths or slopes steeper than an ADA ramp. It runs on a test campus and on UH's walkway network imported from OpenStreetMap.
- **Simulation world (working, still improving):** code that builds a labelled 3D model of the route corridor from open data (state lidar, UH's campus map, City of Honolulu and State GIS layers, surveyed trees) and exports it to Isaac Sim. `docs/WORLD.md` lists what isn't right yet.
- **Rover hardware (designed, not built):** I own a v5.1 rover base, a Jetson Orin Nano, four Intel RealSense D435i cameras and two goBILDA 5203 motors. Version 6.1 is fully drawn in CAD with a parts list, print files and a build guide, and it has been checked for fit and motor torque on paper. It has not been built or driven yet.
- **No results yet:** the rover hasn't driven on its own, and nothing has been trained. That's what this money unlocks.

What the money buys: the drive electronics, hubs, storage, cables and small parts to turn the v6.1 design into a rover I can drive by hand around campus while all four cameras record. Those recordings are the real-world data the twin gets checked against.

## Budget

About $990 for the whole build, with storage for the campus scan and filament. Line by line in `docs/FUNDING.md` (Budget), built from `hardware/rover_v6/BUILD_GUIDE.md` section 1b with the price and the date each was read. Items I already own aren't in it.

## Timeline

The build runs in four stages from the build guide (section 6). Each ends in a test, so a failure only costs that stage's parts. Weeks are a plan, counted from when the parts arrive. TODO: adjust once you know your spring schedule.

| Stage | What happens | Done when | Plan |
|---|---|---|---|
| 1. Bench | drive electronics, SSD, gamepad, one test cable; print the two front hood sections (65 h) | all four cameras stream together for 30 min, the test cable runs at USB 3, one motor is tuned, the gamepad pairs, a 10-minute recording is measured | weeks 1 to 3 |
| 2. Drive it, hood off | motor mounts, converter tray, board strips (11 h of printing) | it drives on the gamepad and stops when the drive button is let go, when the gamepad turns off, and on the E-stop | weeks 3 to 5 |
| 3. Cameras on | camera pods, retainers, rear hood (81 h, or 21 h cutting the v5.1 rear sections) | all four cameras stream on the rover for 30 min with the lid shut | weeks 5 to 8 |
| 4. Scan | calibration board, Ethernet cable | a loop is recorded, copied off and played back | week 8 on |

## Expected outcomes

- A working v6.1 rover that drives by hand at up to about 0.47 m/s and records four RealSense streams.
- A first recorded loop of the Holmes Hall to Campus Center route, after UH says recording is OK.
- Camera calibration from the real rover put into the simulation (`sites/uh_manoa/camera.yaml`), so the sim cameras match the real ones.
- Open build files and code in this repo so others can build one.

These are goals, not promises. If a stage fails, I'll write up why.

## Safety plan

- **Hand driven, supervised.** For this phase I drive it with a gamepad while walking with it. No autonomous driving on campus yet.
- **Slow.** Top speed is about 0.47 m/s on the flat, slower than walking.
- **Stops by default.** The drive stops when I let go of the drive button, when the gamepad link drops, and on a physical E-stop. The motor controller also stops on its own if the computer stops talking to it for 0.2 s. Bumper switches on the front.
- **Electrical:** fused battery lines (3 A and 5 A), wheels-off-the-ground motor tuning first, quiet times and low-traffic paths for early tests.
- **Privacy and permission:** the cameras record people, so before any recording on walkways I'll ask UH whether it needs permission. Faces and license plates get blurred in anything stored or shared, and only crowd counts are kept, as `docs/SCOPE.md` says.
