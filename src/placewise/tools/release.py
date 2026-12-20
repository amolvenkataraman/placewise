"""python -m placewise.tools.release: what still stands between the checkout and a release. Run by
the workflows that publish (wheels.yml, npm.yml) before they do; exits 1 while anything does.

- A listed difference from earlier answers that no person has approved: an entry of
  `golden/geo-deviations.json` without `approved_by` and `approval`, or one of
  `golden/approved-deviations.json` marked `pending`. Only a person approves.
- A dependency on a git commit: releases are built from released crates.
- Versions that differ: the Python package's (pyproject.toml, `placewise.__version__`), the crates'
  (Cargo.toml, each crate depending on another at it) and the npm package's, the same version in
  PEP 440 and SemVer spelling (0.3.0rc1, 0.3.0-rc.1).
- With `--tag TAG`, a tag that isn't `v` and that version as SemVer spells it, or a development
  version (0.3.0.dev0): PyPI would take whatever pyproject.toml says.
"""

import argparse
import json
import re
import sys
from pathlib import Path

from placewise.tools.geodiff import diff as geodiff
from placewise.tools.golden import diff as golden

_PEP_440 = re.compile(r"(\d+\.\d+\.\d+)(?:(a|b|rc|\.dev)(\d+))?")
_SEMVER = {"a": "alpha", "b": "beta", "rc": "rc", ".dev": "dev"}


def semver(version):
    """A PEP 440 version as Cargo, npm and the release tag spell it: 0.3.0rc1 -> 0.3.0-rc.1."""
    m = _PEP_440.fullmatch(version)
    if not m:
        raise ValueError(f"version {version!r} must be like 0.3.0, 0.3.0rc1 or 0.3.0.dev0")
    release, kind, number = m.groups()
    return f"{release}-{_SEMVER[kind]}.{number}" if kind else release


def version_problems(root, tag=None):
    """What is wrong with the checkout's versions, and with `tag` for them, a line each."""

    def read(path, pattern):
        return re.findall(pattern, (root / path).read_text(encoding="utf-8"), re.MULTILINE)

    python = read("pyproject.toml", r'^version = "([^"]+)"')[0]
    want = semver(python)
    found = [("src/placewise/__init__.py", v, python) for v in
             read("src/placewise/__init__.py", r'^__version__ = "([^"]+)"')]  # fmt: skip
    found += [("Cargo.toml", v, want) for v in read("Cargo.toml", r'^version = "([^"]+)"')]
    for name, spec in read("Cargo.toml", r"^([\w-]+) = \{ (path = [^}]*)\}"):
        version = re.search(r'version = "([^"]+)"', spec)
        found.append((f"Cargo.toml's dependency {name}", version and version[1], want))
    npm = json.loads((root / "web/core/package.json").read_text(encoding="utf-8"))
    found.append(("web/core/package.json", npm["version"], want))
    problems = [
        f"{where} has version {v}, not {w} (pyproject.toml: {python})" for where, v, w in found if v != w
    ]
    if tag is not None:
        if "-dev." in want:
            problems.append(f"{python} is a development version: set the release's")
        if tag != f"v{want}":
            problems.append(f"the tag is {tag}, the version's is v{want}")
    return problems


def blockers(root, tag=None):
    """What blocks a release of the checkout at `root` (as `tag`), a line each."""
    geo = geodiff.load(root / "golden/geo-deviations.json")
    lookups = golden.load_deviations(root / "golden/approved-deviations.json")
    found = [f"not approved: {d.function} {d.kind}: {d.reason}" for d in geo if not d.approved]
    found += [f"not approved: {d.field}: {d.reason}" for d in lookups if d.pending]
    lock = (root / "Cargo.lock").read_text(encoding="utf-8")
    pinned = re.findall(r'name = "([^"]+)"\nversion = "[^"]+"\nsource = "git\+([^"]+)"', lock)
    found += [f"a git dependency: {name} ({source})" for name, source in pinned]
    return found + version_problems(root, tag)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="python -m placewise.tools.release", description=__doc__.split(":")[0]
    )
    parser.add_argument("root", nargs="?", type=Path, default=Path("."), help="the checkout (default: .)")
    parser.add_argument("--tag", help="the release tag, checked against the versions")
    args = parser.parse_args(argv)
    found = blockers(args.root, args.tag)
    print("\n".join(found))
    print(f"{len(found)} thing(s) block a release" if found else "nothing blocks a release")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
