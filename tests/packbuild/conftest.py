"""Shared by the packbuild tests."""

import pytest


@pytest.fixture(autouse=True)
def _own_downloads(monkeypatch):
    """Each test tracks only its own downloads (packbuild.fetch.track), so a builder's main run by
    one test (some use the default cache) never deletes what another test fetched."""
    from packbuild import fetch

    monkeypatch.setattr(fetch, "_FETCHED", {})


@pytest.fixture(autouse=True)
def _no_archive(monkeypatch, tmp_path):
    """Archive mode (packbuild.archive) is off unless a test turns it on, whatever the shell has;
    and no test reads the maintainer's lockfile."""
    monkeypatch.delenv("PACKBUILD_ARCHIVE", raising=False)
    monkeypatch.setenv("PACKBUILD_LOCKFILE", str(tmp_path / "no-such-sources.lock.json"))


@pytest.fixture(autouse=True)
def _unlocked(monkeypatch):
    """Builds read only bytes sources.lock.json accepts (packbuild.lockfile.verify); tests of other
    things build from fixtures no lockfile lists, so the check is off unless a test turns it on.
    What a test reads is never recorded for another."""
    from packbuild import lockfile

    monkeypatch.setattr(lockfile, "ENFORCE", False)
    monkeypatch.setattr(lockfile, "_READ", {})
