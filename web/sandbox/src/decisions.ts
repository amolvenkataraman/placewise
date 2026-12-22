// Decision review: placewise-data's decision register (`placewise sandbox --decisions DIR`), read
// from /decisions/index.json, which placewise-data generates from its Pkl records. The panel lists
// every record with its computed status; `#decision=<id>` flies to the record's focus, renders it,
// lists what it depends on (marking what changed since approval), and looks the focus point up
// under each of its views, side by side. View codes and place ids show their full names on hover,
// from the register's own data (`view_codes`, each record's `places`). Read-only: approving a
// record is a git edit in placewise-data (`scripts/decisions.py approve`). Decisions.tsx draws it.

import type { Result } from "placewise";

import type { PageEngine as Engine } from "@placewise/map";

import { store } from "./lib/store";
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

export const STATUS_TITLES: Record<Status, string> = {
  proposed: "Proposed: awaiting the maintainer's approval",
  approved: "Approved, and every input it depends on is as approved",
  expired: "Was approved, but an input it depends on changed since: needs a new audit and approval",
  rejected: "Rejected",
  superseded: "Superseded by a later decision",
};

export const shortHash = (hash: string | null): string => (hash ? hash.slice(0, 12) : "none");

/** A place an answer names: its name and id. */
export interface Named {
  name?: string;
  id?: string;
}

/** A view's row of the entry's table, from its lookup: the label, country, admin-1 and disputed area;
 * or the lookup's error. */
export type Cells =
  | { label: string; country: Named | null; admin1: Named | null; disputed: { name?: string; applied_view?: string } | null }
  | { error: string };

export function answerCells(result: Result): Cells {
  return {
    label: String(result.label ?? ""),
    country: (result.country as Named | null | undefined) ?? null,
    admin1: (result.admin1 as Named | null | undefined) ?? null,
    disputed: (result.disputed as { name?: string; applied_view?: string } | null | undefined) ?? null,
  };
}

/** The register (`loaded` once it was asked for, `register` null when none is served), the entry open
 * (null: the list shows) and each of its views' answers as they come. */
export const decisionsState = store<{
  loaded: boolean;
  register: Register | null;
  entry: Decision | null;
  rows: Record<string, Cells>;
}>({ loaded: false, register: null, entry: null, rows: {} });

/** What the entry's buttons do: set by sandbox.ts. */
export const decisionsActions = {
  go: (_id: string) => {},
  toList: () => {},
};

/** Opens `decision`, and looks its focus up under each of its views; the rows fill as the lookups
 * answer. `isCurrent` stops writing once another entry opened. */
export async function openEntry(decision: Decision, engine: Engine, isCurrent: () => boolean) {
  const { lat, lon } = decision.focus;
  decisionsState.set({ entry: decision, rows: {} });
  await Promise.all(
    decision.views.map(async (view) => {
      let cells: Cells;
      try {
        cells = answerCells(await engine.lookup(lat, lon, { worldview: [view] }));
      } catch (error) {
        cells = { error: String(error) };
      }
      if (!isCurrent()) return;
      decisionsState.set({ rows: { ...decisionsState.get().rows, [view]: cells } });
    }),
  );
}
