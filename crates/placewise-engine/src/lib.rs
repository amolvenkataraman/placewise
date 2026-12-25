//! placewise reverse geocoding, point to place: the Rust port of `placewise.engine` (#6).
//!
//! An [`Engine`] reads a set of packs only through `placewise-pack`, and does its maths only
//! through `libm` and the pack crate's sphere, so every platform gives the same answer
//! (`docs/code-structure.md`, "Rust crates"). It needs no threads, filesystem or network.
//!
//! The rules run in `placewise.engine.geocoder`'s order: country and admin1 with the worldview
//! ([`admin`], [`worldview`]), corrected by the country packs' units ([`borders`], [`states`]); the
//! far-offshore reference country; time zones from the units' zones ([`timezones`]); the GeoNames
//! city score, the nearest-city time zone and the notable cities ([`cities`]); the country packs'
//! names, the municipal units and the world-towns outlines ([`naming`]), which [`Engine::lookup`]
//! runs in that order; then what is at or near each point: postcode areas ([`postal_areas`]) and
//! world postcodes ([`postal`]), the airport ([`airports`]),
//! parks ([`parks`]), water ([`water`]) and notable places ([`notable`]); [`Engine::results`] runs
//! them all and makes each point's fields, label, sources and matches ([`results`]).

#![forbid(unsafe_code)]
// the rules pass many per-point columns around; naming each tuple would not make them clearer
#![allow(clippy::type_complexity, clippy::too_many_arguments)]

pub use placewise_pack as pack;

pub mod admin;
pub mod airports;
pub mod answer;
pub mod area;
pub mod borders;
pub mod casefold;
pub mod catalog;
pub mod cities;
pub mod consts;
pub mod index;
pub mod islands;
pub mod margins;
pub mod names;
pub mod naming;
pub mod notable;
pub mod overrides;
pub mod park_names;
pub mod parks;
pub mod postal;
pub mod postal_areas;
pub mod reference;
pub mod results;
pub mod states;
pub mod text;
pub mod timezones;
pub mod viewtables;
pub mod water;
pub mod worldview;

use std::sync::{Arc, OnceLock};

use placewise_pack::probe::stage;
use placewise_pack::{Container, Error, Pack};

use crate::area::stage as st;

use crate::catalog::Catalog;
use crate::viewtables::ViewTables;

/// Reverse geocoding over a set of packs, in the order given (for each world layer, the first
/// pack that has it).
pub struct Engine<C> {
    pub catalog: Catalog<C>,
    pub admin: admin::Admin,
    pub borders: borders::Borders,
    pub naming_packs: timezones::NamingPacks,
    pub timezones: timezones::Timezones,
    cities: cities::Lazy,
    postal: OnceLock<Option<postal::Postal>>,
    postal_areas: OnceLock<Option<postal_areas::PostalAreas>>,
    airports: OnceLock<Option<airports::Airports>>,
    parks: OnceLock<Option<parks::Parks>>,
    water: OnceLock<Option<water::Water>>,
    notable: OnceLock<Option<notable::Notable>>,
    islands: OnceLock<Option<islands::Islands>>,
    pub tables: naming::Tables,
    naming: OnceLock<naming::Naming>,
    /// the countries layer's Place names per row, as Python's maker gives them (ISO short
    /// names); empty: the layer's own ([`results`])
    pub country_names: Vec<String>,
    areas: results::places::Areas,
    makers: OnceLock<results::makers::Makers>,
    /// the packs' names tables (#14)
    pub names: names::Names,
}

/// The value in `cell`, made by `make` on first use.
fn lazy<T>(
    cell: &OnceLock<Option<T>>,
    make: impl FnOnce() -> Result<Option<T>, Error>,
) -> Result<Option<&T>, Error> {
    if let Some(v) = cell.get() {
        return Ok(v.as_ref());
    }
    let made = make()?;
    Ok(cell.get_or_init(|| made).as_ref())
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

/// `packs` with the world pack first, the others in the order given: countries, admin-1 units,
/// cities and water come from the first pack that has the layer, and a country pack's `cities`
/// or `admin1` is not the world's. The pack called "world", else the first with countries
/// (world-admin); packs with neither stay as they are.
pub fn world_first<C: Container>(mut packs: Vec<Arc<Pack<C>>>) -> Vec<Arc<Pack<C>>> {
    let world = packs.iter().position(|p| p.manifest().name == WORLD).or_else(|| {
        packs
            .iter()
            .position(|p| p.manifest().layers.iter().any(|l| l == consts::COUNTRIES))
    });
    if let Some(i) = world {
        packs[..=i].rotate_right(1);
    }
    packs
}

/// The name of the world pack.
const WORLD: &str = "world";

impl<C: Container> Engine<C> {
    /// An engine over `packs`, answering worldviews from the packs' worldview tables, or from the
    /// built-in ones when no pack carries any ([`viewtables`]).
    pub fn new(packs: Vec<Arc<Pack<C>>>, tables: naming::Tables) -> Result<Self, Error> {
        let mut views = ViewTables::default();
        for p in &packs {
            views.add(p.container(), &p.manifest().raw)?;
        }
        views.finish();
        if views.is_empty() {
            views = ViewTables::builtin()?;
        }
        Self::with_views(packs, views, tables)
    }

    /// An engine over `packs` answering worldviews from `views`.
    pub fn with_views(
        packs: Vec<Arc<Pack<C>>>,
        views: ViewTables,
        tables: naming::Tables,
    ) -> Result<Self, Error> {
        let mut names = std::collections::BTreeSet::new();
        for p in &packs {
            let name = &p.manifest().name;
            if !names.insert(name) {
                return Err(Error::Format(format!(
                    "pack {name:?} is given twice: open each pack once"
                )));
            }
        }
        let catalog = Catalog::new(packs);
        let admin = admin::Admin::new(&catalog, views)?;
        let borders = borders::Borders::new(&catalog, &admin)?;
        let naming_packs = timezones::NamingPacks::new(&catalog);
        let timezones = timezones::Timezones::new(&catalog, &naming_packs)?;
        let names = names::Names::new(&catalog)?;
        Ok(Self {
            catalog,
            admin,
            borders,
            naming_packs,
            timezones,
            cities: cities::Lazy::new(),
            postal: OnceLock::new(),
            postal_areas: OnceLock::new(),
            airports: OnceLock::new(),
            parks: OnceLock::new(),
            water: OnceLock::new(),
            notable: OnceLock::new(),
            islands: OnceLock::new(),
            tables,
            naming: OnceLock::new(),
            country_names: Vec::new(),
            areas: results::places::Areas::default(),
            makers: OnceLock::new(),
            names,
        })
    }

    /// Every layer's Place maker, assigned on first use.
    pub fn makers(&self) -> Result<&results::makers::Makers, Error> {
        if let Some(m) = self.makers.get() {
            return Ok(m);
        }
        Ok(self.makers.get_or_init(|| results::makers::Makers::new(self)))
    }

    /// The facts of a batch's Places, named with `prefs` (None: the stored names only), ready
    /// to make Places ([`results::places::Facts::place`]).
    pub fn facts<'e>(
        &'e self,
        prefs: Option<&'e names::Prefs>,
    ) -> Result<results::places::Facts<'e, C>, Error> {
        let cat = &self.catalog;
        let facts = results::places::Facts::new(
            cat,
            &self.tables,
            cat.first(consts::COUNTRIES),
            &self.country_names,
            &self.areas,
        )
        .with_views(self.admin.worldviews.as_ref().map(|w| &w.tables))
        .with_makers(self.makers()?);
        Ok(match prefs {
            Some(p) => facts.with_names(&self.names, p),
            None => facts,
        })
    }

    /// The Places of layer rows made as `make` says, named with `prefs` (None: stored names),
    /// each seen from its point's admin-1 or country row (None: in its own languages).
    pub fn places(
        &self,
        refs: &[results::places::Seen],
        prefs: Option<&names::Prefs>,
    ) -> Result<Vec<results::place::Place>, Error> {
        let mut facts = self.facts(prefs)?;
        refs.iter()
            .map(|&(r, at)| {
                facts.set_at(at);
                facts.place(r)
            })
            .collect()
    }

    /// The countries layer's Place names per row (the ISO short names where Natural Earth's long
    /// form is a name of the same country), as the labels have them; empty without the layer.
    pub fn country_names(&self) -> Result<Vec<String>, Error> {
        let Some(id) = self.catalog.first(consts::COUNTRIES) else {
            return Ok(Vec::new());
        };
        let mut facts = self.facts(None)?;
        (0..self.catalog.count(id))
            .map(|r| Ok(facts.name(results::places::PlaceRef::own(id, r))?.to_string()))
            .collect()
    }

    /// A layer row's names resolved with `prefs` (docs/naming.md, "Names in local languages");
    /// None when its layer has no names table.
    pub fn place_names(
        &self,
        layer: catalog::LayerId,
        row: usize,
        prefs: &names::Prefs,
    ) -> Result<Option<names::PlaceNames>, Error> {
        self.names.place(&self.catalog, layer, row, prefs, None)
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
        // the sea's coast is measured once, with the territorial sea (water reads it)
        let coast = opt.everything && self.water()?.is_some_and(water::Water::has_sea);
        stage(st::COUNTRY);
        let mut a = self.admin_answer_coast(order, lat, lon, coast)?;
        let naming = self.naming()?;
        stage(st::BOUNDS);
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
        stage(st::ZONES);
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
            stage(st::CITIES);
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
            // the points whose names a country pack's rules give, and the municipal unit each other
            // point is in (India's too: its rules have only the score where no city holds a point)
            let mut answered = vec![false; lat.len()];
            let mut own_rules = vec![false; lat.len()];
            for (which, b) in &work {
                for &p in &b.pts {
                    answered[p] = true;
                    own_rules[p] = *which != naming::Which::Ind;
                }
            }
            stage(st::MUNICIPAL);
            let units = naming.and_then(|n| n.municipal.as_ref());
            let mut municipal = match units {
                Some(m) => {
                    let shore = self.tables.shore_km;
                    m.answer(cat, &self.admin, order, &a, lat, lon, shore, &own_rules)?
                }
                None => Vec::new(),
            };
            stage(st::TOWNS);
            if let Some(t) = naming.and_then(|n| n.towns.as_ref()) {
                towns = Some(t.answer(
                    cat,
                    &self.admin,
                    cities,
                    &self.tables,
                    &a,
                    &found,
                    lat,
                    lon,
                    &answered,
                )?);
            }
            // where a unit holds the point: the place it answers without the unit
            let (mut without, mut own_towns) = (Vec::new(), Vec::new());
            if let Some(m) = units.filter(|_| municipal.iter().any(Option::is_some)) {
                without.clone_from(&found.city);
                if let Some(t) = &towns {
                    t.over(&mut without);
                }
                own_towns = m.leave_own_towns(&mut municipal, &without);
                if let Some(t) = &mut towns {
                    // an outline crosses town limits: a municipal unit always beats it
                    t.clear(|p| municipal[p].is_some());
                }
            }
            stage(st::NAMES);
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
                    towns: &municipal,
                };
                named = Some(n.names(&mut x, &work)?);
            }
            if own_towns.contains(&true) {
                let m = named.get_or_insert_with(|| naming::Named::new(lat.len()));
                m.own_towns = own_towns;
            }
            if let Some(units) = units.filter(|_| municipal.iter().any(Option::is_some)) {
                let m = named.get_or_insert_with(|| naming::Named::new(lat.len()));
                m.set_towns(&municipal);
                stage(st::MUNICIPAL);
                m.skip_near_towns(cat, cities, &mut found)?;
                stage(st::SUBLOCALITY);
                m.smaller_places(cat, cities, &self.tables, units, &found, &without, lat, lon)?;
            }
            // admin 2 and admin 3 from any pack's `admin2` and `admin3` layers
            stage(st::ADMIN2);
            for rule in naming
                .into_iter()
                .flat_map(|n| [n.admin2.as_ref(), n.admin3.as_ref()])
                .flatten()
            {
                let m = named.get_or_insert_with(|| naming::Named::new(lat.len()));
                rule.answer(cat, &self.admin, order, &a, lat, lon, self.tables.shore_km, m)?;
            }
            stage(st::REGIONS);
            if let Some(rule) = naming.and_then(|n| n.regions.as_ref()) {
                let m = named.get_or_insert_with(|| naming::Named::new(lat.len()));
                rule.answer(cat, &self.admin, order, &a, lat, lon, m)?;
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

    /// The world-postal pack's postcodes (None when no pack has them), read on first use.
    pub fn postal(&self) -> Result<Option<&postal::Postal>, Error> {
        lazy(&self.postal, || postal::Postal::new(&self.catalog))
    }

    /// The packs' postcode areas (None when no pack has any), read on first use.
    pub fn postal_areas(&self) -> Result<Option<&postal_areas::PostalAreas>, Error> {
        if let Some(found) = self.postal_areas.get() {
            return Ok(found.as_ref());
        }
        let points = self.postal()?;
        lazy(&self.postal_areas, || {
            postal_areas::PostalAreas::new(&self.catalog, points)
        })
    }

    /// The airports' sizes and service (None when no pack has airports), read on first use.
    pub fn airports(&self) -> Result<Option<&airports::Airports>, Error> {
        lazy(&self.airports, || airports::Airports::new(&self.catalog))
    }

    /// The park packs' layers (None when no pack has any), read on first use.
    pub fn parks(&self) -> Result<Option<&parks::Parks>, Error> {
        lazy(&self.parks, || parks::Parks::new(&self.catalog))
    }

    /// The water layers (None when no pack has any), read on first use.
    pub fn water(&self) -> Result<Option<&water::Water>, Error> {
        lazy(&self.water, || water::Water::new(&self.catalog))
    }

    /// The notable places (None when no pack has them), read on first use.
    pub fn notable(&self) -> Result<Option<&notable::Notable>, Error> {
        lazy(&self.notable, || notable::Notable::new(&self.catalog))
    }

    /// Country, disputed area, worldview and admin1 of each point.
    pub fn admin_answer(
        &self,
        order: &worldview::Order,
        lat: &[f64],
        lon: &[f64],
    ) -> Result<answer::Admin, Error> {
        self.admin_answer_coast(order, lat, lon, false)
    }

    /// [`Engine::admin_answer`], with each point's nearest country border at any distance
    /// where it is outside every country polygon when `coast` ([`answer::Admin::coast`]).
    pub fn admin_answer_coast(
        &self,
        order: &worldview::Order,
        lat: &[f64],
        lon: &[f64],
        coast: bool,
    ) -> Result<answer::Admin, Error> {
        let mut a = self.admin.places_coast(&self.catalog, lat, lon, coast)?;
        self.borders
            .answer(&self.catalog, &self.admin, &mut a, lat, lon)?;
        if a.cmode.iter().any(|&m| m != answer::Rule::Polygon) {
            let made = lazy(&self.islands, || {
                islands::Islands::new(&self.catalog, &self.admin)
            })?;
            if let Some(islands) = made {
                islands.answer(&self.catalog, &self.admin, &mut a, lat, lon)?;
            }
        }
        self.admin
            .finish(&self.catalog, order, &mut a, lat, lon, self.tables.shore_km)?;
        Ok(a)
    }
}
