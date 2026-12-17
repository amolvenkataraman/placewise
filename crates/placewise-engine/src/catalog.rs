//! The packs an engine reads and their layers, known by key ("<pack>/<layer>", as
//! `Result.sources` names them), with the columns the rules read decoded once and shared.

use std::collections::BTreeMap;
use std::sync::{Arc, Mutex, OnceLock};

use placewise_pack::{Container, Dtype, Error, FieldType, Kind, Layer, Pack, PointIndex, PolygonLayer};

/// A layer of one of the engine's packs: its position in [`Catalog::layers`].
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub struct LayerId(pub u32);

impl LayerId {
    pub fn index(self) -> usize {
        self.0 as usize
    }
}

/// A layer's string table, checked once and shared by every string field of the layer. One buffer
/// and one offset per string, not a `String` per string per field: string k is
/// `text[ends[k - 1]..ends[k]]` (0 for k = 0), or, read in place, bytes `starts[k]..ends[k]` of
/// the pack's own blob. In place (a schema-3 pack: a memory-mapped section, or a compressed one
/// the reader decoded once), the text is the pack's, so a process holds no copy of it, and
/// processes mapping the same pack share its pages.
pub struct Table {
    text: String,
    ends: Vec<u32>,
    /// read in place: the blob and where each string starts
    shared: Option<(placewise_pack::Shared, Vec<u32>)>,
}

impl Table {
    /// The strings of `strings` read in place from `blob`, its bytes: every string's bounds
    /// checked and its text checked to be UTF-8 here, once. None when an offset passes 4 GiB.
    fn in_place(
        blob: placewise_pack::Shared,
        strings: &placewise_pack::StringTable<'_>,
    ) -> Result<Option<Self>, Error> {
        let bytes = blob.bytes();
        let (mut starts, mut ends) = (
            Vec::with_capacity(strings.len()),
            Vec::with_capacity(strings.len()),
        );
        for k in 0..strings.len() {
            let (a, b) = strings
                .bounds(k)
                .filter(|&(_, b)| b <= bytes.len())
                .ok_or_else(|| Error::Format(format!("string {k} is outside the string table")))?;
            core::str::from_utf8(&bytes[a..b])
                .map_err(|_| Error::Format(format!("string {k} is not UTF-8")))?;
            let (Ok(a), Ok(b)) = (u32::try_from(a), u32::try_from(b)) else {
                return Ok(None);
            };
            starts.push(a);
            ends.push(b);
        }
        Ok(Some(Self {
            text: String::new(),
            ends,
            shared: Some((blob, starts)),
        }))
    }

    fn new<'s>(strings: impl ExactSizeIterator<Item = Result<&'s str, Error>>) -> Result<Self, Error> {
        let mut text = String::new();
        let mut ends = Vec::with_capacity(strings.len());
        for s in strings {
            text.push_str(s?);
            let end =
                u32::try_from(text.len()).map_err(|_| Error::Format("string table over 4 GiB".into()))?;
            ends.push(end);
        }
        text.shrink_to_fit();
        Ok(Self {
            text,
            ends,
            shared: None,
        })
    }

    pub fn get(&self, k: usize) -> &str {
        if let Some((blob, starts)) = &self.shared {
            // checked UTF-8 when the table was made, so this never falls back
            let bytes = &blob.bytes()[starts[k] as usize..self.ends[k] as usize];
            return core::str::from_utf8(bytes).unwrap_or_default();
        }
        let start = if k == 0 { 0 } else { self.ends[k - 1] as usize };
        &self.text[start..self.ends[k] as usize]
    }

    pub fn len(&self) -> usize {
        self.ends.len()
    }

    pub fn is_empty(&self) -> bool {
        self.ends.is_empty()
    }
}

/// A string column: each row's code into its layer's [`Table`] (derived ids: one string per row).
pub struct Strs {
    codes: Vec<u32>,
    table: Arc<Table>,
}

impl Strs {
    pub fn get(&self, row: usize) -> &str {
        self.table.get(self.codes[row] as usize)
    }

    /// The code of a row: rows with the same string have the same code.
    pub fn code(&self, row: usize) -> u32 {
        self.codes[row]
    }

    pub fn len(&self) -> usize {
        self.codes.len()
    }

    pub fn is_empty(&self) -> bool {
        self.codes.is_empty()
    }

    /// Every row's string, in row order.
    pub fn iter(&self) -> impl Iterator<Item = &str> + '_ {
        self.codes.iter().map(|&c| self.table.get(c as usize))
    }

    /// Per string of the table, whether it satisfies `f`.
    pub fn table_flags(&self, f: impl Fn(&str) -> bool) -> Vec<bool> {
        (0..self.table.len()).map(|k| f(self.table.get(k))).collect()
    }

    /// Per row, `flags[code]`.
    pub fn by_row(&self, flags: &[bool]) -> Vec<bool> {
        self.codes.iter().map(|&c| flags[c as usize]).collect()
    }
}

struct Entry {
    pack: usize,
    name: String,
    key: String,
    kind: Kind,
    count: usize,
}

/// A point layer's coordinates in degrees, as the pack stores them (e7 / 1e7).
pub struct Coords {
    pub lat: Vec<f64>,
    pub lon: Vec<f64>,
    /// each row's rank for ties at equal distances (a schema-3 layer's priority; None: the row)
    pub rank: Option<Vec<u32>>,
}

type ColumnCache<T> = Mutex<BTreeMap<(LayerId, String), Option<Arc<T>>>>;

/// The packs, in the order given, and every layer of each.
pub struct Catalog<C> {
    packs: Vec<Arc<Pack<C>>>,
    /// per pack, its licence when it is share-alike ([`Catalog::share_alike`])
    licences: Vec<Option<String>>,
    entries: Vec<Entry>,
    strs: ColumnCache<Strs>,
    tables: Vec<OnceLock<Arc<Table>>>,
    f64s: ColumnCache<Vec<f64>>,
    coords: Vec<OnceLock<Arc<Coords>>>,
    indexes: Vec<OnceLock<PointIndex<'static>>>,
    bboxes: Vec<OnceLock<Arc<Vec<[f64; 4]>>>>,
}

impl<C: Container> Catalog<C> {
    pub fn new(packs: Vec<Arc<Pack<C>>>) -> Self {
        let mut entries = Vec::new();
        for (p, pack) in packs.iter().enumerate() {
            for meta in pack.layers() {
                entries.push(Entry {
                    pack: p,
                    name: meta.name.clone(),
                    key: format!("{}/{}", pack.manifest().name, meta.name),
                    kind: meta.kind.clone(),
                    count: meta.count as usize,
                });
            }
        }
        let n = entries.len();
        let licences = packs
            .iter()
            .map(|p| share_alike_licence(&p.manifest().raw, &p.manifest().name))
            .collect();
        Self {
            packs,
            licences,
            entries,
            strs: Mutex::default(),
            tables: (0..n).map(|_| OnceLock::new()).collect(),
            f64s: Mutex::default(),
            coords: (0..n).map(|_| OnceLock::new()).collect(),
            indexes: (0..n).map(|_| OnceLock::new()).collect(),
            bboxes: (0..n).map(|_| OnceLock::new()).collect(),
        }
    }

    pub fn packs(&self) -> &[Arc<Pack<C>>] {
        &self.packs
    }

    /// The name of pack `p`.
    pub fn pack_name(&self, p: usize) -> &str {
        &self.packs[p].manifest().name
    }

    /// The licence of pack `p` when it is share-alike (its manifest says `share_alike: true`, or
    /// its name ends in `-sa`): the manifest's `licence`, else "share-alike". None for the rest.
    pub fn share_alike(&self, p: usize) -> Option<&str> {
        self.licences[p].as_deref()
    }

    /// Whether layer `id` is in a share-alike pack.
    pub fn is_share_alike(&self, id: LayerId) -> bool {
        self.licences[self.entries[id.index()].pack].is_some()
    }

    /// Every layer, in pack order then layer order.
    pub fn layers(&self) -> impl Iterator<Item = LayerId> + '_ {
        (0..self.entries.len() as u32).map(LayerId)
    }

    /// Layer `name` of pack `p`.
    pub fn in_pack(&self, p: usize, name: &str) -> Option<LayerId> {
        self.entries
            .iter()
            .position(|e| e.pack == p && e.name == name)
            .map(|i| LayerId(i as u32))
    }

    /// Layer `name` of the first pack that has it.
    pub fn first(&self, name: &str) -> Option<LayerId> {
        self.entries
            .iter()
            .position(|e| e.name == name)
            .map(|i| LayerId(i as u32))
    }

    /// Whether pack `p` has a layer called `name`.
    pub fn has(&self, p: usize, name: &str) -> bool {
        self.in_pack(p, name).is_some()
    }

    /// A layer by its key ("usa/places").
    pub fn by_key(&self, key: &str) -> Option<LayerId> {
        self.entries
            .iter()
            .position(|e| e.key == key)
            .map(|i| LayerId(i as u32))
    }

    pub fn key(&self, id: LayerId) -> &str {
        &self.entries[id.index()].key
    }

    pub fn name(&self, id: LayerId) -> &str {
        &self.entries[id.index()].name
    }

    pub fn pack_of(&self, id: LayerId) -> usize {
        self.entries[id.index()].pack
    }

    pub fn kind(&self, id: LayerId) -> &Kind {
        &self.entries[id.index()].kind
    }

    pub fn count(&self, id: LayerId) -> usize {
        self.entries[id.index()].count
    }

    /// The layer's properties.
    pub fn layer(&self, id: LayerId) -> Result<Layer<'_>, Error> {
        let e = &self.entries[id.index()];
        self.packs[e.pack].layer(&e.name)
    }

    /// Whether the layer has a field called `field`.
    pub fn has_field(&self, id: LayerId, field: &str) -> bool {
        self.layer(id).is_ok_and(|l| l.meta().field(field).is_some())
    }

    /// The layer's first source, as `Place.source` has it.
    pub fn source(&self, id: LayerId) -> Option<&str> {
        let e = &self.entries[id.index()];
        self.packs[e.pack]
            .layers()
            .iter()
            .find(|m| m.name == e.name)
            .and_then(|m| m.sources.first())
            .map(String::as_str)
    }

    pub fn polygons(&self, id: LayerId) -> Result<PolygonLayer<'_>, Error> {
        let e = &self.entries[id.index()];
        self.packs[e.pack].polygon_layer(&e.name)
    }

    /// A string field's values (None when the layer has no such field); ids as derived.
    pub fn strs(&self, id: LayerId, field: &str) -> Result<Option<Arc<Strs>>, Error> {
        let key = (id, field.to_string());
        if let Some(found) = lock(&self.strs).get(&key) {
            return Ok(found.clone());
        }
        let layer = self.layer(id)?;
        let made = match layer.meta().field(field) {
            None => None,
            Some(f) if f.ty != FieldType::Str => {
                return Err(Error::Format(format!(
                    "field {field:?} of layer {:?} is not a string field",
                    self.key(id)
                )));
            }
            Some(f) if f.template.is_some() => {
                let ids = layer.ids()?;
                let table = Table::new(ids.iter().map(|s| Ok(s.as_str())))?;
                Some(Arc::new(Strs {
                    codes: (0..table.len() as u32).collect(),
                    table: Arc::new(table),
                }))
            }
            Some(_) => {
                let table = self.table(id)?;
                let codes = layer
                    .string_codes(field)?
                    .iter()
                    .map(|&c| {
                        u32::try_from(c)
                            .ok()
                            .filter(|&c| (c as usize) < table.len())
                            .ok_or_else(|| Error::Format(format!("string code {c} out of range")))
                    })
                    .collect::<Result<Vec<_>, _>>()?;
                Some(Arc::new(Strs { codes, table }))
            }
        };
        lock(&self.strs).insert(key, made.clone());
        Ok(made)
    }

    /// The layer's string table, decoded on first use and shared by its string fields.
    fn table(&self, id: LayerId) -> Result<Arc<Table>, Error> {
        if let Some(t) = self.tables[id.index()].get() {
            return Ok(t.clone());
        }
        let layer = self.layer(id)?;
        let strings = layer.strings()?;
        let shared = match layer.strings_shared()? {
            Some(blob) => Table::in_place(blob, &strings)?,
            None => None,
        };
        let made = Arc::new(match shared {
            Some(t) => t,
            None => Table::new((0..strings.len()).map(|k| strings.get(k)))?,
        });
        Ok(self.tables[id.index()].get_or_init(|| made).clone())
    }

    /// A string field's values, or "" for every row when the layer lacks the field.
    pub fn strs_or_empty(&self, id: LayerId, field: &str) -> Result<Arc<Strs>, Error> {
        Ok(self.strs(id, field)?.unwrap_or_else(|| {
            Arc::new(Strs {
                codes: vec![0; self.count(id)],
                table: Arc::new(Table {
                    text: String::new(),
                    ends: vec![0],
                    shared: None,
                }),
            })
        }))
    }

    /// A numeric field as float64, nulls as stored (the sentinel, NaN), as NumPy's
    /// `asarray(column, float64)` has it; None when the layer has no such field.
    pub fn f64s(&self, id: LayerId, field: &str) -> Result<Option<Arc<Vec<f64>>>, Error> {
        let key = (id, field.to_string());
        if let Some(found) = lock(&self.f64s).get(&key) {
            return Ok(found.clone());
        }
        let layer = self.layer(id)?;
        let made = match layer.meta().field(field).map(|f| f.ty.clone()) {
            None => None,
            Some(FieldType::Str) => {
                return Err(Error::Format(format!("field {field:?} is not numeric")));
            }
            Some(FieldType::Number(d)) => Some(Arc::new(numbers(&layer, field, d)?)),
        };
        lock(&self.f64s).insert(key, made.clone());
        Ok(made)
    }

    /// A numeric field's value at one row, None for null (the sentinel, NaN) or no such field.
    pub fn number(&self, id: LayerId, field: &str, row: usize) -> Result<Option<f64>, Error> {
        let Some(values) = self.f64s(id, field)? else {
            return Ok(None);
        };
        let v = values[row];
        let null = self
            .layer(id)?
            .meta()
            .field(field)
            .and_then(|f| f.null)
            .is_some_and(|s| v == s as f64);
        Ok((!v.is_nan() && !null).then_some(v))
    }

    /// A point layer's coordinates.
    pub fn coords(&self, id: LayerId) -> Result<Arc<Coords>, Error> {
        if let Some(c) = self.coords[id.index()].get() {
            return Ok(c.clone());
        }
        let e = &self.entries[id.index()];
        let (lat, lon) = self.packs[e.pack].points(&e.name)?;
        let rank = self.packs[e.pack].layer(&e.name)?.priority()?;
        let made = Arc::new(Coords {
            lat: lat.iter().map(|&v| f64::from(v) / 1e7).collect(),
            lon: lon.iter().map(|&v| f64::from(v) / 1e7).collect(),
            rank: rank.map(|r| r.into_owned()),
        });
        Ok(self.coords[id.index()].get_or_init(|| made).clone())
    }

    /// A point layer's points as a [`PointIndex`] (indexes are rows): the pack's prebuilt tree,
    /// read in place, when it has one; else built on first use (the same tree either way).
    pub fn point_index(&self, id: LayerId) -> Result<PointIndex<'_>, Error> {
        if let Some(i) = self.indexes[id.index()].get() {
            return Ok(i.view());
        }
        let e = &self.entries[id.index()];
        if let Some(stored) = self.packs[e.pack].point_index(&e.name)? {
            return Ok(stored);
        }
        let c = self.coords(id)?;
        let index =
            PointIndex::ranked(c.lat.clone(), c.lon.clone(), c.rank.clone()).map_err(Error::Format)?;
        Ok(self.indexes[id.index()].get_or_init(|| index).view())
    }

    /// A polygon layer's bounding boxes (south, west, north, east) in degrees; west > east when
    /// a box crosses the antimeridian.
    pub fn bboxes(&self, id: LayerId) -> Result<Arc<Vec<[f64; 4]>>, Error> {
        if let Some(b) = self.bboxes[id.index()].get() {
            return Ok(b.clone());
        }
        let layer = self.polygons(id)?;
        let made: Vec<[f64; 4]> = (0..layer.count())
            .map(|f| layer.bbox(f).map(|v| f64::from(v) / 1e7))
            .collect();
        Ok(self.bboxes[id.index()].get_or_init(|| Arc::new(made)).clone())
    }
}

fn lock<T>(m: &Mutex<T>) -> std::sync::MutexGuard<'_, T> {
    m.lock().unwrap_or_else(std::sync::PoisonError::into_inner)
}

fn numbers(layer: &Layer<'_>, field: &str, d: Dtype) -> Result<Vec<f64>, Error> {
    macro_rules! read {
        ($t:ty) => {
            layer
                .column::<$t>(field)?
                .iter()
                .map(|&v| v as f64)
                .collect()
        };
    }
    Ok(match d {
        Dtype::U1 => read!(u8),
        Dtype::I1 => read!(i8),
        Dtype::U2 => read!(u16),
        Dtype::I2 => read!(i16),
        Dtype::U4 => read!(u32),
        Dtype::I4 => read!(i32),
        Dtype::U8 => read!(u64),
        Dtype::I8 => read!(i64),
        Dtype::F4 => read!(f32),
        Dtype::F8 => read!(f64),
        Dtype::Bool => layer
            .flags(field)?
            .iter()
            .map(|&v| f64::from(u8::from(v != 0)))
            .collect(),
    })
}

/// For pairs (q, value) sorted by q then feature, the position of the smallest value per q (ties
/// to the earlier pair); -1 where q has none.
pub fn best_per_query(q: &[i64], value: &[f64], n: usize) -> Vec<i64> {
    let mut best = vec![-1i64; n];
    for (j, (&qi, &v)) in q.iter().zip(value).enumerate() {
        let b = &mut best[qi as usize];
        if *b < 0 || v < value[*b as usize] {
            *b = j as i64;
        }
    }
    best
}

/// A pack's licence when it is share-alike (see [`Catalog::share_alike`]).
fn share_alike_licence(raw: &serde_json::Value, name: &str) -> Option<String> {
    let flagged = raw.get("share_alike").and_then(serde_json::Value::as_bool);
    let sa = flagged.unwrap_or_else(|| name.ends_with(crate::consts::SHARE_ALIKE_SUFFIX));
    sa.then(|| {
        raw.get("licence")
            .and_then(serde_json::Value::as_str)
            .unwrap_or("share-alike")
            .to_string()
    })
}

#[cfg(test)]
mod tests {
    use super::best_per_query;

    #[test]
    fn best_per_query_takes_the_smallest_and_the_first_on_ties() {
        let q = [0, 0, 0, 2, 2];
        let d = [3.0, 1.0, 1.0, 5.0, 4.0];
        assert_eq!(best_per_query(&q, &d, 4), [1, -1, 4, -1]);
    }

    #[test]
    fn a_share_alike_pack_names_its_licence() {
        use serde_json::json;
        let lic = |raw: serde_json::Value, name: &str| super::share_alike_licence(&raw, name);
        assert_eq!(
            lic(json!({"share_alike": true, "licence": "ODbL-1.0"}), "world-sa").as_deref(),
            Some("ODbL-1.0")
        );
        assert_eq!(lic(json!({}), "rus-sa").as_deref(), Some("share-alike"));
        assert_eq!(lic(json!({"share_alike": false}), "rus-sa"), None);
        assert_eq!(lic(json!({"licence": "CC-BY-4.0"}), "asia"), None);
    }
}
