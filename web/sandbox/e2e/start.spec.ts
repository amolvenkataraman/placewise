// The start screen and what is fetched when: nothing before the user agrees, the base packs then,
// each country's own with the map.
import { createServer } from "node:net";

import { expect } from "@playwright/test";

import { enter, openPacks, startSandbox, test } from "./release";

test.skip(Boolean(process.env.SANDBOX_URL), "runs its own servers");

test("nothing is fetched before the user agrees, and the answer is remembered", async ({ page, sandbox }) => {
  const asked: string[] = [];
  page.on("request", (r) => asked.push(`${r.method()} ${new URL(r.url()).pathname}`));
  await page.goto(sandbox.url);
  const start = page.locator("#start");
  await expect(start).toBeFocused();
  await expect(start).toHaveText("My network is unmetered, start");
  await expect(page.locator(".start-packs")).toContainText("Borders, for a first picture");
  await expect(page.locator("#start-screen")).toContainText("placewise-sandbox-"); // the folder
  await page.waitForTimeout(500);
  expect(asked.filter((r) => r.startsWith("POST") || r.includes("/packs/"))).toEqual([]);
  expect((await (await page.request.get(`${sandbox.url}/sandbox/state`)).json()).packs).toEqual({});

  await page.keyboard.press("Enter");
  await expect(page.locator("#start-screen")).toBeHidden();
  await expect.poll(() => openPacks(page), { timeout: 30_000 }).toHaveLength(3);
  // at this zoom no country's own pack is asked for
  expect((await (await page.request.get(`${sandbox.url}/sandbox/state`)).json()).packs.ukr).toBeUndefined();

  await page.reload();
  await expect.poll(() => openPacks(page), { timeout: 30_000 }).toHaveLength(3);
  await expect(page.locator("#start-screen")).toBeHidden();
});

test("a country's pack loads once the map is near, without a reload", async ({ page, sandbox }) => {
  sandbox.hold("ukr");
  await enter(page, sandbox, "#lat=48.5&lon=32&z=3");
  await page.evaluate(() => ((window as unknown as { same: boolean }).same = true));
  expect(await openPacks(page)).not.toContain("ukr");
  await page.evaluate(() => (window as unknown as { __map: { jumpTo(to: object): void } }).__map.jumpTo({ zoom: 7 }));
  const chip = page.locator('.chip-load[data-pack="ukr"]');
  await expect(chip).toContainText("Ukraine");
  sandbox.free("ukr");
  await expect.poll(() => openPacks(page), { timeout: 30_000 }).toContain("ukr");
  await expect(chip).toHaveCount(0);
  expect(await openPacks(page)).not.toContain("rus"); // out of view
  expect(await page.evaluate(() => (window as unknown as { same?: boolean }).same)).toBe(true);
});

test("a failed download says so and can be tried again", async ({ page, sandbox }) => {
  test.setTimeout(120_000);
  sandbox.break("ukr");
  await enter(page, sandbox, "#lat=48.5&lon=32&z=6");
  const retry = page.locator('[data-retry="ukr"]');
  await expect(retry).toBeVisible({ timeout: 60_000 });
  sandbox.free("ukr");
  await retry.click();
  await expect.poll(() => openPacks(page), { timeout: 30_000 }).toContain("ukr");
  await expect(retry).toHaveCount(0);
});

test("a taken port moves the Sandbox to the next free one", async ({ page }) => {
  const other = createServer();
  await new Promise<void>((resolve) => other.listen(0, "127.0.0.1", resolve));
  const taken = other.address().port;
  const sandbox = await startSandbox(taken);
  try {
    const port = Number(new URL(sandbox.url).port);
    expect(port).toBeGreaterThan(taken);
    expect(sandbox.printed()).toContain(`port ${taken} is taken`);
    await enter(page, sandbox); // and it works from there: its own address passes the Host and Origin checks
  } finally {
    await sandbox.stop();
    other.close();
  }
});
