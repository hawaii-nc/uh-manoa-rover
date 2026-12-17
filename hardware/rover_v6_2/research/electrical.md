# Power and wiring for the Xavier rover

> **Newer than this report:** the parts list makes the Bioenno 20 Ah battery the default, because its ratings are published, and uses an XT90-S pull-out key in place of the SW1 switch. The wiring was then checked wire by wire in `../wiring_diagram.html` (fuses 30, 15, 10, 5 and 3 A, a 5 A fuse for the Jetson, two bumper switches read by the Jetson): that page wins for wiring, `PARTS_LIST.xlsx` for parts.

Date: 2026-12-16. Nothing here has been built or tested. "Read" means I opened the page or the maker's document. "Estimate" means I worked it out. The same data is in `electrical.json`.

## 1. Decisions

1. **Use one 12.8 V LiFePO4 battery wired straight to the loads, through fuses.** LiFePO4 is a lithium battery type that is hard to set on fire. "4S" means four cells in a row. Drop the 48 V pack and everything that steps 48 V down.
2. **Battery: X2Power SLIL12-30DCM-BT, 30 Ah, $249.99, from Batteries Plus in Aiea, but only after one phone call** (808-556-8671). Ask: "Is it rated for at least 25 A continuous, and may it lie on its side?" The maker does not publish either. If the answer is no or "don't know", buy the Bioenno BLF-1220AS instead.
3. **Both Xavier kits run straight from this battery. No regulator.**
4. **Motor controller: buy the RoboClaw 2x15A at Pololu now. It is in stock (27).** I loaded the live page twice today. The count is filled in after the page loads, so tools that fetch only the raw page see "backorders allowed" and report it as sold out. The Sabertooth plus Kangaroo is not needed.
5. **E-stop: one button with two contacts, two relays, and a 1 ohm resistor across each motor when stopped.** It cuts motor power and turns a roll-away into a slow creep. It is not a parking brake: carry a wheel chock.
6. **Charger: NOCO GENIUS5 in LITHIUM mode**, through a recessed socket in the rear plate.

Parts total: about **$852** with a Xavier NX, **$890** with an AGX Xavier, including the battery, charger, a $70 SSD and the optional sensor and buffer chip. Shipping and tax are extra.

## 2. Battery

| | 48 V pack (v6.1) | 12.8 V LiFePO4 (chosen) |
|---|---|---|
| Voltage range | 33.6 to 54.6 V | about 10.0 V (battery cuts off) to 14.6 V (charging) |
| Jetson (9 to 20 V) | needs a converter | direct |
| 12 V motors | needs a 10 A converter | direct |
| Braking energy | converter cannot take it back, so a clamp and a resistor burn it | goes into the battery |
| Parts it needs | 2 converters, 2 servo regulators, solid state relay, clamp, resistor, 58 V fuses: over $240 | one $56 servo supply |
| Danger | 54 V can hold an arc when a live plug is pulled | 14.6 V does not shock; a short circuit is still a fire risk, hence the fuse at the battery |
| Getting it to Hawaii | large lithium packs rarely ship by air | can be collected in Aiea |

**What would change my mind:** 24 V or 48 V motors, a need for more than about 8 hours, or a measured dip below 10.5 V at the Jetson plug when the motors start. For the last one, put a Mean Well DDR-60G-12 (9 to 36 V in, steady 12 V 5 A out, about $33 to $60, US stock not checked) in the Jetson feed only.

**Choices**

| | X2Power 30 Ah (first) | Bioenno BLF-1220AS 20 Ah (backup) |
|---|---|---|
| Energy | 384 Wh | 256 Wh |
| Continuous current | **not published: ask** | 30 A |
| Peak current | **not published: ask** | 40 A for 5 s |
| Size on its side | 181 x 165, 76 high | 182 x 171, 77 high |
| Weight | about 3.2 kg (estimate) | 2.6 kg |
| Terminals | M8 threaded inserts | screw terminals |
| Price | $249.99, page showed 15 % off with code MERRY15 to 12/29 | $204.99 |
| Hawaii | store pickup in Aiea; stock there not confirmed | maker states USPS ground only, slow |
| On its side allowed? | not confirmed | not stated by the maker |

Both fit the 300 x 195 x 78 mm bay only on their side, with 1 to 2 mm of height to spare. Measure the real battery before printing the tray. Allow 30 mm in front of the terminals.

Other options read: Battle Born BBBS2012 (20 Ah, $179, 20 A maximum, which is below the peak here; Hawaii shipping not confirmed) and Amped Outdoors 30 Ah Tall (30 A continuous, $189.99, but the seller ships to the 48 states only). I found no small LiFePO4 battery at West Marine, Home Depot, Lowe's or Walmart in Honolulu. Battery Bill's in Honolulu sells LiFePO4: call them. Amazon usually will not send lithium batteries to Hawaii by air.

## 3. Power budget and run time

Estimates, for 40 kg total and 0.44 m/s. Firm inputs: the motor data (9.2 A stall, 0.25 A free) and the D435i maximum of **3.40 W each** ([RealSense data sheet](https://www.realsenseai.com/wp-content/uploads/2026/03/RealSense-D400-Series-Datasheet-Mar-2026.pdf), table 7-8; at most 0.7 A at 5 V).

| Average watts | Xavier NX | AGX Xavier |
|---|---|---|
| Jetson without cameras | 18 | 30 |
| 4 cameras | 11.6 | 11.6 |
| 2 motors, mostly flat | 12.6 | 12.6 |
| 2 steering servos | 5.0 | 5.0 |
| Relay coils | 3.0 | 3.0 |
| Fan, sensors, logic | 1.5 | 1.5 |
| **Total** | **51.7** | **63.7** |
| Energy for 4 h / 6 h | 207 / 310 Wh | 255 / 382 Wh |
| **Run time, 30 Ah** (90 % used) | **6.7 h** | **5.4 h** |
| Run time, 20 Ah | 4.5 h | 3.6 h |

- Motors, both together: 13.4 W flat (0.56 A each), 37.2 W on an 8.3 % ramp (1.41 A each), about 56 W stalled at the 4.5 A limit.
- Everything at its worst at once: about 289 W, or 23.3 A, for under a second. This is why the battery must be good for 25 A and the main fuse is 30 A.
- On the ramp at 40 kg the motors need about 12.6 V to hold 0.44 m/s. The rover will slow a little on a ramp when the battery is low.
- Expected voltage dip at 15 A: about 0.5 V (estimate). Measure it at the Jetson plug.

## 4. The two Jetson kits

**Telling them apart:** AGX Xavier is a 105 x 105 x 65 mm block with a big black heatsink, one USB-A port and two USB-C ports. Xavier NX is a flat open board, about 100 x 79 mm, with a small fan and four USB-A ports.

| | AGX Xavier (P2972) | Xavier NX (P3518) |
|---|---|---|
| Size | 105 x 105 x 65 | 103 x 90.5 x 34.66 with its base; board 100 x 79 |
| Mounting | remove the feet (M3), bolt up from below; hole spacing not published, measure | about 86 x 58 mm holes on the bare board (scaled from NVIDIA's drawing, check) |
| Power input | 9 to 20 V, 5.0 A max | 9 to 20 V, 3.5 A max |
| Plug | 5.5 x 2.5 mm, centre positive (size from NVIDIA forum posts) | 5.5 x 2.5 mm, 9.5 mm long, centre positive |
| At 14.6 V (full, charging) | fine, 5.4 V under the limit | fine, same |
| At 12.8 V | up to 64 W | up to 45 W |
| At 10.0 V (battery cutoff) | works, only 1 V of room, up to 50 W | works, only 1 V of room, up to 35 W |
| Regulator | none | none |
| Fuse | 7.5 A | 5 A |
| Power mode to use | 30 W | 15 W. The 20 W mode plus four cameras comes close to the 3.5 A limit |
| Ports for four cameras | not enough: **powered hub needed** | four USB-A ports, **no hub at first** |
| USB power | hub gives 2 A a port, 5 A total | 3.0 A for each pair of ports; two cameras use 1.4 A at most |
| I2C pins 3 and 5 | bus 8 | bus 8 |
| Serial pins 8 and 10 | `/dev/ttyTHS0` likely, check `ls /dev/ttyTHS*` | `/dev/ttyTHS0` |
| Header voltage | **jumper J514 must be on pins 1-2 (3.3 V)**; 2-3 gives 1.8 V | always 3.3 V |
| Header supply | 5 V 1.0 A | 5 V 0.5 A, 3.3 V 0.1 A |
| Wi-Fi and Bluetooth | not included, card needed | card included |
| Storage | 32 GB on board plus an M.2 NVMe slot | microSD plus an M.2 NVMe slot |
| Last software | JetPack 5.1.x (Ubuntu 20.04), now 5.1.7. Not JetPack 6 | same |

Sources: [AGX carrier specification](https://cdn.shopify.com/s/files/1/1913/0443/files/SP-09778-001_v2.0.pdf), [NX carrier specification](https://wiki.amovlab.com/static/pdf/JetsonNX%e8%af%b4%e6%98%8e%e4%b8%8e%e5%88%b7%e5%86%99%e8%af%b4%e6%98%8e%e4%b9%a6.pdf) (a copy), [JetPack 5.1.7](https://developer.nvidia.com/embedded/jetpack-sdk-517), [AGX header pins](https://jetsonhacks.com/nvidia-jetson-agx-xavier-gpio-header-pinout/).

**USB 3 for four cameras.** Depth 848 x 480 plus colour 640 x 480, both at 30 frames a second, is about 0.34 Gbit/s a camera, or 1.4 Gbit/s for four. One 5 Gbit/s link carries that. All eight streams at 1280 x 720 need about 3.5 Gbit/s, which is more than a 5 Gbit/s link really delivers (about 3.2, from memory). Use the lower setting.
- NX: all four ports share one hub on the board, and [owners report cameras dropping out](https://forums.developer.nvidia.com/t/xavier-nx-usb-3-0-cameras-dropout-or-cant-be-enumerated-when-there-is-more-than-1/201568). Test four at once early. If one drops, try 15 frames a second, then the powered hub.
- Every camera cable and the hub cable must say USB 3 or 5 Gbit/s.
- v6.1 says to build the camera software with `FORCE_RSUSB_BACKEND`. The [RealSense Jetson guide](https://github.com/IntelRealSense/librealsense/blob/master/doc/installation_jetson.md) warns that method is limited with several cameras. Use the normal kernel method.

## 5. Stop circuit

| Part | Button out | Button pressed, wire broken, or power off |
|---|---|---|
| K1 (40 A) | closed, controller has power | open, motor power cut |
| K2 pole 1 | servo supply on | servo supply off |
| K2 pole 2 | open | pulls RoboClaw S3 low: controller brakes and reports an e-stop |
| K2 poles 3 and 4 | open | 1 ohm across each motor |

- Contact A runs K1 and contact B runs K2, on separate wires. Either one alone stops the drive.
- The motors are never disconnected from the controller. [Basicmicro's manual](https://www.superdroidrobots.com/docs/roboclaw_user_manual.pdf) says that can destroy it. The manual also asks for the diode (D1) and the precharge resistor (R1) across the switch.
- The Jetson stays on and learns of the stop from the controller's status over serial, so pin 11 is no longer used. Software must wait for a person to re-arm after the button is released.
- S3 is an extra. Do not count on it alone: an open wire there does not trip.
- Bumpers go to the Jetson only, so the rover can still back away.

**Will it roll on an 8.3 % ramp?** Estimate. The ramp pushes each motor with 0.5 to 0.64 N.m at 25 kg, and 0.89 to 1.14 N.m at 45 kg. The gearbox alone resists about 0.4 to 0.8 N.m.

| Total mass | v6.1 (motors left open) | With the 1 ohm resistors |
|---|---|---|
| 25 kg | may hold or may creep | holds, or creeps at about 1 cm/s |
| 45 kg | rolls and keeps speeding up | creeps at about 0.5 to 4 cm/s |

At full speed the resistors brake with about 5 A a motor, so expect a hard stop and perhaps a short skid. With the rover off the motors stay braked: unplug the motor bullets to push it by hand. On a ramp, turn the front wheels toward the curb and put a rubber wedge behind a rear wheel.

## 6. Settings

- RoboClaw: packet serial 38400, address 0x80, timeout 0.2 s, current limit 4.5 A a motor, S3 = E-Stop (the non-latching choice), lowest main battery 11.0 V, highest main battery 16.0 V.
- Battery voltage, averaged over 10 s: warn at 12.8 V, stop driving at 12.4 V, shut the Jetson down at 12.0 V. The battery's own cutoff near 10 V is the last resort. These are starting values: check them against your battery.
- Servo supply: 7.4 V, measured with a meter before any servo is connected.

**First power-up order:** check plus and minus with a meter; power with every fuse out except F1; add C5 and test the button (both relays click); add C1 and measure at the controller; add C3 and measure 12 to 14 V at the barrel plug, centre positive, before it goes into the Jetson; add C2 last. Keep the wheels off the ground.

## 7. Wrong or dangerous in v6.1

1. One solid state relay does the whole e-stop. These usually fail switched **on**, and nothing backs it up.
2. After an e-stop the motors are left open, so a loaded rover can roll down a ramp.
3. The 48 V to 12 V converter switches off above 14.4 V and stays off. Safety then depends on the clamp being set to 13.5 V.
4. No diode or precharge resistor around the cut-off, which the controller manual asks for.
5. The 10 k ohm pull-ups on pins 11, 13 and 15 are too weak for a Xavier. Those pins (13 and 15 on both kits, 11 on the NX) pass through a level shifter (TXB0108) that holds its last state through about 4 k ohm. A pressed bumper would reach only about 0.9 V and read as "not pressed". 1 k ohm gives about 2.6 V, above the 2.1 V needed. NVIDIA and TI recommend only weak resistors on these pins, so this goes against their general advice: test each switch before driving.
6. The 1 k and 2 k divider on the controller's serial output is wrong. That output is already 3.3 V, so the divider leaves 2.2 V, which is marginal.
7. Orin Nano details do not apply: I2C is bus 8, not 7, and JetPack 6 will not install.
8. Each 5 A servo regulator is below the 5.8 A that one HBL380 can draw at 7.4 V.

## 8. Parts

Sellers: AutomationDirect's [Hawaii terms](https://cdn.automationdirect.com/static/specs/adshipoptionshiak.pdf) give free 2-day shipping over $49 (S1, S1-B, K2 and KS2 come to about $36, so add a spare K2 and socket). Hawaii shipping from the other sellers was not checked item by item.

### Stage 1 power on the bench

| Ref | Part | Number | Qty | Price | Stock | Size mm, weight g | Need | Confirmed |
|---|---|---|---|---|---|---|---|---|
| BAT | Battery, first choice: 12.8 V 4S LiFePO4, 30 Ah, 384 Wh, M8 insert terminals. BMS amps NOT published | [SLIL12-30DCM-BT](https://www.batteriesplus.com/product-details/marine_rv/battery/x2power/slil12=30dcm=bt) (Batteries Plus (store in Aiea, Oahu, 808-556-8671)) | 1 | $249.99 | page: ship to home available; call Aiea for store stock | 181 x 76 x 165 upright; on its side 181 x 165 x 76 high; about 3200 (estimate) | required | page read; continuous amps, peak amps, weight and side mounting NOT confirmed: ask before paying |
| BAT-B | Battery, backup (buy instead of BAT, not as well): 12.8 V 4S LiFePO4, 20 Ah, 256 Wh, 30 A continuous, 40 A for 5 s | [BLF-1220AS](https://www.bioennopower.com/products/12v-20ah-lfp-battery-abs-blf-1220as) (Bioenno Power) | 0 | $204.99 | orderable when read; ships to Hawaii by USPS ground only | 182 x 77 x 171; 2600 | optional | ratings and price read; side mounting not stated by the maker |
| F1 | Main fuse holder, inline: ATO/ATC blade, 12 AWG leads, 30 A max, with 30 A fuse | [Bussmann BP/HHG-RP](https://www.zoro.com/eaton-bussmann-30-amp-no12-atc-inline-blade-fuse-holder-bphhg-rp/i/G321881880/) (Zoro) | 2 | $5.29 | not read (page refused to open) | about 60 x 25 x 20 (estimate); 20 | required | price from a search snippet; page blocked |
| SW1 | Main on/off switch: single circuit battery switch, 3/8 in studs, positive side only | [Blue Sea 6006](https://powerwerx.com/blue-sea-6006-battery-switch-on-off) (Powerwerx) | 1 | $36.39 | in stock | 72 x 72 face; 295 | required | yes |
| FB1 | Fuse block with negative bus and cover: 6 blade fuse circuits, 30 A each, 100 A block, 32 V | [Blue Sea 5025](https://www.fisheriessupply.com/blue-sea-systems-st-blade-fuse-blocks) (Fisheries Supply) | 1 | $52.36 | 53 in stock | 124.3 x 84.2 x 38; about 200 (estimate) | required | yes |
| FUSE | ATO blade fuses, 32 V: 2 each of 30, 15, 10, 7.5, 5, 3 A | any Littelfuse or Bussmann ATO (any auto parts shop) | 1 | $10.00 | local | ;  | required | price is an estimate |
| J1 | Barrel plug for the Jetson: 5.5 mm outside, 2.5 mm inside, solder, 5 A, centre positive | [Switchcraft 760Z](https://www.digikey.com/en/products/detail/switchcraft-inc/760Z/13905774) (DigiKey) | 1 | $6.90 | 143 in stock | mates 5.5 x 2.5; 10 | required | yes |
| D2 | Surge clamp diode (TVS) across the Jetson feed: 15.3 V standoff, 17.1 V breakdown min, 25.2 V clamp at full surge current | [1.5KE18A](https://www.digikey.com/en/products/detail/littelfuse-inc/1-5KE18A/688015) (DigiKey (Littelfuse)) | 2 | $1.06 | 19,402 in stock | 5.3 dia x 9.5 body; 1 | required | yes |
| CHG | Charger: 12 V lithium mode, 5 A, 14.5 to 14.6 V, IP65 | [NOCO GENIUS5](https://www.bestbuy.com/product/noco-genius5-5a-6v-12v-smart-battery-charger-automatic-maintainer-trickle-charger-for-lead-acid-lithium/J7GRLJ8XJZ) (Best Buy) | 1 | $69.95 | sold at Best Buy, Ace, auto shops; stock not read | 117 x 74 x 48; 680 | required | price from a search result; size from the maker data sheet; sources give both 14.5 and 14.6 V |
| J2 | Charge socket on the rover: D-size panel socket, recessed contacts, screw terminals | [Neutrik NL4MP-ST](https://www.parts-express.com/Neutrik-NL4MP-ST-Speakon-4-Pole-Panel-Mount-092-053) (Parts Express) | 1 | $5.19 | 261 in stock | 26 x 31 flange, about 24 mm hole (from memory, measure); 15 | required | price and stock from a search snippet |
| P1 | Charge plug on the charger lead: mates NL4MP, screw terminals | [Neutrik NL4FXX-W-S](https://www.markertek.com/product/nl4fxx-w-s/neutrik-nl4fxx-w-s-speakon-xx-series-4-pole-cable-end-green-chuck-style-strain-relief-for-cables-6-12mm-each) (Markertek) | 1 | $5.88 | in stock | ; 80 | required | price and stock from a search snippet |
| LUG | Crimp lugs, ferrules, 6.3 mm push-on tabs, heat shrink: M8 ring x2, 3/8 in ring x3, no. 10 ring x3, 6.3 mm female x8, 12 and 16 AWG | generic (any auto or marine shop) | 1 | $20.00 | common | ; 50 | required | price is an estimate |

### Stage 2 drive and e-stop

| Ref | Part | Number | Qty | Price | Stock | Size mm, weight g | Need | Confirmed |
|---|---|---|---|---|---|---|---|---|
| RC1 | Motor controller: 2 channels, 15 A each, 30 A peak, 6 to 34 V, two encoder inputs, separate logic supply input | [RoboClaw 2x15A, Pololu 3683 (IMC412)](https://www.pololu.com/product/3683) (Pololu) | 1 | $99.95 | 27 IN STOCK, read twice on the live page today | 74 x 52 x 23 (one Pololu page says 17: allow 23); 60 | required | yes |
| RC1-B | Motor controller, backup in the same family: 30 A per channel, same wiring and software | [RoboClaw 2x30A, Pololu 3684](https://www.pololu.com/product/3684) (Pololu) | 0 | $134.95 | 31 in stock | 74 x 52 x 23 (one Pololu page says 17: allow 23); 60 | optional | yes |
| RC1-C | Motor controller, last resort: Sabertooth 2x32 plus Kangaroo x2 encoder board | [RB-Dim-47 and Kangaroo x2](https://www.robotshop.com/products/sabertooth-dual-2x32a-6v-24v-regenerative-motor-driver) (RobotShop US) | 0 | $148.98 | in stock per the drive report; maker page says about 4 weeks | 70 x 90 x 25 plus the small board;  | optional | price is the sum of $124.99 and $23.99; details NOT confirmed |
| ENC | Encoder breakout cable: JST-XH 4 pin to four single sockets, 300 mm | [3801-0919-0300](https://www.gobilda.com/encoder-breakout-cable-4-pos-jst-xh-mh-fc-to-4-x-1-pos-tjc8-mh-fc-300mm-length/) (goBILDA) | 2 | $3.99 | in stock | 300 long; 10 | required | yes; wire order not printed on the page: read it off the plug |
| BUL | 3.5 mm bullet connectors: pairs, to mate the motor leads | generic (any hobby shop) | 1 | $8.00 | common | ; 10 | required | price is an estimate |
| S1 | E-stop button: 22 mm hole, 40 mm red mushroom, twist to release, 1 NC block supplied, IP65 | [GCX3131](https://www.automationdirect.com/adc/shopping/catalog/pushbuttons_-z-_switches_-z-_indicators/22mm_emergency_stop_pushbuttons/gcx3131) (AutomationDirect) | 1 | $12.00 | 399 in stock | 40 head, 22 hole; 60 | required | yes |
| S1-B | Second NC contact block: pack of 2, clips beside the first | [ECX1030-2](https://www.automationdirect.com/adc/shopping/catalog/pushbuttons_-z-_switches_-z-_indicators/22mm_pushbutton_-a-_switch_accessories/ecx1030-2) (AutomationDirect) | 1 | $8.75 | 20 packs in stock | about 30 x 10 x 38 each (estimate); 15 | required | yes |
| K1 | Motor power relay: 12 V coil 103 ohm, 40 A normally open contact, coil 10 to 16 V, bracket | [Panasonic CB1-M-12V](https://www.digikey.com/en/products/detail/panasonic-industry/CB1-M-12V/646983) (DigiKey) | 1 | $5.38 | 636 in stock | 26 x 22 x 25 plus bracket and 6.3 mm tabs; 33 | required | yes |
| K2 | Stop relay, 4 poles: 12 V DC coil, 4 changeover contacts, 15 A | [784-4C-12D](https://www.automationdirect.com/adc/shopping/catalog/relays_-z-_timers/electro-mechanical_relays/cube_relays_(784_series)/784-4c-12d) (AutomationDirect) | 1 | $9.75 | 96 in stock | 40.5 x 27.4 x 39 (46 with pins); 80 (estimate) | required | yes; coil amps not published, about 0.13 A assumed |
| KS2 | Socket for K2: 14 screw terminals, 12 to 20 AWG, screw or DIN rail mount | [784-4C-SKT-1](https://www.automationdirect.com/adc/shopping/catalog/relays_-z-_timers/relay_sockets/784-4c-skt-1) (AutomationDirect) | 1 | $5.75 | 402 in stock | 79.2 x 49.8 x 29.5; about 69 high with the relay; 110 | required | yes |
| RB1/RB2 | Brake resistors: 1 ohm, 25 W, aluminium case | [Ohmite HS25-1R-F](https://www.digikey.com/en/products/detail/ohmite/HS25-1R-F/5307701) (DigiKey) | 2 | $7.11 | 196 in stock | 27.3 x 14.2 body (wider over the feet) x 14.8; 15 | required | yes |
| D1 | Return diode across K1: 45 V 10 A Schottky, TO-220 | [onsemi MBR1045G](https://www.digikey.com/en/products/detail/onsemi/MBR1045G/918579) (DigiKey) | 1 | $2.82 | 10,703 in stock | 10 x 15 x 4.6; 2 | required | yes |
| R1 | Precharge resistor across K1: 1 k ohm, 1/2 W | any metal film (DigiKey, Adafruit, local) | 1 | $0.20 | common | 10 long; 1 | required | price is an estimate |
| D3/D4 | Coil diodes: 1N4007 | 1N4007 (any) | 2 | $0.20 | common | 5 long; 1 | required | price is an estimate |

### Stage 3 steering and sensors

| Ref | Part | Number | Qty | Price | Stock | Size mm, weight g | Need | Confirmed |
|---|---|---|---|---|---|---|---|---|
| BEC1 | Servo supply: 10 A, 2S to 6S input, set to 7.4 V (choices 6.0, 7.4, 8.4), 15 A peak | [Spektrum SPMX-1016](https://www.horizonhobby.com/product/spektrum-10a-2-6s-adjustable-ubec/SPMX-1016.html) (Horizon Hobby) | 1 | $55.99 | in stock | not published in what I read; about 40 (estimate) | required | price and stock yes; volts and peak from search results |
| PWM1 | Servo signal board: 16 channel PWM over I2C | [Adafruit 815 (PCA9685)](https://www.adafruit.com/product/815) (Adafruit) | 1 | $14.95 | 94 in stock | 62.5 x 25.4 x 3; 9 | required | yes |
| U1 | 3.3 V to 5 V buffer chip: quad buffer, 5 V, DIP-14 | [SN74HCT125N](https://www.digikey.com/en/products/detail/texas-instruments/SN74HCT125N/376860) (DigiKey) | 1 | $0.92 | 1,375 in stock | 19 x 6 x 5; 1 | optional | yes |
| IMU1 | Motion sensor: BNO085, I2C or serial | [Adafruit 4754](https://www.adafruit.com/product/4754) (Adafruit) | 1 | $29.50 | in stock | 25.6 x 22.7 x 4.6; 3 | optional | yes |
| SWL/SWR | Bumper switches: snap switch, common, NO and NC tabs | [Adafruit 819 (roller lever)](https://www.adafruit.com/product/819) (Adafruit) | 2 | $1.95 | in stock | about 28 x 10 x 16 body (check against the printed bumper); 6 | required | yes; lever fit in the bumper NOT checked |
| R2/R3 | Pull-up resistors: 1 k ohm, 1/4 W (NOT 10 k) | any metal film (any) | 5 | $0.20 | common | 6 long; 1 | required | price is an estimate |

### Stage 4 cameras

| Ref | Part | Number | Qty | Price | Stock | Size mm, weight g | Need | Confirmed |
|---|---|---|---|---|---|---|---|---|
| USB1 | Powered USB 3 hub, AGX Xavier only: 4 ports at 5 Gbit/s, 7 to 36 V screw terminals, 2 A a port, 5 A total, metal | [Waveshare USB3.2-Gen1-HUB-4U, SKU 27837](https://www.waveshare.com/product/iot-communication/wired-comm-converter/usb3.2-gen1-hub-4u.htm) (Waveshare) | 1 | $17.99 | worldwide shipping stated, stock not shown | drawing only, no numbers read; 156 | only if AGX | yes, except stock and size. StarTech ST4300USBM (7 to 24 V, about $125 to $130) is the known-brand backup |
| WIFI | Wi-Fi and Bluetooth card, AGX Xavier only: M.2 Key E, Intel 8265NGW with 2 antennas | [Intel 8265NGW kit](https://www.newegg.com/p/2S7-09KG-005Z5) (Newegg sellers) | 1 | $20.47 | not read | 22 x 30 card; 15 | only if AGX | search snippet only; working with JetPack 5 NOT confirmed |
| SSD | NVMe drive: M.2 2280, 1 TB, PCIe | any (local or online) | 1 | $70.00 | common | 80 x 22; 8 | required | price carried over from v6.1 |
| FAN1 | Bay fan: 40 x 40 x 10, 5 V, 3 pin | [Noctua NF-A4x10 5V](https://www.newegg.com/p/0VE-0211-001X6) (Newegg) | 1 | $18.95 | not read | 40 x 40 x 10; 17 | required | search snippet only |
| GLD | Cable glands: PG13.5, 6 to 12 mm cable, 21 mm hole | Hammond 1427NCG series (any electrical supplier) | 4 | $3.00 | common | 21 hole, 27 above the panel; 12 | required | carried over from v6.1; not looked up again |

## 9. Net list

K2 and socket numbers come from AutomationDirect's drawings. K1 numbers are the standard car relay tabs in Panasonic's data sheet. C1 to C5 are the fuse block circuits. Wire gauge is AWG: a smaller number is a thicker wire. Several wires share Jetson ground and 3.3 V pins, and C5 feeds three wires, so use a small terminal strip for those.

| From | To | AWG | Fuse (A) | Connector | Note |
|---|---|---|---|---|---|
| BAT.+ | F1.1 | 12 | F1 30 | M8 ring; inline holder | Keep under 180 mm |
| F1.2 | SW1.IN | 12 | F1 30 | 3/8 in ring |  |
| SW1.OUT | FB1.+ | 12 | F1 30 | 3/8 in ring to no. 10 ring | Only the positive is ever switched |
| BAT.- | N | 12 |  | M8 ring to no. 10 ring | Connect last, remove first |
| SW1.IN | F7.1 | 14 | F7 10 | 3/8 in ring; inline holder | Battery side of the switch |
| F7.2 | J2.1+ | 14 | F7 10 | screw | Charge with SW1 off |
| J2.1- | N | 14 |  | screw; no. 8 ring |  |
| CHG.+ | P1.1+ | 16 |  | screw | Charger lead, outside the rover |
| CHG.- | P1.1- | 16 |  | screw |  |
| FB1.C3 | J1.centre | 18 | C3 5 (NX) or 7.5 (AGX) | ring; solder | Centre is positive. Check with a meter before plugging in |
| J1.sleeve | N | 18 |  | solder; ring |  |
| J1 | JET.DC jack | - | C3 | 5.5 x 2.5 barrel | Tie the cable so the plug cannot shake out |
| D2.cathode (band) | J1.centre | 18 | C3 | solder | Band to plus. Backwards it is a short circuit |
| D2.anode | N | 18 |  | solder |  |
| FB1.C1 | K1.30 | 14 | C1 15 | ring; 6.3 mm tab | Motor feed |
| K1.87 | RC1.B+ | 14 | C1 15 | 6.3 mm tab; screw terminal | 87a stays empty |
| RC1.B- | N | 14 |  | screw terminal; ring | Never put a switch or fuse here |
| D1.anode | K1.87 | 16 | C1 | solder to a 6.3 mm tab |  |
| D1.cathode (metal tab) | K1.30 | 16 | C1 | solder to a 6.3 mm tab | Insulate the tab |
| R1.1 | K1.30 | 22 | C1 | solder |  |
| R1.2 | K1.87 | 22 | C1 | solder |  |
| FB1.C5 | S1.A.1 | 20 | C5 3 | ring; screw | E-stop contact A |
| S1.A.2 | K1.86 | 20 | C5 3 | screw; 6.3 mm tab |  |
| K1.85 | N | 20 |  | 6.3 mm tab; ring |  |
| D3.cathode (band) | K1.86 | 22 | C5 | solder |  |
| D3.anode | K1.85 | 22 |  | solder |  |
| FB1.C5 | S1.B.1 | 20 | C5 3 | ring; screw | E-stop contact B, its own wire |
| S1.B.2 | KS2.13 (A1) | 20 | C5 3 | screw |  |
| KS2.14 (A2) | N | 20 |  | screw; ring |  |
| D4.cathode (band) | KS2.13 (A1) | 22 | C5 | screw |  |
| D4.anode | KS2.14 (A2) | 22 |  | screw |  |
| FB1.C5 | RC1.LB IN + | 20 | C5 3 | ring; header socket | Keeps the controller brain alive during an e-stop |
| RC1.LB IN - | N | 20 |  | header socket; ring |  |
| FB1.C2 | KS2.9 (pole 1 common) | 16 | C2 10 | ring; screw |  |
| KS2.5 (pole 1 NO) | BEC1.IN+ | 16 | C2 10 | screw; solder | Servos lose power when K2 drops |
| BEC1.IN- | N | 16 |  | solder; ring |  |
| BEC1.OUT+ | SRV.L.+ | 16 | C2 | servo lead or lever connector | 7.4 V. Measure before connecting a servo |
| BEC1.OUT+ | SRV.R.+ | 16 | C2 | servo lead or lever connector |  |
| BEC1.OUT- | SRV.L.- | 16 |  | servo lead or lever connector |  |
| BEC1.OUT- | SRV.R.- | 16 |  | servo lead or lever connector |  |
| KS2.10 (pole 2 common) | RC1.S3 signal | 24 |  | screw; header socket |  |
| KS2.2 (pole 2 NC) | RC1.S3 GND | 24 |  | screw; header socket | Closed when stopped: pulls S3 low |
| R3.1 | RC1.S3 signal | 24 |  | solder | 1 k ohm |
| R3.2 | RC1.S3 5V | 24 |  | solder |  |
| RC1.M1A | MOT.L.red | 16 | C1 | screw; 3.5 mm bullet | Motor leads are 18 AWG, 470 mm |
| RC1.M1B | MOT.L.black | 16 | C1 | screw; 3.5 mm bullet |  |
| RC1.M2A | MOT.R.red | 16 | C1 | screw; 3.5 mm bullet | If this side runs backward swap its two leads |
| RC1.M2B | MOT.R.black | 16 | C1 | screw; 3.5 mm bullet |  |
| KS2.11 (pole 3 common) | RC1.M1A | 16 | C1 | screw |  |
| KS2.3 (pole 3 NC) | RB1.1 | 16 | C1 | screw; solder |  |
| RB1.2 | RC1.M1B | 16 | C1 | solder; screw |  |
| KS2.12 (pole 4 common) | RC1.M2A | 16 | C1 | screw |  |
| KS2.4 (pole 4 NC) | RB2.1 | 16 | C1 | screw; solder |  |
| RB2.2 | RC1.M2B | 16 | C1 | solder; screw |  |
| RC1.EN1 5V | MOT.L.encoder 5V | 26 |  | ENC cable: 0.1 in sockets to JST-XH | Check the order on the plug |
| RC1.EN1 GND | MOT.L.encoder GND | 26 |  | ENC cable: 0.1 in sockets to JST-XH |  |
| RC1.EN1 A | MOT.L.encoder A | 26 |  | ENC cable: 0.1 in sockets to JST-XH |  |
| RC1.EN1 B | MOT.L.encoder B | 26 |  | ENC cable: 0.1 in sockets to JST-XH |  |
| RC1.EN2 5V | MOT.R.encoder 5V | 26 |  | ENC cable: 0.1 in sockets to JST-XH | Check the order on the plug |
| RC1.EN2 GND | MOT.R.encoder GND | 26 |  | ENC cable: 0.1 in sockets to JST-XH |  |
| RC1.EN2 A | MOT.R.encoder A | 26 |  | ENC cable: 0.1 in sockets to JST-XH |  |
| RC1.EN2 B | MOT.R.encoder B | 26 |  | ENC cable: 0.1 in sockets to JST-XH |  |
| JET.8 (TX) | RC1.S1 signal | 24 |  | 0.1 in sockets | 3.3 V on both ends |
| RC1.S2 signal | JET.10 (RX) | 24 |  | 0.1 in sockets | Straight wire: remove the v6.1 1k and 2k divider |
| JET.6 (GND) | RC1.S1 GND | 24 |  | 0.1 in sockets |  |
| JET.1 (3.3 V) | PWM1.VCC | 24 |  | 0.1 in sockets |  |
| JET.3 (SDA) | PWM1.SDA | 24 |  | 0.1 in sockets | I2C bus 8 on both kits |
| JET.5 (SCL) | PWM1.SCL | 24 |  | 0.1 in sockets |  |
| JET.9 (GND) | PWM1.GND | 24 |  | 0.1 in sockets |  |
| JET.1 (3.3 V) | IMU1.VIN | 26 |  | 0.1 in sockets | Optional sensor |
| JET.3 (SDA) | IMU1.SDA | 26 |  | 0.1 in sockets |  |
| JET.5 (SCL) | IMU1.SCL | 26 |  | 0.1 in sockets |  |
| JET.9 (GND) | IMU1.GND | 26 |  | 0.1 in sockets |  |
| JET.2 (5 V) | U1.14 | 24 |  | 0.1 in socket | Also to U1.10 and U1.13, which turns the spare half off |
| JET.14 (GND) | U1.7 | 24 |  | 0.1 in socket | Also to U1.1, 4, 9 and 12 |
| PWM1.ch0 signal | U1.2 | 24 |  | 0.1 in socket |  |
| PWM1.ch1 signal | U1.5 | 24 |  | 0.1 in socket |  |
| U1.3 | SRV.L.signal | 24 |  | through a 1 k ohm (R2/R3 pack) |  |
| U1.6 | SRV.R.signal | 24 |  | through a 1 k ohm (R2/R3 pack) |  |
| JET.14 (GND) | BEC1.OUT- | 20 |  | 0.1 in socket | Signal ground, beside the servo signal wires |
| JET.13 | SWL.common | 24 |  | 0.1 in socket; 4.8 mm tab |  |
| SWL.NC | JET.25 (GND) | 24 |  | 4.8 mm tab; 0.1 in socket | Pressed or broken wire both read HIGH |
| JET.17 (3.3 V) | JET.13 | 26 |  | through a 1 k ohm (R2) |  |
| JET.15 | SWR.common | 24 |  | 0.1 in socket; 4.8 mm tab |  |
| SWR.NC | JET.30 (GND) | 24 |  | 4.8 mm tab; 0.1 in socket |  |
| JET.17 (3.3 V) | JET.15 | 26 |  | through a 1 k ohm (R2) |  |
| JET.4 (5 V) | FAN1.+ | 26 |  | fan plug |  |
| JET.20 (GND) | FAN1.- | 26 |  | fan plug |  |
| FB1.C4 | USB1.+ | 18 | C4 5 | ring; screw | AGX only. Leave C4 without a fuse on the NX |
| USB1.- | N | 18 |  | screw; ring | AGX only |
| JET.USB-C | USB1.upstream | USB |  | USB 3 cable (supplied) | AGX only. Use the port not used for flashing |
| CAM.front | JET.USB-A 1 (NX) or USB1.port 1 (AGX) | USB |  | USB 3 cable, 5 Gbit/s, 2 m or less | Must say USB 3. A charge-only or USB 2 cable will not do |
| CAM.left | JET.USB-A 2 (NX) or USB1.port 2 (AGX) | USB |  | USB 3 cable, 5 Gbit/s, 2 m or less | Must say USB 3. A charge-only or USB 2 cable will not do |
| CAM.right | JET.USB-A 3 (NX) or USB1.port 3 (AGX) | USB |  | USB 3 cable, 5 Gbit/s, 2 m or less | Must say USB 3. A charge-only or USB 2 cable will not do |
| CAM.rear | JET.USB-A 4 (NX) or USB1.port 4 (AGX) | USB |  | USB 3 cable, 5 Gbit/s, 2 m or less | Must say USB 3. A charge-only or USB 2 cable will not do |

## 10. Not confirmed

- X2Power continuous and peak amps, weight, side mounting, and stock in Aiea.
- Voltage dip under motor load, gearbox back-drive friction, and every average power figure.
- Hub size and stock; roller switch fit in the printed bumper; servo supply size and wire lengths.
- The Intel Wi-Fi card under JetPack 5 on an AGX.
- K2's coil current (about 0.13 A assumed) and its coil polarity: if its light stays off, swap the coil wires and turn D4 round too.
- Fallback Sabertooth 2x32 plus Kangaroo x2 wiring: battery to B+ and B- through K1, motors to M1 and M2, encoders to the Kangaroo, Jetson serial to the Kangaroo. Its lowest current limit, logic voltage and behaviour when K1 cuts its only supply were not checked. Read both manuals before buying.
