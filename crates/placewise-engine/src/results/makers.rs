//! How each layer's rows become Places: the makers of the Python package's layers
//! (`placewise.engine._layers`, `naming/`, `_nearby/`, `_admin`), assigned to the layers as the
//! Geocoder registered them, and [`Facts::place`], which makes a [`PlaceRef`]'s Place.

use std::collections::BTreeMap;

use placewise_pack::{Container, Error, Kind};

use super::place::{Name, Place, kind};
use super::places::{Facts, PlaceRef};
use crate::catalog::LayerId;
use crate::consts::*;
use crate::naming::Make;
use crate::{Engine, reference};

/// What a polygon layer's Place.type comes from.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum TypeOf {
    None,
    Fixed(&'static str),
    /// a column's value
    Field(&'static str),
    /// a column's value in lower case (a US county's LSAD)
    Lower(&'static str),
    /// StatCan's census division type (`constants.naming.CD_TYPES`)
    CdType,
    /// a CMA's kind (`constants.naming.CMA_TYPES`)
    CmaType,
}

/// A layer's Place maker.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Maker {
    Country,
    Admin1,
    City,
    Airport,
    /// `naming._common.area_maker`: the kind, the code columns, Place.type
    Area(&'static str, &'static [&'static str], TypeOf),
    /// `naming._common.region_maker`
    Region(TypeOf),
    /// a `metros` row: a region, official or modelled ("method" in its codes says "derived")
    Metro,
    /// `naming._points.point_maker`
    Points(&'static str),
    /// `naming.admin2.make`: an area whose rows may carry their own source
    Admin2,
    /// as Admin2, of kind admin1: the official states of a pack without rules of its own
    State,
    /// as Admin2, of kind admin3: the share-alike packs' `admin3` layers
    Admin3,
    /// as Admin2, of kind locality: `admin4` and `municipalities` layers, which only name towns
    Municipality,
    /// as Postal, for an outline: the postcode areas
    PostalArea,
    ParkOutline,
    ParkPoint,
    Water,
    Notable,
    Postal,
    /// a disputed area (the worldviews layer)
    DisputedArea,
}

/// The maker of every layer that has one.
#[derive(Clone, Debug, Default)]
pub struct Makers(pub BTreeMap<LayerId, Maker>);

const CURATED: TypeOf = TypeOf::Fixed("curated");
/// `constants.worldviews.SOURCE`
pub const WORLDVIEWS_SOURCE: &str = "placewise-worldviews";

impl Makers {
    /// The makers of an engine's layers, as `placewise.engine.Geocoder` registers them: the world
    /// roles (the first pack with each), then the country packs' layers, any pack's `admin2`,
    /// parks, water, notable places, world postcodes and the disputed areas, a later
    /// registration of a layer replacing an earlier one.
    pub fn new<C: Container>(e: &Engine<C>) -> Self {
        let cat = &e.catalog;
        let mut m = BTreeMap::new();
        for (role, maker) in [
            (COUNTRIES, Maker::Country),
            (ADMIN1, Maker::Admin1),
            (CITIES, Maker::City),
            (AIRPORTS, Maker::Airport),
        ] {
            if let Some(id) = cat.first(role) {
                m.insert(id, maker);
            }
        }
        let n = cat.packs().len();
        let add = |p: usize, name: &str, maker: Maker, m: &mut BTreeMap<LayerId, Maker>| {
            if let Some(id) = cat.in_pack(p, name) {
                m.insert(id, maker);
            }
        };
        if let Some(p) = (0..n).find(|&p| is_usa_pack(cat, p)) {
            add(
                p,
                USA_COUNTIES,
                Maker::Area(kind::ADMIN2, &["state"], TypeOf::Lower("lsad")),
                &mut m,
            );
            add(
                p,
                USA_PLACES,
                Maker::Area(kind::LOCALITY, &["state", "class"], TypeOf::None),
                &mut m,
            );
            let zips = if cat.has(p, USA_ZCTA) {
                Some(p)
            } else {
                (0..n).find(|&q| cat.has(q, USA_ZCTA))
            };
            if let Some(z) = zips {
                add(
                    z,
                    USA_ZCTA,
                    Maker::Area(kind::POSTAL_CODE, &[], TypeOf::None),
                    &mut m,
                );
            }
            add(p, REGIONS, Maker::Region(CURATED), &mut m);
            add(p, USA_CBSA, Maker::Region(TypeOf::Field("type")), &mut m);
            add(p, USA_CSA, Maker::Region(TypeOf::Fixed("combined")), &mut m);
        }
        if let Some(p) = (0..n).find(|&p| is_can_pack(cat, p)) {
            let csd = Maker::Area(kind::LOCALITY, &["csdtype", "province"], TypeOf::None);
            add(p, CAN_SUBDIVISIONS, csd, &mut m);
            let cd = Maker::Area(kind::ADMIN2, &["cdtype", "province"], TypeOf::CdType);
            add(p, CAN_DIVISIONS, cd, &mut m);
            add(
                p,
                CAN_FSA,
                Maker::Area(kind::POSTAL_CODE, &["province"], TypeOf::None),
                &mut m,
            );
            add(p, CAN_METROS, Maker::Region(TypeOf::CmaType), &mut m);
            add(p, REGIONS, Maker::Region(CURATED), &mut m);
            add(p, CAN_NAMED, Maker::Points(kind::LOCALITY), &mut m);
        }
        if let Some(p) = (0..n).find(|&p| is_ind_pack(cat, p)) {
            let pin = Maker::Area(kind::POSTAL_CODE, &["district", "state_code"], TypeOf::None);
            add(p, IND_PINCODES, pin, &mut m);
            add(
                p,
                IND_STATES,
                Maker::Area(kind::ADMIN1, &["iso", "lgd"], TypeOf::None),
                &mut m,
            );
            let district = Maker::Area(kind::ADMIN2, &["state_code", "lgd"], TypeOf::Fixed("district"));
            add(p, IND_DISTRICTS, district, &mut m);
            let city = Maker::Area(kind::LOCALITY, &["state_code", "lgd", "type"], TypeOf::None);
            add(p, IND_CITIES, city, &mut m);
            add(p, IND_NEIGHBOURHOODS, Maker::Points(kind::SUBLOCALITY), &mut m);
            add(p, REGIONS, Maker::Region(CURATED), &mut m);
        }
        for p in 0..n {
            // (the usa and ind packs' have no `country` column)
            if cat
                .in_pack(p, STATES_LAYER)
                .is_some_and(|id| cat.has_field(id, "country"))
            {
                add(p, STATES_LAYER, Maker::State, &mut m);
            }
            add(p, ADMIN2_LAYER, Maker::Admin2, &mut m);
            add(p, ADMIN3_LAYER, Maker::Admin3, &mut m);
            add(p, ADMIN4_LAYER, Maker::Municipality, &mut m);
            add(p, MUNICIPALITIES_LAYER, Maker::Municipality, &mut m);
            add(p, POSTAL_AREAS_LAYER, Maker::PostalArea, &mut m);
            add(p, METROS_LAYER, Maker::Metro, &mut m);
            add(p, REGIONS, Maker::Region(CURATED), &mut m);
        }
        // parks, water and postcodes as their steps choose them (parks.rs, water.rs, postal.rs),
        // without reading their data
        for id in cat.layers() {
            let name = cat.name(id);
            match cat.kind(id) {
                Kind::Polygon if name.starts_with(PARKS_POLYGON_PREFIX) => {
                    m.insert(id, Maker::ParkOutline);
                }
                Kind::Point if name == PARK_POINTS => {
                    m.insert(id, Maker::ParkPoint);
                }
                _ => {}
            }
        }
        for name in [MARINE, LAKES, RESERVOIRS, RIVERS] {
            if let Some(id) = cat.first(name) {
                m.insert(id, Maker::Water);
            }
        }
        for p in 0..n {
            if let Some(id) = cat.in_pack(p, NOTABLE)
                && matches!(cat.kind(id), Kind::Point)
                && cat.count(id) > 0
            {
                m.insert(id, Maker::Notable);
            }
        }
        for id in cat.layers().filter(|&id| crate::postal::is_postal(cat, id)) {
            m.insert(id, Maker::Postal);
        }
        if let Some(id) = cat.first(WORLDVIEWS) {
            m.insert(id, Maker::DisputedArea);
        }
        Self(m)
    }

    pub fn get(&self, layer: LayerId) -> Option<Maker> {
        self.0.get(&layer).copied()
    }
}

/// `constants.notable.KINDS`: the notable layer's kinds and the PlaceKind each is reported as.
const NOTABLE_KINDS: [(&str, &str); 13] = [
    ("airport", "airport"),
    ("station", "station"),
    ("university", "university"),
    ("campus", "university"),
    ("stadium", "building"),
    ("museum", "building"),
    ("religious_site", "building"),
    ("bridge", "landmark"),
    ("park", "park"),
    ("beach", "beach"),
    ("landmark", "landmark"),
    ("viewpoint", "viewpoint"),
    ("building", "building"),
];

/// `constants.naming.CD_TYPES`.
const CD_TYPES: [(&str, &str); 12] = [
    ("CDR", "census division"),
    ("CT", "county"),
    ("CTY", "county"),
    ("DIS", "district"),
    ("DM", "district municipality"),
    ("MRC", "regional county municipality"),
    ("RD", "regional district"),
    ("REG", "region"),
    ("RM", "regional municipality"),
    ("TÉ", "territory equivalent"),
    ("TER", "territory"),
    ("UC", "united counties"),
];

fn lookup(table: &[(&str, &'static str)], key: &str) -> Option<&'static str> {
    table.iter().find(|(k, _)| *k == key).map(|(_, v)| *v)
}

fn split_aliases(text: &str) -> Vec<String> {
    text.split('|')
        .filter(|a| !a.is_empty())
        .map(str::to_string)
        .collect()
}

/// The name a countries row's Place has (`_layers._country`): Natural Earth's long forms give
/// way to the ISO short name when they are a name of that very country ("United States of
/// America" -> "United States", kept as an alias); None: the stored name stays.
pub fn iso_country_name(stored: &str, iso2: &str) -> Option<&'static str> {
    let t = reference::Reference::get();
    let c = t.by_alpha2(iso2)?;
    (c.name != stored && t.country_code(stored) == Some(iso2)).then_some(c.name.as_str())
}

impl<C: Container> Facts<'_, C> {
    /// The Place of a layer row as its maker makes it, then as `make` says, named as the
    /// Facts' names say.
    pub fn place(&mut self, p: PlaceRef) -> Result<Place, Error> {
        let own = PlaceRef::own(p.layer, p.row);
        let mut out = match p.make {
            Make::Own => self.made(own)?,
            Make::Sublocality | Make::Admin2 => {
                let base = self.made(own)?;
                let k = if p.make == Make::Admin2 {
                    kind::ADMIN2
                } else {
                    kind::SUBLOCALITY
                };
                if base.kind == k {
                    base
                } else {
                    Place {
                        aliases: Vec::new(),
                        tier: None,
                        r#type: None,
                        kind: k.into(),
                        ..base
                    }
                }
            }
            Make::Locality => Place {
                kind: kind::LOCALITY.into(),
                ..self.made(own)?
            },
            Make::Borough => {
                let base = self.made(own)?;
                let mut out = Place::new(base.id, &*self.name(p)?, kind::BOROUGH);
                out.bbox = base.bbox;
                out.source = base.source;
                return Ok(out);
            }
            Make::OfficeArea => {
                let postal = self.made(own)?;
                let office = self.column(p.layer, "name")?;
                let id = format!("indiapost:{}:{}", postal.name, office.get(p.row));
                let mut out = Place::new(id, &*self.name(p)?, kind::SUBLOCALITY);
                out.bbox = postal.bbox;
                out.source = postal.source;
                return Ok(out);
            }
            Make::Unit(k) => {
                let base = self.made(own)?;
                let Some(u) = self.views.and_then(|v| v.units.get(k as usize)) else {
                    return Err(Error::NotFound(format!("no worldview unit {k}")));
                };
                let mut out = Place::new(&u.id, &u.name, kind::ADMIN1);
                if let Some(iso) = u.id.strip_prefix(ISO_ID_PREFIX) {
                    out.set_code("iso", iso);
                }
                if let Some(cc) = u.country.strip_prefix(ISO_ID_PREFIX) {
                    out.set_code("country", cc);
                }
                out.point = base.point;
                out.bbox = base.bbox;
                out.source = Some(WORLDVIEWS_SOURCE.into());
                if let Some(names) = self.unit_names(k)? {
                    out.set_names(names);
                }
                return Ok(out);
            }
            Make::Named(k) => {
                let mut base = self.made(own)?;
                let name = self.name(p)?.to_string();
                let mut aliases = vec![std::mem::take(&mut base.name)];
                aliases.append(&mut base.aliases);
                aliases.retain(|a| *a != name);
                if let Some(names) = self.view_names(p, k)? {
                    // its names in every language
                    base.name_en = names.name_en;
                    base.names = names
                        .names
                        .into_iter()
                        .map(|(text, tag, kind, source)| Name {
                            text,
                            tag,
                            kind,
                            source: (!source.is_empty()).then_some(source),
                        })
                        .collect();
                }
                return Ok(Place {
                    name,
                    aliases,
                    ..base
                });
            }
        };
        if let Some(names) = self.place_names(own)? {
            out.set_names(names);
        }
        Ok(out)
    }

    /// The row's Place as its layer's maker makes it, with its stored name.
    fn made(&mut self, p: PlaceRef) -> Result<Place, Error> {
        let cat = self.cat();
        let Some(maker) = self.makers.and_then(|m| m.get(p.layer)) else {
            return Err(Error::NotFound(format!(
                "no Place maker for layer {}",
                cat.key(p.layer)
            )));
        };
        let (layer, row) = (p.layer, p.row);
        let id = self.column(layer, "id")?.get(row).to_string();
        let stored = self.stored_name(p)?.to_string();
        let mut out = Place::new(id, stored, "");
        out.source = cat.source(layer).map(str::to_string);
        let codes = |f: &mut Self, out: &mut Place, fields: &[&'static str]| -> Result<(), Error> {
            for &field in fields {
                let v = f.column(layer, field)?;
                let v = v.get(row);
                if !v.is_empty() {
                    out.codes.push((field.to_string(), v.to_string()));
                }
            }
            Ok(())
        };
        match maker {
            Maker::Country => {
                out.kind = kind::COUNTRY.into();
                out.bbox = self.bbox(p)?;
                codes(self, &mut out, &["iso2", "iso3"])?;
                let iso2 = self.column(layer, "iso2")?.get(row).to_string();
                let stored = self.layer_name(layer, row)?;
                // the name is Facts::stored_name's, the ISO short name where this rule gives one
                if iso_country_name(&stored, &iso2).is_some() {
                    out.aliases = vec![stored];
                }
            }
            Maker::Admin1 => {
                out.kind = kind::ADMIN1.into();
                out.bbox = self.bbox(p)?;
                if let Some(iso) = out.id.strip_prefix(ISO_ID_PREFIX) {
                    out.codes.push(("iso".into(), iso.into()));
                }
                let country = self.column(layer, "country")?.get(row).to_string();
                if !country.is_empty() {
                    out.set_code("country", country);
                }
            }
            Maker::City => {
                out.kind = kind::LOCALITY.into();
                out.point = self.point(p)?;
                codes(self, &mut out, &["country"])?;
            }
            Maker::Airport => {
                out.kind = kind::AIRPORT.into();
                out.point = self.point(p)?;
                codes(self, &mut out, &["iata", "icao", "country", "region"])?;
            }
            Maker::Area(k, fields, ty) => {
                out.kind = k.into();
                out.point = self.point(p)?;
                out.bbox = self.bbox(p)?;
                codes(self, &mut out, fields)?;
                out.r#type = self.type_of(layer, row, ty)?;
            }
            Maker::Admin2 | Maker::State | Maker::Admin3 | Maker::Municipality | Maker::PostalArea => {
                let (k, fields): (_, &[&'static str]) = match maker {
                    Maker::Admin2 => (kind::ADMIN2, &["country", ACCURACY_FIELD]),
                    Maker::State => (kind::ADMIN1, &["country"]),
                    Maker::Admin3 => (kind::ADMIN3, &["country", ACCURACY_FIELD]),
                    Maker::Municipality => (kind::LOCALITY, &["country", ACCURACY_FIELD]),
                    _ => (kind::POSTAL_CODE, &["place", "country", ACCURACY_FIELD]),
                };
                out.kind = k.into();
                out.point = self.point(p)?;
                out.bbox = self.bbox(p)?;
                if let (Maker::State, Some(iso)) = (maker, out.id.strip_prefix(ISO_ID_PREFIX)) {
                    out.codes.push(("iso".into(), iso.into()));
                }
                codes(self, &mut out, fields)?;
                if maker != Maker::PostalArea {
                    out.r#type = self.type_of(layer, row, TypeOf::Field("type"))?;
                }
                if cat.has_field(layer, "source") {
                    let own = self.column(layer, "source")?.get(row).to_string();
                    if !own.is_empty() {
                        out.source = Some(own);
                    }
                }
            }
            Maker::Region(ty) => {
                out.kind = kind::REGION.into();
                out.bbox = self.bbox(p)?;
                codes(self, &mut out, &["kind", "type", "country"])?;
                out.r#type = self.type_of(layer, row, ty)?;
            }
            Maker::Metro => {
                out.kind = kind::REGION.into();
                out.point = self.point(p)?;
                out.bbox = self.bbox(p)?;
                codes(self, &mut out, &["country", GEONAMES_FIELD, METHOD_FIELD, "year"])?;
                out.r#type = self.type_of(layer, row, TypeOf::Field("type"))?;
                let own = self.column(layer, "source")?.get(row).to_string();
                if !own.is_empty() {
                    out.source = Some(own);
                }
            }
            Maker::Points(k) => {
                out.kind = k.into();
                out.point = self.point(p)?;
                codes(self, &mut out, &["generic", "province"])?;
            }
            Maker::ParkOutline | Maker::ParkPoint => {
                out.kind = kind::PARK.into();
                if maker == Maker::ParkOutline {
                    let park = self.column(layer, "park")?.get(row).to_string();
                    if !park.is_empty() {
                        out.id = park;
                    }
                    out.bbox = self.bbox(p)?;
                    codes(self, &mut out, &["designation", "code", "wikidata"])?;
                } else {
                    out.point = self.point(p)?;
                    codes(self, &mut out, &["designation", "wikidata"])?;
                }
                out.tier = self.park(p)?.0;
                out.aliases = split_aliases(self.column(layer, "aliases")?.get(row));
            }
            Maker::Water => {
                out.kind = kind::WATER.into();
                out.bbox = self.bbox(p)?;
                codes(self, &mut out, &["type", "wikidata"])?;
                out.aliases = split_aliases(self.column(layer, "aliases")?.get(row));
            }
            Maker::Notable => {
                let k = self.column(layer, "kind")?.get(row).to_string();
                out.kind = lookup(&NOTABLE_KINDS, &k).unwrap_or(kind::LANDMARK).into();
                out.point = self.point(p)?;
                out.codes.push(("kind".into(), k));
                if let Some(q) = out.id.strip_prefix("wikidata:") {
                    let q = q.to_string();
                    out.codes.push(("wikidata".into(), q));
                }
                codes(
                    self,
                    &mut out,
                    &["iata", "icao", "ipeds", "aishe", "station_code"],
                )?;
                out.aliases = split_aliases(self.column(layer, "aliases")?.get(row));
            }
            Maker::Postal => {
                out.kind = kind::POSTAL_CODE.into();
                out.point = self.point(p)?;
                codes(self, &mut out, &["place", "country"])?;
            }
            Maker::DisputedArea => {
                out.kind = kind::REGION.into();
                out.bbox = self.bbox(p)?;
                out.source = Some(WORLDVIEWS_SOURCE.into());
            }
        }
        Ok(out)
    }

    fn type_of(&mut self, layer: LayerId, row: usize, ty: TypeOf) -> Result<Option<String>, Error> {
        let text = |s: &str| (!s.is_empty()).then(|| s.to_string());
        Ok(match ty {
            TypeOf::None => None,
            TypeOf::Fixed(t) => Some(t.into()),
            TypeOf::Field(f) => text(self.column(layer, f)?.get(row)),
            TypeOf::Lower(f) => text(&self.column(layer, f)?.get(row).to_lowercase()),
            TypeOf::CdType => {
                let t = self.column(layer, "cdtype")?;
                Some(lookup(&CD_TYPES, t.get(row)).unwrap_or("census division").into())
            }
            TypeOf::CmaType => {
                let k = self.column(layer, "kind")?;
                match k.get(row) {
                    "CMA" => Some("cma".into()),
                    "CA" => Some("ca".into()),
                    _ => None,
                }
            }
        })
    }
}
