// The page's engine. By default the wasm engine (the `placewise` package, #17) answers in a
// Worker (engine.worker.ts), reading the packs `placewise sandbox` serves with HTTP Range
// requests: lookups, search, names and the map's vector tiles. If it can't start (an old browser),
// or with ?engine=http, the server's /v1 API answers lookups instead (the Python engine), and the
// map has no tiles. A page without a server (the public Sandbox, mode "wasm-only") has no fallback:
// its engine is "none" then, and every question fails with a reason.

import type {
  Area, AreaResult, Entity, EntityOptions, FindOptions, LookupOptions, PackInfo, PlaceNames, Result, TileLayer, TileOptions,
} from "placewise";

export interface PageEngine {
  /** Which engine answers: "wasm", "http", "none" (no wasm and no server), or "starting". */
  readonly kind: string;
  /** The worker's time on the last call of each op, in ms (the rest of a call's time is waiting). */
  readonly lastMs: Record<string, number>;
  /** and on all of them together */
  readonly totalMs: Record<string, number>;
  /** The engine's memory in MB, and how often a worker that held too much was replaced. */
  readonly heldMb: number;
  readonly replaced: number;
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

/** Why a page without a server can't answer when the wasm engine didn't start. */
export const NO_ENGINE = "this browser didn't start the wasm engine, and this site has no server to answer instead";

const noEngine = {
  lookup: (): Promise<Result> => Promise.reject(new Error(NO_ENGINE)),
  find: (): Promise<Entity[]> => Promise.reject(new Error(NO_ENGINE)),
};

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

/** Over this, a worker with nothing to do is replaced by a fresh one with the same packs. WebAssembly
 * memory never shrinks, and the engine keeps what it has decoded: after New York alone it holds
 * 300 MB, most of it for packs and tiles the map has left. */
export const HELD_LIMIT = 128 * 1024 * 1024;
const QUIET_MS = 3000;

interface Message {
  id: number;
  result?: unknown;
  error?: string;
  ms?: number;
  held?: number;
}
type Pending = Map<number, { op: string; resolve: (v: unknown) => void; reject: (e: Error) => void }>;

/** One worker and the calls it hasn't answered. */
class EngineWorker {
  readonly pending: Pending = new Map();
  /** resolves with why it didn't start, or null */
  readonly started: Promise<string | null>;
  held = 0;
  private readonly worker: Worker;
  private next = 1;

  constructor(onAnswer: (op: string, ms: number) => void) {
    this.worker = new Worker(new URL("./engine.worker.ts", import.meta.url), { type: "module", name: "placewise-engine" });
    this.started = new Promise((resolve) => {
      this.worker.onmessage = (event: MessageEvent<Message>) => {
        const { id, result, error, ms, held } = event.data;
        if (id === 0) return resolve(error ?? null);
        this.held = held ?? this.held;
        const p = this.pending.get(id);
        if (!p) return;
        this.pending.delete(id);
        if (error !== undefined) p.reject(new Error(error));
        else p.resolve(result);
        onAnswer(p.op, ms ?? 0);
      };
      this.worker.onerror = (event) => {
        console.warn("placewise: the engine worker failed", event.message);
        resolve(event.message || "the worker failed");
      };
    });
  }

  call<T>(op: string, args: unknown[], signal?: AbortSignal): Promise<T> {
    return new Promise<T>((resolve, reject) => {
      const id = this.next++;
      this.pending.set(id, { op, resolve: resolve as (v: unknown) => void, reject });
      this.worker.postMessage({ id, op, args });
      signal?.addEventListener("abort", () => this.worker.postMessage({ id, op: "cancel" }), { once: true });
    });
  }

  stop() {
    this.worker.terminate();
  }
}

/** The engine for this page: `mode` "wasm" (default), "http", or "wasm-only" (no server behind the
 * page: nothing falls back to /v1). */
export function pageEngine(mode: string | null): PageEngine {
  const fallback = mode === "wasm-only" ? noEngine : httpEngine;
  const fallbackKind = mode === "wasm-only" ? "none" : "http";
  const state = { kind: "starting" };
  const lastMs: Record<string, number> = {};
  const totalMs: Record<string, number> = {};
  let worker: EngineWorker | null = null;
  let packs: unknown[] | null = null; // the last setPacks
  let quiet: ReturnType<typeof setTimeout> | undefined;
  let replacing = false;
  let replaced = 0;

  const answered = (op: string, ms: number) => {
    lastMs[op] = ms;
    totalMs[op] = (totalMs[op] ?? 0) + ms;
    clearTimeout(quiet);
    if (worker && worker.held > HELD_LIMIT) quiet = setTimeout(() => void replace(), QUIET_MS);
  };
  /** The old worker answers until the fresh one has its packs open, and what it was asked. */
  const replace = async () => {
    const old = worker;
    const asked = packs;
    if (replacing || !old || !asked || old.pending.size) return;
    replacing = true;
    let fresh: EngineWorker | null = null;
    try {
      fresh = new EngineWorker(answered);
      const failed = await fresh.started;
      if (failed) throw new Error(failed);
      await fresh.call("setPacks", asked);
      if (packs !== asked) return fresh.stop(); // the packs changed meanwhile: the old one has them
      worker = fresh;
      replaced++;
      while (old.pending.size) await new Promise((resolve) => setTimeout(resolve, 50));
      old.stop();
    } catch (error) {
      console.warn("placewise: the engine keeps its old worker", error);
      fresh?.stop();
    } finally {
      replacing = false;
    }
  };

  const started = (async () => {
    if (mode === "http") return (state.kind = "http");
    let failed: string | null;
    try {
      worker = new EngineWorker(answered);
      failed = await worker.started;
    } catch (error) {
      failed = String(error);
    }
    if (failed) console.warn(`placewise: the wasm engine didn't start; ${fallback === noEngine ? "nothing" : "the server's /v1"} answers instead:`, failed);
    return (state.kind = failed ? fallbackKind : "wasm");
  })();
  const call = <T>(op: string, args: unknown[], signal?: AbortSignal): Promise<T> => worker!.call<T>(op, args, signal);
  const wasm = async () => (await started) === "wasm";
  return {
    get kind() {
      return state.kind;
    },
    started,
    lastMs,
    totalMs,
    get heldMb() {
      return Math.round((worker?.held ?? 0) / 1048576);
    },
    get replaced() {
      return replaced;
    },
    setPacks: async (order, served, countryNames) => {
      if (!(await wasm())) return;
      const args = [order, served, countryNames];
      packs = args;
      await call("setPacks", args);
    },
    lookup: async (lat, lon, options) => ((await wasm()) ? call("lookup", [lat, lon, options]) : fallback.lookup(lat, lon, options)),
    lookupArea: async (area, options) => {
      if (!(await wasm())) throw new Error("area lookups need the wasm engine");
      return call("lookupArea", [area, options]);
    },
    find: async (query, options) => ((await wasm()) ? call("find", [query, options]) : fallback.find(query, options)),
    suggest: async (query, options) =>
      (await wasm()) ? call("suggest", [query, options]) : fallback.find(query, { ...options, prefix: true }),
    get: async (id, options) => ((await wasm()) ? call<Entity>("get", [id, options]).catch(() => null) : null),
    names: async (layer, row, languages) => ((await wasm()) ? call("names", [layer, row, languages]) : null),
    tileLayers: async (zooms) => ((await wasm()) ? call("tileLayers", [zooms ?? false]) : []),
    tile: async (z, x, y, options, signal) => {
      if (!(await wasm())) throw new Error("no tiles without the wasm engine");
      return call("tile", [z, x, y, options], signal);
    },
  };
}
