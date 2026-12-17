//! A layer's properties: typed columns, the string table, and ids, stored or derived.

use std::borrow::Cow;
use std::sync::OnceLock;

use crate::array::Element;
use crate::container::{Container, ContainerExt};
use crate::error::Error;
use crate::ids::{Template, occurrences};
use crate::manifest::{FieldType, GridMeta, LayerMeta};

/// What a pack keeps per layer across queries (built on first use, shared by every view).
#[derive(Default)]
pub(crate) struct LayerCache {
    pub(crate) grid: OnceLock<GridMeta>,
    pub(crate) bands: OnceLock<Box<[OnceLock<crate::geometry::Bands>]>>,
    /// a polygon layer read by range: each tested feature's vertices (and bands), decoded once
    pub(crate) shapes: OnceLock<Box<[OnceLock<crate::polygon::Shape>]>>,
    pub(crate) occurrences: OnceLock<Vec<u32>>,
    /// a polygon layer's geometry and grid, checked
    pub(crate) checked: OnceLock<Result<(), String>>,
    /// a polygon layer's borders, for distances
    pub(crate) edges: OnceLock<crate::edges::EdgeTree>,
    /// the first read that failed during a query (a range source's fetch), until taken
    pub(crate) error: std::sync::Mutex<Option<Error>>,
    /// how the layer's prebuilt index (docs/pack-format.md, "Prebuilt indexes") is read, once
    /// checked
    pub(crate) stored: OnceLock<Stored>,
    /// a point layer's prebuilt k-d tree, copied: its pack hands out copies, not its bytes
    pub(crate) kd: OnceLock<crate::points::PointIndex<'static>>,
    /// whether a polygon layer's per-feature prebuilt indexes (border trees, bands) are read
    /// from the pack, decided once
    pub(crate) per_feature: OnceLock<(bool, bool)>,
    /// each feature's stored bands, checked on first use: 0 not yet, 1 good, 2 not (built)
    pub(crate) band_checks: OnceLock<Box<[std::sync::atomic::AtomicU8]>>,
}

/// An array with its shape.
pub(crate) type Shaped<'a, T> = (Vec<u64>, Cow<'a, [T]>);

/// How a layer's prebuilt index is read.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) enum Stored {
    /// none: the pack has none, or not a valid one, so it is built as before
    Absent,
    /// in place, from the pack's bytes (checked once)
    InPlace,
    /// copied once into the layer's cache
    Copied,
}

impl LayerCache {
    /// Keep a read error a query could not return (the first, until taken).
    pub(crate) fn note_error(&self, e: Error) {
        let mut slot = self.error.lock().unwrap_or_else(|p| p.into_inner());
        if slot.is_none() {
            *slot = Some(e);
        }
    }

    pub(crate) fn take_error(&self) -> Option<Error> {
        self.error.lock().unwrap_or_else(|p| p.into_inner()).take()
    }
}

/// A layer's string table (docs/pack-format.md, "Columns"): string k is
/// `blob[idx[k]..idx[k + 1]]`, string 0 the empty string. Schema 3 keeps every string followed by
/// a NUL byte, so there string k ends one byte before `idx[k + 1]`.
pub struct StringTable<'a> {
    blob: Cow<'a, [u8]>,
    idx: Cow<'a, [i64]>,
    terminated: bool,
}

impl<'a> StringTable<'a> {
    /// Schema 1 and 2's table: `strings.bin` and `strings.idx.npy`.
    pub fn new(blob: Cow<'a, [u8]>, idx: Cow<'a, [i64]>) -> Self {
        Self {
            blob,
            idx,
            terminated: false,
        }
    }

    /// Schema 3's: NUL-terminated strings, `starts` where each begins, then the blob's end.
    pub fn terminated(blob: Cow<'a, [u8]>, starts: Cow<'a, [i64]>) -> Self {
        Self {
            blob,
            idx: starts,
            terminated: true,
        }
    }
}

impl StringTable<'_> {
    /// Number of distinct strings.
    pub fn len(&self) -> usize {
        self.idx.len().saturating_sub(1)
    }

    /// Whether it holds no string (not even the empty one).
    pub fn is_empty(&self) -> bool {
        self.len() == 0
    }

    /// Where string `k` lies in the blob (bytes `start..end`), None outside the table.
    pub fn bounds(&self, k: usize) -> Option<(usize, usize)> {
        let (a, b) = (*self.idx.get(k)?, *self.idx.get(k + 1)?);
        let b = if self.terminated { b - 1 } else { b };
        let (a, b) = (usize::try_from(a).ok()?, usize::try_from(b).ok()?);
        (a <= b && b <= self.blob.len()).then_some((a, b))
    }

    /// String `k`.
    pub fn get(&self, k: usize) -> Result<&str, Error> {
        let bad = || Error::Format(format!("string {k} is outside the string table"));
        let (a, b) = (
            *self.idx.get(k).ok_or_else(bad)?,
            *self.idx.get(k + 1).ok_or_else(bad)?,
        );
        let b = if self.terminated { b - 1 } else { b };
        let bytes = usize::try_from(a)
            .ok()
            .zip(usize::try_from(b).ok())
            .and_then(|(a, b)| self.blob.get(a..b))
            .ok_or_else(bad)?;
        core::str::from_utf8(bytes).map_err(|_| Error::Format(format!("string {k} is not UTF-8")))
    }
}

/// A view of one layer of an open pack.
#[derive(Clone, Copy)]
pub struct Layer<'a> {
    pub(crate) c: &'a dyn Container,
    pub(crate) meta: &'a LayerMeta,
    pub(crate) cache: &'a LayerCache,
}

impl<'a> Layer<'a> {
    /// The layer's `layer.json`.
    pub fn meta(&self) -> &'a LayerMeta {
        self.meta
    }

    /// The container it reads from.
    pub fn container(&self) -> &'a dyn Container {
        self.c
    }

    /// Its name.
    pub fn name(&self) -> &'a str {
        &self.meta.name
    }

    /// Number of features.
    pub fn count(&self) -> usize {
        self.meta.count as usize
    }

    pub(crate) fn path(&self, rel: &str) -> String {
        format!("{}/{rel}", self.meta.name)
    }

    /// A prebuilt index section of the layer (`<layer>/<rel>`) as `[T]` with its shape, None when
    /// the pack has no such section; an error when it has another dtype.
    pub(crate) fn stored<T: Element>(&self, rel: &str) -> Result<Option<Shaped<'a, T>>, Error> {
        let name = self.path(rel);
        if self.c.array_info(&name)?.is_none() {
            return Ok(None);
        }
        self.c.typed::<T>(&name).map(Some)
    }

    fn field_type(&self, field: &str) -> Result<&'a FieldType, Error> {
        self.meta
            .field(field)
            .map(|f| &f.ty)
            .ok_or_else(|| Error::NotFound(format!("layer {:?} has no field {field:?}", self.meta.name)))
    }

    /// A numeric field's values for every row (nulls as stored: the sentinel, NaN).
    pub fn column<T: Element>(&self, field: &str) -> Result<Cow<'a, [T]>, Error> {
        match self.field_type(field)? {
            FieldType::Number(d) if *d == T::DTYPE => {}
            other => {
                return Err(Error::Format(format!(
                    "field {field:?} of layer {:?} is {other:?}, not {:?}",
                    self.meta.name,
                    T::DTYPE
                )));
            }
        }
        self.c
            .vector::<T>(&self.path(&format!("col/{field}")), Some(self.meta.count))
    }

    /// A bool field's values, one byte per row (0 or 1).
    pub fn flags(&self, field: &str) -> Result<Cow<'a, [u8]>, Error> {
        if *self.field_type(field)? != FieldType::Number(crate::Dtype::Bool) {
            return Err(Error::Format(format!("field {field:?} is not a bool field")));
        }
        let name = self.path(&format!("col/{field}"));
        let (info, bytes) = self
            .c
            .array(&name)?
            .ok_or_else(|| Error::Format(format!("{name}: missing")))?;
        if info.dtype != crate::Dtype::Bool || info.shape != [self.meta.count] {
            return Err(Error::Format(format!("{name}: not ({},) bool", self.meta.count)));
        }
        Ok(bytes)
    }

    /// A stored string field's codes: indexes into the [`StringTable`].
    pub fn string_codes(&self, field: &str) -> Result<Cow<'a, [i32]>, Error> {
        if *self.field_type(field)? != FieldType::Str {
            return Err(Error::Format(format!("field {field:?} is not a string field")));
        }
        self.c
            .vector::<i32>(&self.path(&format!("col/{field}")), Some(self.meta.count))
    }

    /// A schema-3 string field as stored: each row's byte offset (u4, little-endian) into the
    /// layer's strings blob ([`Layer::strings_shared`]; docs/pack-format.md, "Strings"), held by
    /// a shared owner ([`Container::shared`]). None for other schemas, and when the container
    /// can't hand it out (read [`Layer::string_codes`] then).
    pub fn string_offsets(&self, field: &str) -> Result<Option<crate::source::Shared>, Error> {
        if *self.field_type(field)? != FieldType::Str {
            return Err(Error::Format(format!("field {field:?} is not a string field")));
        }
        if self.c.schema() != 3 {
            return Ok(None);
        }
        self.c.shared(&self.path(&format!("col/{field}")))
    }

    /// The layer's string blob held by a shared owner ([`Container::shared`]): the strings
    /// [`Layer::strings`] reads, without a copy (schema 3); None when the container can't.
    pub fn strings_shared(&self) -> Result<Option<crate::source::Shared>, Error> {
        if self.c.schema() != 3 {
            return Ok(None);
        }
        self.c.shared(&self.path("strings"))
    }

    pub fn strings(&self) -> Result<StringTable<'a>, Error> {
        self.c
            .strings(&self.meta.name)?
            .ok_or_else(|| Error::Format(format!("{}: missing", self.path("strings.bin"))))
    }

    /// Each row's rank where the lower row used to win (first match, ties between equal
    /// distances, the order of every-match answers): the stored `priority` section of a schema-3
    /// layer, whose rows are in spatial order; None when rows are in that order already (every
    /// schema-2 layer).
    pub fn priority(&self) -> Result<Option<Cow<'a, [u32]>>, Error> {
        let name = self.path("priority");
        if self.c.array(&name)?.is_none() {
            return Ok(None);
        }
        self.c.vector::<u32>(&name, Some(self.meta.count)).map(Some)
    }

    /// Row `row`'s value of string field `field` ("" for null), ids derived or stored.
    pub fn string(&self, field: &str, row: usize) -> Result<String, Error> {
        self.check_row(row)?;
        if field == "id" {
            if let Some(template) = self.template()? {
                return self.derived_id(&template, row);
            }
        }
        let code = self.string_codes(field)?[row];
        let k = usize::try_from(code).map_err(|_| Error::Format(format!("string code {code}")))?;
        Ok(self.strings()?.get(k)?.to_string())
    }

    /// Row `row`'s id.
    pub fn id(&self, row: usize) -> Result<String, Error> {
        self.string("id", row)
    }

    /// Every row's id, in row order.
    pub fn ids(&self) -> Result<Vec<String>, Error> {
        if let Some(ids) = self.ids_in_place()? {
            return Ok(ids);
        }
        let strings = self.strings()?;
        let Some(template) = self.template()? else {
            let codes = self.string_codes("id")?;
            return codes
                .iter()
                .map(|&k| strings.get(k as usize).map(String::from))
                .collect();
        };
        (0..self.count())
            .map(|row| self.derived_id(&template, row))
            .collect()
    }

    /// Every row's derived id, read from a schema-3 pack's strings by their stored byte offsets
    /// (no string table built: docs/pack-format.md, "Strings"); None when the ids are stored, or
    /// the container can't hand the sections out (read row by row then).
    fn ids_in_place(&self) -> Result<Option<Vec<String>>, Error> {
        let Some(template) = self.template()? else {
            return Ok(None);
        };
        if template.repeats() {
            return Ok(None);
        }
        let Some(blob) = self.strings_shared()? else {
            return Ok(None);
        };
        let mut cols = Vec::new();
        for f in template.fields() {
            match self.string_offsets(f)? {
                Some(c) if c.len() == self.count() * 4 => cols.push(c),
                _ => return Ok(None),
            }
        }
        let bytes = blob.bytes();
        let text = |offset: u32| -> Result<&str, Error> {
            let at = offset as usize;
            let bad = || Error::Format(format!("{}: offset {at} is not a string", self.path("strings")));
            if at >= bytes.len() || (at > 0 && bytes[at - 1] != 0) {
                return Err(bad());
            }
            let end = bytes[at..]
                .iter()
                .position(|&b| b == 0)
                .map_or(bytes.len(), |n| at + n);
            core::str::from_utf8(&bytes[at..end]).map_err(|_| bad())
        };
        let u4 = |s: &crate::source::Shared, i: usize| {
            let b = &s.bytes()[i * 4..i * 4 + 4];
            u32::from_le_bytes([b[0], b[1], b[2], b[3]])
        };
        let spec = self.meta.field("id").and_then(|f| f.template.as_ref());
        let (rows, ids) = if spec.is_some_and(|s| s.exceptions > 0) {
            let rows = self.c.vector::<i32>(&self.path("col/id.except_rows"), None)?;
            let Some(ids) = self.c.shared(&self.path("col/id.except_ids"))? else {
                return Ok(None);
            };
            if ids.len() != rows.len() * 4 {
                return Err(Error::Format("id exceptions differ in length".into()));
            }
            (rows, Some(ids))
        } else {
            (Cow::Borrowed(&[][..]), None)
        };
        let mut out = Vec::with_capacity(self.count());
        let mut values = Vec::with_capacity(cols.len());
        for row in 0..self.count() {
            if let (Ok(at), Some(ids)) = (rows.binary_search(&(row as i32)), &ids) {
                out.push(text(u4(ids, at))?.to_string());
                continue;
            }
            values.clear();
            for c in &cols {
                values.push(text(u4(c, row))?);
            }
            out.push(template.render(&values, 1));
        }
        Ok(Some(out))
    }

    fn check_row(&self, row: usize) -> Result<(), Error> {
        if row >= self.count() {
            return Err(Error::NotFound(format!(
                "row {row} out of range for layer {:?} with {} rows",
                self.meta.name,
                self.count()
            )));
        }
        Ok(())
    }

    fn template(&self) -> Result<Option<Template>, Error> {
        let Some(spec) = self.meta.field("id").and_then(|f| f.template.as_ref()) else {
            return Ok(None);
        };
        Template::parse(&spec.template, &spec.repeat).map(Some)
    }

    fn derived_id(&self, template: &Template, row: usize) -> Result<String, Error> {
        let strings = self.strings()?;
        let spec = self.meta.field("id").and_then(|f| f.template.as_ref());
        if spec.is_some_and(|s| s.exceptions > 0) {
            let rows = self.c.vector::<i32>(&self.path("col/id.except_rows"), None)?;
            if let Ok(at) = rows.binary_search(&(row as i32)) {
                let ids = self.c.vector::<i32>(&self.path("col/id.except_ids"), None)?;
                let code = *ids
                    .get(at)
                    .ok_or_else(|| Error::Format("id exceptions differ in length".into()))?;
                return Ok(strings.get(code as usize)?.to_string());
            }
        }
        let codes: Vec<Cow<'a, [i32]>> = template
            .fields()
            .map(|f| self.string_codes(f))
            .collect::<Result<_, _>>()?;
        let values: Vec<&str> = codes
            .iter()
            .map(|c| strings.get(c[row] as usize))
            .collect::<Result<_, _>>()?;
        let n = if template.repeats() {
            self.cache.occurrences.get_or_init(|| {
                let cols: Vec<&[i32]> = codes.iter().map(|c| &**c).collect();
                occurrences(&cols, self.count())
            })[row]
        } else {
            1
        };
        Ok(template.render(&values, n))
    }
}
