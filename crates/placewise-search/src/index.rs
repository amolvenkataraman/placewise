//! One pack's name index as search reads it: exact, prefix, fuzzy and code lookups answering
//! with [`Cand`]idates, each located (a point inside the feature and its radius).
//!
//! Every lookup keys its text with the index's own [`KeyForm`] (`city_key` for names, `key` for
//! codes), so raw text and an already keyed text give the same answer.

use std::borrow::Cow;
use std::cell::OnceCell;
use std::collections::{BTreeMap, HashMap};
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::{Arc, Mutex, OnceLock};

use placewise_pack::sphere::haversine_km;
use placewise_pack::{
    Container, ContainerExt, Dtype, EntryLangs, Error, FieldType, Kind, Layer, NameIndex, NamesTable, Pack,
    PolygonLayer,
};

use crate::attach::{ByRow, Checked, Col, Rows, TargetFrames, Targets};
use crate::consts::{self, CODE, LOCALITY, PLACE_KINDS};
use crate::keys::KeyForm;
use crate::languages::{Languages, Wanted, wanted};
use crate::trigram::{self, Postings};

/// Layers no name index covers whose rows [`PackIndex::unindexed`] still finds by id, for get(),
/// and the kind each row is: the world-towns pack's town outlines (a lookup names a town's
/// locality), the units that only name a town (`admin4`, `municipalities`), the postcode areas, and
/// Natural Earth's disputed areas, which the world pack's index leaves out where
/// each is a country unit's (packbuild/name_specs.py; a lookup names one a `region`). The other
/// layers no index covers hold facts about an area rather than places (`timezones`,
/// `country_facts`): no answer gives their ids, and get() finds none of them.
pub const UNINDEXED_KINDS: [(&str, u8); 6] = [
    ("towns", LOCALITY),
    ("worldviews", consts::kind("region")),
    ("admin4", LOCALITY),
    ("municipalities", LOCALITY),
    ("states", consts::kind("admin1")),
    ("postal_areas", consts::kind("postal_code")),
];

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
    /// Matched by a name of an attached names pack: a language neither local nor English.
    pub translated: bool,
    /// Matched by such a name in a language outside the query's ([`Languages`]): it ranks below
    /// the place's own names and names in the user's languages.
    pub foreign: bool,
}

/// What a pack's index keeps across queries (built on first use).
#[derive(Default)]
pub struct IndexCache {
    lengths: OnceLock<Vec<u32>>,
    sizes: OnceLock<Vec<u32>>,
    built: OnceLock<trigram::Built>,
    kept: trigram::Kept,
    /// A names pack's entries resolved to its target's rows ([`PackIndex::attach`]).
    attached: OnceLock<Arc<Resolved>>,
    /// A target pack's layers' fid -> row, shared by every names pack attached to them.
    fid_rows: Mutex<BTreeMap<String, Arc<HashMap<u64, i32>>>>,
    /// How many times this cache built an attachment or a layer's fid -> row map.
    builds: AtomicUsize,
    /// A names pack attached by row: the frames of its entry columns read so far.
    by_row: Arc<ByRow>,
    /// A target pack's layers' fid columns' frames, read to check entries attached by row.
    target_frames: TargetFrames,
}

impl IndexCache {
    /// How many attachments and fid -> row maps this cache has built: each is built once per
    /// session, so later queries add none.
    pub fn attach_builds(&self) -> usize {
        self.builds.load(Ordering::Relaxed)
    }

    /// Layer `layer`'s fid -> row map, built on first use and kept.
    fn fid_rows(&self, layer: &Layer<'_>) -> Result<Arc<HashMap<u64, i32>>, Error> {
        let mut maps = self
            .fid_rows
            .lock()
            .map_err(|_| Error::Format("fid map lock".into()))?;
        if let Some(m) = maps.get(layer.name()) {
            return Ok(Arc::clone(m));
        }
        let m = Arc::new(fid_rows(layer)?);
        self.builds.fetch_add(1, Ordering::Relaxed);
        maps.insert(layer.name().to_string(), Arc::clone(&m));
        Ok(m)
    }
}

/// A names pack's search entries, resolved once per session against its target's index: each
/// entry's own layer and fid, the target's layer and row (-1: no row has the fid), kind, rank
/// and name kind; and the pack's languages.
#[derive(Debug, Default)]
struct Resolved {
    tags: Vec<String>,
    own_layer: Vec<u16>,
    fid: Vec<u64>,
    layer: Vec<u16>,
    row: Vec<i32>,
    /// PLACE_KINDS index
    kind: Vec<u8>,
    rank: Vec<f32>,
    name_kind: Vec<u8>,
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
    /// A polygon layer no name index covers: each feature's point found from its outline when
    /// asked ([`inside_point`]).
    Outline(Box<PolygonLayer<'a>>),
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

impl Entries<'_> {
    /// A pack without a name index's: none.
    fn none() -> Self {
        Self {
            layer: Num::U1(Cow::Borrowed(&[])),
            row: Cow::Borrowed(&[]),
            kind: Cow::Borrowed(&[]),
            rank: Cow::Borrowed(&[]),
            name_kind: Cow::Borrowed(&[]),
        }
    }
}

/// An entry's (layer, row, PLACE_KINDS kind, rank, name_kind).
type EntryFields = (u16, i32, u8, f32, u8);

/// A names pack's search index attached to its target's index (docs/search.md, "Names packs"):
/// its own keys, and its entries with their features' rows and layers in the target. Its entries
/// follow the target's own in entry numbering, from `base`.
struct Extra<'a, C: Container> {
    names: NameIndex<'a>,
    /// the names pack, its languages (`names.tags` of its manifest) and its layers' names
    /// tables, opened when a query wants some of its languages but not all
    pack: &'a Pack<C>,
    tables: OnceCell<Vec<Option<NamesTable>>>,
    /// its entries' languages and scripts, opened on first use
    langs: OnceCell<Option<EntryLangs<'a>>>,
    base: i64,
    /// the names pack's cache: its join on fid, once built
    cache: &'a IndexCache,
    src: Src<'a, C>,
}

/// How an attached names pack's entries find their rows.
enum Src<'a, C: Container> {
    /// joined on fid, once per session (kept in the names pack's [`IndexCache`])
    Joined(Arc<Resolved>),
    /// by its `search/row`, written for this very target ([`crate::attach`])
    Rows(Rows<'a, C>),
}

impl<C: Container> Extra<'_, C> {
    fn len(&self) -> i64 {
        match &self.src {
            Src::Joined(r) => r.row.len() as i64,
            Src::Rows(r) => r.len() as i64,
        }
    }

    fn tags(&self) -> &[String] {
        match &self.src {
            Src::Joined(r) => &r.tags,
            Src::Rows(r) => &r.tags,
        }
    }

    /// Entry `i`'s layer in the names pack and its fid.
    fn own(&self, i: usize) -> Result<(u16, u64), Error> {
        match &self.src {
            Src::Joined(r) => Ok((r.own_layer[i], r.fid[i])),
            Src::Rows(r) => Ok((r.own_layer(i)?, r.fid(i)?)),
        }
    }

    /// Whether entry `i`, matched on `key` (in `form`), is a name in a language `langs` wants:
    /// one of its feature's names in this pack with a wanted tag has that key.
    fn wants(&self, i: usize, key: &str, form: KeyForm, langs: &Languages) -> bool {
        let tables = self.tables.get_or_init(|| {
            self.names
                .layers()
                .iter()
                .map(|l| self.pack.names_table(l).ok().flatten())
                .collect()
        });
        let Ok((own_layer, fid)) = self.own(i) else {
            return false;
        };
        let Some(Some(table)) = tables.get(usize::from(own_layer)) else {
            return false;
        };
        table
            .entries(table.fid_run(fid))
            .any(|n| langs.wants(n.tag) && form.index_keys(n.text, false).iter().any(|k| k == key))
    }
}

/// One pack's name index, opened for a query. A pack with none ([`PackIndex::open_all`]) has an
/// index of no entries, for the layers get() answers without one ([`UNINDEXED_KINDS`]).
pub struct PackIndex<'a, C: Container> {
    pub(crate) pos: u32,
    pack: &'a Pack<C>,
    names: Option<NameIndex<'a>>,
    /// the name index's layers, then the pack's [`UNINDEXED_KINDS`] layers it lacks: a
    /// candidate's `layer` indexes these
    layers: Vec<String>,
    cache: &'a IndexCache,
    form: KeyForm,
    /// names.json kinds -> PLACE_KINDS
    kinds: Vec<u8>,
    entries: Entries<'a>,
    polygon: Vec<bool>,
    located: Vec<OnceCell<Located<'a>>>,
    /// its entries' languages and scripts, opened on first use
    langs: OnceCell<Option<EntryLangs<'a>>>,
    extras: Vec<Extra<'a, C>>,
    /// this pack's layers' row counts and fid columns, for names packs attached by row
    targets: OnceCell<Targets<'a, C>>,
}

impl<'a, C: Container> PackIndex<'a, C> {
    /// The index of the pack at position `pos`, None when it has none.
    pub fn open(pack: &'a Pack<C>, cache: &'a IndexCache, pos: u32) -> Result<Option<Self>, Error> {
        match pack.names()? {
            Some(names) => Self::build(pack, cache, pos, Some(names)).map(Some),
            None => Ok(None),
        }
    }

    /// The index of the pack at position `pos`, or one of no entries for a pack without a name
    /// index that has a layer get() answers ([`UNINDEXED_KINDS`]); None for any other pack.
    pub fn open_all(pack: &'a Pack<C>, cache: &'a IndexCache, pos: u32) -> Result<Option<Self>, Error> {
        let names = pack.names()?;
        let indexed = names.is_some();
        let index = Self::build(pack, cache, pos, names)?;
        Ok((indexed || !index.layers.is_empty()).then_some(index))
    }

    fn build(
        pack: &'a Pack<C>,
        cache: &'a IndexCache,
        pos: u32,
        names: Option<NameIndex<'a>>,
    ) -> Result<Self, Error> {
        let mut layers: Vec<String> = names.as_ref().map(|n| n.layers().to_vec()).unwrap_or_default();
        for meta in pack.layers() {
            if UNINDEXED_KINDS.iter().any(|(l, _)| *l == meta.name) && !layers.contains(&meta.name) {
                layers.push(meta.name.clone());
            }
        }
        let polygon = layers
            .iter()
            .map(|l| Ok(pack.layer(l)?.meta().kind == Kind::Polygon))
            .collect::<Result<Vec<_>, Error>>()?;
        let located = layers.iter().map(|_| OnceCell::new()).collect();
        let (form, kinds, entries) = match &names {
            Some(names) => Self::entries(pack, names)?,
            None => (KeyForm::default(), Vec::new(), Entries::none()),
        };
        Ok(Self {
            pos,
            pack,
            names,
            layers,
            cache,
            form,
            kinds,
            entries,
            polygon,
            located,
            langs: OnceCell::new(),
            extras: Vec::new(),
            targets: OnceCell::new(),
        })
    }

    /// A name index's key form, kinds (as PLACE_KINDS) and entry arrays.
    fn entries(pack: &'a Pack<C>, names: &NameIndex<'a>) -> Result<(KeyForm, Vec<u8>, Entries<'a>), Error> {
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
        Ok((form, kinds, entries))
    }

    /// Whether `pack` is a names pack (its manifest names `targets`): its search index, if any,
    /// is attached to its target's ([`PackIndex::attach`]) rather than opened on its own.
    pub fn is_names_pack(pack: &Pack<C>) -> bool {
        pack.manifest()
            .raw
            .get("targets")
            .is_some_and(serde_json::Value::is_object)
    }

    /// The pack a names pack's layers belong to (its `targets` name one pack, whatever the layer),
    /// None for another.
    pub fn target_of(pack: &Pack<C>) -> Option<String> {
        let targets = pack.manifest().raw.get("targets")?.as_object()?;
        targets.values().find_map(|v| v.as_str().map(String::from))
    }

    /// Attach names pack `names_pack`'s search index (`names/` entries keyed by `fid`, written
    /// with this index's layers' names): its keys answer [`exact`](Self::exact) and
    /// [`prefix`](Self::prefix) as this pack's own, for the rows whose fid it names. Entries
    /// whose layer this index lacks, or whose fid no row has, are left out. A names pack without
    /// a search index, or one whose target has none, attaches nothing.
    pub fn attach(&mut self, names_pack: &'a Pack<C>, names_cache: &'a IndexCache) -> Result<(), Error> {
        if self.names.is_none() {
            return Ok(());
        }
        let Some(names) = names_pack.names()? else {
            return Ok(());
        };
        let form = KeyForm::from_meta(names.meta());
        if form != Some(self.form) {
            return Err(Error::Format(format!(
                "names pack {:?}: its search keys are {:?}, its target's {:?}",
                names_pack.manifest().name,
                names.meta().get("keys"),
                self.form.name()
            )));
        }
        let src = match self.by_row(names_pack, &names, names_cache)? {
            Some(rows) => Src::Rows(rows),
            None => Src::Joined(self.joined(names_pack, &names, names_cache)?),
        };
        let base = self.entries.row.len() as i64 + self.extras.iter().map(Extra::len).sum::<i64>();
        self.extras.push(Extra {
            names,
            pack: names_pack,
            tables: OnceCell::new(),
            langs: OnceCell::new(),
            base,
            cache: names_cache,
            src,
        });
        Ok(())
    }

    /// A names pack's entries joined on fid, built once per session.
    fn joined(
        &self,
        names_pack: &'a Pack<C>,
        names: &NameIndex<'_>,
        names_cache: &IndexCache,
    ) -> Result<Arc<Resolved>, Error> {
        Ok(match names_cache.attached.get() {
            Some(r) => Arc::clone(r),
            None => {
                let r = Arc::new(self.resolve(names_pack, names)?);
                names_cache.builds.fetch_add(1, Ordering::Relaxed);
                Arc::clone(names_cache.attached.get_or_init(|| r))
            }
        })
    }

    /// A names pack's entries by row, when its rows are for this pack and it has the columns
    /// (docs/pack-format.md, "The target's row in the names pack"); None to join on fid instead.
    fn by_row(
        &self,
        names_pack: &'a Pack<C>,
        names: &NameIndex<'_>,
        names_cache: &IndexCache,
    ) -> Result<Option<Rows<'a, C>>, Error> {
        if !self.rows_are_mine(names) || names_cache.by_row.failed.load(Ordering::Relaxed) {
            return Ok(None);
        }
        let layer_map = names
            .layers()
            .iter()
            .map(|l| self.indexed().iter().position(|m| m == l).map(|m| m as u16))
            .collect();
        let tags = names_pack.names_meta()?.map(|m| m.tags).unwrap_or_default();
        Rows::open(
            names_pack.container(),
            Arc::clone(&names_cache.by_row),
            tags,
            layer_map,
            kinds_of(names),
            self.targets()?,
        )
    }

    /// Whether a names pack's `search/row` gives rows of this pack. By content where both say it:
    /// its `search.rows_fid_sha256` must give, for each of its layers, the hash this pack's
    /// directory records for that layer's `fid` section, whatever the release listing this pack
    /// calls its version. Otherwise (a names pack built before the content key, or a pack with no
    /// section hashes) by name: its `search.rows` must be this pack's `<name>-<version>`.
    fn rows_are_mine(&self, names: &NameIndex<'_>) -> bool {
        let meta = names.meta();
        if let Some(want) = meta.get("rows_fid_sha256").and_then(serde_json::Value::as_object) {
            let c = self.pack.container();
            let mine: Option<Vec<[u8; 32]>> = names
                .layers()
                .iter()
                .map(|layer| c.section_sha256(&format!("{layer}/fid")))
                .collect();
            if let Some(mine) = mine {
                return names.layers().iter().zip(&mine).all(|(layer, sha)| {
                    let hex: String = sha.iter().map(|b| format!("{b:02x}")).collect();
                    want.get(layer)
                        .and_then(serde_json::Value::as_str)
                        .is_some_and(|h| h.eq_ignore_ascii_case(&hex))
                });
            }
        }
        let me = self.pack.manifest();
        let wanted = format!("{}-{}", me.name, me.version);
        meta.get("rows").and_then(serde_json::Value::as_str) == Some(wanted.as_str())
    }

    /// This pack's layers' row counts and fid columns, opened once per query.
    fn targets(&self) -> Result<&Targets<'a, C>, Error> {
        if let Some(t) = self.targets.get() {
            return Ok(t);
        }
        let mut targets = Vec::with_capacity(self.indexed().len());
        for name in self.indexed() {
            let count = self.pack.layer(name)?.count();
            let fid = format!("{name}/fid");
            let col = Col::open(self.pack.container(), &fid, self.cache.target_frames.get(name))?;
            targets.push((count, col));
        }
        Ok(self.targets.get_or_init(|| targets))
    }

    /// A names pack's entries resolved against this index (its layers' fid -> row maps kept in
    /// this pack's cache, shared by every names pack attached to them).
    fn resolve(&self, names_pack: &'a Pack<C>, names: &NameIndex<'_>) -> Result<Resolved, Error> {
        let c = names_pack.container();
        let fid = c.vector::<u64>("names/fid", None)?;
        let layer = c.vector::<u16>("names/layer", None)?;
        let tags = names_pack.names_meta()?.map(|m| m.tags).unwrap_or_default();
        let kind = c.vector::<u8>("names/kind", None)?;
        let rank = c.vector::<f32>("names/rank", None)?;
        let name_kind = c.vector::<u8>("names/name_kind", None)?;
        let n = fid.len();
        if [layer.len(), kind.len(), rank.len(), name_kind.len()] != [n; 4] {
            return Err(Error::Format("names pack search entries: lengths differ".into()));
        }
        let kinds = kinds_of(names);
        // each of the names pack's layers: this index's layer and its fid -> row map
        let mut maps = Vec::new();
        for name in names.layers() {
            let mine = self.indexed().iter().position(|l| l == name);
            let map = match mine {
                Some(_) => Some(self.cache.fid_rows(&self.pack.layer(name)?)?),
                None => None,
            };
            maps.push(mine.map(|m| m as u16).zip(map));
        }
        let mut x = Resolved {
            tags,
            layer: Vec::with_capacity(n),
            row: Vec::with_capacity(n),
            kind: Vec::with_capacity(n),
            rank: Vec::with_capacity(n),
            name_kind: Vec::with_capacity(n),
            ..Resolved::default()
        };
        // every entry keeps its place (the key table's ranges index them); an unmatched one gets
        // row -1 and is skipped when found
        for e in 0..n {
            let target = maps.get(layer[e] as usize).and_then(Option::as_ref);
            let found = target.and_then(|(l, m)| m.get(&fid[e]).map(|&r| (*l, r)));
            let (l, r) = found.unwrap_or((0, -1));
            x.layer.push(l);
            x.row.push(r);
            x.kind
                .push(kinds.get(kind[e] as usize).copied().flatten().unwrap_or(0));
            x.rank.push(rank[e]);
            x.name_kind.push(name_kind[e]);
        }
        x.own_layer = layer.into_owned();
        x.fid = fid.into_owned();
        Ok(x)
    }

    /// (layer, row, PLACE_KINDS kind, rank, name_kind) of entry `e`, own or attached; None for
    /// an attached entry whose feature this pack lacks.
    fn fields(&self, e: i64) -> Result<Option<EntryFields>, Error> {
        let own = self.entries.row.len() as i64;
        if e < own {
            let i = e as usize;
            let kind = self.entries.kind[i] as usize;
            let kind = *self
                .kinds
                .get(kind)
                .ok_or_else(|| Error::Format(format!("names: kind {kind}")))?;
            return Ok(Some((
                self.entries.layer.get(i) as u16,
                self.entries.row[i],
                kind,
                self.entries.rank[i],
                self.entries.name_kind[i],
            )));
        }
        let (x, i) = self
            .extra_of(e)
            .ok_or_else(|| Error::Format(format!("names: entry {e} out of range")))?;
        match &x.src {
            Src::Joined(r) => Ok(joined_fields(r, i)),
            Src::Rows(rows) => match rows.fields(i, self.targets()?)? {
                Checked::Found(f) => Ok(Some(f)),
                Checked::Missing => Ok(None),
                // rows for another build of this pack: joined on fid from here on
                Checked::Mismatch => Ok(joined_fields(&*self.joined(x.pack, &x.names, x.cache)?, i)),
            },
        }
    }

    /// The attached names pack holding entry `e`, and the entry's number in it.
    fn extra_of(&self, e: i64) -> Option<(&Extra<'a, C>, usize)> {
        let k = self.extras.partition_point(|x| x.base <= e).checked_sub(1)?;
        let x = &self.extras[k];
        (e < x.base + x.len()).then(|| (x, (e - x.base) as usize))
    }

    /// An entry's rank as [`fields`](Self::fields) gives it, None for an entry it gives none;
    /// an entry attached by row isn't checked against its row's fid here (only candidates are).
    fn entry_rank(&self, e: i64) -> Option<f32> {
        if e >= self.entries.row.len() as i64 {
            let (x, i) = self.extra_of(e)?;
            return match &x.src {
                Src::Joined(r) => (r.row[i] >= 0).then(|| r.rank[i]),
                Src::Rows(rows) => self.targets().ok().and_then(|t| rows.rank(i, t).ok().flatten()),
            };
        }
        self.fields(e).ok().flatten().map(|f| f.3)
    }

    /// An entry's rank as candidates are ordered and pooled: a foreign entry (an attached names
    /// pack's name in a language the query doesn't want) counts `TRANSLATION_FACTOR` of it, as it
    /// scores, so a place's own name is its candidate unless a translation matches much better
    /// ("Aust" finds Austria by "Austria", not by a translation's "Austri", a longer share of it
    /// typed but worth x0.7), and after every other entry, so foreign names can't crowd out
    /// the places a prefix names by their own (ranks are in [0, 1]).
    fn rank_of(&self, e: i64, foreign: bool) -> f32 {
        let Some(rank) = self.entry_rank(e) else {
            return f32::MIN;
        };
        if foreign {
            rank * consts::TRANSLATION_FACTOR as f32 - 2.0
        } else {
            rank
        }
    }

    /// Whether entries of table `t` (0: this pack's own, then each attached names pack's) found
    /// under key `k` are foreign to `langs`, given how the table's languages stand to them.
    fn foreign_in(&self, t: usize, class: Option<Wanted>, k: &[u8], e: usize, langs: &Languages) -> bool {
        match class {
            None | Some(Wanted::All) => false,
            Some(Wanted::None) => true,
            Some(Wanted::Some) => {
                let key = core::str::from_utf8(k).unwrap_or("");
                !self.extras[t - 1].wants(e, key, self.form, langs)
            }
        }
    }

    /// Each table's languages against `langs`: None for this pack's own names.
    fn classes(&self, langs: &Languages) -> Vec<Option<Wanted>> {
        core::iter::once(None)
            .chain(self.extras.iter().map(|x| Some(wanted(x.tags(), langs))))
            .collect()
    }

    /// The pack.
    pub fn pack(&self) -> &'a Pack<C> {
        self.pack
    }

    /// The key form the index was written with.
    pub fn form(&self) -> KeyForm {
        self.form
    }

    /// The layers a candidate's `layer` indexes: the name index's, then the pack's layers it
    /// lacks that get() answers ([`UNINDEXED_KINDS`]).
    pub fn layers(&self) -> &[String] {
        &self.layers
    }

    /// The name index's layers (none without one).
    fn indexed(&self) -> &[String] {
        self.names.as_ref().map_or(&[], NameIndex::layers)
    }

    /// Layer `layer` ([`layers`](Self::layers)).
    pub fn layer(&self, layer: u16) -> Result<Layer<'a>, Error> {
        self.pack.layer(&self.layers[layer as usize])
    }

    /// Whether layer `layer` holds polygons.
    pub fn is_polygon(&self, layer: u16) -> bool {
        self.polygon[layer as usize]
    }

    // -- lookups ---------------------------------------------------------------------------------

    /// Entries whose name key equals the text's, highest rank first; attached names in a
    /// language outside the query's are foreign ([`exact_in`](Self::exact_in) with `local`).
    pub fn exact(&self, text: &str) -> Result<Vec<Cand>, Error> {
        self.exact_in(text, &Languages::default())
    }

    /// [`exact`](Self::exact) for a query wanting `langs`.
    pub fn exact_in(&self, text: &str, langs: &Languages) -> Result<Vec<Cand>, Error> {
        let Some(own) = &self.names else {
            return Ok(Vec::new());
        };
        let key = self.form.city_key(text);
        let mut found: Vec<(i64, bool)> = Vec::new();
        let classes = self.classes(langs);
        let tables =
            core::iter::once((own.names(), 0)).chain(self.extras.iter().map(|x| (x.names.names(), x.base)));
        for (t, (table, base)) in tables.enumerate() {
            if let Some(k) = table.find(&key) {
                for e in table.entries(k) {
                    let foreign = self.foreign_in(t, classes[t], key.as_bytes(), e, langs);
                    found.push((base + e as i64, foreign));
                }
            }
        }
        let mut out = Vec::with_capacity(found.len());
        for (e, foreign) in found {
            if let Some(c) = self.cand(e, 1.0, None, foreign)? {
                out.push(c);
            }
        }
        Ok(out)
    }

    /// Up to `limit` features with a name key starting with the text's, highest rank first, one
    /// per feature; match_score = the share of the key typed (bytes). Attached names in a
    /// language outside the query's are foreign ([`prefix_in`](Self::prefix_in) with `local`).
    pub fn prefix(&self, text: &str, limit: usize) -> Result<Vec<Cand>, Error> {
        self.prefix_in(text, limit, &Languages::default())
    }

    /// [`prefix`](Self::prefix) for a query wanting `langs`: foreign entries are pooled after
    /// every other ([`rank_of`](Self::rank_of)).
    pub fn prefix_in(&self, text: &str, limit: usize, langs: &Languages) -> Result<Vec<Cand>, Error> {
        let q = self.form.city_key(text);
        let Some(own) = self.names.as_ref().filter(|_| !q.is_empty() && limit > 0) else {
            return Ok(Vec::new());
        };
        let classes = self.classes(langs);
        let mut found: Vec<(i64, f64, bool)> = Vec::new();
        let tables =
            core::iter::once((own.names(), 0)).chain(self.extras.iter().map(|x| (x.names.names(), x.base)));
        for (t, (table, base)) in tables.enumerate() {
            for k in table.prefix_range(&q) {
                let key = table.key_bytes(k);
                let score = (q.len() as f64 / key.len().max(1) as f64).min(1.0);
                for e in table.entries(k) {
                    let foreign = self.foreign_in(t, classes[t], key, e, langs);
                    found.push((base + e as i64, score, foreign));
                }
            }
        }
        if found.is_empty() {
            return Ok(Vec::new());
        }
        let pool = limit * consts::PREFIX_POOL;
        if found.len() > pool {
            // the best `pool` by rank, ties to the lower entry; then back in entry order
            let mut ranked: Vec<(f32, (i64, f64, bool))> =
                found.into_iter().map(|f| (self.rank_of(f.0, f.2), f)).collect();
            ranked.sort_by(|(ra, a), (rb, b)| rb.total_cmp(ra).then(a.0.cmp(&b.0)));
            ranked.truncate(pool);
            found = ranked.into_iter().map(|(_, f)| f).collect();
            found.sort_by_key(|f| f.0);
        }
        self.best_per_feature(found, limit, false, None)
    }

    /// Up to `limit` features whose name key is near the text's (trigram overlap, then
    /// Damerau-Levenshtein), best match_score first, then rank; one per feature.
    pub fn fuzzy(&self, text: &str, limit: usize) -> Result<Vec<Cand>, Error> {
        let q = self.form.city_key(text);
        let Some(own) = &self.names else {
            return Ok(Vec::new());
        };
        let table = own.names();
        if q.is_empty() || limit == 0 || table.is_empty() {
            return Ok(Vec::new());
        }
        let near = trigram::near(
            &q,
            table,
            self.lengths(own),
            self.sizes(own)?,
            &self.postings(own)?,
        );
        let mut found = Vec::new();
        for (k, score) in near {
            found.extend(table.entries(k).map(|e| (e as i64, score, false)));
        }
        self.best_per_feature(found, limit, true, None)
    }

    /// Entries whose code equals the text's key, and rows whose id is the text; "wikidata:Q42"
    /// also finds the bare QID. Exact only, highest rank first, one per feature.
    pub fn codes(&self, text: &str) -> Result<Vec<Cand>, Error> {
        let Some(own) = &self.names else {
            return Ok(Vec::new());
        };
        let text = crate::text::strip(text);
        let mut variants = vec![text.to_string()];
        if let Some(q) = wikidata_qid(text) {
            if q != text {
                variants.push(q.to_string());
            }
        }
        let table = own.codes();
        let mut found = Vec::new();
        for v in &variants {
            if let Some(k) = table.find(&self.form.key(v)) {
                found.extend(table.entries(k).map(|e| (e as i64, 1.0, false)));
            }
        }
        for name in own.layers() {
            let layer = self.pack.layer(name)?;
            if let Some(row) = own.find_id(&layer, text)? {
                let entry = self
                    .pack
                    .container()
                    .vector::<i32>(&format!("names/entry/{name}"), None)?;
                let e = entry[row];
                if e >= 0 {
                    found.push((i64::from(e), 1.0, false));
                }
            }
        }
        let n = found.len();
        self.best_per_feature(found, n, false, Some(CODE))
    }

    /// The key an entry matched on; "" for none (a row found by its id alone, entry -1:
    /// [`unindexed`](Self::unindexed)).
    pub fn key(&self, entry: i64) -> String {
        if let Some(x) = self
            .extras
            .iter()
            .find(|x| entry >= x.base && entry < x.base + x.len())
        {
            return key_of(x.names.names(), entry - x.base);
        }
        let Some(own) = self.names.as_ref().filter(|_| entry >= 0) else {
            return String::new();
        };
        let names = own.names();
        let end = if names.is_empty() {
            0
        } else {
            names.entries(names.len() - 1).end
        };
        let table = if (entry as usize) < end || own.codes().is_empty() {
            names
        } else {
            own.codes()
        };
        key_of(table, entry)
    }

    /// The languages an entry is a name in (BCP-47 tags, ascending: `und` where no source gives
    /// one, none for a code) and its key's ISO 15924 script ("" for none); None when its index
    /// records neither (written before them) or there is no such entry (docs/pack-format.md,
    /// "Each entry's languages and script"). The sections are opened on first use.
    pub fn languages(&self, entry: i64) -> Result<Option<(Vec<String>, String)>, Error> {
        if entry < 0 {
            return Ok(None);
        }
        let own = self
            .names
            .as_ref()
            .filter(|_| entry < self.entries.row.len() as i64);
        let (names, cell, e) = if let Some(own) = own {
            (own, &self.langs, entry as usize)
        } else if let Some((x, i)) = self.extra_of(entry) {
            (&x.names, &x.langs, i)
        } else {
            return Ok(None);
        };
        if cell.get().is_none() {
            let _ = cell.set(names.langs()?);
        }
        Ok(cell.get().and_then(Option::as_ref).map(|l| {
            let tags = l.languages(e).into_iter().map(String::from).collect();
            (tags, l.script(e).to_string())
        }))
    }

    /// The feature whose id is `ident` that no entry finds ([`codes`](Self::codes) finds a row
    /// only through its entries): a row the index leaves out on purpose (a postcode's second
    /// point, an India-view piece), or one of a layer it doesn't cover that get() answers
    /// ([`UNINDEXED_KINDS`]). It has its layer's kind, rank 0 (nothing ranks it) and entry -1,
    /// matched as a code. A row with no name is no place (Natural Earth's unassigned admin-1
    /// slivers, which no lookup answers either), and is not found.
    pub fn unindexed(&self, ident: &str) -> Result<Option<Cand>, Error> {
        let ident = crate::text::strip(ident);
        for (i, name) in self.layers.iter().enumerate() {
            let layer = self.pack.layer(name)?;
            let row = match self.names.as_ref().filter(|_| i < self.indexed().len()) {
                Some(own) => {
                    let Some(row) = own.find_id(&layer, ident)? else {
                        continue;
                    };
                    let entry = self
                        .pack
                        .container()
                        .vector::<i32>(&format!("names/entry/{name}"), None)?;
                    if entry[row] >= 0 {
                        continue; // codes() finds it
                    }
                    row
                }
                None => match self.cache.fid_rows(&layer)?.get(&fid_of(ident)) {
                    Some(&row) if layer.id(row as usize)? == ident => row as usize,
                    _ => continue,
                },
            };
            let layer_no = i as u16;
            let named = layer.meta().field("name").is_some() && !layer.string("name", row)?.is_empty();
            let Some(kind) = self.layer_kind(layer_no)?.filter(|_| named) else {
                continue;
            };
            let (lat, lon, radius_km) = self.locate(layer_no, row)?;
            return Ok(Some(Cand {
                pack: self.pos,
                entry: -1,
                layer: layer_no,
                row: row as i64,
                kind,
                rank: 0.0,
                name_kind: CODE,
                match_score: 1.0,
                lat,
                lon,
                radius_km,
                fuzzy: false,
                prefix: false,
                group: -1,
                factor: 1.0,
                translated: false,
                foreign: false,
            }));
        }
        Ok(None)
    }

    /// The kind of layer `layer`'s rows that no entry gives one: [`UNINDEXED_KINDS`]'s, else that
    /// of the layer's first row with an entry (a layer of mixed kinds, such as notable places,
    /// gives every such row that one); None for a layer neither gives one.
    fn layer_kind(&self, layer: u16) -> Result<Option<u8>, Error> {
        let name = &self.layers[layer as usize];
        if let Some((_, kind)) = UNINDEXED_KINDS.iter().find(|(l, _)| l == name) {
            return Ok(Some(*kind));
        }
        if usize::from(layer) >= self.indexed().len() {
            return Ok(None);
        }
        let entry = self
            .pack
            .container()
            .vector::<i32>(&format!("names/entry/{name}"), None)?;
        match entry.iter().find(|&&e| e >= 0) {
            Some(&e) => Ok(self.fields(i64::from(e))?.map(|f| f.2)),
            None => Ok(None),
        }
    }

    // -- internals -------------------------------------------------------------------------------

    /// One candidate per feature, by rank (`by_score`: by score, then rank), then entry; at most
    /// `limit`. `found`: (entry, match score, foreign).
    fn best_per_feature(
        &self,
        found: Vec<(i64, f64, bool)>,
        limit: usize,
        by_score: bool,
        name_kind: Option<u8>,
    ) -> Result<Vec<Cand>, Error> {
        // each entry's rank read once (an entry attached by row is read from its frames)
        let mut found: Vec<(f32, (i64, f64, bool))> =
            found.into_iter().map(|f| (self.rank_of(f.0, f.2), f)).collect();
        found.sort_by(|(ra, a), (rb, b)| {
            let by_rank = rb.total_cmp(ra);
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
        for (_, (e, score, foreign)) in found {
            if out.len() >= limit {
                break;
            }
            let Some((layer, row, ..)) = self.fields(e)? else {
                continue;
            };
            if seen.insert((layer, row)) {
                if let Some(c) = self.cand(e, score, name_kind, foreign)? {
                    out.push(c);
                }
            }
        }
        Ok(out)
    }

    fn cand(
        &self,
        entry: i64,
        score: f64,
        name_kind: Option<u8>,
        foreign: bool,
    ) -> Result<Option<Cand>, Error> {
        let Some((layer, row, kind, rank, own_name_kind)) = self.fields(entry)? else {
            return Ok(None);
        };
        let row = i64::from(row);
        let (lat, lon, radius_km) = self.locate(layer, row as usize)?;
        Ok(Some(Cand {
            pack: self.pos,
            entry,
            layer,
            row,
            kind,
            rank,
            name_kind: name_kind.unwrap_or(own_name_kind),
            match_score: score as f32,
            lat,
            lon,
            radius_km,
            fuzzy: false,
            prefix: false,
            group: -1,
            factor: 1.0,
            translated: entry >= self.entries.row.len() as i64,
            foreign,
        }))
    }

    /// (lat, lon, radius_km) of a feature: for polygons the stored inside point and radius (one
    /// found from the outline in a layer no name index covers: [`inside_point`]), for points the
    /// point and its radius column, population disc or default.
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
            Located::Outline(polygons) => inside_point(polygons, row)?,
            Located::Point { lat, lon, radius } => (
                f64::from(lat[row]) / 1e7,
                f64::from(lon[row]) / 1e7,
                point_radius(radius, row) as f32,
            ),
        })
    }

    fn open_located(&self, layer: u16) -> Result<Located<'a>, Error> {
        let name = &self.layers[layer as usize];
        let c = self.pack.container();
        if self.polygon[layer as usize] {
            if usize::from(layer) >= self.indexed().len() {
                return Ok(Located::Outline(Box::new(self.pack.polygon_layer(name)?)));
            }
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

    fn lengths(&self, own: &NameIndex<'_>) -> &'a [u32] {
        self.cache
            .lengths
            .get_or_init(|| trigram::char_lengths(own.names()))
    }

    fn sizes(&self, own: &NameIndex<'_>) -> Result<&'a [u32], Error> {
        if let Some(s) = self.cache.sizes.get() {
            return Ok(s);
        }
        let mut sizes = self.lengths(own).to_vec();
        if self.pack.container().array("names/trigram_repeats")?.is_some() {
            let (_, repeats) = self.pack.container().typed::<i32>("names/trigram_repeats")?;
            for pair in repeats.chunks_exact(2) {
                if let Some(s) = sizes.get_mut(pair[0] as usize) {
                    *s = pair[1] as u32;
                }
            }
        } else {
            sizes = self.built(own).sizes.clone();
        }
        Ok(self.cache.sizes.get_or_init(|| sizes))
    }

    fn built(&self, own: &NameIndex<'_>) -> &'a trigram::Built {
        self.cache
            .built
            .get_or_init(|| trigram::Built::new(own.names(), self.lengths(own)))
    }

    fn postings(&self, own: &NameIndex<'_>) -> Result<Postings<'a>, Error> {
        let c = self.pack.container();
        if c.array("names/trigram_codes")?.is_none() {
            return Ok(Postings::Built(self.built(own)));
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

/// The key of `table` whose entries hold `entry`: the last key starting at or before it.
fn key_of(table: &placewise_pack::KeyTable<'_>, entry: i64) -> String {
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

/// Entry `i` of a names pack joined on fid, None when no row has its fid.
fn joined_fields(r: &Resolved, i: usize) -> Option<EntryFields> {
    (r.row[i] >= 0).then(|| (r.layer[i], r.row[i], r.kind[i], r.rank[i], r.name_kind[i]))
}

/// A name index's `kinds` (names.json) as PLACE_KINDS indexes, None for one search doesn't know.
fn kinds_of(names: &NameIndex<'_>) -> Vec<Option<u8>> {
    names
        .meta()
        .get("kinds")
        .and_then(serde_json::Value::as_array)
        .map(|a| {
            a.iter()
                .map(|k| {
                    let k = k.as_str().unwrap_or("");
                    PLACE_KINDS.iter().position(|p| *p == k).map(|p| p as u8)
                })
                .collect()
        })
        .unwrap_or_default()
}

/// A layer's stable feature id -> row: its `fid` section (schema 3), else each row's id hashed
/// as the writer hashes it (docs/pack-format.md, "Stable feature ids").
fn fid_rows(layer: &Layer<'_>) -> Result<HashMap<u64, i32>, Error> {
    let name = format!("{}/fid", layer.name());
    let fids: Vec<u64> = match layer_fids(layer, &name)? {
        Some(f) => f,
        None => layer.ids()?.iter().map(|id| fid_of(id)).collect(),
    };
    Ok(fids.into_iter().enumerate().map(|(r, f)| (f, r as i32)).collect())
}

fn layer_fids(layer: &Layer<'_>, name: &str) -> Result<Option<Vec<u64>>, Error> {
    let c = layer.container();
    if c.array(name)?.is_none() {
        return Ok(None);
    }
    Ok(Some(
        c.vector::<u64>(name, Some(layer.count() as u64))?.into_owned(),
    ))
}

/// The first 8 bytes, big-endian, of the SHA-256 of `id`'s UTF-8.
pub fn fid_of(id: &str) -> u64 {
    use sha2::{Digest, Sha256};
    let d = Sha256::digest(id.as_bytes());
    u64::from_be_bytes(d[..8].try_into().expect("8 bytes"))
}

/// Where the lines across a feature's largest ring cross its latitude span, most central first
/// (`placewise.packs._names.inside`).
const INSIDE_FRACTIONS: [f64; 7] = [0.5, 0.37, 0.63, 0.23, 0.77, 0.1, 0.9];

/// (lat, lon, radius_km) of feature `row` of a polygon layer no name index covers, as the index
/// writer finds a point inside one without a label point (`placewise.packs._names.inside`): the
/// middle of the widest stretch, inside by even-odd over all its rings, of a few lines across its
/// largest ring's latitude span, checked inside on the 1e-7 grid (else its first vertex); the
/// radius reaches its farthest vertex.
fn inside_point(polygons: &PolygonLayer<'_>, row: usize) -> Result<(f64, f64, f32), Error> {
    let rings: Vec<Vec<(f64, f64)>> = polygons
        .rings_of(row)
        .unwrap_or_default()
        .into_iter()
        .filter(|ring| !ring.is_empty())
        .collect();
    if rings.is_empty() {
        let layer = polygons.layer();
        return Err(Error::Format(format!(
            "{}: feature {row} has no outline",
            layer.name()
        )));
    }
    let area = |ring: &[(f64, f64)]| {
        edges(ring)
            .map(|((ya, xa), (yb, xb))| xa * yb - xb * ya)
            .sum::<f64>()
            .abs()
    };
    let largest = rings
        .iter()
        .max_by(|a, b| area(a).total_cmp(&area(b)))
        .expect("a feature with a ring");
    let lo = largest.iter().map(|p| p.0).fold(f64::INFINITY, f64::min);
    let hi = largest.iter().map(|p| p.0).fold(f64::NEG_INFINITY, f64::max);
    let e7 = |v: f64| (v * 1e7).round() / 1e7;
    // (width, lat, lon) of every stretch between a pair of crossings, widest first
    let mut stretches = Vec::new();
    for f in INSIDE_FRACTIONS {
        let y = lo + f * (hi - lo);
        let mut xs: Vec<f64> = rings
            .iter()
            .flat_map(|r| edges(r))
            .filter(|((ya, _), (yb, _))| (*ya <= y) != (*yb <= y))
            .map(|((ya, xa), (yb, xb))| xa + (y - ya) * (xb - xa) / (yb - ya))
            .collect();
        xs.sort_by(f64::total_cmp);
        for pair in xs.chunks_exact(2) {
            stretches.push((pair[1] - pair[0], e7(y), e7(f64::midpoint(pair[0], pair[1]))));
        }
    }
    stretches.sort_by(|a, b| b.0.total_cmp(&a.0));
    let mut point = largest[0];
    for (_, lat, lon) in stretches {
        if polygons.contains(&[lat], &[lon], &[row as i64])?[0] {
            point = (lat, lon);
            break;
        }
    }
    let radius = rings
        .iter()
        .flatten()
        .map(|&(lat, lon)| haversine_km(point.0, point.1, lat, lon))
        .fold(0.0, f64::max);
    Ok((point.0, point.1, radius as f32))
}

/// A ring's edges, its last vertex to its first included.
fn edges(ring: &[(f64, f64)]) -> impl Iterator<Item = ((f64, f64), (f64, f64))> + '_ {
    let n = ring.len();
    (0..n).map(move |i| (ring[i], ring[(i + 1) % n]))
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
