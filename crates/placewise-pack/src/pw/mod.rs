//! Pack schema 3 (docs/pack-format.md, "Schema 3"): one range-readable file per pack.
//!
//! [`Pw`] reads one over any [`crate::ByteSource`] (a memory map, a buffer, a `&'static [u8]`,
//! HTTP Range through [`crate::RangeSource`]) and is a [`crate::Container`], so every layer,
//! the engine and search read it exactly as they read a schema-2 directory. [`lookup`] answers a
//! lookup with range reads only, fetching a few frames instead of whole sections.
//!
//! The writer is `placewise-packwrite` (it links C zstd, so it stays off the wasm path).

pub mod codec;
pub mod format;
pub mod lookup;
mod reader;

pub use reader::{
    DEFAULT_FRAME_CACHE, DEFAULT_HEAD_GUESS, DEFAULT_PREFETCH_LIMIT, INFLATED_FROM, INSTALLED_FRAME_CACHE,
    Options, Pw, ReadStats,
};
