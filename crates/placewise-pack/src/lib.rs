//! placewise packs: the pack format (`docs/pack-format.md`), read through a [`ByteSource`].
//!
//! The crate never touches the filesystem, the network or threads itself: whoever opens a pack
//! hands it the bytes (a memory map, a `&'static [u8]` compiled into an app, a buffer filled by
//! ranged HTTP reads), so the same reader runs on desktops, phones and in the browser
//! (`docs/code-structure.md`, "Rust crates").
//!
//! Layers read from a [`Container`] by logical name. Schemas 1 and 2 are directories of files,
//! [`DirContainer`] over [`PackFiles`]; schema 3 (one range-readable file) is [`pw::Pw`] over one
//! [`ByteSource`], read by the same layer code.
//!
//! ```
//! # use placewise_pack::{DirContainer, MemFiles, Pack};
//! # fn open(files: MemFiles) -> Result<(), placewise_pack::Error> {
//! let pack = Pack::open(DirContainer::open(files)?)?;
//! let countries = pack.polygon_layer("countries")?;
//! let rows = countries.query(&[48.85], &[2.35], true); // the first feature containing each point
//! # Ok(()) }
//! ```

#![forbid(unsafe_code)]

mod array;
mod container;
mod dir;
mod edges;
mod error;
pub mod geometry;
mod ids;
mod layer;
mod manifest;
mod names;
mod nametables;
mod npy;
mod ordered;
mod pack;
mod points;
mod polygon;
pub mod prebuilt;
pub mod probe;
pub mod pw;
pub mod retired;
mod source;
pub mod sphere;
#[cfg(test)]
mod tests;

pub use array::{ArrayInfo, Dtype, Element};
pub use container::{Container, ContainerExt, Frames, RawArray};
pub use dir::{DIR_SCHEMAS, DirContainer, MemFiles, PackFiles, safe_path};
pub use error::Error;
pub use ids::{Template, fid};
pub use layer::{Layer, StringTable};
pub use manifest::{FieldMeta, FieldType, GridMeta, IdTemplateSpec, Kind, LayerMeta, PackManifest};
pub use names::{Entry, EntryLangs, KeyTable, NameIndex};
pub use nametables::{NAME_KINDS, NameEntry, NamesMeta, NamesTable, fid_of};
pub use ordered::Ordered;
pub use pack::{Coords, Pack};
pub use points::{Found, PointIndex};
pub use polygon::{NearestBoundaries, PolygonLayer};
pub use retired::{Redirect, Retired};
pub use source::{ByteSource, OutOfRange, RangeFetch, RangeSource, ReadError, Shared};
