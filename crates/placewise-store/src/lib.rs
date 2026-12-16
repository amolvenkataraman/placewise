//! placewise pack store: verifying, installing and locating packs (#8).
//!
//! It has no network code: the application supplies a [`Fetcher`], which turns a URL into a byte
//! stream with whatever HTTP stack, background transfer service or metered-data rules it has. The
//! store does everything else (docs/pack-format.md, "Distribution"):
//!
//! - [`Index`]: parse and validate `index.json`, with what each pack covers ([`Coverage`]) and the
//!   ordered list of places to fetch it from ([`Index::candidates`]: the mirrors the caller adds,
//!   then the index's URL, then its `mirrors`; #18);
//! - [`resolve`]: which packs serve a set of countries and kinds, and the packs they require;
//! - [`PackDigest`], [`Pins`]: the digest each pack's published file has, from the index or an
//!   installed pack ([`Store::published_sha256`]), and checks against `SHA256SUMS` or
//!   `build-manifest.json` pinned at build time (#15);
//! - [`Store`]: a data directory. Installing streams a pack from the first candidate that sends
//!   the bytes the index names (size and SHA-256), unpacks it safely (no absolute paths, `..` or
//!   links), checks every file against its `pack.json` and renames the directory into place, so a
//!   pack is either fully installed and verified or not there at all. Pruning, removal and
//!   verification; every change happens under the data directory's [`DirLock`].
//!
//! Schema-3 packs (one `.pw` file each) are installed as files, checked by placewise-pack's
//! reader, and kept compressed or inflated as the [`StoragePolicy`] says; that reader is the one
//! placewise crate it depends on.
//!
//! ```no_run
//! use placewise_store::{Fetcher, FetchError, Index, InstallOptions, Store};
//! use std::io::Read;
//!
//! struct MyHttp;
//! impl Fetcher for MyHttp {
//!     fn fetch(&self, url: &str, _size: u64, _sha256: &str) -> Result<Box<dyn Read + '_>, FetchError> {
//!         Err(FetchError::new(format!("no network in this example: {url}")))
//!     }
//! }
//!
//! # fn main() -> Result<(), placewise_store::Error> {
//! let index = Index::parse(br#"{"schema": 1, "packs": {}}"#, "https://example.org/index.json")?;
//! let store = Store::new("/data/placewise");
//! store.install(&index, "world", None, &MyHttp, &mut InstallOptions::default())?;
//! # Ok(())
//! # }
//! ```

#![forbid(unsafe_code)]

mod archive;
pub mod consts;
mod countries;
mod coverage;
mod digest;
mod error;
mod fetch;
mod fsx;
mod index;
mod lock;
mod names;
mod pwfile;
pub mod resolve;
mod store;
mod url;
mod verify;

pub use archive::safe_parts;
pub use coverage::Coverage;
pub use digest::{PackDigest, Pins};
pub use error::Error;
pub use fetch::{FetchError, Fetcher, FileFetcher};
pub use fsx::write_atomic;
pub use index::{Entry, Index};
pub use lock::{DirLock, LockOptions};
pub use names::{check_name, check_version, parse_pack_dir, version_key};
pub use pwfile::{Form, StoragePolicy};
pub use store::{InstallOptions, Layout, Store};
pub use url::{file_path, location as mirror_url, resolve as resolve_url};
pub use verify::check_pack_dir;

#[cfg(test)]
mod tests;
