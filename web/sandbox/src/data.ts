// The Data tab: what this release holds. Four views: coverage (a map by country with its legend and
// table, and a card per country with what is known to be missing), the packs (each fetched by hand,
// or all at once, and the fetched ones removed again to measure a cold start), the sources' dates
// and licences, and how the last point was resolved. DataPanel.tsx draws it.

import type { ExpressionSpecification } from "maplibre-gl";
import type { Result } from "placewise";

import type { Context } from "./inspector";
import type { Library } from "./library";
import { store } from "./lib/store";
import { METRICS, type Metric, type Report, steps } from "./report";
import { COLORS, type Theme } from "./theme";

export interface DataTab {
  /** Draws the open view again: the packs, the worldview or the last answer changed. */
  render(): void;
  showCountry(code: string): void;
  showMap(metric: string | null): void;
  /** The plain map, every country, no filter. */
  reset(): void;
  readonly metric: string | null;
  /** the country whose card is open */
  readonly country: string | null;
}

export interface DataHost {
  ctx: Context;
  library: Library;
  report(): Report | null;
  view(): string;
  countryName(code: string): string;
  lastAnswer(): { lat: number; lon: number; result: Result } | null;
  /** Colours the countries, or stops */
  paint(fill: ((theme: Theme) => ExpressionSpecification) | null): void;
  fly(code: string): void;
  /** the colouring or the open country changed (the address keeps them) */
  changed(): void;
  /** packs were deleted from the cache: what the page made from them goes too */
  forgot(): void;
}

/** The packs "Remove fetched packs" deletes: those in the cache but the base packs. */
export const BASE = ["world-admin", "world", "world-water"];

export const VIEWS = [["coverage", "Coverage"], ["packs", "Packs"], ["sources", "Sources"], ["trace", "Trace"]] as const;
export type View = (typeof VIEWS)[number][0];

/** The tab's state: the view open, the colouring, the country whose card is open, the table's
 * filter, whether the names packs are listed, the bulk action being confirmed or under way; `version`
 * changes when what the views read (the packs, the report, the last answer) did. */
export interface DataState {
  version: number;
  open: View;
  metric: Metric | null;
  country: string | null;
  filter: string;
  allNames: boolean;
  confirming: "fetch" | "remove" | null;
  removing: boolean;
}

export const dataState = store<DataState>({
  version: 0,
  open: "coverage",
  metric: null,
  country: null,
  filter: "",
  allNames: false,
  confirming: null,
  removing: false,
});

/** What the tab reads, once setupData has run. */
export let dataHost: DataHost | null = null;

/** What the tab's controls do: set by setupData. */
export const dataActions = {
  show: (_view: View) => {},
  showMap: (_metric: string | null) => {},
  showCountry: (_code: string) => {},
  closeCountry: () => {},
  filter: (_text: string) => {},
  listNames: (_open: boolean) => {},
  load: (_pack: string) => {},
  ask: (_what: "fetch" | "remove" | null) => {},
  confirm: () => {},
};

/** Whether this Sandbox may use the share-alike packs: it refuses them otherwise. */
export const optedIn = (host: DataHost) => !Object.values(host.library.state.packs).some((p) => p.state === "refused");

/** A pack's state as the table shows it: "open" when the engine reads it. */
export const packState = (library: Library, name: string) => (library.open.includes(name) ? "open" : library.status(name).state);

export function setupData(host: DataHost): DataTab {
  dataHost = host;
  const get = () => dataState.get();

  const paint = () => {
    const report = host.report();
    const { metric } = get();
    if (!metric || !report) {
      host.paint(null);
      return;
    }
    const of = steps(report, metric, host.view(), optedIn(host));
    host.paint((theme) => {
      const c = COLORS[theme];
      const match: unknown[] = ["match", ["coalesce", ["get", "iso2"], ["get", "adm0_a3"], ""]];
      for (const [code, step] of of) match.push(code, c.ramp[step]);
      return (of.size ? [...match, c.none] : c.none) as ExpressionSpecification;
    });
  };
  const render = () => dataState.set({ version: get().version + 1 });

  /** Fetches every pack not here, or deletes every fetched one but the base packs. */
  const bulk = (what: DataState["confirming"]) => {
    dataState.set({ confirming: null });
    const { library } = host;
    const names = Object.entries(library.catalog);
    if (what === "fetch") {
      library.fetchAll(names.filter(([n, p]) => p.kind !== "names" && ["absent", "failed"].includes(packState(library, n))).map(([n]) => n));
    } else if (what === "remove") {
      dataState.set({ removing: true });
      const gone = names.filter(([n]) => !BASE.includes(n) && ["open", "ready"].includes(packState(library, n))).map(([n]) => n);
      void library.forget(gone).then(host.forgot, (error) => console.warn("placewise: could not remove packs", error)).finally(() => {
        dataState.set({ removing: false });
        tab.render();
      });
    }
  };

  dataActions.show = (open) => dataState.set({ open });
  dataActions.showMap = (id) => tab.showMap(id);
  dataActions.showCountry = (code) => {
    tab.showCountry(code);
    host.fly(code);
  };
  dataActions.closeCountry = () => {
    dataState.set({ country: null });
    host.changed();
  };
  dataActions.filter = (filter) => dataState.set({ filter });
  dataActions.listNames = (allNames) => dataState.set({ allNames });
  dataActions.load = (name) => {
    if (host.library.status(name).state === "failed") host.library.retry([name]);
    else host.library.ask(name);
  };
  dataActions.ask = (confirming) => dataState.set({ confirming });
  dataActions.confirm = () => bulk(get().confirming);

  const tab: DataTab = {
    render() {
      if (get().metric) paint();
      render();
    },
    showCountry(code) {
      dataState.set({ country: code, open: "coverage" });
      host.changed();
    },
    showMap(id) {
      dataState.set({ metric: METRICS.find((m) => m.id === id) ?? null, open: "coverage" });
      paint();
      host.changed();
    },
    reset() {
      dataState.set({ metric: null, country: null, filter: "" });
      paint();
      host.changed();
    },
    get country() {
      return get().country;
    },
    get metric() {
      return get().metric?.id ?? null;
    },
  };
  render(); // drawn now that there is a host
  return tab;
}
