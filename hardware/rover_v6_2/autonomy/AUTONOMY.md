# Autonomy: how the rover finds its way, and how to train it

Written 16 Dec 2026 for rover v6.2 (Jetson Xavier, four RealSense D435i, RoboClaw, two steering servos). Everything here was tested in simulation only. Nothing has run on the rover or on a Xavier.

## The short version

- **Split the job in three.** A *route* (which paths to take across campus, worked out once), a *local planner* (how to get round what is in front right now, five times a second), and a *guard* (hard rules that can veto any move). Only the middle part is worth learning. The guard is never learned.
- **Start with the plain search planner in this folder.** It is not learned, so you can read why it did something. In the simulation, with the guard, it got there on 47 of 48 campus test stretches and 95 of 100 practice worlds, and drove into a person once in all of those (someone on a phone stepping into its path).
- **Train the learned planner, but let it drive only after it has proven itself in "shadow mode":** it picks a move every step, the plain planner actually drives, and the log shows where they disagreed. In the simulation the learned one, trained on campus and kept in check by the guard, got there on 45 of 48 campus stretches and never touched anyone there, but it is still behind the plain search, and it does worse on places unlike the campus.
- **The part that needs real training data is seeing,** not planning: telling path from grass, road and curb in the camera picture. The repo already makes labelled frames for that (`out/dataset_v2`), and there is a free real-world set (SANPO) to mix in. It needs a computer with an NVIDIA card to train in a reasonable time.

- **It now trains and is tested on the UH Mānoa map,** with the ground, walls and walkways from the map project's survey and people who walk the campus walkways in the numbers its crowd model gives (see "Training on the Mānoa map"). The routes the map project plans are blocked today under its own rules; that section says where and what to measure.

[autonomy_test.html](../autonomy_test.html) shows the planners driving the physics rover on campus stretches and practice worlds.

## What runs on the rover

From cameras to wheels. "Learned" means a neural network trained on examples; everything else is written out by hand.

| Step | What it does | Software | Learned? |
|---|---|---|---|
| 1. Depth | Each D435i gives a depth picture: how far away every pixel is | Intel's librealsense and its ROS 2 driver | No |
| 2. Where am I | Wheel turns (the RoboClaw counts them), the D435i's motion sensor, matched against the campus map | ROS 2 `robot_localization`; Isaac ROS Visual SLAM is an option, its speed on a Xavier not checked | No |
| 3. What is round me | Depth turned into a map of heights 5 cm a cell, 6 x 6 m round the rover. Too high or too low a step is "blocked" | Your own small node, or nvblox | No |
| 4. What is what | The colour picture split into path, grass, road, curb, people | A small segmentation network | **Yes** |
| 5. Route | Which walkways and crossings to take, from the surveyed campus map, with its crossing evidence rules | `campus-rover plan` in this repo | No |
| 6. Local planner | Picks speed and steering every 0.2 s to follow the route without touching anything or anyone | `planner.py` (plain search) or Nav2 MPPI; the learned one in shadow mode | Optional |
| 7. Guard | Lets a move through only if the rover could still brake to a stop after it without touching anything the cameras see, and only at the slow speed (0.22 m/s) when someone is within 1.5 m ahead; stops if no move passes | `env.safe` here, plus Nav2's Collision Monitor | No, never |
| 8. Wheels | Speed to the RoboClaw over serial, with its 0.2 s timeout; steering to the servo board | Your driver node | No |

Below all of it sits the red stop button, which cuts the motors in hardware: software cannot override it. The two bumper switches tell the Jetson when the front bumper is pushed; they do not cut power, so the rover can still back away, which means the software must stop on them ([wiring_diagram.html](../wiring_diagram.html)).

**Software versions for the Xavier.** JetPack 5.1.8 is the last JetPack for Xavier ([NVIDIA](https://forums.developer.nvidia.com/t/announcing-end-of-life-for-nvidia-jetpack-5-with-the-release-of-jetpack-5-1-8/387451)), so the Xavier stays on Ubuntu 20.04. ROS 2 Humble has to be built from source there (it is packaged for 22.04), and is supported until May 2027. Isaac ROS 2.1 is the last release for Xavier; its nvblox lists Xavier but NVIDIA publishes no speed for it ([nvblox 2.1](https://nvidia-isaac-ros.github.io/v/release-2.1/repositories_and_packages/isaac_ros_nvblox/index.html)).

**If you would rather use Nav2** (the standard ROS 2 navigation stack): the Smac Hybrid-A* planner and the MPPI controller both take a car-like (Ackermann) model. Set the turning radius to 0.75 m, which is this rover's tightest turn. Add the Collision Monitor as the guard. The Nav2 docs give MPPI at 50+ times a second on a laptop i5; I found no figure for a Xavier ([Nav2 tuning guide](https://docs.nav2.org/tuning/index.html)).

## What was built and tested here

| File | What it is |
|---|---|
| `manoa_export.py` | Run with the repo's own Python. Takes from the map project: the surveyed walkway network, which pieces the rover may use under the route planner's rules, the crowd model's people per 100 m on every walkway at four hours, and the 25 cm ground grid (walkway, grass, curb, wall, building and the rest) with the lidar's ground heights. Writes them to `out/`, never into git |
| `manoa.py` | Campus worlds: a stretch of 25 to 55 m along walkways the rover may use, the ground round it, the people. Training and test places kept apart (below) |
| `walkers.py` | The campus people (below) |
| `people_check.py` | Checks that they walk like people: speed against crowding, how close strangers come, nobody inside a wall |
| `worlds.py` | Practice worlds: random stretches of path, 24 x 14 m, 5 cm cells. The path bends and changes width. Beside it: grass, a road one curb down, walls, hedges, raised beds. On it: poles, bins, benches, parked bikes, sign boards, planters, and people walking both ways, some looking at a phone. Each world comes from its number, so world 90017 is the same for every planner. Training uses numbers under 50,000, tests 90,000 and up |
| `planner.py` | The search planner. It tries 22 first moves (stop, 9 steering angles at full and at slow speed, 3 backing up), then keeps extending the best few for 4.8 s ahead, and prices each one: time to the goal, grass, closeness to things and people. It takes 1 to 5 ms on one core of this Mac |
| `env.py` | One rover in one world, seeing only what four cameras would see (below). Also the guard |
| `net.py` | The learned planner: a small picture network, 206,000 numbers (0.8 MB). In: the 6 x 6 m picture round the rover and 6 numbers (speed, steering, where the route goes). Out: a score for each of the 22 first moves |
| `train_planner.py` | Teaches it (below) |
| `evaluate.py` | Scores the planners on 100 practice worlds they never saw, or with `--manoa` on campus test places |
| `drive_physics.py` | The same, with the physics model of the rover (`../sim/`) driving instead of the simple one; on campus the ground rises and falls as the lidar measured it |
| `replay_autonomy.py` | Builds [autonomy_test.html](../autonomy_test.html) |

**The pretend cameras.** Four depth cameras, each 86 degrees wide (a D435i's depth is 87 x 58 degrees), pointing forward, 70 degrees left, 70 degrees right and back. Rays go out from each until they hit something taller than 35 cm or a person. They reach 5.5 m, but each ray randomly stops short between 3.5 and 7 m, as real depth gets patchy far out. Things behind other things stay unknown. A person is missed 1 time in 20 and placed with 4 cm of error. A few cells show something that is not there.

**The three planners compared.**

- *Teacher*: the search planner with the whole map and where every person will walk. It cheats on purpose: it is only there to teach.
- *Plain*: the same search with only what the cameras have seen, guessing that each person keeps walking the way they are going. Then the guard. This is what I would put on the rover first.
- *Learned*: the network, with and without the guard.

**Results on practice worlds** (100 it never trained on, simple rover model, the guard as above):

| Planner | Got there | Drove into a person | Hit a thing | Too slow | Seconds to get there | ms a move (this Mac, busy) |
|---|---|---|---|---|---|---|
| Teacher (cheats) | 96 of 100 | 0 | 0 | 4 | 55.6 | 1.24 |
| Plain search + guard | 95 of 100 | 1 | 0 | 4 | 69.7 | 4.97 |
| Search, people taken as standing, + guard | 94 of 100 | 0 | 0 | 6 | 70.3 | 8.21 |
| Learned, no guard | 68 of 100 | 0 | 24 | 8 | 58.2 | 0.55 |
| Learned + guard | 78 of 100 | 0 | 0 | 22 | 73.4 | 5.64 |
| Learned on campus + guard | 65 of 100 | 1 | 0 | 34 | 77.8 | 5.48 |

With the physics rover, 20 of them, 20 kg of groceries:

| Planner | Got there | What went wrong | Seconds | Most current in one motor | Motor energy per km | Off the planner's guess, average and worst |
|---|---|---|---|---|---|---|
| Plain search + guard | 18 of 20 | 2 too slow | 65.1 | 3.81 A | 12.3 Wh | 0.9 cm, 4.5 cm |
| Learned + guard | 15 of 20 | 5 too slow | 64.1 | 3.42 A | 11.6 Wh | 0.6 cm, 4.3 cm |

Without the guard the learned planner drives into things (24 in 100): it has no hard rule against it. With the earlier guard, which refused any move that would touch something within 1.4 s, it froze half the time (51 of 100). The present guard asks instead whether the rover could still brake in time, which is the question that matters, and it got 78. All the "too slow" runs are the rover hesitating, never touching anything.

## Training on the Mānoa map

The practice worlds taught the idea. This part puts the same rover and the same planners on the campus as the map project has it, with people who walk the campus walkways.

**The campus worlds** (`manoa.py`). `manoa_export.py` takes from the map project, without changing it: the surveyed walkway network (6,717 corners, 7,777 walkway pieces), which of those the rover may use under the route planner's own rules (6,338: no stairs, nothing steeper than 8.3 %, no unverified crossings, nothing closed), the crowd model's people per 100 m on every walkway at four hours, and its ground grid at 25 cm a cell (walkway, ramp, grass, road, curb, wall, building, planter and the rest) with the lidar's ground heights. A campus world is a stretch of 25 to 55 m along walkways the rover may use, with the ground 6 m round it, drawn onto the planner's 5 cm grid. Blocked is what the grid calls blocked (curbs, steps, walls, buildings, too steep) or does not know. Grass, dirt and gravel cost more to drive on, roads more again. The physics rover drives on the lidar's rise and fall.

- *The grid and the network mostly agree.* Along the walkways the rover may use, the grid says drivable 78 % of the way and "conditional" (grass, gravel) 11 %. The other 11 % it calls blocked: curbs where a walkway meets a crossing, walkways the lidar finds steeper than 8.3 % (half of those steeper than 20 %), and buildings over covered walkways. So a stretch is only used if the grid has a rover-wide way through from end to end. The ones that do not are counted, never forced.
- *Gaps under 1 m are left out.* At 25 cm a cell the grid cannot say whether a 0.7 m wide rover fits through a 0.8 m gap. In one test the simple rover model threaded such a gap and the physics rover, which answers a moment late, could not line up. Those stretches are counted and should be measured by hand.
- *Training places and test places never touch.* The campus is cut into 150 m squares; one in five is for tests only, and a training stretch must stay 10 m clear of every test square. So every test is somewhere the planner never trained.

**The people** (`walkers.py`). How many: what the crowd model expects on each walkway at the chosen hour (class change Monday 9:20, midday, afternoon, Sunday morning), with new people walking in from the edges at the rate the walkways feed them. In training the crowd is sometimes doubled or tripled so the planner meets crowds often; that multiplier is an assumption. Who: 1.5 % in wheelchairs, 7.2 % on bikes, 4.8 % on skateboards and 12 % standing and talking in twos to fours, the shares the map project's 3D world uses (UH bars bikes and skateboards from its sidewalks, but the crowd model counts them and the rover should expect them). Of the walkers, 15 % look at a phone and notice the rover only about 1.2 m away, and 40 % walk two or three abreast with friends (up to 70 % walk in groups on busy streets: Moussaïd and others, 2010). How: each follows the walkway network corner to corner, never straight back, busier walkways more often, bikes and wheelchairs never on stairs. Each keeps to a lane, mostly on the right, at their own comfortable speed (walkers 1.34 m/s, give or take 0.26). Each steers away from walls and from where the others and the rover are about to be, not where they are now. That is a social force model (Helbing and Molnár, 1995) with collision prediction (Zanlungo, Ikeda and Kanda, 2011), the change that makes two people passing swerve early instead of bumping.

How real they are, checked by `people_check.py` (12 training stretches, half at three times the crowd model's numbers, written to `people_check.json`):

| People per square metre round a walker | Median walking speed here | Published curve (Weidmann 1993) |
|---|---|---|
| under 0.1 | 1.32 m/s | 1.34 m/s |
| 0.1 to 0.3 | 1.26 m/s | 1.34 m/s |
| 0.3 to 0.6 | 1.05 m/s | 1.31 m/s |
| 0.6 to 1.0 | 0.88 m/s | 1.17 m/s |

Alone they walk as the published curve says. In crowds they are 20 to 25 % slower than it. The curve is for people all walking one way; here they walk both ways and in groups, which is slower, so if anything the crowds are harder for the rover than real ones. Strangers keep their distance: only 3 moments in 10,000 do two strangers touch, and nobody is ever inside a building, wall or planter. On a bike they ride at 2.8 m/s, on a skateboard 2.5 m/s, looking at a phone 0.85 m/s. Getting here took three fixes, each found by these checks: people who had left were let back in at their doorway, people whose lane put them in a wall froze there, and walkways under covered walks counted as walls.

**How it was trained.** It starts from the network trained on practice worlds and goes on learning on campus training stretches: round 0, the teacher drives 100 stretches; rounds 1 to 3, the student drives 60 stretches each with the guard on, as it would on the rover, and the teacher prices every step. 20,000 practice steps stay in the lessons to slow the forgetting (it still forgot some, below). `python autonomy/train_planner.py --manoa` writes `planner_manoa.pt` and `planner_manoa.onnx`, in about 15 minutes on this Mac.

**Results on the campus.** 48 test stretches: each of the four hours, at the crowd model's own numbers and at three times them, six of each. The simple rover model drives. Every planner except the teacher and the "no guard" one has the guard.

| Planner | Got there | Drove into a person | Hit a thing | Too slow | Seconds to get there | ms a move (this Mac, busy) |
|---|---|---|---|---|---|---|
| Teacher (cheats) | 47 of 48 | 0 | 0 | 1 | 79.4 | 2.16 |
| Plain search + guard | 47 of 48 | 0 | 0 | 1 | 92.3 | 7.41 |
| Search, people taken as standing, + guard | 47 of 48 | 0 | 0 | 1 | 92.1 | 10.44 |
| Learned + guard | 42 of 48 | 0 | 0 | 6 | 94.2 | 4.7 |
| Learned on campus, no guard | 45 of 48 | 0 | 0 | 3 | 82.9 | 0.55 |
| Learned on campus + guard | 45 of 48 | 0 | 0 | 3 | 91.4 | 3.85 |

And with the physics rover, 16 of the same stretches, 20 kg of groceries, on the lidar's ground (the routes climb 0.2 to 1.8 m):

| Planner | Got there | What went wrong | Seconds | Most current in one motor | Motor energy per km | Off the planner's guess, average and worst |
|---|---|---|---|---|---|---|
| Plain search + guard | 15 of 16 | 1 hit a thing | 92.1 | 4.5 A | 10.9 Wh | 0.8 cm, 4.8 cm |
| Learned on campus + guard | 15 of 16 | 1 too slow | 92.0 | 4.5 A | 11.6 Wh | 0.6 cm, 4.8 cm |

What went wrong, and what it teaches:

- *One stretch beat every planner that follows the line.* UH's walkway line loops round a group of pillars in a plaza, and the planners that aim 4.5 m along the line get caught in the pocket. Only the teacher, which steers by the whole map, cuts straight across. Fix to try next: let the plain planner aim along the map's shortest way, not along the line.
- *One stretch beat even the teacher.* Its map said a gap between pillars was wide enough; the rover's body was not. The same kind of place as the 1 m gap rule above, a little wider.
- *The physics rover brushed a grass bank once.* The grid marks the bank too steep to drive; the rover touched its edge at 0.1 m/s while turning round on a 7 % slope. The guard brakes and turns the way the simple model does, and the real body swung about 1 cm further. Counted as a failure. A few centimetres more margin in the guard is the fix to try.
- *The motors reached their 4.5 A limit* when starting uphill on campus, as they should; nothing stalled. The motors used only 11 to 12 Wh a km. At these slow, careful speeds most of the energy goes to the computer and cameras: with the 50 W the simulation counts for them it comes to about 46 Wh a km, so the 256 Wh battery is good for about 4 to 5 km of this kind of driving (an AGX Xavier draws more than an NX; see the run times in the build guide).
- *Campus training helped the learned planner on campus,* from 42 to 45 of 48 with the guard, and it never hit anyone or anything there. But it got worse on practice worlds (78 down to 65 of 100): it learned the campus, and partly forgot the rest. It is still behind the plain search, so the plain search stays in charge.
- *Slower near people.* Before the guard kept the rover to 0.22 m/s with anyone within 1.5 m ahead, the plain search drove into a person 3 times in 100 practice runs, each time someone on a phone stepping into its path while it rolled at 0.2 to 0.4 m/s. With the rule: once, and 95 arrivals instead of 92, at the cost of about 8 s a run. People on phones still walk into the stopped rover now and then; that is counted, not called a failure.

**What the map showed about the planned routes.** The map project's routes A (Holmes Hall to Campus Center), B (Campus Center to Architecture) and the full trip have no way through under its own rules today. Route A's least-blocked way is 593 m with two 7 m stretches the lidar measures as steeper than 8.3 %, about 40 m apart near 21.2984 N, 157.8190 W. Route B (567 m) crosses two steep stretches within a few metres of those, plus a crossing nobody has confirmed (near 21.2993 N, 157.8191 W), a closed 15 m stretch (near 21.2997 N, 157.8205 W) and one more. The driving tests showed this rover climbing 15 % ramps wet with 30 kg, but the 8.3 % limit is the map project's rule, so the tests here use other stretches. Measuring those two slopes on site, and walking that crossing, would settle route A.

## How the learned planner is trained

The method is called imitation learning with DAgger (Ross, Gordon and Bagnell, 2011). In plain words:

1. **Round 0, watch the teacher.** The teacher drives 200 worlds. One move in seven is random, so the lessons include getting back on track. At every step the student's picture is saved with the teacher's price for all 22 moves.
2. **Learn from it.** The network learns to give the cheapest moves the highest scores. It is not told only "the best move was 7": moves nearly as good as the best get a share too, so it learns which moves are close calls. Every picture is also used mirrored left to right, with the steering mirrored.
3. **Rounds 1 to 3, the student drives.** Copying alone fails, because the student never saw what to do after its own mistakes. So the student drives 110 new worlds each round, the teacher says what it should have done at every step, and those steps join the lessons. The teacher takes the wheel 30 %, then 10 %, then 0 % of the time.
4. **Export.** The trained network is saved as `planner.pt` (PyTorch) and `planner.onnx`, which TensorRT on the Xavier can load.

`python autonomy/train_planner.py` does all of it in about an hour on this Mac with 3 cores. No graphics card is needed at this size.

## How to make it good enough for UH

In order:

1. **Build the rover and drive it by hand** on the routes, with the guard on and the plain planner only watching. Record everything (a ROS 2 bag): all four depth streams, the colour picture, wheel turns, steering, the commands. A few hours is enough to start.
2. **Worlds from UH: done in part.** The campus worlds above come from the map project's survey. Still missing: benches, bins, poles, parked bikes and signs on the walkways (the grid has buildings, walls and planters but not small things), and curbs at 25 cm can be off by a cell. Walking the test routes once with a tape measure and photos fixes the places that matter.
3. **People: modelled, not yet measured.** The campus people now walk in groups, stop to talk, ride bikes and skateboards and use wheelchairs. The next step is to take real tracks from the rover's recorded depth (where each person was every 0.2 s), check the model against them at UH, and replay them in the worlds.
4. **Teach from the recordings.** After a run you know where everyone actually went. Give that to the teacher (it is the same "it knows the future" trick), have it price every step of the recording, and add those lessons. This is DAgger on real data.
5. **Shadow mode, then the switch.** The plain planner drives; the learned one only picks. When it agrees with the guard every time and gets there at least as well in a week of logs, let it drive with the guard still on. Keep the plain planner as the fallback.

Pass marks I would set before the learned one drives anything: no collisions with a person or thing in 1,000 simulated UH runs; at least as many arrivals as the plain planner; and the same on two weeks of shadow logs.

## Seeing: the segmentation network

This is the part that most needs real training, because the depth cameras cannot tell a lawn from a path, or see a curb edge in the sun or glass at all.

- **Labels.** Use the repo's own levels: traversable (walkway, ramp), conditional (grass, road, gravel, dirt), blocked (curb, stairs, wall, planter, water), dynamic (people, vehicles), overhead (a tree crown it drives under). `out/dataset_v2/classes.json` has the full list.
- **Data.** `out/dataset_v2`: 1,964 frames rendered from the 3D campus and passed through a model of the D435i, split by place. Add SANPO from Google (real sidewalk video, 112,000 labelled frames, CC BY 4.0, which allows any use with credit; it is about 6 TB in all, so plan the download) ([SANPO](https://github.com/google-research-datasets/sanpo_dataset)). Then label 200 to 500 frames from the rover's own camera at UH. RELLIS-3D, Mapillary Vistas, SideGuide, CODa and the sidewalk-semantic set are for non-commercial use only: fine for a class or club, not for a product.
- **Model.** Small and fast: FCN-ResNet18 from NVIDIA's jetson-inference runs at 175 frames a second at 1024 x 512 on an AGX Xavier ([jetson-inference](https://github.com/dusty-nv/jetson-inference)). PIDNet (MIT licence) is a stronger choice. You need maybe 10 to 15 a second.
- **Where to train.** A PC with an NVIDIA card, a lab machine, or a rented cloud GPU for an evening. This Mac could do a small trial run, not the real thing.
- **Check it by place.** Score it on parts of campus it never saw, as the repo's splits do. A model scored on frames next to its training frames looks better than it is.

I did not train this one here: it needs the GPU, and the other session's rendering has priority on this Mac.

## Other learned planners, checked 16 Dec 2026

| Name | What goes in, what comes out | Licence | Fit for this rover |
|---|---|---|---|
| [ViPlanner](https://github.com/leggedrobotics/viplanner) | Depth and segmentation in, a path out. Trained in simulation only | BSD-3 | **Closest match**. Made for a legged robot; would need retraining for a car-like turn and Isaac Sim, which this Mac cannot run |
| [CityWalker](https://github.com/ai4ce/CityWalker) | Camera video in, where to walk next | Apache-2.0 | Learned from city walking video; 77 % success on its real tests. Big for a Xavier |
| ViNT, NoMaD | Camera pictures in, path out | MIT | General robot navigation; no sidewalk rules |
| MIMIC, FlowPilot, S2E | Research results from 2025 and 2026 on sidewalk and crowd driving | MIMIC weights Apache-2.0 | Worth reading, not ready to drop in |
| [SidewalkBench](https://github.com/VAIL-UCLA/SidewalkBench) | A test set, not a planner | Apache-2.0 | Its finding is the warning: tested planners averaged 3.8 % success with people crossing their path |

I found no published learned planner that takes a depth or cost map and drives a car-like robot on real sidewalks. That is why this folder builds its own small one on top of a search planner, and keeps the search planner in charge.

## Rules for driving on campus

I found no Hawaii or Honolulu rule on delivery robots on sidewalks, and no UH Mānoa policy on robots. UH Mānoa does bar bikes, mopeds and skateboards from its sidewalks. Ask Campus Operations and Facilities and the Office of Risk Management before the first run on campus. Both took part in the 2023 pilot of a self-driving electric bus on campus, run with the state Department of Transportation and the College of Engineering, so they have handled a request like this before ([UH News, June 2023](https://hawaii.edu/news/?p=178842)).

## What this does not prove

- The cameras are rays on a 5 cm map. A real D435i loses glass, water, thin poles and anything in strong sun, and the depth gets noisy past 3 m.
- On campus, people follow the walkways and avoid each other and the rover. Children, dogs, runners, people cutting across grass, and anyone who walks up to look at the robot are not in it. Every person counts as the same size to the planner; a bike is wider.
- The campus grid is 25 cm a cell and has no benches, bins or poles on the walkways. Gaps under 1 m were left out of the tests.
- The practice worlds are random paths, not UH.
- The timing is this Mac's. The Xavier's ARM cores are slower; I expect 10 to 25 ms a choice for the plain planner, well inside the 200 ms it has, but that is not measured.
- Where the rover is comes free in the simulation. On the rover, wheel slip, camera bounce on the springs and drift all add error.
- Nothing has run on the rover.
