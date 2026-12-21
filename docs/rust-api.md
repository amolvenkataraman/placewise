# The Rust API

The `placewise` crate does what the Python package does ([python-api.md](python-api.md)), with the
same answers: both bind one core, and a test checks the two against one set of answers. Turn on the
`files` feature to open packs from disk.

```rust
use placewise::{Area, FindOptions, Geocoder, LookupOptions};

// the `files` feature: packs on disk, memory-mapped
let geo = Geocoder::open(["packs/world-2026.11.1", "packs/can-2026.11.1"])?;

let here = geo.lookup(43.6426, -79.3871, &LookupOptions::default())?;
here.label;                         // "Toronto, Ontario, Canada"
here.city.as_ref().map(|c| &c.name) // Some("Toronto")

let in_english = LookupOptions::default().languages(["en"]).near(false);
let many = geo.lookup_many(&[(43.64, -79.39), (28.61, 77.21)], &in_english)?;

let paris = geo.find("Paris", &FindOptions::default().admin1(["TX"]).limit(3))?;
```

`Geocoder::get` of an id a release retired answers its successor, `Entity::redirected_from` the id
asked for, and None for one retired with no successor
([pack-format.md](pack-format.md#retired-ids)); override rules naming one apply to its successor.

Options are plain structs with builder methods. A call fails with `Error::Invalid` (what was asked)
or `Error::Pack` (a pack that can't be read). Without the `files` feature the crate opens nothing
itself: `Geocoder::new` takes any `pack::Container`, such as an `AnyPack` over bytes the application
holds or fetches by range.

A pack compiled into the application can be opened beside others it downloaded and maps, as one
`Geocoder`, through a boxed source. The `placewise-world-admin` crate is such a pack: 8 MB, the
world's countries and admin-1 units, named in 12 languages and each place's own. Packs come in any
order.

```rust
use placewise::pack::{ByteSource, pw::Pw};

type Source = Box<dyn ByteSource + Send + Sync>;

let bundled: Source = Box::new(placewise_world_admin::PACK);
let canada: Source = Box::new(placewise::files::map_file("packs/can-2026.12.pw".as_ref())?);
let geo = Geocoder::new([Pw::open(bundled)?, Pw::open(canada)?])?;
```

## Credits

What to show for the packs an application uses, from the `index-v3.json` it installs from
(`placewise-store`, also with `default-features = false`):

```rust
let sources = placewise_store::Sources::from_index(&index_bytes)?;
for (id, source) in sources.of_packs(["world", "can"])? {
    // source.credit, source.licence, source.licence_url, source.notice
}
```

`Index::sources` holds the same for an `Index` already parsed, also from its offline cache, and
`Sources::from_records(placewise_world_admin::SOURCES_JSON.as_bytes())` the bundled pack's. A pack
or source without a record is an error, never left out in silence.

## With geocoordinates

placewise takes WGS84 degrees only. The `geocoordinates` crate turns other things into them;
`crates/placewise/tests/recipes.rs` runs these:

```rust
// a point of a Chinese map (GCJ-02; BD-09 the same way)
let p = *Coordinate::gcj02(31.2304, 121.4737)?.try_to_crs(Crs::Wgs84)?.value();
geo.lookup(p.lat(), p.lon(), &options)?;

// a GPS fix and its accuracy: the names that hold wherever in that radius it was
let b = GeoBounds::from_points([fix])?.expand_by(Length::from_meters(accuracy_m))?;
geo.lookup_area(&Area::rect(b.south(), b.west(), b.north(), b.east())?, &options)?;

// a map tile: the names that hold all over it
let b = Tile::from_coordinate(fix, 14)?.bounds(Crs::Wgs84);
geo.lookup_area(&Area::rect(b.south(), b.west(), b.north(), b.east())?, &options)?;
```

## Python and Rust

Every public name of the Python API, and what it is in Rust. `tests/test_rust_parity.py` fails when
one is missing here, or names a Rust item that isn't there.

| Python | Rust |
|---|---|
| `Geocoder` | `Geocoder` |
| `Geocoder.lookup` | `Geocoder::lookup` |
| `Geocoder.lookup_many` | `Geocoder::lookup_many` |
| `Geocoder.lookup_area` | `Geocoder::lookup_area` |
| `Geocoder.lookup_area_many` | `Geocoder::lookup_area_many` |
| `Geocoder.find` | `Geocoder::find` |
| `Geocoder.suggest` | `Geocoder::suggest` |
| `Geocoder.get` | `Geocoder::get` |
| `Geocoder.outline` | `EntityOptions::geometry` (the `Entity` has its outline) |
| `Geocoder.parse` | None: reading messy text is Python code (`placewise.text`) |
| `lookup`, `lookup_area`, `find`, `suggest`, `get`, `outline` | None: a default geocoder is hidden global state; hold a `Geocoder` |
| `Place` | `Place` |
| `Name` | `Name` |
| `Client` | None: an HTTP client; the Rust crates have no network code |
| `load_settings` | None: settings files are Python's; the options say the same |
| `load_overrides` | `Geocoder::set_overrides` (the rules as JSON) |
| `country` | `Reference::country` |
| `countries` | `Reference::countries` (no group or continent filter) |
| `profile` | None: the profiles are Python data (`placewise.world`) |
| `world` | `world` |
| `world.country` | `Reference::country` |
| `world.countries` | `Reference::countries` |
| `world.subregion` | `Subregions::lookup` |
| `world.subregions` | `Reference::subregions` |
| `world.group`, `world.groups`, `world.is_member`, `world.members`, `world.regions`, `world.profile` | None: groups and profiles are Python data |
| `__version__` | `VERSION` (as Cargo spells it: 0.3.0-rc.1, not 0.3.0rc1) |

Installing packs is the `placewise-store` crate. Coordinate maths (`placewise.geo`) is
`geocoordinates` itself. `placewise.io`, `tracks` and `privacy` are Python only.
