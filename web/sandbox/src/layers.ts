// The map's layers: one vector source per drawn pack layer, made in the page by the engine
// (engine-emitted MVT, docs/sandbox-rendering.md), each styled by what it is (water, land,
// borders, parks, postcodes, points), and a label source named in the chosen language under the
// chosen worldview. A worldview switch is a paint change (each feature carries `differ`, the views
// that give it another country or admin-1); a language or worldview switch reloads the label
// tiles only, which the engine names locally: geometry is never fetched again.

import type { ExpressionSpecification, LayerSpecification, SourceSpecification } from "maplibre-gl";
import type { TileLayer } from "placewise";

/** The worldview codes: Natural Earth's 31 points of view, the decision register's view codes
 * (docs/worldviews.md). */
export const VIEWS = [
  "AR", "BD", "BR", "CN", "DE", "EG", "ES", "FR", "GB", "GR", "ID", "IL", "IN", "IT", "JP", "KO",
  "MA", "NL", "NP", "PK", "PL", "PS", "PT", "RU", "SA", "SE", "TR", "TW", "UA", "US", "VN",
];

/** Each view code's country, for titles when no register is served (the register's own names win). */
export const VIEW_NAMES: Record<string, string> = {
  AR: "Argentina", BD: "Bangladesh", BR: "Brazil", CN: "China", DE: "Germany", EG: "Egypt", ES: "Spain",
  FR: "France", GB: "United Kingdom", GR: "Greece", ID: "Indonesia", IL: "Israel", IN: "India", IT: "Italy",
  JP: "Japan", KO: "South Korea", MA: "Morocco", NL: "Netherlands", NP: "Nepal", PK: "Pakistan", PL: "Poland",
  PS: "Palestine", PT: "Portugal", RU: "Russia", SA: "Saudi Arabia", SE: "Sweden", TR: "Turkey", TW: "Taiwan",
  UA: "Ukraine", US: "United States", VN: "Vietnam", de_facto: "De facto: who administers the ground",
};

const AGREE = "#3f8a4e";
const DIFFER = "#c8423b";
export const SEA = "#cfe0ef";
const WATER = "#a9c8e8";
const LAND = "#f4f1ea";

/** What a layer is, for its style and its default visibility. */
export type Role =
  | "land" | "disputed" | "water" | "admin1" | "admin2" | "locality" | "park" | "postal"
  | "timezone" | "region" | "place" | "airport" | "notable" | "postcode-point" | "park-point" | "point";

export function role(layer: TileLayer): Role {
  const n = layer.layer;
  if (layer.kind === "point") {
    if (n === "airports") return "airport";
    if (n === "notable") return "notable";
    if (n === "postal" || n === "post_offices") return "postcode-point";
    if (n === "park_points") return "park-point";
    if (n === "cities" || n === "populated_places" || n === "neighbourhoods") return "place";
    return "point";
  }
  if (n === "countries") return "land";
  if (n === "worldviews") return "disputed";
  if (["marine", "lakes", "reservoirs", "rivers"].includes(n) || n.startsWith("water")) return "water";
  if (["admin1", "states", "provinces"].includes(n)) return "admin1";
  if (["admin2", "counties", "cd", "districts"].includes(n) || /^admin[2-9]/.test(n)) return "admin2";
  if (n.startsWith("parks")) return "park";
  if (["zcta", "fsa", "pincodes", "postal_cities"].includes(n)) return "postal";
  if (n === "timezones") return "timezone";
  if (["regions", "cbsa", "csa", "cma"].includes(n)) return "region";
  return "locality";
}

/** Whether a layer is drawn when the page opens (the rest are a toggle away). */
export function shownByDefault(layer: TileLayer): boolean {
  return ["land", "disputed", "water", "admin1", "admin2", "park", "place", "locality"].includes(role(layer)) &&
    !["parks_local", "towns", "places", "csd", "postal_cities"].includes(layer.layer);
}

/** Whether a pack's data is share-alike (ODbL, CC BY-SA): `-sa` packs. */
export function shareAlike(pack: string, licences: string[] = []): boolean {
  return /-sa$/.test(pack) || licences.some((l) => /^(ODbL|CC-BY-SA)/i.test(l));
}

export const sourceId = (key: string) => `geo:${key}`;

/** `differ` holds `|VIEW|` when the view gives the feature another country or admin-1. */
function differs(view: string): ExpressionSpecification | boolean {
  if (view === "de_facto") return false;
  return ["in", `|${view}|`, ["coalesce", ["get", "differ"], ""]];
}

/** Disputed areas: green where the view agrees with de facto, red where it differs. */
export function worldviewColor(view: string): ExpressionSpecification | string {
  if (view === "de_facto") return AGREE;
  return ["case", differs(view) as ExpressionSpecification, DIFFER, AGREE];
}

function worldviewPattern(view: string): ExpressionSpecification | string {
  if (view === "de_facto") return "hatch-agree";
  return ["case", differs(view) as ExpressionSpecification, "hatch-differ", "hatch-agree"];
}

/** Diagonal stripe images, made in the page: the disputed areas' hatches and coverage's extras. */
export function hatchImages(extra: Record<string, string> = {}): Record<string, { width: number; height: number; data: Uint8Array }> {
  const size = 12;
  const make = (hex: string, alpha = 230) => {
    const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
    const data = new Uint8Array(size * size * 4);
    for (let y = 0; y < size; y++) {
      for (let x = 0; x < size; x++) {
        if ((x + y) % size < 2) data.set([r, g, b, alpha], (y * size + x) * 4);
      }
    }
    return { width: size, height: size, data };
  };
  const out: Record<string, { width: number; height: number; data: Uint8Array }> = {
    "hatch-agree": make(AGREE),
    "hatch-differ": make(DIFFER),
  };
  for (const [name, hex] of Object.entries(extra)) out[name] = make(hex, 255);
  return out;
}

/** The style layers of one drawn layer, bottom to top within it. */
export function styleLayers(layer: TileLayer, view: string): LayerSpecification[] {
  const base = { source: sourceId(layer.key), "source-layer": layer.key };
  const id = (part: string) => `${layer.key}#${part}`;
  const r = role(layer);
  const differLine: ExpressionSpecification = ["case", differs(view) as ExpressionSpecification, DIFFER, "rgba(0,0,0,0)"];
  switch (r) {
    case "land":
      return [
        { id: id("fill"), type: "fill", ...base, paint: { "fill-color": LAND } },
        { id: id("differ"), type: "line", ...base, paint: { "line-color": differLine, "line-width": 2.5 } },
        { id: id("line"), type: "line", ...base, paint: { "line-color": "#6b6357", "line-width": ["interpolate", ["linear"], ["zoom"], 1, 0.6, 6, 1.4] } },
      ] as LayerSpecification[];
    case "disputed":
      return [
        { id: id("halo"), type: "line", ...base, paint: { "line-color": worldviewColor(view), "line-width": 6, "line-opacity": 0.45, "line-blur": 1 } },
        { id: id("fill"), type: "fill", ...base, paint: { "fill-color": worldviewColor(view), "fill-opacity": 0.18 } },
        { id: id("hatch"), type: "fill", ...base, paint: { "fill-pattern": worldviewPattern(view) } },
        { id: id("line"), type: "line", ...base, paint: { "line-color": worldviewColor(view), "line-width": 1.6, "line-dasharray": [3, 2] } },
      ] as LayerSpecification[];
    case "water":
      return [{ id: id("fill"), type: "fill", ...base, paint: { "fill-color": layer.layer === "marine" ? SEA : WATER } }] as LayerSpecification[];
    case "admin1":
      return [
        { id: id("differ"), type: "line", ...base, paint: { "line-color": differLine, "line-width": 2 } },
        { id: id("line"), type: "line", ...base, paint: { "line-color": "#9d927f", "line-width": 0.7, "line-opacity": ["interpolate", ["linear"], ["zoom"], 1, 0.35, 4, 1] } },
      ] as LayerSpecification[];
    case "admin2":
      return [{ id: id("line"), type: "line", ...base, paint: { "line-color": "#b9ae9b", "line-width": 0.5, "line-dasharray": [4, 2] } }] as LayerSpecification[];
    case "park":
      return [
        { id: id("fill"), type: "fill", ...base, paint: { "fill-color": "#9fcf8f", "fill-opacity": 0.35 } },
        { id: id("line"), type: "line", ...base, paint: { "line-color": "#5c9a4c", "line-width": 0.6 } },
      ] as LayerSpecification[];
    case "postal":
      return [{ id: id("line"), type: "line", ...base, paint: { "line-color": "#9a6fb0", "line-width": 0.6 } }] as LayerSpecification[];
    case "timezone":
      return [{ id: id("line"), type: "line", ...base, paint: { "line-color": "#e09b3d", "line-width": 1.2, "line-dasharray": [2, 2] } }] as LayerSpecification[];
    case "region":
      return [{ id: id("line"), type: "line", ...base, paint: { "line-color": "#5f86b5", "line-width": 1, "line-dasharray": [1, 1.5] } }] as LayerSpecification[];
    case "locality":
      return [
        { id: id("fill"), type: "fill", ...base, paint: { "fill-color": "#e8c9a8", "fill-opacity": 0.25 } },
        { id: id("line"), type: "line", ...base, paint: { "line-color": "#c98f5a", "line-width": 0.5 } },
      ] as LayerSpecification[];
    default: {
      const colors: Record<string, string> = {
        place: "#3d3a35", airport: "#2b5fab", notable: "#7a4fa0", "postcode-point": "#9a6fb0", "park-point": "#4f8f3f", point: "#6b6357",
      };
      return [
        {
          id: id("circle"), type: "circle", ...base,
          paint: {
            "circle-radius": ["interpolate", ["linear"], ["zoom"], 3, 1.5, 10, 3.5],
            "circle-color": colors[r] ?? "#6b6357",
            "circle-stroke-color": "#fff",
            "circle-stroke-width": 0.6,
          },
        },
      ] as LayerSpecification[];
    }
  }
}

/** Drawing order: sea, land, water, areas, lines, disputed areas, points. */
const ORDER: Role[] = [
  "land", "water", "park", "locality", "postal", "region", "timezone", "admin2", "admin1", "disputed",
  "place", "airport", "notable", "postcode-point", "park-point", "point",
];

export function drawOrder(layers: TileLayer[]): TileLayer[] {
  return [...layers].sort((a, b) => ORDER.indexOf(role(a)) - ORDER.indexOf(role(b)));
}

/** A vector source over the engine's tiles of one layer. */
export function layerSource(key: string): SourceSpecification {
  return { type: "vector", tiles: [`pw://geo/${encodeURIComponent(key)}/{z}/{x}/{y}`], minzoom: 0, maxzoom: 14 };
}

/** The label source's tile URL: the language, the worldview and the layers labelled. */
export function labelTiles(view: string, lang: string, keys: string[]): string[] {
  const q = new URLSearchParams({ wv: view, lang, layers: keys.join(",") });
  return [`pw://labels/{z}/{x}/{y}?${q}`];
}

/** The labels: sized by what they name, water in italic blue. */
export function labelLayer(): LayerSpecification {
  const kind = ["get", "kind"];
  return {
    id: "labels",
    type: "symbol",
    source: "labels",
    "source-layer": "labels",
    layout: {
      "text-field": ["get", "name"],
      "text-font": ["sans-serif"],
      "text-size": ["match", kind, "countries", 13, "marine", 12, ["admin1", "states", "provinces"], 11, ["cities", "populated_places"], 11, 10],
      "text-max-width": 8,
      "symbol-sort-key": ["-", 0, ["coalesce", ["get", "rank"], 0]],
      "text-padding": 3,
      "text-variable-anchor": ["center", "top", "bottom"],
      "text-radial-offset": 0.4,
    },
    paint: {
      "text-color": ["match", kind, ["marine", "lakes", "reservoirs", "rivers"], "#2d5f8f", "countries", "#2f2a24", ["worldviews"], "#8a2b23", "#4a4339"],
      "text-halo-color": "rgba(255,255,255,0.9)",
      "text-halo-width": 1.2,
    },
  } as unknown as LayerSpecification;
}

/** Repaints what a worldview changes: a paint change on data already in the page. */
export function paintWorldview(
  map: { getLayer(id: string): unknown; setPaintProperty(id: string, name: string, value: unknown): void },
  layers: TileLayer[],
  view: string,
) {
  const differLine: ExpressionSpecification = ["case", differs(view) as ExpressionSpecification, DIFFER, "rgba(0,0,0,0)"];
  for (const layer of layers) {
    const id = (part: string) => `${layer.key}#${part}`;
    const r = role(layer);
    if (r === "disputed") {
      map.setPaintProperty(id("fill"), "fill-color", worldviewColor(view));
      map.setPaintProperty(id("hatch"), "fill-pattern", worldviewPattern(view));
      map.setPaintProperty(id("line"), "line-color", worldviewColor(view));
      map.setPaintProperty(id("halo"), "line-color", worldviewColor(view));
    } else if ((r === "land" || r === "admin1") && map.getLayer(id("differ"))) {
      map.setPaintProperty(id("differ"), "line-color", differLine);
    }
  }
}
