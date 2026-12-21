"""A release's index-v3.json from the previous release's (docs/decisions-0.3.md, "Only what changed
is downloaded"): the packs it rebuilt, at their paths in its own directory, and every other pack
listed again from the release that published it, which it doesn't upload."""

import hashlib

from . import build_manifest
from .pack3 import index as pack3_index
from .release_checks import pack_path


def split(pw_manifests, version, previous, fid_sha256=None):
    """(this release's `.pw` files, path -> manifest; the `carried` entries of earlier releases, name
    -> entry) of the `.pw` files `pw_manifests` given for a release of `version`. A file at an
    earlier version is one that didn't change: it needs no pack directory and isn't uploaded. A
    release publishes at least one new pack, and never a pack at two versions. A pack requiring a
    rebuilt one is listed again only where it names that pack by content and the rebuilt pack has
    it (`kept`); `fid_sha256(path, layer)` gives a `.pw` file's `<layer>/fid` section hash."""
    again = carried(pw_manifests, version, previous)
    own = {p: m for p, m in pw_manifests.items() if m["version"] == version}
    if not own:
        raise ValueError(f"no pack of version {version} given: a release publishes at least one new pack")
    rebuilt = {m["name"]: p for p, m in own.items()}
    if both := sorted(set(rebuilt) & set(again)):
        raise ValueError(f"pack(s) given at two versions: {', '.join(both)}")
    manifest_of = {m["name"]: m for m in pw_manifests.values()}
    stale = []
    for n, e in sorted(again.items()):
        targets = sorted(set(rebuilt) & set(e.get("requires", ())))
        if r := [t for t in targets if not kept(manifest_of[n], rebuilt[t], fid_sha256)]:
            stale.append(f"{n} (requires {', '.join(r)})")
    if stale:
        raise ValueError(
            f"pack(s) unchanged though a pack they require was rebuilt without the rows they name: "
            f"{'; '.join(stale)}; rebuild them at {version}"
        )
    return own, again


def kept(manifest, target, fid_sha256=None):
    """Whether a names pack of `manifest` still names the rebuilt `.pw` file `target` by content: it
    records each of its layers' `<layer>/fid` section hash (`search.rows_fid_sha256`,
    docs/pack-format.md, "The target's row in the names pack") and `target` has every one, so it
    holds the same features at the same rows and readers read its rows, as they would the pack it
    was built against. A pack without that key (one built before it, or no names pack) has no such
    claim, and isn't kept."""
    search = manifest.get("search") or {}
    key, layers = search.get("rows_fid_sha256"), search.get("layers")
    if not key or not layers or any(layer not in key for layer in layers):
        return False
    fid_sha256 = fid_sha256 or _fid_sha256
    return all(fid_sha256(target, layer) == key[layer].lower() for layer in layers)


def _fid_sha256(path, layer):
    from placewise import _core

    fid = _core.Pack(str(path)).section(f"{layer}/fid")
    return None if fid is None else hashlib.sha256(fid).hexdigest()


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
