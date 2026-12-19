//! Reverse lookups: the Results of points, and of areas (docs/area-lookup.md).

use placewise_engine::area::Area;
use placewise_engine::results::Point;
use placewise_engine::results::places::Facts;
use placewise_pack::{Container, Error};
use serde_json::{Value, json};

use crate::options::{CHUNK_POINTS, LookupOptions};
use crate::session::{Failure, Session, fail};

impl<C: Container> Session<C> {
    /// The Result of each point, as JSON objects in order.
    pub fn lookup(&self, lat: &[f64], lon: &[f64], opt: &LookupOptions) -> Result<Vec<Value>, Failure> {
        if lat.len() != lon.len() {
            return Err(format!("{} latitudes but {} longitudes", lat.len(), lon.len()));
        }
        for (i, (&la, &lo)) in lat.iter().zip(lon).enumerate() {
            if !(la.is_finite() && lo.is_finite() && la.abs() <= 90.0 && lo.abs() <= 180.0) {
                return Err(format!(
                    "point {i} ({la}, {lo}) is not a valid WGS84 latitude/longitude"
                ));
            }
        }
        let order = self.order(&opt.worldview)?;
        let prefs = placewise_engine::names::Prefs::parse(&opt.languages, &opt.regions)?;
        let mut s = self.settings.clone();
        s.near = opt.near;
        let mut out = Vec::with_capacity(lat.len());
        for start in (0..lat.len()).step_by(CHUNK_POINTS) {
            let end = (start + CHUNK_POINTS).min(lat.len());
            let (la, lo) = (&lat[start..end], &lon[start..end]);
            let points = self
                .engine
                .results(&order, la, lo, None, &s, &prefs)
                .map_err(fail)?;
            self.read_error()?;
            let mut facts = self.engine.facts(Some(&prefs)).map_err(fail)?;
            for (i, p) in points.into_iter().enumerate() {
                let answer = self.result(&mut facts, la[i], lo[i], p).map_err(fail)?;
                out.push(self.overridden(answer, la[i], lo[i])?);
            }
        }
        Ok(out)
    }

    /// The answer of each area (docs/area-lookup.md) as `AreaResult.to_dict()`: `{"result",
    /// "straddles", "distances"}` (`straddles` always, `distances` when there are any), and `at`,
    /// the points looked up.
    pub fn lookup_area(&self, areas: &[Area], opt: &LookupOptions) -> Result<Vec<Value>, Failure> {
        let order = self.order(&opt.worldview)?;
        let prefs = placewise_engine::names::Prefs::parse(&opt.languages, &opt.regions)?;
        let mut s = self.settings.clone();
        s.near = opt.near;
        // the override rules apply over each area afterwards (overridden_area)
        let found = self
            .engine
            .results_area(
                &order,
                areas,
                &s,
                &prefs,
                placewise_pack::probe::Limits::default(),
                false,
            )
            .map_err(fail)?;
        self.read_error()?;
        let mut facts = self.engine.facts(Some(&prefs)).map_err(fail)?;
        let mut out = Vec::with_capacity(found.len());
        for (a, area) in found.into_iter().zip(areas) {
            let (lat, lon) = a.at[0];
            let result = self.result(&mut facts, lat, lon, a.point).map_err(fail)?;
            let mut ranges = std::collections::BTreeMap::new();
            if let Some(r) = a.airport_km {
                ranges.insert("airport".to_string(), r);
            }
            if let Some(r) = a.water_km {
                ranges.insert("water".to_string(), r);
            }
            for (k, &r) in a.near_km.iter().enumerate() {
                ranges.insert(format!("near.{k}"), r);
            }
            let straddles: Vec<String> = a.straddles.iter().map(|s| s.to_string()).collect();
            let (result, straddles, ranges) = self.overridden_area(result, area, straddles, ranges)?;
            let mut distances = serde_json::Map::new();
            // in the engine's order: airport, water, near.<k>
            for k in ["airport", "water"] {
                if let Some(r) = ranges.get(k) {
                    distances.insert(k.into(), json!(r));
                }
            }
            for k in 0.. {
                let Some(r) = ranges.get(&format!("near.{k}")) else {
                    break;
                };
                distances.insert(format!("near.{k}"), json!(r));
            }
            let at: Vec<[f64; 2]> = a.at.iter().map(|&(y, x)| [y, x]).collect();
            let mut v = json!({ "result": result, "straddles": straddles, "at": at });
            if !distances.is_empty() {
                v["distances"] = Value::Object(distances);
            }
            out.push(v);
        }
        Ok(out)
    }

    fn result(&self, facts: &mut Facts<'_, C>, lat: f64, lon: f64, p: Point) -> Result<Value, Error> {
        let mut v = self.engine.result_json(facts, lat, lon, p)?;
        // admin3 (the share-alike packs' only) is left out when empty, so answers without those
        // packs read as before
        if let Value::Object(m) = &mut v {
            if m.get("admin3").is_some_and(Value::is_null) {
                m.remove("admin3");
            }
        }
        Ok(v)
    }
}
