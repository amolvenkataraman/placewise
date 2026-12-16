"""index-v3.json as the resolver reads it (docs/pack-format.md, "index-v3.json"): per pack, what
it covers and needs, without opening anything. Parsing checks the index is one release (lockstep
versions) and that every `requires` and `fallback` names a pack it lists."""

from dataclasses import dataclass

from placewise.constants.packs import SHARE_ALIKE_SUFFIX

from .errors import MixedVersionError, ResolveError

INDEX_SCHEMA = 3
NAMES, WORLDVIEW = "names", "worldview"
COVERS_WORLD = "*"


@dataclass(frozen=True)
class IndexPack:
    name: str
    kind: str
    covers: tuple[str, ...]
    bbox: tuple[float, float, float, float] | None  # south, west, north, east
    languages: tuple[str, ...]  # BCP-47 tags, sorted
    worldviews: tuple[str, ...]
    requires: tuple[str, ...]
    fallback: tuple[str, ...]  # in order
    size_bytes: int
    installed_bytes: int
    head_bytes: int
    share_alike: bool = False  # `-sa` (ODbL): chosen only when the preferences opt in

    @property
    def worldwide(self):
        return COVERS_WORLD in self.covers

    @property
    def rank(self):
        """Location packs first, then worldview packs, then names packs: the order ties break in."""
        return {WORLDVIEW: 1, NAMES: 2}.get(self.kind, 0)


@dataclass(frozen=True)
class Index:
    version: str
    packs: dict[str, IndexPack]  # by name


def parse_index(doc):
    if not isinstance(doc, dict) or doc.get("schema") != INDEX_SCHEMA:
        raise ResolveError(f"not an index-v3.json: schema must be {INDEX_SCHEMA}")
    version = doc.get("version")
    if not isinstance(version, str) or not version:
        raise ResolveError("index-v3.json has no version")
    entries = doc.get("packs")
    if not isinstance(entries, dict):
        raise ResolveError("index-v3.json has no packs")
    packs = {}
    for name, entry in sorted(entries.items()):
        if entry.get("version", version) != version:  # lockstep: one CalVer per release
            raise MixedVersionError(
                f"index-v3.json {version} lists pack {name!r} at {entry['version']}; a release is one version"
            )
        packs[name] = _pack(name, entry)
    for pack in packs.values():
        if missing := [n for n in (*pack.requires, *pack.fallback) if n not in packs]:
            raise ResolveError(f"pack {pack.name!r} refers to pack(s) the index lacks: {', '.join(missing)}")
    return Index(version, packs)


def _pack(name, entry):
    def strings(key):
        value = entry.get(key, [])
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise ResolveError(f"pack {name!r}: {key} must be a list of strings")
        return tuple(value)

    def size(key):
        value = entry.get(key, 0)
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            raise ResolveError(f"pack {name!r}: {key} must be a whole number of bytes")
        return value

    kind = entry.get("kind")
    if not isinstance(kind, str):
        raise ResolveError(f"pack {name!r} has no kind")
    languages = entry.get("languages", {})
    if not isinstance(languages, dict):
        raise ResolveError(f"pack {name!r}: languages must map tags to entry counts")
    bbox = entry.get("bbox")
    if bbox is not None:
        if not isinstance(bbox, list) or len(bbox) != 4:
            raise ResolveError(f"pack {name!r}: bbox is [south, west, north, east]")
        bbox = tuple(float(v) for v in bbox)
    return IndexPack(
        name=name,
        kind=kind,
        covers=tuple(sorted(set(strings("covers")))),
        bbox=bbox,
        languages=tuple(sorted(languages)),
        worldviews=tuple(sorted(set(strings("worldviews")))),
        requires=tuple(dict.fromkeys(strings("requires"))),
        fallback=tuple(dict.fromkeys(strings("fallback"))),
        size_bytes=size("size_bytes"),
        installed_bytes=size("installed_bytes"),
        head_bytes=size("head_bytes"),
        share_alike=name.endswith(SHARE_ALIKE_SUFFIX) or entry.get("share_alike") is True,
    )
