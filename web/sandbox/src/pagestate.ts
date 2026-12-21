// The page's own state that React draws (App.tsx) and sandbox.ts changes: the tab open in the
// drawer, the languages the map can name places in, the projection, the right-click menu, and the
// reset of every setting.

import { store } from "./lib/store";

export const TABS = ["explore", "layers", "data", "places", "decisions"] as const;

export const drawerState = store<{ tab: string | null }>({ tab: null });

/** What the rail's buttons do: set by sandbox.ts. */
export const drawerActions = {
  toggle: (_tab: string) => {},
  close: () => {},
};

type Option = [tag: string, label: string];

/** `value` a tag or a comma-separated list (route.ts); `browser` the browser's locale, when the common
 * languages don't have it. */
export const languageState = store<{ value: string; common: Option[]; more: Option[]; browser: Option | null }>({
  value: "",
  common: [],
  more: [],
  browser: null,
});

/** What choosing a language does: set by sandbox.ts. */
export const languageActions = {
  choose: (_tag: string) => {},
};

/** The map's projection (route.ts `proj`): `mercator` or `globe`. */
export const projectionState = store<{ value: string }>({ value: "mercator" });

/** What choosing a projection does: set by sandbox.ts. */
export const projectionActions = {
  choose: (_projection: string) => {},
};

/** An area under the pointer, as the right-click menu lists it. */
export interface MenuItem {
  name: string;
  kind: string;
  /** the one a left-click there opens */
  picked: boolean;
}

/** The right-click menu of the areas under the pointer (AreaMenu.tsx), at page pixels x, y. */
export const menuState = store<{ items: MenuItem[]; x: number; y: number }>({ items: [], x: 0, y: 0 });

/** What choosing in the menu does: set by sandbox.ts. */
export const menuActions = {
  choose: (_index: number) => {},
  close: () => menuState.set({ items: [] }),
};

/** Every view setting back to its default: set by sandbox.ts. */
export const settingsActions = {
  resetAll: () => {},
};
