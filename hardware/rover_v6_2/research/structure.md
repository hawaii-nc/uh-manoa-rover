# Rover v6.2: can it carry groceries?

> **Newer than this report:** since this was written the front end was rebuilt and all four wheels got springs. `loads_v6_2.json` and the Load check tab of `PARTS_LIST.xlsx` win where they differ. Rows here about the tie beam, shock towers, C-hubs and rigid rear drives no longer apply.

2026-12-16. Structural check of v6.2 at 20 kg of groceries, about 45 kg in all.

**Short answer**
- **As drawn: 10 kg at most, on smooth paths, once the steering stops are steel.** The printed stops can snap at any load, even empty.
- The new rear end is strong. The front end, unchanged from v4.4, is the weak half. At 10 kg and 3 g the front beam has 1.5 and the C-hub about 1.4, and a hard hit on one front wheel can still crack the pivot hub.
- **After four front-end fixes: 20 kg**, on ramps and lips up to 13 mm. Never off a curb.
- The four fixes: an upright 2040 front axle beam, metal plates on the pivot hub, solid C-hubs with a fillet (or steel ones), steel horn stops. Also buy the 12 mm pivot rod as hardened shaft. Only the 2040 beam was recalculated; the plates and the new C-hub are not designed or checked yet.
- Nothing has been built or loaded. These are calculations, so the rating counts only after the proof test below.

Safety factor = limit / number. Below 1 fails. 1 to 1.5 is marginal, or up to 2 where the part is printed, is the servo, or the limit is a guess. The same rule sets every verdict below. "g" = times the normal standing load.

## 1. What a grocery load weighs (estimate)

| Item | Weight |
|---|---|
| Gallon of milk | 3.9 kg |
| 20 lb bag of rice | 9.1 kg |
| 12 cans of food | 5.7 kg |
| 12-pack of drinks | 4.6 kg |
| 2 L bottle | 2.1 kg |
| Bread, eggs, fruit, vegetables | 2 to 4 kg |

A typical mixed 43 L tote is about 13 kg (0.3 kg per litre). A heavy one (rice, milk, cans, a bottle) is about 21 kg. So 20 kg is the right target.

**Proof test:** 30 kg standing still for 10 minutes, then a slow lap with 25 kg over a 13 mm lip. Check the front beam with a straightedge, the C-hubs for white lines, and every T-nut.

## 2. Weight, wheel loads, tipping

The v6.1 parts add up to 23.2 kg empty (printed parts matched to the slicer's weights, bought parts mostly estimated). I used 25 kg. The v5 guide's "12 to 13 kg" is far too low. Weigh it.

| Groceries | Gross | Each front wheel | Each rear wheel | Balance point height | Tips at: forward / back / sideways |
|---|---|---|---|---|---|
| 0 kg | 25 kg | 58 N | 64 N | 209 mm | 47.9 / 45.1 / 41.7 deg |
| 10 kg | 35 kg | 83 N | 89 N | 252 mm | 42.1 / 40.1 / 34.6 deg |
| 20 kg | 45 kg | 107 N | 113 N | 276 mm | 39.3 / 37.8 / 31.5 deg |
| 30 kg | 55 kg | 132 N | 138 N | 291 mm | 37.7 / 36.5 / 29.8 deg |

- Sideways is the angle where the body starts to lean onto the front stops. On all four wheels it is 47 deg at 20 kg.
- With the load 80 mm off centre and high, sideways drops to 22 deg. Still far above any sidewalk.
- The front axle rocks 3.8 deg each way, so one rear wheel can sit about 37 mm lower than the other before a wheel lifts.

## 3. What fails or is marginal at 20 kg

### Fails
| Part | Load case | Number | Limit | Safety factor | Fix |
|---|---|---|---|---|---|
| steering horn stops (6 mm printed posts on c_hub) | servo at full torque, 3.8 N m, on a 20 mm arm | 190 N | 55 (bending strength of a 6 mm PETG post, 13 mm out) | 0.29 | Replace each post with an M5 steel screw or a 5 mm steel pin through the cradle, and cap steering travel in software short of it. |
| pivot_hub (printed) | one front wheel hits hard, 300 N (estimated impact) | 51.6 MPa | 23 (printed PETG across layers (Bambu PETG HF sheet), local peak, scaled from the 136 N run) | 0.45 | Bolt a metal plate across the front and back of the hub, as for the jammed wheel case. |
| c_hub (printed) | 35 mm curb drop (4.7 g) | 33.6 MPa | 23 (printed PETG across layers (Bambu PETG HF sheet), local peak) | 0.68 | Solid print with a 6 mm fillet, or steel, and no curbs. |
| front axle beam (2020) | 35 mm curb drop (4.7 g) | 195 MPa | 145 (6063-T5 yield, typical) | 0.74 | Fit a 2040 beam standing upright (z 65 to 105). Needs a deeper beam pocket in the pivot hub and C-hubs. Also keep the rule: no curbs. |
| pivot rod, 12 mm steel | one front wheel hits at 300 N, plus weight | 281 MPa | 250 (mild steel yield) | 0.89 | Hardened 12 mm linear shaft (above 400 MPa) gives 1.4 or more. |
| braking down 15 % at 0.5 m/s2 | rear-wheel grip needed | 0.44 friction | 0.39 (wet concrete, docs placeholder) | 0.89 | Stay on ramps of 10 % or less when wet. |
| pivot_hub (printed) | one front wheel jammed, rear wheels push 136 N | 23.4 MPa | 23 (printed PETG across layers (Bambu PETG HF sheet), local peak at the 4 mm pocket wall, if the two M5s carry half the twist (0.5 if they carry none)) | 0.98 | Bolt a 3 mm steel or 1/4 in aluminium plate across the front and back of the hub so the two M5s and the plates carry the twist. Stopgap: 10 mm pocket walls, 100 % infill. |

### Marginal
| Part | Load case | Number | Limit | Safety factor | Fix |
|---|---|---|---|---|---|
| tie beam corner brackets (T-nuts slide along the beam) | 35 mm curb drop, about 790 N pull | 790 N | 800 (same) | 1.01 | If they slip the rail leans about 0.7 deg per g; nothing breaks. A bolt through the beam end stops it. |
| front axle beam (2020) | 20 mm drop off an edge (3.3 g) | 139 MPa | 145 (6063-T5 yield, typical) | 1.04 | Fit a 2040 beam standing upright (z 65 to 105). Needs a deeper beam pocket in the pivot hub and C-hubs. |
| steering servo (3.8 N m at 7.4 V) | 13 mm lip taken square, front wheel | 3.62 N m | 3.8 (MKS HBL380 stall torque, sellers' pages) | 1.05 | Choose a 6 N m (60 kg cm) class servo in the same 40 x 20 mm case, keep lips to 6 mm at full load, or shorten the 50 mm scrub arm. |
| c_hub (printed) | 3 g bump | 21.5 MPa | 23 (printed PETG across layers (Bambu PETG HF sheet), local peak at the neck beside the kingpin ear) | 1.07 | Print solid (100 % infill, 6 walls) and add a 6 mm fillet at the neck: about 1.5 or better. Best: a bent or bolted 3 mm steel C-bracket. |
| front axle beam (2020) | 3 g bump | 125 MPa | 145 (6063-T5 yield, typical) | 1.16 | Fit a 2040 beam standing upright (z 65 to 105). Needs a deeper beam pocket in the pivot hub and C-hubs. |
| rear hex bearings (am-2986) | 35 mm curb drop, air tyre | 1756 N | 2220 (maker static rating) | 1.26 | Small margin. A 100 mm drop (about 3100 N) dents them. |
| front axle beam (2020) | 13 mm lip at 0.47 m/s (2.4 g) | 101 MPa | 145 (6063-T5 yield, typical) | 1.44 | Fit a 2040 beam standing upright (z 65 to 105). Needs a deeper beam pocket in the pivot hub and C-hubs. |
| front axle beam (2020) | one front wheel jammed, rear wheels push 136 N, plus weight | 101 MPa | 145 (6063-T5 yield, typical) | 1.44 | Fit a 2040 beam standing upright (z 65 to 105). Needs a deeper beam pocket in the pivot hub and C-hubs. |
| tote guides (printed, 4 mm wall) | 0.5 g sideways or braking jolt, 54 N each on two guides | 14.1 MPa | 23 (printed PETG across layers (Bambu PETG HF sheet), local peak at the wall foot) | 1.63 | Make the wall 8 mm with a gusset, or use a 40 mm steel corner bracket, and strap the tote down. |
| braking down 8.3 % at 0.5 m/s2 | rear-wheel grip needed | 0.24 friction | 0.39 (wet concrete, docs placeholder) | 1.63 | none |
| steering servo (3.8 N m at 7.4 V) | 6 mm lip taken square | 2.27 N m | 3.8 (stall torque) | 1.67 | none |
| steering servo (3.8 N m at 7.4 V) | turning the wheel while parked | 2.09 N m | 3.8 (stall torque) | 1.82 | Steer only while rolling (0.55 N m). |
| climbing 8.3 % ramp | rear-wheel grip needed | 0.2 friction | 0.39 (wet concrete, docs placeholder) | 1.95 | none |
| tie beam corner brackets (T-nuts slide along the beam) | 3 g bump, 405 N pull on 2 M5 per end | 405 N | 800 (about 400 N slip per M5 T-nut, one catalogue snippet) | 1.98 | Tighten evenly, use threadlocker, recheck after the proof test. |

## 4. What is fine

| Part | Load case | Number | Limit | Safety factor | Fix |
|---|---|---|---|---|---|
| pivot_hub (printed) | 3 g bump, straight up | 1.0 MPa | 23 (printed PETG across layers (Bambu PETG HF sheet)) | 23.0 | none |
| rear drive plates, 1/4 in 6061 | 3 g bump, outer plate, bearing hole pressure | 5 MPa | 276 (6061-T6 yield) | 55.2 | none |
| rear drive plates, 1/4 in 6061 | wheel sliding sideways, plates bending | 6 MPa | 276 (6061-T6 yield) | 46.0 | none |
| rear shaft, 1/2 in hex 7075 | 3 g bump, 43.7 mm overhang | 70 MPa | 480 (7075-T6 yield) | 6.86 | none |
| rear hex bearings (am-2986) | 3 g bump, outer bearing | 904 N | 2220 (maker static rating) | 2.46 | none |
| rear air wheel (am-4189) | 3 g bump | 340 N | 534 (maker rating, 120 lb) | 1.57 | none |
| rail bolts, 2 x M5 x 45 through the rail | 3 g bump, shear in each | 450 N | 4500 (M5 class 8.8 shear (estimate)) | 10.0 | Torque about 4 N m with washers: the rail squashes if overtightened. |
| tie beam (2020, 416 mm) | 3 g bump, straight pull | 2.5 MPa | 145 (6063-T5 yield, typical) | 58.0 | none |
| long rails (2020, drilled) | 3 g bump | 13 MPa | 145 (6063-T5 yield, typical) | 11.15 | none |
| cross rail at x 305 (carries the front pivot rod) | 3 g bump | 47 MPa | 145 (6063-T5 yield, typical) | 3.09 | none |
| other cross rails | 3 g bump | 24 MPa | 145 (6063-T5 yield, typical) | 6.04 | none |
| corner brackets, rear cross rails | 3 g bump, joint moment | 7 N m | 22 (two brackets, M5 T-nut pull about 1500 N (estimate)) | 3.14 | Without the tie beam this would be about 17 N m. |
| deck beams (2020) | 3 g, half the load as one point mid-beam | 37 MPa | 145 (6063-T5 yield, typical) | 3.92 | none |
| deck posts (printed) | 3 g, half the load on one beam | 3.4 MPa | 34 (printed PETG along layers (Bambu PETG HF sheet)) | 10.0 | none |
| shock towers, now only beam seats (printed) | 3 g, half the load on one beam | 5.5 MPa | 23 (printed PETG across layers (Bambu PETG HF sheet)) | 4.18 | Only while the deck beams are bolted on: they stop the towers folding inward. |
| tiles T1/T2 (printed) | 3 g, 2.8 kg battery between two cross rails | 2.8 MPa | 34 (printed PETG along layers (Bambu PETG HF sheet)) | 12.14 | The floor sheet under them is only about 1 mm thick: hang nothing heavy on it. |
| pivot rod, 12 mm steel | 3 g bump | 159 MPa | 250 (mild steel yield) | 1.57 | Buy a hardened or 1045 12 mm shaft, not soft rod. |
| rod supports (printed) | one front wheel jammed, 136 N | 2.2 MPa | 34 (printed PETG along layers (Bambu PETG HF sheet)) | 15.45 | none |
| knuckles (printed) | one front wheel jammed, 136 N, plus weight | 9.3 MPa | 34 (printed PETG along layers (Bambu PETG HF sheet)) | 3.66 | Print with 100 % infill: a triple hit (400 N) leaves only 1.2. |
| kingpins, M8 screws | 3 g bump | 76 MPa | 640 (class 8.8 yield) | 8.42 | none |
| kingpin bearings, 608 | 3 g bump, end load | 295 N | 685 (half the 1370 N static rating) | 2.32 | none |
| stub axles, 1/2-13 bolt | 3 g bump | 47 MPa | 570 (grade 5 yield, rounded down) | 12.13 | none |
| tipping sideways | parked on a cross slope, load centred, before the front stops touch | 5 % slope | 61 (31.5 deg) | 12.2 | none |
| tipping sideways | load 80 mm off centre and high | 5 % slope | 41 (22.4 deg) | 8.2 | Keep heavy items low and in the middle. |
| tipping forward / back | 8.3 % ramp | 8.3 % slope | 78 (37.8 deg back, 39.3 deg forward) | 9.4 | none |

## 5. The new rear module

- **Lean.** Each wheel sits 57 mm outside its rail and twists it with 6.5 N m standing. With the tie beam the rail leans 0.01 to 0.02 deg in the model (plates taken as rigid; expect under 0.1 deg). Without it: 0.3 to 0.7 deg. Keep the tie beam.
- **Rigid rear is the right call.** The old spring (1.25 N/mm) needed about 46 mm of preload at 20 kg, more than the shock's whole 40 mm stroke. 1/8 buggy rear springs sell at about 0.5 to 0.8 N/mm, so it would have sat on its stops even with no cargo.
- **What it costs.** A working spring would have cut a 13 mm lip from about 2.9 g to 1.4 g at the rear. The front never had springs, so front camera shake does not change much.
- **Condition: keep the air tyres.** On hard 65A wheels the rear sees about 3.8 g on the same lip. Run 20 to 30 psi and check for flats.
- **Motor alignment.** The shaft runs in two plate bearings and is clamped to the motor. Tighten the four motor screws last, while turning the shaft by hand.

## 6. Bumps at 0.47 m/s, 20 kg aboard

| Event | Front wheel | Rear wheel (air tyre) | Result |
|---|---|---|---|
| 13 mm lip | 260 N (2.4 g) | 324 N (2.9 g) | holds |
| 20 mm drop | 357 N (3.3 g) | 459 N (4.0 g) | front beam at its limit (139 of 145 MPa) |
| 35 mm curb drop | 503 N (4.7 g) | 660 N (5.8 g) | front beam bends for good, C-hubs may crack |
| 100 mm curb drop | 873 N (8.1 g) | 1171 N (10.3 g) | breaks the front end and dents the rear bearings |

Even at 10 kg a 35 mm drop puts about 164 MPa in the front beam (limit 145). With the 2040 beam the 35 mm drop gives about 80 MPa in the beam, but the printed C-hubs would then be the next to go.

It also cannot climb a 35 mm curb: the push needed is more than the rear tyres can grip.

## 7. How sure is this

**Computed:**
- Part weights from the CAD volumes, balance point, wheel loads, tip angles.
- Frame forces: a 3D beam model of the rails, deck, towers and tie beam, with stiff and soft corner joints.
- Stress in the front printed parts, tower and tote guide: a small finite element model of the real shapes (1 to 1.5 mm cubes), checked against a textbook beam to 6 %. Printed parts were then marked up 10 to 40 % for infill.
- Rear plates, shaft, bearings, bolts, rod, stub axles: hand formulas.

**Estimated:**
- Bump forces: simple spring and mass model. Tyre stiffness is a guess (front 250, rear air tyre 80 N/mm). Trust them to about 30 %. Rerun at 45 kg in `dyn45.py`.
- 300 N for a hard one-wheel hit.
- T-nut pull and slip limits: no maker's figure was found for this slot.
- Printed strength is from a data sheet test bar. Hot sun and months of load lower it. Keep steady stress under about 8 MPa; the C-hub neck peaks near 10, one more reason to fix it.
- Local peaks sit on small spots at sharp corners, so a part at 1.0 may survive. It is not a margin to plan on.
- Cheap 2020 may be weaker than 145 MPa (the minimum for 6063-T5 is about 110). Then the front beam fails at 3 g.

**Not checked:** fatigue, hood and body loads, heat, the tote itself (still a placeholder), a 2040 front beam's clearance in CAD.

Sources: [80/20 20-2020 profile](https://8020.net/20-2020.html) (I = 0.6826 cm4; the CAD rail gives the same), [Bambu PETG HF sheet, mirror](https://device.report/m/786f742fa054b8cdfea6c523800949d26b5fa3639447ef2cc6199ea0b27ad72e.pdf) (34 MPa along, 23 MPa across layers), [HBL380 servo](https://www.chiefaircraft.com/mks-hbl380.html), [buggy springs](https://www.adrenalinercracing.com/products/hb-racing-83mm-big-bore-shock-spring-red-2-75-8gf). These were read as search results, not opened page by page. Bearing and wheel ratings are from `drive_parts.md`.
