//! placewise reverse geocoding, point to place: the Rust port of `placewise.engine` (#6).
//!
//! An [`Engine`] reads a set of packs only through `placewise-pack`, and does its maths only
//! through `libm` and the pack crate's sphere, so every platform gives the same answer
//! (`docs/code-structure.md`, "Rust crates"). It needs no threads, filesystem or network.
//!
//! The rules run in `placewise.engine.geocoder`'s order: country and admin1 with the worldview
//! ([`admin`], [`worldview`]), corrected by the country packs' units ([`borders`]); the
//! far-offshore reference country; time zones from the units' zones ([`timezones`]); the GeoNames
//! city score, the nearest-city time zone and the notable cities ([`cities`]); the country packs'
//! names and the world-towns outlines ([`naming`]). [`Engine::lookup`] runs them in that order.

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
pub mod naming;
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
    pub tables: naming::Tables,
    naming: std::sync::OnceLock<naming::Naming>,
}

/// What [`Engine::lookup`] computes.
#[derive(Clone, Copy, Debug)]
pub struct Options {
    /// whether the notable cities are wanted (`near`)
    pub near: bool,
    /// how far `near` looks for cities
    pub near_km: f64,
    /// notable cities kept per point
    pub k_notable: usize,
    /// false: only the places a point is in (no time zones)
    pub everything: bool,
}

/// The steps' answers for a batch.
#[derive(Clone, Debug)]
pub struct Core {
    pub admin: answer::Admin,
    pub zones: Option<answer::Zones>,
    pub cities: Option<answer::Cities>,
    pub towns: Option<naming::towns::Answer>,
    pub named: Option<naming::Named>,
}

impl<C: Container> Engine<C> {
    pub fn new(packs: Vec<Arc<Pack<C>>>, curated: &Curated, tables: naming::Tables) -> Result<Self, Error> {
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
            tables,
            naming: std::sync::OnceLock::new(),
        })
    }

    /// The country packs' naming rules and the world-towns outlines (only with the cities).
    pub fn naming(&self) -> Result<Option<&naming::Naming>, Error> {
        let Some(cities) = self.cities()? else {
            return Ok(None);
        };
        if let Some(n) = self.naming.get() {
            return Ok(Some(n));
        }
        let made = naming::Naming::new(&self.catalog, &self.admin, Some(cities), &self.tables)?;
        Ok(Some(self.naming.get_or_init(|| made)))
    }

    /// Every step of a lookup up to the names (placewise.engine.geocoder `_answer`): admin and
    /// worldview, the country packs' boundaries, time zones, cities, towns and names.
    pub fn lookup(
        &self,
        order: &worldview::Order,
        lat: &[f64],
        lon: &[f64],
        opt: Options,
    ) -> Result<Core, Error> {
        let cat = &self.catalog;
        let mut a = self.admin_answer(order, lat, lon)?;
        let naming = self.naming()?;
        let work = match naming {
            Some(n) if n.any() => {
                let mut base = naming::Base {
                    cat,
                    tables: &self.tables,
                    admin: &self.admin,
                    order,
                    lat,
                    lon,
                    a: &mut a,
                };
                n.boundaries(&mut base)?
            }
            _ => Vec::new(),
        };
        let zones = if opt.everything && self.timezones.any() {
            let tz = naming::Naming::tz_work(&work);
            Some(self.timezones.answer(cat, &self.admin, &a, lat, lon, &tz)?)
        } else {
            None
        };
        let (mut c, mut towns, mut named) = (None, None, None);
        if let Some(cities) = self.cities()? {
            let need: Vec<bool> = match &zones {
                Some(z) => z.zone.iter().map(Option::is_none).collect(),
                None => vec![true; lat.len()],
            };
            let mut found = cities.answer(
                cat,
                &self.admin,
                &a,
                lat,
                lon,
                opt.near,
                opt.near_km,
                opt.k_notable,
                &need,
            )?;
            if let Some(t) = naming.and_then(|n| n.towns.as_ref()) {
                let mut skip = vec![false; lat.len()];
                for (_, b) in &work {
                    for &p in &b.pts {
                        skip[p] = true;
                    }
                }
                towns = Some(t.answer(
                    cat,
                    &self.admin,
                    cities,
                    &self.tables,
                    &a,
                    &found,
                    lat,
                    lon,
                    &skip,
                )?);
            }
            if let (Some(n), false) = (naming, work.is_empty()) {
                let base = naming::Base {
                    cat,
                    tables: &self.tables,
                    admin: &self.admin,
                    order,
                    lat,
                    lon,
                    a: &mut a,
                };
                let mut x = naming::Ctx {
                    base,
                    cities,
                    c: &mut found,
                };
                named = Some(n.names(&mut x, &work)?);
            }
            c = Some(found);
        }
        Ok(Core {
            admin: a,
            zones,
            cities: c,
            towns,
            named,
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
