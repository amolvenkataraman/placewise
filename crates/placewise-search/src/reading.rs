//! What a text names, by the reference tables (`placewise_engine::reference`): the states,
//! provinces and countries a location part reads as (the port of
//! `placewise.text.parse.readings`), other names of cities and countries, and the metro and
//! vernacular regions (`placewise.text.metros`). Search's [`crate::Host`] answers from these
//! unless an application overrides them.

use std::collections::BTreeMap;
use std::sync::OnceLock;

use placewise_engine::reference::{CityAlias, Metro, Reference};
use placewise_engine::text::{chars, city_key, is_space, key};
use unicode_general_category::{GeneralCategory as G, get_general_category};

/// One reading of a location part: a country, or an admin1 of it.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Reading {
    pub country: String,
    pub admin1: Option<String>,
    /// Read from a name ("Ontario"), not a code ("ON").
    pub by_name: bool,
    /// An Indian state code, only good with India in sight.
    pub india_code: bool,
}

impl Reading {
    fn new(country: &str, admin1: Option<&str>) -> Self {
        Self {
            country: country.to_string(),
            admin1: admin1.map(str::to_string),
            by_name: false,
            india_code: false,
        }
    }

    fn by_name(mut self, yes: bool) -> Self {
        self.by_name = yes;
        self
    }
}

/// `str.isalpha()`: non-empty, every character a letter (general category L*).
pub fn is_alpha(s: &str) -> bool {
    !s.is_empty()
        && s.chars().all(|c| {
            matches!(
                get_general_category(c),
                G::UppercaseLetter
                    | G::LowercaseLetter
                    | G::TitlecaseLetter
                    | G::ModifierLetter
                    | G::OtherLetter
            )
        })
}

/// Every state, province or country a location part can mean, likeliest first:
/// "CA" -> US-CA, then Canada. Three-letter country codes count in capitals ("CAN"), or in any
/// case for the few the tables list ("usa").
pub fn readings(text: &str) -> Vec<Reading> {
    let letters: String = text.chars().filter(char::is_ascii_alphabetic).collect();
    let upper = !letters.is_empty() && letters.chars().all(|c| c.is_ascii_uppercase());
    readings_as(text, upper)
}

/// [`readings`] as (country, admin1) pairs.
pub fn reading_pairs(text: &str) -> Vec<(String, Option<String>)> {
    readings(text)
        .into_iter()
        .map(|r| (r.country, r.admin1))
        .collect()
}

/// [`readings`] with the text taken as written in capitals or not (`upper`), as the location
/// parser decides it for a part of a longer text.
pub fn readings_as(text: &str, upper: bool) -> Vec<Reading> {
    let t = Reference::get();
    let k = key(text);
    if k.is_empty() {
        return Vec::new();
    }
    let n = chars(&k);
    let sub = |cc: &str| t.subregions(cc);
    let has_code = |cc: &str, code: &str| sub(cc).is_some_and(|s| s.by_code(code).is_some());
    let by_name = |cc: &str| sub(cc).and_then(|s| s.by_name(&k)).map(str::to_string);
    let mut found = Vec::new();
    let code = (n == 2 && is_alpha(&k)).then(|| k.to_uppercase());
    if let Some(code) = &code {
        if has_code("US", code) {
            found.push(Reading::new("US", Some(code)));
        }
        let is_admin = has_code("US", code) || has_code("CA", code);
        if t.by_alpha2(code).is_some() && (!is_admin || t.state_codes_also_countries.contains(code)) {
            found.push(Reading::new(code, None));
        }
        if has_code("CA", code) {
            found.push(Reading::new("CA", Some(code)));
        }
    } else if n == 3 && is_alpha(&k) {
        let three = k.to_uppercase();
        if upper && has_code("GB", &three) {
            found.push(Reading::new("GB", Some(&three)));
        }
        if upper && has_code("FR", &three) && t.by_alpha3(&three).is_none() {
            found.push(Reading::new("FR", Some(&three)));
        }
        if let Some(c) = t.by_alpha3(&three)
            && (upper || t.alpha3_any_case.contains(&three))
        {
            found.push(Reading::new(&c.alpha2, None));
        }
    }
    for (cc, short_ok) in [
        ("US", true),
        ("CA", true),
        ("IN", false),
        ("GB", false),
        ("FR", false),
    ] {
        if let Some(code) = by_name(cc)
            && (short_ok || n > 3)
        {
            found.push(Reading::new(cc, Some(&code)).by_name(n > 3));
        }
    }
    let country = t.country_by_name.get(&k);
    match country {
        Some(c) if !(n <= 3 && is_alpha(&k) && !upper) => found.push(Reading::new(c, None).by_name(n > 3)),
        Some(c) if t.lowercase_short_forms.contains(&k) => found.push(Reading::new(c, None)),
        Some(_) => {}
        None if n > 3 => {
            if let Some(former) = country_alias(&k) {
                found.push(Reading::new(former, None).by_name(true));
            }
        }
        None => {}
    }
    if let Some(code) = &code
        && let Some(state) = sub("IN").and_then(|s| s.lookup(code))
    {
        let mut r = Reading::new("IN", Some(state));
        r.india_code = true;
        found.push(r);
    }
    if text.trim_end_matches(is_space).ends_with('.') && n > 2 {
        // "Ind." is Indiana's abbreviation, "IND" India: admin1 readings first (a stable sort)
        found.sort_by_key(|r| r.admin1.is_none());
    }
    let mut out: Vec<Reading> = Vec::with_capacity(found.len());
    for r in found {
        if !out.iter().any(|o| o.country == r.country && o.admin1 == r.admin1) {
            out.push(r);
        }
    }
    out
}

/// The metros and city aliases, indexed by `city_key` as `placewise.text.metros` indexes them.
struct Index {
    /// Every metro's short name, name and alias -> the metro.
    by_name: BTreeMap<String, usize>,
    /// Every other name of a city -> the alias (and the metro listing the city).
    by_city_alias: BTreeMap<String, (CityAlias, Option<usize>)>,
}

fn index() -> &'static Index {
    static INDEX: OnceLock<Index> = OnceLock::new();
    INDEX.get_or_init(|| {
        let t = Reference::get();
        let mut by_name = BTreeMap::new();
        let mut by_city_alias = BTreeMap::new();
        let mut by_city: BTreeMap<(String, String, String), usize> = BTreeMap::new();
        for (i, m) in t.metros.iter().enumerate() {
            for name in [&m.key, &m.name].into_iter().chain(&m.aliases) {
                by_name.insert(city_key(name), i);
            }
            for (alias, city) in &m.city_aliases {
                let a = CityAlias {
                    alias: alias.clone(),
                    city: city.clone(),
                    admin1: admin1_of(m, city),
                    country: m.country.clone(),
                    metro: Some(m.key.clone()),
                    kind: String::new(),
                    reads_as: "city".into(),
                };
                by_city_alias.insert(city_key(alias), (a, Some(i)));
            }
            for (city, code) in &m.cities {
                by_city.insert((city_key(city), m.country.clone(), code.clone()), i);
            }
        }
        let by_key: BTreeMap<&str, usize> = t
            .metros
            .iter()
            .enumerate()
            .map(|(i, m)| (m.key.as_str(), i))
            .collect();
        for entry in &t.city_aliases {
            let metro = match &entry.metro {
                Some(k) => by_key.get(k.as_str()).copied(),
                None => entry.admin1.as_ref().and_then(|a1| {
                    by_city
                        .get(&(city_key(&entry.city), entry.country.clone(), a1.clone()))
                        .copied()
                }),
            };
            let mut a = entry.clone();
            if let Some(m) = metro {
                a.metro = Some(t.metros[m].key.clone());
            }
            by_city_alias.insert(city_key(&entry.alias), (a, metro));
        }
        Index {
            by_name,
            by_city_alias,
        }
    })
}

/// `Metro.admin1_of`: the admin1 of the first member city with this name's key.
fn admin1_of(m: &Metro, city: &str) -> Option<String> {
    let k = city_key(city);
    m.cities
        .iter()
        .find(|(c, _)| city_key(c) == k)
        .map(|(_, code)| code.clone())
}

/// The metro a name or alias means ("Greater Toronto Area", "gtha", "S.F. Bay Area").
pub fn metro(text: &str) -> Option<&'static Metro> {
    if text.is_empty() {
        return None;
    }
    index()
        .by_name
        .get(&city_key(text))
        .map(|&i| &Reference::get().metros[i])
}

/// The id of the curated region a name means (GTA: "region:gta").
pub fn region_id(text: &str) -> Option<&'static str> {
    metro(text).map(|m| m.id.as_str()).filter(|id| !id.is_empty())
}

/// Any other name of a city, codes that keep their own meaning included ("CAN" -> Guangzhou).
pub fn any_alias(text: &str) -> Option<&'static CityAlias> {
    if text.is_empty() {
        return None;
    }
    index().by_city_alias.get(&city_key(text)).map(|(a, _)| a)
}

/// Another name of a city ("NYC", "Bangalore", "SF", "PDX"); codes that keep their own meaning
/// alone ("CAN" is Canada) are left out.
pub fn city_alias(text: &str) -> Option<&'static CityAlias> {
    any_alias(text).filter(|a| a.reads_as != "code")
}

/// The alpha-2 code of a country's former name ("Zaire" -> CD).
pub fn country_alias(text: &str) -> Option<&'static str> {
    if text.is_empty() {
        return None;
    }
    static ALIASES: OnceLock<BTreeMap<String, String>> = OnceLock::new();
    let map = ALIASES.get_or_init(|| {
        Reference::get()
            .country_aliases
            .iter()
            .map(|(a, c)| (city_key(a), c.clone()))
            .collect()
    });
    map.get(&city_key(text)).map(String::as_str)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn pairs(text: &str) -> Vec<(String, Option<String>)> {
        reading_pairs(text)
    }

    fn p(cc: &str, a1: Option<&str>) -> (String, Option<String>) {
        (cc.to_string(), a1.map(str::to_string))
    }

    #[test]
    fn readings_follow_the_python_rules() {
        assert_eq!(pairs("CA"), [p("US", Some("CA")), p("CA", None)]);
        assert_eq!(pairs("ON"), [p("CA", Some("ON"))]);
        assert_eq!(pairs("IL"), [p("US", Some("IL")), p("IL", None)]);
        assert_eq!(pairs("CAN"), [p("CA", None)]);
        assert_eq!(pairs("can"), [p("CA", None)]);
        assert_eq!(pairs("sgp"), [p("SG", None)]);
        assert_eq!(pairs("Ontario"), [p("CA", Some("ON"))]);
        assert_eq!(pairs("Ceylon"), [p("LK", None)]);
        assert_eq!(pairs("Ind."), [p("US", Some("IN")), p("IN", None)]);
        assert!(pairs("Toronto").is_empty());
        assert!(pairs("").is_empty());
        let ka = readings("KA");
        assert!(ka.iter().any(|r| r.country == "IN" && r.india_code));
    }

    #[test]
    fn aliases_and_metros() {
        let bombay = city_alias("Bombay").unwrap();
        assert_eq!((bombay.city.as_str(), bombay.country.as_str()), ("Mumbai", "IN"));
        assert_eq!(region_id("GTA"), Some("region:gta"));
        assert_eq!(region_id("gtha"), Some("region:gta"));
        assert!(region_id("Toronto").is_none());
        assert_eq!(country_alias("Zaire"), Some("CD"));
        assert!(any_alias("TUN").is_some() && city_alias("TUN").is_none());
    }
}
