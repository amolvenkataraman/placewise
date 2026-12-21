# The Python API

The high-level surface, on one page. Coordinates are WGS84 degrees, latitude first; an application
converts GCJ-02 or BD-09 before it calls.

## Surface

| Call | Answers |
|---|---|
| `placewise.lookup(lat, lon, *, worldview, near=True, altitude_m, languages)` | `Result`: the place names of a point |
| `Geocoder(packs, settings, store, overrides)` | the object behind the module's functions, over packs you choose |
| `.lookup(...)`, `.lookup_many(lats, lons, ...)` | `Result`, or one per point (arrays; far faster per point) |
| `placewise.lookup_area(south, west, north, east, *, polygon, worldview, near, languages)`, `.lookup_area`, `.lookup_area_many(areas, ...)` | `AreaResult`: `result` has only the fields that are the same all over the area, `straddles` names the others |
| `placewise.find(text, *, limit=10, country, admin1, near, radius_km, bbox, within, kinds, prefix, strict, worldview, geometry, languages)`, `.find` | `Entity` list, best first |
| `placewise.suggest(text, limit=10, **context)`, `.suggest` | `find` as someone types |
| `placewise.get(id, ...)`, `placewise.outline(id, simplify_m)`, and the methods | one `Entity`; its outline as GeoJSON |
| `placewise.country(x)`, `countries(...)`, `profile(x)`, `placewise.world` | reference data about countries, without packs |
| `placewise.load_settings(...)`, `load_overrides(...)` | settings and override rules for a `Geocoder` |
| `.parse(texts, *, context)` | messy location strings ("Remote - Toronto, ON"), read, as plain dicts |
| `placewise.Client(url, key)` | every method above, answered by a placewise server |
| `placewise.text.parse_location(text, gazetteer)` | one location string as a `ParsedLocation`, without packs |

Results are frozen dataclasses (`Result`, `Place`, `Nearby`, `Match`, `AreaResult`, `Entity`). Read
their fields by name: new releases add fields. `placewise.geo`, `io`, `tracks` and `privacy` are
toolkits beside it.

```python
from placewise import Geocoder

geo = Geocoder()
r = geo.lookup(43.6426, -79.3871)
r.label, r.city.name, r.tz            # "Toronto, Ontario, Canada", "Toronto", "America/Toronto"
[x.label for x in geo.lookup_many([43.64, 28.61], [-79.39, 77.21])]
geo.find("Paris, TX")[0].place.id     # "census:4855080"
a = geo.lookup_area(43.6996, -79.4006, 43.7004, -79.3994)
a.result.label, a.straddles           # "Toronto, Ontario, Canada", (): the same all over it
```

A small area has no city where a border crosses it, a ZIP Code's or an Indian PIN area's included,
or where two places could each win somewhere in it (docs/area-lookup.md). To label a map cell, look
up its centre, and use `straddles` to tell what may differ in the cell.

Names are local by default; pass `languages=["en"]` for English ([naming.md](naming.md)). What
changed since 0.1 is in the [changelog](../CHANGELOG.md).

An id you stored keeps working when a release retires it, for twelve months after
([pack-format.md](pack-format.md#retired-ids)): `get` answers its successor and says so, and an
override rule naming it applies to the successor. The first packs to carry a table are those of the
data release after 2026.12.1; with 2026.12.1's, a retired id is not found.

```python
e = geo.get("lgd:state:29")           # data 2026.11.1's Karnataka, with the packs after 2026.12.1
e.place.id, e.redirected_from         # "iso:IN-KA", "lgd:state:29"
geo.get("lgd:ulb:305603")             # KeyError: retired with no successor, and why
```
