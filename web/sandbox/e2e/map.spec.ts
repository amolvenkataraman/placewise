// The map itself: a click opens the area under it, a double-click resolves the exact point, two
// worldviews side by side, and the tabs. Over e2e/serve.py's synthetic release: Ukraine (44..53 N,
// 27.5..36.5 E, West and East, East in two districts) and Russia (51..59 N, 38..46 E).
import { type Page, expect } from "@playwright/test";

import { enter, openPacks, test } from "./release";

test.skip(Boolean(process.env.SANDBOX_URL), "runs its own servers");

/** Where a place is on the page, once the map is still and drawn. */
async function at(page: Page, lat: number, lon: number): Promise<[number, number]> {
  await page.waitForFunction(() => {
    const map = (window as unknown as { __map: { isMoving(): boolean; loaded(): boolean } }).__map;
    return !map.isMoving() && map.loaded();
  }, null, { timeout: 30_000 });
  return page.evaluate(([lon, lat]) => {
    const map = (window as unknown as { __map: { project(p: [number, number]): { x: number; y: number }; getContainer(): HTMLElement } }).__map;
    const box = map.getContainer().getBoundingClientRect();
    const p = map.project([lon, lat]);
    return [box.left + p.x, box.top + p.y] as [number, number];
  }, [lon, lat] as [number, number]);
}
const zoom = (page: Page) => page.evaluate(() => (window as unknown as { __map: { getZoom(): number } }).__map.getZoom());

test("a click zooms to the area and opens its card, then its parts", async ({ page, sandbox }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(String(error)));
  await enter(page, sandbox, "#lat=48.5&lon=34&z=4.5");
  await expect(page.locator("#drawer")).toBeHidden(); // closed at first
  await page.mouse.click(...(await at(page, 50, 34.5)));
  await expect(page.locator("#card-title")).toHaveText("East", { timeout: 30_000 });
  await expect(page.locator(".crumbs")).toContainText("Ukraine");
  await expect.poll(() => zoom(page)).toBeGreaterThan(5);
  // its country's pack is here by now, and the districts can be clicked
  await expect.poll(() => openPacks(page), { timeout: 30_000 }).toContain("ukr");
  await page.mouse.click(...(await at(page, 50, 34.5)));
  await expect(page.locator("#card-title")).toHaveText("Upper", { timeout: 30_000 });
  await expect(page.locator(".crumbs")).toContainText("East");
  // a step of the breadcrumb goes back out
  await page.locator(".crumbs").getByRole("button", { name: "Ukraine" }).click();
  await expect(page.locator("#card-title")).toHaveText("Ukraine");
  expect(errors).toEqual([]);
});

test("a double-click resolves the exact point, and does not zoom", async ({ page, sandbox }) => {
  await enter(page, sandbox, "#lat=48.5&lon=34&z=6");
  await expect.poll(() => openPacks(page), { timeout: 30_000 }).toContain("ukr");
  const before = await zoom(page);
  await page.mouse.dblclick(...(await at(page, 50, 34.5)));
  await expect(page.locator("#inspector")).toHaveAttribute("data-state", "done", { timeout: 30_000 });
  await expect(page.locator('#inspector tr[data-field="country"]')).toContainText("Ukraine");
  await expect(page.locator('#inspector tr[data-field="admin1"]')).toContainText("East");
  await expect(page.locator('#inspector tr[data-field="admin2"]')).toContainText("Upper");
  await expect(page.locator("#card-title")).toHaveCount(0); // the double-click was no click
  expect(await zoom(page)).toBeCloseTo(before, 1);
});

test("an answer is refined when its country's pack arrives", async ({ page, sandbox }) => {
  sandbox.hold("ukr");
  await enter(page, sandbox, "#lat=48.5&lon=34&z=4.5");
  await page.mouse.dblclick(...(await at(page, 50, 34.5)));
  await expect(page.locator("#inspector")).toHaveAttribute("data-state", "done", { timeout: 30_000 });
  await expect(page.locator('#inspector tr[data-field="admin2"]')).toHaveCount(0);
  sandbox.free("ukr");
  await expect(page.locator('#inspector tr[data-field="admin2"]')).toContainText("Upper", { timeout: 30_000 });
});

test("compare shows a second worldview behind a divider the keyboard moves", async ({ page, sandbox }) => {
  await enter(page, sandbox, "#lat=46&lon=34&z=5");
  await expect(page.locator("#worldview option:checked")).toHaveText("De facto");
  await expect(page.locator("#worldview option[value=UA]")).toHaveText("Ukraine"); // full names
  await page.locator("#compare-toggle").click();
  await expect(page.locator("#map-right canvas")).toBeVisible();
  await page.locator("#worldview-right").selectOption("UA");
  await expect(page.locator("#side-right")).toHaveText("Ukraine");
  await expect(page).toHaveURL(/vs=UA/);
  const divider = page.locator("#divider");
  await divider.focus();
  await page.keyboard.press("ArrowRight");
  await expect(divider).toHaveAttribute("aria-valuenow", "52");
  const box = (await divider.boundingBox())!;
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await page.mouse.down();
  await page.mouse.move(400, box.y + box.height / 2, { steps: 4 });
  await page.mouse.up();
  expect(Number(await divider.getAttribute("aria-valuenow"))).toBeLessThan(40);
  // the maps move together
  await page.evaluate(() => (window as unknown as { __map: { jumpTo(to: object): void } }).__map.jumpTo({ zoom: 5.5 }));
  await expect(page).toHaveURL(/z=5\.5/);
  await page.locator("#compare-toggle").click();
  await expect(page.locator("#map-right")).toBeHidden();
  await expect(page).not.toHaveURL(/vs=/);
});

test("a link pasted into the open page is followed, its worldviews included", async ({ page, sandbox }) => {
  await enter(page, sandbox, "#lat=48.5&lon=34&z=5");
  await page.evaluate(() => (location.hash = "#lat=55&lon=42&z=6&wv=UA&vs=RU&lang=en"));
  await expect(page.locator("#worldview")).toHaveValue("UA");
  await expect(page.locator("#side-right")).toHaveText("Russia");
  // the address is the link's from the first moment: a reload then opens it, not the place before
  expect(page.url()).toContain("lat=55");
  await expect.poll(() => zoom(page), { timeout: 15_000 }).toBeCloseTo(6, 1);
  await expect(page).toHaveURL(/lat=55[.\d]*&lon=42[.\d]*&z=6[.\d]*&wv=UA&vs=RU&lang=en/);
});

test("the tabs open the drawer, and the Data tab maps and lists the coverage", async ({ page, sandbox }) => {
  await enter(page, sandbox);
  for (const name of ["explore", "layers", "data", "places", "decisions"]) {
    await page.locator(`#tab-${name}`).click();
    await expect(page.locator(`#panel-${name}`)).toBeVisible();
    await expect(page.locator(`#tab-${name}`)).toHaveAttribute("aria-expanded", "true");
  }
  await page.keyboard.press("Escape");
  await expect(page.locator("#drawer")).toBeHidden();

  await page.locator("#tab-data").click();
  await page.locator('[data-metric="depth"]').click();
  await page.locator('[data-country="UA"]').click();
  const card = page.locator("#country-card");
  await expect(card).toContainText("Counties, districts");
  await expect(card).toContainText("The city is <b>not</b> a boundary."); // the data's text, escaped
  await page.locator("#data-packs").click();
  await expect(page.locator("#data")).toContainText("Ukraine");
  await page.locator("#data-sources").click();
  await expect(page.locator("#data")).toContainText("2026-12-01");
});

const stats = (page: Page) =>
  page.evaluate(() => {
    const s = (window as unknown as { __sandbox: { tiles: number; labelTiles: number; cached: number } }).__sandbox;
    return { tiles: s.tiles, labels: s.labelTiles, cached: s.cached, open: (s as unknown as { open: string[] }).open.join() };
  });
const still = (page: Page) =>
  page.waitForFunction(() => {
    const map = (window as unknown as { __map: { isMoving(): boolean; loaded(): boolean; areTilesLoaded(): boolean } }).__map;
    return !map.isMoving() && map.loaded() && map.areTilesLoaded();
  }, null, { timeout: 30_000 });
const jump = (page: Page, lat: number, lon: number, z: number) =>
  page.evaluate(([lat, lon, z]) => (window as unknown as { __map: { jumpTo(o: object): void } }).__map.jumpTo({ center: [lon, lat], zoom: z }), [lat, lon, z]);

test("zooming into a city and back out draws the world from the page's cache", async ({ page, sandbox }) => {
  // both countries' packs open first, so the world's labels are the same before and after
  await enter(page, sandbox, "#lat=50&lon=34.5&z=6");
  await expect.poll(() => openPacks(page), { timeout: 30_000 }).toEqual(expect.arrayContaining(["ukr", "rus"]));
  await jump(page, 48.5, 34, 2);
  await still(page);
  const world = await stats(page);
  for (const z of [6, 9, 12]) {
    await jump(page, 50, 34.5, z);
    await still(page);
  }
  const city = await stats(page);
  expect(city.tiles).toBeGreaterThan(world.tiles);
  await jump(page, 48.5, 34, 2);
  await still(page);
  const back = await stats(page);
  expect(back.tiles + back.labels).toBe(city.tiles + city.labels); // the engine made nothing again
  expect(back.cached).toBeGreaterThan(city.cached);
});

const packState = (page: Page, name: string) =>
  page.evaluate(async (name) => {
    const state = await (await fetch("/sandbox/state")).json();
    return state.packs[name] ?? null;
  }, name);

test("two zooms before a country's detail is drawn, its pack is fetched ahead but not opened", async ({ page, sandbox }) => {
  await enter(page, sandbox, "#lat=48.5&lon=31&z=3.2");
  await expect.poll(async () => (await packState(page, "ukr"))?.state, { timeout: 30_000 }).toBe("ready");
  expect(await openPacks(page)).not.toContain("ukr"); // on disk, not in the engine
  await jump(page, 48.5, 31, 5.5);
  await expect.poll(() => openPacks(page), { timeout: 30_000 }).toContain("ukr");
});

test("imagery is fetched only once chosen, under the map, with its credit", async ({ page, sandbox }) => {
  const asked: string[] = [];
  // a grey tile in place of the provider's: the test never leaves the machine
  const grey = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAAAAAA6fptVAAAACklEQVR4nGNgAAAAAgAB4iG8MwAAAABJRU5ErkJggg==", "base64");
  await page.route("https://tiles.maps.eox.at/**", (route) => {
    asked.push(route.request().url());
    return route.fulfill({ status: 200, contentType: "image/png", body: grey });
  });
  await enter(page, sandbox, "#lat=48.5&lon=34&z=4");
  await still(page);
  expect(asked).toEqual([]);
  await page.locator("#tab-layers").click();
  await page.locator("#imagery").selectOption("s2-2016");
  await expect.poll(() => asked.length, { timeout: 30_000 }).toBeGreaterThan(0);
  expect(asked[0]).toMatch(/^https:\/\/tiles\.maps\.eox\.at\/wmts\/1\.0\.0\/s2cloudless_3857\/default\/g\/\d+\/\d+\/\d+\.jpg$/);
  const order = await page.evaluate(() => (window as unknown as { __map: { getStyle(): { layers: { id: string }[] } } }).__map.getStyle().layers.map((l) => l.id));
  expect(order.slice(0, 2)).toEqual(["background", "imagery"]); // under every pack layer
  await expect(page.locator(".maplibregl-ctrl-attrib")).toContainText("Sentinel-2 cloudless");
  // a keyed source without its key asks for nothing and says why
  await page.locator("#imagery").selectOption("maptiler");
  await expect(page.locator("#imagery-key-field")).toBeVisible();
  await expect(page.locator("#imagery-note")).toContainText("Enter your key");
  await expect.poll(() => page.evaluate(() => (window as unknown as { __map: { getLayer(id: string): unknown } }).__map.getLayer("imagery") ?? null)).toBeNull();
  await page.locator("#imagery").selectOption("");
  await expect.poll(() => page.evaluate(() => (window as unknown as { __map: { getLayer(id: string): unknown } }).__map.getLayer("imagery") ?? null)).toBeNull();
});
