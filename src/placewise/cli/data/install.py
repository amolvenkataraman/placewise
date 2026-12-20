"""`placewise data install` and `update`."""

import sys

from placewise.constants import store as store_const
from placewise.store.operations.ondemand import human_size

from .._common import open_store
from .plan import install_plan, wants_plan


def cmd_install(args):
    store = open_store(args, share_alike=True) if args.share_alike else open_store(args)
    progress = _progress_printer() if sys.stderr.isatty() else None
    if wants_plan(args) == bool(args.names):
        args.usage_parser.print_usage(sys.stderr)
        print(
            "placewise: error: give pack names or plan options (--region, --language ...), not both",
            file=sys.stderr,
        )
        return 2
    if not args.names:
        return install_plan(store, args, progress)
    for name in args.names:
        had = store.installed()
        before = {v: _file_id(store.layout.pack(name, v)) for v in had.get(name, [])}
        path = store.install(name, args.pack_version, progress=progress)
        for extra in sorted(set(store.installed()) - set(had) - {name}):
            print(f"{extra} installed too: {name} requires it")
        version = path.name.removesuffix(store_const.PACK_FILE_SUFFIX)[len(name) + 1 :]  # a dir or a .pw
        state = "installed"
        if version in before:
            state = "already installed" if before[version] == _file_id(path) else "reinstalled"
        print(f"{name} {version} {state}: {path}")


def _file_id(path):
    """What changes when a pack's file or directory is replaced."""
    stat = path.stat()
    return stat.st_ino, stat.st_mtime_ns


def cmd_update(args):
    store = open_store(args)
    progress = _progress_printer() if sys.stderr.isatty() else None
    changes = store.update(args.names or None, progress=progress)
    if not changes:
        print("everything is up to date")
    for name, old, new in changes:
        print(f"{name} {new} rebuilt: replaced" if old == new else f"{name} {old or '(none)'} -> {new}")


def _progress_printer():
    def show(done, total):
        percent = 100 * done // total if total else 100
        end = "\n" if done >= total else ""
        print(f"\rdownloading: {percent:3d}% of {human_size(total)}", end=end, file=sys.stderr, flush=True)

    return show
