// The coverage legend's swatches (style.css --step-*) are the colours the map paints the same steps in
// (@placewise/map COLORS.*.ramp): a new theme once turned the legend teal over a blue map.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { COLORS } from "../../map/src/colors.ts";

const css = readFileSync(new URL("../src/style.css", import.meta.url), "utf8");
const block = (selector) => css.slice(css.indexOf(selector + " {")).split("}")[0];
const steps = (text) => [0, 1, 2, 3, "none"].map((s) => text.match(new RegExp(`--step-${s}:\\s*(#[0-9a-f]+)`, "i"))?.[1]);

test("the legend's steps are the map's, in either theme", () => {
  for (const [theme, selector] of [["light", ":root"], ["dark", ':root[data-theme="dark"]']]) {
    const { ramp, none } = COLORS[theme];
    assert.deepEqual(steps(block(selector)), [...ramp, none], theme);
  }
});
