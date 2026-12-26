# Building and publishing a data release

A release is one version of every pack, published as the assets of one GitHub release of
[placewise-data](https://github.com/amolvenkataraman/placewise-data). Clients read the latest
release's `index-v3.json`, so **every release must list every pack**; an unchanged pack is released
again under the new version.

## The steps

Each step runs from the locked raw archive ([sources.md](sources.md)) and prints where it wrote. The
whole build takes about 45 minutes on a 16-core machine (2026.12 dry run).

```
export PACKBUILD_ARCHIVE=~/placewise-raw
V=2026.12; B=~/build-$V; OUT=$B/out; PREV=~/packs/world-postal-2026.11.1

# 1. the location packs. twn first: the world pack takes Matsu's outline from it, and its land borders
#    from every country's official units (packs.md, "Land borders"), so us, ca, water and admin2 come before it.
#    --border-cod-ab adds COD-AB's original files, only if the maintainer allows it
uv run --group osm python -m packbuild.china twn --version $V --out $B/china --pw
for p in us ca water; do uv run python -m packbuild.$p --version $V --out $OUT; done
uv run python -m packbuild.admin2.packs prepare --work $B/admin2
uv run python -m packbuild.admin2.packs measure --work $B/admin2
uv run --group borders python -m packbuild.world --version $V --out $OUT \
    --twn-pack $B/china/pw/twn-$V.pw \
    --border-packs $OUT/usa-$V $OUT/can-$V $OUT/world-water-$V $B/admin2/units-pw/*.pw
for p in india us_zip notable; do uv run python -m packbuild.$p --version $V --out $OUT; done
uv run python -m packbuild.towns --version $V --out $OUT --world $OUT/world-$V
uv run python -m packbuild.parks usa usa-local can world --version $V --out $OUT
uv run python -m packbuild.parks eur --from-pack eur-parks-2026.11.1.tar.xz --version $V --out $OUT
uv run python -m packbuild.postal --version $V --out $OUT --previous $PREV

# 2. sizes of the packs whose boundaries the planner decides (admin2's: step 1)
uv run --group osm python -m packbuild.china twn hkg chn --version $V --out $B/china --pw
uv run --group osm python -m packbuild.osm.sa prepare --work $B/sa --world $OUT/world-$V
uv run python -m packbuild.osm.sa measure --work $B/sa

# 3. names: candidates, then the tables every pack takes its names from
uv run python -m packbuild.localnames build $OUT/*-$V --out $B/names
uv run python -m packbuild.localnames tables $OUT/*-$V --candidates $B/names/candidates.tsv.gz \
    --out $B/names --data ../placewise-data
T=$B/names/names-$V.tsv.gz
for d in $OUT/*-$V; do uv run python -m packbuild.searchnames augment $d --names $T --out $B/aug; done
uv run python -m packbuild.pack3 convert $B/aug/*-$V --out $B/loc --names $T --prebuilt
uv run python -c "import sys; from pathlib import Path; from packbuild.pack3 import index
d = Path(sys.argv[1]); p = sorted(d.glob('*.pw')); index.write(d, p, budget=800, assets=len(p))" $B/loc

# 4. the plan; repeat with --plan and --previous (the last plan) until its names packs stay the same
uv run python -m packbuild.localnames units --names $T --index $B/loc/index-v3.json \
    --search-from $B/aug --out $B/units.json
uv run python -m packbuild.planner estimate --index $B/loc/index-v3.json --names $B/units.json \
    --coverage ../placewise-data/coverage/computed/<newest>.json --drop mac --out $B/measurements.json \
    --measured $B/admin2/measurements-admin2.json $B/china/measurements-china.json \
               $B/sa/measurements-sa.json
uv run python -m packbuild.planner plan $B/measurements.json --out $B/plan
PLAN=$B/plan/plan-$V.json

# 5. the planned packs
uv run python -m packbuild.admin2.packs assemble --work $B/admin2 --plan $PLAN --out $B/a2
uv run python -m packbuild.osm.sa assemble --work $B/sa --plan $PLAN --out $B/sapk --version $V
uv run python -m packbuild.localnames packs --names $T --plan $PLAN --index $B/loc/index-v3.json \
    --search-from $B/aug --out $B/npk
uv run python -m packbuild.postal --version $V --out $B/postal --plan $PLAN --previous $PREV
uv run python -m packbuild.world_admin $OUT/world-$V --names $T --out $B/wa --check

# 6. prepare: verify, index, manifest. Nothing is uploaded; it prints the gh command it would run
uv run python -m packbuild.release --packs <every rebuilt pack directory> --pw <every .pw> \
    --plan $PLAN --names $T --previous <the last release's index-v3.json> \
    --releases <the last release's releases.json> --out $B/release/$V
```

Only what changed is uploaded. `--pw` takes every pack of the release: those rebuilt at `$V`, and
for a pack that didn't change the very file the last release lists (download it with `gh release
download`); that one is listed again at its path in its own release and not uploaded. Copy the
releases it lists packs from into `$B/release/` beside `$V/` to try the set locally.

The postal packs of step 5 go through step 3's `augment` and `convert` like the rest, and the admin
2 and `-sa` packs through `packbuild.pack3 prebuilt`, which adds the indexes a first lookup would
otherwise build. The coverage report of step 4 is the newest one placewise-data has
([coverage.md](coverage.md)).

Then try the directory as a user would, and publish:

```
uv run placewise --data-dir /tmp/try --index-url $B/release/$V data install world
uv run placewise --data-dir /tmp/try --index-url $B/release/$V data verify

PLACEWISE_ALLOW_PUBLISH=1 uv run python -m packbuild.release ... --publish --prerelease
gh release edit $V --prerelease=false --latest      # when it should become everyone's data
uv run python -m packbuild.frozen check             # 0.1.x clients still get data 2026.11.1
```

A prerelease is invisible to clients until it is promoted ([trying a release before it is
out](../../docs/self-hosting.md#trying-a-release-before-it-is-out)). Publishing runs
placewise-data's attest workflow; if it didn't, run `gh workflow run attest.yml --repo
amolvenkataraman/placewise-data -f tag=$V`.

Measure the release's coverage before step 6, over the packs of step 5: `packbuild.release` puts the
report in the release, and refuses to prepare one without it. Afterwards, redraw placewise-data's
README map ([coverage.md](coverage.md)).

## What a release refuses

Everything is checked before anything is written. `packbuild.release` refuses:

- a pack name given twice, packs of more than one version, a directory not named `<name>-<version>`,
  a pack without its `.pw` or a `.pw` without its pack;
- a source missing from the registry, or a share-alike source in a pack whose name doesn't end in
  `-sa`;
- a pack without its inputs record, built from bytes `sources.lock.json` doesn't accept, or meeting
  a [release block](sources.md#raw-archive-and-lockfile);
- a pack the [decision register](sources.md#decision-gate) holds back;
- a pack that gives a place a name placewise-data excludes (`excluded_aliases` of
  `datasets/names/overrides.json`) in a name or alias column, its search index or its names tables;
  `python -m packbuild.excluded_names PACK.pw...` checks by hand;
- packs that aren't exactly the plan's, or more assets than the plan counts or 800;
- a `.pw` at an earlier version than the release's that isn't the very file `--previous` lists for
  it (version and sha256), or the same pack at two versions; one requiring a pack rebuilt at the
  release's version, which is rebuilt too, unless it names that pack by content
  (`search.rows_fid_sha256`, [the target's row](../../docs/pack-format.md#the-targets-row-in-the-names-pack))
  and the rebuilt pack's `fid` sections are those, so its rows are still the target's (a names pack
  built before that names its target by name and version, which a rebuild changes);
- an index that is incomplete or malformed: a pack without its `path`, size, sha256 or kind, of a
  later release, with a `url`, or needing a pack the index lacks;
- at publish, a tag other than the packs' version and, for real, a pack listed from an earlier
  release that isn't at its path on GitHub with its size and sha256; once published, every pack is
  read back from GitHub and a missing or different one is reported;
- a version without its coverage report in placewise-data (`coverage/computed/<version>.json`);
- anything touching the frozen release below.

Once the directory is written, the engine opens it and is asked what it answers
([quality.py](../quality.py)). `--previous` is the release people have now, not a pre-release. `packbuild.release` then refuses, before
publishing:

| Check | Finds |
|---|---|
| `names` | a place that answers without the name the names table has for it |
| `local-name` | a city of 100,000 people, or a capital, with no name in the script used there |
| `uninhabited` | a disputed area without a city that no decision record covers by itself |
| `search` | a disputed area that its name, as a lookup in it gives it, doesn't find |
| `state-line` | a country where 3 cities and 1% of them answer in another state than GeoNames files them under ([states.md](states.md)) |
| `state-name` | a state whose cities say it is another one of its country (Georgetown in "East Berbice-Corentyne") |
| `label` | an answer that names something and has an empty label |
| `border` | a city that answers another country than its own, outside the disputed areas; a place of `quality_points.py` (St Peter's Basilica, Everest Base Camp) that does |
| `outline` | a built-up outline names a point of an official municipality, or gives the seat of an admin 2 unit to a city outside its metro area, over 10 km away |
| `garbled` | a name in UTF-8 read as Latin-1 ("dellâ€™Alta") |
| `missing` | a pack, layer or language the last release had, or a country's layer (`admin2:IT`) |
| `fewer` | a layer, or a language's names, down by more than 2% |
| `review` | a source past the day it is due for review: its date (downloaded, or for placewise's own data last edited) plus a span set by how often its upstream publishes ([freshness.py](../freshness.py)); refresh it, or record the review as `reviewed:` in its research record |

Fix each finding, or list it with its reason in placewise-data's `known-gaps.pkl`. A listed finding
that is gone is refused too, so the list stays true. `python -m packbuild.quality DIR --names ...
--previous ... --all` prints everything found, listed or not. A defect somebody reports gets its check
here first ([the data bug process](https://github.com/amolvenkataraman/placewise-data/blob/main/docs/data-bugs.md)).

Publishing needs both `--publish` and `PLACEWISE_ALLOW_PUBLISH=1`. It also refuses a code or
placewise-data checkout that wasn't a clean git commit.

## What a release holds

| File | |
|---|---|
| `<name>-<version>.pw` | the packs |
| `index-v3.json` | every pack with its size, SHA-256, coverage and mirrors, and the credits of every source. URLs are relative, so a copy of the directory is a complete mirror |
| `index.json` | the pointer to data 2026.11.1 for older clients, the same bytes every time |
| `ATTRIBUTION.md`, `DISCLAIMER.md` | credits for the sources these packs use |
| `build-manifest.json` | code and lockfile commits, SHA-256 and size of every input and output |
| `coverage-<version>.json` | the compact coverage report the Sandbox's data views read, made by `packbuild.release_coverage` from placewise-data's `coverage/computed/<version>.json` and newest names report; listed in the index's `files` |
| `plan.json` | the plan the packs were built to |
| `SHA256SUMS` | for `sha256sum -c` |

`release-notes.md` becomes the release's description and is no asset. Nor are the attestations,
which GitHub's attestations API keeps. Every file is byte-for-byte reproducible from the same packs,
and the packs from the same lockfile and raw archive
([docs/determinism.md](../../docs/determinism.md#reproducible-releases)).

GitHub caps an asset at 2 GiB, and the repository must be public for anonymous downloads.

## index.json is frozen at 2026.11.1

placewise 0.1.x reads `releases/latest/download/index.json` and only understands schema-2 packs, so
it stays on data 2026.11.1, whose release never changes. Every release uploads
`packbuild/frozen-index.json` as its `index.json`: 2026.11.1's index with absolute URLs. No release
writes a `.tar.xz`. `packbuild/frozen.py` pins the pointer's SHA-256 and the 18 assets of 2026.11.1,
and publishing stops if the live release no longer matches them.

## The planner

`packbuild/planner/` decides which data goes in which pack: large units get their own, small
countries and thin languages are pooled by region, and a plan over 800 assets fails
([docs/pack-planning.md](../../docs/pack-planning.md)).

- `estimate` makes `measurements.json` from built packs. `--measured` takes the units other builders
  measured, `--drop` removes a placeholder nothing will build (`mac`).
- `plan --previous PLAN` keeps the names and worldview pools of the plan the names units were
  measured against while they still fit, so repeating the two settles
  ([names.md](names.md#measuring-names-packs)).
- `compare` checks the plan against the packs as written.
