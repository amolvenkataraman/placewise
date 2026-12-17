//! Context from outside the query text: countries, admin1, near (+ radius), bbox, within, kinds,
//! combined with the context written in the text ("Paris, TX"). Arguments win when the two
//! disagree. Filters drop what fails them; with `strict` off they only push it down.

use std::collections::BTreeSet;

use placewise_pack::sphere::haversine_km;

use crate::consts::CONTEXT_MISS_FACTOR;
use crate::dedupe::in_box;
use crate::host::Where;
use crate::index::Cand;
use crate::query::Reading;
use crate::search::Within;

/// The caller's context, normalised: `countries` alpha-2 codes, `admin1` (country or None,
/// code) pairs, `kinds` place kind indexes.
#[derive(Debug, Clone, PartialEq)]
pub struct Context {
    pub countries: BTreeSet<String>,
    pub admin1: Vec<(Option<String>, String)>,
    pub near: Option<(f64, f64)>,
    pub radius_km: Option<f64>,
    /// (south, west, north, east); west > east across 180°.
    pub bbox: Option<[f64; 4]>,
    pub within: Option<Within>,
    pub kinds: Option<BTreeSet<u8>>,
    pub strict: bool,
    /// The languages the query wants names in, in order (`local` or BCP-47 tags; empty:
    /// `local`): the per-query `languages`, else the setting's. Names in other languages rank
    /// below the place's own names and names in these ([`crate::Languages`]).
    pub languages: Vec<String>,
}

impl Default for Context {
    fn default() -> Self {
        Self {
            countries: BTreeSet::new(),
            admin1: Vec::new(),
            near: None,
            radius_km: None,
            bbox: None,
            within: None,
            kinds: None,
            strict: true,
            languages: Vec::new(),
        }
    }
}

impl Context {
    /// Whether filtering needs where each candidate is.
    pub fn needs_where(&self) -> bool {
        !self.countries.is_empty() || !self.admin1.is_empty()
    }
}

/// The text's context readings that agree with the arguments (readings in another country, or
/// naming another admin1, are dropped).
pub fn text_context(readings: &[Reading], ctx: &Context) -> Vec<Reading> {
    readings
        .iter()
        .filter(|(cc, a1)| {
            if !ctx.countries.is_empty() && !ctx.countries.contains(cc) {
                return false;
            }
            match a1 {
                Some(a) if !ctx.admin1.is_empty() => ctx
                    .admin1
                    .iter()
                    .any(|(c, code)| code == a && (c.is_none() || c.as_deref() == Some(cc.as_str()))),
                _ => true,
            }
        })
        .cloned()
        .collect()
}

/// Per candidate: 1 when it passes every filter, else 0 (strict) or CONTEXT_MISS_FACTOR per
/// failed filter. `inside`: whether each candidate is within `ctx.within`.
pub fn ctx_factors(ctx: &Context, pool: &[Cand], wheres: &[Where], inside: Option<&[bool]>) -> Vec<f64> {
    let miss = if ctx.strict { 0.0 } else { CONTEXT_MISS_FACTOR };
    let mut tests: Vec<Box<dyn Fn(usize) -> bool + '_>> = Vec::new();
    if let Some(kinds) = &ctx.kinds {
        tests.push(Box::new(move |i| kinds.contains(&pool[i].kind)));
    }
    if !ctx.countries.is_empty() {
        tests.push(Box::new(|i| {
            wheres[i].0.as_ref().is_some_and(|c| ctx.countries.contains(c))
        }));
    }
    if !ctx.admin1.is_empty() {
        tests.push(Box::new(|i| {
            let (c, a) = &wheres[i];
            ctx.admin1.iter().any(|(cc, code)| {
                (cc.is_none() || cc.as_deref() == c.as_deref()) && a.as_deref() == Some(code.as_str())
            })
        }));
    }
    if let Some(b) = ctx.bbox {
        tests.push(Box::new(move |i| in_box(b, pool[i].lat, pool[i].lon)));
    }
    if let (Some(near), Some(radius)) = (ctx.near, ctx.radius_km) {
        tests.push(Box::new(move |i| {
            let c = &pool[i];
            haversine_km(near.0, near.1, c.lat, c.lon) - f64::from(c.radius_km) <= radius
        }));
    }
    if let Some(inside) = inside {
        tests.push(Box::new(move |i| inside[i]));
    }
    (0..pool.len())
        .map(|i| {
            tests
                .iter()
                .fold(1.0, |out, t| out * if t(i) { 1.0 } else { miss })
        })
        .collect()
}
