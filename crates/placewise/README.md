# placewise

Offline geocoding: name the place at a point, what holds all over an area, and find places by name.
No network calls, no API key. It is the core of the
[placewise](https://github.com/amolvenkataraman/placewise) Python and npm packages and gives the
same answers.

```toml
[dependencies]
placewise = { version = "0.3", features = ["files"] }
```

```rust,ignore
use placewise::{FindOptions, Geocoder, LookupOptions};

let geo = Geocoder::open(["packs/world-2026.12.pw"])?;

let in_english = LookupOptions::default().languages(["en"]);
let here = geo.lookup(43.6426, -79.3871, &in_english)?;
println!("{}", here.label); // "Toronto, Ontario, Canada"

let paris = geo.find("Paris", &FindOptions::default().admin1(["TX"]).limit(3))?;
```

Answers come from **packs**, data files published at
[placewise-data](https://github.com/amolvenkataraman/placewise-data/releases). Download them
yourself, or let the [`placewise-store`](https://crates.io/crates/placewise-store) crate verify and
install them through your own HTTP stack.
[`placewise-world-admin`](https://crates.io/crates/placewise-world-admin) is a small one, countries
and states, to compile in. Without the `files` feature the crate touches no filesystem: you hand it
the bytes, so it also runs on phones and in the browser.

- [The Rust API](https://github.com/amolvenkataraman/placewise/blob/master/docs/rust-api.md)
- [Which packs there
  are](https://github.com/amolvenkataraman/placewise/blob/master/docs/data.md#which-packs-there-are)
- [Contested places and
  worldviews](https://github.com/amolvenkataraman/placewise/blob/master/docs/worldviews.md)
- [Credits to
  show](https://github.com/amolvenkataraman/placewise/blob/master/docs/rust-api.md#credits) with the
  data

Licensed under Apache-2.0 or MIT, at your option. The data has its own licences.
