# Rear drive module: parts and dimensions

> **Newer than this report:** the RoboClaw 2x15A was in stock at Pololu when the live page was opened on 2026-12-16. The plates grew from this sketch into `cad/drive_v6_2.py`, which now swings on a rod with two springs per wheel. The wheel is the AndyMark am-4189 at all four corners. `PARTS_LIST.xlsx` wins where they differ.

Prices and stock as seen 2026-12-16. Units are mm unless stated. Left side shown; the right side is the mirror image.

**Verified** means read on the seller page, a store data feed or a maker drawing. **Scaled** means measured by me off a maker drawing that prints no number (about +-0.3 mm). **Estimate** means my own calculation or judgement. Nothing here has been built.

REX is goBILDA's name for a hex shaft with rounded corners. The 8 mm size is 7 mm across the flats.

## Short answer

The three-plate module works, with these changes:

1. Use 40 mm spacers between the inner plate and motor plate, not 36. With 36, ordinary M4 screw heads (4 mm tall) hit the coupler, which leaves 3.2 mm. No 36 mm spacer was found in stock; 35 and 40 are stocked.
2. Bolt straight through the rail. Do not rely on T-nuts alone.
3. Tie the motor plate to the x = -280 cross rail with a corner bracket, so the long rail does not twist.
4. Tighten the tie bolts last, so the motor plate lines itself up with the shaft.
5. Notch the inner plate around the corner bracket at x -270 to -250, and notch the printed floor around the plates.

## Parts

| Item | Part | Seller | Price (USD) | Stock |
|---|---|---|---|---|
| Gear motor (owned, 2) | 5203-2402-0100 | [goBILDA](https://www.gobilda.com/5203-series-yellow-jacket-planetary-gear-motor-99-5-1-ratio-24mm-length-8mm-rex-shaft-60-rpm-3-3-5v-encoder/) | $54.99 | in stock |
| Shaft coupler, CHOSEN (2) | 4007-2500-4008 | [goBILDA (also ServoCity)](https://www.gobilda.com/4007-series-hyper-coupler-1-2-hex-bore-to-8mm-rex-bore/) | $12.99 | in stock |
| Coupler alternative, part 1 | 1310-0016-2500 | [goBILDA](https://www.gobilda.com/1310-series-hyper-hub-1-2-hex-bore/) | $7.99 | in stock |
| Coupler alternative, part 2 | 1311-0016-4008 | [goBILDA](https://www.gobilda.com/1311-series-thru-hole-sonic-hub-8mm-rex-bore/) | $7.99 | in stock |
| Flanged hex bearing, CHOSEN (6 + 2 spare) | am-2986 | [AndyMark](https://andymark.com/products/1-2-in-hex-id-1-125-in-od-shielded-flanged-bearing-fr8zz-hexhd) | $4.00 | available |
| Flanged hex bearing, backup | REV-21-1915-PK4 | [REV Robotics](https://revrobotics.com/rev-21-1915) | not shown | page says in stock |
| Wheel shaft, CHOSEN (2) | REV-21-2817 | [REV Robotics](https://www.revrobotics.com/.5in-Rounded-Hex-Shafts/) | not shown | page says in stock |
| Hex shaft spacer (2 + spares) | REV-21-2004 | [REV Robotics](https://www.revrobotics.com/frc/motion/bearings-shafts-spacers/) | not shown | not confirmed for this length |
| Shaft collar, outer end, CHOSEN (2) | am-1635 | [AndyMark](https://andymark.com/products/1-2-in-hex-collar-clamps) | $5.50 | available |
| Shaft collar, heavy | am-1526 | [AndyMark](https://andymark.com/products/1-2-in-hex-collar-clamps) | $4.90 | available |
| Rear wheel, FIRST CHOICE (2) | am-4189 | [AndyMark](https://andymark.com/products/6-in-pneumatic-wheel-kit) | $37.00 | available |
| Hex hub for first-choice wheel (2) | am-4124 | [AndyMark](https://andymark.com/products/andymark-hubs) | $9.80 | available |
| Spare inner tube (2) | am-2475 | [AndyMark](https://andymark.com/products/6-in-pneumatic-wheel-inner-tube) | $8.60 | available |
| Rear wheel, BACKUP (2) | REV-21-2426 | [REV Robotics](https://revrobotics.com/ION-Traction-Wheels) | not shown | page says in stock |
| Six laser-cut plates | custom | [SendCutSend](https://sendcutsend.com/materials/6061-aluminum) | not shown | made to order |
| Six laser-cut plates, alternative | custom | [OSH Cut](https://www.oshcut.com/materialdetails/aluminum-6061-t6) | not shown | made to order |
| Spacer, rail gap (8) | AA5008-50-20.0-00 | [Lyn-Tron](https://www.lyntron.com/10.0mm-aluminum-round-spacer-unplated/pn/AA5008-50-20.0-00) | $0.70 | 604 in stock |
| Spacer, motor gap, CHOSEN (8) | AA5008-50-40.0-00 | [Lyn-Tron](https://www.lyntron.com/10.0mm-aluminum-round-spacer-unplated/pn/AA5008-50-40.0-00) | $1.15 | 610 in stock |
| Spacer, motor gap, planned size | AA5008-50-35.0-00 | [Lyn-Tron](https://www.lyntron.com/10.0mm-aluminum-round-spacer-unplated/pn/AA5008-50-35.0-00) | $1.08 | 950 in stock |
| Tie bolt (8) | 9181029 (5 pack) | [Zoro (Prime-Line)](https://www.zoro.com/prime-line-m5-080-socket-head-cap-screw-black-oxide-alloy-steel-90-mm-length-5-pk-9181029/i/G100933267) | $2.94 (snippet) | not confirmed |
| Rail through bolt (4) | generic | any | not shown | not checked |
| T-nut for 2020, if used | HNTT5-5 | MISUMI | not shown | not confirmed |
| Faster motor, 84 rpm | 5203-2402-0071 | [goBILDA](https://www.gobilda.com/5203-series-yellow-jacket-planetary-gear-motor-71-2-1-ratio-24mm-length-8mm-rex-shaft-84-rpm-3-3-5v-encoder/) | $54.99 | in stock |
| Faster motor, 117 rpm | 5203-2402-0051 | [goBILDA](https://www.gobilda.com/5203-series-yellow-jacket-planetary-gear-motor-50-9-1-ratio-24mm-length-8mm-rex-shaft-117-rpm-3-3-5v-encoder/) | $54.99 | in stock |
| Gearbox only, 71.2:1 | 5103-0024-0071 | [goBILDA](https://www.gobilda.com/5103-series-planetary-gearbox-71-2-1-ratio-24mm-length-8mm-rex-shaft/) | $34.99 | in stock |
| Gearbox only, 50.9:1 | 5103-0024-0051 | [goBILDA](https://www.gobilda.com/5103-series-planetary-gearbox-50-9-1-ratio-24mm-length-8mm-rex-shaft/) | $34.99 | in stock |
| RoboClaw 2x15A | 3683 (IMC412) | [Pololu](https://www.pololu.com/product/3683) | $99.95 | out of stock, backorder allowed, no date given |
| RoboClaw 2x15A | IMC412 | [goBILDA](https://www.gobilda.com/roboclaw-2x15a-motor-controller/) | $99.99 | sold out |
| RoboClaw 2x15A | IMC412 | [RobotShop US](https://www.robotshop.com/products/roboclaw-2x15a-6-34vdc-regenerative-motor-controller) | $99.95 | backorder |
| RoboClaw 2x15A | POLOLU-3683 | [Core Electronics (Australia)](https://core-electronics.com.au/roboclaw-2x15a-motor-controller-v6b.html) | AU$172.68 | in stock |
| Controller substitute, CHOSEN, part 1 | RB-Dim-47 | [RobotShop US](https://www.robotshop.com/products/sabertooth-dual-2x32a-6v-24v-regenerative-motor-driver) | $124.99 | in stock |
| Controller substitute, CHOSEN, part 2 | Kangaroo x2 | [RobotShop US](https://www.robotshop.com/products/self-tuning-kangaroo-x2-motion-controller) | $23.99 | in stock |
| Controller substitute, cheaper | Sabertooth 2x12 | [RobotShop US](https://www.robotshop.com/products/sabertooth-dual-regenerative-motor-driver) | $79.95 | in stock |

## Part dimensions and notes

- **Gear motor (owned, 2)** (5203-2402-0100, goBILDA). 12 V, 60 rpm, 99.5:1, 133.2 kg.cm stall, 9.2 A stall, 0.25 A no load, encoder 2786.2 counts per output turn, 486 g. Dimensions: face holes: 4x M4x0.7; face hole square: 16; face thread depth: 10; shaft across flats: 7; shaft across corners: 8; shaft past face: 23.5; shaft end thread: M4x0.7 x 10 deep; gearbox dia: 36; gearbox length: 50.3; motor dia max: 37.5; body length: 125.1; face recess dia scaled: 17; proud pilot boss: none. No raised pilot: only the 4 screws locate it. No radial or axial shaft load is published. Encoder plug 4 pin JST XH (VCC, GND, A, B), 3.3 to 5 V. Power leads 18 AWG, 470 mm, 3.5 mm bullets.
- **Shaft coupler, CHOSEN (2)** (4007-2500-4008, goBILDA (also ServoCity)). One piece Hyper Coupler, 1/2 in hex to 8 mm REX, two M4 pinch bolts each end, 54 g. Dimensions: od scaled: 30; body length scaled: 30; overall length scaled: 31.2; lip od hex end scaled: 18.3; lip od rex end scaled: 10.7; pinch screw from body end scaled: 5.3; bore depth each assumed: 15. Sizes are SCALED from the maker drawing, +-0.3 mm, because the drawing prints no numbers. Use the maker STEP before cutting metal: https://www.gobilda.com/content/step_files/4007-2500-4008.zip . No torque rating published.
- **Coupler alternative, part 1** (1310-0016-2500, goBILDA). Hyper Hub, 1/2 in hex bore, 25 g. Dimensions: od: 27; length: 20; hole square: 16; threads: M4. Not chosen. Sizes from the v6 guide, which took them from goBILDA models.
- **Coupler alternative, part 2** (1311-0016-4008, goBILDA). Thru-Hole Sonic Hub, 8 mm REX bore, 14 g. Dimensions: body: 32 x 25.4 x 8; boss: dia 14 x 2; hole square: 16. Not chosen. Join to the Hyper Hub with M4 x 16 (about 8 mm in the thread). The pair is longer than the one-piece part.
- **Flanged hex bearing, CHOSEN (6 + 2 spare)** (am-2986, AndyMark). FR8ZZ-HexHD, 1/2 in hex bore, shielded, 3110 N dynamic, 2220 N static. Dimensions: od: 28.575 to 28.588; flange od: 31.12; flange thickness: 1.6; total width: 7.95; body past flange: 6.35; inner race od: 18.06; outer race id: 26.04; hex bore: 12.70 to 12.75. Two per side in the plates, one per wheel in the outer pocket.
- **Flanged hex bearing, backup** (REV-21-1915-PK4, REV Robotics). 1/2 in hex, 1.125 in OD, 4 pack. Dimensions: od: 28.575. Only a family range of $5 to $13 was shown.
- **Wheel shaft, CHOSEN (2)** (REV-21-2817, REV Robotics). 1/2 in rounded hex, 5.0 in, 7075 aluminium, ends tapped #10-32. Dimensions: length: 127; across flats: 12.7; corner circle: 13.75; end thread: #10-32 x 12.7 deep. Family range $3.25 to $27.00; price of this length not shown. No cutting. 4.0 in is REV-21-2815, 6.0 in is REV-21-2819.
- **Hex shaft spacer (2 + spares)** (REV-21-2004, REV Robotics). 1/2 in hex, acetal plastic, 0.13 in long. Dimensions: length: 3.2; od: 18.3; across flats: 12.7. Family price shown as $2.75 on one page and $4.50 to $12.00 on another. Other lengths: 2003 = 1.6, 2005 = 6.4, 2006 = 12.7 mm.
- **Shaft collar, outer end, CHOSEN (2)** (am-1635, AndyMark). Thin 1/2 in hex clamp collar, 6061, 4-40 screw. Dimensions: width: 6.35; od from search snippet: 31.75. Add a #10-32 screw and large washer in the shaft end as a second stop.
- **Shaft collar, heavy** (am-1526, AndyMark). HD 1/2 in hex clamp collar, 10-32 screw. Dimensions: width: 12.7; od from search snippet: 31.75. For the backup wheel.
- **Rear wheel, FIRST CHOICE (2)** (am-4189, AndyMark). 6 in air-filled rubber wheel kit, rated 120 lb (54 kg), 35 psi maximum. Dimensions: od scaled: 152.4; tyre: 150 x 50; tread width: 35.3; hub width: 55.6; through bore: 24.4; bearing pocket: dia 28.575 x 10.0 deep, both sides; bolt holes: 6x dia 5.1 on 47.625 circle; nut pocket depth: 7.95. Needs assembly. Bearings and bolts not included.
- **Hex hub for first-choice wheel (2)** (am-4124, AndyMark). Bolt-on metal hub, 1/2 in hex. Dimensions: total length: 25.4; flange od: 58.7; flange thickness: 4.76; sticks out of wheel: 7.94; barrel dia: 22.35; bolt holes: 6x dia 5.1 on 47.625 circle. 12x #10-32 x 2-1/2 in bolts with nylocs for two wheels. 2-1/4 in is too short for a nyloc. Keep threadlocker off the polycarbonate wheel.
- **Spare inner tube (2)** (am-2475, AndyMark). 6 in pneumatic wheel inner tube. Flats are the main risk of the first choice.
- **Rear wheel, BACKUP (2)** (REV-21-2426, REV Robotics). ION Traction Wheel 6 in, TPR tread on glass-filled nylon, 340 g, 1/2 in hex adapter included. Dimensions: od: 152.4; tread width: 36.5; hub length: 38.2; hub flange dia: 34.9. Family range $6.50 to $18.00. NO load rating published. The hex adapter is moulded plastic. Held by collars or spacers on both sides.
- **Six laser-cut plates** (custom, SendCutSend). 6061-T6, 0.250 in, about 96 x 97 mm (motor plate 96 x 82). Dimensions: thickness: 6.35; cut tolerance: 0.13; min hole 50pct rule: 3.2; bearing bore to draw: 28.55. ESTIMATE $60 to $110 for six. No published price. Ships to Hawaii per its shipping policy.
- **Six laser-cut plates, alternative** (custom, OSH Cut). 6061-T6, 0.25 in. Dimensions: cut tolerance: 0.13; min hole: 1.6; recommended min hole: 3.2; kerf: 0.15. Quote only. Ships to all 50 states per its site.
- **Spacer, rail gap (8)** (AA5008-50-20.0-00, Lyn-Tron). Aluminium round, M5 clearance, 10 mm OD, 20 mm. Dimensions: length: 20; od: 10; id: 5.17 to 5.43. Price is at 100 pieces; currency not stated on page, assumed USD. A minimum order may apply: ask first.
- **Spacer, motor gap, CHOSEN (8)** (AA5008-50-40.0-00, Lyn-Tron). Aluminium round, M5 clearance, 10 mm OD, 40 mm. Dimensions: length: 40; od: 10; id: 5.17 to 5.43. Price at 100 pieces; same notes as above.
- **Spacer, motor gap, planned size** (AA5008-50-35.0-00, Lyn-Tron). Aluminium round, M5 clearance, 10 mm OD, 35 mm. Dimensions: length: 35; od: 10; id: 5.17 to 5.43. NOT chosen: leaves only 2.2 mm between coupler and motor plate. The 36 mm page gives 404; 38 mm shows 0 in stock.
- **Tie bolt (8)** (9181029 (5 pack), Zoro (Prime-Line)). M5-0.8 x 90 socket head, class 12.9, black oxide. Dimensions: length: 90. $14.69 per 5, from a search snippet; product page refused to open. A 50 pack (G5339801) showed $15.49. Black oxide rusts outdoors: grease or paint it.
- **Rail through bolt (4)** (generic, any). M5 x 45 socket head with nyloc and washers, straight through rail and both plates. Dimensions: length: 45; stack: 32.7. Replaces T-nuts. M5 x 40 is about 0.3 mm too short for two washers and a nyloc.
- **T-nut for 2020, if used** (HNTT5-5, MISUMI). Steel slide-in nut, M5, 6 mm slot. Dimensions: slot: 6. 6.8 N.m reference tightening torque, from a catalogue search snippet; MISUMI pages refused to open. No product link verified.
- **Faster motor, 84 rpm** (5203-2402-0071, goBILDA). 93.6 kg.cm stall, about 0.67 m/s no load on a 6 in wheel. Same face and shaft: plates do not change.
- **Faster motor, 117 rpm** (5203-2402-0051, goBILDA). 68.4 kg.cm stall, about 0.93 m/s no load on a 6 in wheel. Same face and shaft: plates do not change.
- **Gearbox only, 71.2:1** (5103-0024-0071, goBILDA). Gearbox for the 84 rpm motor. Sold as a replacement for the SAME ratio motor. Swapping ratios is not stated: ask goBILDA first.
- **Gearbox only, 50.9:1** (5103-0024-0051, goBILDA). Gearbox for the 117 rpm motor. Same caution as above.
- **RoboClaw 2x15A** (3683 (IMC412), Pololu). 6 to 34 V, 15 A per channel, two quadrature encoder inputs. Dimensions: size: 53 x 74 x 23. 
- **RoboClaw 2x15A** (IMC412, goBILDA). same. ServoCity also sold out at $99.99.
- **RoboClaw 2x15A** (IMC412, RobotShop US). same. 
- **RoboClaw 2x15A** (POLOLU-3683, Core Electronics (Australia)). same, V6B. AU$172.68 before Australian tax. Only confirmed stock found. US and Hawaii shipping not checked.
- **Controller substitute, CHOSEN, part 1** (RB-Dim-47, RobotShop US). Sabertooth 2x32, 32 A per channel, 6 to 30 V, configurable current limit. Dimensions: size: 70 x 90 x 25. Chosen over the 2x12 because v6 relies on a 4.5 A limit per motor. Lowest settable limit NOT confirmed: check the manual before buying.
- **Controller substitute, CHOSEN, part 2** (Kangaroo x2, RobotShop US). Kangaroo x2 motion controller, two quadrature inputs. Gives the Sabertooth its encoder inputs. Needs different serial code from the RoboClaw.
- **Controller substitute, cheaper** (Sabertooth 2x12, RobotShop US). Sabertooth 2x12, 12 A per channel, 6 to 24 V. Dimensions: size: 59 x 75 x 17. No user-set current limit was seen on its page. Also needs the Kangaroo x2.

## Stack across the car (y, left side)

| Feature | y |
|---|---|
| Motor body, inner end | 36.7 |
| Motor plate | 161.8 to 168.15 |
| 40 mm spacers | 168.15 to 208.15 |
| Coupler (scaled) | 175.35 to 206.55 |
| Inner bearing flange face | 206.55 |
| Inner plate | 208.15 to 214.5 |
| 2020 rail and 20 mm spacers | 214.5 to 234.5 |
| Outer plate | 234.5 to 240.85 |
| Outer bearing flange face | 242.45 |
| 3.2 mm hex spacer | 242.45 to 245.65 |
| Wheel hub starts | 245.65 |
| Wheel centre | about 281, same as v6 |
| Outer wheel bearing flange | about 310.7 |
| Thin collar | about 310.7 to 317.1 |
| 127 mm hex shaft | 191.5 to 318.5 |

| Spacer | Coupler to motor plate gap | REX shaft inside coupler | Four-part bolt stack |
|---|---|---|---|
| 35 | 2.2 | 14.9 | 74.05 |
| 36 | 3.2 | 13.9 | 75.05 |
| **40** | **7.2** | **9.9** | **79.05** |

With 40 mm spacers the REX shaft still passes the coupler pinch screw, whose centre is about 5.9 mm in (scaled). A 4.76 mm (3/16 in) motor plate would add 1.6 mm of grip.

## Plate drawing numbers

- Axle at x = -220, z = 76.2.
- **Bearing bore: draw 28.55 mm.** Both shops hold +-0.13 mm, so a laser cannot promise a press fit or a slip fit. Sand it if tight; use bearing retaining compound if loose. Add a test strip with 28.45, 28.55, 28.65 and 28.75 holes. The surest route is to cut undersize and ream to 1.125 in.
- Motor plate: centre hole 14 mm; four holes 4.5 mm on a 16 mm square. Motor screws M4 x 14 (7.65 mm of thread). M4 x 16 nearly bottoms out.
- M5 holes: 5.5 mm.
- Plate outline: x -268 to -172. Inner and outer z 52 to 149. Motor plate z 52 to 134, which clears the motor cable gland.
- Inner plate: remove the corner where x is below -249 and z is above 128.
- Tie bolts (x, z): (-240, 124), (-182, 124), (-258, 64.2), (-182, 64.2). The upper two spacers touch the underside of the rail and carry load directly.
- Rail through bolts (x, z): (-236, 139.06), (-176, 139.06).
- Keep every bolt head on the outer plate at least 36 mm from the axle centre, so the turning hub flange (58.7 mm across) clears it. Put heads outside and nylocs inside.

I checked this layout as simple solids against the v6 model with the old arm, shock, mount and wheel removed. The only overlaps were the rail (intended) and floor_RL, which needs small notches at z 143 to 149. The fender, shock mount holes and wiring were not redesigned. This is a starting layout, not a finished drawing.

## Assembly order

1. Bolt the motor to the motor plate tightly. The coupler covers these screw heads later.
2. Fit the plates to the rail and tighten the rail bolts. Leave the tie bolts and cross-rail bracket loose.
3. Fit shaft and coupler. Clamp both coupler ends.
4. Turn the shaft by hand and let the motor plate settle. Tighten the tie bolts, then the bracket.

This matters because the gearbox bearings and two plate bearings are all in one line through a rigid coupler.

## Loads (estimate, hand calculation)

The rover mass on each rear wheel is not in the brief, so these use the 35 kg target. The wheel centre is 42.5 mm outside the outer bearing; the bearings are 27.9 mm apart.

| Load per wheel | Outer bearing | With a 3x bump | Static rating |
|---|---|---|---|
| 15 kg | 371 N | 1114 N | 2220 N |
| 25 kg | 619 N | 1857 N | 2220 N |
| 35 kg | 866 N | 2599 N, **over** | 2220 N |

- At 35 kg steady load the bearing has 2.6 times margin. A 3x bump at that load exceeds its static rating, which can dent the races. The air tyre softens bumps.
- The backup wheel can sit at y 264.5 and cuts the overhang to 26 mm. Its 35 kg, 3x figure is 1990 N.
- Shaft bending at 35 kg is about 65 MPa, low for 7075.
- Side thrust goes into the plates, not the gearbox: the coupler lip stops the shaft moving out and the wheel hub stops it moving in.
- The wheel twists the long rail with about 19 N.m at 35 kg. Rough lean without a cross-rail tie: 0.5 to 2 degrees. The 2020 twist stiffness is assumed.
- T-nuts: one catalogue snippet gives about 400 N before an M5 nut slips. Two per plate face would see about 455 N each at 35 kg.

## Plates: shops

- **SendCutSend** cuts 0.250 in 6061-T6 at +-0.005 in. [Its general rule](https://sendcutsend.com/faq/what-is-your-cut-tolerance/) allows holes down to half the thickness (3.2 mm); the 6061 page advises not going below full thickness. That makes 4.5 and 5.5 mm holes allowed but not ideal: confirm on the quote. No minimum quantity. [Free US shipping from $39](https://sendcutsend.com/shipping/). [Policy](https://store.sendcutsend.com/policies/shipping-policy) includes Hawaii, but whether free shipping applies there is not stated.
- **OSH Cut** [capabilities](https://oshcut.com/capabilities): same tolerance, recommended minimum hole 3.2 mm, ships to all 50 states.
- Price of $60 to $110 for six is my estimate. The nearest example found was a 4 x 2 in, 0.250 in 5052 part at $13.33 for one and $5.30 each for ten (search snippet).
- [Forum thread on bearing holes](https://www.chiefdelphi.com/t/machining-tolerances-for-hex-bearings/451819): waterjet users drew 1.126 to 1.127 in; one poster could not get good bearing holes from a laser.

## Considered and rejected

- 12 or 14 mm REX wheel end: the goBILDA 144 mm wheel is rated only 6 kg.
- AndyMark HiGrip 6 in ($14): tread only 25 mm wide.
- WCP 6 in pneumatic: tyre unavailable. WCP Colson: round bore, no ready-made hex hub found.
- ThriftyBot TTB-0001 bearings and AndyMark am-2291 hex stock: sold out.

## Not confirmed

- Could not open: VEX, Basicmicro, SuperDroid, MISUMI, mk-group and the Zoro product page. McMaster did not show its tables. No Amazon listing for the RoboClaw was found.
- Hawaii shipping was confirmed only for SendCutSend and OSH Cut. Ask AndyMark, REV, goBILDA, Lyn-Tron and RobotShop. Nothing on this list contains a lithium battery.
- Wet-concrete grip: no seller publishes a figure for either wheel.
- Pololu also shows the VClamp (3597) out of stock. The Sabertooth still needs protection for the 12 V supply, which shuts off above 14.4 V.
