// The page's engine. By default the wasm engine (the `placewise` package, #17) answers in the
// page, reading the packs `placewise sandbox` serves with HTTP Range requests. If it can't start
// (no packs served, an old browser), or with ?engine=http, the server's /v1 API answers instead
// (the Python engine).

import { type LookupOptions, type Result, connect } from "placewise";

export interface PageEngine {
  /** Which engine answered last: "wasm", "http", or "starting". */
  readonly kind: string;
  packs(): Promise<{ name: string; version: string }[]>;
  lookup(lat: number, lon: number, options?: LookupOptions): Promise<Result>;
}

async function http<T>(path: string): Promise<T> {
  const response = await fetch(path, { headers: { Accept: "application/json" } });
  if (!response.ok) throw new Error(`placewise: ${path.split("?")[0]} answered ${response.status}`);
  return (await response.json()) as T;
}

const httpEngine = {
  packs: async () => (await http<{ packs: { name: string; version: string }[] }>("/packs/index.json")).packs,
  lookup: (lat: number, lon: number, options: LookupOptions = {}) => {
    const params = new URLSearchParams({ lat: String(lat), lon: String(lon) });
    if (options.worldview?.length) params.set("worldview", options.worldview.join(","));
    return http<Result>(`/v1/lookup?${params}`);
  },
};

/** The engine for this page: `mode` "wasm" (default) or "http". */
export function pageEngine(mode: string | null): PageEngine {
  const state = { kind: "starting" };
  const wasm = mode === "http" ? Promise.resolve(null) : connect().catch((error) => {
    console.warn("placewise: the wasm engine didn't start; the server's /v1 answers instead", error);
    return null;
  });
  const pick = async () => {
    const engine = await wasm;
    state.kind = engine ? "wasm" : "http";
    return engine ?? httpEngine;
  };
  return {
    get kind() {
      return state.kind;
    },
    packs: async () => (await pick()).packs(),
    lookup: async (lat, lon, options) => (await pick()).lookup(lat, lon, options),
  };
}
