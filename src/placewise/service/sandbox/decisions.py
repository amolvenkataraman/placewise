"""The decision register under /decisions/: placewise-data's `decisions/` folder, read-only.

    GET /decisions/index.json     the register's index: every record (computed status, expiry,
                                  dependencies, places, focus, views, labels, its text as markdown)
                                  and the view codes' full names
    GET /decisions/<name>.md      INDEX.md or README.md

Only those names, directly inside the folder, are served: no subfolders, no hidden files, nothing a
symlink leads out to. The records themselves (`NNNN-<slug>.pkl`) are not served: placewise-data
renders them into index.json (`pkl eval`, its scripts/decisions.py). The Sandbox reads it to walk
the maintainer through each record on the map (docs/sandbox.md, "The decision register"); approving
stays a git edit in placewise-data (`scripts/decisions.py approve`).
"""

import os
import re
from pathlib import Path

from placewise.constants.server import ENV_DECISIONS

DECISIONS_PREFIX = "/decisions/"
# the one file of the folder that isn't markdown; entries are NNNN-<slug>.md, plus INDEX/README
_SERVED = re.compile(r"index\.json|[A-Za-z0-9][A-Za-z0-9_-]*\.md")
# a source checkout's root: this file is <root>/src/placewise/service/sandbox/decisions.py
_CHECKOUT = Path(__file__).resolve().parents[4]


def default_decisions(environ=None, checkout=_CHECKOUT):
    """The decisions folder to serve when --decisions isn't given: $PLACEWISE_DECISIONS, else
    ../placewise-data/decisions beside a placewise source checkout when it is there; else None."""
    environ = os.environ if environ is None else environ
    if environ.get(ENV_DECISIONS):
        return Path(environ[ENV_DECISIONS])
    if (checkout / "pyproject.toml").is_file():
        beside = checkout.parent / "placewise-data" / "decisions"
        if (beside / "index.json").is_file():
            return beside
    return None


def check_decisions(folder):
    """`folder` as a Path when it holds a register (index.json); ValueError otherwise."""
    folder = Path(folder)
    if not (folder / "index.json").is_file():
        raise ValueError(f"no decision register at {folder} (expected {folder / 'index.json'})")
    return folder


def served_name(rest):
    """The file name a URL path after /decisions/ asks for, when it is one the register serves."""
    return rest if _SERVED.fullmatch(rest) else None
