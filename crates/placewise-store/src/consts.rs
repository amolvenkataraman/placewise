//! The store's file names, formats and limits (Python's `placewise.constants.store` holds the same
//! values; the Python store passes the lock timings it is configured with).

use std::time::Duration;

/// `index.json` layouts this store reads.
pub const INDEX_SCHEMA: u64 = 1;
/// `index-v3.json`, which lists schema-3 packs (docs/pack-format.md, "index-v3.json").
pub const INDEX_V3_SCHEMA: u64 = 3;
pub const INDEX_V3: &str = "index-v3.json";
/// Every release with its schema and index, at a mirror's base (docs/pack-format.md,
/// "releases.json").
pub const RELEASES_JSON: &str = "releases.json";
/// Pack layouts this store installs (docs/pack-format.md).
pub const PACK_SCHEMAS: [u64; 3] = [1, 2, 3];
/// The layouts of pack directories; schema 3 is one file.
pub const DIR_SCHEMAS: [u64; 2] = [1, 2];
pub const PACK_FILE_SCHEMA: u64 = 3;
/// An installed schema-3 pack: `packs/<name>-<version>.pw`.
pub const PACK_FILE_SUFFIX: &str = ".pw";
pub const PACK_MANIFEST: &str = "pack.json";

pub const PACKS_DIR: &str = "packs";
pub const INDEX_CACHE: &str = "index.json";
/// Each cached index-v3 release's packs and their versions: `sets/<release>.json`, which a pin of
/// that release reads after the cache holds a newer one.
pub const SETS_DIR: &str = "sets";
pub const LOCK_FILE: &str = ".lock";
/// Dot-prefixed so listing packs never mistakes a half-built pack for a real one.
pub const TEMP_PREFIX: &str = ".tmp-";

/// A pack's `covers` for world-wide data.
pub const COVERS_WORLD: &str = "*";
pub const KIND_BASE: &str = "base";
pub const KIND_COUNTRY: &str = "country";
pub const KIND_PARKS: &str = "parks";
pub const KIND_WATER: &str = "water";
pub const KIND_NOTABLE: &str = "notable";
pub const KIND_POSTAL: &str = "postal";
pub const KIND_TOWNS: &str = "towns";
/// Names of other packs' places in more languages (schema 3).
pub const KIND_NAMES: &str = "names";
pub const KIND_OTHER: &str = "other";

/// Downloads stop at the index's size plus this slack, so a broken or hostile server can't fill
/// the disk before the hash check gets to fail.
pub const DOWNLOAD_SLACK_BYTES: u64 = 64 * 1024;
pub const CHUNK_BYTES: usize = 1024 * 1024;
/// Files hashed at once when checking a pack.
pub const HASH_THREADS: usize = 8;

/// Decompression-bomb guards: the archive's hash is trusted only as far as the index is, so the
/// unpacked size is capped too. Packs are numeric arrays that xz shrinks a few times at most.
pub const MAX_UNPACK_RATIO: u64 = 50;
pub const MIN_UNPACK_LIMIT_BYTES: u64 = 64 * 1024 * 1024;
pub const MAX_ARCHIVE_MEMBERS: usize = 100_000;

/// A lock file untouched this long belongs to a process that died; the next one may take it.
pub const LOCK_STALE: Duration = Duration::from_secs(300);
pub const LOCK_HEARTBEAT: Duration = Duration::from_secs(10);
/// How long to wait for another process's install before giving up.
pub const LOCK_WAIT: Duration = Duration::from_secs(600);
pub const LOCK_POLL: Duration = Duration::from_millis(50);
