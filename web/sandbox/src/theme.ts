// Light and dark: the system's, or the one chosen. The page's colours are CSS variables
// (style.css); the map's are here, since MapLibre can't read them.

export type Theme = "light" | "dark";
type Choice = Theme | "auto";

export interface MapColors {
  sea: string;
  land: string;
  water: string;
  border: string;
  admin1: string;
  admin2: string;
  locality: string;
  localityFill: string;
  park: string;
  parkLine: string;
  postal: string;
  timezone: string;
  region: string;
  point: string;
  airport: string;
  notable: string;
  pointRing: string;
  /** disputed areas the worldview answers as de facto, and those it answers otherwise */
  agree: string;
  differ: string;
  /** hover and the open area */
  accent: string;
  label: string;
  labelStrong: string;
  labelWater: string;
  halo: string;
  /** the data views' steps, few to many (validated against each surface), and no data */
  ramp: [string, string, string, string];
  none: string;
}

export const COLORS: Record<Theme, MapColors> = {
  light: {
    sea: "#cfe1ee", land: "#f8f7f3", water: "#b3d0e6", border: "#77716a", admin1: "#a39c90", admin2: "#c4bdb1",
    locality: "#cfa27c", localityFill: "#efd9c3", park: "#9fcf93", parkLine: "#6ba55d", postal: "#9a6fb0",
    timezone: "#b9802c", region: "#5f86b5", point: "#55504a", airport: "#2370cd", notable: "#7a4fa0", pointRing: "#ffffff",
    agree: "#7c8590", differ: "#d9581a", accent: "#2370cd",
    label: "#4c4740", labelStrong: "#26231f", labelWater: "#3a6890", halo: "rgba(255,255,255,0.92)",
    ramp: ["#84b9f3", "#338ced", "#2370cd", "#0e3d7e"], none: "#dedcd6",
  },
  dark: {
    sea: "#10202e", land: "#24282d", water: "#1a3950", border: "#8b9299", admin1: "#656c74", admin2: "#474d54",
    locality: "#9a7452", localityFill: "#5a4430", park: "#2f5d36", parkLine: "#4d8a52", postal: "#a685bd",
    timezone: "#c9913f", region: "#7398c4", point: "#c3c0ba", airport: "#6aabf1", notable: "#b593d6", pointRing: "#191919",
    agree: "#8e98a4", differ: "#f47230", accent: "#6aabf1",
    label: "#bdbab4", labelStrong: "#efeeeb", labelWater: "#7fb0d6", halo: "rgba(20,23,27,0.92)",
    ramp: ["#1757ac", "#338ced", "#84b9f3", "#cce3fd"], none: "#33373c",
  },
};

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
