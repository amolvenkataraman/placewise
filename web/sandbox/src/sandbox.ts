// The placewise Sandbox (#26): a full-window MapLibre map of the packs, drawn from vector tiles the
// wasm engine makes in a Worker (docs/sandbox.md, "How it works"). App.tsx draws the page; this
// runs it, once the page is drawn (main.tsx). Around the map:
//
// - a start screen: nothing is downloaded before the user agrees (start.ts);
// - packs that load as the map moves and join the engine without a reload (library.ts, packs.ts);
// - a click opens an area's card, a double-click resolves the exact point (gestures.ts, card.ts,
//   inspector.ts), a drawn box or polygon is answered as a whole (draw.ts);
// - worldviews, and two of them side by side (compare.ts);
// - a drawer with five tabs: Explore, Layers, Data (data.ts), Places and Decisions (decisions.ts).
//
// The hash is the page's state (route.ts): #decision=<id>, #ql=<quick-link>, #lat=..&lon=..&z=..
// with the point or card open (&pin=, &card=), #area=<box or polygon>; with any of them the tab,
// the Data tab's colours, the projection, &wv=<view>, &vs=<compared view> and &lang=<language>.

import * as maplibregl from "maplibre-gl";
import type { Result } from "placewise";

import { type SandboxState, getState } from "./api";
import { kindOf, showCard } from "./card";
import { layerActions } from "./layerpanel";
import { imageryActions } from "./imagerypanel";
import { setupCompare } from "./compare";
import { setupData } from "./data";
import { type Register, loadRegister, renderEntry, renderList } from "./decisions";
import { type Drawn, setupDraw } from "@placewise/map";
import { pageEngine } from "@placewise/map";
import { type Box, width } from "@placewise/map";
import { setupGestures } from "./gestures";
import { type Context, inspect, inspectArea, viewName } from "./inspector";
import { setupImagery } from "./imagerypanel";
import { setupLayerPanel } from "./layerpanel";
import { VIEWS, role, sourceId } from "@placewise/map";
import { createLibrary } from "./library";
import { type MapArea, MapView, type Projection, isLabel, serveTiles } from "@placewise/map";
import type { TileCache } from "@placewise/map";
import { escapeHtml } from "./markdown";
import { flushSync } from "react-dom";
import { AHEAD_ZOOMS, COUNTRY_ZOOM, isRegional, languageName, packTitle } from "@placewise/map";
import {
  drawerActions,
  drawerState,
  languageActions,
  languageState,
  menuActions,
  menuState,
  projectionActions,
  projectionState,
  settingsActions,
} from "./pagestate";
import { renderProgress } from "./progress";
import { ALL as QUICKLINKS, GROUPS, quickHash } from "./quicklinks";
import { METRICS, type Report, loadReport, underView } from "./report";
import { DE_FACTO, LOCAL, type Route, formatArea, formatHash, parseArea, parseHash } from "./route";
import { setupSearch } from "./search";
import { agreed, askToStart } from "./start";
import { setupTheme, themeActions } from "./theme";
import { setupTour } from "./tour";

const $ = <T extends HTMLElement>(selector: string) => document.querySelector<T>(selector)!;
const params = new URLSearchParams(location.search);
const engine = pageEngine(params.get("engine"));
const status = $("#status");
const inspector = $("#inspector");
const drawer = $("#drawer");
const viewSelect = $<HTMLSelectElement>("#worldview");
const rightSelect = $<HTMLSelectElement>("#worldview-right");
const listSection = $("#decisions");
const list = $("#decision-list");
const entrySection = $("#entry");

/** What the page measures (UC4, docs/use-cases.md), read by scripts/uc4.mjs and the tests. */
const metrics = {
  startedMs: performance.now(),
  firstIdleMs: -1,
  firstLookupMs: -1,
  /** of which the engine's own time (the rest is the queue: tiles being made) */
  firstLookupEngineMs: -1,
  tiles: 0,
  tileMs: 0,
  labelTiles: 0,
  /** tiles the page's own cache answered, without the engine (tilecache.ts) */
  cached: 0,
  remade: { geometry: 0, labels: 0 },
  /** the page's tile cache: what each tier holds */
  get tileCache() {
    return tileCache?.tiers;
  },
  switchMs: [] as number[],
  engine: "starting",
  /** the packs the engine answers from, and how often they changed */
  open: [] as string[],
  generation: 0,
  /** the engine's time on the calls of each kind */
  engineMs: engine.totalMs,
  /** its memory, and how often its worker was replaced to give some back (engine.ts) */
  get heldMb() {
    return engine.heldMb;
  },
  get replaced() {
    return engine.replaced;
  },
};
(window as unknown as { __sandbox: typeof metrics }).__sandbox = metrics;
let tileCache: TileCache | null = null;

const COMMON_LANGUAGES = [
  "en", "ar", "bn", "zh-Hans", "zh-Hant", "nl", "fr", "de", "el", "he", "hi", "id", "it", "ja", "ko", "fa", "pl", "pt", "ru", "es",
  "sv", "ta", "th", "tr", "uk", "ur", "vi",
];
const phone = matchMedia("(max-width: 720px)");

let toastTimer: ReturnType<typeof setTimeout> | undefined;
function toast(text: string) {
  const el = $("#toast");
  el.textContent = text;
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (el.hidden = true), 8000);
}

/** The rail's buttons open the drawer on their panel, and close it again (App.tsx draws them). */
function setupDrawer(onShow: (tab: string | null) => void) {
  const button = (name: string) => $<HTMLButtonElement>(`#tab-${name}`);
  let from: HTMLElement | null = null;
  const open = () => drawerState.get().tab;
  const show = (name: string | null) => {
    if (name === open()) return;
    if (!open()) from = document.activeElement as HTMLElement | null;
    // drawn now: what called this reads the drawer next
    flushSync(() => drawerState.set({ tab: name }));
    document.body.classList.toggle("drawer-open", name !== null);
    if (name) drawer.scrollTop = 0;
    onShow(name);
  };
  const close = () => {
    const inside = drawer.contains(document.activeElement);
    const was = open();
    show(null);
    if (inside) (from?.isConnected && from !== document.body ? from : was ? button(was) : null)?.focus();
  };
  drawerActions.toggle = (name) => show(open() === name ? null : name);
  drawerActions.close = close;
  return {
    show,
    close,
    get open() {
      return open();
    },
  };
}

async function main() {
  let route = parseHash(location.hash);
  const lang = () => route.lang ?? LOCAL;
  /** What the address keeps with any route: the tab, the Data tab's view, the projection. */
  const ui: Pick<Route, "tab" | "color" | "country" | "proj"> = { tab: route.tab, color: route.color, country: route.country, proj: route.proj };
  const keepUi = (patch: typeof ui) => {
    Object.assign(ui, patch);
    setRoute(route);
  };
  const views: MapView[] = [];
  const theme = setupTheme((t) => views.forEach((v) => v.setTheme(t)));
  const drawerTabs = setupDrawer((tab) => {
    if (tab === "data") data.render();
    keepUi({ tab: tab ?? undefined });
  });
  let projection: Projection = route.proj === "globe" ? "globe" : "mercator";
  projectionState.set({ value: projection });
  projectionActions.choose = (value) => {
    projection = value === "globe" ? "globe" : "mercator";
    projectionState.set({ value: projection });
    for (const v of views) v.setProjection(projection);
    keepUi({ proj: projection === "mercator" ? undefined : projection });
  };
  const showTab = (name: string) => drawerTabs.show(name);

  const panel = setupLayerPanel(() => {
    for (const v of views) v.refreshVisibility();
    renderLayers();
    wish();
  });
  const imagery = setupImagery((id, key) => views.forEach((v) => v.setImagery(id, key)));
  const makeMap = (container: HTMLElement, view: string, label: string, at: { center: [number, number]; zoom: number }) => {
    const made = new MapView({ container, ...at, view, lang: lang(), theme: theme(), label, shown: panel.shown, projection });
    views.push(made);
    void made.ready.then(() => {
      if (imagery.chosen) made.setImagery(imagery.chosen.id, imagery.chosen.key);
    });
    return made;
  };
  const firstQuick = route.ql ? QUICKLINKS.find((l) => l.name === route.ql) : undefined;
  tileCache = serveTiles(engine, metrics);
  const main = makeMap($("#map"), route.wv, "Map", {
    center: [firstQuick?.lon ?? route.lon ?? route.pin?.[1] ?? 12, firstQuick?.lat ?? route.lat ?? route.pin?.[0] ?? 24],
    zoom: firstQuick?.z ?? route.z ?? (phone.matches ? 1.05 : 1.9),
  });
  const { map } = main;
  (window as unknown as { __map: maplibregl.Map }).__map = map;
  map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
  map.addControl(new maplibregl.ScaleControl(), "bottom-left");
  map.addControl(new maplibregl.AttributionControl({ compact: true, customAttribution: "Data: placewise packs" }), "bottom-left");
  const marker = new maplibregl.Marker({ color: "#d9581a" });

  // --- the packs ---------------------------------------------------------------------------------

  let report: Report | null = null;
  const regionNames = new Intl.DisplayNames(["en"], { type: "region", fallback: "code" });
  const countryName = (code: string): string => {
    const known = report?.countries[code]?.name;
    if (known) return known;
    try {
      return regionNames.of(code) ?? code;
    } catch {
      return code;
    }
  };
  const state = await getState().catch(
    (): SandboxState => ({ mode: "local", started: true, release: null, error: null, packs: {} }),
  );
  let answeredCountry: string[] = []; // the country of the open answer: its pack is wanted at any zoom
  const ctx: Context = {
    engine,
    sources: {},
    layerSources: {},
    register: null,
    answered(lat, lon, result) {
      last = { lat, lon, result };
      const code = (result.country as { codes?: Record<string, string> } | null)?.codes?.iso2;
      answeredCountry = code ? [code] : [];
      wish();
      if (drawerTabs.open === "data") data.render();
    },
  };
  let last: { lat: number; lon: number; result: Result } | null = null;

  const wish = () => {
    const zoom = map.getZoom();
    library.wish({
      zoom,
      countries: zoom >= COUNTRY_ZOOM - AHEAD_ZOOMS ? main.countriesInView() : [], // for packs fetched ahead too
      always: answeredCountry,
      parks: panel.group("park"),
      postal: panel.group("postal"),
      towns: panel.group("town"),
      notable: panel.group("notable"),
      language: lang(),
    });
  };
  const title = (name: string) => packTitle(name, library.catalog[name], countryName);
  const library = createLibrary(engine, state, (what) => {
    if (what === "packs") void packsChanged();
    else if (drawerTabs.open === "data") data.render();
    renderProgress($("#progress"), $("#progress-live"), library, title);
    fillLanguages();
  });
  $("#progress").addEventListener("click", (event) => {
    const name = (event.target as HTMLElement).closest<HTMLElement>("[data-retry]")?.dataset.retry;
    if (name !== undefined) library.retry(name ? [name] : []);
  });

  const renderLayers = () => {
    const names = library.open.filter((n) => library.catalog[n]?.kind === "names").length;
    const note =
      engine.kind !== "wasm" ? `No layers: the wasm engine didn't start (${engine.kind}).`
      : names ? `${names} names pack${names > 1 ? "s" : ""} open: they name places in the language chosen at the bottom right.` : "";
    panel.render(main.layers, (pack) => (ctx.layerSources[pack] ?? []).map((s) => ctx.sources[s]?.licence ?? ""), note);
  };

  /** The engine's packs changed: draw their layers, and answer again what they may answer better. */
  const packsChanged = async () => {
    ctx.sources = library.index.sources ?? {};
    const layerSources: Record<string, string[]> = {};
    for (const p of library.index.packs) {
      layerSources[p.name] = p.sources ?? [];
      for (const [layer, ids] of Object.entries(p.layer_sources ?? {})) layerSources[`${p.name}/${layer}`] = ids;
    }
    ctx.layerSources = layerSources;
    const generation = library.generation;
    const layers = await engine.tileLayers();
    if (generation !== library.generation) return; // another pack joined meanwhile
    metrics.open = [...library.open];
    if (generation !== metrics.generation) tileCache?.drop(isLabel); // a names pack names them anew
    metrics.generation = generation;
    for (const v of views) {
      await v.ready;
      v.setLayers(layers);
    }
    if (layers.length && metrics.firstIdleMs < 0) {
      map.once("idle", () => {
        if (metrics.firstIdleMs < 0) metrics.firstIdleMs = performance.now() - metrics.startedMs;
      });
      const borders = main.layers.find((l) => role(l) === "land");
      const painted = () => {
        if (borders && map.getSource(sourceId(borders.key)) && !map.isSourceLoaded(sourceId(borders.key))) return;
        $("#first-paint").hidden = true;
        map.off("render", painted);
      };
      map.on("render", painted);
    }
    renderLayers();
    renderProgress($("#progress"), $("#progress-live"), library, title);
    data.render();
    status.textContent = `${library.open.length} packs open; engine: ${engine.kind}; ${layers.length} layers drawn.`;
    if (!report) void readReport();
    firstPacks();
    if (route.decision && !entrySection.hidden && !library.open.some((n) => isRegional(library.catalog[n]))) refreshEntry();
    await refreshAnswer();
  };
  let firstPacks: () => void = () => {};
  const packsOpen = new Promise<void>((resolve) => (firstPacks = resolve));
  const readReport = async () => {
    report ??= await loadReport().catch(() => null);
    // the colours and the country the address asked for, now that there is a report
    if (report && ui.color && !data.metric) data.showMap(ui.color);
    if (report && ui.country && !data.country) data.showCountry(ui.country);
    data.render();
  };

  let languagesFor = "";
  const fillLanguages = () => {
    const tags = new Set<string>();
    for (const p of Object.values(library.catalog)) if (p.kind === "names") for (const t of p.languages) if (/^[a-z]{2,3}(-[A-Za-z0-9]+)*$/.test(t)) tags.add(t);
    for (const t of COMMON_LANGUAGES) tags.delete(t);
    if (route.lang && !route.lang.includes(",") && !COMMON_LANGUAGES.includes(route.lang)) tags.add(route.lang);
    const key = [...tags].join();
    if (key === languagesFor && languageState.get().common.length) return;
    languagesFor = key;
    // the browser's locale (en-CA, pt-BR): its own option unless a common language is that tag
    const mine = navigator.languages?.[0] ?? navigator.language ?? "";
    const own = /^[a-z]{2,3}(-[A-Za-z0-9]+)*$/.test(mine) ? mine : "";
    tags.delete(own);
    const option = (t: string): [string, string] => [
      t,
      t === LOCAL ? "Local languages" : t === own ? `${languageName(t)} (your browser's)` : languageName(t),
    ];
    languageState.set({
      common: [option(LOCAL), ...COMMON_LANGUAGES.map(option)],
      more: [...tags].map(option).sort((a, b) => a[1].localeCompare(b[1])),
      browser: own && !COMMON_LANGUAGES.includes(own) ? option(own) : null,
      value: lang(),
    });
  };

  // --- what is open: a card, a point, an area, an entry ---------------------------------------------

  type Subject =
    | { kind: "point"; lat: number; lon: number; title: string | null }
    | { kind: "card"; area: MapArea; lat: number; lon: number; others: MapArea[] }
    | { kind: "area"; text: string };
  let subject: Subject | null = null;
  let inspecting = 0;

  const draw = { tool: null as ReturnType<typeof setupDraw> | null };
  const drawHint = $("#draw-hint");
  const drawButtons = { box: $<HTMLButtonElement>("#draw-box"), polygon: $<HTMLButtonElement>("#draw-polygon") };

  /** Writes `next` to the URL without reacting to it (the page is already showing it), with the
   * settings any route keeps. */
  const setRoute = (next: Route) => {
    route = { ...next, ...ui };
    const hash = formatHash(route);
    if (hash !== location.hash) history.replaceState(null, "", hash === "#" ? location.pathname + location.search : hash);
  };
  /** The pin the address asked for, while it waits for its area to be drawn. */
  let pending: Route | null = null;
  /** The open point or card, as the address has it. */
  const pinned = (): Pick<Route, "pin" | "name" | "card"> => {
    if (subject?.kind === "point") return { pin: [subject.lat, subject.lon], name: subject.title ?? undefined };
    if (subject?.kind === "card") return { pin: [subject.lat, subject.lon], card: subject.area.id };
    return !subject && pending ? { pin: pending.pin, name: pending.name, card: pending.card } : {};
  };
  /** The route of the map's place and what is open there, with the views and the language kept. */
  const placeRoute = (): Route => {
    const c = map.getCenter().wrap();
    return { lat: c.lat, lon: c.lng, z: map.getZoom(), ...pinned(), wv: route.wv, vs: route.vs, lang: route.lang };
  };
  const still = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

  /** What the drawer covers of the map, in pixels. */
  const covered = () => {
    const open = !drawer.hidden;
    return phone.matches
      ? { left: 16, right: 16, top: 70, bottom: (open ? drawer.offsetHeight : 0) + 130 }
      : { left: (open ? drawer.offsetLeft + drawer.offsetWidth : 80) + 24, right: 70, top: 76, bottom: 80 };
  };
  const flyToPoint = (lat: number, lon: number, zoom: number, duration = 900) => {
    const c = covered();
    map.flyTo({ center: [lon, lat], zoom, offset: [(c.left - c.right) / 2, (c.top - c.bottom) / 2], essential: true, duration: still() ? 0 : duration });
  };
  /** Moves the map when the drawer hides a point. */
  const reveal = (lat: number, lon: number) => {
    const c = covered();
    const at = map.project([lon, lat]);
    const { clientWidth: w, clientHeight: h } = map.getCanvas();
    if (at.x < c.left || at.x > w - c.right || at.y < c.top || at.y > h - c.bottom) flyToPoint(lat, lon, map.getZoom(), 500);
  };
  /** Closes what is open: its answer, its outline and its marker. */
  const clearSubject = () => {
    subject = null;
    pending = null;
    inspecting++;
    marker.remove();
    draw.tool?.show(null);
    for (const v of views) v.mark(null);
    inspector.innerHTML = '<p class="muted">Click an area, double-click a point, or draw a box or a polygon.</p>';
    delete inspector.dataset.state;
    setRoute(placeRoute());
  };
  /** Shows a box whole; `out`: even when that means zooming out. */
  const flyToBox = (box: Box, out: boolean) => {
    const [s, w, n] = box;
    const camera = map.cameraForBounds([[w, Math.max(-84, s)], [w + width(box), Math.min(84, n)]], { padding: covered(), maxZoom: 13 });
    if (!camera?.center || camera.zoom === undefined) return;
    if (!out && camera.zoom < map.getZoom() + 0.15) return;
    map.flyTo({ center: camera.center, zoom: camera.zoom, essential: true, duration: still() ? 0 : 1100 });
  };

  const inspectPoint = async (lat: number, lon: number, name: string | null = null) => {
    if (subject?.kind === "area" || route.area) {
      draw.tool?.show(null);
      setRoute(placeRoute());
    }
    subject = { kind: "point", lat, lon, title: name };
    pending = null;
    if (!route.ql && !route.decision) setRoute(placeRoute());
    const call = ++inspecting;
    for (const v of views) v.mark(null);
    marker.setLngLat([lon, lat]).addTo(map);
    showTab("explore");
    const started = performance.now();
    await inspect(inspector, ctx, lat, lon, route.wv, lang(), name, () => call === inspecting);
    if (metrics.firstLookupMs < 0 && inspector.dataset.firstMs) {
      metrics.firstLookupMs = Number(inspector.dataset.firstMs);
      metrics.firstLookupEngineMs = Number(inspector.dataset.engineMs);
    }
    if (call === inspecting) inspector.dataset.totalMs = (performance.now() - started).toFixed(0);
  };

  const openCard = async (area: MapArea, lat: number, lon: number, others: MapArea[], go: "in" | "to" | "stay") => {
    if (subject?.kind === "area" || route.area || route.ql || route.decision) {
      draw.tool?.show(null);
      setRoute(placeRoute());
    }
    subject = { kind: "card", area, lat, lon, others };
    pending = null;
    setRoute(placeRoute());
    const call = ++inspecting;
    marker.remove();
    for (const v of views) v.mark(area);
    showTab("explore");
    if (go !== "stay") flyToBox(area.box, go === "to");
    await showCard(inspector, ctx, area, { lat, lon }, others, route.wv, lang(), {
      open: (next) => openCard(next, lat, lon, others, "to"),
      resolve: () => {
        void inspectPoint(lat, lon);
        reveal(lat, lon);
      },
    }, () => call === inspecting);
  };

  /** Inspects an area (the hash's text of it, route.ts): drawn on the map, answered as a whole. */
  const inspectAreaText = async (text: string) => {
    const area = parseArea(text);
    if (!area) return;
    subject = { kind: "area", text };
    pending = null;
    const call = ++inspecting;
    marker.remove();
    for (const v of views) v.mark(null);
    draw.tool?.show(Array.isArray(area) ? { kind: "box", box: area } : { kind: "polygon", ring: area.coordinates[0] });
    showTab("explore");
    setRoute({ area: text, wv: route.wv, vs: route.vs, lang: route.lang });
    await inspectArea(inspector, ctx, area, route.wv, lang(), () => call === inspecting);
  };

  /** Opens what the address pins: the card of its area once the map draws it there, else the
   * point resolved. */
  const openPin = async (r: Route) => {
    if (!r.pin) return;
    const [lat, lon] = r.pin;
    if (!r.card) {
      void inspectPoint(lat, lon, r.name ?? null);
    } else {
      pending = r;
      await main.ready;
      const found = await new Promise<{ area: MapArea; all: MapArea[] } | null>((resolve) => {
        const look = () => {
          if (pending !== r) return done(null);
          if (map.isMoving()) return;
          const all = main.areasAt(map.project([lon, lat]));
          const area = all.find((a) => a.id === r.card);
          if (area) done({ area, all });
        };
        const timer = setTimeout(() => done(null), 30_000);
        const done = (value: { area: MapArea; all: MapArea[] } | null) => {
          clearTimeout(timer);
          map.off("idle", look);
          resolve(value);
        };
        map.on("idle", look);
        look();
      });
      if (pending !== r) return; // something else was opened meanwhile
      if (found) void openCard(found.area, lat, lon, found.all, "stay");
      else {
        toast(`${r.card} isn't drawn at ${lat}, ${lon} now: the point is resolved instead.`);
        void inspectPoint(lat, lon);
      }
    }
    if (r.tab && r.tab !== "explore") showTab(r.tab);
  };

  const again = () => {
    if (!subject) return Promise.resolve();
    if (subject.kind === "point") return inspectPoint(subject.lat, subject.lon, subject.title);
    if (subject.kind === "area") return inspectAreaText(subject.text);
    return openCard(subject.area, subject.lat, subject.lon, subject.others, "stay");
  };
  const plain = (r: Result | null) => JSON.stringify({ ...r, data_version: null });
  /** After a pack joined: the open answer is made again only when it changed. */
  const refreshAnswer = async () => {
    if (!subject) return;
    const now = subject;
    if (now.kind !== "area" && last && inspector.dataset.state === "done") {
      const fresh = await engine.lookup(now.lat, now.lon, { worldview: [route.wv], languages: lang().split(",") }).catch(() => null);
      if (subject !== now || plain(fresh) === plain(last.result)) return;
    }
    const tab = drawerTabs.open;
    const scroll = drawer.scrollTop;
    void again();
    if (tab !== drawerTabs.open) drawerTabs.show(tab);
    drawer.scrollTop = scroll;
  };

  // --- drawing an area -----------------------------------------------------------------------------

  const markDrawing = () => {
    const mode = draw.tool?.mode ?? null;
    for (const [name, button] of Object.entries(drawButtons)) button.setAttribute("aria-pressed", String(mode === name));
    drawHint.textContent =
      mode === "box"
        ? "Press and drag on the map. Escape stops."
        : mode === "polygon"
          ? "Click each vertex; double-click, Enter or the first vertex closes it. Backspace takes one back; Escape stops."
          : "";
  };
  const startDrawing = (mode: "box" | "polygon") => {
    const tool = draw.tool;
    if (!tool) return;
    if (tool.mode === mode) {
      tool.stop();
      markDrawing();
      return;
    }
    stopCompare(); // the second map would lie over the drawing
    tool.start(mode, (drawn: Drawn | null) => {
      markDrawing();
      if (!drawn) {
        if (mode === "polygon") drawHint.textContent = "Not a polygon: it needs 3 vertices and can't cross the antimeridian (draw a box there).";
        if (subject?.kind === "area") inspectAreaText(subject.text);
        return;
      }
      inspectAreaText(drawn.kind === "box" ? formatArea(drawn.box) : formatArea(drawn.ring));
    });
    markDrawing();
  };
  drawButtons.box.addEventListener("click", () => startDrawing("box"));
  drawButtons.polygon.addEventListener("click", () => startDrawing("polygon"));
  $("#area-view").addEventListener("click", () => {
    draw.tool?.stop();
    markDrawing();
    const b = map.getBounds();
    const west = b.getWest(), east = b.getEast();
    const turn = (v: number) => ((((v + 180) % 360) + 360) % 360) - 180;
    const [s, n] = [Math.max(-90, b.getSouth()), Math.min(90, b.getNorth())];
    inspectAreaText(formatArea(east - west >= 360 ? [s, -180, n, 180] : [s, turn(west), n, turn(east)]));
  });
  $("#area-clear").addEventListener("click", () => {
    draw.tool?.stop();
    markDrawing();
    clearSubject();
  });

  // --- the Data tab --------------------------------------------------------------------------------

  const data = setupData($("#data"), {
    ctx,
    library,
    report: () => report,
    view: () => route.wv,
    countryName,
    lastAnswer: () => last,
    paint: (fill) => views.forEach((v) => v.setLandFill(fill)),
    changed: () => keepUi({ color: data.metric ?? undefined, country: data.country ?? undefined }),
    forgot: () => tileCache?.drop(() => true), // a cold start: the tiles are made again too
    fly: async (code) => {
      const box = main.countryBox(code);
      if (box) return flyToBox(box, true);
      // out of view, so its tiles aren't here: go near it, then show it whole
      const place = (await engine.get(`iso:${code}`))?.place as { point?: { lat: number; lon: number } } | undefined;
      const point = place?.point;
      if (!point) return;
      flyToPoint(point.lat, point.lon, 3);
      map.once("idle", () => {
        const found = main.countryBox(code);
        if (found && data.country === code) flyToBox(found, true);
      });
    },
  });
  /** While the map is coloured by a data view, a click means the country. */
  const countryOf = (all: MapArea[]) => (data.metric ? all.find((a) => a.role === "land") : undefined);
  const codeOf = (area: MapArea) => String(area.props.iso2 || area.props.adm0_a3 || "");

  const gestures = (view: MapView) =>
    setupGestures(view, $("#tip"), {
      onArea(area, at, all) {
        if (data.metric && area.role === "land" && report?.countries[codeOf(area)]) {
          data.showCountry(codeOf(area));
          showTab("data");
          return;
        }
        if (view !== main) switchTo(view.view, lang()); // an answer is the worldview's it was clicked under
        void openCard(area, at.lat, at.lng, all, "in");
      },
      onPoint(at) {
        if (route.ql || route.decision) setRoute(placeRoute());
        if (view !== main) switchTo(view.view, lang());
        void inspectPoint(at.lat, at.lng);
        reveal(at.lat, at.lng);
      },
      onMenu(all, picked, at, page) {
        menuState.set({ ...page, items: all.map((a) => ({ name: a.name, kind: kindOf(a), picked: a === picked })) });
        menuActions.choose = (i) => {
          if (view !== main) switchTo(view.view, lang());
          void openCard(all[i], at.lat, at.lng, all, "to");
        };
      },
      busy: () => !!draw.tool?.mode,
      taken: () => !!draw.tool?.takeClick(),
      choose: countryOf,
      kind(area) {
        const metric = METRICS.find((m) => m.id === data.metric);
        const c = metric && report && underView(report, codeOf(area), view.view, !Object.values(library.state.packs).some((p) => p.state === "refused"));
        return metric ? `${metric.title}: ${c ? metric.of(c).text : "no data"}` : kindOf(area);
      },
    });

  // --- worldviews ----------------------------------------------------------------------------------

  const shortView = (code: string) => (code === DE_FACTO ? "De facto" : viewName(ctx.register, code));
  const fillViews = () => {
    const codes = [DE_FACTO, ...[...VIEWS].sort((a, b) => shortView(a).localeCompare(shortView(b)))];
    for (const select of [viewSelect, rightSelect]) {
      const value = select.value;
      select.replaceChildren(
        ...codes.map((code) => {
          const option = new Option(shortView(code), code);
          option.title = viewName(ctx.register, code);
          return option;
        }),
      );
      select.value = value || route.wv;
    }
    viewSelect.value = route.wv;
    viewSelect.title = viewName(ctx.register, route.wv);
  };
  const compare = setupCompare(main, $("#map-right"), $("#divider"), (container, view) => {
    const made = makeMap(container, view, "Map under the second worldview", { center: [map.getCenter().lng, map.getCenter().lat], zoom: map.getZoom() });
    gestures(made);
    return made;
  });
  const renderSides = () => {
    const right = compare.side?.view;
    $("#right-pick").hidden = !compare.on;
    $("#worldview-label").textContent = compare.on ? "Left" : "Worldview";
    $("#compare-toggle").setAttribute("aria-pressed", String(compare.on));
    $("#compare-toggle").textContent = compare.on ? "Stop comparing" : "Compare";
    for (const [el, view] of [[$("#side-left"), route.wv], [$("#side-right"), right]] as const) {
      el.hidden = !compare.on;
      if (view) el.textContent = shortView(view);
    }
    if (right) rightSelect.value = right;
  };
  /** The worldview that differs most from the left one's in what the map shows. */
  const otherView = (): string => {
    const counts = new Map<string, number>();
    const { clientWidth, clientHeight } = map.getCanvas();
    const layers = main.layers.filter((l) => role(l) === "disputed" && map.getLayer(`${l.key}#fill`)).map((l) => `${l.key}#fill`);
    for (const f of layers.length ? map.queryRenderedFeatures([[0, 0], [clientWidth, clientHeight]], { layers }) : []) {
      for (const v of String(f.properties.differ ?? "").split("|").filter(Boolean)) counts.set(v, (counts.get(v) ?? 0) + 1);
    }
    counts.delete(route.wv);
    const best = [...counts].sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1))[0]?.[0];
    return best ?? (route.wv === DE_FACTO ? "IN" : DE_FACTO);
  };
  const startCompare = async (view: string) => {
    setRoute({ ...route, vs: view });
    const starting = compare.start(view);
    renderSides();
    await starting;
    data.render();
  };
  const stopCompare = () => {
    if (!compare.on) return;
    const side = compare.side;
    compare.stop();
    if (side) views.splice(views.indexOf(side), 1);
    setRoute({ ...route, vs: undefined });
    renderSides();
  };
  $("#compare-toggle").addEventListener("click", () => (compare.on ? stopCompare() : void startCompare(otherView())));
  rightSelect.addEventListener("change", () => void startCompare(rightSelect.value).then(renderSides));

  const markView = (wv: string) => {
    for (const el of document.querySelectorAll<HTMLElement>("button.view")) el.classList.toggle("current", el.dataset.wv === wv);
    for (const row of inspector.querySelectorAll<HTMLElement>("tr[data-view]")) row.classList.toggle("current", row.dataset.view === wv);
  };
  const fillPlaces = () => {
    $("#quicklinks").innerHTML = GROUPS.map(
      (g) => `<h2>${escapeHtml(g.title)}</h2><ul class="quicklinks">${g.links
        .map((l) => `<li><a href="${escapeHtml(quickHash(l, route.wv, route.lang))}" data-ql="${escapeHtml(l.name)}">${escapeHtml(l.name)}</a></li>`)
        .join("")}</ul>`,
    ).join("");
  };

  /** A worldview or language switch: paint, labels and the open answers; never a reload. */
  const switchTo = (wv: string, language: string) => {
    const started = performance.now();
    const viewChanged = wv !== route.wv;
    const langChanged = language !== lang();
    if (!viewChanged && !langChanged) return;
    setRoute({ ...route, wv, lang: language === LOCAL ? undefined : language });
    if (viewChanged) main.setView(wv);
    for (const v of views) v.setLanguage(language);
    map.once("idle", () => metrics.switchMs.push(performance.now() - started));
    viewSelect.value = wv;
    viewSelect.title = viewName(ctx.register, wv);
    languageState.set({ value: language });
    if (langChanged) wish();
    markView(wv);
    renderSides();
    fillPlaces();
    data.render();
    if (ctx.register && !listSection.hidden) renderList(list, ctx.register, undefined, wv);
    if (!entrySection.hidden && route.decision) return;
    if (subject) {
      const tab = drawerTabs.open;
      void again();
      drawerTabs.show(tab);
    }
  };

  // --- the decision register -------------------------------------------------------------------------

  let refreshEntry = () => {};
  let opened = 0; // which openDecision call is the latest; older ones stop writing
  const openDecision = (id: string) => {
    showTab("decisions");
    const register = ctx.register;
    const decision = register?.decisions.find((d) => d.id === id);
    if (!register || !decision) {
      entrySection.hidden = true;
      listSection.hidden = false;
      toast(register ? `No decision ${id} in the register.` : "No decision register is served.");
      return;
    }
    const call = ++opened;
    const i = register.decisions.indexOf(decision);
    const nav = (button: HTMLButtonElement, target: (typeof register.decisions)[number] | undefined) => {
      button.disabled = !target;
      button.dataset.id = target?.id ?? "";
      button.title = target ? `${target.id} ${target.title}` : "";
    };
    nav($<HTMLButtonElement>("#prev"), register.decisions[i - 1]);
    nav($<HTMLButtonElement>("#next"), register.decisions[i + 1]);
    $("#position").textContent = `${i + 1} / ${register.decisions.length}`;
    listSection.hidden = true;
    entrySection.hidden = false;
    drawer.scrollTop = 0;
    renderList(list, register, id, route.wv);
    const { lat, lon, zoom } = decision.focus;
    marker.setLngLat([lon, lat]).addTo(map);
    flyToPoint(lat, lon, zoom);
    refreshEntry = () => void renderEntry(entrySection, decision, register, engine, route.wv, () => call === opened);
    refreshEntry();
  };
  const showList = () => {
    opened++;
    entrySection.hidden = true;
    listSection.hidden = false;
    if (ctx.register) renderList(list, ctx.register, undefined, route.wv);
  };
  const openQuick = (name: string) => {
    const link = QUICKLINKS.find((l) => l.name === name);
    if (!link) {
      toast(`No quick-link ${name}.`);
      return;
    }
    void inspectPoint(link.lat, link.lon, link.name);
    flyToPoint(link.lat, link.lon, link.z, 800);
  };

  /** Shows what the hash says: an entry, a quick-link, or a place. */
  const follow = () => {
    const previous = route;
    const next = parseHash(location.hash);
    // links inside the page don't carry the comparison: it stays until it is stopped. The new place
    // is the route before anything below writes the address
    route = { ...next, vs: next.vs ?? compare.side?.view, wv: previous.wv, lang: previous.lang };
    if (next.wv !== previous.wv || (next.lang ?? LOCAL) !== (previous.lang ?? LOCAL)) switchTo(next.wv, next.lang ?? LOCAL);
    if (next.vs && next.vs !== compare.side?.view) void startCompare(next.vs).then(renderSides);
    // what a link says of the settings; links inside the page say nothing of them
    if (next.proj && next.proj !== projection) projectionActions.choose(next.proj);
    if (next.color && next.color !== data.metric) data.showMap(next.color);
    if (next.tab) showTab(next.tab);
    if (route.decision) {
      if (route.decision !== previous.decision || entrySection.hidden) openDecision(route.decision);
      return;
    }
    showList();
    if (route.ql) {
      if (route.ql !== previous.ql || subject?.kind !== "point") openQuick(route.ql);
      return;
    }
    if (route.area) {
      if (!(subject?.kind === "area" && subject.text === route.area)) void inspectAreaText(route.area);
      return;
    }
    if (route.lat !== undefined && route.lon !== undefined) {
      map.flyTo({ center: [route.lon, route.lat], zoom: route.z ?? map.getZoom(), essential: true });
    }
    const [lat, lon] = route.pin ?? [];
    const open = subject && subject.kind !== "area" ? subject : null;
    if (route.pin && !(open?.lat === lat && open?.lon === lon && (subject?.kind === "card" ? subject.area.id : undefined) === route.card)) {
      void openPin(route);
    }
  };

  // --- the tour ------------------------------------------------------------------------------------

  const tour = setupTour($("#tour"), [
    {
      title: "One map, read from files",
      text: "Everything you see is drawn in this page from placewise packs. No map server, no API: the same files answer lookups in Python, Rust and JavaScript.",
      enter: () => {
        clearSubject();
        drawerTabs.show(null);
        flyToPoint(24, 12, phone.matches ? 1.05 : 1.9, 1200);
      },
    },
    {
      title: "Click an area",
      text: "A click zooms to the area under the pointer and opens its card: where it lies, its codes, its source, and who sees it otherwise. Try another one yourself.",
      enter: () => {
        flyToPoint(46.8, 2.35, 5.2, 1800);
        const open = () => {
          if ($("#tour-title")?.textContent !== "Click an area") map.off("render", open);
          else if (!map.isMoving()) {
            const all = main.areasAt(map.project([2.35, 48.1]));
            const area = all.find((a) => a.role === "admin1");
            if (!area) return; // its tile isn't in yet
            map.off("render", open);
            void openCard(area, 48.1, 2.35, all, "stay");
          }
        };
        map.on("render", open);
      },
    },
    {
      title: "Detail arrives as you zoom",
      text: "From zoom 5 the packs of the countries in view load by themselves, parks from zoom 7, postcodes once you switch them on. Watch the chips at the bottom.",
      enter: () => {
        clearSubject();
        drawerTabs.show(phone.matches ? null : "layers");
        flyToPoint(46.55, 8.2, 7.4, 2000);
      },
    },
    {
      title: "Double-click for the exact point",
      text: "Every field of the answer, the layer and licence it came from, and what each of 31 worldviews would answer instead. This is Srinagar, in Kashmir.",
      enter: () => {
        void inspectPoint(34.0837, 74.7973, "Srinagar");
        flyToPoint(34.0837, 74.7973, 5.6, 2000);
      },
    },
    {
      title: "Two worldviews, side by side",
      text: "Pick any worldview at the bottom right, or compare two and drag the divider. Hatching marks disputed areas; orange where a view differs from who administers the ground.",
      enter: () => {
        clearSubject();
        drawerTabs.show(null);
        void startCompare("IN");
        flyToPoint(33.5, 77.5, 4.6, 1200);
      },
    },
    {
      title: "What the data covers",
      text: "The Data tab maps how deep each country goes, lists what is known to be missing, and shows every pack and source with its date and licence.",
      enter: () => {
        stopCompare();
        if (report) data.showMap("depth");
        showTab("data");
        flyToPoint(20, 15, phone.matches ? 1.05 : 1.7, 1600);
      },
    },
  ], () => {
    stopCompare();
    data.showMap(null);
  });
  $("#tour-start").addEventListener("click", () => tour.start());

  // --- every setting as at first ----------------------------------------------------------------------

  settingsActions.resetAll = () => {
    layerActions.reset();
    imageryActions.choose(null);
    projectionActions.choose("mercator");
    themeActions.reset();
    stopCompare();
    data.reset();
    switchTo(DE_FACTO, LOCAL);
    toast("Every setting is as at first.");
  };

  // --- wiring --------------------------------------------------------------------------------------

  fillViews();
  fillLanguages();
  fillPlaces();
  renderSides();
  window.addEventListener("hashchange", follow);
  viewSelect.addEventListener("change", () => switchTo(viewSelect.value, lang()));
  languageActions.choose = (language) => switchTo(route.wv, language);
  for (const root of [entrySection, inspector]) {
    root.addEventListener("click", (event) => {
      const button = (event.target as HTMLElement).closest<HTMLButtonElement>("button.view");
      if (button?.dataset.wv) switchTo(button.dataset.wv, lang());
    });
  }
  const go = (id: string | undefined) => {
    if (id) location.hash = formatHash({ decision: id, wv: route.wv, lang: route.lang });
  };
  for (const id of ["#prev", "#next"]) $(id).addEventListener("click", (e) => go((e.currentTarget as HTMLElement).dataset.id));
  $("#to-list").addEventListener("click", () => {
    location.hash = formatHash(placeRoute());
  });
  document.addEventListener("keydown", (event) => {
    if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.altKey || !$("#start-screen").hidden) return;
    if ((event.target as HTMLElement).closest("input, select, textarea")) return;
    if (event.key === "/") {
      event.preventDefault();
      $("#search").focus();
    } else if (event.key === "Escape" && !draw.tool?.mode) {
      drawerTabs.close();
    } else if (!entrySection.hidden && drawerTabs.open === "decisions") {
      if (event.key === "p" || event.key === "[") $("#prev").click();
      if (event.key === "n" || event.key === "]") $("#next").click();
    }
  });
  // a place route follows the map; an entry's or a quick-link's route stays as it is
  map.on("moveend", () => {
    wish();
    if (!route.decision && !route.ql && !route.area) setRoute(placeRoute());
  });
  // the countries in view are read off the map: again once their tiles are in
  map.on("idle", () => wish());
  map.on("dragstart", () => {
    if (route.ql) setRoute(placeRoute());
  });
  // keyboard: Enter on the map resolves its centre
  map.getCanvas().addEventListener("keydown", (event) => {
    if (event.key !== "Enter" || draw.tool?.mode) return;
    const c = map.getCenter().wrap();
    if (route.ql) setRoute(placeRoute());
    void inspectPoint(c.lat, c.lng);
    reveal(c.lat, c.lng);
  });
  setupSearch($<HTMLInputElement>("#search"), $<HTMLUListElement>("#suggestions"), engine, () => {
    const c = map.getCenter();
    return [c.lat, c.lng];
  }, (pick) => {
    if (route.ql || route.decision) setRoute(placeRoute());
    void inspectPoint(pick.lat, pick.lon, pick.name);
    flyToPoint(pick.lat, pick.lon, pick.z);
  });
  void main.ready.then(() => {
    draw.tool = setupDraw(map);
    gestures(main);
  });

  // --- start ---------------------------------------------------------------------------------------

  const registerLoaded = loadRegister().catch((error) => {
    toast(String(error));
    return null as Register | null;
  });
  if (state.mode === "cache" && !state.started && !agreed()) {
    $("#page").inert = true;
    await askToStart($("#start-screen"), state);
    $("#page").inert = false;
  }
  metrics.startedMs = performance.now();
  $("#first-paint").hidden = false;
  metrics.engine = await engine.started;
  if (metrics.engine !== "wasm") {
    $("#first-paint").hidden = true;
    toast("The map can't be drawn: this browser didn't start the wasm engine. The server still answers lookups.");
  }
  wish();
  await library.begin().catch((error) => toast(String(error instanceof Error ? error.message : error)));
  if (metrics.engine !== "wasm") status.textContent = `${library.index.packs.length} packs served; engine: ${metrics.engine}.`;

  const register = (ctx.register = await registerLoaded);
  fillViews();
  renderSides();
  if (metrics.engine !== "wasm") void readReport(); // otherwise once a pack is open
  if (register) {
    const count = (s: string) => register.decisions.filter((d) => d.status === s).length;
    $("#decisions-count").textContent =
      `${register.decisions.length} entries: ${count("approved")} approved, ${count("expired")} expired, ` +
      `${count("proposed")} proposed; ${register.closer.size} to look at closely`;
  } else {
    $("#decisions-count").textContent = "No register is served: start `placewise sandbox --decisions DIR`.";
  }

  // a link to an answer waits for a pack to answer it; the rest of the page does not
  if (ui.tab && !route.pin) showTab(ui.tab);
  if (metrics.engine === "wasm" && (route.decision || route.ql || route.area || route.vs || route.pin)) {
    if (!route.decision) showList();
    await packsOpen;
  }
  if (route.vs) void startCompare(route.vs).then(renderSides);
  if (route.decision) openDecision(route.decision);
  else {
    showList();
    if (route.ql) openQuick(route.ql);
    else if (route.area) {
      const area = parseArea(route.area)!;
      const ring = Array.isArray(area) ? [[area[1], area[0]], [area[3], area[2]]] : area.coordinates[0];
      const [lons, lats] = [ring.map((p) => p[0]), ring.map((p) => p[1])];
      await main.ready;
      void inspectAreaText(route.area);
      const box: Box = Array.isArray(area) ? area : [Math.min(...lats), Math.min(...lons), Math.max(...lats), Math.max(...lons)];
      flyToBox(box, true);
    } else if (route.pin) void openPin(route);
  }
}

void main();
