"""The Sandbox: a local map of the installed packs (web/sandbox), served on loopback only by
`placewise sandbox`. See server.py for what it serves, library.py for where its packs come from, and
docs/sandbox.md, "How it works".

    from placewise.service.sandbox import make_sandbox_server, WEB_DIR
    server = make_sandbox_server(geocoder, settings, web=WEB_DIR, packs=[...], decisions=None, port=0)
"""

from pathlib import Path

from .cache import SandboxError, cache_folder
from .coverage import check_coverage, default_coverage
from .decisions import check_decisions, default_decisions
from .files import byte_range
from .server import SandboxServer, check_loopback, check_web, make_sandbox_server

# where the Vite build of web/sandbox lands (`pnpm build` in web/), and what the wheel ships
WEB_DIR = Path(__file__).resolve().parent / "web"

__all__ = [
    "WEB_DIR",
    "SandboxError",
    "SandboxServer",
    "byte_range",
    "cache_folder",
    "check_coverage",
    "check_decisions",
    "check_loopback",
    "check_web",
    "default_coverage",
    "default_decisions",
    "make_sandbox_server",
]
