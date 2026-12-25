//! Naming over the country packs: three names per point (placewise.engine.naming, docs/naming.md).
//!
//! `sublocality` (what a local adds), `locality` (the municipality, corrected for how people talk)
//! and `city` (what you'd tell someone far away), plus admin2, borough, postal and regions, by each
//! country's rules ([`usa`], [`can`], [`ind`]) wherever its pack is loaded. A pack's rules apply
//! only to points the world pack places in that country, on ground whose data agrees (disputed
//! areas keep the world answer). Elsewhere, the municipal unit a point is in ([`municipal`]), else
//! the world-towns outline ([`towns`]); and admin 2 and 3 from any pack's `admin2` and `admin3`
//! layers ([`admin2`]). Metro areas and curated regions of any other pack join the point's regions
//! ([`regions`]).
//!
//! The rules run in two steps around the GeoNames city score: [`Naming::boundaries`] (polygon
//! lookups, and the admin1 correction the score must see), then [`Naming::names`].
//!
//! The answer is layer rows: the binding turns them into Places as the Python makers build them.

pub mod admin2;
pub mod can;
pub mod common;
pub mod ind;
pub mod municipal;
pub mod points;
pub mod regions;
pub mod rules;
pub mod smaller;
pub mod towns;
pub mod units;
pub mod usa;

use std::collections::BTreeMap;

use placewise_pack::{Container, Error};

use crate::admin::Admin;
use crate::answer::{Admin as AdminAnswer, Cities as CitiesAnswer, Rule};
use crate::catalog::{Catalog, LayerId};
use crate::cities::Cities;
use crate::consts::{ADMIN2_LAYER, ADMIN3_LAYER};
use crate::timezones::{NamingPacks, Work};
use crate::worldview::Order;

/// The naming tables (placewise.constants.naming and .towns), handed in by the caller.
#[derive(Clone, Debug)]
pub struct Tables {
    pub shore_km: f64,
    pub sublocality_km: f64,
    pub sublocality_scored_km: f64,
    pub rural_place_km: f64,
    pub postal_city_km: f64,
    pub metro_city_km: f64,
    pub cgndb_locality_km: f64,
    pub ind_neighbourhood_km: f64,
    pub cgndb_candidates: usize,
    pub ind_neighbourhood_candidates: usize,
    /// (scale at least, km), largest scale first
    pub cgndb_sublocality_km: Vec<(f64, f64)>,
    pub city_keep_population: f64,
    pub city_roll_up_ratio: f64,
    pub cdp_keep_population: f64,
    pub sublocality_excluded: Vec<String>,
    pub city_excluded: Vec<String>,
    pub csd_unorganized: Vec<String>,
    pub csd_rural: Vec<String>,
    pub office_suffixes: Vec<String>,
    pub cgndb_locality_terms: Vec<String>,
    pub cgndb_sublocality_terms: Vec<String>,
    /// county FIPS code -> borough name
    pub nyc_boroughs: BTreeMap<String, String>,
    /// Indian state code (after "IN-") -> its two-letter upper-case aliases (replaced ISO codes)
    pub ind_aliases: BTreeMap<String, Vec<String>>,
    pub towns_pack: String,
    pub towns_layer: String,
    pub towns_left_out: Vec<String>,
}

fn strings(items: &[&str]) -> Vec<String> {
    items.iter().map(|s| s.to_string()).collect()
}

impl Default for Tables {
    /// The tables as placewise.constants has them (tests/engine/test_engine_constants.py).
    fn default() -> Self {
        Self {
            shore_km: 1.0,
            sublocality_km: 2.0,
            sublocality_scored_km: 6.0,
            rural_place_km: 8.0,
            postal_city_km: 20.0,
            metro_city_km: 25.0,
            cgndb_locality_km: 4.0,
            ind_neighbourhood_km: 1.5,
            cgndb_candidates: 8,
            ind_neighbourhood_candidates: 8,
            cgndb_sublocality_km: vec![(700_000.0, 4.0), (250_000.0, 2.5), (0.0, 1.5)],
            city_keep_population: 100_000.0,
            city_roll_up_ratio: 10.0,
            cdp_keep_population: 5_000.0,
            sublocality_excluded: strings(&["PPLCH", "PPLH", "PPLQ", "PPLW"]),
            city_excluded: strings(&crate::consts::CITY_EXCLUDED_FEATURE_CODES),
            csd_unorganized: strings(&["ID", "NO", "RDA", "SA", "SC", "SNO"]),
            csd_rural: strings(&["CT", "CU", "LGD", "MD", "P", "PE", "RM", "TP"]),
            office_suffixes: strings(&[
                "SO",
                "BO",
                "HO",
                "PO",
                "GPO",
                "HPO",
                "MDG",
                "MDO",
                "DSO",
                "NDSO",
                "NDBO",
                "NDTSO",
                "ND TSO",
                "EBO",
                "S O",
                "B O",
                "H O",
                "Sub Post Office",
                "Branch Post Office",
                "Head Post Office",
                "Post Office",
            ]),
            cgndb_locality_terms: strings(&[
                "Amerindian Settlement",
                "Charter Community",
                "City",
                "Community",
                "Compact Rural Community",
                "Cree Village",
                "Dispersed Rural Community",
                "First Nation Village",
                "Forest Village",
                "Hamlet",
                "Local Urban District",
                "Metis Settlement",
                "Naskapi Village",
                "Northern Community",
                "Northern Hamlet",
                "Northern Settlement",
                "Northern Village",
                "Organized Hamlet",
                "Police Village",
                "Recreational Community",
                "Resort",
                "Resort Area",
                "Resort Village",
                "Rural Community",
                "Rural Village",
                "Settlement",
                "Suburban Community",
                "Summer Village",
                "Town",
                "Townsite",
                "Village",
            ]),
            cgndb_sublocality_terms: strings(&[
                "Administrative Sector",
                "Borough",
                "Community",
                "Compact Rural Community",
                "Hamlet",
                "Neighbourhood",
                "Residential Area",
                "Subdivision",
                "Suburban Community",
                "Town",
                "Urban Community",
                "Village",
            ]),
            nyc_boroughs: [
                ("36005", "Bronx"),
                ("36047", "Brooklyn"),
                ("36061", "Manhattan"),
                ("36081", "Queens"),
                ("36085", "Staten Island"),
            ]
            .iter()
            .map(|&(k, v)| (k.to_string(), v.to_string()))
            .collect(),
            // India's state codes the packs also write another way (constants.countries.ind;
            // Python's naming tables keep the ones with aliases): what the wasm engine, which has
            // no Python, needs to match ind/states to world admin1
            ind_aliases: [
                ("CG", &["CT"][..]),
                ("DH", &["DN", "DD"][..]),
                ("OD", &["OR"][..]),
                ("TS", &["TG"][..]),
                ("UK", &["UT"][..]),
            ]
            .into_iter()
            .map(|(k, v)| (k.to_string(), strings(v)))
            .collect(),
            towns_pack: "world-towns".into(),
            towns_layer: "towns".into(),
            towns_left_out: strings(&["CA", "IN", "US"]),
        }
    }
}

/// Field indexes of [`Named::fields`].
pub const SUBLOCALITY: usize = 0;
pub const LOCALITY: usize = 1;
pub const CITY: usize = 2;
pub const BOROUGH: usize = 3;
pub const ADMIN2: usize = 4;
pub const POSTAL: usize = 5;
pub const ADMIN3: usize = 6;
pub const FIELDS: [&str; 7] = [
    "sublocality",
    "locality",
    "city",
    "borough",
    "admin2",
    "postal",
    "admin3",
];

/// How the Place of a pick is made from its layer row.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub enum Make {
    /// the layer's own Place
    Own,
    /// the row's Place as a sublocality (a census place, a GeoNames place)
    Sublocality,
    /// the row's Place as a locality (an administrative unit that is a municipality)
    Locality,
    /// a New York City county as its borough (named by Tables::nyc_boroughs)
    Borough,
    /// a PIN area's post office as the neighbourhood it names
    OfficeArea,
    /// an admin-1 row as the admin-2 a view demotes it to (Hong Kong's districts under CN)
    Admin2,
    /// the view-only admin-1 unit k of the worldview tables (Hong Kong under CN), on the row of
    /// the feature whose entries name it (its point and box)
    Unit(u16),
    /// the row's Place with the name of entry k of the worldview tables' names (the Gulf of
    /// America under US, the Sea of Japan (East Sea) by default)
    Named(u32),
}

impl Make {
    /// The Make a [`Make::code`] names; None for an unknown one.
    pub fn parse(code: &str) -> Option<Self> {
        Some(match code {
            "" => Make::Own,
            "sublocality" => Make::Sublocality,
            "locality" => Make::Locality,
            "borough" => Make::Borough,
            "office" => Make::OfficeArea,
            "admin2" => Make::Admin2,
            _ => {
                if let Some(k) = code.strip_prefix("unit:") {
                    Make::Unit(k.parse().ok()?)
                } else {
                    Make::Named(code.strip_prefix("name:")?.parse().ok()?)
                }
            }
        })
    }

    /// How Python and JavaScript are told: "" (the layer's own), "sublocality", "locality",
    /// "borough", "office", "admin2", "unit:<k>", "name:<k>".
    pub fn code(self) -> std::borrow::Cow<'static, str> {
        use std::borrow::Cow;
        match self {
            Make::Own => Cow::Borrowed(""),
            Make::Sublocality => Cow::Borrowed("sublocality"),
            Make::Locality => Cow::Borrowed("locality"),
            Make::Borough => Cow::Borrowed("borough"),
            Make::OfficeArea => Cow::Borrowed("office"),
            Make::Admin2 => Cow::Borrowed("admin2"),
            Make::Unit(k) => Cow::Owned(format!("unit:{k}")),
            Make::Named(k) => Cow::Owned(format!("name:{k}")),
        }
    }
}

/// A field's place: a layer row, how its Place is made, and the rule (its source "key:rule").
#[derive(Clone, Debug, PartialEq)]
pub struct Pick {
    pub layer: LayerId,
    pub row: usize,
    pub make: Make,
    pub rule: Rule,
}

/// The naming rules' answer for a batch.
#[derive(Clone, Debug)]
pub struct Named {
    /// per field (FIELDS), per point
    pub fields: [Vec<Option<Pick>>; 7],
    /// points a country pack's rules answered
    pub answered: Vec<bool>,
    /// the municipal unit that named the locality and city, where one did
    pub town: Vec<Option<municipal::Town>>,
    /// points in a unit that has towns of its own inside: the city score decided whether one of
    /// them answers; empty: no such point
    pub own_towns: Vec<bool>,
    /// points whose names the ZIP Code area they lie in had a say in
    pub by_zip: Vec<bool>,
    /// the source of the admin1 a rule corrected
    pub admin1: Vec<Option<(LayerId, Rule)>>,
    /// every region containing the point (curated, then statistical, then any other pack's), unsorted
    pub regions: Vec<Vec<(LayerId, usize, Rule)>>,
    /// how far the point is from a city it was given outside it
    pub city_km: Vec<Option<f64>>,
}

impl Named {
    pub fn new(n: usize) -> Self {
        Self {
            fields: std::array::from_fn(|_| vec![None; n]),
            answered: vec![false; n],
            town: vec![None; n],
            own_towns: Vec::new(),
            by_zip: vec![false; n],
            admin1: vec![None; n],
            regions: vec![Vec::new(); n],
            city_km: vec![None; n],
        }
    }

    /// Whether point i's locality or city is the GeoNames city score's, or would have been had it
    /// found one (so the score was read).
    pub fn scored(&self, i: usize) -> bool {
        [LOCALITY, CITY]
            .iter()
            .any(|&f| self.fields[f][i].as_ref().is_none_or(|p| p.rule == Rule::Score))
    }

    /// Every region containing each point: the curated layer's (which may overlap), then the
    /// statistical areas (a row per point).
    pub fn set_regions<C: Container>(
        &mut self,
        cat: &Catalog<C>,
        pts: &[usize],
        lat: &[f64],
        lon: &[f64],
        curated: Option<LayerId>,
        statistical: &[(LayerId, Vec<i64>)],
    ) -> Result<(), Error> {
        if let Some(key) = curated {
            let (point, feature) = cat.polygons(key)?.query_every(lat, lon);
            for (q, f) in point.into_iter().zip(feature) {
                self.regions[pts[q as usize]].push((key, f as usize, Rule::Polygon));
            }
        }
        for (key, rows) in statistical {
            for (j, &r) in rows.iter().enumerate() {
                if r >= 0 {
                    self.regions[pts[j]].push((*key, r as usize, Rule::Polygon));
                }
            }
        }
        Ok(())
    }
}

/// What the rules read and the admin answer they correct.
pub struct Base<'a, C> {
    pub cat: &'a Catalog<C>,
    pub tables: &'a Tables,
    pub admin: &'a Admin,
    pub order: &'a Order,
    pub lat: &'a [f64],
    pub lon: &'a [f64],
    pub a: &'a mut AdminAnswer,
}

impl<C: Container> Base<'_, C> {
    /// Set the admin1 of points `pts` where `rows` gives one; which did.
    pub fn fix_admin1(&mut self, pts: &[usize], rows: impl Iterator<Item = i64>) -> Vec<bool> {
        pts.iter()
            .zip(rows)
            .map(|(&p, r)| {
                if r >= 0 {
                    self.a.aidx[p] = r;
                }
                r >= 0
            })
            .collect()
    }

    /// The name of a pick's Place.
    pub fn pick_name(&self, p: &Pick) -> Result<String, Error> {
        match p.make {
            Make::Borough => {
                let id = self.cat.strs_or_empty(p.layer, "id")?;
                let id = id.get(p.row);
                let tail = id.rsplit_once(':').map_or(id, |(_, t)| t);
                Ok(self.tables.nyc_boroughs.get(tail).cloned().unwrap_or_default())
            }
            Make::OfficeArea => {
                let office = self.cat.strs_or_empty(p.layer, "name")?;
                Ok(rules::office_area_name(self.tables, office.get(p.row)))
            }
            _ => common::place_name(self.cat, p.layer, p.row),
        }
    }

    /// `rows` with -1 where the feature is flagged `field` (ground only `view` gives that
    /// country, such as `india_view_only`) and the point's country wasn't decided by `view`.
    pub fn view_only(
        &self,
        key: LayerId,
        pts: &[usize],
        rows: &mut [i64],
        field: &str,
        view: &str,
    ) -> Result<(), Error> {
        let Some(flags) = crate::borders::truthy(self.cat, key, field)? else {
            return Ok(());
        };
        for (j, &p) in pts.iter().enumerate() {
            let r = rows[j];
            if r >= 0 && flags[r as usize] && self.order.label(self.a.applied[p]) != view {
                rows[j] = -1;
            }
        }
        Ok(())
    }
}

/// [`Base`] with the GeoNames cities and their answer, for `names`.
pub struct Ctx<'a, C> {
    pub base: Base<'a, C>,
    pub cities: &'a Cities,
    pub c: &'a mut CitiesAnswer,
    /// the municipal unit each point is in, for the rules that have no better answer (India's);
    /// empty: none
    pub towns: &'a [Option<municipal::Town>],
}

impl<'a, C> std::ops::Deref for Ctx<'a, C> {
    type Target = Base<'a, C>;
    fn deref(&self) -> &Self::Target {
        &self.base
    }
}

impl<C> std::ops::DerefMut for Ctx<'_, C> {
    fn deref_mut(&mut self) -> &mut Self::Target {
        &mut self.base
    }
}

/// A rule's points and the finest unit each lies in (feature or -1, and how it was found).
#[derive(Clone, Debug)]
pub struct Boundaries {
    pub pts: Vec<usize>,
    pub rows: Vec<i64>,
    pub rules: Vec<Rule>,
    pub fixed: Vec<bool>,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Which {
    Usa,
    Can,
    Ind,
}

impl Which {
    pub fn country(self) -> &'static str {
        match self {
            Which::Usa => "US",
            Which::Can => "CA",
            Which::Ind => "IN",
        }
    }
}

pub struct Naming {
    pub usa: Option<usa::Usa>,
    pub can: Option<can::Can>,
    pub ind: Option<ind::Ind>,
    pub towns: Option<towns::Towns>,
    /// the municipal units of any pack
    pub municipal: Option<municipal::Municipal>,
    /// the `admin2` layers of any pack (#25, #24)
    pub admin2: Option<admin2::Admin2>,
    /// the `admin3` layers of any pack (the share-alike packs')
    pub admin3: Option<admin2::Admin2>,
    /// the metro areas and curated regions of any other pack
    pub regions: Option<regions::Regions>,
}

impl Naming {
    pub fn new<C: Container>(
        cat: &Catalog<C>,
        admin: &Admin,
        cities: Option<&Cities>,
        t: &Tables,
    ) -> Result<Self, Error> {
        let packs = NamingPacks::new(cat);
        Ok(Self {
            usa: packs.usa.and_then(|p| usa::Usa::new(cat, p)),
            can: packs.can.and_then(|p| can::Can::new(cat, p)),
            ind: packs.ind.and_then(|p| ind::Ind::new(cat, p)),
            towns: match cities {
                Some(c) => towns::Towns::new(cat, admin, c, t)?,
                None => None,
            },
            municipal: match cities {
                Some(c) => municipal::Municipal::new(cat, c)?,
                None => None,
            },
            admin2: admin2::Admin2::new(cat, ADMIN2_LAYER, ADMIN2)?,
            admin3: admin2::Admin2::new(cat, ADMIN3_LAYER, ADMIN3)?,
            regions: regions::Regions::new(cat)?,
        })
    }

    pub fn any(&self) -> bool {
        self.usa.is_some() || self.can.is_some() || self.ind.is_some()
    }

    /// Per country with a pack: its points and units. Corrects the admin1 in place.
    pub fn boundaries<C: Container>(&self, x: &mut Base<'_, C>) -> Result<Vec<(Which, Boundaries)>, Error> {
        let mut work = Vec::new();
        for which in [Which::Usa, Which::Can, Which::Ind] {
            let present = match which {
                Which::Usa => self.usa.is_some(),
                Which::Can => self.can.is_some(),
                Which::Ind => self.ind.is_some(),
            };
            if !present {
                continue;
            }
            let pts: Vec<usize> = (0..x.lat.len())
                .filter(|&i| x.admin.undisputed(x.a, i) && x.admin.iso2_of_view(x.a, i) == which.country())
                .collect();
            if pts.is_empty() {
                continue;
            }
            let b = match which {
                Which::Usa => self.usa.as_ref().map(|r| r.boundaries(x, pts)),
                Which::Can => self.can.as_ref().map(|r| r.boundaries(x, pts)),
                Which::Ind => self.ind.as_ref().map(|r| r.boundaries(x, pts)),
            };
            if let Some(b) = b {
                work.push((which, b?));
            }
        }
        Ok(work)
    }

    /// The time zones' view of `boundaries`: per rule with zones, the unit each point is inside.
    pub fn tz_work(work: &[(Which, Boundaries)]) -> Vec<Work> {
        work.iter()
            .filter(|(w, _)| *w != Which::Ind)
            .map(|(w, b)| Work {
                country: w.country(),
                pts: b.pts.clone(),
                rows: b
                    .rows
                    .iter()
                    .zip(&b.rules)
                    .map(|(&r, &u)| if u == Rule::Polygon { r } else { -1 })
                    .collect(),
            })
            .collect()
    }

    pub fn names<C: Container>(
        &self,
        x: &mut Ctx<'_, C>,
        work: &[(Which, Boundaries)],
    ) -> Result<Named, Error> {
        let mut out = Named::new(x.lat.len());
        for (which, b) in work {
            for &p in &b.pts {
                out.answered[p] = true;
            }
            match which {
                Which::Usa => self.usa.as_ref().map(|r| r.names(x, b, &mut out)),
                Which::Can => self.can.as_ref().map(|r| r.names(x, b, &mut out)),
                Which::Ind => self.ind.as_ref().map(|r| r.names(x, b, &mut out)),
            }
            .transpose()?;
        }
        Ok(out)
    }
}
