"""Shared by the packbuild tests.

POSIX only: packbuild is the maintainers' pack builder, run on Linux and macOS and not shipped in
the wheel, so its tests are skipped on Windows (#30). There they fail on the missing tz database (no
tzdata package), POSIX path handling and cleaning up files a builder still has open; porting the
builder buys users nothing."""

import sys
from pathlib import Path

import pytest

POSIX_ONLY = "packbuild is a maintainer tool, built and tested on Linux and macOS only (#30)"


def pytest_collection_modifyitems(config, items):
    if sys.platform != "win32":
        return
    here = Path(__file__).parent
    skip = pytest.mark.skip(reason=POSIX_ONLY)
    for item in items:
        if here in Path(item.path).parents:
            item.add_marker(skip)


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
def _empty_register(monkeypatch, tmp_path_factory):
    """No test reads the maintainer's decision register: releases check an empty one unless a test
    writes its own (packbuild.decisions)."""
    import json

    from packbuild import decisions

    path = tmp_path_factory.mktemp("register") / "decisions" / decisions.NAME  # not in tmp_path
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"schema_version": decisions.SCHEMA, "decisions": []}), encoding="utf-8")
    monkeypatch.setenv(decisions.ENV_DECISIONS, str(path))


@pytest.fixture(autouse=True)
def _unlocked(monkeypatch):
    """Builds read only bytes sources.lock.json accepts (packbuild.lockfile.verify); tests of other
    things build from fixtures no lockfile lists, so the check is off unless a test turns it on.
    What a test reads is never recorded for another."""
    from packbuild import lockfile

    monkeypatch.setattr(lockfile, "ENFORCE", False)
    monkeypatch.setattr(lockfile, "_READ", {})
