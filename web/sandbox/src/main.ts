// The placewise Sandbox (#26): a MapLibre map of every installed pack, drawn from vector tiles the
// wasm engine makes in a Worker (engine-emitted MVT, docs/sandbox-rendering.md), with
//
// - layer toggles for every layer of every pack (share-alike packs badged ODbL);
// - worldview and language switchers: the labels change with no reload, geometry is never
//   fetched again;
// - a point inspector: every field with its source and licence, every view's answer side by side,
//   every name in every language;
// - area lookup (#12): draw a box or a polygon and see the answer for the whole area, or which
//   fields straddle it (draw.ts);
// - search with type-ahead and fly-to;
// - the coverage choropleth (the README map's grades, or any metric);
// - quick-links to contested places;
// - the decision register's review panel (decisions.ts).
//
// The hash is the page's state (route.ts): #decision=<id>, #ql=<quick-link>, #lat=..&lon=..&z=..,
// #area=<box or polygon>, with &wv=<view> and &lang=<language>.

import "maplibre-gl/dist/maplibre-gl.css";
import "./style.css";

import * as maplibregl from "maplibre-gl";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?url";
import type { LayerSpecification } from "maplibre-gl";
import type { TileLayer } from "placewise";

import type { Report } from "./coverage";
import { type Register, fullName, loadRegister, renderEntry, renderList } from "./decisions";
import { type Drawn, setupDraw } from "./draw";
import { pageEngine } from "./engine";
import { type Context, type SourceInfo, inspect, inspectArea, viewName } from "./inspector";
import {
  SEA,
  VIEWS,
  drawOrder,
  hatchImages,
  labelLayer,
  labelTiles,
  layerSource,
  paintWorldview,
  role,
  shareAlike,
  shownByDefault,
  sourceId,
  styleLayers,
} from "./layers";
import { escapeHtml } from "./markdown";
import { QUALITY, STRIPE_COLORS, applyOverlay, loadReport, renderOverlayPanel } from "./overlay";
import { ALL as QUICKLINKS, GROUPS, quickHash } from "./quicklinks";
import { DE_FACTO, LOCAL, type Route, formatArea, formatHash, parseArea, parseHash } from "./route";
import { setupSearch } from "./search";

// MapLibre 6 runs its worker from a separate module; Vite emits it as an asset
maplibregl.setWorkerUrl(workerUrl);

const params = new URLSearchParams(location.search);
const engine = pageEngine(params.get("engine"));
const $ = <T extends HTMLElement>(selector: string) => document.querySelector<T>(selector)!;
const status = $<HTMLParagraphElement>("#status");
const inspector = $<HTMLDivElement>("#inspector");
const viewSelect = $<HTMLSelectElement>("#worldview");
const langSelect = $<HTMLSelectElement>("#language");
const listSection = $<HTMLElement>("#decisions");
const list = $<HTMLOListElement>("#decision-list");
const entrySection = $<HTMLElement>("#entry");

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
  switchMs: [] as number[],
  engine: "starting",
};
(window as unknown as { __sandbox: typeof metrics }).__sandbox = metrics;

const STORE = "placewise-sandbox-layers";
const COMMON_LANGUAGES = ["en", "fr", "de", "es", "pt", "it", "nl", "ru", "uk", "pl", "ar", "fa", "he", "hi", "ur", "bn", "ta", "zh-Hans", "zh-Hant", "ja", "ko", "vi", "th", "id", "tr", "el", "sv"];

function languageName(tag: string): string {
  if (tag === LOCAL) return "Local (each place's own)";
  try {
    return new Intl.DisplayNames(["en"], { type: "language" }).of(tag) ?? tag;
  } catch {
    return tag;
  }
}

/** Tabs: arrows move between them, the panel follows. */
function setupTabs(onShow: (name: string) => void) {
  const tabs = [...document.querySelectorAll<HTMLButtonElement>('[role="tab"]')];
  const show = (tab: HTMLButtonElement, focus = false) => {
    for (const t of tabs) {
      const on = t === tab;
      t.setAttribute("aria-selected", String(on));
      t.tabIndex = on ? 0 : -1;
      document.getElementById(t.getAttribute("aria-controls")!)!.hidden = !on;
    }
    if (focus) tab.focus();
    onShow(tab.id.replace(/^tab-/, ""));
  };
  for (const tab of tabs) {
    tab.addEventListener("click", () => show(tab));
    tab.addEventListener("keydown", (event) => {
      const i = tabs.indexOf(tab);
      const to = event.key === "ArrowRight" ? i + 1 : event.key === "ArrowLeft" ? i - 1 : event.key === "Home" ? 0 : event.key === "End" ? tabs.length - 1 : -1;
      if (to === -1 && !["ArrowRight", "ArrowLeft"].includes(event.key)) return;
      event.preventDefault();
      show(tabs[(to + tabs.length) % tabs.length], true);
    });
  }
  return (name: string) => show(document.getElementById(`tab-${name}`) as HTMLButtonElement);
}

async function main() {
  let route = parseHash(location.hash);
  const lang = () => route.lang ?? LOCAL;
  const firstQuick = route.ql ? QUICKLINKS.find((l) => l.name === route.ql) : undefined;
  const map = new maplibregl.Map({
    container: "map",
    style: { version: 8, sources: {}, layers: [{ id: "background", type: "background", paint: { "background-color": SEA } }] },
    center: [firstQuick?.lon ?? route.lon ?? 10, firstQuick?.lat ?? route.lat ?? 20],
    zoom: firstQuick?.z ?? route.z ?? 1.5,
    renderWorldCopies: true,
    attributionControl: false,
  });
  map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
  map.addControl(new maplibregl.ScaleControl(), "bottom-right");
  map.addControl(new maplibregl.AttributionControl({ compact: true, customAttribution: "Data: placewise packs (see each field's sources)" }));
  map.getCanvas().setAttribute("aria-label", "Map");
  (window as unknown as { __map: maplibregl.Map }).__map = map;
  for (const [name, image] of Object.entries(hatchImages(STRIPE_COLORS))) map.addImage(name, image);
  const marker = new maplibregl.Marker({ color: "#2b5fab" });

  // the engine's tiles, through the Worker: pw://geo/<key>/z/x/y and pw://labels/z/x/y?wv&lang&layers
  maplibregl.addProtocol("pw", async (request, abort) => {
    const url = new URL(request.url.replace(/^pw:\/\//, "http://pw/"));
    const parts = url.pathname.split("/").filter(Boolean);
    const labels = parts[0] === "labels";
    const [z, x, y] = (labels ? parts.slice(1, 4) : parts.slice(2, 5)).map(Number);
    const options = labels
      ? {
          geometry: false,
          labels: true,
          worldview: [url.searchParams.get("wv") ?? DE_FACTO],
          languages: [url.searchParams.get("lang") ?? LOCAL],
          layers: (url.searchParams.get("layers") ?? "").split(",").filter(Boolean),
        }
      : { geometry: true, labels: false, layers: [decodeURIComponent(parts[1])] };
    const started = performance.now();
    const data = await engine.tile(z, x, y, options, abort.signal);
    metrics.tileMs += performance.now() - started;
    if (labels) metrics.labelTiles++;
    else metrics.tiles++;
    return { data: data.buffer.slice(data.byteOffset, data.byteOffset + data.byteLength) as ArrayBuffer };
  });

  // the switchers
  for (const view of [DE_FACTO, ...VIEWS]) viewSelect.add(new Option(view === DE_FACTO ? "de facto" : `${view}`, view));
  viewSelect.value = route.wv;

  const kind = await engine.started;
  metrics.engine = kind;
  const index = (await fetch("/packs/index.json").then((r) => (r.ok ? r.json() : null)).catch(() => null)) as {
    packs: { name: string; layers: string[]; sources?: string[]; layer_sources?: Record<string, string[]> }[];
    sources?: Record<string, SourceInfo>;
  } | null;
  const packs = index?.packs ?? [];
  const layerSources: Record<string, string[]> = {};
  for (const p of packs) {
    layerSources[p.name] = p.sources ?? [];
    for (const [layer, ids] of Object.entries(p.layer_sources ?? {})) layerSources[`${p.name}/${layer}`] = ids;
  }
  const sources = index?.sources ?? {};
  const licencesOf = (pack: string) => (layerSources[pack] ?? []).map((s) => sources[s]?.licence ?? "");

  // languages: local, then English, the names packs' and the common ones
  const tags = new Set<string>([LOCAL, "en"]);
  for (const p of packs) {
    const m = /-names-([a-z]{2,3}(?:-[a-z0-9]+)?)$/i.exec(p.name);
    if (m && !/^misc/.test(m[1])) tags.add(m[1].replace(/-(hans|hant)$/i, (_, s: string) => `-${s[0].toUpperCase()}${s.slice(1)}`));
  }
  for (const t of COMMON_LANGUAGES) tags.add(t);
  for (const t of tags) langSelect.add(new Option(t === LOCAL ? languageName(t) : `${languageName(t)} (${t})`, t));
  if (route.lang && !tags.has(route.lang)) langSelect.add(new Option(route.lang, route.lang));
  langSelect.value = lang();

  // the layers
  const layers: TileLayer[] = kind === "wasm" ? drawOrder(await engine.tileLayers()) : [];
  let saved: Record<string, boolean> = {};
  try {
    saved = JSON.parse(localStorage.getItem(STORE) ?? "{}");
  } catch {
    saved = {};
  }
  const visible = new Map(layers.map((l) => [l.key, saved[l.key] ?? shownByDefault(l)]));
  for (const layer of layers) {
    map.addSource(sourceId(layer.key), layerSource(layer.key));
    for (const spec of styleLayers(layer, route.wv)) {
      map.addLayer({ ...spec, layout: { ...(spec as { layout?: object }).layout, visibility: visible.get(layer.key) ? "visible" : "none" } } as LayerSpecification);
    }
  }
  const labelled = () => layers.filter((l) => visible.get(l.key)).map((l) => l.key);
  if (layers.length) {
    map.addSource("labels", { type: "vector", tiles: labelTiles(route.wv, lang(), labelled()), maxzoom: 14 });
    map.addLayer(labelLayer());
  }
  // first paint: the map idle with every tile of the drawn layers in
  map.once("idle", () => {
    metrics.firstIdleMs = performance.now() - metrics.startedMs;
  });
  const relabel = () => {
    const src = map.getSource("labels") as maplibregl.VectorTileSource | undefined;
    src?.setTiles(labelTiles(route.wv, lang(), labelled()));
  };

  const countriesKey = layers.find((l) => l.layer === "countries")?.key ?? null;
  const renderLayers = () => {
    const byPack = new Map<string, TileLayer[]>();
    for (const l of layers) byPack.set(l.pack, [...(byPack.get(l.pack) ?? []), l]);
    const html = [...byPack]
      .map(([pack, ls]) => {
        const sa = shareAlike(pack, licencesOf(pack));
        const items = ls
          .map((l) => {
            const overview = l.overview.map((o) => `${o.pack} z0–${Math.max(...o.zmax)}`).join(", ");
            const from = l.minzoom !== undefined && l.minzoom > 0 ? ` · from zoom ${l.minzoom}` : "";
            const also = l.sources.length > 1 ? ` · also in ${l.sources.slice(1).join(", ")}` : "";
            return `<li><label><input type="checkbox" data-key="${escapeHtml(l.key)}" ${visible.get(l.key) ? "checked" : ""}>
              ${escapeHtml(l.layer)}</label> <span class="muted">${l.count.toLocaleString("en")} ${l.kind === "point" ? "points" : "areas"} · ${escapeHtml(role(l))}${from}${overview ? ` · overview ${escapeHtml(overview)}` : ""}${escapeHtml(also)}</span></li>`;
          })
          .join("");
        return `<fieldset class="pack"><legend>${escapeHtml(pack)}${sa ? ' <span class="badge odbl" title="Share-alike data (ODbL): what you make from it must be shared under the same licence">ODbL</span>' : ""}</legend><ul>${items}</ul></fieldset>`;
      })
      .join("");
    const names = packs.filter((p) => /-names-/.test(p.name)).length;
    $("#layer-list").innerHTML =
      (html || `<p class="muted">No layers: the wasm engine didn't start (${escapeHtml(kind)}).</p>`) +
      (names ? `<p class="muted">${names} names packs installed: they name places in more languages (the Language switcher).</p>` : "");
  };
  renderLayers();
  $("#layer-list").addEventListener("change", (event) => {
    const box = event.target as HTMLInputElement;
    const key = box.dataset.key;
    if (!key) return;
    visible.set(key, box.checked);
    saved[key] = box.checked;
    localStorage.setItem(STORE, JSON.stringify(saved));
    const layer = layers.find((l) => l.key === key)!;
    for (const spec of styleLayers(layer, route.wv)) map.setLayoutProperty(spec.id, "visibility", box.checked ? "visible" : "none");
    relabel();
  });

  // the register
  const register: Register | null = await loadRegister().catch((error) => {
    status.textContent = String(error);
    return null;
  });
  const titleView = () => {
    viewSelect.title = viewName(register, viewSelect.value);
  };
  for (const option of viewSelect.options) option.title = viewName(register, option.value);
  titleView();

  // coverage
  const report: Report | null = await loadReport().catch(() => null);
  let overlayMode: string | null = null;
  const coverageRoot = $<HTMLDivElement>("#coverage");
  const drawOverlay = () => {
    applyOverlay(map, report, countriesKey, overlayMode, route.wv);
    renderOverlayPanel(coverageRoot, report, overlayMode, route.wv);
  };
  renderOverlayPanel(coverageRoot, report, null, route.wv);
  coverageRoot.addEventListener("change", (event) => {
    const select = event.target as HTMLSelectElement;
    if (select.id !== "coverage-mode") return;
    overlayMode = select.value || null;
    if (overlayMode && countriesKey && !visible.get(countriesKey)) {
      (document.querySelector(`#layer-list input[data-key="${CSS.escape(countriesKey)}"]`) as HTMLInputElement | null)?.click();
    }
    drawOverlay();
    $<HTMLSelectElement>("#coverage-mode").focus();
  });

  // quick-links
  $("#quicklinks").innerHTML = GROUPS.map(
    (g) => `<h3>${escapeHtml(g.title)}</h3><ul class="quicklinks">${g.links
      .map((l) => `<li><a href="${escapeHtml(quickHash(l, route.wv, route.lang))}" data-ql="${escapeHtml(l.name)}">${escapeHtml(l.name)}</a></li>`)
      .join("")}</ul>`,
  ).join("");

  const ctx: Context = { engine, sources, layerSources, register };
  let inspected: { lat: number; lon: number; title: string | null } | null = null;
  let inspectedArea: string | null = null;
  let inspecting = 0;
  const draw = setupDraw(map);
  const drawHint = $<HTMLSpanElement>("#draw-hint");
  const drawButtons = { box: $<HTMLButtonElement>("#draw-box"), polygon: $<HTMLButtonElement>("#draw-polygon") };
  const showTab = setupTabs(() => {});

  /** Writes `next` to the URL without reacting to it (the page is already showing it). */
  const setRoute = (next: Route) => {
    route = next;
    const hash = formatHash(next);
    if (hash !== location.hash) history.replaceState(null, "", hash === "#" ? location.pathname + location.search : hash);
  };

  const inspectPoint = async (lat: number, lon: number, title: string | null = null) => {
    inspected = { lat, lon, title };
    if (inspectedArea || route.area) {
      draw.show(null);
      const c = map.getCenter();
      setRoute({ lat: c.lat, lon: c.lng, z: map.getZoom(), wv: route.wv, lang: route.lang });
    }
    inspectedArea = null;
    const call = ++inspecting;
    marker.setLngLat([lon, lat]).addTo(map);
    showTab("inspect");
    const started = performance.now();
    await inspect(inspector, ctx, lat, lon, route.wv, lang(), title, () => call === inspecting);
    if (metrics.firstLookupMs < 0 && inspector.dataset.firstMs) {
      metrics.firstLookupMs = Number(inspector.dataset.firstMs);
      metrics.firstLookupEngineMs = Number(inspector.dataset.engineMs);
    }
    if (call === inspecting) inspector.dataset.totalMs = (performance.now() - started).toFixed(0);
  };

  /** Inspects an area (the hash's text of it, route.ts): drawn on the map, answered as a whole. */
  const inspectAreaText = async (text: string) => {
    const area = parseArea(text);
    if (!area) return;
    inspected = null;
    inspectedArea = text;
    const call = ++inspecting;
    marker.remove();
    draw.show(Array.isArray(area) ? { kind: "box", box: area } : { kind: "polygon", ring: area.coordinates[0] });
    showTab("inspect");
    setRoute({ area: text, wv: route.wv, lang: route.lang });
    await inspectArea(inspector, ctx, area, route.wv, lang(), () => call === inspecting);
  };
  const markDrawing = () => {
    for (const [mode, button] of Object.entries(drawButtons)) button.setAttribute("aria-pressed", String(draw.mode === mode));
    drawHint.textContent =
      draw.mode === "box"
        ? "Press and drag on the map. Escape stops."
        : draw.mode === "polygon"
          ? "Click each vertex; double-click, Enter or the first vertex closes it. Backspace takes one back; Escape stops."
          : "";
  };
  const startDrawing = (mode: "box" | "polygon") => {
    if (draw.mode === mode) {
      draw.stop();
      markDrawing();
      return;
    }
    showTab("inspect");
    draw.start(mode, (drawn: Drawn | null) => {
      markDrawing();
      if (!drawn) {
        if (mode === "polygon") drawHint.textContent = "Not a polygon: it needs 3 vertices and can't cross the antimeridian (draw a box there).";
        if (inspectedArea) inspectAreaText(inspectedArea);
        return;
      }
      inspectAreaText(drawn.kind === "box" ? formatArea(drawn.box) : formatArea(drawn.ring));
    });
    markDrawing();
  };
  drawButtons.box.addEventListener("click", () => startDrawing("box"));
  drawButtons.polygon.addEventListener("click", () => startDrawing("polygon"));
  $<HTMLButtonElement>("#area-view").addEventListener("click", () => {
    draw.stop();
    markDrawing();
    const b = map.getBounds();
    const west = b.getWest(), east = b.getEast();
    const box: [number, number, number, number] =
      east - west >= 360 ? [b.getSouth(), -180, b.getNorth(), 180] : [b.getSouth(), ((((west + 180) % 360) + 360) % 360) - 180, b.getNorth(), ((((east + 180) % 360) + 360) % 360) - 180];
    inspectAreaText(formatArea(box.map((v, i) => (i % 2 === 0 ? Math.max(-90, Math.min(90, v)) : v)) as [number, number, number, number]));
  });
  $<HTMLButtonElement>("#area-clear").addEventListener("click", () => {
    draw.stop();
    markDrawing();
    draw.show(null);
    inspectedArea = null;
    inspecting++;
    inspector.innerHTML = '<p class="muted">Click the map, or draw a box or a polygon.</p>';
    const c = map.getCenter();
    setRoute({ lat: c.lat, lon: c.lng, z: map.getZoom(), wv: route.wv, lang: route.lang });
  });

  let opened = 0; // which openDecision call is the latest; older ones stop writing
  const openDecision = (id: string) => {
    showTab("decisions");
    const decision = register?.decisions.find((d) => d.id === id);
    if (!register || !decision) {
      entrySection.hidden = true;
      listSection.hidden = false;
      status.textContent = register ? `No decision ${id} in the register.` : `No decision register is served.`;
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
    if (register) renderList(list, register, undefined, route.wv);
  };

  const openQuick = (name: string) => {
    const link = QUICKLINKS.find((l) => l.name === name);
    if (!link) {
      status.textContent = `No quick-link ${name}.`;
      return;
    }
    map.flyTo({ center: [link.lon, link.lat], zoom: link.z, essential: true, duration: 800 });
    inspectPoint(link.lat, link.lon, link.name);
  };

  const markView = (wv: string) => {
    for (const el of document.querySelectorAll<HTMLElement>("button.view")) el.classList.toggle("current", el.dataset.wv === wv);
    for (const row of inspector.querySelectorAll<HTMLElement>("tr[data-view]")) row.classList.toggle("current", row.dataset.view === wv);
  };

  /** A worldview or language switch: paint, labels and the open answers; never a reload. */
  const switchTo = (wv: string, language: string) => {
    const started = performance.now();
    const viewChanged = wv !== route.wv;
    const langChanged = language !== lang();
    if (!viewChanged && !langChanged) return;
    setRoute({ ...route, wv, lang: language === LOCAL ? undefined : language });
    if (viewChanged) paintWorldview(map, layers, wv);
    relabel();
    map.once("idle", () => metrics.switchMs.push(performance.now() - started));
    viewSelect.value = wv;
    langSelect.value = language;
    titleView();
    markView(wv);
    if (overlayMode && overlayMode !== QUALITY) drawOverlay();
    for (const a of document.querySelectorAll<HTMLAnchorElement>("#quicklinks a[data-ql]")) {
      const link = QUICKLINKS.find((l) => l.name === a.dataset.ql);
      if (link) a.href = quickHash(link, wv, route.lang);
    }
    if (register && !listSection.hidden) renderList(list, register, undefined, wv);
    if (!entrySection.hidden && route.decision && viewChanged) markView(wv);
    else if (inspectedArea && (langChanged || viewChanged)) inspectAreaText(inspectedArea);
    else if (inspected && (langChanged || viewChanged)) inspectPoint(inspected.lat, inspected.lon, inspected.title);
  };

  /** Shows what the hash says: an entry, a quick-link, or a place. */
  const follow = () => {
    const previous = route;
    route = parseHash(location.hash);
    if (route.wv !== previous.wv || (route.lang ?? LOCAL) !== (previous.lang ?? LOCAL)) {
      const next = route;
      route = previous;
      switchTo(next.wv, next.lang ?? LOCAL);
      route = next;
    }
    if (route.decision) {
      if (route.decision !== previous.decision || entrySection.hidden) openDecision(route.decision);
      return;
    }
    showList();
    if (route.ql) {
      if (route.ql !== previous.ql || !inspected) openQuick(route.ql);
      return;
    }
    if (route.area) {
      if (route.area !== inspectedArea) inspectAreaText(route.area);
      return;
    }
    if (route.lat !== undefined && route.lon !== undefined) {
      map.flyTo({ center: [route.lon, route.lat], zoom: route.z ?? map.getZoom(), essential: true });
    }
  };

  window.addEventListener("hashchange", follow);
  viewSelect.addEventListener("change", () => switchTo(viewSelect.value, lang()));
  langSelect.addEventListener("change", () => switchTo(route.wv, langSelect.value));
  for (const root of [entrySection, inspector]) {
    root.addEventListener("click", (event) => {
      const button = (event.target as HTMLElement).closest<HTMLButtonElement>("button.view");
      if (button?.dataset.wv) switchTo(button.dataset.wv, lang());
    });
  }
  const go = (id: string | undefined) => {
    if (id) location.hash = formatHash({ decision: id, wv: route.wv, lang: route.lang });
  };
  $<HTMLButtonElement>("#prev").addEventListener("click", (e) => go((e.currentTarget as HTMLElement).dataset.id));
  $<HTMLButtonElement>("#next").addEventListener("click", (e) => go((e.currentTarget as HTMLElement).dataset.id));
  $<HTMLButtonElement>("#to-list").addEventListener("click", () => {
    const c = map.getCenter();
    location.hash = formatHash({ lat: c.lat, lon: c.lng, z: map.getZoom(), wv: route.wv, lang: route.lang });
  });
  document.addEventListener("keydown", (event) => {
    const typing = (event.target as HTMLElement).closest("input, select, textarea");
    if (typing || event.metaKey || event.ctrlKey || event.altKey) return;
    if (event.key === "/") {
      event.preventDefault();
      $<HTMLInputElement>("#search").focus();
      return;
    }
    if (entrySection.hidden || $("#panel-decisions").hidden) return;
    if (event.key === "p" || event.key === "[") $<HTMLButtonElement>("#prev").click();
    if (event.key === "n" || event.key === "]") $<HTMLButtonElement>("#next").click();
  });
  // a place route follows the map; an entry's or a quick-link's route stays as it is
  map.on("moveend", () => {
    if (route.decision || route.ql || route.area) return;
    const c = map.getCenter();
    setRoute({ lat: c.lat, lon: c.lng, z: map.getZoom(), wv: route.wv, lang: route.lang });
  });
  map.on("dragstart", () => {
    if (route.ql) setRoute({ ...route, ql: undefined });
  });
  map.on("click", (event: maplibregl.MapMouseEvent) => {
    if (draw.takeClick() || draw.mode) return; // drawing an area
    if (route.ql) setRoute({ ...route, ql: undefined });
    inspectPoint(event.lngLat.lat, event.lngLat.lng);
  });
  // keyboard: Enter on the map inspects its centre
  map.getCanvas().addEventListener("keydown", (event) => {
    if (event.key !== "Enter") return;
    const c = map.getCenter();
    inspectPoint(c.lat, c.lng);
  });

  setupSearch($<HTMLInputElement>("#search"), $<HTMLUListElement>("#suggestions"), engine, () => {
    const c = map.getCenter();
    return [c.lat, c.lng];
  }, (pick) => {
    map.flyTo({ center: [pick.lon, pick.lat], zoom: pick.z, essential: true });
    if (route.ql) setRoute({ ...route, ql: undefined });
    inspectPoint(pick.lat, pick.lon, pick.name);
  });

  if (route.decision) openDecision(route.decision);
  else {
    showList();
    if (route.ql) openQuick(route.ql);
    else if (route.area) {
      const area = parseArea(route.area)!;
      const [s, w, n, e] = Array.isArray(area)
        ? area
        : [Math.min(...area.coordinates[0].map((p) => p[1])), Math.min(...area.coordinates[0].map((p) => p[0])),
           Math.max(...area.coordinates[0].map((p) => p[1])), Math.max(...area.coordinates[0].map((p) => p[0]))];
      if (w <= e) map.fitBounds([[w, s], [e, n]], { padding: 60, duration: 0, maxZoom: 14 });
      inspectAreaText(route.area);
    }
  }
  if (register) {
    const count = (s: string) => register.decisions.filter((d) => d.status === s).length;
    $("#decisions-count").textContent =
      `${register.decisions.length} entries: ${count("approved")} approved, ${count("expired")} expired, ` +
      `${count("proposed")} proposed; ${register.closer.size} to look at closely`;
    for (const option of viewSelect.options) option.title = fullName(register, option.value) ?? viewName(register, option.value);
  } else {
    $("#decisions-count").textContent = "none served: start `placewise sandbox --decisions DIR`";
  }
  const served = packs.length;
  status.textContent =
    `${served} packs served; engine: ${kind}; ${layers.length} layers drawn` +
    (report ? "; coverage report loaded" : "") +
    ". Click the map to inspect a point.";
}

main();
