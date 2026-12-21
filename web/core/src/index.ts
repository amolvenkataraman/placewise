/**
 * placewise in the browser and Node: the Rust core built for wasm32 (crates/placewise-wasm, #17).
 * Lookups and searches run locally, against packs given as bytes or read with HTTP Range requests.
 *
 * ```ts
 * import { connect } from "placewise";
 * const engine = await connect({ baseUrl: "http://127.0.0.1:8771" }); // a `placewise sandbox`
 * const result = await engine.lookup(48.8566, 2.3522, { worldview: ["de_facto"] });
 * ```
 *
 * Any other host works the same with `openPacks`: hand it a schema-3 `.pw` file (its bytes, or
 * its size and a `read(offset, length)` callback; `fileRangeReader` makes one over HTTP), or a
 * schema-2 pack's files, or its `pack.json` and a `read(path, offset, length)` callback
 * (`rangeReader`). A `.pw` read by range costs one request to open and a few small ones per
 * lookup: only the frames a lookup needs are fetched, each checked against the pack's hashes.
 *
 * The answers are what the core computes: the same on every platform, and the same as the Python
 * package's for the label, time zone, sources, matches, every Place (kind, codes, aliases ...) and
 * search's Entities (place, context, context_matches, context_certain).
 * Not here: the Python package's override rules (docs/wasm.md).
 */

import initWasm, { type Engine as WasmEngine, PackSet, resolvePacks as wasmResolvePacks } from "./wasm/placewise_wasm.js";

/** A place answer: the JSON of a lookup (label, label_parts, country, admin1, ..., tz, near,
 * sources). `label` is one line to show; `label_parts` ([{field, name}], smallest place first) has
 * the names it is made of, for a layout of your own: never split `label`.
 * For `lookupArea`, `lat` and `lon` are the point the engine looked up, in the area's
 * first part, not its centre.
 * `admin3` appears only when a share-alike (`-sa`) pack answered it, and then `sources.licence`
 * names the licence (ODbL-1.0) whose credit the answer needs where it is shown publicly. */
export type Result = Record<string, unknown>;

/** A forward-search answer, as the Python package's `Entity.to_dict()`: place, point, bbox,
 * radius_km, (with `geometry`) outline, city, region, country, score, alternates,
 * context_matches, context_certain, disputed (who disputes the ground at `point`, as a lookup there
 * says; absent where nobody does), redirected_from (the retired id `get` was asked for, when it
 * answered that id's successor; docs/pack-format.md, "Retired ids"). */
export type Entity = Record<string, unknown>;

/** How a search's Entities are made: the worldview their city, region and country are looked up
 * under, how places are named (as LookupOptions), and whether they carry their outlines. */
export interface EntityOptions {
  worldview?: string[];
  languages?: string[];
  regions?: Record<string, string[]>;
  /** Each place's outline (`outline.rings`, [lat, lon] pairs), as `find(geometry=True)`. */
  geometry?: boolean;
}

export interface LookupOptions {
  /** Worldviews in order of preference, e.g. ["IN", "de_facto"]. */
  worldview?: string[];
  /** Notable cities, parks and places near the point (default true). */
  near?: boolean;
  /** Metres above mean sea level, one for every point or one per point (null: unknown). It only
   * turns "On Lake Ontario" into "Over Lake Ontario"; `lookupArea` doesn't read it. */
  altitude_m?: number | (number | null)[];
  /** How places are named: "local" or BCP-47 tags, in order (default ["local"]). The engine
   * resolves them (docs/naming.md, "Names in local languages"). */
  languages?: string[];
  /** The operator's per-region overrides, e.g. { "IN-TN": ["ta", "en"] }. */
  regions?: Record<string, string[]>;
}

/** An area for `lookupArea`: a box `[south, west, north, east]` (degrees, edges included; west >
 * east crosses the antimeridian), or a GeoJSON Polygon or MultiPolygon ([lon, lat] rings, the
 * first of each polygon its outer ring and the rest holes), as a geometry or a Feature. */
export type Area = [number, number, number, number] | Record<string, unknown>;

/** What `lookupArea` returns (docs/area-lookup.md): in `result`, the fields that are the same at
 * every point of the area (proven, not sampled: the same place, in the same relation), its label
 * made of them; the others empty and named in `straddles`. Nearby entries carry no bearing and the
 * least distance; `distances` gives each one's [least, greatest] km from the area ("airport",
 * "water", "near.<k>"); `at`, the point looked up in each part of the area. */
export interface AreaResult {
  result: Result;
  straddles: string[];
  distances?: Record<string, [number, number]>;
  at: [number, number][];
}

export interface FindOptions {
  limit?: number;
  /** Type-ahead: the last word of the query may be unfinished. */
  prefix?: boolean;
  /** Countries the results are in (strict) or favoured in: codes (alpha-2, alpha-3, numeric),
   * names or aliases ("CA", "Canada", "U.S."), read as the Python package reads `country=`. */
  countries?: string | string[];
  /** Favour places near this [lat, lon]. */
  near?: [number, number];
  strict?: boolean;
  /** States, provinces or regions ("TX", "Ontario", "US-TX"), as `admin1=`. */
  admin1?: string | string[];
  /** Kinds of place ("city", "park", "water" ...), as `kinds=`. */
  kinds?: string | string[];
  /** Only places within this many km of `near`. */
  radius_km?: number;
  /** [south, west, north, east]. */
  bbox?: [number, number, number, number];
  /** A place id or name the results lie in ("GTA", "iso:CA-ON"). */
  within?: string;
  /** The languages wanted, `local` or BCP-47 tags in order (default `local`): places matched
   * only by a name in another language come after the rest (docs/search.md, "Every name"). */
  languages?: string[];
}

/** What a vector tile holds. */
export interface TileOptions {
  /** Every layer's features (default true). */
  geometry?: boolean;
  /** A `labels` layer: each feature's name as a lookup names it (default false). */
  labels?: boolean;
  /** Only the layers drawn under this pack's name. */
  pack?: string;
  /** Only these layer keys. */
  layers?: string[];
  /** The worldview order and the languages the labels are named in (default de_facto, local). */
  worldview?: string[];
  languages?: string[];
  regions?: Record<string, string[]>;
}

/** A place's names (`Engine.names`). */
export interface PlaceNames {
  name: string | null;
  name_en: string | null;
  names: { text: string; tag: string; kind: string; source: string }[];
}

/** A layer the vector tiles draw. */
export interface TileLayer {
  key: string;
  pack: string;
  layer: string;
  kind: "polygon" | "point";
  count: number;
  /** the packs holding these features (the first draws above the overview bands) */
  sources: string[];
  overview: { pack: string; zmax: number[] }[];
  fields: string[];
  /** the layer's data sources (ids of the source registry, `placewise attribution`) */
  data_sources: string[];
  minzoom?: number;
  label_minzoom?: number;
}

/** A search's options and how its Entities are made. */
export type FindEntityOptions = FindOptions & EntityOptions;

/** A pack the engine reads: name, version, layers, and (served packs) where its files are. */
export interface PackInfo {
  name: string;
  version: string;
  layers: string[];
  /** URL prefix of the pack's files, when served. */
  url?: string;
  /** Schema 3: the `.pw` file under `url`, its size, and the bytes that open it. */
  file?: string;
  size?: number;
  head_bytes?: number;
}

/** Reads exactly `length` bytes at `offset` of the pack file at `path`, synchronously. */
export type ReadRange = (path: string, offset: number, length: number) => Uint8Array;

/** Reads exactly `length` bytes at `offset` of one file, synchronously. */
export type ReadFileRange = (offset: number, length: number) => Uint8Array;

/** A pack: a schema-3 `.pw` file (its bytes, or its size and a range reader), or a schema-2
 * pack (every file of its directory by path, or its pack.json and a range reader). */
export type PackSource =
  | { pw: Uint8Array }
  | {
      pwSize: number;
      readPw: ReadFileRange;
      /** What opening reads (the index's `head_bytes`); default: 64 KiB, then more if needed. */
      headBytes?: number;
      /** Bound on decoded frames kept, in bytes (default 32 MiB). */
      frameCacheBytes?: number;
    }
  | { files: Record<string, Uint8Array> }
  | { packJson: Uint8Array; read: ReadRange };

/** Override rules (docs/overrides.md): one overrides document (`{rename: [...], hide: [...]}`, the
 * app layer, cited as "app"), or documents by layer, each cited by `origin` (default its layer). */
export type OverrideDocuments =
  | Record<string, unknown[]>
  | { layer: "repo" | "app" | "local"; rules: Record<string, unknown[]>; origin?: string }[];

export interface OverrideOptions {
  overrides?: OverrideDocuments;
  /** The GeoJSON of each `geojson` area the rules name, by the path they name it with. */
  geojson?: Record<string, unknown>;
  /** Start the rules with the repo layer: the rules the Python package ships
   * (src/placewise/overrides/repo, cited "repo:aliases.toml#n"), embedded in the engine. Default
   * true; false: only the rules given apply (as the Python package with an empty `repo_dir`). */
  repoLayer?: boolean;
}

export interface Engine {
  readonly kind: "wasm";
  packs(): Promise<PackInfo[]>;
  /** Answer from the packs named in `order` from now on (the world pack first): those open already,
   * with what they have read, and `added` ones. Packs left out are closed. Override rules given
   * before are dropped. A share-alike pack needs `shareAlike`, as in `openPacks`. */
  setPacks(
    order: string[],
    added?: PackSource[],
    options?: { countryNames?: string[]; served?: PackInfo[]; shareAlike?: boolean },
  ): Promise<void>;
  /** "world-2026.11.1+usa-2026.11.1". */
  dataVersion(): string;
  lookup(lat: number, lon: number, options?: LookupOptions): Promise<Result>;
  lookupMany(lats: ArrayLike<number>, lons: ArrayLike<number>, options?: LookupOptions): Promise<Result[]>;
  /** The answer for a whole box or polygon: each field the same everywhere in it, or straddling. */
  lookupArea(area: Area, options?: LookupOptions): Promise<AreaResult>;
  lookupAreaMany(areas: Area[], options?: LookupOptions): Promise<AreaResult[]>;
  find(query: string, options?: FindEntityOptions): Promise<Entity[]>;
  suggest(query: string, options?: Omit<FindEntityOptions, "prefix">): Promise<Entity[]>;
  /** The place with this placewise id, or null. An id a release retired answers its successor,
   * `redirected_from` the id asked for; one retired with no successor answers null. */
  get(id: string, options?: EntityOptions): Promise<Entity | null>;
  /** The canonical corpus's hash over these packs (docs/determinism.md): the same on every
   * platform. `uniform`: its uniform points (default 20,000). */
  canonicalHash(uniform?: number): { sha256: string; lines: number; data_version: string; target: string };
  /** Apply these override rules from now on, after the repo layer's while it's on (replacing any
   * given before); an empty list removes them. */
  setOverrides(overrides: OverrideDocuments, geojson?: Record<string, unknown>): void;
  /** Turn the repo layer (`OverrideOptions.repoLayer`, on when the engine opens) on or off. */
  setRepoLayer(on: boolean): void;
  /** Every override rule in the order it applies. */
  explainOverrides(): { layer: string; type: string; origin: string | null; rule: Record<string, unknown> }[];
  /** The layers the engine draws as vector tiles; `zooms`: with each one's first zoom. */
  tileLayers(zooms?: boolean): TileLayer[];
  /** Every name of a place (pack layer `<pack>/<layer>`, row), with its language, kind and source. */
  names(layer: string, row: number, languages?: string[]): PlaceNames | null;
  /** One Mapbox Vector Tile (docs/sandbox.md, "How it works"). */
  tile(z: number, x: number, y: number, options?: TileOptions): Uint8Array;
}

/** What `init` loads the module from: its bytes, a compiled module, or a URL (default: beside this file). */
export type WasmSource = BufferSource | WebAssembly.Module | URL | string | Response;

let ready: Promise<unknown> | undefined;

/** Load the wasm module once. In Node, pass its bytes (dist/wasm/placewise_wasm_bg.wasm). */
export function init(source?: WasmSource): Promise<unknown> {
  ready ??= initWasm(source === undefined ? undefined : { module_or_path: source });
  return ready;
}

/** What a caller wants packs for (docs/pack-planning.md, "Resolver"); every key is optional.
 * `regions`: `*`, ISO 3166-1 alpha-2 or ISO 3166-2 codes, or `[south, west, north, east]` boxes
 * (west > east crosses 180°); none means only world-wide packs. `languages`: BCP-47 tags and
 * `local` (default `["local"]`). `kinds`: location pack kinds (default `["base", "country"]`).
 * `region_languages`: the operator's per-region overrides (`{"IN-TN": ["ta", "en"]}`). */
export interface PackPreferences {
  languages?: string[];
  regions?: (string | [number, number, number, number])[];
  worldviews?: string[];
  kinds?: string[];
  region_languages?: Record<string, string[]>;
  share_alike?: boolean;
}

/** One pack of a resolution: its sizes, `download`/`keep`/`replace`, and why it is there. */
export interface PackChoice {
  name: string;
  kind: string;
  size_bytes: number;
  installed_bytes: number;
  head_bytes: number;
  action: "download" | "keep" | "replace";
  reasons: string[];
}

/** The ordered pack set of one release: dependencies first; fallbacks as `optional`; what no
 * pack provides as `gaps`; installed packs of another version outside the set as `stale`. */
export interface PackResolution {
  version: string;
  packs: PackChoice[];
  optional: PackChoice[];
  gaps: { what: string; value: string; region: string; note: string }[];
  stale: [string, string][];
  download_bytes: number;
  installed_bytes: number;
}

/** A refusal of the resolver; `mixedVersion` when packs of two data releases would be used together. */
export class ResolveError extends Error {
  readonly mixedVersion: boolean;
  constructor(message: string, mixedVersion: boolean) {
    super(message);
    this.name = "ResolveError";
    this.mixedVersion = mixedVersion;
  }
}

/** The packs of an index-v3.json release a caller needs (#21): placewise-store's resolver, the
 * one `placewise data plan` runs, so both give the same answer. `installed`: pack name -> version
 * on disk. `allowReplace: false` (a store that may not download) refuses a set mixing versions.
 * Needs `init()` first. */
export function resolvePacks(
  index: unknown,
  preferences: PackPreferences = {},
  installed: Record<string, string> = {},
  options: { allowReplace?: boolean } = {},
): PackResolution {
  const text = (v: unknown) => (typeof v === "string" ? v : JSON.stringify(v));
  const out = JSON.parse(
    wasmResolvePacks(text(index), text(preferences), text(installed), options.allowReplace ?? true),
  ) as PackResolution | { error: string; mixed_version: boolean };
  if ("error" in out) throw new ResolveError(out.error, out.mixed_version);
  return out;
}

/** A share-alike pack (`<name>-sa`): OpenStreetMap data under the ODbL 1.0, opt-in only
 * (docs/share-alike.md). */
export function isShareAlike(name: string): boolean {
  return name.endsWith("-sa");
}

/** Open an engine over `packs`, in any order (the world pack is read first). `countryNames`: the countries
 * layer's name per row (default: the engine's, the ISO short names the Python package has).
 * `shareAlike`: opt in to share-alike (`-sa`, ODbL) packs; without it, a `-sa` pack among `packs`
 * is refused (an Error naming the option), as the Python package's `data.share_alike` does. */
export async function openPacks(
  packs: PackSource[],
  options: { countryNames?: string[]; served?: PackInfo[]; shareAlike?: boolean } & OverrideOptions = {},
): Promise<Engine> {
  await init();
  const inner = checkShareAlike(packSet(packs).open(options.countryNames ?? []), options.shareAlike);
  const engine = new LocalEngine(inner, options.served);
  if (options.repoLayer === false) engine.setRepoLayer(false);
  if (options.overrides !== undefined) engine.setOverrides(options.overrides, options.geojson);
  return engine;
}

function packSet(packs: PackSource[]): PackSet {
  const set = new PackSet();
  for (const pack of packs) {
    if ("pw" in pack) {
      set.addPwBytes(pack.pw);
    } else if ("readPw" in pack) {
      set.addPwRanged(pack.pwSize, pack.readPw, pack.headBytes ?? 0, pack.frameCacheBytes ?? 0);
    } else if ("files" in pack) {
      const paths = Object.keys(pack.files);
      set.addBytes(
        paths,
        paths.map((p) => pack.files[p]),
      );
    } else {
      set.addRanged(pack.packJson, pack.read);
    }
  }
  return set;
}

/** `inner`, unless it holds a share-alike pack nobody opted in to. */
function checkShareAlike(inner: WasmEngine, allowed = false): WasmEngine {
  const shared = allowed ? [] : (JSON.parse(inner.packs()) as PackInfo[]).filter((p) => isShareAlike(p.name));
  if (shared.length === 0) return inner;
  inner.free();
  throw new Error(
    `placewise: ${shared.map((p) => p.name).join(", ")}: share-alike packs (OpenStreetMap, ODbL 1.0) are ` +
      "opt-in: pass { shareAlike: true } to use them (docs/share-alike.md)",
  );
}

/** A synchronous HTTP Range reader of the files under `baseUrl` (a pack's URL prefix). Synchronous
 * XMLHttpRequest blocks its thread while it fetches: run the engine in a Worker for a smooth page. */
export function rangeReader(baseUrl: string): ReadRange {
  const base = baseUrl.endsWith("/") ? baseUrl : `${baseUrl}/`;
  return (path, offset, length) => readUrlRange(base + path, offset, length);
}

/** A synchronous HTTP Range reader of one file (a `.pw` pack), as `rangeReader`. */
export function fileRangeReader(url: string): ReadFileRange {
  return (offset, length) => readUrlRange(url, offset, length);
}

function readUrlRange(url: string, offset: number, length: number): Uint8Array {
  const xhr = new XMLHttpRequest();
  xhr.open("GET", url, false);
  xhr.setRequestHeader("Range", `bytes=${offset}-${offset + length - 1}`);
  // a page's synchronous request can't ask for an ArrayBuffer: bytes come as one char each; a
  // worker's can
  const worker = typeof document === "undefined";
  if (worker) xhr.responseType = "arraybuffer";
  else xhr.overrideMimeType("text/plain; charset=x-user-defined");
  xhr.send();
  const name = url.slice(url.lastIndexOf("/") + 1);
  if (xhr.status !== 206 && !(xhr.status === 200 && offset === 0)) {
    throw new Error(`placewise: ${name} answered ${xhr.status} to a range request`);
  }
  if (worker) {
    const bytes = new Uint8Array(xhr.response as ArrayBuffer);
    const at = xhr.status === 200 ? offset : 0;
    if (bytes.length < at + length) throw new Error(`placewise: ${name}: short read`);
    return bytes.subarray(at, at + length);
  }
  const text = xhr.responseText;
  const start = xhr.status === 200 ? offset : 0;
  if (text.length < start + length) throw new Error(`placewise: ${name}: short read`);
  const out = new Uint8Array(length);
  for (let i = 0; i < length; i++) out[i] = text.charCodeAt(start + i) & 0xff;
  return out;
}

export interface ConnectOptions extends OverrideOptions {
  /** Base URL of a `placewise sandbox` server (its /packs/index.json); default: the page's origin. */
  baseUrl?: string;
  /** The countries layer's names per row; default: the index's `country_names`, else the
   * engine's own (the same ISO short names). */
  countryNames?: string[];
  /** Opt in to share-alike (`-sa`, ODbL) packs the server lists; without it they are skipped. */
  shareAlike?: boolean;
  /** Bound on each schema-3 pack's decoded frames kept, in bytes (default 32 MiB). */
  frameCacheBytes?: number;
}

/** An engine over the packs a `placewise sandbox` serves, read with HTTP Range requests (a
 * schema-3 pack is opened with one request, and each lookup fetches only the frames it needs). */
export async function connect(options: ConnectOptions = {}): Promise<Engine> {
  const origin = typeof location === "undefined" ? "" : location.origin;
  const base = (options.baseUrl ?? origin).replace(/\/$/, "");
  const response = await fetch(`${base}/packs/index.json`, { headers: { Accept: "application/json" } });
  if (!response.ok) throw new Error(`placewise: /packs/index.json answered ${response.status}`);
  const index = (await response.json()) as { packs: PackInfo[]; country_names?: string[] };
  const served = index.packs.filter((p) => options.shareAlike || !isShareAlike(p.name));
  // the world pack first (else world-admin), as the engine reads them
  const rank = (p: PackInfo) => (p.name === "world" ? 0 : p.name === "world-admin" ? 1 : 2);
  const ordered = [...served].sort((a, b) => rank(a) - rank(b));
  const packs = await Promise.all(ordered.map((p) => servedPack(p, { baseUrl: base, frameCacheBytes: options.frameCacheBytes })));
  return openPacks(packs, {
    countryNames: options.countryNames ?? index.country_names,
    served: ordered,
    shareAlike: options.shareAlike,
    overrides: options.overrides,
    geojson: options.geojson,
    repoLayer: options.repoLayer,
  });
}

/** How to read one pack a `placewise sandbox` lists, by HTTP Range requests (`connect` does it for
 * all of them). */
export async function servedPack(
  pack: PackInfo,
  options: { baseUrl?: string; frameCacheBytes?: number } = {},
): Promise<PackSource> {
  const base = options.baseUrl ?? (typeof location === "undefined" ? "" : location.origin);
  const url = new URL(pack.url ?? `/packs/${pack.name}/`, `${base}/`).href;
  if (pack.file && pack.size !== undefined) {
    return {
      pwSize: pack.size,
      readPw: fileRangeReader(url + pack.file),
      headBytes: pack.head_bytes,
      frameCacheBytes: options.frameCacheBytes,
    };
  }
  const json = await fetch(`${url}pack.json`);
  if (!json.ok) throw new Error(`placewise: ${pack.name}/pack.json answered ${json.status}`);
  return { packJson: new Uint8Array(await json.arrayBuffer()), read: rangeReader(url) };
}

class LocalEngine implements Engine {
  readonly kind = "wasm" as const;
  private inner: WasmEngine;
  private served?: PackInfo[];

  constructor(inner: WasmEngine, served?: PackInfo[]) {
    this.inner = inner;
    this.served = served;
  }

  async packs(): Promise<PackInfo[]> {
    const packs = JSON.parse(this.inner.packs()) as PackInfo[];
    return packs.map((p) => ({ ...p, url: this.served?.find((s) => s.name === p.name)?.url }));
  }

  async setPacks(
    order: string[],
    added: PackSource[] = [],
    options: { countryNames?: string[]; served?: PackInfo[]; shareAlike?: boolean } = {},
  ): Promise<void> {
    const next = checkShareAlike(this.inner.withPacks(packSet(added), order, options.countryNames ?? []), options.shareAlike);
    this.inner.free();
    this.inner = next;
    this.served = options.served ?? this.served;
  }

  dataVersion(): string {
    return this.inner.dataVersion();
  }

  async lookup(lat: number, lon: number, options: LookupOptions = {}): Promise<Result> {
    return (await this.lookupMany([lat], [lon], options))[0];
  }

  async lookupMany(lats: ArrayLike<number>, lons: ArrayLike<number>, options: LookupOptions = {}): Promise<Result[]> {
    const json = this.inner.lookup(Float64Array.from(lats), Float64Array.from(lons), JSON.stringify(options));
    return JSON.parse(json) as Result[];
  }

  async lookupArea(area: Area, options: LookupOptions = {}): Promise<AreaResult> {
    return (await this.lookupAreaMany([area], options))[0];
  }

  async lookupAreaMany(areas: Area[], options: LookupOptions = {}): Promise<AreaResult[]> {
    return JSON.parse(this.inner.lookupArea(JSON.stringify(areas), JSON.stringify(options))) as AreaResult[];
  }

  async find(query: string, options: FindEntityOptions = {}): Promise<Entity[]> {
    return JSON.parse(this.inner.find(query, JSON.stringify(options))) as Entity[];
  }

  async suggest(query: string, options: Omit<FindEntityOptions, "prefix"> = {}): Promise<Entity[]> {
    return this.find(query, { ...options, prefix: true });
  }

  canonicalHash(uniform = 20_000): { sha256: string; lines: number; data_version: string; target: string } {
    return JSON.parse(this.inner.canon(uniform));
  }

  async get(id: string, options: EntityOptions = {}): Promise<Entity | null> {
    const found = JSON.parse(this.inner.get(id, JSON.stringify(options))) as Entity[];
    return found[0] ?? null;
  }

  tileLayers(zooms = false): TileLayer[] {
    return JSON.parse(this.inner.tileLayers(zooms)) as TileLayer[];
  }

  names(layer: string, row: number, languages: string[] = []): PlaceNames | null {
    return JSON.parse(this.inner.names(layer, row, JSON.stringify(languages))) as PlaceNames | null;
  }

  tile(z: number, x: number, y: number, options: TileOptions = {}): Uint8Array {
    return this.inner.tile(z, x, y, JSON.stringify(options));
  }

  setOverrides(overrides: OverrideDocuments, geojson?: Record<string, unknown>): void {
    this.inner.setOverrides(JSON.stringify(overrides), geojson === undefined ? "" : JSON.stringify(geojson));
  }

  setRepoLayer(on: boolean): void {
    this.inner.setRepoLayer(on);
  }

  explainOverrides(): { layer: string; type: string; origin: string | null; rule: Record<string, unknown> }[] {
    return JSON.parse(this.inner.explainOverrides());
  }
}
