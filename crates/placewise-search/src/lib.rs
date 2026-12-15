//! placewise forward search, name to place: the Rust port of `placewise.search` (#7).
//!
//! Uses `placewise-pack` for the name indexes and `placewise-engine` for each result's context.

#![forbid(unsafe_code)]

pub use placewise_engine as engine;
pub use placewise_pack as pack;
