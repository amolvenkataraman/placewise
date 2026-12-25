//! What the Results read of their Places: the name, point and box a layer row's Place has, as the
//! Python layers' makers build it (placewise.engine._layers and the naming makers), and a park's
//! tier and designation. Python makes the Places themselves from the same (layer, row, make).

use std::collections::BTreeMap;
use std::sync::{Arc, Mutex};

use placewise_pack::{Container, Error, Kind};

use crate::catalog::{Catalog, LayerId, Strs};
use crate::consts::{IND_PINCODE_NAME, IND_PINCODES, is_ind_pack};
use crate::naming::{Make, Tables, rules};
use crate::viewtables::ViewTables;

/// A Place to make: a layer row, made as `make` says.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub struct PlaceRef {
    pub layer: LayerId,
    pub row: usize,
    pub make: Make,
}

impl PlaceRef {
    /// The layer's own Place of a row.
    pub fn own(layer: LayerId, row: usize) -> Self {
        Self {
            layer,
            row,
            make: Make::Own,
        }
    }

    /// The row's Place, or None for -1.
    pub fn of(layer: Option<LayerId>, row: i64) -> Option<Self> {
        Some(Self::own(layer?, usize::try_from(row).ok()?))
    }
}

/// A Place seen from a point: with the admin-1 or country row whose region's languages name it
/// first ([`super::Point::at`]; None: in its own languages).
pub type Seen = (PlaceRef, Option<(LayerId, usize)>);

/// Regions' areas, computed once per row (placewise.engine.naming._common.region_area).
pub type Areas = Mutex<BTreeMap<(LayerId, usize), f64>>;

/// The facts of a batch's Places, each column read once.
pub struct Facts<'e, C> {
    cat: &'e Catalog<C>,
    tables: &'e Tables,
    pub(super) views: Option<&'e ViewTables>,
    countries: Option<LayerId>,
    country_names: &'e [String],
    pub(super) makers: Option<&'e super::makers::Makers>,
    areas: &'e Areas,
    strs: BTreeMap<(LayerId, &'static str), Option<Arc<Strs>>>,
    /// each Place's name, per point it is seen from (`at`)
    names: BTreeMap<(PlaceRef, Option<(LayerId, usize)>), Arc<str>>,
    /// the names tables and how to read them (None: stored names only)
    resolve: Option<(&'e crate::names::Names, &'e crate::names::Prefs)>,
    /// the point whose Places are named: its admin-1 row, else its country row, whose region's
    /// languages come first for every Place (docs/naming.md, "A point's languages"); None: each
    /// Place in its own languages (search, tiles)
    at: Option<(LayerId, usize)>,
}

impl<'e, C: Container> Facts<'e, C> {
    /// `country_names`: the countries layer's Place names per row (Python's ISO short names);
    /// empty: the layer's own.
    pub fn new(
        cat: &'e Catalog<C>,
        tables: &'e Tables,
        countries: Option<LayerId>,
        country_names: &'e [String],
        areas: &'e Areas,
    ) -> Self {
        Self {
            cat,
            tables,
            views: None,
            countries,
            country_names,
            makers: None,
            areas,
            strs: BTreeMap::new(),
            names: BTreeMap::new(),
            resolve: None,
            at: None,
        }
    }

    /// Name Places from the names tables too, resolved with `prefs`.
    pub fn with_names(mut self, names: &'e crate::names::Names, prefs: &'e crate::names::Prefs) -> Self {
        self.resolve = names.any().then_some((names, prefs));
        self
    }

    /// The worldview tables a [`Make::Unit`] or [`Make::Named`] Place reads its name from.
    pub fn with_views(mut self, views: Option<&'e ViewTables>) -> Self {
        self.views = views;
        self
    }

    /// The layers' Place makers ([`Facts::place`] needs them).
    pub fn with_makers(mut self, makers: &'e super::makers::Makers) -> Self {
        self.makers = Some(makers);
        self
    }

    /// Name the Places that follow as seen from `at` ([`super::Point::at`]; None: each in its
    /// own languages).
    pub fn set_at(&mut self, at: Option<(LayerId, usize)>) {
        self.at = at;
    }

    /// The point the Places are named for ([`Facts::set_at`]).
    pub fn at(&self) -> Option<(LayerId, usize)> {
        self.at
    }

    pub fn cat(&self) -> &'e Catalog<C> {
        self.cat
    }

    /// A string column ("" for every row when the layer lacks it).
    pub(super) fn column(&mut self, layer: LayerId, field: &'static str) -> Result<Arc<Strs>, Error> {
        if let Some(Some(s)) = self.strs.get(&(layer, field)) {
            return Ok(s.clone());
        }
        let s = self.cat.strs_or_empty(layer, field)?;
        self.strs.insert((layer, field), Some(s.clone()));
        Ok(s)
    }

    /// A country's English name ([`Self::stored_name`]: the ISO short name), whatever the point's
    /// languages; None for another layer's Place.
    pub fn country_en(&mut self, p: PlaceRef) -> Result<Option<Arc<str>>, Error> {
        if Some(p.layer) != self.countries {
            return Ok(None);
        }
        self.stored_name(PlaceRef::own(p.layer, p.row)).map(Some)
    }

    /// The Place's name.
    pub fn name(&mut self, p: PlaceRef) -> Result<Arc<str>, Error> {
        if let Some(n) = self.names.get(&(p, self.at)) {
            return Ok(n.clone());
        }
        let name: Arc<str> = match p.make {
            Make::Borough => {
                let id = self.column(p.layer, "id")?;
                let id = id.get(p.row);
                let tail = id.rsplit_once(':').map_or(id, |(_, t)| t);
                self.tables
                    .nyc_boroughs
                    .get(tail)
                    .map_or("", String::as_str)
                    .into()
            }
            Make::OfficeArea => {
                let office = self.column(p.layer, "name")?;
                rules::office_area_name(self.tables, office.get(p.row)).into()
            }
            Make::Unit(k) => match self.unit_names(k)?.and_then(|n| n.name) {
                Some(n) => n.into(),
                None => self
                    .views
                    .and_then(|v| v.units.get(k as usize))
                    .map_or("", |u| u.name.as_str())
                    .into(),
            },
            Make::Named(k) => match self.view_names(p, k)? {
                // no display name in a language asked for, nor in the place's own: the English one
                Some(n) => n.name.or(n.name_en).unwrap_or_default().into(),
                None => self.name(PlaceRef::own(p.layer, p.row))?,
            },
            Make::Own | Make::Sublocality | Make::Locality | Make::Admin2 => {
                if let Some(n) = self.resolved(p)? {
                    n.into()
                } else {
                    self.stored_name(PlaceRef::own(p.layer, p.row))?
                }
            }
        };
        self.names.insert((p, self.at), name.clone());
        Ok(name)
    }

    /// The name a row's Place has before the names tables: the countries' ISO short names (or
    /// the names the caller gave), a PIN area's code, else the row's name, else its id.
    pub(super) fn stored_name(&mut self, p: PlaceRef) -> Result<Arc<str>, Error> {
        if Some(p.layer) == self.countries {
            if p.row < self.country_names.len() {
                return Ok(self.country_names[p.row].as_str().into());
            }
            let stored = self.layer_name(p.layer, p.row)?;
            let iso2 = self.column(p.layer, "iso2")?;
            return Ok(match super::makers::iso_country_name(&stored, iso2.get(p.row)) {
                Some(iso) => iso.into(),
                None => stored.into(),
            });
        }
        Ok(self.layer_name(p.layer, p.row)?.into())
    }

    /// The row's own name field (a PIN area's code), else its id.
    pub(super) fn layer_name(&mut self, layer: LayerId, row: usize) -> Result<String, Error> {
        let field = if self.cat.name(layer) == IND_PINCODES && is_ind_pack(self.cat, self.cat.pack_of(layer))
        {
            IND_PINCODE_NAME
        } else {
            "name"
        };
        let named = self.column(layer, field)?;
        Ok(match named.get(row) {
            "" => self.column(layer, "id")?.get(row).to_string(),
            n => n.to_string(),
        })
    }

    /// A row's names from the names tables (None without tables for its layer, or without
    /// names to resolve).
    pub(super) fn place_names(&self, p: PlaceRef) -> Result<Option<crate::names::PlaceNames>, Error> {
        match self.resolve {
            Some((names, prefs)) => names.place(self.cat, p.layer, p.row, prefs, self.at),
            None => Ok(None),
        }
    }

    /// A worldview's name in other languages (`over`, (tag, text)) resolved for the query's
    /// languages, `local` those of `anchor`'s region ([`crate::names::Names::resolve_over`]);
    /// None without names tables or when no listed language has one.
    pub(super) fn over_name(
        &self,
        anchor: Option<(LayerId, usize)>,
        over: &[(&str, &str)],
    ) -> Result<Option<String>, Error> {
        match self.resolve {
            Some((names, prefs)) => names.resolve_over(self.cat, anchor, prefs, over),
            None => Ok(None),
        }
    }

    /// The names of a Place the worldview tables name (entry `k`), resolved with the query's
    /// languages. None without the tables.
    ///
    /// - A country a view names (China under TW), and a water body under its default name (Sea of
    ///   Japan (East Sea)): the entry's names, then the names tables' in every other language
    ///   (日本海, 동해).
    /// - A water body a view names itself (Gulf of America under US): the entry's names alone, else
    ///   its English one. A table's name in another language would be another view's (the Spanish
    ///   "golfo de México").
    pub(super) fn view_names(&self, p: PlaceRef, k: u32) -> Result<Option<crate::names::PlaceNames>, Error> {
        let Some(v) = self.views else {
            return Ok(None);
        };
        let Some(entry) = v.names.get(k as usize) else {
            return Ok(None);
        };
        let over = v.names_in_languages(k as usize);
        let en = || {
            over.iter()
                .find(|(t, _)| *t == crate::viewtables::EN)
                .map(|(_, s)| s.to_string())
        };
        let with_tables = Some(p.layer) == self.countries || Some(entry.view) == v.de_facto();
        if let Some((names, prefs)) = self.resolve.filter(|_| with_tables) {
            return names
                .place_over(self.cat, p.layer, p.row, prefs, &over, self.at)
                .map(Some);
        }
        let name = self.over_name(self.at.or(Some((p.layer, p.row))), &over)?;
        Ok(Some(crate::names::PlaceNames {
            name: name.or_else(en),
            name_en: en(),
            names: crate::names::over_names(&over),
        }))
    }

    /// A view-only admin-1 unit named as a country (Taiwan, Hong Kong and Macao under CN): that
    /// country's names in every language, resolved with the query's languages. None for a unit
    /// no country is named as (Fujian on Kinmen keeps the view's English name) and without names
    /// tables.
    pub(super) fn unit_names(&mut self, k: u16) -> Result<Option<crate::names::PlaceNames>, Error> {
        let (Some(u), Some(countries)) = (self.views.and_then(|v| v.units.get(k as usize)), self.countries)
        else {
            return Ok(None);
        };
        if self.resolve.is_none() {
            return Ok(None);
        }
        for row in 0..self.cat.count(countries) {
            let r = PlaceRef::own(countries, row);
            if *self.stored_name(r)? == *u.name {
                return self.place_names(r);
            }
        }
        Ok(None)
    }

    /// The Place's name from the names tables, None when they don't answer.
    fn resolved(&self, p: PlaceRef) -> Result<Option<String>, Error> {
        match self.resolve {
            Some((names, prefs)) => names.name(self.cat, p.layer, p.row, prefs, self.at),
            None => Ok(None),
        }
    }

    /// The Place's point: a point layer's, an area's internal point (`intpt_lat`, `intpt_lon`)
    /// where it has one; None for the places a name rule derives (boroughs, post office areas).
    pub fn point(&self, p: PlaceRef) -> Result<Option<(f64, f64)>, Error> {
        if matches!(p.make, Make::Borough | Make::OfficeArea) {
            return Ok(None);
        }
        match self.cat.kind(p.layer) {
            Kind::Point => {
                let c = self.cat.coords(p.layer)?;
                Ok(Some((c.lat[p.row], c.lon[p.row])))
            }
            Kind::Polygon => {
                let lat = self.cat.number(p.layer, "intpt_lat", p.row)?;
                let lon = self.cat.number(p.layer, "intpt_lon", p.row)?;
                Ok(lat.zip(lon))
            }
            _ => Ok(None),
        }
    }

    /// The Place's box (south, west, north, east): a polygon layer's row's.
    pub fn bbox(&self, p: PlaceRef) -> Result<Option<[f64; 4]>, Error> {
        match self.cat.kind(p.layer) {
            Kind::Polygon => Ok(Some(self.cat.bboxes(p.layer)?[p.row])),
            _ => Ok(None),
        }
    }

    /// A park's tier and designation ("National Forest"; None: none).
    pub fn park(&mut self, p: PlaceRef) -> Result<(Option<i64>, Option<Arc<str>>), Error> {
        let tier = self.cat.f64s(p.layer, "tier")?.map(|t| t[p.row] as i64);
        let d = self.column(p.layer, "designation")?;
        let d = d.get(p.row);
        Ok((tier, (!d.is_empty()).then(|| d.into())))
    }

    /// The label of a point on water `p` ([`super::label::on_water_label`]).
    pub fn on_water_label(
        &mut self,
        how: super::label::OnWater,
        p: PlaceRef,
    ) -> Result<super::label::Composed, Error> {
        let name_en = match p.make {
            Make::Named(k) => self.view_names(p, k)?,
            _ => self.place_names(p)?,
        }
        .and_then(|n| n.name_en);
        let (name, kind) = (self.name(p)?, self.water_type(p)?);
        Ok(super::label::on_water_label(
            how,
            &name,
            name_en.as_deref(),
            &kind,
        ))
    }

    /// A water body's `type` ("ocean", "lake"; "" unknown).
    pub fn water_type(&mut self, p: PlaceRef) -> Result<Arc<str>, Error> {
        Ok(self.column(p.layer, "type")?.get(p.row).into())
    }

    /// A region's area (km²): the layer's `area_km2` where it has one, else its outlines'.
    pub fn area(&self, layer: LayerId, row: usize) -> Result<f64, Error> {
        let key = (layer, row);
        if let Some(&a) = lock(self.areas).get(&key) {
            return Ok(a);
        }
        let area = match self.cat.number(layer, "area_km2", row)? {
            Some(a) => a,
            None => self
                .cat
                .polygons(layer)?
                .area_km2(row, placewise_pack::sphere::MEAN_RADIUS_KM),
        };
        lock(self.areas).insert(key, area);
        Ok(area)
    }
}

fn lock<T>(m: &Mutex<T>) -> std::sync::MutexGuard<'_, T> {
    m.lock().unwrap_or_else(std::sync::PoisonError::into_inner)
}
