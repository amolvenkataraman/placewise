// The Sandbox server's own endpoints (src/placewise/service/sandbox): the packs' state, the start
// the user agrees to, the packs the map asks for, and those to delete again. Nothing is downloaded
// before `start`.
//
// The public build (`pnpm build:static`, docs/deploy-cloudflare.md) has no server: it reads the same
// documents as static files that `python -m placewise.tools.sandbox_site` wrote, every pack is
// ready to read by Range, and nothing is asked of a server, so nothing can be written there.

import type { PackInfo } from "placewise";

import type { SourceInfo } from "./inspector";
import type { Catalog } from "@placewise/map";

export type PackState = "ready" | "absent" | "queued" | "checking" | "fetching" | "failed" | "refused";

export interface PackStatus {
  state: PackState;
  size?: number | null;
  /** bytes here already, while it is fetched */
  done?: number;
  error?: string;
  /** fetched because the map may want it soon, not because it does */
  ahead?: boolean;
}

export interface SandboxState {
  /** `cache`: packs are fetched into a temporary folder; `local`: packs on this machine as they are;
   * `static`: a public site's packs, read by Range from where it publishes them */
  mode: "cache" | "local" | "static";
  started: boolean;
  offline?: boolean;
  /** the folder the packs go to */
  cache?: string;
  release: string | null;
  /** what starting fetches */
  start?: { name: string; size: number; exact: boolean; cached: boolean }[];
  error: string | null;
  note?: string | null;
  packs: Record<string, PackStatus>;
}

export interface ServedPack extends PackInfo {
  sources?: string[];
  layer_sources?: Record<string, string[]>;
}

export interface ServedIndex {
  packs: ServedPack[];
  country_names?: string[];
  sources?: Record<string, SourceInfo>;
}

/** Whether this is the public build, which has no server (Vite's `--mode static`). */
export const STATIC: boolean = (import.meta as { env?: { MODE?: string } }).env?.MODE === "static";

/** Where each document is: the server's paths, or the static files the public build reads. */
export function endpoints(isStatic: boolean) {
  return isStatic
    ? { state: "/sandbox/state.json", catalog: "/sandbox/catalog.json", index: "/packs/index.json" }
    : { state: "/sandbox/state", catalog: "/sandbox/catalog", index: "/packs/index.json" };
}

const PATHS = endpoints(STATIC);

async function json<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, { ...init, headers: { Accept: "application/json", ...init?.headers } });
  const body = await response.json().catch(() => null);
  if (!response.ok) throw new Error(body?.error?.message ?? `${path} answered ${response.status}`);
  return body as T;
}

const post = <T>(path: string, body: unknown): Promise<T> =>
  STATIC
    ? Promise.reject(new Error("this site is read-only: it fetches and deletes nothing"))
    : json<T>(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

export const getState = () => json<SandboxState>(PATHS.state);
/** Every pack of the release, and the sources they cite. */
export const getCatalog = () => json<{ packs: Catalog; sources?: Record<string, SourceInfo> }>(PATHS.catalog);
export const getIndex = () => json<ServedIndex>(PATHS.index);
/** The user's agreement to fetch: the server downloads nothing before it. */
export const postStart = () => post<SandboxState>("/sandbox/start", {});
/** The packs wanted now, and those to fetch after them that the map may want soon (`ahead`). */
export const postPacks = (names: string[], retry = false, ahead: string[] = []) =>
  post<SandboxState>("/sandbox/packs", { names, retry, ahead });
/** Deletes fetched packs from the cache, so they are fetched again, cold (the base packs stay). */
export const postForget = (names: string[]) => post<SandboxState>("/sandbox/forget", { names });
