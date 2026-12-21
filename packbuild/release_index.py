"""A release's index-v3.json from the previous release's (docs/decisions-0.3.md, "Only what changed
is downloaded"): the packs it rebuilt, at their paths in its own directory, and every other pack
listed again from the release that published it, which it doesn't upload."""

from . import build_manifest
from .pack3 import index as pack3_index
from .release_checks import pack_path


def split(pw_manifests, version, previous):
    """(this release's `.pw` files, path -> manifest; the `carried` entries of earlier releases, name
    -> entry) of the `.pw` files `pw_manifests` given for a release of `version`. A file at an
    earlier version is one that didn't change: it needs no pack directory and isn't uploaded. A
    release publishes at least one new pack, and never a pack at two versions."""
    again = carried(pw_manifests, version, previous)
    own = {p: m for p, m in pw_manifests.items() if m["version"] == version}
    if not own:
        raise ValueError(f"no pack of version {version} given: a release publishes at least one new pack")
    rebuilt = {m["name"] for m in own.values()}
    if both := sorted(rebuilt & set(again)):
        raise ValueError(f"pack(s) given at two versions: {', '.join(both)}")
    # a names pack (or another derived one) attaches to its target by name and version until #58,
    # so one listed again beside a rebuilt target would never attach
    stale = {n: sorted(rebuilt & set(e.get("requires", ()))) for n, e in sorted(again.items())}
    if stale := [f"{n} (requires {', '.join(r)})" for n, r in stale.items() if r]:
        raise ValueError(
            f"pack(s) unchanged though a pack they require was rebuilt: {'; '.join(stale)}; rebuild them "
            f"at {version}"
        )
    return own, again


def carried(pw_manifests, version, previous):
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


def index_doc(pw, carried, version, *, budget, assets, mirrors):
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
