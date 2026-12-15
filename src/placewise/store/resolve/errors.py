"""What the resolver refuses."""

from ..errors import StoreError


class ResolveError(StoreError, ValueError):
    """The preferences or the index can't be resolved as given."""


class MixedVersionError(ResolveError):
    """Packs of different data releases would be used together. Every pack of a release shares its
    CalVer, and a reader refuses to open packs of two versions as one set."""
