"""python -m packbuild.pack3 convert <schema-2 pack dir>... --out <dir> [--worldviews | --no-worldviews]
    [--names FILE] [--prebuilt]
python -m packbuild.pack3 prebuilt <pack.pw>... --out <dir> [--per-feature]

Writes `<name>-<version>.pw` per pack into --out, and `<name>-<version>.report.json`, the writer's
report (each section's role, codec, raw and stored bytes, and the sizes under every codec tried).
The world and world-water packs get the worldview tables (docs/pack-format.md, "Worldview
tables"), compiled from placewise-data's `datasets/worldviews` (packbuild.datasets.root(), or
--worldviews DIR); --no-worldviews leaves them out.
With --names (packbuild.localnames.ship.tables' names-<version>.tsv.gz), each pack's named layers carry
their location names tables (docs/pack-format.md, "Names tables").
The `ind` pack carries India's retired ids and their successors (packbuild/ind/retired.json) up to
the table's `until` release (docs/pack-format.md, "Retired ids").
With --prebuilt, and for every pack `prebuilt` is given, the packs carry their prebuilt indexes
(docs/pack-format.md, "Prebuilt indexes"): k-d trees of point layers and the border trees of
polygon layers, computed from the pack by the reader's own code; every other section keeps its
bytes, so the answers are the same. `prebuilt --per-feature` adds every feature's own border tree
and point-in-polygon bands (left out of published packs: the store adds them when it inflates one).
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path

from .convert import convert
from .prebuilt import convert_prebuilt, with_prebuilt


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m packbuild.pack3", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    c = sub.add_parser("convert", help="schema-2 pack directories to schema-3 files")
    c.add_argument("packs", nargs="+", type=Path)
    c.add_argument("--out", type=Path, required=True)
    c.add_argument("--level", type=int, default=19, help="zstd level (default 19)")
    c.add_argument("--threads", type=int, default=os.cpu_count() or 1)
    c.add_argument("--inflated", action="store_true", help="write the inflated form (every section raw)")
    c.add_argument("--no-dictionaries", action="store_true")
    w = c.add_mutually_exclusive_group()
    w.add_argument("--worldviews", type=Path, help="the datasets folder to compile them from")
    w.add_argument("--no-worldviews", action="store_true", help="write no worldview tables")
    c.add_argument("--names", type=Path, help="a names table file (packbuild.localnames tables)")
    c.add_argument("--prebuilt", action="store_true", help="add the prebuilt indexes")
    p = sub.add_parser("prebuilt", help="write schema-3 packs again with their prebuilt indexes")
    p.add_argument("packs", nargs="+", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--level", type=int, default=19, help="zstd level (default 19)")
    p.add_argument("--threads", type=int, default=os.cpu_count() or 1)
    p.add_argument("--inflated", action="store_true", help="write the inflated form (every section raw)")
    p.add_argument("--no-dictionaries", action="store_true")
    p.add_argument("--per-feature", action="store_true", help="add every feature's border tree and bands")
    args = parser.parse_args(argv)
    if args.command == "prebuilt":
        return _prebuilt(args)
    from packbuild.ind import retired as retired_ids

    retired = retired_ids.load()
    tables = None
    if not args.no_worldviews:
        from packbuild import worldviews
        from packbuild.worldviews.tables import compile_tables

        if not worldviews.path("areas", args.worldviews).is_file():
            sys.exit(
                f"no worldview dataset at {worldviews.path('areas', args.worldviews).parent}: check out "
                "placewise-data beside placewise, set $PACKBUILD_DATASETS or pass --worldviews DIR "
                "(--no-worldviews: none)"
            )
        tables = compile_tables(worldviews.load(args.worldviews))
    args.out.mkdir(parents=True, exist_ok=True)
    manifests = {src: json.loads((src / "pack.json").read_text(encoding="utf-8")) for src in args.packs}
    name_tables, policy = {}, None
    if args.names:
        from . import names as nm

        name_tables = nm.read(args.names, {m["name"] for m in manifests.values()}, where="location")
        policy = nm.policy()
    for src in args.packs:
        manifest = manifests[src]
        names = None
        if args.names:
            decisions = nm.decisions(args.names, manifest["name"])
            names = (name_tables.get(manifest["name"], {}), policy, decisions)
        stem = f"{manifest['name']}-{manifest['version']}"
        out = args.out / f"{stem}.pw"
        if out.exists():
            sys.exit(f"{out} exists")
        started = time.monotonic()
        write = convert_prebuilt if args.prebuilt else convert
        report = write(src, out, level=args.level, threads=args.threads, compress=not args.inflated,
                       dictionaries=not args.no_dictionaries, worldviews=tables, names=names,
                       retired=retired)  # fmt: skip
        (args.out / f"{stem}.report.json").write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
        print(f"{out}: {report['file_bytes']:,} bytes ({report['raw_bytes']:,} raw), "
              f"{time.monotonic() - started:.1f} s")  # fmt: skip
    return 0


def _prebuilt(args):
    args.out.mkdir(parents=True, exist_ok=True)
    for src in args.packs:
        out = args.out / src.name
        if out.exists() or out.resolve() == src.resolve():
            sys.exit(f"{out} exists")
        started = time.monotonic()
        report = with_prebuilt(src, out, level=args.level, threads=args.threads, compress=not args.inflated,
                               dictionaries=not args.no_dictionaries,
                               per_feature=args.per_feature)  # fmt: skip
        report_path = args.out / f"{src.name.removesuffix('.pw')}.report.json"
        report_path.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
        print(f"{out}: {report['file_bytes']:,} bytes ({report['raw_bytes']:,} raw), "
              f"{time.monotonic() - started:.1f} s")  # fmt: skip
    return 0


if __name__ == "__main__":
    sys.exit(main())
