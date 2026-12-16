// UC4 in a browser (docs/use-cases.md, docs/wasm.md): page ready, first and second lookup through
// the wasm engine, pack bytes fetched, renderer memory (PSS, Linux). Against a running sandbox:
//   placewise sandbox --port 8779 --packs <world pack>      # then, in web/sandbox:
//   pnpm uc4 [http://127.0.0.1:8779]
import { chromium } from "@playwright/test";
import { execSync } from "node:child_process";
const server = await chromium.launchServer(); // its process tree is this run's renderers
const browser = await chromium.connect(server.wsEndpoint());
const page = await browser.newPage({ viewport: { width: 1280, height: 800 } });
// UC4_NO_INTERIM=1: without the interim GeoJSON map layers (the engine's own cost)
if (process.env.UC4_NO_INTERIM) await page.route("**/interim/geojson/*.json", (r) => r.fulfill({ status: 404 }));
let bytes = 0;
let all = 0; // every response body until the first answer: what first paint costs
let counting = true;
page.on("response", async (r) => {
  const n = Number(r.headers()["content-length"] ?? 0);
  if (counting) all += n;
  if (r.url().includes("/packs/") && !r.url().endsWith("index.json")) bytes += n;
});
const t0 = Date.now();
const base = process.argv[2] ?? "http://127.0.0.1:8779";
await page.goto(`${base}/#lat=48.8566&lon=2.3522&z=5`);
await page.waitForFunction(() => document.querySelector("#status")?.textContent?.includes("engine:"));
const tReady = Date.now();
const box = await page.locator("#map").boundingBox();
const tClick = Date.now();
await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
await page.waitForFunction(() => document.querySelector("#inspector")?.textContent?.includes('"label"'), null, { timeout: 60000 });
const tFirst = Date.now();
counting = false;
await page.mouse.click(box.x + box.width / 2 + 50, box.y + box.height / 2);
await page.waitForFunction(() => document.querySelector("#inspector")?.textContent?.includes('"label"'));
const tSecond = Date.now();
const label = JSON.parse(await page.locator("#inspector").textContent()).label;
const status = await page.locator("#status").textContent();
// this browser's renderers only (other Chromiums may be running): its process tree
const tree = (pid) => [pid, ...execSync(`pgrep -P ${pid} || true`).toString().trim().split("\n").filter(Boolean).flatMap(tree)];
const isRenderer = (p) => { try { return execSync(`cat /proc/${p}/cmdline`).toString().includes("type=renderer"); } catch { return false; } };
const pids = tree(String(server.process().pid)).filter(isRenderer);
let pss = 0; for (const p of pids) { try { const t = execSync(`grep -E '^Pss:' /proc/${p}/smaps_rollup 2>/dev/null`).toString(); pss += Number(t.match(/(\d+)/)[1]); } catch {} }
console.log(JSON.stringify({ page_ready_ms: tReady - t0, first_lookup_ms: tFirst - tClick, second_lookup_ms: tSecond - tFirst, pack_bytes_mb: +(bytes / 1e6).toFixed(2), first_answer_bytes_mb: +(all / 1e6).toFixed(2), renderer_pss_mb: Math.round(pss / 1024), label, status }));
await browser.close();
await server.close();
