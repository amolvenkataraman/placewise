//! placewise reverse geocoding, point to place: the Rust port of `placewise.engine` (#6).
//!
//! An [`Engine`] reads a set of packs only through `placewise-pack`, and does its maths only
//! through `libm` and the pack crate's sphere, so every platform gives the same answer
//! (`docs/code-structure.md`, "Rust crates"). It needs no threads, filesystem or network.
//!
//! The rules run in `placewise.engine.geocoder`'s order: country and admin1 with the worldview
//! ([`admin`], [`worldview`]), corrected by the country packs' units ([`borders`]); the
//! far-offshore reference country; time zones from the units' zones ([`timezones`]); the GeoNames
//! city score, the nearest-city time zone and the notable cities ([`cities`]).

#![forbid(unsafe_code)]
// the rules pass many per-point columns around; naming each tuple would not make them clearer
#![allow(clippy::type_complexity, clippy::too_many_arguments)]

pub use placewise_pack as pack;

pub mod admin;
pub mod answer;
pub mod borders;
pub mod catalog;
pub mod cities;
pub mod consts;
pub mod index;
pub mod timezones;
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
    pub borders: borders::Borders,
    pub naming_packs: timezones::NamingPacks,
    pub timezones: timezones::Timezones,
    cities: cities::Lazy,
}

impl<C: Container> Engine<C> {
    pub fn new(packs: Vec<Arc<Pack<C>>>, curated: &Curated) -> Result<Self, Error> {
        let catalog = Catalog::new(packs);
        let admin = admin::Admin::new(&catalog, curated)?;
        let borders = borders::Borders::new(&catalog, &admin)?;
        let naming_packs = timezones::NamingPacks::new(&catalog);
        let timezones = timezones::Timezones::new(&catalog, &naming_packs)?;
        Ok(Self {
            catalog,
            admin,
            borders,
            naming_packs,
            timezones,
            cities: cities::Lazy::new(),
        })
    }

    /// The GeoNames cities (None when no pack has them), read on first use.
    pub fn cities(&self) -> Result<Option<&cities::Cities>, Error> {
        if let Some(c) = self.cities.get() {
            return Ok(c.as_ref());
        }
        let made = match cities::layer(&self.catalog) {
            Some(l) => Some(cities::Cities::new(&self.catalog, &self.admin, l)?),
            None => None,
        };
        Ok(self.cities.get_or_init(|| made).as_ref())
    }

    /// Country, disputed area, worldview and admin1 of each point.
    pub fn admin_answer(
        &self,
        order: &worldview::Order,
        lat: &[f64],
        lon: &[f64],
    ) -> Result<answer::Admin, Error> {
        let mut a = self.admin.places(&self.catalog, lat, lon)?;
        self.borders
            .answer(&self.catalog, &self.admin, &mut a, lat, lon)?;
        self.admin.finish(&self.catalog, order, &mut a, lat, lon)?;
        Ok(a)
    }
}
