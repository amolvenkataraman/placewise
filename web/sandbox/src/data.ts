// The Data tab: what this release holds. Four views: coverage (a map by country with its legend and
// table, and a card per country with what is known to be missing), the packs (each fetched by hand,
// or all at once, and the fetched ones removed again to measure a cold start), the sources' dates
// and licences, and how the last point was resolved.

import type { ExpressionSpecification } from "maplibre-gl";
import type { Result } from "placewise";

import type { Context } from "./inspector";
import { licenceLabel, viewName } from "./inspector";
import type { Library } from "./library";
import { escapeHtml } from "./markdown";
import { bytes, languageName, packTitle } from "@placewise/map";
import { type CountryReport, DEPTHS, METRICS, type Metric, type Report, percent, steps, underView } from "./report";
import { COLORS, type Theme } from "./theme";

export interface DataTab {
  /** Draws the open view again: the packs, the worldview or the last answer changed. */
  render(): void;
  showCountry(code: string): void;
  showMap(metric: string | null): void;
  /** The plain map, every country, no filter. */
  reset(): void;
  readonly metric: string | null;
  /** the country whose card is open */
  readonly country: string | null;
}

export interface DataHost {
  ctx: Context;
  library: Library;
  report(): Report | null;
  view(): string;
  countryName(code: string): string;
  lastAnswer(): { lat: number; lon: number; result: Result } | null;
  /** Colours the countries, or stops */
  paint(fill: ((theme: Theme) => ExpressionSpecification) | null): void;
  fly(code: string): void;
  /** the colouring or the open country changed (the address keeps them) */
  changed(): void;
  /** packs were deleted from the cache: what the page made from them goes too */
  forgot(): void;
}

/** The packs "Remove fetched packs" deletes: those in the cache but the base packs. */
const BASE = ["world-admin", "world", "world-water"];

const VIEWS = [["coverage", "Coverage"], ["packs", "Packs"], ["sources", "Sources"], ["trace", "Trace"]] as const;
type View = (typeof VIEWS)[number][0];

const SHARES: [string, string][] = [
  ["admin1", "States, provinces"], ["admin2", "Counties, districts"], ["admin3", "Municipalities, wards"], ["locality", "City or town"],
  ["postal", "Postcode"], ["metro", "Metro area"], ["region", "Curated region"], ["park", "Inside a park"],
];

/** A label, a bar and its value: the value is always written. */
function bar(label: string, value: number, note = ""): string {
  return `<div class="bar"><span class="bar-label">${escapeHtml(label)}</span>
    <span class="bar-track" title="${escapeHtml(`${label}: ${percent(value)}${note}`)}"><span class="bar-fill" style="width:${(value * 100).toFixed(1)}%"></span></span>
    <span class="bar-value">${percent(value)}</span></div>`;
}

const GAP_TITLES: Record<string, string> = {
  share_alike: "More in a share-alike pack", depth: "Depth", accuracy: "Accuracy", parks: "Parks", unmeasured: "Not measured",
};

export function setupData(root: HTMLElement, host: DataHost): DataTab {
  let open: View = "coverage";
  let metric: Metric | null = null;
  let country: string | null = null;
  let filter = "";
  let allNames = false;
  let confirming: "fetch" | "remove" | null = null;
  let removing = false;

  /** Whether this Sandbox may use the share-alike packs: it refuses them otherwise. */
  const optedIn = () => !Object.values(host.library.state.packs).some((p) => p.state === "refused");

  const paint = () => {
    const report = host.report();
    if (!metric || !report) {
      host.paint(null);
      return;
    }
    const of = steps(report, metric, host.view(), optedIn());
    host.paint((theme) => {
      const c = COLORS[theme];
      const match: unknown[] = ["match", ["coalesce", ["get", "iso2"], ["get", "adm0_a3"], ""]];
      for (const [code, step] of of) match.push(code, c.ramp[step]);
      return (of.size ? [...match, c.none] : c.none) as ExpressionSpecification;
    });
  };

  const countryCard = (report: Report, code: string): string => {
    const c = underView(report, code, host.view(), optedIn());
    if (!c) return `<p class="muted">${escapeHtml(viewName(host.ctx.register, host.view()))} doesn't see ${escapeHtml(host.countryName(code))} as a country of its own.</p>`;
    const level = report.levels.find((l) => l.level === c.level);
    const names = c.names?.city;
    const bars = SHARES.filter(([k]) => c.shares[k] !== undefined).map(([k, label]) => bar(label, c.shares[k], " of people")).join("");
    const gap = (g: CountryReport["gaps"][number]) => {
      const sa = g.kind === "share_alike";
      return `<li class="gap gap-${escapeHtml(g.kind)}"><strong>${escapeHtml(GAP_TITLES[g.kind] ?? g.kind)}.</strong> ${escapeHtml(g.text)}
        ${sa && g.packs?.length ? `<span class="muted">Pack${g.packs.length > 1 ? "s" : ""}: ${g.packs.map((p) => `<code>${escapeHtml(p)}</code>`).join(", ")}.</span>` : ""}</li>`;
    };
    return `<article class="country-card" id="country-card" data-country="${escapeHtml(code)}">
      <header><h3>${escapeHtml(c.name)}</h3><button type="button" id="country-close" class="plain">All countries</button></header>
      <div class="tiles">
        <div><b>${escapeHtml(DEPTHS[c.depth])}</b><span>deepest level</span></div>
        ${level ? `<div title="${escapeHtml(level.meaning)}"><b>${escapeHtml(level.label)}</b><span>overall grade</span></div>` : ""}
        ${c.population ? `<div><b>${Intl.NumberFormat("en", { notation: "compact", maximumSignificantDigits: 3 }).format(c.population)}</b><span>people</span></div>` : ""}
      </div>
      <h4>Share of people each field answers</h4>${bars || '<p class="muted">Not measured.</p>'}
      ${names ? `<h4>City names</h4>${names[1] !== null ? bar(`In ${c.languages.slice(0, 3).map(languageName).join(", ") || "a local language"}`, names[1]) : ""}${names[2] !== null ? bar("In English", names[2]) : ""}
        <p class="muted">${names[0].toLocaleString("en")} cities${report.names_version && report.names_version !== report.version ? `, counted in release ${escapeHtml(report.names_version)}` : ""}.</p>` : ""}
      <h4>Known gaps</h4>${c.gaps.length ? `<ul class="gaps">${c.gaps.map(gap).join("")}</ul>` : '<p class="muted">None recorded.</p>'}
    </article>`;
  };

  const coverage = (): string => {
    const report = host.report();
    if (!report) {
      return `<p class="muted">${host.library.state.mode === "local" ? "No coverage report beside these packs: start with <code>--coverage FILE</code>, or keep the release's <code>coverage-*.json</code> in their folder." : "This release has no coverage report."}</p>`;
    }
    const seg = `<div class="segments" role="radiogroup" aria-label="Colour the map by">${[null, ...METRICS]
      .map((m) => `<button type="button" role="radio" aria-checked="${(m?.id ?? null) === (metric?.id ?? null)}" data-metric="${m?.id ?? ""}">${m ? escapeHtml(m.title) : "Plain map"}</button>`)
      .join("")}</div>`;
    const legend = metric
      ? `<p class="muted">${escapeHtml(metric.lead)}</p><ul class="legend" aria-label="Legend">${metric.steps
          .map((s, i) => `<li><span class="swatch step-${i}"></span>${escapeHtml(s)}</li>`)
          .join("")}<li><span class="swatch step-none"></span>No data</li></ul>`
      : "";
    if (country) return `${seg}${legend}${countryCard(report, country)}`;
    const rows = Object.keys(report.countries)
      .map((code) => ({ code, c: underView(report, code, host.view(), optedIn()) }))
      .filter((r): r is { code: string; c: CountryReport } => r.c !== null && r.c.name.toLowerCase().includes(filter.toLowerCase()))
      .sort((a, b) => a.c.name.localeCompare(b.c.name));
    const shown = metric ?? METRICS[0];
    const gaps = Object.values(report.countries).filter((c) => c.gaps.some((g) => g.kind === "share_alike")).length;
    return `${seg}${legend}
      <p class="muted">Release ${escapeHtml(report.version)}, measured ${escapeHtml(report.computed)}. ${gaps} countries have more detail only in a share-alike (OpenStreetMap) pack, off unless you opt in.</p>
      <label class="field">Find a country <input type="search" id="country-filter" value="${escapeHtml(filter)}" autocomplete="off"></label>
      <table class="list" id="country-table"><thead><tr><th scope="col">Country</th><th scope="col">${escapeHtml(shown.title)}</th><th scope="col">Gaps</th></tr></thead>
        <tbody>${rows.map(({ code, c }) => `<tr><th scope="row"><button type="button" class="plain" data-country="${escapeHtml(code)}">${escapeHtml(c.name)}</button></th>
          <td>${escapeHtml(shown.of(c).text)}</td><td>${c.gaps.length}</td></tr>`).join("") || '<tr><td colspan="3" class="muted">No country by that name.</td></tr>'}</tbody></table>`;
  };

  const STATES: Record<string, [string, string]> = {
    open: ["●", "in use"], ready: ["○", "here"], fetching: ["↓", "loading"], queued: ["…", "waiting"], checking: ["…", "checking"],
    failed: ["⚠", "failed"], absent: ["·", "not fetched"], refused: ["⊘", "needs opt-in"],
  };
  const packs = (): string => {
    const { library } = host;
    const entries = Object.entries(library.catalog);
    const stateOf = (name: string) => {
      if (library.open.includes(name)) return "open";
      const s = library.status(name).state;
      return s;
    };
    const order = Object.keys(STATES);
    const row = ([name, p]: (typeof entries)[number]) => {
      const s = stateOf(name);
      const status = library.status(name);
      const progress = s === "fetching" && status.size ? ` ${Math.round(((status.done ?? 0) / status.size) * 100)}%` : "";
      const button = s === "absent" && library.state.mode === "cache" ? ` <button type="button" class="plain" data-load="${escapeHtml(name)}">Load</button>` : s === "failed" ? ` <button type="button" class="plain" data-load="${escapeHtml(name)}">Retry</button>` : "";
      const covers = p.covers?.includes("*") ? "worldwide" : p.covers?.length ? `${p.covers.length} countr${p.covers.length > 1 ? "ies" : "y"}: ${p.covers.map(host.countryName).join(", ")}` : "";
      return `<tr data-pack="${escapeHtml(name)}"><th scope="row" title="${escapeHtml(covers)}">${escapeHtml(packTitle(name, p, host.countryName))}<br><code>${escapeHtml(name)}</code></th>
        <td class="num">${bytes(p.size)}</td><td title="${escapeHtml(status.error ?? "")}"><span aria-hidden="true">${STATES[s]?.[0] ?? ""}</span> ${STATES[s]?.[1] ?? s}${progress}${button}</td></tr>`;
    };
    const sorted = entries.sort(([a], [b]) => order.indexOf(stateOf(a)) - order.indexOf(stateOf(b)) || (a < b ? -1 : 1));
    const table = (list: typeof entries) =>
      `<table class="list packs"><thead><tr><th scope="col">Pack</th><th scope="col" class="num">Size</th><th scope="col">State</th></tr></thead><tbody>${list.map(row).join("")}</tbody></table>`;
    const main = sorted.filter(([, p]) => p.kind !== "names");
    const names = sorted.filter(([, p]) => p.kind === "names");
    const here = entries.filter(([n]) => ["open", "ready"].includes(stateOf(n)));
    const refused = main.filter(([n]) => stateOf(n) === "refused").length;
    const toFetch = main.filter(([n]) => ["absent", "failed"].includes(stateOf(n)));
    const toRemove = entries.filter(([n]) => !BASE.includes(n) && ["open", "ready"].includes(stateOf(n)));
    const sum = (list: typeof entries) => bytes(list.reduce((s, [, p]) => s + (p.size ?? 0), 0));
    const plural = (n: number) => `${n} pack${n === 1 ? "" : "s"}`;
    const ask =
      confirming === "fetch" ? `Fetch ${plural(toFetch.length)}, ${sum(toFetch)}, into <code>${escapeHtml(library.state.cache ?? "the cache")}</code>?`
      : confirming === "remove" ? `Delete ${plural(toRemove.length)}, ${sum(toRemove)}, from the cache? What the map shows is fetched again.`
      : "";
    const bulkRow = library.state.mode !== "cache" ? "" : `<div class="bulk" role="group" aria-label="Every pack">
        <button type="button" id="packs-fetch-all" ${toFetch.length && !confirming ? "" : "disabled"} title="Fetch every pack of the release now, without opening them: then nothing waits for a download">Fetch all (${sum(toFetch)})</button>
        <button type="button" id="packs-remove-all" ${toRemove.length && !confirming && !removing ? "" : "disabled"} title="Delete the fetched packs from the cache, to measure a cold start; the base packs stay">${removing ? "Removing…" : `Remove fetched (${sum(toRemove)})`}</button>
        ${ask ? `<p class="confirm" role="alert">${ask} <button type="button" id="packs-confirm" class="primary">${confirming === "fetch" ? "Fetch" : "Delete"}</button> <button type="button" id="packs-cancel" class="plain">Cancel</button></p>` : ""}
      </div>`;
    return `${bulkRow}<div class="tiles"><div><b>${library.open.length}</b><span>in use</span></div>
        <div><b>${here.length} of ${entries.length}</b><span>on this machine</span></div>
        <div><b>${bytes(here.reduce((sum, [, p]) => sum + (p.size ?? 0), 0))}</b><span>of packs</span></div></div>
      <p class="muted">${library.state.mode === "cache" ? `Release ${escapeHtml(library.state.release ?? "unknown")}${library.state.offline ? ", offline" : ""}. In <code>${escapeHtml(library.state.cache ?? "")}</code>.` : "Packs on this machine, as they are."}
        ${refused ? "Packs marked “needs opt-in” are OpenStreetMap's, under the share-alike ODbL: set <code>data.share_alike</code> to use them." : ""}</p>
      ${table(main)}
      ${names.length ? `<details id="names-packs" ${allNames ? "open" : ""}><summary>${names.length} names packs, one per language</summary>${table(names)}</details>` : ""}`;
  };

  const sources = (): string => {
    const report = host.report();
    const known = { ...host.library.sources, ...host.ctx.sources };
    const ids = new Set([...Object.keys(report?.sources ?? {}), ...Object.keys(known)]);
    if (!ids.size) return '<p class="muted">No sources are listed.</p>';
    const rows = [...ids]
      .map((id) => ({ id, info: known[id], seen: report?.sources[id] }))
      .sort((a, b) => (b.seen?.retrieved ?? "").localeCompare(a.seen?.retrieved ?? "") || (a.info?.name ?? a.id).localeCompare(b.info?.name ?? b.id));
    const dates = rows.map((r) => r.seen?.retrieved).filter((d): d is string => !!d).sort();
    return `<p class="muted">${dates.length ? `Retrieved between ${escapeHtml(dates[0])} and ${escapeHtml(dates[dates.length - 1])}: the day each was downloaded for this release, not the day it was last edited.` : ""}</p>
      <table class="list" id="source-table"><thead><tr><th scope="col">Source</th><th scope="col">Retrieved</th><th scope="col">Used by</th></tr></thead><tbody>${rows
        .map(({ id, info, seen }) => `<tr><th scope="row">${info ? `<a href="${escapeHtml(info.url)}" target="_blank" rel="noopener" title="${escapeHtml(info.credit)}">${escapeHtml(info.name)}</a> <span class="lic">${escapeHtml(licenceLabel(info.licence))}</span>` : `<code>${escapeHtml(id)}</code>`}</th>
          <td class="num">${escapeHtml(seen?.retrieved ?? "unknown")}</td><td title="${escapeHtml((seen?.packs ?? []).join(", "))}">${seen ? `${seen.packs.length} pack${seen.packs.length === 1 ? "" : "s"}` : ""}</td></tr>`)
        .join("")}</tbody></table>`;
  };

  const HOW: Record<string, string> = {
    polygon: "inside its outline", nearest: "the nearest point", score: "the best of the points near it, by size and distance",
    overview: "inside its outline", grid: "a grid cell",
  };
  const trace = (): string => {
    const last = host.lastAnswer();
    if (!last) return '<p class="muted">Double-click the map to resolve a point, and each step of its answer is listed here.</p>';
    const r = last.result;
    const from = (r.sources ?? {}) as Record<string, string>;
    const matches = (r.matches ?? {}) as Record<string, { relation?: string; distance_km?: number }>;
    const code = (r.country as { codes?: Record<string, string> } | null)?.codes?.iso2;
    const { library } = host;
    const regional = code ? Object.entries(library.catalog).filter(([, p]) => p.kind !== "names" && p.covers?.includes(code)) : [];
    const pack = ([name, p]: (typeof regional)[number]) =>
      `<li>${escapeHtml(packTitle(name, p, host.countryName))}: ${library.open.includes(name) ? "open" : library.status(name).state === "refused" ? "share-alike, not opted in" : p.kind === "postal" ? "not open (switch Postcodes on)" : p.kind === "parks" ? "not open (from zoom 7)" : "not open"}</li>`;
    const name = (field: string) => {
      const v = r[field] as { name?: string; place?: { name?: string } } | string | null | undefined;
      return typeof v === "string" ? v : (v?.name ?? v?.place?.name ?? "");
    };
    const fields = Object.entries(from).filter(([f]) => !["worldview", "licence"].includes(f));
    const disputed = r.disputed as { name?: string; applied_view?: string } | null | undefined;
    return `<ol class="trace" id="trace">
      <li><h4>The point</h4><p>${last.lat.toFixed(5)}, ${last.lon.toFixed(5)}, under ${escapeHtml(viewName(host.ctx.register, host.view()))}.</p></li>
      <li><h4>Packs read</h4><p>${library.open.filter((n) => library.catalog[n]?.kind !== "names").map((n) => `<code>${escapeHtml(n)}</code>`).join(" ")}</p>
        ${regional.length ? `<p class="muted">For ${escapeHtml(host.countryName(code!))}:</p><ul>${regional.map(pack).join("")}</ul>` : ""}</li>
      <li><h4>Each field, by the layer that answered</h4><table class="list"><thead><tr><th scope="col">Field</th><th scope="col">Answer</th><th scope="col">How</th></tr></thead><tbody>${fields
        .map(([field, source]) => {
          const [layer, how = ""] = source.split(":");
          const m = matches[field];
          const km = m?.distance_km ? `, ${m.distance_km.toFixed(1)} km away` : "";
          return `<tr><th scope="row">${escapeHtml(field)}</th><td>${escapeHtml(name(field))}</td><td><code>${escapeHtml(layer)}</code><br><span class="muted">${escapeHtml((HOW[how] ?? how) + km)}</span></td></tr>`;
        })
        .join("")}</tbody></table></li>
      <li><h4>Worldview</h4><p>${disputed ? `${escapeHtml(disputed.name ?? "A disputed area")}, answered as ${escapeHtml(viewName(host.ctx.register, disputed.applied_view ?? "de_facto"))} sees it.` : "No disputed area here."}
        ${from.worldview ? `Decided by <code>${escapeHtml(from.worldview)}</code>.` : "No worldview rule changed the answer."}</p></li>
      <li><h4>The label</h4><p>${escapeHtml(String(r.label ?? "none"))}</p></li></ol>`;
  };

  const render = () => {
    const active = document.activeElement as HTMLElement | null;
    const keep = active && root.contains(active) ? active.id : "";
    const at = keep === "country-filter" ? (active as HTMLInputElement).selectionStart : null;
    root.innerHTML = `<div class="segments views" role="tablist" aria-label="Data views">${VIEWS.map(
      ([id, title]) => `<button type="button" role="tab" id="data-${id}" aria-selected="${id === open}" aria-controls="data-view" tabindex="${id === open ? 0 : -1}">${title}</button>`,
    ).join("")}</div><div id="data-view" role="tabpanel" aria-labelledby="data-${open}">${{ coverage, packs, sources, trace }[open]()}</div>`;
    if (keep) {
      const again = document.getElementById(keep) as HTMLInputElement | null;
      again?.focus();
      if (at !== null) again?.setSelectionRange(at, at);
    }
  };
  const show = (view: View) => {
    open = view;
    render();
  };

  root.addEventListener("click", (event) => {
    const el = (event.target as HTMLElement).closest<HTMLElement>("button");
    if (!el) return;
    if (el.id.startsWith("data-")) show(el.id.slice(5) as View);
    else if (el.dataset.metric !== undefined) {
      tab.showMap(el.dataset.metric || null);
      root.querySelector<HTMLElement>(`[data-metric="${el.dataset.metric}"]`)?.focus();
    } else if (el.dataset.country) {
      tab.showCountry(el.dataset.country);
      host.fly(el.dataset.country);
    } else if (el.id === "country-close") {
      country = null;
      render();
      host.changed();
    } else if (el.dataset.load) {
      if (host.library.status(el.dataset.load).state === "failed") host.library.retry([el.dataset.load]);
      else host.library.ask(el.dataset.load);
    } else if (el.id === "packs-fetch-all" || el.id === "packs-remove-all") {
      confirming = el.id === "packs-fetch-all" ? "fetch" : "remove";
      render();
      document.getElementById("packs-confirm")?.focus();
    } else if (el.id === "packs-cancel") {
      confirming = null;
      render();
    } else if (el.id === "packs-confirm") {
      bulk(confirming);
    }
  });
  root.addEventListener("input", (event) => {
    const input = event.target as HTMLInputElement;
    if (input.id !== "country-filter") return;
    filter = input.value;
    render();
  });
  root.addEventListener("toggle", (event) => {
    const el = event.target as HTMLDetailsElement;
    if (el.id === "names-packs") allNames = el.open;
  }, true);
  root.addEventListener("keydown", (event) => {
    const el = event.target as HTMLElement;
    const step = event.key === "ArrowRight" ? 1 : event.key === "ArrowLeft" ? -1 : 0;
    const group = el.closest<HTMLElement>('[role="tablist"], [role="radiogroup"]');
    if (!step || !group) return;
    const all = [...group.querySelectorAll<HTMLButtonElement>("button")];
    const next = all[(all.indexOf(el as HTMLButtonElement) + step + all.length) % all.length];
    event.preventDefault();
    const id = next.id;
    next.click();
    if (id) document.getElementById(id)?.focus();
  });

  /** Fetches every pack not here, or deletes every fetched one but the base packs. */
  const bulk = (what: typeof confirming) => {
    confirming = null;
    const { library } = host;
    const state = (n: string) => (library.open.includes(n) ? "open" : library.status(n).state);
    const names = Object.entries(library.catalog);
    if (what === "fetch") {
      library.fetchAll(names.filter(([n, p]) => p.kind !== "names" && ["absent", "failed"].includes(state(n))).map(([n]) => n));
    } else if (what === "remove") {
      removing = true;
      const gone = names.filter(([n]) => !BASE.includes(n) && ["open", "ready"].includes(state(n))).map(([n]) => n);
      void library.forget(gone).then(host.forgot, (error) => console.warn("placewise: could not remove packs", error)).finally(() => {
        removing = false;
        tab.render();
      });
    }
    render();
  };

  const tab: DataTab = {
    render() {
      if (metric) paint();
      if (root.offsetParent !== null) render();
    },
    showCountry(code) {
      country = code;
      show("coverage");
      host.changed();
    },
    showMap(id) {
      metric = METRICS.find((m) => m.id === id) ?? null;
      paint();
      show("coverage");
      host.changed();
    },
    reset() {
      metric = null;
      country = null;
      filter = "";
      paint();
      if (root.offsetParent !== null) render();
      host.changed();
    },
    get country() {
      return country;
    },
    get metric() {
      return metric?.id ?? null;
    },
  };
  return tab;
}
