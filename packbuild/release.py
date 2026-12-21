"""Prepare a data release from built packs and, only when asked twice, publish it with `gh`.

    uv run python -m packbuild.release --packs ~/.placewise/packbuild/out/world-2026.12 \\
        ~/.placewise/packbuild/out/usa-2026.12 --pw ~/.placewise/packbuild/pw/world-2026.12.pw \\
        ~/.placewise/packbuild/pw/usa-2026.12.pw --plan plan-2026.12.json \\
        --names names-2026.12.tsv.gz --previous 2026.11.1/index-v3.json \\
        --out ~/.placewise/packbuild/release/2026.12

`--packs` are the built pack directories, which every check below reads; `--pw` their schema-3
conversions (packbuild.pack3), one per pack at the same name and version: these are what a release
publishes. Into --out it writes the `.pw` packs, `index-v3.json` (packbuild.pack3.index), the
frozen `index.json` pointer (below), `ATTRIBUTION.md` (only the sources these packs use, after
the disclaimer), a copy of the repo's `DISCLAIMER.md`, `build-manifest.json`
(packbuild.build_manifest: the code and lockfile commits and the sha256 of every input and
output), `plan.json` (`--plan`, the planner's plan the packs were built to: a release must be
exactly its plan's packs, and have the asset count the plan held to budget, which includes the
attestation bundle placewise-data's attest workflow makes at publish), `SHA256SUMS`, and
`release-notes.md` (the release description, not an asset). The directory is a complete mirror
but for that bundle. It then prints the `gh release create` command it would run.
`--publish` runs it, and is refused unless PLACEWISE_ALLOW_PUBLISH=1 is set as well.
`--prerelease` publishes the same files without making them the latest release, which clients read
(docs/self-hosting.md, "Trying a release before it is out").

index-v3.json is also the release's mirror list: beside each pack's sha256 its `mirrors` name the
places holding these files, the release's own page on GitHub first (RELEASE_URL), then each
`--mirror`. Wherever a copy of index-v3.json is read from, a pack missing beside it is fetched
from there.

**Only what changed is uploaded** (docs/decisions-0.3.md, "Only what changed is downloaded"). The
release starts from `--previous`, the last release's index-v3.json. Every pack of the release is
given as a `.pw`: those rebuilt at this version are uploaded; one at an earlier version must be the
very file `--previous` lists for it (version and sha256), and is listed again from its own
release, not uploaded. Each entry names its pack by `path` under a mirror's base
(`2026.12.1/world-2026.12.1.pw`, never a URL), so a mirror holds `<base>/<version>/` for every
release. `releases.json` lists every release with its schema and index: `--releases` (the last
release's) with this one added. The index is refused when it is incomplete or malformed
(release_checks.index_problems); `publish` refuses a tag other than the packs' version and, for
real, a pack listed from an earlier release that isn't at its path on GitHub with its size and
sha256, and once published reads every file the index names back from there.

**index.json is frozen at data 2026.11.1** (packbuild.frozen; maintainer decision 2026-12-16).
placewise 0.1.x and 0.2.x stay on that release, which stays published as it is. They fetch
`releases/latest/download/index.json`, so every release uploads the same `index.json`, byte for
byte: the pointer (packbuild/frozen-index.json), 2026.11.1's index with absolute URLs at that
release. No release writes another `index.json` or a schema-2 `.tar.xz`, and `publish` refuses a
release without the pointer, any other bytes under its name, and any tag or asset that would touch
the 2026.11.1 release (and, before uploading, checks it is still exactly as pinned). After
publishing, `python -m packbuild.frozen check` confirms the latest release serves the pointer.

Every output is byte-for-byte reproducible. Share-alike sources
(placewise.constants.licences.SHARE_ALIKE) may only be in a share-alike pack, one whose name ends in
`-sa` (placewise.constants.packs.SHARE_ALIKE_SUFFIX); any other pack that lists one is refused.

The release asset budget (packbuild.planner, docs/pack-planning.md): more than ASSET_BUDGET assets
(800, under GitHub's 1,000) are refused before anything is written.

Release blocks (packbuild.lockfile): every pack needs the record of the inputs it was built from
(`.inputs/<name>-<version>.json` in its output folder, written by packbuild's write_pack), and a
pack is refused if that record is missing, if an input's bytes are not the ones sources.lock.json
accepts, or if sources.lock.json blocks publishing an input it used (`"publish": {"status":
"blocked", ...}`, until the maintainer signs off). Local builds may use blocked inputs; no release
may.

Quality gate (packbuild.quality): the engine opens the prepared directory and is asked what it
answers (`--names`, `--previous`); a finding known-gaps.pkl doesn't list stops the publish step.

Decision gate (packbuild.decisions): a pack built from an input that a record of placewise-data's
register depends on carries strings that record decides, and is refused unless the record is
approved and its approval has not expired (an input it depends on changed, or a decision it applies
is no longer approved). The gate recomputes every status from the register's index.json against
this lockfile and placewise-data's datasets, and refuses a missing or stale register.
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

from . import build_manifest, datasets, decisions, frozen, lockfile, quality, release_checks, release_coverage
from .pack3 import index as pack3_index
from .planner.units import EXTRA_ASSETS, Policy
from .release_checks import check_excluded_names, check_plan, check_share_alike, index_problems, pack_path
from .release_mirrors import PUBLIC_BASE, RELEASES_JSON, release_mirrors, releases_doc, write_releases
from .release_notes import ATTRIBUTION_FILE, DISCLAIMER_FILE, SUMS_FILE, english_notes, notes_markdown

DATA_REPO = "amolvenkataraman/placewise-data"  # GitHub owner/name; releases hold the assets
ALLOW_PUBLISH_ENV = "PLACEWISE_ALLOW_PUBLISH"  # placewise.constants.config reserves it
DISCLAIMER = Path(__file__).resolve().parents[1] / DISCLAIMER_FILE  # the repo's; every release ships it
NOTES_FILE = "release-notes.md"
_REPO_PATTERN = r"[A-Za-z0-9-]+/[A-Za-z0-9._-]+"
ASSET_BUDGET = Policy().budget  # release assets at most; the planner holds schema-3 packs to it
PLAN_FILE = "plan.json"  # the planner's plan-<version>.json the packs were built to
# the other assets: index-v3.json, releases.json, index.json (the frozen pointer), ATTRIBUTION.md,
# DISCLAIMER.md, build-manifest.json, SHA256SUMS, plan.json and coverage-<version>.json
# (packbuild.planner.units EXTRA_ASSETS, the count the plan holds to budget); the attestations live
# in GitHub's attestations API, not in the release
_OTHER_ASSETS = len(EXTRA_ASSETS)


@dataclass(frozen=True)
class ReleasePlan:
    """A prepared release directory: what `publish` uploads and describes."""

    out_dir: Path
    version: str  # every pack's (lockstep): the default release tag
    packs: tuple[str, ...]  # pack names, in the order given
    pw: tuple[Path, ...]  # the schema-3 packs this release publishes, in the order given
    index_v3: Path
    index: Path  # the frozen index.json pointer (packbuild.frozen), the same bytes in every release
    attribution: Path
    disclaimer: Path
    manifest: Path
    sums: Path
    notes: Path  # the release description, not uploaded
    plan: Path | None = None  # plan.json, when the release was given its plan
    coverage: Path | None = None  # coverage-<version>.json, when placewise-data has that report
    releases: Path | None = None  # releases.json: every release with its schema and index
    carried: tuple[str, ...] = ()  # packs listed again from an earlier release, not uploaded

    @property
    def assets(self) -> tuple[Path, ...]:
        """The files a release uploads, the index first."""
        given = [p for p in (self.plan, self.coverage) if p]
        return (
            self.index_v3, *(p for p in (self.releases,) if p), self.index, self.attribution,
            self.disclaimer, self.manifest, self.sums, *given, *self.pw,
        )  # fmt: skip


def prepare_release(
    pack_dirs, out_dir, lock=None, budget=ASSET_BUDGET, pw=(), provenance=None, plan=None, mirrors=(),
    previous=None, releases=None,
) -> ReleasePlan:  # fmt: skip
    """Check the built packs in `pack_dirs` and release their schema-3 conversions `pw` (one
    `<name>-<version>.pw` per pack directory) into `out_dir`. Everything is checked before anything
    is written; the pack directories and `.pw` files are left as they are.

    The release starts from `previous`, the last release's index-v3 document: a `.pw` in `pw` at an
    earlier version than the packs' is one that didn't change, and must be the very file `previous`
    lists for it (version and sha256). It is listed again at its path in its own release's directory,
    and not uploaded; it needs no pack directory. Every entry is found by `path` under a mirror's
    base (`<version>/<name>-<version>.pw`), and the index is refused if it is incomplete or
    malformed (release_checks.index_problems). `releases.json` is `releases` (the last release's
    document) with this release added, or started from data 2026.11.1 and `previous`'s release.

    `lock` is the
    sources.lock.json whose entries and publish blocks the packs' inputs are checked against
    (default: placewise-data's, packbuild.lockfile.default_path). A release of more than `budget`
    assets is refused, and so is one that would touch the frozen 2026.11.1 release
    (packbuild.frozen). `provenance`: the manifest's `code` and `data` parts (default: read from
    git, packbuild.build_manifest.provenance). `plan`: the planner's plan-<version>.json the packs
    were built to, released as plan.json; the packs and the asset count must be the plan's.
    `mirrors`: base URLs of copies of the release, in order, listed in index-v3.json
    (release_mirrors). placewise-data's computed coverage report of the version, beside `lock`, is
    released in short form as coverage-<version>.json (packbuild.release_coverage), listed in
    index-v3.json's `files`; a release with a plan must have one."""
    pack_dirs = [Path(p) for p in pack_dirs]
    pw = [Path(p) for p in pw]
    out_dir = Path(out_dir)
    if not pack_dirs:
        raise ValueError("no packs to release")
    # plan.json is written only when the plan is given
    if (assets := len(pw) + _OTHER_ASSETS - (plan is None)) > budget:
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
    if len(versions := {m["version"] for m in manifests}) != 1:
        raise ValueError(
            f"a release's new packs are one version (lockstep); these packs are at "
            f"{', '.join(sorted(versions))}"
        )
    version = versions.pop()
    pw_manifests = {p: _pw_manifest(p) for p in pw}
    # the files of earlier releases listed again (name -> entry), and this release's own
    carried = _carried(pw_manifests, version, previous)
    pw = [p for p in pw if pw_manifests[p]["version"] == version]
    pw_manifests = {p: pw_manifests[p] for p in pw}
    if not pw:
        raise ValueError(f"no pack of version {version} given: a release publishes at least one new pack")
    assets -= len(carried)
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
            check_share_alike(path, m, known)
        open_pack(path, verify=True)
    released = {f"{m['name']}-{m['version']}{PACK_FILE_SUFFIX}" for m in manifests}
    given = [p.name for p in pw]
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
    every = [m["name"] for m in pw_manifests.values()] + list(carried)
    if dupes := sorted({n for n in every if every.count(n) > 1}):
        raise ValueError(f"pack(s) given at two versions: {', '.join(dupes)}")
    computed = release_coverage.computed_path(lock.parent, version)
    if not computed.is_file():
        assets -= 1
        if plan is not None:
            raise ValueError(f"no coverage report at {computed}: run python -m packbuild.coverage first")
    planned = check_plan(plan, version, every, assets) if plan is not None else None
    other = (pack3_index.INDEX_V3_JSON, RELEASES_JSON, frozen.FROZEN_INDEX, ATTRIBUTION_FILE, DISCLAIMER_FILE)
    other += (build_manifest.NAME, SUMS_FILE, *((PLAN_FILE,) if planned else ()))
    other += (release_coverage.file_name(version),) if computed.is_file() else ()
    blocked = frozen.asset_problems(version, [*other, *given])
    blocked += [p for path in pack_dirs for p in lockfile.release_problems(path, entries)]
    blocked += decisions.check_release(pack_dirs, entries, pw=pw)
    blocked += decisions.check_names(pw_manifests, entries)
    blocked += check_excluded_names(pw, lock.parent, required=plan is not None)
    if blocked:
        raise ValueError("refusing to release:\n" + "\n".join(f"- {p}" for p in blocked))
    index_doc = _index_doc(pw, carried, version, budget=budget, assets=assets, mirrors=mirrors)
    # the credits of exactly the sources its packs name; an unregistered one is a KeyError
    cited = {s for e in index_doc["packs"].values() for s in e["sources"]}
    index_doc["sources"] = attribution.source_records(cited)
    report = release_coverage.add_to(index_doc, lock.parent, lock)  # (file name, bytes), or None
    if malformed := index_problems(index_doc):
        raise ValueError(
            "refusing an incomplete or malformed index:\n" + "\n".join(f"- {p}" for p in malformed)
        )
    releases_out = releases_doc(version, previous, releases)
    input_rows = build_manifest.inputs(pack_dirs, entries)
    prov = provenance if provenance is not None else build_manifest.provenance(lock)

    out_dir.mkdir(parents=True, exist_ok=True)
    pw_out = tuple(_copy_into(p, out_dir) for p in pw)
    index_v3 = pack3_index.write_doc(out_dir, index_doc)
    releases_json = write_releases(out_dir, releases_out)
    index = out_dir / frozen.FROZEN_INDEX
    shutil.copyfile(frozen.POINTER, index)
    attr = out_dir / ATTRIBUTION_FILE
    used = dict.fromkeys(
        s for m in [*manifests, *pw_manifests.values(), *carried.values()] for s in m.get("sources", ())
    )
    attr.write_text(attribution.render_markdown(only=used), encoding="utf-8")
    disclaimer = out_dir / DISCLAIMER_FILE
    shutil.copyfile(DISCLAIMER, disclaimer)
    if plan_out := out_dir / PLAN_FILE if planned else None:
        plan_out.write_bytes(planned)
    if coverage := out_dir / report[0] if report else None:
        coverage.write_bytes(report[1])
    written = (index_v3, releases_json, index, attr, disclaimer, *(p for p in (plan_out, coverage) if p))
    outputs = build_manifest.outputs((*written, *pw_out))
    manifest = build_manifest.write(out_dir, build_manifest.build(version, prov, input_rows, outputs))
    sums = out_dir / SUMS_FILE
    listed = sorted((*written, manifest, *pw_out), key=lambda p: p.name)
    sums.write_text("".join(f"{build_manifest.sha256(p)}  {p.name}\n" for p in listed), encoding="utf-8")
    notes = out_dir / NOTES_FILE
    text = notes_markdown(names, version, index_doc["packs"]) + english_notes(computed)
    notes.write_text(text, encoding="utf-8")
    return ReleasePlan(
        out_dir, version, tuple(names), pw_out, index_v3, index, attr, disclaimer, manifest, sums, notes,
        plan_out, coverage, releases_json, tuple(carried),
    )  # fmt: skip


def _carried(pw_manifests, version, previous):
    """The `.pw` files of `pw_manifests` (path -> manifest) at another version than `version`: each
    must be the file `previous` (the last release's index-v3 document) lists for its pack, at that
    version and with that sha256. Their entries as this release lists them again, by name."""
    out = {}
    listed = (previous or {}).get("packs", {})
    for path, m in pw_manifests.items():
        name, v = m["name"], m["version"]
        if v == version:
            continue
        entry = listed.get(name)
        at = entry.get("version", previous.get("version")) if entry else None
        if at != v:
            raise ValueError(
                f"{path}: pack {name} {v} is neither of this release ({version}) nor the version the "
                f"previous release lists it at ({at or 'not listed'}); a pack that changed is rebuilt "
                f"at {version}"
            )
        if (sha := build_manifest.sha256(path)) != entry["sha256"]:
            raise ValueError(f"{path}: sha256 {sha}, not the {entry['sha256']} the previous release lists")
        again = {k: e for k, e in entry.items() if k not in ("url", "href", "path", "version")}
        out[name] = {"path": pack_path(name, v), "version": v, **again}
    return out


def _index_doc(pw, carried, version, *, budget, assets, mirrors):
    """The index-v3 document: this release's `.pw` files `pw` (packbuild.pack3.index.entry) at
    their paths in its directory, and the `carried` entries (name -> entry) of earlier releases."""
    entries = {}
    for path in pw:
        e, manifest = pack3_index.entry(path)
        del e["url"]  # found by path under a mirror's base, never by a URL
        entries[manifest["name"]] = {"path": pack_path(manifest["name"], version), **e}
    entries.update(carried)
    for name, e in entries.items():
        if missing := [n for n in (*e.get("requires", ()), *e.get("fallback", ())) if n not in entries]:
            raise ValueError(f"pack {name!r} needs pack(s) the release lacks: {', '.join(missing)}")
    doc = {"schema": pack3_index.INDEX_V3_SCHEMA, "version": version}
    if mirrors:
        doc["mirrors"] = list(mirrors)
    doc["assets"] = {"count": assets, "budget": budget}
    doc["packs"] = dict(sorted(entries.items()))
    return doc


def publish(plan, repo=DATA_REPO, tag=None, dry_run=True, prerelease=False, fetch=None):
    """The `gh release create` command for `plan`. dry_run (the default) prints it and runs
    nothing; dry_run=False runs it, and only when PLACEWISE_ALLOW_PUBLISH=1 is set. Either way a
    tag or asset that would touch the frozen 2026.11.1 release is refused (packbuild.frozen), and so
    is a tag other than the packs' version (their paths name it) or an index that is incomplete or
    malformed; for real, so is a manifest that names no clean commit, (on the data repository) a
    frozen release that no longer matches its pins, and a pack listed from an earlier release that
    isn't at its path under the public base with its size and sha256. Once published, every file
    the index names is checked there again. `prerelease`: not the latest release until promoted.
    `fetch(url)`: a binary stream of a URL's body (release_checks.fetch_url)."""
    tag = plan.version if tag is None else tag
    if not re.fullmatch(PACK_VERSION_PATTERN, tag):
        raise ValueError(f"tag {tag!r} must be a CalVer data version like 2026.11 or 2026.11.1")
    if not re.fullmatch(_REPO_PATTERN, repo):
        raise ValueError(f"repo {repo!r} must be a GitHub owner/name")
    problems = frozen.asset_problems(tag, [p.name for p in plan.assets])
    if tag != plan.version:
        problems.append(
            f"tag {tag} isn't the packs' version {plan.version}: the index finds them in {plan.version}/"
        )
    doc = json.loads(plan.index_v3.read_text(encoding="utf-8")) if plan.index_v3.is_file() else {}
    problems += index_problems(doc)
    if plan.index.is_file():
        problems += frozen.pointer_problems(plan.index)
    if problems:
        raise ValueError("refusing to publish:\n" + "\n".join(f"- {p}" for p in problems))
    cmd = [
        "gh", "release", "create", tag,
        "--repo", repo,
        "--title", f"placewise data {tag}",
        "--notes-file", str(plan.notes),
        # placewise reads releases/latest/download/index-v3.json, which a prerelease never is
        "--prerelease" if prerelease else "--latest",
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
    if plan.plan is None:
        problems.append(f"no {PLAN_FILE}: prepare the release with its plan (--plan)")
    if repo == DATA_REPO:
        problems += frozen.view_problems(frozen.view(repo))
    base = PUBLIC_BASE.format(repo=repo)
    fetch = fetch or release_checks.fetch_url
    packs = doc.get("packs", {})
    # what this release uploads must be the files its index names; what it lists from an earlier
    # release must be published already, whole
    for p in plan.pw:
        name = _pw_manifest(p)["name"]
        if (sha := build_manifest.sha256(p)) != packs.get(name, {}).get("sha256"):
            problems.append(f"{p.name}: sha256 {sha} isn't what index-v3.json lists for {name}")
    problems += release_checks.file_problems({n: packs[n] for n in plan.carried if n in packs}, base, fetch)
    if problems:
        raise ValueError("refusing to publish:\n" + "\n".join(f"- {p}" for p in problems))
    subprocess.run(cmd, check=True)
    if after := release_checks.file_problems(packs, base, fetch):
        raise RuntimeError(
            f"published {tag}, but its index names files that aren't there as listed; fix the release "
            "before anyone updates from it:\n" + "\n".join(f"- {p}" for p in after)
        )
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


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m packbuild.release", description=__doc__.split("\n")[0])
    parser.add_argument("--packs", nargs="+", type=Path, required=True, help="built pack directories")
    parser.add_argument(
        "--pw", nargs="+", type=Path, required=True, metavar="FILE",
        help="their schema-3 packs (.pw), one per pack: what the release publishes",
    )  # fmt: skip
    parser.add_argument(
        "--plan", type=Path, required=True, metavar="FILE",
        help="the planner's plan-<version>.json the packs were built to (released as plan.json)",
    )  # fmt: skip
    parser.add_argument("--names", type=Path, required=True, help="the build's names-<version>.tsv.gz")
    parser.add_argument(
        "--previous", type=Path, required=True,
        help="the last release's index-v3.json: the release starts from it, and a --pw at an earlier "
        "version must be the file it lists",
    )  # fmt: skip
    parser.add_argument(
        "--releases", type=Path, metavar="FILE",
        help="the last release's releases.json (default: start the list from data 2026.11.1 and --previous)",
    )  # fmt: skip
    parser.add_argument(
        "--out", type=Path, required=True, metavar="DIR",
        help="release directory to write; as <base>/<version>/, <base> mirrors every release copied there",
    )  # fmt: skip
    parser.add_argument("--tag", help="release tag (default: the packs' version)")
    parser.add_argument("--repo", default=DATA_REPO, help=f"GitHub owner/name (default {DATA_REPO})")
    parser.add_argument("--publish", action="store_true", help=f"publish it (needs {ALLOW_PUBLISH_ENV}=1)")
    parser.add_argument(
        "--prerelease", action="store_true",
        help="publish without making it the latest release, to try it first",
    )  # fmt: skip
    parser.add_argument(
        "--mirror", action="append", default=[], metavar="URL",
        help="another base URL that will hold the release's files, listed in index-v3.json after "
        "GitHub's; {version} stands for the version (repeatable)",
    )  # fmt: skip
    args = parser.parse_args(argv)
    if args.publish and os.environ.get(ALLOW_PUBLISH_ENV) != "1":
        print(f"not publishing: set {ALLOW_PUBLISH_ENV}=1 as well as --publish", file=sys.stderr)
        return 2
    version = args.tag or _manifest(args.packs[0])["version"]
    mirrors = release_mirrors(version, args.mirror, args.repo)
    previous = json.loads(args.previous.read_text(encoding="utf-8"))
    releases = json.loads(args.releases.read_text(encoding="utf-8")) if args.releases else None
    plan = prepare_release(
        args.packs,
        args.out,
        pw=args.pw,
        plan=args.plan,
        mirrors=mirrors,
        previous=previous,
        releases=releases,
    )
    for path in (*plan.assets, plan.notes):
        print(f"{path.stat().st_size:>12,}  {path}")
    # the quality gate asks the whole set, the packs listed from earlier releases too
    unchanged = [p for p in args.pw if p.name not in {q.name for q in plan.pw}]
    if found := quality.problems(args.out, args.names, datasets.root().parent, args.previous, unchanged):
        print("refusing this release (packbuild.quality):", *found, sep="\n- ", file=sys.stderr)
        return 1
    publish(plan, repo=args.repo, tag=args.tag, dry_run=not args.publish, prerelease=args.prerelease)
    if args.prerelease:
        print(f"to make it the latest: gh release edit {version} -R {args.repo} --prerelease=false --latest")
    return 0


if __name__ == "__main__":
    sys.exit(main())
