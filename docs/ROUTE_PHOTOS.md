# What UH's photos of the route show, and where the model uses it

Read on 2026-11-16 from the photos on UH's campus map (`https://map.hawaii.edu/images/MA/building_images/<number>_<nn>.jpg`):
Holmes Hall (1163, 4 photos), Campus Center (1055, 5), Architecture (1016, 4). The photos are UH's, so they stay in
`sites/uh_manoa/cache/photos/` (not in git). Wikimedia Commons has almost nothing at path level for this route
(a plaque, a few trees, a newspaper box), so UH's photos are the only route-level source.

| Photo | What it shows | Used for |
|---|---|---|
| 1163_01, _02 | Dense rows of tall coconut palms along Holmes Hall; light concrete frame, deep balconies, open ground floor, lawn, a large orange steel sculpture | Coconut palm shape (curved slender trunk, drooping pinnate fronds), Holmes style sheet |
| 1163_03 | Shade trees with pale new growth beside the building; screwpine (hala) at the left; grey-green board-formed infill panels | Screwpine and broadleaf shapes, panel colour |
| 1163_04 | Large grey concrete slabs with gravel strips between them, a parking lot, a street lamp with a drum shade | Slab joints every 3 m in the concrete texture; drum lamp |
| 1055_01, _04 | Campus Center plaza: tan brick pavers in running bond with a curved pale band, a lawn of round stepping stones, wood-slat benches with steel frames, a huge monkeypod with a flat umbrella crown, green terrace stairs with railings, round drain covers | Brick paving region (`paving.yaml`), monkeypod shape, stepping stones (already surveyed), benches |
| 1055_03 | Monkeypod from the side with white slotted drum trash cans and slim lamp poles with globes | Trash can and monkeypod shapes |
| 1055_05 | Tall bamboo hedge, short-cut lawn that browns in patches, green terrace stairs, a bicycle on a rack | Hedge and lawn colour |
| 1016_01, _03, _04 | Architecture: cream stucco with pilasters, green-framed windows, brown base band, entrance stairs with handrails, a thin grey path across the lawn, picnic tables, ti plants, ferns and grasses along the base, dark-bronze drum-shade lamp poles | Style sheet, ti/fern/grass ground cover, drum lamp |
| 1016_02 | Rain tree with pale pink flowers in front of the curved courtyard wall | Pink flecks on rain-tree and shower-tree leaves |

## What is read from photos and what is not

- **Positions** always come from UH's surveyed layers (trees, planter beds, light poles, benches). Photos only decide
  the *look* of things at those positions.
- **Trees** take their shape from the species UH records (coconut, monkeypod, banyan, plumeria, ...). Species the photos
  do not show get a neutral spreading crown.
- **Ground cover** stands in the surveyed planter beds within 100 m of the route where the lidar found something growing,
  at the height it found (`read-beds`). Which kind is read off photos: clipped hedges along nearly every building
  (1024_01, 1049_02, 1068_02, 1103A_01, 1126_01, 1172_01). Beds the lidar could not see take the mix the photos show at
  the three route buildings (ti, fern, grass tufts, low bush), an assumption for planters the photos do not show.
- **Brick paving** covers a circle (`sites/uh_manoa/paving.yaml`) around the Campus Center plaza; the true extent is
  only roughly visible, so it is listed as approximate. Check it in the explorer.
- **Leaf colours and flower flecks** are an artist's reading of the photos, not measurements.
- **Fence heights, zebra bars, lamp shape** are typical values (see WORLD.md).


## Sculptures and street furniture (UH art layer and photos)

UH's art layer gives each piece a name, artist, year, surveyed point and a photo
(`https://map.hawaii.edu/images/MA/Art/ART_0nn.jpg`, cached under `sites/uh_manoa/cache/photos/art/`).
`monuments.py` draws the outdoor pieces nearest the route at those points:

| Piece (artist, year) | Where | What the photo shows | Size basis |
|---|---|---|---|
| Gate of Hope (Liberman, 1972) | Holmes Hall lawn | seven painted steel tubes cut on the slant, repainted signal red | measured: 7.9 m in the airborne lidar, which also places each tube |
| Divers (Stackhouse, 1991) | lawn east of Holmes | a ribbed brass boat frame lying on the grass | estimate, about 7 m long |
| Krypton 1 x 6 x 18 (Hopper, 1973) | under the trees by Kuykendall | a pale concrete monolith | the title: 1 x 6 x 18 ft |
| The Fourth Sign (Smith, 1976) | north of the plaza | two black angular steel arches | estimate |
| Hawai‘i Peace Memorial (Koji, 1986) | east lawn | a five-tier granite pagoda | estimate |
| To the Nth Power (Watson, 1971) | near Architecture | five interlocked weathering-steel rings | estimate |
| Hina o na Lani (Clurman, 1975) | near Architecture | a seated pink granite figure on a black plinth | estimate |
| Instructional Steel Connection Sculpture (AISC, 2004) | Holmes Hall | bolted steel beam connections | estimate |
| Spirit of Loyalty, Mind & Heart (1995) | Varsity Victory Volunteers court | a green spire and a twisting bronze flame | estimate |
| Chance Meeting (Segal, 1991) | by the street | three life-size figures in long coats | life size |
| Varney Circle Fountain (1934) | south lawn | a round concrete fountain inside a round hedge | estimate |

Murals and indoor pieces are not drawn. UH's seating layer says **Bench** or **Table**: benches are wood-slat on
steel frames (Campus Center photos), tables are picnic tables (Architecture photos). The green terrace stairs and
the stair handrails at Campus Center and Architecture come from photos 1055_01/_05 and 1016_01/_03/_04; the survey
maps neither the colour nor the rails.

## Where students walked ("Manoa Maps")

"Manoa Maps" (T. Visitacion, P. Namahoe-Maeda, J. V. Cabanela, a student presentation) maps the campus paths from Holmes Hall to the Warrior Recreation Center as 204 numbered meeting points of paths, with a photograph taken along each path in both directions. 133 of the points and 182 links can be read off its map. Laid over the walk network (0.6 m median error), 16 of the links leave it outdoors and 29 pass through a building; the rest follow it. A link says a person walked there. It does not say a wheeled rover can, and it sets no `curb_cut` and no crossing tier. These are places to look at, nearest to the routes first:

| Where (EPSG:32604) | What the students' map has and the network does not |
|---|---|
| 622703, 2355664 to 622702, 2355654 (Correa Road, 7 m from `red_kuykendall`) | a crossing; ours was a `candidate`. **Settled 2026-12-24**: photographs 36_128 and 128_36 show a zebra across the whole road and no step at either end, so it is `marked` with its curb cuts |
| 622811, 2355762 to 622798, 2355760 and 622795, 2355759 to 622788, 2355758 (3-7 m from `blue`) | two short crossings of service drives |
| 622594, 2355591 to 622587, 2355587 (10 m from `yellow`) | a crossing of a drive |
| 622602, 2355592 to 622594, 2355591 to 622596, 2355581 (14 m from `yellow`) | a path the survey does not draw |
| 622745, 2355610 and 622757, 2355578 (Hawaiʻi Institute of Geophysics, 8-12 m from `red`) | ways through the ground floor |

Only two of the presentation's own photographs are at a readable size, both of POST's west walk. The owner has since handed over the photographs themselves:

## The walk photographs (491, handed over on 2026-12-24)

Each picture is named `<from>_<to>.jpg`: taken at one numbered point, at eye level, looking towards the next. `sites/uh_manoa/photo_spots.json` puts the 204 points into site coordinates (fitted from the map's pixels onto the walks: 88 % of the walked lines come within 4 m of a surveyed one), so the page can be drawn from where a picture was taken:

```bash
campus-rover compare-photos --site uh_manoa --explorer out/explorer --photos <folder> --out out/compare
```

It writes each pair side by side and `compare.json`, with the colour of the ground, the lawns and the sky in both (`walkphotos.py`). **The pictures are not in the repository or on the page, and must not be: people can be recognised in them.** What the model takes from them:

| What | Where it is kept |
|---|---|
| Colours of concrete, asphalt, lawn and brick; 26 outlined pavings (herringbone at Campus Center and Hemenway, slate past the ballroom, brown aggregate with dark strips on Legacy Path, tan aggregate with a brick ring at the Dole Street gate) | `paving.yaml`, tiles drawn by `pavers.py` |
| The curve from light to picture, the fill light, the sky's and the leaves' colour, the clouds | `viewer/explorer.html`, `viewer/living/wind.js` (`docs/WORLD.md`) |
| Fourteen buildings at ground level: Art, Sakamaki, Bilger and its addition, Campus Center, Warrior Recreation, ITC, Health Services, POST, HIG, Watanabe, Physical Science, Keller, Kuykendall | their sheets, each naming its pictures |
| Bollards, gate posts, a street cabinet, pipe rails | `street.yaml` |
| Construction fences and water barriers, `temporary: true` with the month they were seen | `street.yaml`; take them out when the work is done |
| The crossing of Correa Road | `crossings.yaml` |
| Rain trees and coconuts: how they branch, how fine the leaves look, how the fronds hang | `vegetation.py`, `palms.py`, `leafcards.py` |
