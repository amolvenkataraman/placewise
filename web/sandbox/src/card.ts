// The card of an area clicked on the map: what it is, where it lies (a breadcrumb, each step a click
// away), the worldviews that see it otherwise, the other areas there, and its names. Card.tsx draws
// it in the Explore tab (inspector.ts keeps what the tab shows).

import type { Entity, Result } from "placewise";

import { type Box, placeBox } from "@placewise/map";
import { type CardPanel, type Context, type Fact, showPanel } from "./inspector";
import type { Role } from "@placewise/map";
import type { MapArea } from "@placewise/map";

const KINDS: Record<Role, string> = {
  land: "Country", disputed: "Disputed area", water: "Water", admin1: "State, province or region", admin2: "County or district",
  locality: "Municipality", park: "Park", postal: "Postcode area", timezone: "Time zone", region: "Region", place: "City",
  airport: "Airport", town: "Town", notable: "Notable place", "postcode-point": "Postcode", "park-point": "Park", point: "Place",
};

/** "Park · National Park", "County or district". */
export function kindOf(area: MapArea): string {
  const own = [area.props.designation, area.props.type].find((v) => typeof v === "string" && v && v.length < 40) as string | undefined;
  const kind = KINDS[area.role];
  return own && area.role !== "land" && own.toLowerCase() !== kind.toLowerCase() ? `${kind} · ${own}` : kind;
}

/** From outermost to innermost. */
const CRUMBS: [string, Role, number][] = [
  ["country", "land", 0], ["admin1", "admin1", 1], ["admin2", "admin2", 2], ["admin3", "admin2", 3],
];
const DEPTH: Partial<Record<Role, number>> = { land: 0, water: 9, disputed: 1, admin1: 1, admin2: 2 };

interface PlaceJson {
  id: string;
  name: string;
  layer?: string;
  row?: number;
  bbox?: unknown;
}

export interface CardActions {
  open(area: MapArea): void;
  resolve(): void;
}

/** Shows `area`, clicked at (lat, lon). `isCurrent` stops writing once a newer card or answer
 * started. */
export async function showCard(
  ctx: Context,
  area: MapArea,
  at: { lat: number; lon: number },
  others: MapArea[],
  wv: string,
  lang: string,
  actions: CardActions,
  isCurrent: () => boolean,
): Promise<void> {
  const pending: CardPanel = { kind: "card", area, ready: false, name: area.name, steps: [], facts: [], differ: [], rest: [], names: undefined, ...actions };
  showPanel(ctx, pending, "pending");
  const options = { worldview: [wv], languages: lang.split(",") };
  const [answer, entity] = await Promise.all([
    ctx.engine.lookup(at.lat, at.lon, options).catch(() => null as Result | null),
    ctx.engine.get(area.id, options),
  ]);
  if (!isCurrent()) return;
  if (answer) ctx.answered?.(at.lat, at.lon, answer);

  const here = CRUMBS.map(([field]) => answer?.[field] as PlaceJson | null).find((p) => p?.id === area.id);
  const place = (entity?.place ?? here ?? null) as (PlaceJson & { codes?: Record<string, string>; name_en?: string; source?: string }) | null;
  const name = here?.name ?? place?.name ?? area.name;
  const depth = DEPTH[area.role] ?? 4;
  const steps: MapArea[] = [];
  for (const [field, r, d] of CRUMBS) {
    const p = answer?.[field] as PlaceJson | null;
    if (!p || p.id === area.id || d >= depth) continue;
    const drawn = others.find((o) => o.id === p.id);
    const box: Box | null = drawn?.box ?? placeBox(p.bbox);
    if (box) steps.push({ id: p.id, name: p.name, role: r, key: drawn?.key ?? "", box, props: drawn?.props ?? {} });
  }
  const facts: Fact[] = [];
  const population = Number(entity?.population ?? (place as { population?: number } | null)?.population);
  if (population > 0) facts.push(["People", { text: population.toLocaleString("en") }]);
  if (place?.name_en && place.name_en !== name) facts.push(["In English", { text: place.name_en }]);
  const codes = place?.codes ?? {};
  if (area.role === "land") {
    const iso = [codes.iso2, codes.iso3].filter(Boolean);
    if (iso.length) facts.push(["ISO codes", { codes: iso }]);
  } else if (codes.code && !area.id.endsWith(codes.code)) facts.push(["Code", { codes: [codes.code] }]);
  facts.push(["Id", { codes: [area.id] }]);
  // the place's own source, else its layer's
  const ids = place?.source && ctx.sources[place.source] ? [place.source] : (ctx.layerSources[area.key || place?.layer || ""] ?? []);
  if (ids.length) facts.push(["Source", { sources: ids.slice(0, 3) }]);
  const differ = String(area.props.differ ?? "").split("|").filter(Boolean);
  const rest = others.filter((o) => o.id !== area.id && !steps.some((s) => s.id === o.id));
  // the names are read now, so a list with nothing in it is never offered
  const row = place as (Entity & PlaceJson) | null;
  const readable = row?.layer !== undefined && row.row !== undefined;
  const card: CardPanel = { ...pending, ready: true, name, steps, facts, differ, rest, names: readable ? null : undefined };
  showPanel(ctx, card, "pending");
  if (!readable) {
    showPanel(ctx, card, "done");
    return;
  }
  const found = await ctx.engine.names(row.layer!, row.row!, lang.split(",")).catch(() => null);
  if (!isCurrent()) return;
  showPanel(ctx, { ...card, names: found ?? { name: null, name_en: null, names: [] } }, "done");
}
