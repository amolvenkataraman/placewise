// The card of an area clicked on the map: what it is, where it lies (a breadcrumb, each step a click
// away), the worldviews that see it otherwise, the other areas there, and its names.

import type { Entity, Result } from "placewise";

import { type Box, placeBox } from "@placewise/map";
import { type Context, licenceLabel, viewName } from "./inspector";
import type { Role } from "@placewise/map";
import type { MapArea } from "@placewise/map";
import { escapeHtml, skeleton } from "./markdown";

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

/** Shows `area`, clicked at (lat, lon), in `root`. `isCurrent` stops writing once a newer card or
 * answer started. */
export async function showCard(
  root: HTMLElement,
  ctx: Context,
  area: MapArea,
  at: { lat: number; lon: number },
  others: MapArea[],
  wv: string,
  lang: string,
  actions: CardActions,
  isCurrent: () => boolean,
): Promise<void> {
  const head = (name: string) => `<h2 id="card-title">${escapeHtml(name)}</h2><p class="card-kind">${escapeHtml(kindOf(area))}</p>`;
  root.dataset.state = "pending";
  root.innerHTML = `<article class="card"><nav class="crumbs" aria-label="Where it is">${skeleton(1)}</nav>${head(area.name)}${skeleton(4)}</article>`;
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
  const facts: [string, string][] = [];
  const population = Number(entity?.population ?? (place as { population?: number } | null)?.population);
  if (population > 0) facts.push(["People", population.toLocaleString("en")]);
  if (place?.name_en && place.name_en !== name) facts.push(["In English", escapeHtml(place.name_en)]);
  const codes = place?.codes ?? {};
  if (area.role === "land") {
    const iso = [codes.iso2, codes.iso3].filter(Boolean);
    if (iso.length) facts.push(["ISO codes", iso.map((v) => `<code>${escapeHtml(v)}</code>`).join(" ")]);
  } else if (codes.code && !area.id.endsWith(codes.code)) facts.push(["Code", `<code>${escapeHtml(codes.code)}</code>`]);
  facts.push(["Id", `<code>${escapeHtml(area.id)}</code>`]);
  // the place's own source, else its layer's
  const ids = place?.source && ctx.sources[place.source] ? [place.source] : (ctx.layerSources[area.key || place?.layer || ""] ?? []);
  if (ids.length) {
    facts.push(["Source", ids.slice(0, 3).map((s) => {
      const info = ctx.sources[s];
      return info ? `<a class="src" href="${escapeHtml(info.url)}" target="_blank" rel="noopener" title="${escapeHtml(info.credit)}">${escapeHtml(info.name)} <span class="lic">${escapeHtml(licenceLabel(info.licence))}</span></a>` : escapeHtml(s);
    }).join(" ")]);
  }
  const differ = String(area.props.differ ?? "").split("|").filter(Boolean);
  const views = differ.length
    ? `<section class="card-views"><h3>Seen otherwise by ${differ.length} worldview${differ.length > 1 ? "s" : ""}</h3>
        <p>${differ.map((v) => `<button type="button" class="chip view${v === wv ? " current" : ""}" data-wv="${escapeHtml(v)}" title="Show the map under this worldview">${escapeHtml(viewName(ctx.register, v))}</button>`).join(" ")}</p></section>`
    : "";
  const rest = others.filter((o) => o.id !== area.id && !steps.some((s) => s.id === o.id));
  root.innerHTML = `<article class="card">
      <nav class="crumbs" aria-label="Where it is"><ol>
        ${steps.map((s, i) => `<li><button type="button" data-step="${i}">${escapeHtml(s.name)}</button></li>`).join("")}
        <li aria-current="true">${escapeHtml(name)}</li></ol></nav>
      ${head(name)}
      <dl class="facts">${facts.map(([k, v]) => `<div><dt>${escapeHtml(k)}</dt><dd>${v}</dd></div>`).join("")}</dl>
      ${views}
      ${rest.length ? `<section><h3>Also here</h3><ul class="also">${rest.map((o, i) => `<li><button type="button" data-other="${i}">${escapeHtml(o.name)}</button> <span class="muted">${escapeHtml(kindOf(o))}</span></li>`).join("")}</ul></section>` : ""}
      <p class="card-names names-empty" aria-busy="true">Names in every language <span class="muted">looking…</span></p>
      <p><button type="button" class="primary" id="card-resolve">Resolve this exact point</button>
        <span class="muted">or double-click the map</span></p>
    </article>`;
  root.querySelector(".crumbs")!.addEventListener("click", (event) => {
    const step = (event.target as HTMLElement).closest<HTMLElement>("[data-step]")?.dataset.step;
    if (step !== undefined) actions.open(steps[Number(step)]);
  });
  root.querySelector(".also")?.addEventListener("click", (event) => {
    const other = (event.target as HTMLElement).closest<HTMLElement>("[data-other]")?.dataset.other;
    if (other !== undefined) actions.open(rest[Number(other)]);
  });
  root.querySelector("#card-resolve")!.addEventListener("click", actions.resolve);
  // the names are read now, so a list with nothing in it is never offered
  const names = root.querySelector<HTMLElement>(".card-names")!;
  const row = place as (Entity & PlaceJson) | null;
  if (row?.layer === undefined || row.row === undefined) names.remove();
  else {
    const found = await ctx.engine.names(row.layer, row.row, lang.split(",")).catch(() => null);
    if (!isCurrent()) return;
    names.outerHTML = found?.names.length
      ? `<details class="card-names"><summary>Names in every language <span class="muted">${found.names.length}</span></summary><table class="names-table"><thead><tr><th scope="col">Name</th><th scope="col">Language</th><th scope="col">Kind</th></tr></thead><tbody>${found.names
          .map((n) => `<tr><td lang="${escapeHtml(n.tag)}" dir="auto">${escapeHtml(n.text)}</td><td><code>${escapeHtml(n.tag)}</code></td><td>${escapeHtml(n.kind)}</td></tr>`)
          .join("")}</tbody></table></details>`
      : `<p class="card-names names-empty" aria-disabled="true">Names in every language <span class="muted">none: the open packs hold no other names for it</span></p>`;
  }
  root.dataset.state = "done";
}
