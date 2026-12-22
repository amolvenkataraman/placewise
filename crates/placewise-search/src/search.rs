//! The search engine: a query in, ranked and merged candidates out (docs/search.md).
//!
//! 1. Read the query ([`Query::read`]): name and "Name, Context", codes, ids, coordinates.
//! 2. Gather candidates from every pack's name index: exact names, city aliases, curated region
//!    ids, override aliases, codes and ids; prefix matches while typing; then generic words
//!    dropped, a trailing context word, and typo-tolerant matches when nothing prominent matched
//!    exactly.
//! 3. Score them ([`crate::rank`]) under the text's and the caller's context ([`Context`]).
//! 4. Drop hidden places and generically named parks, put an airport code's served city first,
//!    and merge one place found in several packs ([`crate::dedupe`]).
//!
//! The answer is the candidates and their groups; the application builds its result objects
//! (with where each place is) from them.

use std::collections::BTreeSet;
use std::sync::OnceLock;

use placewise_pack::retired::{self, Redirect};
use placewise_pack::sphere::haversine_km;
use placewise_pack::{Container, Pack, PointIndex};

use crate::Error;
use crate::consts::*;
use crate::context::{Context, ctx_factors, text_context};
use crate::dedupe;
use crate::gather::{Ask, Gatherer, Tag};
use crate::host::Host;
use crate::index::{Cand, IndexCache, PackIndex, numeric};
use crate::languages::Languages;
use crate::query::{Query, Reading};
use crate::rank;

/// The world layer of cities an airport code's served city comes from.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct CitiesLayer {
    /// Its pack's position among the searched packs.
    pub pack: u32,
    pub layer: String,
}

/// What search keeps across queries over one set of packs.
#[derive(Default)]
pub struct SearchData {
    /// One per pack, by position.
    pub caches: Vec<IndexCache>,
    /// Ids the application's rules hide.
    pub hidden: BTreeSet<String>,
    pub cities: Option<CitiesLayer>,
    cities_index: OnceLock<Option<PointIndex<'static>>>,
}

impl SearchData {
    pub fn new(packs: usize, hidden: BTreeSet<String>, cities: Option<CitiesLayer>) -> Self {
        Self {
            caches: (0..packs).map(|_| IndexCache::default()).collect(),
            hidden,
            cities,
            cities_index: OnceLock::new(),
        }
    }

    /// How many names-pack attachments and fid -> row maps the packs' caches have built (each
    /// once per session: a query after the first adds none).
    pub fn attach_builds(&self) -> usize {
        self.caches.iter().map(IndexCache::attach_builds).sum()
    }
}

/// Ranked candidates: `groups` index `pool` (each group one place, its representative first),
/// best first; `scores[i]` is candidate i's.
#[derive(Debug, Clone, Default)]
pub struct Found {
    pub pool: Vec<Cand>,
    pub scores: Vec<f64>,
    pub groups: Vec<Vec<usize>>,
}

/// What `find` or `get` answers.
#[derive(Debug, Clone)]
pub enum Answer {
    /// Coordinates typed as text: the application names the point.
    Point(f64, f64),
    Found(Found),
}

/// What [`Search::get`] answers.
#[derive(Debug, Clone)]
pub struct Got {
    /// The id looked up, normalised: the successor's when a retired id was redirected.
    pub ident: String,
    /// The place with that id, or nothing when no pack has it or a rule hides it.
    pub answer: Answer,
    /// The retired id asked for and what it is now (its successor, or none and why), when one was.
    pub redirect: Option<Redirect>,
}

impl Got {
    fn of(ident: String, answer: Answer) -> Self {
        Self {
            ident,
            answer,
            redirect: None,
        }
    }
}

/// Forward search over packs, for one query.
pub struct Search<'a, C: Container> {
    packs: &'a [&'a Pack<C>],
    indexes: Vec<PackIndex<'a, C>>,
    data: &'a SearchData,
    host: &'a dyn Host,
}

impl<'a, C: Container> Search<'a, C> {
    /// Search over `packs` (each pack's position is its index here; `data.caches` has one per
    /// pack).
    pub fn new(packs: &'a [&'a Pack<C>], data: &'a SearchData, host: &'a dyn Host) -> Result<Self, Error> {
        let mut indexes: Vec<PackIndex<'a, C>> = Vec::new();
        let mut names_packs = Vec::new();
        for (pos, pack) in packs.iter().enumerate() {
            let cache = data
                .caches
                .get(pos)
                .ok_or_else(|| Error::Value("one cache per pack is needed".into()))?;
            if PackIndex::is_names_pack(pack) {
                names_packs.push((*pack, cache));
            } else if let Some(index) = PackIndex::open_all(pack, cache, pos as u32)? {
                indexes.push(index);
            }
        }
        // a names pack's names are searched as its target's (docs/search.md, "Names packs")
        for (names, names_cache) in names_packs {
            let target = PackIndex::target_of(names);
            if let Some(index) = indexes
                .iter_mut()
                .find(|x| Some(&x.pack().manifest().name) == target.as_ref())
            {
                index.attach(names, names_cache)?;
            }
        }
        Ok(Self {
            packs,
            indexes,
            data,
            host,
        })
    }

    fn all(&self) -> Vec<&PackIndex<'a, C>> {
        self.indexes.iter().collect()
    }

    /// The index of the pack at `pos`.
    pub fn index(&self, pos: u32) -> Option<&PackIndex<'a, C>> {
        self.indexes.iter().find(|x| x.pos == pos)
    }

    /// The query's places, best first, at most `limit` groups.
    pub fn find(&self, text: &str, ctx: &Context, limit: usize, prefix: bool) -> Result<Answer, Error> {
        let q = Query::read(text, self.host)?;
        if let Some((lat, lon)) = q.point {
            return Ok(Answer::Point(lat, lon));
        }
        let mut found = self.search(&q, ctx, limit, prefix)?;
        if found.groups.is_empty() && !prefix {
            // "Lake" within a region: the lakes there
            found = self.search(&q, ctx, limit, true)?;
        }
        Ok(Answer::Found(found))
    }

    /// The place with id `ident` ([`Got`]). An id no open pack has that one of them retired
    /// answers its successor, and says so in `redirect`.
    pub fn get(&self, ident: &str) -> Result<Got, Error> {
        let ident = crate::text::strip(ident);
        let (scheme, rest) = ident.split_once(':').unwrap_or((ident, ""));
        if scheme.to_lowercase() == GEO_SCHEME && !rest.is_empty() {
            let q = Query::read(rest.split(';').next().unwrap_or(""), self.host)?;
            let (lat, lon) = q
                .point
                .ok_or_else(|| Error::Key(format!("{ident:?} is not a geo: URI (geo:lat,lon)")))?;
            return Ok(Got::of(ident.to_string(), Answer::Point(lat, lon)));
        }
        let ident = Query::read(ident, self.host)?
            .id
            .unwrap_or_else(|| ident.to_string());
        let answer = self.by_id(&ident)?;
        let missing = matches!(&answer, Answer::Found(f) if f.groups.is_empty());
        if !missing || self.data.hidden.contains(&ident) {
            return Ok(Got::of(ident, answer));
        }
        // an id a release retired: its successor, and that it was redirected (docs/pack-format.md,
        // "Retired ids")
        let Some(redirect) = self.retired(&ident)? else {
            return Ok(Got::of(ident, answer));
        };
        let (ident, answer) = match &redirect.to {
            Some(to) => (to.clone(), self.by_id(to)?),
            None => (ident, answer),
        };
        Ok(Got {
            ident,
            answer,
            redirect: Some(redirect),
        })
    }

    /// The candidates with id `ident` (already normalised): those the indexes' entries find, else
    /// the row with that id that none finds ([`PackIndex::unindexed`]: one the index leaves out,
    /// or of a layer it doesn't cover), so get() answers every place's id, not only those search
    /// finds.
    fn with_id(&self, ident: &str) -> Result<Vec<Cand>, Error> {
        let mut g = Gatherer::new(self.all());
        g.ids(ident, 1.0)?;
        if !g.pool.is_empty() {
            return Ok(g.pool);
        }
        for index in &self.indexes {
            if let Some(c) = index.unindexed(ident)? {
                return Ok(vec![c]);
            }
        }
        Ok(Vec::new())
    }

    /// The place with id `ident` (already normalised), or an empty answer.
    fn by_id(&self, ident: &str) -> Result<Answer, Error> {
        let pool = self.with_id(ident)?;
        if pool.is_empty() || self.data.hidden.contains(ident) {
            return Ok(Answer::Found(Found::default()));
        }
        let scores: Vec<f64> = pool.iter().map(rank::base_score).collect();
        let order = rank::best_first(&scores, &pool);
        let take = &order[..order.len().min(POOL_FACTOR)];
        let mut groups = dedupe::groups(&self.all(), &pool, take)?;
        groups.truncate(1);
        Ok(Answer::Found(Found { pool, scores, groups }))
    }

    /// What retired id `ident` is now, by the open packs' tables of retired ids
    /// ([`placewise_pack::retired::resolve`]); None when no pack retired it.
    pub fn retired(&self, ident: &str) -> Result<Option<Redirect>, Error> {
        let tables = self
            .packs
            .iter()
            .filter_map(|p| p.retired().transpose())
            .collect::<Result<Vec<_>, _>>()?;
        Ok(retired::resolve(tables.iter().map(|t| &**t), ident))
    }

    /// The place `within=` names (an id, or a name searched for), as a containment test.
    pub fn within(&self, text: &str) -> Result<Within, Error> {
        let q = Query::read(text, self.host)?;
        let (pool, groups) = if let Some(id) = &q.id {
            let pool = self.with_id(id)?;
            let groups = if pool.is_empty() {
                Vec::new()
            } else {
                vec![vec![0]]
            };
            (pool, groups)
        } else {
            let f = self.search(&q, &Context::default(), 1, false)?;
            (f.pool, f.groups)
        };
        let Some(&i) = groups.first().and_then(|g| g.first()) else {
            return Err(Error::Value(format!(
                "within={text:?}: no such place in the open packs"
            )));
        };
        let c = pool[i];
        let index = self
            .index(c.pack)
            .ok_or_else(|| Error::Value("within: no index".into()))?;
        Ok(if index.is_polygon(c.layer) {
            Within::Outline {
                pack: c.pack,
                layer: index.layers()[c.layer as usize].clone(),
                row: c.row,
            }
        } else {
            Within::Disc {
                lat: c.lat,
                lon: c.lon,
                radius_km: f64::from(c.radius_km),
            }
        })
    }

    /// Whether each point is inside `within`.
    pub fn inside(&self, within: &Within, lat: &[f64], lon: &[f64]) -> Result<Vec<bool>, Error> {
        Ok(match within {
            Within::Outline { pack, layer, row } => {
                let pack = self
                    .packs
                    .get(*pack as usize)
                    .ok_or_else(|| Error::Value("within: no such pack".into()))?;
                pack.polygon_layer(layer)?
                    .contains(lat, lon, &vec![*row; lat.len()])?
            }
            Within::Disc {
                lat: a,
                lon: b,
                radius_km,
            } => lat
                .iter()
                .zip(lon)
                .map(|(&y, &x)| haversine_km(*a, *b, y, x) <= *radius_km)
                .collect(),
        })
    }

    fn search(&self, q: &Query, ctx: &Context, limit: usize, prefix: bool) -> Result<Found, Error> {
        let mut ctx = ctx.clone();
        if let (Some(place), None) = (&q.context_place, ctx.near) {
            let near = self.search(&Query::read(place, self.host)?, &Context::default(), 1, false)?;
            if let Some(&i) = near.groups.first().and_then(|g| g.first()) {
                ctx.near = Some((near.pool[i].lat, near.pool[i].lon));
            }
        }
        let mut contexts: Vec<Vec<Reading>> = vec![text_context(&q.context, &ctx)];
        let mut g = Gatherer::new(self.all());
        g.langs = Languages::new(&ctx.languages);
        g.each(Ask::Exact(&q.key), &Tag::group(0))?;
        if prefix {
            let spatial = ctx.within.is_some() || ctx.bbox.is_some() || ctx.radius_km.is_some();
            let many = if spatial {
                PREFIX_FILTERED_LIMIT
            } else {
                CANDIDATES_PER_PACK
            };
            g.each(
                Ask::Prefix(&q.key, many),
                &Tag {
                    prefix: true,
                    ..Tag::group(0)
                },
            )?;
        }
        for key in &q.water_keys {
            let water = [WATER];
            g.each(
                Ask::Exact(key),
                &Tag {
                    factor: WATER_WORD_FACTOR,
                    kinds: Some(&water),
                    ..Tag::group(0)
                },
            )?;
        }
        for (key, reading) in &q.aliases {
            contexts.push(text_context(std::slice::from_ref(reading), &ctx));
            let group = contexts.len() as i64 - 1;
            g.each(
                Ask::Exact(key),
                &Tag {
                    factor: CITY_ALIAS_FACTOR,
                    ..Tag::group(group)
                },
            )?;
        }
        if let Some(code) = &q.code {
            let before = g.pool.len();
            let tag = || {
                if q.code_in_context {
                    Tag::group(0)
                } else {
                    Tag::default()
                }
            };
            g.each(Ask::Codes(code), &tag())?;
            if let (Some(head), true) = (&q.code_head, g.pool.len() == before) {
                g.each(Ask::Codes(head), &tag())?;
            }
        }
        if let Some(id) = &q.id {
            g.ids(id, 1.0)?;
        }
        for ident in &q.region_ids {
            g.ids(ident, 1.0)?;
        }
        if let Some(country) = &q.country
            && !g.pool.iter().any(|c| c.kind == COUNTRY && !c.prefix)
        {
            g.ids(&format!("iso:{country}"), 1.0)?;
        }
        for ident in self.override_ids(q, &ctx)? {
            g.ids(&ident, OVERRIDE_BOOST)?;
        }
        other_names(&mut g, q)?;
        if g.best_prior() < FUZZY_BELOW_PRIOR {
            for key in &q.fallback_keys {
                g.each(Ask::Exact(key), &Tag::group(0))?;
            }
            match &q.trailing {
                Some(t) if t.context_place.is_some() => {
                    if self.known(&t.key)? {
                        // "Union Station Toronto": "Union Station, Toronto"
                        let place = t.context_place.as_deref().unwrap_or("");
                        let comma = Query::read(&format!("{}, {place}", t.name), self.host)?;
                        return self.search(&comma, &ctx, limit, prefix);
                    }
                }
                Some(t) => {
                    contexts.push(text_context(&t.context, &ctx));
                    let group = contexts.len() as i64 - 1;
                    g.each(Ask::Exact(&t.key), &Tag::group(group))?;
                }
                None => {}
            }
        }
        if g.best_prior() < FUZZY_BELOW_PRIOR {
            // with an exact match, typos of one letter
            let n = q.key.chars().count();
            let least = if g.has_exact() && n > 2 {
                1.0 - 1.0 / n as f64
            } else {
                0.0
            };
            g.each(
                Ask::Fuzzy(&q.key, CANDIDATES_PER_PACK),
                &Tag {
                    fuzzy: true,
                    min_match: least,
                    ..Tag::group(0)
                },
            )?;
        }
        let pool = g.pool;
        let mut scores = self.score(&pool, &contexts, &ctx)?;
        let word = q.raw.chars().any(char::is_lowercase); // "Goa" is a name, "GOA" may be a code
        rank::namesakes_after(&mut scores, &pool, |i| self.key_of(&pool[i]), word);
        let (pool, mut scores) = self.served(q, &ctx, pool, scores)?;
        rank::foreign_last(&mut scores, &pool);
        let mut order: Vec<usize> = rank::best_first(&scores, &pool)
            .into_iter()
            .filter(|&i| scores[i] > 0.0)
            .collect();
        order.truncate(POOL_FACTOR * limit + POOL_FACTOR);
        let order = self.visible(&pool, order)?;
        let mut groups = dedupe::groups(&self.all(), &pool, &order)?;
        groups.truncate(limit);
        Ok(Found { pool, scores, groups })
    }

    fn key_of(&self, c: &Cand) -> String {
        self.index(c.pack).map(|x| x.key(c.entry)).unwrap_or_default()
    }

    /// Whether `key` is a prominent enough name, exactly, in some pack.
    fn known(&self, key: &str) -> Result<bool, Error> {
        let mut probe = Gatherer::new(self.all());
        probe.each(Ask::Exact(key), &Tag::group(0))?;
        Ok(probe.best_prior() >= FUZZY_BELOW_PRIOR)
    }

    fn override_ids(&self, q: &Query, ctx: &Context) -> Result<Vec<String>, Error> {
        let country = (ctx.countries.len() == 1)
            .then(|| ctx.countries.iter().next().map(String::as_str))
            .flatten();
        self.host.override_ids(&q.raw, country, ctx.near)
    }

    fn score(&self, pool: &[Cand], contexts: &[Vec<Reading>], ctx: &Context) -> Result<Vec<f64>, Error> {
        let mut scores: Vec<f64> = pool.iter().map(rank::base_score).collect();
        if pool.is_empty() {
            return Ok(scores);
        }
        let any_context = contexts.iter().any(|c| !c.is_empty());
        let wheres = if ctx.needs_where() || any_context {
            let lat: Vec<f64> = pool.iter().map(|c| c.lat).collect();
            let lon: Vec<f64> = pool.iter().map(|c| c.lon).collect();
            self.host.locate(&lat, &lon)?
        } else {
            vec![(None, None); pool.len()]
        };
        if any_context {
            for (s, f) in scores
                .iter_mut()
                .zip(rank::context_factors(pool, contexts, &wheres))
            {
                *s *= f;
            }
        }
        let inside = match &ctx.within {
            Some(w) => {
                let lat: Vec<f64> = pool.iter().map(|c| c.lat).collect();
                let lon: Vec<f64> = pool.iter().map(|c| c.lon).collect();
                Some(self.inside(w, &lat, &lon)?)
            }
            None => None,
        };
        for (i, f) in ctx_factors(ctx, pool, &wheres, inside.as_deref())
            .into_iter()
            .enumerate()
        {
            scores[i] *= f;
        }
        if let Some(near) = ctx.near {
            for (s, c) in scores.iter_mut().zip(pool) {
                *s *= rank::near_factor(c, near);
            }
        }
        rank::best_per_feature(&mut scores, pool);
        Ok(scores)
    }

    /// An airport code without kinds means the city it serves: that city goes right above it.
    fn served(
        &self,
        q: &Query,
        ctx: &Context,
        mut pool: Vec<Cand>,
        mut scores: Vec<f64>,
    ) -> Result<(Vec<Cand>, Vec<f64>), Error> {
        let Some(code) = q.code.as_deref().filter(|c| !c.is_empty()) else {
            return Ok((pool, scores));
        };
        if q.airport || ctx.kinds.as_ref().is_some_and(|k| k.contains(&AIRPORT)) || pool.is_empty() {
            return Ok((pool, scores));
        }
        let mut best: Option<usize> = None;
        for (i, c) in pool.iter().enumerate() {
            if c.kind == AIRPORT
                && c.name_kind == CODE
                && scores[i] > 0.0
                && best.is_none_or(|b| scores[i] > scores[b])
            {
                best = Some(i);
            }
        }
        let Some(best) = best else {
            return Ok((pool, scores));
        };
        let Some((ident, name, lat, lon)) = self.served_city(&pool[best])? else {
            return Ok((pool, scores));
        };
        let world = self
            .data
            .cities
            .as_ref()
            .and_then(|c| self.packs.get(c.pack as usize))
            .map(|p| p.manifest().name.clone())
            .unwrap_or_default();
        let mut g = Gatherer::new(
            self.indexes
                .iter()
                .filter(|x| x.pack().manifest().name == world)
                .collect(),
        );
        g.ids(&ident, 1.0)?; // the city's own row, then its namesakes in every pack
        g.indexes = self.all();
        g.each(Ask::Exact(&name), &Tag::default())?;
        let extra: Vec<Cand> = g
            .pool
            .into_iter()
            .filter(|c| {
                let km = haversine_km(lat, lon, c.lat, c.lon);
                km <= f64::from(c.radius_km).max(DEDUPE_POINT_KM) && settlement(c.kind).is_some()
            })
            .filter(|c| ctx.kinds.as_ref().is_none_or(|k| k.contains(&c.kind)))
            .collect();
        // a city named alike in many attached names packs is one city: a translation adds no
        // feature found already
        let feature = |c: &Cand| (c.pack, c.layer, c.row);
        let mut seen: std::collections::BTreeSet<_> =
            extra.iter().filter(|c| !c.translated).map(feature).collect();
        let extra: Vec<Cand> = extra
            .into_iter()
            .filter(|c| !c.translated || seen.insert(feature(c)))
            .collect();
        if extra.is_empty() {
            return Ok((pool, scores));
        }
        let top = scores[best] * SERVED_CITY_FACTOR;
        let added: Vec<f64> = extra
            .iter()
            .map(|c| top * (0.99 + 0.01 * f64::from(c.rank)))
            .collect();
        let airport = added.iter().copied().fold(f64::INFINITY, f64::min) * AIRPORT_AFTER_CITY;
        scores[best] = airport;
        if code.chars().count() == 3 && !ALPHA3_ANY_CASE.contains(&code.to_uppercase().as_str()) {
            for (i, c) in pool.iter().enumerate() {
                if c.kind == COUNTRY && c.name_kind == CODE && scores[i] > airport {
                    scores[i] = airport * COUNTRY_CODE_BELOW_AIRPORT;
                }
            }
        }
        pool.extend(extra);
        scores.extend(added);
        Ok((pool, scores))
    }

    /// (id, name, lat, lon) of the city an airport candidate serves: the airports layer's
    /// `served` column, else the city within SERVED_CITY_KM in the airport's country with the
    /// highest population / (km + SERVED_CITY_D0_KM).
    fn served_city(&self, airport: &Cand) -> Result<Option<(String, String, f64, f64)>, Error> {
        let Some(spec) = &self.data.cities else {
            return Ok(None);
        };
        let Some(pack) = self.packs.get(spec.pack as usize) else {
            return Ok(None);
        };
        let Some(index) = self.index(airport.pack) else {
            return Ok(None);
        };
        let airports = index.layer(airport.layer)?;
        let row = airport.row as usize;
        let cities = pack.layer(&spec.layer)?;
        let (clat, clon) = pack.points(&spec.layer)?;
        let city = |c: usize| -> Result<(String, String, f64, f64), Error> {
            Ok((
                cities.id(c)?,
                cities.string("name", c)?,
                f64::from(clat[c]) / 1e7,
                f64::from(clon[c]) / 1e7,
            ))
        };
        let is_str = |layer: &placewise_pack::Layer<'_>, f: &str| {
            layer
                .meta()
                .field(f)
                .is_some_and(|m| m.ty == placewise_pack::FieldType::Str)
        };
        if is_str(&airports, SERVED_COLUMN) {
            let served = airports.string(SERVED_COLUMN, row)?;
            if !served.is_empty() {
                let ids = cities.ids()?;
                if let Some(c) = ids.iter().position(|i| *i == served) {
                    let (_, name, lat, lon) = city(c)?;
                    return Ok(Some((served, name, lat, lon)));
                }
            }
        }
        let country = if is_str(&airports, "country") {
            airports.string("country", row)?
        } else {
            String::new()
        };
        let rank = cities.priority()?.map(|r| r.into_owned());
        let points = self.data.cities_index.get_or_init(|| {
            let lat = clat.iter().map(|&v| f64::from(v) / 1e7).collect();
            let lon = clon.iter().map(|&v| f64::from(v) / 1e7).collect();
            PointIndex::ranked(lat, lon, rank).ok()
        });
        let Some(points) = points else {
            return Ok(None);
        };
        let mut found: Vec<usize> = points
            .within(airport.lat, airport.lon, SERVED_CITY_KM)
            .into_iter()
            .map(|f| f.index)
            .collect();
        if found.is_empty() {
            return Ok(None);
        }
        if !country.is_empty() && is_str(&cities, "country") {
            let mut keep = Vec::new();
            for c in found {
                if cities.string("country", c)? == country {
                    keep.push(c);
                }
            }
            found = keep;
        } else if !country.is_empty() {
            found.clear();
        }
        if is_str(&cities, "feature_code") {
            let mut keep = Vec::new();
            for c in found {
                if !CITY_EXCLUDED_FEATURE_CODES.contains(&cities.string("feature_code", c)?.as_str()) {
                    keep.push(c);
                }
            }
            found = keep;
        }
        let population = numeric(&cities, "population")?;
        let mut best: Option<(usize, f64)> = None;
        for c in found {
            let km = haversine_km(
                airport.lat,
                airport.lon,
                f64::from(clat[c]) / 1e7,
                f64::from(clon[c]) / 1e7,
            );
            let fit = rank::served_city_score(population.as_ref().map_or(0.0, |p| p.get(c)), km);
            if best.is_none_or(|(_, b)| fit > b) {
                best = Some((c, fit));
            }
        }
        best.map(|(c, _)| city(c)).transpose()
    }

    /// `order` without hidden places and parks named only by a kind of land ("Open Space").
    fn visible(&self, pool: &[Cand], order: Vec<usize>) -> Result<Vec<usize>, Error> {
        let parks = order.iter().any(|&i| pool[i].kind == PARK);
        if self.data.hidden.is_empty() && !parks {
            return Ok(order);
        }
        let mut keep = Vec::with_capacity(order.len());
        for i in order {
            let c = &pool[i];
            let Some(index) = self.index(c.pack) else { continue };
            let layer = index.layer(c.layer)?;
            if c.kind == PARK && self.host.generic_park(&layer.string("name", c.row as usize)?)? {
                continue;
            }
            if !self.data.hidden.is_empty() && self.data.hidden.contains(&layer.id(c.row as usize)?) {
                continue;
            }
            keep.push(i);
        }
        Ok(keep)
    }
}

/// A place results must lie in.
#[derive(Debug, Clone, PartialEq)]
pub enum Within {
    /// A polygon feature's outline.
    Outline { pack: u32, layer: String, row: i64 },
    /// A point's disc.
    Disc { lat: f64, lon: f64, radius_km: f64 },
}

/// Gather what the text names by another name: a region found by its abbreviation under its own
/// name in every pack ("PEI"), and, unless the text names a place of some size, an airport called
/// by its name without "(International) Airport" ("O'Hare").
fn other_names<C: Container>(g: &mut Gatherer<'_, '_, C>, q: &Query) -> Result<(), Error> {
    g.twins(&TWIN_KINDS, &TWIN_NAME_KINDS, TWIN_CANDIDATES)?;
    let code = q.code.as_deref().is_some_and(|c| !c.is_empty());
    if code || q.airport || g.has_place(&SHADOWING_KINDS, SHADOW_MIN_RANK) {
        return Ok(());
    }
    g.tails(
        &q.key,
        &AIRPORT_TAILS,
        &[AIRPORT],
        AIRPORT_TAIL_FACTOR,
        &SHADOWING_KINDS,
        DEDUPE_POINT_KM,
    )?;
    Ok(())
}
