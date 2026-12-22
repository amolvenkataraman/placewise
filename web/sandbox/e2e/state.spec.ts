// What the page keeps and offers around the map: the address holds what is open (the point, the
// card, the tab, the data view, the projection), a right-click chooses among the areas under the
// pointer, the language can be a locale or a list, settings reset, packs are fetched or removed in
// bulk, and a names list with nothing in it can't be opened. Over e2e/serve.py's synthetic release:
// Ukraine (44..53 N, 27.5..36.5 E; East with the districts Upper and Lower) and Russia.
import { type Page, expect } from "@playwright/test";

import { enter, openPacks, test } from "./release";

test.skip(Boolean(process.env.SANDBOX_URL), "runs its own servers");

type MapLike = {
  isMoving(): boolean;
  loaded(): boolean;
  project(p: [number, number]): { x: number; y: number };
  getContainer(): HTMLElement;
  getProjection(): { type: unknown } | undefined;
  jumpTo(o: object): void;
};

async function at(page: Page, lat: number, lon: number): Promise<[number, number]> {
  await page.waitForFunction(() => {
    const map = (window as unknown as { __map: MapLike }).__map;
    return !map.isMoving() && map.loaded();
  }, null, { timeout: 30_000 });
  return page.evaluate(([lon, lat]) => {
    const map = (window as unknown as { __map: MapLike }).__map;
    const box = map.getContainer().getBoundingClientRect();
    const p = map.project([lon, lat]);
    return [box.left + p.x, box.top + p.y] as [number, number];
  }, [lon, lat] as [number, number]);
}
const projection = (page: Page) => page.evaluate(() => String((window as unknown as { __map: MapLike }).__map.getProjection()?.type ?? "mercator"));
/** Reloads the page as the address has it (the browser remembers the agreement to fetch). */
async function reload(page: Page) {
  await page.reload();
  await expect.poll(() => openPacks(page), { timeout: 30_000 }).toEqual(expect.arrayContaining(["world"]));
}

test("the address keeps the resolved point, and a reload resolves it again", async ({ page, sandbox }) => {
  await enter(page, sandbox, "#lat=48.5&lon=34&z=6");
  await expect.poll(() => openPacks(page), { timeout: 30_000 }).toContain("ukr");
  await page.mouse.dblclick(...(await at(page, 50, 34.5)));
  await expect(page.locator("#inspector")).toHaveAttribute("data-state", "done", { timeout: 30_000 });
  await expect(page).toHaveURL(/pin=50\.\d+,34\.\d+/);
  expect(page.url()).not.toContain("tab="); // a pin opens Explore anyway
  await reload(page);
  await expect(page.locator("#inspector")).toHaveAttribute("data-state", "done", { timeout: 30_000 });
  await expect(page.locator('#inspector tr[data-field="admin2"]')).toContainText("Upper");
  await expect(page.locator(".maplibregl-marker")).toHaveCount(1);
  // closing it takes it out of the address
  await page.getByText("Look up a whole area").click();
  await page.locator("#area-clear").click();
  await expect(page).not.toHaveURL(/pin=/);
});

test("the address keeps the open card, and a reload opens it again", async ({ page, sandbox }) => {
  await enter(page, sandbox, "#lat=48.5&lon=34&z=4.5");
  await page.mouse.click(...(await at(page, 50, 34.5)));
  await expect(page.locator("#card-title")).toHaveText("East", { timeout: 30_000 });
  await expect(page).toHaveURL(/pin=50[\d.]*,34[\d.]*&card=/);
  await reload(page);
  await expect(page.locator("#card-title")).toHaveText("East", { timeout: 30_000 });
});

test("the address keeps the tab, the data view and the projection", async ({ page, sandbox }) => {
  await enter(page, sandbox, "#lat=48.5&lon=34&z=4");
  await page.locator("#tab-data").click();
  await page.locator('[data-metric="depth"]').click();
  await expect(page).toHaveURL(/tab=data&color=depth/);
  await page.locator("#tab-layers").click();
  await page.locator("#projection").selectOption("globe");
  await expect.poll(() => projection(page)).toBe("globe");
  await expect(page).toHaveURL(/tab=layers&color=depth&proj=globe/);
  await reload(page);
  await expect(page.locator("#panel-layers")).toBeVisible();
  await expect(page.locator("#projection")).toHaveValue("globe");
  await expect.poll(() => projection(page)).toBe("globe");
  await page.locator("#tab-data").click();
  await expect(page.locator('[data-metric="depth"]')).toHaveAttribute("aria-checked", "true", { timeout: 30_000 });
});

test("the address keeps the country open in the Data tab, with its colours", async ({ page, sandbox }) => {
  await enter(page, sandbox, "#lat=48.5&lon=34&z=4");
  await page.locator("#tab-data").click();
  await page.locator('[data-metric="depth"]').click();
  await page.locator('[data-country="UA"]').click();
  await expect(page).toHaveURL(/tab=data&color=depth&country=UA/);
  await reload(page);
  await expect(page.locator("#country-card")).toHaveAttribute("data-country", "UA", { timeout: 30_000 });
  await expect(page.locator('[data-metric="depth"]')).toHaveAttribute("aria-checked", "true");
  await expect(page).toHaveURL(/tab=data&color=depth&country=UA/);
});

test("a right-click lists every area under the pointer, to open any of them", async ({ page, sandbox }) => {
  await enter(page, sandbox, "#lat=50&lon=34.5&z=6");
  await expect.poll(() => openPacks(page), { timeout: 30_000 }).toContain("ukr");
  const point = await at(page, 50, 34.5);
  await page.mouse.move(...point);
  await expect(page.locator("#tip")).toContainText("2 more here");
  await page.mouse.click(...point, { button: "right" });
  const menu = page.getByRole("menu", { name: "Areas here" });
  await expect(menu.getByRole("menuitem")).toHaveText([/Upper/, /East/, /Ukraine/]);
  await menu.getByRole("menuitem", { name: /Ukraine/ }).click();
  await expect(page.locator("#card-title")).toHaveText("Ukraine", { timeout: 30_000 });
  await expect(menu).toBeHidden();
  // Escape closes it without choosing
  await page.mouse.click(...(await at(page, 50, 34.5)), { button: "right" });
  await expect(menu).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(menu).toBeHidden();
  await expect(page.locator("#card-title")).toHaveText("Ukraine");
});

test("names lists with no names can't be opened", async ({ page, sandbox }) => {
  await enter(page, sandbox, "#lat=48.5&lon=34&z=6");
  await expect.poll(() => openPacks(page), { timeout: 30_000 }).toContain("ukr");
  await page.mouse.dblclick(...(await at(page, 50, 34.5)));
  await expect(page.locator("#inspector")).toHaveAttribute("data-state", "done", { timeout: 30_000 });
  // the synthetic packs have no names tables
  await expect(page.locator("#names-box details")).toHaveCount(0);
  await expect(page.locator('#names-box [aria-disabled="true"]').first()).toContainText("no other names");
  await page.mouse.click(...(await at(page, 50, 34.5)));
  await expect(page.locator("#card-title")).toHaveText("Upper", { timeout: 30_000 });
  await expect(page.locator(".card-names")).toHaveAttribute("aria-disabled", "true", { timeout: 30_000 });
  await expect(page.locator("details.card-names")).toHaveCount(0);
});

test("the language is chosen beside the worldview: any locale, or a list to fall back along", async ({ page, sandbox }) => {
  await enter(page, sandbox, "#lat=48.5&lon=34&z=4");
  const select = page.locator("#views #language");
  await expect(select.locator("option[value=en-US]")).toHaveText(/your browser/i); // Playwright's locale
  await select.selectOption("en");
  await expect(page).toHaveURL(/lang=en(&|$)/);
  await select.selectOption("other");
  const tag = page.locator("#language-tag");
  await tag.fill("pt-BR, en");
  await tag.press("Enter");
  await expect(page).toHaveURL(/lang=pt-BR,en/);
  await expect(select).toHaveValue("pt-BR,en");
  await select.selectOption("other");
  await tag.fill("not a tag!");
  await tag.press("Enter");
  await expect(page.locator("#language-note")).toContainText("not a language tag");
  await expect(page).toHaveURL(/lang=pt-BR,en/);
});

test("the Layers tab resets each setting, or all of them", async ({ page, sandbox }) => {
  await enter(page, sandbox, "#lat=48.5&lon=34&z=4");
  await page.locator("#tab-layers").click();
  const water = page.locator('[data-group="water"]');
  await water.click();
  await expect(water).toHaveAttribute("aria-checked", "false");
  await page.locator("#layers-reset-groups").click();
  await expect(water).toHaveAttribute("aria-checked", "true");

  await water.click();
  await page.locator("#projection").selectOption("globe");
  await page.locator("#views #language").selectOption("fr");
  await page.locator("#worldview").selectOption("UA");
  await page.locator("#tab-data").click();
  await page.locator('[data-metric="depth"]').click();
  await page.locator("#tab-layers").click();
  await page.locator("#reset-all").click();
  await expect(water).toHaveAttribute("aria-checked", "true");
  await expect(page.locator("#projection")).toHaveValue("mercator");
  await expect.poll(() => projection(page)).toBe("mercator");
  await expect(page.locator("#views #language")).toHaveValue("local");
  await expect(page.locator("#worldview")).toHaveValue("de_facto");
  await expect(page).not.toHaveURL(/color=|proj=|lang=|wv=/);
  // and after a reload too: nothing was kept in the browser
  await reload(page);
  await page.locator("#tab-layers").click();
  await expect(water).toHaveAttribute("aria-checked", "true");
});

const packState = (page: Page, name: string) =>
  page.evaluate(async (name) => (await (await fetch("/sandbox/state")).json()).packs[name]?.state ?? "absent", name);

test("the Data tab fetches every pack at once, and removes the fetched ones for a cold start", async ({ page, sandbox }) => {
  await enter(page, sandbox, "#lat=20&lon=0&z=1.5");
  await page.locator("#tab-data").click();
  await page.locator("#data-packs").click();
  await page.locator("#packs-fetch-all").click();
  await page.locator("#packs-confirm").click(); // it says how much first
  await expect.poll(() => packState(page, "ukr"), { timeout: 30_000 }).toBe("ready");
  await expect.poll(() => packState(page, "rus"), { timeout: 30_000 }).toBe("ready");
  await expect(page.locator("#data")).toContainText("5 of 5");

  await page.locator("#packs-remove-all").click();
  await page.locator("#packs-confirm").click();
  await expect.poll(() => packState(page, "ukr"), { timeout: 30_000 }).toBe("absent");
  expect(await packState(page, "rus")).toBe("absent");
  expect(await packState(page, "world")).toBe("ready"); // the base packs stay
  expect(await openPacks(page)).not.toContain("ukr");
  // and the map fetches what it needs again, cold
  await page.evaluate(() => (window as unknown as { __map: MapLike }).__map.jumpTo({ center: [34, 48.5], zoom: 6 }));
  await expect.poll(() => openPacks(page), { timeout: 30_000 }).toContain("ukr");
});
