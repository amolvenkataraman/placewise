// Which packs the map needs: the choice, apart from fetching and reading them (library.ts). It
// reads the Sandbox's catalog (`GET /sandbox/catalog`), never a pack.
//
// Packs the map is likely to want next (the countries in view, two zooms early) are fetched ahead,
// so they are on disk when it does; see `ahead`.
//
// The base packs (the world, its water) stay. Regional ones (a country's or a region's detail, its
// parks, its postcodes) come and go with the map, at most REGIONAL_LIMIT of them, so the engine's
// memory is bounded. Names packs follow the language.

export interface CatalogEntry {
  kind: string;
  /** the countries it covers (alpha-2, `*` for all), or null when the index doesn't say */
  covers: string[] | null;
  requires: string[];
  size: number | null;
  layers: string[];
  sources: string[];
  /** a names pack's languages */
  languages: string[];
  share_alike: boolean;
}
export type Catalog = Record<string, CatalogEntry>;

/** Regional packs the map may want at once, and how many are open before one it has left is closed. */
export const REGIONAL_LIMIT = 12;
export const KEPT_LIMIT = 6;
/** The zoom the countries in view load their packs from, and their parks. */
export const COUNTRY_ZOOM = 5;
export const PARKS_ZOOM = 7;

export interface Wish {
  zoom: number;
  /** the countries in view, the middle one first */
  countries: string[];
  /** countries whose packs are wanted at any zoom: an open answer's */
  always: string[];
  /** the layer groups switched on that need packs of their own */
  parks: boolean;
  postal: boolean;
  towns: boolean;
  notable: boolean;
  language: string;
}

const worldwide = (p: CatalogEntry) => (p.covers ?? []).includes("*");

/** Whether a pack comes and goes with the map. */
export function isRegional(p: CatalogEntry | undefined): boolean {
  return !!p && ["country", "parks", "postal"].includes(p.kind) && !!p.covers?.length && !worldwide(p);
}

/** A pack whose reach the index doesn't give (one somebody made) is read from the start. */
export function isAlways(name: string, p: CatalogEntry): boolean {
  return ["world", "world-admin", "world-water"].includes(name) || (p.covers === null && p.kind !== "names");
}

const tagKey = (tag: string) => tag.toLowerCase();

/** The names packs that hold `language` for the packs `open` (`zh-Hans` is also in a pack of `zh`);
 * for a list (`zh-Hant-HK,fr`), those of each language in its order. */
export function namesPacks(catalog: Catalog, language: string, open: string[]): string[] {
  if (language.includes(",")) {
    const out: string[] = [];
    for (const tag of language.split(",")) for (const name of namesPacks(catalog, tag.trim(), open)) if (!out.includes(name)) out.push(name);
    return out;
  }
  if (language === "local") return [];
  const want = tagKey(language);
  const base = want.split("-")[0];
  const named = Object.entries(catalog)
    .filter(([, p]) => p.kind === "names" && p.requires.every((r) => open.includes(r)))
    .sort(([a], [b]) => (a < b ? -1 : 1));
  const holds = (p: CatalogEntry, tag: string) => p.languages.some((t) => tagKey(t) === tag);
  // a pack of exactly this language, else of its language, for each pack named
  const of = (p: CatalogEntry) => p.requires.join();
  const exact = named.filter(([, p]) => holds(p, want));
  const near = named.filter(([, p]) => holds(p, base) && !exact.some(([, q]) => of(q) === of(p)));
  return [...exact, ...near].map(([name]) => name);
}

/** The packs `wish` needs, the most wanted first, each after the packs it requires. Share-alike
 * ones are included: only a Sandbox that opted in to them serves any. */
export function wanted(catalog: Catalog, wish: Wish, served: (name: string) => boolean): string[] {
  const out: string[] = [];
  const add = (name: string, depth = 0) => {
    const p = catalog[name];
    if (!p || out.includes(name) || depth > 4 || !served(name)) return;
    for (const r of p.requires) add(r, depth + 1);
    out.push(name);
  };
  const regional: string[] = [];
  const entries = Object.entries(catalog).sort(([a], [b]) => (a < b ? -1 : 1));
  const of = (kinds: string[], countries: string[]) => {
    for (const country of countries) {
      for (const [name, p] of entries) {
        if (isRegional(p) && kinds.includes(p.kind) && p.covers!.includes(country)) regional.push(name);
      }
    }
  };
  of(["country"], wish.always);
  if (wish.zoom >= COUNTRY_ZOOM) {
    of(["country"], wish.countries);
    if (wish.postal) of(["postal"], wish.countries);
  }
  if (wish.parks && wish.zoom >= PARKS_ZOOM) of(["parks"], wish.countries);
  for (const name of regional) {
    if (out.filter((n) => isRegional(catalog[n])).length >= REGIONAL_LIMIT) break;
    add(name);
  }
  for (const [name, p] of entries) {
    if (isAlways(name, p)) add(name);
    if (!worldwide(p)) continue;
    if (p.kind === "parks" && wish.parks && wish.zoom >= PARKS_ZOOM) add(name);
    if (p.kind === "towns" && wish.towns) add(name);
    if (p.kind === "notable" && wish.notable) add(name);
  }
  for (const name of namesPacks(catalog, wish.language, out)) add(name);
  return out;
}

/** Packs fetched ahead (fetched, not opened) at most at once, and how many zooms early. */
export const AHEAD_LIMIT = 4;
export const AHEAD_ZOOMS = 2;

/** The regional packs to fetch before the map wants them: those it would want AHEAD_ZOOMS deeper
 * into the same view, the middle country's first, at most AHEAD_LIMIT. Fetching one only puts it in
 * the Sandbox's cache; it is opened when it is wanted. */
export function ahead(catalog: Catalog, wish: Wish, served: (name: string) => boolean): string[] {
  const now = wanted(catalog, wish, served);
  return wanted(catalog, { ...wish, zoom: wish.zoom + AHEAD_ZOOMS }, served)
    .filter((name) => !now.includes(name) && isRegional(catalog[name]))
    .slice(0, AHEAD_LIMIT);
}

/** The packs to have open: those wanted and ready, and the regional ones open already while there
 * is room (`open`: the last used first), in the order the engine reads them. */
export function attached(catalog: Catalog, want: string[], ready: (name: string) => boolean, open: string[]): string[] {
  const usable = (name: string) => ready(name) && (catalog[name]?.requires ?? []).every(ready);
  const keep = want.filter(usable);
  let room = KEPT_LIMIT - keep.filter((n) => isRegional(catalog[n])).length;
  for (const name of open) {
    const p = catalog[name];
    if (!p || keep.includes(name) || !usable(name)) continue;
    if (!isRegional(p)) {
      if (p.kind !== "names") keep.push(name);
    } else if (room > 0 && p.requires.every((r) => keep.includes(r) || !isRegional(catalog[r]))) {
      keep.push(name);
      room--;
    }
  }
  const rank = (name: string) => {
    if (name === "world") return 0;
    if (name === "world-admin") return 1;
    if (catalog[name]?.kind === "names") return 4;
    return isRegional(catalog[name]) ? 3 : 2;
  };
  return [...keep].sort((a, b) => rank(a) - rank(b) || (a < b ? -1 : 1));
}

/** A pack's name for people: "Western Europe", "Japan postcodes", "Names in French". */
export function packTitle(name: string, p: CatalogEntry | undefined, country: (code: string) => string): string {
  const fixed: Record<string, string> = {
    world: "The world", "world-admin": "World borders", "world-water": "World water", "world-towns": "Towns and villages",
    "world-notable": "Notable places", "world-parks": "Parks worldwide", "world-country": "Other countries",
    "world-postal": "Other postcodes",
  };
  if (fixed[name]) return fixed[name];
  if (p?.kind === "names") {
    const tag = p.languages.length === 1 ? p.languages[0] : "";
    const place = p.requires[0] && p.requires[0] !== "world" ? ` (${p.requires[0]})` : "";
    return tag ? `Names in ${languageName(tag)}${place}` : `Names in ${p.languages.length} languages${place}`;
  }
  const one = p?.covers?.length === 1 && p.covers[0] !== "*" ? country(p.covers[0]) : "";
  const region = name.replace(/-(sa|postal|zip|parks|local)\b/g, "").replace(/(^|-)([a-z])/g, (_, d: string, c: string) => (d ? " " : "") + c.toUpperCase());
  const place = one || region;
  const what = p?.kind === "postal" ? " postcodes" : p?.kind === "parks" ? (name.endsWith("-local") ? " local parks" : " parks") : "";
  return `${place}${what}${p?.share_alike ? " (OpenStreetMap)" : ""}`;
}

export function languageName(tag: string): string {
  if (tag === "local") return "Local (each place's own)";
  try {
    return new Intl.DisplayNames(["en"], { type: "language" }).of(tag) ?? tag;
  } catch {
    return tag;
  }
}

/** "3.1 MB", "640 KB". */
export function bytes(n: number | null | undefined): string {
  if (n === null || n === undefined) return "";
  if (n === 0) return "0 KB";
  if (n >= 1e6) return `${(n / 1e6).toFixed(n >= 1e8 ? 0 : 1)} MB`;
  return `${Math.max(1, Math.round(n / 1e3))} KB`;
}
