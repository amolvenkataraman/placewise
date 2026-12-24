# Contributing

Pull requests and issues are welcome. Where to file one:

| What you found | Where |
|---|---|
| A wrong answer: a name, a boundary, a country, a missing place | [placewise-data](https://github.com/amolvenkataraman/placewise-data/issues/new/choose), which [handles data bugs](https://github.com/amolvenkataraman/placewise-data/blob/main/docs/data-bugs.md) |
| A fault in the software: an error, a crash, two clients that disagree | [here](https://github.com/amolvenkataraman/placewise/issues/new/choose) |

Can't tell? File it in placewise-data; a maintainer moves it if the code is at fault. Issues are
public, so give a public place near the point rather than a private address.

[docs/limits.md](docs/limits.md) lists what is known and accepted.

## Set up

You need Python 3.10 or later, [uv](https://docs.astral.sh/uv/) and stable Rust (1.87 or later).

```
uv sync                 # .venv with the dev tools, building the compiled module from crates/
uv run pytest
uv run ruff check .
uv run ruff format .
cargo test --workspace --all-features
cargo fmt --all
cargo clippy --workspace --all-targets --all-features -- -D warnings
python3 scripts/check_docs.py      # the docs' links, and the headings code cites
```

Rust builds carry line tables only, none for the dependencies, and no incremental cache, so
`target/` stays small; for a debugger, `cargo test --profile debugging` builds with full debug info
and incremental rebuilds in `target/debugging`.

`mise run clean` deletes what those commands and the Sandbox build make again (`target/`, `.venv`,
`node_modules`, the built wasm and pages, caches); never `.cache/` or a fetched pack.

CI runs the same. [docs/code-structure.md](docs/code-structure.md) says where things are and which
rules the code keeps, such as no network or filesystem in the core crates.

Tests that read the curated datasets need
[placewise-data](https://github.com/amolvenkataraman/placewise-data) checked out beside this
repository, and skip without it.

## The public API

**The API faithfully represents the underlying data, and never offers a shape that misrepresents
it.** In practice:

- What is unknown is empty, never a guess. What is disputed, approximate, a nearest fallback or the
  same only over part of an area says so in the same answer (`disputed`, `matches`,
  `context_certain`, `straddles`).
- What is derived for showing (`label`) comes with the parts it was made from (`label_parts`).
  Nobody should have to take a string apart to get data back.
- Two calls about one place agree: a search result says what a lookup at its point says.
- Python, Rust, JavaScript and HTTP have the same fields with the same meaning.
- Errors name the argument or its position, never a coordinate: they end up in logs.

## The Sandbox

The [Sandbox](docs/sandbox.md) is a map of the packs and what placewise answers at any point, so it
is the quickest way to see a change. With [mise](https://mise.jdx.dev) and rustup installed:

```
mise trust                                    # once per checkout
mise run sandbox                              # then open the address it prints
```

This builds the engine and the page from your checkout; the first build takes a few minutes. The
page says what it will download and fetches nothing until you agree. To use your own packs, an
unreleased build's included, pass `--packs path/to/packs`; a relative path starts at the checkout's
root.

The npm package and its tests: [docs/wasm.md](docs/wasm.md#build).

## The website

`site/` is the project website, a static [Astro](https://astro.build) site with its own lockfile,
outside the `web/` workspace. It serves the root's [llms.txt](llms.txt) at `/llms.txt`, read when it
is built, so that file is the one to edit. With Node 24 and pnpm:

```
pnpm --dir site install --frozen-lockfile
pnpm --dir site dev                           # then open the address it prints
pnpm --dir site build                         # the pages, in site/dist/
```

It is meant to deploy on every push through Cloudflare Pages, set up there rather than in this
repository: root directory `site`, build command `pnpm build`, output directory `dist`.

## Tests over real packs

`tests/e2e` asks real packs about real places. Point it at a folder of pack directories (schema 2:
data 2026.11.1 unpacked, or your own build):

```
E2E_PACKS_DIR=path/to/packs uv run pytest tests/e2e
```

**The golden corpus** holds 1.3 million questions and their answers. A change to the engine or to
search must not change an answer by accident:

```
uv run python -m placewise.tools.golden run --help
uv run python -m placewise.tools.golden diff before.jsonl.gz after.jsonl.gz \
  --approved golden/approved-deviations.json
```

A change that is meant goes into `golden/approved-deviations.json`, as narrow as it can be, with its
reason, and into [docs/deviations.md](docs/deviations.md). Only a maintainer approves one; until
then it is marked `pending` and blocks the release. The coordinate maths has its own corpus, `python
-m placewise.tools.geodiff`, and list, `golden/geo-deviations.json`.

**Area lookups** are checked by property tests: random areas, each at 1,000 random points inside,
where a lookup must give every field called uniform (`tests/engine/test_lookup_area*.py`).

**Worldviews**: `tests/e2e/worldview_quicklinks.json` holds what each view answers at 62 contested
points. [docs/worldviews.md](docs/worldviews.md#the-dataset-and-its-checks) has the dataset's
checks.

**Speed and memory** are measured by hand, not in CI
([docs/use-cases.md](docs/use-cases.md#checking-the-budgets)).

## Data

Sources, curated names, worldviews and the decision register live in placewise-data; changes to them
are pull requests there. [packbuild/README.md](packbuild/README.md) covers building packs. A
contested name or boundary needs an approved decision before it ships.

`ATTRIBUTION.md` is generated. Edit `src/placewise/sources/` instead, then run `uv run placewise
attribution --all > ATTRIBUTION.md`.

## Releasing

Maintainers only. One tag releases every package at one version.

1. Set the version in `pyproject.toml`, `src/placewise/__init__.py`, `Cargo.toml` and
   `web/core/package.json`. Date the entry in [CHANGELOG.md](CHANGELOG.md).
2. `uv run python -m placewise.tools.release --tag v0.3.0` lists what still blocks the release:
   unapproved answers, versions that differ, dependencies on a git commit.
3. Push the tag. Workflows build and publish the packages. npm stages the release until a maintainer
   approves it ([docs/wasm.md](docs/wasm.md#releasing)).

A prerelease tag (`v0.3.0-rc.1`) goes to a GitHub release, npm's `next` tag and crates.io, and not
to PyPI.

| Workflow | What it publishes |
|---|---|
| `wheels.yml` | the wheels and sdist: a GitHub release, and PyPI for a final version |
| `npm.yml` | the npm package, staged |
| `crates.yml` | the Rust crates, and `placewise-world-admin` when its data version is new |

`placewise-world-admin` has the data's version. After a data release, `python -m
packbuild.world_admin_crate update <world-admin .pw>` points it at the new pack; commit what it
writes.

Data releases are separate: [packbuild/docs/release.md](packbuild/docs/release.md).

## Licence of contributions

Unless you say otherwise, any contribution you intentionally submit for inclusion, as defined in the
Apache-2.0 licence, is dual licensed under Apache-2.0 and MIT, as the code is, without further
terms.
