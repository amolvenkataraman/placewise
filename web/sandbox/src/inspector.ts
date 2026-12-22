// The point inspector: what the engine answers at a point, every field with the pack layer it
// came from and that layer's sources and licences; the answer under every worldview side by side
// (the views that differ from de facto in full, the rest summarised), each contested answer's
// decision linked to the decision panel with its computed status; and every place's names in
// every language, each with its source. Inspector.tsx draws it, and the card of an area (card.ts).

import type { Area, AreaResult, PlaceNames, Result } from "placewise";

import type { Register } from "./decisions";
import type { MapArea, PageEngine } from "@placewise/map";
import { VIEWS, VIEW_NAMES } from "@placewise/map";
import { store } from "./lib/store";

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

export interface PlaceJson {
  id: string;
  name: string;
  layer?: string;
  row?: number;
  /** the id of the source it is from */
  source?: string;
}

export interface NearJson {
  place: PlaceJson;
  relation: string;
  distance_km: number;
}

/** The place fields of a Result, in order, with their labels. */
export const FIELDS: [string, string][] = [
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

/** Every field an area answer holds or straddles, with its label (docs/area-lookup.md). */
export const AREA_FIELDS: [string, string][] = [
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

/** A place of the answer and its names in every language (null: none could be read). */
export interface NameBlock {
  label: string;
  place: PlaceJson;
  found: PlaceNames | null;
}

/** Each view's answer at a point, and the names of the places they name, by id. */
export interface ViewAnswers {
  answers: [string, ViewAnswer][];
  names: Record<string, string>;
}

/** A fact of an area's card: plain text, codes, or the sources it is from. */
export type Fact = [label: string, value: { text: string } | { codes: string[] } | { sources: string[] }];

/** The card of an area (card.ts): `ready` once the answer is in; `names` null while they are read,
 * undefined when the place has none to read. */
export interface CardPanel {
  kind: "card";
  area: MapArea;
  ready: boolean;
  name: string;
  steps: MapArea[];
  facts: Fact[];
  differ: string[];
  rest: MapArea[];
  names: PlaceNames | null | undefined;
  open(area: MapArea): void;
  resolve(): void;
}

/** What the Explore tab shows: the welcome, a hint once something was closed, a point's answer, an
 * area's, or an area's card. A point's `result` and the rest come as they are read. */
export type Panel =
  | { kind: "intro" }
  | { kind: "empty" }
  | {
      kind: "point";
      title: string | null;
      lat: number;
      lon: number;
      wv: string;
      error?: string;
      result?: Result;
      views?: ViewAnswers;
      names?: NameBlock[];
    }
  | { kind: "area"; area: Area; wv: string; error?: string; answer?: AreaResult }
  | CardPanel;

/** The panel, the context it is drawn with, and what the page measures of it (`data-*` of
 * #inspector, read by scripts/uc4.mjs and the tests). */
export const inspectorState = store<{
  panel: Panel;
  ctx: Context | null;
  state?: "pending" | "answered" | "done" | "error";
  firstMs?: string;
  engineMs?: string;
  totalMs?: string;
  areaMs?: string;
}>({ panel: { kind: "intro" }, ctx: null });

/** Shows `panel` in state `state`, keeping what was measured. */
export const showPanel = (ctx: Context, panel: Panel, state: "pending" | "answered" | "done" | "error" | undefined) =>
  inspectorState.set({ ctx, panel, state });

/** The places of an answer whose names can be read, and their names. */
async function readNames(ctx: Context, r: Result, lang: string): Promise<NameBlock[]> {
  const places: [string, PlaceJson][] = [];
  for (const [field, label] of FIELDS) {
    const p = r[field] as PlaceJson | null;
    if (p?.layer !== undefined && p.row !== undefined) places.push([label, p]);
  }
  const water = r.water as NearJson | null;
  if (water?.place?.layer !== undefined) places.push(["Water", water.place]);
  return Promise.all(
    places.map(async ([label, place]) => ({ label, place, found: await ctx.engine.names(place.layer!, place.row!, lang.split(",")).catch(() => null) })),
  );
}

/** Inspects a point: the answer under `wv` named in `lang`, every view's answer and every name.
 * `isCurrent` stops writing once a newer inspection started. */
export async function inspect(
  ctx: Context,
  lat: number,
  lon: number,
  wv: string,
  lang: string,
  title: string | null,
  isCurrent: () => boolean,
): Promise<void> {
  const started = performance.now();
  const base = { kind: "point" as const, title, lat, lon, wv };
  showPanel(ctx, base, "pending");
  let main: Result;
  try {
    main = await ctx.engine.lookup(lat, lon, { worldview: [wv], languages: lang.split(",") });
  } catch (error) {
    if (isCurrent()) showPanel(ctx, { ...base, error: String(error) }, "error");
    return;
  }
  if (!isCurrent()) return;
  const firstMs = performance.now() - started;
  ctx.answered?.(lat, lon, main);
  inspectorState.set({
    ctx,
    panel: { ...base, result: main },
    state: "answered",
    firstMs: firstMs.toFixed(0),
    engineMs: (ctx.engine.lastMs.lookup ?? -1).toFixed(0), // the rest of firstMs is the queue
  });
  const views = ["de_facto", ...VIEWS];
  const answers: [string, ViewAnswer][] = [];
  const names: Record<string, string> = {};
  const results = await Promise.all(
    views.map((v) => ctx.engine.lookup(lat, lon, { worldview: [v], languages: lang.split(",") }).catch(() => null)),
  );
  if (!isCurrent()) return;
  views.forEach((v, i) => {
    const r = results[i];
    if (!r) return;
    answers.push([v, viewAnswer(r)]);
    for (const f of ["country", "admin1", "admin2"]) {
      const p = r[f] as PlaceJson | null;
      if (p) names[p.id] = p.name;
    }
  });
  const withViews = { ...base, result: main, views: { answers, names } };
  showPanel(ctx, withViews, "answered");
  const blocks = await readNames(ctx, main, lang);
  if (!isCurrent()) return;
  showPanel(ctx, { ...withViews, names: blocks }, "done");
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

/** Inspects an area (docs/area-lookup.md): each field the same everywhere in it, with its source and
 * licence, and the fields that straddle it. */
export async function inspectArea(ctx: Context, area: Area, wv: string, lang: string, isCurrent: () => boolean): Promise<void> {
  const base = { kind: "area" as const, area, wv };
  showPanel(ctx, base, "pending");
  let answer: AreaResult;
  const started = performance.now();
  try {
    answer = await ctx.engine.lookupArea(area, { worldview: [wv], languages: lang.split(",") });
  } catch (error) {
    if (isCurrent()) showPanel(ctx, { ...base, error: String(error instanceof Error ? error.message : error) }, "error");
    return;
  }
  if (!isCurrent()) return;
  inspectorState.set({
    ctx,
    panel: { ...base, answer },
    state: "done",
    areaMs: (performance.now() - started).toFixed(0),
    engineMs: (ctx.engine.lastMs.lookupArea ?? -1).toFixed(0),
  });
}
