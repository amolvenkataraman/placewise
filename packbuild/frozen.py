"""The frozen schema-2 release: index.json stays at data 2026.11.1 (maintainer decision, 2026-12-16).

placewise 0.1.x and 0.2.x read only `index.json` and `.tar.xz` archives, from
`https://github.com/amolvenkataraman/placewise-data/releases/latest/download/index.json`, and
resolve each pack's URL against that URL. They stay on data 2026.11.1, whose release stays
published as it is. New data releases publish `index-v3.json` and `.pw` packs (packbuild.release):
no schema-2 archive is ever written or uploaded again, and nothing may replace or add to the
2026.11.1 release.

**The pointer.** So that `releases/latest/download/index.json` keeps answering once a newer
release is "latest", every new release also uploads `index.json`: the same bytes every time,
POINTER (`packbuild/frozen-index.json`, sha256 POINTER_SHA256). It is 2026.11.1's index.json with
each pack's URL made absolute, at the 2026.11.1 release (`pointer_bytes` derives it), so an old
client still installs exactly the 2026.11.1 archives it always did (their size and sha256 are
unchanged). `pointer_problems` is what packbuild.release refuses, and placewise-data's attest workflow
checks the same digest (tests/packbuild/test_frozen.py keeps the two equal);
`latest_problems` (`python -m packbuild.frozen check`) checks the live "latest" release.

FROZEN_ASSETS pins every asset of that release (name -> (size, sha256)), as GitHub reported them
(`gh release view 2026.11.1 --repo amolvenkataraman/placewise-data --json assets`, read-only).
`asset_problems` is what packbuild.release refuses before it would upload anything; `view_problems`
compares a live `gh release view` with the pins, so a publish stops if the frozen release changed.
"""

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

from placewise.constants import packs as consts
from placewise.constants.store import DEFAULT_INDEX_URL

from .build_manifest import DATA_REPO

FROZEN_TAG = "2026.11.1"
FROZEN_INDEX = "index.json"
# the frozen release's downloads, beside the latest release's index that 0.1.x and 0.2.x read
FROZEN_DOWNLOAD = DEFAULT_INDEX_URL.replace("/latest/download/index.json", f"/download/{FROZEN_TAG}/")
POINTER = Path(__file__).with_name("frozen-index.json")
POINTER_SHA256 = "988ed50e5ad3e222d67a4526bf2dd27150bc21acb0f51fbc9e4d536ca49d8342"
FROZEN_ASSETS = {
    "ATTRIBUTION.md": (43334, "556a026aafe9e4e9d4f11fa122a14d95388807cb062ad654f6855d11615a222f"),
    "DISCLAIMER.md": (1855, "a32addab4d83e6ed1674b21182be3588b0d5efb950d8508c04b8dbd715fb497e"),
    "SHA256SUMS": (1535, "6cc863a480355517838bf1ef948fe42aa5d48fdcce77a46128e6e4c9c0b3a0e2"),
    "index.json": (8977, "f644618441d35e487d6ce1ccf28fce63742984f09576d2fa16f55cbcfbb0b321"),
    "can-2026.11.1.tar.xz": (23257420, "3264c259ffa55f220e4f41bd34306f5015c6386ac8c3638a6e50adbec87090e7"),
    "can-parks-2026.11.1.tar.xz": (
        8994532,
        "d27b83a53f5a55188c13fb80549d7b8d3997f5a2e8614aeb4ec86af76ecb014a",
    ),
    "eur-parks-2026.11.1.tar.xz": (
        19756500,
        "7f4ee0df405eddfd39a2c03c303674de77d54f2fd63a1ecfd6bbf94362bbca4d",
    ),
    "ind-2026.11.1.tar.xz": (17892484, "111fd23d9b9de0a5feeaef72c43c300467ff00ada5ab806d93a23bc0416bcb29"),
    "usa-2026.11.1.tar.xz": (29240860, "e64009486122116ea6d27ef12f106171f533325ca3cbe803f6591c601d5203ba"),
    "usa-parks-2026.11.1.tar.xz": (
        28770992,
        "a62fc48c9d1ca4063f7529261a319421c7eb2e7d60cc8ba4718ae29b0eedf067",
    ),
    "usa-parks-local-2026.11.1.tar.xz": (
        15772592,
        "23ed1d7fc807ef9cfb7ae35ad99002ed62a4ccf8264f01b86a15eb69ec92295c",
    ),
    "usa-zip-2026.11.1.tar.xz": (
        25799564,
        "c58cceac098ecd9dc4b82a3b5fd8d13174ed79af909bedce4ea9fd13fadb48c4",
    ),
    "world-2026.11.1.tar.xz": (14316396, "222ef1f82251571cd9d2f9e3decd82f67150f201d84dfca29441a45667d54222"),
    "world-notable-2026.11.1.tar.xz": (
        12956164,
        "3e2a4f61face7fb1279af2cdc376024318a77541157820aa4160294cdf2e7e15",
    ),
    "world-parks-2026.11.1.tar.xz": (
        307428,
        "c877e1c354bccaee0968a92c53de796edeabacfaec7fd0bb55e2e7e310fe4079",
    ),
    "world-postal-2026.11.1.tar.xz": (
        9815440,
        "485453ff1e9a0bc129851763c475fb85a7b1c8f3b26fc7175faa05daa77ee6b4",
    ),
    "world-towns-2026.11.1.tar.xz": (
        2497040,
        "91d51dbfcc7a8809b803d93222eb786df844c9bb008d5256dc2d898165f2c50b",
    ),
    "world-water-2026.11.1.tar.xz": (
        28763500,
        "1ed57af536ef64366d1d4585bcebf66346b85407f54c2c8d0d341b14e8299573",
    ),
}


def asset_problems(tag, names):
    """Why a release `tag` with assets `names` would touch the frozen schema-2 release ([] if it
    would not): the frozen tag itself, a schema-2 archive, a name of one of the frozen release's
    packs, or no `index.json` (every release carries the pointer; its bytes: pointer_problems)."""
    problems = []
    if tag == FROZEN_TAG:
        problems.append(f"tag {tag} is the frozen schema-2 release; it is never modified or replaced")
    frozen_packs = {n for n in FROZEN_ASSETS if n.endswith(consts.ARCHIVE_SUFFIX)}
    for name in names:
        if name == FROZEN_INDEX:
            continue
        if name in frozen_packs:
            problems.append(f"{name}: an asset of the frozen {FROZEN_TAG} release")
        elif name.endswith(consts.ARCHIVE_SUFFIX):
            problems.append(f"{name}: no schema-2 archive is published after {FROZEN_TAG}")
        elif FROZEN_TAG in name:
            problems.append(f"{name}: names the frozen {FROZEN_TAG} release's version")
    if FROZEN_INDEX not in names:
        problems.append(
            f"no {FROZEN_INDEX}: every release carries the frozen pointer ({POINTER.name}), or placewise "
            f"0.1.x and 0.2.x find none at releases/latest/download/{FROZEN_INDEX}"
        )
    return problems


def pointer_bytes(original):
    """The pointer from the frozen release's own index.json bytes: every pack's relative URL made
    absolute at the frozen release, nothing else changed (same layout: two-space indent, newline)."""
    doc = json.loads(original)
    for entry in doc["packs"].values():
        if "://" not in entry["url"]:
            entry["url"] = FROZEN_DOWNLOAD + entry["url"]
    return (json.dumps(doc, indent=2, ensure_ascii=False) + "\n").encode()


def pointer_problems(path):
    """Why the file at `path` is not the pointer, byte for byte ([] if it is)."""
    path = Path(path)
    if not path.is_file():
        return [f"{path.name}: missing (every release carries the frozen pointer, {POINTER.name})"]
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != POINTER_SHA256:
        return [
            f"{path.name}: sha256 {digest}, not the frozen pointer's {POINTER_SHA256} "
            f"(copy {POINTER} as it is)"
        ]
    return []


def check_pointer(data):
    """Problems with the pointer document `data` (bytes) against the pins ([] if none): each pack
    must be a frozen archive, at its absolute URL in the frozen release, with its pinned size and
    sha256, and every frozen archive must be listed."""
    doc = json.loads(data)
    problems = []
    archives = {n: pin for n, pin in FROZEN_ASSETS.items() if n.endswith(consts.ARCHIVE_SUFFIX)}
    listed = set()
    for name, entry in doc.get("packs", {}).items():
        file = f"{name}-{entry.get('version')}{consts.ARCHIVE_SUFFIX}"
        listed.add(file)
        if entry.get("url") != FROZEN_DOWNLOAD + file:
            problems.append(f"{name}: url {entry.get('url')!r}, not {FROZEN_DOWNLOAD + file}")
        if (entry.get("size_bytes"), entry.get("sha256")) != archives.get(file):
            problems.append(f"{name}: not the frozen {file}")
    problems += [f"{n}: not listed" for n in sorted(set(archives) - listed)]
    return problems


def view_problems(doc):
    """Differences between a `gh release view FROZEN_TAG --json tagName,assets` document and the pins
    ([] if the frozen release is exactly as pinned)."""
    if doc.get("tagName") != FROZEN_TAG:
        return [f"expected release {FROZEN_TAG}, got {doc.get('tagName')!r}"]
    live = {}
    for a in doc.get("assets", []):
        digest = str(a.get("digest") or "")
        live[a["name"]] = (int(a["size"]), digest.removeprefix("sha256:") or None)
    problems = [f"{FROZEN_TAG}: {n} is missing" for n in sorted(set(FROZEN_ASSETS) - set(live))]
    problems += [f"{FROZEN_TAG}: {n} was added" for n in sorted(set(live) - set(FROZEN_ASSETS))]
    for name in sorted(set(live) & set(FROZEN_ASSETS)):
        size, sha = live[name]
        if (size, sha) != FROZEN_ASSETS[name]:
            problems.append(
                f"{FROZEN_TAG}: {name} is {size} bytes, sha256 {sha}; pinned {FROZEN_ASSETS[name]}"
            )
    return problems


def view(repo):
    """The frozen release as `gh release view` reports it (read-only)."""
    cmd = ["gh", "release", "view", FROZEN_TAG, "--repo", repo, "--json", "tagName,assets"]
    done = subprocess.run(cmd, check=True, capture_output=True, text=True)
    return json.loads(done.stdout)


def latest_problems(doc):
    """Why the "latest" release, as `gh release view --json tagName,assets` reports it, would leave
    placewise 0.1.x and 0.2.x without data 2026.11.1 ([] if it would not): its index.json must be
    the frozen release's own or the pointer."""
    tag = doc.get("tagName")
    digests = {a["name"]: str(a.get("digest") or "").removeprefix("sha256:") for a in doc.get("assets", [])}
    expected = FROZEN_ASSETS[FROZEN_INDEX][1] if tag == FROZEN_TAG else POINTER_SHA256
    if FROZEN_INDEX not in digests:
        return [f"latest release {tag}: no {FROZEN_INDEX}; placewise 0.1.x and 0.2.x would get a 404"]
    if digests[FROZEN_INDEX] != expected:
        return [f"latest release {tag}: {FROZEN_INDEX} has sha256 {digests[FROZEN_INDEX]}, not {expected}"]
    return []


def latest(repo):
    """The latest release as `gh release view` reports it (read-only)."""
    cmd = ["gh", "release", "view", "--repo", repo, "--json", "tagName,assets"]
    done = subprocess.run(cmd, check=True, capture_output=True, text=True)
    return json.loads(done.stdout)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m packbuild.frozen", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check", help="the latest release still serves data 2026.11.1 to 0.1.x and 0.2.x")
    check.add_argument("--repo", default=DATA_REPO, help=f"GitHub owner/name (default {DATA_REPO})")
    args = parser.parse_args(argv)
    problems = check_pointer(POINTER.read_bytes()) + latest_problems(latest(args.repo))
    problems += view_problems(view(args.repo))
    for p in problems:
        print(p, file=sys.stderr)
    if not problems:
        print(f"ok: {args.repo} latest serves the frozen {FROZEN_INDEX} ({FROZEN_TAG})")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
