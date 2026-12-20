// Smoke test of decision review: #decision=0014 opens the entry with its computed status, its
// dependencies (the changed ones marked) and its per-view table, identifiers carry their full names
// on hover, and prev/next and the worldview switch keep the URL in step.
// Lookups run in the page on the wasm engine, over the served pack (e2e/serve.py's synthetic one).
import { expect, test } from "@playwright/test";

const live = Boolean(process.env.SANDBOX_URL);

test("#decision=0014 opens the entry and its per-view table", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(String(error)));
  await page.goto("/#decision=0014");

  const entry = page.locator("#entry");
  await expect(entry).toBeVisible();
  await expect(page.locator("#entry-title")).toContainText("0014");
  await expect(page.locator("#entry-title")).toContainText("Crimea");
  await expect(page.locator("#entry-body h2").first()).toBeVisible(); // the markdown is rendered
  await expect(page.locator("#entry-body script")).toHaveCount(0); // and raw HTML is not

  // the computed status and the dependencies, the changed ones marked
  const deps = page.locator("#entry-deps li");
  if (!live) await expect(deps).toHaveCount(5);
  else await expect(deps.first()).toBeVisible(); // the live register's 0014 changes
  if (!live) {
    // the test register's 0014 was approved, then an input it depends on changed
    await expect(page.locator("#entry-meta .badge.status-expired")).toHaveText("expired");
    await expect(page.locator("#entry-approval")).toContainText("Approved by maintainer");
    await expect(page.locator("#entry-approval")).toContainText("expired");
    const disputed = page.locator('#entry-deps li[data-key$="ne_10m_admin_0_disputed_areas.zip"]');
    await expect(disputed.locator(".badge.changed")).toHaveText("changed since approval");
    await expect(page.locator('#entry-deps li[data-key="input cldr/common/cldr-common-49.zip"] .badge.changed')).toHaveCount(0);
    await expect(page.locator('#entry-deps li[data-key="decision 0001"] .badge.status-approved')).toBeVisible();
    await expect(page.locator('#entry-deps li[data-key="decision 0043"] .badge.changed')).toHaveText("changed since approval");
  } else {
    await expect(page.locator("#entry-meta .badge").first()).toHaveText(/^(proposed|approved|expired)$/);
  }

  const rows = page.locator("#views-table tbody tr");
  await expect(rows).toHaveCount(3);
  await expect(rows.locator("th")).toHaveText(["de_facto", "RU", "UA"]);
  // view codes and place ids carry their full names, from the register's data
  await expect(page.locator("#views-table button[data-wv=RU]")).toHaveAttribute("title", /^RU: Russia\./);
  await expect(page.locator("#views-table button[data-wv=UA]")).toHaveAttribute("title", /^UA: Ukraine\./);
  await expect(page.locator("#worldview option[value=GB]")).toHaveAttribute("title", "United Kingdom");
  // the 31 views of the register and de facto; Natural Earth's empty UN and WB columns are not offered
  await expect(page.locator("#worldview option")).toHaveCount(32);
  await expect(page.locator("#worldview option[value=UN], #worldview option[value=WB]")).toHaveCount(0);
  await expect(page.locator("#worldview option[value=TW]")).toHaveCount(1);
  await expect(page.locator("#entry-body code", { hasText: /^iso:UA-40$/ }).first()).toHaveAttribute("title", "Sevastopol");
  await expect(page.locator("#entry-body code", { hasText: /^RU$/ }).first()).toHaveAttribute("title", "Russia");
  // every view answered: four answer cells per row, none still pending, none an error
  await expect(page.locator("#views-table td.pending")).toHaveCount(0, { timeout: 30_000 });
  await expect(page.locator("#views-table td.error")).toHaveCount(0);
  for (const row of await rows.all()) await expect(row.locator("td")).toHaveCount(5);
  const country = (view: string) => page.locator(`#views-table tr[data-view="${view}"] td`).nth(2);
  await expect(country("UA")).toHaveText(live ? /^(Ukraine|Україна)$/ : "Ukraine"); // real packs name it locally
  if (!live) await expect(country("RU")).toHaveText("Russia");
  await expect(page.locator("#status")).toContainText("engine: wasm");

  // the worldview switch is in the URL, and survives prev/next
  await page.locator("#views-table button[data-wv=RU]").click();
  await expect(page).toHaveURL(/#decision=0014&wv=RU$/);
  await expect(page.locator("#worldview")).toHaveValue("RU");
  await page.locator("#prev").click();
  await expect(page).toHaveURL(/#decision=\d{4}&wv=RU$/);
  await expect(page.locator("#entry-title")).not.toContainText("0014");
  await page.locator("#next").click();
  await expect(page.locator("#entry-title")).toContainText("0014");

  // back to the list: every entry, the ones to look at closely marked
  await page.locator("#to-list").click();
  await expect(page).toHaveURL(/#lat=.*&lon=.*&z=.*&wv=RU$/);
  await expect(page.locator("#decisions")).toBeVisible();
  await expect(page.locator('#decision-list li[data-id="0014"]')).toBeVisible();
  if (!live) {
    await expect(page.locator('#decision-list li[data-id="0014"].closer .badge.closer')).toHaveText("Needs a closer look");
    await expect(page.locator('#decision-list li[data-id="0014"] .badge.status-expired')).toHaveText("expired");
    await expect(page.locator('#decision-list li[data-id="0001"] .badge.status-approved')).toHaveText("approved");
  }
  expect(errors).toEqual([]);
});

test("#lat=..&lon=..&z=.. moves the map", async ({ page }) => {
  await page.goto("/#lat=45.2&lon=34.2&z=6&wv=UA");
  await expect(page.locator("#worldview")).toHaveValue("UA");
  await expect(page.locator("#status")).toContainText("engine:");
  await page.locator("#tab-decisions").click();
  await expect(page.locator("#decisions")).toBeVisible();
  const center = await page.evaluate(() => {
    const map = (window as unknown as { __map: { getCenter(): { lat: number; lng: number }; getZoom(): number } }).__map;
    return { ...map.getCenter(), z: map.getZoom() };
  });
  expect(center.lat).toBeCloseTo(45.2, 1);
  expect(center.lng).toBeCloseTo(34.2, 1);
  expect(center.z).toBeCloseTo(6, 1);
});

test("the map is drawn from the engine's tiles, and Enter resolves the middle under every view", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(String(error)));
  await page.goto("/#lat=45.2&lon=34.2&z=6");
  await expect(page.locator("#status")).toContainText("engine: wasm");
  // every layer of the pack has a toggle, and the map paints with tiles the engine made
  await page.locator("#tab-layers").click();
  if (!live) await expect(page.locator("#layer-list input[type=checkbox]")).toHaveCount(2);
  await page.waitForFunction(() => (window as unknown as { __sandbox: { firstIdleMs: number } }).__sandbox.firstIdleMs >= 0);
  expect(await page.evaluate(() => (window as unknown as { __sandbox: { tiles: number } }).__sandbox.tiles)).toBeGreaterThan(0);
  // a point in Crimea, the map's centre: the answer, its sources, and every view's answer, UA's apart
  await page.locator("#map canvas").press("Enter"); // the keyboard's click: the map's centre
  await expect(page.locator("#inspector")).toHaveAttribute("data-state", "done", { timeout: 30_000 });
  await expect(page.locator('#inspector tr[data-field="country"]')).toBeVisible();
  await expect(page.locator('#inspector tr[data-field="disputed"]')).toContainText("Crimea");
  await expect(page.locator('#compare tr[data-view="de_facto"]')).toBeVisible();
  if (!live) {
    await expect(page.locator('#compare tr[data-view="de_facto"] td').first()).toHaveText("Russia");
    await expect(page.locator('#compare tr[data-view="UA"] td').first()).toHaveText("Ukraine");
    await expect(page.locator('#compare tr[data-view="RU"]')).toHaveCount(0); // as de facto
  }
  // a view button switches the map's worldview without a reload
  await page.locator('#inspector button.view[data-wv="UA"]').first().click();
  await expect(page.locator("#worldview")).toHaveValue("UA");
  await expect(page).toHaveURL(/wv=UA/);
  expect(errors).toEqual([]);
});

test("search suggests as you type and flies to the place", async ({ page }) => {
  test.skip(!live, "the synthetic pack has no search index");
  await page.goto("/");
  await expect(page.locator("#status")).toContainText("engine: wasm");
  await page.locator("#search").fill("Ukr");
  // the first search reads the search index: give it time
  await expect(page.locator("#suggestions li").first()).toContainText("Ukraine", { timeout: 30_000 });
  await expect(page.locator("#search")).toHaveAttribute("aria-expanded", "true");
  await page.locator("#search").press("ArrowDown");
  await page.locator("#search").press("Enter");
  await expect(page.locator("#inspect-title")).toContainText(/Ukraine|Україна/);
  await expect(page.locator("#inspector")).toHaveAttribute("data-state", "done", { timeout: 30_000 });
});
