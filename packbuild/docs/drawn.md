# Drawn borders

Where a country publishes no town borders under a licence we take, `packbuild.drawn` infers them from open
addresses and places: tens of thousands of points that each say "I am in Jaipur". A drawn border is never
an official one. Every row says `method` = `derived` and carries its `accuracy` in percent, measured
where the map had no evidence. The packs hold a `municipalities` layer (or `postal_areas`), as in
[pack-format.md](../../docs/pack-format.md).

```sh
uv sync --group drawn
D="uv run python -m packbuild.drawn --world world-2026.12.1.pw --cache ~/.cache/drawn"
$D extract places HU evidence/HU.parquet          # the usable rows of Overture 2026-12-16.0
$D measure HU evidence/HU.parquet --out HU.json   # how right it is on withheld blocks
$D draw HU evidence/HU.parquet --out packs/       # packs/hu-towns-2026.12.pw
$D draw IN evidence/IN.parquet --out packs/ --countryside names --higher ind-2026.12.1.pw:states:id
```

`draw` and `measure` read no evidence but the files they are given, so a tester can hand in files with its
own blocks removed (`draw --polygons` writes WKB instead of a pack). The same input gives the same bytes.

A pack's inputs record names its evidence files and the country's population squares (`--cache`,
`people-<CC>.npz`). A release takes the pack only if `sources.lock.json` lists those very bytes (`kind`
"extract"), so keep both files: Overture drops old releases. The world pack and the `--higher` pack aren't
in the record.

## What may be read

`packbuild/drawn/sources/licences.py` and `address_licences.py` hold a verdict on every dataset in the release, by
the licence each row states and by its upstream. Only `usable` rows are read: public domain, or attribution
with an accepted analysis. OpenStreetMap and other share-alike data is refused. Foursquare (Apache 2.0)
waits for an analysis; AllThePlaces waits because its CC0 label covers sources with other terms. `extract
--also foursquare` takes a waiting one, once `placewise.constants.licences` knows its licence.

## The method

1. **What a text means** (`gazetteer`, `link`, `refine`). A text means the GeoNames city of that name in
   reach, under any name or script the world pack knows. A name many close points use is a town even
   without a GeoNames row. States say nothing; a section of a city means the city.
2. **Who owns a cell** (`vote`, `cells`). The nearest spots vote, nearer ones more; distance to the town
   itself settles ties. Cells are 150 m along borders and up to 1.2 km inside towns. Votes and borders stay
   inside one official higher unit (`--higher`).
3. **Where to draw at all** (`threshold`). Whole blocks of 1 and 3 km are withheld and asked. That tells how
   often an answer with this share of the votes, this far from its evidence, is right. Cells are drawn down
   to the point where all drawn ground, weighted by people (GHS-POP), is still 95% right for both block sizes.
   Everything else is left out, and the packs answer there as before.
4. **Outlines** (`outline`). Neighbours share one traced line, simplified once: no gaps, no overlaps. Pieces
   under 1 km2 go to what surrounds them. A town right less than 85% of the time on its own is not drawn.

Contested ground (the world pack's `worldviews` areas) is not drawn unless an official layer of ours
already answers there.

## Countryside

In some countries the town field often holds the sub-district. `--countryside names` (India) lets a name
mean its town only inside the town's core, which grows with its people; outside it, and for names that only
cover an area (Bardez, which holds Calangute and Mapusa), the point votes for the countryside, which is
never drawn. `--countryside words` (Egypt) does so only where the text says it is a sub-district ("مركز").

## Postcode areas

`--what postcodes` draws them the same way, from the codes in the same texts; `--code-length 4` cuts a code
that names a street (the Netherlands) to the part that names an area. A withheld 3 km block often holds
whole postcode areas, which nothing around it can predict, so fewer people are covered than by towns.

## India: what "my town" is

Proposed 2026-12-25; the decision is the maintainer's.

- In a built-up area, the city or town people write in their address: Gurugram, Navi Mumbai and
  Pimpri-Chinchwad are their own, Whitefield is Bengaluru, Ernakulam is Kochi, New Delhi is Delhi.
- In the country, nothing is drawn. The field there names the taluk or tehsil, which is an office's
  district and not a place people live in. The nearest town, the PIN area and the district answer as before.
- Borders stay inside the India pack's states, so Delhi, Noida and Gurugram never mix. A strip of about
  150 to 300 m along state borders is not drawn.

What it can't claim:

- No open official town border exists to test against. "Right" means what withheld listings write in their
  own address, and most listings come from the same few companies.
- A drawn town is where people use its name, not the municipal corporation's limits. Tambaram, a city of
  its own since 2021, answers Chennai, as its listings do.
- Most of rural India, over half the people, is not covered.
- The name is the one listings use, so some towns carry their taluk's: Bhadrachalam answers Burgampahad
  and Sidhi answers Gopadbanas.

## Measuring

`measure` withholds blocks, never single points: a withheld shop would have its neighbours left in. The
threshold is learned on three folds of blocks and tested on a fourth. `right_where_drawn` is weighted by
people, with a 95% range over which blocks were withheld; `--today` asks the released packs at the same
points. A text that names no town (the countryside) can't be right or wrong and is left out, so the
numbers say nothing about rural ground.

Results of 2026-12-25 (Overture 2026-12-16.0, places only; packs 2026.12.1, `world` plus the country packs)
for withheld 1 km / 3 km blocks, in percent of people:

| | Points on drawn ground | Right where drawn | Today, same points | Right under 300 people/km² | People covered |
|---|---|---|---|---|---|
| India | 347,609 / 379,582 | 99.2 / 99.1 | 86.0 / 88.0 | 98.5 / 96.8 | 39.0 / 39.3 |
| Germany | 417,940 / 398,949 | 99.0 / 96.5 | 86.6 / 87.5 | 97.4 / 92.3 | 94.1 / 92.8 |
| Poland | 104,091 / 138,411 | 98.5 / 97.6 | 81.9 / 80.2 | 96.6 / 93.2 | 93.1 / 92.6 |
| Hungary | 29,180 / 17,537 | 99.0 / 98.5 | 92.2 / 94.1 | 97.9 / 96.0 | 91.8 / 89.3 |
| Saudi Arabia | 11,106 / 7,201 | 99.1 / 99.2 | 91.4 / 91.7 | 98.9 / 98.3 | 86.4 / 86.2 |
| United Arab Emirates | 11,863 / 15,203 | 98.6 / 99.0 | 73.4 / 73.5 | 98.0 / 96.8 | 90.9 / 90.4 |
| Morocco | 8,740 / 13,595 | 97.2 / 97.8 | 90.3 / 93.1 | 89.6 / 80.4 | 63.4 / 63.3 |
| Egypt, not drawn | 27,402 / 25,625 | 96.9 / 93.8 | 86.9 / 89.4 | 96.2 / 92.8 | 52.4 / 52.6 |
| Hungary, postcodes | 15,465 / 10,884 | 97.8 / 97.9 | 83.6 / 82.9 | 97.9 / 95.4 | 65.3 / 57.9 |
| Poland, postcodes | 54,653 / 55,836 | 97.1 / 96.0 | 79.5 / 81.0 | 96.1 / 94.6 | 59.6 / 57.7 |

People covered is of the map drawn without the withheld blocks. Today's packs count as wrong where they
name a district of the town (Jebel Ali for Dubai), most often in the Emirates. Egypt misses the bar at 3 km,
so it is not drawn. Neither is Hong Kong: its listings name Kowloon or the New Territories, which are no
towns. Thin ground is the weak spot, in Morocco most.

A map drawn from all the evidence, asked at 40,000 population squares against official municipal borders:

| | Drawn ground right | Today, same squares | People covered |
|---|---|---|---|
| Netherlands | 99.4 | 91.6 | 88.8 |
| Mexico | 97.2 | 88.2 | 84.8 |
| Philippines | 97.1 | 82.7 | 80.6 |

A square counts as right when the names match or the drawn town's own point lies in the square's municipality,
so a village drawn inside its municipality is right.
