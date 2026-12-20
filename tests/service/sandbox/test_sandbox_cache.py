"""The Sandbox's cache folder in the shared temporary folder: private to its user, and never someone
else's or a link's target."""

import os
import stat
import sys

import pytest

from placewise.service.sandbox import SandboxError, cache_folder

posix = pytest.mark.skipif(sys.platform == "win32", reason="Windows' temporary folder is per user")


def test_it_is_one_folder_per_user_made_once(tmp_path):
    folder = cache_folder(tmp_path)
    assert folder.parent == tmp_path and folder.name.startswith("placewise-sandbox")
    (folder / "kept").write_text("x")
    assert cache_folder(tmp_path) == folder and (folder / "kept").exists()


@posix
def test_only_its_user_can_enter_it(tmp_path):
    old = os.umask(0)
    try:
        folder = cache_folder(tmp_path)
    finally:
        os.umask(old)
    assert folder.name == f"placewise-sandbox-{os.getuid()}"
    assert stat.S_IMODE(folder.stat().st_mode) == 0o700
    folder.chmod(0o777)
    assert stat.S_IMODE(cache_folder(tmp_path).stat().st_mode) == 0o700


@posix
def test_a_link_in_its_place_is_refused(tmp_path):
    (tmp_path / "elsewhere").mkdir()
    (tmp_path / f"placewise-sandbox-{os.getuid()}").symlink_to(tmp_path / "elsewhere")
    with pytest.raises(SandboxError, match="isn't a folder of its own"):
        cache_folder(tmp_path)
    assert list((tmp_path / "elsewhere").iterdir()) == []


@posix
def test_another_users_folder_is_refused(tmp_path, monkeypatch):
    cache_folder(tmp_path)
    uid = os.getuid()
    (tmp_path / f"placewise-sandbox-{uid}").rename(tmp_path / f"placewise-sandbox-{uid + 1}")
    monkeypatch.setattr(os, "getuid", lambda: uid + 1)
    with pytest.raises(SandboxError, match="another user"):
        cache_folder(tmp_path)


def test_a_file_in_its_place_is_refused(tmp_path):
    folder = cache_folder(tmp_path)
    folder.rmdir()
    folder.write_text("x")
    with pytest.raises(SandboxError, match="isn't a folder of its own"):
        cache_folder(tmp_path)
