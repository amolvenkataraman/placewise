// UC4 in a browser (docs/use-cases.md, docs/wasm.md): the Sandbox's first paint (the map idle with
// every tile of the default layers drawn), the data fetched until then, the first and second
// lookups through the wasm engine once the map is up, a worldview switch, and the renderer's memory
// (PSS, Linux) after it all. Against a running sandbox:
//   placewise sandbox --port 8779 --packs <world-admin pack>      # then, in web/sandbox:
//   pnpm uc4 [http://127.0.0.1:8779]
import { chromium } from "@playwright/test";
import { execSync } from "node:child_process";
const server = await chromium.launchServer(); // its process tree is this run's renderers
const browser = await chromium.connect(server.wsEndpoint());
const page = await browser.newPage({ viewport: { width: 1280, height: 800 } });
let packBytes = 0;
let all = 0; // every response body until first paint
let counting = true;
page.on("response", async (r) => {
  const n = Number(r.headers()["content-length"] ?? 0);
  if (counting) all += n;
  if (counting && r.url().includes("/packs/") && !r.url().endsWith("index.json")) packBytes += n;
});
const base = process.argv[2] ?? "http://127.0.0.1:8779";
const t0 = Date.now();
await page.goto(`${base}/#lat=48.8566&lon=2.3522&z=4`);
await page.waitForFunction(() => window.__sandbox?.firstIdleMs >= 0, null, { timeout: 120000 });
const tPaint = Date.now();
counting = false;
const sandbox = () => page.evaluate(() => window.__sandbox);
const inspectAt = async (dx) => {
  const box = await page.locator("#map").boundingBox();
  const t = Date.now();
  await page.mouse.dblclick(box.x + box.width * 0.75 + dx, box.y + box.height / 2);
  await page.waitForFunction(() => document.querySelector("#inspector")?.dataset.state !== "pending" && document.querySelector("#answer-label"), null, { timeout: 60000 });
  const ms = Number(await page.locator("#inspector").getAttribute("data-first-ms"));
  const engineMs = Number(await page.locator("#inspector").getAttribute("data-engine-ms"));
  await page.waitForFunction(() => document.querySelector("#inspector")?.dataset.state === "done", null, { timeout: 60000 });
  return { ms, engineMs, every_view_ms: Date.now() - t, label: await page.locator("#answer-label").textContent() };
};
const first = await inspectAt(0);
const second = await inspectAt(40);
await page.selectOption("#worldview", "IN");
await page.waitForFunction(() => window.__sandbox.switchMs.length > 0, null, { timeout: 60000 });
const metrics = await sandbox();
// this browser's renderers only (other Chromiums may be running): its process tree
const tree = (pid) => [pid, ...execSync(`pgrep -P ${pid} || true`).toString().trim().split("\n").filter(Boolean).flatMap(tree)];
const isRenderer = (p) => { try { return execSync(`cat /proc/${p}/cmdline`).toString().includes("type=renderer"); } catch { return false; } };
const pids = tree(String(server.process().pid)).filter(isRenderer);
let pss = 0; for (const p of pids) { try { const t = execSync(`grep -E '^Pss:' /proc/${p}/smaps_rollup 2>/dev/null`).toString(); pss += Number(t.match(/(\d+)/)[1]); } catch {} }
console.log(JSON.stringify({
  first_paint_ms: tPaint - t0,
  first_paint_bytes_mb: +(all / 1e6).toFixed(2),
  first_paint_pack_bytes_mb: +(packBytes / 1e6).toFixed(2),
  first_lookup_ms: first.ms,
  first_lookup_engine_ms: first.engineMs, // the engine's own time; the rest waits for a tile being made
  first_lookup_every_view_ms: first.every_view_ms,
  second_lookup_ms: second.ms,
  second_lookup_engine_ms: second.engineMs,
  worldview_switch_ms: Math.round(metrics.switchMs[0]),
  tiles: metrics.tiles,
  label_tiles: metrics.labelTiles,
  renderer_pss_mb: Math.round(pss / 1024),
  label: first.label,
  status: await page.locator("#status").textContent(),
}));
await browser.close();
await server.close();
