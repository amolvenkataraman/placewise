// The Sandbox's page: the map, the rail of tabs and the drawer they open, the search box, the
// worldview picker. sandbox.ts runs it; the ids here are what it and the browser tests look for.
//
// What sandbox.ts still writes itself (the card, the Data tab, the decisions) sits in elements
// React draws once: their contents are constants, so React never draws them again.

import { BarChart3, Layers, MapPin, Moon, Scale, Star, Sun, X } from "lucide-react";
import type { KeyboardEvent, ReactNode } from "react";

import { AreaMenu } from "@/components/AreaMenu";
import { LanguagePicker } from "@/components/LanguagePicker";
import { LayersPanel } from "@/components/LayersPanel";
import { useStore } from "@/lib/store";
import { drawerActions, drawerState } from "@/pagestate";
import { themeActions, themeState } from "@/theme";

const TAB_BUTTONS = [
  { id: "explore", title: "Explore", icon: MapPin },
  { id: "layers", title: "Layers", icon: Layers },
  { id: "data", title: "Data", icon: BarChart3 },
  { id: "places", title: "Places", icon: Star },
  { id: "decisions", title: "Decisions", icon: Scale },
] as const;

/** Arrow keys move between the rail's buttons. */
function railKeys(event: KeyboardEvent<HTMLElement>) {
  const all = [...event.currentTarget.querySelectorAll<HTMLButtonElement>("button")];
  const i = all.indexOf(event.target as HTMLButtonElement);
  const step = ({ ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 } as Record<string, number>)[event.key];
  if (i < 0 || !step) return;
  event.preventDefault();
  all[(i + step + all.length) % all.length].focus();
}

function Rail() {
  const { tab } = useStore(drawerState);
  const { theme } = useStore(themeState);
  const next = theme === "dark" ? "light" : "dark";
  return (
    <nav id="rail" aria-label="Panels" tabIndex={-1} onKeyDown={railKeys}>
      {TAB_BUTTONS.map(({ id, title, icon: Icon }) => (
        <button
          key={id}
          type="button"
          id={`tab-${id}`}
          aria-controls={`panel-${id}`}
          aria-expanded={tab === id}
          onClick={() => drawerActions.toggle(id)}
        >
          <Icon aria-hidden="true" />
          <span>{title}</span>
        </button>
      ))}
      <span className="grow" />
      <button type="button" id="theme" title={`Switch to ${next}`} aria-label={`Switch to ${next} colours`} onClick={() => themeActions.toggle()}>
        {theme === "dark" ? <Sun aria-hidden="true" /> : <Moon aria-hidden="true" />}
        <span>Theme</span>
      </button>
    </nav>
  );
}

function Panel({ tab, open, children }: { tab: string; open: string | null; children: ReactNode }) {
  return (
    <section id={`panel-${tab}`} aria-labelledby={`tab-${tab}`} hidden={open !== tab}>
      {children}
    </section>
  );
}

const EXPLORE = (
  <>
    <div id="inspector" aria-live="polite">
      <h1>placewise Sandbox</h1>
      <p>Every place on this map, and every answer about it, comes from placewise packs on your own machine.</p>
      <ul className="hints">
        <li>
          <strong>Click</strong> an area to zoom to it and open its card.
        </li>
        <li>
          <strong>Double-click</strong> to resolve the exact point: every field, its source, and how each worldview
          answers.
        </li>
        <li>
          <strong>Right-click</strong> where areas lie on each other to choose one.
        </li>
        <li>
          <strong>Zoom in</strong> and the detail of the countries in view loads by itself.
        </li>
        <li>
          Pick a <strong>worldview</strong> at the bottom right, or compare two.
        </li>
      </ul>
    </div>
    <p>
      <button type="button" id="tour-start">
        Take the tour
      </button>
    </p>
    <details className="area-tools-box">
      <summary>Look up a whole area</summary>
      <div className="area-tools" role="group" aria-label="Area lookup">
        <button type="button" id="draw-box" aria-pressed="false" title="Press and drag on the map: the answer for the whole box">
          Draw box
        </button>
        <button
          type="button"
          id="draw-polygon"
          aria-pressed="false"
          title="Click each vertex; double-click, Enter or the first vertex closes it; Backspace takes one back; Escape stops"
        >
          Draw polygon
        </button>
        <button type="button" id="area-view" title="The answer for the area the map shows">
          Area of the view
        </button>
        <button type="button" id="area-clear" title="Clear the area">
          Clear
        </button>
        <span id="draw-hint" className="muted" role="status" aria-live="polite" />
      </div>
    </details>
  </>
);

const DATA = (
  <>
    <h1>Data</h1>
    <div id="data" />
  </>
);

const PLACES = (
  <>
    <h1>Places</h1>
    <p className="muted">Contested borders, names and oddities. Each opens its region and compares every view's answer.</p>
    <div id="quicklinks" />
  </>
);

const DECISIONS = (
  <>
    <section id="entry" hidden>
      <nav className="entry-nav" aria-label="Decision navigation">
        <button type="button" id="prev" title="Previous entry (p)">
          ← Prev
        </button>
        <button type="button" id="to-list">
          All decisions
        </button>
        <span id="position" />
        <button type="button" id="next" title="Next entry (n)">
          Next →
        </button>
      </nav>
      <h2 id="entry-title" />
      <p id="entry-meta" />
      <div className="scroll">
        <table id="views-table">
          <caption>The focus point looked up live under each view</caption>
          <thead>
            <tr>
              <th scope="col">View</th>
              <th scope="col">Register's label</th>
              <th scope="col">Label</th>
              <th scope="col">Country</th>
              <th scope="col">Admin-1</th>
              <th scope="col">Disputed</th>
            </tr>
          </thead>
          <tbody />
        </table>
      </div>
      <details id="entry-deps-box" open>
        <summary>Depends on</summary>
        <p id="entry-approval" className="muted" />
        <ul id="entry-deps" />
      </details>
      <article id="entry-body" className="markdown" />
    </section>
    <section id="decisions">
      <h1>Decisions</h1>
      <p id="decisions-count" className="muted" />
      <ol id="decision-list" />
    </section>
  </>
);

const LAYERS = <LayersPanel />;

function Drawer() {
  const { tab } = useStore(drawerState);
  return (
    <aside id="drawer" aria-label="Sandbox panel" hidden={tab === null}>
      <button type="button" id="drawer-close" aria-label="Close the panel" title="Close (Escape)" onClick={() => drawerActions.close()}>
        <X aria-hidden="true" />
      </button>
      <Panel tab="explore" open={tab}>
        {EXPLORE}
      </Panel>
      <Panel tab="layers" open={tab}>
        {LAYERS}
      </Panel>
      <Panel tab="data" open={tab}>
        {DATA}
      </Panel>
      <Panel tab="places" open={tab}>
        {PLACES}
      </Panel>
      <Panel tab="decisions" open={tab}>
        {DECISIONS}
      </Panel>
    </aside>
  );
}

export function App() {
  return (
    <>
      <a className="skip" href="#rail">
        Skip to the tabs
      </a>
      <div id="page">
        <div
          id="map"
          role="region"
          aria-label="Map. Click an area to open it, double-click to resolve a point. Arrow keys pan, plus and minus zoom, Enter resolves the point at the centre"
        />
        <div id="map-right" role="region" aria-label="The map under the second worldview" hidden />
        <div
          id="divider"
          role="slider"
          tabIndex={0}
          aria-label="Divider between the two worldviews"
          aria-orientation="horizontal"
          aria-valuemin={5}
          aria-valuemax={95}
          aria-valuenow={50}
          hidden
        >
          <span aria-hidden="true">⇹</span>
        </div>
        <p id="side-left" className="side" hidden />
        <p id="side-right" className="side" hidden />

        <header id="top">
          <div className="search">
            <label htmlFor="search" className="sr-only">
              Search places
            </label>
            <input
              id="search"
              type="search"
              placeholder="Search places"
              autoComplete="off"
              role="combobox"
              aria-autocomplete="list"
              aria-expanded="false"
              aria-controls="suggestions"
            />
            <kbd aria-hidden="true">/</kbd>
            <ul id="suggestions" role="listbox" aria-label="Suggestions" hidden />
          </div>
        </header>

        <Rail />

        <Drawer />

        <ul id="progress" aria-label="Packs loading" />
        <p id="progress-live" className="sr-only" role="status" aria-live="polite" />
        <p id="first-paint" className="sketch" role="status" hidden>
          Drawing the world…
        </p>

        <div id="views" role="group" aria-label="Worldview and language">
          <LanguagePicker />
          <label className="view-pick">
            <span id="worldview-label">Worldview</span>
            <select id="worldview" title="Who answers where borders are disputed" />
          </label>
          <label className="view-pick" id="right-pick" hidden>
            <span>Right</span>
            <select id="worldview-right" title="The worldview right of the divider" />
          </label>
          <button type="button" id="compare-toggle" aria-pressed="false" title="Show two worldviews side by side">
            Compare
          </button>
        </div>

        <div id="tour" role="dialog" aria-labelledby="tour-title" hidden />
        <p id="status" className="sr-only" role="status" aria-live="polite">
          Loading…
        </p>
        <p id="toast" role="alert" hidden />
      </div>
      <div id="tip" role="presentation" hidden />
      <AreaMenu />
      <div id="start-screen" hidden />
    </>
  );
}
