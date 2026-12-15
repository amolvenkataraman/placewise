//! placewise packs: the pack format (`docs/pack-format.md`), read through a [`ByteSource`].
//!
//! The crate never touches the filesystem, the network or threads itself: whoever opens a pack
//! hands it the bytes (a memory map, a `&'static [u8]` compiled into an app, a buffer filled by
//! ranged HTTP reads), so the same reader runs on desktops, phones and in the browser
//! (`docs/code-structure.md`, "Rust crates").

#![forbid(unsafe_code)]

mod source;

pub use source::{ByteSource, OutOfRange};
