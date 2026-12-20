//! Labels (docs/naming.md, "Labels"): "<name>, <admin1>, <country>" with consecutive repeats
//! dropped, where <name> is the locality (style "locality") or the city (style "city"), each
//! falling back to the other; in a national or state park "<name>, <park>", or the park alone;
//! a template formats any field instead. Far offshore "Offshore, 15 km S of Toronto"; on water
//! "On Lake Ontario" ([`phrase`]).
//!
//! [`compose`] reads plain names, so the Python overrides' relabel composes with the same rule.

use crate::consts::{
    COMPASS_POINTS, PARK_LABEL_MAX_TIER, PARK_LABEL_SKIP_DESIGNATIONS, WATER_AIRBORNE_M, WATER_ON_WORD,
    WATER_OVER_HEIGHT_M, WATER_OVER_WORD, WATER_THE, WATER_THE_PREFIXES, WATER_THE_SUFFIXES, WATER_THE_TYPES,
};
use crate::naming::rules::same_name;

/// The place fields a label reads, in [`Fields::places`]' order (as `Result` has them, but for
/// admin3, added last so no index moves).
pub const PLACE_FIELDS: [&str; 9] = [
    "country",
    "admin1",
    "admin2",
    "city",
    "locality",
    "sublocality",
    "borough",
    "postal",
    "admin3",
];
pub const COUNTRY: usize = 0;
pub const ADMIN1: usize = 1;
pub const CITY: usize = 3;
pub const LOCALITY: usize = 4;

/// What a template may name besides the place fields.
const REGION: &str = "region";
const WITHIN: &str = "within";
const AIRPORT: &str = "airport";
const WATER: &str = "water";

/// A place field's name and point (a label leads with a city only where its point is in the park).
#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub struct Named<'a> {
    pub name: &'a str,
    pub point: Option<(f64, f64)>,
}

/// A park the point is in, as the label rule reads it.
#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub struct Park<'a> {
    pub name: &'a str,
    pub tier: Option<i64>,
    pub designation: Option<&'a str>,
    /// (south, west, north, east); west > east across the antimeridian
    pub bbox: Option<[f64; 4]>,
}

/// A Result's fields as a label reads them: None where a field is empty.
#[derive(Clone, Debug, Default)]
pub struct Fields<'a> {
    pub places: [Option<Named<'a>>; 9],
    /// the country's English name, whatever language the label is in
    pub country_en: Option<&'a str>,
    /// the first (smallest) region's name
    pub region: Option<&'a str>,
    /// the parks the point is in, most significant first
    pub within: Vec<Park<'a>>,
    pub airport: Option<&'a str>,
    pub water: Option<&'a str>,
}

#[derive(Clone, Debug, PartialEq, Eq)]
enum Piece {
    Text(String),
    /// a field of [`PLACE_FIELDS`] or a template-only name
    Field(String),
}

/// A label template: text with `{field}` placeholders; `{{` and `}}` stand for braces. A name
/// no field has formats as nothing.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Template(Vec<Piece>);

impl Template {
    /// The template `text`, or why it can't be one. Python's other format features (conversions
    /// `!r`, format specs `:>10`, attributes `.upper`, indexes `[0]`, positional fields `{}`) are
    /// refused.
    pub fn parse(text: &str) -> Result<Self, String> {
        let mut pieces = Vec::new();
        let mut literal = String::new();
        let mut chars = text.chars().peekable();
        while let Some(c) = chars.next() {
            match c {
                '{' if chars.peek() == Some(&'{') => {
                    chars.next();
                    literal.push('{');
                }
                '}' if chars.peek() == Some(&'}') => {
                    chars.next();
                    literal.push('}');
                }
                '}' => return Err(format!("label template {text:?}: a single '}}' (write '}}}}')")),
                '{' => {
                    let mut name = String::new();
                    loop {
                        match chars.next() {
                            Some('}') => break,
                            Some(c @ ('{' | '.' | '[' | ']' | '!' | ':')) => {
                                return Err(format!(
                                    "label template {text:?}: {c:?} in a field: only {{field}} \
                                     placeholders are supported (no conversions, format specs, \
                                     attributes or indexes)"
                                ));
                            }
                            Some(c) => name.push(c),
                            None => return Err(format!("label template {text:?}: an unclosed '{{'")),
                        }
                    }
                    if name.is_empty() || name.chars().all(|c| c.is_ascii_digit()) {
                        return Err(format!(
                            "label template {text:?}: positional fields are not supported, name one"
                        ));
                    }
                    if !literal.is_empty() {
                        pieces.push(Piece::Text(std::mem::take(&mut literal)));
                    }
                    pieces.push(Piece::Field(name));
                }
                c => literal.push(c),
            }
        }
        if !literal.is_empty() {
            pieces.push(Piece::Text(literal));
        }
        Ok(Self(pieces))
    }
}

/// How labels are composed (LabelSettings).
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Label {
    /// true: the locality leads ("locality"); false: the city ("city")
    pub by_locality: bool,
    /// a national or state park names the label (ignored with a template)
    pub parks: bool,
    pub template: Option<Template>,
}

impl Default for Label {
    fn default() -> Self {
        Self {
            by_locality: true,
            parks: true,
            template: None,
        }
    }
}

/// The label of a point on land (or in territorial waters).
pub fn compose(settings: &Label, f: &Fields<'_>) -> String {
    let (city, locality) = (f.places[CITY], f.places[LOCALITY]);
    let first = if settings.by_locality {
        (locality, city)
    } else {
        (city, locality)
    };
    if let Some(template) = &settings.template {
        return format(template, f);
    }
    if let Some(park) = label_park(&f.within).filter(|_| settings.parks) {
        // "Yosemite Valley, Yosemite National Park"
        return match park_local(first, &park) {
            Some(local) if !same_name(local.name, park.name) => format!("{}, {}", local.name, park.name),
            _ => park.name.to_string(),
        };
    }
    let name = first.0.or(first.1);
    let mut parts: Vec<&str> = Vec::with_capacity(3);
    let country = f.places[COUNTRY];
    // an admin 1 that is the whole country (Natural Earth's Antarctica, Gibraltar, Monaco) often has
    // only the English name where the country has the label's language: still a repeat
    let admin1 = f.places[ADMIN1].filter(|a| country.is_none() || Some(a.name) != f.country_en);
    for p in [name, admin1, country].into_iter().flatten() {
        if !p.name.is_empty() && parts.last() != Some(&p.name) {
            parts.push(p.name);
        }
    }
    parts.join(", ")
}

fn format(template: &Template, f: &Fields<'_>) -> String {
    let name = |i: usize| f.places[i].map_or("", |p| p.name);
    let value = |field: &str| -> &str {
        match field {
            "locality" if name(LOCALITY).is_empty() => name(CITY),
            "city" if name(CITY).is_empty() => name(LOCALITY),
            REGION => f.region.unwrap_or(""),
            WITHIN => f.within.first().map_or("", |p| p.name),
            AIRPORT => f.airport.unwrap_or(""),
            WATER => f.water.unwrap_or(""),
            _ => PLACE_FIELDS.iter().position(|&k| k == field).map_or("", name),
        }
    };
    let mut text = String::new();
    for piece in &template.0 {
        match piece {
            Piece::Text(t) => text.push_str(t),
            Piece::Field(k) => text.push_str(value(k)),
        }
    }
    let parts: Vec<&str> = text.split(',').map(str::trim).filter(|p| !p.is_empty()).collect();
    parts.join(", ")
}

/// The park a label names: the most significant park the point is in, if it is national or state
/// level and not of a designation that takes in whole towns (a national forest); else None.
pub fn label_park<'a>(within: &[Park<'a>]) -> Option<Park<'a>> {
    for park in within {
        match park.tier {
            Some(t) if t <= PARK_LABEL_MAX_TIER => {}
            _ => return None, // most significant first: nothing later qualifies
        }
        if !park
            .designation
            .is_some_and(|d| PARK_LABEL_SKIP_DESIGNATIONS.contains(&d))
        {
            return Some(*park);
        }
    }
    None
}

/// The place a park label leads with: the style's own field, else the other one when its point
/// lies in the park's box (a town far outside the park would mislead); None: the park alone.
fn park_local<'a>(names: (Option<Named<'a>>, Option<Named<'a>>), park: &Park<'_>) -> Option<Named<'a>> {
    if let Some(first) = names.0.filter(|p| !p.name.is_empty()) {
        return Some(first);
    }
    let second = names.1.filter(|p| !p.name.is_empty())?;
    let ((lat, lon), bbox) = (second.point?, park.bbox?);
    bbox_contains(bbox, lat, lon).then_some(second)
}

/// Whether a box (south, west, north, east; edges included) holds a point.
pub fn bbox_contains([south, west, north, east]: [f64; 4], lat: f64, lon: f64) -> bool {
    let in_lon = if west <= east {
        lon >= west && lon <= east
    } else {
        lon >= west || lon <= east
    };
    lat >= south && lat <= north && in_lon
}

/// "15 km", "8.4 km".
pub fn km_text(km: f64) -> String {
    if km >= 10.0 {
        format!("{km:.0} km")
    } else {
        format!("{km:.1} km")
    }
}

const COMPASS: [&str; COMPASS_POINTS] = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"];

/// The compass word of a bearing in degrees ("NE").
pub fn compass(bearing: f64) -> &'static str {
    let sector = (bearing.rem_euclid(360.0) / (360.0 / COMPASS_POINTS as f64)).round_ties_even();
    COMPASS[(sector as usize) % COMPASS_POINTS]
}

/// The opposite compass word ("SW" for "NE").
pub fn opposite(word: &str) -> &str {
    match COMPASS.iter().position(|&w| w == word) {
        Some(i) => COMPASS[(i + COMPASS_POINTS / 2) % COMPASS_POINTS],
        None => word,
    }
}

/// How a point relates to water it is on.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum OnWater {
    On,
    Over,
}

/// ON or OVER for a point `altitude_m` above mean sea level (NaN: not given) on water whose
/// surface is `surface_m` above it (NaN: unknown): OVER from WATER_OVER_HEIGHT_M above the
/// surface, or where the surface is unknown from WATER_AIRBORNE_M.
pub fn on_water(altitude_m: f64, surface_m: f64) -> OnWater {
    let over = if altitude_m.is_nan() {
        false
    } else if !surface_m.is_nan() {
        altitude_m - surface_m >= WATER_OVER_HEIGHT_M
    } else {
        altitude_m >= WATER_AIRBORNE_M
    };
    if over { OnWater::Over } else { OnWater::On }
}

/// "On Lake Tahoe", "On the North Atlantic Ocean", "Over Lake Ontario". `kind`: the water's
/// `type` ("ocean", "lake"; "" unknown).
pub fn phrase(how: OnWater, name: &str, kind: &str) -> String {
    let word = match how {
        OnWater::Over => WATER_OVER_WORD,
        OnWater::On => WATER_ON_WORD,
    };
    format!("{word} {}{name}", article(name, kind))
}

/// A water label ([`phrase`], with what may follow it) after override rules renamed something: None
/// when `label` isn't one naming the water (`name` now, or one of its `aliases`, where a rename
/// puts the old name). It still names the water, by its new name, whatever else was renamed.
pub fn rephrase(label: &str, name: &str, aliases: &[String]) -> Option<String> {
    let (word, rest) = label.split_once(' ')?;
    if word != WATER_ON_WORD && word != WATER_OVER_WORD {
        return None;
    }
    let the = format!("{WATER_THE} ");
    let after = |old: &str, article: &str| {
        let tail = rest.strip_prefix(article)?.strip_prefix(old)?;
        (!old.is_empty() && (tail.is_empty() || tail.starts_with(", "))).then_some(tail)
    };
    if after(name, "").or_else(|| after(name, &the)).is_some() {
        return Some(label.to_string());
    }
    aliases.iter().find_map(|old| {
        let (article, tail) = match (after(old, ""), after(old, &the)) {
            (Some(tail), _) => (article(name, ""), tail),
            (None, Some(tail)) if name.to_lowercase().starts_with(&the) => (String::new(), tail),
            (None, tail) => (the.clone(), tail?),
        };
        Some(format!("{word} {article}{name}{tail}"))
    })
}

/// "the " where English puts it before the name, else "".
fn article(name: &str, kind: &str) -> String {
    if name.to_lowercase().starts_with(&format!("{WATER_THE} ")) {
        return String::new();
    }
    if WATER_THE_TYPES.contains(&kind)
        || WATER_THE_SUFFIXES.iter().any(|s| name.ends_with(s))
        || WATER_THE_PREFIXES.iter().any(|s| name.starts_with(s))
    {
        return format!("{WATER_THE} ");
    }
    String::new()
}

/// The tzdb name of the nautical zone of a longitude: 15-degree bands centred on multiples of 15
/// degrees, UTC+n east (Etc/GMT-n: POSIX's inverted sign), a point on a band's edge going east,
/// clamped to UTC-12 .. UTC+12 at the antimeridian.
pub fn nautical_zone(lon: f64) -> String {
    let hours = ((lon + 7.5) / 15.0).floor().clamp(-12.0, 12.0) as i64;
    if hours == 0 {
        "Etc/GMT".to_string()
    } else {
        format!("Etc/GMT{:+}", -hours)
    }
}

/// Python's `round(x, 3)`: the nearest of the decimal numbers with 3 places, read back.
pub fn round3(x: f64) -> f64 {
    if !x.is_finite() {
        return x;
    }
    format!("{x:.3}").parse().unwrap_or(x)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn named(name: &str) -> Option<Named<'_>> {
        Some(Named { name, point: None })
    }

    fn fields<'a>(locality: Option<Named<'a>>, city: Option<Named<'a>>) -> Fields<'a> {
        let mut f = Fields::default();
        f.places[COUNTRY] = named("United States");
        f.places[ADMIN1] = named("New York");
        f.places[LOCALITY] = locality;
        f.places[CITY] = city;
        f
    }

    #[test]
    fn plain_labels_drop_repeats_and_fall_back() {
        let s = Label::default();
        assert_eq!(
            compose(&s, &fields(named("New York"), None)),
            "New York, United States"
        );
        assert_eq!(
            compose(&s, &fields(None, named("Brooklyn"))),
            "Brooklyn, New York, United States"
        );
        // an empty name leads to nothing (the first field that is set decides)
        assert_eq!(
            compose(&s, &fields(named(""), named("Brooklyn"))),
            "New York, United States"
        );
        // an admin 1 under the country's English name repeats it in any language
        let mut f = Fields::default();
        f.places[COUNTRY] = named("南极洲");
        f.places[ADMIN1] = named("Antarctica");
        assert_eq!(compose(&s, &f), "Antarctica, 南极洲");
        f.country_en = Some("Antarctica");
        assert_eq!(compose(&s, &f), "南极洲");
        f.places[COUNTRY] = None;
        assert_eq!(compose(&s, &f), "Antarctica");
        let city = Label {
            by_locality: false,
            ..Label::default()
        };
        assert_eq!(
            compose(&city, &fields(named("Queens"), named("New York City"))),
            "New York City, New York, United States"
        );
    }

    #[test]
    fn parks_name_the_label() {
        let mut f = fields(named("Yosemite Valley"), None);
        let park = Park {
            name: "Yosemite National Park",
            tier: Some(1),
            designation: None,
            bbox: Some([37.0, -120.0, 38.0, -119.0]),
        };
        f.within = vec![park];
        let s = Label::default();
        assert_eq!(compose(&s, &f), "Yosemite Valley, Yosemite National Park");
        f.places[LOCALITY] = None;
        assert_eq!(compose(&s, &f), "Yosemite National Park");
        f.places[CITY] = Some(Named {
            name: "Wawona",
            point: Some((37.5, -119.6)),
        });
        assert_eq!(compose(&s, &f), "Wawona, Yosemite National Park");
        f.places[CITY] = named("Yosemite national park");
        assert_eq!(compose(&s, &f), "Yosemite National Park");
        let plain = "Yosemite national park, New York, United States";
        f.within[0].designation = Some("National Forest");
        assert_eq!(compose(&s, &f), plain);
        f.within[0].designation = None;
        f.within[0].tier = Some(3);
        assert_eq!(compose(&s, &f), plain);
    }

    #[test]
    fn templates() {
        let t = |s: &str| Template::parse(s).unwrap();
        let mut f = fields(None, named("Toronto"));
        f.within = vec![Park {
            name: "High Park",
            ..Park::default()
        }];
        let s = |template| Label {
            template: Some(template),
            ..Label::default()
        };
        assert_eq!(
            compose(&s(t("{locality} ({country})")), &f),
            "Toronto (United States)"
        );
        assert_eq!(
            compose(&s(t("{within}, {borough}, , {nothing}, {admin1}")), &f),
            "High Park, New York"
        );
        assert_eq!(compose(&s(t("{{{city}}}")), &f), "{Toronto}");
        for bad in [
            "{city!r}",
            "{city:>9}",
            "{city.upper}",
            "{city[0]}",
            "{}",
            "{0}",
            "{city",
            "a}b",
        ] {
            assert!(Template::parse(bad).is_err(), "{bad}");
        }
    }

    #[test]
    fn words_and_zones() {
        assert_eq!(compass(0.0), "N");
        assert_eq!(compass(22.5), "N"); // half to even, as NumPy's rint
        assert_eq!(compass(67.5), "E");
        assert_eq!(compass(359.0), "N");
        assert_eq!(opposite("NE"), "SW");
        assert_eq!(km_text(15.4), "15 km");
        assert_eq!(km_text(8.44), "8.4 km");
        let zones: Vec<String> = [0.0, 150.0, -150.0, 179.9, -179.9, 7.5, -7.6]
            .into_iter()
            .map(nautical_zone)
            .collect();
        assert_eq!(
            zones,
            [
                "Etc/GMT",
                "Etc/GMT-10",
                "Etc/GMT+10",
                "Etc/GMT-12",
                "Etc/GMT+12",
                "Etc/GMT-1",
                "Etc/GMT+1"
            ]
        );
        assert_eq!(
            phrase(OnWater::On, "North Atlantic Ocean", "ocean"),
            "On the North Atlantic Ocean"
        );
        assert_eq!(phrase(OnWater::Over, "Lake Ontario", "lake"), "Over Lake Ontario");
        assert_eq!(phrase(OnWater::On, "The Solent", "strait"), "On The Solent");
        assert_eq!(on_water(f64::NAN, 75.0), OnWater::On);
        assert_eq!(on_water(1_997.0, 1_897.0), OnWater::Over);
        assert_eq!(on_water(5_000.0, f64::NAN), OnWater::On);
        assert_eq!(on_water(9_000.0, f64::NAN), OnWater::Over);
        assert_eq!(round3(1.23456), 1.235);
        assert_eq!(round3(2.0004999), 2.0);
    }
}
