//! The resolver's input (docs/pack-planning.md, "Resolver"): what a caller wants, validated and
//! put in a canonical order, and the two matching rules every selection uses: does a pack touch a
//! region, and does a pack's language tag answer a requested one.

use std::cmp::Ordering;

use serde_json::{Value, json};

use super::index::{COVERS_WORLD, IndexPack, NAMES, WORLDVIEW};
use super::{ResolveError, quote};

/// The languages people use there: always in the location packs, never a names pack.
pub const LOCAL: &str = "local";
pub const DE_FACTO: &str = "de_facto";
pub const DEFAULT_KINDS: [&str; 2] = ["base", "country"];

/// A region: `*`, an ISO 3166-1 alpha-2 or ISO 3166-2 code, or a bbox (south, west, north,
/// east; west > east crosses 180°).
#[derive(Clone, Debug, PartialEq)]
pub enum Region {
    Code(String),
    BBox([f64; 4]),
}

impl Region {
    /// The region as reasons and gaps name it: the code, or `bbox s,w,n,e` (each as Python's
    /// `{:g}` writes it).
    pub fn describe(&self) -> String {
        match self {
            Self::Code(c) => c.clone(),
            Self::BBox(b) => {
                let parts: Vec<String> = b.iter().map(|v| fmt_g(*v)).collect();
                format!("bbox {}", parts.join(","))
            }
        }
    }

    fn to_json(&self) -> Value {
        match self {
            Self::Code(c) => json!(c),
            Self::BBox(b) => json!(b),
        }
    }

    /// Codes before boxes; codes by name, boxes by their numbers.
    pub(crate) fn order(&self, other: &Self) -> Ordering {
        match (self, other) {
            (Self::Code(a), Self::Code(b)) => a.cmp(b),
            (Self::Code(_), Self::BBox(_)) => Ordering::Less,
            (Self::BBox(_), Self::Code(_)) => Ordering::Greater,
            (Self::BBox(a), Self::BBox(b)) => a
                .iter()
                .zip(b)
                .map(|(x, y)| x.total_cmp(y))
                .find(|o| o.is_ne())
                .unwrap_or(Ordering::Equal),
        }
    }
}

/// What a caller wants. `regions`: none means only world-wide packs. `languages`: BCP-47 tags and
/// `local`, in the caller's order. `kinds`: location pack kinds (names and worldview packs follow
/// from languages and worldviews). `region_languages`: the operator's per-region overrides (IN-TN
/// -> ta, en), which need their names too. `share_alike`: opt in to share-alike (`-sa`, ODbL)
/// packs (data.share_alike); without it none is ever chosen.
#[derive(Clone, Debug, PartialEq)]
pub struct Preferences {
    pub languages: Vec<String>,
    pub regions: Vec<Region>,
    pub worldviews: Vec<String>,
    pub kinds: Vec<String>,
    pub region_languages: Vec<(String, Vec<String>)>,
    pub share_alike: bool,
}

impl Default for Preferences {
    fn default() -> Self {
        Self {
            languages: vec![LOCAL.to_owned()],
            regions: Vec::new(),
            worldviews: vec![DE_FACTO.to_owned()],
            kinds: DEFAULT_KINDS.map(str::to_owned).to_vec(),
            region_languages: Vec::new(),
            share_alike: false,
        }
    }
}

impl Preferences {
    /// Validated preferences in canonical order (duplicates dropped, codes upper-cased), so equal
    /// wishes give equal resolutions. Every key is optional: `languages` (default `["local"]`),
    /// `regions` (codes and `[s, w, n, e]` boxes), `worldviews` (default `["de_facto"]`), `kinds`
    /// (default `["base", "country"]`), `region_languages` (`{scope: [tags]}` or `[[scope,
    /// [tags]], ...]`) and `share_alike`.
    pub fn from_json(doc: &Value) -> Result<Self, ResolveError> {
        if !doc.is_object() && !doc.is_null() {
            return Err(ResolveError::new("preferences must be an object"));
        }
        let given = |key: &str| doc.get(key).filter(|v| !v.is_null());
        let base = Self::default();
        let languages = match given("languages") {
            None => base.languages,
            Some(v) => unique(list(v, "languages")?.iter().map(tag).collect::<Result<_, _>>()?),
        };
        let raw_regions = given("regions")
            .map(|v| list(v, "regions"))
            .transpose()?
            .map_or(&[][..], Vec::as_slice);
        let mut codes = Vec::new();
        for r in raw_regions.iter().filter(|r| !is_bbox(r)) {
            codes.push(region(r)?);
        }
        codes.sort();
        codes.dedup();
        let mut boxes = Vec::new();
        for r in raw_regions.iter().filter(|r| is_bbox(r)) {
            boxes.push(Region::BBox(bbox(r)?));
        }
        boxes.sort_by(Region::order);
        boxes.dedup();
        let worldviews = match given("worldviews") {
            None => base.worldviews,
            Some(v) => sorted_set(strings(v, "worldviews")?),
        };
        let kinds = match given("kinds") {
            None => base.kinds,
            Some(v) => sorted_set(strings(v, "kinds")?),
        };
        let bad: Vec<&str> = kinds
            .iter()
            .map(String::as_str)
            .filter(|k| [NAMES, WORLDVIEW].contains(k))
            .collect();
        if !bad.is_empty() {
            return Err(ResolveError::new(format!(
                "kinds can't include {}: they follow from languages and worldviews",
                bad.join(", ")
            )));
        }
        let mut region_languages = Vec::new();
        for (scope, tags) in overrides(given("region_languages"))? {
            let Some(scope_code) = scope.as_str() else {
                return Err(ResolveError::new(format!(
                    "region {scope} must be a code or a bbox"
                )));
            };
            let scope_code = code(scope_code)?;
            let tags = list(tags, "region_languages")?
                .iter()
                .map(tag)
                .collect::<Result<_, _>>()?;
            region_languages.push((scope_code, unique(tags)));
        }
        region_languages.sort();
        let share_alike = match given("share_alike") {
            None => false,
            Some(Value::Bool(b)) => *b,
            Some(_) => return Err(ResolveError::new("share_alike must be true or false")),
        };
        let mut regions: Vec<Region> = codes.into_iter().map(Region::Code).collect();
        regions.extend(boxes);
        Ok(Self {
            languages,
            regions,
            worldviews,
            kinds,
            region_languages,
            share_alike,
        })
    }

    /// The canonical form, as `from_json` reads it back (`region_languages` as `[scope, tags]`
    /// pairs).
    pub fn to_json(&self) -> Value {
        json!({
            "languages": self.languages,
            "regions": self.regions.iter().map(Region::to_json).collect::<Vec<_>>(),
            "worldviews": self.worldviews,
            "kinds": self.kinds,
            "region_languages": self.region_languages,
            "share_alike": self.share_alike,
        })
    }
}

fn list<'a>(v: &'a Value, key: &str) -> Result<&'a Vec<Value>, ResolveError> {
    v.as_array()
        .ok_or_else(|| ResolveError::new(format!("{key} must be a list")))
}

fn strings(v: &Value, key: &str) -> Result<Vec<String>, ResolveError> {
    list(v, key)?
        .iter()
        .map(|s| s.as_str().map(str::to_owned))
        .collect::<Option<_>>()
        .ok_or_else(|| ResolveError::new(format!("{key} must be a list of strings")))
}

fn overrides(v: Option<&Value>) -> Result<Vec<(Value, &Value)>, ResolveError> {
    let bad = || ResolveError::new("region_languages must map regions to language lists");
    match v {
        None => Ok(Vec::new()),
        Some(Value::Object(m)) => Ok(m.iter().map(|(k, v)| (Value::String(k.clone()), v)).collect()),
        Some(Value::Array(items)) => items
            .iter()
            .map(|p| match p.as_array().map(Vec::as_slice) {
                Some([scope, tags]) => Some((scope.clone(), tags)),
                _ => None,
            })
            .collect::<Option<_>>()
            .ok_or_else(bad),
        Some(_) => Err(bad()),
    }
}

fn unique(items: Vec<String>) -> Vec<String> {
    let mut out: Vec<String> = Vec::with_capacity(items.len());
    for s in items {
        if !out.contains(&s) {
            out.push(s);
        }
    }
    out
}

fn sorted_set(mut v: Vec<String>) -> Vec<String> {
    v.sort();
    v.dedup();
    v
}

fn is_bbox(region: &Value) -> bool {
    !region.is_string()
}

fn region(code_or_box: &Value) -> Result<String, ResolveError> {
    match code_or_box {
        Value::String(c) => code(c),
        other => Err(ResolveError::new(format!(
            "region {other} must be a code or a bbox"
        ))),
    }
}

fn code(code: &str) -> Result<String, ResolveError> {
    if code == COVERS_WORLD {
        return Ok(code.to_owned());
    }
    let upper = code.to_uppercase();
    if !is_code(&upper) {
        return Err(ResolveError::new(format!(
            "region {} must be *, an ISO 3166-1 alpha-2 or an ISO 3166-2 code, or a bbox",
            quote(code)
        )));
    }
    Ok(upper)
}

/// `[A-Z]{2}(-[A-Z0-9]{1,3})?`
fn is_code(s: &str) -> bool {
    let b = s.as_bytes();
    let head = b.len() >= 2 && b[..2].iter().all(u8::is_ascii_uppercase);
    head && match &b[2..] {
        [] => true,
        [b'-', rest @ ..] => {
            (1..=3).contains(&rest.len()) && rest.iter().all(|c| c.is_ascii_uppercase() || c.is_ascii_digit())
        }
        _ => false,
    }
}

fn bbox(v: &Value) -> Result<[f64; 4], ResolveError> {
    let nums: Option<Vec<f64>> = v.as_array().and_then(|a| a.iter().map(Value::as_f64).collect());
    let Some([south, west, north, east]) = nums.as_deref().and_then(|n| <[f64; 4]>::try_from(n).ok()) else {
        return Err(ResolveError::new(format!(
            "bbox {} must be four numbers: south, west, north, east",
            shown(v)
        )));
    };
    let lon = |x: f64| (-180.0..=180.0).contains(&x);
    if !(-90.0 <= south && south <= north && north <= 90.0 && lon(west) && lon(east)) {
        return Err(ResolveError::new(format!(
            "bbox {} is out of range (south <= north in -90..90, longitudes in -180..180)",
            shown(v)
        )));
    }
    Ok([south, west, north, east])
}

/// A value as Python's `repr` writes a list of numbers: `[10, 0, 5, 1]`.
fn shown(v: &Value) -> String {
    match v {
        Value::Array(items) => {
            let items: Vec<String> = items.iter().map(Value::to_string).collect();
            format!("[{}]", items.join(", "))
        }
        other => other.to_string(),
    }
}

fn tag(v: &Value) -> Result<String, ResolveError> {
    let bad = || {
        let shown = v.as_str().map_or_else(|| v.to_string(), quote);
        ResolveError::new(format!("language {shown} must be a BCP-47 tag or 'local'"))
    };
    let t = v.as_str().ok_or_else(bad)?;
    if t == LOCAL || is_tag(t) {
        Ok(t.to_owned())
    } else {
        Err(bad())
    }
}

/// `[A-Za-z]{2,3}(-[A-Za-z0-9]{1,8})*`
fn is_tag(t: &str) -> bool {
    let mut parts = t.split('-');
    let first = parts.next().unwrap_or_default();
    (2..=3).contains(&first.len())
        && first.bytes().all(|c| c.is_ascii_alphabetic())
        && parts.all(|p| (1..=8).contains(&p.len()) && p.bytes().all(|c| c.is_ascii_alphanumeric()))
}

/// Two codes overlap when equal or one is a subdivision of the other (IN and IN-TN).
pub fn code_overlap(a: &str, b: &str) -> bool {
    if a == COVERS_WORLD || b == COVERS_WORLD {
        return true;
    }
    a == b || sub(a, b) || sub(b, a)
}

fn sub(a: &str, b: &str) -> bool {
    a.strip_prefix(b).is_some_and(|rest| rest.starts_with('-'))
}

/// Whether `pack` has data for `region`.
pub(crate) fn touches(pack: &IndexPack, region: &Region) -> Result<bool, ResolveError> {
    match region {
        _ if pack.worldwide() => Ok(true),
        Region::Code(c) if c == COVERS_WORLD => Ok(true),
        Region::Code(c) => Ok(pack.covers.iter().any(|have| code_overlap(have, c))),
        Region::BBox(b) => match pack.bbox {
            None => Err(ResolveError::new(format!(
                "pack {} has no bbox, which a bbox region needs",
                quote(&pack.name)
            ))),
            Some(p) => Ok(intersects(&p, b)),
        },
    }
}

fn intersects(a: &[f64; 4], b: &[f64; 4]) -> bool {
    if a[0] > b[2] || b[0] > a[2] {
        return false;
    }
    spans(a)
        .iter()
        .any(|(lo1, hi1)| spans(b).iter().any(|(lo2, hi2)| lo1 <= hi2 && lo2 <= hi1))
}

fn spans(b: &[f64; 4]) -> Vec<(f64, f64)> {
    let (west, east) = (b[1], b[3]);
    if west <= east {
        vec![(west, east)]
    } else {
        vec![(west, 180.0), (-180.0, east)]
    }
}

/// Whether a pack's tag `have` answers a request for `want`: equal, or one a more specific form
/// of the other (case-insensitive). "zh" takes zh-Hans and zh-Hant-HK; "pt-BR" takes pt.
pub fn tag_matches(have: &str, want: &str) -> bool {
    let (have, want) = (have.to_lowercase(), want.to_lowercase());
    have == want || sub(&have, &want) || sub(&want, &have)
}

/// `value` as Python's `format(value, "g")` writes it: six significant digits, trailing zeros
/// dropped, an exponent below 1e-4 and from 1e6.
pub(crate) fn fmt_g(value: f64) -> String {
    if value == 0.0 {
        return if value.is_sign_negative() {
            "-0".into()
        } else {
            "0".into()
        };
    }
    let sci = format!("{value:.5e}");
    let (mantissa, exp) = sci.split_once('e').unwrap_or((&sci, "0"));
    let exp: i32 = exp.parse().unwrap_or(0);
    let trim = |s: &str| -> String {
        if s.contains('.') {
            s.trim_end_matches('0').trim_end_matches('.').to_owned()
        } else {
            s.to_owned()
        }
    };
    if !(-4..6).contains(&exp) {
        let sign = if exp < 0 { '-' } else { '+' };
        return format!("{}e{sign}{:02}", trim(mantissa), exp.abs());
    }
    let decimals = usize::try_from(5 - exp).unwrap_or(0);
    trim(&format!("{value:.decimals$}"))
}
