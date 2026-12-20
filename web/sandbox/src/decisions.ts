// Decision review: placewise-data's decision register (`placewise sandbox --decisions DIR`), read
// from /decisions/index.json, which placewise-data generates from its Pkl records. The panel lists
// every record with its computed status; `#decision=<id>` flies to the record's focus, renders it,
// lists what it depends on (marking what changed since approval), and looks the focus point up
// under each of its views, side by side. View codes and place ids show their full names on hover,
// from the register's own data (`view_codes`, each record's `places`). Read-only: approving a
// record is a git edit in placewise-data (`scripts/decisions.py approve`).

import type { Result } from "placewise";

import type { PageEngine as Engine } from "@placewise/map";

import { escapeHtml, renderMarkdown } from "./markdown";
import { DE_FACTO } from "./route";

export type Status = "proposed" | "approved" | "expired" | "rejected" | "superseded";

export interface Dependency {
  kind: "input" | "dataset" | "decision";
  key: string;
  /** `<source>/<file>` of a lockfile entry, a dataset path, or a decision id. */
  ref: string;
  pinned: string | null;
  current: string | null;
  approved: string | null;
  /** The current hash differs from the pin. */
  changed: boolean;
  /** The record is approved and this dependency is not what was approved. */
  changed_since_approval: boolean;
  /** A decision dependency's computed status. */
  status?: Status;
}

export interface Place {
  id: string;
  kind: string;
  name: string;
}

export interface Decision {
  id: string;
  title: string;
  /** Computed: an approved record whose dependencies changed is `expired`. */
  status: Status;
  recorded_status: Status;
  file: string;
  sandbox: string;
  focus: { lat: number; lon: number; zoom: number };
  views: string[];
  label: string;
  view_labels: Record<string, string>;
  places: Place[];
  closer_look: { order: number; title: string; why: string } | null;
  approval: { by: string; date: string; fingerprint: string } | null;
  expiry: { expired: boolean; reasons: string[] };
  depends_on: string[];
  dependencies: Dependency[];
  markdown: string;
}

export interface Register {
  decisions: Decision[];
  /** Ids under INDEX.md's "Needs a closer look". */
  closer: Set<string>;
  /** Every identifier with a full name: view codes, and every record's place ids. */
  names: Map<string, string>;
}

const BASE = "/decisions/";
const DATA_REPO = "https://github.com/amolvenkataraman/placewise-data/blob/main/decisions/";
const SCHEMA = 2;

/** The register the server serves, or null when it serves none. */
export async function loadRegister(): Promise<Register | null> {
  const index = await fetch(`${BASE}index.json`).catch(() => null);
  if (!index?.ok) return null;
  const body = (await index.json()) as {
    schema_version: number;
    view_codes: Record<string, { name: string }>;
    decisions: Decision[];
  };
  if (body.schema_version !== SCHEMA) {
    throw new Error(`decisions/index.json: schema ${body.schema_version}, not ${SCHEMA} (update placewise-data)`);
  }
  const names = new Map<string, string>();
  for (const [code, view] of Object.entries(body.view_codes)) names.set(code, view.name);
  for (const d of body.decisions) for (const p of d.places) if (!names.has(p.id)) names.set(p.id, p.name);
  return {
    decisions: body.decisions,
    closer: new Set(body.decisions.filter((d) => d.closer_look).map((d) => d.id)),
    names,
  };
}

/** The full name of a view code or place id (`RU` → "Russia", `iso:UA-43` → "Crimea"), if known. */
export function fullName(register: Register, id: string): string | undefined {
  return register.names.get(id) ?? register.names.get(`iso:${id}`);
}

/** Gives every identifier inside `root` with a known full name (code spans, view buttons) a title. */
export function titleIdentifiers(root: HTMLElement, register: Register) {
  for (const code of root.querySelectorAll<HTMLElement>("code, [data-id-name]")) {
    const id = code.dataset.idName ?? code.textContent ?? "";
    const name = fullName(register, id.trim());
    if (name && !code.title) {
      code.title = name;
      code.classList.add("named");
    }
  }
}

/** Where a link inside an entry goes: other entries open in the Sandbox, the rest on GitHub. */
export function entryLink(wv: string) {
  return (href: string): string | null => {
    if (/^[a-z][a-z0-9+.-]*:/i.test(href) || href.startsWith("#")) return href;
    const entry = /^(?:\.\/)?(\d{4})-[\w-]+\.(?:pkl|md)(?:#.*)?$/.exec(href);
    if (entry) return `#decision=${entry[1]}${wv === DE_FACTO ? "" : `&wv=${wv}`}`;
    try {
      return new URL(href, DATA_REPO).href;
    } catch {
      return null;
    }
  };
}

const STATUS_TITLES: Record<Status, string> = {
  proposed: "Proposed: awaiting the maintainer's approval",
  approved: "Approved, and every input it depends on is as approved",
  expired: "Was approved, but an input it depends on changed since: needs a new audit and approval",
  rejected: "Rejected",
  superseded: "Superseded by a later decision",
};

function statusBadge(status: Status, extra = ""): string {
  const title = STATUS_TITLES[status] + extra;
  return `<span class="badge status-${escapeHtml(status)}" title="${escapeHtml(title)}">${escapeHtml(status)}</span>`;
}

function badge(decision: Decision, register: Register): string {
  const reasons = decision.expiry.reasons.length ? `:\n${decision.expiry.reasons.join("\n")}` : "";
  const closer = register.closer.has(decision.id)
    ? ` <span class="badge closer" title="${escapeHtml(decision.closer_look?.why ?? "Listed under “Needs a closer look” in INDEX.md")}">Needs a closer look</span>`
    : "";
  return statusBadge(decision.status, reasons) + closer;
}

/** The Decisions list: id, title, computed status and default label of every entry. */
export function renderList(list: HTMLElement, register: Register, current: string | undefined, wv: string) {
  const suffix = wv === DE_FACTO ? "" : `&wv=${wv}`;
  list.innerHTML = register.decisions
    .map(
      (d) => `<li class="${register.closer.has(d.id) ? "closer" : ""}${d.id === current ? " current" : ""} status-${escapeHtml(d.status)}"
        data-id="${escapeHtml(d.id)}">
        <a href="#decision=${encodeURIComponent(d.id)}${suffix}"><span class="id">${escapeHtml(d.id)}</span>
        ${escapeHtml(d.title)}</a> ${badge(d, register)}
        <div class="label">${escapeHtml(d.label)}</div></li>`,
    )
    .join("");
}

function shortHash(hash: string | null): string {
  return hash ? hash.slice(0, 12) : "none";
}

/** One line per dependency: what it is, its hash, and whether it changed since approval. */
export function renderDependencies(decision: Decision, register: Register, wv: string): string {
  const suffix = wv === DE_FACTO ? "" : `&wv=${wv}`;
  return decision.dependencies
    .map((d) => {
      let what: string;
      let state: string;
      if (d.kind === "decision") {
        const target = register.decisions.find((x) => x.id === d.ref);
        what = `<a href="#decision=${encodeURIComponent(d.ref)}${suffix}"><span class="id">${escapeHtml(d.ref)}</span>${escapeHtml(target?.title ?? "")}</a>`;
        state = d.status ? statusBadge(d.status) : "";
      } else {
        const label = d.kind === "input" ? "sources.lock.json" : "dataset";
        what = `<span class="muted">${label}</span> <code>${escapeHtml(d.ref)}</code>`;
        state = `<code class="hash" title="${escapeHtml(`pinned ${d.pinned ?? "none"}\ncurrent ${d.current ?? "missing"}${d.approved ? `\napproved ${d.approved}` : ""}`)}">${shortHash(d.pinned)}</code>`;
      }
      let marker = "";
      if (d.changed_since_approval) {
        marker = ` <span class="badge changed" title="${escapeHtml(`Approved ${shortHash(d.approved)}, now ${shortHash(d.current)}${d.kind === "decision" ? ` (${d.status})` : ""}`)}">changed since approval</span>`;
      } else if (d.changed) {
        marker = ` <span class="badge changed" title="${escapeHtml(`Pinned ${shortHash(d.pinned)}, now ${shortHash(d.current)}`)}">changed since pinned</span>`;
      }
      return `<li class="dep dep-${d.kind}${d.changed_since_approval || d.changed ? " is-changed" : ""}" data-key="${escapeHtml(d.key)}">${what} ${state}${marker}</li>`;
    })
    .join("");
}

/** A row's cells from a lookup: the label, country, admin-1 and disputed-area answers. */
function answerCells(result: Result): string {
  const name = (field: string) => {
    const place = result[field] as { name?: string; id?: string } | undefined;
    if (!place?.name) return '<span class="none">none</span>';
    const title = place.id ? ` title="${escapeHtml(place.id)}"` : "";
    return `<span${title}>${escapeHtml(place.name)}</span>`;
  };
  const disputed = result.disputed as { name?: string; applied_view?: string } | undefined;
  const flag = disputed
    ? `${escapeHtml(disputed.name ?? "yes")} <span class="muted">(${escapeHtml(disputed.applied_view ?? "")})</span>`
    : '<span class="none">no</span>';
  return `<td>${escapeHtml(String(result.label ?? ""))}</td><td>${name("country")}</td><td>${name("admin1")}</td><td>${flag}</td>`;
}

/** Opens `decision` in `root`: header, dependencies, per-view table (filled as the lookups answer)
 *  and the entry. */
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
  const approval = decision.approval
    ? `Approved by ${escapeHtml(decision.approval.by)} on ${escapeHtml(decision.approval.date)}` +
      (decision.status === "expired" ? `; <strong>expired</strong>: ${escapeHtml(decision.expiry.reasons.join("; "))}` : "")
    : `Not approved (${escapeHtml(decision.recorded_status)}). Hashes are the pins the record was written against.`;
  root.querySelector("#entry-approval")!.innerHTML = approval;
  const deps = root.querySelector<HTMLElement>("#entry-deps")!;
  deps.innerHTML = renderDependencies(decision, register, wv);
  const tbody = root.querySelector<HTMLTableSectionElement>("#views-table tbody")!;
  tbody.innerHTML = decision.views
    .map((view) => {
      const expected = view === DE_FACTO ? decision.label : (decision.view_labels[view] ?? "");
      const chosen = view === wv ? " current" : "";
      const name = fullName(register, view) ?? view;
      return `<tr data-view="${escapeHtml(view)}" class="${chosen.trim()}">
        <th><button type="button" class="view${chosen}" data-wv="${escapeHtml(view)}" title="${escapeHtml(`${view}: ${name}. Show the map under this view`)}">${escapeHtml(view)}</button></th>
        <td class="expected">${escapeHtml(expected)}</td><td colspan="4" class="pending">looking up…</td></tr>`;
    })
    .join("");
  const body = root.querySelector<HTMLElement>("#entry-body")!;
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
    body.innerHTML = renderMarkdown(decision.markdown, entryLink(wv)).html;
    titleIdentifiers(root, register);
  } catch (error) {
    body.textContent = String(error);
  }
  await Promise.all(lookups);
}
