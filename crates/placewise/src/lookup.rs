//! Reverse lookups: the Results of points, and of areas (docs/area-lookup.md).

use placewise_engine::area::Area;
use placewise_engine::consts::WATER_AIRBORNE_M;
use placewise_engine::results::Point;
use placewise_engine::results::places::Facts;
use placewise_pack::Container;
use serde_json::{Value, json};

use crate::error::Error;
use crate::options::LookupOptions;
use crate::points::Points;
use crate::session::Session;

impl<C: Container> Session<C> {
    /// The Result of each point, as JSON objects in order.
    pub fn lookup(&self, lat: &[f64], lon: &[f64], opt: &LookupOptions) -> Result<Vec<Value>, Error> {
        let points = Points::read(lat, lon, opt.altitude_m.as_deref())?;
        let order = self.order(&opt.worldview)?;
        let prefs = placewise_engine::names::Prefs::parse(&opt.languages, &opt.regions)?;
        let mut s = self.settings.clone();
        s.near = opt.near;
        if let Some(label) = &opt.label {
            s.label = label.clone();
        }
        let mut out = Vec::with_capacity(points.lat.len());
        for pass in points.passes(s.near, s.everything) {
            let (la, lo) = (&points.lat[pass.clone()], &points.lon[pass.clone()]);
            let alt = points.altitude.as_ref().map(|a| &a[pass]);
            let found = self.engine.results(&order, la, lo, alt, &s, &prefs)?;
            self.read_error()?;
            let mut facts = self.engine.facts(Some(&prefs))?;
            for (i, p) in found.into_iter().enumerate() {
                let answer = self.result(&mut facts, la[i], lo[i], p)?;
                let airborne = alt.is_some_and(|a| a[i] >= WATER_AIRBORNE_M);
                out.push(self.overridden(answer, la[i], lo[i], airborne, &s.label)?);
            }
        }
        Ok(points.spread(out))
    }

    /// The answer of each area (docs/area-lookup.md) as `AreaResult.to_dict()`: `{"result",
    /// "straddles", "distances"}` (`straddles` always, `distances` when there are any), and `at`,
    /// the points looked up.
    pub fn lookup_area(&self, areas: &[Area], opt: &LookupOptions) -> Result<Vec<Value>, Error> {
        let order = self.order(&opt.worldview)?;
        let prefs = placewise_engine::names::Prefs::parse(&opt.languages, &opt.regions)?;
        let mut s = self.settings.clone();
        s.near = opt.near;
        if let Some(label) = &opt.label {
            s.label = label.clone();
        }
        // the override rules apply over each area afterwards (overridden_area)
        let found = self.engine.results_area(
            &order,
            areas,
            &s,
            &prefs,
            placewise_pack::probe::Limits::default(),
            &[],
        )?;
        self.read_error()?;
        let mut facts = self.engine.facts(Some(&prefs))?;
        let mut out = Vec::with_capacity(found.len());
        for (a, area) in found.into_iter().zip(areas) {
            let (lat, lon) = a.at[0];
            let result = self.result(&mut facts, lat, lon, a.point)?;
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
            let (result, straddles, ranges) =
                self.overridden_area(result, area, straddles, ranges, &s.label)?;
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
