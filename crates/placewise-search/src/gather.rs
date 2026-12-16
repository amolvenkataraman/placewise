//! Gathering candidates from every open pack's name index into one pool.
//!
//! Each lookup's candidates join the pool tagged with whether they were a fuzzy or prefix match,
//! the context group they must sit in (-1: none; see `rank::context_factors`) and a factor (city
//! aliases, override rules).

use placewise_pack::sphere::haversine_km;
use placewise_pack::{Container, Error};

use crate::consts::{CODE, DEDUPE_POINT_KM, NAME_KIND_WORTH};
use crate::index::{Cand, PackIndex};
use crate::languages::Languages;

/// How a lookup's candidates join the pool.
#[derive(Debug, Clone, Copy)]
pub struct Tag<'k> {
    pub fuzzy: bool,
    pub prefix: bool,
    pub group: i64,
    pub factor: f64,
    /// Only these kinds.
    pub kinds: Option<&'k [u8]>,
    /// Only candidates matching at least this well (compared as f32, as the index stores it).
    pub min_match: f64,
}

impl Default for Tag<'_> {
    fn default() -> Self {
        Self {
            fuzzy: false,
            prefix: false,
            group: -1,
            factor: 1.0,
            kinds: None,
            min_match: 0.0,
        }
    }
}

impl Tag<'_> {
    /// Exact matches in context group `group`.
    pub fn group(group: i64) -> Self {
        Self {
            group,
            ..Self::default()
        }
    }
}

/// The lookups to ask every index.
#[derive(Debug, Clone, Copy)]
pub enum Ask<'t> {
    Exact(&'t str),
    Prefix(&'t str, usize),
    Fuzzy(&'t str, usize),
    Codes(&'t str),
}

/// Collects candidates from the indexes.
pub struct Gatherer<'i, 'a, C: Container> {
    pub indexes: Vec<&'i PackIndex<'a, C>>,
    pub pool: Vec<Cand>,
    /// The languages the query wants (attached names in others are foreign).
    pub langs: Languages,
}

impl<'i, 'a, C: Container> Gatherer<'i, 'a, C> {
    pub fn new(indexes: Vec<&'i PackIndex<'a, C>>) -> Self {
        Self {
            indexes,
            pool: Vec::new(),
            langs: Languages::default(),
        }
    }

    /// Add `found` from one index with `tag`.
    pub fn add(&mut self, found: Vec<Cand>, tag: &Tag<'_>) {
        let least = tag.min_match as f32;
        for mut c in found {
            if tag.kinds.is_some_and(|k| !k.contains(&c.kind))
                || (tag.min_match > 0.0 && c.match_score < least)
            {
                continue;
            }
            c.fuzzy = tag.fuzzy;
            c.prefix = tag.prefix;
            c.group = tag.group;
            c.factor = tag.factor;
            self.pool.push(c);
        }
    }

    /// Ask every index and add the answers with `tag`.
    pub fn each(&mut self, ask: Ask<'_>, tag: &Tag<'_>) -> Result<(), Error> {
        for i in 0..self.indexes.len() {
            let index = self.indexes[i];
            let found = match ask {
                Ask::Exact(t) => index.exact_in(t, &self.langs)?,
                Ask::Prefix(t, n) => index.prefix_in(t, n, &self.langs)?,
                Ask::Fuzzy(t, n) => index.fuzzy(t, n)?,
                Ask::Codes(t) => index.codes(t)?,
            };
            self.add(found, tag);
        }
        Ok(())
    }

    /// Every feature whose placewise id is `ident` (ids are codes of their own row).
    pub fn ids(&mut self, ident: &str, factor: f64) -> Result<(), Error> {
        for i in 0..self.indexes.len() {
            let index = self.indexes[i];
            let mut keep = Vec::new();
            for c in index.codes(ident)? {
                if c.name_kind == CODE && index.layer(c.layer)?.id(c.row as usize)? == ident {
                    keep.push(c);
                }
            }
            self.add(
                keep,
                &Tag {
                    factor,
                    ..Tag::default()
                },
            );
        }
        Ok(())
    }

    /// Add the places found so far by another name (an abbreviation: "PEI") under their own name
    /// from every pack: for the best `limit` candidates of `kinds` matched by one of
    /// `name_kinds`, the rows of the same kind named as the candidate is and within its reach
    /// (either one's radius, at least DEDUPE_POINT_KM), each worth the name kind's factor.
    pub fn twins(&mut self, kinds: &[u8], name_kinds: &[u8], limit: usize) -> Result<(), Error> {
        let mut hits: Vec<usize> = (0..self.pool.len())
            .filter(|&i| {
                let c = &self.pool[i];
                kinds.contains(&c.kind) && name_kinds.contains(&c.name_kind) && !c.fuzzy
            })
            .collect();
        hits.sort_by(|&a, &b| self.pool[b].rank.total_cmp(&self.pool[a].rank));
        hits.truncate(limit);
        for i in hits {
            let c = self.pool[i];
            let Some(owner) = self.indexes.iter().find(|x| x.pos == c.pack) else {
                continue;
            };
            let name = owner.layer(c.layer)?.string("name", c.row as usize)?;
            if name.is_empty() {
                continue;
            }
            let factor = NAME_KIND_WORTH[c.name_kind as usize] * c.factor;
            for j in 0..self.indexes.len() {
                let other = self.indexes[j];
                let found = other.exact(&other.form().city_key(&name))?;
                let keep = found
                    .into_iter()
                    .filter(|f| {
                        let km = haversine_km(c.lat, c.lon, f.lat, f.lon);
                        let reach = f64::from(f.radius_km)
                            .max(f64::from(c.radius_km))
                            .max(DEDUPE_POINT_KM);
                        f.kind == c.kind && km <= reach
                    })
                    .collect();
                self.add(
                    keep,
                    &Tag {
                        group: c.group,
                        factor,
                        ..Tag::default()
                    },
                );
            }
        }
        Ok(())
    }

    /// Add the candidates of `kinds` named `key` and one of `tails` ("O'Hare" + "international
    /// airport"), worth `factor`, but those within `km` of a candidate so far of `places` matched
    /// exactly by a name (Begumpet Airport, at the Hyderabad neighbourhood, is named after it).
    pub fn tails(
        &mut self,
        key: &str,
        tails: &[&str],
        kinds: &[u8],
        factor: f64,
        places: &[u8],
        km: f64,
    ) -> Result<(), Error> {
        let spots: Vec<(f64, f64)> = self
            .pool
            .iter()
            .filter(|c| places.contains(&c.kind) && c.name_kind != CODE && !c.fuzzy && !c.prefix)
            .map(|c| (c.lat, c.lon))
            .collect();
        for i in 0..self.indexes.len() {
            let index = self.indexes[i];
            for tail in tails {
                let found = index.exact(&format!("{key} {tail}"))?;
                let keep = found
                    .into_iter()
                    .filter(|f| {
                        kinds.contains(&f.kind)
                            && !spots
                                .iter()
                                .any(|&(lat, lon)| haversine_km(f.lat, f.lon, lat, lon) <= km)
                    })
                    .collect();
                self.add(
                    keep,
                    &Tag {
                        group: 0,
                        factor,
                        ..Tag::default()
                    },
                );
            }
        }
        Ok(())
    }

    /// Whether anything so far matched exactly (not by a typo or a prefix).
    pub fn has_exact(&self) -> bool {
        self.pool.iter().any(|c| !c.fuzzy && !c.prefix)
    }

    /// Whether a candidate so far of `kinds` with a prior of `min_rank` or more was matched
    /// exactly by a name (not a code).
    pub fn has_place(&self, kinds: &[u8], min_rank: f64) -> bool {
        self.pool.iter().any(|c| {
            kinds.contains(&c.kind)
                && f64::from(c.rank) >= min_rank
                && c.name_kind != CODE
                && !c.fuzzy
                && !c.prefix
        })
    }

    /// The best prior so far, -1 for none.
    pub fn best_prior(&self) -> f64 {
        self.pool.iter().map(|c| f64::from(c.rank)).fold(-1.0, f64::max)
    }
}
