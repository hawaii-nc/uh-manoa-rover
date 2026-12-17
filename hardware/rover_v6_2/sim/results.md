# What the driving simulation says

Made by `sim/run_tests.py`. Grip is the low end of each range. Groceries are a solid lump in the middle of the crate.

## Surfaces

| Test | Load | Speed | Wheel slip | Motor amps, avg / max | Spring travel left, front / rear | Peak wheel load, front / rear | Shake in the crate | OK |
|---|---|---|---|---|---|---|---|---|
| Smooth concrete | 0 kg | 0.45 m/s | 0.2 % | 0.45 / 1.28 | 21.9 / 26.0 mm | 63 / 70 N | 0.02 g | yes |
| Smooth concrete | 10 kg | 0.45 m/s | 0.2 % | 0.52 / 1.57 | 18.7 / 22.7 mm | 92 / 100 N | 0.03 g | yes |
| Smooth concrete | 20 kg | 0.45 m/s | 0.3 % | 0.62 / 1.84 | 15.7 / 20.3 mm | 120 / 128 N | 0.02 g | yes |
| Smooth concrete | 30 kg | 0.45 m/s | 0.3 % | 0.7 / 2.11 | 12.6 / 18.0 mm | 148 / 156 N | 0.02 g | yes |
| Asphalt | 0 kg | 0.45 m/s | 0.5 % | 0.47 / 1.3 | 21.0 / 24.9 mm | 72 / 77 N | 0.06 g | yes |
| Asphalt | 10 kg | 0.45 m/s | 0.5 % | 0.57 / 1.6 | 17.7 / 22.2 mm | 102 / 107 N | 0.07 g | yes |
| Asphalt | 20 kg | 0.45 m/s | 0.5 % | 0.66 / 1.88 | 14.5 / 19.6 mm | 132 / 138 N | 0.07 g | yes |
| Asphalt | 30 kg | 0.45 m/s | 0.4 % | 0.76 / 2.16 | 11.4 / 16.8 mm | 161 / 169 N | 0.07 g | yes |
| Brick pavers | 0 kg | 0.45 m/s | 2.3 % | 0.5 / 1.31 | 20.5 / 24.5 mm | 93 / 102 N | 0.23 g | yes |
| Brick pavers | 10 kg | 0.45 m/s | 2.1 % | 0.6 / 1.62 | 17.4 / 21.4 mm | 115 / 132 N | 0.21 g | yes |
| Brick pavers | 20 kg | 0.45 m/s | 1.7 % | 0.7 / 1.9 | 14.3 / 18.9 mm | 141 / 159 N | 0.17 g | yes |
| Brick pavers | 30 kg | 0.45 m/s | 1.5 % | 0.8 / 2.18 | 11.2 / 16.4 mm | 175 / 183 N | 0.14 g | yes |
| Packed dirt | 0 kg | 0.45 m/s | 1.1 % | 0.61 / 1.65 | 19.6 / 23.2 mm | 81 / 98 N | 0.08 g | yes |
| Packed dirt | 10 kg | 0.45 m/s | 0.9 % | 0.75 / 1.77 | 16.0 / 20.6 mm | 113 / 127 N | 0.05 g | yes |
| Packed dirt | 20 kg | 0.44 m/s | 0.9 % | 0.9 / 2.07 | 12.6 / 17.5 mm | 145 / 161 N | 0.06 g | yes |
| Packed dirt | 30 kg | 0.44 m/s | 0.8 % | 1.05 / 2.39 | 9.4 / 15.0 mm | 175 / 190 N | 0.07 g | yes |
| Grass | 0 kg | 0.43 m/s | 3.2 % | 0.97 / 2.09 | 17.1 / 21.3 mm | 101 / 110 N | 0.12 g | yes |
| Grass | 10 kg | 0.42 m/s | 2.8 % | 1.26 / 2.41 | 13.6 / 18.7 mm | 133 / 151 N | 0.09 g | yes |
| Grass | 20 kg | 0.41 m/s | 2.5 % | 1.54 / 2.72 | 11.1 / 16.7 mm | 159 / 177 N | 0.07 g | yes |
| Grass | 30 kg | 0.39 m/s | 2.4 % | 1.83 / 3.12 | 7.4 / 13.7 mm | 191 / 211 N | 0.07 g | yes |
| Loose gravel | 0 kg | 0.41 m/s | 7.1 % | 1.27 / 2.8 | 15.5 / 22.9 mm | 154 / 180 N | 0.69 g | yes |
| Loose gravel | 10 kg | 0.39 m/s | 6.4 % | 1.68 / 4.25 | 10.3 / 18.3 mm | 219 / 216 N | 0.57 g | yes |
| Loose gravel | 20 kg | 0.37 m/s | 5.7 % | 2.08 / 4.5 | 4.4 / 13.5 mm | 264 / 257 N | 0.44 g | yes |
| Loose gravel | 30 kg | 0.35 m/s | 5.2 % | 2.46 / 4.5 | 0.8 / 10.2 mm | 303 / 293 N | 0.37 g | yes |
| Wet concrete | 0 kg | 0.45 m/s | 0.2 % | 0.45 / 1.28 | 21.9 / 26.0 mm | 63 / 70 N | 0.02 g | yes |
| Wet concrete | 10 kg | 0.45 m/s | 0.2 % | 0.52 / 1.57 | 18.8 / 22.7 mm | 91 / 100 N | 0.03 g | yes |
| Wet concrete | 20 kg | 0.45 m/s | 0.3 % | 0.62 / 1.84 | 15.8 / 20.3 mm | 119 / 128 N | 0.02 g | yes |
| Wet concrete | 30 kg | 0.45 m/s | 0.3 % | 0.71 / 2.11 | 12.7 / 17.9 mm | 148 / 156 N | 0.02 g | yes |
| Wet grass | 0 kg | 0.41 m/s | 7.1 % | 0.98 / 1.81 | 17.1 / 21.4 mm | 101 / 109 N | 0.12 g | yes |
| Wet grass | 10 kg | 0.41 m/s | 6.5 % | 1.26 / 2.26 | 14.3 / 19.1 mm | 128 / 150 N | 0.09 g | yes |
| Wet grass | 20 kg | 0.40 m/s | 5.9 % | 1.54 / 2.71 | 11.4 / 16.8 mm | 155 / 178 N | 0.07 g | yes |
| Wet grass | 30 kg | 0.38 m/s | 5.6 % | 1.83 / 3.1 | 7.8 / 13.9 mm | 188 / 212 N | 0.07 g | yes |

## Bumps

| Test | Load | Speed | Wheel slip | Motor amps, avg / max | Spring travel left, front / rear | Peak wheel load, front / rear | Shake in the crate | OK |
|---|---|---|---|---|---|---|---|---|
| Pavement slabs lifted by roots, 20 mm | 0 kg | 0.45 m/s | 0.9 % | 0.47 / 2.22 | 17.4 / 23.2 mm | 162 / 165 N | 0.35 g | yes |
| Pavement slabs lifted by roots, 20 mm | 20 kg | 0.45 m/s | 0.9 % | 0.67 / 3.29 | 10.5 / 15.5 mm | 256 / 213 N | 0.32 g | yes |
| Pavement slabs lifted by roots, 20 mm | 30 kg | 0.45 m/s | 0.8 % | 0.76 / 3.64 | 7.2 / 12.8 mm | 292 / 241 N | 0.26 g | yes |
| 13 mm lip, both wheels | 0 kg | 0.45 m/s | 0.6 % | 0.48 / 2.17 | 18.7 / 24.8 mm | 150 / 148 N | 0.44 g | yes |
| 13 mm lip, both wheels | 10 kg | 0.45 m/s | 0.6 % | 0.59 / 2.79 | 14.7 / 20.7 mm | 200 / 189 N | 0.44 g | yes |
| 13 mm lip, both wheels | 20 kg | 0.45 m/s | 0.6 % | 0.69 / 3.04 | 11.4 / 18.3 mm | 242 / 223 N | 0.37 g | yes |
| 13 mm lip, both wheels | 30 kg | 0.45 m/s | 0.6 % | 0.79 / 3.33 | 8.0 / 15.4 mm | 273 / 253 N | 0.31 g | yes |
| 13 mm lip, left wheels only | 0 kg | 0.45 m/s | 0.4 % | 0.47 / 1.98 | 18.4 / 23.6 mm | 158 / 138 N | 0.25 g | yes |
| 13 mm lip, left wheels only | 20 kg | 0.45 m/s | 0.4 % | 0.65 / 2.79 | 11.4 / 17.2 mm | 234 / 200 N | 0.18 g | yes |
| 13 mm lip, left wheels only | 30 kg | 0.45 m/s | 0.4 % | 0.74 / 3.05 | 8.3 / 13.9 mm | 269 / 226 N | 0.16 g | yes |
| 20 mm lip | 0 kg | 0.45 m/s | 0.9 % | 0.51 / 3.09 | 17.8 / 24.0 mm | 181 / 208 N | 0.75 g | yes |
| 20 mm lip | 20 kg | 0.44 m/s | 0.9 % | 0.76 / 4.2 | 10.1 / 17.6 mm | 269 / 265 N | 0.46 g | yes |
| 20 mm lip | 30 kg | 0.44 m/s | 1.0 % | 0.89 / 4.5 | 6.8 / 14.1 mm | 305 / 289 N | 0.41 g | yes |
| 30 mm tree root, at an angle | 0 kg | 0.45 m/s | 1.6 % | 0.53 / 2.68 | 15.8 / 21.1 mm | 158 / 196 N | 0.39 g | yes |
| 30 mm tree root, at an angle | 20 kg | 0.44 m/s | 1.5 % | 0.77 / 3.69 | 8.6 / 12.2 mm | 246 / 246 N | 0.34 g | yes |
| 30 mm tree root, at an angle | 30 kg | 0.44 m/s | 1.3 % | 0.89 / 4.1 | 5.4 / 8.2 mm | 285 / 292 N | 0.34 g | yes |
| Hole, 25 mm deep, 200 mm long | 0 kg | 0.43 m/s | 2.9 % | 0.59 / 4.5 | 14.0 / 20.8 mm | 232 / 447 N | 1.67 g | yes |
| Hole, 25 mm deep, 200 mm long | 20 kg | 0.41 m/s | 4.8 % | 1.04 / 4.5 | 5.4 / 10.5 mm | 293 / 472 N | 1.31 g | yes |
| Hole, 25 mm deep, 200 mm long | 30 kg | 0.09 m/s | 14.1 % | 3.72 / 4.5 | 1.3 / 16.6 mm | 304 / 513 N | 1.07 g | NO: got only 1.4 m |
| Drops off a 35 mm edge | 20 kg | 0.45 m/s | 1.6 % | 0.66 / 3.13 | 2.0 / 9.1 mm | 271 / 358 N | 0.56 g | yes |
| Drives at a 150 mm curb | 20 kg | 0.08 m/s | 34.4 % | 3.77 / 4.5 | 17.0 / 20.6 mm | 108 / 354 N | 0.81 g | yes |

## Slopes

| Test | Load | Speed | Wheel slip | Motor amps, avg / max | Spring travel left, front / rear | Peak wheel load, front / rear | Shake in the crate | OK |
|---|---|---|---|---|---|---|---|---|
| Up a wheelchair ramp (8.3 %), stops halfway, goes on | 0 kg | 0.36 m/s | 1.5 % | 0.8 / 1.97 | 21.7 / 25.8 mm | 67 / 80 N | 0.06 g | yes |
| Up a wheelchair ramp (8.3 %), stops halfway, goes on | 10 kg | 0.35 m/s | 1.4 % | 1.03 / 2.31 | 18.6 / 22.5 mm | 93 / 111 N | 0.06 g | yes |
| Up a wheelchair ramp (8.3 %), stops halfway, goes on | 20 kg | 0.34 m/s | 1.4 % | 1.27 / 2.79 | 15.5 / 20.2 mm | 122 / 143 N | 0.05 g | yes |
| Up a wheelchair ramp (8.3 %), stops halfway, goes on | 30 kg | 0.34 m/s | 1.4 % | 1.53 / 3.27 | 12.3 / 17.9 mm | 151 / 174 N | 0.04 g | yes |
| Down a wheelchair ramp (8.3 %) | 0 kg | 0.45 m/s | 1.0 % | 0.13 / 1.28 | 21.2 / 25.4 mm | 71 / 71 N | 0.06 g | yes |
| Down a wheelchair ramp (8.3 %) | 10 kg | 0.45 m/s | 1.0 % | 0.23 / 1.57 | 18.0 / 22.4 mm | 102 / 100 N | 0.06 g | yes |
| Down a wheelchair ramp (8.3 %) | 20 kg | 0.45 m/s | 0.9 % | 0.31 / 1.84 | 14.7 / 20.1 mm | 133 / 128 N | 0.06 g | yes |
| Down a wheelchair ramp (8.3 %) | 30 kg | 0.46 m/s | 0.9 % | 0.42 / 2.11 | 11.4 / 17.6 mm | 163 / 156 N | 0.06 g | yes |
| Up a wet 8.3 % ramp | 0 kg | 0.44 m/s | 1.8 % | 0.9 / 1.28 | 21.7 / 25.8 mm | 67 / 78 N | 0.06 g | yes |
| Up a wet 8.3 % ramp | 10 kg | 0.43 m/s | 1.7 % | 1.14 / 1.57 | 18.7 / 22.4 mm | 93 / 110 N | 0.07 g | yes |
| Up a wet 8.3 % ramp | 20 kg | 0.42 m/s | 1.7 % | 1.39 / 1.84 | 15.6 / 20.1 mm | 121 / 140 N | 0.07 g | yes |
| Up a wet 8.3 % ramp | 30 kg | 0.40 m/s | 1.7 % | 1.66 / 2.11 | 12.5 / 17.7 mm | 149 / 168 N | 0.07 g | yes |
| Up a 15 % slope | 0 kg | 0.42 m/s | 3.0 % | 1.27 / 1.49 | 21.2 / 25.5 mm | 76 / 90 N | 0.11 g | yes |
| Up a 15 % slope | 10 kg | 0.40 m/s | 2.8 % | 1.65 / 1.95 | 18.0 / 22.2 mm | 104 / 125 N | 0.09 g | yes |
| Up a 15 % slope | 20 kg | 0.38 m/s | 2.6 % | 2.02 / 2.37 | 14.9 / 19.8 mm | 132 / 157 N | 0.09 g | yes |
| Up a 15 % slope | 30 kg | 0.36 m/s | 2.6 % | 2.44 / 2.81 | 11.9 / 17.5 mm | 161 / 187 N | 0.09 g | yes |
| Up a wet 15 % slope | 0 kg | 0.41 m/s | 5.1 % | 1.27 / 1.48 | 21.2 / 25.5 mm | 76 / 89 N | 0.11 g | yes |
| Up a wet 15 % slope | 10 kg | 0.39 m/s | 4.5 % | 1.65 / 1.94 | 18.0 / 22.2 mm | 104 / 125 N | 0.09 g | yes |
| Up a wet 15 % slope | 20 kg | 0.37 m/s | 4.2 % | 2.02 / 2.36 | 14.9 / 19.8 mm | 132 / 156 N | 0.09 g | yes |
| Up a wet 15 % slope | 30 kg | 0.35 m/s | 4.2 % | 2.44 / 2.81 | 11.9 / 17.4 mm | 161 / 187 N | 0.09 g | yes |
| Up a 10 % grass bank | 0 kg | 0.20 m/s | 97.6 % | 1.59 / 2.44 | 18.6 / 22.8 mm | 90 / 116 N | 0.12 g | NO: wheels spin |
| Up a 10 % grass bank | 10 kg | 0.22 m/s | 74.6 % | 2.11 / 3.25 | 15.3 / 19.8 mm | 122 / 152 N | 0.1 g | NO: wheels spin |
| Up a 10 % grass bank | 20 kg | 0.12 m/s | 180.8 % | 2.72 / 3.85 | 13.4 / 18.2 mm | 148 / 184 N | 0.05 g | NO: got only 4.3 m; wheels spin |
| Up a 10 % grass bank | 30 kg | 0.06 m/s | 453.2 % | 3.39 / 4.32 | 10.5 / 15.3 mm | 178 / 216 N | 0.05 g | NO: got only 2.0 m; wheels spin |
| Along a path that leans 8 % sideways | 0 kg | 0.45 m/s | 0.3 % | 0.45 / 1.28 | 18.5 / 22.5 mm | 87 / 99 N | 0.02 g | yes |
| Along a path that leans 8 % sideways | 20 kg | 0.45 m/s | 0.3 % | 0.62 / 1.84 | 12.4 / 17.0 mm | 141 / 158 N | 0.02 g | yes |
| Along a path that leans 8 % sideways | 30 kg | 0.45 m/s | 0.3 % | 0.71 / 2.11 | 9.8 / 14.2 mm | 165 / 187 N | 0.02 g | yes |

## Stopping

| Test | Load | Stops in | Then creeps | OK |
|---|---|---|---|---|
| Red button at full speed, flat | 0 kg | 4.7 cm | 0.0 cm/s | yes |
| Red button at full speed, flat | 20 kg | 5.6 cm | 0.0 cm/s | yes |
| Red button at full speed, flat | 30 kg | 6.0 cm | 0.0 cm/s | yes |
| Red button going down an 8.3 % ramp | 0 kg | 6.9 cm | 1.09 cm/s | yes |
| Red button going down an 8.3 % ramp | 20 kg | 9.4 cm | 3.33 cm/s | yes |
| Red button going down an 8.3 % ramp | 30 kg | 12.4 cm | 4.66 cm/s | yes |
| Red button going down a wet 8.3 % ramp | 0 kg | 10.6 cm | 1.1 cm/s | yes |
| Red button going down a wet 8.3 % ramp | 20 kg | 12.8 cm | 3.32 cm/s | yes |
| Red button going down a wet 8.3 % ramp | 30 kg | 15.7 cm | 4.68 cm/s | yes |
| Red button going down a wet 15 % slope | 0 kg | does not stop | 5.59 cm/s | NO: never slows below 5 cm/s |
| Red button going down a wet 15 % slope | 20 kg | does not stop | 10.87 cm/s | NO: never slows below 5 cm/s |
| Red button going down a wet 15 % slope | 30 kg | does not stop | 13.69 cm/s | NO: never slows below 5 cm/s |

## Uneven loads

| Test | Load | Speed | Wheel slip | Motor amps, avg / max | Spring travel left, front / rear | Peak wheel load, front / rear | Shake in the crate | OK |
|---|---|---|---|---|---|---|---|---|
| 20 kg pushed to one side of the crate, flat path | 20 kg | 0.45 m/s | 1.7 % | 0.7 / 1.91 | 13.0 / 17.4 mm | 150 / 178 N | 0.17 g | yes |
| 20 kg pushed to the low side, path leans 8 % | 20 kg | 0.45 m/s | 0.3 % | 0.61 / 1.85 | 13.7 / 15.8 mm | 137 / 170 N | 0.02 g | yes |
| 20 kg on one side, 13 mm lip on that side | 20 kg | 0.45 m/s | 0.5 % | 0.65 / 2.96 | 10.3 / 17.7 mm | 242 / 221 N | 0.22 g | yes |
| 20 kg stacked high, 13 mm lip | 20 kg | 0.45 m/s | 0.6 % | 0.7 / 3.1 | 11.3 / 17.1 mm | 244 / 225 N | 0.37 g | yes |

## Turning

| Test | Load | Speed | Wheel slip | Motor amps, avg / max | Spring travel left, front / rear | Peak wheel load, front / rear | Shake in the crate | OK |
|---|---|---|---|---|---|---|---|---|
| Full lock, round and round | 0 kg | 0.33 m/s | 0.3 % | 0.52 / 1.73 | 22.1 / 27.1 mm | 61 / 71 N | 0.02 g | yes |
| Full lock, round and round | 20 kg | 0.33 m/s | 0.4 % | 0.68 / 2.37 | 16.7 / 20.5 mm | 111 / 129 N | 0.01 g | yes |
| Full lock, round and round | 30 kg | 0.33 m/s | 0.4 % | 0.76 / 2.78 | 14.0 / 18.2 mm | 136 / 158 N | 0.01 g | yes |
| Slalom | 0 kg | 0.38 m/s | 0.3 % | 0.46 / 1.61 | 22.0 / 27.1 mm | 61 / 72 N | 0.02 g | yes |
| Slalom | 20 kg | 0.38 m/s | 0.3 % | 0.63 / 2.31 | 16.6 / 20.5 mm | 111 / 129 N | 0.01 g | yes |
| Slalom | 30 kg | 0.38 m/s | 0.3 % | 0.72 / 2.62 | 13.9 / 18.2 mm | 136 / 158 N | 0.01 g | yes |

## Tipping over, standing still

| Load | Sideways | Backwards | Forwards |
|---|---|---|---|
| 0 kg | 51.0 deg | 33.3 deg | 55.4 deg |
| 10 kg | 46.5 deg | 31.3 deg | 41.3 deg |
| 20 kg | 44.2 deg | 33.5 deg | 39.4 deg |
| 30 kg | 42.4 deg | 32.3 deg | 36.9 deg |
