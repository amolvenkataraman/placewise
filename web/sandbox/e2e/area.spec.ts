// Area lookup (#12): #area=<box> answers the whole box, the fields that straddle it marked; the
// draw-box and draw-polygon tools answer what is drawn. Over e2e/serve.py's synthetic world (Ukraine
// 44..53 N, 27.5..36.5 E; Russia 51..59 N, 38..46 E), or a live server's real packs.
import { expect, test } from "@playwright/test";

const live = Boolean(process.env.SANDBOX_URL);

test("#area=<box> inside a country answers it for the whole box", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(String(error)));
  await page.goto("/#area=49,30,49.5,30.5");
  const inspector = page.locator("#inspector");
  await expect(inspector).toHaveAttribute("data-state", "done", { timeout: 30_000 });
  await expect(page.locator("#inspect-title")).toHaveText("Box 49.0000, 30.0000 to 49.5000, 30.5000");
  await expect(page.locator('table.fields tr[data-field="country"] td').first()).toContainText(live ? /Ukraine|Україна/ : "Ukraine");
  await expect(page.locator('table.fields tr.straddles[data-field="country"]')).toHaveCount(0);
  if (!live) await expect(page.locator("#area-summary")).toContainText("Every field is the same everywhere in the area.");
  expect(errors).toEqual([]);
});

test("#area=<box> across a border marks the country as straddling", async ({ page }) => {
  await page.goto("/#area=49,35,50,38");
  await expect(page.locator("#inspector")).toHaveAttribute("data-state", "done", { timeout: 30_000 });
  await expect(page.locator('table.fields tr.straddles[data-field="country"]')).toContainText("straddles the area");
  await expect(page.locator("#area-summary")).toContainText("straddle it");
  const json = JSON.parse((await page.locator("#inspector-json").textContent()) ?? "{}");
  expect(json.straddles).toContain("country");
});

test("drawing a box and a polygon answers them", async ({ page }) => {
  await page.goto("/#lat=48.5&lon=32&z=5");
  await expect(page.locator("#status")).toContainText("engine:", { timeout: 30_000 });
  const map = page.locator("#map canvas");
  const box = (await map.boundingBox())!;
  const cx = box.x + box.width / 2;
  const cy = box.y + box.height / 2;

  await page.locator("#tab-explore").click();
  await page.locator(".area-tools-box summary").click();
  await page.locator("#draw-box").click();
  await expect(page.locator("#draw-box")).toHaveAttribute("aria-pressed", "true");
  await page.mouse.move(cx - 40, cy - 30);
  await page.mouse.down();
  await page.mouse.move(cx + 10, cy, { steps: 4 });
  await page.mouse.move(cx + 40, cy + 30, { steps: 4 });
  await page.mouse.up();
  await expect(page).toHaveURL(/#area=[-\d.]+,[-\d.]+,[-\d.]+,[-\d.]+/);
  await expect(page.locator("#draw-box")).toHaveAttribute("aria-pressed", "false");
  await expect(page.locator("#inspector")).toHaveAttribute("data-state", "done", { timeout: 30_000 });
  await expect(page.locator("#inspect-title")).toContainText("Box ");

  await page.locator("#draw-polygon").click();
  for (const [dx, dy] of [[-50, -20], [30, -40], [50, 30]]) {
    await page.mouse.click(cx + dx, cy + dy);
  }
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/#area=p:[-\d.]+%20[-\d.]+,/);
  await expect(page.locator("#inspector")).toHaveAttribute("data-state", "done", { timeout: 30_000 });
  await expect(page.locator("#inspect-title")).toHaveText("Polygon of 3 vertices");

  // a double-click on the map resolves a point again
  await page.mouse.dblclick(cx, cy);
  await expect(page.locator("#inspect-title")).not.toContainText("Polygon", { timeout: 30_000 });
});
