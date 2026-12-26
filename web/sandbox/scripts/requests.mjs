// What one visit asks of a host: the requests and bytes of a scripted visit to the Sandbox, per step
// and in all, the pack reads (HTTP Range, what a public site's Worker answers) apart from the page's
// own files. The cost table of docs/deploy-cloudflare.md comes from it. Against a running Sandbox,
// local or public (web/deploy/cloudflare/scripts/serve.mjs):
//   pnpm requests [http://127.0.0.1:8790]
// A fresh browser profile each run: the first visit, with nothing in the browser's cache.
import { chromium } from "@playwright/test";

const base = process.argv.find((a) => a.startsWith("http")) ?? "http://127.0.0.1:8790";
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1280, height: 800 } });

let step = "open";
const steps = new Map();
const tally = (name) => steps.get(name) ?? steps.set(name, { pack_ranges: 0, pack_mb: 0, page_files: 0, page_mb: 0, ms: 0 }).get(name);
page.on("requestfinished", async (request) => {
  const url = new URL(request.url());
  if (!url.protocol.startsWith("http")) return;
  const size = (await request.sizes().catch(() => null))?.responseBodySize ?? 0;
  const t = tally(step);
  if (url.pathname.endsWith(".pw")) {
    t.pack_ranges++;
    t.pack_mb += size / 1e6;
  } else {
    t.page_files++;
    t.page_mb += size / 1e6;
  }
});

const idle = () =>
  page.waitForFunction(() => {
    const map = window.__map;
    return map && !map.isMoving() && map.loaded() && map.areTilesLoaded();
  }, null, { timeout: 120_000, polling: 250 });
const settle = async () => {
  await idle();
  await page.waitForTimeout(1500); // packs fetched ahead, and labels
  await idle();
};
const run = async (name, action) => {
  step = name;
  const t0 = Date.now();
  await action();
  await settle();
  tally(name).ms = Date.now() - t0;
};
const fly = (lat, lon, zoom) =>
  page.evaluate(([lat, lon, zoom]) => window.__map.jumpTo({ center: [lon, lat], zoom }), [lat, lon, zoom]);
const resolveMiddle = async () => {
  const box = await page.locator("#map").boundingBox();
  await page.mouse.dblclick(box.x + box.width / 2, box.y + box.height / 2);
  await page.waitForFunction(() => document.querySelector("#inspector")?.dataset.state === "done", null, { timeout: 60_000 });
};

await run("open the world", () => page.goto(`${base}/#lat=20&lon=0&z=1.9`));
await run("pan to North America", () => fly(45, -95, 3.5));
await run("New York, zoom 10", () => fly(40.73, -73.99, 10));
await run("resolve a point in New York", resolveMiddle);
await run("zoom 13 in Manhattan", () => fly(40.758, -73.985, 13));
await run("Toronto, zoom 9", () => fly(43.7, -79.4, 9));
await run("resolve a point in Toronto", resolveMiddle);
await run("search Vancouver", async () => {
  await page.locator("#search").fill("Vancouver");
  await page.keyboard.press("Enter");
  await page.waitForTimeout(3000);
});
await run("back out to the world", () => fly(20, 0, 1.9));

const total = { pack_ranges: 0, pack_mb: 0, page_files: 0, page_mb: 0, ms: 0 };
const rows = [];
for (const [name, t] of steps) {
  for (const k of Object.keys(total)) total[k] += t[k];
  rows.push({ step: name, ...t, pack_mb: +t.pack_mb.toFixed(2), page_mb: +t.page_mb.toFixed(2) });
}
rows.push({ step: "total", ...total, pack_mb: +total.pack_mb.toFixed(2), page_mb: +total.page_mb.toFixed(2) });
console.table(rows);
console.log(JSON.stringify(total));
await browser.close();
