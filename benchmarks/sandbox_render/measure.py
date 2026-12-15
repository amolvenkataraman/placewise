"""Sandbox rendering spike, browser side (docs/sandbox-rendering.md): load the built Sandbox in
headless Chromium once per rendering option and measure what the page fetched before it first
went idle, the browser's memory, frames per second while panning at world zoom, and a worldview
switch (time, and whether it fetched anything).

    uv run --with playwright python benchmarks/sandbox_render/measure.py \
        --packs /path/to/packs/2026.11.1 --spike /tmp/spike [--runs 3] [--json out.json]

--spike is produce.py's --out. The Sandbox must be built (`pnpm build` in web/). WebGL runs on
SwiftShader (software) in headless Chromium, so the frame rates are CPU-bound and only comparable
with each other, not with a GPU-backed browser.
"""

import argparse
import json
import os
import statistics
import threading
import uuid
from pathlib import Path

from playwright.sync_api import sync_playwright

from placewise.engine import Geocoder
from placewise.service.sandbox import WEB_DIR, make_sandbox_server
from placewise.service.sandbox.server import SandboxHandler
from placewise.store.paths import pack_dirs

MODES = ("geojson", "mvt", "pmtiles")
VIEWPORT = {"width": 1280, "height": 800}
START = "#1/20/10"  # zoom 1: the whole world across 1280 px
PAN_MS = 5000
CHROMIUM_ARGS = ["--enable-unsafe-swiftshader", "--use-angle=swiftshader", "--enable-precise-memory-info"]

PAN = """async (ms) => {
  const map = window.__map;
  let frames = 0, last = performance.now(), gaps = [];
  const onRender = () => { const now = performance.now(); gaps.push(now - last); last = now; frames++; };
  map.on("render", onRender);
  const started = performance.now();
  map.easeTo({ center: [map.getCenter().lng + 270, 20], duration: ms, easing: (t) => t });
  await new Promise((r) => setTimeout(r, ms + 200));
  map.off("render", onRender);
  const seconds = (performance.now() - started) / 1000;
  gaps.sort((a, b) => a - b);
  return { fps: frames / seconds, p95FrameMs: gaps[Math.floor(gaps.length * 0.95)] ?? null };
}"""

SWITCH = """async () => {
  const before = performance.getEntriesByType("resource").length;
  const select = document.querySelector("#worldview");
  select.value = "in";
  select.dispatchEvent(new Event("change"));
  await new Promise((r) => setTimeout(r, 1500));
  return {
    ms: window.__sandbox.switchMs.at(-1) ?? null,
    requests: performance.getEntriesByType("resource").length - before,
  };
}"""

FETCHED = """() => {
  const data = { requests: 0, bytes: 0 }, app = { requests: 0, bytes: 0 };
  for (const e of performance.getEntriesByType("resource")) {
    const bucket = new URL(e.name).pathname.startsWith("/spike/") ? data : app;
    bucket.requests++;
    bucket.bytes += e.encodedBodySize;
  }
  const nav = performance.getEntriesByType("navigation")[0];
  app.bytes += nav ? nav.encodedBodySize : 0;
  return { data, app };
}"""


class Sent:
    """Bytes (Content-Length) and requests the server answered under /spike/, counted at the
    server, so requests made by MapLibre's workers (GeoJSON, MVT) count as well as the page's own
    (PMTiles). Patches SandboxHandler for the life of the process."""

    def __init__(self):
        self.lock = threading.Lock()
        self.reset()
        original = SandboxHandler.send_header
        sent = self

        def counting(handler, name, value):
            if name == "Content-Length" and handler.command == "GET" and handler.path.startswith("/spike/"):
                with sent.lock:
                    sent.requests += 1
                    sent.bytes += int(value)
            original(handler, name, value)

        SandboxHandler.send_header = counting

    def reset(self):
        with self.lock:
            self.requests, self.bytes = 0, 0

    def read(self):
        with self.lock:
            return {"requests": self.requests, "bytes": self.bytes}


def browser_memory(playwright_browser, marker):
    """PSS (MiB) of the Chromium processes launched with `marker`, read from /proc (Linux): the
    total, and the renderer and GPU processes as Chromium's SystemInfo names them."""
    cdp = playwright_browser.new_browser_cdp_session()
    kinds = {p["id"]: p["type"] for p in cdp.send("SystemInfo.getProcessInfo")["processInfo"]}
    procs = {}
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            cmd = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
            stat = Path(f"/proc/{pid}/stat").read_text()
        except OSError:
            continue
        procs[int(pid)] = (int(stat.rsplit(")", 1)[1].split()[1]), [c.decode(errors="replace") for c in cmd])
    roots = {pid for pid, (_, cmd) in procs.items() if any(marker in c for c in cmd)}
    tree, grew = set(roots), True
    while grew:
        more = {pid for pid, (ppid, _) in procs.items() if ppid in tree} - tree
        tree |= more
        grew = bool(more)
    out = {"renderer": 0.0, "gpu": 0.0, "total": 0.0}
    for pid in tree:
        try:
            rollup = Path(f"/proc/{pid}/smaps_rollup").read_text()
        except OSError:
            continue
        pss = next(int(line.split()[1]) for line in rollup.splitlines() if line.startswith("Pss:")) / 1024
        kind = kinds.get(pid, "other")
        out["total"] += pss
        if kind == "renderer":
            out["renderer"] += pss
        elif kind.lower() == "gpu":
            out["gpu"] += pss
    return {k: round(v, 1) for k, v in out.items()}


def run_once(playwright, url, mode, sent):
    marker = f"--placewise-spike={uuid.uuid4().hex}"
    browser = playwright.chromium.launch(args=[*CHROMIUM_ARGS, marker])
    try:
        # the harness's own scripts run by eval, which the Sandbox's CSP (rightly) forbids
        page = browser.new_page(viewport=VIEWPORT, bypass_csp=True)
        sent.reset()
        page.goto(f"{url}/?render={mode}{START}")
        page.wait_for_function("window.__sandbox && window.__sandbox.firstIdleMs >= 0", timeout=180_000)
        first_idle = page.evaluate("window.__sandbox.firstIdleMs")
        fetched = page.evaluate(FETCHED)
        fetched["data"] = sent.read()
        heap = page.evaluate("performance.memory.usedJSHeapSize") / 2**20
        memory = browser_memory(browser, marker)
        pan = page.evaluate(PAN, PAN_MS)
        switch = page.evaluate(SWITCH)
        return {
            "first_idle_ms": round(first_idle),
            "fetched": fetched,
            "js_heap_mib": round(heap, 1),
            "memory_mib": memory,
            "pan": pan,
            "worldview_switch": switch,
        }
    finally:
        browser.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--packs", type=Path, required=True)
    parser.add_argument("--spike", type=Path, required=True, help="produce.py's --out")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--modes", nargs="+", choices=MODES, default=list(MODES))
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    packs = pack_dirs([args.packs])
    geocoder = Geocoder(packs=packs)
    server = make_sandbox_server(
        geocoder, geocoder.settings, web=WEB_DIR, packs=packs, port=0, extra={"/spike/": args.spike}
    )
    sent = Sent()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    results = {}
    try:
        with sync_playwright() as playwright:
            for mode in args.modes:
                runs = [run_once(playwright, server.url, mode, sent) for _ in range(args.runs)]
                results[mode] = {"runs": runs, "median": _median(runs)}
                print(mode, json.dumps(results[mode]["median"]), flush=True)
    finally:
        server.shutdown()
    if args.json:
        args.json.write_text(json.dumps(results, indent=2))


def _median(runs):
    def pick(path):
        values = []
        for run in runs:
            value = run
            for key in path:
                value = value[key]
            values.append(value)
        values = [v for v in values if v is not None]
        return statistics.median(values) if values else None

    return {
        "first_idle_ms": pick(("first_idle_ms",)),
        "data_bytes": pick(("fetched", "data", "bytes")),
        "data_requests": pick(("fetched", "data", "requests")),
        "app_bytes": pick(("fetched", "app", "bytes")),
        "js_heap_mib": pick(("js_heap_mib",)),
        "renderer_mib": pick(("memory_mib", "renderer")),
        "gpu_mib": pick(("memory_mib", "gpu")),
        "browser_total_mib": pick(("memory_mib", "total")),
        "fps": pick(("pan", "fps")),
        "p95_frame_ms": pick(("pan", "p95FrameMs")),
        "switch_ms": pick(("worldview_switch", "ms")),
        "switch_requests": pick(("worldview_switch", "requests")),
    }


if __name__ == "__main__":
    main()
