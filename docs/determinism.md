# Determinism: one hash on every platform

Lookups and searches give bit-identical answers on every platform (#13). CI checks this on every
push: each platform answers the same fixed queries over the same packs, writes the answers as
canonical bytes, and hashes them. Every hash must be the same.

## The canonical corpus

The `placewise-canon` binary (`crates/placewise-wasm/src/bin/canon.rs`) and the browser build's
`Engine.canonicalHash()` run the same code, `crates/placewise-wasm/src/canon.rs`. It builds the
queries, answers them through a `Session`, and hashes the answers. A `Session` is the engine and
search behind the wasm build, compiled for each platform.

**Packs.** Every `<name>-<version>` directory in the packs folder, keeping the newest of each name.
The world pack comes first, then the rest by name. CI uses every pack of the latest data release.
Countries are named by the countries layer's own `name` (no `country_names` are given). The
Python package's ISO short names are its own table, so they stay out of the hash.

**Queries**, in this order (fixed by `canon.rs` alone; `FORMAT` is 1):

1. **Hand-picked points** (`POINTS`, 63 of them): cities, border towns, every disputed area the
   Sandbox's quick-links name, seas and lakes, the antimeridian, the poles and Null Island. Each
   point is asked under 8 worldview orders (`WORLDVIEWS`: de_facto, IN, CN, PK, RU, US, disputed,
   and IN then de_facto), once with `near` and once without.
2. **Uniform points**: 20,000 by default (`--uniform N`), seed 20261215, asked with `near` in
   batches of 2,000. Each coordinate comes from splitmix64, an integer generator: an integer count
   of 10⁻⁴ degrees, divided by 10⁴. Division is exact IEEE arithmetic, so every platform asks for
   the same bits.
3. **Searches**: 40 texts (`TEXTS`: names, codes, other scripts, prefixes, coordinates), each
   asked with `find` and then `suggest`, 10 results.

**Lines.** The first line is the header, `{"canon":1,"data_version":"world-2026.11.1+…"}`. Then
comes one line per answer:

- a lookup: `{"q":{"op":"lookup","lat":…,"lon":…,"worldview":[…],"near":…},"r":<Result JSON>}`;
- a search: `{"q":{"op":"find"|"suggest","text":…},"r":[<entity>…]}`;
- a query that failed: `"r":{"error":"<message>"}`, hashed like any other answer.

The Result JSON is the session's (docs/wasm.md, "Answers"). Keys come in a fixed order, the order
the code inserts them. Numbers are written by serde_json, which gives the shortest representation
that reads back to the same double (ryu). Equal text therefore means equal bits: `-0` and `0`
stay distinct, and NaN is written as `null`. Strings are UTF-8 with JSON escapes only.

**Hash.** SHA-256 over every line, each followed by `\n`. `placewise-canon hash` prints
`{"canon","data_version","lines","uniform","sha256","target"}`. `--out FILE` also writes the lines
themselves, so two platforms that disagree can be diffed line by line.

## In CI (`.github/workflows/ci.yml`)

| Job | Platform | How it runs |
|---|---|---|
| `determinism (linux-x86_64)` | Linux x86_64 | native `placewise-canon` |
| `determinism (linux-aarch64)` | Linux aarch64 | native |
| `determinism (macos-arm64)` | macOS arm64 | native |
| `determinism (windows-x86_64)` | Windows x86_64 | native |
| `determinism (wasm32-wasip1)` | wasm32 | the same binary built for wasm32-wasip1, run under wasmtime |
| `wasm-golden` | wasm32 | the browser build (wasm32-unknown-unknown) under Node, reading the packs through its range callback |

`determinism-agree` collects the six hashes, writes them to the run summary, and fails unless all
six are the same: same hash, same data version, same line count.

iOS and Android only get build checks (the `cross` job: `aarch64-apple-ios`,
`aarch64-linux-android`), because no GitHub runner executes their code. Their hash is checked once
a runner can (#13).

Locally:

```sh
cargo run --release -p placewise-wasm --bin placewise-canon -- hash "$PACKS"
cargo build --release --target wasm32-wasip1 -p placewise-wasm --bin placewise-canon
wasmtime run -W max-memory-size=4294967296 --dir "$PACKS::/packs" \
  target/wasm32-wasip1/release/placewise-canon.wasm hash /packs
```

On data 2026.11.1 (all 14 packs, 21,089 lines), three platforms gave
`560e44320b877d1a4768606b74574fc087de0f27cd0381afa548824192b9218e`: native Linux x86_64,
wasm32-wasip1 under wasmtime, and the browser build under Node. Since the worldview tables (#20)
the same packs give `6088fe0336e06c965eb2056948e11d06ef01e7ec32a9d1cbc5115be59a94b5b7` (native Linux
x86_64 and Node). CI adds aarch64 Linux, macOS and
Windows.

## What keeps it identical

These are the platform rules of `docs/code-structure.md` ("Rust crates"), enforced by clippy:

- transcendentals only through `libm`;
- no `HashMap` iteration order reaching an output, and ties broken by id;
- no threads;
- no C dependencies on wasm.

The corpus covers every step a lookup runs: admin and worldview, the country packs' boundaries and
names, time zones, cities, towns, postcodes, airports, parks, water and notable places. It also
covers search.

**What the hash does not cover.** The Python layer adds no float arithmetic of its own to a
`Result`. Its distances, bearings and labels are the engine's, passed through unchanged; the
Python package only builds Place objects. The golden corpus diff (#2) covers the Python layer, and
the `wasm-golden` job compares the browser build with it field by field.
