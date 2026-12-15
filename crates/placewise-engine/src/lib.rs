//! placewise reverse geocoding, point to place: the Rust port of `placewise.engine` (#6).
//!
//! Reads packs only through `placewise-pack`; maths only through `libm`, so every platform gives
//! the same answer (`docs/code-structure.md`, "Rust crates").

#![forbid(unsafe_code)]

pub use placewise_pack as pack;
