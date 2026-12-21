// The packs the page works with: it asks the Sandbox for the ones the map needs (packs.ts), follows
// their downloads, and opens each in the engine as it arrives. Nothing reloads: the engine keeps
// what it has read, and `generation` tells an answer made before a change from one made after.

import { type SandboxState, type ServedIndex, type PackStatus, getCatalog, getIndex, getState, postForget, postPacks, postStart } from "./api";
import type { PageEngine } from "@placewise/map";
import type { SourceInfo } from "./inspector";
import { type Catalog, type Wish, ahead, attached, isRegional, wanted } from "@placewise/map";

const POLL_MS = 400;

/** Whether the browser was asked to save data (a metered connection): then nothing is fetched ahead. */
const saveData = (): boolean => (navigator as Navigator & { connection?: { saveData?: boolean } }).connection?.saveData === true;
const BUSY = new Set(["queued", "checking", "fetching"]);

export interface Library {
  readonly state: SandboxState;
  readonly catalog: Catalog;
  readonly index: ServedIndex;
  /** the sources every pack of the release cites */
  readonly sources: Record<string, SourceInfo>;
  /** the packs the engine answers from, in its order */
  readonly open: string[];
  /** the packs the map wants now */
  readonly want: string[];
  /** counts the engine's pack changes */
  readonly generation: number;
  status(name: string): PackStatus;
  begin(): Promise<void>;
  wish(wish: Wish): void;
  /** Ask for one pack whatever the map shows (the Data tab's button). */
  ask(name: string): void;
  retry(names: string[]): void;
  /** Fetch `names` into the cache, after what the map wants, without opening them (the Data tab's
   * "Fetch all"). */
  fetchAll(names: string[]): void;
  /** Close `names` in the engine and delete them from the cache; the map then fetches what it
   * needs again, cold (the Data tab's "Remove fetched"). */
  forget(names: string[]): Promise<void>;
}

export function createLibrary(
  engine: PageEngine,
  first: SandboxState,
  /** `packs`: the engine's packs changed; `state`: a download moved */
  onChange: (what: "packs" | "state") => void,
): Library {
  let state = first;
  let catalog: Catalog = {};
  let sources: Record<string, SourceInfo> = {};
  let index: ServedIndex = { packs: [] };
  let open: string[] = [];
  let used: string[] = []; // regional packs, the last wanted first
  let want: string[] = [];
  let early: string[] = []; // fetched ahead: the map may want them soon
  let asked = new Set<string>(); // packs asked for by hand: wanted whatever the map shows
  let bulk: string[] = []; // fetched by hand, all at once: after the rest, and not opened
  const leaving = new Set<string>(); // being deleted: not opened, and closed if open
  let lastWish: Wish | null = null;
  let generation = 0;
  let polling = false;
  let syncing: Promise<void> | null = null;
  let again = false;
  const broken = new Set<string>(); // packs the engine couldn't open

  const status = (name: string): PackStatus => {
    if (broken.has(name)) return { state: "failed", error: "The engine could not open this pack.", size: catalog[name]?.size };
    return state.packs[name] ?? { state: "absent", size: catalog[name]?.size };
  };
  const isReady = (name: string) =>
    !broken.has(name) && !leaving.has(name) && state.packs[name]?.state === "ready" && index.packs.some((p) => p.name === name);
  const served = (name: string) => state.packs[name]?.state !== "refused" && (state.mode === "cache" || name in state.packs);

  /** Opens what is ready and wanted, closes what has to make room; one change at a time. */
  const sync = (): Promise<void> => {
    if (syncing) {
      again = true;
      return syncing;
    }
    syncing = (async () => {
      do {
        again = false;
        if (want.some((n) => state.packs[n]?.state === "ready" && !index.packs.some((p) => p.name === n))) {
          index = await getIndex();
        }
        used = [...want.filter((n) => isRegional(catalog[n])), ...used.filter((n) => !want.includes(n))];
        const others = open.filter((n) => !isRegional(catalog[n]) && !leaving.has(n));
        const next = attached(catalog, want, isReady, [...others, ...used.filter((n) => open.includes(n))]);
        if (!next.length || next.join() === open.join()) continue;
        try {
          await engine.setPacks(next, index.packs, index.country_names);
        } catch (error) {
          const added = next.filter((n) => !open.includes(n));
          console.warn("placewise: could not open", added, error);
          if (!added.length) break;
          for (const n of added) broken.add(n);
          again = true;
          onChange("state");
          continue;
        }
        open = next;
        generation++;
        onChange("packs");
      } while (again);
    })().finally(() => {
      syncing = null;
    });
    return syncing;
  };

  const take = (next: SandboxState) => {
    const before = JSON.stringify(state.packs);
    state = next;
    if (JSON.stringify(state.packs) !== before) onChange("state");
    void sync();
    if (Object.values(state.packs).some((p) => BUSY.has(p.state)) || state.error === null && state.started && !Object.keys(catalog).length) poll();
  };

  const readCatalog = async () => {
    const read = await getCatalog();
    catalog = read.packs;
    sources = read.sources ?? {};
  };

  const poll = () => {
    if (polling) return;
    polling = true;
    setTimeout(async () => {
      polling = false;
      try {
        const next = await getState();
        if (!Object.keys(catalog).length && next.started) {
          await readCatalog();
          if (Object.keys(catalog).length) {
            state = next;
            if (lastWish) wish(lastWish);
            onChange("state");
          }
        }
        take(next);
      } catch {
        poll(); // the server is gone or busy: keep asking
      }
    }, POLL_MS);
  };

  const request = async (names: string[], retry: boolean) => {
    if ((!names.length && !early.length) || state.mode !== "cache" || !state.started) return;
    try {
      take(await postPacks(names, retry, early));
    } catch (error) {
      console.warn("placewise: the Sandbox refused packs", names, error);
      poll();
    }
  };

  const wish = (next: Wish, force = false) => {
    lastWish = next;
    const list = wanted(catalog, next, served);
    for (const n of asked) if (!list.includes(n)) list.push(n);
    const missing = list.filter((n) => !isReady(n) && status(n).state !== "failed");
    const later = saveData() ? [] : ahead(catalog, next, served).filter((n) => !isReady(n) && !list.includes(n) && status(n).state !== "failed");
    for (const n of bulk) if (!isReady(n) && !list.includes(n) && !later.includes(n) && status(n).state !== "failed") later.push(n);
    const changed = list.join() !== want.join();
    const earlier = later.join() !== early.join();
    want = list;
    early = later;
    if ((changed && missing.length) || earlier || force) void request(missing, false);
    if (changed) onChange("state");
    void sync();
  };

  return {
    get state() {
      return state;
    },
    get catalog() {
      return catalog;
    },
    get index() {
      return index;
    },
    get sources() {
      return sources;
    },
    get open() {
      return open;
    },
    get want() {
      return want;
    },
    get generation() {
      return generation;
    },
    status,
    async begin() {
      if (state.mode === "cache") state = await postStart();
      [, index] = await Promise.all([readCatalog(), getIndex()]);
      want = Object.keys(state.packs).filter((n) => ["world-admin", "world", "world-water"].includes(n));
      onChange("state");
      if (lastWish) wish(lastWish);
      take(state);
    },
    wish,
    ask(name) {
      asked.add(name);
      if (lastWish) wish(lastWish);
    },
    retry(names) {
      for (const n of names) broken.delete(n);
      if (state.error) void postStart().then(take, () => poll());
      else void request(names, true);
    },
    fetchAll(names) {
      bulk = names.filter((n) => served(n));
      if (lastWish) wish(lastWish);
    },
    async forget(names) {
      bulk = bulk.filter((n) => !names.includes(n));
      for (const n of names) {
        asked.delete(n);
        leaving.add(n);
        broken.delete(n);
      }
      await sync(); // the engine lets go of them first: it reads their files
      try {
        take(await postForget(names));
        index = await getIndex();
      } finally {
        for (const n of names) leaving.delete(n);
      }
      if (lastWish) wish(lastWish, true); // what the map shows, fetched again
    },
  };
}
