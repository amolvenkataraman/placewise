// One map of the engine's tiles under one worldview. The page has one, and a second beside it to
// compare worldviews (compare.ts). Layers follow the open packs: a pack that joins adds its
// layers, and one drawn from another pack from now on (the borders, first the small world-admin's,
// then the world's) keeps its old picture until the new one is in.

import * as maplibregl from "maplibre-gl";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?url";
import type { ExpressionSpecification, LayerSpecification } from "maplibre-gl";
import type { TileLayer } from "placewise";

import type { PageEngine } from "./engine";
import { type Box, parseBox } from "./geo";
import { type Role, drawOrder, hatchImages, hitLayer, labelLayer, labelTiles, layerSource, orderOf, role, sourceId, styleLayers } from "./layers";
import { DE_FACTO, LOCAL } from "./views";
import { TileCache } from "./tilecache";
import { COLORS, IMAGERY_COLORS, type MapColors, type Theme } from "./colors";
import { type ImagerySource, imagerySource, imageryTiles } from "./imagery";

// MapLibre 6 runs its worker from a separate module; Vite emits it as an asset
maplibregl.setWorkerUrl(workerUrl);

/** An area under the pointer. */
export interface MapArea {
  id: string;
  name: string;
  role: Role;
  /** the layer's key, `<pack>/<layer>`; empty for a place a lookup gave */
  key: string;
  box: Box;
  props: Record<string, unknown>;
}

export interface TileMetrics {
  tiles: number;
  tileMs: number;
  labelTiles: number;
  /** tiles the page's cache answered */
  cached: number;
  /** the engine's pack changes, as the page last told it */
  generation: number;
  /** tiles the engine made a second time (the cache had let them go) */
  remade: { geometry: number; labels: number };
}

/** Tiles the page keeps once made (tilecache.ts): the world's, zoom 6 and below, apart from the rest. */
export const TILES_KEPT = { lowZoom: 6, lowBytes: 24 * 1024 * 1024, bytes: 12 * 1024 * 1024 };
/** Tiles out of view MapLibre keeps ready to draw, per layer: its own default is five screens of
 * them, some 40 MB of buffers for each city visited. The page's own cache keeps their bytes. */
const TILES_READY = 4;

/** Serves `pw://geo/<key>/z/x/y` and `pw://labels/z/x/y?wv&lang&layers` from the engine's worker,
 * through the page's cache (the two maps of a comparison share it). The caller drops the cached
 * labels when the engine's packs change: `cache.drop(isLabel)`. */
export function serveTiles(engine: PageEngine, metrics: TileMetrics, cache = new TileCache(TILES_KEPT)): TileCache {
  const made = new Set<string>();
  maplibregl.addProtocol("pw", async (request, abort) => {
    const url = new URL(request.url.replace(/^pw:\/\//, "http://pw/"));
    const parts = url.pathname.split("/").filter(Boolean);
    const labels = parts[0] === "labels";
    const [z, x, y] = (labels ? parts.slice(1, 4) : parts.slice(2, 5)).map(Number);
    const had = cache.get(request.url);
    if (had) {
      metrics.cached++;
      return { data: had };
    }
    const options = labels
      ? {
          geometry: false,
          labels: true,
          worldview: [url.searchParams.get("wv") ?? DE_FACTO],
          languages: (url.searchParams.get("lang") ?? LOCAL).split(","),
          layers: (url.searchParams.get("layers") ?? "").split(",").filter(Boolean),
        }
      : { geometry: true, labels: false, layers: [decodeURIComponent(parts[1])] };
    const started = performance.now();
    const generation = metrics.generation;
    const data = await engine.tile(z, x, y, options, abort.signal);
    metrics.tileMs += performance.now() - started;
    if (made.has(request.url)) metrics.remade[labels ? "labels" : "geometry"]++;
    made.add(request.url);
    if (labels) metrics.labelTiles++;
    else metrics.tiles++;
    const buffer = data.buffer.slice(data.byteOffset, data.byteOffset + data.byteLength) as ArrayBuffer;
    // a label tile made while the packs changed may name things as before: not kept
    if (!labels || generation === metrics.generation) cache.put(request.url, z, buffer);
    return { data: buffer };
  });
  return cache;
}

/** Whether a cached tile is a label tile (dropped when the packs change). */
export const isLabel = (key: string): boolean => key.startsWith("pw://labels/");

export interface MapOptions {
  container: HTMLElement;
  center: [number, number];
  zoom: number;
  view: string;
  lang: string;
  theme: Theme;
  label: string;
  shown(layer: TileLayer): boolean;
  /** `mercator` (the default) or `globe` (PROJECTIONS) */
  projection?: Projection;
}

/** The projections MapLibre draws, and so the map offers: Mercator, the web's tiles' own, and the
 * globe, which shows the world's sizes as they are and turns into Mercator as it zooms in
 * (docs/sandbox.md, "Projections"). */
export const PROJECTIONS = ["mercator", "globe"] as const;
export type Projection = (typeof PROJECTIONS)[number];

export class MapView {
  readonly map: maplibregl.Map;
  readonly ready: Promise<void>;
  view: string;
  layers: TileLayer[] = [];
  private lang: string;
  private theme: Theme;
  private readonly wanted: (layer: TileLayer) => boolean;
  private leaving: TileLayer[] = [];
  private landFill: ((theme: Theme) => ExpressionSpecification) | null = null;
  private openArea: MapArea | null = null;
  private hovered: MapArea | null = null;
  private again = false;
  private readonly lit = new Set<string>(); // the layers with a highlight to draw (styleLayers)
  private imagery: ImagerySource | null = null;
  private shape: Projection = "mercator";

  constructor(options: MapOptions) {
    this.view = options.view;
    this.lang = options.lang;
    this.theme = options.theme;
    this.wanted = options.shown;
    this.map = new maplibregl.Map({
      container: options.container,
      style: {
        version: 8,
        sources: {},
        layers: [{ id: "background", type: "background", paint: { "background-color": COLORS[options.theme].sea } }],
      },
      center: options.center,
      zoom: options.zoom,
      minZoom: 0.6,
      renderWorldCopies: true,
      attributionControl: false,
      maxTileCacheSize: TILES_READY,
      doubleClickZoom: false, // a double-click resolves a point (gestures.ts)
      fadeDuration: matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 200,
    });
    this.map.getCanvas().setAttribute("aria-label", options.label);
    this.ready = new Promise((resolve) => {
      this.map.once("style.load", () => {
        this.images();
        resolve();
      });
    });
    if (options.projection) this.setProjection(options.projection);
    this.map.on("idle", () => this.settleLabels());
    this.map.on("error", (event) => {
      // a tile of a layer that just left, or one the map stopped wanting
      const message = String(event.error?.message ?? event.error);
      if (!/cancelled|no layer|no pack|not open/i.test(message)) console.warn("placewise map:", message);
    });
  }

  /** The colours drawn now: the theme's, or those that read on imagery. */
  private colors(): MapColors {
    return this.imagery ? IMAGERY_COLORS : COLORS[this.theme];
  }

  /** Shows imagery under the map (imagery.ts), or none (null). False, and none shown, when the
   * source needs a key and `key` is empty, or there is no such source. Its credit is the source's
   * attribution: the page shows it with a MapLibre AttributionControl. */
  setImagery(id: string | null, key = ""): boolean {
    const source = id === null ? null : imagerySource(id);
    const tiles = source ? imageryTiles(source, key) : null;
    const map = this.map;
    if (map.getLayer("imagery")) map.removeLayer("imagery");
    if (map.getSource("imagery")) map.removeSource("imagery");
    this.imagery = tiles ? source! : null;
    if (source && tiles) {
      map.addSource("imagery", {
        type: "raster",
        tiles: [tiles],
        tileSize: source.tileSize,
        maxzoom: source.maxzoom,
        attribution: source.attribution,
        ...(source.bounds ? { bounds: source.bounds } : {}),
      });
      // right above the background: under every pack layer
      const above = map.getStyle().layers.find((l) => l.id !== "background")?.id;
      map.addLayer({ id: "imagery", type: "raster", source: "imagery", paint: { "raster-fade-duration": 0 } }, above);
    }
    this.images();
    this.repaint();
    return id === null || tiles !== null;
  }

  /** The imagery shown, if any. */
  get imageryId(): string | null {
    return this.imagery?.id ?? null;
  }

  /** Whether a layer is drawn: the toggles say, but a data view clears the map to the countries. */
  private shown(layer: TileLayer): boolean {
    const plain = role(layer) === "land" || layer.layer === "marine";
    return this.landFill ? plain : this.wanted(layer);
  }

  private images() {
    for (const [name, image] of Object.entries(hatchImages(this.colors()))) {
      if (this.map.hasImage(name)) this.map.updateImage(name, image);
      else this.map.addImage(name, image);
    }
  }

  private labelled(): string[] {
    return this.layers.filter((l) => this.shown(l)).map((l) => l.key);
  }

  /** Draws `next`, the layers of the engine's packs. */
  setLayers(next: TileLayer[]) {
    const map = this.map;
    const ordered = drawOrder(next);
    const keys = new Set(ordered.map((l) => l.key));
    const had = new Map([...this.layers, ...this.leaving].map((l) => [l.key, l]));
    const added = ordered.filter((l) => !had.has(l.key));
    const gone = this.layers.filter((l) => !keys.has(l.key));
    this.leaving = this.leaving.filter((l) => !keys.has(l.key));
    this.layers = ordered;
    for (const layer of added) {
      map.addSource(sourceId(layer.key), layerSource(layer));
      const before = [...ordered, ...this.leaving, ...gone]
        .filter((l) => had.has(l.key) && orderOf(l) > orderOf(layer))
        .sort((a, b) => orderOf(a) - orderOf(b))[0];
      const anchor = before ? styleLayers(before, this.view, this.colors())[0].id : map.getLayer("labels") ? "labels" : this.overlay();
      for (const spec of this.specs(layer)) map.addLayer(spec, anchor);
      had.set(layer.key, layer);
    }
    const replaced = gone.filter((l) => added.some((a) => a.layer === l.layer));
    for (const layer of gone) if (!replaced.includes(layer)) this.drop(layer);
    if (replaced.length) {
      this.leaving.push(...replaced);
      const finish = () => {
        for (const layer of replaced) {
          if (this.leaving.includes(layer)) this.drop(layer);
          this.leaving = this.leaving.filter((l) => l !== layer);
        }
      };
      map.once("idle", finish);
      setTimeout(finish, 8000);
    }
    if (added.length || gone.length) {
      this.paintLand();
      this.relabel();
      if (this.openArea) this.mark(this.openArea);
    }
  }

  /** The first layer that lies over every pack layer (the drawn area's), if there is one. */
  private overlay(): string | undefined {
    return this.map.getLayer("area-fill") ? "area-fill" : undefined;
  }

  private specs(layer: TileLayer): LayerSpecification[] {
    const visibility = this.shown(layer) ? "visible" : "none";
    return styleLayers(layer, this.view, this.colors(), this.lit.has(layer.key)).map(
      (spec) => ({ ...spec, layout: { ...(spec as { layout?: object }).layout, visibility } }) as LayerSpecification,
    );
  }

  private drop(layer: TileLayer) {
    for (const spec of styleLayers(layer, this.view, this.colors())) if (this.map.getLayer(spec.id)) this.map.removeLayer(spec.id);
    if (this.map.getSource(sourceId(layer.key))) this.map.removeSource(sourceId(layer.key));
  }

  /** Repaints for a worldview or a theme: nothing is fetched. */
  private repaint() {
    const map = this.map;
    const colors = this.colors();
    map.setPaintProperty("background", "background-color", colors.sea);
    for (const layer of [...this.layers, ...this.leaving]) {
      for (const spec of styleLayers(layer, this.view, colors, this.lit.has(layer.key))) {
        if (!map.getLayer(spec.id)) continue;
        for (const [name, value] of Object.entries(spec.paint ?? {})) map.setPaintProperty(spec.id, name as Parameters<maplibregl.Map["setPaintProperty"]>[1], value);
      }
    }
    if (map.getLayer("labels")) {
      for (const [name, value] of Object.entries(labelLayer(colors).paint ?? {})) map.setPaintProperty("labels", name as Parameters<maplibregl.Map["setPaintProperty"]>[1], value);
    }
    this.paintLand();
  }

  private relabel() {
    const tiles = labelTiles(this.view, this.lang, this.labelled());
    const source = this.map.getSource("labels") as maplibregl.VectorTileSource | undefined;
    if (source) {
      this.again ||= !this.map.isSourceLoaded("labels");
      source.setTiles(tiles);
    } else if (this.layers.length) {
      this.map.addSource("labels", { type: "vector", tiles, maxzoom: 14 });
      this.map.addLayer(labelLayer(this.colors()), this.overlay());
    }
  }

  /** A tile that was still being made when the labels changed keeps its old names (MapLibre doesn't
   * ask for it again): once all are in, ask once more. */
  private settleLabels() {
    if (!this.again || !this.map.getSource("labels") || !this.map.isSourceLoaded("labels")) return;
    this.again = false;
    (this.map.getSource("labels") as maplibregl.VectorTileSource).setTiles(labelTiles(this.view, this.lang, this.labelled()));
  }

  setView(view: string) {
    if (view === this.view) return;
    this.view = view;
    this.repaint();
    this.relabel();
  }

  setLanguage(lang: string) {
    if (lang === this.lang) return;
    this.lang = lang;
    this.relabel();
  }

  /** Draws the map in `projection`: nothing is fetched again, the tiles are the same. */
  setProjection(projection: Projection) {
    this.shape = projection;
    void this.ready.then(() => {
      if (this.shape === projection) this.map.setProjection({ type: projection });
    });
  }

  get projection(): Projection {
    return this.shape;
  }

  setTheme(theme: Theme) {
    if (theme === this.theme) return;
    this.theme = theme;
    this.images();
    this.repaint();
  }

  /** Shows or hides layers after a toggle. */
  refreshVisibility() {
    for (const layer of this.layers) {
      const visibility = this.shown(layer) ? "visible" : "none";
      for (const spec of styleLayers(layer, this.view, this.colors())) {
        if (this.map.getLayoutProperty(spec.id, "visibility") !== visibility) this.map.setLayoutProperty(spec.id, "visibility", visibility);
      }
    }
    this.relabel();
  }

  /** Colours the countries by a data view (null: plain land). */
  setLandFill(fill: ((theme: Theme) => ExpressionSpecification) | null) {
    const changes = !fill !== !this.landFill;
    this.landFill = fill;
    this.paintLand();
    if (changes) this.refreshVisibility();
  }

  private paintLand() {
    for (const layer of [...this.layers, ...this.leaving]) {
      if (role(layer) !== "land") continue;
      const colors = this.colors();
      this.map.setPaintProperty(`${layer.key}#fill`, "fill-color", this.landFill?.(this.theme) ?? colors.land);
      this.map.setPaintProperty(`${layer.key}#line`, "line-color", this.landFill ? colors.land : colors.border);
    }
  }

  /** The areas drawn at a point of the map (pixels), any order, one per place. */
  areasAt(point: maplibregl.PointLike): MapArea[] {
    const layers = this.layers.filter((l) => this.map.getLayer(hitLayer(l.key)));
    const found = this.map.queryRenderedFeatures(point, { layers: layers.map((l) => hitLayer(l.key)) });
    const out = new Map<string, MapArea>();
    for (const f of found) {
      const key = String(f.sourceLayer);
      const layer = layers.find((l) => l.key === key);
      const box = parseBox(f.properties.bbox);
      const id = String(f.properties.id ?? "");
      if (!layer || !box || !id || out.has(id)) continue;
      out.set(id, { id, name: String(f.properties.name ?? f.properties.code ?? id), role: role(layer), key, box, props: f.properties });
    }
    return [...out.values()];
  }

  private state(area: MapArea, state: Record<string, boolean>) {
    const source = sourceId(area.key);
    if (area.key && !this.lit.has(area.key)) {
      this.lit.add(area.key);
      this.repaint();
    }
    if (area.key && this.map.getSource(source)) this.map.setFeatureState({ source, sourceLayer: area.key, id: area.id }, state);
  }

  /** Lights the area under the pointer. */
  hover(area: MapArea | null) {
    if (this.hovered?.id === area?.id && this.hovered?.key === area?.key) return;
    if (this.hovered) this.state(this.hovered, { hover: false });
    this.hovered = area;
    if (area) this.state(area, { hover: true });
  }

  /** Outlines the open area. */
  mark(area: MapArea | null) {
    if (this.openArea) this.state(this.openArea, { open: false });
    this.openArea = area;
    if (area) this.state(area, { open: true });
  }

  /** A country's box, from the tiles the map has loaded. */
  countryBox(code: string): Box | null {
    for (const layer of this.layers) {
      if (role(layer) !== "land" || !this.map.getSource(sourceId(layer.key))) continue;
      for (const f of this.map.querySourceFeatures(sourceId(layer.key), { sourceLayer: layer.key })) {
        if (f.properties.iso2 === code || f.properties.adm0_a3 === code) return parseBox(f.properties.bbox);
      }
    }
    return null;
  }

  /** The countries in view (alpha-2), the one in the middle first, then by how near it they are. */
  countriesInView(): string[] {
    const layers = this.layers.filter((l) => role(l) === "land").map((l) => `${l.key}#fill`).filter((id) => this.map.getLayer(id));
    if (!layers.length) return [];
    const code = (f: maplibregl.MapGeoJSONFeature) => String(f.properties.iso2 || f.properties.adm0_a3 || "");
    const { clientWidth: w, clientHeight: h } = this.map.getCanvas();
    const out: string[] = [];
    for (const reach of [0.02, 0.5, 1]) {
      const box: [maplibregl.PointLike, maplibregl.PointLike] = [
        [(w / 2) * (1 - reach), (h / 2) * (1 - reach)],
        [(w / 2) * (1 + reach), (h / 2) * (1 + reach)],
      ];
      for (const f of this.map.queryRenderedFeatures(box, { layers })) if (code(f) && !out.includes(code(f))) out.push(code(f));
    }
    return out;
  }
}
