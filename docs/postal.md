# World postcodes

The US, Canada and India packs carry postal *areas* (ZIP Code areas in the optional `usa-zip`,
forward sortation areas, PIN code areas), so a point there is `within` its code. Everywhere else
the optional `world-postal` pack gives postcodes from GeoNames: points, not areas, so with it a lookup
only ever says a point is *near* a code. Where a pack has drawn [areas](#areas), those answer first.

```python
import placewise

r = placewise.lookup(47.378, 8.540)         # Zürich main station
r.postal.name                               # "8001"
r.postal.codes                              # {"place": "Zürich", "country": "CH"}
r.matches["postal"]                         # Match(near, 0.66 km)
r.sources["postal"]                         # "world-postal/postal:nearest"
placewise.find("75007", country="FR")       # the postcode, then the 7th arrondissement of Paris
placewise.find("SW1A 1AA")[0].place.name    # "SW1A": the UK file has outward codes only
```

Install it with `placewise data install world-postal`, or let auto mode fetch it (add `postal` to
`data.auto_packs`): its `pack.json` lists the countries it covers, so it comes only for those. From
data 2026.12 it is split by whole countries ([pack-planning.md](pack-planning.md)): `jpn-postal`,
`asia-postal`, `western-europe-postal` ... and a `world-postal` pool of the rest. Every point keeps
its id, and the engine answers each country from the pack that holds it, which is the one auto mode
fetches for a point there: `r.sources["postal"]` names that pack
(`"western-europe-postal/postal:nearest"`). Without it, points outside the US, Canada and India have
no postal code. Rules: `crates/placewise-engine` (`postal.rs`); constants:
`placewise.constants.postal`; build: `packbuild.postal` (see `packbuild/docs/packs.md`).

## Areas

A pack may carry a `postal_areas` layer: areas drawn from open addresses and postcode points, for
countries that publish none (`crates/placewise-engine`, `postal_areas.rs`; columns:
[pack-format.md](pack-format.md#municipal-units-and-postcode-areas)). A point takes its postal code
from the first of these that has one:

1. the country pack's own postal area (ZIP Code area, FSA, PIN code area);
2. a `postal_areas` unit of the point's own country holding it;
3. the nearest postcode point, as below.

A drawn area says so: the source's rule is `derived` (`"xyz-postal/postal_areas:derived"`), and
`matches["postal"]` is `within` with `derived` True, and `accuracy` in percent where it was measured. An official area's rule is `polygon`. There is no
snap: between areas the nearest point answers.

An area's id is its code's, `postal:<country>:<code>`. Where an open postcode pack has that id, its
Place answers, so a code is one Place however it was found, and `get()` agrees with the lookup.
Otherwise the area is the Place, with its `codes["accuracy"]` where that was measured.

## The rule

- A point takes the code of the nearest postcode point **of its own country** (the one the
  worldview reports) within that country's **reach**; a code of the country next door never
  answers, however close. A territory that has codes of its own, and that its country answers as a
  region, takes its own: French Guiana, Guadeloupe, Martinique, Réunion and Mayotte (France),
  Svalbard (Norway), Christmas Island and the Cocos Islands (Australia).
- The reach is per country, from how densely its points lie: twice the 90th percentile of the
  distance from each point to its nearest neighbour, kept within 2 to 30 km (a few km for German
  or Japanese codes, 30 km for Chinese prefecture codes). A country with a single code (Pitcairn,
  the Falklands) has it everywhere.
- A code covering several places has a point at each (GeoNames lists the code once per place:
  Sydney's 2000 for Sydney, The Rocks, Haymarket ...), so the nearest *place* decides; the
  Place's id carries `:2`, `:3` ... for those other points and `codes["place"]` names the place.
- `Result.matches["postal"]` is always `near`, at the km to the code's point; points in a postal
  area keep that, and disputed ground (where country packs don't name
  places either) gets no code.
- Points are not areas: near the edge of a code's area the nearest point can be the next code's
  (the Eiffel Tower, in 75007, is nearest the point of 75016; the Brandenburg Gate, in 10117,
  nearest the Bundestag's own code 11011, which GeoNames gives a point of its own). Treat the
  code as "the postcode around here", not an address's.

## Ids

A code's points are `postal:<country>:<code>` (spaces and hyphens dropped), then `:2`, `:3` ...
for its other points. GeoNames reorders a code's places between dumps, so the numbers don't follow
the file: a point's identity is its place name (case and spacing folded) and its point rounded to
0.01°, and its number follows that.

- **Across releases.** The build reads the previous release's postal packs (`python -m
  packbuild.postal --previous ...`) and each point keeps its id there: matched on place and rounded
  point, else on the place alone, else on the very point (to 0.0001°: a place GeoNames renamed),
  each only where one point on either side has it.
- **New points.** A code's new points take the numbers after its highest, in (place, point)
  order, never a gone point's number. A new code's first point in file order has the bare id.
- **The bare id** stays with its point while that point is in the source. When it goes, the
  first new point takes it, else the code's lowest-numbered point.

The bare id's point is the code's primary row, the one `find` answers for the code.

## Search

The name index holds each code once (on its first point), as written and without its spaces or
hyphens: "75007", "10117", "100 00" or "10000" (Czechia), "100-0005" or "1000005" (Japan). A
postcode typed with a space whose whole form matches nothing falls back to its first part, so "SW1A
1AA" finds the district SW1A and "M5V 3L9" Canada's FSA M5V. Codes repeat across countries (75007 is
also a ZIP Code in Texas): give `country=`, or write "75007, France", to choose. A number is read as
a postcode before anything else of that name.

## Data

GeoNames' postal codes (`allCountries.zip`, CC BY 4.0, rebuilt daily), 118 countries after
these are left out:

| Left out | Why |
|---|---|
| United States, Canada, India | their country packs carry postal areas |
| Singapore, Portugal | GeoNames documents no source for these files |
| United Arab Emirates | the UAE has no postcode system; the 178,000 codes have no documented source |
| Hong Kong, Macau | no postcodes (999077 and 999078 are placeholders) |
| Northern Ireland (BT codes) | Land and Property Services' terms: internal business use only |
| CEDEX codes (France and its overseas departments), Germany's large-recipient codes (rows named after an organisation, with no accuracy) | business mail, not places |

GeoNames keeps only part of some countries' codes: the UK's outward codes (SW1A) and the
Netherlands' four digits, the first part in Chile, Ireland and Malta, Chinese codes ending in 00,
Argentina's first five characters, Brazil's major codes. A point is the place's coordinates or the
centre of the code's addresses, so it can sit a few km from parts of the code's area. Coordinates
that several codes share as a placeholder (Paris's centre for every arrondissement, beside each
code's own point) are dropped.
