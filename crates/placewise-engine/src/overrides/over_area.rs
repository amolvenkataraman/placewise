//! Override rules over an area (docs/area-lookup.md, "Override rules"): each rule's area is
//! tested against the whole lookup area: inside it everywhere, outside it everywhere, or crossing
//! it. Rules inside or outside apply as at any one point, and only the fields a crossing rule
//! writes straddle.

use std::collections::{BTreeMap, BTreeSet};

use serde_json::{Value, json};

use placewise_pack::probe::{self, Limits, Region};

use super::area::{Area, Outline};
use super::rules::Rule;
use super::state::{LIST_FIELDS, NEARBY_FIELDS, PLACE_FIELDS, id_of};
use super::{Applied, Entry, Overrides, Unreadable, handled};

/// How far (degrees) a rule's box or outline must stay from the area to count as clear of it:
/// well over the e7 grid's rounding.
const EPS_DEG: f64 = 1e-6;
/// The same for a circle's radius, in km.
const EPS_KM: f64 = 1e-6;

/// Where a rule's area lies against the lookup area.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Side {
    Inside,
    Outside,
    Crosses,
}

/// An answer over an area with the rules applied: the rewritten answer, every field that
/// straddles (the engine's and the rules'), and the distance ranges of its nearby entries.
#[derive(Debug, Clone, PartialEq)]
pub struct AreaApplied {
    pub applied: Applied,
    pub straddles: Vec<String>,
    pub distances: BTreeMap<String, [f64; 2]>,
}

fn e7(v: f64, up: bool) -> i32 {
    let x = v * 1e7;
    (if up { x.ceil() } else { x.floor() }).clamp(-1_800_000_000.0, 1_800_000_000.0) as i32
}

/// A box in degrees (west <= east) grown by `by` as an e7 box.
fn grown([s, w, n, e]: [f64; 4], by: f64) -> [i32; 4] {
    [
        e7((s - by).max(-90.0), false),
        e7((w - by).max(-180.0), false),
        e7((n + by).min(90.0), true),
        e7((e + by).min(180.0), true),
    ]
}

/// A rule box (west > east across the antimeridian) as plain boxes in degrees.
fn pieces([s, w, n, e]: [f64; 4]) -> Vec<[f64; 4]> {
    if w <= e {
        vec![[s, w, n, e]]
    } else {
        vec![[s, w, n, 180.0], [s, -180.0, n, e]]
    }
}

fn combine(sides: impl Iterator<Item = Side>) -> Side {
    let mut out: Option<Side> = None;
    for s in sides {
        out = match (out, s) {
            (_, Side::Crosses) => return Side::Crosses,
            (None, s) => Some(s),
            (Some(a), b) if a == b => Some(a),
            _ => return Side::Crosses,
        };
    }
    out.unwrap_or(Side::Outside)
}

fn box_side(part: &Region, b: [f64; 4]) -> Side {
    let [rs, rw, rn, re] = part.degrees();
    let inside = pieces(b).iter().any(|&[s, w, n, e]| {
        s + EPS_DEG <= rs && rn <= n - EPS_DEG && w + EPS_DEG <= rw && re <= e - EPS_DEG
    });
    if inside {
        return Side::Inside;
    }
    if pieces(b).iter().any(|&p| part.meets_box(grown(p, EPS_DEG))) {
        Side::Crosses
    } else {
        Side::Outside
    }
}

fn circle_side(part: &Region, limits: &Limits, (lat, lon): (f64, f64), km: f64) -> Side {
    let (lo, hi) = probe::distance_range(part, limits, lat, lon, crate::margins::TOL_KM);
    let eps = EPS_KM + km * 1e-9;
    if hi <= km - eps {
        Side::Inside
    } else if lo > km + eps {
        Side::Outside
    } else {
        Side::Crosses
    }
}

/// Polygons' side: outside when no outline's box meets the part; else, with no edge near the
/// part, every point of it is on the side its looked-up point is.
fn outline_side(part: &Region, outlines: &[Outline]) -> Side {
    let near: Vec<&Outline> = outlines
        .iter()
        .filter(|o| part.meets_box(grown(o.bbox, EPS_DEG)))
        .collect();
    if near.is_empty() {
        return Side::Outside;
    }
    for o in &near {
        for ring in &o.rings {
            for k in 0..ring.len() {
                let ((ya, xa), (yb, xb)) = (ring[k], ring[(k + 1) % ring.len()]);
                let b = [ya.min(yb), xa.min(xb), ya.max(yb), xa.max(xb)];
                if part.meets_box(grown(b, EPS_DEG)) {
                    return Side::Crosses;
                }
            }
        }
    }
    let (lat, lon) = part.at;
    if near.iter().any(|o| o.contains(lat, lon)) {
        Side::Inside
    } else {
        Side::Outside
    }
}

/// The fields a label rule writes.
fn label_writes(fields: &[(String, String)]) -> Vec<String> {
    fields
        .iter()
        .filter(|(k, _)| k != "label") // the area's label is composed from its uniform fields
        .map(|(k, _)| {
            if k == "region" {
                "regions".to_string()
            } else {
                k.clone()
            }
        })
        .collect()
}

impl Overrides {
    fn area_side(
        &self,
        area: &Area,
        entry: &Entry,
        parts: &[Region],
        limits: &Limits,
        straddles: &BTreeSet<String>,
    ) -> Result<Side, Unreadable> {
        let reads = |fields: &[&str]| fields.iter().any(|f| straddles.contains(*f));
        Ok(match area {
            Area::Circle { lat, lon, km } => {
                combine(parts.iter().map(|p| circle_side(p, limits, (*lat, *lon), *km)))
            }
            Area::BBox(b) => combine(parts.iter().map(|p| box_side(p, *b))),
            Area::GeoJson(path) => {
                let outlines =
                    self.shapes(entry.base_dir.as_deref(), path)
                        .map_err(|message| Unreadable {
                            path: path.clone(),
                            base_dir: entry.base_dir.clone(),
                            message,
                        })?;
                combine(parts.iter().map(|p| outline_side(p, &outlines)))
            }
            // decided by the answer, the same everywhere unless the fields it reads straddle
            Area::Country(_) if !straddles.contains("country") => Side::Inside,
            Area::Place(_) if !reads(&PLACE_FIELDS) && !reads(&LIST_FIELDS) => Side::Inside,
            Area::Country(_) | Area::Place(_) => Side::Crosses,
        })
    }

    /// Whether the rule runs over the area (as at its looked-up point), and the fields it makes
    /// straddle when it can't.
    fn decide(
        &self,
        entry: &Entry,
        parts: &[Region],
        limits: &Limits,
        straddles: &BTreeSet<String>,
    ) -> Result<(bool, Vec<String>), Unreadable> {
        let side = |a: &Area| self.area_side(a, entry, parts, limits, straddles);
        let some = |fields: &[&str]| fields.iter().map(|f| f.to_string()).collect();
        Ok(match &entry.rule {
            Rule::Label { within, fields } => match side(within)? {
                Side::Crosses => (false, label_writes(fields)),
                s => (s == Side::Inside, vec![]),
            },
            Rule::City { within, .. } => {
                let s = match within {
                    Some(a) => side(a)?,
                    None if straddles.contains("locality") => Side::Crosses,
                    None => Side::Inside,
                };
                match s {
                    Side::Crosses => (false, some(&["city"])),
                    s => (s == Side::Inside, vec![]),
                }
            }
            Rule::Region {
                members,
                polygon,
                remove,
                ..
            } => {
                if *remove {
                    return Ok((true, vec![]));
                }
                let by_polygon = match polygon {
                    Some(p) => side(&Area::GeoJson(p.clone()))?,
                    None => Side::Outside,
                };
                let by_members = !members.is_empty() && PLACE_FIELDS.iter().any(|f| straddles.contains(*f));
                match by_polygon {
                    Side::Inside => (true, vec![]),
                    Side::Outside if !by_members => (true, vec![]),
                    _ => (false, some(&["regions"])),
                }
            }
            Rule::Add {
                kind,
                radius_m,
                point,
                within,
                ..
            } => {
                let s = match within {
                    Some(a) => side(a)?,
                    None => side(&Area::Circle {
                        lat: point.0,
                        lon: point.1,
                        km: radius_m / 1000.0,
                    })?,
                };
                let field = match kind.as_str() {
                    "airport" | "water" => kind.as_str(),
                    "region" => "regions",
                    _ => "within",
                };
                match s {
                    Side::Crosses => (false, some(&[field, "near"])),
                    s => (s == Side::Inside, vec![]),
                }
            }
            Rule::Rename { .. } | Rule::Hide { .. } => (true, vec![]),
            Rule::Alias { .. } | Rule::Tune { .. } => (false, vec![]),
        })
    }

    /// The fields whose tune `near_km` keeps an entry at some points and drops it at others.
    fn tuning_straddles(&self, result: &Value, distances: &BTreeMap<String, [f64; 2]>) -> Vec<String> {
        let crosses = |entry: &Value, key: &str| -> bool {
            let Some(place) = entry.get("place") else {
                return false;
            };
            if entry.get("relation").and_then(Value::as_str) != Some("near") {
                return false;
            }
            let limit = self
                .place_knobs(place)
                .into_iter()
                .find(|(k, _, _)| *k == "near_km")
                .and_then(|(_, v, _)| v.as_f64());
            let Some(limit) = limit else {
                return false;
            };
            let km = entry
                .get("distance_km")
                .and_then(Value::as_f64)
                .unwrap_or(f64::NAN);
            let [lo, hi] = distances.get(key).copied().unwrap_or([km, km]);
            !(lo > limit || hi <= limit)
        };
        let mut out = Vec::new();
        for k in NEARBY_FIELDS {
            if crosses(&result[k], k) {
                out.push(k.to_string());
            }
        }
        let near = result["near"].as_array().map(Vec::as_slice).unwrap_or_default();
        if near
            .iter()
            .enumerate()
            .any(|(i, n)| crosses(n, &format!("near.{i}")))
        {
            out.push("near".into());
        }
        out
    }

    /// The answer over an area (`result`, an area lookup's `Result.to_dict()` with the engine's
    /// `straddles` cleared and `distances` its ranges; `parts` the area's parts, the first part's
    /// looked-up point the answer's) with every rule applied: rules whose area lies wholly inside
    /// or outside apply as at that point; a crossing rule, or one reading a field that straddles,
    /// makes the fields it writes straddle. Never claims a field the same everywhere that a rule
    /// changes somewhere.
    pub fn apply_area(
        &self,
        result: &Value,
        parts: &[Region],
        limits: &Limits,
        straddles: &[String],
        distances: &BTreeMap<String, [f64; 2]>,
    ) -> Result<AreaApplied, Unreadable> {
        let Some(first) = parts.first() else {
            return Err(Unreadable {
                path: String::new(),
                base_dir: None,
                message: "an area needs a part".into(),
            });
        };
        let (lat, lon) = first.at;
        let mut s: BTreeSet<String> = straddles.iter().cloned().collect();
        s.extend(self.tuning_straddles(result, distances));
        let mut run = Vec::new();
        for (i, entry) in self.entries.iter().enumerate() {
            if !handled(&entry.rule) {
                continue;
            }
            let (applies, writes) = self.decide(entry, parts, limits, &s)?;
            if applies {
                run.push(i);
                // an airport or water added at every point of the area (by where it lies, not by
                // the answer) is every point's, whatever was there
                if let Rule::Add { kind, within, .. } = &entry.rule
                    && NEARBY_FIELDS.contains(&kind.as_str())
                    && !matches!(within, Some(Area::Country(_) | Area::Place(_)))
                {
                    s.remove(kind.as_str());
                }
            }
            s.extend(writes);
        }
        let mut applied = self.run(result, lat, lon, run, false)?;
        // ranges of the nearby entries, by place: rules hide, add and drop entries
        let id_range = |field: &Value, key: &str| {
            field
                .get("place")
                .and_then(id_of)
                .zip(distances.get(key).copied())
                .map(|(id, r)| (id.to_string(), r))
        };
        let mut was: BTreeMap<(String, String), [f64; 2]> = BTreeMap::new();
        let near_before = result["near"].as_array().map(Vec::as_slice).unwrap_or_default();
        for (i, n) in near_before.iter().enumerate() {
            if let Some((id, r)) = id_range(n, &format!("near.{i}")) {
                was.insert(("near".to_string(), id), r);
            }
        }
        let point_of = |entry: &Value| {
            let p = entry.get("place")?.get("point")?;
            Some((p.get("lat")?.as_f64()?, p.get("lon")?.as_f64()?))
        };
        let same_place = |a: &Value, b: &Value| {
            let id = |e: &Value| e.get("place").and_then(id_of).map(str::to_string);
            id(a).is_some() && id(a) == id(b) && point_of(a) == point_of(b)
        };
        let mut out_d = BTreeMap::new();
        let out = applied.result.as_object_mut().expect("an answer is a mapping");
        for k in NEARBY_FIELDS {
            if s.contains(k) {
                continue;
            }
            let Some(entry) = out.get_mut(k).filter(|v| !v.is_null()) else {
                continue;
            };
            // the engine's entry keeps its range; one a rule added is measured to its point
            let range = if same_place(entry, &result[k]) {
                distances.get(k).copied()
            } else {
                point_of(entry).map(|(y, x)| {
                    parts
                        .iter()
                        .map(|p| probe::distance_range(p, limits, y, x, crate::margins::TOL_KM))
                        .fold([f64::INFINITY, 0.0f64], |a, (lo, hi)| {
                            [a[0].min(lo), a[1].max(hi)]
                        })
                })
            };
            if let Some(r) = range {
                entry["distance_km"] = json!(r[0]);
                out_d.insert(k.to_string(), r);
            }
        }
        if !s.contains("near")
            && let Some(near) = out.get("near").and_then(Value::as_array)
        {
            for (i, n) in near.iter().enumerate() {
                let id = n.get("place").and_then(id_of).unwrap_or_default();
                if let Some(&r) = was.get(&("near".to_string(), id.to_string())) {
                    out_d.insert(format!("near.{i}"), r);
                }
            }
        }
        // what straddles is empty, with no source
        let mut sources = out.get("sources").and_then(Value::as_object).cloned();
        for f in &s {
            if !out.contains_key(f.as_str()) {
                continue;
            }
            let empty = if LIST_FIELDS.contains(&f.as_str()) || f == "near" {
                json!([])
            } else {
                Value::Null
            };
            out.insert(f.clone(), empty);
            if let Some(src) = sources.as_mut() {
                src.remove(f.as_str());
            }
        }
        if let Some(src) = sources {
            out.insert("sources".into(), Value::Object(src));
        }
        let order = crate::area::FIELDS;
        let mut straddles: Vec<String> = order
            .iter()
            .filter(|f| s.contains(**f))
            .map(|f| f.to_string())
            .collect();
        straddles.extend(s.iter().filter(|f| !order.contains(&f.as_str())).cloned());
        Ok(AreaApplied {
            applied,
            straddles,
            distances: out_d,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn rect(s: f64, w: f64, n: f64, e: f64) -> Region {
        Region::rect([s, w, n, e].map(|v| (v * 1e7).round() as i32))
    }

    #[test]
    fn boxes_lie_inside_outside_or_across() {
        let part = rect(1.0, 1.0, 2.0, 2.0);
        assert_eq!(box_side(&part, [0.0, 0.0, 3.0, 3.0]), Side::Inside);
        assert_eq!(box_side(&part, [2.5, 2.5, 3.0, 3.0]), Side::Outside);
        assert_eq!(box_side(&part, [1.5, 0.0, 3.0, 3.0]), Side::Crosses);
        // an edge shared with the area is not clear of it
        assert_eq!(box_side(&part, [2.0, 0.0, 3.0, 3.0]), Side::Crosses);
        assert_eq!(box_side(&part, [1.0, 1.0, 2.0, 2.0]), Side::Crosses);
        // across the antimeridian
        let east = rect(0.0, 179.0, 1.0, 179.5);
        assert_eq!(box_side(&east, [-1.0, 178.0, 2.0, -179.0]), Side::Inside);
        assert_eq!(box_side(&east, [-1.0, 179.8, 2.0, -179.0]), Side::Outside);
    }

    #[test]
    fn circles_and_outlines() {
        let part = rect(0.0, 0.0, 0.1, 0.1);
        let limits = Limits::default();
        assert_eq!(circle_side(&part, &limits, (0.05, 0.05), 20.0), Side::Inside);
        assert_eq!(circle_side(&part, &limits, (1.0, 1.0), 20.0), Side::Outside);
        assert_eq!(circle_side(&part, &limits, (0.05, 0.05), 5.0), Side::Crosses);
        let square = |d: f64| vec![(-d, -d), (-d, d), (d, d), (d, -d)];
        let ring = Outline::new(vec![square(1.0)]).unwrap();
        let holed = Outline::new(vec![square(1.0), square(0.5)]).unwrap();
        assert_eq!(outline_side(&part, std::slice::from_ref(&ring)), Side::Inside);
        assert_eq!(outline_side(&part, &[holed]), Side::Outside);
        assert_eq!(
            outline_side(&rect(0.9, 0.9, 1.1, 1.1), std::slice::from_ref(&ring)),
            Side::Crosses
        );
        assert_eq!(outline_side(&rect(5.0, 5.0, 6.0, 6.0), &[ring]), Side::Outside);
    }
}
