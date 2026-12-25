//! Result.matches: for each place field, whether the point is inside the place or the place is a
//! fallback chosen by distance or score, and how far (docs/naming.md, "How each name was found").
//!
//! Read off the rule each field's source names ("usa/places:polygon", "world/cities:score"):
//! MATCH_WITHIN_RULES put the point inside the place (distance 0); "offshore" is a country or
//! state whose territorial sea holds it; every other rule is a fallback, `near` at the
//! great-circle km to the place's point. A polygon taken across a shore gap (rule "nearest") and a
//! place known only by its outline are measured to their bounding box; None where the box holds
//! the point but the outline doesn't, so the distance isn't known.

use placewise_pack::sphere::haversine_km;
use placewise_pack::{Container, Error};

use super::label::{CITY, LOCALITY, PLACE_FIELDS, round3};
use super::places::{Facts, PlaceRef};
use super::{Relation, Sources};
use crate::answer::Rule;
use crate::consts::MATCH_WITHIN_RULES;

/// A field's match: its index in [`PLACE_FIELDS`], the relation and the km (None: unknown).
pub type Match = (usize, Relation, Option<f64>);

/// The matches of a point's place fields. `city_km`: how far a naming rule measured the city
/// given outside it (a metro's principal city), used instead of the box estimate; `town_km`: how
/// far the point is from the municipal unit that named its locality and city, off its shore (None:
/// in it, or no such unit).
pub fn matches<C: Container>(
    facts: &Facts<'_, C>,
    fields: &[Option<PlaceRef>; 9],
    sources: &Sources,
    lat: f64,
    lon: f64,
    city_km: Option<f64>,
    town_km: Option<f64>,
) -> Result<Vec<Match>, Error> {
    let mut out = Vec::new();
    for (k, field) in PLACE_FIELDS.iter().enumerate() {
        let Some(place) = fields[k] else { continue };
        let Some((layer, rule)) = sources.get(field).and_then(|s| s.rsplit_once(':')) else {
            continue;
        };
        if layer.is_empty() {
            continue;
        }
        if let Some(km) = town_km.filter(|_| k == CITY || k == LOCALITY) {
            out.push((k, Relation::Near, Some(round3(km))));
            continue;
        }
        if MATCH_WITHIN_RULES.contains(&rule) {
            out.push((k, Relation::Within, Some(0.0)));
            continue;
        }
        let relation = if rule == Rule::Offshore.as_str() {
            Relation::Offshore
        } else {
            Relation::Near
        };
        let km = match city_km {
            Some(km) if k == CITY => Some(round3(km)),
            _ => distance(facts, place, rule == Rule::Nearest.as_str(), lat, lon)?,
        };
        out.push((k, relation, km));
    }
    Ok(out)
}

fn distance<C: Container>(
    facts: &Facts<'_, C>,
    place: PlaceRef,
    nearest: bool,
    lat: f64,
    lon: f64,
) -> Result<Option<f64>, Error> {
    let bbox = facts.bbox(place)?;
    if let Some((plat, plon)) = facts.point(place)? {
        if !(nearest && bbox.is_some()) {
            return Ok(Some(round3(haversine_km(lat, lon, plat, plon))));
        }
    }
    let Some(bbox) = bbox else { return Ok(None) };
    let km = box_km(bbox, lat, lon);
    Ok((km > 0.0).then(|| round3(km)))
}

/// km from a point to the nearest point of a box (0 inside it).
fn box_km([south, west, north, east]: [f64; 4], lat: f64, lon: f64) -> f64 {
    let near_lat = lat.max(south).min(north);
    let inside_lon = if west > east {
        lon >= west || lon <= east
    } else {
        west <= lon && lon <= east
    };
    if inside_lon {
        return haversine_km(lat, lon, near_lat, lon);
    }
    let (a, b) = (
        haversine_km(lat, lon, near_lat, west),
        haversine_km(lat, lon, near_lat, east),
    );
    if b < a { b } else { a }
}
