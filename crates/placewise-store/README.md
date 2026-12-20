# placewise-store

Verifies, installs and updates the data packs of
[placewise](https://github.com/amolvenkataraman/placewise), an offline geocoder, and works out which
packs a set of regions, languages and worldviews needs.

It has no network code. You implement `Fetcher` with your own HTTP client; the store checks every
byte against the release's index and renames a pack into place only when it is complete.

To ship an app with known data, pin the packs' digests at build time: [pinning
digests](https://github.com/amolvenkataraman/placewise/blob/master/docs/determinism.md#pinning-digests-in-an-application).
Open the installed packs with the [`placewise`](https://crates.io/crates/placewise) crate.

- [Data packs](https://github.com/amolvenkataraman/placewise/blob/master/docs/data.md)
- [How packs are
  chosen](https://github.com/amolvenkataraman/placewise/blob/master/docs/pack-planning.md#resolver)

Licensed under Apache-2.0 or MIT, at your option.
