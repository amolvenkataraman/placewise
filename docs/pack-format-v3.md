# Pack format, schema 3

Status: **accepted at Gate G1** (#10). The maintainer's answers are recorded under
[Decisions](#decisions-gate-g1). Nothing writes or reads schema 3 yet: the Rust reader (#4)
comes first, then the writer, the converter and the resolver (#21). Schema 2
([pack-format.md](pack-format.md)) stays the format every released client reads. The few
parameters still marked **(to measure)** are tuning values. The writer and the Rust reader
settle them by measurement, and none of them changes the layout.

The frame sizes and orderings below come from a spike on the 2026.11.1 `world`, `ind` and `usa`
packs: [Spike results](#spike-results-2026111-packs).

## Goals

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

## File layout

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

### Header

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

### Directory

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

### Codecs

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

### Row groups

Columns are stored one section per field, as today, so bulk work and the inflated form read them
as plain arrays. But one feature's answer needs a value from every column, and per-column frames
would make that a request per column. So a layer's **row-aligned sections** (`col/*`, `fid`, and
a point layer's `geom/lat` and `geom/lon`) are cut at the same rows,
every `rows_per_frame` rows (1,024, **to measure**), and their frames are **interleaved** in the
file: rows 0–1,023 of every column, then rows 1,024–2,047 of every column, and so on. A feature's
whole row is then one contiguous byte range: one request. The layer's manifest entry gives
`rows_per_frame`; each section's `frame_bytes` is `rows_per_frame` times its row size. The
inflated form de-interleaves them back into contiguous raw sections.

### Integrity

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

## Distribution: one asset per pack

A release publishes **exactly one asset per pack**: the compressed, range-readable `.pw`, with an
independent zstd frame (or run of frames) per section. There is no second copy compressed as one
whole stream. The same file serves a full install, a range reader and a mirror. A full install
therefore downloads the seekable file, which is about 1.4× today's `.tar.xz` (spike, three packs:
86.7 MB against 61.4 MB). Because that is the only download, the writer works to narrow the
gap, as long as range reads get no worse.

### Narrowing the size gap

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

## Installed form and the storage policy

A downloaded pack is kept on disk in one of two forms, both valid schema 3:

- **compressed** (as published): small on disk. Framed sections are decoded on first touch, a
  frame at a time, into a bounded **frame cache** (an LRU of decoded frames per pack, in bytes).
- **inflated** (flag bit 0): the installer rewrites every section raw, 64-byte aligned. The
  directory stays the same apart from codec, `dict`, offsets and lengths, and the section hashes
  stay the same. Every array is then zero-copy from `mmap` and shared across processes, at about
  2–2.5× the disk space of the compressed form.

The published hash identifies the pack in both forms. The inflated file records the published
file's SHA-256 in its manifest (`published_sha256`), so `placewise data status` can still name it.

**One component decides the form.** The choice belongs to a single **storage policy** in the
store (the `placewise-store` crate; its install pipeline keeps a slot for it between checking the download and renaming it into place). The installer asks it how to keep each pack
it installs, and `placewise data` asks it when re-forming a pack that is already installed. Nothing
else decides. The resolver (#21) chooses *which* packs a caller needs, and the storage policy
chooses *how* each is kept. The reader handles both forms whatever was chosen. The policy is
configured, not keyed on a built-in list of use cases:

```toml
[storage]
form = "compressed"          # or "inflated"; the global default
frame_cache_mib = 32         # the frame cache for compressed packs

[storage.packs.world-admin]
form = "inflated"            # per pack, overriding the global form
```

As examples only: a server answering many processes from one map may want `inflated`. A phone
short on disk may want `compressed` with a small cache. A desktop may inflate the packs it
queries most and keep the rest compressed. A browser has no install and reads the published
file either way. Re-forming an installed pack (inflating it, or restoring the published bytes
from the inflated file) is a store operation. Its result is checked against the same section
hashes.

**Defaults stay open until measured.** The shipped default `form`, and whether it differs by
platform, are decided from these measurements with the Rust reader (#4) on `world`, `ind` and
`usa`:

- first-lookup and warm-lookup latency, compressed with the frame cache against inflated with
  `mmap`, on a desktop and on a phone-class ARM core;
- RSS after the first lookup and after a long lookup trace, and the frame cache's hit rate on
  that trace at 8, 32 and 128 MiB;
- memory with several processes reading one pack (the inflated form shares the page cache, while
  each compressed reader has its own frame cache);
- install time and disk use of each form, including the time to inflate.

Until those measurements exist, a build may pick either form for its own tests. The accepted
32 MiB frame cache default applies to compressed packs, whichever form becomes the default.

## Opening

The reader is built on a byte-source abstraction (the cross-compile rules: no filesystem in core
crates). Four sources, one code path:

| Source | Raw sections | zstd sections | Use |
|---|---|---|---|
| file, `mmap` | borrowed from the map, zero-copy | frames decoded on first touch, cached | UC1, UC3, desktop UC2 |
| `&'static [u8]` | borrowed, zero-copy | decoded on first touch, cached | a bundled `world-admin` (#16) |
| owned buffer (`Vec<u8>`, `Bytes`, a JS `ArrayBuffer`) | borrowed from the buffer | decoded on first touch, cached | wasm with a whole pack fetched (#17) |
| range reader (`read_at(offset, len)`; HTTP Range, a mobile app's own fetcher) | fetched per frame-sized block, cached | fetched per frame, cached | wasm and mobile without install (UC2, UC4) |

- **Opening** reads `head_bytes` from offset 0 (the index gives it; a reader without the index
  reads 64 KiB and reads again if the directory is longer), checks the header and directory,
  and parses the manifest. Nothing else is read until a query needs it. On a range source that
  is exactly one request.
- **Alignment.** Zero-copy needs the buffer's start 64-byte aligned (8-byte aligned is enough for
  every dtype; 64 is for SIMD). `include_bytes!` gives no alignment, so a bundled pack is wrapped
  in a `#[repr(C, align(64))]` struct (the crate provides a macro); a reader handed a misaligned
  buffer copies the raw sections it touches instead of failing.
- **Range reads.** A query asks for element ranges of sections; the reader turns them into frame
  numbers, drops those it has cached, coalesces neighbouring frames into one request, fetches all
  of a step's requests together, and checks each frame's hash. Raw sections on a range source
  are fetched in blocks of 16 KiB, aligned, cached like frames. No `mmap`, threads or filesystem
  are needed, so the same code runs on `wasm32-unknown-unknown`.
- **Cache.** A per-pack LRU of decoded frames, bounded in bytes (default 32 MiB, accepted;
  `storage.frame_cache_mib` changes it), so a long session on a phone or in a tab stays inside
  its memory budget.

## Sections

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
| `<layer>/priority` | u4, (n,) | polygon layers whose features overlap: the first-match rank of each row (lower wins); absent when no two features overlap |
| `<layer>/pcell/start` | u4, (4^L + 1,) | point layers: where each level-L Hilbert cell's points start (below) |
| `<layer>/overview/<band>/...` | | optional, polygon layers: zoom-banded simplified geometry ([Overview geometry](#overview-geometry)) |
| `dict/<kind>` | bytes | a zstd dictionary for codecs 3 and 4 |
| `<layer>/names/...` | | names tables (#14), below |
| `worldview/...` | | worldview tables (#20), below |

### Order in the file

Sections are laid out by how they are read, so a lookup's reads cluster near each other and the
head (**to measure**; the reader finds every section through the directory, so the order is
the writer's choice):

1. `manifest`;
2. `dict/*`, then every layer's **index sections**, the ones a query reads before it knows which
   features it needs: `grid/*`, `pcell/start`, `geom/bbox`, `priority`, `geom/feature`,
   `geom/part`, `geom/ring`, `fid.order`. They are contiguous, so a reader can prefetch all of
   them in one request (below);
3. overview geometry, coarsest band first, every layer's band before the next band;
4. per layer, the row groups (columns, `fid`, point coordinates);
5. per layer, polygon coordinates;
6. per layer, strings and names tables;
7. worldview tables;
8. the search index (`search/*`).

**Index prefetch.** A range reader may fetch all index sections right after opening, in one
request, when their total is small (the directory gives it): 153 KB for `world`, 373 KB for
`ind`, 1.0 MB for `usa`. A lookup then takes 4 to 5 dependent round trips instead of 9. The
reader decides by a byte threshold (default 512 KB, accepted).

### Strings

A layer's strings are one utf8 section, `<layer>/strings`: a NUL byte, then every distinct string
of the layer followed by a NUL. A `str` column holds, per row, the **byte offset** (u4) of its
string, 0 for the empty string (accepted; schema 2 held an index into `strings.idx`). Reading
a string is reading from its offset to the next NUL. It saves the offsets table (8 bytes a string:
3 MB in `world`'s cities) and a dependent read per lookup. Names never contain U+0000; the writer
checks. A layer whose strings pass 4 GiB would need u8 offsets: none is within a factor of 100.

## Spatial order

Rows of every layer are sorted along a **Hilbert curve** so that features near each other on the
ground are near each other in every section: a region's rows, their columns, their coordinates
and their strings are a few contiguous byte ranges.

- The curve has order 16 over the equirectangular world: x = ⌊(lon + 180) / 360 × 2¹⁶⌋,
  y = ⌊(lat + 90) / 180 × 2¹⁶⌋, each clamped to [0, 2¹⁶ − 1] (cells of about 600 m × 300 m at
  the equator).
- A point's key is its cell's position on the curve; a polygon feature's is its bbox centre's (the
  bbox east edge taken + 360° when the feature crosses the antimeridian).
- Ties are broken by `fid`, then the string id, so the order is a pure function of the data.
- **First match.** Schema 2 used row order as priority (earlier wins). Schema 3 keeps the rank in
  `<layer>/priority`; a grid cell's `items` list its candidates in priority order (not row
  order), and `inside` keeps its meaning. A layer without `priority` has no overlapping features,
  and its `items` are ascending rows.
- **Strings** are written in order of first use, scanning rows in order, so a region's strings
  are contiguous too.
- **Derived ids** (`repeat` numbering counts rows in row order): the writer derives after
  reordering and stores the rows the template misses as exceptions, as in schema 2. The ids are
  the builder's either way.
- The polygon grid stays the row-major cut rectangle of schema 2 (its sections are small, and a
  region is a few rows of it).

### Point index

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
  haversine k-nearest, ties to the lower `fid`.

## Overview geometry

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

### Bands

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

### Keeping neighbours' topology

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

Edges that two sources digitise differently share no vertices, so they are simplified
separately, as are features in different packs (`world` and `world-water`). The writer reports
how many such edges lie within one tolerance of each other.

### Size

The estimate is about **1.2–2.6 MB compressed** for world-scale layers: countries, admin1 and
disputed areas in `world`, plus marine areas and lakes in `world-water`. That is the Sandbox spike's
z0–z3 overview, which bands 0 and 1 cover. Band 2 and admin2 (N6) have not been measured; admin2
is the next size test. The coarsest band is read whole at world zoom, so each of its sections is
one frame. The finer bands use 64 KiB frames.

## Stable feature ids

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

## Dependencies and versions

The manifest declares:

- `requires`: pack names this pack can't answer without (a names pack requires its location
  pack; `usa-zip` requires `usa`). Installing or opening a pack opens its `requires`, recursively,
  first.
- `fallback`: pack names consulted, in order, when this pack has no answer for a query (a
  country pack falls back to `world`; `world-admin` names nothing, it is the last resort).
  Optional: the resolver lists them, the caller decides.

Both name packs only, never versions: **all packs of a data release share its CalVer
(lockstep)**. A reader opening a set of packs refuses one whose `version` differs from the
others', and a pack's `requires` must be found at its own version. This is what makes
fid references safe without per-reference version checks.

## Names tables

A layer may carry a names table (#14): every name of each feature with its language and kind. A
location pack's own layer carries the local names and English; names packs carry translations
and alternate names for another pack's layers.

In a location pack, for layer `<layer>` with n rows and E names:

| Section | dtype, shape | Meaning |
|---|---|---|
| `<layer>/names/start` | u4, (n + 1,) | row r's names are entries `start[r] … start[r + 1]` |
| `<layer>/names/tag` | u2, (E,) | the language: index into the manifest's `languages` (BCP-47 tags) |
| `<layer>/names/text` | u4, (E,) | the name: byte offset into `<layer>/names/strings` |
| `<layer>/names/kind` | u1, (E,) | `official`, `local`, `alias`, `transliteration`, `former`, `abbreviation` (manifest `name_kinds`) |
| `<layer>/names/source` | u1, (E,) | index into the manifest's `sources` |
| `<layer>/names/strings` | utf8 | NUL-terminated strings, as a layer's |

Entries of a row are sorted by language (the manifest's order), then kind, then text. In a
**names pack**, the rows belong to another pack, so the table is keyed by `fid` instead of
`start`:

| Section | dtype, shape | Meaning |
|---|---|---|
| `<layer>/names/fid` | u8, (E,) | the feature, ascending (a feature's entries are a run) |
| `<layer>/names/fid.fence` | u8, (⌈E / 4096⌉,) | the first `fid` of every 4,096 entries, so a range reader finds a run with one small read and one binary search inside a frame |
| `tag`, `text`, `kind`, `source`, `strings` | | as above |

The names pack's manifest says which pack each layer refers to (`"targets": {"cities": "world"}`),
and lists it in `requires`. A reader joins on `fid` (the location layer's `fid`, binary-searched in
the names table; or the other way with `fid.order`). Tags are canonical BCP-47 with script and
region subtags where they matter (`zh-Hans`, `zh-Hant-HK`, `pt-MO`, `sr-Latn`). The manifest's
`languages` lists every tag the pack has with its entry count, which the index republishes for the
resolver.

The schema-2 string columns `name`, `asciiname`, `aliases`, `former_names` stay as they are (the
default name and the search index read them); the names table is additional.

## Worldview tables

Worldview data (#20) is sparse: per view, a few hundred features answer differently. Schema 3
stores the differences, not a copy per view, so a per-request worldview costs a lookup in a small
sorted table and no memory per view (UC3). In the pack that holds the features (the `world` pack,
`world-admin`, a country pack for its admin units):

| Section | dtype, shape | Meaning |
|---|---|---|
| `worldview/assign/key` | u8, (A,) | `fid` of the feature the entry is about, ascending |
| `worldview/assign/view` | u1, (A,) | index into the manifest's `worldviews` |
| `worldview/assign/role` | u1, (A,) | what the view says, an index into the manifest's `worldview_roles`: `country`, `admin1`, `admin2`, `suppress` (the view gives no unit at that level) |
| `worldview/assign/target` | u8, (A,) | `fid` of the unit the view assigns (0 for `suppress`) |
| `worldview/assign/decision` | u2, (A,) | index into the manifest's `decisions` (placewise-data `decisions/` entry ids) |
| `worldview/names/key`, `view`, `tag`, `text`, `decision` | u8, u1, u2, u4, u2 | names per view: the feature, the view, the language, the name (into `worldview/names/strings`) |
| `worldview/names/strings` | utf8 | NUL-terminated strings |

- Maritime areas and disputed islands are ordinary polygon layers (`maritime`, `islands`) with
  their own geometry, assigned per view through `worldview/assign` like land.
- The schema-2 `adm0_a3_xx` columns become `assign` entries where the view differs from de facto;
  the `worldviews` layer (Natural Earth's disputed areas) stays a polygon layer.
- Official-boundary views are separate packs whose layers replace the base's under their view;
  they `require` the base pack.
- Every entry names its approved decision, so the build test "every contested string traces to a
  decision" (#20) reads the pack alone.
- Names follow the decision register's rules (placewise-data `decisions/`). A view may carry an
  official name that its government uses for a place. It never carries a characterising term.
  The writer accepts a `worldview/names` string only when an approved decision gives it.

The roles and the per-entry decision reference are accepted. The worldview dataset
(placewise-data#8) fills the tables under #20. A new role is appended to the manifest's
`worldview_roles`. A reader skips an entry whose role it doesn't know and answers as de facto.

## Manifest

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
  "name_kinds": ["official", "local", "alias", "transliteration", "former", "abbreviation"],
  "worldviews": ["IN"],
  "worldview_roles": ["country", "admin1", "admin2", "suppress"],
  "decisions": ["0007-kashmir-admin1-in-view"],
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
reproducible build (#15). Readers ignore keys they don't know, as before.

## index-v3.json

Released clients read `index.json` and refuse a pack schema they don't know, so schema-3 packs
are listed in a separate **`index-v3.json`** in the same release (placewise-data#3). `index.json`
keeps listing the schema-2 archives during the deprecation window, and the release check fails
if any schema-3 entry leaks into it.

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
  }
}
```

Per pack, what the resolver (#21) needs without opening anything:

- `kind`: schema 2's kinds, plus `names` (a names pack), `worldview` (official-boundary views)
  and `admin` (`world-admin`);
- `covers`: ISO 3166-1 alpha-2 codes, ISO 3166-2 codes where a pack covers part of a country, or
  `["*"]`; `bbox` (south, west, north, east) for bbox regions;
- `languages`: BCP-47 tag → entry count; `worldviews`: the views it carries data for;
- `requires`, `fallback`, `targets`: as in the manifest;
- sizes: `size_bytes` (the download), `installed_bytes` (inflated), `head_bytes` (what a range
  reader fetches to open it), so `placewise data plan` shows the cost of a set before fetching;
- integrity: `sha256` of the file and `dir_sha256` of its directory.

At the top level:

- `version`: the release's CalVer; every pack in the index has it (lockstep), so entries carry no
  version of their own.
- `mirrors` (optional, #18): an ordered list of base URLs. A pack's location on a mirror is the
  base URL joined with its `url`, so any static copy of the release's files, `file://` included,
  is a mirror. Clients try the index's own location first, then the mirrors, then any the caller
  or settings add; integrity comes from the hashes, never the host.
- `assets`: the **release asset budget hook**. `count` is every asset of the release (both
  indexes, each schema-3 pack, the schema-2 archives still published, SHA256SUMS, the build
  manifest and attestation bundle, ATTRIBUTION and DISCLAIMER); `budget` is 800. The pack planner
  (#21) groups small countries and thin languages so `count ≤ budget`, and the release tooling
  fails when it isn't. The schema-2 archives count while they are published, which is a reason to
  keep the deprecation window short.
- `schema` is the layout of this index (3, matching the packs it lists; accepted: index and pack
  schema move together from here on).

## Compatibility and migration

- `index.json` and schema-2 archives keep being published, unchanged, during a deprecation window
  stated in the README; placewise 0.1.x and 0.2.x keep installing from them.
- `packbuild` writes schema 3. A converter turns a schema-2 directory into a schema-3 file
  (the spike's `spikes/schema3/s3.py` is its prototype), and the golden diff (#2) across the two
  shows only approved deviations.
- Within schema 3, adding a section, a manifest key or an index key is not a schema change:
  readers ignore what they don't know. Changing the meaning or layout of anything above is.

## Why not FlatBuffers, Arrow IPC or PMTiles

The data is flat typed arrays plus offsets. FlatBuffers adds code generation; Arrow IPC adds
`pyarrow` or arrow-rs (binary size on mobile and wasm) for record batches we don't need; PMTiles
is a tile container, and our lookups are not tile-shaped. A 64-byte header, a fixed-size directory
and independent zstd frames are a few hundred lines of Rust with no dependency beyond a zstd
decoder.

## Spike results (2026.11.1 packs)

Prototype: [`spikes/schema3/`](../spikes/schema3/) (Python, throwaway). `s3.py` converts a
schema-2 directory into the draft layout and reads it back as a range reader would; `bench.py`
runs every configuration and `summarize.py` prints the tables. Inputs: the 2026.11.1 `world`,
`ind` and `usa` packs as published (archives checked against the release's SHA256SUMS). zstd
level 19 throughout. Reproduce with:

```
uv run --with zstandard python -I spikes/schema3/bench.py <unpacked-packs-dir> <work-dir> > results.json
python spikes/schema3/summarize.py results.json
```

What is measured, per pack and configuration:

- **file size**, against the published `.tar.xz` and against the whole inflated file compressed
  in one stream (`zstd -19 --long=27`), which is what per-section frames give up;
- **one lookup**: every layer of the pack at one point (first-match polygon in each polygon
  layer, nearest point in each point layer, then every column of each answer and its strings),
  as HTTP range requests after opening. "req" counts requests (neighbouring frames coalesced into
  one), "KB" the bytes fetched. Points: Mumbai, Delhi, New York, Kansas, London, Tokyo and the
  mid-Pacific for `world`; Mumbai, Delhi, rural Rajasthan for `ind`; New York, Kansas, Los
  Angeles for `usa`. Averages are over those points;
- **a city-sized region**: about 28 × 30 km (0.25° × 0.3°) round Mumbai, New York, London,
  Delhi or Los Angeles: every feature whose bbox meets it (geometry and all columns) and every
  point inside it, as a map view needs;
- **open**: the header, directory and manifest; "head KB" is the directory's size.

Every lookup's answer, in both orders, matched the schema-2 reader's (`placewise.packs`) by id,
and a lookup over HTTP Range against a local static server matched the local file.

### Ordering and codecs (average per lookup and per region)

| Pack | Layout | File MB | Lookup req | Lookup KB | Region req | Region KB |
|---|---|---|---|---|---|---|
| world | schema 2 `.tar.xz` (published) | 14.3 | | | | |
| world | whole file, `zstd -19 --long` | 18.0 | | | | |
| world | row order, 64 KiB frames | 23.1 | 196 | 918 | 186 | 1,211 |
| world | Hilbert, 64 KiB frames | 23.9 | 53 | 838 | 60 | 1,169 |
| world | Hilbert, 16/64 KiB, delta | 20.0 | 71 | 607 | 91 | 794 |
| world | **Hilbert, delta, row groups of 1,024 (specified)** | **20.3** | **41** | **350** | **51** | **485** |
| ind | schema 2 `.tar.xz` (published) | 17.9 | | | | |
| ind | whole file, `zstd -19 --long` | 24.1 | | | | |
| ind | row order, 64 KiB frames | 47.1 | 85 | 2,167 | 119 | 3,806 |
| ind | Hilbert, 64 KiB frames | 45.0 | 75 | 1,574 | 86 | 2,588 |
| ind | Hilbert, 16/64 KiB, delta | 30.2 | 80 | 928 | 98 | 1,662 |
| ind | **Hilbert, delta, row groups of 1,024 (specified)** | **30.3** | **59** | **786** | **78** | **1,531** |
| usa | schema 2 `.tar.xz` (published) | 29.2 | | | | |
| usa | whole file, `zstd -19 --long` | 40.8 | | | | |
| usa | row order, 64 KiB frames | 52.9 | 123 | 859 | 204 | 2,043 |
| usa | Hilbert, 64 KiB frames | 50.4 | 82 | 1,145 | 104 | 2,027 |
| usa | Hilbert, 16/64 KiB, delta | 36.0 | 76 | 716 | 100 | 1,309 |
| usa | **Hilbert, delta, row groups of 1,024 (specified)** | **36.1** | **68** | **643** | **90** | **1,240** |

- **Hilbert order** cuts `world`'s requests per lookup from 196 to 53 and per region from 186 to
  60 (`usa`: 204 → 104 per region): a region's rows, columns and strings become contiguous.
- **Delta coding** of coordinates and offsets takes a third off `ind` and `usa` (45 → 30 MB,
  50 → 36 MB) and a sixth off `world`, and fewer compressed bytes per frame means fewer bytes per
  lookup.
- **Row groups** make a feature's columns one request instead of one per column: `world` lookups
  fall from 71 requests and 607 KB to 41 and 350 KB.
- **Size cost of seekability.** The specified layout is 1.2–1.7× the published `.tar.xz` (86.7 MB
  against 61.4 MB for the three packs) but no bigger than compressing the whole inflated file
  with `zstd --long` (83 MB): what it loses is long-range matching across sections (`ind`'s
  states, districts and pincodes share boundary vertices) and xz's tuning for 4-byte data, and
  delta coding wins most of it back. Installed (inflated) sizes are 47, 74 and 71 MB, against
  50, 70 and 72 MB for the schema-2 directories. [Narrowing the size gap](#narrowing-the-size-gap)
  lists what the writer does about the rest.

### Frame size (Hilbert order, codec 1, one size for every section)

| Frames | world MB | world lookup KB | world region KB | ind MB | ind lookup KB | usa MB | usa lookup KB | directory KB |
|---|---|---|---|---|---|---|---|---|
| 16 KiB | 24.2 | 440 | 563 | 45.6 | 952 | 50.7 | 468 | 117–147 |
| 64 KiB | 23.9 | 838 | 1,169 | 45.0 | 1,574 | 50.4 | 1,145 | 54–60 |
| 256 KiB | 22.8 | 2,232 | 3,339 | 43.4 | 3,234 | 49.1 | 3,205 | 30–48 |
| 1 MiB | 22.5 | 5,366 | 7,521 | 42.7 | 7,209 | 49.0 | 8,626 | 25–44 |
| one per section | 22.3 | 11,489 | 15,103 | 42.1 | 36,359 | 48.9 | 33,966 | 24–44 |

Bytes per lookup roughly double with every fourfold increase in frame size, while the file
shrinks by 1–2% per step: small frames win. Below 16 KiB the directory grows quickly (4 KiB frames
for index and column sections: `world`'s directory 119 KB instead of 68, for a fifth fewer bytes
per lookup), and row groups do better for the columns. Mixed sizes keep both: 16 KiB where reads
are a few elements, 64 KiB for polygon coordinates, which are read a ring at a time (256 KiB
coordinate frames save 1.5–4.6% of the file and fetch 70–150% more bytes per lookup). Row groups
of 256 rows fetch 9–18% fewer bytes than 1,024 but make the directory 1.8–2.7× bigger (`world`:
423 KB); 4,096 rows shrink it to 63–90 KB but fetch 16–56% more: 1,024 is the balance.

### Round trips and open time

- A lookup is 9 dependent steps (grid cell, candidates, bbox, offsets ×3, coordinates, columns,
  strings). Prefetching the index sections in one request after opening (153 KB `world`, 373 KB
  `ind`, 1.0 MB `usa`) leaves 4–5. Since the index sections follow the manifest, a reader can
  read the head and the index in the same first request: about 310 KB and 5–6 round trips in all
  for `world`'s first lookup, 250–300 ms at 50 ms per round trip, at the edge of UC4's 300 ms.
  The Sandbox should bundle or prefetch `world-admin` rather than rely on this.
- The spike row-grouped `bbox` and `priority` with the columns, so its prefetch took 8–62
  requests; with them among the index sections, as specified, it is one (the 16/64 KiB layouts,
  which have no row groups, measure one request of the same size).
- Opening is one request of `head_bytes` when the index gives it (the spike, guessing 64 KiB,
  took 2–3): 78–156 KB. Parsing the header, directory and manifest takes 0.4–2 ms in Python (the
  Rust reader will be faster); the schema-2 reader's open takes 0.5–1.8 ms. Over HTTP against a
  local server, open plus one full lookup took 42–49 ms in Python.
- Writing a pack with level-19 frames takes 8–11 s per pack in Python, single-threaded.

Raw numbers: `spikes/schema3/results-2026.11.1.json` (the tables here) and
`results-2026.11.1-run1.json` (a first run, before row groups and NUL-terminated strings, with
4 KiB and 128 KiB frames). Not measured here: names packs and worldview tables (no data yet), the Rust reader's decode
speed and memory, and real network latency (round trips are counted, not timed).

### Recommended parameters

| Parameter | Value |
|---|---|
| Row order | Hilbert curve of order 16 over (lon, lat) |
| Row-aligned sections (columns, `fid`, point coordinates) | row groups of 1,024 rows, interleaved |
| Polygon coordinates, finer overview bands, search index | 64 KiB frames |
| Sections only ever read whole | one frame |
| Every other section | 16 KiB frames |
| Integer sections, columns included | codec 2 (delta + zstd) when ≥ 5% smaller |
| Small-frame sections (row groups, strings, names) | codecs 3, 4 (per-kind dictionary) when ≥ 5% smaller |
| zstd level | 19 (the build is offline; decode speed doesn't depend on level) |
| Frame hash | 16 bytes of SHA-256 |
| Index prefetch threshold (range readers) | 512 KB |
| Frame cache | 32 MiB per pack |

## Decisions (Gate G1)

The maintainer's answers to the draft's open questions, in #10:

1. **One asset per pack.** The only download is the compressed, range-readable `.pw`. No second
   copy compressed as one whole stream is published. The writer narrows the ~1.4× gap against
   `.tar.xz` without hurting range reads ([Narrowing the size gap](#narrowing-the-size-gap),
   about 5–10% estimated).
2. **Compressed or inflated on install** is a setting owned by one storage policy in the store,
   global or per pack. It is not the resolver's choice and not a fixed list of use cases. The
   defaults stay open until the measurements under
   [Installed form and the storage policy](#installed-form-and-the-storage-policy) exist.
3. **Overview geometry** is an optional per-layer section in zoom bands, with topology kept
   between neighbours ([Overview geometry](#overview-geometry)). The Sandbox's MVT, `world-admin`
   and `outline(simplify_m=)` all use it.
4. **Accepted as drafted:**
   - string columns as byte offsets into NUL-terminated text, with no `strings.idx`;
   - `fid` as the first 8 bytes of SHA-256(id), with `fid.order`;
   - first match kept in a `priority` section under Hilbert order;
   - names packs referring to features by `fid`, with a fence index;
   - worldview `assign` roles (`country`, `admin1`, `admin2`, `suppress`) and a decision
     reference on every entry;
   - `index-v3.json` with `schema: 3`, so the index and pack schemas move together, and
     `covers` taking ISO 3166-2 codes and a `bbox`;
   - a 512 KB index prefetch threshold and a 32 MiB frame cache by default;
   - the dense point index (`pcell/start`);
   - the `.pw` extension (placewise-data#3's `.pw.zst` is superseded).

Still **to measure** (tuning, not layout): frame sizes, rows per row group, the frame hash
length (`frame_hash_bytes`) and the section order. The writer and the Rust reader settle them
against the spike's numbers.
