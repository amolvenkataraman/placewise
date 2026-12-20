"""A small schema-3 release on a local web server that records what is asked of it, and a Sandbox
over it, for the tests of what is fetched and when."""

import hashlib
import http.server
import json
import threading
import time
from pathlib import Path

import numpy as np
from server_kit import call

from packbuild.pack3 import index as pack3_index
from packbuild.pack3.convert import convert
from placewise.packs import LayerData, write_pack

VERSION = "2026.12"
BASE = ("world-admin", "world", "world-water")
# name: (kind, covers, requires)
PACKS = {
    "world-admin": ("admin", ["*"], []),
    "world": ("base", ["*"], []),
    "world-water": ("water", ["*"], []),
    "can": ("country", ["CA"], []),
    "can-zip": ("postal", ["CA"], ["can"]),
    "usa": ("country", ["US"], []),
    "rus-sa": ("country", ["RU"], []),
}
REPORT = {"kind": "placewise-coverage", "schema": 1, "version": VERSION, "countries": {}}


def make_release(folder, version=VERSION, packs=PACKS, spot="Spot"):
    """The release's files in `folder`: index-v3.json, a `.pw` per pack and its coverage report."""
    built = []
    for name, (kind, covers, requires) in packs.items():
        layer = LayerData(
            name="spots",
            kind="point",
            columns={"id": [f"t:{name}:0"], "name": [f"{spot} {name}"]},
            sources=("synthetic",),
            lat=np.array([1.0]),
            lon=np.array([2.0]),
        )
        about = {"kind": kind, "covers": covers, "requires": requires, "fallback": []}
        if name.endswith("-sa"):
            about["share_alike"] = True
        built.append(
            write_pack(
                folder.parent / "built" / folder.name,
                name,
                version,
                [layer],
                created="2026-12-01T00:00:00Z",
                about=about,
            )
        )
    return publish(folder, version, built, {**REPORT, "version": version})


def publish(folder, version, built, report):
    """Turn the `built` pack folders into a release's files in `folder`."""
    folder.mkdir(parents=True, exist_ok=True)
    files = []
    for pack in built:
        files.append(folder / f"{pack.name}.pw")
        convert(pack, files[-1], threads=1)
    index = pack3_index.build(files, budget=800, assets=len(files))
    body = json.dumps(report).encode()
    name = f"coverage-{version}.json"
    (folder / name).write_bytes(body)
    index["files"] = {
        name: {"url": name, "sha256": hashlib.sha256(body).hexdigest(), "size_bytes": len(body)}
    }
    pack3_index.write_doc(folder, index)
    return folder


class Host:
    """A release's files over HTTP. `asked`: the files asked for, in order; `hold`: files whose answer
    waits until the event is set; `broken`: files answered with 500; `spoiled`: with other bytes."""

    def __init__(self, folder):
        self.folder, self.asked = Path(folder), []
        self.hold, self.broken, self.spoiled = {}, set(), set()
        host = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                name = self.path.lstrip("/")
                host.asked.append(name)
                if name in host.hold:
                    host.hold[name].wait(10)
                path = host.folder / name
                if name in host.broken or not path.is_file():
                    self.send_error(500 if name in host.broken else 404)
                    return
                body = path.read_bytes()
                if name in host.spoiled:
                    body = bytes(len(body))
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}/index.json"

    def packs_asked(self):
        return [n.removesuffix(".pw").rsplit("-", 1)[0] for n in self.asked if n.endswith(".pw")]

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def post(server, path, body=None, **headers):
    """A POST as the Sandbox's own page sends it."""
    host, port = server.server_address[:2]
    headers = {"Origin": f"http://{host}:{port}", "Sec-Fetch-Site": "same-origin", **headers}
    return call(server, "POST", path, json_body={} if body is None else body, headers=headers)


def state(server):
    return call(server, "GET", "/sandbox/state").json


def wait_for(server, *names, want="ready", timeout=15):
    """The state once every pack in `names` is `want`."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        now = state(server)
        if all(now["packs"].get(n, {}).get("state") == want for n in names):
            return now
        time.sleep(0.02)
    raise AssertionError(f"{names} never {want}: {now}")
