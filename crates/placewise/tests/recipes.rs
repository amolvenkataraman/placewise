//! The recipes of docs/rust-api.md, run: placewise takes WGS84 degrees, and the `geocoordinates`
//! crate turns what an application has into them.

use geocoordinates::geodesy::GeoBounds;
use geocoordinates::map::Tile;
use geocoordinates::{Coordinate, Crs, Length};
use placewise::{Answer, Area, AreaAnswer, DiskPack, Geocoder, LookupOptions};

type Outcome<T> = Result<T, Box<dyn std::error::Error>>;

const PACKS: [&str; 3] = [
    concat!(env!("CARGO_MANIFEST_DIR"), "/tests/data/world.pw"),
    concat!(env!("CARGO_MANIFEST_DIR"), "/tests/data/alpha.pw"),
    concat!(env!("CARGO_MANIFEST_DIR"), "/tests/data/parkspots.pw"),
];

/// A point in another datum (GCJ-02, BD-09): the box its conversion's error leaves it in is for
/// `lookup_area`; its best estimate is for `lookup`.
fn of_a_point(geo: &Geocoder<DiskPack>, point: Coordinate) -> Outcome<Answer> {
    let wgs84 = *point.try_to_crs(Crs::Wgs84)?.value();
    Ok(geo.lookup(wgs84.lat(), wgs84.lon(), &LookupOptions::default())?)
}

/// A GPS fix and its accuracy: the names that hold wherever in that radius it was.
fn of_a_fix(geo: &Geocoder<DiskPack>, fix: Coordinate, accuracy_m: f64) -> Outcome<AreaAnswer> {
    let circle = GeoBounds::from_points([fix])?.expand_by(Length::from_meters(accuracy_m))?;
    over(geo, circle)
}

/// A map tile: the names that hold all over it.
fn of_a_tile(geo: &Geocoder<DiskPack>, tile: Tile) -> Outcome<AreaAnswer> {
    over(geo, tile.bounds(Crs::Wgs84))
}

fn over(geo: &Geocoder<DiskPack>, b: GeoBounds) -> Outcome<AreaAnswer> {
    let area = Area::rect(b.south(), b.west(), b.north(), b.east())?;
    Ok(geo.lookup_area(&area, &LookupOptions::default())?)
}

#[test]
fn a_point_is_converted_first() -> Outcome<()> {
    let geo = Geocoder::open(PACKS)?;
    let found = of_a_point(&geo, Coordinate::gcj02(31.2304, 121.4737)?)?;
    // Shanghai's offset is about 500 m
    assert!(
        (found.lat - 31.2324).abs() < 2e-3 && (found.lon - 121.4692).abs() < 2e-3,
        "{found:?}"
    );
    Ok(())
}

#[test]
fn a_fix_keeps_the_names_its_whole_circle_shares() -> Outcome<()> {
    let geo = Geocoder::open(PACKS)?;
    let fix = Coordinate::wgs84(0.75, -138.25)?;
    let here = geo.lookup(0.75, -138.25, &LookupOptions::default())?;
    let close = of_a_fix(&geo, fix, 50.0)?;
    assert_eq!(close.answer.country, here.country);
    let far = of_a_fix(&geo, fix, 400_000.0)?;
    assert!(
        far.straddles.iter().any(|f| f == "country"),
        "{:?}",
        far.straddles
    );
    Ok(())
}

#[test]
fn a_tile_keeps_the_names_it_shares() -> Outcome<()> {
    let geo = Geocoder::open(PACKS)?;
    let at = Coordinate::wgs84(0.75, -138.25)?;
    let here = geo.lookup(0.75, -138.25, &LookupOptions::default())?;
    let small = of_a_tile(&geo, Tile::from_coordinate(at, 16)?)?;
    assert_eq!(small.answer.country, here.country);
    let world = of_a_tile(&geo, Tile::from_coordinate(at, 1)?)?;
    assert_eq!(world.answer.country, None);
    Ok(())
}

/// A pack compiled into the application beside one mapped from disk (docs/rust-api.md).
#[test]
fn a_bundled_pack_beside_mapped_files() {
    use placewise::pack::{ByteSource, pw::Pw};
    type Source = Box<dyn ByteSource + Send + Sync>;

    static WORLD: &[u8] = include_bytes!("data/world.pw");
    let alpha = concat!(env!("CARGO_MANIFEST_DIR"), "/tests/data/alpha.pw");
    let bundled: Source = Box::new(WORLD);
    let mapped: Source = Box::new(placewise::files::map_file(alpha.as_ref()).unwrap());
    let mixed = Geocoder::new([Pw::open(mapped).unwrap(), Pw::open(bundled).unwrap()]).unwrap();

    let world = concat!(env!("CARGO_MANIFEST_DIR"), "/tests/data/world.pw");
    let disk = Geocoder::open([world, alpha]).unwrap();
    let options = LookupOptions::default();
    let (a, b) = (
        mixed.lookup(0.75, -138.25, &options).unwrap(),
        disk.lookup(0.75, -138.25, &options).unwrap(),
    );
    assert_eq!((a.label, a.data_version), (b.label, b.data_version));
    assert_eq!(placewise::VERSION, env!("CARGO_PKG_VERSION"));
}
