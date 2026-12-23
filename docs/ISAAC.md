# Isaac Sim: the campus and the rover

Two stages come out of this repo: the campus, and the rover that drives on it.

```bash
campus-rover fetch-assets --site uh_manoa      # CC0 plants and photographed leaf cards
```

```bash
campus-rover fetch-pbr --site uh_manoa         # CC0 colour materials and a sky image
```

```bash
campus-rover build-isaac --site uh_manoa --out out/isaac --scenario class_change \
  --time 2026-03-21T10:30 --sky partly_cloudy
```

```bash
campus-rover build-rover --out out/isaac/rover_v5.usda --site uh_manoa
```

Open `out/isaac/world.usdc` in Isaac Sim and bring `rover_v5.usda` in beside it. Both are Z up
and in metres, so no rescaling.

## What the campus stage carries

| | |
|---|---|
| Units | Z up, metres, origin recorded in the layer's `campus:originOffset` |
| Physics | a `PhysicsScene` with gravity, collision shapes per class, friction per class |
| Labels | a semantic label on every mesh and instancer, for Replicator |
| Traversability | `traversable` / `conditional` / `blocked` / `dynamic` on every prim |
| Materials | colour, relief and roughness where `fetch-pbr` has run; flat tinted tiles otherwise |
| Light | a dome light with a sky image, and a sun at Mānoa's real angle for the date and time |
| Crowds | one point instancer per prototype, with per-instance ids |
| Camera | a camera prim at the rover's own height and field of view (the rover file carries every camera of the rig) |

The sun is computed from the date, the hour and Mānoa's latitude, so `--time 2026-12-21T08:00`
is lit the way campus is lit on a December morning. Mānoa is inside the tropics: in June the
sun passes *north* of straight up, which the tests pin.

The browser page has a tone curve and a light meter fitted to UH's photographs (`docs/WORLD.md`,
"From light to picture" and "Exposure"). Isaac Sim draws with its own, so set its tone mapping and
exposure against the same numbers: a lawn in shade about a quarter as bright as the same lawn in
sun, and a middle brightness near 110 of 255 whether the picture is of sun or of shade.

## Varying it between episodes

```bash
./python.sh randomize.py --stage out/isaac/world.usdc --episodes 500 --out episodes.jsonl
```

(from `src/campus_rover/isaac_scripts/`, run with Isaac Sim's own Python.)

Each episode draws a date, an hour, cloud, rain and a crowd size, then sets the sun, the sky,
the wetness and polish of the hard surfaces, and how many people are out. **Only the look
changes.** Ramps, crossings, curb heights and path widths never move, because the rover has to
learn the campus, not one particular afternoon on it.

Surface wear lives here rather than in the stage on purpose: no data set records where the
cracks and polish are, so baking one version of them in would teach the rover a pavement that
does not exist (`WORLD.md`).

## The rover

`build-rover` writes an articulation from the measurements in `hardware/rover_v5`, not from
the CAD meshes: a physics engine wants a few exact convex shapes with the right masses and
joint axes, and the rover is mostly out of its own camera's frame anyway.

- Car steering at the front, both rear wheels driven, matching v5.
- Two steering joints, so the controller can set the Ackermann angles the two servos set.
- Rear swing arms with the travel the CAD sweep confirmed, sprung at the real rate.
- Rear wheel joints limited to the RobStride 00's continuous torque, 5 N·m each.
- Derived, not typed in: 2.08 m/s top speed and 131 N of push, which matches the build guide's
  "about 2.0 m/s loaded".
- **The cameras** are the `rig` in `camera.yaml`, one prim each under `/Rover/Cameras/`, where the
  CAD puts them: for rover v6.1 the four RealSense D435i (front, the two front corners aimed 70°
  out to the sides, rear), forward and left of the middle between the axles, at their height, yaw
  and 8° down tilt. With no rig, one camera faces the front from the front axle (`/Rover/Camera`).
  They sit under `/Rover`, not inside the chassis body, because the chassis is a scaled box: to
  have them ride along when the rover drives, attach them to the chassis in Isaac.

The drive is still v5's (RobStride 00, direct). Rover v6.1 drives the rear wheels through two
goBILDA 5203 at 60 rpm, 0.47 m/s at the top (`hardware/rover_v6/drive_check.json`); `RoverSpec`
does not carry that yet.

## What is still assumed

Written into the stage as `campus:massMeasured` and `campus:frictionMeasured`, and listed in
the `.json` written beside the rover:

- **Mass** is an estimate of 12.5 kg. Weigh the rover and pass `--mass`.
- **Tyre and surface friction** are placeholders, as `physics.py` has always said.
- **Curb height** is the 15 cm assumption: lidar cannot resolve it.
- **The cameras** are whatever `camera.yaml` says. For `uh_manoa` that is rover v6.1 as
  designed (the CAD's numbers, D435i fields of view), not yet measured on the built rover. A file
  still marked `placeholder` says so in both stages rather than looking certain.

## Why the look is good enough

The SidewalkBench benchmark found that navigation scores in plain procedurally-built scenes
track scores in photo-real scanned ones, and that what dominates is the *volume* of
sidewalk-specific training data: 50 hours took a model from 15% to 78% route completion, and
1,000 hours reached 87%. So the effort goes into geometry that is right and episodes that
vary, rather than into chasing a photograph.

## The moving crowd and traffic

With a `--scenario` and rigged people in the asset cache (`rigs.py`), `build-isaac` also writes
`living.usdc` (and a `living/` folder) beside `world.usdc`, which references it at
`/World/living`. It is the page's crowd, traffic and animals: the same walks, the same clip,
size, pace and backpack for each person, the same vehicle tracks and animal paths.

**Check this first on your PC.** Open `out/isaac/world.usdc` in Isaac Sim and press play. People
should walk with their legs moving (not glide in a T-pose or stand frozen), cars should drive
with turning wheels, and birds should peck on the lawns. Then drive the rover, with a contact
sensor on its chassis, into a standing person: the sensor should report a hit on that person's
`Collider` capsule. If the crowd is frozen and you built with `--living-clips clips`, rebuild
without it.

| | |
|---|---|
| Clock | 30 time codes a second; stage time is the page's `t`. `--living-seconds` (120) sets the length, after which it starts again with a jump |
| People | one UsdSkel asset per avatar; each animated person has a SkelAnimation that loops a clip at the pace that keeps their feet still |
| Clothes and bags | five dyes of each avatar's photograph beside the original (the nearest to what the person wears on the page), and a backpack on those who carry one |
| Limit | everybody within 80 m of a route is animated, or `--living-people N` nearest a route. The rest stand in their first pose, so the crowd is not thinner |
| Physics | animated people, vehicles, chickens and cats are kinematic rigid bodies; people a 0.25 m capsule, the others a box. Still figures have a static capsule; small birds have no collider |
| Out of sight | between two walks or drives a body is invisible and parked 100 m under the ground, so nothing hits it |
| Labels | `person`, `car`, `bicycle`, `chicken`, `cat`, `bird`, ... with `campus:traversability = dynamic` |

`--living-clips baked` (the default) writes ordinary time samples. `--living-clips clips` uses
USD value clips and is much smaller, but we found no NVIDIA documentation that says Isaac Sim
plays value clips on a `SkelAnimation`, so it is not the default.

`--no-living` gives the frozen crowd as before; so does a cache without rigged people. With the
living layer on, `agents_<scenario>.usdc` no longer holds the people or animals: they are in
`living.usdc`.

What differs from the page: nothing reacts. The page's walkers step round the viewer, its birds
take fright and its cars wait for people in their lane; here everything keeps to its timetable,
and a car can drive through a walker. Brake lights and the snap to the drawn ground are not
carried over. `randomize.py` does not yet thin this crowd.

Not yet tried in Isaac Sim (it needs a GPU); checked with `pxr` only.
