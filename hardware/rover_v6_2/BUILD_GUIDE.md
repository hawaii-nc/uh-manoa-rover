# Rover v6.2 build guide

Four-wheel campus rover that carries groceries. Springs on all four wheels, metal lid hardware, plywood electronics board, 3D printed floor and body.

**Not built yet.** Everything is drawn, checked for parts hitting each other, calculated, and driven in a physics simulation. Nothing has been printed, loaded or driven for real.

| File | What it is for |
|---|---|
| [PARTS_LIST.xlsx](PARTS_LIST.xlsx) | What to order, stage by stage: metal sizes, screws, wood, prints, wires, and what connects to what |
| [ORDER_STAGE_1.md](ORDER_STAGE_1.md) | **Start here to buy.** Stage 1 store by store: part numbers, quantities, prices and stock checked 17 Dec 2026, shipping to Hawaii, which laser shop, and what to print first |
| [PRINT_GUIDE.html](PRINT_GUIDE.html) | Open in a browser. A picture of every part the way it sits on the printer |
| [print/](print) | The files to print: `bambu/` opens in Bambu Studio, `plates/` is one STL per plate, `parts/` is one STL per part |
| [rover_3d.html](rover_3d.html) | Open in a browser. Pull the rover apart, move the wheels on their springs, tap a part. "Colour by what to buy" shows bought, cut and printed parts |
| [driving_test.html](driving_test.html) | Open in a browser. The physics simulation: 102 runs over concrete, bricks, grass, gravel, ramps, lips and curbs with 0 to 30 kg |
| [wiring_diagram.html](wiring_diagram.html) | Open in a browser. Every wire, pin and fuse. Tap a part or a wire, or follow the build steps with the meter checks. Newer than the Wiring tab in the workbook: where they differ, follow the page |
| [autonomy_test.html](autonomy_test.html) | Open in a browser. The path planners driving the physics rover along stretches of the UH Mānoa map with people walking the campus walkways, and through practice paths |
| [autonomy/AUTONOMY.md](autonomy/AUTONOMY.md) | How the rover can find its way, what runs on the Xavier, and how to train the learned parts |
| [sim/](sim) | The physics model and the driving tests (MuJoCo, built from the CAD) |
| [images/](images) | 12 labelled pictures |
| [laser/](laser) | Plate drawings for the laser shop |
| [wood/](wood) | Full-size drill template and cutting plan for the plywood |
| [model/campus_rover_v6_2.step](model/campus_rover_v6_2.step) | The whole model for FreeCAD, Fusion or Onshape |
| [research/](research) | Where the prices, sizes and load numbers come from |

## How the springs work

![Wheels up, standing, hanging](images/05_how_the_springs_move.png)

**Back.** Each wheel sits on its own arm: three flat aluminium plates with the motor bolted inside. The whole arm swings on a 12 mm steel rod and pushes up on two springs. The motor moves with the wheel, so nothing flexes between them.

**Front.** The two front wheels share one beam. It rides on two springs, and it can rock side to side and tip up and down. A slotted plate at the front keeps it from twisting.

**Wheels.** All four are the same AndyMark am-4189, 6 in, air filled, so one spare fits any corner. At the back a hex hub drives it. At the front it rolls on a 1/2 in bolt through two R8-2RS ball bearings pressed into the wheel's own bearing pockets, with a short aluminium tube between their inner rings so the nut can be done up tight and the wheel still spins. Pump them to 25 psi.

**Travel.** With 20 kg on board the front wheels can move up 19 mm and the back wheels 22 mm. A rubber stop takes over for the last 3 mm, so the springs never squash flat on a normal bump. All four drop 12 mm when they hang. The body stays level because front and back sink the same amount.

## What is bought, cut and printed

| Part | Made of |
|---|---|
| Lid hinges, latches, lid stays (the straps that stop the lid) | Bought, metal |
| Board under the electronics, strips round the battery | 15/32 in plywood |
| Motor arms, steering plates, axle plates | Laser-cut aluminium, 1/4 and 1/8 in |
| Frame | 20 mm aluminium extrusion |
| Floor, body, lid, deck posts, camera mounts, knuckles, servo brackets, spring seats | 3D printed in PETG |

The printed floor carries no groceries. The crate sits on metal beams, the beams stand on posts, and the posts bolt to the metal frame. The floor closes the bottom and keeps dirt out.

## Printing

31 plates, 72 pieces, about 229 hours and 5.2 kg of PETG. All 31 went through Bambu Studio without a warning.

- **Files are set up for a Bambu A1.** With another model, open the file and pick your printer before slicing. Every plate fits a 256 x 256 mm bed. An A1 mini is too small.
- **Use PETG, not PLA.** PLA goes soft in a closed box in the sun.
- **Do not turn the parts.** The layers run the way each part is pulled.
- **Print P01 first** (the spring feet, for stage 1). It takes about an hour and shows whether your printer's holes come out right.
- **Wait with three plates** until you have the part in hand: P02 (measure the steering servo), P03 (the main key) and P22 (measure the crate).

## What it can carry

**Aim: 20 kg of groceries, about 45 kg in all, on paved paths.** Calculated by hand, so treat it as a target until the proof test passes.

- **Lips:** up to 13 mm (1/2 in). **Never off a curb**, and it cannot climb one.
- **Ramps:** 8 % (a normal wheelchair ramp) is fine. Stay under 10 % when wet, or the tyres may slip while braking.
- **Speed:** 0.45 m/s, a slow walk. The controller is set to that; it slows to about 0.33 m/s in the tightest turn so the outside motor can keep up.
- **Keep heavy things low and in the middle.** The hand sums said it tips sideways at about 30 degrees. The simulation says 44 degrees with 20 kg low and centred, and 36 with a tall load to one side.
- **Grass:** flat grass is fine. A grass bank of 10 % is not: the back wheels spin.
- **Holes:** a 25 mm deep pothole stops it with 30 kg on board.

The closest margins, where 1.0 means no margin left:

| What | Margin | What it means |
|---|---|---|
| Braking down a wet 15 % slope | 0.9 | It slides. Keep off slopes like that when wet |
| Springs squashed all the way | 1.1 | The rubber stops take over at this point |
| Steering over a 13 mm lip | 1.5 | Go over lips slowly |
| Steering stop screw, one front wheel hits hard | 1.5 | Check it after any crash |
| Rear bearings, 35 mm drop | 1.6 | Why it must not go off curbs |

**Proof test, before any real groceries:** 30 kg on it, standing still, for 10 minutes. Then one slow lap with 25 kg over a 13 mm lip. Look for white lines on the prints, check the front beam with a straight edge, and retighten every T-nut (the sliding nut inside the rail).

## What the simulation showed

[driving_test.html](driving_test.html) has every run. 94 of 102 passed. With 20 kg:

- **Surfaces:** concrete 0.45 m/s with 0.62 A in each motor (the limit is 4.5 A); bricks and asphalt the same speed; gravel 0.37 m/s, the steering servos at 4.5 of their 5.4 N m.
- **Lips:** over a 13 mm lip the front wheel takes a 242 N peak. The hand sums used 260 N, so the parts were checked for more than this.
- **Ramps:** up 8.3 % and 15 %, wet or dry, and down 8.3 %: all pass with up to 30 kg.
- **Bumps:** a 20 mm lip, a 30 mm root and a 25 mm hole pass with 20 kg.
- **Stop button:** on the flat it stops in 5.6 cm. Down an 8.3 % ramp it stops in 9.4 cm, then creeps at 3.3 cm/s, because the stop only brakes the motors, it does not lock them.
- **Curb:** at a 150 mm curb the front bumper hits first and the rover stalls against it with the motors at their 4.5 A limit; it never climbs. The bumper switches tell the Jetson, which must then stop the motors.
- **Loads to one side, tall loads:** all pass.

The 8 that failed: the 10 % grass bank at every load (wheels spin), the 25 mm hole with 30 kg (stuck), and the stop button on a wet 15 % slope (creeps on at 6 to 14 cm/s). None of these is a place it should be sent: keep the route planner's slope and curb limits.

Changing the tyre stiffness from 50 to 130 N/mm did not change which tests pass. Grip, rolling drag and tyre stiffness are typical figures, not measured; see the page for what that means.

**On the UH Mānoa map.** [autonomy_test.html](autonomy_test.html) puts the path planners and this physics rover on stretches of the campus as the map project surveyed it, with people walking the campus walkways in the numbers its crowd model gives for class change, midday, afternoon and Sunday morning, some in groups, on phones, on bikes and skateboards, in wheelchairs. The plain search planner with its guard got there on 47 of 48 campus test stretches and never drove into anyone there; with the physics rover, 15 of 16 (it brushed the edge of a steep grass bank once, at 0.1 m/s). The routes the map project plans (A, B and the full trip) are blocked today under its own rules, by two short steep stretches on the way from Holmes Hall to Campus Center, an unconfirmed crossing and a closure: details and what to measure in [autonomy/AUTONOMY.md](autonomy/AUTONOMY.md).

## Power

| | |
|---|---|
| Battery | 12.8 V LiFePO4 (a lithium type that is hard to set on fire), 20 Ah |
| Run time | about 4.5 h with a Xavier NX, 3.6 h with an AGX. The 30 Ah battery gives 6.7 and 5.4 h |
| Jetson | Plugs straight in. Both Xaviers accept 9 to 20 V. Fuse: 5 A, because the plug is rated 5 A |
| Which Xavier? | AGX is a 10 cm block with a big heatsink. NX is a flat open board with a small fan and four USB-A ports |
| Motors | 15 A fuse, limited to 4.5 A each in the controller |
| Steering | Separate 7.4 V supply |

Both Xaviers stop at JetPack 5.1.x. JetPack 6 will not install.

## Build order

The "What connects to what" tab has all 54 steps with the screws for each. These are the places where the order matters.

### 1. Rear drive
1. Order the laser-cut test strip first and press a bearing and a plastic sleeve into its holes. If the best fit is not the size in the drawing, tell the shop.
2. Press the bearings and sleeves into the plates before anything is bolted together.
3. Tighten the motor screws before the coupler goes on. It covers them.
4. Leave 7 mm between coupler and motor plate. Pushed all the way on, it will not reach the bearing.
5. Spring feet go on the bolts while you stack the plates. They must turn freely.
6. Spin the shaft by hand while you tighten the long bolts. If it drags, loosen and try again.
7. The wheel goes on last. Then run it at 12 V on the bench.

### 2. Frame and rear springs
1. Measure both diagonals of the frame. Equal means square. Then tighten.
2. Spring caps and rubber stops go under the rails before the arms.
3. Put supports, washers, arm and rod together on the bench, then bolt the supports to the frame.
4. Push the wheel down to its stop and drop the springs in.

### 3. Front axle, steering, springs
1. Press the small bearings into the kingpin plates before the plates go on the beam.
2. Order of the stack: plate, shim, beam, shim, plate.
3. Centre the servo before its arm goes on. Drill the arm's end hole to 3 mm.
4. Before the springs go in, rock and tip the axle by hand. It must move freely, and both wheels must steer to both stops.
5. Do the 30 kg standing test here, with the weight on the bare frame over the middle.

### 4. Floor, power, electronics
1. Drop 38 T-nuts in the top slots before the floor covers them.
2. Screw the electronics to the plywood at a table, then bolt the board in.
3. **Leave 50 mm of slack in every wire that goes to a wheel.** The motors and servos move now.
4. Wire with every fuse out except the main one, wheels off the ground.
5. Test the stop button first: both relays must click.
6. Follow [wiring_diagram.html](wiring_diagram.html): it has every wire's size, fuse and end, and a meter check after each step. The one wire that must never have a switch or fuse in it is the controller's battery minus to the ground bar.
7. Set up the RoboClaw from a laptop before the wheels go on the ground: the page lists every setting. Set idle mode to electric braking, or with the key pulled while rolling the spinning motors can keep the relays held in.
8. Measure 12 to 14 V at the Jetson plug, centre positive, before it goes in the Jetson.
9. Set the servo supply to 7.4 V with a meter before a servo is connected.
10. AGX only: set jumper J514 to 3.3 V.

### 5. Deck and body
1. Electronics must be in and tested before the deck beams close over them.
2. Keep the post screws finger tight until the beams are on.

### 6. Lid, cameras, crate
1. Hinges: body half first, then close the lid and fit the lid half.
2. Latches: fit the strikes with the lid shut.
3. Fit both lid stays before you open the lid all the way. Without them it bends its hinges.
4. Nothing taller than 240 mm fits under the lid.

## Safety

- Pulling the main key turns everything off. The stop button cuts the motors and leaves the Jetson on.
- **Stopped is not parked.** On a ramp with a load it can creep. Put a rubber wedge behind a wheel.
- The main fuse sits within 18 cm of the battery. Do not run it without one.
- Charge in LITHIUM mode only, and pull the main key before you plug the charger in.
- Keep fingers out of the springs and arms while anyone is loading it.

## Check before you order

- **Ask Bioenno two things:** may the battery lie on its back, and what size are its terminals? Neither is published.
- **Servo:** its hole spacing is not published. The bracket is drawn for 40 x 20 x 40.5 mm with holes 49.5 x 10 mm apart.
- **Laser price:** stage 1's plates and test strip are $169.17 at SendCutSend (quoted 17 Dec 2026, see [ORDER_STAGE_1.md](ORDER_STAGE_1.md)). The stage 3 plates are still my estimate until they are uploaded.
- **Cameras:** the mounts are drawn for four D435i, as in the v6 files. `docs/REALISM_PLAN.md` in this repo says one D435i and two T265. A T265 is a different shape and will not fit.
- **Camera height:** the body now moves on the springs, up to about 20 mm down and 12 mm up, so the cameras do too. Read the height from the motion sensor or allow for it in the software.
- T-nut grip, bump forces and wet friction are estimates. The proof test settles them.

## What changed from v6.1

| Was | Problem | Now |
|---|---|---|
| Printed cradle holding each motor | It flexed, and the wheel hung off the motor's own shaft | Three aluminium plates. Two bearings carry the wheel, the motor only turns it |
| Rear shocks on the printed arms | They went with the arms | Two steel springs per wheel and a rubber stop |
| Printed front hubs on a 2020 beam that rocked but had no springs | Could crack or bend with 20 kg on board | Upright 2040 beam, aluminium plates, two springs |
| Printed steering stops | Snapped at about a third of the servo's push | Steel screws |
| Printed lid hinges | You asked for metal | Stainless hinges and latches, bought |
| Printed grid tiles under the electronics | You asked for wood | One plywood board |
| 48 V battery with converters | Costly, and one failure could leave it unable to stop | One 12.8 V battery wired through fuses, two-relay stop |
| Jetson Orin Nano | You have a Xavier | Fits an AGX Xavier or a Xavier NX |

## Remaking the files

```
export ROVER_V6_2_WORK=~/UHMANOA/out/rover_v6_2_work/v62
python cad/assemble_v6_2.py        # the model, plus checks: overlaps, spring travel, steering, lid
python cad/looks_v6_2.py           # the bought parts drawn as they really look (for the STEP file, pictures and 3D page)
python cad/loads_v6_2.py           # load numbers
python cad/print_v6_2.py           # STL files and Bambu plates
python cad/print_guide_v6_2.py     # PRINT_GUIDE.html
python cad/export_v6_2.py          # laser, wood and STEP files
python cad/wood_v6_2.py            # drill template and cutting plan
python cad/images_v6_2.py          # pictures
python cad/make_parts_list.py      # the workbook, checked against the model
python cad/page_v6_2.py            # the 3D page
python cad/cad_to_sim.py           # hand the model to the simulation
python sim/run_tests.py            # the driving tests
python sim/replay_page.py          # driving_test.html
python wiring/build_wiring.py      # wiring_diagram.html, then: node wiring/test_wiring.mjs
python autonomy/train_planner.py   # the learned planner on practice worlds (about an hour)
.venv/bin/python hardware/rover_v6_2/autonomy/manoa_export.py   # from the repo root: the campus map, walkways and crowds for the next lines
python autonomy/train_planner.py --manoa   # the same planner, going on learning on the campus
python autonomy/people_check.py    # do the campus people walk like people
python autonomy/evaluate.py --manoa 48     # score the planners on campus test places
python autonomy/evaluate.py 100    # and on practice worlds
python autonomy/drive_physics.py --manoa 16   # the planners driving the physics rover on campus
python autonomy/drive_physics.py   # and on practice worlds
python autonomy/replay_autonomy.py # autonomy_test.html
```

No Blender needed. FreeCAD is installed on this Mac but needs a first open by hand before it will run.
