"""resolve(index, preferences, installed) -> the ordered pack set (docs/pack-planning.md, "Resolver").

The work is placewise-store's (crates/placewise-store/src/resolver/), the same code npm's
`resolvePacks` runs: a pure function (no I/O, no clock, no randomness, every output sorted), so the
same inputs give the same resolution on every platform. How each pack is kept once installed
(compressed or inflated) is the storage policy's choice, not the resolver's: a resolution carries
both sizes."""

import json
from dataclasses import dataclass

from placewise import _core

from .preferences import Preferences

DOWNLOAD, KEEP, REPLACE = "download", "keep", "replace"


@dataclass(frozen=True)
class Choice:
    name: str
    kind: str
    size_bytes: int
    installed_bytes: int
    head_bytes: int
    action: str  # download, keep (installed at this version) or replace (installed at another)
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class Gap:
    """Something asked for that no pack provides; `note` says what answers instead."""

    what: str  # kind, language, names or worldview
    value: str
    region: str
    note: str


@dataclass(frozen=True)
class Resolution:
    version: str
    packs: tuple[Choice, ...]  # what the preferences need, dependencies first
    optional: tuple[Choice, ...]  # fallbacks: consulted when a pack has no answer; the caller decides
    gaps: tuple[Gap, ...]
    stale: tuple[tuple[str, str], ...]  # installed packs of another version outside the set

    @property
    def download_bytes(self):
        return sum(c.size_bytes for c in self.packs if c.action != KEEP)

    @property
    def installed_bytes(self):
        return sum(c.installed_bytes for c in self.packs)


def resolve(index, preferences=None, installed=None, allow_replace=True):
    """`index`: the parsed index-v3.json document. `installed`: pack name -> version on disk.
    With allow_replace=False (a locked store, which may not download), a set that would mix
    versions is refused with MixedVersionError instead of planning replacements."""
    prefs = preferences or Preferences.make()
    return from_json(json.loads(resolve_json(index, prefs.to_json(), installed, allow_replace)))


def from_json(out):
    """A Resolution from placewise-store's JSON."""
    return Resolution(
        out["version"],
        _choices(out["packs"]),
        _choices(out["optional"]),
        tuple(Gap(**g) for g in out["gaps"]),
        tuple((n, v) for n, v in out["stale"]),
    )


def resolve_json(index, preferences, installed=None, allow_replace=True):
    """resolve over JSON-shaped values (the preferences as placewise-store reads them), returning
    the resolution as JSON text: what npm's resolvePacks returns for the same inputs."""
    return _core.resolve_packs(
        json.dumps(index), json.dumps(preferences), json.dumps(dict(installed or {})), allow_replace
    )


def _choices(items):
    return tuple(Choice(**{**c, "reasons": tuple(c["reasons"])}) for c in items)
