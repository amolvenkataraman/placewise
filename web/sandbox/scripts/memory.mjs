// The tab's memory on a tour of ten cities, with a lookup in each (Linux, headless Chromium):
//   placewise sandbox --port 8779 --packs <a release's folder>
//   pnpm memory http://127.0.0.1:8779
// PSS and swapped PSS of the renderer and the GPU process, and the highest the renderer reached.
// Never return the map from `evaluate`: Playwright would copy all of it, over 1 GB a move.

import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";

import { chromium } from "@playwright/test";

const CITIES = {
  Paris: [2.3522, 48.8566], "New York": [-74.006, 40.7128], Tokyo: [139.6503, 35.6762], "São Paulo": [-46.63, -23.55],
  London: [-0.1278, 51.5074], Delhi: [77.209, 28.6139], Sydney: [151.2093, -33.8688], Berlin: [13.405, 52.52],
  "Mexico City": [-99.1332, 19.4326], Cairo: [31.2357, 30.0444],
};

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1280, height: 800 } });

const children = (pid) => {
  try {
    return execFileSync("pgrep", ["-P", String(pid)], { encoding: "utf8" }).trim().split("\n").map(Number);
  } catch {
    return []; // none
  }
};
const tree = (pid) => [pid, ...children(pid).flatMap(tree)];
/** MB held by this browser's processes of one type ("renderer", "gpu-process"). */
const held = (type, pids = tree(process.pid)) => {
  let kb = 0;
  for (const pid of pids) {
    try {
      if (!readFileSync(`/proc/${pid}/cmdline`, "utf8").includes(`--type=${type}`)) continue;
      for (const [, n] of readFileSync(`/proc/${pid}/smaps_rollup`, "utf8").matchAll(/^(?:Pss|SwapPss):\s+(\d+)/gm)) kb += Number(n);
    } catch {
      // it ended meanwhile
    }
  }
  return Math.round(kb / 1024);
};
/** Until the map has been still, its tiles loaded, for over a second. */
const still = async () => {
  for (let calm = 0, i = 0; calm < 3 && i < 150; i++) {
    await page.waitForTimeout(400);
    calm = (await page.evaluate(() => window.__map.areTilesLoaded() && !window.__map.isMoving())) ? calm + 1 : 0;
  }
};

await page.goto(`${process.argv[2] ?? "http://127.0.0.1:8779"}/#lat=48&lon=2&z=2`);
await page.locator("#start").click({ timeout: 2500 }).catch(() => {}); // only a Sandbox that fetches asks
await page.waitForFunction(() => window.__sandbox?.open.length >= 3, null, { timeout: 90_000 });
await still();

const pids = tree(process.pid);
let highest = 0;
const sampler = setInterval(() => (highest = Math.max(highest, held("renderer", pids))), 250);
const row = async (at) => {
  const { open, heldMb, replaced } = await page.evaluate(() => window.__sandbox);
  console.log(JSON.stringify({ at, renderer_mb: held("renderer"), gpu_mb: held("gpu-process"), engine_mb: heldMb, packs: open.length, replaced }));
};
await row("start");
for (const [name, center] of Object.entries(CITIES)) {
  await page.evaluate((center) => {
    window.__map.jumpTo({ center, zoom: 7.2 });
  }, center);
  await page.waitForTimeout(1200);
  await still();
  await page.mouse.dblclick(760, 420);
  await still();
  await page.waitForTimeout(6000);
  await row(name);
}
clearInterval(sampler);
console.log(JSON.stringify({ highest_renderer_mb: highest }));
await browser.close();
