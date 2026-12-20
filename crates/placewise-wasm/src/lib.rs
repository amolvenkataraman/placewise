//! placewise in the browser (#17): reverse lookups, search and `get` over packs supplied as bytes
//! or read in ranges through a JavaScript callback, answered as JSON.
//!
//! The lookups and searches are the `placewise` crate's [`Session`]; here are:
//!
//! - [`tiles`]: vector tiles (MVT) of the packs' layers and their labels, which the Sandbox's map
//!   draws (docs/sandbox.md, "How it works").
//! - [`canon`]: the canonical corpus and its hash (#13), which the `placewise-canon` binary
//!   computes natively and under wasmtime, and the browser build under Node.
//! - [`resolver`]: the pack resolver (`placewise-store`, #21) over JSON, as npm's `resolvePacks`.
//! - `js` (wasm32-unknown-unknown only): the wasm-bindgen bindings the `placewise` npm package
//!   (`web/core`) wraps.
//!
//! The wasm path keeps the core's platform rules (`docs/code-structure.md`, "Rust crates"): no C
//! dependency (a pure-Rust zstd decoder, ruzstd, when packs need one), no threads, maths through
//! `libm`.

pub mod canon;
mod mvt;
pub mod resolver;
pub mod tiles;

#[cfg(all(target_arch = "wasm32", target_os = "unknown"))]
mod js;

pub use placewise::{AnyPack, FindOptions, LookupOptions, Session};
