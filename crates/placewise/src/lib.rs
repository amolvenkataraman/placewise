//! placewise: the place at a point, and the places a text names, offline, over packs of open data.
//!
//! This crate is the one API every binding answers through (#44): Python (`placewise-py`), the
//! browser (`placewise-wasm`) and Rust applications. Below it, `placewise-engine` turns points
//! into places and `placewise-search` names into places; neither is meant to be used directly.
//!
//! ```no_run
//! # #[cfg(feature = "files")]
//! # fn main() -> Result<(), placewise::Error> {
//! use placewise::{Area, FindOptions, Geocoder, LookupOptions};
//!
//! let geo = Geocoder::open(["packs/world-2026.11.1", "packs/can-2026.11.1"])?;
//! let here = geo.lookup(43.6426, -79.3871, &LookupOptions::default())?;
//! assert_eq!(here.label, "Toronto, Ontario, Canada");
//!
//! let options = LookupOptions::default().worldview(["IN"]).languages(["en"]).near(false);
//! let there = geo.lookup_many(&[(34.5, 76.5), (28.61, 77.21)], &options)?;
//!
//! let cell = Area::rect(43.6996, -79.4006, 43.7004, -79.3994)?;
//! let same_all_over = geo.lookup_area(&cell, &options)?.answer;
//!
//! let paris = geo.find("Paris", &FindOptions::default().countries(["US"]).limit(3))?;
//! # Ok(())
//! # }
//! # #[cfg(not(feature = "files"))]
//! # fn main() {}
//! ```
//!
//! - [`Geocoder`]: lookups and searches over a set of packs, with override rules. `Geocoder::open`
//!   reads packs from disk (the `files` feature); [`Geocoder::new`] takes any [`pack::Container`],
//!   such as an [`AnyPack`] over bytes the application holds or fetches by range.
//! - [`world`]: reference data about countries and their subdivisions, without packs.
//! - [`Session`]: the same answers as JSON, which the bindings read.
//!
//! Points are WGS84 degrees, latitude first. Coordinates in another datum (GCJ-02, BD-09) are the
//! application's to convert first, with the `geocoordinates` crate for one.
//!
//! No network or threads here, and no filesystem but for the `files` feature: the application
//! fetches the packs (`placewise-store` installs them).

#![forbid(unsafe_code)]

pub use placewise_engine as engine;
pub use placewise_engine::area::Area;
pub use placewise_engine::reference as world;
pub use placewise_engine::results::label::{Label, Template};
#[cfg(feature = "files")]
pub use placewise_files as files;
pub use placewise_pack as pack;

/// This crate's version.
pub const VERSION: &str = env!("CARGO_PKG_VERSION");

mod area;
mod error;
mod find;
mod geocoder;
mod lookup;
pub mod model;
mod options;
mod overrides;
mod packs;
mod points;
mod session;

pub use area::area_of_json;
pub use error::Error;
pub use geocoder::Geocoder;
pub use model::{Answer, AreaAnswer, Entity, Nearby, Place, PlaceKind, Relation};
pub use options::{EntityOptions, FindOptions, LookupOptions, default_settings};
pub use packs::AnyPack;
#[cfg(feature = "files")]
pub use packs::DiskPack;
pub use points::{PASS_POINTS, PASS_POINTS_NEAR, Points};
pub use session::Session;
