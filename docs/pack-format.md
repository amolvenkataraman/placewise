# Pack format

A **pack** is a versioned bundle of geographic data that placewise downloads on demand: `world`,
`usa`, `can`, `ind` and so on (a country pack is named by the country's lower-case ISO 3166-1
alpha-3 code). This document is the contract between the code that builds packs (`packbuild/`), the
code that stores them (`placewise-store`, `placewise.store`) and the code that reads them
(`placewise-pack`, `placewise.packs`). A reader in another language should be implementable from
this page alone.

This page describes **schema 3**: one range-readable file per pack, `<name>-<version>.pw`, listed in
`index-v3.json`. Packs up to data release 2026.11.1 are in [schema 2](pack-format-schema2.md), a
directory of `.npy` and JSON files listed in `index.json`, which is frozen at that release
([Compatibility and migration](#compatibility-and-migration)). Readers open both and answer the same
from both.

## Schema 3

### Goals

Fast to open, small, simple, verifiable and attributable, in that order, as in schema 2. The four
[use cases](use-cases.md) add:

- **one file per pack**, verifiable with one hash. That file is the only asset published for
  the pack ([Distribution](#distribution));
- **range-readable**: a phone or a browser opens a pack with one HTTP request and answers a
  lookup with a few more, fetching only the bytes it needs (UC2, UC4);
- **zero-copy where it matters**: an installed pack can be memory-mapped and its arrays read in
  place (UC1, UC3);
- **open from memory**: a pack compiled into an app (`&'static [u8]`) or held in a buffer
  (wasm, no `mmap`) is read the same way as a file;
- **packs that reference each other**: names packs and worldview packs point at features of
  location packs by stable id, and a pack declares what it needs (`requires`) and what may answer
  when it can't (`fallback`), so the resolver computes a minimal pack set.

The arrays are schema 2's, with the same dtypes and meanings. What differs is where the bytes
live, their order, and the tables added for names and worldviews.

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
| 10 | 2 | `flags` | bit 0: *inflated* (every section is raw; see [Installed form](#installed-form)). Other bits are 0; a reader refuses a pack with an unknown bit set |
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

`dtype`: `0` u1, `1` i1, `2` u2, `3` i2, `4` u4, `5` i4, `6` u8, `7` i8, `8` f4, `9` f8, `10` bool
(one byte, 0 or 1), `11` utf8 (a byte blob of UTF-8 text), `12` json (one UTF-8 JSON document), `13`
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
  offset arrays shrink by about a third.
- **with a dictionary** (`3`, `4`): as `1` and `2`, but every frame is compressed against a zstd
  dictionary. The dictionary is a section of its own, named `dict/<kind>` (dtype bytes, codec 0),
  and the entry's `dict` field points at it. The writer trains one dictionary per section kind
  (`col/*` of one dtype, `strings`, `names/strings`, polygon coordinates, ...), not per section.
  Dictionary sections are placed with the index sections, so a range reader gets them in the
  prefetch. `ruzstd` decodes with dictionaries too. They help small frames, which have little
  history of their own to match against.

A writer stores a section raw when compression doesn't save at least 10% of it. It tries codec 2
on integer sections, and codecs 3 and 4 where a dictionary for the section's kind exists. It
keeps the smallest, provided it is at least 5% smaller than codec 1. The reader takes every size
from the directory, so changing one never changes the schema. `packbuild` writes:

| Parameter | Value |
|---|---|
| Row-aligned sections (columns, `fid`, point coordinates) | row groups of 1,024 rows, interleaved |
| Polygon coordinates, finer overview bands, search index | 64 KiB frames |
| Sections only ever read whole (dictionaries, the coarsest overview band) | one frame |
| Every other section | 16 KiB frames |
| zstd level | 19 (the build is offline; decode speed doesn't depend on it) |
| Frame hash | 16 bytes of SHA-256 |

Smaller frames fetch fewer bytes per lookup and grow the directory; these sizes balance the two.

#### Row groups

Columns are stored one section per field, so bulk work and the inflated form read them as plain
arrays. But one feature's answer needs a value from every column, and per-column frames would make
that a request per column. So a layer's **row-aligned sections** (`col/*`, `fid`, and a point
layer's `geom/lat` and `geom/lon`) are cut at the same rows, every `rows_per_frame` rows (1,024),
and their frames are **interleaved** in the file: rows 0–1,023 of every column, then rows
1,024–2,047 of every column, and so on. A feature's whole row is then one contiguous byte range: one
request. The layer's manifest entry gives `rows_per_frame`; each section's `frame_bytes` is
`rows_per_frame` times its row size. The inflated form de-interleaves them back into contiguous raw
sections.

#### Integrity

- The index lists each pack's SHA-256 and size (whole file) and its `dir_sha256`.
- `dir_sha256` in the header covers the directory; the directory holds each section's SHA-256
  (raw bytes) and each frame's truncated SHA-256 (compressed bytes).
- So a range reader that trusts the index checks the directory it fetched against
  `dir_sha256`, and every frame it fetches against the directory, without ever downloading the
  whole file: integrity never depends on which mirror served the bytes.
- An installer checks the whole file's SHA-256, then may re-check each section's raw SHA-256
  (`placewise verify`), which is the same in the compressed and inflated forms.
- Frame hashes are truncated to 16 bytes (128 bits), which is plenty against corruption and
  tampering of one frame, and keeps the directory small.

### Distribution

A release publishes **exactly one asset per pack**: the compressed `.pw`, in independent zstd
frames. The same file serves a full install, a range reader and a mirror. Being seekable costs
size: over the fourteen 2026.11.1 packs it is 1.29 times the `.tar.xz`, and 0.46 times the
unpacked directory ([benchmarks.md](benchmarks.md#pack-sizes)).

### Installed form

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

### The storage policy

One component decides the form, the store's **storage policy**: `StoragePolicy` in the
`placewise-store` crate, a default form and per-pack overrides. Its install pipeline downloads the
`.pw`, checks its size and SHA-256, opens it with placewise-pack's reader and hashes every section
(and frame) against the directory, then asks the policy how to keep it: as published, or inflated
into a new file. Only then is it renamed into place as `packs/<name>-<version>.pw`, so a pack is
either fully there and verified, or not there at all. The resolver chooses *which* packs a caller
needs, and the storage policy *how* each is kept. The reader handles both forms whatever was chosen.
Set it in `placewise.toml`, or with `PLACEWISE_DATA_STORAGE` and `PLACEWISE_DATA_STORAGE_PACKS`:

```toml
[data]
storage = "compressed"                 # or "inflated"; the default for every schema-3 pack
storage_packs = ["world:inflated"]     # per pack, "name:form", overriding it
```

**The default is `compressed`**, the published bytes, on every platform: the smallest install and
no install-time work. It costs memory once every layer is in use, so a server running all packs in
many processes may prefer `inflated`. A browser has no install and reads the published file.
`placewise data verify` re-hashes every section in either form.

**Prebuilt indexes are raw in both forms** ([Prebuilt indexes](#prebuilt-indexes)). Compressed,
every process would decode them at its first lookup and hold its own copy. Raw, they are read in
place from the map and shared. A pack that has to stay small (`world-admin`) leaves them out, and
its reader builds the trees it needs on first use.

### Opening

The reader is built on a byte-source abstraction (the cross-compile rules: no filesystem in core
crates). Four sources, one code path:

| Source | Raw sections | zstd sections | Use |
|---|---|---|---|
| file, `mmap` | borrowed from the map, zero-copy | frames decoded on first touch, cached | UC1, UC3, desktop UC2 |
| `&'static [u8]` | borrowed, zero-copy | decoded on first touch, cached | a bundled `world-admin` |
| owned buffer (`Vec<u8>`, `Bytes`, a JS `ArrayBuffer`) | borrowed from the buffer | decoded on first touch, cached | wasm with a whole pack fetched |
| range reader (`read_at(offset, len)`; HTTP Range, a mobile app's own fetcher) | fetched per frame-sized block, cached | fetched per frame, cached | wasm and mobile without install (UC2, UC4) |

- **Opening** reads `head_bytes` from offset 0 (the index gives it; a reader without the index reads
  64 KiB and reads again if the directory or manifest is longer), checks the header and directory,
  and parses the manifest. Nothing else is read until a query needs it. On a range source that is
  exactly one request.
- **Alignment.** Zero-copy needs the buffer's start 64-byte aligned (8-byte aligned is enough for
  every dtype; 64 is for SIMD). `include_bytes!` gives no alignment, so a bundled pack is wrapped
  in a `#[repr(C, align(64))]` struct (the crate provides a macro); a reader handed a misaligned
  buffer copies the raw sections it touches instead of failing.
- **Range reads.** A query asks for element ranges of sections; the reader turns them into frame
  numbers, drops those it has cached, coalesces neighbouring frames into one request, fetches all of
  a step's requests together, and checks each frame's hash (`Options::verify_frames`, on for range
  readers; an installed file was hashed whole at install). Raw sections on a range source are
  fetched in aligned blocks (`RangeSource`: 16 KiB by default; the Python binding's `Pack.remote`
  uses 4 KiB), and contiguous blocks are fetched in one request. No `mmap`, threads or filesystem
  are needed, so the same code runs on `wasm32-unknown-unknown`.
- **Cache.** A per-pack LRU of decoded frames, bounded in bytes (default 32 MiB,
  `Options::frame_cache_bytes`), so a long session on a phone or in a tab stays inside its memory
  budget. An installed (memory-mapped) pack's cache is 8 MiB (`INSTALLED_FRAME_CACHE`). Its
  frames are only passed through, and the map drops the pages of frames it has decoded. A
  section the engine reads whole (a column it indexes) is decoded once and kept for the pack's
  life. A polygon layer's coordinates are not read whole: each feature's vertices are read from
  the frames that hold them, and only the features a query tests keep a decoded copy. A names
  table's strings and arrays are read a frame at a time too (`Container::lazy`), each frame
  decoded on first use and kept: lookups around one city read a few of the world's frames (about
  5% of `cities` and `notable`, 33 MB less per process), and a process that reads every name ends
  up holding what decoding them whole would have, each frame decoded once. The table's check at
  open reads every frame without keeping it.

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
| `<layer>/names/...` | | names tables, below |
| `worldview/...` | | worldview tables, below |

#### Order in the file

Sections are laid out by how they are read, so a lookup's reads cluster near each other and the
head (the reader finds every section through the directory, so the order is the writer's choice):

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
request, when their total is small (the directory gives it). A lookup then takes 4 to 5 dependent
round trips instead of 9. The reader decides by a byte threshold (default 512 KB).

#### Strings

A layer's strings are one utf8 section, `<layer>/strings`: a NUL byte, then every distinct string of
the layer followed by a NUL. A `str` column holds, per row, the **byte offset** (u4) of its string,
0 for the empty string (schema 2 held an index into `strings.idx`). Reading a string is reading from
its offset to the next NUL, which saves the offsets table and a dependent read per lookup. Names
never contain U+0000; the writer checks. A reader can take the offsets themselves as the strings'
codes (distinct strings are stored once, so two rows share an offset exactly when they share a
string): the engine reads the blob and the columns in place. A layer's strings stay under 4 GiB.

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
  occupied cells hold at most 64 points on average. The table is dense: 4 MB raw at level 10, 9 KB
  compressed, since empty cells repeat the previous offset.
- A nearest-point query reads the entries of the query's cell and its eight neighbours, then
  those rows' coordinates; when they hold fewer than k points within the distance to the cell
  edge it widens the ring, as the in-memory search does today. The answer is the same exact
  haversine k-nearest, ties to the lower `priority` (then row).

### Prebuilt indexes

A nearest-point query needs a k-d tree over the point layer, and a distance to a border needs a
tree of the polygon layer's border caps. Building them reads every point and every vertex, so it
costs each process time at its first lookup and memory of its own. A pack may store them instead,
in sections of their own:

| Section | dtype, shape | Meaning |
|---|---|---|
| `<layer>/kd/order` | u4, (n,) | point layers: the rows in tree order |
| `<layer>/kd/box` | f4, (m, 6) | each node's box of its points' unit vectors: low x, y, z, then high x, y, z, each rounded outwards from the f64 bound (a box only grows, so it never prunes a point it holds) |
| `<layer>/kd/node` | u4, (m, 4) | each node's `start`, `end` (its points are `order[start..end]`), `left`, `right` (children; both 0 for a leaf). Node 0 is the root, and children come after their parent |
| `<layer>/edges/cap` | f8, (m, 4) | polygon layers: each node's cap on the unit sphere, centre x, y, z and radius (radians) |
| `<layer>/edges/node` | u4, (m, 3) | each node's `start`, `len`, `ring`. A leaf (`ring` ≠ 2³² − 1) stands for feature `start`, whose own border tree it bounds. An inner node's children are `edges/kids[start..start + len]` |
| `<layer>/edges/kids` | u4, (k,) | the inner nodes' children, which come before them; the root is the last node |

- **Same trees, same answers.** `placewise_pack::prebuilt` computes the sections with the reader's
  own build code (`PointIndex::tree`, the edge tree's layer tree), from the pack's own points and
  vertices. A tree decides only which points or edges to measure, never a distance, so a reader
  using a stored tree answers exactly as one building it. A feature's own border tree (its edges'
  caps) is still built on first use, from that feature's vertices only.
- **Zero-copy.** The sections are always stored raw and 64-byte aligned, in the compressed form
  too, so a memory-mapped pack is read in place: N processes reading the same packs share one copy
  through the page cache, and opening builds nothing. A reader whose source hands out copies (a
  range reader) copies each tree once, when a query first needs it, and fetches it by range then.
- **Checked, then trusted.** The first use checks each tree's structure in one pass (the order a
  permutation, every node's points and children in range, children after their parent for the
  k-d tree and before it for the border tree, so a search always ends). A tree that fails is
  ignored and the reader builds its own; so is a pack without the sections (every pack before
  them, and `world-admin`, which leaves them out to stay within 8 MB).
- **Writing.** `python -m packbuild.pack3 convert ... --prebuilt`, or `python -m packbuild.pack3
  prebuilt PACK.pw... --out DIR` for packs written already (`placewise._core.add_prebuilt`: every
  other section keeps its bytes). Their role in `placewise-packwrite` is `prebuilt`: never
  compressed.
- **Cost.** 12.9% more to download and install over the fourteen 2026.11.1 packs
  ([benchmarks.md](benchmarks.md#prebuilt-indexes)).

#### Per-feature indexes

The layers' trees above only say which features to look at. Each feature then needs its own
index: its border tree (a leaf per run of up to 16 border edges of one ring, grouped by 8 up to
its root, the caps the layer tree's leaves bound) for distances, and its **bands** (its edges
listed by latitude band: `Bands` in `crates/placewise-pack/src/geometry.rs`) for point-in-polygon
tests of features of more than 32 edges. A reader builds them on first use, per feature, and over a
long batch they become most of a process's own memory. A pack may store them, so that every
process maps the same bytes:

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
  to test, so the answers are the same with or without them.
- **Caps, not vectors.** A feature's tree holds no vertex: a query computes the unit vectors of
  the edges it measures from the e7 integers, as the reader's own build does.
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
- **Not in published packs.** They would make the published packs 2.7 times as large. The store adds
  them when it inflates a pack ([the storage policy](#the-storage-policy)): computed from the pack's
  own vertices, appended raw after its sections (`Pw::inflate_with`, `prebuilt::Which::MISSING`),
  each hashed in the directory. `pack3 prebuilt --per-feature` writes them at build time, for a pack
  set made for bulk work.
- **Naming.** Prebuilt indexes are `<layer>/kd/*`, `<layer>/edges/*`, `<layer>/ftree/*` and
  `<layer>/pip/*` (`prebuilt::is_prebuilt`): under a layer, beside its `col/`, `geom/` and
  `names/`, so they meet no field name, and the writer's role `prebuilt` keeps them raw. `pip/`
  is the point-in-polygon bands, not the [overview](#overview-geometry)'s zoom bands
  (`overview/<band>/`). The names pack's `search/row` ([below](#the-targets-row-in-the-names-pack))
  is in the search index's own namespace (`search/*`, role `search`), with no layer prefix, so the
  two don't meet.

### Overview geometry

A polygon layer may carry **overview geometry**: its features simplified for a few zoom bands.
Lookups never read it, because first match always uses the full geometry. It is there for
drawing and for coarse outlines. `world-admin` carries bands 0 and 1
(`packbuild.pack3.overview`); the converter from schema 2 writes none.

- the Sandbox's engine-emitted vector tiles ([sandbox.md](sandbox.md#how-it-works)). Without
  overviews, world zoom would read every vertex;
- `world-admin`: an app bundling it draws small maps from the overview and never touches the full
  geometry;
- `outline(simplify_m=)`: it answers from the coarsest band whose tolerance is at most
  `simplify_m`. If the feature was dropped from that band, it uses the next finer band, then the
  full geometry, so an outline is never empty.

#### Bands

| Band | Zooms | Tolerance (one 512-px tile pixel at the band's last zoom, at the equator) |
|---|---|---|
| 0 | z0–1 | 39 km |
| 1 | z2–3 | 9.8 km |
| 2 (written only when under half the size of the full geometry) | z4–5 | 2.4 km |

Above the last band, a tile reads the full geometry for its area with range reads, and Hilbert order
keeps that area a few byte ranges. Simplification is done in Web Mercator. A pixel there covers less
ground away from the equator, so the tolerance is an upper bound on the ground error everywhere. The
layer's manifest entry lists the bands it has: `"overview": [{"zmax": 1, "tolerance_m": 39136},
{"zmax": 3, "tolerance_m": 9784}]`.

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
   back to a finer band, but wrong for a map.

The writer checks crossings within each layer only: `countries` and `admin1` come from sources
that cross each other at full detail. An edge that still crosses at half the tolerance gets its
original vertices back, rather than its whole arc (one arc can be a whole coastline).

Edges that two sources digitise differently share no vertices, so they are simplified
separately, as are features in different packs (`world` and `world-water`). The writer reports
how many such edges lie within one tolerance of each other.

### world-admin

`world-admin` is the base an app bundles (UC2, UC4): the `world` pack's `countries`, `admin1`,
`worldviews` and `country_facts` layers, rows and fields unchanged, so every worldview answers as
there, built by `python -m packbuild.world_admin <world pack> --names TABLE --out DIR [--check]`.

With `--names` (the table `packbuild.localnames tables` writes), countries and admin 1 carry names
tables: one display name per place and tag, in English, Chinese (both scripts), Japanese, Korean,
French, German, Spanish, Portuguese, Italian, Russian, Hindi and Arabic and in the place's local
languages. Aliases stay in `world` and the names packs, since `world-admin` has no search index. A
language it lacks falls back as [naming.md](naming.md#resolution-order) says: to the local
languages.

To fit 8 MB (UC2's budget), `countries` and `admin1` are simplified together (shared arcs, as above)
to 25 m in e7 degrees and snapped to multiples of 1,024 e7 units (11 m); a ring smaller than that
becomes a triangle of its own corners, so small islands keep their territorial sea. The engine reads
an edge as a great-circle arc, which near the poles strays from the latitude/longitude segment the
tolerance is measured on, so a kept edge whose arc strays more than a quarter of the tolerance keeps
original vertices until it doesn't (`topology.refine_great_circle`; without it, simplified Antarctic
coasts moved the 12 nmi line by up to 720 m). Grid and bboxes are the world pack's. Each simplified
layer's manifest entry records `"outline": {"from": "world-<version>", "tolerance_e7": T}`, T the
tolerance and a quarter plus three quarters of the snap (39.9 m): its outlines lie within T of the
world pack's. So a point farther than T from every outline (and from the 12 nmi territorial-sea
line, and not at sea between two units about equally near) gets exactly the world pack's country and
admin1; nearer, it may get the neighbour. `--check` asks the golden corpus through both packs and
counts any other difference as a fault, and fails on one: that is the acceptance bound CI's
`uc2-packs` job runs.

At 25 m the 2026.11.1 pack is 7.29 MB and the golden corpus finds no fault
([benchmarks.md](benchmarks.md#world-admin)). The names add 0.46 MB. The build fails past 8,000,000
bytes.

**Adaptive simplification** (`--populated-tolerance-m M`, off by default): the stretches of a
border passing through or beside a GHS-POP cell (1/30°) of at least `--population-threshold`
people per km² (default 10) are simplified to M instead (`packbuild.pack3.topology`'s
`Arcs.simplify_split`: arcs are cut where the tolerance changes, so neighbours still share every
vertex), the rest to `--tolerance-m`. The manifest's `outline` then also records
`populated_tolerance_e7`. `--check --weighted` weighs each golden point by GHS-POP's density
there, and the check reports every difference's distance from an outline and why it is within
bound (`border`, `territorial`, `sea`).

### Stable feature ids

Every feature has two ids:

- `id` (string, as in schema 2): `"geonames:1275339"`, `"iso:IN-MH"`, `"pin:400001"`. Stable
  across releases while the source keeps it. It is what callers see and what the decision
  register and the curated datasets cite.
- `fid` (u64): the first 8 bytes, big-endian, of the SHA-256 of the UTF-8 `id`. Fixed width, so
  other packs refer to features with 8 bytes instead of a string, and the same feature in two packs
  of a release (`world` and `world-admin`, whose row orders differ) has the same `fid`. The writer
  fails if two features of a layer collide.

Rows are an internal detail of one pack file: nothing outside the pack refers to a row.

### Retired ids

An id a release stops having (its source went, as India's `lgd:` ids did in data 2026.12) is
redirected for a while: the pack that retired it carries each retired id with its successor, an id
of the release, or none, and the clients follow it in `get()` and in override rules
([decisions-0.3.md](decisions-0.3.md#retired-ids-are-redirected)). Readers that don't know the
sections ignore them. The first packs with the sections are the data release after 2026.12.1's. With R retired ids:

| Section | dtype, shape | Meaning |
|---|---|---|
| `retired/id` | u4, (R,) | offset into `retired/strings` of each retired id, in ascending (UTF-8 byte) order |
| `retired/to` | u4, (R,) | offset of its successor, 0 (the empty string) for none |
| `retired/note` | u4, (R,) | offset of the table's note: how the successor was found, or why there is none |
| `retired/strings` | utf8 | a NUL, then each string followed by a NUL, as a layer's [strings](#strings) |

The manifest's `retired` says which releases the table spans: `{"since": "2026.11.1", "release":
"2026.12.1", "until": "2027.12", "count": 1773}`, the ids of `since` that `release` no longer had,
redirected by every release of the pack up to `until`.

- **One successor or none.** An id whose place the release has under two ids, or under none it can
  be told apart by, has none, and its note says why; a reader never picks one.
- **Bounded.** A table is written into packs up to its `until` release, twelve months after the one
  that retired the ids, and then dropped: the ids an app stored keep working through a year of
  updates, and no pack grows by every id ever retired. A successor retired in turn within the
  window is followed, up to 8 steps.
- **Where it comes from.** India's table is `packbuild/ind/retired.json`, derived once from the
  2026.11.1 pack and the 2026.12.1 release (`packbuild.ind.retired`, whose docstring has the rules);
  `packbuild.pack3` writes it into the `ind` pack. It is the `ind` pack's because an app that stored
  an `lgd:` id had it installed. Its 1,773 ids cost 102 KB raw, about 21 KB
  compressed.

### Dependencies and versions

The manifest declares:

- `requires`: pack names this pack can't answer without (a names pack requires its location
  pack; `usa-zip` requires `usa`). Installing or opening a pack opens its `requires`, recursively,
  first.
- `fallback`: pack names consulted, in order, when this pack has no answer for a query (a
  country pack falls back to `world`; `world-admin` names nothing, it is the last resort).
  Optional: the resolver lists them, the caller decides.

Both name packs only, never versions: **the set is the one an index lists**. A pack's version is
the release it was published in. A release rebuilds what changed, at its own version, and lists
every other pack again at the version it was published in, so `index-v3.json` (one `version`, the
release's) may list `world` at 2026.12.1 beside `usa` at 2026.12.2. The store's and the resolver's
index parsers refuse an entry of a later release than the index's; the release tooling builds the
new packs at one version and takes an older one only as the very file the previous index lists. A
pack's `requires` are found at the version the same index lists them, and readers open that set
together ([Sets of several releases](#sets-of-several-releases)). A pack that refers to another's
rows checks them, so a set never answers from rows that don't match
([The target's row in the names pack](#the-targets-row-in-the-names-pack)).

### Names tables

A layer may carry a names table: every name of each feature with its language, kind and
source. A location pack's own layers carry the local names (the languages of the feature's region in
the language policy, placewise-data `datasets/languages`) and English; **names packs** carry
translations and alternate names for another pack's layers.
[naming.md](naming.md#names-in-local-languages) says how a reader picks a name from them.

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
    "decisions": {"0005": "approved", "0053": "approved"}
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
which every names pack on that layer shares (`IndexCache`).

#### The target's row in the names pack

Joining needs, once per session, each names pack's whole `search/fid` and `search/layer` columns
and each target layer's `fid` (or its ids): on a range reader most of the bytes a names pack's
search sections hold, fetched before the first answer. So a names pack built against the
published target also gives each entry's row there:

- **Sections.** `search/row` (u2 or u4, (E,)): the target layer's row of the entry's feature, in
  the published target pack (schema 3 orders a layer's rows its own way, so the rows come from
  the `.pw`, not the schema-2 directory). Every entry has one: a names pack's index names only
  features its target has. `search/fid` stays: the names table is keyed by fid, and a reader
  checks it.
- **Width.** u2 when every target layer the names pack's entries are on has fewer than 65,536
  rows, else u4. One width per names pack, not per layer: its entries follow the key order, every
  target layer's mixed, so a width per layer would need an index of its own.
- **Which target.** The manifest's `search` object names the exact target the rows are for, by
  content: `"rows_fid_sha256": {"<layer>": "<hex>"}`, for each of the names pack's `layers` the
  SHA-256 the target's directory records for its `<layer>/fid` section. Rows are positions, and
  a layer's `fid` column says which feature is at each, so the same `fid` sections mean the same
  rows. The section hash is of the raw bytes, so it is the same in the published and the
  inflated form (unlike `dir_sha256`), and the reader takes it from the directory it has already
  read, fetching nothing (`Container::section_sha256`). A reader whose open target gives those
  hashes reads the rows, whatever version a release lists that target at; a target whose hashes
  differ joins on `fid`, even under the same name and version.
- **By name, for packs built before.** It also gives `"rows": "<target name>-<version>"`. A names
  pack without `rows_fid_sha256` (built before it), or a target with no section hashes (a schema-2
  directory), is matched by that: the rows are read when the open target has that name and
  version. A reader that knows neither ignores both, so no format flag or schema bump is needed:
  the fields are additive. A names pack built without the published target (the builder's
  `Target` without `pw`) has none of them.
- **Reading.** With rows, attaching reads nothing up front. An entry is read when a query
  reaches it (ranged, a frame at a time, each frame kept for the session): its layer, row and
  rank to order matches, and for a candidate its kind, name kind and fid, and the target layer's
  `fid` at that row. No target fid map is built.
- **Check.** A candidate's fid must be its row's in the target. Rows for another build of the
  same name and version, in a names pack matched by name, would fail it; the names pack is then
  joined on fid for the rest of the session, and the answer is the join's, so a stale `rows`
  costs time, never a wrong place.
- **Cost.** The names packs grow by 7.3%, and a range reader with every pack open fetches a fifth
  less before its first answer ([benchmarks.md](benchmarks.md#names-packs-read-by-range)).

The schema-2 string columns `name`, `asciiname`, `aliases`, `former_names` stay as they are: the
**stored name** (`name`) is the last fallback of every lookup, and what every reader without
names tables shows. The names table is additional.

### Each entry's languages and script

A search index (a location pack's or a names pack's) may record, for each entry, the languages its
key is a name in and the script of the key, so search can match a name by its language and script
([decisions-0.3.md](decisions-0.3.md#the-name-index-records-each-entrys-language-and-script)).
Readers that don't know the sections ignore them, and an index written before them has none: no
format flag or schema bump. With E entries and S distinct language sets:

| Section | dtype, shape | Meaning |
|---|---|---|
| `search/lang` | u2 (u4 from 65,536 sets), (E,) | the entry's language set: s, below |
| `search/lang_sets.start` | u4, (S + 1,) | set s is `lang_sets[start[s] … start[s + 1]]` |
| `search/lang_sets` | u2, (`start[S]`,) | each set's languages, ascending: indexes into the manifest's `search.langs` |
| `search/script` | u1, (E,) | the key's script: index into `search.scripts` |

The manifest's `search` object gains `langs`, every tag the sets hold (BCP-47 as in
[Names tables](#names-tables), ascending), and `scripts`, every script the entries have (ISO 15924,
ascending, `""` first when an entry has none). A schema-2 pack writes the same arrays in `names/`
(`lang.npy` ...) and the two lists in `names.json`; conversion carries them unchanged.

- **Languages.** An entry is one (key, feature): its set is every tag a source gives a name of
  that feature with that key in, so "Paris" is `de`, `en`, `fr` ... at once, and "Hà Nội" and
  its folded key "ha noi" are each `vi`. A location pack's own names (its spec's columns) take the
  tags of the names table's rows giving their feature the same key. `und` is a name no source
  gives the language of: beside a tag one does give, it is left out. A code is in no language:
  its set is empty.
- **Script.** The script of the key's letters, by Unicode block (`placewise_search::script`, which
  search uses for a query too): `Latn`, `Cyrl`, `Hani` (Han, Simplified or Traditional: that is
  the tag's, in every ideograph block through Unicode 17's Extension J), `Jpan` (kana, the
  supplementary kana blocks' included, with or without Han), `Kore` (Hangul with Han), `Hang`,
  `Deva` ...; `""` for a key with no letters, letters of more than one script ("Paris 巴黎"), or
  letters of a script the function names no block for (Adlam, Meetei Mayek, Lisu ..., alone or
  beside another script). Digits, punctuation and the letters every script shares (modifier
  letters such as the okina, the modifier tone letters, letterlike symbols) are no letters:
  "台北101" is `Hani`, "Hawaiʻi" `Latn`. A block a later Unicode version adds is unnamed until
  the function names it.
- **Sets.** Entries share few sets (most hold one language), so each set is stored once.
- **Not everywhere.** An index `packbuild.searchnames augment` links unchanged (no location names
  to add: `world-postal` and the postal packs split from it, `usa-zip`) has no sections, and reads
  as an index written before them.
- **Cost**, measured on data 2026.12.1 rebuilt with them: `world` grows by 280 KB stored (0.75%,
  2.0 MB raw, 0.42 bytes an entry), the 229 names packs by 786 KB together (0.33%, 0.10 bytes an
  entry); the other location packs add about 4 MB raw. Queries don't read the sections, so the
  first answer costs the same; the first entry's languages decode them, 7 ms on `world`, once
  per session (then 0.05 ms), and on a range reader fetch them whole (`world`: 280 KB).

### Municipal units and postcode areas

Additions within format 3: optional columns and layers. A placewise that doesn't know them reads the
pack as before, and a pack without them answers as before.

An `admin2` or `admin3` layer may mark the units that are towns, and a pack may hold three more
polygon layers. All have `id`, `name`, `country` (ISO 3166-1 alpha-2, the de facto holder) and
optionally `type`, `source` and `name_<tag>`:

| Layer | Rows |
|---|---|
| `admin4` | units below admin 3 that only name the town; no Result field shows the level |
| `municipalities` | towns drawn where no borders are published; every row is a town |
| `postal_areas` | postcode areas: `id` `postal:<country>:<code>`, `name` the code, optionally `place` |

| Column | Layers | Value |
|---|---|---|
| `municipal` | `admin2`, `admin3`, `admin4` | `1`: the unit is the municipality its people call their town |
| `method` | all five | `derived`: the outline was drawn from other data; anything else is official |
| `geonames` | all but `postal_areas` | the `id` of the world pack's `cities` row that is the town; empty: none |
| `city_geonames` | all but `postal_areas` | the `id` of the city the unit is part of and people name; usually empty |
| `city_unit` | `admin2`, `admin3`, `admin4` | that city as the `id` of another unit of any pack, where no `cities` row is it |
| `own_towns` | `admin2`, `admin3`, `admin4` | the `id`s of the `cities` rows inside the unit that have a government of their own, `\|` between them |
| `town_names` | `admin2`, `admin3`, `admin4` | the tags, `\|` between them, of the unit's `name_<tag>` names that are its town's official names; `1`: all of them |
| `accuracy` | all five | percent of measured points the drawn outlines got right; empty: not measured |

All are strings, and a missing column reads as empty. An official municipal unit's outline is land:
it makes a point outside every country polygon land of its country, so waters a municipality
administers are cut off first. The rules that read them are in
[naming.md](naming.md#municipal-units) and [postal.md](postal.md#areas);
`packbuild/municipal.py` sets them on a layer.

### Official states

Addition within format 3: a `states` polygon layer **with a `country` column** holds a country's
official first level, and decides the `admin1` in place of the world pack's outlines
([naming.md](naming.md#official-states)). A placewise that doesn't know it reads the pack as before. The
`states` layers of the `usa` and `ind` packs have no `country` and go by those packs' own rules.

| Column | Value |
|---|---|
| `id` | the `id` of the world pack's `admin1` row the unit is, or an id of its own (`iso:<code>` where ISO 3166-2 has one) |
| `name`, `name_<tag>` | its official name; shown only where the world pack doesn't have the unit |
| `country` | ISO 3166-1 alpha-2, the de facto holder |
| `code` | the part of the ISO 3166-2 code after the country's; empty: none |
| `type`, `source` | optional |
| `method` | optional; `derived`: drawn from other data, and never read as a state |
| `replaces` | optional; ids of world `admin1` rows that no longer exist and whose ground the unit took, `\|` between them |
| `in_world` | optional; `1`: the world pack this was built with has the unit, so the name index leaves it out |

All are strings. `packbuild/state_borders` writes them (`packbuild/docs/states.md`).

### Worldview tables

The worldview dataset (placewise-data `datasets/worldviews`) compiled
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
reproducible build; a converted pack carries `converted_from` (`{"schema": 2}`) instead.
`caveats` (optional, also in a schema-2 `pack.json`) maps a source id of `sources` to a caveat users
must see about the data this pack holds from it, the registry source's `caveat` that ATTRIBUTION.md
prints too: COD-AB's packs holding China, Cuba, Morocco or Tajikistan carry `{"ocha-cod-ab": "CHN,
CUB, MAR and TJK: the upstream national source is not named by OCHA or FAO …"}`. Readers ignore keys
they don't know, as before. The reader presents a schema-2 view of the manifest to code written for
directories: `pack.json` with `layers` as a list, each layer's `layer.json` and `grid/meta.json`,
and `names/names.json` from `search`.

### index-v3.json

Released clients read `index.json` and refuse a pack schema they don't know, so schema-3 packs are
listed in a separate **`index-v3.json`**. `index.json` is frozen at data 2026.11.1: every release
after it publishes `index-v3.json` and `.pw` packs, with the frozen `index.json` pointer beside
them, and `packbuild.release` refuses any other `index.json`, a `.tar.xz`, or the 2026.11.1 tag
(`packbuild.frozen`, which pins the 18 assets of that release by size and sha256).

```json
{
  "schema": 3,
  "version": "2027.01.1",
  "created": "2027-01-20T00:00:00Z",
  "mirrors": ["https://github.com/amolvenkataraman/placewise-data/releases/download/2027.01.1/"],
  "assets": {"count": 12, "budget": 800},
  "packs": {
    "world": {
      "path": "2027.01/world-2027.01.pw", "version": "2027.01", "sha256": "…", "size_bytes": 20300000,
      "installed_bytes": 46800000, "head_bytes": 160000, "dir_sha256": "…",
      "kind": "base", "covers": ["*"], "bbox": [-90, -180, 90, 180],
      "layers": {"countries": 258, "admin1": 4596, "cities": 172034},
      "languages": {"en": 177000},
      "worldviews": ["de_facto", "IN", "CN", "US"],
      "requires": [], "fallback": [], "sources": ["naturalearth", "geonames"]
    },
    "names-zh-asia": {
      "path": "2027.01.1/names-zh-asia-2027.01.1.pw", "…": "…",
      "kind": "names", "covers": ["CN", "HK", "MO", "TW"],
      "languages": {"zh-Hans": 41000, "zh-Hant-HK": 3900},
      "requires": ["world"], "targets": {"cities": "world"}
    }
  },
  "files": {
    "coverage-2027.01.1.json": {"url": "coverage-2027.01.1.json", "sha256": "…", "size_bytes": 150000}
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

The index is complete in itself: from it alone a client knows every pack of the release, where it
is, the release it was published in, its size and its SHA-256. Above, 2027.01.1 rebuilt the names
pack and lists `world` again from 2027.01, unchanged.

Per pack, where it is:

- `path`: the pack's path under a mirror's base, `<version>/<name>-<version>.pw`, never a URL. A
  path is segments of letters, digits, `.`, `_` and `-`; the store refuses a scheme or host, `..`
  (or `.`), a backslash, a query or fragment and an empty segment, so every file is read from the
  same mirror whatever an index says (`placewise_store::check_path`). Indexes up to data 2026.12.1
  give a `url` relative to the index instead, which clients still read.
- `version`: the release the pack was published in, the index's or an earlier one; omitted, the
  index's. A later one is refused.

Per pack, what the resolver needs without opening anything:

- `kind`: [schema 2's kinds](pack-format-schema2.md#index), plus `names` (a names pack), `worldview`
  (official-boundary views) and `admin` (`world-admin`);
- `covers`: ISO 3166-1 alpha-2 codes, ISO 3166-2 codes where a pack covers part of a country, or
  `["*"]`; `bbox` (south, west, north, east) for bbox regions;
- `languages`: BCP-47 tag → entry count; `worldviews`: the views it carries data for;
- `requires`, `fallback`, `targets`, `caveats`: as in the manifest;
- sizes: `size_bytes` (the download), `installed_bytes` (inflated, as the store installs it: with
  the [per-feature indexes](#per-feature-indexes) it adds), `head_bytes` (what a range reader
  fetches to open it), so `placewise data plan` shows the cost of a set before fetching;
- integrity: `sha256` of the file and `dir_sha256` of its directory.

At the top level:

- `version`: the release's CalVer; a pack without a `version` of its own has it.
- `mirrors` (optional): an ordered list of mirrors, each a base or one release's directory on one
  (which stands for the base above it). A pack's location on a mirror is the base joined with its
  `path`, so a static copy of the releases' directories, `file://` included, is a mirror. Clients
  try the mirrors the caller or settings add first, then the base of the release directory the
  index was read from, then these, in order ([below](#mirrors-and-the-order-copies-are-tried));
  integrity comes from the hashes, never the host. `packbuild.release` lists the release's own
  GitHub page first, then each `--mirror`, so the index alone is enough to install from.
- `files` (optional): the release's files that aren't packs but are read by a program, by name, each
  with `url`, `sha256` and `size_bytes`. One so far: `coverage-<version>.json`, the report behind
  the Sandbox's data views (per country: admin depth, names, known gaps; each source's date and
  review day), which `packbuild.release_coverage` describes and makes. No lookup needs it.
- `sources` (since data 2026.12): what to credit, by source id: exactly the ids the packs' `sources`
  lists use. Each has a `title`, `url`, `licence` (placewise's id: SPDX's, or `LicenseRef-…`) and
  `credit` (the line to show), a `licence_url` where the licence has a text online, and a `notice`
  where it requires more than the credit. `packbuild.release` refuses a source the registry lacks.
  `placewise_store::Sources` reads it ([rust-api.md](rust-api.md#credits)).
- `assets`: the **release asset budget hook**. `count` is every asset the release uploads
  (`index-v3.json`, `releases.json`, each schema-3 pack it publishes, SHA256SUMS,
  `build-manifest.json`, ATTRIBUTION, DISCLAIMER, `plan.json`, the coverage report and the frozen
  `index.json` pointer); `budget` is 800. The pack planner groups small countries and thin
  languages so a release of every pack stays within it, and the release tooling fails a release
  that uploads more than the budget or than its plan counts.
- Readers ignore a key they don't know.
- `schema` is the layout of this index (3, matching the packs it lists: index and pack schemas
  move together).

**Schema 3 doesn't change after release.** A release may add packs, layers, languages, sections
and keys, which readers that don't know them ignore; anything else is schema 4. Every schema-3
pack works with every schema-3 reader, and no release names a client version.

`packbuild.release` refuses an index that is incomplete or malformed: a pack without its `path`,
size, SHA-256 or kind, of a later release than the index's, with a `url` beside its path, or
needing a pack the index doesn't list. Before publishing it checks that every pack listed from an
earlier release is at its path on GitHub with its size and SHA-256, and once published it reads
every pack back from there the same way.

### releases.json

Every release publishes `releases.json`, every data release with its schema and the path of its
index under the mirror's base, newest first:

```json
{
  "schema": 1,
  "releases": [
    {"version": "2027.01.1", "schema": 3, "index": "2027.01.1/index-v3.json"},
    {"version": "2027.01", "schema": 3, "index": "2027.01/index-v3.json"},
    {"version": "2026.11.1", "schema": 2, "index": "2026.11.1/index.json"}
  ]
}
```

A client reads the newest copy (GitHub: `releases/latest/download/releases.json`; a mirror:
`<base>/releases.json`) and takes the newest release of a schema it reads. A client gets new data
until a release needs the next schema; then it stays on the last release it reads, which stays
published. `placewise_store::Releases` parses it, refusing a malformed or doubled release and an
`index` that isn't a path. `packbuild.release` writes it from the last release's (`--releases`),
adding its own; the first one starts from 2026.11.1 and `--previous`'s release.

The Python store reads it (`placewise._core.Releases`) at `data.index_url` and at each mirror whose
address isn't one release's: a base (`https://mirror.example.org/placewise/`, GitHub's
`releases/latest/download/`) gets `releases.json` appended, and a URL naming `releases.json` is read
as it is. It takes the newest release of a schema it installs (1 to 3) and reads that release's
index from its path under the base: the directory holding `releases.json`, its parent for a copy in
a release's directory, and on GitHub `releases/download/`, where each release's tag is a directory.
Where there is no `releases.json` (data up to 2026.12.1) it reads `index-v3.json`, then
`index.json`, beside the address. A malformed one, or one listing no release it reads, fails that
address, and the next mirror is tried. An address naming one release (`…/2027.01/`, an index file)
stays on that release. The default address is data 2026.12.1's `index.json` until a published
release carries `releases.json`; it then moves to `releases/latest/download/releases.json`. The
npm package reads no published index: the caller passes it one (`resolvePacks`), or it reads a
`placewise sandbox` server's.

### Sets of several releases

Only what changed is downloaded. A release lists an unchanged pack at the version it was published
in, so a client that has it keeps it: the resolver's action is `keep` when the installed version is
the one the index lists, and the store keeps a file whose SHA-256 is the entry's
(`Store::is_build`). No binary deltas: a pack that changed is fetched whole, which publishing per
file keeps small.

A set of several releases is read as one: on demand the release in use is the version the index
lists its base pack at, and `Store::regional` opens each installed pack at the version the cached
index lists it at when that index's base pack is the one open. A names pack names its target by
content (`search.rows_fid_sha256`, [the target's row](#the-targets-row-in-the-names-pack)), so it
reads rows whenever the target open has those `fid` sections, whichever release lists it and at
whatever version; one built before that names it by name and version, which a carried target
keeps with its bytes, so it still matches. The fid check stays: rows for another build are never
used.

### Compatibility and migration

- `index.json` and the schema-2 archives are frozen at data 2026.11.1, which stays published
  unchanged; placewise 0.1.x and 0.2.x install from it. They fetch
  `https://github.com/amolvenkataraman/placewise-data/releases/latest/download/index.json` and
  resolve each pack's URL against it, so every later release uploads **the frozen pointer** as its
  `index.json`: byte for byte the same file in every release (`packbuild/frozen-index.json`, sha256
  `988ed50e…8342`), 2026.11.1's index with each pack's URL made absolute at the 2026.11.1 release
  (`https://github.com/amolvenkataraman/placewise-data/releases/download/2026.11.1/<file>`). An old
  client reading the latest release's `index.json` gets exactly the 2026.11.1 packs, sizes and
  hashes, and downloads them from 2026.11.1; it needs no setting. `packbuild.release` copies the
  pointer into every release and refuses one without it or with other bytes under its name; the
  attest workflow checks the published copy, and `python -m packbuild.frozen check` checks that the
  live latest release serves it. `packbuild.release` (`--packs DIR... --pw FILE...`) writes
  `index-v3.json`, the `.pw` packs and `build-manifest.json`, and refuses anything that would touch
  the frozen release (`packbuild.frozen`); a store refuses a schema-3 entry in an `index.json` and
  anything but schema 3 in an `index-v3.json`.
- `packbuild.pack3` converts a schema-2 directory into a schema-3 file (`python -m packbuild.pack3
  convert DIR... --out OUT`): Hilbert order with the old order as `priority`, every row reference
  remapped, NUL-terminated strings, `fid`, `pcell/start`, and the manifest. The bytes are laid out
  by `placewise-packwrite` (a build-side crate: it links C zstd for level-19 compression and
  dictionary training, so it stays off the wasm path), reached from Python as
  `placewise._core.write_pw`. The golden corpus answers the same from both forms of every 2026.11.1
  pack.
- Readers open either form: `open_pack` and `Geocoder(packs=[...])` take a directory or a `.pw`
  file, and `placewise.packs.reader.open_remote(fetch, size)` opens a `.pw` by range through a
  host-supplied `fetch(offset, length)`; the core crates have no HTTP client. The store installs
  schema-3 packs from `index-v3.json` and schema 1 and 2 archives from `index.json`, and a client
  that finds an `index-v3.json` beside `index.json` uses it.
- Within schema 3, adding a section, a manifest key or an index key is not a schema change:
  readers ignore what they don't know. Changing the meaning or layout of anything above is.

### Mirrors and the order copies are tried

A mirror is any static copy of the releases' files: an HTTP(S) base URL, a `file://` URL or, where
a person configures one, a plain local directory (turned into a `file://` URL). It holds one
directory per release, `<base>/<version>/`, and `<base>/releases.json`. A pack's location on a
mirror is the base joined with its `path` (`2027.01/world-2027.01.pw`), exactly as on the primary,
so copying the release directories makes a mirror. A mirror given as one release's directory
(`…/2027.01/`) or a file in one (`…/2027.01/index-v3.json`) stands for its base, the directory
above. An entry of an index up to 2026.12.1 has a `url` instead: on a mirror it is the mirror
joined with that `url` (`<name>-<version>.pw`, or `.tar.xz` for schema 2), and a mirror named by its
index (`…/index.json`) has its packs beside it.

Where the mirrors come from, in the order a pack is tried:

1. the caller's: `Store(mirrors=[...])` in Python, `--mirror` on `placewise data install`, `update`
   and `list`, `InstallOptions::extra_mirrors` in Rust;
2. the settings': `data.mirrors` in `placewise.toml`, or `PLACEWISE_DATA_MIRRORS` (comma-separated);
3. where the index was read from: its `path` under the base of the release directory holding the
   index (GitHub Releases for official data), or its `url` resolved against the index. An index
   read from no release's directory (GitHub's `releases/latest/download/`, which serves only the
   latest release's files) takes its first mirror's base here;
4. the index's `mirrors`, in order.

Mirrors someone chose come first: they are a decision of the person running placewise (a local copy,
a cache near them, a host that isn't throttled), and trying a slow or blocked primary first would
cost every pack a failed request. The cached index keeps each pack's `path` (or relative `href`)
beside its absolute `url`, so the same copies are tried from it. The index's `mirrors` are the publisher's
fallbacks for its own URL, so they follow it. The index itself is read from `data.index_url` first
and from the caller's and settings' mirrors (1 and 2) only when that fails, because the index says
which release is current and carries the hashes everything else is checked against.

Every download, from any host, is checked against the index's `size_bytes` and `sha256` (a stream
is cut off a little past the size). A network error, an HTTP error, a missing file or a size or
hash mismatch moves on to the next copy; the install fails only once every copy has failed, with
one error naming each place tried and why. A range reader (`placewise.packs.reader.open_remote`,
the wasm build's fetch callback) reads from whichever copy its fetch function names: a mirror that
answers HTTP `Range` requests, or a `file://` copy, serves it as well as the primary, and every
frame is checked against the directory, the directory against `dir_sha256`.

### Why not FlatBuffers, Arrow IPC or PMTiles

The data is flat typed arrays plus offsets. FlatBuffers adds code generation; Arrow IPC adds
`pyarrow` or arrow-rs (binary size on mobile and wasm) for record batches we don't need; PMTiles
is a tile container, and our lookups are not tile-shaped. A 64-byte header, a fixed-size directory
and independent zstd frames are a few hundred lines of Rust with no dependency beyond a zstd
decoder.
