# Determinism: one hash on every platform

Lookups and searches give bit-identical answers on every platform. CI checks this on every
push: each platform answers the same fixed queries over the same packs, writes the answers as
canonical bytes, and hashes them. Every hash must be the same.

## The canonical corpus

The `placewise-canon` binary (`crates/placewise-wasm/src/bin/canon.rs`) and the browser build's
`Engine.canonicalHash()` run the same code, `crates/placewise-wasm/src/canon.rs`. It builds the
queries, answers them through a `Session`, and hashes the answers. A `Session` is the engine and
search behind the wasm build, compiled for each platform.

**Packs.** Every `<name>-<version>` directory in the packs folder, keeping the newest of each name.
The world pack comes first, then the rest by name. CI uses the packs of data 2026.11.1. No
`country_names` are given: countries are named by the engine's reference tables (the ISO short
names, as every client has them), which the hash covers with the rest of the core.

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
- a search: `{"q":{"op":"find"|"suggest","text":…},"r":[<Entity.to_dict()>…]}`;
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
`aarch64-linux-android`), because no GitHub runner executes their code. So their hash is not
checked.

Locally:

```sh
cargo run --release -p placewise-wasm --bin placewise-canon -- hash "$PACKS"
cargo build --release --target wasm32-wasip1 -p placewise-wasm --bin placewise-canon
wasmtime run -W max-memory-size=4294967296 --dir "$PACKS::/packs" \
  target/wasm32-wasip1/release/placewise-canon.wasm hash /packs
```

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
Python package only builds Place objects. The golden corpus diff covers the Python layer, and
the `wasm-golden` job compares the browser build with it field by field.

## Reproducible releases

The packs themselves are reproducible too: rebuilding a pack from the same
`sources.lock.json` (placewise-data) and the same raw archive gives the same bytes, and preparing a
release from the same packs gives the same release files.

**What keeps it identical.**

- Every input is read through `packbuild.lockfile.verify`, so a build reads only the bytes the
  lockfile accepts; the archive (`$PACKBUILD_ARCHIVE`) holds them.
- `pack.json`'s `created` comes from `$SOURCE_DATE_EPOCH` when set, else the first day of the
  pack's version (`2026.12` → `2026-12-01T00:00:00Z`), never the clock (`packbuild.layer`).
- The pack writer sorts its files, and every JSON it writes has a fixed key order.
- The `.pw` writer (`crates/placewise-packwrite`) gives the same bytes whatever `--threads` is
  (its test `deterministic_whatever_the_threads`); zstd frames carry no timestamps.
- `index-v3.json`, `SHA256SUMS` and `build-manifest.json` hold no timestamps or absolute paths,
  and list packs and files in a fixed order.

To check it yourself, build a pack twice into fresh folders, each with its own cache, and compare:

```sh
uv run python -m packbuild.us --version 2026.12 --cache-dir $A/cache --out $A/out
uv run python -m packbuild.pack3 convert $A/out/usa-2026.12 --out $A/pw
# the same into $B, then
diff <(cd $A && find out pw -type f | sort | xargs sha256sum) \
     <(cd $B && find out pw -type f | sort | xargs sha256sum)
```

### build-manifest.json

Each release carries `build-manifest.json` (`packbuild.build_manifest`): the placewise commit that
built it, the placewise-data commit holding `sources.lock.json`, `datasets/` and the decision
register (with the lockfile's sha256), every raw input (source, file, URL, sha256, size, retrieval
date, licence, and the packs built from it), and the sha256 and size of every other asset. It is
itself deterministic. `packbuild.release` refuses to publish one whose checkouts were not clean git
commits. Checking a downloaded release folder against it:

```sh
uv run python -m packbuild.build_manifest check build-manifest.json   # or, without placewise:
jq -r '.outputs[] | "\(.sha256)  \(.name)"' build-manifest.json | sha256sum --check
```

To rebuild a pack: check out placewise at `code.commit` and placewise-data at `data.commit`, fill
the archive from the lockfile (`python -m packbuild.sources fetch --all`, or keep your own), and
run the builder with the release's version; the output's sha256 is the manifest's.

### Attestations

The attest workflow lives in **placewise-data**
([`.github/workflows/attest.yml`](https://github.com/amolvenkataraman/placewise-data/blob/main/.github/workflows/attest.yml)),
because data releases are published there: `packbuild.release` runs `gh release create --repo
amolvenkataraman/placewise-data`, which fires that repository's `release: published` event, and the
attestations are stored with the files they describe. (It can also be run by hand with a tag.) It
downloads the release's assets, checks each against `build-manifest.json` and `SHA256SUMS` (and that
the release has no other file, no `.tar.xz`, and that `index.json` is the frozen pointer byte for
byte), and attests the `.pw` packs, `index-v3.json`, `index.json`, `build-manifest.json`,
`plan.json`, `SHA256SUMS`, `ATTRIBUTION.md` and `DISCLAIMER.md` with
`actions/attest-build-provenance` (Sigstore; no one holds a key): one SLSA provenance statement
whose subjects are every one of those files. It rebuilds nothing and fetches no raw data: an
attestation says these bytes were published under this manifest, at this time, as checked by this
workflow. It does not claim CI built them.

Releases from data 2026.12 on are attested. 2026.11.1 predates build manifests; `packbuild.frozen`
pins its files instead.

Verifying any downloaded file with the GitHub CLI:

```sh
gh attestation verify world-2026.12.pw --repo amolvenkataraman/placewise-data \
  --signer-workflow amolvenkataraman/placewise-data/.github/workflows/attest.yml
```

then check it against the manifest (above): the manifest is attested too, so a verified manifest
vouches for the hash of every input and output it lists.

Verifying installed packs with placewise:

```sh
pip install 'placewise[provenance]'          # the sigstore package; or have gh on PATH
placewise data verify --provenance           # every installed pack; or name one
placewise data verify --provenance --via gh  # through gh attestation verify instead
```

For each installed release version it downloads that release's `build-manifest.json` (or reads
`--manifest VERSION=PATH`), verifies the manifest's attestation (signed by placewise-data's
attest workflow through GitHub's OIDC issuer; with `sigstore`, the bundle comes from GitHub's
attestations API and is checked against Sigstore's public-good trust root), and checks each
installed pack's published SHA-256 against the manifest's outputs and the attested subjects. An
inflated pack (`data.storage = "inflated"`) is checked by the published file's hash recorded in it
at install. Packs installed as schema-2 directories (data 2026.11.1) are reported: they have no
manifest or attestation. It needs the network, so it refuses in locked mode.

### Pinning digests in an application

An application embedding the Rust store can pin the packs it ships with at build time
(`placewise-store`): `Pins::from_sha256sums(include_str!("SHA256SUMS"))` (or
`Pins::from_build_manifest`) for the release it was tested against, then `pins.check_index(&index)`
before installing and `pins.check_installed(&store)` at run time. `Index::digests` lists each
pack's published file and SHA-256; `Store::published_sha256(name, version)` gives an installed
pack's, whether kept compressed or inflated (Python: `Store.published_sha256`). The pinned files
are themselves attested, so a pin taken from a verified `SHA256SUMS` traces back to the release.
