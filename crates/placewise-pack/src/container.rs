//! What a pack's layers read from, whatever the schema: [`Container`].
//!
//! The layers ask for JSON documents, arrays and blobs by **logical name**, the schema-2 path
//! without its suffix: `pack.json`, `countries/layer.json`, `countries/grid/meta.json` (JSON);
//! `countries/geom/lat`, `countries/col/name` (arrays); `countries/strings`, `names/name_keys`
//! (blobs). A schema-1/2 pack directory ([`crate::DirContainer`]) maps them onto its files
//! (`.npy`, `.bin`, the JSON files). Schema 3 (docs/pack-format.md) maps the same names onto
//! the sections of one file and its merged manifest, behind this same trait, so the layer code
//! reads both.

use std::borrow::Cow;

use crate::array::{ArrayInfo, Element, cast};
use crate::error::Error;
use crate::layer::StringTable;

/// An array's dtype and shape, and its data bytes (little-endian).
pub type RawArray<'a> = (ArrayInfo, Cow<'a, [u8]>);

/// Some elements of an array, as the decoded frames that hold them (schema 3's framed sections,
/// docs/pack-format.md, "Codecs"): element i is element `i % per` of frame `i / per`, and
/// `frames[0]` is frame `first`. The frames are shared with the reader's frame cache.
#[derive(Clone, Debug, Default)]
pub struct Frames {
    pub per: usize,
    pub first: usize,
    pub frames: Vec<std::sync::Arc<[u8]>>,
}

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

    /// Whether reading array `name` whole would decode it (a compressed schema-3 section not
    /// decoded yet): a caller that needs only parts of it reads them with
    /// [`Container::array_frames`], so memory holds only the frames in use. False for arrays read
    /// in place (a directory's files, raw sections) and for those already decoded.
    fn framed(&self, name: &str) -> Result<bool, Error> {
        let _ = name;
        Ok(false)
    }

    /// Elements `start..end` of one-dimensional array `name` as the frames holding them, read
    /// through the reader's bounded frame cache; None when the container has no frames to give
    /// ([`Container::framed`] is false), when the caller reads the array whole instead.
    fn array_frames(&self, name: &str, start: u64, end: u64) -> Result<Option<Frames>, Error> {
        let _ = (name, start, end);
        Ok(None)
    }

    /// Section or blob `name`, whole, held by a shared owner rather than borrowed: a raw section
    /// of a memory-mapped pack (the map's pages, shared across processes), or a compressed one
    /// decoded once and kept by the reader (no second copy). None when the container can't hand
    /// one out (a directory, a range reader, a pack without it): read it with
    /// [`Container::blob`] or [`Container::strings`] then.
    fn shared(&self, name: &str) -> Result<Option<crate::source::Shared>, Error> {
        let _ = name;
        Ok(None)
    }

    /// Section `name` read a frame at a time, each frame decoded on first use and kept: a
    /// compressed schema-3 section of a pack held in place (memory-mapped or in memory), for a
    /// caller that reads a few elements of a big section (a names table's strings). None when the
    /// container has none to give (a raw section, a directory, a range reader, a section decoded
    /// whole already): read it with [`Container::shared`] or [`Container::blob`] then.
    fn lazy(&self, name: &str) -> Result<Option<crate::pw::Lazy>, Error> {
        let _ = name;
        Ok(None)
    }

    /// The first read that failed inside a [`Container::lazy`] section since the last call (its
    /// readers can't return an error: they read nothing instead).
    fn take_read_error(&self) -> Option<Error> {
        None
    }

    /// Whether array `name` is read in place, its bytes borrowed from the source without decoding,
    /// fetching or copying them (a raw section of a memory-mapped or in-memory pack): a reader
    /// may then use a large prebuilt section a little at a time. False when the pack has no such
    /// array.
    fn in_place(&self, name: &str) -> Result<bool, Error> {
        let _ = name;
        Ok(false)
    }

    /// An array's dtype and shape without reading it, None when the pack has none of that name.
    fn array_info(&self, name: &str) -> Result<Option<ArrayInfo>, Error> {
        Ok(self.array(name)?.map(|(info, _)| info))
    }

    /// The SHA-256 of section `name`'s raw bytes as the pack's directory records it, read without
    /// reading the section: the same in a pack's published and inflated forms (docs/pack-format.md,
    /// "Installed form"). None for a pack with no directory of hashes (schemas 1 and 2) or no
    /// section of that name.
    fn section_sha256(&self, name: &str) -> Option<[u8; 32]> {
        let _ = name;
        None
    }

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
