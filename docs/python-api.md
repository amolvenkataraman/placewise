# The Python API of 0.3.0, for review

The high-level surface, on one page. The Rust API is finalised to match it once it is approved
(#44). Coordinates are WGS84 degrees, latitude first; an application converts GCJ-02 or BD-09 before
it calls.

## Surface

| Call | Answers |
|---|---|
| `placewise.lookup(lat, lon, *, worldview, near=True, altitude_m, languages)` | `Result`: the place names of a point |
| `Geocoder(packs, settings, store, overrides)` | the object behind the module's functions, over packs you choose |
| `.lookup(...)`, `.lookup_many(lats, lons, ...)` | `Result`, or one per point (arrays; far faster per point) |
| `.lookup_area(south, west, north, east, *, polygon, worldview, near, languages)`, `.lookup_area_many(areas, ...)` | `AreaResult`: `result` has only the fields that are the same all over the area, `straddles` names the others |
| `placewise.find(text, *, limit=10, country, admin1, near, radius_km, bbox, within, kinds, prefix, strict, worldview, geometry, languages)`, `.find` | `Entity` list, best first |
| `placewise.suggest(text, limit=10, **context)` | `find` as someone types |
| `placewise.get(id, ...)`, `placewise.outline(id, simplify_m)`, and the methods | one `Entity`; its outline as GeoJSON |
| `placewise.country(x)`, `countries(...)`, `profile(x)`, `placewise.world` | reference data about countries, without packs |
| `placewise.load_settings(...)`, `load_overrides(...)` | settings and override rules for a `Geocoder` |
| `placewise.Client(url, key)` | `lookup`, `lookup_many`, `find`, `get`, `outline`, `parse` from a placewise server |
| `placewise.text.parse_location(text, gazetteer)` | a messy location string, read |

Results are frozen dataclasses (`Result`, `Place`, `Nearby`, `Match`, `AreaResult`, `Entity`) whose
values come from the Rust core. `placewise.geo`, `io`, `tracks` and `privacy` are toolkits beside it.

```python
from placewise import Geocoder

geo = Geocoder()
r = geo.lookup(43.6426, -79.3871)
r.label, r.city.name, r.tz            # "Toronto, Ontario, Canada", "Toronto", "America/Toronto"
[x.label for x in geo.lookup_many([43.64, 28.61], [-79.39, 77.21])]
geo.find("Paris, TX")[0].place.id     # "census:4855080"
a = geo.lookup_area(43.6996, -79.4006, 43.7004, -79.3994)
a.result.label, a.straddles           # "Ontario, Canada", ("city", "locality", "sublocality", ...)
```

## Changes from 0.1.0a2

- **Added**: `languages=` on every lookup and search; `lookup_area`, `lookup_area_many`, `outline`;
  `Client.parse` and `Client.outline`; `Result.admin3`; `Place.type`, `name_en` and `names`;
  `Disputed.names` and `decision`.
- **Breaks code that passes dataclass fields by position**: `Result.admin3` sits after `admin2`, and
  `NearSettings.airport_large` before `notable_urban`.
- **Removed**: `Geocoder.cities`, `.timezones`, `.naming`, `.notable`, `.parks`, `.postal`, `.towns`
  and `.water`, and `Search.indexes`: steps of the NumPy engine, which is gone.
- **Changed**: names are local by default with packs that have them (`languages=["en"]` for English).
- `placewise.geo`: the limits and changed signs in `docs/deviations.md`.

## To decide

| # | Question | Suggested |
|---|---|---|
| 1 | `Geocoder` has no `suggest`, though the module does | add it |
| 2 | `lookup_area` is in `placewise.engine` but not in `placewise` | export it |
| 3 | `Client` has no `suggest` or `lookup_area`, and its `lookup` takes no `near` or `altitude_m` | add them, so that a `Client` can stand in for a `Geocoder` |
| 4 | `find` takes `admin1` and `state` for one thing | keep `admin1`, drop `state` |
| 5 | Parsing is `Client.parse(texts)` but `text.parse_location(text, gazetteer)` locally | add `Geocoder.parse` with the `Client`'s signature |
| 6 | `lookup_area` seldom proves a city in Canada and India: named points near by could win. It is correct, but a 100 m square in Toronto answers "Ontario, Canada" | leave it for 0.3.0. To label a map cell, look up its centre and use `straddles` to tell what may differ |
