"""The frozen schema-2 release: index.json stays at data 2026.11.1 (maintainer decision, 2026-12-16).

placewise 0.1.x and 0.2.x read only `index.json` and `.tar.xz` archives. They stay on data
2026.11.1, whose release stays published as it is. New data releases publish only `index-v3.json`
and `.pw` packs (packbuild.release): no schema-2 archive and no `index.json` is ever written or
uploaded again, and nothing may replace or add to the 2026.11.1 release.

FROZEN_ASSETS pins every asset of that release (name -> (size, sha256)), as GitHub reported them
(`gh release view 2026.11.1 --repo amolvenkataraman/placewise-data --json assets`, read-only).
`asset_problems` is what packbuild.release refuses before it would upload anything; `view_problems`
compares a live `gh release view` with the pins, so a publish stops if the frozen release changed.
"""

import json
import subprocess

from placewise.constants import packs as consts

FROZEN_TAG = "2026.11.1"
FROZEN_INDEX = "index.json"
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
    would not): the frozen tag itself, an `index.json`, a schema-2 archive, or a name of one of the
    frozen release's packs."""
    problems = []
    if tag == FROZEN_TAG:
        problems.append(f"tag {tag} is the frozen schema-2 release; it is never modified or replaced")
    frozen_packs = {n for n in FROZEN_ASSETS if n.endswith(consts.ARCHIVE_SUFFIX)}
    for name in names:
        if name == FROZEN_INDEX:
            problems.append(
                f"{name}: index.json is frozen at data {FROZEN_TAG}; new releases publish index-v3.json"
            )
        elif name in frozen_packs:
            problems.append(f"{name}: an asset of the frozen {FROZEN_TAG} release")
        elif name.endswith(consts.ARCHIVE_SUFFIX):
            problems.append(f"{name}: no schema-2 archive is published after {FROZEN_TAG}")
        elif FROZEN_TAG in name:
            problems.append(f"{name}: names the frozen {FROZEN_TAG} release's version")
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
