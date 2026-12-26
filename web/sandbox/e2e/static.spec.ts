// The public build (`pnpm build:static`): the synthetic release of e2e/serve.py as a public Sandbox,
// served as Cloudflare would by web/deploy/cloudflare/scripts/serve.mjs, the Worker reading the
// packs by range. Nothing to agree to, nothing written, no server API: only files and ranges.
import { spawn } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";

import { type Page, test as base, expect } from "@playwright/test";

import { openPacks } from "./release";

base.skip(Boolean(process.env.SANDBOX_URL), "runs its own servers");

interface Site {
  url: string;
  counts(): Promise<Record<string, number>>;
}

const test = base.extend<{ site: Site }>({
  site: async ({}, use) => {
    const folder = mkdtempSync(`${tmpdir()}/placewise-e2e-static-`);
    const args = ["run", "python", "web/sandbox/e2e/serve.py", "--static", folder, "--port", "0"];
    const child = spawn("uv", args, { cwd: new URL("../../../", import.meta.url) });
    let out = "";
    const gone = new Promise<void>((resolve) => child.on("exit", () => resolve()));
    const url = await new Promise<string>((resolve, reject) => {
      const read = (chunk: { toString(): string }) => {
        out += chunk.toString();
        const found = /public Sandbox \(local stand-in for Cloudflare\): (http:\S+?)\/\s/.exec(out);
        if (found) resolve(found[1]);
      };
      child.stdout.on("data", read);
      child.stderr.on("data", read);
      void gone.then(() => reject(new Error(`the site stopped:\n${out}`)));
    });
    let stopped = false;
    const stop = async () => {
      if (!stopped) child.kill("SIGTERM");
      stopped = true;
      await gone;
    };
    await use({
      url,
      counts: async () => (await stop(), JSON.parse(readFileSync(`${folder}/counts.json`, "utf-8"))),
    });
    await stop();
    rmSync(folder, { recursive: true, force: true });
  },
});

/** Every request the page makes, but its own files. */
function watch(page: Page) {
  const asked: { method: string; path: string; range: string | null }[] = [];
  page.on("request", (r) => {
    const url = new URL(r.url());
    if (url.protocol.startsWith("http")) asked.push({ method: r.method(), path: url.pathname, range: r.headers()["range"] ?? null });
  });
  return asked;
}

test("the public build reads files and ranges only, and the map answers from them", async ({ page, site }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(String(error)));
  const asked = watch(page);
  const response = await page.goto(`${site.url}/#lat=48.5&lon=34&z=6`);
  expect(response?.headers()["content-security-policy"]).toContain("frame-ancestors 'none'");
  await expect(page.locator("#start")).toHaveCount(0); // nothing to agree to
  await expect.poll(() => openPacks(page), { timeout: 30_000 }).toEqual(expect.arrayContaining(["world", "world-admin", "ukr"]));

  // a point resolves with the wasm engine over the ranges the Worker served
  await page.waitForFunction(() => {
    const map = (window as unknown as { __map: { isMoving(): boolean; loaded(): boolean } }).__map;
    return !map.isMoving() && map.loaded();
  }, null, { timeout: 30_000 });
  const point = await page.evaluate(() => {
    const map = (window as unknown as { __map: { project(p: [number, number]): { x: number; y: number }; getContainer(): HTMLElement } }).__map;
    const box = map.getContainer().getBoundingClientRect();
    const p = map.project([34.5, 50]);
    return [box.left + p.x, box.top + p.y] as [number, number];
  });
  await page.mouse.dblclick(...point);
  await expect(page.locator("#inspector")).toHaveAttribute("data-state", "done", { timeout: 30_000 });
  await expect(page.locator('#inspector tr[data-field="country"]')).toContainText("Ukraine");
  await expect(page.locator('#inspector tr[data-field="admin2"]')).toContainText("Upper");

  // the Data tab says where the packs are, and offers no fetching or deleting
  await page.locator("#tab-data").click();
  await page.locator("#data-packs").click();
  await expect(page.locator("#data")).toContainText("on this site");
  await expect(page.locator("#packs-fetch-all")).toHaveCount(0);
  await expect(page.locator("#packs-remove-all")).toHaveCount(0);

  // the credit line links the sources' licences, which the site serves
  await expect(page.locator(".maplibregl-ctrl-attrib a[href='/ATTRIBUTION.md']")).toHaveCount(1);
  expect((await page.request.get(`${site.url}/ATTRIBUTION.md`)).ok()).toBe(true);

  expect(asked.filter((r) => r.method !== "GET")).toEqual([]);
  expect(asked.filter((r) => /^\/(v1|sandbox\/(start|packs|forget|state|catalog))(\/|$)/.test(r.path))).toEqual([]);
  const packReads = asked.filter((r) => r.path.endsWith(".pw"));
  expect(packReads.length).toBeGreaterThan(0);
  expect(packReads.every((r) => r.range?.startsWith("bytes="))).toBe(true);
  expect(errors).toEqual([]);

  const counts = await site.counts();
  expect(counts.worker).toBe(packReads.length); // only pack files reach the Worker
  expect(counts.packRanges).toBe(packReads.length);
});

test("the Worker refuses what isn't a published pack file", async ({ request, site }) => {
  expect((await request.get(`${site.url}/packs/ukr/ukr-2026.12.pw`, { headers: { Range: "bytes=0-9" } })).status()).toBe(206);
  expect((await request.get(`${site.url}/packs/ukr/ukr-2026.11.pw`)).status()).toBe(404); // not published
  expect((await request.get(`${site.url}/packs/ukr/secret.pw`)).status()).toBe(404);
  expect((await request.post(`${site.url}/packs/ukr/ukr-2026.12.pw`)).status()).toBe(405);
  expect((await request.post(`${site.url}/sandbox/start`)).status()).toBe(404); // no server API
  expect((await request.get(`${site.url}/v1/lookup?lat=50&lon=30`)).status()).toBe(404);
  expect((await request.get(`${site.url}/sandbox/catalog.json`)).ok()).toBe(true);
});
