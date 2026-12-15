//! placewise reverse geocoding, point to place: the Rust port of `placewise.engine` (#6).
//!
//! An [`Engine`] reads a set of packs only through `placewise-pack`, and does its maths only
//! through `libm` and the pack crate's sphere, so every platform gives the same answer
//! (`docs/code-structure.md`, "Rust crates"). It needs no threads, filesystem or network.
//!
//! The rules run in `placewise.engine.geocoder`'s order: country and admin1 with the worldview
//! ([`admin`], [`worldview`]); the far-offshore reference country.

#![forbid(unsafe_code)]

pub use placewise_pack as pack;

pub mod admin;
pub mod answer;
pub mod catalog;
pub mod consts;
pub mod worldview;

use std::sync::Arc;

use placewise_pack::{Container, Error, Pack};

use crate::catalog::Catalog;
use crate::worldview::Curated;

/// Reverse geocoding over a set of packs, in the order given (for each world layer, the first
/// pack that has it).
pub struct Engine<C> {
    pub catalog: Catalog<C>,
    pub admin: admin::Admin,
}

impl<C: Container> Engine<C> {
    pub fn new(packs: Vec<Arc<Pack<C>>>, curated: &Curated) -> Result<Self, Error> {
        let catalog = Catalog::new(packs);
        let admin = admin::Admin::new(&catalog, curated)?;
        Ok(Self { catalog, admin })
    }
}
