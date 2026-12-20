// The start screen: what will be fetched, from where to where, and the user's agreement. Nothing is
// downloaded before it. The browser remembers the answer; packs already in the folder cost nothing.

import type { SandboxState } from "./api";
import { escapeHtml } from "./markdown";
import { bytes } from "@placewise/map";

const KEY = "placewise-sandbox-agreed";
const TITLES: Record<string, string> = {
  "world-admin": "Borders, for a first picture",
  world: "The world: countries, states, cities",
  "world-water": "Seas, lakes and rivers",
};

export const agreed = () => localStorage.getItem(KEY) === "yes";

/** Shows the screen and resolves once the user starts. */
export function askToStart(root: HTMLElement, state: SandboxState): Promise<void> {
  const start = state.start ?? [];
  const missing = start.filter((p) => !p.cached);
  const total = missing.reduce((sum, p) => sum + p.size, 0);
  const about = missing.some((p) => !p.exact) ? "about " : "";
  root.innerHTML = `<div class="start-card" role="dialog" aria-modal="true" aria-labelledby="start-title" aria-describedby="start-lead">
      <p class="brand">placewise</p>
      <h1 id="start-title">Explore the world, on your own machine</h1>
      <p id="start-lead" class="lead">${
        missing.length
          ? `The Sandbox needs map data: ${about}<strong>${bytes(total)}</strong> now, and a few MB more for each region you zoom into. Nothing has been downloaded yet.`
          : "The map data is already here. More is fetched for each region you zoom into."
      }</p>
      <table class="start-packs"><caption class="sr-only">What starting fetches</caption><tbody>${start
        .map((p) => `<tr><th scope="row">${escapeHtml(TITLES[p.name] ?? p.name)}</th><td>${p.cached ? "already here" : `${p.exact ? "" : "~"}${bytes(p.size)}`}</td></tr>`)
        .join("")}
        <tr class="later"><th scope="row">Later, from zoom 5: the countries in view</th><td>2–7 MB each; Canada, India and the US 33–45 MB</td></tr></tbody></table>
      <p class="muted">Kept in <code>${escapeHtml(state.cache ?? "")}</code>, a temporary folder only you can read, which your system clears.
        Every pack is checked against its SHA-256.</p>
      <p id="start-error" class="error" role="alert">${state.error ? escapeHtml(state.error) : ""}</p>
      <button type="button" id="start" class="primary big">My network is unmetered, start</button>
    </div>`;
  root.hidden = false;
  const button = root.querySelector<HTMLButtonElement>("#start")!;
  button.focus();
  return new Promise((resolve) => {
    // the only button: keep the keyboard on the dialog
    root.addEventListener("keydown", (event) => {
      if (event.key === "Tab") event.preventDefault();
    });
    button.addEventListener("click", () => {
      localStorage.setItem(KEY, "yes");
      root.classList.add("leaving");
      setTimeout(() => {
        root.hidden = true;
        root.innerHTML = "";
      }, matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 250);
      resolve();
    });
  });
}
