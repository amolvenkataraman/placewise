"""python -m packbuild.pack3 convert <schema-2 pack dir>... --out <dir> [--names FILE]

Writes `<name>-<version>.pw` per pack into --out, and `<name>-<version>.report.json`, the writer's
report (each section's role, codec, raw and stored bytes, and the sizes under every codec tried).
With --names (packbuild.localnames.ship.tables' names-<version>.tsv.gz), each pack's named layers carry
their location names tables (docs/pack-format.md, "Names tables").
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path

from .convert import convert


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
    c.add_argument("--names", type=Path, help="a names table file (packbuild.localnames tables)")
    args = parser.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    manifests = {src: json.loads((src / "pack.json").read_text(encoding="utf-8")) for src in args.packs}
    tables, policy = {}, None
    if args.names:
        from . import names as nm

        tables = nm.read(args.names, {m["name"] for m in manifests.values()}, where="location")
        policy = nm.policy()
    for src in args.packs:
        manifest = manifests[src]
        names = None
        if args.names:
            names = (tables.get(manifest["name"], {}), policy, nm.decisions(args.names, manifest["name"]))
        stem = f"{manifest['name']}-{manifest['version']}"
        out = args.out / f"{stem}.pw"
        if out.exists():
            sys.exit(f"{out} exists")
        started = time.monotonic()
        report = convert(src, out, level=args.level, threads=args.threads, compress=not args.inflated,
                         dictionaries=not args.no_dictionaries, names=names)  # fmt: skip
        (args.out / f"{stem}.report.json").write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
        print(f"{out}: {report['file_bytes']:,} bytes ({report['raw_bytes']:,} raw), "
              f"{time.monotonic() - started:.1f} s")  # fmt: skip
    return 0


if __name__ == "__main__":
    sys.exit(main())
