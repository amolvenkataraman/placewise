"""Prepare a data release from built packs and, only when asked twice, publish it with `gh`.

    uv run python -m packbuild.release --packs ~/.placewise/packbuild/out/world-2026.12 \\
        ~/.placewise/packbuild/out/usa-2026.12 --pw ~/.placewise/packbuild/pw/world-2026.12.pw \\
        ~/.placewise/packbuild/pw/usa-2026.12.pw --out ~/.placewise/packbuild/release/2026.12

`--packs` are the built pack directories, which every check below reads; `--pw` their schema-3
conversions (packbuild.pack3), one per pack at the same name and version: these are what a release
publishes. Into --out it writes the `.pw` packs, `index-v3.json` (packbuild.pack3.index), the
frozen `index.json` pointer (below), `ATTRIBUTION.md` (only the sources these packs use, after
the disclaimer), a copy of the repo's `DISCLAIMER.md`, `build-manifest.json`
(packbuild.build_manifest: the code and lockfile commits and the sha256 of every input and
output), `SHA256SUMS`, and `release-notes.md` (the release description, not an asset). The
directory is a complete mirror. It then prints the `gh release create` command it would run.
`--publish` runs it, and is refused unless PLACEWISE_ALLOW_PUBLISH=1 is set as well.

**index.json is frozen at data 2026.11.1** (packbuild.frozen; maintainer decision 2026-12-16).
placewise 0.1.x and 0.2.x stay on that release, which stays published as it is. They fetch
`releases/latest/download/index.json`, so every release uploads the same `index.json`, byte for
byte: the pointer (packbuild/frozen-index.json), 2026.11.1's index with absolute URLs at that
release. No release writes another `index.json` or a schema-2 `.tar.xz`, and `publish` refuses a
release without the pointer, any other bytes under its name, and any tag or asset that would touch
the 2026.11.1 release (and, before uploading, checks it is still exactly as pinned). After
publishing, `python -m packbuild.frozen check` confirms the latest release serves the pointer.

Every output is byte-for-byte reproducible: preparing the same packs twice gives the same files.

Share-alike sources (placewise.constants.licences.SHARE_ALIKE) may only be in a share-alike pack,
one whose name ends in `-sa` (placewise.constants.packs.SHARE_ALIKE_SUFFIX); any other pack that
lists one is refused.

The release asset budget (packbuild.planner, docs/pack-planning.md): a release whose assets would
number more than ASSET_BUDGET (800, under GitHub's 1,000) is refused before anything is written.

Release blocks (packbuild.lockfile): every pack needs the record of the inputs it was built from
(`.inputs/<name>-<version>.json` in its output folder, written by packbuild's write_pack), and a
pack is refused if that record is missing, if an input's bytes are not the ones sources.lock.json
accepts, or if sources.lock.json blocks publishing an input it used (`"publish": {"status":
"blocked", ...}`, until the maintainer signs off). Local builds may use blocked inputs; no release
may.

Decision gate (packbuild.decisions): a pack built from an input that a record of placewise-data's
decision register depends on carries strings that record decides, and is refused unless the record
is approved and its approval has not expired (an input it depends on changed, or a decision it
applies is no longer approved). The gate recomputes every record's status from the register's
index.json against this lockfile and placewise-data's datasets, and refuses a missing or stale
register.
"""

import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from placewise import attribution
from placewise.constants import packs as consts
from placewise.constants.store import PACK_FILE_SUFFIX, PACK_VERSION_PATTERN
from placewise.packs import open_pack

from . import build_manifest, decisions, frozen, lockfile
from .pack3 import index as pack3_index
from .planner.units import Policy

DATA_REPO = "amolvenkataraman/placewise-data"  # GitHub owner/name; releases hold the assets
ALLOW_PUBLISH_ENV = "PLACEWISE_ALLOW_PUBLISH"
ATTRIBUTION_FILE = "ATTRIBUTION.md"
DISCLAIMER_FILE = "DISCLAIMER.md"
DISCLAIMER = Path(__file__).resolve().parents[1] / DISCLAIMER_FILE  # the repo's; every release ships it
SUMS_FILE = "SHA256SUMS"
NOTES_FILE = "release-notes.md"
_REPO_PATTERN = r"[A-Za-z0-9-]+/[A-Za-z0-9._-]+"
ASSET_BUDGET = Policy().budget  # release assets at most; the planner holds schema-3 packs to it
# index-v3.json, index.json (the frozen pointer), ATTRIBUTION.md, DISCLAIMER.md, build-manifest.json,
# SHA256SUMS
_OTHER_ASSETS = 6


@dataclass(frozen=True)
class ReleasePlan:
    """A prepared release directory: what `publish` uploads and describes."""

    out_dir: Path
    version: str  # every pack's (lockstep): the default release tag
    packs: tuple[str, ...]  # pack names, in the order given
    pw: tuple[Path, ...]  # the schema-3 packs, in the order given
    index_v3: Path
    index: Path  # the frozen index.json pointer (packbuild.frozen), the same bytes in every release
    attribution: Path
    disclaimer: Path
    manifest: Path
    sums: Path
    notes: Path  # the release description, not uploaded

    @property
    def assets(self) -> tuple[Path, ...]:
        """The files a release uploads, the index first."""
        return (
            self.index_v3, self.index, self.attribution, self.disclaimer, self.manifest, self.sums, *self.pw
        )  # fmt: skip


def prepare_release(
    pack_dirs, out_dir, lock=None, budget=ASSET_BUDGET, pw=(), provenance=None
) -> ReleasePlan:
    """Check the built packs in `pack_dirs` and release their schema-3 conversions `pw` (one
    `<name>-<version>.pw` per pack directory) into `out_dir`. Everything is checked before anything
    is written; the pack directories and `.pw` files are left as they are. `lock` is the
    sources.lock.json whose entries and publish blocks the packs' inputs are checked against
    (default: placewise-data's, packbuild.lockfile.default_path). A release of more than `budget`
    assets is refused, and so is one that would touch the frozen 2026.11.1 release
    (packbuild.frozen). `provenance`: the manifest's `code` and `data` parts (default: read from
    git, packbuild.build_manifest.provenance)."""
    pack_dirs = [Path(p) for p in pack_dirs]
    pw = [Path(p) for p in pw]
    out_dir = Path(out_dir)
    if not pack_dirs:
        raise ValueError("no packs to release")
    if (assets := len(pw) + _OTHER_ASSETS) > budget:
        raise ValueError(
            f"{assets} release assets over the budget of {budget}: plan fewer, larger packs "
            "(python -m packbuild.planner, docs/pack-planning.md)"
        )
    lock = Path(lock) if lock is not None else lockfile.default_path()
    if not lock.is_file():
        raise ValueError(
            f"no {lockfile.NAME} at {lock}: a release checks every pack's inputs against it (and its "
            f"publish blocks); check out placewise-data beside placewise or set ${lockfile.ENV_LOCKFILE}"
        )
    entries = lockfile.load(lock)
    manifests = [_manifest(p) for p in pack_dirs]
    names = [m["name"] for m in manifests]
    if dupes := sorted({n for n in names if names.count(n) > 1}):
        raise ValueError(f"pack(s) given more than once: {', '.join(dupes)}")
    known = attribution.load_sources()
    for path, m in zip(pack_dirs, manifests, strict=True):
        if m["schema"] != consts.SCHEMA:
            raise ValueError(
                f"{path}: pack {m['name']!r} has schema {m['schema']}; "
                f"a release takes only schema-{consts.SCHEMA} packs (rebuild it with this packbuild)"
            )
        expected = f"{m['name']}-{m['version']}"
        if path.name != expected:
            raise ValueError(f"{path}: pack {m['name']} {m['version']} must be in a directory {expected}")
        if unknown := [s for s in m["sources"] if s not in known]:
            raise ValueError(f"{path}: source(s) {', '.join(unknown)} are not in the source registry")
        share_alike = [s for s in m["sources"] if known[s].share_alike]
        if share_alike and not m["name"].endswith(consts.SHARE_ALIKE_SUFFIX):
            raise ValueError(
                f"{path}: pack {m['name']!r} carries share-alike source(s) {', '.join(share_alike)}; "
                f"they may only go in a share-alike pack, named <name>{consts.SHARE_ALIKE_SUFFIX}"
            )
        if m["name"].endswith(consts.SHARE_ALIKE_SUFFIX):
            _check_share_alike(path, m, known)
        open_pack(path, verify=True)
    released = {f"{m['name']}-{m['version']}{PACK_FILE_SUFFIX}" for m in manifests}
    given = [p.name for p in pw]
    pw_manifests = {p: _pw_manifest(p) for p in pw}
    # what each published pack cites: its .pw's sources (the conversion adds the worldview tables'
    # and names tables' own)
    sources_of = {f"{m['name']}-{m['version']}": set(m.get("sources", ())) for m in pw_manifests.values()}
    for p, m in pw_manifests.items():
        if unknown := [s for s in m.get("sources", ()) if s not in known]:
            raise ValueError(f"{p}: source(s) {', '.join(unknown)} are not in the source registry")
        share_alike = [s for s in m.get("sources", ()) if known[s].share_alike]
        if share_alike and not m["name"].endswith(consts.SHARE_ALIKE_SUFFIX):
            raise ValueError(
                f"{p}: pack {m['name']!r} carries share-alike source(s) {', '.join(share_alike)}; "
                f"they may only go in a share-alike pack, named <name>{consts.SHARE_ALIKE_SUFFIX}"
            )
    # names packs have no schema-2 form: they are checked by their targets and their own decisions;
    # nor has a pack derived from one given here (world-admin, `derived_from` the world pack): it is
    # checked by that pack's inputs and its own worldview tables
    if strays := sorted(
        p.name
        for p in pw
        if p.name not in released
        and pw_manifests[p].get("kind") != "names"
        and not _derived_from(pw_manifests[p], sources_of)
    ):
        raise ValueError(
            f"schema-3 pack(s) with no schema-2 pack of the same version here: {', '.join(strays)}"
        )
    if missing := sorted(released - set(given)):
        raise ValueError(
            f"no schema-3 pack given for {', '.join(missing)}: releases after data {frozen.FROZEN_TAG} "
            "publish only .pw packs (convert them with python -m packbuild.pack3)"
        )
    if dupes := sorted({n for n in given if given.count(n) > 1}):
        raise ValueError(f"schema-3 pack(s) given more than once: {', '.join(dupes)}")
    if len(versions := {m["version"] for m in manifests}) != 1:
        raise ValueError(
            f"a release is one version (lockstep); these packs are at {', '.join(sorted(versions))}"
        )
    version = versions.pop()
    other = (pack3_index.INDEX_V3_JSON, frozen.FROZEN_INDEX, ATTRIBUTION_FILE, DISCLAIMER_FILE)
    other += (build_manifest.NAME, SUMS_FILE)
    blocked = frozen.asset_problems(version, [*other, *given])
    blocked += [p for path in pack_dirs for p in lockfile.release_problems(path, entries)]
    blocked += decisions.check_release(pack_dirs, entries, pw=pw)
    blocked += decisions.check_names(pw_manifests, entries)
    if blocked:
        raise ValueError("refusing to release:\n" + "\n".join(f"- {p}" for p in blocked))
    index_doc = pack3_index.build(pw, budget=budget, assets=assets)  # urls: the file names
    input_rows = build_manifest.inputs(pack_dirs, entries)
    prov = provenance if provenance is not None else build_manifest.provenance(lock)

    out_dir.mkdir(parents=True, exist_ok=True)
    pw_out = tuple(_copy_into(p, out_dir) for p in pw)
    index_v3 = pack3_index.write_doc(out_dir, index_doc)
    index = out_dir / frozen.FROZEN_INDEX
    shutil.copyfile(frozen.POINTER, index)
    attr = out_dir / ATTRIBUTION_FILE
    used = dict.fromkeys(s for m in [*manifests, *pw_manifests.values()] for s in m.get("sources", ()))
    attr.write_text(attribution.render_markdown(only=used), encoding="utf-8")
    disclaimer = out_dir / DISCLAIMER_FILE
    shutil.copyfile(DISCLAIMER, disclaimer)
    outputs = build_manifest.outputs((index_v3, index, attr, disclaimer, *pw_out))
    manifest = build_manifest.write(out_dir, build_manifest.build(version, prov, input_rows, outputs))
    sums = out_dir / SUMS_FILE
    listed = sorted((index_v3, index, attr, disclaimer, manifest, *pw_out), key=lambda p: p.name)
    sums.write_text("".join(f"{build_manifest.sha256(p)}  {p.name}\n" for p in listed), encoding="utf-8")
    notes = out_dir / NOTES_FILE
    english = _english_notes(lock.parent / "coverage" / "computed" / f"{version}.json")
    notes.write_text(_notes(names, version, index_doc["packs"]) + english, encoding="utf-8")
    return ReleasePlan(
        out_dir, version, tuple(names), pw_out, index_v3, index, attr, disclaimer, manifest, sums, notes
    )


def publish(plan, repo=DATA_REPO, tag=None, dry_run=True):
    """The `gh release create` command for `plan`. dry_run (the default) prints it and runs
    nothing; dry_run=False runs it, and only when PLACEWISE_ALLOW_PUBLISH=1 is set. Either way a
    tag or asset that would touch the frozen 2026.11.1 release is refused (packbuild.frozen); for
    real, so is a manifest that names no clean commit, and (on the data repository) a frozen release
    that no longer matches its pins."""
    tag = plan.version if tag is None else tag
    if not re.fullmatch(PACK_VERSION_PATTERN, tag):
        raise ValueError(f"tag {tag!r} must be a CalVer data version like 2026.11 or 2026.11.1")
    if not re.fullmatch(_REPO_PATTERN, repo):
        raise ValueError(f"repo {repo!r} must be a GitHub owner/name")
    problems = frozen.asset_problems(tag, [p.name for p in plan.assets])
    if plan.index.is_file():
        problems += frozen.pointer_problems(plan.index)
    if problems:
        raise ValueError("refusing to publish:\n" + "\n".join(f"- {p}" for p in problems))
    cmd = [
        "gh", "release", "create", tag,
        "--repo", repo,
        "--title", f"placewise data {tag}",
        "--notes-file", str(plan.notes),
        "--latest",  # placewise reads releases/latest/download/index-v3.json
        *[str(p) for p in plan.assets],
    ]  # fmt: skip
    print(shlex.join(cmd))
    if dry_run:
        return cmd
    if os.environ.get(ALLOW_PUBLISH_ENV) != "1":
        raise PermissionError(f"publishing uploads data; set {ALLOW_PUBLISH_ENV}=1 to allow it")
    if missing := [p.name for p in (plan.notes, *plan.assets) if not p.is_file()]:
        raise FileNotFoundError(f"release file(s) missing from {plan.out_dir}: {', '.join(missing)}")
    problems = build_manifest.publish_problems(json.loads(plan.manifest.read_text(encoding="utf-8")))
    if repo == DATA_REPO:
        problems += frozen.view_problems(frozen.view(repo))
    if problems:
        raise ValueError("refusing to publish:\n" + "\n".join(f"- {p}" for p in problems))
    subprocess.run(cmd, check=True)
    return cmd


def _manifest(path):
    manifest = path / consts.PACK_JSON
    if not manifest.is_file():
        raise ValueError(f"{path} is not a pack (no {consts.PACK_JSON})")
    doc = json.loads(manifest.read_text(encoding="utf-8"))
    for key in ("name", "version", "schema", "sources"):
        if key not in doc:
            raise ValueError(f"{manifest}: missing {key!r}")
    return doc


def _pw_manifest(path):
    """The manifest of a `.pw` file."""
    from placewise import _core

    return json.loads(_core.Pack(str(path)).manifest)


def _derived_from(manifest, sources_of):
    """Whether a schema-3 pack is derived from a pack of this release (`derived_from`, as
    packbuild.world_admin writes it, names `<name>-<version>` of one; `sources_of` maps each to its
    sources) and cites only that pack's sources."""
    origin = manifest.get("derived_from")
    return origin in sources_of and set(manifest.get("sources", ())) <= sources_of[origin]


def _copy_into(path, out_dir):
    target = out_dir / path.name
    if path.resolve() != target.resolve():
        shutil.copyfile(path, target)
    return target


# what every -sa pack's manifest must carry (ODbL 4.2: the licence and the copyright notice in the
# database; packbuild.osm.sa.ABOUT)
SHARE_ALIKE_NOTICES = ("share_alike", "licence", "licence_url", "attribution", "notice")


def _check_share_alike(path, m, known):
    """A -sa pack holds share-alike data only (OSM never shares a file with other data: the ODbL's
    Collective Database carve-out) and carries its licence and notices in its manifest."""
    if other := [s for s in m["sources"] if not known[s].share_alike]:
        raise ValueError(
            f"{path}: share-alike pack {m['name']!r} also holds {', '.join(other)}; a -sa pack holds "
            "share-alike data only (placewise-data research/licences/ODbL-1.0.md)"
        )
    if missing := [k for k in SHARE_ALIKE_NOTICES if not m.get(k)]:
        raise ValueError(f"{path}: share-alike pack {m['name']!r} lacks {', '.join(missing)} in pack.json")
    if m.get("fallback"):
        raise ValueError(f"{path}: share-alike pack {m['name']!r} may not name a fallback")


def _share_alike_notes(names, entries):
    sa = [n for n in names if entries[n].get("share_alike")]
    if not sa:
        return []
    first = entries[sa[0]]
    return [
        "",
        f"**Share-alike packs** ({', '.join(sa)}): {first['attribution']}, under the "
        f"{first['licence']} ({first['licence_url']}). {first['notice']} They are opt-in: placewise uses "
        "them only with `data.share_alike = true` (`placewise data share-alike on`). Each is the whole "
        "Derivative Database, offered here free; whoever redistributes one (bundled in an app, say) "
        "keeps it under the ODbL and offers it too. See placewise's docs/share-alike.md.",
    ]


def _english_notes(coverage_json):
    """The release's English-name gap (placewise-data coverage/computed/<version>.json,
    `english_names`: python -m packbuild.coverage english), reported on every release."""
    from .localnames.english import fallback, gap

    doc = json.loads(coverage_json.read_text(encoding="utf-8")) if coverage_json.is_file() else {}
    section = doc.get(gap.SECTION)
    if not section:
        return (
            "\nEnglish-name gap: not measured for this release (python -m packbuild.coverage english "
            "--names names-<version>.tsv.gz).\n"
        )
    f = section["world"]["features"]
    total = sum(f.values()) or 1
    parts = ", ".join(f"{c} {f[c]:,} ({f[c] / total:.1%})" for c in fallback.CLASSES)
    return f"\nEnglish-name gap ({total:,} named features): {parts}. By country: {coverage_json.name}.\n"


def _notes(names, version, entries):
    lines = [
        "Data packs for placewise 0.3 and later. Install with `placewise data install <pack>`; in auto",
        "mode (the default) country packs also install when a lookup first needs them.",
        "",
        f"placewise 0.1.x and 0.2.x stay on data {frozen.FROZEN_TAG}: this release's index.json is the",
        f"frozen one, whose packs download from the {frozen.FROZEN_TAG} release.",
        "",
    ]
    lines += ["| Pack | Kind | Version | Download | Installed | Sources |", "|---|---|---|---|---|---|"]
    for name in names:
        entry = entries[name]
        lines.append(
            f"| {name} | {entry['kind']} | {version} | {entry['size_bytes'] / 1e6:.1f} MB "
            f"| {entry['installed_bytes'] / 1e6:.1f} MB | {', '.join(entry['sources'])} |"
        )
    lines += _share_alike_notes(names, entries)
    lines += [
        "",
        f"Credits and licences: {ATTRIBUTION_FILE}. Checksums: {SUMS_FILE} and index-v3.json. What it "
        f"was built from (code and lockfile commits, every input's sha256): {build_manifest.NAME}. "
        "The data stays under its sources' licences.",
        "",
        f'Provided "as is" and "where is", with no warranty and no legal liability: {DISCLAIMER_FILE}.',
    ]
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m packbuild.release", description=__doc__.split("\n")[0])
    parser.add_argument(
        "--packs", nargs="+", type=Path, required=True, metavar="DIR", help="built pack directories"
    )
    parser.add_argument(
        "--pw", nargs="+", type=Path, required=True, metavar="FILE",
        help="their schema-3 packs (.pw), one per pack: what the release publishes",
    )  # fmt: skip
    parser.add_argument("--out", type=Path, required=True, metavar="DIR", help="release directory to write")
    parser.add_argument("--tag", help="release tag (default: the packs' version)")
    parser.add_argument("--repo", default=DATA_REPO, help=f"GitHub owner/name (default {DATA_REPO})")
    parser.add_argument(
        "--publish", action="store_true", help=f"create the GitHub release (needs {ALLOW_PUBLISH_ENV}=1)"
    )
    args = parser.parse_args(argv)
    if args.publish and os.environ.get(ALLOW_PUBLISH_ENV) != "1":
        print(f"refusing to publish: set {ALLOW_PUBLISH_ENV}=1 as well as --publish", file=sys.stderr)
        return 2
    plan = prepare_release(args.packs, args.out, pw=args.pw)
    for path in (*plan.assets, plan.notes):
        print(f"{path.stat().st_size:>12,}  {path}")
    publish(plan, repo=args.repo, tag=args.tag, dry_run=not args.publish)
    return 0


if __name__ == "__main__":
    sys.exit(main())
