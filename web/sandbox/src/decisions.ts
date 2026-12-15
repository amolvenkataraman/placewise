// Decision review: placewise-data's decision register (`placewise sandbox --decisions DIR`), read
// from /decisions/. The panel lists every entry; `#decision=<id>` flies to the entry's focus,
// renders it, and looks the focus point up under each of its views, side by side. Read-only:
// approving an entry is a git edit of its `status` in placewise-data.

import type { Engine, Result } from "@placewise/core";

import { escapeHtml, renderMarkdown } from "./markdown";
import { DE_FACTO } from "./route";

export interface Decision {
  id: string;
  title: string;
  status: string;
  file: string;
  sandbox: string;
  focus: { lat: number; lon: number; zoom: number };
  views: string[];
  label: string;
  view_labels: Record<string, string>;
}

export interface Register {
  decisions: Decision[];
  /** Ids under INDEX.md's "Needs a closer look". */
  closer: Set<string>;
}

const BASE = "/decisions/";
const DATA_REPO = "https://github.com/amolvenkataraman/placewise-data/blob/main/decisions/";

/** The register the server serves, or null when it serves none. */
export async function loadRegister(): Promise<Register | null> {
  const index = await fetch(`${BASE}index.json`).catch(() => null);
  if (!index?.ok) return null;
  const body = (await index.json()) as { schema_version: number; decisions: Decision[] };
  if (body.schema_version !== 1) throw new Error(`decisions/index.json: schema ${body.schema_version}, not 1`);
  const notes = await fetch(`${BASE}INDEX.md`).catch(() => null);
  return { decisions: body.decisions, closer: closerLook(notes?.ok ? await notes.text() : "") };
}

/** The ids linked from the "Needs a closer look" section of INDEX.md. */
export function closerLook(index: string): Set<string> {
  const section = /^##\s+Needs a closer look\s*$([\s\S]*?)(?=^##\s|(?![\s\S]))/m.exec(index);
  return new Set(section ? [...section[1].matchAll(/^\|\s*\[(\d{4})\]/gm)].map((m) => m[1]) : []);
}

/** Where a link inside an entry goes: other entries open in the Sandbox, the rest on GitHub. */
export function entryLink(wv: string) {
  return (href: string): string | null => {
    if (/^[a-z][a-z0-9+.-]*:/i.test(href) || href.startsWith("#")) return href;
    const entry = /^(?:\.\/)?(\d{4})-[\w-]+\.md(?:#.*)?$/.exec(href);
    if (entry) return `#decision=${entry[1]}${wv === DE_FACTO ? "" : `&wv=${wv}`}`;
    try {
      return new URL(href, DATA_REPO).href;
    } catch {
      return null;
    }
  };
}

function badge(decision: Decision, register: Register): string {
  const closer = register.closer.has(decision.id)
    ? ' <span class="badge closer" title="Listed under &quot;Needs a closer look&quot; in INDEX.md">Needs a closer look</span>'
    : "";
  return `<span class="badge status-${escapeHtml(decision.status)}">${escapeHtml(decision.status)}</span>${closer}`;
}

/** The Decisions list: id, title, status and default label of every entry. */
export function renderList(list: HTMLElement, register: Register, current: string | undefined, wv: string) {
  const suffix = wv === DE_FACTO ? "" : `&wv=${wv}`;
  list.innerHTML = register.decisions
    .map(
      (d) => `<li class="${register.closer.has(d.id) ? "closer" : ""}${d.id === current ? " current" : ""}"
        data-id="${escapeHtml(d.id)}">
        <a href="#decision=${encodeURIComponent(d.id)}${suffix}"><span class="id">${escapeHtml(d.id)}</span>
        ${escapeHtml(d.title)}</a> ${badge(d, register)}
        <div class="label">${escapeHtml(d.label)}</div></li>`,
    )
    .join("");
}

/** A row's cells from a lookup: the label, country, admin-1 and disputed-area answers. */
function answerCells(result: Result): string {
  const name = (field: string) => {
    const place = result[field] as { name?: string; id?: string } | undefined;
    return place?.name ? `${escapeHtml(place.name)}` : '<span class="none">none</span>';
  };
  const disputed = result.disputed as { name?: string; applied_view?: string } | undefined;
  const flag = disputed
    ? `${escapeHtml(disputed.name ?? "yes")} <span class="muted">(${escapeHtml(disputed.applied_view ?? "")})</span>`
    : '<span class="none">no</span>';
  return `<td>${escapeHtml(String(result.label ?? ""))}</td><td>${name("country")}</td><td>${name("admin1")}</td><td>${flag}</td>`;
}

/** Opens `decision` in `root`: header, per-view table (filled as the lookups answer) and the entry. */
export async function renderEntry(
  root: HTMLElement,
  decision: Decision,
  register: Register,
  engine: Engine,
  wv: string,
  isCurrent: () => boolean,
) {
  const { lat, lon } = decision.focus;
  root.querySelector("#entry-title")!.innerHTML =
    `<span class="id">${escapeHtml(decision.id)}</span> ${escapeHtml(decision.title)}`;
  root.querySelector("#entry-meta")!.innerHTML =
    `${badge(decision, register)} <span class="muted">focus ${lat}, ${lon}, zoom ${decision.focus.zoom}</span>`;
  const tbody = root.querySelector<HTMLTableSectionElement>("#views-table tbody")!;
  tbody.innerHTML = decision.views
    .map((view) => {
      const expected = view === DE_FACTO ? decision.label : (decision.view_labels[view] ?? "");
      const chosen = view === wv ? " current" : "";
      return `<tr data-view="${escapeHtml(view)}" class="${chosen.trim()}">
        <th><button type="button" class="view${chosen}" data-wv="${escapeHtml(view)}" title="Show the map under ${escapeHtml(view)}">${escapeHtml(view)}</button></th>
        <td class="expected">${escapeHtml(expected)}</td><td colspan="4" class="pending">looking up…</td></tr>`;
    })
    .join("");
  const body = root.querySelector<HTMLElement>("#entry-body")!;
  const front = root.querySelector<HTMLElement>("#entry-front")!;
  body.textContent = "Loading the entry…";
  const name = decision.file.split("/").pop()!;
  const entry = fetch(BASE + encodeURIComponent(name)).then(async (r) => {
    if (!r.ok) throw new Error(`${name}: ${r.status}`);
    return r.text();
  });
  const lookups = decision.views.map(async (view) => {
    let cellsHtml: string;
    try {
      cellsHtml = answerCells(await engine.lookup(lat, lon, { worldview: [view] }));
    } catch (error) {
      cellsHtml = `<td colspan="4" class="error">${escapeHtml(String(error))}</td>`;
    }
    if (!isCurrent()) return;
    const row = tbody.querySelector(`tr[data-view="${CSS.escape(view)}"]`)!;
    row.querySelector("td.pending")?.remove();
    row.insertAdjacentHTML("beforeend", cellsHtml);
  });
  try {
    const rendered = renderMarkdown(await entry, entryLink(wv));
    if (!isCurrent()) return;
    body.innerHTML = rendered.html;
    front.textContent = rendered.frontMatter;
  } catch (error) {
    if (isCurrent()) body.textContent = String(error);
  }
  await Promise.all(lookups);
}
