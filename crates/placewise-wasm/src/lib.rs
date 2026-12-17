//! placewise in the browser (#17): reverse lookups, search and `get` over packs supplied as bytes
//! or read in ranges through a JavaScript callback, answered as JSON.
//!
//! - [`session`]: the engine (`placewise-engine`) and search (`placewise-search`) over a set of
//!   packs, answering as JSON. Platform-neutral: no filesystem, threads or network.
//! - [`tiles`]: vector tiles (MVT) of the packs' layers and their labels, which the Sandbox's map
//!   draws (docs/sandbox-rendering.md).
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
mod parks;
pub mod resolver;
pub mod session;
pub mod tiles;

#[cfg(all(target_arch = "wasm32", target_os = "unknown"))]
mod js;

pub use parks::{fold, generic_name};
pub use session::{AnyPack, FindOptions, LookupOptions, Session};
