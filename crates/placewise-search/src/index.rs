//! One pack's name index as search reads it: exact, prefix, fuzzy and code lookups answering
//! with [`Cand`]idates, each located (a point inside the feature and its radius).
//!
//! Every lookup keys its text with the index's own [`KeyForm`] (`city_key` for names, `key` for
//! codes), so raw text and an already keyed text give the same answer.

use std::borrow::Cow;
use std::cell::OnceCell;
use std::sync::OnceLock;

use placewise_pack::{Container, ContainerExt, Dtype, Error, FieldType, Kind, Layer, NameIndex, Pack};

use crate::consts::{self, CODE, PLACE_KINDS};
use crate::keys::KeyForm;
use crate::trigram::{self, Postings};

/// A candidate: one (matched name, feature) of one pack, and how it was gathered.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Cand {
    /// The pack's position among the searched packs.
    pub pack: u32,
    /// The matched entry ([`PackIndex::key`] gives its key).
    pub entry: i64,
    /// Index into the name index's layers.
    pub layer: u16,
    pub row: i64,
    /// Index into [`PLACE_KINDS`].
    pub kind: u8,
    /// Prior prominence in [0, 1].
    pub rank: f32,
    /// Index into [`consts::NAME_KINDS`].
    pub name_kind: u8,
    /// How well the text matched, in (0, 1].
    pub match_score: f32,
    /// A point inside the feature.
    pub lat: f64,
    pub lon: f64,
    /// The feature's size around that point.
    pub radius_km: f32,
    pub fuzzy: bool,
    pub prefix: bool,
    /// The context group it must sit in (-1: none).
    pub group: i64,
    pub factor: f64,
}

/// What a pack's index keeps across queries (built on first use).
#[derive(Default)]
pub struct IndexCache {
    lengths: OnceLock<Vec<u32>>,
    sizes: OnceLock<Vec<u32>>,
    built: OnceLock<trigram::Built>,
    kept: trigram::Kept,
}

/// A point layer's columns that give its radius.
struct PointRadius<'a> {
    columns: Vec<(Num<'a>, f64)>,
    population: Option<Num<'a>>,
}

enum Located<'a> {
    Polygon {
        inside: Cow<'a, [i32]>,
        radius: Cow<'a, [f32]>,
    },
    Point {
        lat: Cow<'a, [i32]>,
        lon: Cow<'a, [i32]>,
        radius: PointRadius<'a>,
    },
}

/// A numeric column of any dtype, read as f64.
pub(crate) enum Num<'a> {
    U1(Cow<'a, [u8]>),
    I1(Cow<'a, [i8]>),
    U2(Cow<'a, [u16]>),
    I2(Cow<'a, [i16]>),
    U4(Cow<'a, [u32]>),
    I4(Cow<'a, [i32]>),
    U8(Cow<'a, [u64]>),
    I8(Cow<'a, [i64]>),
    F4(Cow<'a, [f32]>),
    F8(Cow<'a, [f64]>),
}

impl Num<'_> {
    pub(crate) fn get(&self, i: usize) -> f64 {
        match self {
            Self::U1(v) => f64::from(v[i]),
            Self::I1(v) => f64::from(v[i]),
            Self::U2(v) => f64::from(v[i]),
            Self::I2(v) => f64::from(v[i]),
            Self::U4(v) => f64::from(v[i]),
            Self::I4(v) => f64::from(v[i]),
            Self::U8(v) => v[i] as f64,
            Self::I8(v) => v[i] as f64,
            Self::F4(v) => f64::from(v[i]),
            Self::F8(v) => v[i],
        }
    }
}

/// A numeric field of a layer as f64 values; None for a string field or none at all.
pub(crate) fn numeric<'a>(layer: &Layer<'a>, field: &str) -> Result<Option<Num<'a>>, Error> {
    let Some(meta) = layer.meta().field(field) else {
        return Ok(None);
    };
    let FieldType::Number(dtype) = meta.ty else {
        return Ok(None);
    };
    Ok(Some(match dtype {
        // a bool column is no measure
        Dtype::Bool => return Ok(None),
        Dtype::U1 => Num::U1(layer.column(field)?),
        Dtype::I1 => Num::I1(layer.column(field)?),
        Dtype::U2 => Num::U2(layer.column(field)?),
        Dtype::I2 => Num::I2(layer.column(field)?),
        Dtype::U4 => Num::U4(layer.column(field)?),
        Dtype::I4 => Num::I4(layer.column(field)?),
        Dtype::U8 => Num::U8(layer.column(field)?),
        Dtype::I8 => Num::I8(layer.column(field)?),
        Dtype::F4 => Num::F4(layer.column(field)?),
        Dtype::F8 => Num::F8(layer.column(field)?),
    }))
}

/// The entry arrays.
struct Entries<'a> {
    layer: Num<'a>,
    row: Cow<'a, [i32]>,
    kind: Cow<'a, [u8]>,
    rank: Cow<'a, [f32]>,
    name_kind: Cow<'a, [u8]>,
}

/// One pack's name index, opened for a query.
pub struct PackIndex<'a, C: Container> {
    pub(crate) pos: u32,
    pack: &'a Pack<C>,
    names: NameIndex<'a>,
    cache: &'a IndexCache,
    form: KeyForm,
    /// names.json kinds -> PLACE_KINDS
    kinds: Vec<u8>,
    entries: Entries<'a>,
    polygon: Vec<bool>,
    located: Vec<OnceCell<Located<'a>>>,
}

impl<'a, C: Container> PackIndex<'a, C> {
    /// The index of the pack at position `pos`, None when it has none.
    pub fn open(pack: &'a Pack<C>, cache: &'a IndexCache, pos: u32) -> Result<Option<Self>, Error> {
        let Some(names) = pack.names()? else {
            return Ok(None);
        };
        let form = KeyForm::from_meta(names.meta()).ok_or_else(|| {
            Error::Format(format!(
                "names.json: unknown key form {:?}",
                names.meta().get("keys")
            ))
        })?;
        let kinds = names
            .meta()
            .get("kinds")
            .and_then(serde_json::Value::as_array)
            .map(|a| {
                a.iter()
                    .map(|k| {
                        let k = k.as_str().unwrap_or("");
                        PLACE_KINDS
                            .iter()
                            .position(|p| *p == k)
                            .map(|p| p as u8)
                            .ok_or_else(|| Error::Format(format!("names.json: unknown kind {k:?}")))
                    })
                    .collect::<Result<Vec<_>, _>>()
            })
            .transpose()?
            .unwrap_or_default();
        let c = pack.container();
        let layer = match c.array("names/layer")? {
            Some((info, _)) if info.dtype == Dtype::U2 => Num::U2(c.vector("names/layer", None)?),
            _ => Num::U1(c.vector("names/layer", None)?),
        };
        let entries = Entries {
            layer,
            row: c.vector("names/row", None)?,
            kind: c.vector("names/kind", None)?,
            rank: c.vector("names/rank", None)?,
            name_kind: c.vector("names/name_kind", None)?,
        };
        let polygon = names
            .layers()
            .iter()
            .map(|l| Ok(pack.layer(l)?.meta().kind == Kind::Polygon))
            .collect::<Result<Vec<_>, Error>>()?;
        let located = names.layers().iter().map(|_| OnceCell::new()).collect();
        Ok(Some(Self {
            pos,
            pack,
            names,
            cache,
            form,
            kinds,
            entries,
            polygon,
            located,
        }))
    }

    /// The pack.
    pub fn pack(&self) -> &'a Pack<C> {
        self.pack
    }

    /// The key form the index was written with.
    pub fn form(&self) -> KeyForm {
        self.form
    }

    /// The indexed layers' names.
    pub fn layers(&self) -> &[String] {
        self.names.layers()
    }

    /// Indexed layer `layer`.
    pub fn layer(&self, layer: u16) -> Result<Layer<'a>, Error> {
        self.pack.layer(&self.names.layers()[layer as usize])
    }

    /// Whether indexed layer `layer` holds polygons.
    pub fn is_polygon(&self, layer: u16) -> bool {
        self.polygon[layer as usize]
    }

    // -- lookups ---------------------------------------------------------------------------------

    /// Entries whose name key equals the text's, highest rank first.
    pub fn exact(&self, text: &str) -> Result<Vec<Cand>, Error> {
        let table = self.names.names();
        let Some(k) = table.find(&self.form.city_key(text)) else {
            return Ok(Vec::new());
        };
        table.entries(k).map(|e| self.cand(e as i64, 1.0, None)).collect()
    }

    /// Up to `limit` features with a name key starting with the text's, highest rank first, one
    /// per feature; match_score = the share of the key typed (bytes).
    pub fn prefix(&self, text: &str, limit: usize) -> Result<Vec<Cand>, Error> {
        let q = self.form.city_key(text);
        if q.is_empty() || limit == 0 {
            return Ok(Vec::new());
        }
        let table = self.names.names();
        let keys = table.prefix_range(&q);
        if keys.is_empty() {
            return Ok(Vec::new());
        }
        let mut found: Vec<(i64, f64)> = Vec::new();
        for k in keys {
            let len = table.key_bytes(k).len().max(1) as f64;
            let score = (q.len() as f64 / len).min(1.0);
            found.extend(table.entries(k).map(|e| (e as i64, score)));
        }
        let pool = limit * consts::PREFIX_POOL;
        if found.len() > pool {
            // the best `pool` by rank, ties to the lower entry; then back in entry order
            found.sort_by(|a, b| {
                let (ra, rb) = (self.entries.rank[a.0 as usize], self.entries.rank[b.0 as usize]);
                rb.total_cmp(&ra).then(a.0.cmp(&b.0))
            });
            found.truncate(pool);
            found.sort_by_key(|f| f.0);
        }
        self.best_per_feature(found, limit, false, None)
    }

    /// Up to `limit` features whose name key is near the text's (trigram overlap, then
    /// Damerau-Levenshtein), best match_score first, then rank; one per feature.
    pub fn fuzzy(&self, text: &str, limit: usize) -> Result<Vec<Cand>, Error> {
        let q = self.form.city_key(text);
        let table = self.names.names();
        if q.is_empty() || limit == 0 || table.is_empty() {
            return Ok(Vec::new());
        }
        let near = trigram::near(&q, table, self.lengths(), self.sizes()?, &self.postings()?);
        let mut found = Vec::new();
        for (k, score) in near {
            found.extend(table.entries(k).map(|e| (e as i64, score)));
        }
        self.best_per_feature(found, limit, true, None)
    }

    /// Entries whose code equals the text's key, and rows whose id is the text; "wikidata:Q42"
    /// also finds the bare QID. Exact only, highest rank first, one per feature.
    pub fn codes(&self, text: &str) -> Result<Vec<Cand>, Error> {
        let text = crate::text::strip(text);
        let mut variants = vec![text.to_string()];
        if let Some(q) = wikidata_qid(text) {
            if q != text {
                variants.push(q.to_string());
            }
        }
        let table = self.names.codes();
        let mut found = Vec::new();
        for v in &variants {
            if let Some(k) = table.find(&self.form.key(v)) {
                found.extend(table.entries(k).map(|e| (e as i64, 1.0)));
            }
        }
        for name in self.names.layers() {
            let layer = self.pack.layer(name)?;
            if let Some(row) = self.names.find_id(&layer, text)? {
                let entry = self
                    .pack
                    .container()
                    .vector::<i32>(&format!("names/entry/{name}"), None)?;
                let e = entry[row];
                if e >= 0 {
                    found.push((i64::from(e), 1.0));
                }
            }
        }
        let n = found.len();
        self.best_per_feature(found, n, false, Some(CODE))
    }

    /// The key an entry matched on.
    pub fn key(&self, entry: i64) -> String {
        let names = self.names.names();
        let end = if names.is_empty() {
            0
        } else {
            names.entries(names.len() - 1).end
        };
        let table = if (entry as usize) < end || self.names.codes().is_empty() {
            names
        } else {
            self.names.codes()
        };
        // the last key whose entries start at or before `entry`
        let (mut lo, mut hi) = (0, table.len());
        while lo < hi {
            let mid = (lo + hi) / 2;
            if table.entries(mid).start as i64 <= entry {
                lo = mid + 1;
            } else {
                hi = mid;
            }
        }
        table.key(lo.saturating_sub(1)).to_string()
    }

    // -- internals -------------------------------------------------------------------------------

    /// One candidate per feature, by rank (`by_score`: by score, then rank), then entry; at most
    /// `limit`.
    fn best_per_feature(
        &self,
        mut found: Vec<(i64, f64)>,
        limit: usize,
        by_score: bool,
        name_kind: Option<u8>,
    ) -> Result<Vec<Cand>, Error> {
        let rank = |e: i64| self.entries.rank[e as usize];
        found.sort_by(|a, b| {
            let (ra, rb) = (rank(a.0), rank(b.0));
            let by_rank = rb.total_cmp(&ra);
            let by_match = b.1.total_cmp(&a.1);
            if by_score {
                by_match.then(by_rank)
            } else {
                by_rank.then(by_match)
            }
            .then(a.0.cmp(&b.0))
        });
        let mut seen = std::collections::BTreeSet::new();
        let mut out = Vec::new();
        for (e, score) in found {
            if out.len() >= limit {
                break;
            }
            let feature = (
                self.entries.layer.get(e as usize) as u64,
                self.entries.row[e as usize],
            );
            if seen.insert(feature) {
                out.push(self.cand(e, score, name_kind)?);
            }
        }
        Ok(out)
    }

    fn cand(&self, entry: i64, score: f64, name_kind: Option<u8>) -> Result<Cand, Error> {
        let e = entry as usize;
        let layer = self.entries.layer.get(e) as u16;
        let row = i64::from(self.entries.row[e]);
        let (lat, lon, radius_km) = self.locate(layer, row as usize)?;
        let kind = self.entries.kind[e] as usize;
        Ok(Cand {
            pack: self.pos,
            entry,
            layer,
            row,
            kind: *self
                .kinds
                .get(kind)
                .ok_or_else(|| Error::Format(format!("names: kind {kind}")))?,
            rank: self.entries.rank[e],
            name_kind: name_kind.unwrap_or(self.entries.name_kind[e]),
            match_score: score as f32,
            lat,
            lon,
            radius_km,
            fuzzy: false,
            prefix: false,
            group: -1,
            factor: 1.0,
        })
    }

    /// (lat, lon, radius_km) of a feature: for polygons the stored inside point and radius, for
    /// points the point and its radius column, population disc or default.
    pub fn locate(&self, layer: u16, row: usize) -> Result<(f64, f64, f32), Error> {
        let slot = &self.located[layer as usize];
        let located = match slot.get() {
            Some(l) => l,
            None => {
                let l = self.open_located(layer)?;
                let _ = slot.set(l);
                slot.get().expect("just set")
            }
        };
        Ok(match located {
            Located::Polygon { inside, radius } => (
                f64::from(inside[2 * row]) / 1e7,
                f64::from(inside[2 * row + 1]) / 1e7,
                radius[row],
            ),
            Located::Point { lat, lon, radius } => (
                f64::from(lat[row]) / 1e7,
                f64::from(lon[row]) / 1e7,
                point_radius(radius, row) as f32,
            ),
        })
    }

    fn open_located(&self, layer: u16) -> Result<Located<'a>, Error> {
        let name = &self.names.layers()[layer as usize];
        let c = self.pack.container();
        if self.polygon[layer as usize] {
            return Ok(Located::Polygon {
                inside: c.typed::<i32>(&format!("names/inside/{name}"))?.1,
                radius: c.vector(&format!("names/radius/{name}"), None)?,
            });
        }
        let lyr = self.pack.layer(name)?;
        let (lat, lon) = self.pack.points(name)?;
        let mut columns = Vec::new();
        for (field, scale) in [("radius_km", 1.0), ("radius_m", 1e-3)] {
            if let Some(n) = numeric(&lyr, field)? {
                columns.push((n, scale));
            }
        }
        Ok(Located::Point {
            lat,
            lon,
            radius: PointRadius {
                columns,
                population: numeric(&lyr, "population")?,
            },
        })
    }

    fn lengths(&self) -> &'a [u32] {
        self.cache
            .lengths
            .get_or_init(|| trigram::char_lengths(self.names.names()))
    }

    fn sizes(&self) -> Result<&'a [u32], Error> {
        if let Some(s) = self.cache.sizes.get() {
            return Ok(s);
        }
        let mut sizes = self.lengths().to_vec();
        if self.pack.container().array("names/trigram_repeats")?.is_some() {
            let (_, repeats) = self.pack.container().typed::<i32>("names/trigram_repeats")?;
            for pair in repeats.chunks_exact(2) {
                if let Some(s) = sizes.get_mut(pair[0] as usize) {
                    *s = pair[1] as u32;
                }
            }
        } else {
            sizes = self.built().sizes.clone();
        }
        Ok(self.cache.sizes.get_or_init(|| sizes))
    }

    fn built(&self) -> &'a trigram::Built {
        self.cache
            .built
            .get_or_init(|| trigram::Built::new(self.names.names(), self.lengths()))
    }

    fn postings(&self) -> Result<Postings<'a>, Error> {
        let c = self.pack.container();
        if c.array("names/trigram_codes")?.is_none() {
            return Ok(Postings::Built(self.built()));
        }
        let start = match c.array("names/trigram_start")? {
            Some((info, _)) if info.dtype == Dtype::I8 => Num::I8(c.vector("names/trigram_start", None)?),
            _ => Num::U4(c.vector("names/trigram_start", None)?),
        };
        Ok(Postings::Packed {
            codes: c.vector("names/trigram_codes", None)?,
            counts: c.vector("names/trigram_counts", None)?,
            start,
            blob: c.blob("names/trigram_postings")?.unwrap_or(Cow::Borrowed(&[])),
            kept: &self.cache.kept,
        })
    }
}

fn point_radius(r: &PointRadius<'_>, row: usize) -> f64 {
    for (column, scale) in &r.columns {
        let v = column.get(row) * scale;
        if v > 0.0 {
            return v;
        }
    }
    if let Some(p) = &r.population {
        let people = p.get(row);
        if people > 0.0 {
            let disc = (people.max(0.0) / consts::POINT_DENSITY_PER_KM2 / core::f64::consts::PI).sqrt();
            return disc.clamp(consts::POINT_MIN_RADIUS_KM, consts::POINT_MAX_RADIUS_KM);
        }
    }
    consts::POINT_DEFAULT_RADIUS_KM
}

/// The QID of "wikidata:Q42" (any case), as written.
fn wikidata_qid(text: &str) -> Option<&str> {
    let (scheme, rest) = text.split_once(':')?;
    let digits = rest.get(1..)?;
    let ok = scheme.eq_ignore_ascii_case("wikidata")
        && rest.starts_with(['Q', 'q'])
        && !digits.is_empty()
        && digits.chars().all(crate::text::is_decimal);
    ok.then_some(rest)
}
