# Pack format, schema 3: design record

Status: **implemented** (#10). The format itself is specified in
[pack-format.md, Schema 3](pack-format.md#schema-3); this page keeps what led to it: the spike that
chose its parameters and the decisions taken at Gate G1.

## Changes from the accepted proposal

What building the reader, the writer and the converter changed, each so that a converted pack
answers exactly as its schema-2 directory does (the golden diff is empty):

- **`priority` on every reordered layer**, points included, not only on overlapping polygons, and
  it is the builder's row order. Every tie schema 2 broke by row order is broken by it: a
  polygon's first match, equal distances to points (the point index, the engine's per-row point
  ties, search's city index), the nearest border, the order of every-match answers. Equal Hilbert
  keys keep the builder's order (not `fid`, then id), and point ties go to the lower `priority`
  (not the lower `fid`).
- **No `repeat` in id templates.** Its numbering counts rows in row order, which a range reader
  can't count; the rows it numbered are stored as exceptions.
- **`inflated_from`**: the inflated form records the published SHA-256 in a section of its own
  rather than in the manifest, so the manifest's bytes and hash don't change between forms.
- **Storage policy settings** are `data.storage` and `data.storage_packs` (`"name:form"`), beside
  the other data settings, rather than a `[storage]` table; the frame cache is fixed at 32 MiB per
  pack in the store for now (`Options::frame_cache_bytes` in the reader).
- **Range blocks**: raw sections on a range source are fetched in aligned blocks, 16 KiB by
  default in `placewise-pack`, 4 KiB in the Python binding, with contiguous blocks in one request.
- **The writer lives in its own crate**, `placewise-packwrite`, because it links C zstd (level 19,
  dictionary training) and threads; readers decode with `ruzstd` (MSRV 1.87 for its dictionary
  API), so every core crate stays wasm-safe.
- **Overview geometry, names tables and worldview tables** are specified and reserved, and nothing
  writes them yet: schema-2 packs have none to convert. Their datasets (Sandbox tiles, #14, #20)
  write them.
- **Lockstep** is enforced by the indexes and the release tooling, not by the engine, which still
  opens packs of different versions together, as with schema 2.

Measured sizes, open times, memory and range reads of the converted 2026.11.1 packs are in
[pack-format.md, Measurements](pack-format.md#measurements).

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
  50, 70 and 72 MB for the schema-2 directories. [Narrowing the size gap](pack-format.md#narrowing-the-size-gap)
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
   `.tar.xz` without hurting range reads ([Narrowing the size gap](pack-format.md#narrowing-the-size-gap),
   about 5–10% estimated).
2. **Compressed or inflated on install** is a setting owned by one storage policy in the store,
   global or per pack. It is not the resolver's choice and not a fixed list of use cases. The
   defaults stay open until the measurements under
   [Installed form and the storage policy](pack-format.md#installed-form-and-the-storage-policy) exist.
3. **Overview geometry** is an optional per-layer section in zoom bands, with topology kept
   between neighbours ([Overview geometry](pack-format.md#overview-geometry)). The Sandbox's MVT, `world-admin`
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
