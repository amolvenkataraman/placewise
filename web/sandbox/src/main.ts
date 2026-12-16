// The placewise Sandbox: a MapLibre map of the installed packs, with a click inspector and the
// decision register's review panel (#26).
//
// Lookups run in the page on the wasm engine (the `placewise` package, #17) over the served packs,
// read with HTTP Range requests; ?engine=http asks the server's /v1 API instead (engine.ts).
// Geometry comes from one of these paths, chosen with ?render=:
//   interim  (default) GeoJSON of countries, admin1 and disputed areas that `placewise sandbox`
//            makes from the served packs (/interim/geojson/), tiled in the page by geojson-vt
//   geojson  the spike's per-layer GeoJSON under ?data= (default /spike/)
//   mvt      the spike's engine-emitted vector tiles
//   pmtiles  the spike's prebuilt PMTiles archive
// The spike's data is served under /spike/ by benchmarks/sandbox_render/measure.py
// (docs/sandbox-rendering.md). Without any data the map shows the background and still answers
// clicks.
//
// The hash is the page's state (route.ts): #decision=<id>, or #lat=..&lon=..&z=.., and &wv=<view>.

import "maplibre-gl/dist/maplibre-gl.css";
import "./style.css";

import * as maplibregl from "maplibre-gl";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?url";
import type { LayerSpecification, SourceSpecification, StyleSpecification } from "maplibre-gl";
import { Protocol } from "pmtiles";

import { pageEngine } from "./engine";
import { type Register, fullName, loadRegister, renderEntry, renderList } from "./decisions";
import { LAYERS, VIEWS, hatchImages, layerStyles, paintWorldview } from "./layers";
import { DE_FACTO, type Route, formatHash, parseHash } from "./route";

type Render = "interim" | "geojson" | "mvt" | "pmtiles";

// MapLibre 6 runs its worker from a separate module; Vite emits it as an asset
maplibregl.setWorkerUrl(workerUrl);

const params = new URLSearchParams(location.search);
const render = (params.get("render") ?? "interim") as Render;
const dataBase = `${location.origin}${params.get("data") ?? (render === "interim" ? "/interim/" : "/spike/")}`;
const engine = pageEngine(params.get("engine"));
const $ = <T extends HTMLElement>(selector: string) => document.querySelector<T>(selector)!;
const status = $<HTMLParagraphElement>("#status");
const inspector = $<HTMLPreElement>("#inspector");
const viewSelect = $<HTMLSelectElement>("#worldview");
const listSection = $<HTMLElement>("#decisions");
const list = $<HTMLOListElement>("#decision-list");
const entrySection = $<HTMLElement>("#entry");

/** Spike metrics, read by the measuring harness. */
const metrics = { render, startedMs: performance.now(), firstIdleMs: -1, switchMs: [] as number[] };
(window as unknown as { __sandbox: typeof metrics }).__sandbox = metrics;

/** The layers the chosen path has data for, with their sources. */
async function sources(): Promise<{ sources: Record<string, SourceSpecification>; present: Set<string> | null }> {
  if (render === "interim") {
    const index = await fetch(`${dataBase}geojson/index.json`).catch(() => null);
    const layers: string[] = index?.ok ? (await index.json()).layers : [];
    return {
      sources: Object.fromEntries(
        layers.map((layer) => [layer, { type: "geojson", data: `${dataBase}geojson/${layer}.json` }]),
      ),
      present: new Set(layers),
    };
  }
  const probe = render === "pmtiles" ? "world.pmtiles" : render === "mvt" ? "mvt/0/0/0.pbf" : "geojson/countries.json";
  const response = await fetch(dataBase + probe, { method: "HEAD" }).catch(() => null);
  if (!response?.ok) return { sources: {}, present: new Set() };
  if (render === "geojson") {
    return {
      sources: Object.fromEntries(
        LAYERS.map((layer) => [layer, { type: "geojson", data: `${dataBase}geojson/${layer}.json` }]),
      ),
      present: null,
    };
  }
  if (render === "mvt") {
    return { sources: { tiles: { type: "vector", tiles: [`${dataBase}mvt/{z}/{x}/{y}.pbf`], maxzoom: 3 } }, present: null };
  }
  maplibregl.addProtocol("pmtiles", new Protocol().tile);
  return { sources: { tiles: { type: "vector", url: `pmtiles://${dataBase}world.pmtiles` } }, present: null };
}

async function main() {
  let route = parseHash(location.hash);
  const { sources: srcs, present } = await sources();
  const drawn = present === null ? [...LAYERS] : [...present];
  const style: StyleSpecification = {
    version: 8,
    sources: srcs,
    layers: [
      { id: "background", type: "background", paint: { "background-color": "#dfe9f3" } },
      ...(drawn.length ? layerStyles(render === "interim" || render === "geojson" ? null : "tiles", route.wv, present) : []),
    ] as LayerSpecification[],
  };
  const map = new maplibregl.Map({
    container: "map",
    style,
    center: [route.lon ?? 10, route.lat ?? 20],
    zoom: route.z ?? 1,
  });
  map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
  map.addControl(new maplibregl.ScaleControl(), "bottom-right");
  (window as unknown as { __map: maplibregl.Map }).__map = map;
  for (const [name, image] of Object.entries(hatchImages())) map.addImage(name, image);
  const marker = new maplibregl.Marker({ color: "#2b5fab" });

  map.once("idle", () => {
    metrics.firstIdleMs = performance.now() - metrics.startedMs;
  });

  for (const view of [DE_FACTO, ...VIEWS.map((v) => v.toUpperCase())]) viewSelect.add(new Option(view, view));
  viewSelect.value = route.wv;

  const register: Register | null = await loadRegister().catch((error) => {
    status.textContent = String(error);
    return null;
  });
  // each view code's full name on hover, from the register's view-code registry
  const titleView = () => {
    viewSelect.title = (register && fullName(register, viewSelect.value)) ?? "";
  };
  if (register) {
    for (const option of viewSelect.options) option.title = fullName(register, option.value) ?? "";
  }
  titleView();
  let opened = 0; // which openDecision call is the latest; older ones stop writing

  /** Writes `next` to the URL without reacting to it (the page is already showing it). */
  const setRoute = (next: Route) => {
    route = next;
    const hash = formatHash(next);
    if (hash !== location.hash) history.replaceState(null, "", hash === "#" ? location.pathname + location.search : hash);
  };

  const openDecision = (id: string) => {
    const decision = register?.decisions.find((d) => d.id === id);
    if (!register || !decision) {
      entrySection.hidden = true;
      listSection.hidden = false;
      status.textContent = register ? `No decision ${id} in the register.` : `No decision register is served.`;
      return;
    }
    const call = ++opened;
    const index = register.decisions.indexOf(decision);
    const prev = register.decisions[index - 1];
    const next = register.decisions[index + 1];
    const nav = (button: HTMLButtonElement, target: typeof prev) => {
      button.disabled = !target;
      button.dataset.id = target?.id ?? "";
      button.title = target ? `${target.id} ${target.title}` : "";
    };
    nav($<HTMLButtonElement>("#prev"), prev);
    nav($<HTMLButtonElement>("#next"), next);
    $("#position").textContent = `${index + 1} / ${register.decisions.length}`;
    listSection.hidden = true;
    entrySection.hidden = false;
    entrySection.scrollTop = 0;
    $("#panel").scrollTop = 0;
    renderList(list, register, id, route.wv);
    const { lat, lon, zoom } = decision.focus;
    marker.setLngLat([lon, lat]).addTo(map);
    map.flyTo({ center: [lon, lat], zoom, essential: true });
    renderEntry(entrySection, decision, register, engine, route.wv, () => call === opened);
  };

  const showList = () => {
    opened++;
    entrySection.hidden = true;
    listSection.hidden = false;
    marker.remove();
    if (register) renderList(list, register, undefined, route.wv);
  };

  /** Shows what the hash says: an entry, or a place. */
  const follow = () => {
    const previous = route;
    route = parseHash(location.hash);
    if (route.wv !== viewSelect.value) {
      viewSelect.value = route.wv;
      titleView();
      paintWorldview(map, route.wv);
    }
    if (route.decision) {
      if (route.decision !== previous.decision || entrySection.hidden) openDecision(route.decision);
      else if (route.wv !== previous.wv) markView(route.wv);
      return;
    }
    showList();
    if (route.lat !== undefined && route.lon !== undefined) {
      map.flyTo({ center: [route.lon, route.lat], zoom: route.z ?? map.getZoom(), essential: true });
    }
  };

  const markView = (wv: string) => {
    for (const button of entrySection.querySelectorAll<HTMLButtonElement>("button.view")) {
      button.classList.toggle("current", button.dataset.wv === wv);
    }
  };

  const switchView = (wv: string) => {
    const started = performance.now();
    paintWorldview(map, wv); // a paint change on data already in the page: no refetch
    map.once("idle", () => metrics.switchMs.push(performance.now() - started));
    viewSelect.value = wv;
    titleView();
    setRoute({ ...route, wv });
    markView(wv);
    if (register && !listSection.hidden) renderList(list, register, undefined, wv);
  };

  window.addEventListener("hashchange", follow);
  viewSelect.addEventListener("change", () => switchView(viewSelect.value));
  entrySection.addEventListener("click", (event) => {
    const button = (event.target as HTMLElement).closest<HTMLButtonElement>("button.view");
    if (button?.dataset.wv) switchView(button.dataset.wv);
  });
  const go = (id: string | undefined) => {
    if (id) location.hash = formatHash({ decision: id, wv: route.wv });
  };
  $<HTMLButtonElement>("#prev").addEventListener("click", (e) => go((e.currentTarget as HTMLElement).dataset.id));
  $<HTMLButtonElement>("#next").addEventListener("click", (e) => go((e.currentTarget as HTMLElement).dataset.id));
  $<HTMLButtonElement>("#to-list").addEventListener("click", () => {
    const c = map.getCenter();
    location.hash = formatHash({ lat: c.lat, lon: c.lng, z: map.getZoom(), wv: route.wv });
  });
  document.addEventListener("keydown", (event) => {
    const typing = (event.target as HTMLElement).closest("input, select, textarea");
    if (typing || event.metaKey || event.ctrlKey || event.altKey || entrySection.hidden) return;
    if (event.key === "p" || event.key === "[") $<HTMLButtonElement>("#prev").click();
    if (event.key === "n" || event.key === "]") $<HTMLButtonElement>("#next").click();
  });
  // a place route follows the map; an entry's route stays the entry
  map.on("moveend", () => {
    if (route.decision) return;
    const c = map.getCenter();
    setRoute({ lat: c.lat, lon: c.lng, z: map.getZoom(), wv: route.wv });
  });

  map.on("click", async (event: maplibregl.MapMouseEvent) => {
    const { lat, lng } = event.lngLat;
    inspector.hidden = false;
    inspector.textContent = `Looking up ${lat.toFixed(5)}, ${lng.toFixed(5)} under ${route.wv}…`;
    try {
      const result = await engine.lookup(lat, lng, { worldview: [route.wv] });
      inspector.textContent = JSON.stringify(result, null, 2);
    } catch (error) {
      inspector.textContent = String(error);
    }
  });

  if (route.decision) openDecision(route.decision);
  else showList();
  if (register) {
    const count = (s: string) => register.decisions.filter((d) => d.status === s).length;
    $("#decisions-count").textContent =
      `${register.decisions.length} entries: ${count("approved")} approved, ${count("expired")} expired, ` +
      `${count("proposed")} proposed; ${register.closer.size} to look at closely`;
  } else {
    $("#decisions-count").textContent = "none served: start `placewise sandbox --decisions DIR`";
  }

  const packs = await engine.packs().catch(() => []);
  status.textContent =
    `${packs.length} packs served; engine: ${engine.kind}; map: ` +
    (drawn.length ? `${render} (${drawn.join(", ")})` : `none (no ${render} data under ${dataBase})`) +
    ". Click the map to look up a point.";
}

main();
