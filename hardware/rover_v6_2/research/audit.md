# What is wrong with the v6.1 parts that stay in v6.2

Written 2026-12-16. Scope: the 173 solids of v6.1 that v6.2 keeps. Left out: 50 solids of the old rear drive (arms, shocks, pivot brackets, motor mounts, wheel inserts, hubs, shafts) and 29 of the old 48 V bay.

Words used once: a *T-nut* is a nut that sits inside the slot of the aluminium rail. *Grip* is the thickness a screw clamps. *Nyloc* is a nut with a nylon ring that stops it coming loose.

How it was checked: every number marked **measured** comes from the solids in `rover_v6/model/campus_rover_v6.FCStd`, read with build123d. Items marked **estimate** were not measured. "v4", "v5", "v6" mean the guides and scripts in `hardware/onshape_archive/v4`, `rover_v5`, `rover_v6`.

Companion files: `inventory.json` (every part that stays, what holds it) and `fasteners.json` (one screw list).

## A. Must fix before building

| # | Problem | Evidence | Fix |
|---|---|---|---|
| A1 | **The four deck posts cannot be bolted down.** Each has one foot screw and one top screw, and its own gusset stands straight over both holes. The posts carry deck beams 2 and 3. | Measured, all four posts. Foot hole runs z 153.1 to 162.1, then solid plastic to 181.1 on the same axis. Top hole 234 to 242, solid from 214 to 234. An M5 head hits 105 mm3 of gusset at the foot and 125 mm3 at the top. v4's own tool check (`build4.py`) leaves out the part being bolted, so it never saw this. | Move the gusset off the screw axis, or use two gussets 12 mm apart with the screw between. Check an M5 head (8.5 mm) and a hex key against the post itself. |
| A2 | **67 of the 80 printed parts that stay have no print file.** Also the two bumper bar halves and the splice, which are marked as bought but are printed parts. | Counted: 3 of those are in the 67. v5 line 103 says "All files are in print/ and laser/", but those folders are not in the repo. v4 `rover_v4.py` cannot be run: it needs `ref/*.step` files that are not there. About 4,300 cm3 of plastic, 5 to 6 kg of PETG (estimate). | Export them all from the model, turned for printing. List in section D. |
| A3 | **The four bay tiles in the model have no nut pockets.** Exported as they are, nothing can be fastened to the bay floor. | Measured: only round 3.3 mm holes. `design_v5.py` line 250 cuts the pockets only when called with `for_print=True`. | Make the tiles with `tile(name, for_print=True)`, not from the model. |
| A4 | **Nothing keeps the lid's hinge pins in.** | Measured: the model draws M5x40 in a hinge 44 mm long (y 68 to 112). The screw ends inside, so no nut fits, and the bore is a 5.5 mm clearance hole. | 2x M5x50 with nylocs. |
| A5 | **The front floor panels do not lie flat on a 256 mm bed.** | Measured: `floor_FL` and `floor_FR` are 285 x 245 x 10 mm. No flat angle fits. They fit only standing on edge across the diagonal (208.6 x 207.4 x 245 mm). v6 line 359 says only the four hood sections need 256 mm; that is true for v6's own files only. | Split each in two with the same bolted rib the centre seam uses. |
| A6 | **The charge socket has nowhere to come out, and its plate has nothing to hold it.** v5 lines 114 and 235 place it "inside the old C14 cutout". There is no cutout. | Measured: `tub_RL` is solid there, 2 mm thick inside a 4 mm frame. The plate has no holes in the model, and it covers the two rain hood screws (y 55 and 95, z 225). | Redraw the wall, plate and socket together once the v6.2 charger is chosen. Let the two rain hood screws hold hood, wall and plate. |
| A7 | **34 T-nuts must go into the rails before the floor does, and v5 says the opposite.** v5 line 184: drop the nut in "from below". The floor is a 4 mm sheet lying on the slot, with 5.5 mm holes. | Counted: tub flange 14, shock tower feet 8, deck post feet 4, tiles 8. | Put it in the build order: nuts in, floor down, start every screw before tightening any. |
| A8 | **There is no build order, screw list or drawing for the body.** The printed body (6 floor, 6 tub, 6 hood sections) exists only as solids. v5 and v6 say "keep it". The v4 build order is for a folded plastic-sheet body that no longer exists. | v6 line 14, v5 lines 42 and 43, v4 README from line 166. | Section E gives an order that works. |
| A9 | **The front axle and steering are on no buy list.** v5 line 43 says keep them. You have none of it. | Missing: 2 servos, 2 servo horns (30 mm), pushrods and ball links, 2 front wheels, 2 stub axle bolts, 4x 608ZZ, kingpin bolts, 2x 6001-2RS, 12 mm rod 293 mm, 4 collars, 2 rubber stops. Also all the 2020 rail (4.91 m), 16 brackets, 2 latches, 4 glands, 2 bumper switches and springs, fan, E-stop, tote. | Use `inventory.json` as the list. |
| A10 | **The tote is an empty box, not a product.** The guides and the side camera pods are drawn round 544 x 376 x 226 mm. | v6 line 432: "still a placeholder". | Choose the tote first, then print the guides. |

## B. Should fix

| # | Problem | Evidence | Fix |
|---|---|---|---|
| B1 | **Wrong screw lengths in the v5 list.** | Slot depth measured at 6.2 mm. Tower feet: 10 mm grip, v5 x14 gives about 2 mm of thread. Post feet: 10 mm grip, v5 x18 hits the bottom of the slot before it clamps. Tower tops: 6 mm grip, v5 x10. Tiles on a rail: 8 mm grip, v5 x12. | x16, x16, x12, x14. |
| B2 | **The strips and battery stops do not match the 15 mm grid.** v5 line 219 says any size works. | Measured: battery stop slots are 24 mm apart, so only one can take a screw and the stop can turn. Strip ends are (length - 10) apart, so only lengths 40, 55, 70, 85, 100, 115 mm take both screws. IMU (50) and PCA9685 (36) do not. As drawn, none of the 4 stops and 2 of the 4 strap loops lie over a grid hole. | Stops: slots 30 mm apart. Strips: length = multiple of 15, plus 10. |
| B3 | **Two lengths are given for the front stub axle bolt.** v4 README line 103: 4-1/4 in. `rover_v4.py` lines 398 and 441: 4-1/2 in. | Measured stack: the 4-1/4 bolt ends 0.3 mm past the nut, so the nylon ring does not grip. The 4-1/2 bolt clears the C-hub by 1.2 mm at full lock. | 4-1/2 in, with 2 to 3 mm ground off the end. |
| B4 | **Four open holes in the hood roof, above the electronics.** | Measured: 4.4 mm holes at x -217 and -273, y 15 and 79, left from an old GPS tray. The existing `hood_RL.stl` has them too. | Fill them before printing. |
| B5 | **The old shock openings are still in the rear floor.** | Measured: x -228 to -164, y 150 to 200 on each side, about 12 cm2 each, right beside the wheels. | Close them in the new `floor_RL` and `floor_RR`. The rear towers now only hold deck beam 1 and could be plain posts. |
| B6 | **The rain hood floats 2 mm off the wall, and its flap has no hinge pin.** | Measured: hood back at x -347, wall at -345. The old socket flange filled the gap. Flap bore 3.4 mm, 66 mm long, no pin in the model or any list. | Add 2 mm to the hood's back. M3x70 with a nyloc, left loose. |
| B7 | **Bumper: bolts, springs and a wrong length.** | Splice: 4 holes, 26 mm grip, no screws on any list: M4x35. Guide rods: v4 says M5x70, but the hole in the bar ends at x 364.7, 66.7 mm from the block: use M5x65. Return springs (12 mm gap) are not drawn or listed. | As stated. The lever sits 0.5 mm behind the bar: leave room to adjust the switches. |
| B8 | **Tile screws stand 2 mm proud under parts that sit on them.** | Measured: the sink is 3 mm deep, 9.2 mm wide. An M5 socket head is 5 mm tall. It lifts the PCA9685 strip at (263, 72). | The tile is only 5 mm thick, so it cannot be sunk deeper. Keep strips off the 14 tile screws. |
| B9 | **No latch is named.** | Tub and hood have 3.4 mm holes 16 mm apart at y 82 and 98. The drawn latch has no holes. | Buy a small draw latch first, then set the holes to it. |
| B10 | **Boards float over their strips.** IMU and level shifter sit 3 mm above with nothing between. | Measured. | Nylon standoffs, in `fasteners.json`. |
| B11 | **The documents assume a Jetson Orin Nano.** | v6 lines 5 and 64. Board size, 86 x 58 mm holes, four USB-A ports, JetPack 6, I2C bus 7, 25 W mode. | Rewrite for the Xavier you have. A 105 x 105 x 65 mm AGX Xavier box fits in the same place with 6 mm under the deck beams (size is an estimate). |
| B12 | **v6.2's own steering check stops at 30 degrees.** | `assemble_v6_2.py` sweeps -30 to +30. The horn stops are at +43 and -26.5 (`rover_v4.py` line 306). | Sweep to +43. My run found no clash, see section C. |

## C. Cosmetic, and what checked out fine

Cosmetic:
- 22 floor holes have no part (old layouts), and `tub_ML` and `tub_RL` each have one old USB hub hole at z 257. Tape or fill them: they let water in.
- Each tote guide is held by one screw, so it can turn until the tote is in.
- Model names differ from lists: v6's parts list calls the D42V55F7 "7 V", v5 says 7.5 V.
- v5 line 210 says tote guides "as in v4.4". v4.4 had a folded bin and no guides.
- The body walls are 1.2 mm thick (measured, tub, hood and floor). Set exactly three 0.4 mm walls. Drill and tighten gently, with washers on both sides.
- `hood_FL` and `hood_FR` have a closed hollow behind the latch keeper in the model. The existing print files fill it. The keeper screws do not reach it.

Fine:
- **Overlaps:** 385 pairs of neighbours tested over the whole v6.1 model. The only overlap was the old left wheel shaft in its two bearings, now gone.
- **New v6.2 drive against what stays:** it touches only `floor_RL` and `floor_RR` (28 mm3 of rib at x -205, inside the notch the v6.2 script cuts) and the rails where the two bolts go through. Left side tested, right is its mirror. The tie beam was not in this test.
- **Steering:** wheel, knuckle and axle turned to -26.5, -13, 0, +20 and +43 degrees with the axle rocked -3.5, 0 and +3.5 degrees: no clash. The pushrods and horns were not swept.
- **Lid:** opened 3 to 110 degrees with pods and cameras on: no clash.
- **Screw holes:** 217 joints tested for head and key room against every part, the part itself included. Of the parts that stay, only the deck posts (A1), the rain hood screws (A6) and tile screws under parts (B8) failed.
- **Tests:** `tests/test_hardware_v6.py`, 19 passed. They do not cover anything in section A.
- **Print size:** every other part that stays fits 256 mm. The 6 hood and 4 corner tub sections (230 x 245 x 201) do not fit a 220 mm bed and leave 5.5 mm a side on a 256 mm bed, so use a brim under 5 mm.

## D. Printed parts with no print file

floor_FL, FR, CL, CR, RL, RR; tub_FL, FR, ML, MR, RL, RR; hood_ML, MR; tile_T1 to T4; deck posts (4); shock towers (4); C-hubs (2); knuckles (2); pivot hub; rod supports (2); tote guides (4); bumper blocks (2); bumper bar halves (2); bumper splice; rear fenders (2); hinge leaves (4); battery stops (4); strap loops (4); strips for IMU, level shifter and PCA9685 (4); fan plate; intake and exhaust grilles; rain hood; flap; charge socket plate; E-stop backer. Total 67.

## E. A build order that works

1. Cut the 2020: 2x 640, 4x 429, 4x 360, 1x 472 mm, plus v6.2's tie beam. Drill the side rails for the drive block.
2. Bolt the ladder frame. Measure both diagonals, then tighten.
3. Bench: pivot hub and C-hubs on the axle beam, bearings, kingpins, knuckles, wheels, servos. Centre the servos before fitting the horns.
4. Rod supports under the cross rails. Slide in the 12 mm rod through collars and bearings. Bumper blocks, switches and rods.
5. v6.2 rear drive blocks and tie beam.
6. Load the 34 T-nuts into the top slots. Floor panels down, centre seam bolted from below.
7. Tub sections, bolted to each other, then to floor and rails. Fenders, grilles, fan, rain hood, hinge leaves, latches.
8. Towers and posts, finger tight. Tiles. Bay electronics. Then deck beams (a 200 mm tile does not pass between them), square, tighten.
9. Hood on the bench: seams, pods, cameras, E-stop, hinge leaves. Fit to the tub with the M5x50 pins. Tote guides, tote.

## F. Tools nobody lists

Hacksaw or chop saw, file, drill with 3.4, 4.5 and 5.5 mm bits, vice with flat jaws (bearings), hex keys 1.5 to 6 mm and 3/16 in, two 3/4 in spanners, 13 mm spanner, 5.5, 7 and 8 mm nut drivers, square, calipers, crimper, soldering iron, multimeter.
