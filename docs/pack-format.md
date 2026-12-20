# Pack format

A **pack** is a versioned bundle of geographic data that placewise downloads on demand: `world`,
`usa`, `can`, `ind`, later `usa-nature` and so on (a country pack is named by the country's
lower-case ISO 3166-1 alpha-3 code). This document is the contract between the code that
builds packs (`packbuild/`), the code that stores them (`placewise-store`, `placewise.store`) and
the code that reads them (`placewise-pack`, `placewise.packs`). A reader in another language
should be implementable from this page alone.

There are two layouts:

- **schema 3**, one range-readable file per pack, `<name>-<version>.pw`, listed in
  `index-v3.json` ([Schema 3](#schema-3)). The design record, with the spike that chose its
  parameters and the decisions taken at Gate G1, is [pack-format-v3.md](pack-format-v3.md);
- **schema 2**, a directory of `.npy` and JSON files, published as `.tar.xz` and listed in
  `index.json` ([Schema 2](#schema-2)). Released clients (0.1.x, 0.2.x) read only this.
  **`index.json` is frozen at data 2026.11.1** (maintainer decision, 2026-12-16): 0.1.x and 0.2.x
  stay on that release, which stays published unchanged, and no later release publishes a
  schema-2 archive. Every later release does upload an `index.json`: the same bytes each time, a
  pointer to 2026.11.1 ([Compatibility and migration](#compatibility-and-migration)). packbuild
  still builds schema-2 directories; they are what
  `packbuild.pack3` converts and what the release checks read.

Readers open both, and answer the same from both: the golden diff over every 2026.11.1 pack in
both forms is empty.

## Schema 3

### Goals

Schema 2's goals stay, in the same order: fast to open, small, simple, verifiable, attributable.
Schema 3 adds what the four use cases ([use-cases.md](use-cases.md)) need:

- **one file per pack**, verifiable with one hash. That file is the only asset published for
  the pack ([Distribution](#distribution-one-asset-per-pack)), so the release asset budget counts
  packs, not files;
- **range-readable**: a phone or a browser opens a pack with one HTTP request and answers a
  lookup with a few more, fetching only the bytes it needs (UC2, UC4);
- **zero-copy where it matters**: an installed pack can be memory-mapped and its arrays read in
  place, as today (UC1, UC3);
- **open from memory**: a pack compiled into an app (`&'static [u8]`, #16) or held in a buffer
  (wasm, no `mmap`, #17) is read the same way as a file;
- **packs that reference each other**: names packs and worldview packs point at features of
  location packs by stable id, and a pack declares what it needs (`requires`) and what may answer
  when it can't (`fallback`), so the resolver (#21) computes a minimal pack set.

Schema 2's arrays map one to one onto schema 3's sections, with the same dtypes and meanings, so
the reader's layer code changes little. What changes is where the bytes live, their order, and
the tables added for names (#14) and worldviews (#20).

### File layout

A pack is one file, `<name>-<version>.pw` (not `.pw.zst`: the file is not one zstd stream), all
integers little-endian:

```
offset 0     header            64 bytes
offset 64    directory         section entries, section names, frame tables
             manifest section  JSON, raw (first section, right after the directory)
             sections ...      each starting on a 64-byte boundary, zero padding between
```

The header, the directory and the manifest are contiguous at the head of the file, so one read of
`head_bytes` (published in the index) gets all three.

#### Header

| Offset | Size | Field | Meaning |
|---|---|---|---|
| 0 | 8 | `magic` | `89 50 57 50 0D 0A 1A 0A` (`\x89PWP\r\n\x1a\n`: a high byte, then CR LF, ^Z and LF, so text-mode and 7-bit transfers that mangle the file fail the check, as in PNG) |
| 8 | 2 | `schema` | `3` |
| 10 | 2 | `flags` | bit 0: *inflated* (every section is raw; see [Installed form](#installed-form-and-the-storage-policy)). Other bits are 0; a reader refuses a pack with an unknown bit set |
| 12 | 4 | `header_bytes` | `64` |
| 16 | 8 | `dir_offset` | `64` |
| 24 | 8 | `dir_length` | bytes of the directory |
| 32 | 32 | `dir_sha256` | SHA-256 of the directory bytes |

A reader checks the magic, the schema, the flags and `dir_sha256` before it trusts anything else.

#### Directory

```
u32 section_count
u32 names_length        bytes of the names blob
u32 frames_length       bytes of all frame tables
u32 frame_hash_bytes    bytes of each frame's hash (16)
entry[section_count]    96 bytes each
names blob              UTF-8 section names, concatenated
frame tables            one per framed section, in entry order
```

Each **entry** (96 bytes):

| Offset | Size | Field | Meaning |
|---|---|---|---|
| 0 | 4 | `name_offset` | into the names blob |
| 4 | 2 | `name_length` | |
| 6 | 1 | `dtype` | below |
| 7 | 1 | `codec` | `0` raw, `1` zstd frames, `2` delta + zstd frames, `3` zstd frames with a dictionary, `4` delta + zstd frames with a dictionary |
| 8 | 1 | `ndim` | 1 or 2 |
| 9 | 1 | reserved | 0 |
| 10 | 2 | `dict` | codecs 3 and 4: the directory index of the section holding the zstd dictionary; else 0 (entry 0 is the manifest, never a dictionary) |
| 12 | 8 | `shape[0]` | rows |
| 20 | 8 | `shape[1]` | width of a row for 2-D sections (`bbox`: 4), else 0 |
| 28 | 8 | `offset` | raw: where the bytes start, a multiple of 64; framed: where the first frame starts |
| 36 | 8 | `stored_length` | stored bytes (the sum of the frames' lengths when framed) |
| 44 | 8 | `raw_length` | bytes once decoded |
| 52 | 4 | `frame_bytes` | raw bytes per frame, 0 for raw |
| 56 | 4 | `frame_count` | 0 for raw |
| 60 | 32 | `sha256` | SHA-256 of the **raw** bytes, whatever the codec |
| 92 | 4 | reserved | 0 |

`dtype`: `0` u1, `1` i1, `2` u2, `3` i2, `4` u4, `5` i4, `6` u8, `7` i8, `8` f4, `9` f8, `10` bool (one
byte, 0 or 1), `11` utf8 (a byte blob of UTF-8 text), `12` json (one UTF-8 JSON document), `13`
bytes (opaque). Arrays are C order. Section names are unique, sorted nowhere in particular (file
order is chosen for locality, below), and follow `[a-z0-9_]+(/[A-Za-z0-9_.@-]+)*`.

A **frame table** has `frame_count` entries of `12 + frame_hash_bytes` bytes: the frame's file
offset (u64), its stored length (u32), then the first `frame_hash_bytes` bytes of the SHA-256 of
its stored bytes. Frame k decodes to raw bytes `[k × frame_bytes, min((k + 1) × frame_bytes,
raw_length))` of the section. Offsets are explicit, rather than implied by the lengths, because
row-grouped sections interleave their frames ([Row groups](#row-groups)).

#### Codecs

- **raw** (`0`): the section's bytes as they are, starting on a 64-byte boundary, so a
  memory-mapped file gives aligned, zero-copy arrays of every dtype (and SIMD-friendly loads).
- **zstd frames** (`1`): the raw bytes cut into frames of `frame_bytes` (the last may be
  shorter), each compressed as an independent zstd frame (RFC 8878) with its content size and
  without a dictionary. Any frame is fetched and decoded on its own: this is the *seekable*
  layout, with the seek table in the directory rather than in a skippable frame at the end, so it
  arrives with the first read. `frame_bytes` is a multiple of the row size, so frames never split
  an element. Any conforming decoder reads it, including `ruzstd` where C can't be linked (wasm).
- **delta + zstd frames** (`2`, integer dtypes of 2, 4 or 8 bytes): as `1`, but before
  compression each frame's values are replaced by their differences from the previous value
  (the first from 0, wrapping in the dtype's width), zigzag-encoded (`(d << 1) ^ (d >> (w − 1))`)
  and split into byte planes (every value's first byte, then every value's second byte ...).
  Decoding is zstd, un-planing and a running sum: a few µs per frame. Coordinates along rings and
  offset arrays shrink by a third (spike: `ind` 45 → 30 MB).
- **with a dictionary** (`3`, `4`): as `1` and `2`, but every frame is compressed against a zstd
  dictionary. The dictionary is a section of its own, named `dict/<kind>` (dtype bytes, codec 0),
  and the entry's `dict` field points at it. The writer trains one dictionary per section kind
  (`col/*` of one dtype, `strings`, `names/strings`, polygon coordinates, ...), not per section.
  Dictionary sections are placed with the index sections, so a range reader gets them in the
  prefetch. `ruzstd` decodes with dictionaries too. See
  [Narrowing the size gap](#narrowing-the-size-gap) for why the codec exists.

A writer stores a section raw when compression doesn't save at least 10% of it. It tries codec 2
on integer sections, and codecs 3 and 4 where a dictionary for the section's kind exists. It
keeps the smallest, provided it is at least 5% smaller than codec 1. **Frame sizes (to measure),
from the spike:** 64 KiB for polygon coordinates (`geom/lat`, `geom/lon`), overview geometry and
the search index; 16 KiB for every other unrowed section (index sections, strings, names
tables); 1,024 rows for row-grouped sections. A section that is only ever read whole gets one
frame ([Narrowing the size gap](#narrowing-the-size-gap)). The reader takes every size from the
directory, so changing them never changes the schema.

#### Row groups

Columns are stored one section per field, as today, so bulk work and the inflated form read them
as plain arrays. But one feature's answer needs a value from every column, and per-column frames
would make that a request per column. So a layer's **row-aligned sections** (`col/*`, `fid`, and
a point layer's `geom/lat` and `geom/lon`) are cut at the same rows,
every `rows_per_frame` rows (1,024, **to measure**), and their frames are **interleaved** in the
file: rows 0–1,023 of every column, then rows 1,024–2,047 of every column, and so on. A feature's
whole row is then one contiguous byte range: one request. The layer's manifest entry gives
`rows_per_frame`; each section's `frame_bytes` is `rows_per_frame` times its row size. The
inflated form de-interleaves them back into contiguous raw sections.

#### Integrity

- The index lists each pack's SHA-256 and size (whole file) and its `dir_sha256`.
- `dir_sha256` in the header covers the directory; the directory holds each section's SHA-256
  (raw bytes) and each frame's truncated SHA-256 (compressed bytes).
- So a range reader that trusts the index checks the directory it fetched against
  `dir_sha256`, and every frame it fetches against the directory, without ever downloading the
  whole file: integrity never depends on which mirror served the bytes (#18).
- An installer checks the whole file's SHA-256, then may re-check each section's raw SHA-256
  (`placewise verify`), which is the same in the compressed and inflated forms.
- Frame hashes are truncated to 16 bytes (128 bits, **to measure**). Collision resistance of 64
  bits is plenty for corruption and tampering of one frame, and it keeps the directory small (the
  spike's directories are 78–156 KB at the specified frame sizes, 28 bytes per frame; full 32-byte
  hashes would add 16 bytes per frame, 2,000 to 4,300 frames per pack).

### Distribution: one asset per pack

A release publishes **exactly one asset per pack**: the compressed, range-readable `.pw`, with an
independent zstd frame (or run of frames) per section. There is no second copy compressed as one
whole stream. The same file serves a full install, a range reader and a mirror. A full install
therefore downloads the seekable file, which is about 1.4× today's `.tar.xz` (spike, three packs:
86.7 MB against 61.4 MB). Because that is the only download, the writer works to narrow the
gap, as long as range reads get no worse.

#### Narrowing the size gap

These are recommendations, with estimates from the spike's numbers rather than new measurements.
Each one costs a range read nothing. Each is adopted where it passes the writer's rule: at least
5% smaller on the sections it applies to.

| Lever | Applies to | Estimate | Cost to range reads |
|---|---|---|---|
| **One frame per section that is only ever read whole**: `dict/*`, `pcell/start`, the coarsest overview band, and a pack's index sections when their total is under the prefetch threshold | Under 1% of a pack (`world`'s index sections are 153 KB of 20.3 MB); one frame per section saves about 8% of what it covers (frame-size table: 24.2 → 22.3 MB for `world`) | < 1% of the file | None: these sections are fetched whole anyway |
| **zstd dictionaries trained per section kind** (codecs 3, 4) | The smallest frames. A row-group frame is 4–8 KiB (1,024 rows of a 4- or 8-byte column), and strings and names frames are 16 KiB. At these sizes a frame has little history of its own to match against | 10–20% of those sections, about 3–6% of the file | One 16–64 KB dictionary per kind, fetched once in the prefetch |
| **Delta and byte planes more widely**: codec 2 on integer columns, whose neighbouring rows are near on the ground after Hilbert ordering (ids, codes, elevations); byte planes without delta for `f4`/`f8` columns | Columns | 1–3% of the file | None: a few µs per frame to decode |

Together that is an estimated **5–10%**: 86.7 MB → about 78–82 MB, 1.27–1.34× the `.tar.xz`. That
is level with compressing the whole inflated file as one `zstd --long` stream (83 MB). Most of
what remains is long-range matching across sections (`ind`'s states, districts and pincodes share
boundary vertices) and xz's tuning for 4-byte data. Independent frames can't recover it. Storing
shared boundaries once, as arcs, would. It is declined: every polygon read would become a join
across arcs. Raising the zstd level past 19 does nothing for frames this small.

**Measurement.** The writer reports each section's stored bytes under every codec it tried, along
with the trained dictionaries' sizes. The first schema-3 build of `world`, `ind` and `usa` reports
these numbers, and the reports replace the estimates above.

### Installed form and the storage policy

A downloaded pack is kept on disk in one of two forms, both valid schema 3:

- **compressed** (as published): small on disk. Framed sections are decoded on first touch, a
  frame at a time, into a bounded **frame cache** (an LRU of decoded frames per pack, in bytes).
- **inflated** (flag bit 0): the installer rewrites every section raw, 64-byte aligned. The
  directory stays the same apart from codec, `dict`, offsets and lengths, and the section hashes
  stay the same; the installer appends the [per-feature indexes](#per-feature-indexes) a pack
  lacks, each with its own hash. Every array is then zero-copy from `mmap` and shared across
  processes, at about 2–2.5× the disk space of the compressed form (3.9× with the per-feature
  indexes).

The published hash identifies the pack in both forms. The inflated file records the published
file's SHA-256 in a section of its own, `inflated_from` (utf8, 64 hex characters), so the manifest
and every other section keep their bytes and hashes, and the store can still name the release
file it came from.

**One component decides the form.** The choice belongs to a single **storage policy** in the
store: `StoragePolicy` in the `placewise-store` crate, a default form and per-pack overrides. Its
install pipeline downloads the `.pw`, checks its size and SHA-256, opens it with placewise-pack's
reader and hashes every section (and frame) against the directory, then asks the policy how to
keep it: as published, or inflated into a new file. Only then is it renamed into place as
`packs/<name>-<version>.pw`, so a pack is either fully there and verified, or not there at all.
Nothing else decides. The resolver (#21) chooses *which* packs a caller needs, and the storage
policy chooses *how* each is kept. The reader handles both forms whatever was chosen. The policy
is configured, not keyed on a built-in list of use cases (`placewise.toml`, or
`PLACEWISE_DATA_STORAGE` and `PLACEWISE_DATA_STORAGE_PACKS`):

```toml
[data]
storage = "compressed"                 # or "inflated"; the default for every schema-3 pack
storage_packs = ["world:inflated"]     # per pack, "name:form", overriding it
```

As examples only: a server answering many processes from one map may want `inflated`. A phone
short on disk may want `compressed`. A desktop may inflate the packs it queries most and keep the
rest compressed. A browser has no install and reads the published file either way. The frame
cache is 32 MiB per compressed pack (`Options::frame_cache_bytes`; a range reader takes it as
`Pack.remote(frame_cache_bytes=)`).

**Prebuilt indexes are raw in both forms** ([Prebuilt indexes](#prebuilt-indexes)). They are
what a query reads before it knows where to look, so compressed they would be decoded by every
process that opens the pack: decode time at the first lookup, and a private heap copy per
process, the two costs the sections exist to remove. Decoding them lazily, a frame at a time,
was the other choice: but a search starts at the root and visits nodes all over the tree, so a
few thousand lookups decode most of its frames, into each process's frame cache (32 MiB per pack,
which `world-postal`'s 14 MB of k-d tree would mostly fill, evicting the columns). Raw, they are
read in place from the map whichever form the policy chooses, and shared. The price is in bytes:
stored raw, they add 12.9% (43.7 MB) to the 2026.11.1 location packs, where compressed they would
add 6.4% (21.8 MB). A pack that has to stay small (`world-admin`, under 8 MB for UC2) leaves them
out, and its reader builds the trees it needs on first use, as before.

**The default is `compressed`**, the published bytes, on every platform: the smallest install
(the published size, 308 MB for every 2026.11.1 pack against 697 MB inflated) and no install-time
work. It costs memory once every layer is in use ([Measurements](#measurements)), so a server
running all packs may prefer `inflated`. `placewise data verify` re-hashes every section in
either form.

### Opening

The reader is built on a byte-source abstraction (the cross-compile rules: no filesystem in core
crates). Four sources, one code path:

| Source | Raw sections | zstd sections | Use |
|---|---|---|---|
| file, `mmap` | borrowed from the map, zero-copy | frames decoded on first touch, cached | UC1, UC3, desktop UC2 |
| `&'static [u8]` | borrowed, zero-copy | decoded on first touch, cached | a bundled `world-admin` (#16) |
| owned buffer (`Vec<u8>`, `Bytes`, a JS `ArrayBuffer`) | borrowed from the buffer | decoded on first touch, cached | wasm with a whole pack fetched (#17) |
| range reader (`read_at(offset, len)`; HTTP Range, a mobile app's own fetcher) | fetched per frame-sized block, cached | fetched per frame, cached | wasm and mobile without install (UC2, UC4) |

- **Opening** reads `head_bytes` from offset 0 (the index gives it; a reader without the index
  reads 64 KiB and reads again if the directory or manifest is longer), checks the header and directory,
  and parses the manifest. Nothing else is read until a query needs it. On a range source that
  is exactly one request.
- **Alignment.** Zero-copy needs the buffer's start 64-byte aligned (8-byte aligned is enough for
  every dtype; 64 is for SIMD). `include_bytes!` gives no alignment, so a bundled pack is wrapped
  in a `#[repr(C, align(64))]` struct (the crate provides a macro); a reader handed a misaligned
  buffer copies the raw sections it touches instead of failing.
- **Range reads.** A query asks for element ranges of sections; the reader turns them into frame
  numbers, drops those it has cached, coalesces neighbouring frames into one request, fetches all
  of a step's requests together, and checks each frame's hash (`Options::verify_frames`, on for
  range readers; an installed file was hashed whole at install). Raw sections on a range source
  are fetched in aligned blocks (`RangeSource`: 16 KiB by default; the Python binding's
  `Pack.remote` uses 4 KiB), and contiguous blocks are fetched in one request. No `mmap`, threads or filesystem
  are needed, so the same code runs on `wasm32-unknown-unknown`.
- **Cache.** A per-pack LRU of decoded frames, bounded in bytes (default 32 MiB,
  `Options::frame_cache_bytes`), so a long session on a phone or in a tab stays inside its memory
  budget. An installed (memory-mapped) pack's cache is 8 MiB (`INSTALLED_FRAME_CACHE`). Its
  frames are only passed through, and the map drops the pages of frames it has decoded. A
  section the engine reads whole (a column it indexes) is decoded once and kept for the pack's
  life. A polygon layer's coordinates are not read whole: each feature's vertices are read from
  the frames that hold them, and only the features a query tests keep a decoded copy. With all
  14 packs of 2026.11.1 open (one lookup and one search, cold), peak resident memory is 610 MB
  compressed, 611 MB inflated and 528 MB for schema 2. Before this it was 971 MB compressed.

### Sections

Every schema-2 file becomes a section named by its path without the `.npy` suffix, so a layer's
sections are `<layer>/...` as before:

| Schema 2 file | Schema 3 section |
|---|---|
| `pack.json`, every `layer.json`, `grid/meta.json`, `names/names.json` | merged into the `manifest` section |
| `<layer>/col/<field>.npy` | `<layer>/col/<field>` |
| `<layer>/geom/{lat,lon,ring,part,feature,bbox}.npy` | `<layer>/geom/...` |
| `<layer>/grid/{cell,items,inside}.npy` | `<layer>/grid/...` |
| `<layer>/strings.bin`, `strings.idx.npy` | `<layer>/strings` (utf8), no offsets section: see [Strings](#strings) |
| `names/*` (the forward-search name index) | `search/*` (renamed: `names/` is now the names tables below) |

New sections:

| Section | dtype, shape | Meaning |
|---|---|---|
| `<layer>/fid` | u8, (n,) | each row's stable feature id (below) |
| `<layer>/fid.order` | u4, (n,) | rows in ascending `fid` order, for lookups by fid |
| `<layer>/priority` | u4, (n,) | each row's rank (lower wins): its row in the builder's order, which schema 2 kept as row order. Every tie is broken by it: a polygon's first match, equal distances to points, nearest borders, the order of every-match answers. Absent when the Hilbert order is the builder's order |
| `<layer>/pcell/start` | u4, (4^L + 1,) | point layers: where each level-L Hilbert cell's points start (below) |
| `<layer>/overview/<band>/...` | | optional, polygon layers: zoom-banded simplified geometry ([Overview geometry](#overview-geometry)) |
| `<layer>/kd/...`, `<layer>/edges/...` | | optional: the prebuilt k-d tree of a point layer, the border tree of a polygon layer ([Prebuilt indexes](#prebuilt-indexes)) |
| `<layer>/ftree/...`, `<layer>/pip/...` | | optional, polygon layers: every feature's own border tree and its point-in-polygon bands ([Per-feature indexes](#per-feature-indexes)) |
| `dict/<kind>` | bytes | a zstd dictionary for codecs 3 and 4 |
| `<layer>/names/...` | | names tables (#14), below |
| `worldview/...` | | worldview tables (#20), below |

#### Order in the file

Sections are laid out by how they are read, so a lookup's reads cluster near each other and the
head (**to measure**; the reader finds every section through the directory, so the order is
the writer's choice):

1. `manifest`;
2. `dict/*`, then every layer's **index sections**, the ones a query reads before it knows which
   features it needs: `grid/*`, `pcell/start`, `geom/bbox`, `priority`, `geom/feature`,
   `geom/part`, `geom/ring`, `fid.order`. They are contiguous, so a reader can prefetch all of
   them in one request (below);
3. the [prebuilt indexes](#prebuilt-indexes) (`kd/*`, `edges/*`, and `ftree/*`, `pip/*` where
   present), per layer, always raw. They are not index sections in the prefetch's sense: a range
   reader fetches each by range when a query first needs it (and never the per-feature ones);
4. overview geometry, coarsest band first, every layer's band before the next band;
5. per layer, the row groups (columns, `fid`, point coordinates);
6. per layer, polygon coordinates;
7. per layer, strings and names tables;
8. worldview tables;
9. the search index (`search/*`).

**Index prefetch.** A range reader may fetch all index sections right after opening, in one
request, when their total is small (the directory gives it): 153 KB for `world`, 373 KB for
`ind`, 1.0 MB for `usa`. A lookup then takes 4 to 5 dependent round trips instead of 9. The
reader decides by a byte threshold (default 512 KB, accepted).

#### Strings

A layer's strings are one utf8 section, `<layer>/strings`: a NUL byte, then every distinct string
of the layer followed by a NUL. A `str` column holds, per row, the **byte offset** (u4) of its
string, 0 for the empty string (accepted; schema 2 held an index into `strings.idx`). Reading
a string is reading from its offset to the next NUL. It saves the offsets table (8 bytes a string:
3 MB in `world`'s cities) and a dependent read per lookup. Names never contain U+0000; the writer
checks. A reader can take the offsets themselves as the strings' codes (distinct strings are
stored once, so two rows share an offset exactly when they share a string): the engine reads the
blob and the columns in place and builds no table of starts. A layer whose strings pass 4 GiB would need u8 offsets: none is within a factor of 100.

### Spatial order

Rows of every layer are sorted along a **Hilbert curve** so that features near each other on the
ground are near each other in every section: a region's rows, their columns, their coordinates
and their strings are a few contiguous byte ranges.

- The curve has order 16 over the equirectangular world: x = ⌊(lon + 180) / 360 × 2¹⁶⌋,
  y = ⌊(lat + 90) / 180 × 2¹⁶⌋, each clamped to [0, 2¹⁶ − 1] (cells of about 600 m × 300 m at
  the equator).
- A point's key is its cell's position on the curve; a polygon feature's is its bbox centre's (the
  bbox east edge taken + 360° when the feature crosses the antimeridian).
- Equal keys keep the builder's order, so the order is a pure function of the builder's output.
- **Ties.** Schema 2 used row order as priority (earlier wins), for a polygon's first match and
  for every tie at equal distance. Schema 3 keeps that rank in `<layer>/priority` and breaks every
  such tie by it, so its answers are schema 2's; a grid cell's `items` list its candidates in
  priority order (not row order), and `inside` keeps its meaning. A layer without `priority` is
  in the builder's order already, and its `items` are ascending rows.
- **Strings** are written in order of first use, scanning rows in order, so a region's strings
  are contiguous too.
- **Derived ids.** A template's `repeat` numbering counts rows in row order, which a range reader
  can't count, so schema 3 has no `repeat`: the writer keeps the template without it and stores
  the rows it then misses (the second and later of equal values) as exceptions
  (`col/id.except_rows`, `col/id.except_ids` as byte offsets into the strings), or the whole `id`
  column when more than half the rows would be. The ids are the builder's either way.
- The polygon grid stays the row-major cut rectangle of schema 2 (its sections are small, and a
  region is a few rows of it).

#### Point index

Schema 2 builds a point grid in memory on first use, from all of a layer's coordinates. That
reads the whole layer, which a range reader can't afford, so schema 3 stores it: because rows are
in Hilbert order and the curve is nested, the points of every level-L cell (an aligned
2^(16−L) block of order-16 cells) are one contiguous run of rows.

- `<layer>/pcell/start` (u4, 4^L + 1): the first row of each level-L cell, in curve order; cell
  h's points are rows `start[h] … start[h + 1]`.
- L (`pcell_level` in the layer's manifest entry) is the smallest level, from 4 to 10, at which
  occupied cells hold at most 64 points on average (spike: `world` cities 7, `ind` post offices
  10). The table is dense: 4 MB raw at level 10, 9 KB compressed, since empty cells repeat the
  previous offset.
- A nearest-point query reads the entries of the query's cell and its eight neighbours, then
  those rows' coordinates; when they hold fewer than k points within the distance to the cell
  edge it widens the ring, as the in-memory search does today. The answer is the same exact
  haversine k-nearest, ties to the lower `priority` (then row).

### Prebuilt indexes

Some trees used to be built by every reader at runtime, from data the pack already holds: a k-d
tree over each point layer (nearest cities, postcodes, notable places, park points) and, over each
polygon layer, a tree of its features' border caps (distances to borders: parks and water near a
point, territorial seas, the nearest country far offshore). Building them read every point and
every vertex of the layer, so the first lookup over all 2026.11.1 packs took 1.8 s inflated and
2.9 s compressed (UC3, [use-cases.md](use-cases.md)), and each process held its own copy (UC1).
A pack may store them, in sections of their own:

| Section | dtype, shape | Meaning |
|---|---|---|
| `<layer>/kd/order` | u4, (n,) | point layers: the rows in tree order |
| `<layer>/kd/box` | f4, (m, 6) | each node's box of its points' unit vectors: low x, y, z, then high x, y, z, each rounded outwards from the f64 bound (a box only grows, so it never prunes a point it holds) |
| `<layer>/kd/node` | u4, (m, 4) | each node's `start`, `end` (its points are `order[start..end]`), `left`, `right` (children; both 0 for a leaf). Node 0 is the root, and children come after their parent |
| `<layer>/edges/cap` | f8, (m, 4) | polygon layers: each node's cap on the unit sphere, centre x, y, z and radius (radians) |
| `<layer>/edges/node` | u4, (m, 3) | each node's `start`, `len`, `ring`. A leaf (`ring` ≠ 2³² − 1) stands for feature `start`, whose own border tree it bounds. An inner node's children are `edges/kids[start..start + len]` |
| `<layer>/edges/kids` | u4, (k,) | the inner nodes' children, which come before them; the root is the last node |

- **Same trees, same answers.** `placewise_pack::prebuilt` computes the sections with the
  reader's own build code (`PointIndex::tree`, the edge tree's layer tree), from the pack's own
  points and vertices. A tree decides only which points or edges to measure, never a distance, so
  a reader using a stored tree answers exactly as one building it: the golden diff between the
  2026.11.1 packs with and without them is empty ([Measurements](#measurements)). A feature's own
  border tree (its edges' caps) is still built on first use, from that feature's vertices only.
- **Zero-copy.** The sections are always stored raw and 64-byte aligned, in the compressed form
  too, so a memory-mapped pack is read in place: N processes reading the same packs share one copy
  through the page cache, and opening builds nothing. A reader whose source hands out copies (a
  range reader) copies each tree once, when a query first needs it, and fetches it by range then.
- **Checked, then trusted.** The first use checks each tree's structure in one pass (the order a
  permutation, every node's points and children in range, children after their parent for the
  k-d tree and before it for the border tree, so a search always ends). A tree that fails is
  ignored and the reader builds its own; so is a pack without the sections (every pack before
  them, and `world-admin`, which leaves them out to stay within 8 MB).
- **Writing.** `python -m packbuild.pack3 convert ... --prebuilt`, or
  `python -m packbuild.pack3 prebuilt PACK.pw... --out DIR` for packs written already
  (`placewise._core.add_prebuilt`: every other section keeps its bytes). Their role in
  `placewise-packwrite` is `prebuilt`: never compressed.
- **Cost.** 43.7 MB over the fourteen 2026.11.1 location packs (k-d trees 23.0 MB, border trees
  20.7 MB): from 338.8 MB to 382.5 MB, +12.9% to download and install. `world-postal` grows most
  (867,468 points: +56%), then `world-towns` (+54%) and `usa-parks-local` (133,181 small parks:
  +39%); `can` and `world-water` under 2%. Compressed (zstd 19) they would take 21.8 MB: k-d boxes
  to 0.43, nodes 0.19–0.25, orders and children 0.27–0.30, but the border caps (f8) only to 0.90.
  Then every process would decode its own copy: see
  [the storage policy](#installed-form-and-the-storage-policy).
- **Measured** (2026.11.1, all fourteen packs, a shared desktop under heavy load; the golden corpus
  and the cold starts are in [Measurements](#measurements) and docs/use-cases.md): answers
  identical over 1,326,079 golden queries; the cold start (open and the first lookup) takes 0.50
  of the time compressed and 0.42 inflated; once warm, lookups take as long as before (the same
  trees); resident memory falls 70 to 150 MB per process.

#### Per-feature indexes

The layers' trees above only say which features to look at. Each feature then needs its own
index: its border tree (a leaf per run of up to 16 border edges of one ring, grouped by 8 up to
its root, the caps the layer tree's leaves bound) for distances, and its **bands** (its edges
listed by latitude band: `Bands` in `crates/placewise-pack/src/geometry.rs`) for point-in-polygon
tests of features of more than 32 edges. A reader builds them on first use, per feature; over a long batch that touches most large
features they were most of a process's own memory (307 and 140 MB of about 840 MB after 20,000
points, #11), and each process built its own. A pack may store them, so that every process maps
the same bytes:

| Section | dtype, shape | Meaning |
|---|---|---|
| `<layer>/ftree/start` | u4, (n + 1,) | feature f's nodes are `ftree/node[start[f]..start[f + 1]]`, its root the last of them; none when it has no borders |
| `<layer>/ftree/cap` | f8, (m, 4) | each node's cap, as `edges/cap` |
| `<layer>/ftree/node` | u4, (m, 3) | each node's `start`, `len`, `ring`. A leaf (`ring` ≠ 2³² − 1) holds the border edges `start .. start + len` of ring `ring` (the layer's vertex and ring numbers); an inner node's children are `ftree/kids[start..start + len]` |
| `<layer>/ftree/kids` | u4, (k,) | the inner nodes' children, by node number in the layer; every node comes after its children |
| `<layer>/pip/feature` | u4, (n + 1,) | feature f's band starts are `pip/start[feature[f]..feature[f + 1]]`: one more than its bands, or none (a feature of 32 edges or fewer, scanned whole) |
| `<layer>/pip/start` | u4, (b,) | where each band's edges start in `pip/edges` (a feature's last entry ends its last band) |
| `<layer>/pip/edges` | u4, (e,) | each band's edges, by first vertex a (the layer's numbering): the edge a → a + 1, or with bit 31 set the closing edge of the ring a ends (a → the ring's first vertex) |

- **The same indexes.** They are what the reader would build, computed by its own code
  (`placewise_pack::prebuilt`, `prebuilt::Which`), from the pack's own vertices. A feature has
  `⌊edges / 8⌋` bands, at least 1 and at most 65,536, of equal height over its bbox's latitudes,
  so a reader can check their count; an edge is listed in every band its latitudes span (a
  horizontal edge in none). A tree decides only which edges to measure and bands only which edges
  to test, so the answers are the same with or without them: the golden diff over 1,326,079
  queries is empty, inflated and compressed.
- **Caps, not vectors.** A feature's tree holds no vertex: a query computes the unit vectors of
  the edges it measures from the e7 integers, as the reader's own build does (built per process,
  the trees held them, 24 bytes a vertex, most of the 307 MB).
- **Read in place, or not at all.** A reader uses them only where its source holds the pack's
  bytes in place (a memory map, bytes in memory: `ByteSource::in_place`) and the sections are
  raw. A range reader builds each feature's indexes as before, from that feature's vertices, so
  it never fetches the sections whole.
- **Checked, then trusted, a feature at a time.** On opening, the offsets are checked to ascend
  over the nodes and the band starts; each feature's tree and bands are checked when a query
  first needs them, in one pass over that feature's own (every leaf a run of one of its rings,
  every child one of its nodes before its parent; as many bands as the rule above gives, every
  edge one of its own, a closing edge the last vertex of one of its rings), so a query reads only
  that feature's vertices and always ends. A feature that fails is built instead; the others are
  still read.
- **Not in published packs.** They cost bytes: 237.8 MB of trees and 395.6 MB of bands over the
  fourteen 2026.11.1 location packs, raw, 1.66× the packs' published 382.5 MB (`can` alone
  44.6 MB to 200.8 MB, beyond UC2's 150 MB regional install). So published packs leave them out
  (`pack3 prebuilt` writes the layers' trees only), and the store adds them when it inflates a pack
  ([the storage policy](#installed-form-and-the-storage-policy)): computed from the pack's own
  vertices, appended raw after its sections (`Pw::inflate_with`, `prebuilt::Which::MISSING`), each
  hashed in the directory. An inflated install of every pack grows from 847 MB to 1,480 MB and
  takes about 17 s to inflate them all. `pack3 prebuilt --per-feature` writes them at build time, for
  a pack set made for bulk work.
- **Naming.** Prebuilt indexes are `<layer>/kd/*`, `<layer>/edges/*`, `<layer>/ftree/*` and
  `<layer>/pip/*` (`prebuilt::is_prebuilt`): under a layer, beside its `col/`, `geom/` and
  `names/`, so they meet no field name, and the writer's role `prebuilt` keeps them raw. `pip/`
  is the point-in-polygon bands, not the [overview](#overview-geometry)'s zoom bands
  (`overview/<band>/`). The names pack's `search/row` ([below](#the-targets-row-in-the-names-pack))
  is in the search index's own namespace (`search/*`, role `search`), with no layer prefix, so the
  two don't meet.

### Overview geometry

The first writer is `world-admin` (`packbuild.pack3.overview`, bands 0 and 1); the converter
from schema 2 writes none yet.

A polygon layer may carry **overview geometry**: its features simplified for a few zoom bands.
Lookups never read it, because first match always uses the full geometry. It is there for
drawing and for coarse outlines:

- the Sandbox's engine-emitted vector tiles ([sandbox-rendering.md](sandbox-rendering.md)).
  Without overviews, world zoom reads every vertex: 43 MB gzip for the spike's five layers;
- `world-admin` (#16): an app bundling it draws small maps from the overview and never touches
  the full geometry;
- `outline(simplify_m=)`: it answers from the coarsest band whose tolerance is at most
  `simplify_m`. If the feature was dropped from that band, it uses the next finer band, then the
  full geometry, so an outline is never empty.

#### Bands

| Band | Zooms | Tolerance (one 512-px tile pixel at the band's last zoom, at the equator) |
|---|---|---|
| 0 | z0–1 | 39 km |
| 1 | z2–3 | 9.8 km |
| 2 (written only when under half the size of the full geometry) | z4–5 | 2.4 km |

Above the last band, a tile reads the full geometry for its area with range reads, and Hilbert
order keeps that area a few byte ranges. Simplification is done in Web Mercator. A pixel there
covers less ground away from the equator, so the tolerance is an upper bound on the ground error
everywhere. The layer's manifest entry lists the bands it has:
`"overview": [{"zmax": 1, "tolerance_m": 39136}, {"zmax": 3, "tolerance_m": 9784}]`.

For band `b` the sections are `<layer>/overview/<b>/{feature,part,ring,lat,lon}`. Their dtypes
and meanings are those of `geom/`, and they are row-aligned with the layer: band row r is layer
row r. A feature dropped from the band has an empty run. A band holds rings, not shared arcs, so
the reader's polygon code reads it exactly as it reads `geom/`.

#### Keeping neighbours' topology

Neighbouring features must still meet after simplification, with no gaps or slivers between two
admin-1 units, and no admin-1 edge drifting off its country's border. So the writer simplifies
shared boundaries once:

1. Across all polygon layers of the pack that carry overviews (`countries`, `admin1` and the
   disputed areas in `world`), it cuts every ring into **arcs** at nodes: the vertices where the
   set of rings sharing an edge changes. Vertices match by exact equality of their stored e7
   integer coordinates.
2. It simplifies each arc once, with Douglas-Peucker and its end points fixed. Every ring that
   uses the arc then gets the same vertices, and two neighbours stay neighbours.
3. It rebuilds the rings and checks them. If a ring self-intersects or crosses another arc, the
   arcs involved are simplified again at half the tolerance, and an arc that still fails is kept
   unsimplified. A ring with fewer than four vertices or less than one square pixel of area is
   dropped. A feature with no rings left is dropped from the band. A feature is never kept at
   full detail to stand in for one that vanished: that rule is right for `outline`, which falls
   back to a finer band, but wrong for a map ([sandbox-rendering.md](sandbox-rendering.md),
   known gaps).

The writer checks crossings within each layer only: `countries` and `admin1` come from sources
that cross each other at full detail. An edge that still crosses at half the tolerance gets its
original vertices back, rather than its whole arc (one arc can be a whole coastline).

Edges that two sources digitise differently share no vertices, so they are simplified
separately, as are features in different packs (`world` and `world-water`). The writer reports
how many such edges lie within one tolerance of each other.

#### Size

The estimate is about **1.2–2.6 MB compressed** for world-scale layers: countries, admin1 and
disputed areas in `world`, plus marine areas and lakes in `world-water`. That is the Sandbox spike's
z0–z3 overview, which bands 0 and 1 cover. Band 2 and admin2 (N6) have not been measured; admin2
is the next size test. The coarsest band is read whole at world zoom, so each of its sections is
one frame. The finer bands use 64 KiB frames.

### world-admin

`world-admin` (#16) is the base an app bundles (UC2, UC4): the `world` pack's `countries`,
`admin1`, `worldviews` and `country_facts` layers, rows and fields unchanged, so every worldview
answers as there, built by `python -m packbuild.world_admin <world pack> --names TABLE --out DIR
[--check]`. With `--names` (the table `packbuild.localnames tables` writes) countries and admin 1
carry names tables: each place's display name, one per tag, in English, Chinese (both scripts),
Japanese, Korean, French, German, Spanish, Portuguese, Italian, Russian, Hindi and Arabic and in its
local languages, the stored name and the English fallback. Over the 2026.12 dry run every one of
them, in those languages and by default, is the name `world` gives with all its names packs open.
Aliases stay in `world` and the names packs, since `world-admin` has no search index. A language it
lacks falls back as [naming.md](naming.md#resolution-order) says: to the local languages.
To fit 8 MB (UC2's budget, raised from 5 MB at the maintainer's choice on #16), `countries` and
`admin1` are simplified together (shared arcs, as above) to 25 m in e7 degrees and snapped to
multiples of 1,024 e7 units (11 m); a ring smaller than that becomes a triangle of its own
corners, so small islands keep their territorial sea. The engine reads an edge as a great-circle
arc, which near the poles strays from the latitude/longitude segment the tolerance is measured
on, so a kept edge whose arc strays more than a quarter of the tolerance keeps original vertices
until it doesn't (`topology.refine_great_circle`; without it, simplified Antarctic coasts moved
the 12 nmi line by up to 720 m). Grid and bboxes are the world pack's. Each simplified layer's
manifest entry records `"outline": {"from": "world-<version>", "tolerance_e7": T}`, T the
tolerance and a quarter plus three quarters of the snap (39.9 m): its outlines lie within T of
the world pack's. So a point farther than T from every outline (and from the 12 nmi
territorial-sea line, and not at sea between two units about equally near) gets exactly the world
pack's country and admin1; nearer, it may get the neighbour. `--check` asks the golden corpus
through both packs and counts any other difference as a fault, and fails on one: that is the
acceptance bound CI's `uc2-packs` job runs.

The names take 0.46 MB: the 2026.12 dry run's is 7,766,016 bytes (7,310,336 without), both overview
bands kept; the build fails past 8,000,000. 2026.11.1: 7,286,464 bytes with the worldview tables, which it gets as `packbuild.pack3
convert` gives them to `world` (`--worldviews`). Golden corpus against `world` converted the same
way (e2e, edges, 70k borders, disputed under every view, 1M uniform): 1,214,981 lookups,
1,204,862 identical, 10,119 within bound, **0 faults**. Of the 10,119, 10,109 are points exactly
on an outline (the borders and disputed sets sample on outlines; any vertex moved flips which
side they fall), 10 lie within 1 m of one, and 5 are at sea or on the 12 nmi line; of the 1M
uniform points 10 differ (0.0022% of them weighted by GHS-POP's population). The curve over other
tolerances is on #16 (400 m, the former default, was 4.76 MB with 5,343 off-outline differences up
to 345 m).

**Adaptive simplification** (`--populated-tolerance-m M`, off by default): the stretches of a
border passing through or beside a GHS-POP cell (1/30°) of at least `--population-threshold`
people per km² (default 10) are simplified to M instead (`packbuild.pack3.topology`'s
`Arcs.simplify_split`: arcs are cut where the tolerance changes, so neighbours still share every
vertex), the rest to `--tolerance-m`. The manifest's `outline` then also records
`populated_tolerance_e7`. `--check --weighted` weighs each golden point by GHS-POP's density
there, and the check reports every difference's distance from an outline and why it is within
bound (`border`, `territorial`, `sea`). The size and accuracy curve over the tolerances, uniform
and adaptive, is on #16.

### Stable feature ids

Every feature has two ids:

- `id` (string, as in schema 2): `"geonames:1275339"`, `"iso:IN-MH"`, `"pin:400001"`. Stable
  across releases while the source keeps it. It is what callers see and what the decision
  register and the curated datasets cite.
- `fid` (u64, accepted): the first 8 bytes, big-endian, of the SHA-256 of the UTF-8 `id`.
  Fixed width, so other packs refer to features with 8 bytes instead of a string, and the same
  feature in two packs of a release (`world` and `world-admin`, whose row orders differ) has the
  same `fid`. The writer fails if two features of a layer collide (none of the 367,923 ids of the
  2026.11.1 `world`, `ind` and `usa` packs do).

Rows are an internal detail of one pack file: nothing outside the pack refers to a row.

### Dependencies and versions

The manifest declares:

- `requires`: pack names this pack can't answer without (a names pack requires its location
  pack; `usa-zip` requires `usa`). Installing or opening a pack opens its `requires`, recursively,
  first.
- `fallback`: pack names consulted, in order, when this pack has no answer for a query (a
  country pack falls back to `world`; `world-admin` names nothing, it is the last resort).
  Optional: the resolver lists them, the caller decides.

Both name packs only, never versions: **all packs of a data release share its CalVer
(lockstep)**. `index-v3.json` has one `version`, and the store's and the resolver's index parsers
refuse an entry at another; the release tooling refuses `.pw` files of mixed versions. A pack's
`requires` must be found at its own version. This is what makes fid references safe without
per-reference version checks. (The engine itself still opens packs of different versions
together, as schema 2 does: a newer country pack over an older `world` answers the same in both
forms.)

### Names tables

A layer may carry a names table (#14): every name of each feature with its language, kind and
source. A location pack's own layers carry the local names (the languages of the feature's region
in the language policy, placewise-data `datasets/languages`) and English; **names packs** carry
translations and alternate names for another pack's layers. [naming.md](naming.md#names-in-local-languages)
says how a reader picks a name from them.

In a location pack, for layer `<layer>` with n rows and E entries:

| Section | dtype, shape | Meaning |
|---|---|---|
| `<layer>/names/start` | u4, (n + 1,) | row r's entries are `start[r] … start[r + 1]` |
| `<layer>/names/region` | u2, (n,) | the region whose language policy applies to row r: index into the manifest's `names.regions` |
| `<layer>/names/tag` | u2, (E,) | the language: index into the manifest's `names.tags` (BCP-47) |
| `<layer>/names/text` | u4, (E,) | the name: byte offset into `<layer>/names/strings` |
| `<layer>/names/kind` | u1, (E,) | index into the manifest's `names.kinds` |
| `<layer>/names/source` | u1, (E,) | index into the manifest's `names.sources` |
| `<layer>/names/strings` | utf8 | a NUL, then every distinct name followed by a NUL, as a layer's [strings](#strings) |

In a **names pack** the rows belong to another pack, so the table is keyed by `fid` instead of
`start` and has no `region` (the location pack's applies):

| Section | dtype, shape | Meaning |
|---|---|---|
| `<layer>/names/fid` | u8, (E,) | the feature, ascending (a feature's entries are a run, in the order below) |
| `<layer>/names/fid.fence` | u8, (⌈E / 4096⌉,) | the first `fid` of every 4,096 entries, so a range reader finds a run with one small read and one binary search inside a frame |
| `tag`, `text`, `kind`, `source`, `strings` | | as above |

**Order and display names.** A feature's entries are grouped by tag, in ascending tag index. In
each group the first entry is the tag's **display name** when its kind is `official` or `local`;
the rest follow in the build's rank order (best first). A group whose first entry is an `alias`,
`transliteration`, `former` or `abbreviation` has no display name in that tag: its names are
searched, never shown. A (feature, tag, text) triple appears once (the best kind kept), and no
text is empty or contains U+0000.

**Kinds** (`names.kinds`, in this order; a reader skips an entry whose kind it doesn't know):
`official` (the name an authority gives the place in that language), `local` (its usual name in
that language), `alias` (another name, including formal names such as Wikidata's P1448),
`transliteration` (a romanisation of a name in another script), `former`, `abbreviation`.

**Tags** are canonical BCP-47: language lower case, Script title case, REGION upper case, with
the script wherever the language is written in more than one (`zh-Hans`, `zh-Hant-HK`, `pt-MO`,
`sr-Latn`, `mn-Mong`). `und` is a name whose language no source gives (a pack's stored name, for
example); it is never a display name for a requested language, only the stored name's fallback.
A Latin-script name in another language is not English: only `en` and `en-*` entries are English.

**Manifest.** A pack with names tables has a `names` object, and the top-level `languages` the
index republishes for the resolver:

```json
{
  "languages": {"en": 21003, "fr": 812, "zh-Hans": 230},
  "names": {
    "format": 1,
    "tags": ["en", "fr", "und", "zh-Hans"],
    "kinds": ["official", "local", "alias", "transliteration", "former", "abbreviation"],
    "sources": ["cldr", "geonames", "override", "pack:world", "wikidata"],
    "regions": ["", "CN", "CN-XZ", "FR", "HK"],
    "policy": {"CN": ["zh-Hans"], "CN-XZ": ["bo", "zh-Hans"], "FR": ["fr"], "HK": ["zh-Hant-HK", "en"]},
    "layers": {"cities": {"entries": 22045}, "countries": {"entries": 1203}},
    "decisions": {"0005": "proposed", "0053": "proposed"}
  }
}
```

- `tags`: every tag of the pack's tables, ascending; `tag` indexes it. `languages` counts the
  entries per tag (display names and the rest).
- `sources`: placewise source ids (`src/placewise/sources/*.json`) or `pack:<name>` for a pack's
  own stored names, or `override` for a curated row of placewise-data `datasets/names`; every
  source but `override` and `pack:*` is also in the pack's `sources`, so it is attributed.
- `regions`: ISO 3166-1 alpha-2 or ISO 3166-2 codes, `""` (index 0) for a feature in no region
  (seas, oceans). `policy` is the language policy's local-use list for every region in `regions`
  and for each subdivision's country: a reader resolves `local` from the pack alone, with the
  data release that built it.
- `layers`: the layers with a table and their entry counts. In a names pack the layers are
  another pack's: `targets` (`{"cities": "world"}`) names that pack, and `requires` lists it.
- `decisions`: the placewise-data decision records the tables' curated rows cite, with their
  status when the pack was built (an override citing an unapproved decision is built only
  locally, never published: [naming.md](naming.md#curated-names)).

A reader joins a names pack to its target on `fid`: the location layer's `fid` (or, for a
schema-2 pack, the fid computed from its `id` as [above](#stable-feature-ids)), binary-searched in
the names table's `fid`. The location pack's entries come first, then each names pack's, in the
order the packs were opened.

A names pack may carry a **search index** for its names: the `search/*` sections of a location
pack's, except that its entries name their feature by `search/fid` (u8) and, when built against
the published target, by its row there (`search/row`, [below](#the-targets-row-in-the-names-pack)),
its `layers` are the target's, it has no `ids/`, `entry/`, `inside/` or `radius/` sections (the
target's index locates the features), and its manifest `search` object names the `target` and
the key form (`"keys": "nfkc1"`, the target's). A reader attaches it to the target's index
([search.md](search.md#names-packs)).

**Attaching costs once per session.** A reader resolves each names pack's entries to its target's
rows the first time a query needs them and keeps them, with each target layer's fid -> row map,
which every names pack on that layer shares (`IndexCache`; 0.3.0). Before, every query did both,
for every names pack: 0.4–1.1 s a query with all 217 names packs of 2026.11.1 open.

#### The target's row in the names pack

Joining needs, once per session, each names pack's whole `search/fid` and `search/layer` columns
and each target layer's `fid` (or its ids): on a range reader most of the bytes a names pack's
search sections hold, fetched before the first answer. So a names pack built against the
published target also gives each entry's row there (0.3.0):

- **Sections.** `search/row` (u2 or u4, (E,)): the target layer's row of the entry's feature, in
  the published target pack (schema 3 orders a layer's rows its own way, so the rows come from
  the `.pw`, not the schema-2 directory). Every entry has one: a names pack's index names only
  features its target has. `search/fid` stays: the names table is keyed by fid, and a reader
  checks it.
- **Width.** u2 when every target layer the names pack's entries are on has fewer than 65,536
  rows, else u4. One width per names pack, not per layer: its entries follow the key order, every
  target layer's mixed, so a width per layer would need an index of its own. Over the 217 names
  packs of 2026.11.1, 43 packs (1,182,746 entries) are u2 and 163 (6,921,596 entries, mostly
  `world-names-*` with names of `world/cities`) u4; 11 have no entries.
- **Version.** The manifest's `search` object gains `"rows": "<target name>-<version>"`, the
  exact target the rows are for. Names packs and their targets are released in lockstep
  (`requires`, CalVer), so a reader whose open target has that name and version reads the rows;
  any other target (a mixed install, a newer location pack) joins on `fid` as before. A reader
  that doesn't know `rows` ignores it, so no format flag or schema bump is needed: the field is
  additive. A names pack built without the published target (the builder's `Target` without
  `pw`) has neither.
- **Reading.** With rows, attaching reads nothing up front. An entry is read when a query
  reaches it (ranged, a frame at a time, each frame kept for the session): its layer, row and
  rank to order matches, and for a candidate its kind, name kind and fid, and the target layer's
  `fid` at that row. No target fid map is built.
- **Check.** A candidate's fid must be its row's in the target. Rows for another build of the
  same name and version would fail it; the names pack is then joined on fid for the rest of the
  session, and the answer is the join's, so a stale `rows` costs time, never a wrong place.
- **Size.** `search/row` is 16.0 MB stored over the 217 names packs (30.1 MB raw): u2 1.8 MB, u4
  14.2 MB. The names packs grow from 220.9 MB to 237.0 MB (+7.3%); every other section is
  byte-identical.
- **Range reads before the first answer** (the wasm engine, every pack opened by range reads,
  then `find("Mailand")`): with all 231 packs open, 270.4 MB before, 213.2 MB with rows (opening
  is the same 110.7 MB; the query fetches 102.4 MB instead of 159.6 MB). With one language's
  names packs (`world-names-de` and the location packs, 18 packs), 55.6 MB before, 54.0 MB with
  rows. Later queries fetch the frames their matches fall in, which the join had fetched whole:
  over three queries (Mailand, Toronto, Ber) with all packs open, 308.4 MB before and 269.2 MB
  with rows.

The schema-2 string columns `name`, `asciiname`, `aliases`, `former_names` stay as they are: the
**stored name** (`name`) is the last fallback of every lookup, and what every reader without
names tables shows. The names table is additional.

### Worldview tables

The worldview dataset (placewise-data `datasets/worldviews`, #20) compiled
(`packbuild.worldviews.tables`). Worldview data is sparse: per view, a few hundred features answer
differently. Schema 3 stores the differences, not a copy per view, so a per-request worldview costs
a lookup in a small sorted table and no memory per view (UC3). The `world` pack carries the entries
about its countries, disputed areas (`worldviews` layer) and admin-1 rows; `world-water` those
about its water bodies.

| Section | dtype, shape | Meaning |
|---|---|---|
| `worldview/assign/key` | u8, (A,) | `fid` of the feature the entry is about, ascending |
| `worldview/assign/view` | u1, (A,) | 0 de facto, k the manifest's `worldviews[k - 1]` |
| `worldview/assign/role` | u1, (A,) | an index into the manifest's `worldview_roles` |
| `worldview/assign/target` | u8, (A,) | per role: the `fid` of a feature, 0 for none, or a flag |
| `worldview/assign/decision` | u2, (A,) | index into the manifest's `decisions` (placewise-data `decisions/` ids) |
| `worldview/names/key`, `view`, `tag`, `text`, `decision` | u8, u1, u2, u4, u2 | names per view (view 0: the default): the feature, the view, the language (into `worldview_tags`), the name (into `worldview/names/strings`), the decision |
| `worldview/names/strings` | utf8 | NUL-terminated strings, offset 0 the empty string |

Roles (`worldview_roles`, in this order): `country` (target: a countries row's fid), `admin1` (an
admin-1 row's fid, a unit of `worldview_units`, or 0 for none), `admin2`, `suppress` (no country),
`demote` (the admin-1 polygon is the admin-2), `disputed` (de facto view; target 1 flagged, 0
not), `claimant` (de facto view; a countries row's fid). A new role is appended; a reader skips an
entry whose role it doesn't know and answers as de facto.

Manifest keys: `worldviews` (the view codes, sorted, without `de_facto`), `worldview_roles`,
`worldview_tags` (the languages of `worldview/names`, `en` first: `["en", "ar", "es", ...]`; a
reader without tags reads every name as English and takes the first of a feature's view, which is
the English one), `decisions`, and `worldview_units` when an entry names a unit no pack
draws: `[{"id": "iso:CN-HK", "name": "Hong Kong", "country": "iso:CN", "decision": "0005"}]`.
The engine's built-in copy is a pack with no layers, `kind` `"worldviews"`, whose manifest also
records `datasets`, the SHA-256 of each dataset file it was compiled from (the release gate
compares them with the register's checkout).

- The schema-2 `adm0_a3_xx` columns stay in the layers; the engine reads them only for a world
  the tables don't know.
- Every entry names its decision, so "every contested string traces to a decision" reads the pack
  alone, and the release gate refuses tables naming one that is not approved.
- Names follow the decision register's rules: a view may carry an official name its government
  uses for a place, never a characterising term. A country a view names otherwise has names in
  several languages (China under TW, 0051): the engine resolves them with the query's languages
  ahead of the countries layer's names tables; disputed areas and water bodies take the English.
- Maritime areas and disputed islands with their own geometry (`maritime`, `islands` layers) and
  official-boundary view packs are not built yet.

### Manifest

The `manifest` section (dtype json, raw) holds what schema 2 kept in `pack.json`, every
`layer.json`, every `grid/meta.json` and `names/names.json`, plus the new metadata:

```json
{
  "schema": 3,
  "name": "ind",
  "version": "2027.01",
  "created": "2027-01-02T00:00:00Z",
  "kind": "country",
  "covers": ["IN"],
  "requires": [],
  "fallback": ["world"],
  "sources": ["indiapost-pincode-boundary", "indiapost-pincode-directory", "naturalearth"],
  "languages": {"hi": 812, "en": 21003, "ta": 230},
  "names": {"format": 1, "tags": ["en", "hi", "ta"], "…": "…"},
  "worldviews": ["IN"],
  "worldview_roles": ["country", "admin1", "admin2", "suppress", "demote", "disputed", "claimant"],
  "decisions": ["0007"],
  "build": {"commit": "…", "lock": "…"},
  "layers": {
    "districts": {
      "kind": "polygon", "count": 838, "sources": ["indiapost-pincode-directory"], "coords": "e7",
      "fields": {"id": {"type": "str"}, "name": {"type": "str"}},
      "grid": {"cell_deg": 1.0, "rows": 32, "cols": 30, "row0": 96, "col0": 248},
      "order": "hilbert16", "priority": false, "rows_per_frame": 1024
    },
    "post_offices": {"kind": "point", "count": 100138, "pcell_level": 10, "rows_per_frame": 1024, "…": "…"}
  },
  "search": {"format": 1, "layers": ["states", "districts"], "…": "…"}
}
```

`files` is gone (the directory replaces it). `build` carries the code and lockfile commits of the
reproducible build (#15); a converted pack carries `converted_from` (`{"schema": 2}`) instead.
`caveats` (optional, also in a schema-2 `pack.json`) maps a source id of `sources` to a caveat users
must see about the data this pack holds from it, the registry source's `caveat` that ATTRIBUTION.md
prints too: COD-AB's packs holding China, Cuba, Morocco or Tajikistan carry
`{"ocha-cod-ab": "CHN, CUB, MAR and TJK: the upstream national source is not named by OCHA or FAO
…"}`.
Readers ignore keys they don't know, as before. The reader presents a schema-2 view of the
manifest to code written for directories: `pack.json` with `layers` as a list, each layer's
`layer.json` and `grid/meta.json`, and `names/names.json` from `search`.

### index-v3.json

Released clients read `index.json` and refuse a pack schema they don't know, so schema-3 packs
are listed in a separate **`index-v3.json`** (placewise-data#3). `index.json` is frozen at data
2026.11.1: every release after it publishes `index-v3.json` and `.pw` packs, with the frozen
`index.json` pointer beside them, and `packbuild.release` refuses any other `index.json`, a
`.tar.xz`, or the 2026.11.1 tag (`packbuild.frozen`, which pins the 18 assets of that release by
size and sha256).

```json
{
  "schema": 3,
  "version": "2027.01",
  "created": "2027-01-02T00:00:00Z",
  "mirrors": ["https://github.com/amolvenkataraman/placewise-data/releases/download/2027.01/"],
  "assets": {"count": 211, "budget": 800},
  "packs": {
    "world": {
      "url": "world-2027.01.pw", "sha256": "…", "size_bytes": 20300000,
      "installed_bytes": 46800000, "head_bytes": 160000, "dir_sha256": "…",
      "kind": "base", "covers": ["*"], "bbox": [-90, -180, 90, 180],
      "layers": {"countries": 258, "admin1": 4596, "cities": 172034},
      "languages": {"en": 177000},
      "worldviews": ["de_facto", "IN", "CN", "US"],
      "requires": [], "fallback": [], "sources": ["naturalearth", "geonames"]
    },
    "names-zh-asia": {
      "url": "names-zh-asia-2027.01.pw", "…": "…",
      "kind": "names", "covers": ["CN", "HK", "MO", "TW"],
      "languages": {"zh-Hans": 41000, "zh-Hant-HK": 3900},
      "requires": ["world"], "targets": {"cities": "world"}
    }
  },
  "sources": {
    "geonames": {
      "title": "GeoNames", "url": "https://www.geonames.org", "licence": "CC-BY-4.0",
      "licence_url": "https://creativecommons.org/licenses/by/4.0/",
      "credit": "GeoNames (geonames.org), CC BY 4.0.", "notice": "Changes: …"
    }
  }
}
```

Per pack, what the resolver (#21) needs without opening anything:

- `kind`: schema 2's kinds, plus `names` (a names pack), `worldview` (official-boundary views)
  and `admin` (`world-admin`);
- `covers`: ISO 3166-1 alpha-2 codes, ISO 3166-2 codes where a pack covers part of a country, or
  `["*"]`; `bbox` (south, west, north, east) for bbox regions;
- `languages`: BCP-47 tag → entry count; `worldviews`: the views it carries data for;
- `requires`, `fallback`, `targets`, `caveats`: as in the manifest;
- sizes: `size_bytes` (the download), `installed_bytes` (inflated, as the store installs it: with the
  [per-feature indexes](#per-feature-indexes) it adds), `head_bytes` (what a range
  reader fetches to open it), so `placewise data plan` shows the cost of a set before fetching;
- integrity: `sha256` of the file and `dir_sha256` of its directory.

At the top level:

- `version`: the release's CalVer; every pack in the index has it (lockstep), so entries carry no
  version of their own.
- `mirrors` (optional, #18): an ordered list of base URLs. A pack's location on a mirror is the
  base URL joined with its `url`, so any static copy of the release's files, `file://` included,
  is a mirror. Clients try the mirrors the caller or settings add first, then the index's own
  location, then these, in order ("Mirrors and the order copies are tried"); integrity comes from
  the hashes, never the host. `packbuild.release` lists the release's own GitHub page first, then
  each `--mirror`, so the index alone is enough to install from.
- `files` (optional, #48): the release's files that aren't packs but are read by a program, by name,
  each with `url`, `sha256` and `size_bytes`. One so far: `coverage-<version>.json`, the report
  behind the Sandbox's data views (per country: admin depth, names in local languages and English,
  known gaps; each source's date), which `packbuild.release_coverage` describes and makes from
  placewise-data's computed report. Readers that don't know the key ignore it, and nothing needs the
  file to answer a lookup.
- `assets`: the **release asset budget hook**. `count` is every asset of the release
  (`index-v3.json`, each schema-3 pack, SHA256SUMS, `build-manifest.json`, ATTRIBUTION, DISCLAIMER,
  `plan.json`, the coverage report and the frozen `index.json` pointer; no schema-2 archive since
  the freeze); `budget` is 800. The pack planner (#21) groups small countries and thin languages so
  `count ≤ budget`, and the release tooling fails when it isn't.
- `sources` (since data 2026.12): what to credit, by source id: exactly the ids the packs' `sources`
  lists use, sorted. Each has a `title`, `url`, `licence` (placewise's id: SPDX's, or
  `LicenseRef-…`) and `credit` (the line to show), a `licence_url` where the licence has a text
  online, and a `notice` where it requires more than the credit (Unicode's whole licence text).
  They come from the source registry (`placewise.attribution.source_records`), so a client credits
  the packs it installed without one; `packbuild.release` refuses a source the registry lacks.
  Readers that don't know the key ignore it. `placewise_store::Sources` reads it
  ([rust-api.md](rust-api.md#credits)).
- `schema` is the layout of this index (3, matching the packs it lists; accepted: index and pack
  schema move together from here on).

### Compatibility and migration

- `index.json` and the schema-2 archives are frozen at data 2026.11.1, which stays published
  unchanged; placewise 0.1.x and 0.2.x install from it. They fetch
  `https://github.com/amolvenkataraman/placewise-data/releases/latest/download/index.json` and
  resolve each pack's URL against it, so every later release uploads **the frozen pointer** as its
  `index.json`: byte for byte the same file in every release (`packbuild/frozen-index.json`,
  sha256 `988ed50e…8342`), 2026.11.1's index with each pack's URL made absolute at the 2026.11.1
  release (`https://github.com/amolvenkataraman/placewise-data/releases/download/2026.11.1/<file>`).
  An old client reading the latest release's `index.json` gets exactly the 2026.11.1 packs, sizes
  and hashes, and downloads them from 2026.11.1; it needs no setting. `packbuild.release` copies
  the pointer into every release and refuses one without it or with other bytes under its name;
  the attest workflow checks the published copy, and `python -m packbuild.frozen check` checks
  that the live latest release serves it. `packbuild.release`
  (`--packs DIR... --pw FILE...`) writes `index-v3.json`, the `.pw` packs and
  `build-manifest.json`, and refuses anything that would touch the frozen release
  (`packbuild.frozen`); a store refuses a schema-3 entry in an `index.json` and anything but
  schema 3 in an `index-v3.json`.
- `packbuild.pack3` converts a schema-2 directory into a schema-3 file
  (`python -m packbuild.pack3 convert DIR... --out OUT`): Hilbert order with the old order as
  `priority`, every row reference remapped, NUL-terminated strings, `fid`, `pcell/start`, and the
  manifest. The bytes are laid out by `placewise-packwrite` (a build-side crate: it links C zstd
  for level-19 compression and dictionary training, so it stays off the wasm path), reached from
  Python as `placewise._core.write_pw`. The golden diff (#2) across the two forms of every
  2026.11.1 pack is empty ([Measurements](#measurements)).
- Readers open either form: `open_pack` and `Geocoder(packs=[...])` take a directory or a `.pw`
  file, and `placewise.packs.reader.open_remote(fetch, size)` opens a `.pw` by range through a
  host-supplied `fetch(offset, length)`; the core crates have no HTTP client. The store installs
  schema-3 packs from `index-v3.json` and schema 1 and 2 archives from `index.json`, and a client
  that finds an `index-v3.json` beside `index.json` uses it.
- Within schema 3, adding a section, a manifest key or an index key is not a schema change:
  readers ignore what they don't know. Changing the meaning or layout of anything above is.

### Measurements

The 2026.11.1 packs and `ind-2026.12`, converted from schema 2 (`python -m packbuild.pack3`, zstd
level 19, 16 threads: 44 s for all fifteen), on one x86-64 desktop:

| Pack | schema-2 dir | `.tar.xz` | `.pw` | inflated | `head_bytes` |
|---|---|---|---|---|---|
| world | 49.7 MB | 14.3 MB | 21.2 MB | 49.7 MB | 174 KB |
| can | 91.3 | 23.3 | 43.6 | 91.7 | 69 KB |
| ind | 70.3 | 17.9 | 31.5 | 75.6 | 114 KB |
| usa | 71.6 | 29.2 | 36.4 | 71.4 | 86 KB |
| usa-zip | 54.4 | 25.8 | 28.2 | 54.2 | 42 KB |
| world-postal | 58.7 | 9.8 | 24.7 | 76.8 | 247 KB |
| all fourteen 2026.11.1 packs | 672.5 MB | 238.1 MB | **307.7 MB** | 696.7 MB | 1.1 MB |
| ind-2026.12 | | | 30.4 MB | 72.9 MB | |

The `.pw` is 1.29× the `.tar.xz` (the spike estimated 1.27–1.41×) and 0.46× the installed
schema-2 directory. `world-postal` and `ind` grow inflated: their id templates' `repeat` rows
are exceptions now ([Spatial order](#spatial-order)).

- **Golden diff** (`python -m placewise.tools.golden diff`): the 1,326,079 queries of the
  2026.11.1 corpus (lookups, borders, disputed areas, search) over all fourteen packs as
  schema-2 directories and as `.pw` files: **0 differences**. The same over `world` and
  `ind-2026.12`: 0 differences.
- **Open and memory** (`benchmarks/bench.py --sizes-only`, a fresh process: open, one lookup,
  one search; peak RSS): `world` alone opens in 0.10 s, peak 165 MB compressed and 141 MB inflated
  against 120 MB for the directory; all packs, peak 971 MB compressed, 614 MB inflated, 530 MB
  for the directories. The compressed form holds the sections the engine reads whole decoded on
  the heap, where the other two map the file.
- **Range reads** (`benchmarks/range_read.py`, `world.pw` over HTTP Range from a local server,
  300 lookups near cities, each the country and admin1 containing the point and the nearest
  city, every answer equal to the mapped file's): opening is 1 request of 176 KB. Cold (a fresh
  reader per lookup, opening included): 17 requests and 452 KB per lookup on average (p95 22 and
  647 KB). Warm (one reader, frame cache kept): 1.07 requests and 32 KB per lookup (p95 5 and
  145 KB). Prefetching the index sections at open (577 KB for `world`, over the 512 KB default
  threshold, so opted into here) makes a cold lookup 9 requests and 977 KB, and a warm one 0.97
  requests and 31 KB.
- **Prebuilt indexes** ([Prebuilt indexes](#prebuilt-indexes); 2026-12-16, the fourteen
  2026.11.1 packs with and without them, `python -m packbuild.pack3 prebuilt`: 4 minutes at 8
  threads, on a desktop shared with other jobs at a load of 35 to 50, so every timing is the best
  of interleaved runs):
  - golden diff: the 1,326,079 queries answer byte for byte the same with them, without them, and
    from the code before them;
  - a fresh process's open and first lookup (Paris), wall and CPU seconds: compressed 5.05 / 4.47
    without, **2.52 / 2.36** with; inflated 2.68 / 2.84 without, **1.12 / 1.27** with. Peak
    resident 700 MB to 621 MB compressed, 711 MB to 557 MB inflated;
  - 20,000 lookups once warm: the same speed (the same trees); four processes' PSS 6.11 GB to
    6.03 GB compressed, 5.16 GB to 5.02 GB inflated: the trees were not most of it
    (docs/use-cases.md);
  - what is left of the cold start, compressed: decoding whole column and string sections (40% of
    it), the parks' names folded in Python (20%), the postcode and notable-place layers set up.

### Why not FlatBuffers, Arrow IPC or PMTiles

The data is flat typed arrays plus offsets. FlatBuffers adds code generation; Arrow IPC adds
`pyarrow` or arrow-rs (binary size on mobile and wasm) for record batches we don't need; PMTiles
is a tile container, and our lookups are not tile-shaped. A 64-byte header, a fixed-size directory
and independent zstd frames are a few hundred lines of Rust with no dependency beyond a zstd
decoder.

## Schema 2

Design goals, in order: **fast to open** (memory-mapped, no parsing at start-up), **small**, **simple**
(numpy's own `.npy` files and JSON, nothing custom where a standard exists), **verifiable**
(every file checksummed) and **attributable** (every layer names its sources).

### On disk

A pack is a directory named `<name>-<version>`, e.g. `world-2026.11/`:

```
world-2026.11/
├─ pack.json                  # manifest (below)
├─ countries/                 # one directory per layer
│  ├─ layer.json
│  ├─ strings.bin  strings.idx.npy
│  ├─ geom/...                # polygon layers only
│  ├─ grid/...                # polygon layers only
│  └─ col/<field>.npy         # one file per property column
└─ cities/ ...
```

Every array is a standard `.npy` file (NumPy format 1.0 or 2.0), little-endian, C order, so it can
be opened with `numpy.load(path, mmap_mode="r")` and costs nothing until touched.

### pack.json

```json
{
  "schema": 1,
  "name": "world",
  "version": "2026.11",
  "created": "2026-11-17T00:00:00Z",
  "layers": ["countries", "admin1", "cities", "airports"],
  "sources": ["naturalearth", "geonames", "ourairports"],
  "files": {"countries/layer.json": {"sha256": "…", "size": 1234}, "…": {}}
}
```

- `schema`: this document's version. A reader refuses packs whose schema it doesn't know.
- `name`: `[a-z0-9][a-z0-9_-]*` (it becomes a directory name; layer names follow the same rule,
  field names `[A-Za-z_][A-Za-z0-9_]*`). A country pack is named by the country's lower-case
  ISO 3166-1 alpha-3 code; a pack carrying share-alike sources (ODbL, CC BY-SA) ends in `-sa`, and
  no other pack may carry them (checked at release).
- `version`: CalVer `YYYY.MM` with MM 01–12, optionally `.N` (N ≥ 1, no leading zero) for
  re-releases in the same month.
- `sources`: attribution source ids (`placewise.constants.licences`); each must also appear in a
  layer's `sources`.
- `files`: every other file in the pack, keyed by its POSIX path relative to the pack directory,
  with its SHA-256 and size; the store verifies them after
  download and `placewise verify` re-checks them.

### layer.json

```json
{
  "name": "countries",
  "kind": "polygon",
  "count": 258,
  "sources": ["naturalearth"],
  "fields": {
    "id":   {"type": "str"},
    "name": {"type": "str"},
    "iso2": {"type": "str"},
    "population": {"type": "i8"},
    "tier": {"type": "i1", "null": -1}
  },
  "coords": "e7"
}
```

- `kind` is `point` or `polygon` (`line` arrives with the line engine in a later schema).
- `count` is the number of features `n`. Every column has exactly `n` rows.
- Every layer has `id` and `name` string fields. `id` is stable across releases
  (`"geonames:6167865"`, `"wikidata:Q16"`, `"iso:CA"`), stored or derived (below).
- Field types: `str`, `i1 i2 i4 i8`, `u1 u2 u4`, `f4 f8`, `bool`. Integer fields may name a `null`
  sentinel; float nulls are NaN; a `str` null is the empty string.
- `coords` is `e7` (int32 degrees × 10⁷, ~1 cm, as in Google location history exports) for every coordinate array,
  rounded half to even.

### Columns

- Numeric field `f`: `col/f.npy`, shape `(n,)`, dtype from `type`.
- String field `f`: `col/f.npy` is `int32` indexes into the layer's **string table**.
- String table: `strings.bin` is all distinct strings of the layer, UTF-8, concatenated;
  `strings.idx.npy` (int64, length `m + 1`) holds byte offsets, so string `k` is
  `strings.bin[idx[k]:idx[k+1]]`. Index 0 is always the empty string. Strings are deduplicated, and one table
  serves every `str` column of the layer. Ids are never empty.

#### Derived ids

A layer whose ids follow from its other string fields may leave the `id` column out: its
`fields.id` then carries a **template** and readers build each id from the row. GeoNames
postcodes are `postal:<country>:<code without spaces or hyphens>`, then `:2`, `:3` ... for the
code's other points; stored, those strings were a third of the world-postal pack.

```json
"id": {"type": "str", "template": "postal:{country}:{name:compact}", "repeat": ":{n}", "exceptions": 0}
```

- `template`: literal text (no `{` or `}`) with placeholders `{field}` or `{field:transform}`,
  each a `str` field of the same layer other than `id`, stored as usual. The placeholder is the
  row's value of the field (`""` for null), transformed by `compact` (spaces and hyphens removed)
  or `tail` (the text after the last `:`, all of it when there is none). A template may have no
  placeholder at all (with `repeat`, that numbers the rows).
- `repeat` (optional): appended to the n-th row, n ≥ 2, counting rows in order, whose placeholder
  fields hold the same values (before transforms) as an earlier row's; `{n}`, which it holds
  exactly once, is replaced by n in decimal. The first such row gets nothing.
- `exceptions`: how many rows don't take the template's id. They are listed in
  `col/id.except_rows.npy` (int32, ascending row numbers) with their ids in
  `col/id.except_ids.npy` (int32, indexes into the string table, like a string column's); both
  files are absent when it is 0. A row listed there has that id whatever the template gives.

Readers answer every id question exactly as if the column were stored: the same strings, still
unique and non-empty, and the name index's `ids/<layer>.npy` order is the same. Writers verify the
template against the real ids, store the rows it misses as exceptions, and store the column as
usual when it would miss more than half of them. Layers that store their ids have `fields.id` =
`{"type": "str"}` and `col/id.npy`.

### Point layers

`geom/lat.npy` and `geom/lon.npy`: int32 e7, shape `(n,)`. Points may carry a `radius_m` (f4)
column for things known by a centre and a size.

### Polygon layers

Each feature is one or more polygons; each polygon is an outer ring plus holes. Coordinates are
flattened, with offset arrays in the style of GeoArrow:

| File | dtype | Shape | Meaning |
|---|---|---|---|
| `geom/lat.npy`, `geom/lon.npy` | int32 e7 | `(v,)` | all vertices of all rings; rings are closed implicitly (first vertex not repeated) |
| `geom/ring.npy` | int64 | `(r + 1,)` | vertex offset of each ring |
| `geom/part.npy` | int64 | `(p + 1,)` | ring offset of each polygon (first ring is the outer one) |
| `geom/feature.npy` | int64 | `(n + 1,)` | polygon offset of each feature |
| `geom/bbox.npy` | int32 e7 | `(n, 4)` | south, west, north, east per feature; west > east crosses the antimeridian |

Point-in-polygon uses the even-odd rule across all rings of a feature, so ring orientation doesn't
matter to readers (builders still write outer rings counter-clockwise, holes clockwise, as GeoJSON
does). Containment is planar in (lat, lon) degrees and **exact**: a reader rounds the query point
to e7 (half to even) as the vertices were, then tests it in integer arithmetic. An edge
(ya, xa)→(yb, xb) counts for point (y, x) when min(ya, yb) ≤ y < max(ya, yb) and its crossing lies
strictly east of x, that is when (x − xa)(yb − ya) < (y − ya)(xb − xa) for yb > ya (the inequality
reversed for yb < ya); every product fits a signed 64-bit integer. So a point on an edge shared by
two features lies in exactly one of them (the one east of a north–south edge, north of an
east–west one), and every platform gives the same answer. Features crossing the antimeridian are split at
±180 (RFC 7946 §3.1.9); an edge may span more than 180° of longitude only along a parallel from +180
to −180. A feature's bbox west/east is the shortest longitude range covering all its parts.

#### Grid index

A regular grid of `cell_deg` degrees answers "which features might contain this point" without
looking at geometry. `items` lists, ascending, every feature that may contain a point of the cell:
at least those whose boundary touches the cell or that cover it (builders may also include features
whose bbox merely touches it). `inside[c]` is f when f wholly covers cell c (its four corners are
inside f and no edge of f touches the closed cell, so a cell in a hole is not covered) and every
earlier candidate misses c entirely; otherwise −1. It gives the first-match answer and must not be
used for `query_all`.

| File | dtype | Shape | Meaning |
|---|---|---|---|
| `grid/meta.json` | — | — | `{"cell_deg": 0.25, "rows": 230, "cols": 470, "row0": 430, "col0": 140}`: the rectangle of cells stored (below) |
| `grid/cell.npy` | int64 | `(rows * cols + 1,)` | offsets into `items` per cell |
| `grid/items.npy` | int32 | `(k,)` | candidate feature indexes, ascending within each cell |
| `grid/inside.npy` | int32 | `(rows * cols,)` | feature that wholly covers the cell, or −1 |

The cells are those of the **world grid** of `cell_deg`: R = ceil(180 / cell_deg) rows from −90°
and C = ceil(360 / cell_deg) columns from −180°. A point's world row is floor((lat + 90) /
cell_deg) clamped to [0, R − 1], likewise its column in [0, C − 1], so a point on a cell edge
belongs to the cell to its north-east and lat 90 / lon 180 fall in the last row or column (180 is
not wrapped to −180).

A grid stores only the rectangle of world cells that hold a candidate: `rows` rows from world row
`row0` and `cols` columns from world column `col0`, going east and wrapping past the antimeridian
(column `(col0 + j) mod C`), so a layer of one country doesn't pay for the whole world's empty
cells (a 0.25° world grid is 12 MB). Stored cell k = r × cols + j is world row `row0 + r`, world
column `(col0 + j) mod C`. A point lies on the grid when 0 ≤ world row − row0 < rows and (world
column − col0) mod C < cols; a point off the grid has no candidates, and lies in no feature. A
layer with no features has `rows` = `cols` = 0. Builders cut the grid to the narrowest such
rectangle (columns: leaving out the widest run of empty columns round the world); a world-wide
layer keeps the whole world (`row0` = `col0` = 0).

**Schema history.** Schema 2 (2026-11) introduced cut grids and derived ids (a layer may leave
out `col/id.npy`): `row0` / `col0` are required reading, so a schema-1 reader would misread a schema-2 pack and must refuse it (it does: it checks
`pack.json`'s `schema`). Schema-1 packs have no `row0` / `col0` and `rows` = R, `cols` = C; current
readers accept schemas 1 and 2 and take `row0` = `col0` = 0 when the fields are absent, which is
the same grid. Writers produce schema 2. The index layout (`index.json` `schema`) is unchanged at 1,
so older placewise versions can still read the index and report that a pack needs an upgrade.

Features earlier in the layer win when several contain a point; builders order features so the
most specific comes first when that matters.

### Name index

A pack may carry a **name index** for forward search (name in, place out) in the reserved
directory `names/` (no layer may be called `names`; it is not listed in `pack.json`'s `layers`,
but its files are in `files` like every other). Readers that don't know it ignore it. It is built
from the pack's own layers (`packbuild/names.py`, specs per pack in `packbuild/name_specs.py`).

```
names/
├─ names.json
├─ name_keys.bin  name_keys.idx.npy  name_start.npy    # names, aliases, abbreviations
├─ code_keys.bin  code_keys.idx.npy  code_start.npy    # codes: matched exactly only
├─ layer.npy  row.npy  kind.npy  rank.npy  name_kind.npy   # one row per entry
├─ entry/<layer>.npy   ids/<layer>.npy                 # per indexed layer
├─ inside/<layer>.npy  radius/<layer>.npy              # per indexed polygon layer
└─ trigram_codes.npy  trigram_start.npy  trigram_counts.npy  trigram_repeats.npy
   trigram_postings.bin                                # fuzzy matching (optional)
```

`names.json`: `{"format": 1, "layers": [...], "kinds": [...], "name_kinds": [...], "entries": E,
"names": Kn, "codes": Kc}`. `layers` are the indexed layers (an entry's `layer` indexes it),
`kinds` the place kinds (`PlaceKind` values) an entry's `kind` indexes, `name_kinds` = official,
alias, former, abbreviation, code (an entry's `name_kind` indexes it). An optional `"keys"` names
the form the keys were made with (`docs/search.md`, "Keys"); absent, as in every pack so far, it is
`"latin1"`, the one described below. A reader refuses a form it doesn't know.

**Entries** are one per (normalised text, feature): `layer` (u1, or u2 past 256 layers), `row`
(i4), `kind` (u1), `rank` (f4, the feature's prior prominence in [0, 1]: population, area, tier,
fame) and `name_kind` (u1). Name entries come first, sorted by key, then rank descending, then
layer and row; code entries follow, sorted the same way. A (text, feature) pair appears once,
with its most official name kind.

**Keys.** Names are normalised with `placewise.constants._keys.city_key` (lower case, accents and
dots dropped, `&` as "and", hyphens and space runs as one space, St/Ft/Mt spelled out), codes with
`key` (the same without the St/Ft/Mt expansion). Each table (`name_`, `code_`) holds its distinct
keys in ascending UTF-8 byte order (= code point order): `*_keys.bin` is their UTF-8 bytes
concatenated, `*_keys.idx.npy` (int32, K + 1) their byte offsets, and `*_start.npy` (int32,
K + 1) each key's entry range: key k's entries are `start[k]:start[k + 1]`. Exact lookup is a
binary search; prefix lookup is the range from the prefix to the prefix followed by byte 0xFF.

**Ids.** Every row of every indexed layer can be found by its `id`: `ids/<layer>.npy` (int32,
the layer's count) lists the layer's rows in ascending id order (code point order), and
`entry/<layer>.npy` (int32, the layer's count) gives each row's most official entry (−1 when it
has none), whose kind and rank an id match reports.

**Inside points.** `inside/<layer>.npy` (int32 e7, shape (n, 2): lat, lon) is a point inside
each feature of an indexed polygon layer (the layer's label point when the builder gave one and
it is inside, else the middle of the widest inside stretch of a few parallels across the
feature's largest polygon), checked with the even-odd test after rounding; `radius/<layer>.npy`
(f4, km) is the distance from it to the feature's farthest vertex. Point layers need neither:
their point is the feature, and their radius comes from a `radius_km` or `radius_m` column, else
a disc of 2,000 people per km² for a `population` column (0.5 to 40 km), else 1 km.

**Fuzzy matching** reads padded character trigram postings over the name keys: each key (as
code points, with one space added before and after) holds the trigrams starting at each of its
characters, " to", "tor" ... "to " for "toronto", and a trigram's posting lists the name keys
(numbers into `name_keys`, ascending) holding it. A trigram's code is its three code points, 21
bits each, the first highest (`(a << 42) | (b << 21) | c`).

- `trigram_codes.npy` (u8, T): the distinct trigram codes, ascending.
- `trigram_counts.npy` (i4, T): how many keys each trigram's posting lists.
- `trigram_start.npy` (u4, T + 1; i8 should the postings pass 4 GiB): each posting's byte range
  in `trigram_postings.bin`: trigram t's is `start[t]:start[t + 1]`.
- `trigram_postings.bin`: every posting, in trigram order, as its first key number and then the
  differences between consecutive key numbers, each a varint (7 bits per byte, low bits first,
  the high bit set on every byte but a number's last).
- `trigram_repeats.npy` (i4, shape (r, 2): key, distinct trigrams): the keys holding a trigram
  more than once ("banana"); every other key holds as many distinct trigrams as it has characters.

The postings add about a third to the name index (all of it for very small packs). The files are
optional: readers build the same postings in memory on the first fuzzy lookup when a pack written
before them lacks them (a few hundred ms per pack of a couple of hundred thousand keys).

### Distribution

A release publishes, per pack, `<name>-<version>.tar.xz` (the directory, compressed with the
standard library's `tarfile`/`lzma`; LZMA2 preset 9 with lc=0, lp=2, pb=2, which suits the int32
arrays and any xz decoder reads) and one `index.json` for all packs:

```json
{
  "schema": 1,
  "packs": {
    "world": {"version": "2026.11", "schema": 1, "url": "world-2026.11.tar.xz",
              "sha256": "…", "size_bytes": 123, "sources": ["naturalearth", "geonames"],
              "kind": "base", "covers": ["*"], "requires": [],
              "installed_bytes": 456, "archive_bytes": 123},
    "usa-zip": {"version": "2026.11", "…": "…",
                "kind": "postal", "covers": ["US"], "requires": ["usa"]}
  }
}
```

Relative `url`s resolve against the index's own URL, so a mirror is a copy of the directory. An
optional top-level `mirrors` list names base URLs of such copies (#18). For each pack the store tries,
in order, the same relative `url` on each mirror the caller adds, then its own `url`, then the same
relative `url` on each index mirror, and installs from the first that sends the bytes the index
names; a copy that fails or sends other bytes is passed over (below, "Mirrors and the order copies
are tried"). Integrity comes from the hashes, never the host. Each
entry is `PackInfo.to_dict()` minus `name` (it's the key), plus `url`, plus what the pack covers,
which tells the store which pack serves which point (auto mode, `placewise data status`):

#### Index

- `kind`: what the pack adds. `base` (the world pack), `country` (one country in depth:
  municipality, county, metro area, postal code), `parks`, `water`, `notable`, `postal` (postal
  areas split out of a country pack), `towns` (town and city outlines where no country pack names
  places: `world-towns`), `other`.
- `covers`: the ISO 3166-1 alpha-2 codes of the countries it has data for, sorted, or `["*"]` for
  world-wide data.
- `requires`: packs that must be installed with it (`usa-zip` needs `usa`); installing a pack
  installs these first.
- `installed_bytes`: the unpacked pack's size on disk (its files, pack.json included);
  `archive_bytes`: the download, the same as `size_bytes` (kept for readers of older indexes).

`packbuild/release.py` writes them from each pack's `pack.json`: a pack.json may carry `kind`,
`covers` and `requires` itself (same meaning); otherwise they come from the pack's name, so a
reader of an older index or pack derives the same values. The name rules (`placewise-store`'s `Coverage`, `placewise.store.coverage` in Python):
`world` is `base` world-wide; a lower-case alpha-3 country code alone (`usa`, also the older
alpha-2 names `us`, `ca`, `in`) is `country` for that country; `<country>-<suffix>` and
`world-<suffix>` cover that country or the world with the suffix's kind (`parks`, `parks-local`:
parks; `water`; `notable`; `zip`, `postal`, `postcodes`: postal, requiring the country pack;
`towns`); a trailing `-sa` (share-alike) is ignored; a group of countries (`eur-parks`,
`constants.packs.MULTI_COUNTRY_REGIONS`) gets its kind from the suffix but its `covers` only from
pack.json; failing that, the layers decide (`parks_*` and `park_points`: parks; `marine`, `lakes`,
`rivers`: water; `notable`; `zcta`, `postal`: postal; `towns`), else
`other`. Readers ignore fields they don't know, so these additions keep index schema 1. The archive holds one
top-level directory `<name>-<version>/` with only regular files and directories. The store downloads to a temporary file, checks the archive's
SHA-256, unpacks to a temporary directory (refusing absolute paths, `..` and links), checks every
file in `pack.json`, then renames the directory into place, so a pack is either fully there or
not there at all. Older versions stay until `placewise data prune`. All of this is the
`placewise-store` crate's, which has no network code: an application hands it a `Fetcher` (a URL in,
a byte stream out), and Python's `placewise.store` hands it urllib. Changes to the data directory
happen under its lock, a `.lock` file created exclusively (stale after 5 minutes untouched); on
Windows, where a file another handle has open can't be replaced or renamed for a moment, renames
are retried briefly and a lock file still being deleted counts as held.

#### Mirrors and the order copies are tried

A mirror is any static copy of a release's files: an HTTP(S) base URL, a `file://` URL or, where a
person configures one, a plain local directory (turned into a `file://` URL). A pack's path on a
mirror is the mirror's base joined with the index's relative `url` (`<name>-<version>.pw`, or
`.tar.xz` for schema 2), exactly as on the primary, so copying the release directory makes a
mirror. A mirror named by its index (`…/index.json`) has its packs beside it. The same holds for
`index-v3.json` and its `mirrors`.

Where the mirrors come from, in the order a pack is tried:

1. the caller's: `Store(mirrors=[...])` in Python, `--mirror` on `placewise data install`, `update`
   and `list`, `InstallOptions::extra_mirrors` in Rust;
2. the settings': `data.mirrors` in `placewise.toml`, or `PLACEWISE_DATA_MIRRORS` (comma-separated);
3. the index's own `url` for the pack (the primary, GitHub Releases for official data);
4. the index's `mirrors`, in order.

Mirrors someone chose come first: they are a decision of the person running placewise (a local
copy, a cache near them, a host that isn't throttled), and trying a slow or blocked primary first
would cost every pack a failed request. The cached index keeps each pack's relative `href` beside
its absolute `url`, so the same copies are tried from it. The index's `mirrors` are the publisher's
fallbacks for its own URL, so they follow it. The index itself is read from `data.index_url` first and from the
caller's and settings' mirrors (1 and 2) only when that fails, because the index says which release
is current and carries the hashes everything else is checked against.

Every download, from any host, is checked against the index's `size_bytes` and `sha256` (a stream
is cut off a little past the size). A network error, an HTTP error, a missing file or a size or
hash mismatch moves on to the next copy; the install fails only once every copy has failed, with
one error naming each place tried and why. A range reader (`placewise.packs.reader.open_remote`,
the wasm build's fetch callback) reads from whichever copy its fetch function names: a mirror that
answers HTTP `Range` requests, or a `file://` copy, serves it as well as the primary, and every
frame is checked against the directory, the directory against `dir_sha256`.

### Compatibility

- Adding a layer, a field or a file is not a schema change: readers ignore what they don't know.
- Changing the meaning or layout of anything above is: bump `schema`.
