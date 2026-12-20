"""The folder `placewise sandbox` keeps its packs in: one per user in the system's temporary folder,
private to them and cleaned up by the system."""

import os
import stat
import tempfile
from pathlib import Path


class SandboxError(ValueError):
    """The Sandbox can't start: a non-loopback address, no built web app, no free port, or a cache
    folder that isn't the user's own."""


def cache_folder(base=None):
    """`<system temp>/placewise-sandbox-<uid>`, made with mode 0700. The temporary folder is shared,
    so anyone could have made that name first: a symlink, another user's folder or a file is refused,
    and a folder of ours that others can enter is closed to them."""
    uid = os.getuid() if hasattr(os, "getuid") else None  # Windows: the temporary folder is per user
    name = "placewise-sandbox" if uid is None else f"placewise-sandbox-{uid}"
    path = Path(base or tempfile.gettempdir()) / name
    try:
        os.mkdir(path, 0o700)
    except FileExistsError:
        pass
    except OSError as e:
        raise SandboxError(f"can't make the Sandbox's cache folder {path}: {e.strerror}") from None
    found = os.lstat(path)
    if not stat.S_ISDIR(found.st_mode) or getattr(os.path, "isjunction", lambda _: False)(path):
        raise SandboxError(f"{path} isn't a folder of its own (a link or a file); remove it and start again")
    if uid is not None:
        if found.st_uid != uid:
            raise SandboxError(f"{path} belongs to another user, so the Sandbox won't use it")
        if stat.S_IMODE(found.st_mode) != 0o700:
            os.chmod(path, 0o700)
    return path
