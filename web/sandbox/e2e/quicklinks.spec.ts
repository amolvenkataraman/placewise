// The quick-links over real packs: each one, clicked in the Places tab, opens its point in
// the inspector, and the page's answer under every view (the wasm engine's, in the page) is the one
// tests/e2e/test_e2e_worldview_quicklinks.py expects of the Python engine
// (tests/e2e/worldview_quicklinks.json, each point's `answers`): country, admin-1, admin-2, the
// disputed area and its decision, the water, the worldview decision and the English label. The
// file's `decisions` (checked against placewise-data by the Python test) and `names` (the names
// packs, which no release carries yet) are not the page's to check here.
//
// It needs a `placewise sandbox` over the world and world-water packs:
//   placewise sandbox --port 8771 --packs <folder with world and world-water>
//   SANDBOX_URL=http://127.0.0.1:8771 SANDBOX_QUICKLINKS=1 pnpm smoke e2e/quicklinks.spec.ts
import { readFileSync } from "node:fs";

import { expect, test } from "@playwright/test";

import { GROUPS } from "../src/quicklinks";

type Answer = Record<string, unknown>;
const EXPECTED = (
  JSON.parse(readFileSync(new URL("../../../tests/e2e/worldview_quicklinks.json", import.meta.url), "utf-8")) as {
    points: Record<string, { answers: Record<string, Answer> }>;
  }
).points;

test.skip(!process.env.SANDBOX_QUICKLINKS, "needs a sandbox over the world and world-water packs (SANDBOX_QUICKLINKS=1)");

test("the quick-links are the e2e test's points", () => {
  const names = GROUPS.flatMap((g) => g.links.map((l) => l.name));
  const expected = Object.keys(EXPECTED).filter((k) => !k.includes(" (world without "));
  expect(new Set(names)).toEqual(new Set(expected));
  expect(names.length).toBe(expected.length);
});

/** The expectations of `name`: its own, and a variant's for packs without some id. */
function expectations(name: string): Record<string, Answer>[] {
  return Object.entries(EXPECTED)
    .filter(([k]) => k === name || k.startsWith(`${name} (world without `))
    .map(([, v]) => v.answers);
}

function agrees(page: Record<string, Answer>, expected: Record<string, Answer>): string[] {
  const problems: string[] = [];
  const base = expected.de_facto;
  for (const [view, answer] of Object.entries(page)) {
    const want = view === "de_facto" ? base : { ...base, ...(expected[view] ?? {}) };
    if (JSON.stringify(answer) !== JSON.stringify(want)) {
      problems.push(`${view}: page ${JSON.stringify(answer)} != expected ${JSON.stringify(want)}`);
    }
  }
  for (const view of Object.keys(expected)) if (!(view in page)) problems.push(`${view}: not answered by the page`);
  return problems;
}

for (const group of GROUPS) {
  test(`quick-links: ${group.title}`, async ({ page }) => {
    test.setTimeout(30_000 * group.links.length);
    const errors: string[] = [];
    page.on("pageerror", (error) => errors.push(String(error)));
    await page.goto("/#lang=en"); // the expectations are in English
    await expect(page.locator("#status")).toContainText("engine: wasm", { timeout: 60_000 });
    const failures: string[] = [];
    for (const link of group.links) {
      if (await page.locator("#panel-places").isHidden()) await page.locator("#tab-places").click();
      await page.locator(`#quicklinks a[data-ql="${link.name.replace(/"/g, '\\"')}"]`).click();
      await expect(page.locator("#inspect-title")).toContainText(link.name);
      await expect(page.locator("#inspector")).toHaveAttribute("data-state", "done", { timeout: 30_000 });
      await expect(page).toHaveURL(new RegExp(`#ql=${encodeURIComponent(link.name).replace(/[()]/g, "\\$&")}`));
      const answers = await page.locator("#inspector [data-view][data-answer]").evaluateAll((els) =>
        Object.fromEntries(els.map((el) => [(el as HTMLElement).dataset.view!, JSON.parse((el as HTMLElement).dataset.answer!)])),
      );
      expect(Object.keys(answers)).toContain("de_facto");
      const tries = expectations(link.name).map((e) => agrees(answers, e));
      expect(tries.length, `${link.name} has expectations`).toBeGreaterThan(0);
      if (!tries.some((p) => p.length === 0)) failures.push(`${link.name}:\n  ${tries[0].join("\n  ")}`);
    }
    expect(failures, failures.join("\n")).toEqual([]);
    expect(errors).toEqual([]);
  });
}
