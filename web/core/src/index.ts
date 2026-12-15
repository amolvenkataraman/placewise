/**
 * @placewise/core: placewise in the browser.
 *
 * PLACEHOLDER. The real package is the Rust core built for wasm32 (#17): it reads packs over HTTP
 * Range requests and answers lookups and searches in the page. Until it lands, `connect` returns an
 * engine that forwards the same calls to the interim adapter `placewise sandbox` serves (the Python
 * engine behind the /v1 HTTP API). The interface below is the contract the wasm build keeps, so the
 * Sandbox doesn't change when the engine moves into the page.
 */

/** A place answer: the JSON fields of placewise's `Result` (country, admin1, city, ...). */
export type Result = Record<string, unknown>;

/** A forward-search answer: the JSON fields of placewise's `Entity`. */
export type Entity = Record<string, unknown>;

export interface LookupOptions {
  /** Worldviews in order of preference, e.g. ["in", "de_facto"]. */
  worldview?: string[];
}

export interface FindOptions extends LookupOptions {
  limit?: number;
  /** Type-ahead: the last word of the query may be unfinished. */
  prefix?: boolean;
}

/** A pack the engine can read: name, version and where its files are served. */
export interface PackInfo {
  name: string;
  version: string;
  /** URL prefix of the pack's files; every file under it answers HTTP Range requests. */
  url: string;
  layers: string[];
}

export interface Engine {
  /** Which engine answers: "wasm" once #17 lands, "http-adapter" until then. */
  readonly kind: "wasm" | "http-adapter";
  packs(): Promise<PackInfo[]>;
  lookup(lat: number, lon: number, options?: LookupOptions): Promise<Result>;
  find(query: string, options?: FindOptions): Promise<Entity[]>;
}

export interface ConnectOptions {
  /** Base URL of the `placewise sandbox` server; default: the page's own origin. */
  baseUrl?: string;
}

/** An engine for the packs `placewise sandbox` serves. */
export function connect(options: ConnectOptions = {}): Engine {
  const base = options.baseUrl ?? (typeof location === "undefined" ? "" : location.origin);
  return new HttpAdapterEngine(base);
}

class HttpAdapterEngine implements Engine {
  readonly kind = "http-adapter" as const;
  private readonly base: string;

  constructor(base: string) {
    this.base = base.replace(/\/$/, "");
  }

  async packs(): Promise<PackInfo[]> {
    const body = await this.get<{ packs: PackInfo[] }>("/packs/index.json");
    return body.packs;
  }

  async lookup(lat: number, lon: number, options: LookupOptions = {}): Promise<Result> {
    const params = new URLSearchParams({ lat: String(lat), lon: String(lon) });
    if (options.worldview?.length) params.set("worldview", options.worldview.join(","));
    return this.get<Result>(`/v1/lookup?${params}`);
  }

  async find(query: string, options: FindOptions = {}): Promise<Entity[]> {
    const params = new URLSearchParams({ q: query });
    if (options.limit !== undefined) params.set("limit", String(options.limit));
    if (options.prefix) params.set("prefix", "1");
    if (options.worldview?.length) params.set("worldview", options.worldview.join(","));
    const body = await this.get<{ results: Entity[] }>(`/v1/find?${params}`);
    return body.results;
  }

  private async get<T>(path: string): Promise<T> {
    const response = await fetch(this.base + path, { headers: { Accept: "application/json" } });
    if (!response.ok) {
      throw new Error(`placewise: ${path.split("?")[0]} answered ${response.status}`);
    }
    return (await response.json()) as T;
  }
}
