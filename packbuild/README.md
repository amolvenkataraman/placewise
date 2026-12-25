# packbuild

Builds placewise's data packs from public datasets. It is not in the wheel: users download packs,
only a data release needs this.

```
git clone https://github.com/amolvenkataraman/placewise-data ../placewise-data   # datasets, lockfile
export PACKBUILD_ARCHIVE=~/placewise-raw        # where raw downloads are kept
uv run python -m packbuild.sources fetch uscensus geonames      # checked against the lockfile
uv run python -m packbuild.us --version 2026.12                 # the usa pack
```

Packs land in `~/.placewise/packbuild/out/<name>-<version>/`; convert them to the published `.pw`
format with `uv run python -m packbuild.pack3 convert <dir> ... --out <folder>`
([docs/pack-format.md](../docs/pack-format.md)). Tests are in `tests/packbuild/` and never touch the
network.

| Page | |
|---|---|
| [docs/packs.md](docs/packs.md) | what each pack holds: layers, sources, ids, rules, gaps |
| [docs/sources.md](docs/sources.md) | the raw archive, the lockfile, licences, release blocks and the decision gate |
| [docs/municipal.md](docs/municipal.md) | town borders country by country: the records, checking and building them |
| [docs/metros.md](docs/metros.md) | metro areas and curated regions outside the US, Canada and India |
| [docs/names.md](docs/names.md) | names in every language: gathering, linking, choosing; the language policy |
| [docs/coverage.md](docs/coverage.md) | measuring coverage, the README map, the source studies |
| [docs/release.md](docs/release.md) | building and publishing a whole data release |

## Curated datasets

Country groups, regions, names, time zones and worldviews are curated in placewise-data's
`datasets/` (CC BY 4.0). `packbuild/datasets.py` looks for it beside this repository, or at
`$PACKBUILD_DATASETS`. `python -m packbuild.country_groups`, `packbuild.regions` and
`packbuild.cities` write the copies the package ships into `src/placewise/constants/countries/`.

## Downloads

- With `$PACKBUILD_ARCHIVE` set, every raw file is kept for good, under its source and date
  ([docs/sources.md](docs/sources.md#raw-archive-and-lockfile)).
- The build's own cache is `~/.placewise/packbuild/` (`$PACKBUILD_CACHE`, `--cache-dir`). A build
  that succeeds deletes what it downloaded there; `--keep-downloads` keeps it. It never deletes
  archived files, packs, or files it didn't use. A failed build keeps its downloads for the retry.
- `--refresh` downloads again.

A new builder follows the same rule: `add_keep_downloads(parser)` before parsing,
`delete_downloads(args)` as the last line of `main`, and any downloader of its own returns
`track(path)`.
