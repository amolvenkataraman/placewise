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

/** The page's spoken status, the toast over the map, and the sketch shown while the world is drawn. */
export const noticeState = store<{ status: string; toast: string; toastShown: boolean; firstPaint: boolean }>({
  status: "Loading…",
  toast: "",
  toastShown: false,
  firstPaint: false,
});

let toastTimer: ReturnType<typeof setTimeout> | undefined;
/** Shows `text` over the map for a while. */
export function toast(text: string) {
  noticeState.set({ toast: text, toastShown: true });
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => noticeState.set({ toastShown: false }), 8000);
}

/** A worldview as the pickers offer it: its code, its short name and its full one. */
export interface ViewOption {
  code: string;
  short: string;
  full: string;
}

/** The worldview the map shows (`wv`) and the language list of the address (`lang`, route.ts), the
 * views offered, and the comparison: whether it is on and the view right of the divider. */
export const worldviewState = store<{ wv: string; lang: string | undefined; options: ViewOption[]; comparing: boolean; right: string }>({
  wv: "de_facto",
  lang: undefined,
  options: [],
  comparing: false,
  right: "",
});

/** What the pickers and the Compare button do: set by sandbox.ts. */
export const worldviewActions = {
  choose: (_wv: string) => {},
  chooseRight: (_wv: string) => {},
  toggleCompare: () => {},
};

/** The tool drawing an area (`box`, `polygon` or none) and the hint under the buttons. */
export const drawState = store<{ mode: "box" | "polygon" | null; hint: string }>({ mode: null, hint: "" });

/** What the area buttons do: set by sandbox.ts. */
export const drawActions = {
  start: (_mode: "box" | "polygon") => {},
  view: () => {},
  clear: () => {},
};
