"""Publishing a prepared release (packbuild.release) with `gh`, only when asked twice: the command,
and the checks before and after it (the frozen 2026.11.1 release, the build manifest's commits, the
index, and every file the index names at its path on GitHub)."""

import json
import os
import re
import shlex
import subprocess
from pathlib import Path

from placewise.constants.store import PACK_VERSION_PATTERN

from . import build_manifest, frozen, release_checks
from .release_checks import index_problems
from .release_mirrors import PUBLIC_BASE

DATA_REPO = "amolvenkataraman/placewise-data"  # GitHub owner/name; releases hold the assets
ALLOW_PUBLISH_ENV = "PLACEWISE_ALLOW_PUBLISH"  # placewise.constants.config reserves it
PLAN_FILE = "plan.json"  # the planner's plan-<version>.json the packs were built to
_REPO_PATTERN = r"[A-Za-z0-9-]+/[A-Za-z0-9._-]+"


def publish(plan, repo=DATA_REPO, tag=None, dry_run=True, prerelease=False, fetch=None):
    """The `gh release create` command for `plan`. dry_run (the default) prints it and runs
    nothing; dry_run=False runs it, and only when PLACEWISE_ALLOW_PUBLISH=1 is set. Either way a
    tag or asset that would touch the frozen 2026.11.1 release is refused (packbuild.frozen), and so
    is a tag other than the packs' version (their paths name it) or an index that is incomplete or
    malformed; for real, so is a manifest that names no clean commit, (on the data repository) a
    frozen release that no longer matches its pins, an uploaded pack that isn't the file the index
    names, and a pack listed from an earlier release that isn't at its path under the public base
    with its size and sha256. Once published, every pack the index names is checked there again.
    `prerelease`: not the latest release until promoted. `fetch(url)`: a binary stream of a URL's
    body (release_checks.fetch_url)."""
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
    uploaded = {Path(e["path"]).name: n for n, e in packs.items() if e.get("version", tag) == tag}
    for p in plan.pw:
        if (sha := build_manifest.sha256(p)) != packs.get(uploaded.get(p.name), {}).get("sha256"):
            problems.append(f"{p.name}: sha256 {sha} isn't what index-v3.json lists for it")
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
