//! placewise pack store: verifying, installing and locating packs (#8).
//!
//! It has no network code: the application supplies a [`Fetcher`], which turns a URL into a byte
//! stream with whatever HTTP stack, background transfer service or metered-data rules it has. The
//! store does everything else (docs/pack-format-schema2.md, "Distribution"):
//!
//! - [`Index`]: parse and validate `index.json`, with what each pack covers ([`Coverage`]) and the
//!   ordered list of places to fetch it from ([`Index::candidates`]: the mirrors the caller adds,
//!   then the index's URL, then its `mirrors`; #18);
//! - [`Releases`]: `releases.json`, every release with its schema and its index's path, so a
//!   client takes the newest release it reads; a pack is a path under a mirror's base, which
//!   [`check_path`] keeps from leaving it;
//! - [`resolve`]: which packs serve a set of countries and kinds, and the packs they require;
//! - [`ondemand`]: what to fetch for a batch or a search, through the resolver for an
//!   `index-v3.json`, and the installed regional packs to open;
//! - [`resolver`]: the pack resolver (#21): from languages, regions, worldviews and kinds, the
//!   ordered pack set of an `index-v3.json` release, with sizes, actions, fallbacks and gaps;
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
//! # #[cfg(feature = "install")]
//! # mod example {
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
//! # pub fn main() -> Result<(), placewise_store::Error> {
//! let index = Index::parse(br#"{"schema": 1, "packs": {}}"#, "https://example.org/index.json")?;
//! let store = Store::new("/data/placewise");
//! store.install(&index, "world", None, &MyHttp, &mut InstallOptions::default())?;
//! # Ok(())
//! # }
//! # }
//! # fn main() {}
//! ```

//! Without the default `install` feature the crate is [`resolver`] and [`Sources`] (what to credit)
//! alone: pure, no files, which is what the wasm build takes.

#![forbid(unsafe_code)]

#[cfg(feature = "install")]
mod archive;
#[cfg(feature = "install")]
pub mod consts;
#[cfg(feature = "install")]
mod countries;
#[cfg(feature = "install")]
mod coverage;
#[cfg(feature = "install")]
mod digest;
#[cfg(feature = "install")]
mod error;
#[cfg(feature = "install")]
mod fetch;
#[cfg(feature = "install")]
mod fsx;
#[cfg(feature = "install")]
mod index;
#[cfg(feature = "install")]
mod lock;
#[cfg(feature = "install")]
mod names;
#[cfg(feature = "install")]
pub mod ondemand;
#[cfg(feature = "install")]
mod pwfile;
#[cfg(feature = "install")]
mod releases;
#[cfg(feature = "install")]
pub mod resolve;
pub mod resolver;
mod sources;
#[cfg(feature = "install")]
mod store;
#[cfg(feature = "install")]
mod url;
#[cfg(feature = "install")]
mod verify;

#[cfg(feature = "install")]
pub use archive::safe_parts;
#[cfg(feature = "install")]
pub use coverage::Coverage;
#[cfg(feature = "install")]
pub use digest::{PackDigest, Pins};
#[cfg(feature = "install")]
pub use error::Error;
#[cfg(feature = "install")]
pub use fetch::{FetchError, Fetcher, FileFetcher};
#[cfg(feature = "install")]
pub use fsx::write_atomic;
#[cfg(feature = "install")]
pub use index::{Entry, Index};
#[cfg(feature = "install")]
pub use lock::{DirLock, LockOptions};
#[cfg(feature = "install")]
pub use names::{check_name, check_version, parse_pack_dir, version_key};
#[cfg(feature = "install")]
pub use pwfile::{Form, StoragePolicy};
#[cfg(feature = "install")]
pub use releases::{RELEASES_SCHEMA, Release, Releases};
pub use sources::{SourceRecord, Sources, SourcesError};
#[cfg(feature = "install")]
pub use store::{InstallOptions, Layout, Store};
#[cfg(feature = "install")]
pub use url::{
    as_base as mirror_base, check_path, file_path, join_path, location as mirror_url, resolve as resolve_url,
};
#[cfg(feature = "install")]
pub use verify::check_pack_dir;

#[cfg(all(test, feature = "install"))]
mod tests;
