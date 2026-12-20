// The page's own state that React draws (App.tsx) and sandbox.ts changes: the tab open in the
// drawer, and the languages the map can name places in.

import { store } from "./lib/store";

export const TABS = ["explore", "layers", "data", "places", "decisions"] as const;

export const drawerState = store<{ tab: string | null }>({ tab: null });

/** What the rail's buttons do: set by sandbox.ts. */
export const drawerActions = {
  toggle: (_tab: string) => {},
  close: () => {},
};

type Option = [tag: string, label: string];

export const languageState = store<{ value: string; common: Option[]; more: Option[] }>({ value: "", common: [], more: [] });

/** What choosing a language does: set by sandbox.ts. */
export const languageActions = {
  choose: (_tag: string) => {},
};
