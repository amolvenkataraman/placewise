# Documentation

New here? Start with the [README's quick start](../README.md#quick-start), then the [Python
API](python-api.md) on one page and [getting data](data.md).

## Guides

**Using placewise**

- [python-api.md](python-api.md): every call of the Python package
- [rust-api.md](rust-api.md): the Rust crate, and which item is which in Python
- [wasm.md](wasm.md): the npm package, in the browser and Node
- [data.md](data.md): packs, modes, mirrors, storage and settings
- [choosing-packs.md](choosing-packs.md): what a city lookup, a hiking app and a server install,
  and what an update costs
- [data-policy.md](data-policy.md): which releases a client reads, how often data changes, what an
  update downloads, and retired ids
- [self-hosting.md](self-hosting.md): the HTTP server: keys, TLS, mirrors
- [sandbox.md](sandbox.md): a local map of the data and what it answers;
  [deploy-cloudflare.md](deploy-cloudflare.md): the same map as a public site, its cost and threat
  model

**What it answers**

- [naming.md](naming.md): how a point is named, names in local languages, airports, labels
- [search.md](search.md): forward search: queries, context, ranking
- [area-lookup.md](area-lookup.md): what holds all over a box or polygon
- [worldviews.md](worldviews.md): contested places, by view
- [world.md](world.md): countries, subdivisions and country groups
- [water.md](water.md), [parks.md](parks.md), [postal.md](postal.md): those layers and their sources
- [text-parsing.md](text-parsing.md): places read out of messy text
- [overrides.md](overrides.md): your own names and places
- [share-alike.md](share-alike.md): the opt-in OpenStreetMap packs and what they ask of you
- [deviations.md](deviations.md): changed answers since 0.1
- [limits.md](limits.md): what it knowingly doesn't do, and why

## Internals

- [code-structure.md](code-structure.md): where things are, and the rules the code keeps
- [pack-format.md](pack-format.md): the `.pw` file;
  [pack-format-schema2.md](pack-format-schema2.md): the older directory
- [pack-planning.md](pack-planning.md): how data is split into packs, and how the set you need is
  chosen
- [determinism.md](determinism.md): the same answers everywhere, and releases anyone can check
- [use-cases.md](use-cases.md): what placewise is optimized for, and its budgets
- [decisions-0.3.md](decisions-0.3.md): search, lookup results and data updates as decided for
  0.3.0, ahead of the code
- [benchmarks.md](benchmarks.md): what it measures at
- [packbuild](../packbuild/README.md): building packs from source data

[CONTRIBUTING.md](../CONTRIBUTING.md) covers building, testing and releasing. The data itself, its
sources and the decision register are in
[placewise-data](https://github.com/amolvenkataraman/placewise-data).
