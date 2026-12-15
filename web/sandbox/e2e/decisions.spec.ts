// Smoke test of decision review: #decision=0014 opens the entry with its per-view table, and
// prev/next and the worldview switch keep the URL in step.
import { type Page, expect, test } from "@playwright/test";

const live = Boolean(process.env.SANDBOX_URL);

/** Without a real server, answer lookups here: the country depends on the worldview asked for. */
async function stubLookups(page: Page) {
  if (live) return;
  await page.route("**/v1/lookup?**", (route) => {
    const view = new URL(route.request().url()).searchParams.get("worldview") ?? "de_facto";
    const country = view === "UA" ? "Ukraine" : "Russia";
    return route.fulfill({
      json: {
        label: `Simferopol, Crimea, ${country}`,
        country: { id: "iso:XX", name: country, kind: "country" },
        admin1: { id: "iso:UA-43", name: "Crimea", kind: "admin1" },
        disputed: { name: "Crimea", applied_view: view },
      },
    });
  });
}

test("#decision=0014 opens the entry and its per-view table", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(String(error)));
  await stubLookups(page);
  await page.goto("/#decision=0014");

  const entry = page.locator("#entry");
  await expect(entry).toBeVisible();
  await expect(page.locator("#entry-title")).toContainText("0014");
  await expect(page.locator("#entry-title")).toContainText("Crimea");
  await expect(page.locator("#entry-body h2").first()).toBeVisible(); // the markdown is rendered
  await expect(page.locator("#entry-body script")).toHaveCount(0); // and raw HTML is not

  const rows = page.locator("#views-table tbody tr");
  await expect(rows).toHaveCount(3);
  await expect(rows.locator("th")).toHaveText(["de_facto", "RU", "UA"]);
  // every view answered: four answer cells per row, none still pending, none an error
  await expect(page.locator("#views-table td.pending")).toHaveCount(0, { timeout: 30_000 });
  await expect(page.locator("#views-table td.error")).toHaveCount(0);
  for (const row of await rows.all()) await expect(row.locator("td")).toHaveCount(5);
  const country = (view: string) => page.locator(`#views-table tr[data-view="${view}"] td`).nth(2);
  await expect(country("UA")).toHaveText("Ukraine");
  if (!live) await expect(country("RU")).toHaveText("Russia");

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
  await expect(page.locator('#decision-list li[data-id="0014"].closer')).toBeVisible();
  await expect(page.locator('#decision-list li[data-id="0014"] .badge.closer')).toHaveText("Needs a closer look");
  expect(errors).toEqual([]);
});

test("#lat=..&lon=..&z=.. moves the map", async ({ page }) => {
  await page.goto("/#lat=45.2&lon=34.2&z=6&wv=UA");
  await expect(page.locator("#worldview")).toHaveValue("UA");
  await expect(page.locator("#decisions")).toBeVisible();
  const center = await page.evaluate(() => {
    const map = (window as unknown as { __map: { getCenter(): { lat: number; lng: number }; getZoom(): number } }).__map;
    return { ...map.getCenter(), z: map.getZoom() };
  });
  expect(center.lat).toBeCloseTo(45.2, 1);
  expect(center.lng).toBeCloseTo(34.2, 1);
  expect(center.z).toBeCloseTo(6, 1);
});
