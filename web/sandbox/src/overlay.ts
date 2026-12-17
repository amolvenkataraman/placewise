// The coverage overlay: a choropleth of the computed coverage report (placewise-data's
// coverage/computed/<version>.json, served at /coverage/report.json) over the countries layer.
// "Quality" colours each country by its grade, the seven levels of placewise-data's README map
// (coverage.ts, a port of packbuild/coverage/grade.py, with the map's colours and its stripes for
// extras below the greens); a metric colours each country by the share of its people that metric
// answers for (a layer in a language: "admin1:local", "locality:en"), under the map's worldview
// when the report measures it, else de facto.

import type { ExpressionSpecification, LayerSpecification, Map as MapLibre } from "maplibre-gl";

import { FILLS, HATCH, LABELS, MEANINGS, type Report, grades, hatch, metricKeys, reportViews, shares } from "./coverage";
import { escapeHtml } from "./markdown";

export const QUALITY = "quality";
const NO_DATA = "#d9d4ca";
/** A sequential scale for shares, light to dark. */
const SCALE: [number, string][] = [
  [0, "#f7f4ee"],
  [0.25, "#f1d7a8"],
  [0.5, "#e7a868"],
  [0.75, "#c9653a"],
  [0.9, "#8c2f2b"],
  [1, "#4f1617"],
];

export async function loadReport(): Promise<Report | null> {
  const r = await fetch("/coverage/report.json").catch(() => null);
  return r?.ok ? ((await r.json()) as Report) : null;
}

/** The report's code of a countries feature: ISO alpha-2, else Natural Earth's adm0_a3. */
const CODE: ExpressionSpecification = ["coalesce", ["get", "iso2"], ["get", "adm0_a3"], ""];

function matchColors(colors: Record<string, string>, fallback: string): ExpressionSpecification | string {
  const pairs = Object.entries(colors).flat();
  if (!pairs.length) return fallback;
  return ["match", CODE, ...pairs, fallback] as unknown as ExpressionSpecification;
}

function scale(share: number): string {
  for (let i = SCALE.length - 1; i >= 0; i--) if (share >= SCALE[i][0]) return SCALE[i][1];
  return SCALE[0][1];
}

/** The fill (and stripes) of `mode` under `worldview`. */
export function overlayPaint(doc: Report, mode: string, worldview: string) {
  if (mode === QUALITY) {
    const g = grades(doc);
    const fill: Record<string, string> = {};
    const stripes: Record<string, string> = {};
    for (const [code, grade] of Object.entries(g)) {
      fill[code] = FILLS[grade.level];
      const h = hatch(grade);
      if (h) stripes[code] = `stripes-${h}`;
    }
    return { fill: matchColors(fill, NO_DATA), stripes };
  }
  const view = reportViews(doc).includes(worldview) ? worldview : "de_facto";
  const s = shares(doc, view, mode);
  const fill: Record<string, string> = {};
  for (const [code, share] of Object.entries(s)) fill[code] = scale(share);
  return { fill: matchColors(fill, NO_DATA), stripes: {} as Record<string, string>, view };
}

/** The stripe images the quality mode uses. */
export const STRIPE_COLORS: Record<string, string> = { "stripes-some": HATCH.some, "stripes-most": HATCH.most };

/** Draws `mode` over the countries layer `key` (null mode: removes the overlay). */
export function applyOverlay(map: MapLibre, doc: Report | null, key: string | null, mode: string | null, worldview: string) {
  for (const id of ["coverage-fill", "coverage-stripes", "coverage-line"]) if (map.getLayer(id)) map.removeLayer(id);
  if (!doc || !key || !mode) return;
  const paint = overlayPaint(doc, mode, worldview);
  const base = { source: `geo:${key}`, "source-layer": key };
  const before = map.getLayer("labels") ? "labels" : undefined;
  map.addLayer({ id: "coverage-fill", type: "fill", ...base, paint: { "fill-color": paint.fill, "fill-opacity": 0.82 } } as LayerSpecification, before);
  const striped = Object.entries(paint.stripes);
  if (striped.length) {
    map.addLayer(
      {
        id: "coverage-stripes",
        type: "fill",
        ...base,
        filter: ["in", CODE, ["literal", striped.map(([c]) => c)]],
        paint: { "fill-pattern": ["match", CODE, ...striped.flat(), "stripes-some"] },
      } as LayerSpecification,
      before,
    );
  }
  map.addLayer({ id: "coverage-line", type: "line", ...base, paint: { "line-color": "#ffffff", "line-width": 0.6 } } as LayerSpecification, before);
}

/** The panel: the mode chooser and its legend. */
export function renderOverlayPanel(root: HTMLElement, doc: Report | null, mode: string | null, worldview: string) {
  if (!doc) {
    root.innerHTML = `<p class="muted">No coverage report is served. Start <code>placewise sandbox --coverage FILE</code>
      with a placewise-data report (<code>coverage/computed/&lt;version&gt;.json</code>), or clone placewise-data beside
      this checkout.</p>`;
    return;
  }
  const keys = metricKeys(doc);
  const options = [`<option value="">Off</option>`, `<option value="${QUALITY}">Quality grade (the README map)</option>`]
    .concat(keys.map((k) => `<option value="${escapeHtml(k)}">${escapeHtml(k)}: share of people answered</option>`))
    .join("");
  const legend =
    mode === QUALITY
      ? `<ul class="legend">${Object.entries(LABELS)
          .map(([level, text]) => `<li><span class="swatch" style="background:${FILLS[Number(level)]}"></span><strong>${escapeHtml(text)}</strong> <span class="muted">${escapeHtml(MEANINGS[Number(level)])}</span></li>`)
          .join("")}
          <li><span class="swatch stripes"></span><span class="muted">stripes: extras (2+ some, 4+ most) below the greens</span></li></ul>`
      : mode
        ? `<ul class="legend">${SCALE.map(([v, c]) => `<li><span class="swatch" style="background:${c}"></span>${Math.round(v * 100)}% or more</li>`).join("")}
           <li><span class="swatch" style="background:${NO_DATA}"></span>no number</li></ul>
           <p class="muted">Under ${escapeHtml(reportViews(doc).includes(worldview) ? worldview : "de_facto")}${reportViews(doc).includes(worldview) ? "" : " (the report doesn't measure this view)"}.</p>`
        : "";
  const data = doc as unknown as { data_version?: string };
  root.innerHTML = `<label for="coverage-mode">Colour countries by</label>
    <select id="coverage-mode">${options}</select>
    <p class="muted">Coverage report ${escapeHtml(data.data_version ?? "")}: what placewise answers for the people of each country.</p>
    ${legend}`;
  root.querySelector<HTMLSelectElement>("#coverage-mode")!.value = mode ?? "";
}
