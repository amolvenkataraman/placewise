//! What a pack's layers read from, whatever the schema: [`Container`].
//!
//! The layers ask for JSON documents, arrays and blobs by **logical name**, the schema-2 path
//! without its suffix: `pack.json`, `countries/layer.json`, `countries/grid/meta.json` (JSON);
//! `countries/geom/lat`, `countries/col/name` (arrays); `countries/strings`, `names/name_keys`
//! (blobs). A schema-1/2 pack directory ([`crate::DirContainer`]) maps them onto its files
//! (`.npy`, `.bin`, the JSON files). Schema 3 (docs/pack-format-v3.md) maps the same names onto
//! the sections of one file and its merged manifest, behind this same trait, so the layer code
//! reads both.

use std::borrow::Cow;

use crate::array::{ArrayInfo, Element, cast};
use crate::error::Error;
use crate::layer::StringTable;

/// An array's dtype and shape, and its data bytes (little-endian).
pub type RawArray<'a> = (ArrayInfo, Cow<'a, [u8]>);

/// The documents, arrays and blobs of one pack.
pub trait Container {
    /// The pack's schema (`pack.json` `schema`).
    fn schema(&self) -> u32;

    /// A JSON document by logical name, None when the pack has none of that name.
    fn json(&self, name: &str) -> Result<Option<serde_json::Value>, Error>;

    /// An array by logical name: its dtype and shape, and its data bytes (little-endian).
    fn array(&self, name: &str) -> Result<Option<RawArray<'_>>, Error>;

    /// A blob (UTF-8 text, opaque bytes) by logical name.
    fn blob(&self, name: &str) -> Result<Option<Cow<'_, [u8]>>, Error>;

    /// Re-check every byte against the checksums the pack records; the error names the first
    /// part that fails.
    fn verify(&self) -> Result<(), Error>;

    /// A layer's string table, None when it has none. Schemas 1 and 2: `<layer>/strings.bin`
    /// and `<layer>/strings.idx.npy`.
    fn strings(&self, layer: &str) -> Result<Option<StringTable<'_>>, Error> {
        let Some(blob) = self.blob(&format!("{layer}/strings"))? else {
            return Ok(None);
        };
        let idx = self.vector::<i64>(&format!("{layer}/strings.idx"), None)?;
        Ok(Some(StringTable::new(blob, idx)))
    }
}

/// Typed access to a container's arrays.
pub trait ContainerExt: Container {
    /// The array `name` as `[T]`, with its shape; an error when it is missing or of another dtype.
    fn typed<T: Element>(&self, name: &str) -> Result<(Vec<u64>, Cow<'_, [T]>), Error> {
        let (info, bytes) = self
            .array(name)?
            .ok_or_else(|| Error::Format(format!("{name}: missing")))?;
        if info.dtype != T::DTYPE {
            return Err(Error::Format(format!(
                "{name}: dtype {:?}, expected {:?}",
                info.dtype,
                T::DTYPE
            )));
        }
        Ok((info.shape, cast::<T>(bytes)))
    }

    /// A one-dimensional array of `len` elements (`len` None: any length).
    fn vector<T: Element>(&self, name: &str, len: Option<u64>) -> Result<Cow<'_, [T]>, Error> {
        let (shape, values) = self.typed::<T>(name)?;
        if shape.len() != 1 || len.is_some_and(|n| shape[0] != n) {
            return Err(Error::Format(format!(
                "{name}: shape {shape:?}, expected ({},)",
                len.map_or("n".to_string(), |n| n.to_string())
            )));
        }
        Ok(values)
    }
}

impl<C: Container + ?Sized> ContainerExt for C {}
