# Chassis, steering and body: parts to buy for rover v6.2

> **Newer than this report:** hinges, latches, springs, rubber stops, the plywood board and the front axle parts were picked later. `PARTS_LIST.xlsx` wins where they differ.

Prices and stock as seen 2026-12-16. Units are mm unless stated. The rear drive module is in `drive_parts.md`; electronics are not here.

**Page opened** means I read the product page. **Search result only** means the price came from a search listing and the page was not opened. **Not confirmed** means no product was checked. Amazon pages were not opened. Nothing has been built or test fitted.

First-choice parts with a price add up to about **$426** before shipping. 18 lines have no price and are not in that sum.

> **The front axle changed after this list was first written.** Rows marked REPLACED below are not to be bought. The new parts, and the new servo choice, are in "Front axle upgrade" at the end.

## Problems found in the model

1. **Two corner brackets cannot be bolted.** Brackets 13 and 15 sit at x 315 to 335, but the long rails end at x 320. Use the one inner bracket at each front corner plus the floor screws, or add a flat L plate under each corner.
2. **The C-hub top bolt hole is closed** by 1 mm of plastic (x 190, y +-204, z 111 to 112). Drill it through or fix the CAD.
3. **Keep all four shock towers.** They also hold up deck beams 1 and 4. If the rear pair goes with the shocks, deck beam 1 has nothing under it (plain posts would also do).
4. **Hood hinge pins must be M5 x 50,** not the M5 x 40 in the guide. The knuckles span 44 mm.
5. **The tallest tote is about 240 mm.** The emergency stop's contact block hangs down to z 507.6 and the deck is at z 262. 244 cleared and 269 hit.
6. **Corner brackets must have 20 mm legs.** 28 mm legs cut into the printed floor at every corner.

## 2020 cut list

| Length | Qty | Use |
|---|---|---|
| 640 | 2 | long side rails |
| 429 | 4 | cross rails |
| 360 | 4 | deck beams |
| 472 | 1 | front axle beam: **REPLACED by a 2040 x 472** |
| 416 | 1 | rear tie beam (new) |

12 pieces, 5,324 mm in total. I checked the first four lines against the model and the tie beam against `cad/drive_v6_2.py`. I found no other 2020 piece.

**First choice:** order them cut from MISUMI, $87.80 for all 12 plus freight. No sawing, and the ends are square.

**Cutting from bars** (3.2 mm saw cut allowed): five 48 in (1219 mm) bars.

| Bar | Cuts | Used, with saw cuts | Left |
|---|---|---|---|
| 1 | 640 + 416 | 1062 | 157 |
| 2 | 640 + 429 | 1075 | 144 |
| 3 | 472 + 360 + 360 | 1202 | 17 |
| 4 | 429 + 360 + 360 | 1159 | 60 |
| 5 | 429 + 429 | 864 | 355 |

Bar 3 only just fits a true 1200 mm bar (1198.4 with no end trim). 1000 mm bars waste too much (7 needed). Cut the four 429 pieces with a stop so they match within 0.3 mm; they set the frame square. Cut 416 last and fit it between the drive plates (0.15 mm clear each end).

**Slot:** 6 mm slot, M5 nuts. The 80/20 brand 20-2020 profile has a different slot and needs its own nuts.

## M5 T-nut count

| Where | Count |
|---|---|
| 14 corner brackets | 28 |
| Tie beam ends, 4 brackets | 4 |
| Motor plate brackets to the x -280 cross rail | 2 |
| Tub flange and floor to the long rails | 14 |
| Shock tower feet, tops | 8 + 4 |
| Deck post feet, tops | 4 + 4 |
| Grid tiles | 8 |
| Tote guides | 4 |
| Bumper blocks | 4 |
| Rod supports | 4 |
| Pivot hub | 2 |
| C-hubs | 4 |
| **Total** | **94, buy 110** |

v6.1 had 92. The rear pivot brackets (4) are gone and the tie beam and motor plate brackets add 6. The drive plates bolt through the rail, so they use none. `fasteners.json` says 92 because it counts all 16 drawn brackets and leaves out the new drive; the two lists agree once that is allowed for. Load the 34 nuts under the floor (tub 14, tower feet 8, post feet 4, tiles 8) before the floor goes on.

## Parts

### Frame and bumper

| Qty | Item | Part | Seller | Price each | Stock | Confirmed | Bolts to | With |
|---|---|---|---|---|---|---|---|---|
| 2 | 2020 extrusion, 640 mm (long side rails) | HFS5-2020-640 | [MISUMI USA](https://us.misumi-ec.com/vona2/detail/110302683830/?HissuCode=HFS5-2020-640) | $10.56 | ships next day (Dec 17 2026) | page opened | cross rails, floor and tub flanges, drive plates | corner brackets, M5 screws, M5 T-nuts |
| 4 | 2020 extrusion, 429 mm (cross rails) | HFS5-2020-429 | [MISUMI USA](https://us.misumi-ec.com/vona2/detail/110302683830/?HissuCode=HFS5-2020-640) | $7.07 | ships next day (Dec 17 2026) | page opened | long rails, deck post feet, rod supports, bumper blocks | corner brackets, M5 screws, M5 T-nuts |
| 4 | 2020 extrusion, 360 mm (deck beams) | HFS5-2020-360 | [MISUMI USA](https://us.misumi-ec.com/vona2/detail/110302683830/?HissuCode=HFS5-2020-640) | $5.94 | ships next day (Dec 17 2026) | page opened | deck posts and shock towers, tote guides | corner brackets, M5 screws, M5 T-nuts |
| 1 | 2020 extrusion, uncut bars (local option) (alternative) | 74002N | [Home Depot](https://www.homedepot.com/p/POWERTEC-10-Piece-48-in-2020-T-Slot-Aluminum-Extrusion-Profile-Linear-Rail-Anodized-Blue-European-Standard-20mm-x-20mm-74002N/336758114) | $138.99 | 244 available; free delivery to Honolulu Dec 28 | page opened | replaces the five cut lengths | same |
| 6 | 2020 extrusion, cut to length (cheapest) (alternative) | TSL4000_0 | [Phidgets (Canada)](https://www.phidgets.com/?prodid=882) | $4.56 | 81 m available | page opened | replaces the five cut lengths | same |
| 22 | Corner bracket for 2020 | HBLFSN5 | [MISUMI USA](https://us.misumi-ec.com/vona2/detail/110300437260/?HissuCode=HBLFSN5) | $0.74 | ships next day | page opened | 14 at cross rail to long rail, 4 at tie beam ends, 2 from motor plates to the x -280 cross rail, 2 spare | 2 x M5 x 10 + T-nut each; on the plate side a through bolt and nyloc |
| 110 | M5 T-nut, drop-in (goes in after the frame is closed) | HNTAJ5-5 | [MISUMI USA](https://us.misumi-ec.com/vona2/detail/110302247910/?HissuCode=HNTAJ5-5) | $0.51 | ships next day | page opened | every bolt into 2020: 94 used, see the count | M5 screws |
| 110 | M5 T-nut (cheaper) (alternative) | TSL4208_0 | [Phidgets (Canada)](https://www.phidgets.com/?prodid=882) | $0.30 | not confirmed | page opened | same as above | M5 screws |
| 40 | M5 x 10 socket head screw | - | any | not seen | not shown | not confirmed | brackets into T-nuts 34 (button head), tote guides 4, C-hub rear 2 + washer | T-nut unless noted |
| 24 | M5 x 12 socket head screw | M5012CSP, pack of 100 | [Zoro](https://www.zoro.com/zoro-select-m5-080-socket-head-cap-screw-plain-stainless-steel-100-pk-m5012csp/i/G8537568/) | $24.49 | not shown | search result only, page not opened | tub flange and floor to long rails 14, shock tower tops 4, deck post tops 4, C-hub top 2 (after drilling the closed hole) | T-nut unless noted |
| 22 | M5 x 16 socket head screw | - | any | not seen | not shown | not confirmed | shock tower feet 8, deck post feet 4, bumper blocks 4 (T-nuts); tiles with no rail 6 (washer + nyloc) | T-nut unless noted |
| 20 | M5 nylon lock nuts and washers | - | any | not seen | not confirmed | not confirmed | tiles 6, bracket to plate 6, hinge pins 2, spares | - |
| 5 | Bumper bars, splice and blocks | bumper_bar, bumper_splice, bumper_block | print | - | - | from the model, not bought | bars to blocks on two M5 rods; blocks to front cross rail | 4 x M4 x 35 + nyloc at the splice; 4 x M5 x 16 + T-nuts |
| 2 | Bumper rod, M5 x 65 socket head, part threaded | - | any | not seen | not confirmed | not confirmed | slides in the bumper block; nut sits in the bar 8.2 mm hex pocket | M5 nut + threadlocker |
| 1 | Bumper return spring | 2006N238 | [McMaster-Carr](https://www.mcmaster.com/products/springs/length~15-5-mm/) | not seen | not shown | page opened | on each M5 rod in the 12 mm gap between block and bar; 2 used of a pack of 5 | held by the rod |
| 2 | Bumper switch, hinge roller lever | SS-5GL2 | [Omron distributors (Octopart)](https://octopart.com/part/omron/SS-5GL2) | $1.58 | thousands listed | search result only, page not opened | outer face of each bumper block | 2 x M2 x 10 self-tapping each (1.7 mm pilots) |

### Drive (only the tie beam; the rest is in drive_parts.md)

| Qty | Item | Part | Seller | Price each | Stock | Confirmed | Bolts to | With |
|---|---|---|---|---|---|---|---|---|
| 1 | 2020 extrusion, 416 mm (rear tie beam, new in v6.2) | HFS5-2020-416 | [MISUMI USA](https://us.misumi-ec.com/vona2/detail/110302683830/?HissuCode=HFS5-2020-640) | $6.86 | ships next day (Dec 17 2026) | page opened | left and right inner drive plates | corner brackets, M5 screws, M5 T-nuts |

### Front axle and steering

| Qty | Item | Part | Seller | Price each | Stock | Confirmed | Bolts to | With |
|---|---|---|---|---|---|---|---|---|
| 1 | **REPLACED:** ~~2020 extrusion, 472 mm (front axle beam)~~ | HFS5-2020-472 | [MISUMI USA](https://us.misumi-ec.com/vona2/detail/110302683830/?HissuCode=HFS5-2020-640) | $7.78 | ships next day (Dec 17 2026) | page opened | pivot hub in the middle, C-hub at each end | M5 x 25 (hub), M5 x 12 and M5 x 10 (C-hubs), T-nuts |
| 10 | M5 x 20 socket head screw | M510500500020, pack of 50 | [Zoro](https://www.zoro.com/zoro-select-m5-080-socket-head-cap-screw-socket-plain-18-8-stainless-steel-20-mm-length-50-pk-m510500500020/i/G5346853/) | not seen | not shown | search result only, page not opened | front and rear rod supports 4 (T-nut); bracket to drive plate 6 (washer + nyloc, ESTIMATE, check after the bracket arrives) | T-nut unless noted |
| 2 | **REPLACED:** ~~M5 x 25 + washer socket head screw~~ | - | any | not seen | not shown | not confirmed | pivot hub to front axle beam | T-nut unless noted |
| 1 | Front axle pivot rod, 12 mm | SFJ12-300 | [MISUMI USA](https://us.misumi-ec.com/vona2/detail/110302634310/?HissuCode=SFJ12-300) | $16.48 | ships next day | page opened | two printed rod supports; two 6001 bearings in the pivot hub | four 12 mm collars |
| 4 | 12 mm clamp collar | SCS12-10 | [MISUMI USA](https://us.misumi-ec.com/vona2/detail/110302636410/?HissuCode=SCS12-10) | $9.14 | ships next day | page opened | front axle rod: one each side of the hub, one outside each support | own clamp screw |
| 4 | 12 x 18 x 1 mm shim washer | - | any | not seen | not confirmed | not confirmed | between each collar and the bearing or support | none |
| 2 | **REPLACED:** ~~6001 ball bearing~~ | B6001ZZ | [MISUMI USA](https://us.misumi-ec.com/vona2/detail/110300107740/?HissuCode=B6001ZZ) | $6.84 | not recorded | page opened | pressed into the pivot hub | press fit (hub bore 28.1) |
| 1 | **REPLACED:** ~~608ZZ ball bearing~~ | pack of 10 | [VXB](https://vxb.com/products/10-pack-608zz-bearing-8x22x7-sealed-ball-bearings) | $9.99 | sold online, count not shown | page opened | 4 used: top and bottom kingpin of each C-hub | press fit |
| 1 | Kingpin screw M8 x 20 socket head | M510400800020 (50 pack) | [Zoro](https://www.zoro.com/zoro-select-m8-125-socket-head-cap-screw-socket-plain-18-8-stainless-steel-20-mm-length-50-pk-m510400800020/i/G7597165/) | $15.89 | not shown | search result only, page not opened | knuckle to C-hub through the 608 bearings, 4 used | M8 nut in the printed pocket + M8 washer (16 x 1.6) |
| 4 | M8 nuts (plain, 13 mm hex, 6.8 high) and washers | - | any | not seen | not confirmed | not confirmed | kingpins | - |
| 2 | Front stub axle, 1/2-13 x 4-1/2 in hex bolt | 801036 | Home Depot, Honolulu store | $1.85 | 15 in store | page opened | front wheel to knuckle | 1/2-13 nyloc + 2 washers |
| 2 | 1/2-13 nylon lock nut | 826001 | Home Depot, Honolulu store | $1.57 | 27 in store | page opened | stub axle | - |
| 4 | 1/2 in flat washer | - | any hardware store | not seen | not confirmed | not confirmed | stub axle, both ends | - |
| 2 | Front wheel 6 x 2 in, FIRST CHOICE | 1NWY3 | [Zoro](https://www.zoro.com/zoro-select-solid-rubber-wheel-6-in-200-lb-1nwy3/i/G0391641/) | $9.59 | not shown | page opened | stub axle | 1/2-13 bolt |
| 2 | Front wheel 6 x 2 in, softer ride (alternative) | 2439T63 | [McMaster-Carr](https://www.mcmaster.com/products/wheels/wheel-diameter~6/axle-diameter~1-2/) | $42.46 | not recorded | page opened | stub axle | 1/2-13 bolt |
| 2 | Steering servo SER0061 (now the fallback) | SER0061 | [DFRobot (also DigiKey)](https://www.dfrobot.com/product-2573.html) | $40.90 | sold with Add to Cart; a search result said 11 left. DigiKey US $43.62, search result only | page opened | printed C-hub cradle | 4 x M3 x 10 self-tapping screws each |
| 2 | Steering servo, cheaper (alternative) | SER0060 | [DFRobot (also DigiKey)](https://www.dfrobot.com/product-2571.html) | $28.90 | sold with Add to Cart | page opened | printed C-hub cradle | same |
| 2 | **REPLACED:** ~~Steering servo in the docs (alternative)~~ | HBL380 X8 | [Gator RC (also AMain)](https://www.gator-rc.com/products/mks-x8-hbl380-brushless-titanium-gear-high-torque-wide-voltage-servo) | $234.25 | Gator: only 2 left. AMain: $234.29, back order | page opened | printed C-hub cradle as drawn | same |
| 2 | Servo arm, 25 tooth, hole at 30 mm | GRC-SA-124 | [Gator RC](https://www.gator-rc.com/products/servo-arm-30mm-1-18-m2-5-futaba-25t-aluminum-red-gator) | $4.25 | in stock | page opened | servo spline to pushrod ball link | servo centre screw (M3) and M3 x 20 through the ball link |
| 1 | Ball link, M3 | GRC-BL-710 | [Gator RC](https://www.gator-rc.com/products/gator-rc-30mm-brass-ball-links-m3-pack-of-5) | $7.05 | in stock (pack of 5) | page opened | servo arm and knuckle arm; 4 used | M3 x 20 + nut (included) |
| 1 | Turnbuckle 35 mm, M3 left and right thread | GRC-TB-596 | [Gator RC](https://www.gator-rc.com/products/gator-rc-m3-aluminum-turnbuckle-pushrod) | $3.25 | in stock (35, 40 mm); 45 mm sold out | page opened | joins two ball links to make 62 mm between ball centres | screws into the links |
| 8 | M3 x 10 self-tapping screws | - | any | not seen | not confirmed | not confirmed | servo tabs to C-hub (2.5 mm pilot holes) | - |
| 2 | Stick-on rubber bumper 8 x 2.2 mm | SJ5302 | any | not seen | not confirmed | not confirmed | axle roll stops | own glue |

### Body

| Qty | Item | Part | Seller | Price each | Stock | Confirmed | Bolts to | With |
|---|---|---|---|---|---|---|---|---|
| 8 | M5 x 14 socket head screw | - | any | not seen | not shown | not confirmed | grid tiles over a rail | T-nut unless noted |
| 1 | Tote, FIRST CHOICE | CleverMade 32L | [Walmart](https://www.walmart.com/ip/15070822875) | $14.37 | sold online; Hawaii delivery not read | page opened | drops between the tote guides on the deck beams | none |
| 1 | Tote, closest to the model (alternative) | 39085 | [Newegg, Zoro, others](https://www.newegg.com/akro-mils-39085grey/p/N82E16848180002) | $44.99 | one seller says in stock | search result only, page not opened | tote guides | none |
| 2 | Draw latch with keeper | - | not found | not seen | not confirmed | not confirmed | latch on the front of the tub, keeper on the hood | M3 x 12 + nyloc (length depends on the latch) |
| 2 | Hood hinge pin, M5 x 50 + nyloc | - | any | not seen | not confirmed | not confirmed | tub hinge knuckle to hood hinge knuckle | M5 nyloc + washer |
| 1 | Foam weather strip 3/8 in x 3/16 in x 17 ft | V443 series | [Tractor Supply, Ace](https://www.tractorsupply.com/tsc/product/frost-king-vinyl-foam-weatherstrip-tape-4500905) | $4.79 | not shown | search result only, page not opened | tub rim, about 2.2 m (ESTIMATE) | own glue |
| 4 | PG13.5 cable gland | PPS13-BK080 | [DigiKey (Alpha Wire)](https://www.digikey.com/en/products/detail/alpha-wire/PPS13-BK080/8552691) | not seen | 16 week lead time, so buy any PG13.5 | search result only, page not opened | floor: 2 for rear motors, 2 for servos | own nut |
| 95 | M4 x 16 socket head screw + nyloc + 2 washers | - | any | not seen | not confirmed | not confirmed | hood seams 30, tub seams 18, floor seam 10, tub to floor 4, hinges 16, rear fenders 6, intake grille 2 | M4 nyloc |
| 6 | M4 x 20 (2) and M4 x 35 (4) + nyloc | - | any | not seen | not confirmed | not confirmed | M4 x 20: exhaust grille and fan plate. M4 x 35: bumper splice | M4 nyloc |
| 3 | Grilles and fan plate | tub_intake_grille, tub_exhaust_grille, fan_plate | print | - | - | from the model, not bought | tub | M4 x 16 |

## Steering servo: what to change in the C-hub (REPLACED: the printed C-hubs are gone, but the hole spacing still applies to the new servo bracket)

| | Model pocket (HBL380) | SER0061 |
|---|---|---|
| Body | 40 x 20 x 38.5 | 40 x 20 x 40.5 (maker's page) |
| Pocket | 40.8 x 20.8 | fits |
| Tab holes | 47 x 10 | 49.5 x 10 expected (standard size, read from the DS3235 drawing, not from DFRobot) |
| Case top to tab mounting face | 10.5 | about 14.4, scaled from the maker's photo (DS3235: 12.7) |
| Spline | X8 | 25 tooth expected, not printed by the maker |

- Move the four 2.5 mm pilot holes 1.25 mm outward at each end: x 206.5 becomes 205.25, x 253.5 becomes 254.75.
- The servo sits 2 to 4 mm lower, so the arm does too. Level the pushrod with washers on the M3 bolt. Left uncorrected, 4 mm over 62 mm is under 4 degrees, which the ball links take.
- Buy one servo first and measure it before printing both C-hubs.
- Torque needed, ESTIMATE: about 2 N m to turn a parked wheel at 45 kg gross. SER0061 gives 3.4 N m at 6 V. A hard curb hit at an angle could reach 3.8 N m.

## Rear shocks

Dropped in v6.2, and that is the right call. At 45 kg gross the old geometry needs a spring of about 3.5 to 4.5 N/mm (20 to 26 lb/in) at each shock (ESTIMATE). The stiffest large RC spring I found was 12.9 lb/in (search result only). The documents' 7 lb/in spring would bottom out.

## Notes by part

- **2020 extrusion, uncut bars (local option):** 5 of the 10 bars are needed. The SKYSHALO 4-bar pack in the old parts list says Not Available in Hawaii.
- **2020 extrusion, cut to length (cheapest):** About $46 for the list: $4.56/m, $1.00 per cut, $10 handling, plus shipping (not checked). 2 mm tolerance is too loose for the 416 tie beam.
- **Corner bracket for 2020:** Sale price until 2027-03-26, normally $1.05. File the tabs off any leg that sits on a flat plate (6 brackets). Do NOT buy the common 20 x 28 x 28 kits: 28 mm legs hit the printed floor at every corner.
- **M5 T-nut, drop-in (goes in after the frame is closed):** Sale price, normally $0.73.
- **M5 T-nut (cheaper):** Check it can be dropped into a closed slot.
- **M5 x 10 socket head screw:** Price not seen. Buy a 50 pack. Rule used for length: grip + 4.3 to grip + 6 mm.
- **M5 x 12 socket head screw:** Price is per pack of 100; another page shows $28.29. Rule used for length: grip + 4.3 to grip + 6 mm.
- **M5 x 14 socket head screw:** Price not seen. Buy a 50 pack. Rule used for length: grip + 4.3 to grip + 6 mm.
- **M5 x 16 socket head screw:** Price not seen. Buy a 50 pack. Rule used for length: grip + 4.3 to grip + 6 mm.
- **M5 x 20 socket head screw:** Price not seen. Buy a 50 pack. Rule used for length: grip + 4.3 to grip + 6 mm.
- **M5 x 25 + washer socket head screw:** Price not seen. Buy a 50 pack. Rule used for length: grip + 4.3 to grip + 6 mm.
- **M5 nylon lock nuts and washers:** The drive report lists its own M5 x 45 and M5 x 90 bolts and nuts; not repeated here.
- **Front axle pivot rod, 12 mm:** Model rod is 293 mm. 300 fits uncut, centred at about x 33 to 333. Plain steel: oil it.
- **12 mm clamp collar:** Model draws 22 x 7, which is not a stock size. 30 x 10 was checked and clears. Cheaper: Ruland MCL-12-F at Zoro, $8.72 (search result only).
- **12 x 18 x 1 mm shim washer:** Keeps the collar off the bearing outer ring.
- **608ZZ ball bearing:** Was 8 in v6.1; the rear pivots are gone. Page shows $9.99 and $20.00 in different places: check at checkout. Orders take 5 to 10 business days.
- **Kingpin screw M8 x 20 socket head:** Price is per 50. This one is listed as DIN 7984 (low head); a normal head also fits the 16 x 6 counterbore if the head is 13 mm or less.
- **M8 nuts (plain, 13 mm hex, 6.8 high) and washers:** The pocket is sized for a plain nut. Use blue threadlocker.
- **Front stub axle, 1/2-13 x 4-1/2 in hex bolt:** Grip is 95.8 mm (hub 63.5 + knuckle) plus two 1.6 washers, about 99. The README length of 4-1/4 in is too short. audit.md measured 1.2 mm between this bolt end and the C-hub at full lock: with a thin nut, grind 2 to 3 mm off the end. Galvanized 805706 at $3.28 (5 in store) lasts better near the sea. Product page address not saved.
- **1/2-13 nylon lock nut:** Full height nut on a 4-1/2 in bolt ends about flush, so the nylon only just grips. A thin (jam) nylon lock nut is better and is what audit.md asks for; I did not find one with a price. Zinc 826071 is also $1.57.
- **Front wheel 6 x 2 in, FIRST CHOICE:** Static load at 45 kg gross is about 10 kg (22 lb) per front wheel, so 200 lb is plenty.
- **Steering servo, RECOMMENDED:** Two cost $81.80 against $469 for two HBL380. Rated voltage covers the 7.5 V servo regulators in the model. C-hub needs the change below. Measure the real servo before printing.
- **Steering servo, cheaper:** Its 7.4 V limit is below a 7.5 V regulator, so the supply would need lowering.
- **Steering servo in the docs:** Real and buyable, but dear and not waterproof. The README says it needs its own X8 horn, not a 25T arm.
- **Servo arm, 25 tooth, hole at 30 mm:** Matches the model arm length (30 mm) exactly. Tap or drill the 30 mm hole to M3; the seller says this is fine. Add one spare.
- **Turnbuckle 35 mm, M3 left and right thread:** ESTIMATE: ball centre to shank end is about 25 mm, so 13 mm shows between the links and about 11 mm of thread is in each. Depth of the link hole not published. Buy the 40 mm pack ($3.45) too; a left-hand thread end cuts its own thread in a plain link. Servo stall gives about 120 to 140 N in the rod.
- **Bumper bars, splice and blocks:** The v4 script marks them printed (4 walls, 40% PLA in the old sheet). The model group says frame.
- **Bumper rod, M5 x 65 socket head, part threaded:** v4 says M5 x 70, but the hole in the bar ends 66.7 mm from the block (audit.md), so 65.
- **Bumper return spring:** About 9 N each at rest and 20 N each when shut. It goes solid after 4.3 mm, which protects the switches from the 12 mm of travel the bar otherwise has. Price not shown on the page read.
- **Bumper switch, hinge roller lever:** IP40: not waterproof. Seal the terminals or pick a sealed version with the same holes. How far the lever may be pushed past the click was not confirmed.
- **Tote, FIRST CHOICE:** Passes a clash check with the lid closed and swinging. About 36 mm loose at each end and 13 mm each side: slide the guides in along the beams, and reprint or pad for the length. Other listings give the sizes used here; Walmart title says 18.7 x 13.8 x 8.7 in.
- **Tote, closest to the model:** Fits under the lid. Guides must be about 1.5 mm longer and 6 mm wider each side (now they overlap it).
- **Draw latch with keeper:** I found no product with these hole spacings. Buy any small stainless latch under 30 mm wide, then move the holes in the CAD. Candidate: Southco 97-30-160-12, $10.79, out of stock at Austin Hardware (search result only, hole spacing not confirmed, keeper sold apart).
- **Hood hinge pin, M5 x 50 + nyloc:** The guide says M5 x 40. The three knuckles span 44 mm, so 40 is too short.
- **PG13.5 cable gland:** Any brand fits.
- **M4 x 16 socket head screw + nyloc + 2 washers:** 86 used; count from audit.md / fasteners.json, close to my own hole count. Buy a 100 pack.
- **M4 x 20 (2) and M4 x 35 (4) + nyloc:** From fasteners.json.

## Sources for the sizes

v6.1 model (`parts_measured.json`, hole scan), `audit.md` and `fasteners.json` for screw lengths, `rover_v4.py`, `build4.py`, v5 and v6 build guides, `cad/drive_v6_2.py`, and the [DS3235 servo datasheet](https://hajim.rochester.edu/me/sites/kelley/me240/DS3235-270_datasheet.pdf).

## Front axle upgrade

Added 2026-12-16 for the metal front axle in `cad/front_v6_2.py`. Priced lines add up to about $154 before shipping. The laser-cut plates are not priced here.

| Qty | Item | Part | Seller | Price each | Stock | Confirmed | Bolts to |
|---|---|---|---|---|---|---|---|
| 1 | 2040 extrusion, 472 mm (front axle beam) | HFS5-2040-472 | [MISUMI USA](https://us.misumi-ec.com/vona2/detail/110302684350/?HissuCode=HFS5-2040-472) | $9.10 | ships next day (Dec 17 2026) | page opened | kingpin plates at each end, pivot plate in the middle, servo brackets in front |
| 6 | F608ZZ flanged bearing | am-4457 | [AndyMark](https://andymark.com/products/8-mm-id-22-mm-od-shielded-flanged-bearing-f608zz) | $2.40 | can be added to cart; no count shown | page opened | top and bottom kingpin plates, flange toward the knuckle; 4 used, 2 spare |
| 2 | KP001 pillow block, 12 mm | KP001 | [LILY Bearing](https://www.lily-bearing.com/products/kp001/) | $16.38 | in stock; free shipping, 4 to 8 business days (Hawaii not checked) | page opened | pivot plate under, 12 mm rod through |
| 2 | Steering servo, NEW FIRST CHOICE | DSC55MG-180 | [HobbyKing (9iMOD)](https://hobbyking.com/9imod-dsc55mg-180-hv-8-4v-waterproof-180-mg-digital-coreless-car-truck-servo-55kg-0-10sec-78g.html) | $39.99 | in stock, ships from the Global warehouse (overseas) | page opened | printed servo bracket on the front beam |
| 1 | M5 x 70 socket head, 18-8 stainless, 50 pack | M51050.050.0070 | [Zoro](https://www.zoro.com/zoro-select-m5-080-socket-head-cap-screw-socket-plain-18-8-stainless-steel-70-mm-length-50-pk-m510500500070/i/G5346546/) | $5.49 | in stock, to Honolulu by Dec 22 | page opened | kingpin plates through the beam; 4 used |
| 1 | M5 x 60 socket head, 18-8 stainless, 50 pack | M51050.050.0060 | [Zoro](https://www.zoro.com/zoro-select-m5-080-socket-head-cap-screw-socket-plain-18-8-stainless-steel-60-mm-length-50-pk-m510500500060/i/G5324943/) | $12.75 | in stock, to Honolulu by Dec 22 | page opened | pivot plate and strap through the beam; 4 used |
| 1 | M5 x 35 socket head, 18-8 stainless, 50 pack | M51050.050.0035 | [Zoro](https://www.zoro.com/zoro-select-m5-080-socket-head-cap-screw-socket-plain-18-8-stainless-steel-35-mm-length-50-pk-m510500500035/i/G5346372/) | $6.89 | in stock, to Honolulu by Dec 22 | page opened | not used in cad/front_v6_2.py as it stands |
| 4 | M6 x 25 socket head + nyloc + washers | - | any | not seen | not confirmed | not confirmed | pillow block foot (7 mm hole) to the pivot plate |

### Sizes to draw from

| Part | Sizes | Load |
|---|---|---|
| HFS5-2040 | 20 x 40, 6 mm slot, 0.88 kg/m, 324 mm2, I = 51,300 mm4 upright and 13,580 flat | yield 205 MPa or more (2014 catalogue, search result only) |
| F608ZZ | 8 x 22 x 7, flange 25 x 1.5 (NSK page) | 3650 N dynamic, 1370 N static |
| KP001 | shaft centre 19 high, bolts 56 apart, base 71 x 16, foot 6, overall 38 high and 18.5 wide, 7 mm holes for M6 | 5100 N dynamic, 2400 N static |
| SFJ12-300 | 12 g6 x 300, 52100 type bearing steel | induction hardened, 58 HRC or more at the surface |

### Answers

1. **2040 beam.** Alloy is A6N01SS-T5 (the page also says 6005A-T5). MISUMI's page for this size offers only clear, black and clear-coat finishes, all the standard wall. A light "HFSL" series is named in a MISUMI table, but I found no HFSL5-2040. Order the exact number HFS5-2040-472 and check the bar weighs about 0.42 kg.
2. **12 mm rod.** Yes, it is induction hardened: 58 HRC or more, 52100 type steel. Bending stress is highest at the surface, where the steel is far above 400 MPa. MISUMI prints no yield figure and I could not open the hardened depth table, so the strength of the soft core is not confirmed.
3. **Set screws will not bite a 58 HRC rod.** Keep a collar against each pillow block to stop the rod sliding, or grind a small flat for each set screw. The CAD still draws four collars, so I left the quantity at 4. Two is the minimum.
4. **Servo.** The 9iMOD DSC55MG-180 meets the target: 5.4 N m at 7.4 V for $39.99. SER0061 is the fallback: 4.4 N m at 8.4 V, about 4.0 at 7.5 V (ESTIMATE).
5. **Servo power.** The 7.5 V regulator (D42V55F7) is rated about 5 A. A servo of this size draws about 5 A running, so the regulator has nothing to spare. Stall current is not published. Check the fuse and regulator before holding the wheel against a stop.
6. **Pillow block bolts.** The holes are 7 mm for M6. The CAD draws M5 x 20, which is loose and only just long enough. Use M6 x 25 with 6.6 mm plate holes.
7. **Bolts.** 18-8 stainless. Zoro does not print a strength class on these pages. I did not find class 8.8 in small packs with a price.
8. **Draw latch.** McMaster 6082A12 is 22 mm wide, stainless, uses M3 screws, and is shown in stock. Price and hole spacing did not show on the page.

### What this replaces

- 2020 x 472 front beam, printed C-hubs, printed pivot hub, the two 6001 bearings, the plain 608ZZ bearings and the M5 x 25 hub bolts.
- The kingpin screws, M8 nuts and M8 washers stay.
- **T-nuts:** 96 used now (94, less 6 for the hub and C-hubs, plus 8 for the servo brackets). Buying 110 still covers it.
- **2020 list:** 11 pieces, 4,852 mm. MISUMI total with the 2040 beam is $89.12. From 48 in bars it is still five bars.
- **Screw counts now:** M5 x 10: 38. M5 x 12: 30. M5 x 20: 14. The table above this section shows the old counts.

**Not opened:** Southco's own shop showed a bot check, so I stopped there. MISUMI's 2014 catalogue refused to open.
