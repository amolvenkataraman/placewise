// The release's coverage report (`coverage-<version>.json`, docs/pack-format.md), as the server gives
// it at /coverage/report.json: how deep each country goes, the share of its people each field
// answers, its names, and what is known to be missing. And what a map of it shows.

export interface Gap {
  kind: string;
  text: string;
  /** the share-alike packs that hold more */
  packs?: string[];
}

export interface CountryReport {
  name: string;
  population: number | null;
  land_km2: number | null;
  level: number;
  why: string;
  extras: number[];
  depth: number;
  shares: Record<string, number>;
  languages: string[];
  /** per kind of place: how many, the share named in a local language, the share named in English */
  names?: Record<string, [number, number | null, number | null]>;
  gaps: Gap[];
  /** the levels only a share-alike pack answers: `depth` and `shares` count them */
  opt_in?: string[];
}

export interface Report {
  kind: string;
  schema: number;
  version: string;
  computed: string;
  names_version: string | null;
  levels: { level: number; label: string; meaning: string }[];
  extras: string[];
  countries: Record<string, CountryReport>;
  views: Record<string, Record<string, Pick<CountryReport, "population" | "depth" | "shares"> | null>>;
  languages: Record<string, number>;
  sources: Record<string, SourceDates>;
}

/** A source's dates in the report (packbuild.freshness). Reports made before review dates have only
 * `retrieved` and `packs`. */
export interface SourceDates {
  /** the day its newest input was downloaded, not the day its publisher made it; null for placewise's
   * own data, which nobody downloads */
  retrieved: string | null;
  /** placewise's own data: the day of its last change in placewise-data */
  edited?: string | null;
  /** the day a maintainer last checked the upstream and found nothing newer */
  reviewed?: string;
  /** how often the upstream publishes, as its research record says: daily, annual, irregular, unknown … */
  updates?: string;
  /** the day it is due for a look for newer data; null with no date to count from */
  review_by?: string | null;
  packs: string[];
}

/** The day a source's data is of and what that day is (downloaded or edited), and whether it is past
 * its review day on `today` (YYYY-MM-DD). */
export function sourceDay(s: SourceDates | undefined, today: string): { day: string | null; kind: "retrieved" | "edited" | null; overdue: boolean } {
  const kind = s?.retrieved ? "retrieved" : s?.edited ? "edited" : null;
  const day = kind ? (s![kind] ?? null) : null;
  return { day, kind, overdue: !!s?.review_by && s.review_by < today };
}

export async function loadReport(): Promise<Report | null> {
  const response = await fetch("/coverage/report.json").catch(() => null);
  if (!response?.ok) return null;
  const report = (await response.json()) as Report;
  return report.kind === "placewise-coverage" && report.schema === 1 ? report : null;
}

export interface Metric {
  id: string;
  title: string;
  lead: string;
  /** the steps' names, few to many: as many as the ramp has */
  steps: [string, string, string, string];
  /** which step a country is in (null: no data), and its value as text */
  of(c: Pick<CountryReport, "depth" | "shares"> & Partial<CountryReport>): { step: number | null; text: string };
}

const percent = (v: number) => `${v > 0 && v < 0.005 ? "<1" : Math.round(v * 100)}%`;
const QUARTERS: [string, string, string, string] = ["Under 25%", "25–50%", "50–75%", "75% or more"];

function share(v: number | null | undefined): { step: number | null; text: string } {
  if (v === null || v === undefined) return { step: null, text: "no data" };
  return { step: Math.min(3, Math.floor(v * 4 + 1e-9)), text: percent(v) };
}

export const DEPTHS: [string, string, string, string] = [
  "Country only", "States, provinces", "Counties, districts", "Municipalities and wards",
];

export const METRICS: Metric[] = [
  {
    id: "depth",
    title: "Admin depth",
    lead: "The deepest official level answered for 90% of a country's people.",
    steps: DEPTHS,
    of: (c) => ({ step: c.depth, text: DEPTHS[c.depth] }),
  },
  {
    id: "postal",
    title: "Postcodes",
    lead: "The share of people whose postcode is answered.",
    steps: QUARTERS,
    of: (c) => share(c.shares.postal ?? 0),
  },
  {
    id: "local",
    title: "Local names",
    lead: "The share of cities named in a language spoken there.",
    steps: QUARTERS,
    of: (c) => share(c.names?.city?.[1]),
  },
  {
    id: "english",
    title: "English names",
    lead: "The share of cities with an English name.",
    steps: QUARTERS,
    of: (c) => share(c.names?.city?.[2]),
  },
];

/** A country as `view` draws it and the packs here answer it: the report's own numbers for it where the
 * view changes them, without the levels only a share-alike pack answers unless those are opted in to;
 * null where the view has no such country. */
export function underView(report: Report, code: string, view: string, optedIn = false): CountryReport | null {
  const known = report.countries[code];
  const seen = report.views[view]?.[code];
  if (seen === null || !known) return null;
  const c = seen ? { ...known, ...seen } : known;
  if (optedIn || !c.opt_in?.length) return c;
  const shares = Object.fromEntries(Object.entries(c.shares).filter(([level]) => !c.opt_in!.includes(level)));
  return { ...c, shares, depth: Math.min(c.depth, c.opt_in.includes("admin2") ? 1 : 2) };
}

/** Each country's step of a metric under a view, for the map. */
export function steps(report: Report, metric: Metric, view: string, optedIn = false): Map<string, number> {
  const out = new Map<string, number>();
  for (const code of Object.keys(report.countries)) {
    const c = underView(report, code, view, optedIn);
    const step = c && metric.of(c).step;
    if (step !== null) out.set(code, step);
  }
  return out;
}

export { percent };
