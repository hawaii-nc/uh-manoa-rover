# A campus where things happen

The owner, 2026-12-23: "like the people in it. there is no movement and nothing really happens.
the detailed things that are in real life but not here are making it bad."

The buildings, ground and light are measured and dressed. Everything that lives was a frozen
statue: people posed once and baked into one mesh, cars that never drive, trees in dead air. This
is the plan to change that, and the record of what is done. Work from the first open box.

## Plan

- [x] **1. The hook.** `viewer/living/<name>.js` modules on one clock (`living` in
  `explorer.html`), data in `data.json` under `living`. `?t=12.5` holds the clock for a picture,
  `?living=0` switches everything off, `?crowd=0` or the *Crowd* button only the people.
- [x] **2. People with skeletons.** `rocketbox_rig.py`: Rocketbox avatars with their skeleton and
  a set of clips (walk, stroll, fast walk, stand, look round, talk, listen, laugh, text, drink,
  sit). MIT. In the asset cache, never committed.
- [x] **3. Where they go.** `motion.py`: every walker the crowd model puts on a path gets a whole
  walk, from one building's door to another's along the surveyed network, so that at time 0 the
  crowd is exactly the scenario's and it stays that dense. Cyclists, skaters, wheelchair users
  and carts the same, never on stairs. Nobody rides through a hall inside a building
  (`indoors`), and no walk goes through a wall that is drawn (`Walls`: every wall cut at chest
  height). UH's survey has passages through buildings that no photograph shows, so those walls are
  shut in the model; whoever the scenario has behind one is left out and counted (`behind_walls`).
- [x] **4. People in the page.** `living/crowd.js`: feet that do not slide, knots of people who
  talk, sitters who look round, people who make room for the rover. The page opens on foot where
  the most is going on (`explorer.opening_view` counts it along the routes), not from the air.
- [x] **5. Traffic.** `roadmotion.py` + `living/traffic.js`: cars that drive the mapped roads in
  their lane, slow at crossings, wheels that turn; TheBus and the Rainbow Shuttle call at UH's
  mapped stops. Speeds, one-way streets and right of way are assumptions: no layer has them.
- [x] **6. Wind.** `living/wind.js`: crowns, fronds, grass and flags in the trade wind; clouds
  that drift and shade the ground, their lumps cut out of the same field in slices 80 m apart and
  lit by the sun. Direction and mean speed are the airport's (ENE, 4.6 m/s);
  how far a branch moves is an assumption.
- [x] **7. Animals.** `wildlife.py` + `living/animals.js`: mynas, doves, bulbuls, cardinals, plovers
  in their months, egrets, white terns overhead, chickens and a few cats. Species from published counts;
  how many stand where is an assumption.
- [x] **8. The same in Isaac Sim.** `usd_living.py`: `UsdSkel` people, time-sampled vehicles and
  animals from the same tracks, with colliders the rover can meet; `randomize.py` thins them for
  an episode. Checked as USD only: nobody has opened it in Isaac Sim yet.
- [x] **Sound.** `living/sound.js`: wind, steps, voices, cars and birds, made in the browser; off until
  the person presses *Sound*. Nobody has listened to it with real ears yet.
- [x] **9. The missing small things.** UH's photographs against the page, ranked by how often a
  thing stands beside the routes, and the top of that list built (`streetkit.py`): towers, bins by
  type, Biki docks, banners, mopeds, fences and parking lines. Left out: wheel stops, which no
  layer has, and a yellow pipe rail (1049_02) no source places within 2 m.

## Rules here

Positions come from data: people on the surveyed network, doors where UH maps them, cars on mapped
roads. How many people comes from the crowd model. What nobody measured (a person's pace, the wind
in a crown, when a bird takes off) is a named assumption in the module that uses it.

## The contract

A page module exports `async function start(ctx)` and returns `{ update(t, dt, eye) }` or null when
its data is missing. `t` is the campus clock in seconds; everything drawn follows from `t`, so the
same `t` gives the same picture. `ctx`: `THREE`, `scene` (a group for moving things), `world` (the
loaded world), `D` (`data.json`), `groundAt(x, z)`, `loadFile(spec)` (a
scene), `loadGltf(spec)` (with its `animations`), `adopt(root, receive)` (gives
meshes their label and rover-class materials; name a mesh `group|class|material`), `q` (the URL's
options), `rover()` (where the viewer stands: `{x, y, z, on}`).

`D.living` (page coordinates: x east, y up, z south, metres; heading 0 = +x, turning left):

    { "rigs": {"files": {"female_adult_01": <file or list of packed parts>}, "info": <rigs.json>},
      "rides": <file: ride_bicycle_0..., one mesh each>,
      "people": [{"act": "walk", "rig": "female_adult_01", "seed": 7, "bag": 1,
                  "pts": [dx, dy, dz, ...], "speed": 1.3, "at": 41.2, "gap": 6.0}, ...],
      "vehicle_models": <file>, "vehicles": [{"model": ..., "t": [...], "pts": [[x, y, z]...]}],
      "animal_models": <file>, "animals": [...] }

A person's `pts` are whole centimetres, each point the step from the one before. `act`: `walk` (moves along `pts` at `speed`; `at` = metres along at t = 0; out of sight for `gap`
seconds at the end, behind the door, then again from the start), `stand`, `talk`, `sit` (one point
and a `yaw`), `ride`, `skate`, `wheel`.
