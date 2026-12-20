//! [`Geocoder`]: the API for Rust applications.

use placewise_engine::area::Area;
use placewise_pack::Container;
use serde::de::DeserializeOwned;
use serde_json::Value;

use crate::error::Error;
use crate::model::{Answer, AreaAnswer, Entity, PackInfo};
use crate::options::{EntityOptions, FindOptions, LookupOptions};
use crate::session::Session;

/// Names the place at a point, and finds places by name, over a set of packs.
///
/// Points are WGS84 degrees, latitude first. It does what the Python package's `Geocoder` does,
/// with the same answers.
pub struct Geocoder<C: Container> {
    session: Session<C>,
}

impl<C: Container> Geocoder<C> {
    /// Over `packs`, in any order (the world pack is read first).
    pub fn new(packs: impl IntoIterator<Item = C>) -> Result<Self, Error> {
        let session = Session::open(packs.into_iter().collect(), Vec::new())?;
        Ok(Self { session })
    }

    /// The place names of a point.
    pub fn lookup(&self, lat: f64, lon: f64, options: &LookupOptions) -> Result<Answer, Error> {
        one(self.lookup_many(&[(lat, lon)], options)?)
    }

    /// The place names of each (lat, lon), in order; far faster per point than one at a time.
    pub fn lookup_many(&self, points: &[(f64, f64)], options: &LookupOptions) -> Result<Vec<Answer>, Error> {
        let (lat, lon): (Vec<f64>, Vec<f64>) = points.iter().copied().unzip();
        let mut found: Vec<Answer> = typed(self.session.lookup(&lat, &lon, options)?)?;
        let version = self.data_version();
        for a in &mut found {
            a.data_version = Some(version.clone());
        }
        Ok(found)
    }

    /// The place names that are the same all over an area: [`Area::rect`]`(south, west, north,
    /// east)` or [`Area::polygons`].
    pub fn lookup_area(&self, area: &Area, options: &LookupOptions) -> Result<AreaAnswer, Error> {
        one(self.lookup_area_many(core::slice::from_ref(area), options)?)
    }

    /// The answer of each area, in order.
    pub fn lookup_area_many(
        &self,
        areas: &[Area],
        options: &LookupOptions,
    ) -> Result<Vec<AreaAnswer>, Error> {
        let mut found: Vec<AreaAnswer> = typed(self.session.lookup_area(areas, options)?)?;
        let version = self.data_version();
        for a in &mut found {
            a.answer.data_version = Some(version.clone());
        }
        Ok(found)
    }

    /// The places `text` names, best first; text written as coordinates answers that point.
    pub fn find(&self, text: &str, options: &FindOptions) -> Result<Vec<Entity>, Error> {
        typed(list(self.session.find(text, options)?))
    }

    /// [`Geocoder::find`] as someone types: the last word may be unfinished.
    pub fn suggest(&self, text: &str, options: &FindOptions) -> Result<Vec<Entity>, Error> {
        self.find(text, &options.clone().prefix(true))
    }

    /// The place with a placewise id, None when no open pack has it.
    pub fn get(&self, id: &str, options: &EntityOptions) -> Result<Option<Entity>, Error> {
        let found: Vec<Entity> = typed(list(self.session.get_entity(id, options)?))?;
        Ok(found.into_iter().next())
    }

    /// Apply override rules from now on (docs/overrides.md): JSON, `documents` one document or a
    /// list of `{"layer", "rules"}`; `geojson` the shapes its rules name, by path (or ""). JSON text,
    /// not a `serde_json::Value`: a document's rules apply in the order it is written in.
    pub fn set_overrides(&mut self, documents: &str, geojson: &str) -> Result<(), Error> {
        self.session.set_overrides(documents, geojson)
    }

    /// The open packs.
    pub fn packs(&self) -> impl Iterator<Item = PackInfo> + '_ {
        self.session.packs.iter().map(|p| {
            let m = p.manifest();
            PackInfo {
                name: m.name.clone(),
                version: m.version.clone(),
                layers: m.layers.clone(),
                sources: m.sources.clone(),
            }
        })
    }

    /// The packs' names and versions, as answers carry them.
    pub fn data_version(&self) -> String {
        self.session.data_version()
    }

    /// The session beneath, whose answers are JSON (what the bindings use).
    pub fn session(&self) -> &Session<C> {
        &self.session
    }
}

#[cfg(feature = "files")]
impl Geocoder<crate::DiskPack> {
    /// Over packs on disk, memory-mapped: pack directories or `.pw` files, in any order.
    pub fn open<P: AsRef<std::path::Path>>(paths: impl IntoIterator<Item = P>) -> Result<Self, Error> {
        let packs = paths
            .into_iter()
            .map(|p| crate::packs::open_disk(p.as_ref()))
            .collect::<Result<Vec<_>, _>>()?;
        Self::new(packs)
    }
}

fn list(v: Value) -> Vec<Value> {
    match v {
        Value::Array(a) => a,
        _ => Vec::new(),
    }
}

fn typed<T: DeserializeOwned>(found: Vec<Value>) -> Result<Vec<T>, Error> {
    found
        .into_iter()
        .map(|v| {
            serde_json::from_value(v).map_err(|e| {
                placewise_pack::Error::Format(format!("an answer of an unknown form: {e}")).into()
            })
        })
        .collect()
}

fn one<T>(found: Vec<T>) -> Result<T, Error> {
    found
        .into_iter()
        .next()
        .ok_or_else(|| placewise_pack::Error::Format("no answer".into()).into())
}
