// Light and dark: the system's, or the one chosen. The page's colours are CSS variables
// (index.css); the map's are in @placewise/map (colors.ts).

import type { Theme } from "@placewise/map";
import { store } from "./lib/store";

export type { MapColors, Theme } from "@placewise/map";
export { COLORS } from "@placewise/map";

type Choice = Theme | "auto";

const KEY = "placewise-sandbox-theme";

export const themeState = store<{ theme: Theme }>({ theme: "light" });

/** What the theme button does: set by setupTheme. */
export const themeActions = {
  toggle: () => {},
  /** back to the system's */
  reset: () => {},
};

/** Follows the system until a theme is chosen; `onChange` runs on every change. */
export function setupTheme(onChange: (theme: Theme) => void): () => Theme {
  const system = matchMedia("(prefers-color-scheme: dark)");
  const saved = localStorage.getItem(KEY);
  let choice: Choice = saved === "light" || saved === "dark" ? saved : "auto";
  const theme = (): Theme => (choice === "auto" ? (system.matches ? "dark" : "light") : choice);
  const apply = () => {
    document.documentElement.dataset.theme = theme();
    themeState.set({ theme: theme() });
    onChange(theme());
  };
  themeActions.toggle = () => {
    choice = theme() === "dark" ? "light" : "dark";
    localStorage.setItem(KEY, choice);
    apply();
  };
  themeActions.reset = () => {
    choice = "auto";
    localStorage.removeItem(KEY);
    apply();
  };
  system.addEventListener("change", apply);
  apply();
  return theme;
}
