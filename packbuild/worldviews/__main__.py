"""python -m packbuild.worldviews check [--world-pack DIR [--water-pack DIR]] [--register PATH]
                                     [--natural-earth COUNTRIES_SHP DISPUTED_SHP | --no-natural-earth]
python -m packbuild.worldviews builtin [--out PATH]      # the engine's built-in worldview tables
python -m packbuild.worldviews gate [--register PATH]   # may placewise be released with them?
python -m packbuild.worldviews trace [--register PATH] [--list]  # every contested string's decision"""

import argparse
import sys
from pathlib import Path

from . import PackIds, Register, check, load, tables
from . import __doc__ as package_doc


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="python -m packbuild.worldviews", description=package_doc.split("\n\n")[0]
    )
    sub = parser.add_subparsers(dest="command", required=True)
    c = sub.add_parser("check", help="validate datasets/worldviews and datasets/names/overrides.json")
    c.add_argument(
        "--world-pack", type=Path, help="a built world pack: check ids and Natural Earth's columns"
    )
    c.add_argument("--water-pack", type=Path, help="a built world-water pack: check water ids")
    c.add_argument("--register", type=Path, help="decisions/index.json (default: beside the datasets)")
    ne = c.add_mutually_exclusive_group()
    ne.add_argument(
        "--natural-earth",
        nargs=2,
        type=Path,
        metavar=("COUNTRIES_SHP", "DISPUTED_SHP"),
        help="check every ne_name against these Natural Earth files (default: the raw archive's, "
        "when $PACKBUILD_ARCHIVE has them)",
    )
    ne.add_argument("--no-natural-earth", action="store_true", help="skip the ne_name check")
    b = sub.add_parser("builtin", help="write the engine's built-in tables (crates/placewise-engine/data)")
    b.add_argument("--out", type=Path, default=Path(__file__).resolve().parents[2] / tables.BUILTIN)
    g = sub.add_parser(
        "gate", help="refuse a package release whose built-in tables apply unapproved decisions"
    )
    g.add_argument("--register", type=Path, help="decisions/index.json (default: beside the datasets)")
    t = sub.add_parser(
        "trace", help="list every contested string with its decision; fail on any citing none (G3)"
    )
    t.add_argument("--register", type=Path, help="decisions/index.json (default: beside the datasets)")
    t.add_argument("--list", action="store_true", help="print every string, not only the untraced")
    args = parser.parse_args(argv)
    if args.command == "trace":
        return _trace(args)

    if args.command == "gate":
        from .. import decisions, lockfile

        problems = decisions.check_builtin(lockfile.load(), args.register)
        for p in problems:
            print(f"- {p}")
        print("refusing to release" if problems else "the built-in worldview tables may be released")
        return 1 if problems else 0
    docs = load()
    if args.command == "builtin":
        problems = check(docs, Register.load())
        if problems:
            sys.exit("the dataset is not valid:\n" + "\n".join(problems))
        compiled = tables.compile_tables(docs)
        manifest = tables.write_builtin(compiled, args.out, tables.dataset_hashes())
        counts = f"{len(compiled.assign)} assignments, {len(compiled.names)} names"
        units = f"{len(compiled.units)} view-only units"
        print(f"{args.out}: {counts}, {units}, decisions {', '.join(manifest['decisions'])}")
        return 0
    if args.water_pack and not args.world_pack:
        parser.error("--water-pack needs --world-pack")
    packs = PackIds.read(args.world_pack, args.water_pack) if args.world_pack else None
    from .ne_names import NaturalEarth

    if args.no_natural_earth:
        ne = None
    elif args.natural_earth:
        ne = NaturalEarth.read(*args.natural_earth)
    else:
        ne = NaturalEarth.from_archive()
        if ne is None:
            print("ne_name not checked: no Natural Earth files in the raw archive ($PACKBUILD_ARCHIVE)")
    problems = check(docs, Register.load(args.register), packs, ne)
    for p in problems:
        print(p)
    counts = ", ".join(
        f"{len(docs[k][f])} {k}"
        for k, f in (
            ("areas", "areas"),
            ("units", "units"),
            ("subdivisions", "subdivisions"),
            ("names", "names"),
            ("maritime", "disputes"),
            ("overrides", "overrides"),
        )
    )
    print(f"{counts}: " + (f"{len(problems)} problems" if problems else "valid"))
    return 1 if problems else 0


def _trace(args):
    import json

    from .. import datasets
    from . import trace

    root = Path(datasets.root())
    index = args.register or root.parent / "decisions" / "index.json"
    statuses = trace.statuses(index)
    found = trace.trace(
        load(),
        set(statuses),
        trace.load_extra(root),
        trace.repo_rules(),
        trace.country_table(),
        trace.register_strings(json.loads(Path(index).read_text(encoding="utf-8"))),
    )
    missing = trace.untraced(found, set(statuses))
    for t in found if args.list else missing:
        print(t.line(statuses))
    cited = sorted({t.decision for t in found if t not in missing})
    by_status = {}
    for d in cited:
        by_status.setdefault(statuses[d], []).append(d)
    summary = "; ".join(f"{s} {len(ids)}" for s, ids in sorted(by_status.items()))
    print(f"{len(found)} contested strings, {len(missing)} untraced; decisions cited: {summary}")
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
