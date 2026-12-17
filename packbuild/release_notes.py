"""The release's notes (release-notes.md): its packs, the share-alike terms, where the credits,
checksums and build manifest are, and the English-name gap. packbuild.release writes them."""

import json

from . import build_manifest, frozen

ATTRIBUTION_FILE = "ATTRIBUTION.md"
DISCLAIMER_FILE = "DISCLAIMER.md"
SUMS_FILE = "SHA256SUMS"


def share_alike_notes(names, entries):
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


def english_notes(coverage_json):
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


def notes_markdown(names, version, entries):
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
    lines += share_alike_notes(names, entries)
    lines += [
        "",
        f"Credits and licences: {ATTRIBUTION_FILE}. Checksums: {SUMS_FILE} and index-v3.json. What it "
        f"was built from (code and lockfile commits, every input's sha256): {build_manifest.NAME}. "
        "The data stays under its sources' licences.",
        "",
        f'Provided "as is" and "where is", with no warranty and no legal liability: {DISCLAIMER_FILE}.',
    ]
    return "\n".join(lines) + "\n"
