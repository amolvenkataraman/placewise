// The page's engine. By default the wasm engine (the `placewise` package, #17) answers in a
// Worker (engine.worker.ts), reading the packs `placewise sandbox` serves with HTTP Range
// requests: lookups, search, names and the map's vector tiles. If it can't start (an old browser),
// or with ?engine=http, the server's /v1 API answers lookups instead (the Python engine), and the
// map has no tiles.

import type {
  Area, AreaResult, Entity, EntityOptions, FindOptions, LookupOptions, PackInfo, PlaceNames, Result, TileLayer, TileOptions,
} from "placewise";

export interface PageEngine {
  /** Which engine answers: "wasm", "http", or "starting". */
  readonly kind: string;
  /** The worker's time on the last call of each op, in ms (the rest of a call's time is waiting). */
  readonly lastMs: Record<string, number>;
  /** and on all of them together */
  readonly totalMs: Record<string, number>;
  /** Resolves once the engine has started (or fallen back). */
  readonly started: Promise<string>;
  /** Answer from the packs named in `order` from now on (`served`: the Sandbox's index). */
  setPacks(order: string[], served: PackInfo[], countryNames?: string[]): Promise<void>;
  lookup(lat: number, lon: number, options?: LookupOptions): Promise<Result>;
  /** The answer for a whole box or polygon (the wasm engine only). */
  lookupArea(area: Area, options?: LookupOptions): Promise<AreaResult>;
  find(query: string, options?: FindOptions): Promise<Entity[]>;
  suggest(query: string, options?: Omit<FindOptions, "prefix">): Promise<Entity[]>;
  /** One place by its id; null when no open pack has it. */
  get(id: string, options?: EntityOptions): Promise<Entity | null>;
  names(layer: string, row: number, languages?: string[]): Promise<PlaceNames | null>;
  tileLayers(zooms?: boolean): Promise<TileLayer[]>;
  tile(z: number, x: number, y: number, options: TileOptions, signal?: AbortSignal): Promise<Uint8Array>;
}

async function http<T>(path: string): Promise<T> {
  const response = await fetch(path, { headers: { Accept: "application/json" } });
  if (!response.ok) throw new Error(`placewise: ${path.split("?")[0]} answered ${response.status}`);
  return (await response.json()) as T;
}

const httpEngine = {
  lookup: (lat: number, lon: number, options: LookupOptions = {}) => {
    const params = new URLSearchParams({ lat: String(lat), lon: String(lon) });
    if (options.worldview?.length) params.set("worldview", options.worldview.join(","));
    if (options.languages?.length) params.set("languages", options.languages.join(","));
    return http<Result>(`/v1/lookup?${params}`);
  },
  find: async (query: string, options: FindOptions = {}) => {
    const params = new URLSearchParams({ q: query, limit: String(options.limit ?? 8) });
    const found = await http<{ results?: Entity[] }>(`/v1/find?${params}`);
    return found.results ?? [];
  },
};

/** The engine for this page: `mode` "wasm" (default) or "http". */
export function pageEngine(mode: string | null): PageEngine {
  const state = { kind: "starting" };
  let next = 1;
  const pending = new Map<number, { op: string; resolve: (v: unknown) => void; reject: (e: Error) => void }>();
  const lastMs: Record<string, number> = {};
  const totalMs: Record<string, number> = {};
  let worker: Worker | null = null;
  const started = new Promise<string>((resolve) => {
    if (mode === "http") {
      state.kind = "http";
      resolve("http");
      return;
    }
    try {
      worker = new Worker(new URL("./engine.worker.ts", import.meta.url), { type: "module", name: "placewise-engine" });
    } catch (error) {
      console.warn("placewise: no engine worker; the server's /v1 answers instead", error);
      state.kind = "http";
      resolve("http");
      return;
    }
    worker.onmessage = (event: MessageEvent<{ id: number; result?: unknown; error?: string; ms?: number }>) => {
      const { id, result, error, ms } = event.data;
      if (id === 0) {
        state.kind = error ? "http" : "wasm";
        if (error) console.warn("placewise: the wasm engine didn't start; the server's /v1 answers instead:", error);
        resolve(state.kind);
        return;
      }
      const p = pending.get(id);
      if (!p) return;
      pending.delete(id);
      if (ms !== undefined) {
        lastMs[p.op] = ms;
        totalMs[p.op] = (totalMs[p.op] ?? 0) + ms;
      }
      if (error !== undefined) p.reject(new Error(error));
      else p.resolve(result);
    };
    worker.onerror = (event) => {
      console.warn("placewise: the engine worker failed", event.message);
      state.kind = "http";
      resolve("http");
    };
  });
  const call = <T>(op: string, args: unknown[], signal?: AbortSignal): Promise<T> =>
    new Promise<T>((resolve, reject) => {
      const id = next++;
      pending.set(id, { op, resolve: resolve as (v: unknown) => void, reject });
      worker!.postMessage({ id, op, args });
      signal?.addEventListener("abort", () => worker!.postMessage({ id, op: "cancel" }), { once: true });
    });
  const wasm = async () => (await started) === "wasm";
  return {
    get kind() {
      return state.kind;
    },
    started,
    lastMs,
    totalMs,
    setPacks: async (order, served, countryNames) => {
      if (await wasm()) await call("setPacks", [order, served, countryNames]);
    },
    lookup: async (lat, lon, options) => ((await wasm()) ? call("lookup", [lat, lon, options]) : httpEngine.lookup(lat, lon, options)),
    lookupArea: async (area, options) => {
      if (!(await wasm())) throw new Error("area lookups need the wasm engine");
      return call("lookupArea", [area, options]);
    },
    find: async (query, options) => ((await wasm()) ? call("find", [query, options]) : httpEngine.find(query, options)),
    suggest: async (query, options) =>
      (await wasm()) ? call("suggest", [query, options]) : httpEngine.find(query, { ...options, prefix: true }),
    get: async (id, options) => ((await wasm()) ? call<Entity>("get", [id, options]).catch(() => null) : null),
    names: async (layer, row, languages) => ((await wasm()) ? call("names", [layer, row, languages]) : null),
    tileLayers: async (zooms) => ((await wasm()) ? call("tileLayers", [zooms ?? false]) : []),
    tile: async (z, x, y, options, signal) => {
      if (!(await wasm())) throw new Error("no tiles without the wasm engine");
      return call("tile", [z, x, y, options], signal);
    },
  };
}
