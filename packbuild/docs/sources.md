# Sources, licences and what may be released

Every byte a pack is built from is archived, locked by hash and licensed for it. This page covers
the archive and lockfile, the licence gate, and the two gates a release passes.

## Raw archive and lockfile

**Archive mode** keeps every raw input for good, so a pack can be rebuilt from known bytes after an
upstream changes or disappears (`packbuild/archive.py`). Set `$PACKBUILD_ARCHIVE` to a folder (any
local folder) and every download goes there first:

```
<archive>/<source-id>/<retrieved YYYY-MM-DD>/<download>/<file>        the bytes, read-only
<archive>/<source-id>/<retrieved YYYY-MM-DD>/<download>/<file>.json   the sidecar
```

`<source-id>` and `<download>` are the registry's (`src/placewise/sources/*.json`); a URL the
registry doesn't list is refused. The sidecar is `fetch`'s (URL, SHA-256, size, retrieval date)
plus source, download, file, kind and licence. A service read as pages (StatCan's map service,
the park services) is one input, a folder `<download>/<layer>/page-*.json`, whose sidecar's
SHA-256 covers the pages in order and whose `fetch` records how to ask for them again. HydroLAKES
is archived whole (820 MB) and read from there instead of by range requests (outside archive mode
a build downloads it whole too, since range reads can't be checked against the lockfile).

The build reads a hard link (a copy across file systems) placed in its cache, so
`delete_downloads` removes only that; it also never deletes anything inside the archive. An input
is downloaded again only with `--refresh`, into that day's folder beside the older copies. Which
copy a build reads: the one `sources.lock.json` pins, else the newest.

**Raw inputs are never uploaded anywhere**: no release assets, no commits, no mirrors. The
repositories hold only hashes and citations.

**The lockfile** is placewise-data's `sources.lock.json` (beside `datasets/`, or
`$PACKBUILD_LOCKFILE`; `packbuild/lockfile.py`): one entry per input with its source, download,
file, kind, URL, SHA-256, size, retrieval date, licence and whether it is archived. It changes only
by a reviewed commit whose message says why a hash changed.

```
export PACKBUILD_ARCHIVE=~/placewise-raw
uv run python -m packbuild.sources fetch --all            # fill the archive from the lockfile, checking every hash
uv run python -m packbuild.sources fetch geonames         # just one source's inputs
uv run python -m packbuild.sources lock                   # add archived inputs the lockfile lacks
uv run python -m packbuild.sources lock --refresh geonames   # move a source's entries to its newest copies
uv run python -m packbuild.sources add qrank qrank ~/Downloads/qrank-20261213.csv.gz   # a file fetched by hand
```

`fetch` reports each input as `ok` (an archived copy has the locked hash), `fetched` (downloaded
now, same hash), `new` (nothing locked yet), `changed` (upstream now serves other bytes: the new
copy is kept beside the old for review), `corrupt` (the locked copy's bytes changed) or `failed`
(with the URL to download by hand and the `add` command), and exits non-zero on the last three.
Hosts that refuse scripts are fetched with a headless browser (below); what that can't pass needs a
person: download the file, then `add` it. Results of live queries (Wikidata, QLever) change every
time they are asked, so their locked hash says which answer was accepted; `fetch` of one reports
`changed`, and the build keeps reading the locked copy. `lock` also lists every registry download no
input covers, with `archived: false`, and rewrites the generated table of `research/sources/<id>.md`
in placewise-data.

**Browser downloads** (`packbuild/browser/`). Some hosts serve their files only to a browser.
`fetch` drives a headless Chromium (Playwright) for a lockfile entry whose `fetch` names a recipe,
`{"method": "browser", "recipe": "tgos", "page": "https://data.gov.tw/dataset/7441"}`, and stores
the file through the same archive path, sidecar and hash check as any other download. The registry
and lockfile say what to fetch (URL, licence, file, hash); a recipe, one small module per site
(`datagovin`, `statcan`, `tgos`), says how to get it from the site's pages. The browser is polite:
its own user agent with `placewise-build` appended, 5 s between requests to a host, and no attempt
at a human check. A CAPTCHA or "verify you are human" box, or a refusal, makes the input `failed`
with the reason, and a person downloads it and runs `add`.

Playwright is an optional dependency group, never a dependency of placewise. Install it and the
browser (into `~/.cache/ms-playwright`; no root needed):

```
uv sync --group browser
uv run playwright install chromium
uv run --group browser python -m packbuild.sources fetch nlsc-taiwan-boundaries
```

In December 2026 no recipe's site let it through: www12.statcan.gc.ca shows a "Verify you are human"
box, and www.tgos.tw and www.data.gov.in answer scripts with HTTP 403. Those files are added by
hand.

**Builds read only locked bytes.** Every input a build reads (`fetch.fetch`, the ArcGIS page
fetchers, HydroLAKES, a file given by hand such as `--pincode-boundaries`) is checked by
`lockfile.verify` against its `sources.lock.json` entry, and the build stops with a
`lockfile.LockError` on an input the lockfile lacks, one it lists with `archived: false`, or bytes
with another SHA-256 (a changed upstream, a stale cache). The message says how to accept them; the
only way is an explicit refresh plus a reviewed lockfile change:

```
uv run python -m packbuild.sources fetch geonames           # or a builder's --refresh: the new bytes go in the archive
uv run python -m packbuild.sources lock --refresh geonames  # the entry moves to them; review and commit in placewise-data
```

There is no switch to build from unlocked bytes, and no lockfile means no build.

**Release blocks.** A lockfile entry may carry `"publish": {"status": "blocked", "reason": ...,
"decision": ..., "parts": [ISO alpha-3, ...]}` (`parts` narrows it to some countries of a
multi-country file). Builds and coverage still read it; releases never carry it. Each builder's
`write_pack` (`packbuild.layer`) writes `.inputs/<name>-<version>.json` in the output folder: every
input the process read, with its SHA-256 and, where a builder called `lockfile.narrow`, the
countries it took. `packbuild.release` refuses a pack with no such record, one built from bytes the
lockfile no longer accepts, and one that meets a block. Two sources are blocked: the Local
Government Directory's reports (`lgd-directory`: its terms are refused, and no pack reads it since
2026.12) and geoBoundaries' China ADM2 (`geoboundaries-chn`, measured only). A block goes when the
maintainer removes it.

**Caveats.** A registry source may carry a `caveat` users must see (`placewise.model.Source`):
ATTRIBUTION.md prints it under the source, and a pack holding the data it concerns carries it in its
manifest, `"caveats": {"<source id>": "<text>"}`, which `index-v3.json` repeats. Only `ocha-cod-ab`
has one: its CHN, CUB, MAR and TJK units name no national upstream and ship on OCHA's CC BY 3.0 IGO
licence (placewise-data `research/sources/ocha-cod-ab.md`; `packbuild.admin2.candidates.caveats`).

## Decision gate

placewise-data's decision register (`decisions/`, Pkl records; its README) pins, for every contested
call, the lockfile entries and dataset files it rests on, and an approval snapshots their hashes.
`packbuild.release` reads the register's `index.json` (beside `datasets/`, or
`$PACKBUILD_DECISIONS`; `packbuild/decisions.py`), recomputes every record's status from those
snapshots against the same lockfile and datasets, and refuses a pack whose inputs record names an
entry a live record depends on unless that record is approved. An approval **expires** when an input
it depends on changes, or a decision it applies is no longer approved. A missing or stale register
refuses the release too. Local builds are not checked.

## Licence gate

A source passes when its licence's only conditions are attribution, notices or non-endorsement
(`placewise.constants.licences`). Each licence id has a family and is admitted once, by a change
that adds its written analysis to placewise-data (`research/licences/<id>.md`, front matter `id`,
`family`, `verdict`) and lists it in `constants.licences.LICENCES` with its name, URL and the notice
`ATTRIBUTION.md` must carry:

| Family | Rule | Examples |
|---|---|---|
| `public-domain` | accepted | US federal works, Natural Earth, CC0, PDDL |
| `attribution` | accepted | CC BY 4.0, CC BY 3.0 IGO, CC BY 2.5 IN, OGL-UK, OGL-Canada, StatCan Open Licence, GODL-India, Etalab 2.0, dl-de/by-2.0, NLOD, Taiwan OGDL, Unicode-3.0, ODC-By, CDLA-Permissive, KOGL Type 1, INEGI |
| `share-alike` | accepted only in `<name>-sa` packs (`packbuild.release` refuses it elsewhere) | ODbL, CC BY-SA 4.0 |
| `non-commercial`, `no-derivatives`, `restricted`, `none` | always refused, analysis or not | CC BY-NC-SA (IHO Sea Areas), no-redistribution terms, unlicensed portals |

Building a `Source` is the gate: an id not in `LICENCES` is refused with a message naming the
analysis it lacks, and an NC or ND id (or one listed with a refused family) is refused outright.
`ATTRIBUTION.md` has a Licences section: each licence once, its URL, its family, a link to its
analysis and its required notice (Unicode License v3's full notice, CC BY's statement of changes).
`python -m packbuild.sources check` holds placewise-data to the same rules: every licence in use
and every listed licence has an analysis whose front matter matches, every source has
`research/sources/<id>.md`, and every `sources.lock.json` entry's SHA-256 is in its source's record.
Each record's front matter says how often its upstream publishes (`updates:`, one of
`packbuild.freshness.UPDATES`; `curated` for placewise's own data alone) and may say when a
maintainer last checked it for newer data (`reviewed:`): from these and the source's date the release
gives each source a review day, which the quality gate's `review` check holds it to
([release.md](release.md); placewise-data's
[stale-data policy](https://github.com/amolvenkataraman/placewise-data/blob/main/docs/stale-data.md)).

Refused sources, whose ids stay in `constants.licences.DENIED_SOURCES`, which no analysis overrides:

- Marine Regions IHO Sea Areas (CC BY-NC-SA 4.0: non-commercial), HydroRIVERS and GADM (no
  redistribution: restricted), WDPA (restricted), the Survey of India portal and the National Water
  Data Portal ("Other (Open)", copyright policy excluding third-party material), LGD/Bharatmaps and
  Bhuvan layers (no licence).
