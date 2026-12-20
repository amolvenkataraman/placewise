# placewise-world-admin

[placewise](https://github.com/amolvenkataraman/placewise)'s `world-admin` data pack, to compile
into an application: the world's countries and admin-1 units (states, provinces, regions) with
their outlines, named in 12 languages (Arabic, Chinese, English, French, German, Hindi, Italian,
Japanese, Korean, Portuguese, Russian, Spanish) and each place's own, under 8 MB. It answers the
country and region of any point offline, before any other pack is downloaded.

```rust
use placewise::{Geocoder, LookupOptions, pack::pw::Pw};

let geo = Geocoder::new([Pw::open_static(placewise_world_admin::PACK)?])?;
let here = geo.lookup(45.42, -75.70, &LookupOptions::default().languages(["en"]))?;
```

The crate's version is the data release's: 2026.12.0 holds data 2026.12. `SHA256` is the pack's
digest, as the release's `index-v3.json` gives it.

**Credits.** An application that shows this data must credit its sources: `ATTRIBUTION` is the text
to show, and `SOURCES_JSON` the same as records (`placewise_store::Sources::from_records` reads
them). The data is provided as is, without warranty, and is no official determination of any place's
name, boundaries or status: see `data/DISCLAIMER.md`.
