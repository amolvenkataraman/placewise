"""`placewise attribution`: the data sources, licences and credit lines to show.

By default only the sources of the installed packs (the current version of each), since those are
what an app using this data dir must credit; `--all` lists the whole source registry.
"""

import json
import sys

from ._common import open_store, subparser

INSTALLED = "the installed data packs"


def add_attribution(commands):
    sub = subparser(commands, "attribution", "the data sources, licences and credit lines to show")
    sub.add_argument(
        "--all", action="store_true", help="every source placewise uses, not just the installed packs'"
    )
    form = sub.add_mutually_exclusive_group()
    form.add_argument("--json", action="store_true", help="the sources' registry entries as JSON")
    form.add_argument("--short", action="store_true", help="one credit line per source")
    sub.set_defaults(handler=_cmd_attribution)


def _cmd_attribution(args):
    from placewise import attribution

    only, shared = None, ()
    if not args.all:
        only, shared = _installed_sources(args, attribution)
        if not only:
            print(
                "no packs installed (placewise data install world); "
                "`placewise attribution --all` lists every source",
                file=sys.stderr,
            )
            return 1
    if args.json:
        sources = attribution.load_sources()
        chosen = sources if only is None else {i: s for i, s in sources.items() if i in set(only)}
        print(json.dumps({i: s.to_dict() for i, s in chosen.items()}, indent=2, ensure_ascii=False))
    elif args.short:
        sys.stdout.write(attribution.render_credits(only=only))
    else:
        subject = None if only is None else INSTALLED
        sys.stdout.write(attribution.render_markdown(only=only, subject=subject))
    if shared and not args.json:
        from placewise.constants.licences import ODBL_NOTICE

        packs = ", ".join(f"`{n}`" for n in shared)
        sys.stdout.write("\n" + ODBL_NOTICE.format(packs=packs))
    return 0


def _installed_sources(args, attribution):
    """(the registry source ids the installed packs carry, the share-alike packs among them); ids
    the registry lacks are named on stderr. Share-alike (`-sa`) packs count only while
    data.share_alike is on: otherwise nothing answers from them."""
    from placewise.packs import open_pack
    from placewise.store.resolve.share_alike import is_share_alike

    store = open_store(args)
    names = [n for n in store.installed() if store.settings.share_alike or not is_share_alike(n)]
    packs = [open_pack(store.current(name)) for name in names]
    shared = tuple(p.name for p in packs if is_share_alike(p.name, p.manifest))
    ids = attribution.pack_sources(packs)
    known = attribution.load_sources()
    if unknown := [i for i in ids if i not in known]:
        print(f"not in placewise's source registry, so not listed: {', '.join(unknown)}", file=sys.stderr)
    return [i for i in ids if i in known], shared
