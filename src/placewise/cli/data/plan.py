"""`placewise data plan` and `placewise data install --region ...`: the packs a set of languages,
regions, worldviews and kinds needs from the release, chosen by the pack resolver (#21,
docs/pack-planning.md "Resolver"; placewise-store's, the one npm's resolvePacks runs)."""

from placewise.store.operations.ondemand import human_size
from placewise.store.resolve import Preferences
from placewise.store.resolve.preferences import DEFAULT_KINDS


def add_preference_options(parser):
    """The resolver's preferences as options (each repeatable or comma-separated)."""
    parser.add_argument(
        "--regions",
        "--region",
        dest="region",
        action="append",
        default=[],
        metavar="CODE",
        help="ISO 3166-1 alpha-2 or ISO 3166-2 code, or * for everywhere (default: world-wide packs only)",
    )
    parser.add_argument(
        "--bbox", action="append", default=[], metavar="S,W,N,E", help="a box (west > east crosses 180°)"
    )
    parser.add_argument(
        "--languages",
        "--language",
        dest="language",
        action="append",
        default=[],
        metavar="TAG",
        help="BCP-47 tag, or local (the default): a names pack joins for each other language",
    )
    parser.add_argument(
        "--worldviews",
        "--worldview",
        dest="worldview",
        action="append",
        default=[],
        metavar="VIEW",
        help="an official-boundary view: IN, CN ...",
    )
    parser.add_argument(
        "--kinds",
        "--kind",
        dest="kind",
        action="append",
        default=[],
        metavar="KIND",
        help=f"location pack kinds: country, postal, parks ... (default: {','.join(DEFAULT_KINDS)})",
    )


def wants_plan(args):
    return any(getattr(args, k) for k in ("region", "bbox", "language", "worldview", "kind"))


def preferences(args, share_alike):
    def split(values):
        return [v.strip() for item in values for v in item.split(",") if v.strip()]

    boxes = []
    for box in args.bbox:
        try:
            boxes.append(tuple(float(v) for v in box.split(",")))
        except ValueError:
            raise ValueError(f"--bbox {box!r}: expected four numbers, S,W,N,E") from None
    return Preferences.make(
        languages=split(args.language) or ["local"],
        regions=[*split(args.region), *boxes],
        worldviews=["de_facto", *split(args.worldview)],
        kinds=split(args.kind) or DEFAULT_KINDS,
        share_alike=share_alike,
    )


def resolution(store, args):
    return store.resolve(preferences(args, store.settings.share_alike))


def print_plan(r):
    """The resolution, one pack per line in install order, then the totals, fallbacks and gaps."""
    rows = [(c.name, c.kind, c.action, human_size(c.size_bytes), "; ".join(c.reasons)) for c in r.packs]
    if rows:
        width = [max(len(row[i]) for row in rows) for i in range(4)]
        for row in rows:
            print("  ".join(f"{v:<{w}}" for v, w in zip(row, width, strict=False)) + "  " + row[4])
    print(
        f"{len(r.packs)} pack(s) of release {r.version}: {human_size(r.download_bytes)} to download, "
        f"{human_size(r.installed_bytes)} inflated"
    )
    for c in r.optional:
        print(f"optional: {c.name} ({human_size(c.size_bytes)}; {'; '.join(c.reasons)})")
    print_gaps(r)
    for name, version in r.stale:
        print(f"stale: {name} {version} (not version {r.version})")


def cmd_plan(args, open_store):
    print_plan(resolution(open_store(args), args))


def install_plan(store, args, progress):
    """Install every pack the resolution needs that isn't installed at its version, in order."""
    r = resolution(store, args)
    for c in r.packs:
        if c.action == "keep":
            print(f"{c.name} {r.version} already installed")
            continue
        path = store.install(c.name, r.version, progress=progress)
        print(f"{c.name} {r.version} installed: {path}")
    print_gaps(r)


def print_gaps(r):
    """Each gap, but names packs left out because their location pack isn't chosen as one line:
    there is one per pack kind not asked for."""
    unjoined = sorted({g.note.split(" ", 1)[0] for g in r.gaps if g.what == "names"})
    for g in r.gaps:
        if g.what != "names":
            print(f"gap: {g.what} {g.value} for {g.region}: {g.note}")
    if unjoined:
        print(f"not chosen: {len(unjoined)} names pack(s) of location packs not chosen (add their --kind)")
