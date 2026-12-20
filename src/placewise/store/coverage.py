"""What a pack covers: its kind (base, country, parks, water, notable, postal), the countries it
serves (ISO 3166-1 alpha-2, or "*" for world-wide), the packs it needs beside it and its size once
installed. Releases write these into index.json (packbuild/release.py); for an index or pack.json
that predates them, the pack's name and layers say the same (docs/pack-format-schema2.md, "Index")."""

import json
from dataclasses import dataclass

from placewise import _core
from placewise.constants import store as const


@dataclass(frozen=True, slots=True)
class Coverage:
    kind: str
    covers: tuple[str, ...] = ()  # alpha-2 codes, ("*",) world-wide, () unknown
    requires: tuple[str, ...] = ()  # pack names installed with this one
    installed_bytes: int | None = None  # on disk once unpacked; None when the index doesn't say

    @property
    def worldwide(self):
        return const.COVERS_WORLD in self.covers

    def serves(self, countries):
        """Whether the pack has data for any of `countries` (alpha-2 codes)."""
        return self.worldwide or not set(self.covers).isdisjoint(countries)

    def to_entry(self):
        """The index.json fields."""
        entry = {"kind": self.kind, "covers": list(self.covers), "requires": list(self.requires)}
        if self.installed_bytes is not None:
            entry["installed_bytes"] = self.installed_bytes
        return entry


def derive(name, manifest=None, *, manifest_bytes=0):
    """The Coverage of pack `name`: fields pack.json (`manifest`, a dict) carries win, the rest
    comes from the name ("usa-zip": postal, US, requires usa) and the layers. With a manifest, the
    installed size is its files' sizes plus `manifest_bytes` (pack.json itself). The rules are
    placewise-store's (crates/placewise-store, coverage.rs)."""
    found = _core.coverage_from_manifest(name, json.dumps(manifest or {}), manifest_bytes)
    return _coverage(found)


def from_entry(name, entry):
    """The Coverage an index entry gives, falling back to the name for fields it lacks. A field
    of the wrong type is a ValueError naming it."""
    return _coverage(_core.coverage_from_entry(name, json.dumps(entry)))


def _coverage(found):
    kind, covers, requires, installed = found
    return Coverage(kind=kind, covers=tuple(covers), requires=tuple(requires), installed_bytes=installed)
