// The Sandbox's page: the map, the rail of tabs and the drawer they open, the search box, the
// worldview picker. sandbox.ts runs it; the ids here are what it and the browser tests look for.
//
// Every panel is drawn from state sandbox.ts keeps (a store per part, lib/store.ts). What stays
// outside React: the maps themselves (MapLibre owns #map and #map-right, and compare.ts drags the
// divider between them), and a decision's text, which is markdown rendered by markdown.ts.

import { BarChart3, Layers, MapPin, Moon, Scale, Star, Sun, X } from "lucide-react";
import type { KeyboardEvent, ReactNode } from "react";

import { AreaMenu } from "@/components/AreaMenu";
import { AreaTools } from "@/components/AreaTools";
import { DataPanel } from "@/components/DataPanel";
import { Inspector } from "@/components/Inspector";
import { Decisions } from "@/components/Decisions";
import { LanguagePicker } from "@/components/LanguagePicker";
import { LayersPanel } from "@/components/LayersPanel";
import { Places } from "@/components/Places";
import { Progress } from "@/components/Progress";
import { Search } from "@/components/Search";
import { StartScreen } from "@/components/StartScreen";
import { Tip } from "@/components/Tip";
import { Tour } from "@/components/Tour";
import { Sides, WorldviewPickers } from "@/components/Worldviews";
import { useStore } from "@/lib/store";
import { drawerActions, drawerState, noticeState } from "@/pagestate";
import { startState } from "@/start";
import { tourActions } from "@/tour";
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
    <Inspector />
    <p>
      <button type="button" id="tour-start" onClick={() => tourActions.start()}>
        Take the tour
      </button>
    </p>
    <AreaTools />
  </>
);

const DATA = (
  <>
    <h1>Data</h1>
    <DataPanel />
  </>
);

const PLACES = (
  <>
    <h1>Places</h1>
    <p className="muted">Contested borders, names and oddities. Each opens its region and compares every view's answer.</p>
    <Places />
  </>
);

const DECISIONS = <Decisions />;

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
  const notice = useStore(noticeState);
  // nothing on the page is reachable while the start screen asks
  const start = useStore(startState);
  const asking = start.state !== null && !start.leaving;
  return (
    <>
      <a className="skip" href="#rail">
        Skip to the tabs
      </a>
      <div id="page" inert={asking}>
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
        <Sides />

        <header id="top">
          <Search />
        </header>

        <Rail />

        <Drawer />

        <Progress />
        <p id="first-paint" className="sketch" role="status" hidden={!notice.firstPaint}>
          Drawing the world…
        </p>

        <div id="views" role="group" aria-label="Worldview and language">
          <LanguagePicker />
          <WorldviewPickers />
        </div>

        <Tour />
        <p id="status" className="sr-only" role="status" aria-live="polite">
          {notice.status}
        </p>
        <p id="toast" role="alert" hidden={!notice.toastShown}>
          {notice.toast}
        </p>
      </div>
      <Tip />
      <AreaMenu />
      <StartScreen />
    </>
  );
}
