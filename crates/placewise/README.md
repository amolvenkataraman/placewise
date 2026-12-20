# placewise

Name the place at a point, and find places by name, offline, over packs of open data.

```rust
use placewise::{FindOptions, Geocoder, LookupOptions};

// the `files` feature: packs on disk, memory-mapped
let geo = Geocoder::open(["packs/world-2026.12.pw", "packs/can-2026.12.pw"])?;

let options = LookupOptions::default().languages(["en"]);
let here = geo.lookup(43.6426, -79.3871, &options)?;
assert_eq!(here.label, "Toronto, Ontario, Canada");

let paris = geo.find("Paris", &FindOptions::default().admin1(["TX"]).limit(3))?;
```

The answers are the same as the Python and npm packages', which bind the same core, to the last bit
on every platform. There is no network code: `placewise-store` verifies and installs packs through
your own HTTP stack, and `placewise-world-admin` is a small pack to compile in.

Documentation: [the Rust API](https://github.com/amolvenkataraman/placewise/blob/master/docs/rust-api.md).
The packs carry their own licences, which ask for credit: see "Credits" there.
