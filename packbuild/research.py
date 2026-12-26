"""placewise-data's research records, checked against the registry, the licence gate and the
lockfile (`python -m packbuild.sources check`).

- Every licence a registry source uses has `research/licences/<id>.md` whose front matter (`id`,
  `family`, `verdict`) agrees with placewise.constants.licences, and every licence listed there has
  its analysis: an accepted licence id always points to the analysis that admitted it.
- Every registry source has `research/sources/<id>.md`, whose front matter says how often its upstream
  publishes (`updates`) and may say when it was last reviewed (packbuild.freshness).
- Every sources.lock.json entry's source has its record, the record lists the entry's SHA-256 (the
  table `lock` generates), and the entry's licence is the registry's.
"""

from pathlib import Path

from placewise.constants import licences

_FRONT = "---"


def front_matter(path):
    """{key: value} of a Markdown file's leading `---` block; {} if it has none."""
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    if not lines or lines[0].strip() != _FRONT:
        return {}
    out = {}
    for line in lines[1:]:
        if line.strip() == _FRONT:
            return out
        key, sep, value = line.partition(":")
        if sep:
            out[key.strip()] = value.strip()
    return {}  # never closed


def check(root, registry=None, entries=None, known=None):
    """Problems (strings) found in the placewise-data checkout at `root`; [] when all is well.
    `registry` {id: Source} defaults to the shipped one, `entries` to the lockfile's,
    `known` {id: Licence} to constants.licences.LICENCES."""
    from . import lockfile

    if registry is None:
        from .sources import SOURCES

        registry = SOURCES
    known = licences.LICENCES if known is None else known
    root = Path(root)
    if entries is None:
        entries = lockfile.load(root / lockfile.NAME)
    problems = []
    used = {s.licence: sid for sid, s in registry.items()}
    for licence_id in sorted({*used, *known}):
        problems += _licence(root, licence_id, known.get(licence_id), used.get(licence_id))
    from . import freshness

    recorded = []
    for sid in sorted(registry):
        if not (root / "research" / "sources" / f"{sid}.md").exists():
            problems.append(f"source {sid}: no research/sources/{sid}.md")
        else:
            recorded.append(sid)
    problems += freshness.record_problems(root, recorded)
    docs = {}
    for e in entries:
        where = f"lockfile {e['source']} {e['file']}"
        doc = root / "research" / "sources" / f"{e['source']}.md"
        if not doc.exists():
            problems.append(f"{where}: no research/sources/{e['source']}.md")
            continue
        text = docs.setdefault(doc, doc.read_text(encoding="utf-8"))
        if e.get("sha256") and e["sha256"] not in text:
            problems.append(f"{where}: {doc.name} doesn't list its SHA-256 (lock regenerates the table)")
        listed = registry[e["source"]].licence if e["source"] in registry else e["licence"]
        if e["licence"] != listed:
            problems.append(f"{where}: licence {e['licence']}, the registry says {listed}")
    return problems


def _licence(root, licence_id, licence, user):
    path = root / licences.ANALYSES / f"{licence_id}.md"
    who = f"licence {licence_id}" + (f" (used by {user})" if user else "")
    if licence is None:
        return [f"{who}: not in placewise.constants.licences.LICENCES (the gate refuses it)"]
    if not path.exists():
        return [f"{who}: no analysis {licences.ANALYSES}/{licence_id}.md"]
    meta = front_matter(path)
    problems = []
    if meta.get("id") != licence_id:
        problems.append(f"{who}: {path.name} says id {meta.get('id')!r}")
    if meta.get("family") != licence.family:
        problems.append(f"{who}: analysis says family {meta.get('family')!r}, the gate {licence.family!r}")
    if meta.get("verdict") != "accepted":
        problems.append(f"{who}: analysis verdict is {meta.get('verdict')!r}, not accepted")
    if meta.get("family") not in licences.ACCEPTED_FAMILIES:
        problems.append(f"{who}: family {meta.get('family')!r} is always refused, analysis or not")
    return problems
