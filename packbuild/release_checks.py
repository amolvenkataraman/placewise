"""What packbuild.release checks of the plan and of share-alike packs before it writes anything."""

import json
from pathlib import Path

from placewise.constants.store import PACK_FILE_SUFFIX


def check_plan(path, version, given, assets):
    """The plan's bytes, once its version, packs and asset count are the release's."""
    data = Path(path).read_bytes()
    doc = json.loads(data)
    planned = {f"{n}-{version}{PACK_FILE_SUFFIX}" for n in doc["packs"]}
    problems = []
    if doc.get("version") != version:
        problems.append(f"the plan is for {doc.get('version')}, the packs are {version}")
    if missing := sorted(planned - set(given)):
        problems.append(f"planned but not given: {', '.join(missing)}")
    if extra := sorted(set(given) - planned):
        problems.append(f"given but not planned: {', '.join(extra)}")
    if (count := doc.get("assets", {}).get("count")) != assets:
        problems.append(f"the plan counts {count} release assets, the release {assets}")
    if problems:
        raise ValueError(f"the release is not its plan ({path}):\n" + "\n".join(f"- {p}" for p in problems))
    return data


SHARE_ALIKE_NOTICES = ("share_alike", "licence", "licence_url", "attribution", "notice")


def check_share_alike(path, m, known):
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
