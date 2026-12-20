# placewise-pack

Reads placewise data packs through a byte source: a memory map, bytes compiled into an app, or
ranged HTTP reads. It never touches the filesystem, the network or threads.

Most applications want the [`placewise`](https://crates.io/crates/placewise) crate, which puts this
together with the rest of [placewise](https://github.com/amolvenkataraman/placewise), an offline
geocoder. The format is documented in
[docs/pack-format.md](https://github.com/amolvenkataraman/placewise/blob/master/docs/pack-format.md).

Licensed under Apache-2.0 or MIT, at your option.
