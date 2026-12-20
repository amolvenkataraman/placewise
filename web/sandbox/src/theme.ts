// Light and dark: the system's, or the one chosen. The page's colours are CSS variables
// (style.css); the map's are in @placewise/map (colors.ts).

import type { Theme } from "@placewise/map";

export type { MapColors, Theme } from "@placewise/map";
export { COLORS } from "@placewise/map";

type Choice = Theme | "auto";

const KEY = "placewise-sandbox-theme";

/** Follows the system until a theme is chosen; `onChange` runs on every change. */
export function setupTheme(button: HTMLButtonElement, onChange: (theme: Theme) => void): () => Theme {
  const system = matchMedia("(prefers-color-scheme: dark)");
  const saved = localStorage.getItem(KEY);
  let choice: Choice = saved === "light" || saved === "dark" ? saved : "auto";
  const theme = (): Theme => (choice === "auto" ? (system.matches ? "dark" : "light") : choice);
  const apply = () => {
    document.documentElement.dataset.theme = theme();
    const next = theme() === "dark" ? "light" : "dark";
    button.title = `Switch to ${next}`;
    button.setAttribute("aria-label", `Switch to ${next} colours`);
    onChange(theme());
  };
  button.addEventListener("click", () => {
    choice = theme() === "dark" ? "light" : "dark";
    localStorage.setItem(KEY, choice);
    apply();
  });
  system.addEventListener("change", apply);
  document.documentElement.dataset.theme = theme();
  apply();
  return theme;
}
