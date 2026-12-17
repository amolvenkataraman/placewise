"""`python -m packbuild.coverage PACK_DIR ...`: measure the packs' coverage and write placewise-data's
coverage/computed/<data version>.json and .md (and, with --seed-manual, coverage/manual.csv).
`python -m packbuild.coverage map` draws placewise-data's README map and banner from them
(packbuild.coverage.readme). `python -m packbuild.coverage english PACK_DIR ... --names FILE
[--candidates FILE]` adds the English-name gap (packbuild.localnames.english.gap) to the same
files, from the release's names table.

`local` names are counted against placewise-data's language policy (datasets/languages, read from the
same checkout); the report records its digest.

The population grid is the registry's `ghsl-pop` download: in archive mode the copy
sources.lock.json pins ($PACKBUILD_ARCHIVE), else the download cache; --population reads a file
instead. Nothing is uploaded.
"""

import argparse
import datetime as dt
import logging
import sys
from pathlib import Path

log = logging.getLogger("packbuild.coverage")
BLOCK = 2  # km: 4 km² cells, about 35 million over the world's land


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] == ["map"]:  # the README map (packbuild.coverage.readme): stdlib only
        from . import readme

        return readme.main(argv[1:])
    if argv[:1] == ["english"]:
        return english(argv[1:])
    return measure(argv)


def english(argv):
    """The English-name gap into coverage/computed/<version>.json and .md."""
    from placewise.packs import open_pack

    from .. import datasets
    from ..localnames import features
    from ..localnames.english import gap

    parser = argparse.ArgumentParser(prog="python -m packbuild.coverage english", description=english.__doc__)
    parser.add_argument("packs", nargs="+", type=Path, help="the pack directories the names table is of")
    parser.add_argument("--names", type=Path, required=True, help="names-<version>.tsv.gz")
    parser.add_argument("--candidates", type=Path, help="candidates.tsv.gz: count the names linking found")
    parser.add_argument(
        "--data", type=Path, help="placewise-data checkout (default: beside the datasets folder)"
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    versions = {open_pack(p).version for p in args.packs}
    if len(versions) != 1:
        parser.error(f"the packs have several versions: {sorted(versions)}")
    version = versions.pop()
    section = gap.measure(args.names, features.load(args.packs), args.candidates)
    out = (args.data or datasets.root().parent) / "coverage" / "computed"
    out.mkdir(parents=True, exist_ok=True)
    gap.add_to(out / f"{version}.json", out / f"{version}.md", section, version)
    log.info("wrote %s (english_names) and .md", out / f"{version}.json")
    return 0


def measure(argv):
    from placewise import __version__
    from placewise.packs import open_pack

    from .. import archive, datasets, languages
    from ..fetch import DEFAULT_CACHE, add_keep_downloads, delete_downloads, fetch
    from ..sources import SOURCES, url
    from . import grid, report
    from .compute import Coverage

    parser = argparse.ArgumentParser(
        prog="python -m packbuild.coverage", description=__doc__.split("\n\n")[0]
    )
    parser.add_argument("packs", nargs="+", type=Path, help="pack directories (the world pack among them)")
    parser.add_argument(
        "--data", type=Path, help="placewise-data checkout (default: beside the datasets folder)"
    )
    parser.add_argument("--version", help="data version (default: the packs' own, which must agree)")
    parser.add_argument(
        "--block", type=int, default=BLOCK, help=f"cell size in grid cells (km); default {BLOCK}"
    )
    parser.add_argument("--population", type=Path, help="a GHS-POP .zip or .tif instead of the registry's")
    parser.add_argument(
        "--date", default=dt.date.today().isoformat(), help="the run's date in the report (default: today)"
    )
    parser.add_argument("--views", help="comma-separated worldviews (default: every view the world pack has)")
    parser.add_argument("--seed-manual", action="store_true", help="also (re)seed coverage/manual.csv")
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE, help="download cache")
    add_keep_downloads(parser)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    packs = [open_pack(p) for p in args.packs]
    versions = {p.version for p in packs}
    version = args.version or (versions.pop() if len(versions) == 1 else None)
    if version is None:
        parser.error(f"the packs have several versions ({', '.join(sorted(versions))}): pass --version")
    data = args.data or datasets.root().parent
    path = args.population or fetch(
        url(grid.SOURCE, grid.DOWNLOAD), args.cache_dir / grid.SOURCE, timeout=900
    )
    sha, size = archive.digest(path)
    pop = SOURCES[grid.SOURCE]
    inputs = {
        "population": {
            "source": grid.SOURCE, "file": Path(path).name, "sha256": sha, "size": size,
            "credit": pop.credit, "url": pop.url, "licence": pop.licence, "licence_url": grid.LICENCE_URL,
            "changes": grid.CHANGES,
        }
    }  # fmt: skip
    views = None if args.views is None else [v for v in args.views.split(",") if v]
    folder = data / "datasets" / languages.FOLDER
    if not (folder / f"{languages.WORLD}.json").is_file():
        parser.error(f"no language policy at {folder} (placewise-data's datasets/languages)")
    policy = languages.Policy.load(folder)
    inputs["languages"] = {
        "dataset": f"placewise-data datasets/{languages.FOLDER}",
        "sha256": languages.digest(folder),
        "licence": "CC-BY-4.0",
    }

    cov = Coverage(packs, views=views, policy=policy)
    cov.run(grid.blocks(grid.open_grid(path), args.block))
    doc = report.document(
        cov,
        version,
        inputs,
        args.block,
        f"python -m packbuild.coverage (placewise {__version__})",
        computed=args.date,
    )

    out = data / "coverage" / "computed"
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{version}.json").write_text(report.dumps(doc), encoding="utf-8")
    (out / f"{version}.md").write_text(report.markdown(doc), encoding="utf-8")
    log.info("wrote %s and .md", out / f"{version}.json")
    if args.seed_manual:
        manual = data / "coverage" / "manual.csv"
        existing = report.read_manual(manual.read_text(encoding="utf-8")) if manual.exists() else []
        rows = report.manual_rows(doc, existing)
        manual.write_text(report.write_manual(rows), encoding="utf-8")
        log.info("wrote %s (%d rows)", manual, len(rows))
    for key, (p, a) in report.headline(doc).items():
        log.info("%-16s population %s, land %s", key, report._pct(p), report._pct(a))
    if args.population is None:
        delete_downloads(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
