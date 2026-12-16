//! The reference tables: countries (ISO 3166-1 codes, short names, aliases), the subdivisions of
//! the countries location text names most (US, CA, IN, GB, FR), metro and vernacular regions,
//! other names of cities and countries, and the small conventions search reads by.
//!
//! They are the Python package's (`placewise.constants.countries` and the constants search
//! reads), written by `python -m placewise.tools.reference` to `data/reference.json` and embedded
//! here, so every client answers from the same tables without being handed them. Name maps come
//! as Python builds them (keyed by [`crate::text::key`], the winner of a shared key already
//! chosen), so no rule for which name wins lives on this side.

use std::collections::{BTreeMap, BTreeSet};
use std::sync::OnceLock;

use serde_json::Value;

use crate::text::key;

/// The tables as written by `placewise.tools.reference`.
pub const JSON: &str = include_str!("../data/reference.json");

/// One ISO 3166-1 country.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Country {
    pub alpha2: String,
    pub alpha3: String,
    /// Three digits, zero padded.
    pub numeric: String,
    /// The English short name in natural order ("United States", "South Korea").
    pub name: String,
    pub aliases: Vec<String>,
}

/// One subdivision (admin1) of a country with a table: its code (the ISO 3166-2 suffix, the
/// USPS code), name and aliases, and its table's other fields (`kind`, `fips`, `departments` ...).
#[derive(Debug, Clone, PartialEq)]
pub struct Subregion {
    pub code: String,
    pub name: String,
    pub aliases: Vec<String>,
    pub extra: serde_json::Map<String, Value>,
}

/// A country's subdivisions.
#[derive(Debug, Clone, Default)]
pub struct Subregions {
    pub records: Vec<Subregion>,
    by_code: BTreeMap<String, usize>,
    /// Every name and alias's key -> code (the module's `BY_NAME`).
    pub by_name: BTreeMap<String, String>,
}

impl Subregions {
    /// The subdivision with this code.
    pub fn by_code(&self, code: &str) -> Option<&Subregion> {
        self.by_code.get(code).map(|&i| &self.records[i])
    }

    /// The code a name's key means (`BY_NAME[key]`).
    pub fn by_name(&self, k: &str) -> Option<&str> {
        self.by_name.get(k).map(String::as_str)
    }

    /// The module's `lookup`: the code for a code, name or alias, in any case.
    pub fn lookup(&self, text: &str) -> Option<&str> {
        let k = key(text);
        let upper = k.to_uppercase();
        if let Some(s) = self.by_code(&upper) {
            return Some(&s.code);
        }
        self.by_name(&k)
    }
}

/// A metro or vernacular region ("GTA", "SF Bay Area").
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Metro {
    /// Stable id ("region:gta"), may be empty.
    pub id: String,
    /// Short name ("GTA").
    pub key: String,
    pub name: String,
    pub country: String,
    pub admin1: Vec<String>,
    pub aliases: Vec<String>,
    /// Other names of member cities -> the preferred name, in the table's order.
    pub city_aliases: Vec<(String, String)>,
    /// Member cities -> admin1, in the table's order.
    pub cities: Vec<(String, String)>,
}

/// Another name of a city ("YYZ", "Philly") and the name placewise prefers.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct CityAlias {
    pub alias: String,
    pub city: String,
    pub admin1: Option<String>,
    pub country: String,
    /// The short name ([`Metro::key`]) of the metro the table names, if any.
    pub metro: Option<String>,
    /// code, short, colloquial, former, exonym, name.
    pub kind: String,
    /// "city" or "code" (a code keeps its own meaning alone).
    pub reads_as: String,
}

/// One place a shared city name can mean, with its prior weight.
#[derive(Debug, Clone, PartialEq)]
pub struct Candidate {
    pub country: String,
    pub admin1: Option<String>,
    pub admin1_name: Option<String>,
    pub weight: f64,
}

/// A name that is both an admin1 of one country and a country itself ("Georgia").
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct NameClash {
    pub admin1: String,
    pub admin1_country: String,
    pub country: String,
    pub country_cities: Vec<String>,
}

/// Every table.
#[derive(Debug, Clone, Default)]
pub struct Reference {
    pub countries: Vec<Country>,
    by_alpha2: BTreeMap<String, usize>,
    by_alpha3: BTreeMap<String, usize>,
    by_numeric: BTreeMap<String, usize>,
    /// Every country name and alias's key -> alpha-2 (`countries.BY_NAME`).
    pub country_by_name: BTreeMap<String, String>,
    /// Alpha-2 -> its subdivisions (US, CA, IN, GB, FR).
    pub subregions: BTreeMap<String, Subregions>,
    pub metros: Vec<Metro>,
    /// In the table's order.
    pub city_aliases: Vec<CityAlias>,
    /// Former names of countries -> alpha-2, in the table's order ("Zaire" -> CD).
    pub country_aliases: Vec<(String, String)>,
    /// Bare city names several places share, in the table's order.
    pub ambiguous_cities: Vec<(String, Vec<Candidate>)>,
    pub name_clashes: Vec<(String, NameClash)>,
    /// Alpha-3 codes read as countries in any case ("usa").
    pub alpha3_any_case: BTreeSet<String>,
    /// Short forms read as countries in lower case ("uk").
    pub lowercase_short_forms: BTreeSet<String>,
    /// US and Canadian codes also read as countries.
    pub state_codes_also_countries: BTreeSet<String>,
    /// Names with "and" in them that " and " must not split.
    pub and_names: Vec<String>,
    /// The kinds of place, in their index order (`constants.names.PLACE_KINDS`).
    pub place_kinds: Vec<String>,
    /// Other words for kinds ("city" -> locality), in the table's order.
    pub kind_aliases: Vec<(String, String)>,
    /// Names that only say what kind of land a park is, case-folded
    /// (`constants.parks.GENERIC_NAMES`).
    pub generic_park_names: BTreeSet<String>,
}

impl Reference {
    /// The embedded tables, parsed once.
    pub fn get() -> &'static Reference {
        static TABLES: OnceLock<Reference> = OnceLock::new();
        TABLES.get_or_init(|| Self::parse(JSON).expect("the embedded reference tables parse"))
    }

    /// Tables from `placewise.tools.reference`'s JSON.
    pub fn parse(json: &str) -> Result<Self, String> {
        let v: Value = serde_json::from_str(json).map_err(|e| e.to_string())?;
        let mut t = Reference::default();
        for c in arr(&v, "countries")? {
            let c = c.as_array().ok_or("a country is a list")?;
            t.countries.push(Country {
                alpha2: s(&c[0])?,
                alpha3: s(&c[1])?,
                numeric: s(&c[2])?,
                name: s(&c[3])?,
                aliases: strs(&c[4])?,
            });
        }
        for (i, c) in t.countries.iter().enumerate() {
            t.by_alpha2.insert(c.alpha2.clone(), i);
            t.by_alpha3.insert(c.alpha3.clone(), i);
            t.by_numeric.insert(c.numeric.clone(), i);
        }
        t.country_by_name = map(&v["country_by_name"])?;
        let subs = v["subregions"].as_object().ok_or("subregions")?;
        for (cc, table) in subs {
            let mut out = Subregions::default();
            for r in arr(table, "records")? {
                let mut extra = r.as_object().ok_or("a subregion is an object")?.clone();
                let code = s(&extra.remove("code").unwrap_or_default())?;
                let name = s(&extra.remove("name").unwrap_or_default())?;
                let aliases = strs(&extra.remove("aliases").unwrap_or_default())?;
                out.by_code.insert(code.clone(), out.records.len());
                out.records.push(Subregion {
                    code,
                    name,
                    aliases,
                    extra,
                });
            }
            out.by_name = map(&table["by_name"])?;
            t.subregions.insert(cc.clone(), out);
        }
        for m in arr(&v, "metros")? {
            t.metros.push(Metro {
                id: s(&m["id"])?,
                key: s(&m["key"])?,
                name: s(&m["name"])?,
                country: s(&m["country"])?,
                admin1: strs(&m["admin1"])?,
                aliases: strs(&m["aliases"])?,
                city_aliases: pairs(&m["city_aliases"])?,
                cities: pairs(&m["cities"])?,
            });
        }
        for a in arr(&v, "city_aliases")? {
            let a = a.as_array().ok_or("a city alias is a list")?;
            t.city_aliases.push(CityAlias {
                alias: s(&a[0])?,
                city: s(&a[1])?,
                admin1: opt(&a[2])?,
                country: s(&a[3])?,
                metro: opt(&a[4])?,
                kind: s(&a[5])?,
                reads_as: s(&a[6])?,
            });
        }
        t.country_aliases = pairs(&v["country_aliases"])?;
        for e in arr(&v, "ambiguous_cities")? {
            let mut cands = Vec::new();
            for c in e[1].as_array().ok_or("candidates")? {
                cands.push(Candidate {
                    country: s(&c[0])?,
                    admin1: opt(&c[1])?,
                    admin1_name: opt(&c[2])?,
                    weight: c[3].as_f64().ok_or("a weight")?,
                });
            }
            t.ambiguous_cities.push((s(&e[0])?, cands));
        }
        for e in arr(&v, "name_clashes")? {
            t.name_clashes.push((
                s(&e[0])?,
                NameClash {
                    admin1: s(&e[1])?,
                    admin1_country: s(&e[2])?,
                    country: s(&e[3])?,
                    country_cities: strs(&e[4])?,
                },
            ));
        }
        t.alpha3_any_case = strs(&v["alpha3_any_case"])?.into_iter().collect();
        t.lowercase_short_forms = strs(&v["lowercase_short_forms"])?.into_iter().collect();
        t.state_codes_also_countries = strs(&v["state_codes_also_countries"])?.into_iter().collect();
        t.and_names = strs(&v["and_names"])?;
        t.place_kinds = strs(&v["place_kinds"])?;
        t.kind_aliases = pairs(&v["kind_aliases"])?;
        t.generic_park_names = strs(&v["generic_park_names"])?.into_iter().collect();
        Ok(t)
    }

    /// The country with this alpha-2 code.
    pub fn by_alpha2(&self, code: &str) -> Option<&Country> {
        self.by_alpha2.get(code).map(|&i| &self.countries[i])
    }

    /// The country with this alpha-3 code.
    pub fn by_alpha3(&self, code: &str) -> Option<&Country> {
        self.by_alpha3.get(code).map(|&i| &self.countries[i])
    }

    /// The country with this numeric code (three digits).
    pub fn by_numeric(&self, code: &str) -> Option<&Country> {
        self.by_numeric.get(code).map(|&i| &self.countries[i])
    }

    /// `constants.countries.lookup`: the alpha-2 code for an alpha-2 or alpha-3 code, name or
    /// alias, in any case ("CA", "CAN", "Canada", "U.S.").
    pub fn country_code(&self, text: &str) -> Option<&str> {
        let k = key(text);
        let upper: String = k.to_uppercase().chars().filter(|&c| c != ' ').collect();
        let n = upper.chars().count();
        if n == 2
            && let Some(c) = self.by_alpha2(&upper)
        {
            return Some(&c.alpha2);
        }
        if n == 3
            && let Some(c) = self.by_alpha3(&upper)
        {
            return Some(&c.alpha2);
        }
        self.country_by_name.get(&k).map(String::as_str)
    }

    /// `placewise.world.country`: the country a code (alpha-2, alpha-3 or numeric), name or alias
    /// means, in any case.
    pub fn country(&self, text: &str) -> Option<&Country> {
        let text = crate::text::strip(text);
        if !text.is_empty() && text.chars().all(crate::text::is_digit) {
            let width = 3usize.saturating_sub(crate::text::chars(text));
            return self.by_numeric(&format!("{}{text}", "0".repeat(width)));
        }
        self.country_code(text).and_then(|c| self.by_alpha2(c))
    }

    /// A country's subdivisions, for the countries with a table.
    pub fn subregions(&self, alpha2: &str) -> Option<&Subregions> {
        self.subregions.get(alpha2)
    }

    /// `engine._nearby.parks.generic_name`: whether a park's name only says what kind of land
    /// it is ("Open Space", "Unknown Park"): case and accents ignored, spaces squashed.
    pub fn generic_park(&self, name: &str) -> bool {
        use crate::text::{casefold, fold, words};
        let text = if name.is_ascii() {
            name.to_string()
        } else {
            fold(name)
        };
        let spaced = words(&text).collect::<Vec<_>>().join(" ");
        self.generic_park_names.contains(&casefold(&spaced))
    }

    /// The PLACE_KINDS index of a kind or one of its other words ("city", "Ski Area").
    pub fn kind_index(&self, text: &str) -> Option<usize> {
        let v = crate::text::strip(text).to_lowercase().replace(' ', "_");
        let v = self
            .kind_aliases
            .iter()
            .find(|(k, _)| *k == v)
            .map_or(v.as_str(), |(_, to)| to.as_str());
        self.place_kinds.iter().position(|k| k == v)
    }
}

fn s(v: &Value) -> Result<String, String> {
    v.as_str()
        .map(str::to_string)
        .ok_or_else(|| format!("{v} is not a string"))
}

fn opt(v: &Value) -> Result<Option<String>, String> {
    if v.is_null() { Ok(None) } else { s(v).map(Some) }
}

fn strs(v: &Value) -> Result<Vec<String>, String> {
    v.as_array().ok_or("a list of strings")?.iter().map(s).collect()
}

fn arr<'v>(v: &'v Value, name: &str) -> Result<&'v Vec<Value>, String> {
    v[name].as_array().ok_or_else(|| format!("{name} is not a list"))
}

fn pairs(v: &Value) -> Result<Vec<(String, String)>, String> {
    v.as_array()
        .ok_or("a list of pairs")?
        .iter()
        .map(|p| Ok((s(&p[0])?, s(&p[1])?)))
        .collect()
}

fn map(v: &Value) -> Result<BTreeMap<String, String>, String> {
    v.as_object()
        .ok_or("a map")?
        .iter()
        .map(|(k, v)| Ok((k.clone(), s(v)?)))
        .collect()
}

#[cfg(test)]
mod tests {
    use super::Reference;

    #[test]
    fn tables_parse() {
        let t = Reference::get();
        assert_eq!(t.countries.len(), 249);
        assert_eq!(t.country_code("U.S."), Some("US"));
        assert_eq!(t.country_code("can"), Some("CA"));
        assert_eq!(t.country_code("Canada"), Some("CA"));
        assert_eq!(t.country_code("Atlantis"), None);
        assert_eq!(t.country("124").map(|c| c.alpha2.as_str()), Some("CA"));
        assert_eq!(t.country("8").map(|c| c.alpha2.as_str()), Some("AL"));
        assert_eq!(t.by_alpha2("US").map(|c| c.name.as_str()), Some("United States"));
        let us = t.subregions("US").unwrap();
        assert_eq!(us.lookup("N.Y."), Some("NY"));
        assert_eq!(us.lookup("tx"), Some("TX"));
        assert_eq!(us.by_code("CA").unwrap().extra["kind"], "state");
        assert_eq!(
            t.kind_index("city"),
            t.place_kinds.iter().position(|k| k == "locality")
        );
        assert_eq!(
            t.kind_index("Ski Area"),
            t.place_kinds.iter().position(|k| k == "ski_area")
        );
        assert!(t.metros.iter().any(|m| m.id == "region:gta"));
        assert!(t.generic_park("Open  Space") && t.generic_park("UNKNOWN PARK"));
        assert!(!t.generic_park("Yosemite National Park") && !t.generic_park(""));
    }
}
