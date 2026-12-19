"""python -m placewise.tools.release: what still stands between the checkout and a release. Run by
the workflows that publish (wheels.yml, npm.yml) before they do; exits 1 while anything does.

- A listed difference from earlier answers that no person has approved: an entry of
  `golden/geo-deviations.json` without `approved_by` and `approval`, or one of
  `golden/approved-deviations.json` marked `pending`. Only a person approves.
- A dependency on a git commit: releases are built from released crates.
"""

import re
import sys
from pathlib import Path

from placewise.tools.geodiff import diff as geodiff
from placewise.tools.golden import diff as golden


def blockers(root):
    """What blocks a release of the checkout at `root`, a line each."""
    geo = geodiff.load(root / "golden/geo-deviations.json")
    lookups = golden.load_deviations(root / "golden/approved-deviations.json")
    found = [f"not approved: {d.function} {d.kind}: {d.reason}" for d in geo if not d.approved]
    found += [f"not approved: {d.field}: {d.reason}" for d in lookups if d.pending]
    lock = (root / "Cargo.lock").read_text(encoding="utf-8")
    pinned = re.findall(r'name = "([^"]+)"\nversion = "[^"]+"\nsource = "git\+([^"]+)"', lock)
    return found + [f"a git dependency: {name} ({source})" for name, source in pinned]


def main(root="."):
    found = blockers(Path(root))
    print("\n".join(found))
    print(f"{len(found)} thing(s) block a release" if found else "nothing blocks a release")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
