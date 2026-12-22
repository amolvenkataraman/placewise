// The start screen (start.ts): what starting fetches, and the one button that agrees to it.

import { bytes } from "@placewise/map";
import { useEffect, useRef } from "react";

import { useStore } from "@/lib/store";
import { startActions, startState } from "@/start";

const TITLES: Record<string, string> = {
  "world-admin": "Borders, for a first picture",
  world: "The world: countries, states, cities",
  "world-water": "Seas, lakes and rivers",
};

export function StartScreen() {
  const { state, leaving } = useStore(startState);
  const button = useRef<HTMLButtonElement>(null);
  const shown = state !== null;
  useEffect(() => {
    if (shown) button.current?.focus();
  }, [shown]);
  const start = state?.start ?? [];
  const missing = start.filter((p) => !p.cached);
  const total = missing.reduce((sum, p) => sum + p.size, 0);
  const about = missing.some((p) => !p.exact) ? "about " : "";
  return (
    <div
      id="start-screen"
      className={leaving ? "leaving" : undefined}
      hidden={!shown}
      // the only button: keep the keyboard on the dialog
      onKeyDown={(event) => {
        if (event.key === "Tab") event.preventDefault();
      }}
    >
      {state && (
        <div className="start-card" role="dialog" aria-modal="true" aria-labelledby="start-title" aria-describedby="start-lead">
          <p className="brand">placewise</p>
          <h1 id="start-title">Explore the world, on your own machine</h1>
          <p id="start-lead" className="lead">
            {missing.length ? (
              <>
                The Sandbox needs map data: {about}
                <strong>{bytes(total)}</strong> now, and a few MB more for each region you zoom into. Nothing has been downloaded yet.
              </>
            ) : (
              "The map data is already here. More is fetched for each region you zoom into."
            )}
          </p>
          <table className="start-packs">
            <caption className="sr-only">What starting fetches</caption>
            <tbody>
              {start.map((p) => (
                <tr key={p.name}>
                  <th scope="row">{TITLES[p.name] ?? p.name}</th>
                  <td>{p.cached ? "already here" : `${p.exact ? "" : "~"}${bytes(p.size)}`}</td>
                </tr>
              ))}
              <tr className="later">
                <th scope="row">Later, from zoom 5: the countries in view</th>
                <td>2–7 MB each; Canada, India and the US 33–45 MB</td>
              </tr>
            </tbody>
          </table>
          <p className="muted">
            Kept in <code>{state.cache ?? ""}</code>, a temporary folder only you can read, which your system clears. Every pack is checked
            against its SHA-256.
          </p>
          <p id="start-error" className="error" role="alert">
            {state.error ?? ""}
          </p>
          <button type="button" id="start" ref={button} className="primary big" onClick={() => startActions.start()}>
            My network is unmetered, start
          </button>
        </div>
      )}
    </div>
  );
}
