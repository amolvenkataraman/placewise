// The point inspector: what the engine answers at a point, every field with the pack layer it
// came from and that layer's sources and licences; the answer under every worldview side by side
// (the views that differ from de facto in full, the rest summarised), each contested answer's
// decision linked to the decision panel with its computed status; and every place's names in
// every language, each with its source.

import type { Area, AreaResult, Result } from "placewise";

import type { Register } from "./decisions";
import type { PageEngine } from "@placewise/map";
import { VIEWS, VIEW_NAMES } from "@placewise/map";
import { escapeHtml, skeleton } from "./markdown";

export interface SourceInfo {
  name: string;
  url: string;
  licence: string;
  licence_name: string;
  licence_url: string | null;
  family: string | null;
  credit: string;
}

export interface Context {
  engine: PageEngine;
  /** source id -> its registry entry */
  sources: Record<string, SourceInfo>;
  /** `<pack>/<layer>` -> the layer's source ids */
  layerSources: Record<string, string[]>;
  register: Register | null;
  /** told each point's main answer */
  answered?(lat: number, lon: number, result: Result): void;
}

interface PlaceJson {
  id: string;
  name: string;
  layer?: string;
  row?: number;
  /** the id of the source it is from */
  source?: string;
}

interface NearJson {
  place: PlaceJson;
  relation: string;
  distance_km: number;
}

/** The place fields of a Result, in order, with their labels. */
const FIELDS: [string, string][] = [
  ["country", "Country"],
  ["admin1", "Admin 1"],
  ["admin2", "Admin 2"],
  ["city", "City"],
  ["locality", "Locality"],
  ["sublocality", "Sublocality"],
  ["borough", "Borough"],
  ["postal", "Postcode"],
];

/** What a view decides at a point, as tests/e2e/test_e2e_worldview_quicklinks.py records it. */
export interface ViewAnswer {
  country: string | null;
  /** the country's name as the view names it (China is the People's Republic of China under TW) */
  country_name: string | null;
  admin1: string | null;
  admin2: string | null;
  disputed: [string, string | null] | null;
  water: string | null;
  decision: string | null;
  /** the label, in the inspector's language (English over packs without names) */
  label: string | null;
}

export function viewAnswer(r: Result): ViewAnswer {
  const id = (f: string) => ((r[f] as PlaceJson | null)?.id ?? null);
  const d = r.disputed as { name: string; decision: string | null } | null;
  const water = r.water as NearJson | null;
  const sources = (r.sources ?? {}) as Record<string, string>;
  const wv = sources.worldview ?? "";
  const decision = wv.includes(":") ? wv.slice(wv.lastIndexOf(":") + 1) : "";
  return {
    country: id("country"),
    country_name: (r.country as PlaceJson | null)?.name ?? null,
    admin1: id("admin1"),
    admin2: id("admin2"),
    disputed: d ? [d.name, d.decision ?? null] : null,
    water: water?.place?.name ?? null,
    decision: decision || null,
    label: (r.label as string | null | undefined) ?? null,
  };
}

/** A licence id for people: "LicenseRef-public-domain" is "public domain". */
export const licenceLabel = (id: string): string => (id.startsWith("LicenseRef-") ? id.slice(11).replace(/-/g, " ") : id);

export function viewName(register: Register | null, code: string): string {
  return register?.names.get(code) ?? VIEW_NAMES[code] ?? code;
}

function decisionLink(ctx: Context, id: string | null, wv: string): string {
  if (!id) return '<span class="none">none</span>';
  const d = ctx.register?.decisions.find((x) => x.id === id);
  const status = d
    ? ` <span class="badge status-${escapeHtml(d.status)}" title="${escapeHtml(`Computed status: ${d.status}`)}">${escapeHtml(d.status)}</span>`
    : "";
  const title = d ? `${id}: ${d.title}` : `Decision ${id} of placewise-data's register`;
  const suffix = wv === "de_facto" ? "" : `&wv=${wv}`;
  return `<a class="decision-link" href="#decision=${encodeURIComponent(id)}${suffix}" title="${escapeHtml(title)}">${escapeHtml(id)}</a>${status}`;
}

/** The layer of a source string ("world/countries", "world/worldview:0008") with the licences of its
 * data: the place's own source (`own`) where the answer names it, else every source of the layer. */
function provenance(ctx: Context, source: string | undefined, own?: string): string {
  if (!source) return '<span class="none">-</span>';
  const key = source.split(":")[0];
  const ids = ctx.layerSources[key] ?? ctx.layerSources[key.split("/")[0]] ?? [];
  const chips = (own && ctx.sources[own] ? [own] : ids)
    .map((s) => {
      const info = ctx.sources[s];
      if (!info) return `<span class="src" title="${escapeHtml(s)}">${escapeHtml(s)}</span>`;
      const sa = info.family === "share-alike";
      return `<a class="src${sa ? " odbl" : ""}" href="${escapeHtml(info.url)}" target="_blank" rel="noopener"
        title="${escapeHtml(`${info.name}\nLicence: ${info.licence_name}\n${info.credit}`)}">${escapeHtml(s)}
        <span class="lic">${escapeHtml(licenceLabel(info.licence))}</span></a>`;
    })
    .join(" ");
  return `<code title="${escapeHtml(`The pack layer that answered, and how: ${source}`)}">${escapeHtml(key)}</code> ${chips}`;
}

function place(p: PlaceJson | null | undefined): string {
  if (!p?.name) return '<span class="none">none</span>';
  return `${escapeHtml(p.name)} <code class="pid" title="${escapeHtml(p.name)}">${escapeHtml(p.id)}</code>`;
}

function shortPlace(id: string | null, names: Map<string, string>): string {
  if (!id) return '<span class="none">none</span>';
  const name = names.get(id);
  return name ? `<span title="${escapeHtml(id)}">${escapeHtml(name)}</span>` : `<code>${escapeHtml(id)}</code>`;
}

/** Every field an area answer holds or straddles, with its label (docs/area-lookup.md). */
const AREA_FIELDS: [string, string][] = [
  ...FIELDS.slice(0, 3),
  ["admin3", "Admin 3"],
  ...FIELDS.slice(3),
  ["tz", "Time zone"],
  ["regions", "Regions"],
  ["within", "Within"],
  ["near", "Near"],
  ["airport", "Airport"],
  ["water", "Water"],
  ["disputed", "Disputed"],
];

/** The km of a nearby entry: the point's, or an area's least to greatest. */
function km(n: NearJson, range?: [number, number]): string {
  return range ? `${range[0].toFixed(1)}–${range[1].toFixed(1)} km` : `${n.distance_km.toFixed(1)} km`;
}

/** The main answer: label, every field with its source and licence; for an area, the fields that
 * straddle it too. */
function renderAnswer(ctx: Context, r: Result, wv: string, area?: AreaResult): string {
  const sources = (r.sources ?? {}) as Record<string, string>;
  const rows: string[] = [];
  const range = (key: string) => area?.distances?.[key];
  for (const [field, label] of area ? [...FIELDS.slice(0, 3), ["admin3", "Admin 3"] as [string, string], ...FIELDS.slice(3)] : FIELDS) {
    const p = r[field] as PlaceJson | null;
    if (!p) continue;
    rows.push(`<tr data-field="${field}"><th>${label}</th><td>${place(p)}</td><td>${provenance(ctx, sources[field], p.source)}</td></tr>`);
  }
  if (r.tz) rows.push(`<tr data-field="tz"><th>Time zone</th><td><code>${escapeHtml(String(r.tz))}</code></td><td>${provenance(ctx, sources.tz)}</td></tr>`);
  for (const [field, label] of [["regions", "Regions"], ["within", "Within"]] as const) {
    const list = (r[field] ?? []) as PlaceJson[];
    if (list.length) rows.push(`<tr data-field="${field}"><th>${label}</th><td>${list.map(place).join("<br>")}</td><td>${provenance(ctx, sources[field])}</td></tr>`);
  }
  for (const [field, label] of [["water", "Water"], ["airport", "Airport"]] as const) {
    const n = r[field] as NearJson | null;
    if (n) {
      rows.push(`<tr data-field="${field}"><th>${label}</th><td>${place(n.place)} <span class="muted">${escapeHtml(n.relation)}, ${km(n, range(field))}</span></td><td>${provenance(ctx, sources[field])}</td></tr>`);
    }
  }
  const near = (r.near ?? []) as NearJson[];
  if (near.length) {
    rows.push(`<tr data-field="near"><th>Near</th><td>${near.map((n, k) => `${place(n.place)} <span class="muted">${km(n, range(`near.${k}`))}</span>`).join("<br>")}</td><td>${provenance(ctx, sources.near)}</td></tr>`);
  }
  const d = r.disputed as { name: string; claimants: string[]; administered_by: string | null; applied_view: string; decision: string | null } | null;
  if (d) {
    rows.push(`<tr data-field="disputed"><th>Disputed</th><td>${escapeHtml(d.name)}
      <div class="muted">claimed by ${d.claimants.map((c) => `<code title="${escapeHtml(viewName(ctx.register, c))}">${escapeHtml(c)}</code>`).join(", ") || "-"};
      administered by ${escapeHtml(d.administered_by ?? "-")}; view applied <code title="${escapeHtml(viewName(ctx.register, d.applied_view))}">${escapeHtml(d.applied_view)}</code></div></td>
      <td>decision ${decisionLink(ctx, d.decision, wv)}</td></tr>`);
  }
  if (sources.worldview) {
    const id = sources.worldview.slice(sources.worldview.lastIndexOf(":") + 1);
    rows.push(`<tr data-field="worldview"><th>Worldview</th><td><code>${escapeHtml(sources.worldview)}</code></td><td>decision ${decisionLink(ctx, id, wv)}</td></tr>`);
  }
  for (const field of area?.straddles ?? []) {
    const label = AREA_FIELDS.find(([f]) => f === field)?.[1] ?? field;
    rows.push(`<tr data-field="${escapeHtml(field)}" class="straddles"><th>${escapeHtml(label)}</th>
      <td colspan="2"><span class="straddle" title="Not the same everywhere in the area, or not proven to be">straddles the area</span></td></tr>`);
  }
  return `<p class="answer-label" id="answer-label">${escapeHtml(String(r.label ?? "")) || '<span class="none">no label: its fields straddle</span>'}</p>
    <div class="scroll"><table class="fields" aria-label="Every field of the answer, its source and licence">
      <thead><tr><th scope="col">Field</th><th scope="col">Answer</th><th scope="col">Source and licence</th></tr></thead>
      <tbody>${rows.join("")}</tbody></table></div>`;
}

/** Each view's answer: the views that differ from de facto in full, the others listed. */
function renderViews(ctx: Context, answers: Map<string, ViewAnswer>, names: Map<string, string>, wv: string): string {
  const base = answers.get("de_facto");
  const same = (a: ViewAnswer) => JSON.stringify(a) === JSON.stringify(base);
  const differ = [...answers].filter(([v, a]) => v === "de_facto" || !same(a));
  const agree = [...answers].filter(([v, a]) => v !== "de_facto" && same(a));
  // columns no view shown fills are left out: the table fits the drawer
  const [admin2, water] = [differ.some(([, a]) => a.admin2), differ.some(([, a]) => a.water)];
  const row = (view: string, a: ViewAnswer) => {
    // the disputed area's decision is shown apart only when it isn't the worldview rule's
    const other = a.disputed?.[1] && a.disputed[1] !== a.decision ? ` <span class="muted">(${decisionLink(ctx, a.disputed[1], view)})</span>` : "";
    const disputed = a.disputed ? `${escapeHtml(a.disputed[0])}${other}` : '<span class="none">no</span>';
    return `<tr data-view="${escapeHtml(view)}" data-answer="${escapeHtml(JSON.stringify(a))}" class="${view === wv ? "current" : ""}">
      <th scope="row"><button type="button" class="view" data-wv="${escapeHtml(view)}" title="${escapeHtml(`${view}: ${viewName(ctx.register, view)}. Show the map under this view`)}">${escapeHtml(view)}</button></th>
      <td>${a.country && a.country_name ? `<span title="${escapeHtml(a.country)}">${escapeHtml(a.country_name)}</span>` : shortPlace(a.country, names)}</td><td>${shortPlace(a.admin1, names)}</td>${admin2 ? `<td>${shortPlace(a.admin2, names)}</td>` : ""}
      <td>${disputed}</td>${water ? `<td>${a.water ? escapeHtml(a.water) : '<span class="none">-</span>'}</td>` : ""}<td>${decisionLink(ctx, a.decision, view)}</td></tr>`;
  };
  return `<div class="scroll"><table id="compare" class="compare" aria-label="The point's answer under each worldview">
    <caption>Each view's answer (${differ.length - 1} of ${answers.size - 1} views differ from de facto)</caption>
    <thead><tr><th scope="col">View</th><th scope="col">Country</th><th scope="col">Admin 1</th>${admin2 ? '<th scope="col">Admin 2</th>' : ""}<th scope="col">Disputed</th>${water ? '<th scope="col">Water</th>' : ""}<th scope="col">Decision</th></tr></thead>
    <tbody>${differ.map(([v, a]) => row(v, a)).join("")}</tbody></table></div>
    <p class="muted same-views">As de facto: ${agree.length
      ? agree.map(([v, a]) => `<button type="button" class="view small" data-view="${escapeHtml(v)}" data-wv="${escapeHtml(v)}" data-answer="${escapeHtml(JSON.stringify(a))}" title="${escapeHtml(`${v}: ${viewName(ctx.register, v)}`)}">${escapeHtml(v)}</button>`).join(" ")
      : "none"}</p>`;
}

async function renderNames(ctx: Context, r: Result, lang: string): Promise<string> {
  const places: [string, PlaceJson][] = [];
  for (const [field, label] of FIELDS) {
    const p = r[field] as PlaceJson | null;
    if (p?.layer !== undefined && p.row !== undefined) places.push([label, p]);
  }
  const water = r.water as NearJson | null;
  if (water?.place?.layer !== undefined) places.push(["Water", water.place]);
  const blocks = await Promise.all(
    places.map(async ([label, p]) => {
      const found = await ctx.engine.names(p.layer!, p.row!, lang.split(",")).catch(() => null);
      if (!found || !found.names.length) {
        // nothing to open: not a list
        return `<p class="names-empty" aria-disabled="true">${escapeHtml(label)}: ${escapeHtml(p.name)} <span class="muted">no other names in the open packs</span></p>`;
      }
      const rows = found.names
        .map((n) => {
          const info = ctx.sources[n.source];
          const src = info
            ? `<span title="${escapeHtml(`${info.name}\nLicence: ${info.licence_name}`)}">${escapeHtml(n.source)} <span class="lic">${escapeHtml(info.licence)}</span></span>`
            : escapeHtml(n.source);
          return `<tr><td lang="${escapeHtml(n.tag)}">${escapeHtml(n.text)}</td><td><code>${escapeHtml(n.tag)}</code></td><td>${escapeHtml(n.kind)}</td><td>${src}</td></tr>`;
        })
        .join("");
      return `<details class="names" data-layer="${escapeHtml(p.layer!)}"><summary>${escapeHtml(label)}: ${escapeHtml(found.name ?? p.name)}
        <span class="muted">${found.names.length} names${found.name_en ? `; English ${escapeHtml(found.name_en)}` : ""}</span></summary>
        <table class="names-table"><thead><tr><th scope="col">Name</th><th scope="col">Language</th><th scope="col">Kind</th><th scope="col">Source</th></tr></thead><tbody>${rows}</tbody></table></details>`;
    }),
  );
  return blocks.join("");
}

/** Inspects a point into `root`: the answer under `wv` named in `lang`, every view's answer and
 * every name. `isCurrent` stops writing once a newer inspection started. */
export async function inspect(
  root: HTMLElement,
  ctx: Context,
  lat: number,
  lon: number,
  wv: string,
  lang: string,
  title: string | null,
  isCurrent: () => boolean,
): Promise<void> {
  const started = performance.now();
  const heading = `<h2 id="inspect-title">${title ? `${escapeHtml(title)} <span class="muted">` : ""}${lat.toFixed(5)}, ${lon.toFixed(5)}${title ? "</span>" : ""}</h2>`;
  root.innerHTML = `${heading}<p class="muted" id="inspect-state" role="status">Looking up under ${escapeHtml(viewName(ctx.register, wv))}…</p>${skeleton(5)}`;
  root.dataset.state = "pending";
  let main: Result;
  try {
    main = await ctx.engine.lookup(lat, lon, { worldview: [wv], languages: lang.split(",") });
  } catch (error) {
    if (isCurrent()) {
      root.innerHTML = `${heading}<p class="error">${escapeHtml(String(error))}</p>`;
      root.dataset.state = "error";
    }
    return;
  }
  if (!isCurrent()) return;
  const firstMs = performance.now() - started;
  ctx.answered?.(lat, lon, main);
  root.innerHTML = `${heading}${renderAnswer(ctx, main, wv)}
    <section id="views-box"><p class="muted" role="status">Looking up under every view…</p>${skeleton(4)}</section>
    <section id="names-box"></section>
    <details class="raw"><summary>The answer as JSON</summary><pre id="inspector-json">${escapeHtml(JSON.stringify(main, null, 2))}</pre></details>`;
  root.dataset.state = "answered";
  root.dataset.firstMs = firstMs.toFixed(0);
  root.dataset.engineMs = (ctx.engine.lastMs.lookup ?? -1).toFixed(0); // the rest of firstMs is the queue
  const views = ["de_facto", ...VIEWS];
  const answers = new Map<string, ViewAnswer>();
  const names = new Map<string, string>();
  const results = await Promise.all(
    views.map((v) => ctx.engine.lookup(lat, lon, { worldview: [v], languages: lang.split(",") }).catch(() => null)),
  );
  if (!isCurrent()) return;
  views.forEach((v, i) => {
    const r = results[i];
    if (!r) return;
    answers.set(v, viewAnswer(r));
    for (const f of ["country", "admin1", "admin2"]) {
      const p = r[f] as PlaceJson | null;
      if (p) names.set(p.id, p.name);
    }
  });
  root.querySelector("#views-box")!.innerHTML = renderViews(ctx, answers, names, wv);
  const namesHtml = await renderNames(ctx, main, lang);
  if (!isCurrent()) return;
  root.querySelector("#names-box")!.innerHTML = namesHtml ? `<h3>Names in every language</h3>${namesHtml}` : "";
  root.dataset.state = "done";
}

/** The heading of an area: its box, or its polygon's vertices. */
export function areaTitle(area: Area): string {
  if (Array.isArray(area)) {
    const [s, w, n, e] = area.map((v) => v.toFixed(4));
    return `Box ${s}, ${w} to ${n}, ${e}${area[1] > area[3] ? " (across the antimeridian)" : ""}`;
  }
  const ring = ((area as { coordinates?: number[][][] }).coordinates ?? [[]])[0];
  return `Polygon of ${ring.length} vertices`;
}

/** Inspects an area into `root` (docs/area-lookup.md): each field the same everywhere in it, with
 * its source and licence, and the fields that straddle it. */
export async function inspectArea(
  root: HTMLElement,
  ctx: Context,
  area: Area,
  wv: string,
  lang: string,
  isCurrent: () => boolean,
): Promise<void> {
  const heading = `<h2 id="inspect-title">${escapeHtml(areaTitle(area))}</h2>`;
  root.innerHTML = `${heading}<p class="muted" id="inspect-state" role="status">Looking up the area under ${escapeHtml(viewName(ctx.register, wv))}…</p>${skeleton(5)}`;
  root.dataset.state = "pending";
  let answer: AreaResult;
  const started = performance.now();
  try {
    answer = await ctx.engine.lookupArea(area, { worldview: [wv], languages: lang.split(",") });
  } catch (error) {
    if (isCurrent()) {
      root.innerHTML = `${heading}<p class="error">${escapeHtml(String(error instanceof Error ? error.message : error))}</p>`;
      root.dataset.state = "error";
    }
    return;
  }
  if (!isCurrent()) return;
  const total = AREA_FIELDS.length;
  const straddle = answer.straddles.length;
  const summary = straddle
    ? `${total - straddle} of ${total} fields are the same everywhere in the area; ${straddle} straddle it (or can't be proven not to).`
    : `Every field is the same everywhere in the area.`;
  root.innerHTML = `${heading}<p class="area-summary" id="area-summary">${escapeHtml(summary)}
      <span class="muted">Looked up at ${answer.at.map(([y, x]) => `${y.toFixed(4)}, ${x.toFixed(4)}`).join("; ")} and proven for the whole area.</span></p>
    ${renderAnswer(ctx, answer.result, wv, answer)}
    <details class="raw"><summary>The answer as JSON</summary><pre id="inspector-json">${escapeHtml(JSON.stringify(answer, null, 2))}</pre></details>`;
  root.dataset.state = "done";
  root.dataset.areaMs = (performance.now() - started).toFixed(0);
  root.dataset.engineMs = (ctx.engine.lastMs.lookupArea ?? -1).toFixed(0);
}
