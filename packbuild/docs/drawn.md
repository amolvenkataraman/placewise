# Drawn borders

Where a country publishes no town borders under a licence we take, `packbuild.drawn` infers them from open
addresses and places: tens of thousands of points that each say "I am in Jaipur". A drawn border is never
an official one. Every row says `method` = `derived` and carries the `accuracy` measured where the map had
no evidence.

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

## What may be read

`packbuild/drawn/licences.py` and `address_licences.py` hold a verdict on every dataset in the release, by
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

## India: what "my town" is

Proposed 2026-12-25; the decision is the maintainer's.

- In a built-up area, the city or town people write in their address: Gurugram, Navi Mumbai and
  Pimpri-Chinchwad are their own, Whitefield is Bengaluru, Ernakulam is Kochi.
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

## Measuring

`measure` withholds blocks, never single points: a withheld shop would have its neighbours left in. The
threshold is learned on three folds of blocks and tested on a fourth. `right_where_drawn` is weighted by
people, with a 95% range over which blocks were withheld; `--today` asks the released packs at the same
points. A text that names no town (the countryside) can't be right or wrong and is left out, so the
numbers say nothing about rural ground.

RESULTS
