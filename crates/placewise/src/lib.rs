//! placewise: the place at a point, and the places a text names, offline, over packs of open data.
//!
//! This crate is the one API every binding answers through (#44): Python (`placewise-py`), the
//! browser (`placewise-wasm`) and Rust applications. Below it, `placewise-engine` turns points
//! into places and `placewise-search` names into places; neither is meant to be used directly.
//!
//! - [`Session`]: the engine and search over a set of packs ([`AnyPack`], or any
//!   [`pack::Container`]), with the override rules ([`Session::set_overrides`]).
//! - [`LookupOptions`], [`FindOptions`], [`EntityOptions`]: what a call asks.
//!
//! Points are WGS84 degrees, latitude first. Coordinates in another datum (GCJ-02, BD-09) are the
//! application's to convert first, with the `geocoordinates` crate for one.
//!
//! No filesystem, threads or network here: the application opens the files and fetches the packs.

#![forbid(unsafe_code)]

pub use placewise_engine as engine;
pub use placewise_pack as pack;

mod area;
mod find;
mod lookup;
mod options;
mod overrides;
mod packs;
mod points;
mod session;

pub use area::area_of_json;
pub use options::{EntityOptions, FindOptions, LookupOptions, default_settings};
pub use packs::AnyPack;
pub use points::{PASS_POINTS, PASS_POINTS_NEAR, Points};
pub use session::{Failure, Session};
