// The placewise Sandbox: a MapLibre map of the installed packs, with a click inspector.
//
// Scaffold stage (#26). Lookups go through @placewise/core, which forwards them to the interim
// HTTP adapter until the wasm engine lands (#17). Geometry comes from one of the three rendering
// paths the spike compares (docs/sandbox-rendering.md), chosen with ?render=:
//   geojson  per-layer GeoJSON for the viewport, tiled in the page by MapLibre's geojson-vt
//   mvt      vector tiles emitted by the engine
//   pmtiles  one prebuilt PMTiles archive read with HTTP Range requests
// The spike's data is served under /spike/ by benchmarks/sandbox_render/measure.py; without it the
// map shows the background and still answers clicks.

import "maplibre-gl/dist/maplibre-gl.css";
import "./style.css";

import { connect } from "@placewise/core";
import * as maplibregl from "maplibre-gl";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?url";
import type { LayerSpecification, SourceSpecification, StyleSpecification } from "maplibre-gl";
import { Protocol } from "pmtiles";

import { LAYERS, VIEWS, layerStyles, worldviewColor } from "./layers";

type Render = "geojson" | "mvt" | "pmtiles";

// MapLibre 6 runs its worker from a separate module; Vite emits it as an asset
maplibregl.setWorkerUrl(workerUrl);

const params = new URLSearchParams(location.search);
const render = (params.get("render") ?? "mvt") as Render;
const dataBase = `${location.origin}${params.get("data") ?? "/spike/"}`;
const engine = connect();
const status = document.querySelector<HTMLParagraphElement>("#status")!;
const inspector = document.querySelector<HTMLPreElement>("#inspector")!;
const viewSelect = document.querySelector<HTMLSelectElement>("#worldview")!;

/** Spike metrics, read by the measuring harness. */
const metrics = { render, startedMs: performance.now(), firstIdleMs: -1, switchMs: [] as number[] };
(window as unknown as { __sandbox: typeof metrics }).__sandbox = metrics;

function sources(): Record<string, SourceSpecification> {
  if (render === "geojson") {
    return Object.fromEntries(
      LAYERS.map((layer) => [layer, { type: "geojson", data: `${dataBase}geojson/${layer}.json` }]),
    );
  }
  if (render === "mvt") {
    return { tiles: { type: "vector", tiles: [`${dataBase}mvt/{z}/{x}/{y}.pbf`], maxzoom: 3 } };
  }
  maplibregl.addProtocol("pmtiles", new Protocol().tile);
  return { tiles: { type: "vector", url: `pmtiles://${dataBase}world.pmtiles` } };
}

async function hasData(): Promise<boolean> {
  const probe = render === "pmtiles" ? "world.pmtiles" : render === "mvt" ? "mvt/0/0/0.pbf" : "geojson/countries.json";
  const response = await fetch(dataBase + probe, { method: "HEAD" }).catch(() => null);
  return response?.ok ?? false;
}

async function main() {
  const withData = await hasData();
  const style: StyleSpecification = {
    version: 8,
    sources: withData ? sources() : {},
    layers: [
      { id: "background", type: "background", paint: { "background-color": "#dfe9f3" } },
      ...(withData ? layerStyles(render === "geojson" ? null : "tiles", "de_facto") : []),
    ] as LayerSpecification[],
  };
  const map = new maplibregl.Map({ container: "map", style, center: [10, 20], zoom: 1, hash: true });
  (window as unknown as { __map: maplibregl.Map }).__map = map;

  map.once("idle", () => {
    metrics.firstIdleMs = performance.now() - metrics.startedMs;
  });

  for (const view of ["de_facto", ...VIEWS]) viewSelect.add(new Option(view, view));
  viewSelect.addEventListener("change", () => {
    // a worldview switch is a paint-property change on data already in the page: no refetch
    const started = performance.now();
    map.setPaintProperty("worldviews-fill", "fill-color", worldviewColor(viewSelect.value));
    map.once("idle", () => metrics.switchMs.push(performance.now() - started));
  });

  map.on("click", async (event: maplibregl.MapMouseEvent) => {
    const { lat, lng } = event.lngLat;
    inspector.hidden = false;
    inspector.textContent = `Looking up ${lat.toFixed(5)}, ${lng.toFixed(5)}…`;
    const worldview = viewSelect.value === "de_facto" ? undefined : [viewSelect.value];
    try {
      const result = await engine.lookup(lat, lng, { worldview });
      inspector.textContent = JSON.stringify(result, null, 2);
    } catch (error) {
      inspector.textContent = String(error);
    }
  });

  const packs = await engine.packs().catch(() => []);
  status.textContent =
    `${packs.length} packs served; engine: ${engine.kind}; rendering: ` +
    (withData ? render : `none (no ${render} data under ${dataBase})`) +
    ". Click the map to look up a point.";
}

main();
