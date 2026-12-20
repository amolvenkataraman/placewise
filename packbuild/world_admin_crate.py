"""The `placewise-world-admin` crate (crates/placewise-world-admin): a data release's world-admin
pack, to compile into a Rust application.

    uv run python -m packbuild.world_admin_crate update ~/release/world-admin-2026.12.pw --pre rc.1
    uv run python -m packbuild.world_admin_crate fetch

`update` points the crate at a release's pack: its data/ gets the pack (ignored by git), its version
and SHA-256, and its sources' credits (ATTRIBUTION.md, sources.json, DISCLAIMER.md); Cargo.toml gets
the crate's version, the data's (2026.12 is 2026.12.0, with `--pre rc.1` 2026.12.0-rc.1), and the
SPDX expression of the sources' licences. Commit all but the pack.

`fetch` downloads that pack from its data release, for building or publishing the crate, and refuses
any other bytes than the committed SHA256 names.
"""

import argparse
import hashlib
import json
import re
import shutil
import sys
import urllib.request
from pathlib import Path

from placewise import attribution
from placewise.constants.licences import LICENCES, PUBLIC_DOMAIN
from placewise.constants.store import RELEASE_URL

from .build_manifest import DATA_REPO

ROOT = Path(__file__).resolve().parents[1]
CRATE = ROOT / "crates/placewise-world-admin"
PACK = "world-admin"
CODE_LICENCE = "(Apache-2.0 OR MIT)"
MAX_BYTES = 10_000_000  # of the packed crate: crates.io's limit
_TIMEOUT_S = 60


def licence_expression(records):
    """The SPDX expression of the crate: the code's licence, and every licence of the sources'
    `records` (attribution.source_records). Public-domain sources without a licence of their own
    (`LicenseRef-public-domain`) ask nothing; any other id SPDX lacks is refused, as tools that read
    the expression (cargo-deny, crates.io) would."""
    ids = sorted({r["licence"] for r in records.values()})
    custom = [i for i in ids if i.startswith("LicenseRef-") and LICENCES[i].family != PUBLIC_DOMAIN]
    if custom:
        raise ValueError(
            f"no SPDX id for licence(s) {', '.join(custom)}: they can't be in a crate's `license`"
        )
    return " AND ".join([CODE_LICENCE, *(i for i in ids if not i.startswith("LicenseRef-"))])


def crate_version(version, pre=None):
    """Data 2026.12 as Cargo spells it: 2026.12.0, or 2026.12.0-rc.1 with `pre` "rc.1"."""
    year, month, patch = (*(int(p) for p in version.split(".")), 0)[:3]
    return f"{year}.{month}.{patch}" + (f"-{pre}" if pre else "")


def update(pack, crate=CRATE, pre=None):
    """Point the crate at the `.pw` file `pack`; returns the crate's version."""
    from placewise import _core

    pack, data = Path(pack), Path(crate) / "data"
    manifest = json.loads(_core.Pack(str(pack)).manifest)
    if manifest["name"] != PACK:
        raise ValueError(f"{pack} is the pack {manifest['name']!r}, not {PACK!r}")
    sources = manifest["sources"]
    records = attribution.source_records(sources)
    expression, version = licence_expression(records), crate_version(manifest["version"], pre)
    data.mkdir(parents=True, exist_ok=True)
    texts = {
        "VERSION": manifest["version"],
        "SHA256": hashlib.sha256(pack.read_bytes()).hexdigest(),
        "ATTRIBUTION.md": attribution.render_markdown(only=sources, subject="the world-admin pack"),
        "sources.json": json.dumps(records, indent=2, ensure_ascii=False) + "\n",
        "DISCLAIMER.md": (ROOT / "DISCLAIMER.md").read_text(encoding="utf-8"),
    }
    for name, text in texts.items():
        (data / name).write_text(text, encoding="utf-8", newline="\n")
    shutil.copyfile(pack, data / f"{PACK}.pw")
    toml = Path(crate) / "Cargo.toml"
    text = toml.read_text(encoding="utf-8")
    for key, value in (("version", version), ("license", expression)):
        text = re.sub(rf'^{key} = ".*"$', f'{key} = "{value}"', text, count=1, flags=re.MULTILINE)
    toml.write_text(text, encoding="utf-8", newline="\n")
    return version


def fetch(crate=CRATE, url=None):
    """Download the pack the crate names into its data/ and check it; returns its path. One there
    already with the right bytes is kept."""
    data = Path(crate) / "data"
    version = (data / "VERSION").read_text(encoding="utf-8")
    want = (data / "SHA256").read_text(encoding="utf-8")
    target = data / f"{PACK}.pw"
    if target.is_file() and hashlib.sha256(target.read_bytes()).hexdigest() == want:
        return target
    url = url or f"{RELEASE_URL.format(repo=DATA_REPO, tag=version)}{PACK}-{version}.pw"
    with urllib.request.urlopen(url, timeout=_TIMEOUT_S) as response:
        body = response.read(MAX_BYTES + 1)
    if (got := hashlib.sha256(body).hexdigest()) != want:
        raise ValueError(f"{url}: sha256 {got}, not the {want} of {data / 'SHA256'}")
    partial = target.with_suffix(".part")
    partial.write_bytes(body)
    partial.replace(target)
    return target


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="python -m packbuild.world_admin_crate", description=__doc__.split("\n\n")[0]
    )
    sub = parser.add_subparsers(dest="command", required=True)
    one = sub.add_parser("update", help="point the crate at a release's world-admin pack")
    one.add_argument("pack", type=Path, help="world-admin-<version>.pw")
    one.add_argument("--pre", help="a prerelease of the crate: rc.1")
    two = sub.add_parser("fetch", help="download the pack the crate names, checked")
    two.add_argument("--url", help="where from (default: its data release; file:// works)")
    args = parser.parse_args(argv)
    if args.command == "update":
        print(f"placewise-world-admin {update(args.pack, pre=args.pre)}")
    else:
        print(fetch(url=args.url))
    return 0


if __name__ == "__main__":
    sys.exit(main())
